"""
lyrics_fetcher.py — LRCLIB API Client with Smart Fallback Search

Fetches synced (.lrc) and plain lyrics from the free LRCLIB API.
Runs network requests in a background QThread / worker thread to prevent UI freezing.

Features:
    - High-accuracy signature matching via /api/get
    - Standard search via /api/search
    - Automated Smart Fallback Search: if direct lookup fails (e.g., due to
      remaster tags, feature tags, soundtrack labels, or composite artists),
      automatically cleans the title and author/artist part and runs multi-tier
      scoring search just like a user searching manually.
    - Automatic Romaji / Pinyin transliteration for non-English songs
    - In-memory thread-safe caching

API Base URL: https://lrclib.net/api
No API key required.
"""

import concurrent.futures
import re
import requests
from PyQt6.QtCore import QObject, QThread, pyqtSignal, pyqtSlot


# ──────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────

API_BASE = "https://lrclib.net/api"
USER_AGENT = "VibeLyrics/1.0 (https://github.com/vibelyrics)"
REQUEST_TIMEOUT = 12  # seconds


# ──────────────────────────────────────────────────────────────
# Data container for fetched lyrics
# ──────────────────────────────────────────────────────────────

class LyricsResult:
    """Holds the result of a lyrics fetch operation."""

    def __init__(self):
        self.title: str = ""
        self.artist: str = ""
        self.album: str = ""
        self.duration: float = 0.0
        self.synced_lyrics: str = ""     # Raw LRC text (if available)
        self.plain_lyrics: str = ""      # Plain text fallback
        self.is_synced: bool = False     # Whether synced lyrics were found
        self.found: bool = False         # Whether any lyrics were found
        self.error: str = ""             # Error message if fetch failed
        self.translations: dict = {}     # original text -> English / Romanized translation
        self.source_lang: str = "en"     # Detected source language

    def __repr__(self):
        return (
            f"LyricsResult(title='{self.title}', artist='{self.artist}', "
            f"synced={self.is_synced}, found={self.found})"
        )


# ──────────────────────────────────────────────────────────────
# Synchronous API functions & Shared Connection Pooling
# ──────────────────────────────────────────────────────────────

def _make_headers() -> dict:
    """Standard headers for LRCLIB API requests."""
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }


_session: requests.Session = None

def _get_session() -> requests.Session:
    """Get or create a shared requests session with automatic retries."""
    global _session
    if _session is None:
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        _session = requests.Session()
        _session.headers.update(_make_headers())

        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        _session.mount("https://", adapter)
        _session.mount("http://", adapter)
    return _session


