"""Render the VibeLyrics 1.2.0 Store gallery with Python 3.10 and PyQt6."""
import os
from math import sin, cos
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF, QRadialGradient, QTextLayout,
)
from PyQt6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "dist/store_assets/screenshots"
WHITE, SOFT, MUTED = "#f7f8ff", "#c3cae3", "#a2acce"
LILAC, ICE = "#bfabff", "#72e4ff"
JP = "Yu Gothic UI"
SAMPLES = [
    ("Japanese", "日本語", "nihongo", JP),
    ("Korean", "한국어", "hangugeo", "Malgun Gothic"),
    ("Hindi", "नमस्ते", "namaste", "Nirmala UI"),
    ("Arabic", "مرحبا", "marhaba", "Segoe UI"),
    ("Russian", "Привет", "privet", "Segoe UI"),
    ("Chinese", "你好", "ni hao", "Microsoft YaHei UI"),
]
VERSE = [
    ("君の中にある赤と青き線", "Kimi no naka ni aru aka to aoki sen"),
    ("それらが結ばれるのは心の臓", "Sorera ga musubareru no wa kokoro no zou"),
    ("風の中でも負けない声で", "Kaze no naka demo makenai koe de"),
]


def gradient(x, y, w, h, *colors):
    g = QLinearGradient(x, y, x+w, y+h)
    for i, color in enumerate(colors):
        g.setColorAt(i/(len(colors)-1), QColor(color))
    return g


def glow(x, y, rx, ry, color):
    p.save()
    p.translate(x, y)
    p.scale(rx, ry)
    g = QRadialGradient(0, 0, 1)
    c = QColor(color)
    g.setColorAt(0, c)
    c.setAlpha(0)
    g.setColorAt(1, c)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QRectF(-1, -1, 2, 2))
    p.restore()


def box(x, y, w, h, fill="#14ffffff", edge="#36ffffff", r=16):
    p.setPen(QPen(QColor(edge), 1) if edge else Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.drawRoundedRect(QRectF(x+.5, y+.5, w-1, h-1), r, r)


def panel(x, y, w, h, r=30):
    for d in range(2, 36, 3):
        box(x-d, y+13-d, w+2*d, h+2*d, "#09000000", None, r+d)
    box(x, y, w, h, gradient(x, y, w, h, "#f1252246", "#f3111428", "#f017253b"),
        "#65c4bbff", r)


def line(x, y, u, v, color="#35ffffff", width=1):
    p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(x, y), QPointF(u, v))


def text(x, y, s, size=24, color=WHITE, weight=600, align="center",
         family="Segoe UI", limit=None):
    font = QFont(family)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight(weight))
    layout = QTextLayout(s, font)
    layout.beginLayout()
    row = layout.createLine()
    row.setLineWidth(4000)
    layout.endLayout()
    w = row.naturalTextWidth()
    left = x - {"center": w/2, "left": 0, "right": w}[align]
    if left < 0 or left+w > 1920 or (limit and w > limit):
        raise ValueError(f"Text exceeds available space: {s} ({w}px)")
    if any(0 in run.glyphIndexes() for run in layout.glyphRuns()):
        raise ValueError(f"Missing glyph in {s}")
    if color == "active":
        glow(x, y, w*.69, size*1.38, "#607c3aed")
        ink = gradient(left, y, w, 0, "#c692ff", "#b6aaff", "#76eaff", "#65dbff")
        ink.setColorAt(.735, QColor("#76eaff"))
        ink.setColorAt(.74, QColor("#e4eaff"))
        ink.setColorAt(1, QColor("#e4eaff"))
        p.setPen(QPen(ink, 1))
    else:
        p.setPen(QColor(color))
    layout.draw(p, QPointF(left, y-row.height()/2))
    return w


def chip(x, y, w, label, selected=False, size=22, h=52):
    if selected:
        glow(x, y, w, h*1.6, "#777c3aed")
        fill = gradient(x-w/2, y, w, h, "#8541f3", "#5556e8", "#2477c9")
    else:
        fill = "#10ffffff"
    box(x-w/2, y-h/2, w, h, fill, "#99afdcff" if selected else "#42b9bdfa", h*.32)
    text(x, y-1, label, size, WHITE if selected else SOFT, limit=w-14)


