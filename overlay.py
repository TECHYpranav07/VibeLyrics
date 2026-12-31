"""
overlay.py — Floating Lyrics Overlay Window

The main visual component of VibeLyrics. Displays lyrics as a floating,
transparent, always-on-top overlay that works on top of any application.

Features:
    - Glassmorphism UI with rounded corners
    - 3-line lyric display (previous / current / next)
    - Smooth fade + slide animations
    - Draggable and resizable
    - Click-through mode (Windows)
    - Mini mode (single-line compact)
    - Karaoke word highlighting
    - Adjustable opacity, font, and colors
"""

import sys
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QGraphicsOpacityEffect,
    QSizeGrip, QApplication, QScrollArea, QFrame, QPushButton,
)
from PyQt6.QtCore import (
    Qt, QPropertyAnimation, QEasingCurve, QPoint, QRect, QSize,
    pyqtSignal, QParallelAnimationGroup, QSequentialAnimationGroup,
    QTimer, pyqtProperty, QSignalBlocker,
)
from PyQt6.QtGui import (
    QPainter, QColor, QPainterPath, QFont, QLinearGradient,
    QBrush, QPen, QFontMetrics, QCursor,
)

from lrc_parser import LyricContext, LyricLine


# ──────────────────────────────────────────────────────────────
# Clickable Lyric Row for Sync List
# ──────────────────────────────────────────────────────────────

class ClickableLyricRow(QFrame):
    """A clickable row in the lyrics sync list."""
    clicked = pyqtSignal(int)  # Emits timestamp_ms

    def __init__(self, line: LyricLine, index: int, parent=None, is_synced: bool = True):
        super().__init__(parent)
        self.line = line
        self.index = index
        self.timestamp_ms = line.timestamp_ms
        self._is_synced = is_synced
        self._is_current = False

        if self._is_synced:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFrameShape(QFrame.Shape.NoFrame)

        # Layout
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        # Format timestamp: mm:ss (only for synced lyrics)
        total_seconds = line.timestamp_ms // 1000
        minutes = total_seconds // 60
        seconds = total_seconds % 60
        time_str = f"{minutes:02d}:{seconds:02d}"

        self.time_label = QLabel(time_str, self)
        self.time_label.setStyleSheet(
            "color: rgba(255, 255, 255, 0.4); font-size: 11px; font-family: 'Consolas', 'Courier New', monospace;"
        )
        self.time_label.setVisible(self._is_synced)
        layout.addWidget(self.time_label)

        # Text layout (original + translation)
        text_widget = QWidget(self)
        text_layout = QVBoxLayout(text_widget)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        display_text = line.translation if line.translation else line.text
        self.text_label = QLabel(display_text, text_widget)
        self.text_label.setWordWrap(True)
        self.text_label.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 500;")
        text_layout.addWidget(self.text_label)

        self.text_label.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_label = QLabel(text_widget)
        self.sub_label.setTextFormat(Qt.TextFormat.PlainText)
        self.sub_label.setWordWrap(True)
        self.sub_label.setStyleSheet("color: rgba(255, 255, 255, 0.5); font-size: 10px;")
        text_layout.addWidget(self.sub_label)

        layout.addWidget(text_widget, stretch=1)
        self.refresh_translation(True)
        self.update_style()

    def refresh_translation(self, enabled):
        translation = self.line.translation if enabled else None
        self.text_label.setText(translation or self.line.text)
        self.sub_label.setText(self.line.text if translation else "")
        self.sub_label.setVisible(bool(translation))

    def set_current(self, is_current: bool):
        if self._is_current != is_current:
            self._is_current = is_current
            self.update_style()

    def update_style(self):
        if self._is_current:
            self.setStyleSheet("""
                ClickableLyricRow {
                    background: rgba(124, 58, 237, 0.25);
                    border: 1px solid rgba(124, 58, 237, 0.5);
                    border-radius: 6px;
                }
            """)
            self.time_label.setStyleSheet(
                "color: #A855F7; font-size: 11px; font-family: 'Consolas', 'Courier New', monospace; font-weight: bold;"
            )
        else:
            self.setStyleSheet("""
                ClickableLyricRow {
                    background: transparent;
                    border: 1px solid transparent;
                    border-radius: 6px;
                }
                ClickableLyricRow:hover {
                    background: rgba(255, 255, 255, 0.08);
                    border: 1px solid rgba(255, 255, 255, 0.1);
                }
            """)
            self.time_label.setStyleSheet(
                "color: rgba(255, 255, 255, 0.4); font-size: 11px; font-family: 'Consolas', 'Courier New', monospace;"
            )

    def mousePressEvent(self, event):
        if self._is_synced and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.timestamp_ms)
            event.accept()
        else:
            super().mousePressEvent(event)


# ──────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────

DEFAULT_FONT_SIZE = 28
DEFAULT_FONT_FAMILY = "Segoe UI"
DEFAULT_FONT_COLOR = "#FFFFFF"
DEFAULT_BG_OPACITY = 0.55
DEFAULT_OVERLAY_OPACITY = 0.95
DEFAULT_CORNER_RADIUS = 20
ANIMATION_DURATION = 300  # milliseconds


# ──────────────────────────────────────────────────────────────
# Animated Lyric Label
# ──────────────────────────────────────────────────────────────

