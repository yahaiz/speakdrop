# TinyASR Desktop

A minimal, modern Windows voice dictation app powered locally by Telegram's open-source [TinyASR](https://github.com/dkaraush/tinyasr) WebAssembly runtime. Press a global shortcut from any application, speak, and insert the transcribed text directly into the active field with zero cloud calls.

![Floating Pill listening with live waveform and bilingual Persian + English preview](docs/assets/pill-listening-dark.png)

![Floating Pill confirmation state](docs/assets/pill-done-dark.png)

---

## Features

- **Completely local and private**: Runs quantized INT4 TinyASR models inside a hidden multi-threaded `QWebEngineView` over `127.0.0.1`. Audio never leaves your machine.
- **Global dictation anywhere**: Works in browsers, messaging apps, editors, office suites, and terminals using a customizable global hotkey (default: `Ctrl + Space`).
- **Hold-to-Talk and Toggle modes**: Hold the shortcut to speak and release to insert (default), or switch to toggle mode in Settings. Press `Esc` at any time to cancel.
- **Minimal animated Floating Pill HUD**: Frameless, focus-safe capsule with a live audio-reactive waveform, streaming text preview, refining shimmer, animated completion badge, and drag-to-reposition support.
- **Automatic text insertion**: Copies the final transcript and simulates `Ctrl + V` into the active window, with optional clipboard restoration.
- **Multi-language interface (i18n)**: Full UI translations with automatic RTL/LTR layout mirroring for English, Persian (`فارسی`), Arabic (`العربية`), Russian (`Русский`), and German (`Deutsch`).
- **Switchable speech models**: Ships configured for bilingual Persian + English (`en-fa.tzf`) by default, with instant switching to Persian v2 (`fa.tzf`) or English/Russian/Ukrainian (`en-ru-uk.tzf`) from the system tray.
- **Optional Text Polish rules**: Simple `source => target` replacement rules to refine technical or mathematical terms (for example, `یال ای => یال a`).
- **Searchable transcript history**: Stores the last 50 local transcripts for quick lookup and one-click copy.

---

## Screenshots

| Appearance Dashboard — Persian (RTL, Dark) | Appearance Dashboard — English (LTR, Light) |
| :---: | :---: |
| ![Appearance Dashboard Persian Dark](docs/assets/dashboard-appearance-fa.png) | ![Appearance Dashboard English Light](docs/assets/dashboard-appearance-en-light.png) |

![Dictation and Audio Settings Persian Dark](docs/assets/dashboard-dictation-fa.png)

---

## Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- Microphone input device

Install Python dependencies:

```bash
pip install -r requirements.txt
```

---

## Models

Download the models you want into the `models/` directory. Both compressed (`.gz`) and uncompressed files are supported.

| File | Description | Approx. Size |
| :--- | :--- | :---: |
| `en-fa.tzf.gz` | Bilingual English + Persian (default) | 28.7 MB |
| `fa.tzf.gz` | Dedicated Persian v2 (ZWNJ-preserving, colloquial) | 34.2 MB |
| `en-ru-uk.tzf.gz` | English, Russian, Ukrainian (optional) | 33.4 MB |
| `silero_vad.onnx.gz` | Voice Activity Detection (required) | 1.9 MB |
| `tinypar.tpar.gz` | Automatic paragraph splitting (optional) | 0.7 MB |

Example download commands (from [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) / [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR)):

```powershell
curl.exe -sSL -o models/silero_vad.onnx.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/silero_vad.onnx.gz
curl.exe -sSL -o models/tinypar.tpar.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/tinypar.tpar.gz
curl.exe -sSL -o models/en-fa.tzf.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/en-fa.tzf.gz
curl.exe -sSL -o models/fa.tzf.gz https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/fa.tzf.gz
```

---

## Usage

Launch the desktop app directly (opens the full Dashboard and runs in the system tray when closed):

```bash
python app/main.py
```

Or install **Desktop** and **Start Menu** shortcuts with the custom app icon:

```bash
python install_shortcuts.py
```

(On Windows, you can also double-click `setup_shortcuts.bat` once, or `start_app.bat` to launch directly. Pass `--tray` to start silently in the system tray.)

### Default Controls

| Action | Default |
| :--- | :--- |
| Dictate (Hold-to-Talk) | Hold `Ctrl + Space`, release to finish |
| Cancel active recording | `Esc` |
| Switch model or UI language | Right-click system tray icon |
| Open settings | Double-click tray icon or right-click -> Settings |
| Reposition Floating Pill | Drag the pill with the mouse |

### Web Demo (Optional)

The original browser-based TinyASR WebAssembly page is also included under `web/`. Run it locally with:

```bash
python serve.py
```

Then open `http://localhost:8080/web/`.

---

## Architecture

```mermaid
flowchart LR
    HK["Global Hotkey\n(Alt+Space / Custom)"] --> CTRL["DictationController\n(app/main.py)"]
    CTRL --> MIC["MicRecorder\n(sounddevice, 16 kHz)"]
    CTRL --> PILL["FloatingPill HUD\n(60fps QPainter)"]
    CTRL --> TRAY["TrayController\n(Quick Switch Menu)"]
    MIC --> ENG["TinyASRWasmEngine\n(Hidden QWebEngineView)"]
    SRV["LocalAssetServer\n(127.0.0.1 + COOP/COEP)"] --> ENG
    ENG -->|"Partial + Final Text"| CTRL
    CTRL -->|"Clipboard + Ctrl+V"| APP["Active Windows App"]
    CTRL --> HIST["Local History JSON\n(.tinyasr_data/)"]
```

---

## Project Structure

```text
.
├── app/
│   ├── main.py              # Entry point, single-instance lock, controller
│   ├── config.py            # Settings, model registry, history, text polish
│   ├── server.py            # In-process HTTP server with COOP/COEP headers
│   ├── audio.py             # 16 kHz mic capture, RMS meter, sound cues
│   ├── hotkeys.py           # Global Hold-to-Talk and Toggle hotkey hook
│   ├── injector.py          # Safe clipboard copy and Ctrl+V injection
│   ├── i18n.py              # Translations (en, fa, ar, ru, de) and RTL helpers
│   ├── engine/
│   │   └── wasm_engine.py   # QWebChannel bridge to TinyASR WASM worker
│   └── ui/
│       ├── theme.py         # Dark/Light/System palettes and QSS styles
│       ├── pill.py          # Animated floating pill HUD and live waveform
│       ├── tray.py          # Programmatic tray icon and context menu
│       ├── settings.py      # Settings dialog with hotkey capture
│       └── history.py       # Searchable transcript history dialog
├── web/                     # Prebuilt TinyASR WASM runtime and bridge page
├── models/                  # Local model weights (ignored by git)
├── docs/
│   ├── capture_previews.py  # Script to regenerate UI screenshots
│   └── assets/              # Documentation screenshots
├── tests/
│   └── test_core.py         # Unit tests
├── requirements.txt
├── start_app.bat
├── start.bat
├── serve.py
└── LICENSE
```

---

## Testing

Run the unit tests:

```bash
python -m unittest discover -s tests -v
```

Regenerate screenshots in `docs/assets/`:

```bash
python docs/capture_previews.py
```

---

## License

This project is licensed under the **GNU General Public License v3.0 or later** (`GPL-3.0-or-later`) to remain compatible with [TinyASR](https://github.com/dkaraush/tinyasr) and its models. See [LICENSE](LICENSE) for full details.
