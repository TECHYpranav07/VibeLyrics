"""
main.py — VibeLyrics Entry Point

Wires together all components:
    - OverlayWindow (lyrics display)
    - SettingsPanel (configuration)
    - MediaHandler (song detection)
    - LyricsFetcher (LRCLIB API)
    - SyncEngine (lyrics timing)
    - System tray icon
    - Global keyboard shortcuts

Run:
    python main.py
"""

import sys
import os
import time


def resource_path(relative_path: str) -> str:
    """Get absolute path to resource, works for dev and PyInstaller."""
    if getattr(sys, 'frozen', False):
        # Running as compiled exe — resources are in sys._MEIPASS
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QFileDialog
from PyQt6.QtCore import QTimer, Qt, QObject, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon, QPixmap, QImage, QPainter, QColor, QAction, QFont, QLinearGradient, QBrush

from overlay import OverlayWindow
from settings import SettingsPanel, SettingsManager
from spotify_handler import MediaHandler, MediaInfo
from lyrics_fetcher import LyricsFetcher, LyricsResult
from lrc_parser import SyncEngine, parse_lrc, parse_plain_lyrics, load_local_lrc_file


# ──────────────────────────────────────────────────────────────
# Generate App Icon (programmatic — no external file needed)
# ──────────────────────────────────────────────────────────────

def create_app_icon() -> QIcon:
    """
    Create a simple music-note icon programmatically.
    This avoids requiring an external icon file.
    """
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))  # Transparent

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Background circle with gradient
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor(124, 58, 237))    # Purple
    gradient.setColorAt(1.0, QColor(79, 70, 229))     # Indigo
    painter.setBrush(QBrush(gradient))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(2, 2, size - 4, size - 4)

    # Music note symbol
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255))

    # Note head (filled ellipse)
    painter.drawEllipse(14, 36, 16, 12)
    painter.drawEllipse(34, 32, 16, 12)

    # Note stems
    painter.setBrush(QColor(255, 255, 255))
    painter.drawRect(28, 14, 3, 30)
    painter.drawRect(48, 10, 3, 30)

    # Beam connecting stems
    painter.drawRect(28, 12, 23, 4)

    painter.end()
    return QIcon(pixmap)


# ──────────────────────────────────────────────────────────────
# Dark Theme Palette
# ──────────────────────────────────────────────────────────────

def apply_dark_theme(app: QApplication):
    """Apply a dark color palette to the entire application."""
    from PyQt6.QtGui import QPalette
    palette = QPalette()

    # Dark background colors
    palette.setColor(QPalette.ColorRole.Window, QColor(18, 18, 28))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Base, QColor(25, 25, 38))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(30, 30, 45))
    palette.setColor(QPalette.ColorRole.Text, QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Button, QColor(30, 30, 45))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(220, 220, 220))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(124, 58, 237))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))

    app.setPalette(palette)


# ──────────────────────────────────────────────────────────────
# Keyboard Shortcuts (global, via keyboard library)
# ──────────────────────────────────────────────────────────────

class GlobalShortcuts(QObject):
    """
    Registers global keyboard shortcuts using the `keyboard` library.
    Runs the listener in a background thread.
    
    Shortcuts:
        Ctrl+Shift+H — Toggle overlay visibility
        Ctrl+Shift+Up — Increase font size
        Ctrl+Shift+Down — Decrease font size
        Ctrl+Shift+L — Open settings
        Ctrl+Shift+M — Toggle mini mode
        Ctrl+Shift+T — Toggle click-through
    """

    _requested = pyqtSignal(object)

    @pyqtSlot(object)
    def _dispatch(self, action):
        action()

    def __init__(self, app_controller: 'VibeLyricsApp'):
        super().__init__()
        self._requested.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)
        self._app = app_controller
        self._registered = False

    def register(self):
        """Register all global keyboard shortcuts."""
        try:
            import keyboard as kb

            kb.add_hotkey('ctrl+shift+h', lambda: self._requested.emit(self._app.toggle_overlay))
            kb.add_hotkey('ctrl+shift+up', lambda: self._requested.emit(self._app.increase_font))
            kb.add_hotkey('ctrl+shift+down', lambda: self._requested.emit(self._app.decrease_font))
            kb.add_hotkey('ctrl+alt+page down', lambda: self._requested.emit(self._app.decrease_offset))
            kb.add_hotkey('ctrl+alt+page up', lambda: self._requested.emit(self._app.increase_offset))
            kb.add_hotkey('ctrl+shift+l', lambda: self._requested.emit(self._app.show_settings))
            kb.add_hotkey('ctrl+shift+m', lambda: self._requested.emit(self._app.toggle_mini_mode))
            kb.add_hotkey('ctrl+shift+t', lambda: self._requested.emit(self._app.toggle_click_through))

            self._registered = True
            print("[Shortcuts] Global shortcuts registered")
        except ImportError:
            print("[Shortcuts] keyboard library not available - shortcuts disabled")
        except Exception as e:
            print(f"[Shortcuts] Error registering shortcuts: {e}")
            print("[Shortcuts] Try running as Administrator for global hotkeys")

    def unregister(self):
        """Unregister all shortcuts."""
        if self._registered:
            try:
                import keyboard as kb
                kb.unhook_all()
            except Exception:
                pass