def header(badge, title, subtitle):
    p.fillRect(0, 0, 1920, 1080, gradient(0, 0, 1920, 1080, "#070812", "#111327", "#070812"))
    glow(280, 510, 960, 780, "#587c3aed")
    glow(1630, 690, 840, 730, "#3438bdf8")
    glow(960, 1050, 900, 460, "#287c3aed")
    p.drawImage(QRectF(100, 98, 54, 54), icon)
    text(168, 124, "VibeLyrics", 32, align="left", weight=700)
    w = 54 + len(badge)*11
    box(1820-w, 100, w, 50, "#237c3aed", "#736f81ec", 25)
    text(1820-w/2, 124, badge, 21, "#d6cbff", limit=w-16)
    text(960, 196, title, 72, weight=700, limit=1710)
    text(960, 274, subtitle, 31, SOFT, 400, limit=1710)


def transport(x, y):
    p.setBrush(QColor(WHITE))
    p.setPen(Qt.PenStyle.NoPen)
    for sign in (-1, 1):
        a = x+sign*66
        p.drawPolygon(QPolygonF([QPointF(a-sign*9, y-10), QPointF(a+sign*6, y),
                                 QPointF(a-sign*9, y+10)]))
        p.drawRoundedRect(QRectF(a+sign*9-2, y-10, 4, 20), 1, 1)
    p.drawPolygon(QPolygonF([QPointF(x-13, y-11), QPointF(x+1, y), QPointF(x-13, y+11)]))
    for d in (4, 11):
        p.drawRoundedRect(QRectF(x+d, y-10, 4, 20), 1, 1)


def toolbar(y, aa=False):
    box(545, y-34, 830, 68, "#ba0c0f22", "#49b3b7ff", 22)
    transport(657, y)
    for x in (774, 902, 1080, 1240):
        line(x, y-14, x, y+14)
    if aa:
        glow(838, y, 130, 78, "#7838bdf8")
        chip(838, y, 90, "Aa", True, 27)
    else:
        text(838, y, "Aa", 26, LILAC)
    for x, label in [(991, "Lyrics List"), (1160, "Settings"), (1307, "Hide")]:
        text(x, y, label, 22)


def window(x, y, w, h, title):
    box(x, y, w, h, "#111829", "#637190af", 18)
    text(x+28, y+26, title, 19, SOFT, align="left")
    line(x+1, y+53, x+w-1, y+53)
    a, b = x+w-35, y+27
    line(a-6, b-6, a+6, b+6, SOFT)
    line(a-6, b+6, a+6, b-6, SOFT)
    box(a-58, b-6, 13, 13, "transparent", SOFT, 0)
    line(a-110, b, a-97, b, SOFT)


def hero():
    header("Free & Open Source · Windows 10 / 11", "Your lyrics. Over every window.",
           "Automatic detection for Spotify, YouTube, VLC & games — zero plugins or API keys.")
    window(100, 342, 1010, 493, "workspace.ts    —    Editor")
    for j in range(15):
        y = 420+j*27
        text(148, y, str(j+1), 16, MUTED, align="right")
        a = 183+(j%4)*22
        for k in range(5):
            w = 25+(j*41+k*71)%93
            box(a, y-5, w, 11, [LILAC, ICE, SOFT, "#eba477"][(j+k)%4], None, 4)
            a += w+12
    window(1000, 369, 820, 493, "New tab    /    Browser")
    box(1030, 439, 760, 38)
    for j in range(3):
        box(1030+j*253, 500, 233, 151, gradient(0, 500, 0, 150, "#625bba", "#255879"))
        for k in range(4):
            box(1030+j*253, 680+k*30, 210-k*16, 11, "#62ffffff", None)
    # Two-pass resampling softens the desktop without blurring the overlay.
    area = p.device().copy(90, 330, 1740, 546)
    p.drawImage(QRectF(90, 330, 1740, 546), area.scaledToWidth(490, Qt.TransformationMode.SmoothTransformation))
    desktop = QPainterPath()
    desktop.setFillRule(Qt.FillRule.WindingFill)
    desktop.addRoundedRect(QRectF(100, 342, 1010, 493), 18, 18)
    desktop.addRoundedRect(QRectF(1000, 369, 820, 493), 18, 18)
    p.fillPath(desktop, QColor("#81070812"))
    glow(960, 590, 930, 390, "#877c3aed")
    panel(305, 386, 1310, 433, 36)
    toolbar(455)
    text(960, 541, "The city lights are drifting by", 34, MUTED)
    text(960, 610, "We paint the sky in ultraviolet", 64, "active", 700, limit=1240)
    text(960, 688, "And let the morning find us here", 34, MUTED)
    line(360, 748, 1560, 748)
    text(960, 780, "♫ Now Playing · Synced via LRCLIB", 22, SOFT)
    for x, w, label in [(455, 270, "Windows SMTC"), (822, 367, "1-Click Romanization"),
                        (1190, 273, "Click-Through"), (1488, 225, "Hover Fade")]:
        chip(x, 943, w, label, size=25, h=66)


