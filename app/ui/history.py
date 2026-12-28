"""Searchable transcript history dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from app.config import Settings, clear_history, load_history
from app.i18n import is_rtl, tr
from app.injector import copy_text
from app.ui.theme import dialog_qss, resolve_palette


class HistoryDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._settings = settings
        self._items = load_history()
        self._build_ui()

    def _build_ui(self) -> None:
        lang = self._settings.ui_lang
        rtl = is_rtl(lang)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(tr(lang, "history_title"))
        self.setMinimumSize(460, 500)
        self.setStyleSheet(dialog_qss(resolve_palette(self._settings.theme)))

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        lbl_title = QLabel(tr(lang, "tray_history"))
        lbl_title.setObjectName("title")
        root.addWidget(lbl_title)

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr(lang, "history_search"))
        self.search.textChanged.connect(self._populate)
        root.addWidget(self.search)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._copy_selected)
        root.addWidget(self.list_widget, 1)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("hint")
        root.addWidget(self.lbl_status)

        btns = QHBoxLayout()
        btn_clear = QPushButton(tr(lang, "history_clear"))
        btn_clear.setObjectName("danger")
        btn_clear.clicked.connect(self._on_clear)
        btns.addWidget(btn_clear)
        btns.addStretch(1)
        btn_copy = QPushButton(tr(lang, "history_copy"))
        btn_copy.setObjectName("primary")
        btn_copy.clicked.connect(self._copy_selected)
        btns.addWidget(btn_copy)
        root.addLayout(btns)

        self._populate("")

    def _populate(self, query: str) -> None:
        self.list_widget.clear()
        q = query.strip().lower()
        filtered = [
            it for it in self._items if not q or q in str(it.get("text", "")).lower()
        ]
        if not filtered:
            self.lbl_status.setText(tr(self._settings.ui_lang, "history_empty"))
            return
        self.lbl_status.setText("")
        for it in filtered:
            ts = it.get("timestamp", "")
            model = str(it.get("model", "")).replace(".tzf", "")
            text = str(it.get("text", ""))
            entry = QListWidgetItem(f"{text}\n{ts}  ·  {model}")
            entry.setData(Qt.ItemDataRole.UserRole, text)
            self.list_widget.addItem(entry)

    def _copy_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is None:
            return
        text = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if text:
            copy_text(text)
            self.lbl_status.setText(tr(self._settings.ui_lang, "history_copied"))

    def _on_clear(self) -> None:
        clear_history()
        self._items = []
        self._populate("")
