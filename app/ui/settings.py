"""Minimal, RTL/LTR-aware Settings dialog with interactive hotkey capture."""

from __future__ import annotations

import copy
import sys
import winreg

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.audio import list_input_devices
from app.config import AVAILABLE_MODELS, Settings, find_model, model_exists
from app.i18n import UI_LANGUAGES, is_rtl, tr
from app.ui.theme import PILL_STYLE_ORDER, dialog_qss, resolve_palette

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APP_NAME = "TinyASRDesktop"


def set_windows_startup(enabled: bool) -> None:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE
        )
        if enabled:
            exe = sys.executable
            script = sys.argv[0]
            winreg.SetValueEx(key, STARTUP_APP_NAME, 0, winreg.REG_SZ, f'"{exe}" "{script}"')
        else:
            try:
                winreg.DeleteValue(key, STARTUP_APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


class _HotkeyCaptureEdit(QLineEdit):
    """Captures a modifier + key combination cleanly."""

    def __init__(self, initial: str, parent=None) -> None:  # noqa: ANN001
        super().__init__(initial, parent)
        self.setReadOnly(True)
        self._capturing = False
        self._value = initial

    @property
    def hotkey_value(self) -> str:
        return self._value

    def begin_capture(self, placeholder: str) -> None:
        self._capturing = True
        self.setText(placeholder)
        self.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: ANN001
        if not self._capturing:
            super().keyPressEvent(event)
            return

        key = event.key()
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Meta,
        ):
            return

        parts: list[str] = []
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("win")

        if key == Qt.Key.Key_Space:
            key_name = "space"
        elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            key_name = chr(key).lower()
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            key_name = chr(key)
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            key_name = f"f{key - Qt.Key.Key_F1 + 1}"
        elif key == Qt.Key.Key_Escape:
            self._capturing = False
            self.setText(self._value)
            return
        else:
            key_name = event.text().lower().strip()

        if not key_name:
            return
        parts.append(key_name)
        self._value = "+".join(parts)
        self._capturing = False
        self.setText(self._value)


