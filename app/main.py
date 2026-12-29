"""Application entry point and controller for TinyASR Desktop."""

from __future__ import annotations

import sys
import threading
import time
import uuid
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
    group_word_segments,
    helper_file_exists,
    load_settings,
    model_exists,
    reset_app_data,
    save_settings,
)
from app.downloader import ModelDownloader
from app.engine.wasm_engine import TinyASRWasmEngine
from app.file_transcribe import decode_media_to_pcm16k, get_ffmpeg_status
from app.hotkeys import GlobalHotkeyManager, format_hotkey_display
from app.i18n import is_rtl, tr
from app.injector import inject_text
from app.model_catalog import ModelCatalogSync, cache_is_stale, check_model_has_update, get_merged_models
from app.server import LocalAssetServer
from app.translator import TranslateDownloader, delete_lang_pack, is_pair_ready
from app.ui.pill import FloatingPill
from app.ui.tray import TrayController
from app.ui.web_dashboard import WebDashboardWindow
from app.updater import AppUpdater


class DictationController(QObject):
    """Coordinates hotkeys, microphone, embedded WASM engine, pill HUD, and tray."""

    _model_update_checked = Signal(dict)
    _file_decoded = Signal(str, object)  # job_id, numpy pcm16k
    _file_decode_failed = Signal(str, str)  # job_id, err

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._settings: Settings = load_settings()
        self._state: str = "loading"  # loading, ready, listening, refining
        self._quitting: bool = False
        self._latest_text: str = ""
        self._cancelled: bool = False
        self._file_jobs: list[dict] = []
        self._active_job_id: str | None = None
        self._active_cancel_event: threading.Event | None = None
        self._last_job_push: float = 0.0
        self._dashboard: WebDashboardWindow | None = None

        self._server = LocalAssetServer(ROOT_DIR, models_dir=MODELS_DIR)
        self._server.start()

        self._engine = TinyASRWasmEngine(self._server, self)
        self._downloader = ModelDownloader(models_dir=MODELS_DIR, parent=self)
        self._tr_downloader = TranslateDownloader(models_dir=MODELS_DIR, parent=self)
        self._pending_dict_translate: dict[str, str] | None = None
        self._catalog = ModelCatalogSync(parent=self)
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
        if cache_is_stale():
            QTimer.singleShot(2500, self._catalog.refresh)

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
        self._engine.partial_text.connect(self._on_partial_text)
        self._engine.final_text.connect(self._on_final_text)
        self._engine.file_progress.connect(self._on_file_progress)
        self._engine.file_done.connect(self._on_file_done)
        self._engine.tr_partial.connect(self._on_tr_partial)
        self._engine.tr_done.connect(self._on_tr_done)
        self._engine.tr_error.connect(self._on_tr_error)
        self._engine.error.connect(self._on_engine_error)

        self._tr_downloader.progress.connect(self._on_tr_dl_progress)
        self._tr_downloader.finished.connect(self._on_tr_dl_finished)
        self._tr_downloader.cancelled.connect(self._on_tr_dl_cancelled)
        self._tr_downloader.failed.connect(self._on_tr_dl_failed)

        self._downloader.progress.connect(self._on_dl_progress)
        self._downloader.finished.connect(self._on_dl_finished)
        self._downloader.cancelled.connect(self._on_dl_cancelled)
        self._downloader.failed.connect(self._on_dl_failed)
        self._catalog.catalog_updated.connect(self._on_catalog_updated)
        self._catalog.catalog_failed.connect(self._on_catalog_failed)
        self._model_update_checked.connect(
            lambda payload: self._dashboard is not None and self._dashboard.push_model_update_status(payload)
        )
        self._updater.update_checked.connect(self._on_update_checked)
        self._updater.update_progress.connect(self._on_update_progress)
        self._updater.update_finished.connect(self._on_update_finished)
        self._updater.restart_requested.connect(self.quit)
        self._file_decoded.connect(self._on_file_decoded)
        self._file_decode_failed.connect(self._on_file_decode_failed)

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
            motion_mode=self._settings.pill_motion,
            transition_mode=self._settings.pill_transition,
            edge_attach=self._settings.pill_edge_attach,
            respect_taskbar=self._settings.pill_respect_taskbar,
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
        self._start_next_file_job()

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
        self._start_next_file_job()

    def _on_engine_error(self, message: str) -> None:
        self._tray.set_state("error", "engine")
        self._pill.show_state("error", message[:48], auto_hide_ms=2200)
        self._state = "ready"
        # Prevent file queue deadlock if WASM errored during an active file job.
        if self._active_job_id is not None:
            job = self._find_job(self._active_job_id)
            if job is not None and job["status"] != "cancelled":
                job["status"] = "error"
                job["error"] = message
            self._active_job_id = None
            self._active_cancel_event = None
            self._push_jobs(force=True)
            self._start_next_file_job()

    def _on_mic_error(self, _message: str) -> None:
        lang = self._settings.ui_lang
        self._state = "ready"
        self._tray.set_state("ready")
        self._pill.show_state("error", tr(lang, "pill_mic_error"), auto_hide_ms=1800)

    def start_dictation(self) -> None:
        if self._state == "listening":
            return
        active_job = self._find_job(self._active_job_id)
        if active_job is not None and active_job["status"] == "running":
            if self._dashboard is not None:
                self._dashboard.push_toast("Finish or cancel file transcription first.")
            self._pill.show_state("error", "File running", auto_hide_ms=1400)
            return
        lang = self._settings.ui_lang
        self._cancelled = False
        self._latest_text = ""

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

        # Optional local dictation translation (e.g., speak Persian -> type English)
        if (
            self._settings.translate_dictation
            and self._settings.translate_src != self._settings.translate_tgt
            and is_pair_ready(self._settings.translate_src, self._settings.translate_tgt)
        ):
            req_id = f"dict:{uuid.uuid4().hex[:8]}"
            self._pending_dict_translate = {"id": req_id, "orig": final}
            badge = f"{self._settings.translate_src.upper()} → {self._settings.translate_tgt.upper()}"
            self._pill.show_state(
                "translating",
                tr(lang, "pill_translating"),
                auto_hide_ms=0,
                route_badge=badge,
            )
            self._engine.translate_text(
                req_id,
                final,
                self._settings.translate_src,
                self._settings.translate_tgt,
                self._settings.translate_formality,
            )
            return

        self._deliver_dictation_text(final)

    def _deliver_dictation_text(self, final: str) -> None:
        lang = self._settings.ui_lang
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
            self._dashboard.preview_pill_requested.connect(lambda st="expanded": self.preview_pill(state=st))
            self._dashboard.preview_sound_requested.connect(self._on_preview_sound)
            self._dashboard.start_dictation_requested.connect(self._on_tray_toggle)
            self._dashboard.download_model_requested.connect(self._on_download_model)
            self._dashboard.check_model_update_requested.connect(self._on_check_model_update)
            self._dashboard.cancel_download_requested.connect(self._on_cancel_download)
            self._dashboard.delete_model_requested.connect(self._on_delete_model)
            self._dashboard.refresh_catalog_requested.connect(self._catalog.refresh)
            self._dashboard.transcribe_file_requested.connect(self._on_transcribe_file)
            self._dashboard.enqueue_files_requested.connect(self._on_enqueue_files)
            self._dashboard.cancel_file_job_requested.connect(self._on_cancel_file_job)
            self._dashboard.remove_file_job_requested.connect(self._on_remove_file_job)
            self._dashboard.retry_file_job_requested.connect(self._on_retry_file_job)
            self._dashboard.clear_done_jobs_requested.connect(self._on_clear_done_jobs)
            self._dashboard.check_update_requested.connect(self._updater.check)
            self._dashboard.apply_update_requested.connect(self._updater.apply_update)
            self._dashboard.reset_data_requested.connect(self._on_reset_data)
            self._dashboard.translate_text_requested.connect(self._on_translate_text_req)
            self._dashboard.download_tr_pair_requested.connect(self._tr_downloader.download_pair)
            self._dashboard.cancel_tr_download_requested.connect(self._tr_downloader.cancel)
            self._dashboard.delete_tr_lang_requested.connect(self._on_delete_tr_lang)
            self._dashboard.set_file_jobs_provider(lambda: self._public_file_jobs())
            self._dashboard.set_ffmpeg_available(bool(get_ffmpeg_status()["available"]))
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

    def _on_tr_partial(self, req_id: str, text: str) -> None:
        if req_id.startswith("dict:"):
            return
        if self._dashboard is not None:
            self._dashboard.push_translate_event({"id": req_id, "status": "partial", "text": text})

    def _on_tr_done(self, req_id: str, text: str, ms: int) -> None:
        if self._pending_dict_translate and self._pending_dict_translate["id"] == req_id:
            orig = self._pending_dict_translate["orig"]
            self._pending_dict_translate = None
            self._deliver_dictation_text(text.strip() or orig)
            return
        if self._dashboard is not None:
            self._dashboard.push_translate_event({"id": req_id, "status": "done", "text": text, "ms": ms})

    def _on_tr_error(self, req_id: str, message: str) -> None:
        if self._pending_dict_translate and self._pending_dict_translate["id"] == req_id:
            orig = self._pending_dict_translate["orig"]
            self._pending_dict_translate = None
            self._deliver_dictation_text(orig)
            return
        if self._dashboard is not None:
            self._dashboard.push_translate_event({"id": req_id, "status": "error", "message": message})

    def _on_translate_text_req(self, req_id: str, text: str, src: str, tgt: str, ctrl: int) -> None:
        if not is_pair_ready(src, tgt):
            if self._dashboard is not None:
                self._dashboard.push_translate_event(
                    {"id": req_id, "status": "error", "message": "packs_missing"}
                )
            return
        self._engine.translate_text(req_id, text, src, tgt, ctrl)

    def _on_tr_dl_progress(self, key: str, done: int, total: int) -> None:
        if self._dashboard is not None:
            self._dashboard.push_translate_download(
                {"key": key, "status": "downloading", "done": done, "total": total}
            )

    def _on_tr_dl_finished(self, key: str) -> None:
        if self._dashboard is not None:
            self._dashboard.push_translate_download({"key": key, "status": "done"})
            self._dashboard.push_state()

    def _on_tr_dl_cancelled(self, key: str) -> None:
        if self._dashboard is not None:
            self._dashboard.push_translate_download({"key": key, "status": "cancelled"})

    def _on_tr_dl_failed(self, key: str, err: str) -> None:
        if self._dashboard is not None:
            self._dashboard.push_translate_download({"key": key, "status": "error", "error": err})

    def _on_delete_tr_lang(self, code: str) -> None:
        if delete_lang_pack(code) and self._dashboard is not None:
            self._dashboard.push_state()
            self._dashboard.push_toast("Language pack deleted")

    def _on_download_model(self, model_file: str) -> None:
        self._downloader.download(model_file)

    def _on_check_model_update(self, model_file: str) -> None:
        def _run() -> None:
            res = check_model_has_update(model_file, [MODELS_DIR, ROOT_DIR / "models"])
            self._model_update_checked.emit(res)

        threading.Thread(target=_run, daemon=True).start()

    def _on_cancel_download(self, model_file: str) -> None:
        self._downloader.cancel(model_file)

    def _on_delete_model(self, model_file: str) -> None:
        from app.downloader import is_safe_model_name
        if not is_safe_model_name(model_file):
            return
        removed = False
        for base in (MODELS_DIR, ROOT_DIR / "models"):
            for cand in (base / f"{model_file}.gz", base / model_file):
                if cand.is_file():
                    try:
                        cand.unlink()
                        removed = True
                    except OSError:
                        pass
        if model_file == self._settings.model_file and not model_exists(model_file):
            self._state = "no_model"
            if self._dashboard is not None:
                self._dashboard.update_engine_state("no_model")
        if self._dashboard is not None:
            self._dashboard.push_state()
            if removed:
                self._dashboard.push_toast("Model deleted")

    def _on_dl_cancelled(self, model_file: str) -> None:
        kind = "helper" if model_file.endswith(".gz") else "model"
        if self._dashboard is not None:
            self._dashboard.push_download_progress(model_file, 0, 0, status="cancelled", kind=kind)

    def _on_catalog_updated(self, count: int) -> None:
        if self._dashboard is not None:
            self._dashboard.push_state()
            self._dashboard.push_toast(f"Catalog updated ({count} models)")

    def _on_catalog_failed(self, err: str) -> None:
        if self._dashboard is not None:
            self._dashboard.push_toast(f"Catalog sync failed: {err}")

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

    def _public_file_jobs(self) -> list[dict]:
        return [
            {
                "id": j["id"],
                "name": j["name"],
                "size_mb": j["size_mb"],
                "model_file": j["model_file"],
                "lang": j["lang"],
                "apply_polish": j["apply_polish"],
                "status": j["status"],
                "pct": j["pct"],
                "duration_s": j["duration_s"],
                "text": j["text"],
                "words": j["words"],
                "segments": j["segments"],
                "error": j["error"],
            }
            for j in self._file_jobs
        ]

    def _find_job(self, job_id: str | None) -> dict | None:
        if not job_id:
            return None
        return next((j for j in self._file_jobs if j["id"] == job_id), None)

    def _push_jobs(self, force: bool = False) -> None:
        if self._dashboard is None:
            return
        now = time.monotonic()
        if not force and (now - self._last_job_push) < 0.12:
            return
        self._last_job_push = now
        self._dashboard.push_file_jobs(self._public_file_jobs())

    def _on_transcribe_file(self, path: str) -> None:
        self._on_enqueue_files([path], self._settings.model_file, self._settings.lang, self._settings.polish_enabled)

    def _on_enqueue_files(self, paths: list[str], model_file: str, lang: str, apply_polish: bool) -> None:
        target_model = model_file or self._settings.model_file
        info = next((m for m in get_merged_models() if m["file"] == target_model), None) or find_model(target_model)
        target_lang = lang if lang in info["langs"] else info["default_lang"]
        for raw_path in paths:
            p = Path(raw_path)
            if not p.is_file():
                continue
            try:
                size_mb = round(p.stat().st_size / (1024 * 1024), 1)
            except OSError:
                size_mb = 0.0
            self._file_jobs.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "path": str(p),
                    "name": p.name,
                    "size_mb": size_mb,
                    "model_file": target_model,
                    "lang": target_lang,
                    "apply_polish": bool(apply_polish),
                    "status": "queued",
                    "pct": 0.0,
                    "duration_s": 0.0,
                    "text": "",
                    "words": [],
                    "segments": [],
                    "error": "",
                }
            )
        self._push_jobs(force=True)
        self._start_next_file_job()

    def _start_next_file_job(self) -> None:
        if self._active_job_id is not None:
            return
        next_job = next((j for j in self._file_jobs if j["status"] == "queued"), None)
        if next_job is None:
            return

        if not model_exists(next_job["model_file"]):
            next_job["status"] = "error"
            next_job["error"] = f"Model not installed: {next_job['model_file']}"
            self._push_jobs(force=True)
            self._start_next_file_job()
            return

        if not self._engine.is_ready:
            return

        if not self._engine.is_model_loaded(next_job["model_file"]):
            # Trigger load and wait cleanly for _on_model_loaded to resume queue.
            self._engine.load_model(next_job["model_file"])
            return

        self._active_job_id = next_job["id"]
        next_job["status"] = "decoding"
        next_job["pct"] = 0.02
        cancel_ev = threading.Event()
        self._active_cancel_event = cancel_ev
        self._push_jobs(force=True)

        job_id = next_job["id"]
        path = next_job["path"]

        def _decode() -> None:
            try:
                pcm = decode_media_to_pcm16k(path, cancel_event=cancel_ev)
                self._file_decoded.emit(job_id, pcm)
            except Exception as exc:
                self._file_decode_failed.emit(job_id, str(exc))

        threading.Thread(target=_decode, daemon=True).start()

    def _on_file_decoded(self, job_id: str, pcm) -> None:  # noqa: ANN001
        job = self._find_job(job_id)
        if job is None or job["status"] == "cancelled" or self._active_job_id != job_id:
            return
        if self._state in ("listening", "refining"):
            QTimer.singleShot(400, lambda jid=job_id, arr=pcm: self._on_file_decoded(jid, arr))
            return
        job["duration_s"] = round(float(pcm.size) / 16000.0, 1)
        job["status"] = "running"
        job["pct"] = 0.08
        self._push_jobs(force=True)
        self._engine.transcribe_pcm_file(job["model_file"], job["lang"], pcm)

    def _on_file_decode_failed(self, job_id: str, err: str) -> None:
        job = self._find_job(job_id)
        if job is not None and job["status"] != "cancelled":
            job["status"] = "error" if err != "Cancelled" else "cancelled"
            job["error"] = "" if err == "Cancelled" else err
        if self._active_job_id == job_id:
            self._active_job_id = None
            self._active_cancel_event = None
        self._push_jobs(force=True)
        self._start_next_file_job()

    def _on_file_progress(self, pct: float) -> None:
        job = self._find_job(self._active_job_id)
        if job is None or job["status"] != "running":
            return
        job["pct"] = max(0.08, min(0.99, float(pct)))
        self._push_jobs(force=False)

    def _on_file_done(self, text: str, words: list) -> None:
        job = self._find_job(self._active_job_id)
        self._active_job_id = None
        self._active_cancel_event = None
        if job is not None and job["status"] != "cancelled":
            raw = text.strip()
            segs = group_word_segments(words or [], raw)
            if job["apply_polish"]:
                temp = Settings(polish_enabled=True, polish_rules=self._settings.polish_rules)
                final = apply_text_polish(raw, temp)
                segs = [{**sg, "text": apply_text_polish(sg["text"], temp)} for sg in segs]
            else:
                final = raw
            job["text"] = final
            job["words"] = words or []
            job["segments"] = segs
            job["pct"] = 1.0
            job["status"] = "done"
            if final:
                append_history(
                    final,
                    job["model_file"],
                    job["lang"],
                    words=words,
                    source=job["name"],
                )
            if self._dashboard is not None:
                self._dashboard.refresh_history()
        self._push_jobs(force=True)
        self._start_next_file_job()

    def _on_retry_file_job(self, job_id: str) -> None:
        job = self._find_job(job_id)
        if job is None or job["status"] not in ("error", "cancelled"):
            return
        job["status"] = "queued"
        job["pct"] = 0.0
        job["error"] = ""
        self._push_jobs(force=True)
        self._start_next_file_job()

    def _on_cancel_file_job(self, job_id: str) -> None:
        job = self._find_job(job_id)
        if job is None:
            return
        if job["status"] in ("queued", "decoding", "running"):
            job["status"] = "cancelled"
            if self._active_job_id == job_id and self._active_cancel_event is not None:
                self._active_cancel_event.set()
            self._push_jobs(force=True)

    def _on_remove_file_job(self, job_id: str) -> None:
        if self._active_job_id == job_id:
            self._on_cancel_file_job(job_id)
            return
        self._file_jobs = [j for j in self._file_jobs if j["id"] != job_id]
        self._push_jobs(force=True)

    def _on_clear_done_jobs(self) -> None:
        self._file_jobs = [j for j in self._file_jobs if j["status"] in ("queued", "decoding", "running")]
        self._push_jobs(force=True)

    def _on_preview_sound(self, kind: str) -> None:
        play_cue(
            kind or "start",
            enabled=True,
            pack=self._settings.sound_pack,
            volume=self._settings.sound_volume / 100.0,
        )

    def preview_pill(self, duration_ms: int = 2400, state: str = "expanded") -> None:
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
        hint = hints.get(lang, tr(lang, "pill_hold_hint"))
        if state == "listening":
            self._pill.show_state(
                "listening",
                tr(lang, "pill_listening"),
                hint_text=hint,
                preview_text="",
                auto_hide_ms=duration_ms,
            )
        elif state == "translating":
            src = (self._settings.translate_src or "fa").upper()
            tgt = (self._settings.translate_tgt or "en").upper()
            self._pill.show_state(
                "translating",
                tr(lang, "pill_translating"),
                route_badge=f"{src} → {tgt}",
                auto_hide_ms=duration_ms,
            )
        elif state == "done":
            self._pill.show_state(
                "done",
                tr(lang, "pill_done"),
                auto_hide_ms=min(duration_ms, 1800),
            )
        else:
            self._pill.show_state(
                "listening",
                tr(lang, "pill_listening"),
                hint_text=hint,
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

    def _on_reset_data(self) -> None:
        from app.ui.web_dashboard import _set_windows_startup

        prev_model = self._settings.model_file
        self._settings = reset_app_data()
        _set_windows_startup(self._settings.start_with_windows)
        self._apply_theme_and_layout()
        self._hotkeys.configure(self._settings.hotkey, self._settings.recording_mode)
        if self._engine.is_ready and model_exists(self._settings.model_file) and self._settings.model_file != prev_model:
            self._engine.load_model(self._settings.model_file)
        if cache_is_stale():
            self._catalog.refresh()
        if self._dashboard is not None:
            self._dashboard.set_settings(self._settings)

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
