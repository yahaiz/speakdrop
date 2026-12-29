<p align="center">
  <img src="docs/assets/speakdrop-logo.png" alt="SpeakDrop Logo" width="96" height="96" />
</p>

<h1 align="center">SpeakDrop (صدانگار)</h1>

<p align="center">
  A minimal, local-first Windows voice dictation app powered by <a href="https://github.com/dkaraush/tinyasr">TinyASR</a>.
  <br />
  Hold a global shortcut from any application, speak, and drop transcribed text straight into the active field with zero cloud calls.
</p>

---

## Features

- **Completely local and private**: Runs quantized INT4 TinyASR models inside a hidden multi-threaded `QWebEngineView` over `127.0.0.1`. Audio never leaves your machine.
- **Global dictation anywhere**: Works across browsers, messaging apps, editors, office suites, and terminals with a customizable shortcut (default: `Ctrl + Space`).
- **Hold-to-Talk and Toggle modes**: Hold to speak and release to insert (default), or switch to toggle mode. Press `Esc` to cancel.
- **Direct Unicode text insertion**: Types text via Win32 `SendInput` (`KEYEVENTF_UNICODE`) without touching your clipboard, independent of keyboard layout (Persian, English, Arabic, Russian, German, ZWNJ, punctuation).
- **Live streaming or single-batch insertion**: Choose between inserting once after finalization (`batch`) or typing newly committed phrases live (`streaming`).
- **Six animated floating capsule styles**: `Obsidian Glass`, `Dynamic Island`, `Porcelain`, `Smoked Pearl`, `Frost Island`, and `Titanium`, each with its own frame-rate-independent spring physics and motion profile.
- **Media file transcription (Drag & Drop)**: Drop or browse `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`, `.aac`, `.opus`, `.mp4`, `.webm`, `.mkv`, or `.mov` files and export real timestamped `.srt` subtitles or `.txt`.
- **In-dashboard model downloader**: Download missing language packs straight from the dashboard with live progress.
- **Structured Text Polish rules**: Replace common words or phrases with optional Unicode/ZWNJ-aware whole-word matching and a live test preview.
- **Optional stereo micro-earcons**: Off by default; choose from `Wood` (default), `Bubble`, or `Glass` with volume control and live preview.
- **Five-language interface**: Full RTL/LTR support for Persian, English, Arabic, Russian, and German. Light theme is default, with Dark and System options independent from the capsule style.

---

## Screenshots

| Appearance — Light (Default) | Appearance — Dark |
| :---: | :---: |
| ![SpeakDrop Appearance Light](docs/assets/appearance-new-light.png) | ![SpeakDrop Appearance Dark](docs/assets/appearance-new-dark.png) |

---

## Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- Microphone input device
- `ffmpeg` on `PATH` (only required for Drag & Drop audio/video file transcription)

Install Python dependencies:

```bash
pip install -r requirements.txt
```

---

## Models

Download models directly from the **Dictation** page inside SpeakDrop, or manually place them in `models/`:

| File | Description | Approx. Size |
| :--- | :--- | :---: |
| `en-fa.tzf.gz` | Bilingual English + Persian (default) | 28.7 MB |
| `fa.tzf.gz` | Dedicated Persian v2 (ZWNJ-preserving, colloquial) | 34.2 MB |
| `en-ru-uk.tzf.gz` | English, Russian, Ukrainian | 33.4 MB |
| `silero_vad.onnx.gz` | Voice Activity Detection (required) | 1.9 MB |
| `tinypar.tpar.gz` | Automatic paragraph splitting (optional) | 0.7 MB |

Manual download commands (from [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) / [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR)):

```powershell
curl.exe -sSL -o models/silero_vad.onnx.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/silero_vad.onnx.gz
curl.exe -sSL -o models/tinypar.tpar.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/tinypar.tpar.gz
curl.exe -sSL -o models/en-fa.tzf.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/en-fa.tzf.gz
curl.exe -sSL -o models/fa.tzf.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/fa.tzf.gz
```

---

## Usage

Install **Desktop** and **Start Menu** shortcuts with the SpeakDrop icon:

```bash
python install_shortcuts.py
```

Or run directly:

```bash
python app/main.py
```

Pass `--tray` to launch silently in the system tray.

### Default Controls

| Action | Default |
| :--- | :--- |
| Dictate (Hold-to-Talk) | Hold `Ctrl + Space`, release to finish |
| Cancel active recording | `Esc` |
| Switch model or UI language | Right-click system tray icon |
| Open dashboard | Launch from Desktop/Start Menu or double-click tray icon |
| Reposition floating capsule | Click any tile in Appearance or drag the capsule directly |

---

## Architecture

```mermaid
flowchart LR
    HK["Global Hotkey\n(Ctrl+Space / Custom)"] --> CTRL["DictationController\n(app/main.py)"]
    CTRL --> MIC["MicRecorder\n(sounddevice, 16 kHz)"]
    CTRL --> PILL["FloatingPill HUD\n(Spring Physics QPainter)"]
    CTRL --> DASH["SpeakDrop Dashboard\n(HTML/CSS/JS QWebEngineView)"]
    CTRL --> TRAY["System Tray"]
    MIC --> ENG["TinyASRWasmEngine\n(Hidden QWebEngineView)"]
    SRV["LocalAssetServer\n(127.0.0.1 + COOP/COEP)"] --> ENG
    ENG -->|"Committed / Final Text"| CTRL
    CTRL -->|"KEYEVENTF_UNICODE"| APP["Active Windows App"]
    CTRL --> HIST["Local History JSON\n(.tinyasr_data/)"]
```

---

## Testing

```bash
python -m unittest discover -s tests -v
```

---

## Attribution and License

SpeakDrop is an independent desktop application powered by [TinyASR](https://github.com/dkaraush/tinyasr) (by Telegram / dkaraush) and [Silero VAD](https://github.com/snakers4/silero-vad).

This project is licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for details.