def search_lyrics(title: str, artist: str = "") -> LyricsResult:
    """
    Search for lyrics using the LRCLIB /search endpoint.
    Prefers results that have synced lyrics.
    """
    result = LyricsResult()
    result.title = title
    result.artist = artist

    try:
        params = {"track_name": title}
        if artist:
            params["artist_name"] = artist

        response = _get_session().get(
            f"{API_BASE}/search",
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()

        data = response.json()
        if not data or not isinstance(data, list) or len(data) == 0:
            result.error = "No lyrics found"
            return result

        best = None
        for entry in data:
            if entry.get("syncedLyrics"):
                best = entry
                break
        
        if best is None:
            best = data[0]

        result.title = best.get("trackName", title)
        result.artist = best.get("artistName", artist)
        result.album = best.get("albumName", "")
        result.duration = best.get("duration", 0.0)

        if best.get("syncedLyrics"):
            result.synced_lyrics = best["syncedLyrics"]
            result.is_synced = True
            result.found = True
        elif best.get("plainLyrics"):
            result.plain_lyrics = best["plainLyrics"]
            result.is_synced = False
            result.found = True
        else:
            result.error = "Lyrics entry found but no content"

    except requests.exceptions.Timeout:
        result.error = "Request timed out"
    except requests.exceptions.ConnectionError:
        result.error = "No internet connection"
    except requests.exceptions.HTTPError as e:
        result.error = f"HTTP error: {e.response.status_code}"
    except Exception as e:
        result.error = f"Unexpected error: {str(e)}"

    return result


def get_lyrics_by_signature(
    title: str,
    artist: str,
    album: str = "",
    duration: float = 0.0,
) -> LyricsResult:
    """
    Fetch lyrics using the precise /get endpoint (track signature).
    More accurate than search when full metadata matches.
    """
    result = LyricsResult()
    result.title = title
    result.artist = artist
    result.album = album
    result.duration = duration

    try:
        params = {
            "track_name": title,
            "artist_name": artist,
        }
        if album:
            params["album_name"] = album
        if duration > 0:
            params["duration"] = int(duration)

        response = _get_session().get(
            f"{API_BASE}/get",
            params=params,
            timeout=REQUEST_TIMEOUT,
        )

        if response.status_code == 404:
            return search_lyrics(title, artist)

        response.raise_for_status()
        data = response.json()

        result.title = data.get("trackName", title)
        result.artist = data.get("artistName", artist)
        result.album = data.get("albumName", album)
        result.duration = data.get("duration", duration)

        if data.get("syncedLyrics"):
            result.synced_lyrics = data["syncedLyrics"]
            result.is_synced = True
            result.found = True
        elif data.get("plainLyrics"):
            result.plain_lyrics = data["plainLyrics"]
            result.is_synced = False
            result.found = True
        else:
            result.error = "Track found but no lyrics available"

    except requests.exceptions.Timeout:
        result.error = "Request timed out"
    except requests.exceptions.ConnectionError:
        result.error = "No internet connection"
    except requests.exceptions.HTTPError as e:
        result.error = f"HTTP error: {e.response.status_code}"
    except Exception as e:
        result.error = f"Unexpected error: {str(e)}"

    return result


# ──────────────────────────────────────────────────────────────
# Smart Metadata Cleaning & Automated Fallback Search
# ──────────────────────────────────────────────────────────────

def clean_title(title: str) -> list[str]:
    """
    Generate cleaned candidate titles by removing common music metadata noise
    (e.g., '(feat. ...)', '- Remastered', '[Live]', '(with ...)', soundtrack tags, etc.).
    Returns candidate titles ordered from most specific to simplest.
    """
    candidates = []
    t = title.strip()
    if t:
        candidates.append(t)

    # 1. Strip featuring tags: (feat. X), [ft. X], feat. X, with X
    t_no_feat = re.sub(r'(?i)\s*[\(\[\{](?:feat\.?|ft\.?|featuring|with)\s+[^)\]\}]+[\)\]\}]', '', t).strip()
    t_no_feat = re.sub(r'(?i)\s+(?:feat\.?|ft\.?|featuring|with)\s+.+$', '', t_no_feat).strip()
    if t_no_feat and t_no_feat not in candidates:
        candidates.append(t_no_feat)

    # 2. Strip remaster, live, edit, bonus tags
    noise_pattern = r'(?i)\s*[\(\[\{](?:remaster(?:ed)?(?:\s*\d+)?|live(?:\s+at\s+[^)\]\}]+)?|radio\s+edit|bonus\s+track|deluxe(?:\s+edition)?|anniversary(?:\s+edition)?|album\s+version|original\s+version|extended(?:\s+mix)?|club\s+mix|mono|stereo|explicit|clean|intro|outro)[\)\]\}]'
    t_no_noise = re.sub(noise_pattern, '', t_no_feat).strip()

    dash_noise = r'(?i)\s*-\s*(?:remaster(?:ed)?(?:\s*\d+)?|live(?:\s+at\s+[^-\n]+)?|radio\s+edit|bonus\s+track|deluxe(?:\s+edition)?|from\s+[^-\n]+|ost|original\s+soundtrack).*$'
    t_no_noise = re.sub(dash_noise, '', t_no_noise).strip()
    if t_no_noise and t_no_noise not in candidates:
        candidates.append(t_no_noise)

    # 3. Strip any trailing - ... or ( ... ) if leaves a reasonable title
    t_simple = re.sub(r'\s*-\s*.*$', '', t_no_noise).strip()
    t_simple = re.sub(r'\s*[\(\[\{].*?[\)\]\}]', '', t_simple).strip()
    if t_simple and t_simple not in candidates and len(t_simple) >= 2:
        candidates.append(t_simple)

    return candidates


def clean_artist(artist: str) -> list[str]:
    """
    Generate cleaned candidate artists (e.g. separating composite artists
    'Artist A, Artist B' into primary artist 'Artist A').
    """
    candidates = []
    a = artist.strip()
    if a:
        candidates.append(a)

    # Extract primary artist (before comma, &, feat, ft, /, with, x)
    primary = re.split(r'(?i)\s*(?:,|\/|&|\bfeat\.?|\bft\.?|\bwith\b|\bx\b|\bvs\.?)\s*', a)[0].strip()
    if primary and primary not in candidates:
        candidates.append(primary)

    return candidates


def smart_fallback_search(title: str, artist: str, duration: float = 0.0) -> LyricsResult:
    """
    Perform an automated multi-tier search for title and author/artist,
    simulating what a user would do manually when lyrics aren't found directly.
    
    1. Strips metadata noise from title and decomposes multi-artist tags.
    2. Runs targeted and broad queries against LRCLIB.
    3. Scores and ranks candidates by synced status, duration match, and name similarity.
    """
    session = _get_session()
    titles = clean_title(title)
    artists = clean_artist(artist)

    all_results = []
    seen_ids = set()

    # Step 1: Search using clean title + clean artist
    for t in titles:
        for a in artists:
            try:
                r = session.get(f"{API_BASE}/search", params={"track_name": t, "artist_name": a}, timeout=REQUEST_TIMEOUT)
                if r.status_code == 200:
                    for item in r.json():
                        if item.get("id") and item["id"] not in seen_ids:
                            seen_ids.add(item["id"])
                            all_results.append(item)
            except Exception:
                pass
            if any(x.get("syncedLyrics") for x in all_results):
                break
        if any(x.get("syncedLyrics") for x in all_results):
            break

    # Step 2: Try general query 'q={clean_title} {primary_artist}'
    if not any(x.get("syncedLyrics") for x in all_results):
        q = f"{titles[-1]} {artists[-1]}".strip()
        try:
            r = session.get(f"{API_BASE}/search", params={"q": q}, timeout=REQUEST_TIMEOUT)
            if r.status_code == 200:
                for item in r.json():
                    if item.get("id") and item["id"] not in seen_ids:
                        seen_ids.add(item["id"])
                        all_results.append(item)
        except Exception:
            pass

    # Step 3: If still nothing, try just the clean title
    if not any(x.get("syncedLyrics") for x in all_results) and len(titles) > 1:
        try:
            r = session.get(f"{API_BASE}/search", params={"track_name": titles[-1]}, timeout=REQUEST_TIMEOUT)
            if r.status_code == 200:
                for item in r.json():
                    if item.get("id") and item["id"] not in seen_ids:
                        seen_ids.add(item["id"])
                        all_results.append(item)
        except Exception:
            pass

    # Step 4: Rank candidates
    best_item = None
    best_score = -1

    for item in all_results:
        has_synced = bool(item.get("syncedLyrics"))
        has_plain = bool(item.get("plainLyrics"))
        if not (has_synced or has_plain):
            continue

        score = 50 if has_synced else 10

        item_dur = item.get("duration", 0)
        if duration > 0 and item_dur > 0:
            diff = abs(item_dur - duration)
            if diff < 3:
                score += 35
            elif diff < 6:
                score += 20
            elif diff < 15:
                score += 10
            elif diff > 45:
                score -= 30

        cand_title = item.get("trackName", "").lower()
        for t in titles:
            tl = t.lower()
            if tl == cand_title:
                score += 25
                break
            elif tl in cand_title or cand_title in tl:
                score += 15
                break

        cand_artist = item.get("artistName", "").lower()
        for a in artists:
            al = a.lower()
            if al == cand_artist:
                score += 20
                break
            elif al in cand_artist or cand_artist in al:
                score += 10
                break

        if score > best_score:
            best_score = score
            best_item = item

    res = LyricsResult()
    res.title = title
    res.artist = artist
    res.duration = duration

    if best_item and best_score >= 35:
        res.title = best_item.get("trackName", title)
        res.artist = best_item.get("artistName", artist)
        res.album = best_item.get("albumName", "")
        res.duration = best_item.get("duration", duration)

        if best_item.get("syncedLyrics"):
            res.synced_lyrics = best_item["syncedLyrics"]
            res.is_synced = True
            res.found = True
        elif best_item.get("plainLyrics"):
            res.plain_lyrics = best_item["plainLyrics"]
            res.is_synced = False
            res.found = True
    else:
        res.error = "No lyrics found after smart search"

    return res


# ──────────────────────────────────────────────────────────────
# Translation & Romanization Engine
# ──────────────────────────────────────────────────────────────

def _process_translation(result: LyricsResult):
    """Romanize lyrics if needed, mapping original text to romanized text (Romaji, Pinyin, etc.)."""
    try:
        from settings import SettingsManager
        settings = SettingsManager()
        translation_enabled = settings.get("translation_enabled", True)
    except Exception:
        translation_enabled = True

    if not (result.found and translation_enabled):
        return

    lines_to_translate = []
    from lrc_parser import parse_lrc, parse_plain_lyrics
    
    if result.is_synced and result.synced_lyrics:
        parsed = parse_lrc(result.synced_lyrics)
        lines_to_translate = [line.text for line in parsed if line.text.strip()]
    elif result.plain_lyrics:
        parsed = parse_plain_lyrics(result.plain_lyrics)
        lines_to_translate = [line.text for line in parsed if line.text.strip()]
        
    if lines_to_translate:
        unique_lines = list(set([l.strip() for l in lines_to_translate if l.strip()]))
        if not unique_lines:
            return

        session = _get_session()
        translations_map = {}
        detected_languages = []

        def fetch_line(text):
            try:
                for client in ("dict-chrome-ex", "gtx"):
                    r = session.get(
                        "https://translate.googleapis.com/translate_a/single",
                        params={
                            "client": client,
                            "sl": "auto",
                            "tl": "en",
                            "dt": "rm",
                            "q": text,
                        },
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                        timeout=5,
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if data and data[0] and len(data[0]) > 0:
                            last_elem = data[0][-1]
                            if len(last_elem) > 3 and last_elem[3]:
                                return text, last_elem[3].strip(), data[2]
                return text, None, "en"
            except Exception:
                return text, None, "en"

        with concurrent.futures.ThreadPoolExecutor(max_workers=15) as executor:
            futures = [executor.submit(fetch_line, line) for line in unique_lines]
            for future in concurrent.futures.as_completed(futures):
                orig, translit, lang = future.result()
                if lang and lang != "en" and lang != "error":
                    detected_languages.append(lang)
                if translit and orig.lower().strip() != translit.lower().strip():
                    translations_map[orig] = translit

        if detected_languages:
            from collections import Counter
            result.source_lang = Counter(detected_languages).most_common(1)[0][0]
        else:
            result.source_lang = "en"

        if result.source_lang != "en":
            result.translations = translations_map


# ──────────────────────────────────────────────────────────────
# QThread Worker & High-level Fetcher
# ──────────────────────────────────────────────────────────────

class LyricsFetchWorker(QObject):
    """
    Background worker that fetches lyrics without blocking the UI.
    """
    completed = pyqtSignal(int, str, object)

    def __init__(self):
        super().__init__()
        self._cache: dict[str, LyricsResult] = {}

    def _cache_key(self, title: str, artist: str) -> str:
        return f"{title.lower().strip()}|{artist.lower().strip()}"

    @pyqtSlot(int, str, str, str, float)
    def fetch(self, generation: int, title: str, artist: str, album: str = "", duration: float = 0.0):
        key = self._cache_key(title, artist)

        if key in self._cache:
            self.completed.emit(generation, key, self._cache[key])
            return

        if artist:
            result = get_lyrics_by_signature(title, artist, album, duration)
        else:
            result = search_lyrics(title, artist)

        # Smart fallback if direct lookup failed or only found unsynced lyrics
        if not (result and result.found and result.is_synced):
            fallback = smart_fallback_search(title, artist, duration)
            if fallback and fallback.found:
                if result is None or not result.found or fallback.is_synced:
                    result = fallback

        if result and result.found:
            _process_translation(result)

        self.completed.emit(generation, key, result)

    def clear_cache(self):
        self._cache.clear()


class LyricsFetcher(QObject):
    """
    High-level lyrics fetcher that manages worker threads and ensures non-blocking fetches.
    """
    lyrics_ready = pyqtSignal(object)     # Forwards LyricsResult
    error_occurred = pyqtSignal(str)      # Forwards error message

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = LyricsFetchWorker()
        self._thread = QThread()
        self._worker.moveToThread(self._thread)

        self._generation = 0
        self._worker.completed.connect(self._on_completed)
        self._thread.start()

    def invalidate_requests(self):
        self._generation += 1

    @pyqtSlot(int, str, object)
    def _on_completed(self, generation, key, result):
        # Check on the Qt thread before updating either the cache or the UI.
        if generation != self._generation:
            return
        if result is not None:
            self._worker._cache[key] = result
        if result and result.found:
            self.lyrics_ready.emit(result)
        else:
            self.error_occurred.emit((result and result.error) or "No lyrics found")

    def fetch_lyrics(self, title: str, artist: str = "", album: str = "", duration: float = 0.0):
        from PyQt6.QtCore import QMetaObject, Qt, Q_ARG
        self.invalidate_requests()
        QMetaObject.invokeMethod(
            self._worker,
            "fetch",
            Qt.ConnectionType.QueuedConnection,
            Q_ARG(int, self._generation),
            Q_ARG(str, title),
            Q_ARG(str, artist),
            Q_ARG(str, album),
            Q_ARG(float, float(duration)),
        )

    def fetch_lyrics_direct(self, title: str, artist: str = "", album: str = "", duration: float = 0.0):
        """
        Runs a parallel multi-tiered fetch in a background thread.
        """
        import threading

        self.invalidate_requests()
        generation = self._generation
        key = self._worker._cache_key(title, artist)
        cached = self._worker._cache.get(key)

        def _do_fetch():
            if cached is not None:
                self._worker.completed.emit(generation, key, cached)
                return

            result = None
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                futures = []
                if artist:
                    futures.append(executor.submit(get_lyrics_by_signature, title, artist, album, duration))
                futures.append(executor.submit(search_lyrics, title, artist))

                for future in concurrent.futures.as_completed(futures):
                    res = future.result()
                    if res and res.found and res.is_synced:
                        result = res
                        break
                    elif res and res.found and result is None:
                        result = res

            # If not found or only unsynced, run smart fallback
            if not (result and result.found and result.is_synced):
                fallback = smart_fallback_search(title, artist, duration)
                if fallback and fallback.found:
                    if result is None or not result.found or fallback.is_synced:
                        result = fallback

            if result is None:
                result = search_lyrics(title, artist)

            if result.found:
                _process_translation(result)

            self._worker.completed.emit(generation, key, result)

        thread = threading.Thread(target=_do_fetch, daemon=True)
        thread.start()

    def clear_cache(self):
        self.invalidate_requests()
        self._worker.clear_cache()

    def cleanup(self):
        self.invalidate_requests()
        self._thread.quit()
        self._thread.wait(3000)