def romanization():
    header("Zero Plugins Required", "1-Click Romanization (Aa)",
           "Original script + pronunciation side by side. Instant non-blocking delivery.")
    panel(100, 338, 1720, 408)
    toolbar(403, True)
    text(960, 475, "Suzume — RADWIMPS, Toaka", 22, ICE)
    line(960, 511, 960, 708)
    for i, (native, latin) in enumerate(VERSE):
        y = 539+i*72
        color = "active" if i == 1 else MUTED
        text(536, y, native, 46 if i == 1 else 34, color, 700, family=JP, limit=815)
        text(1388, y, latin, 35 if i == 1 else 27, color, limit=804)
    for i, (lang, sample, latin, face) in enumerate(SAMPLES):
        x = 235+i*290
        box(x-135, 780, 270, 139, "#951a2039", "#4caaacff", 21)
        text(x, 816, lang, 22, LILAC)
        center = x-9 if lang == "Korean" else x
        text(center-21, 870, sample, 27, align="right", family=face, limit=105)
        text(center, 870, "→", 22, ICE)
        text(center+21, 870, latin, 23, SOFT, align="left", limit=111)
    text(960, 966, "Transliteration runs asynchronously only when Aa is enabled · Local .lrc files stay offline.",
         20, MUTED, 400)


def recovery():
    header("Zero Dead Ends", "Search, Load Local .lrc, or Retry",
           "Fix missing or mismatched lyrics in one click without losing your live playback clock.")
    panel(100, 350, 835, 630)
    panel(985, 350, 835, 630)
    glow(517, 498, 278, 179, "#667c3aed")
    p.drawImage(QRectF(465, 423, 104, 104), icon)
    text(517, 588, "No matching lyrics", 51, weight=700)
    text(517, 651, "Ultraviolet  ·  Night Atlas", 30, SOFT)
    for i, label in enumerate(("Search", "Open LRC", "Retry")):
        chip(276+i*241, 764, 220, label, i == 0, 27, 74)
    line(147, 868, 888, 868)
    text(517, 921, "Offline / Local file supported", 23, ICE)
    text(1034, 414, "Search Lyrics", 39, align="left", weight=700)
    for x, label, value in [(1034, "Title", "Ultraviolet"), (1321, "Artist", "Night Atlas")]:
        text(x, 482, label, 21, MUTED, align="left")
        box(x, 507, 268, 65, "#a8070916", "#57aebbea")
        text(x+21, 538, value, 24, align="left")
    chip(1690, 539, 162, "Search", True, 24, 64)
    text(1034, 624, "Best matches", 24, SOFT, align="left")
    text(1770, 624, "±15s duration guard", 21, ICE, align="right")
    for i, (song, duration) in enumerate([("Ultraviolet", "03:42"), ("Ultraviolet (Live)", "03:50")]):
        y = 687+i*80
        box(1034, y-34, 737, 69, "#247c3aed" if not i else "#09ffffff",
            "#916e67ec" if not i else "#24ffffff")
        text(1060, y, f"0{i+1}", 21, LILAC, align="left")
        text(1120, y, song, 24, align="left")
        text(1512, y, duration, 22, SOFT)
        box(1590, y-22, 160, 45, "#193adfc4", "#5559ffd7", 22)
        text(1670, y, "Synced ✓", 21, "#7ffada")
    line(1034, 838, 1771, 838)
    chip(1145, 906, 222, "Local .lrc / .txt", size=22)
    text(1770, 906, "UTF-8 · UTF-8 BOM · UTF-16 · [offset:]", 22, SOFT, align="right", limit=490)


