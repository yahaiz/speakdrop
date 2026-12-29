"""Modern HTML/CSS/JS Dashboard hosted in a lightweight Windows Edge WebView2 subprocess."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import winreg
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog

from app import __version__
from app.audio import list_input_devices
from app.config import (
    AVAILABLE_MODELS,
    Settings,
    clear_history,
    delete_history_item,
    find_model,
    format_srt,
    format_txt,
    format_vtt,
    load_history,
    model_exists,
)
from app.i18n import tr
from app.injector import copy_text
from app.model_catalog import format_model_label, get_merged_models
from app.server import LocalAssetServer
from app.translator import get_core_size_mb, get_translate_languages, is_core_installed
from app.ui.theme import detect_windows_dark

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APP_NAME = "SpeakDrop"


def _set_windows_startup(enabled: bool) -> None:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE
        )
        if enabled:
            cmd = (
                f'"{sys.executable}" --tray'
                if getattr(sys, "frozen", False)
                else f'"{sys.executable}" "{sys.argv[0]}" --tray'
            )
            winreg.SetValueEx(key, STARTUP_APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, STARTUP_APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


def _build_dashboard_cmd(url: str, title: str, dark: bool) -> list[str]:
    args = ["--webview-dashboard", url, title, "1" if dark else "0"]
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, sys.argv[0], *args]


class WebDashboardWindow(QObject):
    """Controller for the native WebView2 dashboard subprocess (zero QtWebEngine)."""

    settings_changed = Signal(object)  # Settings
    preview_pill_requested = Signal(str)  # state: "listening" | "expanded" | "translating" | "done"
    preview_sound_requested = Signal(str)
    start_dictation_requested = Signal()
    download_model_requested = Signal(str)
    check_model_update_requested = Signal(str)
    cancel_download_requested = Signal(str)
    delete_model_requested = Signal(str)
    refresh_catalog_requested = Signal()
    transcribe_file_requested = Signal(str)
    enqueue_files_requested = Signal(list, str, str, bool)  # paths, model_file, lang, apply_polish
    cancel_file_job_requested = Signal(str)
    remove_file_job_requested = Signal(str)
    retry_file_job_requested = Signal(str)
    clear_done_jobs_requested = Signal()
    check_update_requested = Signal()
    apply_update_requested = Signal()
    reset_data_requested = Signal()
    translate_text_requested = Signal(str, str, str, str, int)  # req_id, text, src, tgt, ctrl
    download_tr_pair_requested = Signal(str, str)  # src, tgt
    cancel_tr_download_requested = Signal(str)  # key
    delete_tr_lang_requested = Signal(str)  # lang code
    _action_received = Signal(str, dict)  # marshal HTTP thread callbacks onto Qt main thread

    def __init__(
        self,
        server: LocalAssetServer,
        settings: Settings,
        engine_state: str = "ready",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._server = server
        self._settings = copy.deepcopy(settings)
        self._engine_state = engine_state
        self._proc: subprocess.Popen | None = None
        self._pending_tab: str | None = None
        self._file_jobs_provider = lambda: []
        self._ffmpeg_available = True

        self._action_received.connect(self._handle_action)
        self._server.set_handler("dashboard", self._on_http_action)

    def set_file_jobs_provider(self, fn) -> None:  # noqa: ANN001
        self._file_jobs_provider = fn

    def set_ffmpeg_available(self, available: bool) -> None:
        self._ffmpeg_available = available

    def _use_dark_titlebar(self) -> bool:
        theme = self._settings.theme
        return theme == "dark" or (theme == "system" and detect_windows_dark())

    def _on_http_action(self, action: str, payload: dict[str, Any]) -> None:
        self._action_received.emit(action, payload)

    def _handle_action(self, action: str, payload: dict[str, Any]) -> None:
        if action == "requestState":
            self.push_state()
            if self._pending_tab:
                tab = self._pending_tab
                self._pending_tab = None
                self._server.publish("dashboard", {"cmd": "switchTab", "name": tab})
        elif action == "updateSettings":
            patch = payload.get("patch") if isinstance(payload.get("patch"), dict) else payload
            if isinstance(patch, dict):
                self._on_patch(patch)
        elif action == "previewPill":
            st = str(payload.get("state") or "expanded")
            if st not in ("listening", "expanded", "translating", "done"):
                st = "expanded"
            self.preview_pill_requested.emit(st)
        elif action == "previewSound":
            self.preview_sound_requested.emit(str(payload.get("kind") or "start"))
        elif action == "startDictation":
            self.start_dictation_requested.emit()
        elif action == "copyText":
            txt = str(payload.get("text") or "")
            if txt:
                copy_text(txt)
        elif action == "clearHistory":
            clear_history()
            self.push_state()
        elif action == "deleteHistoryItem":
            item_id = str(payload.get("id") or "") or None
            try:
                idx = int(payload.get("index", -1))
            except (TypeError, ValueError):
                idx = -1
            delete_history_item(idx, item_id=item_id)
            self.push_state()
        elif action == "exportHistory":
            fmt = str(payload.get("fmt") or "txt")
            item_id = str(payload.get("id") or "") or None
            try:
                idx = int(payload.get("index", -1))
            except (TypeError, ValueError):
                idx = -1
            self._on_export_history(fmt, idx, item_id=item_id)
        elif action == "refreshMics":
            self.push_state()
        elif action == "refreshCatalog":
            self.refresh_catalog_requested.emit()
        elif action == "openUrl":
            import webbrowser
            target = str(payload.get("url") or "")
            if target.startswith("https://"):
                webbrowser.open(target)
        elif action == "downloadModel":
            mf = str(payload.get("model_file") or "")
            if mf:
                self.download_model_requested.emit(mf)
        elif action == "checkModelUpdate":
            mf = str(payload.get("model_file") or "")
            if mf:
                self.check_model_update_requested.emit(mf)
        elif action == "cancelModelDownload":
            mf = str(payload.get("model_file") or "")
            if mf:
                self.cancel_download_requested.emit(mf)
        elif action == "deleteModel":
            mf = str(payload.get("model_file") or "")
            if mf:
                self.delete_model_requested.emit(mf)
        elif action == "pickMediaFile":
            self._on_pick_files(
                str(payload.get("model_file") or self._settings.model_file),
                str(payload.get("lang") or self._settings.lang),
                bool(payload.get("apply_polish", self._settings.polish_enabled)),
            )
        elif action == "cancelFileJob":
            self.cancel_file_job_requested.emit(str(payload.get("id") or ""))
        elif action == "removeFileJob":
            self.remove_file_job_requested.emit(str(payload.get("id") or ""))
        elif action == "retryFileJob":
            self.retry_file_job_requested.emit(str(payload.get("id") or ""))
        elif action == "recheckFfmpeg":
            from app.file_transcribe import get_ffmpeg_status
            self._ffmpeg_available = bool(get_ffmpeg_status()["available"])
            self.push_state()
        elif action == "clearDoneFileJobs":
            self.clear_done_jobs_requested.emit()
        elif action == "exportJob":
            self._on_export_job(str(payload.get("id") or ""), str(payload.get("fmt") or "txt"))
        elif action == "transcribeFilePath":
            p = str(payload.get("path") or "")
            if p:
                self.transcribe_file_requested.emit(p)
        elif action == "checkUpdate":
            self.check_update_requested.emit()
        elif action == "applyUpdate":
            self.apply_update_requested.emit()
        elif action == "resetData":
            self.reset_data_requested.emit()
        elif action == "translateText":
            txt = str(payload.get("text") or "").strip()
            src = str(payload.get("src") or self._settings.translate_src)
            tgt = str(payload.get("tgt") or self._settings.translate_tgt)
            rid = str(payload.get("id") or "")
            try:
                ctrl = int(payload.get("ctrl", 0))
            except (TypeError, ValueError):
                ctrl = 0
            if txt:
                self.translate_text_requested.emit(rid, txt, src, tgt, ctrl)
        elif action == "downloadTranslatePair":
            src = str(payload.get("src") or self._settings.translate_src)
            tgt = str(payload.get("tgt") or self._settings.translate_tgt)
            self.download_tr_pair_requested.emit(src, tgt)
        elif action == "cancelTranslateDownload":
            self.cancel_tr_download_requested.emit(str(payload.get("key") or ""))
        elif action == "deleteTranslateLang":
            self.delete_tr_lang_requested.emit(str(payload.get("code") or ""))

    def show(self) -> None:
        if self._proc is None or self._proc.poll() is not None:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            title = tr(self._settings.ui_lang, "app_name")
            cmd = _build_dashboard_cmd(
                self._server.dashboard_url,
                title,
                self._use_dark_titlebar(),
            )
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        else:
            self._server.publish("dashboard_host", {"cmd": "show"})

    def raise_(self) -> None:
        pass

    def activateWindow(self) -> None:  # noqa: N802
        pass

    def hide(self) -> None:
        self._server.publish("dashboard_host", {"cmd": "hide"})

    def shutdown(self) -> None:
        self._server.publish("dashboard_host", {"cmd": "shutdown"})
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except Exception:
                    pass

    def _on_pick_files(self, model_file: str, lang: str, apply_polish: bool) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            None,
            "Select audio or video files",
            "",
            "Media files (*.wav *.mp3 *.m4a *.ogg *.flac *.aac *.opus *.mp4 *.webm *.mkv *.mov);;All files (*.*)",
        )
        if paths:
            self.enqueue_files_requested.emit(paths, model_file, lang, apply_polish)

    def _on_export_job(self, job_id: str, fmt: str) -> None:
        jobs = self._file_jobs_provider()
        job = next((j for j in jobs if j.get("id") == job_id), None)
        if not job or not job.get("text"):
            return
        stem = Path(str(job.get("name") or "transcript")).stem
        if fmt == "srt":
            content = format_srt(job)
            default_name, filt = f"{stem}.srt", "SubRip Subtitle (*.srt)"
        elif fmt == "vtt":
            content = format_vtt(job)
            default_name, filt = f"{stem}.vtt", "WebVTT Subtitle (*.vtt)"
        else:
            content = format_txt([job])
            default_name, filt = f"{stem}.txt", "Text file (*.txt)"

        save_path, _ = QFileDialog.getSaveFileName(None, "Export transcript", default_name, filt)
        if save_path:
            try:
                Path(save_path).write_text(content, encoding="utf-8")
                self.push_toast("Exported")
            except OSError as exc:
                self.push_toast(str(exc))

    def push_file_jobs(self, jobs: list[dict[str, Any]]) -> None:
        self._server.publish("dashboard", {"cmd": "fileJobs", "data": jobs})

    def _on_export_history(self, fmt: str, index: int, item_id: str | None = None) -> None:
        items = load_history()
        if not items:
            return
        matched = next((it for it in items if item_id and it.get("id") == item_id), None)
        entry_ref = matched if matched is not None else (items[index] if 0 <= index < len(items) else items[0])
        stem = Path(str(entry_ref.get("source") or "transcript")).stem if fmt in ("srt", "vtt") else "transcript"
        if fmt == "srt":
            content = format_srt(entry_ref)
            default_name, filt = f"{stem}.srt", "SubRip Subtitle (*.srt)"
        elif fmt == "vtt":
            content = format_vtt(entry_ref)
            default_name, filt = f"{stem}.vtt", "WebVTT Subtitle (*.vtt)"
        else:
            subset = [matched] if matched is not None else ([items[index]] if 0 <= index < len(items) else items)
            content = format_txt(subset)
            default_name, filt = f"{stem}.txt", "Text file (*.txt)"

        save_path, _ = QFileDialog.getSaveFileName(None, "Export transcript", default_name, filt)
        if save_path:
            try:
                Path(save_path).write_text(content, encoding="utf-8")
                self.push_toast("Exported")
            except OSError as exc:
                self.push_toast(str(exc))

    def _build_payload(self) -> dict[str, Any]:
        lang = self._settings.ui_lang
        models = [
            {
                "file": m["file"],
                "label": format_model_label(
                    list(m.get("langs") or []),
                    str(m.get("id") or m["file"].replace(".tzf", "")),
                    lang,
                ),
                "size_mb": m["size_mb"],
                "langs": m["langs"],
                "default_lang": m["default_lang"],
                "exists": model_exists(m["file"]),
                "remote": bool(m.get("remote")),
            }
            for m in get_merged_models()
        ]
        mics = [{"id": None, "name": tr(lang, "mic_default")}] + [
            {"id": idx, "name": name} for idx, name in list_input_devices()
        ]
        return {
            "settings": asdict(self._settings),
            "models": models,
            "mics": mics,
            "history": load_history(),
            "engine_state": self._engine_state,
            "system_dark": detect_windows_dark(),
            "app_version": __version__,
            "ffmpeg_available": self._ffmpeg_available,
            "file_jobs": self._file_jobs_provider(),
            "translate": {
                "core_installed": is_core_installed(),
                "core_size_mb": get_core_size_mb(),
                "langs": get_translate_languages(lang),
            },
        }

    def set_settings(self, settings: Settings) -> None:
        self._settings = copy.deepcopy(settings)
        self.push_state()

    def push_state(self) -> None:
        self._server.publish("dashboard", {"cmd": "state", "data": self._build_payload()})

    def push_model_update_status(self, payload: dict[str, Any]) -> None:
        self._server.publish("dashboard", {"cmd": "modelUpdateStatus", "data": payload})

    def push_translate_event(self, payload: dict[str, Any]) -> None:
        self._server.publish("dashboard", {"cmd": "translateEvent", "data": payload})

    def push_translate_download(self, payload: dict[str, Any]) -> None:
        self._server.publish("dashboard", {"cmd": "translateDownload", "data": payload})

    def push_download_progress(
        self,
        model_file: str,
        done: int,
        total: int,
        status: str = "downloading",
        err: str = "",
        kind: str = "model",
    ) -> None:
        self._server.publish(
            "dashboard",
            {
                "cmd": "downloadProgress",
                "data": {
                    "model": model_file,
                    "done": done,
                    "total": total,
                    "status": status,
                    "error": err,
                    "kind": kind,
                },
            },
        )

    def push_file_progress(
        self, pct: float, status: str = "running", name: str = "", err: str = ""
    ) -> None:
        self._server.publish(
            "dashboard",
            {
                "cmd": "fileProgress",
                "data": {"pct": pct, "status": status, "name": name, "error": err},
            },
        )

    def push_toast(self, message: str) -> None:
        self._server.publish("dashboard", {"cmd": "toast", "message": message})

    def push_update_status(self, payload: dict[str, Any]) -> None:
        self._server.publish("dashboard", {"cmd": "updateStatus", "data": payload})

    def update_engine_state(self, state: str) -> None:
        self._engine_state = state
        self.push_state()

    def refresh_history(self) -> None:
        self.push_state()

    def switch_tab(self, name: str) -> None:
        self._pending_tab = name
        if self._proc is not None and self._proc.poll() is None:
            self._server.publish("dashboard", {"cmd": "switchTab", "name": name})

    def _on_patch(self, patch: dict[str, Any]) -> None:
        changed = False
        for k, v in patch.items():
            if k in Settings.__dataclass_fields__:
                setattr(self._settings, k, v)
                changed = True
                if k == "model_file":
                    info = find_model(str(v))
                    if self._settings.lang not in info["langs"]:
                        self._settings.lang = info["default_lang"]
                if k == "start_with_windows":
                    _set_windows_startup(bool(v))
        if changed:
            if "theme" in patch:
                self._server.publish(
                    "dashboard_host", {"cmd": "theme", "dark": self._use_dark_titlebar()}
                )
            if "ui_lang" in patch:
                self._server.publish(
                    "dashboard_host", {"cmd": "title", "title": tr(self._settings.ui_lang, "app_name")}
                )
            self.settings_changed.emit(copy.deepcopy(self._settings))
            self.push_state()
