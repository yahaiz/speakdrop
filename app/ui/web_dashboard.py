"""Modern HTML/CSS/JS Dashboard hosted inside QWebEngineView with QWebChannel sync."""

from __future__ import annotations

import copy
import json
import sys
import winreg
from dataclasses import asdict

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView

from app.audio import list_input_devices
from app.config import (
    AVAILABLE_MODELS,
    Settings,
    clear_history,
    find_model,
    load_history,
    model_exists,
)
from app.i18n import tr
from app.injector import copy_text
from app.ui.theme import detect_windows_dark
from app.ui.tray import build_tray_icon

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APP_NAME = "TinyASRDesktop"


def _set_windows_startup(enabled: bool) -> None:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE
        )
        if enabled:
            winreg.SetValueEx(
                key,
                STARTUP_APP_NAME,
                0,
                winreg.REG_SZ,
                f'"{sys.executable}" "{sys.argv[0]}" --tray',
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
    start_requested = Signal()
    history_cleared = Signal()
    minimize_requested = Signal()
    maximize_requested = Signal()
    close_requested = Signal()
    drag_requested = Signal()

    @Slot()
    def minimizeWindow(self) -> None:  # noqa: N802
        self.minimize_requested.emit()

    @Slot()
    def toggleMaximize(self) -> None:  # noqa: N802
        self.maximize_requested.emit()

    @Slot()
    def closeWindow(self) -> None:  # noqa: N802
        self.close_requested.emit()

    @Slot()
    def startDrag(self) -> None:  # noqa: N802
        self.drag_requested.emit()

    @Slot()
    def requestState(self) -> None:  # noqa: N802
        self.state_requested.emit()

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
    start_dictation_requested = Signal()

    def __init__(self, dashboard_url: str, settings: Settings, engine_state: str = "ready", parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._settings = copy.deepcopy(settings)
        self._engine_state = engine_state
        self.setWindowTitle("TinyASR Desktop")
        self.setWindowIcon(build_tray_icon("ready"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        self.setMinimumSize(860, 580)
        self.resize(980, 660)

        self._channel = QWebChannel(self.page())
        self._bridge = _DashboardBridge(self)
        self._bridge.state_requested.connect(self.push_state)
        self._bridge.settings_patched.connect(self._on_patch)
        self._bridge.preview_requested.connect(self.preview_pill_requested.emit)
        self._bridge.start_requested.connect(self.start_dictation_requested.emit)
        self._bridge.history_cleared.connect(self.push_state)
        self._bridge.minimize_requested.connect(self.showMinimized)
        self._bridge.maximize_requested.connect(self._toggle_maximize)
        self._bridge.close_requested.connect(self.hide)
        self._bridge.drag_requested.connect(self._start_native_drag)
        self._channel.registerObject("dashboard", self._bridge)
        self.page().setWebChannel(self._channel)

        self.load(QUrl(dashboard_url))

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _start_native_drag(self) -> None:
        handle = self.windowHandle()
        if handle is not None:
            handle.startSystemMove()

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
            self.settings_changed.emit(copy.deepcopy(self._settings))
            self.push_state()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        event.ignore()
        self.hide()