class SettingsDialog(QDialog):
    settings_saved = Signal(object)  # Settings

    def __init__(self, settings: Settings, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._settings = copy.deepcopy(settings)
        self._build_ui()

    def _build_ui(self) -> None:
        lang = self._settings.ui_lang
        rtl = is_rtl(lang)
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(tr(lang, "settings_title"))
        self.setMinimumSize(490, 620)
        self.setStyleSheet(dialog_qss(resolve_palette(self._settings.theme)))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Header
        lbl_title = QLabel(tr(lang, "app_name"))
        lbl_title.setObjectName("title")
        lbl_sub = QLabel(tr(lang, "settings_subtitle"))
        lbl_sub.setObjectName("subtitle")
        root.addWidget(lbl_title)
        root.addWidget(lbl_sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 4, 8, 4)
        bl.setSpacing(12)

        # Dictation card
        bl.addWidget(self._section_label(tr(lang, "sec_dictation")))
        c_dict, f_dict = self._card_form()

        hk_row = QHBoxLayout()
        self.hk_edit = _HotkeyCaptureEdit(self._settings.hotkey)
        self.btn_hk = QPushButton(tr(lang, "btn_record_hotkey"))
        self.btn_hk.clicked.connect(
            lambda: self.hk_edit.begin_capture(tr(lang, "btn_recording_hotkey"))
        )
        hk_row.addWidget(self.hk_edit, 1)
        hk_row.addWidget(self.btn_hk)
        f_dict.addRow(tr(lang, "lbl_hotkey"), hk_row)

        self.cmb_mode = QComboBox()
        self.cmb_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_mode.setMinimumContentsLength(18)
        self.cmb_mode.addItem(tr(lang, "mode_hold"), "hold")
        self.cmb_mode.addItem(tr(lang, "mode_toggle"), "toggle")
        self._select_data(self.cmb_mode, self._settings.recording_mode)
        f_dict.addRow(tr(lang, "lbl_mode"), self.cmb_mode)

        self.cmb_model = QComboBox()
        self.cmb_model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_model.setMinimumContentsLength(18)
        for m in AVAILABLE_MODELS:
            label = tr(lang, m["label_key"])
            if not model_exists(m["file"]):
                label += " (missing)"
            self.cmb_model.addItem(label, m["file"])
        self._select_data(self.cmb_model, self._settings.model_file)
        self.cmb_model.currentIndexChanged.connect(self._refresh_rec_langs)
        f_dict.addRow(tr(lang, "lbl_model"), self.cmb_model)

        self.cmb_rec_lang = QComboBox()
        self._refresh_rec_langs()
        self._select_data(self.cmb_rec_lang, self._settings.lang)
        f_dict.addRow(tr(lang, "lbl_rec_lang"), self.cmb_rec_lang)

        self.cmb_mic = QComboBox()
        self.cmb_mic.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_mic.setMinimumContentsLength(18)
        self.cmb_mic.addItem(tr(lang, "mic_default"), None)
        for idx, name in list_input_devices():
            self.cmb_mic.addItem(name, idx)
        self._select_data(self.cmb_mic, self._settings.mic_device)
        f_dict.addRow(tr(lang, "lbl_mic"), self.cmb_mic)
        bl.addWidget(c_dict)

        # Appearance card
        bl.addWidget(self._section_label(tr(lang, "sec_appearance")))
        c_app, f_app = self._card_form()

        self.cmb_ui_lang = QComboBox()
        for code, info in UI_LANGUAGES.items():
            self.cmb_ui_lang.addItem(info["name"], code)
        self._select_data(self.cmb_ui_lang, self._settings.ui_lang)
        f_app.addRow(tr(lang, "lbl_ui_lang"), self.cmb_ui_lang)

        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem(tr(lang, "theme_dark"), "dark")
        self.cmb_theme.addItem(tr(lang, "theme_light"), "light")
        self.cmb_theme.addItem(tr(lang, "theme_system"), "system")
        self._select_data(self.cmb_theme, self._settings.theme)
        f_app.addRow(tr(lang, "lbl_theme"), self.cmb_theme)

        self.cmb_pill_style = QComboBox()
        self.cmb_pill_style.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_pill_style.setMinimumContentsLength(18)
        for sid in PILL_STYLE_ORDER:
            self.cmb_pill_style.addItem(tr(lang, f"style_{sid}"), sid)
        self._select_data(self.cmb_pill_style, self._settings.pill_style)
        f_app.addRow(tr(lang, "lbl_pill_style"), self.cmb_pill_style)

        self.cmb_pos = QComboBox()
        for key, val in (
            ("pos_bottom", "bottom-center"),
            ("pos_bottom_left", "bottom-left"),
            ("pos_bottom_right", "bottom-right"),
            ("pos_top", "top-center"),
            ("pos_top_left", "top-left"),
            ("pos_top_right", "top-right"),
            ("pos_custom", "custom"),
        ):
            self.cmb_pos.addItem(tr(lang, key), val)
        self._select_data(self.cmb_pos, self._settings.pill_position)
        f_app.addRow(tr(lang, "lbl_position"), self.cmb_pos)
        bl.addWidget(c_app)

        # Behavior card
        bl.addWidget(self._section_label(tr(lang, "sec_behavior")))
        c_beh = QFrame()
        c_beh.setObjectName("card")
        l_beh = QVBoxLayout(c_beh)
        l_beh.setContentsMargins(14, 12, 14, 12)
        l_beh.setSpacing(10)

        self.chk_paste = QCheckBox(tr(lang, "chk_auto_paste"))
        self.chk_paste.setChecked(self._settings.auto_paste)
        self.chk_restore = QCheckBox(tr(lang, "chk_restore_clip"))
        self.chk_restore.setChecked(self._settings.restore_clipboard)
        self.chk_sounds = QCheckBox(tr(lang, "chk_sound_cues"))
        self.chk_sounds.setChecked(self._settings.sound_cues)
        self.chk_startup = QCheckBox(tr(lang, "chk_startup"))
        self.chk_startup.setChecked(self._settings.start_with_windows)
        for w in (self.chk_paste, self.chk_restore, self.chk_sounds, self.chk_startup):
            l_beh.addWidget(w)
        bl.addWidget(c_beh)

        # Text Polish card
        bl.addWidget(self._section_label(tr(lang, "sec_polish")))
        c_pol = QFrame()
        c_pol.setObjectName("card")
        l_pol = QVBoxLayout(c_pol)
        l_pol.setContentsMargins(14, 12, 14, 12)
        l_pol.setSpacing(8)
        self.chk_polish = QCheckBox(tr(lang, "chk_polish"))
        self.chk_polish.setChecked(self._settings.polish_enabled)
        hint = QLabel(tr(lang, "polish_hint"))
        hint.setObjectName("hint")
        self.txt_rules = QPlainTextEdit()
        self.txt_rules.setFixedHeight(92)
        lines = [f"{r.get('from', '')} => {r.get('to', '')}" for r in self._settings.polish_rules]
        self.txt_rules.setPlainText("\n".join(lines))
        l_pol.addWidget(self.chk_polish)
        l_pol.addWidget(hint)
        l_pol.addWidget(self.txt_rules)
        bl.addWidget(c_pol)

        bl.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        # Footer buttons
        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton(tr(lang, "btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton(tr(lang, "btn_save"))
        btn_save.setObjectName("primary")
        btn_save.clicked.connect(self._on_save)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        root.addLayout(btns)

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("sectionTitle")
        return lbl

    def _card_form(self) -> tuple[QFrame, QFormLayout]:
        card = QFrame()
        card.setObjectName("card")
        form = QFormLayout(card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        return card, form

    def _refresh_rec_langs(self) -> None:
        mf = self.cmb_model.currentData()
        info = find_model(mf)
        self.cmb_rec_lang.clear()
        for lg in info["langs"]:
            self.cmb_rec_lang.addItem(lg, lg)

    @staticmethod
    def _select_data(combo: QComboBox, value: object) -> None:
        for i in range(combo.count()):
            if combo.itemData(i) == value:
                combo.setCurrentIndex(i)
                return

    def _on_save(self) -> None:
        s = self._settings
        s.hotkey = self.hk_edit.hotkey_value
        s.recording_mode = str(self.cmb_mode.currentData())
        s.model_file = str(self.cmb_model.currentData())
        s.lang = str(self.cmb_rec_lang.currentData())
        s.mic_device = self.cmb_mic.currentData()
        s.ui_lang = str(self.cmb_ui_lang.currentData())
        s.theme = str(self.cmb_theme.currentData())
        s.pill_style = str(self.cmb_pill_style.currentData())
        s.pill_position = str(self.cmb_pos.currentData())
        s.auto_paste = self.chk_paste.isChecked()
        s.restore_clipboard = self.chk_restore.isChecked()
        s.sound_cues = self.chk_sounds.isChecked()
        s.start_with_windows = self.chk_startup.isChecked()
        s.polish_enabled = self.chk_polish.isChecked()

        rules: list[dict[str, str]] = []
        for raw_line in self.txt_rules.toPlainText().splitlines():
            if "=>" in raw_line:
                src, dst = raw_line.split("=>", 1)
                src = src.strip()
                dst = dst.strip()
                if src:
                    rules.append({"from": src, "to": dst})
        s.polish_rules = rules

        set_windows_startup(s.start_with_windows)
        self.settings_saved.emit(s)
        self.accept()
