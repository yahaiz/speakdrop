"""Modern HTML/CSS/JS Dashboard hosted inside QWebEngineView with QWebChannel sync."""

from __future__ import annotations

import copy
import ctypes
import json
import sys
import winreg
from dataclasses import asdict

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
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
    load_history,
    model_exists,
)
from app.i18n import tr
from app.injector import copy_text
from app.ui.theme import detect_windows_dark
from app.ui.tray import build_tray_icon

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
            winreg.SetValueEx(
                key,
                STARTUP_APP_NAME,
                0,
                winreg.REG_SZ,
                cmd,
            )
        else:
            try:
                winreg.DeleteValue(key, STARTUP_APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


class _DashboardBridge(QObject):
    state_requested = Signal()
    settings_patched = Signal(dict)
    preview_requested = Signal()
    preview_sound_requested = Signal(str)
    start_requested = Signal()
    history_cleared = Signal()
    download_model_requested = Signal(str)
    delete_history_requested = Signal(int)
    export_history_requested = Signal(str, int)  # fmt ("txt"|"srt"), index (-1 = all)
    transcribe_file_requested = Signal(str)
    pick_file_requested = Signal()
    check_update_requested = Signal()
    apply_update_requested = Signal()

    @Slot()
    def requestState(self) -> None:  # noqa: N802
        self.state_requested.emit()

    @Slot()
    def checkUpdate(self) -> None:  # noqa: N802
        self.check_update_requested.emit()

    @Slot()
    def applyUpdate(self) -> None:  # noqa: N802
        self.apply_update_requested.emit()

    @Slot(str)
    def downloadModel(self, model_file: str) -> None:  # noqa: N802
        if model_file:
            self.download_model_requested.emit(model_file)

    @Slot(int)
    def deleteHistoryItem(self, index: int) -> None:  # noqa: N802
        self.delete_history_requested.emit(index)

    @Slot(str, int)
    def exportHistory(self, fmt: str, index: int) -> None:  # noqa: N802
        self.export_history_requested.emit(fmt, index)

    @Slot()
    def pickMediaFile(self) -> None:  # noqa: N802
        self.pick_file_requested.emit()

    @Slot(str)
    def transcribeFilePath(self, path: str) -> None:  # noqa: N802
        if path:
            self.transcribe_file_requested.emit(path)

    @Slot(str)
    def updateSettings(self, raw_json: str) -> None:  # noqa: N802
        try:
            patch = json.loads(raw_json)
            if isinstance(patch, dict):
                self.settings_patched.emit(patch)
        except Exception:
            pass

    @Slot()
    def previewPill(self) -> None:  # noqa: N802
        self.preview_requested.emit()

    @Slot(str)
    def previewSound(self, kind: str) -> None:  # noqa: N802
        self.preview_sound_requested.emit(kind or "start")

    @Slot()
    def startDictation(self) -> None:  # noqa: N802
        self.start_requested.emit()

    @Slot(str)
    def copyText(self, text: str) -> None:  # noqa: N802
        if text:
            copy_text(text)

    @Slot()
    def clearHistory(self) -> None:  # noqa: N802
        clear_history()
        self.history_cleared.emit()


class WebDashboardWindow(QWebEngineView):
    """Sleek web-based control center window (HTML/CSS/JS over QWebEngineView)."""

    settings_changed = Signal(object)  # Settings
    preview_pill_requested = Signal()
    preview_sound_requested = Signal(str)
    start_dictation_requested = Signal()
    download_model_requested = Signal(str)
    transcribe_file_requested = Signal(str)
    check_update_requested = Signal()
    apply_update_requested = Signal()

    def __init__(self, dashboard_url: str, settings: Settings, engine_state: str = "ready", parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._settings = copy.deepcopy(settings)
        self._engine_state = engine_state
        self.setAcceptDrops(True)
        self.setWindowTitle(tr(settings.ui_lang, "app_name"))
        self.setWindowIcon(build_tray_icon("ready"))
        self.setMinimumSize(860, 580)
        self.resize(980, 660)

        self._channel = QWebChannel(self.page())
        self._bridge = _DashboardBridge(self)
        self._bridge.state_requested.connect(self.push_state)
        self._bridge.settings_patched.connect(self._on_patch)
        self._bridge.preview_requested.connect(self.preview_pill_requested.emit)
        self._bridge.preview_sound_requested.connect(self.preview_sound_requested.emit)
        self._bridge.start_requested.connect(self.start_dictation_requested.emit)
        self._bridge.history_cleared.connect(self.push_state)
        self._bridge.download_model_requested.connect(self.download_model_requested.emit)
        self._bridge.delete_history_requested.connect(self._on_delete_history)
        self._bridge.export_history_requested.connect(self._on_export_history)
        self._bridge.pick_file_requested.connect(self._on_pick_file)
        self._bridge.transcribe_file_requested.connect(self.transcribe_file_requested.emit)
        self._bridge.check_update_requested.connect(self.check_update_requested.emit)
        self._bridge.apply_update_requested.connect(self.apply_update_requested.emit)
        self._channel.registerObject("dashboard", self._bridge)
        self.page().setWebChannel(self._channel)

        self._sync_native_titlebar_theme()
        self.load(QUrl(dashboard_url))

    def dragEnterEvent(self, event) -> None:  # noqa: ANN001
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:  # noqa: ANN001
        urls = event.mimeData().urls()
        if urls:
            local = urls[0].toLocalFile()
            if local:
                self.transcribe_file_requested.emit(local)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def _on_pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select audio or video file",
            "",
            "Media files (*.mp3 *.wav *.m4a *.ogg *.flac *.aac *.opus *.mp4 *.webm *.mkv *.mov);;All files (*.*)",
        )
        if path:
            self.transcribe_file_requested.emit(path)

    def _on_delete_history(self, index: int) -> None:
        delete_history_item(index)
        self.push_state()

    def _on_export_history(self, fmt: str, index: int) -> None:
        items = load_history()
        if not items:
            return
        if fmt == "srt":
            entry = items[index] if 0 <= index < len(items) else items[0]
            content = format_srt(entry)
            default_name = "transcript.srt"
            filt = "SubRip Subtitle (*.srt)"
        else:
            subset = [items[index]] if 0 <= index < len(items) else items
            content = format_txt(subset)
            default_name = "transcript.txt"
            filt = "Text file (*.txt)"

        save_path, _ = QFileDialog.getSaveFileName(self, "Export transcript", default_name, filt)
        if save_path:
            Path(save_path).write_text(content, encoding="utf-8")
            self.push_toast("Exported")

    def push_download_progress(self, model_file: str, done: int, total: int, status: str = "downloading", err: str = "") -> None:
        payload = json.dumps({"model": model_file, "done": done, "total": total, "status": status, "error": err}, ensure_ascii=False)
        self.page().runJavaScript(f"window.__onDownloadProgress && window.__onDownloadProgress({json.dumps(payload)});")

    def push_file_progress(self, pct: float, status: str = "running", name: str = "", err: str = "") -> None:
        payload = json.dumps({"pct": pct, "status": status, "name": name, "error": err}, ensure_ascii=False)
        self.page().runJavaScript(f"window.__onFileProgress && window.__onFileProgress({json.dumps(payload)});")

    def push_toast(self, message: str) -> None:
        self.page().runJavaScript(f"window.__toast && window.__toast({json.dumps(message)});")

    def push_update_status(self, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False)
        self.page().runJavaScript(f"window.__onUpdateStatus && window.__onUpdateStatus({json.dumps(raw)});")

    def _sync_native_titlebar_theme(self) -> None:
        """Match Windows 11 native titlebar light/dark mode to the dashboard theme."""
        try:
            theme = self._settings.theme
            use_dark = theme == "dark" or (theme == "system" and detect_windows_dark())
            hwnd = int(self.winId())
            val = ctypes.c_int(1 if use_dark else 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)
            )
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self._sync_native_titlebar_theme()

    def _build_payload(self) -> dict:
        lang = self._settings.ui_lang
        models = [
            {
                "file": m["file"],
                "label": tr(lang, m["label_key"]),
                "size_mb": m["size_mb"],
                "exists": model_exists(m["file"]),
            }
            for m in AVAILABLE_MODELS
        ]
        mics = [{"id": None, "name": tr(lang, "mic_default")}] + [
            {"id": idx, "name": name} for idx, name in list_input_devices()[:8]
        ]
        return {
            "settings": asdict(self._settings),
            "models": models,
            "mics": mics,
            "history": load_history(),
            "engine_state": self._engine_state,
            "system_dark": detect_windows_dark(),
            "app_version": __version__,
        }

    def push_state(self) -> None:
        raw = json.dumps(self._build_payload(), ensure_ascii=False)
        self.page().runJavaScript(f"window.__applyState && window.__applyState({json.dumps(raw)});")

    def update_engine_state(self, state: str) -> None:
        self._engine_state = state
        self.push_state()

    def refresh_history(self) -> None:
        self.push_state()

    def switch_tab(self, name: str) -> None:
        self.page().runJavaScript(f"window.__switchTab && window.__switchTab({json.dumps(name)});")

    def _on_patch(self, patch: dict) -> None:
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
                self._sync_native_titlebar_theme()
            if "ui_lang" in patch:
                self.setWindowTitle(tr(self._settings.ui_lang, "app_name"))
            self.settings_changed.emit(copy.deepcopy(self._settings))
            self.push_state()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        event.ignore()
        self.hide()
