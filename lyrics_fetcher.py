"""Bounded lyrics lookups and independent, opt-in line romanization."""

import concurrent.futures
from collections import OrderedDict
from difflib import SequenceMatcher
import math
import re
import threading
import time

import requests
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal, pyqtSlot

from lrc_parser import parse_lrc

API_BASE = "https://lrclib.net/api"
USER_AGENT = "VibeLyrics/1.0 (https://github.com/vibelyrics)"
ERRORS = {
    "timeout": "Request timed out",
    "network": "Network or provider unavailable",
    "instrumental": "Instrumental track",
    "not_found": "No matching lyrics",
}


class LyricsResult:
    """Holds the result of a lyrics fetch operation."""

    def __init__(self):
        self.provider: str = ""
        self.match_score: float = 0.0
        self.error_kind: str = ""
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


def _failure(kind, title="", artist="", provider=""):
    result = LyricsResult()
    result.title, result.artist, result.provider = title, artist, provider
    result.error_kind, result.error = kind, ERRORS[kind]
    return result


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


def _normalize(value):
    value = re.sub(
        r"(?i)\s*[(\[][^)\]]*\b(?:remaster(?:ed)?|official|video|lyrics?|audio|feat|ft)\b[^)\]]*[)\]]"
        r"|\s+(?:[-–—|]\s*)?(?:\d{4}\s+)?(?:remaster(?:ed)?|official|video|lyrics?|audio|feat|ft|featuring)\b.*$",
        "", value or "")
    return " ".join(re.findall(r"\w+", value.casefold()))


def _score(item, title, artist, duration):
    raw_name = item.get("trackName") or ""
    raw_title = title or ""
    name_variants = [_normalize(v) for v in clean_title(raw_name)] or [_normalize(raw_name)]
    target_variants = [_normalize(v) for v in clean_title(raw_title)] or [_normalize(raw_title)]
    name_variants = [v for v in name_variants if v]
    target_variants = [v for v in target_variants if v]
    if target_variants and name_variants:
        similarity = max(
            SequenceMatcher(None, t, n).ratio()
            for t in target_variants
            for n in name_variants
        )
        if similarity < .6:
            return None
    else:
        similarity = 0
    actual = _normalize(item.get("artistName"))
    wanted = _normalize(artist)
    artist_score = 0
    if wanted and actual:
        if actual == wanted:
            artist_score = 30
        elif _normalize(clean_artist(artist)[-1]) == _normalize(clean_artist(item["artistName"])[-1]):
            artist_score = 20
        else:
            return None
    seconds = float(item.get("duration") or 0)
    if not math.isfinite(seconds) or seconds < 0:
        return None
    closeness = 0
    if duration > 0 and seconds:
        delta = abs(duration - seconds)
        if delta > 15:
            return None
        closeness = 15 - delta
    return 50 * similarity + artist_score + closeness


def rank_candidates(candidates, title, artist, duration):
    """Return matching records in descending preference, preserving input on ties."""
    ranked = []
    for item in candidates:
        score = _score(item, title, artist, duration)
        if score is None:
            continue
        synced = bool(parse_lrc(item.get("syncedLyrics") or ""))
        plain = bool((item.get("plainLyrics") or "").strip())
        if synced or plain or item.get("instrumental") is True:
            ranked.append(((synced, plain, score), item))
    return [item for _, item in sorted(ranked, key=lambda pair: pair[0], reverse=True)]


def _result(item, title, artist, album, duration, provider):
    if item.get("instrumental") is True:
        return _failure("instrumental", title, artist, provider)
    result = LyricsResult()
    result.title = item.get("trackName") or title
    result.artist = item.get("artistName") or artist
    result.album = item.get("albumName") or album
    result.duration = float(item.get("duration") or duration)
    result.provider = provider
    result.match_score = _score(item, title, artist, duration)
    result.synced_lyrics = (item.get("syncedLyrics") or "").strip()
    result.plain_lyrics = (item.get("plainLyrics") or "").strip()
    result.is_synced = bool(parse_lrc(result.synced_lyrics))
    result.found = True
    return result


def _get_session():
    # A fresh session prevents cookies or .netrc credentials crossing requests.
    session = requests.Session()
    session.trust_env = False
    return session


