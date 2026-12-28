"""Modern sidebar Dashboard window replacing the old form-based Settings dialog."""

from __future__ import annotations

import copy
import sys
import winreg

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.audio import list_input_devices
from app.config import (
    AVAILABLE_MODELS,
    Settings,
    clear_history,
    find_model,
    load_history,
    model_exists,
)
from app.hotkeys import format_hotkey_display
from app.i18n import UI_LANGUAGES, is_rtl, tr
from app.injector import copy_text
from app.ui.theme import PILL_STYLE_ORDER, dialog_qss, resolve_palette, ui_font
from app.ui.tray import build_tray_icon
from app.ui.widgets import (
    CapsuleStyleCard,
    MonitorPositionPicker,
    SegmentedControl,
    SettingRow,
)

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
                f'"{sys.executable}" "{sys.argv[0]}"',
            )
        else:
            try:
                winreg.DeleteValue(key, STARTUP_APP_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


def _copy_label(lang: str, key: str, fallback: str) -> str:
    extra = {
        "fa": {
            "nav_overview": "نمای کلی",
            "nav_appearance": "ظاهر و کپسول",
            "nav_dictation": "دیکته و صدا",
            "nav_history": "تاریخچه",
            "nav_polish": "اصلاح متن",
            "btn_preview_pill": "پیش‌نمایش کپسول",
            "btn_start_now": "تست ضبط",
            "status_engine": "وضعیت موتور",
            "status_ready": "آماده · کاملاً لوکال",
            "status_loading": "در حال آماده‌سازی...",
            "active_hotkey": "شورتکات فعال",
            "active_model": "مدل فعال",
            "recent_items": "آخرین تبدیل‌ها",
            "monitor_hint": "روی هر نقطه‌ی مانیتور کلیک کنید تا جای کپسول تنظیم شود",
            "auto_paste_sub": "تایپ مستقیم یونیکد در پنجره‌ی فعال (بدون دست زدن به کلیپ‌بورد)",
            "sound_cues_sub": "افکت صوتی کوتاه و نرم هنگام شروع و پایان ضبط",
            "startup_sub": "اجرای بی‌صدا در System Tray هنگام بالا آمدن ویندوز",
            "polish_sub": "جایگزینی خودکار اصطلاحات یا حروف ریاضی/انگلیسی پس از تشخیص",
            "mic_title": "میکروفون ورودی",
            "hotkey_capture": "تغییر کلید",
            "hotkey_press": "کلیدها را بزنید...",
            "model_installed": "نصب‌شده",
            "model_missing": "موجود نیست",
            "sidebar_hint": "با بستن پنجره، برنامه در Tray فعال می‌ماند.",
        },
        "en": {
            "nav_overview": "Overview",
            "nav_appearance": "Appearance",
            "nav_dictation": "Dictation",
            "nav_history": "History",
            "nav_polish": "Text Polish",
            "btn_preview_pill": "Preview Capsule",
            "btn_start_now": "Try Recording",
            "status_engine": "Engine status",
            "status_ready": "Ready · On-device",
            "status_loading": "Preparing engine...",
            "active_hotkey": "Active shortcut",
            "active_model": "Active model",
            "recent_items": "Recent transcripts",
            "monitor_hint": "Click any zone on the screen to position the floating capsule",
            "auto_paste_sub": "Type Unicode directly into the active window without touching your clipboard",
            "sound_cues_sub": "Play gentle start, finish, and cancel chimes",
            "startup_sub": "Start quietly in the system tray when Windows boots",
            "polish_sub": "Apply custom replacement rules right after transcription",
            "mic_title": "Input microphone",
            "hotkey_capture": "Change",
            "hotkey_press": "Press keys...",
            "model_installed": "Installed",
            "model_missing": "Missing",
            "sidebar_hint": "Closing keeps dictation active in the system tray.",
        },
    }
    table = extra.get(lang) or extra["en"]
    return table.get(key, fallback)


class _HotkeyCaptureButton(QPushButton):
    captured = Signal(str)

    def __init__(self, initial: str, label_idle: str, label_press: str, parent=None) -> None:  # noqa: ANN001
        super().__init__(label_idle, parent)
        self._value = initial
        self._idle = label_idle
        self._press = label_press
        self._capturing = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._begin)

    def _begin(self) -> None:
        self._capturing = True
        self.setText(self._press)
        self.setFocus()

    def keyPressEvent(self, event) -> None:  # noqa: ANN001
        if not self._capturing:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift, Qt.Key.Key_Meta):
            return
        if key == Qt.Key.Key_Escape:
            self._capturing = False
            self.setText(self._idle)
            return
        mods = event.modifiers()
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("shift")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("win")
        if key == Qt.Key.Key_Space:
            kn = "space"
        elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            kn = chr(key).lower()
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            kn = chr(key)
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            kn = f"f{key - Qt.Key.Key_F1 + 1}"
        else:
            kn = event.text().lower().strip()
        if not kn:
            return
        parts.append(kn)
        self._value = "+".join(parts)
        self._capturing = False
        self.setText(self._idle)
        self.captured.emit(self._value)


