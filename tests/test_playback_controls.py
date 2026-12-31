import os
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtWidgets import QApplication

import main
from spotify_handler import MediaInfo


class PlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        for target in ("main.SettingsManager.load", "main.SettingsManager.save",
                       "main.LyricsFetcher"):
            guard = patch(target)
            guard.start()
            self.addCleanup(guard.stop)

        self.app = main.VibeLyricsApp()
        self.handler = self.app._media_handler
        self.overlay = self.app._overlay
        self.addCleanup(self.overlay.close)
        self.addCleanup(self.app._settings_panel.close)
        self.overlay.studio.timer.stop()
        self.overlay.set_auto_hide(True)
        self.handler._process_poll_result(MediaInfo(title="Song", source="smtc", is_playing=True))
        self.overlay._toolbar.show()

    def test_pause_keeps_controls_visible(self):
        with patch.object(self.overlay, "auto_hide_idle") as hide, \
                patch.object(self.overlay, "set_status") as status:
            self.handler._process_poll_result(MediaInfo(title="Song", source="smtc"))
            status.assert_called_once_with("⏸ Paused")
            hide.assert_not_called()
        self.assertTrue(self.overlay.isVisible())
        self.assertTrue(self.overlay.transport[1].isVisible())

    def test_session_disappears_after_pause(self):
        self.handler._process_poll_result(MediaInfo(title="Song", source="smtc"))
        with patch.object(self.overlay, "auto_hide_idle", wraps=self.overlay.auto_hide_idle) as hide:
            self.handler._process_poll_result(None)
            hide.assert_called_once_with()
        self.assertFalse(self.overlay.isVisible())

    def test_hide_survives_resume(self):
        self.app._on_playback_changed(False)
        self.overlay._btn_close.click()
        self.assertTrue(self.overlay.manually_hidden)
        self.app._on_playback_changed(True)
        self.assertFalse(self.overlay.isVisible())

    def test_idle_respects_disabled_auto_hide(self):
        self.overlay.set_auto_hide(False)
        self.handler._process_poll_result(None)
        self.assertTrue(self.overlay.isVisible())

    def test_toolbar_restores_hover_opacity(self):
        studio = self.overlay.studio
        self.assertEqual(studio.animation.duration(), 180)
        with patch("studio.QCursor") as cursor, patch.object(self.overlay._toolbar, "underMouse") as hover:
            cursor.pos.return_value = self.overlay.geometry().center()
            hover.return_value = False
            self.assertEqual(studio.target_opacity(), .32)
            hover.return_value = True
            self.assertEqual(studio.target_opacity(), studio.settings.get("overlay_opacity"))

    @patch("studio.media_key")
    @patch("main.MediaHandler.control_playback")
    def test_transport_order_and_fallback(self, control, send_key):
        events = Mock()
        events.attach_mock(control, "control")
        events.attach_mock(send_key, "key")
        self.assertEqual(len(self.overlay.transport), 3)
        for button, action, key in zip(self.overlay.transport,
                                       ("previous", "play_pause", "next"), (177, 179, 176)):
            with self.subTest(action=action):
                events.reset_mock()
                control.side_effect = [True, False]
                button.click()
                self.assertEqual(events.mock_calls, [call.control(action)])
                button.click()
                self.assertEqual(events.mock_calls, [
                    call.control(action), call.control(action), call.key(key)])

    def test_session_commands_and_failures(self):
        smtc = self.handler._smtc
        smtc._available = True
        session = Mock()
        with patch.object(smtc, "current_session", AsyncMock(return_value=session)) as current:
            for action, method in (("previous", "try_skip_previous_async"),
                                   ("play_pause", "try_toggle_play_pause_async"),
                                   ("next", "try_skip_next_async")):
                command = AsyncMock(return_value=True)
                setattr(session, method, command)
                self.assertTrue(self.handler.control_playback(action))
                command.assert_awaited_once_with()
            command.return_value = False
            self.assertFalse(self.handler.control_playback("next"))
            command.side_effect = OSError("session closed")
            self.assertFalse(self.handler.control_playback("next"))
            current.return_value = None
            self.assertFalse(self.handler.control_playback("play_pause"))
            current.reset_mock()
            self.assertFalse(self.handler.control_playback("invalid"))
            smtc._available = False
            self.assertFalse(self.handler.control_playback("previous"))
            current.assert_not_called()
