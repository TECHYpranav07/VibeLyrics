import os
import threading
import time
import unittest
from collections import OrderedDict
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication
import requests

import lyrics_fetcher as lf


class RomanizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        http = patch("requests.Session.get")
        self.get = http.start()
        self.addCleanup(http.stop)
        self.fetcher = lf.LyricsFetcher()
        self.addCleanup(self.fetcher.cleanup)

    def wait_for(self, condition):
        until = time.monotonic() + 3
        while not condition() and time.monotonic() < until:
            self.app.processEvents()
            time.sleep(.005)
        self.assertTrue(condition())

    def test_scripts(self):
        for text in ("かな", "カナ", "한글", "हिन्दी", "عربي", "Привет", "中文"):
            self.assertTrue(lf.has_non_latin_script(text))
        self.assertFalse(lf.has_non_latin_script("Café 123!"))
        self.assertEqual(lf.romanize_lines(["Hello", "café"]), {})
        self.get.assert_not_called()

    def test_disabled(self):
        self.fetcher.set_romanization_enabled(False)
        with patch("lyrics_fetcher.threading.Thread") as thread:
            self.fetcher.request_romanization(["中文"])
            thread.assert_not_called()
        self.get.assert_not_called()

    def test_partial_and_cache(self):
        def answer(url, params, **kwargs):
            if params["q"] == "你好":
                raise requests.Timeout()
            result = Mock(status_code=200)
            result.json.return_value = [[[None, None, None, "kana"]]]
            return result
        self.get.side_effect = answer
        cache = OrderedDict()
        self.assertEqual(lf.romanize_lines(["Hello", "かな", "かな", "你好"], cache), {"かな": "kana"})
        self.assertEqual(lf.romanize_lines(["かな"], cache), {"かな": "kana"})
        self.assertEqual(self.get.call_count, 2)

    def test_romanization_falls_back_to_gtx_on_non_200(self):
        first = Mock(status_code=429)
        second = Mock(status_code=200)
        second.json.return_value = [[[None, None, None, "kana"]]]
        self.get.side_effect = [first, second]
        self.assertEqual(lf.romanize_lines(["かな"]), {"かな": "kana"})
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(self.get.call_args_list[0].kwargs["params"]["client"], "dict-chrome-ex")
        self.assertEqual(self.get.call_args_list[1].kwargs["params"]["client"], "gtx")

    def test_two_async_stages(self):
        events = []
        self.fetcher.lyrics_ready.connect(lambda result: events.append(result.synced_lyrics))
        self.fetcher.romanization_ready.connect(events.append)
        primary, converted = Mock(status_code=200), Mock(status_code=200)
        primary.json.return_value = {"syncedLyrics": "[00:01]かな"}
        converted.json.return_value = [[[None, None, None, "kana"]]]
        self.get.side_effect = [primary, converted]
        self.fetcher.fetch_lyrics_direct("Song", "Band")
        self.wait_for(lambda: len(events) == 1)
        self.assertEqual(events, ["[00:01]かな"])
        self.get.assert_called_once()
        self.fetcher.request_romanization(["かな"])
        self.wait_for(lambda: len(events) == 2)
        self.assertEqual(events[1], {"かな": "kana"})
        self.fetcher.request_romanization(["かな"])
        self.assertEqual(len(events), 3)
        self.assertEqual(self.get.call_count, 2)

    def test_stale_responses(self):
        ready = Mock()
        f = self.fetcher
        f.romanization_ready.connect(ready)
        for action in (f.invalidate_requests, lambda: f.set_romanization_enabled(False)):
            generation, token = f._generation, f._roman_generation
            worker = threading.Thread(target=f._converted.emit, args=(generation, token, {"かな": "kana"}))
            worker.start()
            worker.join()
            action()
            self.app.processEvents()
        ready.assert_not_called()
        self.assertFalse(f._roman_cache)
