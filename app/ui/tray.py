"""System tray icon (programmatic vector icon) and quick-switch context menu."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app.config import AVAILABLE_MODELS, Settings, model_exists
from app.i18n import UI_LANGUAGES, tr


def build_tray_icon(state: str = "ready") -> QIcon:
    """Draw a crisp 64x64 rounded badge icon with a waveform mark and status dot."""
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Dark rounded tile
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(20, 24, 32))
    painter.drawRoundedRect(QRectF(4, 4, 56, 56), 16, 16)

    # Subtle inner border
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 36), 2))
    painter.drawRoundedRect(QRectF(5, 5, 54, 54), 15, 15)

    # Accent color by state
    if state == "listening":
        accent = QColor(45, 212, 191)
    elif state == "loading":
        accent = QColor(251, 191, 36)
    elif state == "error":
        accent = QColor(248, 113, 113)
    else:
        accent = QColor(226, 232, 240)

    # 3 crisp waveform bars
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(accent)
    for x, h in ((18, 16), (29, 30), (40, 20)):
        painter.drawRoundedRect(QRectF(x, 32 - h / 2, 6, h), 3, 3)

    # Corner status dot
    dot_color = {
        "ready": QColor(45, 212, 191),
        "listening": QColor(34, 211, 238),
        "loading": QColor(251, 191, 36),
        "error": QColor(248, 113, 113),
    }.get(state, QColor(45, 212, 191))
    painter.setBrush(QColor(20, 24, 32))
    painter.drawEllipse(QRectF(43, 43, 17, 17))
    painter.setBrush(dot_color)
    painter.drawEllipse(QRectF(46, 46, 11, 11))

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
        tip = f"TinyASR Desktop — {status_label}"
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