# ──────────────────────────────────────────────────────────────
# System Tray Icon
# ──────────────────────────────────────────────────────────────

class SystemTray:
    """
    System tray icon with context menu.
    
    Menu:
        - Show/Hide Overlay
        - Open Settings
        - Mini Mode
        - About
        - Quit
    """

    def __init__(self, app_controller: 'VibeLyricsApp', icon: QIcon):
        self._app = app_controller

        self._tray = QSystemTrayIcon(icon)
        self._tray.setToolTip("VibeLyrics — Floating Lyrics Overlay")

        # Context menu
        self._menu = menu = QMenu()
        menu.setStyleSheet("""
            QMenu {
                background: rgb(25, 25, 40);
                color: #E0E0E0;
                border: 1px solid rgba(255,255,255,0.1);
                border-radius: 8px;
                padding: 5px;
            }
            QMenu::item {
                padding: 6px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background: rgba(124, 58, 237, 0.4);
            }
        """)

        show_action = QAction("👁  Show/Hide Overlay", menu)
        show_action.triggered.connect(self._app.toggle_overlay)
        menu.addAction(show_action)

        settings_action = QAction("⚙  Settings", menu)
        settings_action.triggered.connect(self._app.show_settings)
        menu.addAction(settings_action)
        menu.addAction("Retry Lyrics", self._app._retry_current_track)
        menu.addAction("Open Local .lrc...", self._app._open_local_lrc)
        self.romanization_action = menu.addAction("Romanization (Aa)")
        self.romanization_action.setCheckable(True)
        self.romanization_action.triggered.connect(self._app._set_romanization)
        menu.addAction("Toggle Click-through", self._app.toggle_click_through)

        mini_action = QAction("📏  Mini Mode", menu)
        mini_action.triggered.connect(self._app.toggle_mini_mode)
        menu.addAction(mini_action)

        menu.addSeparator()

        about_action = QAction("ℹ  About VibeLyrics", menu)
        about_action.triggered.connect(self._show_about)
        menu.addAction(about_action)

        menu.addSeparator()

        quit_action = QAction("✕  Quit", menu)
        quit_action.triggered.connect(self._app.quit)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)

        # Single-click or double-click tray icon → toggle overlay
        self._tray.activated.connect(self._on_activated)

    def show(self):
        self._tray.show()

    def show_startup_notification(self):
        """Show a brief notification when the app starts in the tray."""
        self._tray.showMessage(
            "VibeLyrics is running ♫",
            "Lyrics will appear automatically when you play music.\n"
            "Right-click this icon for options.\n"
            "Ctrl+Shift+H to toggle overlay.",
            QSystemTrayIcon.MessageIcon.Information,
            3000,
        )

    def _on_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick,
                      QSystemTrayIcon.ActivationReason.Trigger):
            self._app.toggle_overlay()

    def _show_about(self):
        self._tray.showMessage(
            "VibeLyrics v1.0",
            "Floating lyrics overlay for any media player.\n"
            "Powered by LRCLIB API.\n\n"
            "Shortcuts:\n"
            "  Ctrl+Shift+H — Show/Hide\n"
            "  Ctrl+Shift+L — Settings",
            QSystemTrayIcon.MessageIcon.Information,
            5000,
        )

    def set_tooltip(self, text: str):
        self._tray.setToolTip(text)


