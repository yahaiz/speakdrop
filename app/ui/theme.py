"""Design tokens, Windows theme detection, and QSS stylesheets."""

from __future__ import annotations

import winreg
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont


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
    pill_bg: QColor
    pill_border: QColor
    pill_text: QColor
    pill_muted: QColor
    pill_accent: QColor
    pill_accent_glow: QColor
    pill_danger: QColor
    pill_warning: QColor
    shadow: QColor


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
    pill_bg=QColor(18, 21, 28, 232),
    pill_border=QColor(255, 255, 255, 34),
    pill_text=QColor(244, 247, 251),
    pill_muted=QColor(156, 168, 188),
    pill_accent=QColor(45, 212, 191),
    pill_accent_glow=QColor(45, 212, 191, 64),
    pill_danger=QColor(248, 113, 113),
    pill_warning=QColor(251, 191, 36),
    shadow=QColor(0, 0, 0, 120),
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
    pill_bg=QColor(255, 255, 255, 240),
    pill_border=QColor(15, 23, 42, 26),
    pill_text=QColor(15, 23, 42),
    pill_muted=QColor(100, 116, 139),
    pill_accent=QColor(13, 148, 136),
    pill_accent_glow=QColor(13, 148, 136, 52),
    pill_danger=QColor(220, 38, 38),
    pill_warning=QColor(217, 119, 6),
    shadow=QColor(15, 23, 42, 48),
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
