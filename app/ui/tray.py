"""System tray icon (programmatic vector icon) and quick-switch context menu."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app.config import AVAILABLE_MODELS, ROOT_DIR, Settings, model_exists
from app.i18n import UI_LANGUAGES, tr


def build_tray_icon(state: str = "ready") -> QIcon:
    """Use the real SpeakDrop logo with a tiny corner status indicator."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    logo_path = ROOT_DIR / "docs" / "assets" / "speakdrop-logo.png"
    if logo_path.exists():
        src = QPixmap(str(logo_path))
        painter.drawPixmap(QRectF(2, 2, 60, 60), src, QRectF(src.rect()))
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#283593"))
        painter.drawEllipse(QRectF(4, 4, 56, 56))

    # Subtle status dot for listening/loading/error
    if state != "ready":
        dot_color = {
            "listening": QColor("#10B981"),
            "refining": QColor("#6366F1"),
            "loading": QColor("#F59E0B"),
            "error": QColor("#EF4444"),
        }.get(state, QColor("#10B981"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(QRectF(42, 42, 20, 20))
        painter.setBrush(dot_color)
        painter.drawEllipse(QRectF(45, 45, 14, 14))

    painter.end()
    return QIcon(pm)


class TrayController(QSystemTrayIcon):
    toggle_dictation = Signal()
    model_selected = Signal(str)  # model_file
    ui_lang_selected = Signal(str)
    open_history = Signal()
    open_settings = Signal()
    quit_requested = Signal()

    def __init__(self, settings: Settings, parent=None) -> None:  # noqa: ANN001
        super().__init__(build_tray_icon("loading"), parent)
        self._settings = settings
        self._state = "loading"
        self._menu = QMenu()
        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)
        self.rebuild_menu()

    def set_state(self, state: str, tooltip_detail: str = "") -> None:
        self._state = state
        self.setIcon(build_tray_icon(state))
        lang = self._settings.ui_lang
        status_label = {
            "ready": tr(lang, "tray_ready"),
            "loading": tr(lang, "tray_loading"),
            "listening": tr(lang, "tray_listening"),
            "refining": tr(lang, "tray_refining"),
        }.get(state, tr(lang, "tray_ready"))
        tip = f"{tr(lang, 'app_name')} — {status_label}"
        if tooltip_detail:
            tip += f" ({tooltip_detail})"
        self.setToolTip(tip)
        self.rebuild_menu()

    def update_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.rebuild_menu()

    def rebuild_menu(self) -> None:
        lang = self._settings.ui_lang
        self._menu.clear()

        action_label = tr(lang, "tray_stop") if self._state == "listening" else tr(lang, "tray_start")
        act_toggle = QAction(action_label, self._menu)
        act_toggle.triggered.connect(self.toggle_dictation.emit)
        self._menu.addAction(act_toggle)
        self._menu.addSeparator()

        # Model switcher
        model_menu = self._menu.addMenu(tr(lang, "tray_model"))
        model_group = QActionGroup(model_menu)
        model_group.setExclusive(True)
        for m in AVAILABLE_MODELS:
            exists = model_exists(m["file"])
            label = tr(lang, m["label_key"])
            if not exists:
                label += " — N/A"
            act = QAction(label, model_menu, checkable=True, enabled=exists)
            act.setChecked(self._settings.model_file == m["file"])
            act.triggered.connect(lambda _checked, mf=m["file"]: self.model_selected.emit(mf))
            model_group.addAction(act)
            model_menu.addAction(act)

        # UI Language switcher
        lang_menu = self._menu.addMenu(tr(lang, "tray_language"))
        lang_group = QActionGroup(lang_menu)
        lang_group.setExclusive(True)
        for code, info in UI_LANGUAGES.items():
            act = QAction(info["name"], lang_menu, checkable=True)
            act.setChecked(self._settings.ui_lang == code)
            act.triggered.connect(lambda _checked, c=code: self.ui_lang_selected.emit(c))
            lang_group.addAction(act)
            lang_menu.addAction(act)

        self._menu.addSeparator()

        act_history = QAction(tr(lang, "tray_history"), self._menu)
        act_history.triggered.connect(self.open_history.emit)
        self._menu.addAction(act_history)

        act_settings = QAction(tr(lang, "tray_settings"), self._menu)
        act_settings.triggered.connect(self.open_settings.emit)
        self._menu.addAction(act_settings)

        self._menu.addSeparator()

        act_quit = QAction(tr(lang, "tray_quit"), self._menu)
        act_quit.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(act_quit)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_settings.emit()