class DashboardWindow(QWidget):
    """Full modern control center with instant live-applied settings."""

    settings_changed = Signal(object)  # Settings
    preview_pill_requested = Signal()
    start_dictation_requested = Signal()

    def __init__(self, settings: Settings, engine_state: str = "ready", parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._settings = copy.deepcopy(settings)
        self._engine_state = engine_state
        self._active_page = 0
        self._nav_buttons: list[QPushButton] = []
        self._style_cards: dict[str, CapsuleStyleCard] = {}
        self._model_cards: dict[str, QPushButton] = {}
        self._mic_cards: dict[str, QPushButton] = {}
        self.setWindowIcon(build_tray_icon("ready"))
        self.setMinimumSize(860, 600)
        self.resize(920, 640)
        self._rebuild()

    def update_engine_state(self, state: str) -> None:
        self._engine_state = state
        if hasattr(self, "_lbl_engine_status"):
            lang = self._settings.ui_lang
            text = _copy_label(
                lang,
                "status_ready" if state == "ready" else "status_loading",
                "Ready",
            )
            self._lbl_engine_status.setText(text)

    def refresh_history(self) -> None:
        if hasattr(self, "_history_list"):
            self._populate_history(self._history_search.text() if hasattr(self, "_history_search") else "")

    def closeEvent(self, event) -> None:  # noqa: ANN001
        # Keep running silently in the system tray.
        event.ignore()
        self.hide()

    def _emit_settings(self) -> None:
        self.settings_changed.emit(copy.deepcopy(self._settings))

    def _rebuild(self) -> None:
        lang = self._settings.ui_lang
        rtl = is_rtl(lang)
        palette = resolve_palette(self._settings.theme)
        self._palette = palette

        self.setWindowTitle("TinyASR Desktop")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
        )
        self.setStyleSheet(dialog_qss(palette))

        if self.layout() is not None:
            old = self.layout()
            while old.count():
                item = old.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
            QWidget().setLayout(old)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setFixedWidth(220)
        sidebar.setStyleSheet(
            f"QFrame {{ background-color: {palette.surface}; border-inline-end: 1px solid {palette.border}; }}"
        )
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(16, 20, 16, 16)
        sb.setSpacing(6)

        brand = QLabel("TinyASR Desktop")
        brand.setFont(ui_font(12, QFont.Weight.Bold))
        brand.setStyleSheet(f"color: {palette.text}; background: transparent; border: none;")
        sb.addWidget(brand)

        sub = QLabel(tr(lang, "settings_subtitle"))
        sub.setFont(ui_font(8, QFont.Weight.Normal))
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: {palette.text_muted}; background: transparent; border: none; margin-bottom: 12px;")
        sb.addWidget(sub)

        self._nav_buttons = []
        nav_items = [
            _copy_label(lang, "nav_overview", "Overview"),
            _copy_label(lang, "nav_appearance", "Appearance"),
            _copy_label(lang, "nav_dictation", "Dictation"),
            _copy_label(lang, "nav_history", "History"),
            _copy_label(lang, "nav_polish", "Text Polish"),
        ]
        for idx, text in enumerate(nav_items):
            btn = QPushButton(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, i=idx: self._switch_page(i))
            self._nav_buttons.append(btn)
            sb.addWidget(btn)

        sb.addStretch(1)

        btn_preview = QPushButton(_copy_label(lang, "btn_preview_pill", "Preview Capsule"))
        btn_preview.setObjectName("primary")
        btn_preview.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_preview.clicked.connect(self.preview_pill_requested.emit)
        sb.addWidget(btn_preview)

        hint = QLabel(_copy_label(lang, "sidebar_hint", "Runs in tray when closed."))
        hint.setFont(ui_font(8, QFont.Weight.Normal))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {palette.text_muted}; background: transparent; border: none; margin-top: 6px;")
        sb.addWidget(hint)

        root.addWidget(sidebar)

        # Main stack
        self._stack = QStackedWidget()
        self._stack.addWidget(self._wrap_scroll(self._build_overview_page()))
        self._stack.addWidget(self._wrap_scroll(self._build_appearance_page()))
        self._stack.addWidget(self._wrap_scroll(self._build_dictation_page()))
        self._stack.addWidget(self._build_history_page())
        self._stack.addWidget(self._wrap_scroll(self._build_polish_page()))
        root.addWidget(self._stack, 1)

        self._switch_page(self._active_page)

    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setWidget(widget)
        return sc

    def _switch_page(self, idx: int) -> None:
        self._active_page = idx
        self._stack.setCurrentIndex(idx)
        p = self._palette
        align = "right" if is_rtl(self._settings.ui_lang) else "left"
        for i, btn in enumerate(self._nav_buttons):
            if i == idx:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.accent_soft}; color: {p.accent}; border: none; border-radius: 9px; padding: 9px 12px; font-weight: 600; text-align: {align}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: transparent; color: {p.text_muted}; border: none; border-radius: 9px; padding: 9px 12px; font-weight: 500; text-align: {align}; }}"
                    f"QPushButton:hover {{ background-color: {p.surface_alt}; color: {p.text}; }}"
                )
        if idx == 3:
            self.refresh_history()

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        return card, lay

    def _page_header(self, title: str, subtitle: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 6)
        lay.setSpacing(3)
        lt = QLabel(title)
        lt.setFont(ui_font(15, QFont.Weight.Bold))
        lt.setStyleSheet(f"color: {self._palette.text}; background: transparent;")
        ls = QLabel(subtitle)
        ls.setFont(ui_font(9, QFont.Weight.Normal))
        ls.setStyleSheet(f"color: {self._palette.text_muted}; background: transparent;")
        lay.addWidget(lt)
        lay.addWidget(ls)
        return w

    def _build_overview_page(self) -> QWidget:
        lang = self._settings.ui_lang
        p = self._palette
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(16)

        lay.addWidget(
            self._page_header(
                _copy_label(lang, "nav_overview", "Overview"),
                tr(lang, "settings_subtitle"),
            )
        )

        # Status tiles row
        tiles = QHBoxLayout()
        tiles.setSpacing(12)

        c1, l1 = self._card()
        lbl1 = QLabel(_copy_label(lang, "status_engine", "Engine status"))
        lbl1.setObjectName("hint")
        self._lbl_engine_status = QLabel(
            _copy_label(lang, "status_ready" if self._engine_state == "ready" else "status_loading", "Ready")
        )
        self._lbl_engine_status.setFont(ui_font(11, QFont.Weight.DemiBold))
        self._lbl_engine_status.setStyleSheet(f"color: {p.accent};")
        l1.addWidget(lbl1)
        l1.addWidget(self._lbl_engine_status)
        tiles.addWidget(c1, 1)

        c2, l2 = self._card()
        lbl2 = QLabel(_copy_label(lang, "active_hotkey", "Active shortcut"))
        lbl2.setObjectName("hint")
        hk_val = QLabel(format_hotkey_display(self._settings.hotkey))
        hk_val.setFont(ui_font(11, QFont.Weight.DemiBold))
        l2.addWidget(lbl2)
        l2.addWidget(hk_val)
        tiles.addWidget(c2, 1)

        c3, l3 = self._card()
        lbl3 = QLabel(_copy_label(lang, "active_model", "Active model"))
        lbl3.setObjectName("hint")
        m_info = find_model(self._settings.model_file)
        m_val = QLabel(tr(lang, m_info["label_key"]))
        m_val.setFont(ui_font(10, QFont.Weight.DemiBold))
        l3.addWidget(lbl3)
        l3.addWidget(m_val)
        tiles.addWidget(c3, 1)
        lay.addLayout(tiles)

        # Quick actions card
        c_act, l_act = self._card()
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        b_try = QPushButton(_copy_label(lang, "btn_start_now", "Try Recording"))
        b_try.setObjectName("primary")
        b_try.setCursor(Qt.CursorShape.PointingHandCursor)
        b_try.clicked.connect(self.start_dictation_requested.emit)
        b_prev = QPushButton(_copy_label(lang, "btn_preview_pill", "Preview Capsule"))
        b_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        b_prev.clicked.connect(self.preview_pill_requested.emit)
        btn_row.addWidget(b_try)
        btn_row.addWidget(b_prev)
        btn_row.addStretch(1)
        l_act.addLayout(btn_row)
        lay.addWidget(c_act)

        # Recent transcripts preview
        recent_title = QLabel(_copy_label(lang, "recent_items", "Recent transcripts"))
        recent_title.setObjectName("sectionTitle")
        lay.addWidget(recent_title)
        c_rec, l_rec = self._card()
        items = load_history()[:5]
        if not items:
            empty = QLabel(tr(lang, "history_empty"))
            empty.setObjectName("hint")
            l_rec.addWidget(empty)
        else:
            for it in items:
                txt = str(it.get("text", ""))
                row = QLabel(txt if len(txt) <= 110 else txt[:107] + "...")
                row.setWordWrap(True)
                row.setStyleSheet(f"padding: 6px 0; border-bottom: 1px solid {p.border};")
                l_rec.addWidget(row)
        lay.addWidget(c_rec)
        lay.addStretch(1)
        return page

    def _build_appearance_page(self) -> QWidget:
        lang = self._settings.ui_lang
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        lay.addWidget(
            self._page_header(
                _copy_label(lang, "nav_appearance", "Appearance"),
                tr(lang, "lbl_pill_style"),
            )
        )

        # Visual Capsule Style Gallery (3x2)
        c_style, l_style = self._card()
        grid = QGridLayout()
        grid.setSpacing(10)
        self._style_cards = {}
        for i, sid in enumerate(PILL_STYLE_ORDER):
            card = CapsuleStyleCard(
                style_id=sid,
                label=tr(lang, f"style_{sid}"),
                selected=(self._settings.pill_style == sid),
                palette=self._palette,
            )
            card.clicked.connect(self._on_style_picked)
            self._style_cards[sid] = card
            grid.addWidget(card, i // 3, i % 3)
        l_style.addLayout(grid)
        lay.addWidget(c_style)

        # Interactive Mini-Monitor Position Picker
        pos_title = QLabel(tr(lang, "lbl_position"))
        pos_title.setObjectName("sectionTitle")
        lay.addWidget(pos_title)
        c_pos, l_pos = self._card()
        hint = QLabel(_copy_label(lang, "monitor_hint", "Click any zone"))
        hint.setObjectName("hint")
        self._monitor = MonitorPositionPicker(
            position=self._settings.pill_position,
            palette=self._palette,
            pill_style_id=self._settings.pill_style,
        )
        self._monitor.position_selected.connect(self._on_position_picked)
        l_pos.addWidget(hint)
        l_pos.addWidget(self._monitor)
        lay.addWidget(c_pos)

        # Theme & Language Segmented Controls
        c_tl, l_tl = self._card()
        l_tl.addWidget(QLabel(tr(lang, "lbl_theme")))
        seg_theme = SegmentedControl(
            [
                ("dark", tr(lang, "theme_dark")),
                ("light", tr(lang, "theme_light")),
                ("system", tr(lang, "theme_system")),
            ],
            self._settings.theme,
            self._palette,
        )
        seg_theme.changed.connect(self._on_theme_picked)
        l_tl.addWidget(seg_theme)

        l_tl.addWidget(QLabel(tr(lang, "lbl_ui_lang")))
        seg_lang = SegmentedControl(
            [(code, info["name"]) for code, info in UI_LANGUAGES.items()],
            self._settings.ui_lang,
            self._palette,
        )
        seg_lang.changed.connect(self._on_ui_lang_picked)
        l_tl.addWidget(seg_lang)
        lay.addWidget(c_tl)
        lay.addStretch(1)
        return page

    def _build_dictation_page(self) -> QWidget:
        lang = self._settings.ui_lang
        p = self._palette
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        lay.addWidget(
            self._page_header(
                _copy_label(lang, "nav_dictation", "Dictation"),
                tr(lang, "sec_dictation"),
            )
        )

        # Hotkey + Recording mode card
        c_hk, l_hk = self._card()
        hk_row = QHBoxLayout()
        hk_lbl = QLabel(tr(lang, "lbl_hotkey"))
        hk_row.addWidget(hk_lbl)
        hk_row.addStretch(1)
        self._hk_display = QLabel(format_hotkey_display(self._settings.hotkey))
        self._hk_display.setFont(ui_font(10, QFont.Weight.DemiBold))
        self._hk_display.setStyleSheet(
            f"background-color: {p.surface_alt}; border: 1px solid {p.border}; border-radius: 7px; padding: 5px 12px; color: {p.accent};"
        )
        hk_row.addWidget(self._hk_display)
        btn_cap = _HotkeyCaptureButton(
            self._settings.hotkey,
            _copy_label(lang, "hotkey_capture", "Change"),
            _copy_label(lang, "hotkey_press", "Press keys..."),
        )
        btn_cap.captured.connect(self._on_hotkey_captured)
        hk_row.addWidget(btn_cap)
        l_hk.addLayout(hk_row)

        l_hk.addWidget(QLabel(tr(lang, "lbl_mode")))
        seg_mode = SegmentedControl(
            [
                ("hold", tr(lang, "mode_hold")),
                ("toggle", tr(lang, "mode_toggle")),
            ],
            self._settings.recording_mode,
            p,
        )
        seg_mode.changed.connect(self._on_mode_picked)
        l_hk.addWidget(seg_mode)
        lay.addWidget(c_hk)

        # Visual Model Cards
        m_title = QLabel(tr(lang, "lbl_model"))
        m_title.setObjectName("sectionTitle")
        lay.addWidget(m_title)
        c_mod, l_mod = self._card()
        self._model_cards = {}
        for m in AVAILABLE_MODELS:
            exists = model_exists(m["file"])
            badge = _copy_label(lang, "model_installed" if exists else "model_missing", "")
            btn = QPushButton(f"{tr(lang, m['label_key'])}   ·   {m['size_mb']} MB   ·   {badge}")
            btn.setEnabled(exists)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, mf=m["file"]: self._on_model_picked(mf))
            self._model_cards[m["file"]] = btn
            l_mod.addWidget(btn)
        self._refresh_model_cards()
        lay.addWidget(c_mod)

        # Microphone cards
        mic_title = QLabel(_copy_label(lang, "mic_title", "Microphone"))
        mic_title.setObjectName("sectionTitle")
        lay.addWidget(mic_title)
        c_mic, l_mic = self._card()
        self._mic_cards = {}
        devs: list[tuple[int | None, str]] = [(None, tr(lang, "mic_default"))] + list_input_devices()
        for dev_id, name in devs[:8]:
            key = "default" if dev_id is None else str(dev_id)
            btn = QPushButton(name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, d=dev_id: self._on_mic_picked(d))
            self._mic_cards[key] = btn
            l_mic.addWidget(btn)
        self._refresh_mic_cards()
        lay.addWidget(c_mic)

        # Behavior toggles
        c_beh, l_beh = self._card()
        r_paste = SettingRow(
            tr(lang, "chk_auto_paste"),
            _copy_label(lang, "auto_paste_sub", ""),
            self._settings.auto_paste,
            p,
        )
        r_paste.toggle.toggled.connect(lambda v: self._set_flag("auto_paste", v))
        r_snd = SettingRow(
            tr(lang, "chk_sound_cues"),
            _copy_label(lang, "sound_cues_sub", ""),
            self._settings.sound_cues,
            p,
        )
        r_snd.toggle.toggled.connect(lambda v: self._set_flag("sound_cues", v))
        r_boot = SettingRow(
            tr(lang, "chk_startup"),
            _copy_label(lang, "startup_sub", ""),
            self._settings.start_with_windows,
            p,
        )
        r_boot.toggle.toggled.connect(self._on_startup_toggled)
        l_beh.addWidget(r_paste)
        l_beh.addWidget(r_snd)
        l_beh.addWidget(r_boot)
        lay.addWidget(c_beh)

        lay.addStretch(1)
        return page

    def _build_history_page(self) -> QWidget:
        lang = self._settings.ui_lang
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(12)

        lay.addWidget(self._page_header(tr(lang, "tray_history"), tr(lang, "history_search")))

        self._history_search = QLineEdit()
        self._history_search.setPlaceholderText(tr(lang, "history_search"))
        self._history_search.textChanged.connect(self._populate_history)
        lay.addWidget(self._history_search)

        self._history_list = QListWidget()
        self._history_list.itemDoubleClicked.connect(self._copy_selected_history)
        lay.addWidget(self._history_list, 1)

        self._history_status = QLabel("")
        self._history_status.setObjectName("hint")
        lay.addWidget(self._history_status)

        btns = QHBoxLayout()
        btn_clr = QPushButton(tr(lang, "history_clear"))
        btn_clr.setObjectName("danger")
        btn_clr.clicked.connect(self._clear_history)
        btns.addWidget(btn_clr)
        btns.addStretch(1)
        btn_cp = QPushButton(tr(lang, "history_copy"))
        btn_cp.setObjectName("primary")
        btn_cp.clicked.connect(self._copy_selected_history)
        btns.addWidget(btn_cp)
        lay.addLayout(btns)
        self._populate_history("")
        return page

    def _build_polish_page(self) -> QWidget:
        lang = self._settings.ui_lang
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)

        lay.addWidget(
            self._page_header(
                tr(lang, "sec_polish"),
                _copy_label(lang, "polish_sub", ""),
            )
        )
        c, l = self._card()
        row = SettingRow(
            tr(lang, "chk_polish"),
            tr(lang, "polish_hint"),
            self._settings.polish_enabled,
            self._palette,
        )
        row.toggle.toggled.connect(lambda v: self._set_flag("polish_enabled", v))
        l.addWidget(row)

        self._rules_edit = QPlainTextEdit()
        self._rules_edit.setFixedHeight(220)
        lines = [f"{r.get('from', '')} => {r.get('to', '')}" for r in self._settings.polish_rules]
        self._rules_edit.setPlainText("\n".join(lines))
        l.addWidget(self._rules_edit)

        btn_apply = QPushButton(tr(lang, "btn_save"))
        btn_apply.setObjectName("primary")
        btn_apply.setFixedWidth(120)
        btn_apply.clicked.connect(self._save_rules)
        l.addWidget(btn_apply)
        lay.addWidget(c)
        lay.addStretch(1)
        return page

    # ---------- Handlers ----------
    def _on_style_picked(self, sid: str) -> None:
        self._settings.pill_style = sid
        for k, card in self._style_cards.items():
            card.set_selected(k == sid)
        if hasattr(self, "_monitor"):
            self._monitor.set_pill_style(sid)
        self._emit_settings()

    def _on_position_picked(self, pos: str) -> None:
        self._settings.pill_position = pos
        self._emit_settings()

    def _on_theme_picked(self, theme: str) -> None:
        self._settings.theme = theme
        self._emit_settings()
        self._rebuild()

    def _on_ui_lang_picked(self, code: str) -> None:
        self._settings.ui_lang = code
        self._emit_settings()
        self._rebuild()

    def _on_hotkey_captured(self, hk: str) -> None:
        self._settings.hotkey = hk
        self._hk_display.setText(format_hotkey_display(hk))
        self._emit_settings()

    def _on_mode_picked(self, mode: str) -> None:
        self._settings.recording_mode = mode
        self._emit_settings()

    def _on_model_picked(self, model_file: str) -> None:
        info = find_model(model_file)
        self._settings.model_file = model_file
        if self._settings.lang not in info["langs"]:
            self._settings.lang = info["default_lang"]
        self._refresh_model_cards()
        self._emit_settings()

    def _on_mic_picked(self, device: int | None) -> None:
        self._settings.mic_device = device
        self._refresh_mic_cards()
        self._emit_settings()

    def _refresh_model_cards(self) -> None:
        p = self._palette
        align = "right" if is_rtl(self._settings.ui_lang) else "left"
        for mf, btn in self._model_cards.items():
            active = self._settings.model_file == mf
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {p.accent_soft if active else p.surface_alt}; "
                f"color: {p.accent if active else p.text}; "
                f"border: 1px solid {p.accent if active else p.border}; "
                f"border-radius: 10px; padding: 11px 14px; font-weight: {'600' if active else '500'}; text-align: {align}; }}"
            )

    def _refresh_mic_cards(self) -> None:
        p = self._palette
        align = "right" if is_rtl(self._settings.ui_lang) else "left"
        active_key = "default" if self._settings.mic_device is None else str(self._settings.mic_device)
        for key, btn in self._mic_cards.items():
            active = key == active_key
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {p.accent_soft if active else p.surface_alt}; "
                f"color: {p.accent if active else p.text}; "
                f"border: 1px solid {p.accent if active else p.border}; "
                f"border-radius: 9px; padding: 9px 14px; font-weight: {'600' if active else '500'}; text-align: {align}; }}"
            )

    def _set_flag(self, attr: str, value: bool) -> None:
        setattr(self._settings, attr, value)
        self._emit_settings()

    def _on_startup_toggled(self, value: bool) -> None:
        self._settings.start_with_windows = value
        _set_windows_startup(value)
        self._emit_settings()

    def _save_rules(self) -> None:
        rules: list[dict[str, str]] = []
        for raw_line in self._rules_edit.toPlainText().splitlines():
            if "=>" in raw_line:
                src, dst = raw_line.split("=>", 1)
                if src.strip():
                    rules.append({"from": src.strip(), "to": dst.strip()})
        self._settings.polish_rules = rules
        self._emit_settings()

    def _populate_history(self, query: str) -> None:
        self._history_list.clear()
        q = query.strip().lower()
        items = [it for it in load_history() if not q or q in str(it.get("text", "")).lower()]
        if not items:
            self._history_status.setText(tr(self._settings.ui_lang, "history_empty"))
            return
        self._history_status.setText("")
        for it in items:
            ts = it.get("timestamp", "")
            model = str(it.get("model", "")).replace(".tzf", "")
            text = str(it.get("text", ""))
            entry = QListWidgetItem(f"{text}\n{ts}  ·  {model}")
            entry.setData(Qt.ItemDataRole.UserRole, text)
            self._history_list.addItem(entry)

    def _copy_selected_history(self) -> None:
        item = self._history_list.currentItem()
        if item is None:
            return
        text = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if text:
            copy_text(text)
            self._history_status.setText(tr(self._settings.ui_lang, "history_copied"))

    def _clear_history(self) -> None:
        clear_history()
        self._populate_history("")
