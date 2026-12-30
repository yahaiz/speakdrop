<p align="center">
  <img src="docs/assets/speakdrop-logo.png" alt="SpeakDrop Logo" width="96" height="96" />
</p>

<h1 align="center">SpeakDrop (صدانگار)</h1>

<p align="center">
  A fast, local-first Windows voice dictation and offline translation desktop app powered by
  <a href="https://github.com/dkaraush/tinyasr">TinyASR</a> and
  <a href="https://github.com/dkaraush/tinytranslate">TinyTranslate</a>.
  <br />
  Hold a global shortcut in any application, speak, and insert transcribed (or translated) text straight into the active field with zero cloud calls.
</p>

<p align="center">
  <a href="https://github.com/yahaiz/speakdrop/releases/latest"><strong>Download Latest Setup (Windows x64)</strong></a>
  &nbsp;|&nbsp;
  <a href="https://github.com/yahaiz/speakdrop/releases">All Releases</a>
  &nbsp;|&nbsp;
  <a href="LICENSE">GPL-3.0-or-later</a>
</p>

---

## Highlights

- **100% local and private**: Runs quantized TinyASR speech recognition and optional TinyTranslate machine translation inside WebAssembly on your CPU. Audio and text never leave your device.
- **Lightweight WebView2 architecture**: Powered by Microsoft Edge WebView2 (no bundled Chromium engine), keeping the Windows installer around 50 MB.
- **Global dictation everywhere**: Works across browsers, messaging apps, editors, office suites, and terminals with a customizable shortcut (default: `Ctrl + Space`).
- **Hold-to-Talk and Toggle modes**: Hold to speak and release to insert, or toggle recording on/off. Press `Esc` to cancel.
- **Direct Unicode text insertion**: Types text via Win32 `SendInput` (`KEYEVENTF_UNICODE`) independent of your active keyboard layout (Persian, English, Arabic, Russian, German, ZWNJ, punctuation), with optional clipboard restore.
- **Optional offline translation (TinyTranslate, Apache-2.0)**: Dedicated Translate page with live streaming output, auto-translate on typing, formality control, and optional automatic translation during dictation. Modular language packs (~24 MB core + ~10 MB per language) load lazily only when used.
- **Voice Studio (Simple and Advanced modes)**: Start in a distraction-free Simple mode or switch to the full Advanced workspace with a collapsible sidebar and live status badges.
- **First-run Welcome Wizard**: Guided 4-step setup covering language, model selection with exact MB sizes, capsule placement, and interface mode.
- **Dedicated Media Transcribe page**: Queue and transcribe `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.aac`, `.opus`, `.mp4`, `.webm`, `.mkv`, or `.mov` files with progress tracking, export to `.srt` / `.vtt` / `.txt`, and one-click send to Translate.
- **Dynamic Model Catalog**: Browse, download, cancel, update, and delete 38+ TinyASR speech models straight from the app, fetched dynamically from GitHub.
- **Structured Text Polish rules**: Automatically replace common words or phrases with optional Unicode/ZWNJ-aware whole-word matching and a live test area.
- **Optional stereo micro-earcons**: Off by default; choose from `Wood`, `Bubble`, or `Glass` with volume control and preview.
- **In-app updater**: Check for new GitHub Releases, review release notes, and install updates seamlessly from inside the dashboard.
- **Five-language UI**: Full RTL/LTR support for Persian, English, Arabic, Russian, and German. Dashboard theme (`Light` default, `Dark`, `System`) is completely independent from the floating capsule.

---

## Appearance and Capsule Studio

The **Appearance** page provides a 3-tab studio (`Capsule`, `Placement`, `Dashboard & Data`) with a live interactive preview powered by your actual Windows desktop wallpaper:

- **Six capsule styles**: `Obsidian Glass`, `Dynamic Island` (pure `#000000`, borderless), `Porcelain`, `Smoked Pearl`, `Frost Island`, and `Titanium`.
- **Five selectable motions**: `Liquid Bloom`, `Aurora Ribbon`, `Harmonic EQ`, `Magnetic Prism`, and `Kinetic Morph`.
- **Five choreographed transitions**: `Silk Drift`, `Droplet Snap`, `Aperture Shutter`, `Fluid Carry`, and `Focus Pulse` with instant replay.
- **Floating or Edge-Attached Droplet mode**: Float cleanly near any edge or fuse flush to the monitor bezel as a smooth concave-ear droplet. Middle-left and middle-right edge droplets automatically adapt into a sleek vertical equalizer sliver.
- **3x3 screen anchor grid + taskbar awareness**: Position on any corner, center edge, or custom drag coordinate, with a toggle to respect or ignore Windows taskbar space on any side (bottom, top, left, or right).
- **Stateful desktop preview**: Preview `Listening`, `With text`, `Translating`, or `Done` both inside the studio and on the real Windows desktop.

---

## Live Demos

| Floating Capsule (`Obsidian Glass` + `Prism`) | Edge-Attached Droplet (`Dynamic Island`, `#000000`, borderless) |
| :---: | :---: |
| ![SpeakDrop Floating Capsule Demo](docs/assets/readme-capsule-floating.gif) | ![SpeakDrop Edge Droplet Demo](docs/assets/readme-edge-droplet.gif) |

