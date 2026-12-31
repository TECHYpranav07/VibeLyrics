import os
import time
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication
import requests

import lyrics_fetcher as lf


def response(data=None, status=200):
    reply = Mock(status_code=status)
    reply.json.return_value = data
    return reply


def song(**kwargs):
    return dict({"trackName": "Song", "artistName": "Band", "duration": 120,
                 "syncedLyrics": "[00:01]text"}, **kwargs)


class FetchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        http = patch("requests.Session.get")
        self.get = http.start()
        self.addCleanup(http.stop)
        self.fetcher = lf.LyricsFetcher()
        self.addCleanup(self.fetcher.cleanup)

    def resolve(self, enabled=False):
        return lf.resolve_lyrics("Song", "Band", "Album", 120, enabled)

    def test_ranking(self):
        synced = song(trackName="Song (Official Music Video)", artistName="Band feat. DJ")
        plain = song(syncedLyrics=None, plainLyrics="text")
        candidates = [song(artistName="Other"), song(duration=136), plain,
                      song(duration=104), song(duration=130), synced]
        self.assertEqual(lf.rank_candidates(candidates, "Song - 2024 Remaster", "Band", 120),
                         [synced, song(duration=130), plain])

    def test_signature_priority(self):
        self.get.return_value = response(song())
        result = self.resolve()
        self.assertTrue(result.is_synced)
        self.assertEqual(result.provider, "lrclib")
        self.assertGreater(result.match_score, 0)
        self.get.assert_called_once()
        self.assertTrue(self.get.call_args.args[0].endswith("/get"))

    def test_empty_metadata(self):
        self.get.return_value = response([])
        self.assertFalse(lf.resolve_lyrics("", "", "", 0).found)
        self.assertFalse(lf.resolve_lyrics("Song", "", "", 0).found)
        self.assertFalse(lf.smart_fallback_search("", "").found)

    def test_errors(self):
        bad = response()
        bad.json.side_effect = ValueError()
        for value, expected in ((requests.Timeout(), "timeout"),
                                (requests.ConnectionError(), "network"),
                                (response(status=429), "network"),
                                (response(status=404), "not_found"),
                                (response(song(instrumental=True, syncedLyrics=None)), "instrumental"),
                                (bad, "network")):
            with self.subTest(expected=expected):
                self.get.side_effect = lambda *a, **k: value
                if isinstance(value, Exception):
                    self.get.side_effect = value
                self.assertEqual(self.resolve().error_kind, expected)

    def test_budgets_and_opt_in(self):
        self.get.return_value = response(status=404)
        self.resolve()
        self.assertLessEqual(self.get.call_count, 4)
        self.assertTrue(all("lrclib.net" in c.args[0] for c in self.get.call_args_list))
        self.get.reset_mock()
        def lookup(url, **kwargs):
            if "lrclib" in url:
                return response(status=404)
            if "search" in url:
                return response({"result": {"songs": [{"name": "Song", "artists": [{"name": "Band"}],
                                                       "duration": 120000, "id": 3}]}})
            return response({"lrc": {"lyric": "[00:01]hi"}})
        self.get.side_effect = lookup
        result = lf.resolve_lyrics("Song (Live)", "Band", "", 120, True)
        self.assertEqual(result.provider, "netease")
        calls = self.get.call_args_list
        self.assertLessEqual(len(calls), 6)
        self.assertEqual(sum("163.com" in c.args[0] for c in calls), 2)
        for call in calls:
            self.assertTrue(call.args[0].startswith("https://"))
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertTrue(.5 <= call.kwargs["timeout"] <= 8)

    def test_secondary_validation(self):
        for artist, duration, lyric in (("Other", 120000, "[00:00]x"),
                                        ("Band", 140000, "[00:00]x"), ("Band", 120000, "bad")):
            entry = {"name": "Song", "artists": [{"name": artist}], "duration": duration, "id": 1}
            self.get.side_effect = [response({"result": {"songs": [entry]}}),
                                    response({"lrc": {"lyric": lyric}})]
            self.assertFalse(lf.fetch_secondary("Song", "Band", 120, time.monotonic() + 8).found)

    def test_plain_preserved(self):
        self.get.side_effect = [
            response(song(syncedLyrics=None, plainLyrics="plain")),
            response([]),
            response([]),
            requests.Timeout(),
        ]
        self.assertEqual(self.resolve(True).plain_lyrics, "plain")
        self.assertIn("163.com", self.get.call_args.args[0])

    def test_cleaned_title_variant_scoring(self):
        long_title = "Hello - From The Original Motion Picture Soundtrack"
        candidates = [song(trackName="Hello", artistName="Band", duration=120)]
        ranked = lf.rank_candidates(candidates, long_title, "Band", 120)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["trackName"], "Hello")

    def test_plain_signature_continues_to_synced_search(self):
        self.get.side_effect = [
            response(song(syncedLyrics=None, plainLyrics="plain")),
            response([song(syncedLyrics="[00:01]synced", plainLyrics="plain")]),
        ]
        result = self.resolve(False)
        self.assertTrue(result.is_synced)
        self.assertEqual(result.synced_lyrics, "[00:01]synced")

    def test_partial_preserved_on_deadline_expire(self):
        f = self.fetcher
        ready, err = Mock(), Mock()
        f.lyrics_ready.connect(ready)
        f.error_occurred.connect(err)
        partial = lf.LyricsResult()
        partial.found = True
        partial.plain_lyrics = "fallback line"
        f._active_partial = [partial]
        f._expire()
        ready.assert_called_once_with(partial)
        err.assert_not_called()

    def test_secondary_toggle_invalidates_inflight(self):
        f = self.fetcher
        gen_before = f._generation
        f.set_secondary_provider_enabled(True)
        self.assertGreater(f._generation, gen_before)
        f._on_completed(gen_before, ("k", "", "", 0), lf._failure("not_found"))
        self.assertFalse(f._miss_cache)

    def test_deadline(self):
        with patch.object(lf.time, "monotonic", return_value=10):
            self.get.return_value = response(song())
            lf.resolve_lyrics("Song", "Band", "", 120, deadline=11)
            self.assertEqual(self.get.call_args.kwargs["timeout"], 1)
            self.assertEqual(lf.resolve_lyrics("Song", "Band", "", 120, deadline=10.4).error_kind,
                             "timeout")
            self.get.assert_called_once()

    @patch("lyrics_fetcher.threading.Thread")
    def test_lru_retry_and_generation(self, thread):
        f = self.fetcher
        ready = Mock()
        f.lyrics_ready.connect(ready)
        result = lf.LyricsResult()
        result.found = True
        for i in range(128):
            f._on_completed(0, (str(i), "", "", 120), result)
        f.fetch_lyrics_direct("0", duration=121)
        thread.assert_not_called()
        f._on_completed(1, ("128", "", "", 120), result)
        self.assertEqual(len(f._cache), 128)
        self.assertNotIn(("1", "", "", 120), f._cache)
        f.fetch_lyrics("0", duration=120, bypass_cache=True)
        thread.assert_called_once()
        ready.reset_mock()
        f._on_completed(1, "stale", result)
        ready.assert_not_called()
        self.assertNotIn("stale", f._cache)

    @patch("lyrics_fetcher.threading.Thread")
    def test_miss_ttl(self, thread):
        f = self.fetcher
        key = ("song", "", "", 0)
        for kind in ("network", "timeout"):
            f._on_completed(0, key, lf._failure(kind))
            self.assertFalse(f._miss_cache or f._cache)
        with patch.object(lf.time, "monotonic", return_value=100) as now:
            f._on_completed(0, key, lf._failure("not_found"))
            now.return_value = 159
            f.fetch_lyrics("Song")
            thread.assert_not_called()
            now.return_value = 160
            f.fetch_lyrics("Song")
            thread.assert_called_once()
            f._on_completed(2, key, lf._failure("instrumental"))
            f.fetch_lyrics("Song", bypass_cache=True)
            self.assertEqual(thread.call_count, 2)
