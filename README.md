# 🎵 VibeLyrics — Your lyrics. Over every window.

**Sing along to Japanese, Korean, Hindi, Arabic, Russian, and Chinese songs without leaving your game or browser.**

VibeLyrics floats live synced `.lrc` lyrics over **any Windows app** — Spotify, YouTube in Chrome/Edge, VLC, Apple Music, and games — with built-in **1-click Romanization (`Aa`)**, click-through mode, and zero plugins or API keys.

![VibeLyrics Demo](assets/preview.gif)

---

## 📥 Download for Windows

**No Python required!**

- **[Get it on Microsoft Store (Recommended — Zero SmartScreen Warning)](https://apps.microsoft.com/detail/9P5G48TPPQDN)** *(Windows 10 / 11, auto-updates)*
- **[Download Latest Portable ZIP](https://github.com/TECHYpranav07/VibeLyrics/releases/latest)** *(Windows 10 / 11, 64-bit — extract & run `VibeLyrics.exe`)*
- **[Landing Page](https://techypranav07.github.io/VibeLyrics/)** *(enabled after pushing `docs/`)*
- **Scoop:**
  ```powershell
  scoop bucket add techypranav07 https://github.com/TECHYpranav07/scoop-bucket
  scoop install techypranav07/vibelyrics
  ```
- **WinGet** *(awaiting moderator merge — [PR #519524](https://github.com/microsoft/winget-pkgs/pull/519524))*:
  ```powershell
  winget install TECHYpranav07.VibeLyrics
  ```

> **Windows SmartScreen note:** VibeLyrics is a free, GPLv3 indie app without a paid code-signing certificate. If Windows shows *"Windows protected your PC"*, click **More info → Run anyway**, or install via Scoop/WinGet. Settings are saved to `%APPDATA%\VibeLyrics\settings.json`.

---

## ✨ Why VibeLyrics

| Feature | Description |
|---------|-------------|
| 🔤 **1-Click Romanization (`Aa`)** | Shows original script + pronunciation side by side for Japanese, Korean, Hindi, Arabic, Russian, and Chinese — no plugins required. Lyrics render immediately while romanization loads asynchronously. |
| ⏯️ **Hover Playback Controls** | Previous / Play-Pause / Next buttons (`⏮ ⏯ ⏭`) right on the overlay toolbar, plus optional pointer hover-dimming so lyrics never block your view. |
| 🎭 **Presets, Fullscreen Karaoke & Lyric Cards** | Switch between `Midnight`, `Minimal`, `Neon`, `Focus`, and `Album art` presets (or save custom looks), launch fullscreen karaoke mode, and export shareable `1080×1350` `.png` lyric cards. |
| 🪟 **Cross-App Floating Overlay** | Detects playback automatically via Windows SMTC (Spotify, YouTube in browser, VLC, Apple Music, etc.) and floats over games, editors, and browsers — with edge snapping, per-app position memory, and fullscreen auto-mini mode. |
| 🛟 **Zero Dead-End Recovery** | On a miss, recover directly from the overlay with **Search**, **Open LRC** (local UTF-8 / UTF-16 `.lrc` or `.txt`), or **Retry** — keeping your live playback clock synced. |
| 👆 **Click-Through & Mini Mode** | Compact single-line mode (`Ctrl+Shift+M`) and click-through mode (`Ctrl+Shift+T`) so clicks pass straight to apps underneath. |
| 🎨 **Dynamic Album-Art Themes** | Glassmorphism glow and progressive line highlight adapt automatically to the playing track's artwork. |
| ⏱️ **Per-Track Timing Offset** | Nudge sync forward or back (`Ctrl+Alt+PgUp` / `PgDown`) and save the offset per song. |
| 📌 **System Tray & Recovery Controls** | Toggle overlay, `Aa` romanization, retry lyrics, or load a local `.lrc` even while click-through mode is enabled. |

---

## 🔒 Privacy

- **LRCLIB (default):** Sends track title, artist, album, and duration to [lrclib.net](https://lrclib.net) to fetch lyrics — no login or API key.
- **Romanization (`Aa`):** Only when enabled, non-Latin lyric lines are sent to Google for transliteration. When disabled, zero requests are made. Local `.lrc` files stay local on import.
- **Optional NetEase Fallback:** Disabled by default. If you opt in via Settings, VibeLyrics queries NetEase over HTTPS only when LRCLIB misses (for extra Japanese/Korean/Chinese coverage).

---

## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `Ctrl+Shift+H` | Show / Hide overlay |
| `Ctrl+Shift+Up` / `Down` | Increase / Decrease font size |
| `Ctrl+Alt+PgUp` / `PgDown` | Track timing offset `+0.5s` / `-0.5s` |
| `Ctrl+Shift+L` | Open settings panel |
| `Ctrl+Shift+M` | Toggle mini mode |
| `Ctrl+Shift+T` | Toggle click-through mode |

---

## 📁 Project Structure

```text
VibeLyrics/
├── main.py              # Entry point, tray menu, SMTC/lyrics/romanization wiring
├── overlay.py           # Floating overlay UI, transport controls, Aa toggle, recovery bar
├── studio.py            # Hover-dim, edge snap, presets, fullscreen karaoke, lyric cards
├── settings.py          # Settings panel UI + JSON persistence
├── spotify_handler.py   # Media detection (Windows SMTC + fallback)
├── lyrics_fetcher.py    # Ranked LRCLIB lookup, optional fallback, async romanization
├── lrc_parser.py        # .lrc parser, local file loader, sync engine
├── build.py             # PyInstaller build script
├── requirements.txt     # Python dependencies
├── assets/
│   ├── icon.ico         # App icon
│   ├── icon_32x32.png   # Directory listing icon
│   ├── preview.gif      # Animated demo GIF
│   └── preview.png      # Static screenshot
├── docs/                # GitHub Pages landing page (self-contained)
└── tests/               # Standard-library unittest suite
```

---

## 🛠️ Run & Build From Source

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Run the automated test suite:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests -p "test_*.py" -v
```

Build the portable Windows ZIP:

```powershell
python build.py
```

---

## ⚠️ Troubleshooting

| Issue | Solution |
|-------|----------|
| No media detected | Make sure music is playing in Spotify, browser, or VLC |
| Wrong or missing lyrics | Click **Search**, **Open LRC**, or **Retry** right on the overlay (or in the tray menu) |
| Click-through mode stuck | Press `Ctrl+Shift+T` or use the system tray icon |
| Global hotkeys not working | Run as Administrator |
| `.exe` won't start | Extract the full ZIP before running `VibeLyrics.exe` |
| Windows SmartScreen warning | Click **More info → Run anyway**, or install via Scoop/WinGet |

---

## 📄 License

VibeLyrics is licensed under the [GNU GPLv3](LICENSE). This project uses PyQt6 under its GPLv3 license.

*Powered by [LRCLIB](https://lrclib.net) • Open Source (GPLv3)*