## Screenshots

| Overview (Persian, Light) | Offline Translation (TinyTranslate) |
| :---: | :---: |
| ![SpeakDrop Overview](docs/assets/readme-overview-fa.png) | ![SpeakDrop Offline Translate](docs/assets/readme-translate-fa.png) |

| Appearance Studio — Light (Dynamic Island) | Appearance Studio — Dark (Obsidian + Prism) |
| :---: | :---: |
| ![SpeakDrop Appearance Light](docs/assets/readme-appearance-capsule-fa.png) | ![SpeakDrop Appearance Dark](docs/assets/readme-appearance-dark-en.png) |

| Placement Studio (16:9 Monitor + Edge Droplet) | Media File Transcription (SRT / VTT / TXT) |
| :---: | :---: |
| ![SpeakDrop Placement Studio](docs/assets/readme-placement-fa.png) | ![SpeakDrop Media Transcribe](docs/assets/readme-transcribe-fa.png) |

---

## System Requirements

No dedicated GPU is required. All speech recognition and translation run on the CPU via WebAssembly.

| Component | Minimum | Recommended |
| :--- | :--- | :--- |
| **OS** | Windows 10 (64-bit) or Windows 11 (x64) | Windows 11 (x64) |
| **Runtime** | Microsoft Edge WebView2 Runtime | Preinstalled on Win 11 / updated Win 10 |
| **CPU** | Dual-core x86_64 with SIMD | Quad-core with AVX2 |
| **RAM** | 4 GB | 8 GB (for translation or long media files) |
| **Disk Space** | ~200 MB free (app + 1 ASR model) | 500 MB - 1 GB free |
| **Internet** | Initial model download & update checks only | Fully offline after download |
| **Optional** | `ffmpeg` on `PATH` for non-WAV media files | Microphone input for live dictation |

---

## Installation

### Option 1: Windows Installer (Recommended)

Download the latest `SpeakDrop-Setup-*.exe` from [GitHub Releases](https://github.com/yahaiz/speakdrop/releases/latest) and run it. No Python installation is required.

On first launch, the Welcome Wizard guides you through downloading your preferred speech model.

### Option 2: Run from Source

```powershell
git clone https://github.com/yahaiz/speakdrop.git
cd speakdrop
pip install -r requirements.txt
python app/main.py
```

Pass `--tray` to launch silently in the system tray.

To create Desktop and Start Menu shortcuts:

```powershell
python install_shortcuts.py
```

---

## Models and Translation Packs

Models are downloaded on demand inside SpeakDrop from [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) and stored in `models/` (or `%LOCALAPPDATA%\SpeakDrop\models\` for installed builds):

- **Featured ASR models**: `en-fa.tzf` (28.7 MB), `fa.tzf` (34.2 MB), `en-ru-uk.tzf` (33.4 MB), plus 35+ additional languages via the live remote catalog.
- **Required helper files** (auto-downloaded): `silero_vad.onnx.gz`, `tinypar.tpar.gz`, `tinylid.bin.gz`.
- **Optional TinyTranslate packs**: `core.ttpack.gz` (~24 MB) plus modular per-language packs (~10 MB per language), downloaded only when you use offline translation.

---

## Default Controls

| Action | Default |
| :--- | :--- |
| Dictate (Hold-to-Talk) | Hold `Ctrl + Space`, release to finish |
| Cancel active recording | `Esc` |
| Switch model or UI language | Right-click system tray icon |
| Open dashboard | Launch from Desktop/Start Menu or double-click tray icon |
| Reposition floating capsule | Pick any tile in Appearance -> Placement, or drag the capsule directly |

---

## Architecture

```mermaid
flowchart LR
    HK["Global Hotkey\n(Ctrl+Space / Custom)"] --> CTRL["DictationController\n(app/main.py)"]
    CTRL --> MIC["MicRecorder\n(sounddevice, 16 kHz)"]
    CTRL --> PILL["FloatingPill HUD\n(QPainter Spring Physics)"]
    CTRL --> DASH["Dashboard UI\n(Edge WebView2)"]
    CTRL --> TRAY["System Tray"]
    MIC --> ENG["TinyASR + TinyTranslate\n(Hidden WebView2 WASM)"]
    SRV["LocalAssetServer\n(127.0.0.1 + COOP/COEP)"] --> ENG
    SRV --> DASH
    SRV -->|"/api/wallpaper"| DASH
    ENG -->|"Final / Translated Text"| CTRL
    CTRL -->|"KEYEVENTF_UNICODE"| APP["Active Windows App"]
    CTRL --> HIST["Local History & Settings\n(%LOCALAPPDATA%/SpeakDrop)"]
```

---

## Testing

```powershell
python -m unittest discover -s tests -v
```

---

## Attribution and License

SpeakDrop is an independent desktop application powered by:

- [TinyASR](https://github.com/dkaraush/tinyasr) by Telegram / dkaraush (offline speech recognition)
- [TinyTranslate](https://github.com/dkaraush/tinytranslate) by Telegram / dkaraush (optional offline translation, **Apache License 2.0**)
- [Silero VAD](https://github.com/snakers4/silero-vad) (voice activity detection)

This project is licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for details.