# ──────────────────────────────────────────────────────────────
# Main Application Controller
# ──────────────────────────────────────────────────────────────

class VibeLyricsApp:
    """
    Main application controller that wires all components together.
    
    Flow:
        1. MediaHandler detects song → emits song_changed
        2. LyricsFetcher fetches lyrics from LRCLIB → emits lyrics_ready
        3. SyncEngine parses lyrics and tracks position
        4. QTimer updates OverlayWindow every 50ms with current lyric context
    """

    def __init__(self):
        # ── Settings ──
        self._settings_manager = SettingsManager()

        # ── Core components ──
        self._overlay = OverlayWindow()
        self._settings_panel = SettingsPanel(self._settings_manager)
        # ── Backend ──
        self._media_handler = MediaHandler(poll_interval_ms=500)
        self._overlay.media_handler = self._media_handler
        self._lyrics_fetcher = LyricsFetcher()
        self._sync_engine = SyncEngine()

        # ── State ──
        self._current_track = None   # Current MediaInfo
        self._current_track_key = None # Used for saving track-specific offsets
        self._click_through = False
        self._track_overrides = {}
        self._pending_local = None
        self._translation_enabled = False

        # ── App icon ──
        self._icon = create_app_icon()

        # ── System tray ──
        self._tray = SystemTray(self, self._icon)

        # ── Keyboard shortcuts ──
        self._shortcuts = GlobalShortcuts(self)

        # ── Sync timer: updates lyrics on the overlay every 50ms ──
        self._sync_timer = QTimer()
        self._sync_timer.setInterval(50)
        self._sync_timer.timeout.connect(self._sync_tick)

        # ── Wire up signals ──
        self._connect_signals()

        from studio import Studio
        self._overlay.studio = Studio(self)

        # ── Apply initial settings ──
        self._apply_settings(self._settings_manager.all)

    def _connect_signals(self):
        """Connect all component signals to their handlers."""

        # Media detection → lyrics fetch
        self._media_handler.song_changed.connect(self._on_song_changed)
        self._media_handler.playback_changed.connect(self._on_playback_changed)
        self._media_handler.status_message.connect(self._overlay.set_status)

        # Lyrics fetcher → sync engine
        self._lyrics_fetcher.lyrics_ready.connect(self._on_lyrics_ready)
        self._lyrics_fetcher.error_occurred.connect(self._on_lyrics_error)

        self._lyrics_fetcher.romanization_ready.connect(self._on_romanization_ready)
        self._overlay.romanization_toggled.connect(self._set_romanization)
        self._overlay.search_requested.connect(self._search_current_track)
        self._overlay.open_lrc_requested.connect(self._open_local_lrc)
        self._overlay.retry_requested.connect(self._retry_current_track)
        self._overlay.first_run_dismissed.connect(
            lambda: self._settings_manager.set("first_run_completed", True))

        # Settings panel → apply settings
        self._settings_panel.settings_changed.connect(self._apply_settings)
        self._settings_panel.manual_search.connect(self._on_manual_search)
        self._settings_panel.manual_clear.connect(self._on_manual_clear)

        # Overlay → settings panel
        self._overlay.settings_requested.connect(self.show_settings)
        self._overlay.lyric_line_clicked.connect(self.adjust_track_offset)

    def start(self):
        """Start in the tray and introduce the overlay on first use."""
        print("=" * 50)
        print("  VibeLyrics v1.0")
        print("  Floating Lyrics Overlay")
        print("=" * 50)
        print(f"  Detection: {self._media_handler.get_detection_status()}")
        print(f"  Settings: {os.path.abspath(SettingsManager()._filepath)}")
        print("  Mode: Starting minimized to system tray")
        print("=" * 50)

        self._overlay.show_idle()
        if not self._settings_manager.get("first_run_completed", False):
            self._overlay.show_first_run_tip()

        # Start system tray and show startup notification
        self._tray.show()
        self._tray.show_startup_notification()

        # Start media detection
        self._media_handler.start()

        # Start sync timer
        self._sync_timer.start()

        # Register keyboard shortcuts
        self._shortcuts.register()

        # Ensure Windows startup registry is in sync with setting
        if self._settings_manager.get("start_with_windows", False):
            self._settings_panel._set_windows_startup(True)
            print("  [Startup] Registered in Windows startup")
        else:
            self._settings_panel._set_windows_startup(False)
            print("  [Startup] Auto startup disabled")

    # ──────────────────────────────────────────────────────────
    # Signal Handlers
    # ──────────────────────────────────────────────────────────

    def _on_song_changed(self, media_info: MediaInfo):
        """Called when the media handler detects a new song."""
        print(f"[App] Song changed: {media_info.artist} - {media_info.title}")

        self._current_track = media_info
        if media_info.source == "manual":
            # Manual mode has no SMTC position sample to initialize its clock.
            self._media_handler._last_position_ms = 0
            self._media_handler._last_position_time = time.time()
        
        # Generate a unique key for the song to store its offset
        self._current_track_key = f"{media_info.artist} - {media_info.title}" if media_info.artist else media_info.title
        self._settings_panel.set_current_track(self._current_track_key)

        if media_info.is_valid:
            self._overlay.dismiss_first_run_tip()

        # Dynamic cover art theming
        if self._settings_manager.get("dynamic_theme", True) and hasattr(media_info, 'thumbnail_bytes') and media_info.thumbnail_bytes:
            image = QImage()
            if image.loadFromData(media_info.thumbnail_bytes):
                self._apply_dynamic_theme(image)
            else:
                self._overlay.reset_theme_colors()
        else:
            self._overlay.reset_theme_colors()

        # Auto-show overlay when a song is detected
        if not self._overlay.manually_hidden and not self._overlay.isVisible():
            self._overlay.show()

        if self._pending_local is not None:
            local, self._pending_local = self._pending_local, None
            self._apply_local_lyrics(*local)
        else:
            self._load_current_track()

        # Update tray tooltip
        self._tray.set_tooltip(f"VibeLyrics — {media_info.artist} – {media_info.title}")

    def _apply_dynamic_theme(self, image: QImage):
        """Extract dominant colors from album art and apply to overlay."""
        if image.isNull():
            self._overlay.reset_theme_colors()
            return

        # Scale down to 8x8 to extract average and dominant colors quickly
        small = image.scaled(8, 8, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
        
        vibrant_color = None
        max_sat = -1
        
        r_sum, g_sum, b_sum = 0, 0, 0
        for x in range(8):
            for y in range(8):
                c = QColor(small.pixelColor(x, y))
                r_sum += c.red()
                g_sum += c.green()
                b_sum += c.blue()
                
                # Extract HSV to find the most vibrant color
                h, s, v, a = c.getHsv()
                if s > max_sat and v > 50: # Avoid near-black or grey colors
                    max_sat = s
                    vibrant_color = c
                    
        avg_color = QColor(r_sum // 64, g_sum // 64, b_sum // 64)
        
        if vibrant_color is None or max_sat < 30:
            # Fallback to average color or default purple if very dark/grey
            vibrant_color = avg_color if avg_color.value() > 50 else QColor("#7C3AED")
            
        h, s, v, a = vibrant_color.getHsv()
        # Enforce vibrance and brightness for text highlight
        vibrant_color = QColor.fromHsv(h, max(s, 150), max(v, 200))
        
        # Glow background: dark version of the dominant color
        bg_glow = QColor.fromHsv(h, max(s, 100), 30)
        
        self._overlay.set_dynamic_theme_colors(vibrant_color, bg_glow)

    def _on_playback_changed(self, is_playing: bool):
        """Called when play/pause state changes."""
        if not is_playing:
            if self._current_track and self._current_track.source == "manual":
                return
            # The app retains the last track even after the session disappears.
            if self._media_handler._current_media is None:
                self._overlay.auto_hide_idle()
                return
            self._overlay.set_status("⏸ Paused")
        else:
            if self._current_track:
                self._overlay.set_status(
                    f"♫ {self._current_track.artist} — {self._current_track.title}"
                )
                # Auto-show overlay when playback resumes
                if not self._overlay.manually_hidden and not self._overlay.isVisible():
                    self._overlay.show()

    def _load_current_track(self, bypass_cache=False):
        track = self._current_track
        if not track:
            return
        override = self._track_overrides.get(self._current_track_key, {}) if self._has_live_track() else {}
        if "local" in override:
            self._apply_local_lyrics(*override["local"])
            return
        self._sync_engine.clear()
        self._overlay.update_lyrics(self._sync_engine.get_context(0))
        self._overlay.set_lyrics_list([], False)
        title, artist = override.get("search", (track.title, track.artist))
        self._lyrics_fetcher.fetch_lyrics_direct(
            title, artist, "" if override else track.album,
            (track.duration_ms or 0) / 1000, bypass_cache=bypass_cache)

    def _display_lines(self, lines, synced, label):
        self._sync_engine.load_lyrics(lines, synced)
        self._overlay.set_lyrics_list(lines, synced)
        self._overlay.set_status(label)
        self._sync_tick(force=True)

    def _on_lyrics_ready(self, result: LyricsResult):
        lines = parse_lrc(result.synced_lyrics) if result.is_synced else []
        synced = bool(lines)
        if not lines:
            lines = parse_plain_lyrics(result.plain_lyrics)
        if not lines:
            self._overlay.show_no_lyrics(result.title, result.artist, result.error_kind)
            return
        for line in lines:
            line.translation = result.translations.get(line.text)
        label = " — ".join(filter(None, (result.artist, result.title)))
        self._display_lines(lines, synced, f"♫ {label}" if synced else f"Plain lyrics · {label}")
        if self._translation_enabled:
            self._request_romanization()

    def _request_romanization(self):
        missing = [line.text for line in self._sync_engine.lines if not line.translation]
        if missing:
            self._lyrics_fetcher.request_romanization(missing)

    def _on_romanization_ready(self, translations):
        if self._translation_enabled:
            for line in self._sync_engine.lines:
                if line.text in translations:
                    line.translation = translations[line.text]
            self._overlay.update_translations(translations)

    def _set_romanization(self, enabled: bool):
        changed = enabled != self._translation_enabled
        self._translation_enabled = enabled
        if self._settings_manager.get("translation_enabled") != enabled:
            self._settings_manager.set("translation_enabled", enabled)
        self._lyrics_fetcher.set_romanization_enabled(enabled)
        self._settings_panel.set_romanization_checked(enabled)
        self._tray.romanization_action.setChecked(enabled)
        self._overlay.set_romanization_checked(enabled)
        self._overlay.set_translation_enabled(enabled)
        if changed and enabled:
            self._request_romanization()

    def _on_lyrics_error(self, error: str):
        if self._current_track:
            self._overlay.show_no_lyrics(self._current_track.title, self._current_track.artist,
                                         self._lyrics_fetcher.last_error_kind)
        self._overlay.set_status(f"⚠ {error}")

    def _search_current_track(self):
        self.show_settings()
        track = self._current_track
        self._settings_panel.prefill_search(track.title if track else "", track.artist if track else "")

    def _has_live_track(self):
        media = self._media_handler._current_media
        return media is not None and media.source == "smtc"

    def _on_manual_search(self, title: str, artist: str):
        if self._has_live_track():
            self._track_overrides[self._current_track_key] = {"search": (title, artist)}
            self._load_current_track(bypass_cache=True)
        else:
            self._media_handler.set_manual_song(title, artist)

    def _open_local_lrc(self):
        path, _ = QFileDialog.getOpenFileName(None, "Open Local Lyrics", "", "Lyrics Files (*.lrc *.txt)")
        if not path:
            return
        lines, synced, error = load_local_lrc_file(path)
        if error:
            self._overlay.manually_hidden = False
            self._overlay.show()
            if self._overlay._is_mini_mode:
                self._overlay.toggle_mini_mode()
            self._overlay.set_status(f"⚠ {error}")
            return
        label = os.path.basename(path)
        if self._has_live_track():
            self._track_overrides[self._current_track_key] = {"local": (lines, synced, label)}
            self._apply_local_lyrics(lines, synced, label)
        else:
            # set_manual_song emits song_changed synchronously. Skip online lookup.
            self._pending_local = (lines, synced, label)
            self._media_handler.set_manual_song(os.path.splitext(label)[0])

    def _apply_local_lyrics(self, lines, is_synced, label):
        self._lyrics_fetcher.invalidate_requests()
        self._display_lines(lines, is_synced, f"Local · {label}")

    def _retry_current_track(self):
        self._track_overrides.pop(self._current_track_key, None)
        self._load_current_track(bypass_cache=True)

    def _on_manual_clear(self):
        self._track_overrides.pop(self._current_track_key, None)
        if self._has_live_track():
            self._load_current_track()
        else:
            self._lyrics_fetcher.invalidate_requests()
            self._media_handler.clear_manual()

    # ──────────────────────────────────────────────────────────
    # Sync Timer (50ms tick)
    # ──────────────────────────────────────────────────────────

    def _sync_tick(self, force=False):
        """
        Called every 50ms to update the lyric display.
        
        Gets the estimated playback position from MediaHandler,
        queries the SyncEngine for the current lyric context,
        and updates the overlay if the line has changed.
        """
        if not self._sync_engine.has_lyrics:
            return

        if not self._sync_engine.is_synced:
            if force:
                self._overlay.update_lyrics(self._sync_engine.get_context(0))
            return

        position_ms = self._media_handler._last_position_ms
        if self._media_handler._is_playing:
            position_ms += int((time.time() - self._media_handler._last_position_time) * 1000)
        elif not force:
            return
        offsets = self._settings_manager.get("song_offsets", {})
        adjusted = max(0, position_ms + self._settings_manager.get("global_offset_ms", 0)
                       + offsets.get(self._current_track_key, 0))
        context = self._sync_engine.get_context(adjusted)
        if self._sync_engine.has_line_changed(adjusted) or force:
            self._overlay.update_lyrics(context)
        else:
            self._overlay.update_karaoke_progress(context.progress)

    # ──────────────────────────────────────────────────────────
    # Settings Application
    # ──────────────────────────────────────────────────────────

    def _apply_settings(self, settings: dict):
        """Apply a settings dictionary to all components."""
        # Overlay appearance
        self._overlay.set_font_size(settings.get("font_size", 28))
        self._overlay.set_font_family(settings.get("font_family", "Segoe UI"))
        self._overlay.set_font_color(settings.get("font_color", "#FFFFFF"))
        self._overlay.set_overlay_opacity(settings.get("overlay_opacity", 0.95))
        self._overlay.set_bg_opacity(settings.get("bg_opacity", 0.55))
        self._overlay.set_alignment(settings.get("alignment", "center"))
        self._overlay.set_animations_enabled(settings.get("animations_enabled", True))
        self._overlay.set_always_on_top(settings.get("always_on_top", True))
        self._overlay.set_auto_hide(settings.get("auto_hide", True))

        for button in getattr(self._overlay, "transport", ()):
            button.setVisible(settings.get("transport", True))
        if hasattr(self._overlay, "studio"):
            self._overlay.studio.faded = None

        self._lyrics_fetcher.set_secondary_provider_enabled(settings.get("secondary_provider_enabled", False))
        self._set_romanization(settings.get("translation_enabled", True))

        # Check dynamic theme setting
        if not settings.get("dynamic_theme", True):
            self._overlay.reset_theme_colors()
        elif self._current_track and hasattr(self._current_track, 'thumbnail_bytes') and self._current_track.thumbnail_bytes:
            image = QImage()
            if image.loadFromData(self._current_track.thumbnail_bytes):
                self._apply_dynamic_theme(image)

        # Click-through
        click_through = settings.get("click_through", False)
        if click_through != self._click_through:
            self._click_through = click_through
            self._overlay.set_click_through(click_through)

        # Force immediate visual update on settings change (e.g. alignment or offsets)
        self._sync_tick(force=True)

    # ──────────────────────────────────────────────────────────
    # Public Actions (called by shortcuts / tray / settings)
    # ──────────────────────────────────────────────────────────

    def toggle_overlay(self):
        """Toggle overlay visibility."""
        self._overlay.toggle_visibility()

    def show_settings(self):
        """Show the settings panel next to the overlay."""
        self._settings_panel.show_next_to(self._overlay.geometry())

    def increase_font(self):
        """Increase font size by 2."""
        current = self._settings_manager.get("font_size", 28)
        new_size = min(72, current + 2)
        self._settings_manager.set("font_size", new_size)
        self._overlay.set_font_size(new_size)

    def decrease_font(self):
        """Decrease font size by 2."""
        current = self._settings_manager.get("font_size", 28)
        new_size = max(12, current - 2)
        self._settings_manager.set("font_size", new_size)
        self._overlay.set_font_size(new_size)

    def increase_offset(self):
        """Advance track-specific lyrics by 500ms (+0.5s offset)."""
        if not self._current_track_key:
            return
        
        offsets = self._settings_manager.get("song_offsets", {})
        track_ms = offsets.get(self._current_track_key, 0) + 500
        offsets[self._current_track_key] = track_ms
        self._settings_manager.set("song_offsets", offsets)
        
        # Update UI slider
        self._settings_panel.set_current_track(self._current_track_key)
        self._overlay.set_status(f"⏱ Track: {track_ms / 1000:+.1f}s")
        self._sync_tick()

    def decrease_offset(self):
        """Delay track-specific lyrics by 500ms (-0.5s offset)."""
        if not self._current_track_key:
            return
            
        offsets = self._settings_manager.get("song_offsets", {})
        track_ms = offsets.get(self._current_track_key, 0) - 500
        offsets[self._current_track_key] = track_ms
        self._settings_manager.set("song_offsets", offsets)
        
        # Update UI slider
        self._settings_panel.set_current_track(self._current_track_key)
        self._overlay.set_status(f"⏱ Track: {track_ms / 1000:+.1f}s")
        self._sync_tick()

    def adjust_track_offset(self, clicked_timestamp_ms: int):
        """Adjust the track offset so the clicked lyric line aligns with current playback."""
        if not self._current_track or not self._current_track_key:
            return

        # Get current playback position
        if self._media_handler._is_playing:
            elapsed = (time.time() - self._media_handler._last_position_time) * 1000
            position_ms = int(self._media_handler._last_position_ms + elapsed)
        else:
            position_ms = self._media_handler._last_position_ms

        global_offset = self._settings_manager.get("global_offset_ms", 0)

        # Calculate new track offset
        # adjusted_position = position_ms + global_offset + new_track_offset = clicked_timestamp_ms
        new_track_offset = clicked_timestamp_ms - position_ms - global_offset

        # Save offset
        offsets = self._settings_manager.get("song_offsets", {})
        offsets[self._current_track_key] = new_track_offset
        self._settings_manager.set("song_offsets", offsets)

        # Update UI slider
        self._settings_panel.set_current_track(self._current_track_key)
        
        # Show status message
        self._overlay.set_status(f"⏱ Synced! Offset: {new_track_offset / 1000:+.1f}s")
        
        # Immediate update
        self._sync_tick()

    def toggle_mini_mode(self):
        """Toggle mini mode on the overlay."""
        self._overlay.toggle_mini_mode()

    def toggle_click_through(self):
        """Toggle click-through mode."""
        self._click_through = not self._click_through
        self._overlay.set_click_through(self._click_through)
        self._settings_manager.set("click_through", self._click_through)
        self._settings_panel.set_click_through_checked(self._click_through)

    def quit(self):
        """Clean up and quit the application."""
        print("[App] Shutting down...")
        self._sync_timer.stop()
        self._media_handler.cleanup()
        self._lyrics_fetcher.cleanup()
        self._shortcuts.unregister()
        QApplication.quit()


# ──────────────────────────────────────────────────────────────
# Entry Point
# ──────────────────────────────────────────────────────────────

def main():
    """Application entry point."""
    # When running as frozen exe, set working directory to exe location
    if getattr(sys, 'frozen', False):
        os.chdir(os.path.dirname(sys.executable))

    # Create QApplication
    app = QApplication(sys.argv)
    app.setApplicationName("VibeLyrics")
    app.setApplicationDisplayName("VibeLyrics")
    app.setQuitOnLastWindowClosed(False)  # Keep running in tray

    # Apply dark theme
    apply_dark_theme(app)

    # Set default font
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Create and start the app controller
    controller = VibeLyricsApp()
    controller.start()

    # Run event loop
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
