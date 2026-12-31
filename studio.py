"""Interactive preferences and Windows overlay controls."""
import ctypes
from ctypes import wintypes
import ntpath
import os

from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QRect, QSignalBlocker
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap, QLinearGradient, QCursor
from PyQt6.QtWidgets import (QPushButton, QLabel, QComboBox,
    QInputDialog, QCheckBox, QFileDialog, QMessageBox, QVBoxLayout, QDialog)

KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

STYLES = {
    "Midnight": (30, "#E5DCFF", .76, False),
    "Minimal": (26, "#FFFFFF", 0, False),
    "Neon": (34, "#69FFDD", .82, False),
    "Focus": (18, "#FFFFFF", .36, False),
    "Album art": (28, "#FFFFFF", .55, True),
}
KEYS = ("font_size", "font_color", "bg_opacity", "dynamic_theme",
        "font_family", "alignment", "overlay_opacity")


def add_preferences(panel, layout):
    settings = panel._settings
    def save(key, value):
        settings.set(key, value)
        panel._emit_settings()

    panel.studio_checks = {}
    for key, label in [("fade_hover","Dim lyrics under the pointer"),
                       ("snap","Snap near screen edges"),
                       ("remember_app","Remember position per app"),
                       ("auto_mini","Mini mode in fullscreen apps"),
                       ("transport","Show playback controls on hover")]:
        check = QCheckBox(label)
        check.setChecked(settings.get(key, key in ("snap", "fade_hover", "transport")))
        check.toggled.connect(lambda on, k=key: save(k, on))
        panel.studio_checks[key] = check
        layout.addWidget(check)

    choices = QComboBox()
    choices.addItems([*STYLES, *settings.get("looks", {})])
    layout.addWidget(QLabel("Appearance presets"))
    layout.addWidget(choices)

    def apply():
        name = choices.currentText()
        values = (dict(zip(KEYS, STYLES[name])) if name in STYLES
                  else settings.get("looks", {})[name])
        for key, value in values.items():
            if key in KEYS:
                settings.set(key, value)
        with QSignalBlocker(panel):
            panel._load_appearance()
        panel._emit_settings()

    def remember():
        name, ok = QInputDialog.getText(panel, "Save appearance", "New preset name")
        name = name.strip()
        if not ok or not name:
            return
        if choices.findText(name) >= 0:
            QMessageBox.information(panel, "Preset", "Choose a new name.")
            return
        looks = dict(settings.get("looks", {}))
        looks[name] = {key:settings.get(key) for key in KEYS}
        settings.set("looks", looks)
        choices.addItem(name)
        choices.setCurrentText(name)

    for title, action in [("Apply preset", apply), ("Save current look", remember)]:
        button = QPushButton(title)
        button.clicked.connect(action)
        layout.addWidget(button)
    panel.tools = {}
    for title in ["Toggle focus mode", "Fullscreen karaoke", "Import timed lyrics (.lrc)", "Save lyric card (.png)"]:
        button = QPushButton(title)
        panel.tools[title] = button
        layout.addWidget(button)


def dispatch_playback(action: str, media_handler):
    if media_handler is None or not media_handler.control_playback(action):
        media_key({"previous": 177, "play_pause": 179, "next": 176}[action])


def media_key(code: int):
    try:
        send = ctypes.windll.user32.keybd_event
        send.argtypes = (wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t)
        send.restype = None
        send(code, 0, 0, 0)
        send(code, 0, KEYEVENTF_KEYUP, 0)
    except (AttributeError, OSError):
        return


def _process_name(pid):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    query = kernel.QueryFullProcessImageNameW
    query.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                      ctypes.POINTER(wintypes.DWORD))
    handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if query(handle, 0, path, ctypes.byref(size)):
            return ntpath.basename(path.value)
    finally:
        kernel.CloseHandle(handle)


def _foreground_window():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = wintypes.HWND(user.GetForegroundWindow())
    pid = wintypes.DWORD()
    if not hwnd or not user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
        return None
    if pid.value == os.getpid():
        return None
    rect = wintypes.RECT()
    name = ctypes.create_unicode_buffer(256)
    if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    if not user.GetClassNameW(hwnd, name, len(name)):
        return None
    return pid.value, name.value, rect