def _request(url, params, deadline, state, provider):
    remaining = deadline - time.monotonic()
    if remaining < .5 or state.get(provider, 0) >= (4 if provider == "lrclib" else 2):
        raise requests.Timeout()
    state[provider] = state.get(provider, 0) + 1
    response = _get_session().get(
        url, params=params, headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=min(remaining, 5), allow_redirects=False)
    if time.monotonic() >= deadline or response.status_code in (408, 504):
        raise requests.Timeout()
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        raise requests.ConnectionError()
    data = response.json()
    if not isinstance(data, (dict, list)):
        raise ValueError("Unexpected provider response")
    return data


_PROVIDER_ERRORS = (requests.RequestException, ValueError, TypeError, KeyError, AttributeError, OverflowError)


def fetch_lrclib(title, artist, album, duration, deadline, request_state=None, partial_holder=None):
    state = {} if request_state is None else request_state
    miss = _failure("not_found", title, artist, "lrclib")
    if not title.strip():
        return miss
    params = {"track_name": title}
    if artist:
        params["artist_name"] = artist
    best = None
    try:
        if artist and not state.get("search_only"):
            signature = params.copy()
            if album:
                signature["album_name"] = album
            if duration > 0:
                signature["duration"] = int(duration)
            item = _request(API_BASE + "/get", signature, deadline, state, "lrclib")
            if item is not None:
                if not isinstance(item, dict) or not item:
                    raise ValueError()
                if rank_candidates([item], title, artist, duration):
                    sig_result = _result(item, title, artist, album, duration, "lrclib")
                    if sig_result.is_synced or sig_result.error_kind == "instrumental":
                        return sig_result
                    best = sig_result
                    if partial_holder is not None:
                        partial_holder[0] = best

        simple = clean_title(title)[-1]
        primary = (clean_artist(artist) or [""])[-1]
        cleaned = {"track_name": simple}
        if primary:
            cleaned["artist_name"] = primary
        queries = [params]
        if cleaned != params:
            queries.append(cleaned)
        queries.append({"q": f"{simple} {primary}".strip()})
        candidates = []
        for query in queries:
            data = _request(API_BASE + "/search", query, deadline, state, "lrclib")
            if data is None:
                continue
            if not isinstance(data, list):
                raise ValueError()
            candidates.extend(data)
            ranked = rank_candidates(candidates, title, artist, duration)
            if ranked:
                candidate_best = _result(ranked[0], title, artist, album, duration, "lrclib")
                if best is None or candidate_best.is_synced or candidate_best.error_kind == "instrumental":
                    best = candidate_best
                    if partial_holder is not None:
                        partial_holder[0] = best
                if best.is_synced or best.error_kind == "instrumental":
                    return best
    except requests.Timeout:
        return best or _failure("timeout", title, artist, "lrclib")
    except _PROVIDER_ERRORS:
        return best or _failure("network", title, artist, "lrclib")
    return best or miss


def fetch_secondary(title, artist, duration, deadline, request_state=None):
    state = {} if request_state is None else request_state
    miss = _failure("not_found", title, artist, "netease")
    if not title.strip():
        return miss
    try:
        data = _request("https://music.163.com/api/search/get/web",
                        {"s": f"{title} {artist}".strip(), "type": 1, "limit": 10},
                        deadline, state, "netease")
        if data is None:
            return miss
        if data.get("code", 200) != 200:
            raise ValueError()
        matches = []
        for song in data["result"].get("songs", []):
            item = {"trackName": song["name"],
                    "artistName": ", ".join(a["name"] for a in song["artists"]),
                    "duration": song["duration"] / 1000}
            if not item["artistName"] and artist:
                continue
            score = _score(item, title, artist, duration)
            if score is not None:
                matches.append((score, song["id"], item))
        if not matches:
            return miss
        _, song_id, item = max(matches, key=lambda match: match[0])
        data = _request("https://music.163.com/api/song/lyric",
                        {"id": song_id, "lv": -1, "kv": -1, "tv": -1},
                        deadline, state, "netease")
        if data is None:
            return miss
        if data.get("code", 200) != 200:
            raise ValueError()
        if data.get("nolyric") is True:
            return _failure("instrumental", title, artist, "netease")
        item["syncedLyrics"] = data.get("lrc", {}).get("lyric", "")
        if parse_lrc(item["syncedLyrics"]):
            return _result(item, title, artist, "", duration, "netease")
    except requests.Timeout:
        return _failure("timeout", title, artist, "netease")
    except _PROVIDER_ERRORS:
        return _failure("network", title, artist, "netease")
    return miss


