"""Application entry point and controller for TinyASR Desktop."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

# Allow running directly via `python app/main.py` from any cwd.
if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QLockFile, QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from app import APP_NAME
from app.audio import MicRecorder, play_cue
from app.config import (
    DATA_DIR,
    MODELS_DIR,
    REQUIRED_HELPER_FILES,
    ROOT_DIR,
    Settings,
    append_history,
    apply_text_polish,
    ensure_data_dir,
    find_model,
    helper_file_exists,
    load_settings,
    model_exists,
    save_settings,
)
from app.downloader import ModelDownloader
from app.engine.wasm_engine import TinyASRWasmEngine
from app.file_transcribe import decode_media_to_pcm16k
from app.hotkeys import GlobalHotkeyManager, format_hotkey_display
from app.i18n import is_rtl, tr
from app.injector import inject_text
from app.server import LocalAssetServer
from app.ui.pill import FloatingPill
from app.ui.tray import TrayController
from app.ui.web_dashboard import WebDashboardWindow
from app.updater import AppUpdater


class DictationController(QObject):
    """Coordinates hotkeys, microphone, embedded WASM engine, pill HUD, and tray."""

    _file_decoded = Signal(object)  # numpy pcm16k
    _file_decode_failed = Signal(str, str)  # name, err

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._settings: Settings = load_settings()
        self._state: str = "loading"  # loading, ready, listening, refining
        self._quitting: bool = False
        self._latest_text: str = ""
        self._cancelled: bool = False
        self._streamed_text: str = ""
        self._active_file_name: str = ""
        self._dashboard: WebDashboardWindow | None = None

        self._server = LocalAssetServer(ROOT_DIR, models_dir=MODELS_DIR)
        self._server.start()

        self._engine = TinyASRWasmEngine(self._server, self)
        self._downloader = ModelDownloader(models_dir=MODELS_DIR, parent=self)
        self._updater = AppUpdater(parent=self)
        self._mic = MicRecorder(self)
        self._hotkeys = GlobalHotkeyManager(self)
        self._pill = FloatingPill()
        self._tray = TrayController(self._settings, self)

        self._apply_theme_and_layout()
        self._wire_signals()

        self._tray.set_state("loading")
        self._tray.show()
        self._hotkeys.configure(self._settings.hotkey, self._settings.recording_mode)

        # Auto-download missing helper/model files on first run (when not bundled in Setup).
        self._bootstrap_queue: list[str] = [
            f for f in REQUIRED_HELPER_FILES if not helper_file_exists(f)
        ]
        if not model_exists(self._settings.model_file):
            self._bootstrap_queue.append(self._settings.model_file)
        if self._bootstrap_queue:
            QTimer.singleShot(800, self._download_next_bootstrap)

        # Open full Dashboard on normal launch (skip when started with --tray).
        if "--tray" not in sys.argv:
            self.show_dashboard(page="overview")

        # Fallback timer in case final event is delayed
        self._finalize_timeout = QTimer(self)
        self._finalize_timeout.setSingleShot(True)
        self._finalize_timeout.timeout.connect(self._on_finalize_timeout)

    def _wire_signals(self) -> None:
        self._engine.ready.connect(self._on_engine_ready)
        self._engine.model_loading.connect(self._on_model_loading)
        self._engine.model_loaded.connect(self._on_model_loaded)
        self._engine.committed_text.connect(self._on_committed_text)
        self._engine.partial_text.connect(self._on_partial_text)
        self._engine.final_text.connect(self._on_final_text)
        self._engine.file_progress.connect(self._on_file_progress)
        self._engine.file_done.connect(self._on_file_done)
        self._engine.error.connect(self._on_engine_error)

        self._downloader.progress.connect(self._on_dl_progress)
        self._downloader.finished.connect(self._on_dl_finished)
        self._downloader.failed.connect(self._on_dl_failed)
        self._updater.update_checked.connect(self._on_update_checked)
        self._updater.update_progress.connect(self._on_update_progress)
        self._updater.update_finished.connect(self._on_update_finished)
        self._updater.restart_requested.connect(self.quit)
        self._file_decoded.connect(
            lambda pcm: self._engine.transcribe_pcm_file(
                self._settings.model_file, self._settings.lang, pcm
            )
        )
        self._file_decode_failed.connect(
            lambda name, err: self._dashboard is not None
            and self._dashboard.push_file_progress(0.0, status="error", name=name, err=err)
        )

        self._mic.chunk_ready.connect(self._engine.push_audio)
        self._mic.level_changed.connect(self._pill.set_level)
        self._mic.error.connect(self._on_mic_error)

        self._hotkeys.activated.connect(self.start_dictation)
        self._hotkeys.released.connect(self.stop_dictation)
        self._hotkeys.cancelled.connect(self.cancel_dictation)

        self._pill.position_changed.connect(self._on_pill_moved)

        self._tray.toggle_dictation.connect(self._on_tray_toggle)
        self._tray.model_selected.connect(self._on_model_selected)
        self._tray.ui_lang_selected.connect(self._on_ui_lang_selected)
        self._tray.open_history.connect(self.show_history)
        self._tray.open_settings.connect(self.show_settings)
        self._tray.quit_requested.connect(self.quit)

    def _apply_theme_and_layout(self) -> None:
        custom_pos = (
            (self._settings.pill_x, self._settings.pill_y)
            if self._settings.pill_x is not None and self._settings.pill_y is not None
            else None
        )
        self._pill.apply_style(
            style_id=self._settings.pill_style,
            rtl=is_rtl(self._settings.ui_lang),
            position_mode=self._settings.pill_position,
            custom_pos=custom_pos,
        )
        self._tray.update_settings(self._settings)

    def _on_engine_ready(self, threads: int) -> None:
        target = self._settings.model_file
        if not model_exists(target):
            self._state = "no_model"
            self._tray.set_state("error", tr(self._settings.ui_lang, "model_missing"))
            if self._dashboard is not None:
                self._dashboard.update_engine_state("no_model")
            return
        self._tray.set_state("loading", f"{threads}t")
        if self._dashboard is not None:
            self._dashboard.update_engine_state("loading")
        self._engine.load_model(target)

    def _on_model_loading(self, model_file: str) -> None:
        self._state = "loading"
        self._tray.set_state("loading", model_file.replace(".tzf", ""))
        if self._dashboard is not None:
            self._dashboard.update_engine_state("loading")

    def _on_model_loaded(self, model_file: str, _ms: int) -> None:
        if self._state != "listening":
            self._state = "ready"
            self._tray.set_state("ready", model_file.replace(".tzf", ""))
            if self._dashboard is not None:
                self._dashboard.update_engine_state("ready")

    def _on_engine_error(self, message: str) -> None:
        self._tray.set_state("error", "engine")
        self._pill.show_state("error", message[:48], auto_hide_ms=2200)
        self._state = "ready"

    def _on_mic_error(self, _message: str) -> None:
        lang = self._settings.ui_lang
        self._state = "ready"
        self._tray.set_state("ready")
        self._pill.show_state("error", tr(lang, "pill_mic_error"), auto_hide_ms=1800)

    def start_dictation(self) -> None:
        if self._state == "listening":
            return
        lang = self._settings.ui_lang
        self._cancelled = False
        self._latest_text = ""
        self._streamed_text = ""

        if not self._engine.is_ready or not self._engine.is_model_loaded(self._settings.model_file):
            self._pill.show_state("loading", tr(lang, "pill_loading"))
            if self._engine.is_ready:
                self._engine.load_model(self._settings.model_file)
            return

        if not self._mic.start(self._settings.mic_device):
            return

        self._state = "listening"
        self._tray.set_state("listening")
        play_cue(
            "start",
            self._settings.sound_cues,
            pack=self._settings.sound_pack,
            volume=self._settings.sound_volume / 100.0,
        )
        self._engine.start_session(self._settings.model_file, self._settings.lang)

        hk = format_hotkey_display(self._settings.hotkey)
        hint_key = "pill_hold_hint" if self._settings.recording_mode == "hold" else "pill_toggle_hint"
        self._pill.show_state(
            "listening",
            tr(lang, "pill_listening"),
            hint_text=tr(lang, hint_key, hotkey=hk),
            preview_text="",
        )

    def stop_dictation(self) -> None:
        if self._state != "listening":
            return
        self._state = "refining"
        self._mic.stop()
        self._tray.set_state("refining")
        self._pill.show_state("refining", tr(self._settings.ui_lang, "pill_refining"))
        self._engine.stop_session()
        self._finalize_timeout.start(2500)

    def cancel_dictation(self) -> None:
        if self._state not in ("listening", "refining"):
            return
        self._cancelled = True
        self._finalize_timeout.stop()
        self._mic.stop()
        self._engine.stop_session()
        self._state = "ready"
        self._tray.set_state("ready", self._settings.model_file.replace(".tzf", ""))
        if self._dashboard is not None:
            self._dashboard.refresh_history()
        play_cue(
            "cancel",
            self._settings.sound_cues,
            pack=self._settings.sound_pack,
            volume=self._settings.sound_volume / 100.0,
        )
        self._pill.show_state(
            "cancelled", tr(self._settings.ui_lang, "pill_cancelled"), auto_hide_ms=700
        )

    def _on_committed_text(self, chunk: str) -> None:
        if self._state != "listening" or self._settings.insert_mode != "streaming":
            return
        polished = apply_text_polish(chunk.strip(), self._settings)
        if not polished:
            return
        prefix = " " if self._streamed_text else ""
        inject_text(
            prefix + polished,
            auto_paste=self._settings.auto_paste,
            restore_clipboard=self._settings.restore_clipboard,
        )
        self._streamed_text = (self._streamed_text + prefix + polished).strip()

    def _on_partial_text(self, text: str) -> None:
        if self._state in ("listening", "refining"):
            self._latest_text = text
            self._pill.set_preview(text)

    def _on_final_text(self, text: str) -> None:
        self._finalize_timeout.stop()
        if self._cancelled:
            self._cancelled = False
            self._state = "ready"
            return
        self._finish_with_text(text or self._latest_text)

    def _on_finalize_timeout(self) -> None:
        if self._state == "refining":
            self._finish_with_text(self._latest_text)

    def _finish_with_text(self, raw_text: str) -> None:
        lang = self._settings.ui_lang
        final = apply_text_polish(raw_text.strip(), self._settings)
        self._state = "ready"
        self._tray.set_state("ready", self._settings.model_file.replace(".tzf", ""))

        if not final:
            self._pill.show_state("cancelled", tr(lang, "pill_empty"), auto_hide_ms=900)
            return

        if self._settings.insert_mode == "streaming" and self._streamed_text:
            # Avoid duplicating words already typed live during speech.
            if final.startswith(self._streamed_text):
                tail = final[len(self._streamed_text) :].strip()
                result = (
                    inject_text(
                        " " + tail,
                        auto_paste=self._settings.auto_paste,
                        restore_clipboard=self._settings.restore_clipboard,
                    )
                    if tail
                    else "inserted"
                )
            else:
                result = "inserted"
            self._streamed_text = ""
        else:
            result = inject_text(
                final,
                auto_paste=self._settings.auto_paste,
                restore_clipboard=self._settings.restore_clipboard,
            )
        append_history(final, self._settings.model_file, self._settings.lang)
        if self._dashboard is not None:
            self._dashboard.refresh_history()
        play_cue(
            "done",
            self._settings.sound_cues,
            pack=self._settings.sound_pack,
            volume=self._settings.sound_volume / 100.0,
        )
        done_label = tr(lang, "pill_done" if result == "inserted" else "pill_copied")
        self._pill.show_state("done", done_label, preview_text="", auto_hide_ms=760)

    def _on_tray_toggle(self) -> None:
        if self._state == "listening":
            self.stop_dictation()
        else:
            self.start_dictation()

    def _on_model_selected(self, model_file: str) -> None:
        info = find_model(model_file)
        self._settings.model_file = model_file
        if self._settings.lang not in info["langs"]:
            self._settings.lang = info["default_lang"]
        save_settings(self._settings)
        self._tray.update_settings(self._settings)
        if self._engine.is_ready and model_exists(model_file):
            self._engine.load_model(model_file)

    def _on_ui_lang_selected(self, code: str) -> None:
        self._settings.ui_lang = code
        save_settings(self._settings)
        self._apply_theme_and_layout()

    def _on_pill_moved(self, x: int, y: int) -> None:
        self._settings.pill_position = "custom"
        self._settings.pill_x = x
        self._settings.pill_y = y
        save_settings(self._settings)

    def show_dashboard(self, page: str | None = None) -> None:
        if self._dashboard is None:
            self._dashboard = WebDashboardWindow(
                self._server,
                self._settings,
                engine_state=self._state,
            )
            self._dashboard.settings_changed.connect(self._on_settings_saved)
            self._dashboard.preview_pill_requested.connect(self.preview_pill)
            self._dashboard.preview_sound_requested.connect(self._on_preview_sound)
            self._dashboard.start_dictation_requested.connect(self._on_tray_toggle)
            self._dashboard.download_model_requested.connect(self._on_download_model)
            self._dashboard.transcribe_file_requested.connect(self._on_transcribe_file)
            self._dashboard.check_update_requested.connect(self._updater.check)
            self._dashboard.apply_update_requested.connect(self._updater.apply_update)
        if page is not None:
            self._dashboard.switch_tab(page)
        self._dashboard.show()
        self._dashboard.raise_()
        self._dashboard.activateWindow()

    def _download_next_bootstrap(self) -> None:
        if not self._bootstrap_queue:
            return
        item = self._bootstrap_queue[0]
        if item.endswith(".gz"):
            self._downloader.download_raw(item)
        else:
            self._downloader.download(item)

    def _on_download_model(self, model_file: str) -> None:
        self._downloader.download(model_file)

    def _on_dl_progress(self, model_file: str, done: int, total: int) -> None:
        if self._dashboard is not None:
            kind = "helper" if model_file.endswith(".gz") else "model"
            self._dashboard.push_download_progress(model_file, done, total, status="downloading", kind=kind)

    def _on_dl_finished(self, model_file: str) -> None:
        kind = "helper" if model_file.endswith(".gz") else "model"
        if self._bootstrap_queue and self._bootstrap_queue[0] == model_file:
            self._bootstrap_queue.pop(0)
            if self._bootstrap_queue:
                self._download_next_bootstrap()
        if self._dashboard is not None:
            self._dashboard.push_download_progress(model_file, 1, 1, status="done", kind=kind)
            self._dashboard.push_state()
        if kind == "model" and model_file == self._settings.model_file and self._engine.is_ready:
            self._engine.load_model(model_file)

    def _on_dl_failed(self, model_file: str, err: str) -> None:
        kind = "helper" if model_file.endswith(".gz") else "model"
        if self._bootstrap_queue and self._bootstrap_queue[0] == model_file:
            self._bootstrap_queue.pop(0)
            if self._bootstrap_queue:
                self._download_next_bootstrap()
        if self._dashboard is not None:
            self._dashboard.push_download_progress(model_file, 0, 0, status="error", err=err, kind=kind)

    def _on_update_checked(self, payload: dict) -> None:
        if self._dashboard is not None:
            self._dashboard.push_update_status(payload)

    def _on_update_progress(self, done: int, total: int) -> None:
        if self._dashboard is not None:
            self._dashboard.push_update_status({"status": "updating", "done": done, "total": total})

    def _on_update_finished(self, ok: bool, message: str) -> None:
        if self._dashboard is not None:
            status = "installing" if (ok and "Installing" in message) else ("updated" if ok else "error")
            self._dashboard.push_update_status({"status": status, "message": message})

    def _on_transcribe_file(self, path: str) -> None:
        name = Path(path).name
        if not self._engine.is_ready or not self._engine.is_model_loaded(self._settings.model_file):
            if self._dashboard is not None:
                self._dashboard.push_file_progress(0.0, status="error", name=name, err="Model not ready yet.")
            return
        self._active_file_name = name
        if self._dashboard is not None:
            self._dashboard.push_file_progress(0.02, status="decoding", name=name)

        def _decode_and_run() -> None:
            try:
                pcm = decode_media_to_pcm16k(path)
                self._file_decoded.emit(pcm)
            except Exception as exc:
                self._file_decode_failed.emit(name, str(exc))

        threading.Thread(target=_decode_and_run, daemon=True).start()

    def _on_file_progress(self, pct: float) -> None:
        if self._dashboard is not None:
            self._dashboard.push_file_progress(pct, status="running", name=self._active_file_name)

    def _on_file_done(self, text: str, words: list) -> None:
        polished = apply_text_polish(text.strip(), self._settings)
        if polished:
            append_history(
                polished,
                self._settings.model_file,
                self._settings.lang,
                words=words,
                source=self._active_file_name or None,
            )
        if self._dashboard is not None:
            self._dashboard.push_file_progress(1.0, status="done", name=self._active_file_name)
            self._dashboard.refresh_history()
        self._active_file_name = ""

    def _on_preview_sound(self, kind: str) -> None:
        play_cue(
            kind or "start",
            enabled=True,
            pack=self._settings.sound_pack,
            volume=self._settings.sound_volume / 100.0,
        )

    def preview_pill(self, duration_ms: int = 2200) -> None:
        lang = self._settings.ui_lang
        samples = {
            "fa": "سلام، چطوری؟ امروز ساعت ۳ جلسه داریم.",
            "ar": "مرحباً، كيف حالك؟ لدينا اجتماع اليوم.",
            "ru": "Привет! Сегодня в 3 часа встреча.",
            "de": "Hallo! Wir treffen uns heute um 15 Uhr.",
            "en": "Hello! Let's catch up today at 3 PM.",
        }
        hints = {
            "fa": "رها کنید",
            "ar": "حرر للإنهاء",
            "ru": "Отпустите",
            "de": "Loslassen",
            "en": "Release",
        }
        sample = samples.get(lang, samples["en"])
        self._pill.show_state(
            "listening",
            tr(lang, "pill_listening"),
            hint_text=hints.get(lang, tr(lang, "pill_hold_hint")),
            preview_text=sample,
            auto_hide_ms=duration_ms,
        )

    def show_settings(self) -> None:
        self.show_dashboard(page="appearance")

    def _on_settings_saved(self, new_settings: Settings) -> None:
        prev_model = self._settings.model_file
        self._settings = new_settings
        save_settings(self._settings)
        self._apply_theme_and_layout()
        self._hotkeys.configure(self._settings.hotkey, self._settings.recording_mode)
        if new_settings.model_file != prev_model and self._engine.is_ready:
            self._engine.load_model(new_settings.model_file)

    def show_history(self) -> None:
        self.show_dashboard(page="history")

    @Slot()
    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._hotkeys.stop()
        self._mic.stop()
        if self._dashboard is not None:
            self._dashboard.shutdown()
            self._dashboard.deleteLater()
        self._engine.shutdown()
        self._server.stop()
        self._tray.hide()
        self._app.quit()


def main() -> int:
    # Dedicated lightweight WebView2 helper subprocess modes (no QApplication).
    if "--webview-engine" in sys.argv:
        idx = sys.argv.index("--webview-engine")
        url = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
        from app.webview_host import run_engine_webview
        return run_engine_webview(url, DATA_DIR / "webview_engine")

    if "--webview-dashboard" in sys.argv:
        idx = sys.argv.index("--webview-dashboard")
        url = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""
        title = sys.argv[idx + 2] if idx + 2 < len(sys.argv) else APP_NAME
        dark = (sys.argv[idx + 3] == "1") if idx + 3 < len(sys.argv) else False
        icon_path = str(ROOT_DIR / "docs" / "assets" / "speakdrop.ico")
        from app.webview_host import run_dashboard_webview
        return run_dashboard_webview(url, DATA_DIR / "webview_dashboard", title=title, dark=dark, icon_path=icon_path)

    ensure_data_dir()
    lock = QLockFile(str(DATA_DIR / "tinyasr_desktop.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return 0

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    controller = DictationController(app)
    app.aboutToQuit.connect(controller.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