class Studio:
    def __init__(self, app):
        self.app = app
        self.window = app._overlay
        self.settings = app._settings_manager
        self.foreground = None
        self.auto = False
        self.faded = None
        self.animation = QPropertyAnimation(self.window, b"windowOpacity", self.window)
        self.animation.setDuration(180)
        self.stage = QDialog()
        self.restore_overlay = False
        self.stage.finished.connect(self.restore)
        self.stage.setWindowTitle("VibeLyrics • Karaoke")
        self.stage.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self.stage.setStyleSheet("background:#100e21;color:#ede6ff;font-size:22px;")
        layout = QVBoxLayout(self.stage)
        from overlay import LyricLabel
        self.caption = LyricLabel()
        self.caption.set_font_size(56)
        self.caption.set_accent_color(QColor("#AB97FF"))
        layout.addStretch()
        layout.addWidget(self.caption)
        layout.addStretch()
        close = QPushButton("Exit karaoke   ·   Esc")
        close.clicked.connect(self.stage.close)
        layout.addWidget(close)
        tools = app._settings_panel.tools
        tools["Toggle focus mode"].clicked.connect(self.window.toggle_mini_mode)
        tools["Fullscreen karaoke"].clicked.connect(self.karaoke)
        tools["Import timed lyrics (.lrc)"].clicked.connect(app._open_local_lrc)
        tools["Save lyric card (.png)"].clicked.connect(self.card)
        self.timer = QTimer(self.window)
        self.timer.timeout.connect(self.tick)
        self.timer.start(160)

    def karaoke(self):
        self.app._settings_panel.close()
        self.restore_overlay = self.window.isVisible()
        self.window.setVisible(False)
        self.stage.showFullScreen()
        self.stage.activateWindow()

    def restore(self):
        if self.restore_overlay:
            self.window.show()

    def target_opacity(self):
        w = self.window
        alpha = self.settings.get("overlay_opacity", .95)
        if not self.settings.get("fade_hover", True) or w._dragging:
            return alpha
        try:
            if w.geometry().contains(QCursor.pos()) and not w._toolbar.underMouse():
                return min(.32, alpha)
        except (AttributeError, RuntimeError, OSError):
            pass
        return alpha

    def tick(self):
        w = self.window
        if self.stage.isVisible():
            if w.isVisible():
                w.setVisible(False)
            current = w._curr_label
            self.caption.set_text(current._text,
                                  current._translation if w._translation_enabled else "",
                                  animate=False)
            self.caption.set_karaoke_progress(current._karaoke_progress)
        if not w.isVisible():
            return
        target = self.target_opacity()
        if target != self.faded:
            self.animation.stop()
            self.animation.setStartValue(w.windowOpacity())
            self.animation.setEndValue(target)
            self.animation.start()
            self.faded = target
        remember = self.settings.get("remember_app", False)
        auto_mini = self.settings.get("auto_mini", False)
        if not remember:
            self.foreground = None
        if w._dragging or not (remember or auto_mini or self.auto):
            return
        full = False
        if remember or auto_mini:
            try:
                info = _foreground_window()
                if not info:
                    return
                pid, window_class, rect = info
                if remember:
                    name = _process_name(pid)
                    if name != self.foreground:
                        self.foreground = name
                        pos = self.settings.get("positions", {}).get(name)
                        if pos:
                            w.move(*pos)
                            self.place(False)
            except (AttributeError, OSError, ctypes.ArgumentError):
                return
            if auto_mini and w.screen():
                screen = w.screen().geometry()
                full = (window_class not in ("Progman", "WorkerW")
                        and rect.left <= screen.left() and rect.top <= screen.top()
                        and rect.right > screen.right() and rect.bottom > screen.bottom())
        if full and not w._is_mini_mode:
            w.toggle_mini_mode()
            self.auto = True
        elif not full and self.auto:
            if w._is_mini_mode:
                w.toggle_mini_mode()
            self.auto = False

    def place(self, save=True):
        w = self.window
        if not w.screen():
            return
        bounds = w.screen().availableGeometry()
        gap = 28 if self.settings.get("snap", True) else 0

        def fit(value, low, high):
            if value <= low + gap:
                return low
            return value if value < high - gap else max(low, high)

        w.move(fit(w.x(), bounds.left(), bounds.right() + 1 - w.width()),
               fit(w.y(), bounds.top(), bounds.bottom() + 1 - w.height()))
        if save and self.foreground and self.settings.get("remember_app"):
            positions = dict(self.settings.get("positions", {}))
            positions[self.foreground] = [w.x(), w.y()]
            self.settings.set("positions", positions)

    def card(self):
        panel = self.app._settings_panel
        line = self.window._curr_label._text.strip()
        if not self.app._sync_engine.has_lyrics or not line:
            QMessageBox.information(panel,"Lyric card","Wait for a lyric to appear.")
            return
        canvas = QPixmap(1080, 1350)
        painter = QPainter(canvas)
        gradient = QLinearGradient(0,0,1080,1350)
        gradient.setColorAt(0,QColor("#483085"))
        gradient.setColorAt(1,QColor("#0c1021"))
        painter.fillRect(canvas.rect(), gradient)
        painter.setPen(QColor("#beffeb"))
        painter.setFont(QFont("Segoe UI",27))
        painter.drawText(84,128,"VibeLyrics")
        painter.drawText(QRect(84,1100,912,190), Qt.TextFlag.TextWordWrap, self.app._current_track_key or "")
        painter.setPen(QColor("white"))
        painter.setFont(QFont("Segoe UI",48,QFont.Weight.Bold))
        painter.drawText(QRect(84,220,912,820),Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,line)
        painter.end()
        path,_ = QFileDialog.getSaveFileName(panel,"Save card","Lyric.png","PNG (*.png)")
        if path and not canvas.save(path,"PNG"):
            QMessageBox.warning(panel,"Export failed","Choose a writable location.")
