import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PyQt6.QtCore import QPoint, QSize, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QComboBox, QPushButton

from overlay import OverlayWindow
from settings import DEFAULT_SETTINGS, SettingsManager, SettingsPanel
from studio import KEYS, STYLES, Studio, _process_name, media_key


@pytest.fixture
def studio(tmp_path):
    qt = QApplication.instance() or QApplication([])
    manager = SettingsManager(str(tmp_path / "settings.json"))
    panel = SettingsPanel(manager)
    window = OverlayWindow()
    app = SimpleNamespace(_overlay=window, _settings_manager=manager,
                          _settings_panel=panel, _open_local_lrc=Mock(),
                          _sync_engine=SimpleNamespace(has_lyrics=True),
                          _current_track_key="Artist - Song")
    window.studio = controller = Studio(app)
    assert controller.timer.parent() is window
    controller.timer.stop()
    window.show()
    yield controller
    controller.stage.close()
    window.close()
    panel.close()
    qt.processEvents()


def test_preferences(studio):
    defaults = dict(fade_hover=True, snap=True, remember_app=False,
                    auto_mini=False, transport=True, looks={}, positions={})
    assert {k: DEFAULT_SETTINGS[k] for k in defaults} == defaults
    panel = studio.app._settings_panel
    assert set(panel.tools) == {"Toggle focus mode", "Fullscreen karaoke",
                                "Import timed lyrics (.lrc)", "Save lyric card (.png)"}
    assert panel._chk_translation.isChecked()
    assert not any(c.findText("Original only") >= 0 or c.objectName() == "language_mode"
                   for c in panel.findChildren(QComboBox))
    assert set(panel.studio_checks) == set(defaults) - {"looks", "positions"}
    for key, check in panel.studio_checks.items():
        assert check.isChecked() == defaults[key]
        check.click()
        assert studio.settings.get(key) != defaults[key]
    panel.tools["Import timed lyrics (.lrc)"].click()
    studio.app._open_local_lrc.assert_called_once()


def test_transport(studio):
    w = studio.window
    assert w._btn_romanization.text() == "Aa"
    assert [b.text() for b in w.transport] == ["⏮", "⏯", "⏭"]
    with patch("studio.media_key") as send:
        for button in w.transport:
            assert button.width() == 36
            button.click()
        assert send.call_args_list == [call(177), call(179), call(176)]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process API")
def test_process_name():
    assert _process_name(os.getpid()).lower() == os.path.basename(sys.executable).lower()


def test_media_key_release():
    with patch("studio.ctypes.windll", create=True) as dll:
        media_key(179)
        assert dll.user32.keybd_event.call_args_list == [
            call(179, 0, 0, 0), call(179, 0, 2, 0)]


def test_presets(studio):
    panel = studio.app._settings_panel
    studio.settings.set("song_offsets", {})
    panel.set_current_track("track")
    panel._track_offset_slider.setValue(7)
    buttons = {b.text(): b for b in panel.findChildren(QPushButton)}
    choices = next(c for c in panel.findChildren(QComboBox) if c.findText("Neon") >= 0)
    assert set(STYLES) == {"Midnight", "Minimal", "Neon", "Focus", "Album art"}
    original = {k: studio.settings.get(k) for k in KEYS}
    with patch("studio.QInputDialog.getText", return_value=("Custom", True)):
        buttons["Save current look"].click()
    for name, values in STYLES.items():
        choices.setCurrentText(name)
        buttons["Apply preset"].click()
        assert tuple(studio.settings.get(k) for k in KEYS[:4]) == values
    choices.setCurrentText("Custom")
    buttons["Apply preset"].click()
    assert {k: studio.settings.get(k) for k in KEYS} == original
    assert panel._track_offset_slider.value() == 7


def test_snap_and_recall(studio):
    w = studio.window
    w.resize(400, 150)
    edge = w.screen().availableGeometry().topLeft()
    studio.settings.set("remember_app", True)
    studio.foreground = "player.exe"
    w.move(edge + QPoint(28, 12))
    studio.place()
    assert w.pos() == edge
    studio.settings.set("snap", False)
    w.move(edge + QPoint(10, 10))
    studio.place(False)
    assert w.pos() == edge + QPoint(10, 10)
    studio.foreground = None
    with patch("studio._foreground_window", return_value=(123, "App", None)), \
            patch("studio._process_name", return_value="player.exe"):
        studio.tick()
    assert w.pos() == edge


def test_hover(studio):
    w = studio.window
    assert studio.animation.duration() == 180
    with patch("studio.QCursor") as cursor, patch.object(w._toolbar, "underMouse") as toolbar:
        cursor.pos.return_value = w.geometry().center()
        toolbar.return_value = False
        assert studio.target_opacity() == .32
        studio.settings.set("overlay_opacity", .21)
        assert studio.target_opacity() == .21
        studio.settings.set("overlay_opacity", .83)
        toolbar.return_value = True
        assert studio.target_opacity() == .83
        toolbar.return_value = False
        w._dragging = True
        assert studio.target_opacity() == .83
        w._dragging = False
        cursor.pos.return_value = w.geometry().bottomRight() + QPoint(1, 1)
        assert studio.target_opacity() == .83
        cursor.pos.return_value = w.geometry().center()
        studio.settings.set("fade_hover", False)
        assert studio.target_opacity() == .83


def test_auto_mini(studio):
    studio.settings.set("auto_mini", True)
    screen = studio.window.screen().geometry()
    rect = SimpleNamespace(left=screen.left(), top=screen.top(),
                           right=screen.right()+1, bottom=screen.bottom()+1)
    with patch("studio._foreground_window") as foreground:
        for name in ("Progman", "WorkerW", "Game", "WorkerW"):
            foreground.return_value = (123, name, rect)
            studio.tick()
            assert studio.window._is_mini_mode == (name == "Game")


def test_karaoke_and_card(studio, tmp_path):
    studio.window._curr_label.set_text("Test line", animate=False)
    studio.karaoke()
    studio.tick()
    assert studio.caption._text == "Test line"
    QTest.keyClick(studio.stage, Qt.Key.Key_Escape)
    assert not studio.stage.isVisible() and studio.window.isVisible()
    path = str(tmp_path / "card.png")
    with patch("studio.QFileDialog.getSaveFileName", return_value=(path, "")):
        studio.card()
    assert QImage(path).size() == QSize(1080, 1350)