class LyricLabel(QWidget):
    """
    Custom label for displaying a single lyric line with:
    - Fade in/out animations
    - Slide up/down animations
    - Karaoke-style progressive word highlighting
    - Customizable font, color, and opacity
    """

    def __init__(self, role: str = "current", parent=None):
        """
        Args:
            role: "previous", "current", or "next" — determines styling
        """
        super().__init__(parent)
        self._role = role
        self._text = ""
        self._translation = ""
        self._accent_color = QColor("#7C3AED")
        self._font_size = DEFAULT_FONT_SIZE
        self._font_family = DEFAULT_FONT_FAMILY
        self._font_color = QColor(DEFAULT_FONT_COLOR)
        self._karaoke_progress = 0.0  # 0.0–1.0 for word highlighting
        self._base_opacity = self._get_role_opacity()
        self._alignment = Qt.AlignmentFlag.AlignCenter
        self._animations_enabled = True
        self._translation_enabled = True

        # Opacity effect for fade animations
        self._opacity_effect = QGraphicsOpacityEffect(self)
        self._opacity_effect.setOpacity(self._base_opacity)
        self.setGraphicsEffect(self._opacity_effect)

        # Size based on role
        self._update_font_metrics()

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def _get_role_opacity(self) -> float:
        """Get the default opacity based on the label's role."""
        if self._role == "current":
            return 1.0
        elif self._role == "previous":
            return 0.35
        else:  # next
            return 0.35

    def _get_role_font_scale(self) -> float:
        """Get the font size scale based on the label's role."""
        if self._role == "current":
            return 1.0
        else:
            return 0.65

    def set_text(self, text: str, translation: str = "", animate: bool = True):
        """Update the displayed text with optional animation."""
        translation = translation or ""
        if (text, translation) == getattr(self, "_target", ("", "")):
            return
        self._target = (text, translation)
        for animation in getattr(self, "_current_anim", ()):
            animation.stop()
        self._opacity_effect.setOpacity(self._base_opacity)
        if text == self._text and translation == self._translation:
            return

        if animate and self._animations_enabled and text:
            self._animate_text_change(text, translation)
        else:
            self._text = text
            self._translation = translation
            self._karaoke_progress = 0.0
            self._update_font_metrics()
            self.update()

    def update_translation(self, translations):
        text, _ = getattr(self, "_target", (self._text, self._translation))
        if text in translations:
            progress = self._karaoke_progress
            self.set_text(text, translations[text], animate=False)
            self._karaoke_progress = progress

    def _animate_text_change(self, new_text: str, new_translation: str):
        """Animate the transition between lyric lines."""
        # Fade out → change text → fade in
        fade_out = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        fade_out.setDuration(ANIMATION_DURATION // 2)
        fade_out.setStartValue(self._opacity_effect.opacity())
        fade_out.setEndValue(0.0)
        fade_out.setEasingCurve(QEasingCurve.Type.InQuad)

        fade_in = QPropertyAnimation(self._opacity_effect, b"opacity", self)
        fade_in.setDuration(ANIMATION_DURATION // 2)
        fade_in.setStartValue(0.0)
        fade_in.setEndValue(self._base_opacity)
        fade_in.setEasingCurve(QEasingCurve.Type.OutQuad)

        def on_fade_out_finished():
            self._text = new_text
            self._translation = new_translation
            self._karaoke_progress = 0.0
            self._update_font_metrics()
            self.update()
            fade_in.start()

        fade_out.finished.connect(on_fade_out_finished)
        fade_out.start()

        # Keep reference to prevent garbage collection
        self._current_anim = (fade_out, fade_in)

    def set_accent_color(self, color: QColor):
        """Set accent color for karaoke text highlight."""
        self._accent_color = color
        self.update()

    def set_translation_enabled(self, enabled: bool):
        """Enable or disable translation display."""
        self._translation_enabled = enabled
        self._update_font_metrics()
        self.update()

    def set_karaoke_progress(self, progress: float):
        """Set karaoke highlighting progress (0.0 to 1.0)."""
        self._karaoke_progress = max(0.0, min(1.0, progress))
        if self._role == "current":
            self.update()

    def set_font_size(self, size: int):
        """Update the font size."""
        if self._font_size == size:
            return
        self._font_size = size
        self._update_font_metrics()
        self.update()

    def set_font_family(self, family: str):
        """Update the font family."""
        self._font_family = family
        self._update_font_metrics()
        self.update()

    def set_font_color(self, color: QColor):
        """Update the font color."""
        self._font_color = color
        self.update()

    def set_alignment(self, alignment: Qt.AlignmentFlag):
        """Set text alignment."""
        self._alignment = alignment
        self.update()

    def set_animations_enabled(self, enabled: bool):
        """Enable or disable animations."""
        self._animations_enabled = enabled

    def _update_font_metrics(self):
        """Recalculate minimum height based on font."""
        scale = self._get_role_font_scale()
        font = QFont(self._font_family, int(self._font_size * scale))
        font.setWeight(QFont.Weight.Bold if self._role == "current" else QFont.Weight.Normal)
        metrics = QFontMetrics(font)
        
        height = metrics.height() + 12
        if hasattr(self, '_translation') and self._translation and getattr(self, '_translation_enabled', True):
            trans_font = QFont(self._font_family, max(6, int(self._font_size * scale * 0.52)))
            trans_metrics = QFontMetrics(trans_font)
            height += trans_metrics.height() + 3
            
        self.setMinimumHeight(height)

    def paintEvent(self, event):
        """Custom paint for the lyric text with karaoke highlighting and optional translation."""
        if not self._text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        scale = self._get_role_font_scale()
        base_size = int(self._font_size * scale)
        
        # Configure original text font
        font = QFont(self._font_family, base_size)
        if self._role == "current":
            font.setWeight(QFont.Weight.Bold)
        else:
            font.setWeight(QFont.Weight.Normal)
            
        rect = self.rect().adjusted(20, 0, -20, 0)
        
        # Auto-fit original text size to width
        metrics = QFontMetrics(font)
        text_width = metrics.horizontalAdvance(self._text)
        max_width = rect.width()
        
        if text_width > max_width and max_width > 0:
            fit_ratio = max_width / text_width
            final_size = max(8, int(base_size * fit_ratio))
            font.setPointSize(final_size)
            metrics = QFontMetrics(font)
            text_width = metrics.horizontalAdvance(self._text)
            
        painter.setFont(font)
        
        # Determine rendering rectangles
        if hasattr(self, '_translation') and self._translation and getattr(self, '_translation_enabled', True):
            # Render bilingual: Romanization on top (primary), original on bottom (secondary)
            
            # Setup primary font (same base size as single-line mode) and calculate primary text (Romanization)
            prim_font = QFont(self._font_family, base_size)
            prim_font.setWeight(QFont.Weight.Bold if self._role == "current" else QFont.Weight.Normal)
            prim_text = self._translation
            
            # Auto-fit primary text (Romanization) to width
            prim_metrics = QFontMetrics(prim_font)
            prim_width = prim_metrics.horizontalAdvance(prim_text)
            
            if prim_width > max_width and max_width > 0:
                prim_fit_ratio = max_width / prim_width
                prim_final_size = max(8, int(base_size * prim_fit_ratio))
                prim_font.setPointSize(prim_final_size)
                prim_metrics = QFontMetrics(prim_font)
                prim_width = prim_metrics.horizontalAdvance(prim_text)
                
            # Setup secondary font (smaller, normal weight) and calculate secondary text (original Japanese)
            sec_scale = scale * 0.52
            sec_base_size = max(6, int(self._font_size * sec_scale))
            sec_font = QFont(self._font_family, sec_base_size)
            sec_font.setWeight(QFont.Weight.Normal)
            sec_text = self._text
            
            # Auto-fit secondary text (original) to width
            sec_metrics = QFontMetrics(sec_font)
            sec_width = sec_metrics.horizontalAdvance(sec_text)
            
            if sec_width > max_width and max_width > 0:
                sec_fit_ratio = max_width / sec_width
                sec_final_size = max(6, int(sec_base_size * sec_fit_ratio))
                sec_font.setPointSize(sec_final_size)
                sec_metrics = QFontMetrics(sec_font)
                sec_width = sec_metrics.horizontalAdvance(sec_text)
                
            # Total text block height
            total_height = prim_metrics.height() + sec_metrics.height() + 3
            start_y = rect.y() + (rect.height() - total_height) // 2
            
            prim_rect = QRect(rect.x(), start_y, rect.width(), prim_metrics.height())
            sec_rect = QRect(rect.x(), start_y + prim_metrics.height() + 3, rect.width(), sec_metrics.height())
            
            # --- Draw Primary Text (Romanization / Translation) ---
            painter.setFont(prim_font)
            if self._role == "current" and self._karaoke_progress > 0.01:
                # Karaoke drawing
                if self._alignment == Qt.AlignmentFlag.AlignCenter:
                    text_x = prim_rect.x() + (prim_rect.width() - prim_width) // 2
                elif self._alignment == Qt.AlignmentFlag.AlignRight:
                    text_x = prim_rect.x() + prim_rect.width() - prim_width
                else:
                    text_x = prim_rect.x()
                text_y = prim_rect.y() + prim_metrics.ascent()
                
                # Shadow
                painter.setPen(QColor(self._font_color.red(), self._font_color.green(), self._font_color.blue(), 40))
                painter.drawText(text_x + 2, text_y + 2, prim_text)
                
                # Unhighlighted
                dim_color = QColor(self._font_color)
                dim_color.setAlpha(100)
                painter.setPen(dim_color)
                painter.drawText(text_x, text_y, prim_text)
                
                # Highlighted
                highlight_width = int(prim_width * self._karaoke_progress)
                painter.save()
                painter.setClipRect(text_x, 0, highlight_width, self.height())
                accent = getattr(self, '_accent_color', QColor("#7C3AED"))
                painter.setPen(accent)
                painter.drawText(text_x, text_y, prim_text)
                painter.restore()
            else:
                # Standard drawing for primary
                shadow_color = QColor(0, 0, 0, 80)
                painter.setPen(shadow_color)
                painter.drawText(prim_rect.adjusted(2, 2, 2, 2), self._alignment | Qt.AlignmentFlag.AlignVCenter, prim_text)
                
                painter.setPen(self._font_color)
                painter.drawText(prim_rect, self._alignment | Qt.AlignmentFlag.AlignVCenter, prim_text)
                
            # --- Draw Secondary Text (Original Japanese) ---
            painter.setFont(sec_font)
            sec_color = QColor(self._font_color)
            sec_color.setAlpha(160) # Slightly dimmed
            
            shadow_color = QColor(0, 0, 0, 60)
            painter.setPen(shadow_color)
            painter.drawText(sec_rect.adjusted(1, 1, 1, 1), self._alignment | Qt.AlignmentFlag.AlignVCenter, sec_text)
            
            painter.setPen(sec_color)
            painter.drawText(sec_rect, self._alignment | Qt.AlignmentFlag.AlignVCenter, sec_text)
            
        else:
            # Standard single-line rendering
            if self._role == "current" and self._karaoke_progress > 0.01:
                # Karaoke drawing
                if self._alignment == Qt.AlignmentFlag.AlignCenter:
                    text_x = rect.x() + (rect.width() - text_width) // 2
                elif self._alignment == Qt.AlignmentFlag.AlignRight:
                    text_x = rect.x() + rect.width() - text_width
                else:
                    text_x = rect.x()
                text_y = rect.y() + (rect.height() + metrics.ascent() - metrics.descent()) // 2
                
                # Shadow
                painter.setPen(QColor(self._font_color.red(), self._font_color.green(), self._font_color.blue(), 40))
                painter.drawText(text_x + 2, text_y + 2, self._text)
                
                # Unhighlighted
                dim_color = QColor(self._font_color)
                dim_color.setAlpha(100)
                painter.setPen(dim_color)
                painter.drawText(text_x, text_y, self._text)
                
                # Highlighted
                highlight_width = int(text_width * self._karaoke_progress)
                painter.save()
                painter.setClipRect(text_x, 0, highlight_width, self.height())
                accent = getattr(self, '_accent_color', QColor("#7C3AED"))
                painter.setPen(accent)
                painter.drawText(text_x, text_y, self._text)
                painter.restore()
            else:
                # Standard text rendering
                shadow_color = QColor(0, 0, 0, 80)
                painter.setPen(shadow_color)
                painter.drawText(rect.adjusted(2, 2, 2, 2), self._alignment | Qt.AlignmentFlag.AlignVCenter, self._text)
                
                painter.setPen(self._font_color)
                painter.drawText(rect, self._alignment | Qt.AlignmentFlag.AlignVCenter, self._text)

        painter.end()


# ──────────────────────────────────────────────────────────────
# Status Bar (bottom of overlay)
# ──────────────────────────────────────────────────────────────

class StatusBar(QWidget):
    """Small status bar showing current song info and detection status."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._font_size = 11
        self.setFixedHeight(22)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_text(self, text: str):
        self._text = text
        self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(DEFAULT_FONT_FAMILY, self._font_size)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 100))
        painter.drawText(self.rect().adjusted(20, 0, -20, 0),
                         Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter,
                         self._text)
        painter.end()


# ──────────────────────────────────────────────────────────────
# Main Overlay Window
# ──────────────────────────────────────────────────────────────

class OverlayWindow(QWidget):
    """
    The main floating overlay window for displaying lyrics.
    
    Features:
        - Frameless, transparent, always-on-top
        - Glassmorphism background
    Signals:
        visibility_changed(bool): Emitted when overlay is shown/hidden
        settings_requested: Emitted when user double-clicks overlay
        lyric_line_clicked: Emitted when a lyric line is clicked in the list (timestamp_ms)
    """

    visibility_changed = pyqtSignal(bool)
    settings_requested = pyqtSignal()
    lyric_line_clicked = pyqtSignal(int)
    search_requested = pyqtSignal()
    open_lrc_requested = pyqtSignal()
    retry_requested = pyqtSignal()
    romanization_toggled = pyqtSignal(bool)
    first_run_dismissed = pyqtSignal()

    def __init__(self):
        super().__init__()

        # ── Window properties ──
        self._setup_window_flags()

        # ── State ──
        self._bg_opacity = DEFAULT_BG_OPACITY
        self._corner_radius = DEFAULT_CORNER_RADIUS
        self._is_mini_mode = False
        self._click_through = False
        self._always_on_top = True
        self._dragging = False
        self._drag_position = QPoint()
        self._resizing = False
        self._resize_start = QPoint()
        self._resize_start_size = QSize()
        self._animations_enabled = True
        self._auto_hide = True
        self.manually_hidden = False
        self._is_idle = False
        self._accent_color = QColor("#7C3AED")
        self._glow_color = QColor("#1E1B4B")
        self._base_font_size = DEFAULT_FONT_SIZE
        self._lyric_rows = []
        self._raw_lyric_lines = []
        self._translation_enabled = True

        # Enable mouse tracking for hover events
        self.setMouseTracking(True)

        # ── Layout ──
        self._setup_ui()

        # ── Position: center bottom of primary screen ──
        self._center_on_screen()

    def _setup_window_flags(self):
        """Configure window flags for floating overlay behavior."""
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool  # Don't show in taskbar
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        # Minimum and default sizes — compact to avoid being intrusive
        self.setMinimumSize(350, 100)
        self.resize(650, 180)

    def _setup_ui(self):
        """Build the lyric display layout with expandable list."""
        # Main layout
        self._main_layout = QVBoxLayout(self)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        # Container widget (for content inside the glassmorphism panel)
        self._container = QWidget(self)
        self._container_layout = QHBoxLayout(self._container)
        self._container_layout.setContentsMargins(15, 10, 15, 8)
        self._container_layout.setSpacing(15)

        # ── Left Column: Lyrics Display ──
        self._left_widget = QWidget(self)
        left_layout = QVBoxLayout(self._left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(4)

        # Setup Hover Toolbar
        self._setup_toolbar()
        left_layout.addWidget(self._toolbar)

        # Lyric labels
        self._prev_label = LyricLabel("previous", self)
        self._curr_label = LyricLabel("current", self)
        self._next_label = LyricLabel("next", self)

        left_layout.addWidget(self._prev_label)
        left_layout.addWidget(self._curr_label, stretch=2)
        left_layout.addWidget(self._next_label)

        self._recovery_bar = QWidget()
        actions = QHBoxLayout(self._recovery_bar)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        for caption, signal in (("Search", self.search_requested),
                                ("Open LRC", self.open_lrc_requested),
                                ("Retry", self.retry_requested)):
            button = QPushButton(caption)
            button.setStyleSheet(self._get_normal_btn_style())
            button.clicked.connect(signal)
            actions.addWidget(button)
        actions.addStretch()
        left_layout.addWidget(self._recovery_bar)
        self._recovery_bar.hide()

        self._first_run_tip = QWidget()
        tip_layout = QHBoxLayout(self._first_run_tip)
        tip_layout.setContentsMargins(4, 2, 4, 2)
        tip = QLabel("Play a song to get started. VibeLyrics auto-detects Spotify, YouTube, VLC & more. "
                     "Use Aa for romanization, or Ctrl+Shift+T / tray icon to exit click-through.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #ddd6fe; font-size: 12px;")
        tip_layout.addWidget(tip, 1)
        dismiss = QPushButton("Got it")
        dismiss.setStyleSheet(self._get_normal_btn_style())
        dismiss.clicked.connect(self.dismiss_first_run_tip)
        tip_layout.addWidget(dismiss)
        left_layout.addWidget(self._first_run_tip)
        self._first_run_tip.hide()

        # Status bar
        self._status_bar = StatusBar(self)
        left_layout.addWidget(self._status_bar)

        self._container_layout.addWidget(self._left_widget, stretch=2)

        # ── Right Column: Scrollable Lyric List ──
        self._setup_lyric_list()
        self._container_layout.addWidget(self._lyric_list_widget, stretch=1)
        self._lyric_list_widget.hide()  # Hidden by default

        self._main_layout.addWidget(self._container)

        # ── Resize grip (bottom-right corner) ──
        self._size_grip = QSizeGrip(self)
        self._size_grip.setFixedSize(16, 16)
        self._size_grip.setStyleSheet("background: transparent;")

    def _setup_toolbar(self):
        """Create the hover control toolbar."""
        self._toolbar = QWidget(self)
        self._toolbar.setFixedHeight(24)
        
        layout = QHBoxLayout(self._toolbar)
        layout.setContentsMargins(5, 0, 5, 0)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignRight)

        # Buttons
        import studio
        self.media_handler = None
        self.transport = []
        for symbol, tooltip, action in (
            ("⏮", "Previous track", "previous"),
            ("⏯", "Play or pause", "play_pause"),
            ("⏭", "Next track", "next"),
        ):
            button = QPushButton(symbol, self._toolbar)
            button.setToolTip(tooltip)
            button.setFixedWidth(36)
            button.clicked.connect(
                lambda checked, name=action: studio.dispatch_playback(name, self.media_handler)
            )
            self.transport.append(button)

        self._btn_romanization = QPushButton("Aa", self._toolbar)
        self._btn_romanization.setCheckable(True)
        self._btn_romanization.setToolTip("Show romanized lyrics")
        self._btn_romanization.toggled.connect(self.romanization_toggled)
        self._btn_list = QPushButton("📋 Lyrics List", self._toolbar)
        self._btn_settings = QPushButton("⚙ Settings", self._toolbar)
        self._btn_close = QPushButton("✕ Hide", self._toolbar)

        btn_style = self._get_normal_btn_style()
        for btn in (*self.transport, self._btn_romanization, self._btn_list, self._btn_settings, self._btn_close):
            btn.setStyleSheet(btn_style)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(btn)

        self._btn_list.clicked.connect(self._toggle_lyric_list)
        self._btn_settings.clicked.connect(self.settings_requested)
        self._btn_close.clicked.connect(self.toggle_visibility)

        self._toolbar.hide()

    def _setup_lyric_list(self):
        """Create the scrollable lyric list on the right side."""
        self._lyric_list_widget = QWidget(self)
        layout = QVBoxLayout(self._lyric_list_widget)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(6)

        header = QLabel("Sync List (Click line to sync)", self._lyric_list_widget)
        header.setStyleSheet("color: rgba(255, 255, 255, 0.7); font-size: 11px; font-weight: bold;")
        layout.addWidget(header)

        self._scroll_area = QScrollArea(self._lyric_list_widget)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll_area.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                background: rgba(255, 255, 255, 0.02);
                width: 6px;
                border-radius: 3px;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 0.15);
                border-radius: 3px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover {
                background: rgba(124, 58, 237, 0.5);
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        self._list_container = QWidget()
        self._list_container.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(4)
        self._list_layout.addStretch()

        self._scroll_area.setWidget(self._list_container)
        layout.addWidget(self._scroll_area)

    def _toggle_lyric_list(self):
        """Toggle the visibility of the scrollable lyric list."""
        if self._lyric_list_widget.isHidden():
            self._lyric_list_widget.show()
            self._btn_list.setStyleSheet(self._get_active_btn_style())
            self.resize(self.width() + 300, self.height())
        else:
            self._lyric_list_widget.hide()
            self._btn_list.setStyleSheet(self._get_normal_btn_style())
            self.resize(max(350, self.width() - 300), self.height())

    def set_lyrics_list(self, lines: list[LyricLine], is_synced: bool):
        """Populate the scrollable lyric list with the given lines."""
        if lines:
            self.hide_no_lyrics()
        # Clear existing rows
        for row in self._lyric_rows:
            self._list_layout.removeWidget(row)
            row.deleteLater()
        self._lyric_rows.clear()
        self._raw_lyric_lines = lines

        if not lines:
            self._lyric_list_widget.setEnabled(False)
            placeholder = QLabel("No lyrics available.", self._list_container)
            placeholder.setStyleSheet("color: rgba(255, 255, 255, 0.4); font-size: 11px; font-style: italic; padding: 10px;")
            self._list_layout.insertWidget(0, placeholder)
            self._lyric_rows.append(placeholder)
            return

        self._lyric_list_widget.setEnabled(True)

        offset = 0
        if not is_synced:
            banner = QLabel("Plain lyrics (unsynced — scroll to read all lines).", self._list_container)
            banner.setWordWrap(True)
            banner.setStyleSheet("color: rgba(255, 255, 255, 0.55); font-size: 11px; font-style: italic; padding: 6px 8px;")
            self._list_layout.insertWidget(0, banner)
            self._lyric_rows.append(banner)
            offset = 1

        for i, line in enumerate(lines):
            row = ClickableLyricRow(line, i, self._list_container, is_synced=is_synced)
            row.refresh_translation(self._translation_enabled)
            if is_synced:
                row.clicked.connect(self.lyric_line_clicked.emit)
            self._list_layout.insertWidget(i + offset, row)
            self._lyric_rows.append(row)

    def _scroll_to_widget(self, widget: QWidget):
        """Scroll the QScrollArea to center the given widget smoothly."""
        scroll_bar = self._scroll_area.verticalScrollBar()
        if not scroll_bar:
            return

        widget_y = widget.mapTo(self._list_container, QPoint(0, 0)).y()
        widget_height = widget.height()
        viewport_height = self._scroll_area.viewport().height()

        target_scroll_val = widget_y - (viewport_height - widget_height) // 2

        if self._animations_enabled:
            if hasattr(self, '_scroll_animation') and self._scroll_animation.state() == QPropertyAnimation.State.Running:
                self._scroll_animation.stop()
            self._scroll_animation = QPropertyAnimation(scroll_bar, b"value", self)
            self._scroll_animation.setDuration(200)
            self._scroll_animation.setStartValue(scroll_bar.value())
            self._scroll_animation.setEndValue(target_scroll_val)
            self._scroll_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._scroll_animation.start()
        else:
            scroll_bar.setValue(target_scroll_val)

    def _get_normal_btn_style(self) -> str:
        return """
            QPushButton {
                background: rgba(255, 255, 255, 0.08);
                color: #E0E0E0;
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(124, 58, 237, 0.3);
                border-color: rgba(124, 58, 237, 0.5);
                color: #FFFFFF;
            }
            QPushButton:checked, QPushButton:pressed {
                background: rgba(124, 58, 237, 0.5);
            }
        """

    def _get_active_btn_style(self) -> str:
        return """
            QPushButton {
                background: rgba(124, 58, 237, 0.4);
                color: #FFFFFF;
                border: 1px solid rgba(124, 58, 237, 0.6);
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(124, 58, 237, 0.5);
                border-color: rgba(124, 58, 237, 0.7);
            }
            QPushButton:checked, QPushButton:pressed {
                background: rgba(124, 58, 237, 0.7);
            }
        """

    def _center_on_screen(self):
        """Position the overlay at the bottom-right of the primary screen (near tray)."""
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + geo.width() - self.width() - 20  # 20px from right edge
            y = geo.y() + geo.height() - self.height() - 20  # 20px from bottom
            self.move(x, y)

    # ──────────────────────────────────────────────────────────
    # Painting — Glassmorphism Background
    # ──────────────────────────────────────────────────────────

    def paintEvent(self, event):
        """
        Custom paint for the glassmorphism background.
        
        Draws a semi-transparent rounded rectangle with:
        - Dark background blended with cover art glow
        - Subtle gradient overlay
        - Thin border with accent-tinted low opacity
        - Inner shadow and drag/resize visual grip
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        radius = self._corner_radius

        # ── Background path (rounded rectangle) ──
        path = QPainterPath()
        path.addRoundedRect(
            float(rect.x()), float(rect.y()),
            float(rect.width()), float(rect.height()),
            radius, radius
        )

        bg_alpha = int(self._bg_opacity * 255)

        # Mix/blend dynamic glow color into the background gradient
        c1 = QColor(25, 25, 40)
        c2 = QColor(8, 8, 16)
        if hasattr(self, '_glow_color') and self._glow_color:
            # Blend 25% of the dynamic glow color with base dark values
            c1 = self._blend_colors(QColor(25, 25, 40), self._glow_color, 0.25)
            c2 = self._blend_colors(QColor(8, 8, 16), self._glow_color, 0.25)

        c1.setAlpha(bg_alpha)
        c2.setAlpha(bg_alpha)

        gradient = QLinearGradient(0, 0, 0, rect.height())
        gradient.setColorAt(0.0, c1)
        gradient.setColorAt(1.0, c2)

        painter.fillPath(path, QBrush(gradient))

        # ── Border (subtle tint from accent color) ──
        border_color = QColor(255, 255, 255, 25)
        if hasattr(self, '_accent_color') and self._accent_color:
            border_color = QColor(self._accent_color)
            border_color.setAlpha(40) # Subtle accent glow border

        border_pen = QPen(border_color, 1.0)
        painter.setPen(border_pen)
        painter.drawPath(path)

        # ── Top highlight line (glass reflection effect) ──
        highlight_path = QPainterPath()
        highlight_path.addRoundedRect(
            float(rect.x() + 1), float(rect.y() + 1),
            float(rect.width() - 2), float(rect.height() // 3),
            radius, radius
        )
        highlight_gradient = QLinearGradient(0, 0, 0, rect.height() // 3)
        highlight_gradient.setColorAt(0.0, QColor(255, 255, 255, 12))
        highlight_gradient.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(highlight_path, QBrush(highlight_gradient))

        # ── Subtle Drag/Resize grip visual indicator (diagonal lines in bottom right) ──
        w, h = rect.width(), rect.height()
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1.5))
        painter.drawLine(w - 12, h - 4, w - 4, h - 12)
        painter.drawLine(w - 8, h - 4, w - 4, h - 8)
        painter.drawLine(w - 4, h - 4, w - 4, h - 4)

        painter.end()

    def _blend_colors(self, color1: QColor, color2: QColor, ratio: float) -> QColor:
        """Linearly interpolate between two colors."""
        r = int(color1.red() * (1 - ratio) + color2.red() * ratio)
        g = int(color1.green() * (1 - ratio) + color2.green() * ratio)
        b = int(color1.blue() * (1 - ratio) + color2.blue() * ratio)
        return QColor(r, g, b)

    def resizeEvent(self, event):
        """Reposition size grip and scale fonts on window resize."""
        super().resizeEvent(event)
        self._scale_fonts()
        # Place grip at bottom-right
        self._size_grip.move(
            self.width() - self._size_grip.width(),
            self.height() - self._size_grip.height(),
        )

    # ──────────────────────────────────────────────────────────
    # Lyric Updates
    # ──────────────────────────────────────────────────────────

    def update_lyrics(self, context: LyricContext):
        """
        Update the 3-line lyrics display from a LyricContext.
        
        Args:
            context: The current lyric context from the sync engine
        """
        self.hide_no_lyrics()
        animate = self._animations_enabled

        # Previous line
        prev_text = context.previous.text if context.previous else ""
        prev_trans = getattr(context.previous, 'translation', "") if context.previous else ""
        self._prev_label.set_text(prev_text, prev_trans, animate=animate)

        # Current line
        curr_text = context.current.text if context.current else ""
        curr_trans = getattr(context.current, 'translation', "") if context.current else ""
        self._curr_label.set_text(curr_text, curr_trans, animate=animate)

        # Next line
        next_text = context.next.text if context.next else ""
        next_trans = getattr(context.next, 'translation', "") if context.next else ""
        self._next_label.set_text(next_text, next_trans, animate=animate)

        # Karaoke progress
        self._curr_label.set_karaoke_progress(context.progress)
        self._scale_fonts()

        # Update row highlights in the scroll list
        current_idx = context.current_index
        for row in self._lyric_rows:
            if isinstance(row, ClickableLyricRow):
                row.set_current(row.index == current_idx)

        # Auto-scroll to the current row
        if 0 <= current_idx < len(self._lyric_rows):
            target_row = self._lyric_rows[current_idx]
            if isinstance(target_row, ClickableLyricRow) and self._lyric_list_widget.isVisible():
                self._scroll_to_widget(target_row)

        # Show overlay if hidden during auto-hide idle
        if self._is_idle and curr_text:
            self._is_idle = False
            self.show()

    def update_karaoke_progress(self, progress: float):
        """Update just the karaoke highlighting progress."""
        self._curr_label.set_karaoke_progress(progress)

    def set_status(self, text: str):
        """Update the status bar text."""
        self._status_bar.set_text(text)

    def show_idle(self):
        """Show idle state (no lyrics / waiting for music)."""
        self._curr_label.set_text("♫ Waiting for music...", animate=False)
        self._prev_label.set_text("", animate=False)
        self._next_label.set_text("", animate=False)

    def show_no_lyrics(self, title: str = "", artist: str = "", error_kind: str = "not_found"):
        messages = {
            "not_found": ("No matching lyrics", "Check the spelling or open a local file."),
            "network": ("Network unavailable", "Check your connection and retry."),
            "timeout": ("Request timed out", "Try again or open a local file."),
            "instrumental": ("Instrumental track", "The provider marked this track as instrumental."),
        }
        heading, hint = messages.get(error_kind, messages["not_found"])
        self._prev_label.set_text(" — ".join(filter(None, (artist, title))), animate=False)
        self._curr_label.set_text(heading, animate=False)
        self._next_label.set_text(hint, animate=False)
        self._recovery_bar.show()
        self._fit_controls()

    def hide_no_lyrics(self):
        if not self._recovery_bar.isHidden():
            self._recovery_bar.hide()
            self._fit_controls()

    def _fit_controls(self):
        # Reserve space for transient controls even in single-line mode.
        extra = sum(w.sizeHint().height() + 4 for w in
                    (self._toolbar, self._recovery_bar, self._first_run_tip) if not w.isHidden())
        self.setMinimumHeight((70 if self._is_mini_mode else 145) + extra)
        self._scale_fonts()

    def show_first_run_tip(self):
        self._first_run_tip.show()
        self._fit_controls()
        self.show()

    def dismiss_first_run_tip(self):
        if not self._first_run_tip.isHidden():
            self._first_run_tip.hide()
            self._fit_controls()
            self.first_run_dismissed.emit()

    def set_romanization_checked(self, enabled: bool):
        with QSignalBlocker(self._btn_romanization):
            self._btn_romanization.setChecked(enabled)

    def update_translations(self, translations: dict[str, str]):
        for row in self._lyric_rows:
            if isinstance(row, ClickableLyricRow) and row.line.text in translations:
                row.line.translation = translations[row.line.text]
                row.refresh_translation(self._translation_enabled)
        for label in (self._prev_label, self._curr_label, self._next_label):
            label.update_translation(translations)
        self._scale_fonts()

    def show_plain_lyrics_message(self):
        """Inform user that only plain (unsynced) lyrics are available."""
        self._prev_label.set_text("⚠ Synced lyrics not available", animate=False)

    # ──────────────────────────────────────────────────────────
    # Appearance Settings
    # ──────────────────────────────────────────────────────────

    def set_font_size(self, size: int):
        """Update base font size and scale all labels."""
        self._base_font_size = size
        self._scale_fonts()

    def _scale_fonts(self):
        """Scale font sizes dynamically based on window height."""
        extra = sum(w.sizeHint().height() + 4 for w in
                    (self._toolbar, self._recovery_bar, self._first_run_tip) if not w.isHidden())
        ratio = max(0, self.height() - extra) / 180.0
        scaled_size = max(10, int(self._base_font_size * ratio))
        self._prev_label.set_font_size(scaled_size)
        self._curr_label.set_font_size(scaled_size)
        self._next_label.set_font_size(scaled_size)

    def set_dynamic_theme_colors(self, accent: QColor, glow: QColor):
        """Update colors based on cover art dominant colors."""
        self._accent_color = accent
        self._glow_color = glow
        
        # Pass accent to labels for karaoke highlighting
        self._prev_label.set_accent_color(accent)
        self._curr_label.set_accent_color(accent)
        self._next_label.set_accent_color(accent)
            
        self.update()

    def reset_theme_colors(self):
        """Reset theme to default purple/indigo."""
        self.set_dynamic_theme_colors(QColor("#7C3AED"), QColor("#1E1B4B"))

    def set_font_family(self, family: str):
        """Update font family for all lyric labels."""
        self._prev_label.set_font_family(family)
        self._curr_label.set_font_family(family)
        self._next_label.set_font_family(family)

    def set_font_color(self, color_hex: str):
        """Update font color for all lyric labels."""
        color = QColor(color_hex)
        self._prev_label.set_font_color(color)
        self._curr_label.set_font_color(color)
        self._next_label.set_font_color(color)

    def set_bg_opacity(self, opacity: float):
        """Set background panel opacity (0.0–1.0)."""
        self._bg_opacity = max(0.0, min(1.0, opacity))
        self.update()

    def set_overlay_opacity(self, opacity: float):
        """Set overall window opacity (0.0–1.0)."""
        self.setWindowOpacity(max(0.1, min(1.0, opacity)))

    def set_alignment(self, alignment: str):
        """Set text alignment ('left', 'center', 'right')."""
        align_map = {
            "left": Qt.AlignmentFlag.AlignLeft,
            "center": Qt.AlignmentFlag.AlignCenter,
            "right": Qt.AlignmentFlag.AlignRight,
        }
        qt_align = align_map.get(alignment, Qt.AlignmentFlag.AlignCenter)
        self._prev_label.set_alignment(qt_align)
        self._curr_label.set_alignment(qt_align)
        self._next_label.set_alignment(qt_align)

    def set_animations_enabled(self, enabled: bool):
        """Enable or disable text transition animations."""
        self._animations_enabled = enabled
        self._prev_label.set_animations_enabled(enabled)
        self._curr_label.set_animations_enabled(enabled)
        self._next_label.set_animations_enabled(enabled)

    def set_translation_enabled(self, enabled: bool):
        """Enable or disable lyrics translation on the overlay."""
        self._translation_enabled = enabled
        self._prev_label.set_translation_enabled(enabled)
        self._curr_label.set_translation_enabled(enabled)
        self._next_label.set_translation_enabled(enabled)
        self._scale_fonts()
        for row in self._lyric_rows:
            if isinstance(row, ClickableLyricRow):
                row.refresh_translation(enabled)

    def set_always_on_top(self, enabled: bool):
        """Toggle always-on-top behavior."""
        if self._always_on_top == enabled:
            return
        visible = self.isVisible()
        self._always_on_top = enabled
        flags = self.windowFlags()
        if enabled:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def set_auto_hide(self, enabled: bool):
        """Enable auto-hide when no music is playing."""
        self._auto_hide = enabled

    # ──────────────────────────────────────────────────────────
    # Click-through Mode (Windows-specific)
    # ──────────────────────────────────────────────────────────

    def set_click_through(self, enabled: bool):
        """
        Toggle click-through mode.
        When enabled, mouse clicks pass through the overlay to the window below.
        """
        self._click_through = enabled
        if enabled:
            self._toolbar.hide()
            self._fit_controls()
        if QApplication.platformName() != "windows":
            return
        try:
            import ctypes
            from ctypes import wintypes

            hwnd = int(self.winId())
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000

            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)

            if enabled:
                style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
            else:
                style &= ~WS_EX_TRANSPARENT

            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception as e:
            print(f"[Overlay] Click-through toggle failed: {e}")

    # ──────────────────────────────────────────────────────────
    # Mini Mode
    # ──────────────────────────────────────────────────────────

    def toggle_mini_mode(self):
        """Toggle between full 3-line and mini single-line mode."""
        self._is_mini_mode = not self._is_mini_mode

        if self._is_mini_mode:
            self._prev_label.hide()
            self._next_label.hide()
            self._status_bar.hide()
            self.setMinimumSize(300, 60)
            self.resize(600, 70)
        else:
            self._prev_label.show()
            self._next_label.show()
            self._status_bar.show()
            self.setMinimumSize(400, 120)
            self.resize(800, 220)
        self._fit_controls()

    # ──────────────────────────────────────────────────────────
    # Mouse Events (Drag to move & hover toolbar)
    # ──────────────────────────────────────────────────────────

    def enterEvent(self, event):
        """Show hover controls when mouse enters."""
        if not self._click_through:
            self._toolbar.show()
            self._fit_controls()
        super().enterEvent(event)

    def leaveEvent(self, event):
        """Hide hover controls when mouse leaves."""
        self._toolbar.hide()
        self._fit_controls()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        """Handle mouse press for dragging."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        """Handle mouse move for dragging."""
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        """Handle mouse release to stop dragging."""
        if self._dragging and hasattr(self, "studio"):
            self.studio.place()
        self._dragging = False
        event.accept()

    def mouseDoubleClickEvent(self, event):
        """Double-click opens settings panel."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.settings_requested.emit()
            event.accept()

    # ──────────────────────────────────────────────────────────
    # Visibility Controls
    # ──────────────────────────────────────────────────────────

    def toggle_visibility(self):
        """Toggle overlay visibility."""
        self.manually_hidden = self.isVisible()
        if self.manually_hidden:
            self.hide()
        else:
            self.show()

    def show(self):
        """Show the overlay."""
        if self.manually_hidden:
            return
        super().show()
        self.visibility_changed.emit(True)

    def hide(self):
        """Hide the overlay."""
        super().hide()
        self.visibility_changed.emit(False)

    def auto_hide_idle(self):
        """Hide the overlay when no media session is active."""
        if self._auto_hide:
            self._is_idle = True
            self.hide()