def landscape(x, y, w, h, radius, sun, dusk=False):
    """Paint an original sky and layered mountain silhouettes inside a rounded crop."""
    p.save()
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), radius, radius)
    p.setClipPath(path)
    palette = ("#161738", "#804296", "#f4868b", "#3c265a") if dusk else (
        "#080d27", "#28347c", "#489fbe", "#171836")
    p.fillRect(x, y, w, h, gradient(x, y, 0, h*.86, *palette))
    for i in range(w//4):
        a, b = x+(i*337.31)%w, y+(i*i*7.71)%(h*.54)
        line(a, b, a+.4, b, "#97ffffff", 1+i%3*.45)
    cx, cy = x+w*sun, y+h*(.29 if dusk else .38)
    glow(cx, cy, h*.55, h*.55, "#baff9878" if dusk else "#9938bdf8")
    r = h*.123
    box(cx-r, cy-r, 2*r, 2*r, "#ffffce" if dusk else "#c2f7ff", None, r)
    for j, color in enumerate(("#89533581", "#b5322765", "#e01a1c45", "#10132f", "#090d21")):
        points = [QPointF(x, y+h)]
        for i in range(0, w+4, 4):
            t = i/h
            z = .47+j*.094+.087*sin(7*t+2*j)+.036*cos(19*t+j)+.014*sin(53*t)+.007*cos(139*t)
            points.append(QPointF(x+i, y+h*z))
        points.append(QPointF(x+w, y+h))
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF(points))
    p.restore()


def themes():
    header("Personalize Everything", "Dynamic Themes & Shareable Lyric Cards",
           "Adaptive album-art glow, 5 built-in presets, fullscreen karaoke, and crisp PNG exports.")
    styles = [
        ("Midnight", "#191934", "#292051", "#bb9aff"),
        ("Minimal", "#edf2ff", "#ccd7ec", "#1b2440"),
        ("Neon", "#21133c", "#072e40", "#56f5ff"),
        ("Focus", "#101118", "#191b23", "#ffffff"),
        ("Album art", "#592c65", "#af4c63", "#ffe6af"),
    ]
    for i, (name, start, end, accent) in enumerate(styles):
        y = 394+i*133
        box(100, y-54, 974, 108, gradient(100, y, 974, 0, start, end), accent, 22)
        if i in (0, 2, 4):
            glow(792, y, 280, 53, "#495457ed" if i != 4 else "#41ffab73")
        for j, height in enumerate((14, 28, 46, 25, 35, 16)):
            box(141+j*9, y-height/2, 6, height, accent, None, 3)
        text(228, y, name, 29, accent, align="left")
        line(421, y-23, 421, y+23, "#445b6684")
        text(742, y, "We paint the sky in ultraviolet", [33, 29, 34, 36, 31][i],
             accent, [600, 400, 700, 700, 600][i], limit=600)
    glow(1460, 625, 450, 449, "#70cd5084")
    landscape(1204, 340, 512, 640, 29, .73, True)
    shade = gradient(0, 340, 0, 640, "#30090920", "#17070920", "#ea0d0a21", "#ff0d0a21")
    shade.setColorAt(.45, QColor("#b00d0a21"))
    box(1204, 340, 512, 640, shade, "#87ffc8df", 29)
    text(1242, 398, "Suzume", 37, align="left", weight=700)
    text(1242, 444, "RADWIMPS, Toaka", 21, align="left")
    for i, (native, latin) in enumerate(VERSE):
        y = 628+i*103
        ink = WHITE if i == 1 else "#bac0da"
        text(1460, y, native, 31 if i == 1 else 23, ink, 700, family=JP, limit=470)
        text(1460, y+38, latin, 20 if i == 1 else 17, ink, limit=470)
    text(1460, 940, "VibeLyrics ♫", 19, SOFT)