def resolve_lyrics(title, artist, album, duration, secondary_enabled=False, deadline=None,
                   partial_holder=None):
    if deadline is None:
        deadline = time.monotonic() + 8
    state = {}
    primary = fetch_lrclib(title, artist, album, duration, deadline, state, partial_holder)
    if secondary_enabled and not primary.is_synced and primary.error_kind in ("", "not_found"):
        secondary = fetch_secondary(title, artist, duration, deadline, state)
        if secondary.found or not primary.found:
            return secondary
    return primary


def search_lyrics(title: str, artist: str = "") -> LyricsResult:
    return smart_fallback_search(title, artist)


def smart_fallback_search(title: str, artist: str, duration: float = 0.0) -> LyricsResult:
    return fetch_lrclib(title, artist, "", duration, time.monotonic() + 8, {"search_only": True})


def get_lyrics_by_signature(title: str, artist: str, album: str = "", duration: float = 0.0) -> LyricsResult:
    return resolve_lyrics(title, artist, album, duration)


_LINE_ERRORS = _PROVIDER_ERRORS + (IndexError,)
_SCRIPT = re.compile(
    r"[\u0400-\u052f\u0600-\u06ff\u0750-\u077f\u0900-\u097f\u1100-\u11ff"
    r"\u3040-\u30ff\u3130-\u318f\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff\uff66-\uff9f]"
)


def has_non_latin_script(text: str) -> bool:
    return bool(_SCRIPT.search(text))


def _remember(cache, key, value, limit):
    cache.pop(key, None)
    cache[key] = value
    if len(cache) > limit:
        del cache[next(iter(cache))]


def romanize_lines(lines: list[str], cache=None, max_workers: int = 4, should_cancel=None) -> dict[str, str]:
    cancelled = should_cancel or (lambda: False)
    results, missing = {}, []
    for line in dict.fromkeys(lines):
        if not has_non_latin_script(line):
            continue
        if cache is not None and line in cache:
            results[line] = cache[line]
            _remember(cache, line, results[line], 512)
        else:
            missing.append(line)

    def convert(line):
        try:
            for client in ("dict-chrome-ex", "gtx"):
                if cancelled():
                    return None
                response = _get_session().get(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": client, "sl": "auto", "tl": "en", "dt": "rm", "q": line},
                    timeout=5, allow_redirects=False)
                if response.status_code != 200:
                    continue
                parts = response.json()[0][-1]
                if len(parts) > 3 and parts[3]:
                    return parts[3].strip()
        except _LINE_ERRORS:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        for line, value in zip(missing, pool.map(convert, missing)):
            if cancelled():
                return {}
            if value and value.casefold() != line.casefold():
                results[line] = value
                if cache is not None:
                    _remember(cache, line, value, 512)
    return results


class LyricsFetchWorker(QObject):
    completed = pyqtSignal(int, object, object)

    @staticmethod
    def _cache_key(title, artist, album="", duration=0.0):
        return (_normalize(title), _normalize(artist), _normalize(album), round(duration / 5) * 5)

    def fetch(self, generation, title, artist, album="", duration=0.0, secondary=False, deadline=None,
              partial_holder=None):
        key = self._cache_key(title, artist, album, duration)
        result = resolve_lyrics(title, artist, album, duration, secondary, deadline, partial_holder)
        self.completed.emit(generation, key, result)


