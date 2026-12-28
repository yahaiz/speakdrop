"""Design tokens, 6 capsule styles, Windows theme detection, and QSS stylesheets."""

from __future__ import annotations

import winreg
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont


@dataclass(frozen=True)
class PillStyle:
    id: str
    is_dark: bool
    use_orb: bool
    bg: QColor
    bg_bottom: QColor | None  # optional vertical gradient end
    border: QColor
    top_highlight: QColor | None
    text: QColor
    muted: QColor
    accent: QColor
    accent_glow: QColor
    check_fg: QColor
    danger: QColor
    warning: QColor
    shadow: QColor
    orb_inner: QColor
    orb_outer: QColor
    orb_glow: QColor
    full_radius: bool = False


PILL_STYLES: dict[str, PillStyle] = {
    "obsidian": PillStyle(
        id="obsidian",
        is_dark=True,
        use_orb=False,
        bg=QColor(18, 22, 30, 228),
        bg_bottom=None,
        border=QColor(255, 255, 255, 32),
        top_highlight=QColor(255, 255, 255, 22),
        text=QColor(241, 245, 249),
        muted=QColor(156, 168, 188),
        accent=QColor(45, 212, 191),
        accent_glow=QColor(45, 212, 191, 56),
        check_fg=QColor(6, 33, 30),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 120),
        orb_inner=QColor(45, 212, 191),
        orb_outer=QColor(13, 148, 136),
        orb_glow=QColor(45, 212, 191, 90),
    ),
    "island": PillStyle(
        id="island",
        is_dark=True,
        use_orb=True,
        bg=QColor(5, 5, 7, 250),
        bg_bottom=None,
        border=QColor(255, 255, 255, 22),
        top_highlight=None,
        text=QColor(255, 255, 255),
        muted=QColor(161, 161, 170),
        accent=QColor(129, 140, 248),
        accent_glow=QColor(99, 102, 241, 80),
        check_fg=QColor(5, 46, 22),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 155),
        orb_inner=QColor(103, 232, 249),
        orb_outer=QColor(99, 102, 241),
        orb_glow=QColor(99, 102, 241, 110),
        full_radius=True,
    ),
    "porcelain": PillStyle(
        id="porcelain",
        is_dark=False,
        use_orb=False,
        bg=QColor(255, 255, 255, 240),
        bg_bottom=None,
        border=QColor(15, 23, 42, 26),
        top_highlight=QColor(255, 255, 255, 220),
        text=QColor(15, 23, 42),
        muted=QColor(100, 116, 139),
        accent=QColor(13, 148, 136),
        accent_glow=QColor(13, 148, 136, 44),
        check_fg=QColor(255, 255, 255),
        danger=QColor(220, 38, 38),
        warning=QColor(217, 119, 6),
        shadow=QColor(15, 23, 42, 46),
        orb_inner=QColor(94, 234, 212),
        orb_outer=QColor(13, 148, 136),
        orb_glow=QColor(13, 148, 136, 70),
    ),
    "pearl": PillStyle(
        id="pearl",
        is_dark=True,
        use_orb=False,
        bg=QColor(28, 30, 36, 224),
        bg_bottom=None,
        border=QColor(255, 255, 255, 38),
        top_highlight=QColor(255, 255, 255, 32),
        text=QColor(244, 244, 245),
        muted=QColor(161, 161, 170),
        accent=QColor(244, 244, 245),
        accent_glow=QColor(255, 255, 255, 42),
        check_fg=QColor(24, 24, 27),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 125),
        orb_inner=QColor(255, 255, 255),
        orb_outer=QColor(161, 161, 170),
        orb_glow=QColor(255, 255, 255, 70),
        full_radius=True,
    ),
    "frost_island": PillStyle(
        id="frost_island",
        is_dark=False,
        use_orb=True,
        bg=QColor(255, 255, 255, 218),
        bg_bottom=None,
        border=QColor(15, 23, 42, 22),
        top_highlight=QColor(255, 255, 255, 230),
        text=QColor(15, 23, 42),
        muted=QColor(100, 116, 139),
        accent=QColor(2, 132, 199),
        accent_glow=QColor(14, 165, 233, 52),
        check_fg=QColor(255, 255, 255),
        danger=QColor(220, 38, 38),
        warning=QColor(217, 119, 6),
        shadow=QColor(15, 23, 42, 46),
        orb_inner=QColor(94, 234, 212),
        orb_outer=QColor(14, 165, 233),
        orb_glow=QColor(14, 165, 233, 95),
        full_radius=True,
    ),
    "titanium": PillStyle(
        id="titanium",
        is_dark=True,
        use_orb=False,
        bg=QColor(24, 27, 34, 244),
        bg_bottom=QColor(14, 16, 20, 248),
        border=QColor(203, 213, 225, 42),
        top_highlight=QColor(226, 232, 240, 62),
        text=QColor(248, 250, 252),
        muted=QColor(148, 163, 184),
        accent=QColor(56, 189, 248),
        accent_glow=QColor(56, 189, 248, 56),
        check_fg=QColor(8, 47, 73),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 145),
        orb_inner=QColor(125, 211, 252),
        orb_outer=QColor(14, 165, 233),
        orb_glow=QColor(56, 189, 248, 95),
    ),
}