def gamer():
    header("Built for Single Monitors", "Click-Through, Mini Mode & Hover Fade",
           "Enjoy lyrics over games, browsers, and editors — your clicks pass straight through.")
    window(100, 341, 1720, 430, "Nightfall    /    Game")
    landscape(101, 395, 1718, 375, 14, .5)
    line(960, 417, 960, 480, "#57ffffff")
    line(960, 612, 960, 745, "#57ffffff")
    for i, label in enumerate(("Mini Mode", "Hover Fade  ·  32% opacity")):
        x = 526+i*868
        text(x, 457, label, 28)
        p.save()
        if i:
            p.setOpacity(.32)
        box(x-352, 519, 704, 98, "#e2070a1d", "#a4bbbcff", 28)
        text(x, 566, "We paint the sky in ultraviolet", 39, "active", 700, limit=673)
        p.restore()
    p.save()
    p.translate(1394, 685)
    p.scale(.78, .78)
    p.translate(-960, 0)
    toolbar(0)
    p.restore()
    p.setBrush(QColor(WHITE))
    p.setPen(QPen(QColor("#090b1a"), 3))
    p.drawPolygon(QPolygonF([QPointF(1496+x, 593+y) for x, y in
                             [(0, 0), (3, 47), (15, 35), (25, 55), (35, 50), (25, 30), (42, 29)]]))
    shortcuts = [
        ("Ctrl+Shift+T", "Click-Through Mode"), ("Ctrl+Shift+M", "Mini Mode"),
        ("Ctrl+Alt+PgUp/Dn", "Per-Track Sync Offset"), ("Ctrl+Shift+H", "Show / Hide Overlay"),
    ]
    for i, (shortcut, label) in enumerate(shortcuts):
        x = 306+i*436
        panel(x-206, 810, 412, 170, 23)
        keys = shortcut.split("+")
        widths = [max(55, 28+len(k)*14) for k in keys]
        a = x-sum(widths)/2-30
        for j, (key, w) in enumerate(zip(keys, widths)):
            box(a, 847, w, 54, "#454a73", None, 11)
            box(a, 842, w, 54, "#262b48", "#968fa9dc", 11)
            text(a+w/2, 868, key, 23, ICE if j == 2 else WHITE, limit=w-8)
            a += w+30
            if j < 2:
                text(a-15, 868, "+", 22, MUTED)
        text(x, 940, label, 25)


SCENES = {
    "01_hero_floating_overlay.png": hero,
    "02_romanization_aa.png": romanization,
    "03_recovery_search_lrc.png": recovery,
    "04_themes_presets_cards.png": themes,
    "05_clickthrough_mini_gamer.png": gamer,
}


def main():
    global p, icon
    app = QApplication([])
    # Windows offscreen builds can start with an empty font database.
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "seguisym.ttf",
                 "YuGothM.ttc", "YuGothB.ttc", "malgunbd.ttf", "Nirmala.ttc",
                 "NirmalaB.ttf", "Nirmala.ttf", "msyhbd.ttc"):
        if (fonts / name).is_file():
            QFontDatabase.addApplicationFont(str(fonts / name))
    icon = QImage(str(ROOT / "promo/vibelyrics_icon_512.png"))
    if icon.isNull():
        raise RuntimeError("Cannot load promo/vibelyrics_icon_512.png")
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, draw in SCENES.items():
        image = QImage(1920, 1080, QImage.Format.Format_ARGB32)
        p = QPainter(image)
        hints = QPainter.RenderHint
        p.setRenderHints(hints.Antialiasing | hints.TextAntialiasing | hints.SmoothPixmapTransform)
        try:
            draw()
        finally:
            p.end()
        path = OUT / filename
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        if not rgb.save(str(path), "PNG", 0):
            raise OSError(f"Cannot write {path}")
        saved = QImage(str(path))
        size = path.stat().st_size
        if saved.size() != image.size() or size >= 2_000_000:
            raise ValueError(f"Invalid output: {path} ({size} bytes)")
        print(f"{path} | {saved.width()}x{saved.height()} | {size:,} bytes", flush=True)


if __name__ == "__main__":
    main()