class LyricsFetcher(QObject):
    """Only controller slots access the caches. Workers receive immutable request data."""
    lyrics_ready = pyqtSignal(object)
    error_occurred = pyqtSignal(str)
    romanization_ready = pyqtSignal(dict)
    _converted = pyqtSignal(int, int, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = LyricsFetchWorker()
        self._worker.completed.connect(self._on_completed)
        self._converted.connect(self._on_converted)
        self._cache = OrderedDict()
        self._miss_cache = OrderedDict()
        self._roman_cache = OrderedDict()
        self._generation = self._roman_generation = 0
        self._secondary = False
        self._roman_enabled = True
        self._active_partial = None
        self.last_error_kind = ""
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._expire)

    def set_secondary_provider_enabled(self, enabled: bool):
        if self._secondary != enabled:
            self._secondary = enabled
            self.invalidate_requests()
            self._miss_cache.clear()
            for key, result in list(self._cache.items()):
                if not result.is_synced or result.provider == "netease":
                    del self._cache[key]

    def set_romanization_enabled(self, enabled: bool):
        self._roman_enabled = enabled
        if not enabled:
            self._roman_generation += 1

    def invalidate_requests(self):
        self._timer.stop()
        self._active_partial = None
        self._generation += 1
        self._roman_generation += 1

    def _expire(self):
        partial = self._active_partial[0] if self._active_partial else None
        self.invalidate_requests()
        if partial is not None and partial.found:
            self._deliver(partial)
        else:
            self._deliver(_failure("timeout"))

    def _deliver(self, result):
        self.last_error_kind = result.error_kind
        if result.found:
            self.lyrics_ready.emit(result)
        else:
            self.error_occurred.emit(result.error)

    @pyqtSlot(int, object, object)
    def _on_completed(self, generation, key, result):
        if generation != self._generation:
            return
        self._timer.stop()
        if result.found:
            _remember(self._cache, key, result, 128)
        elif result.error_kind in ("not_found", "instrumental"):
            _remember(self._miss_cache, key, (time.monotonic() + 60, result), 128)
        self._deliver(result)

    def fetch_lyrics(self, title: str, artist: str = "", album: str = "", duration: float = 0.0,
                     bypass_cache: bool = False):
        self.invalidate_requests()
        key = self._worker._cache_key(title, artist, album, duration)
        if bypass_cache:
            self._cache.pop(key, None)
            self._miss_cache.pop(key, None)
        if key in self._cache:
            self._cache.move_to_end(key)
            self._deliver(self._cache[key])
            return
        if key in self._miss_cache:
            expires, result = self._miss_cache[key]
            if time.monotonic() < expires:
                self._deliver(result)
                return
            del self._miss_cache[key]
        deadline = time.monotonic() + 8
        partial_holder = [None]
        self._active_partial = partial_holder
        self._timer.start(8000)
        threading.Thread(target=self._worker.fetch, daemon=True,
                         args=(self._generation, title, artist, album, duration,
                               self._secondary, deadline, partial_holder)).start()

    def fetch_lyrics_direct(self, title: str, artist: str = "", album: str = "", duration: float = 0.0,
                            bypass_cache: bool = False):
        self.fetch_lyrics(title, artist, album, duration, bypass_cache)

    def request_romanization(self, lines: list[str], generation: int | None = None):
        if generation is None:
            generation = self._generation
        if not self._roman_enabled or generation != self._generation:
            return
        self._roman_generation += 1
        token = self._roman_generation
        cached, missing = {}, []
        for line in dict.fromkeys(lines):
            if line in self._roman_cache:
                self._roman_cache.move_to_end(line)
                cached[line] = self._roman_cache[line]
            elif has_non_latin_script(line):
                missing.append(line)
        if cached:
            self.romanization_ready.emit(cached)
        if not missing:
            return

        def run():
            def cancelled():
                return token != self._roman_generation
            translations = romanize_lines(missing, should_cancel=cancelled)
            if translations and not cancelled():
                self._converted.emit(generation, token, translations)

        threading.Thread(target=run, daemon=True).start()

    @pyqtSlot(int, int, dict)
    def _on_converted(self, generation, token, translations):
        if generation != self._generation or token != self._roman_generation:
            return
        for line, value in translations.items():
            _remember(self._roman_cache, line, value, 512)
        self.romanization_ready.emit(translations)

    def clear_cache(self):
        self.invalidate_requests()
        self._cache.clear()
        self._miss_cache.clear()

    def cleanup(self):
        self.invalidate_requests()