PILL_STYLE_ORDER = ["obsidian", "island", "porcelain", "pearl", "frost_island", "titanium"]


def resolve_pill_style(style_id: str) -> PillStyle:
    return PILL_STYLES.get(style_id, PILL_STYLES["obsidian"])


@dataclass(frozen=True)
class Palette:
    is_dark: bool
    bg: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_soft: str
    danger: str
    warning: str


DARK = Palette(
    is_dark=True,
    bg="#111318",
    surface="#181B22",
    surface_alt="#20242E",
    border="#2B303C",
    text="#F1F5F9",
    text_muted="#94A3B8",
    accent="#2DD4BF",
    accent_hover="#5EEAD4",
    accent_soft="rgba(45, 212, 191, 0.14)",
    danger="#F87171",
    warning="#FBBF24",
)

LIGHT = Palette(
    is_dark=False,
    bg="#F6F7F9",
    surface="#FFFFFF",
    surface_alt="#EEF1F5",
    border="#D8DEE8",
    text="#0F172A",
    text_muted="#64748B",
    accent="#0D9488",
    accent_hover="#0F766E",
    accent_soft="rgba(13, 148, 136, 0.12)",
    danger="#DC2626",
    warning="#D97706",
)


def detect_windows_dark() -> bool:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return val == 0
    except Exception:
        return True


def resolve_palette(theme: str) -> Palette:
    if theme == "light":
        return LIGHT
    if theme == "system":
        return DARK if detect_windows_dark() else LIGHT
    return DARK


def ui_font(size: int = 10, weight: int = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(["Vazirmatn", "Segoe UI Variable", "Segoe UI", "Tahoma"])
    font.setPointSize(size)
    font.setWeight(weight)
    return font


def dialog_qss(p: Palette) -> str:
    return f"""
QDialog, QWidget {{
    background-color: {p.bg};
    color: {p.text};
    font-family: "Vazirmatn", "Segoe UI Variable", "Segoe UI", "Tahoma";
    font-size: 13px;
}}
QLabel {{
    background: transparent;
    border: none;
}}
QCheckBox {{
    background: transparent;
}}
QLabel#title {{
    font-size: 17px;
    font-weight: 600;
    color: {p.text};
}}
QLabel#subtitle {{
    font-size: 12px;
    color: {p.text_muted};
}}
QLabel#sectionTitle {{
    font-size: 12px;
    font-weight: 600;
    color: {p.accent};
    margin-top: 6px;
}}
QLabel#hint {{
    font-size: 11px;
    color: {p.text_muted};
}}
QFrame#card {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 12px;
}}
QLineEdit, QComboBox, QPlainTextEdit {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {p.accent};
    selection-color: #0B1117;
}}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {p.accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
    outline: none;
}}
QCheckBox {{
    spacing: 8px;
    color: {p.text};
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid {p.border};
    background-color: {p.surface_alt};
}}
QCheckBox::indicator:checked {{
    background-color: {p.accent};
    border-color: {p.accent};
}}
QPushButton {{
    background-color: {p.surface_alt};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}}
QPushButton:hover {{
    border-color: {p.accent};
}}
QPushButton#primary {{
    background-color: {p.accent};
    color: #081214;
    border: none;
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background-color: {p.accent_hover};
}}
QPushButton#danger {{
    color: {p.danger};
    border-color: {p.border};
}}
QPushButton#danger:hover {{
    border-color: {p.danger};
}}
QListWidget {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: 12px;
    padding: 6px;
    outline: none;
}}
QListWidget::item {{
    background-color: transparent;
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 4px;
    border: 1px solid transparent;
}}
QListWidget::item:hover {{
    background-color: {p.surface_alt};
}}
QListWidget::item:selected {{
    background-color: {p.accent_soft};
    border: 1px solid {p.accent};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.border};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""
