import os
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication, QPushButton

import main
from lrc_parser import SyncEngine, parse_lrc
from overlay import OverlayWindow


class OverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.overlay = OverlayWindow()
        self.overlay.set_animations_enabled(False)
        self.overlay.show()
        self.addCleanup(self.overlay.close)

    def button(self, text):
        return next(b for b in self.overlay.findChildren(QPushButton) if b.text() == text)

    def test_recovery(self):
        o = self.overlay
        for kind, heading in (("not_found", "No matching lyrics"), ("network", "Network unavailable"),
                              ("timeout", "Request timed out"), ("instrumental", "Instrumental track")):
            o.show_no_lyrics("Song", "Band", kind)
            self.assertEqual(o._curr_label._text, heading)
            self.assertTrue(o._next_label._text)
            self.assertTrue(o._recovery_bar.isVisible())
        for text, signal in (("Search", o.search_requested), ("Open LRC", o.open_lrc_requested),
                             ("Retry", o.retry_requested)):
            handler = Mock()
            signal.connect(handler)
            self.button(text).click()
            handler.assert_called_once_with()
        o.set_lyrics_list(parse_lrc("[00:00]ok"), True)
        self.assertTrue(o._recovery_bar.isHidden())

    def test_toggle_and_tip(self):
        o = self.overlay
        toggled, dismissed = Mock(), Mock()
        o.romanization_toggled.connect(toggled)
        o.first_run_dismissed.connect(dismissed)
        o.set_romanization_checked(True)
        toggled.assert_not_called()
        self.button("Aa").click()
        toggled.assert_called_once_with(False)
        o.show_first_run_tip()
        self.assertTrue(o._first_run_tip.isVisible())
        self.button("Got it").click()
        o.dismiss_first_run_tip()
        self.assertTrue(o._first_run_tip.isHidden())
        dismissed.assert_called_once_with()

    def test_translation_keeps_scroll_and_progress(self):
        o = self.overlay
        engine = SyncEngine()
        lines = parse_lrc("\n".join(f"[00:{i:02d}]行{i}" for i in range(40)))
        engine.load_lyrics(lines)
        o.set_lyrics_list(lines, True)
        o.update_lyrics(engine.get_context(4500))
        o._toggle_lyric_list()
        self.app.processEvents()
        row = o._lyric_rows[4]
        bar = o._scroll_area.verticalScrollBar()
        bar.setValue(100)
        before = bar.value()
        self.assertGreater(before, 0)
        o.update_translations({f"行{i}": f"line{i}" for i in (3, 4, 5)})
        self.app.processEvents()
        self.assertIs(o._lyric_rows[4], row)
        self.assertTrue(row._is_current)
        self.assertEqual(row.text_label.text(), "line4")
        self.assertEqual(bar.value(), before)
        self.assertEqual(o._curr_label._karaoke_progress, .5)
        self.assertEqual([x._translation for x in (o._prev_label, o._curr_label, o._next_label)],
                         ["line3", "line4", "line5"])
        o.set_translation_enabled(False)
        self.assertEqual(row.text_label.text(), "行4")

    def test_romanization_keeps_fixed_font_size(self):
        o = self.overlay
        engine = SyncEngine()
        lines = parse_lrc("[00:00]もしかしたら\n[00:03]それだけでこの心はできてる\n[00:06]もしかしたら")
        lines[0].translation = "Moshika shitara"
        lines[1].translation = "Sore dake de kono kokoro wa deki teru"
        lines[2].translation = "Moshika shitara"
        engine.load_lyrics(lines)
        o.set_lyrics_list(lines, True)
        o.set_translation_enabled(False)
        o.update_lyrics(engine.get_context(3500))
        sizes_off = (o._prev_label._font_size, o._curr_label._font_size, o._next_label._font_size)
        o.set_translation_enabled(True)
        o.update_lyrics(engine.get_context(3500))
        sizes_on = (o._prev_label._font_size, o._curr_label._font_size, o._next_label._font_size)
        self.assertEqual(sizes_on, sizes_off)

    def test_mini_and_click_through(self):
        o = self.overlay
        o.toggle_mini_mode()
        self.assertTrue(o._prev_label.isHidden())
        o.show_no_lyrics("Song")
        o._toolbar.show()
        o._fit_controls()
        self.app.processEvents()
        self.assertLess(o._curr_label.geometry().bottom(), o._recovery_bar.y())
        o.set_click_through(True)
        self.assertTrue(o._click_through)
        o.set_click_through(False)
        o.toggle_mini_mode()
        self.assertFalse(o._click_through)
        self.assertTrue(o._prev_label.isVisible())

    def test_plain_lyrics_list_scrollable_without_seek(self):
        from lrc_parser import parse_plain_lyrics
        o = self.overlay
        lines = parse_plain_lyrics("line 1\nline 2\nline 3\nline 4")
        seeked = Mock()
        o.lyric_line_clicked.connect(seeked)
        o.set_lyrics_list(lines, is_synced=False)
        self.assertTrue(o._lyric_list_widget.isEnabled())
        rows = [r for r in o._lyric_rows if hasattr(r, "timestamp_ms")]
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[0].time_label.isHidden())
        self.assertEqual(rows[3].text_label.text(), "line 4")
        self.assertFalse(rows[0]._is_synced)
        from PyQt6.QtTest import QTest
        from PyQt6.QtCore import Qt
        QTest.mouseClick(rows[0], Qt.MouseButton.LeftButton)
        seeked.assert_not_called()


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        for target in ("main.SettingsManager.load", "main.SettingsManager.save",
                       "main.MediaHandler", "requests.Session.get"):
            guard = patch(target)
            guard.start()
            self.addCleanup(guard.stop)
        self.controller = main.VibeLyricsApp()
        c = self.controller
        self.addCleanup(c._overlay.close)
        self.addCleanup(c._settings_panel.close)
        self.addCleanup(c._lyrics_fetcher.cleanup)
        c._lyrics_fetcher.fetch_lyrics_direct = Mock()
        c._lyrics_fetcher.request_romanization = Mock()
        c._media_handler._is_playing = False
        c._media_handler._last_position_ms = 2500
        track = main.MediaInfo(title="Live", artist="Band", source="smtc")
        c._media_handler._current_media = track
        c._on_song_changed(track)
        c._lyrics_fetcher.fetch_lyrics_direct.reset_mock()

    def test_live_corrections_and_retry(self):
        c = self.controller
        c._on_manual_search("Correct", "Artist")
        self.assertEqual(c._lyrics_fetcher.fetch_lyrics_direct.call_args.args[:2], ("Correct", "Artist"))
        c._lyrics_fetcher.fetch_lyrics_direct.reset_mock()
        lines = parse_lrc("[00:01]一\n[00:02]二")
        with patch.object(main.QFileDialog, "getOpenFileName", return_value=("local.lrc", "")), \
                patch.object(main, "load_local_lrc_file", return_value=(lines, True, "")):
            c._open_local_lrc()
        c._media_handler.set_manual_song.assert_not_called()
        self.assertEqual(c._media_handler._last_position_ms, 2500)
        c._lyrics_fetcher.request_romanization.assert_not_called()
        c._lyrics_fetcher.fetch_lyrics_direct.assert_not_called()
        self.assertTrue(c._overlay._lyric_rows[1]._is_current)
        c._retry_current_track()
        self.assertFalse(c._track_overrides)
        self.assertTrue(c._lyrics_fetcher.fetch_lyrics_direct.call_args.kwargs["bypass_cache"])

    def test_local_without_player_stays_offline(self):
        c = self.controller
        c._media_handler._current_media = None

        def manual(title):
            c._media_handler._is_playing = True
            c._on_song_changed(main.MediaInfo(title=title, source="manual"))

        c._media_handler.set_manual_song.side_effect = manual
        lines = parse_lrc("[00:00]一\n[00:02]二")
        with patch.object(main.QFileDialog, "getOpenFileName", return_value=("private.lrc", "")), \
                patch.object(main, "load_local_lrc_file", return_value=(lines, True, "")):
            c._open_local_lrc()
        c._media_handler.set_manual_song.assert_called_once_with("private")
        c._lyrics_fetcher.fetch_lyrics_direct.assert_not_called()
        c._lyrics_fetcher.request_romanization.assert_not_called()
        self.assertTrue(c._overlay._lyric_rows[0]._is_current)

    def test_settings_and_search(self):
        c = self.controller
        c._overlay.show_first_run_tip()
        c._overlay.dismiss_first_run_tip()
        self.assertTrue(c._settings_manager.get("first_run_completed"))
        c._overlay.search_requested.emit()
        panel = c._settings_panel
        self.assertEqual(panel._search_title.text(), "Live")
        self.assertEqual(panel._search_artist.text(), "Band")
        c.toggle_click_through()
        self.assertTrue(panel._chk_click_through.isChecked())
        panel._chk_secondary.click()
        self.assertTrue(c._click_through)
        self.assertTrue(c._lyrics_fetcher._secondary)
        self.assertTrue(c._settings_manager.get("secondary_provider_enabled"))

    def test_toggle_without_refetch(self):
        c = self.controller
        result = main.LyricsResult()
        result.is_synced = True
        result.synced_lyrics = "[00:00]かな"
        c._set_romanization(False)
        c._on_lyrics_ready(result)
        c._lyrics_fetcher.request_romanization.assert_not_called()
        c._tray.romanization_action.trigger()
        c._lyrics_fetcher.request_romanization.assert_called_once_with(["かな"])
        self.assertTrue(c._settings_panel._chk_translation.isChecked())
        c._lyrics_fetcher.romanization_ready.emit({"かな": "kana"})
        self.assertEqual(c._sync_engine.lines[0].translation, "kana")
        c._overlay._btn_romanization.click()
        self.assertFalse(c._tray.romanization_action.isChecked())
        c._lyrics_fetcher.fetch_lyrics_direct.assert_not_called()
