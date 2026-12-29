"""Design tokens, 6 capsule styles with distinct MotionProfiles, theme detection, and QSS."""

from __future__ import annotations

import winreg
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont


@dataclass(frozen=True)
class MotionProfile:
    stiffness: float       # spring pull (higher = snappier)
    damping: float         # spring friction (lower = bouncier overshoot)
    entry_scale: float     # initial scale on appear
    entry_offset_y: float  # initial vertical glide distance in px
    breath_speed: float    # idle waveform/orb phase speed
    shimmer_mode: str      # "sweep" | "pulse" | "rim" | "specular" | "minimal"
    bar_smoothing: float   # audio reactivity inertia (0..1)
    exit_rate: float       # fade-out rate multiplier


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
    motion: MotionProfile
    full_radius: bool = False


PILL_STYLES: dict[str, PillStyle] = {
    "obsidian": PillStyle(
        id="obsidian",
        is_dark=True,
        use_orb=False,
        bg=QColor(18, 22, 30, 232),
        bg_bottom=None,
        border=QColor(255, 255, 255, 32),
        top_highlight=QColor(255, 255, 255, 26),
        text=QColor(241, 245, 249),
        muted=QColor(156, 168, 188),
        accent=QColor(45, 212, 191),
        accent_glow=QColor(45, 212, 191, 58),
        check_fg=QColor(6, 33, 30),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 125),
        orb_inner=QColor(45, 212, 191),
        orb_outer=QColor(13, 148, 136),
        orb_glow=QColor(45, 212, 191, 90),
        motion=MotionProfile(
            stiffness=190.0,
            damping=24.0,
            entry_scale=0.90,
            entry_offset_y=14.0,
            breath_speed=2.6,
            shimmer_mode="sweep",
            bar_smoothing=11.0,
            exit_rate=9.0,
        ),
    ),
    "island": PillStyle(
        id="island",
        is_dark=True,
        use_orb=True,
        bg=QColor(0, 0, 0, 255),
        bg_bottom=None,
        border=QColor(0, 0, 0, 0),
        top_highlight=None,
        text=QColor(255, 255, 255),
        muted=QColor(156, 163, 175),
        accent=QColor(52, 211, 153),
        accent_glow=QColor(52, 211, 153, 64),
        check_fg=QColor(5, 46, 22),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 185),
        orb_inner=QColor(103, 232, 249),
        orb_outer=QColor(139, 92, 246),
        orb_glow=QColor(99, 102, 241, 130),
        full_radius=True,
        motion=MotionProfile(
            stiffness=315.0,
            damping=20.0,
            entry_scale=0.62,
            entry_offset_y=6.0,
            breath_speed=3.6,
            shimmer_mode="pulse",
            bar_smoothing=15.0,
            exit_rate=11.0,
        ),
    ),
    "porcelain": PillStyle(
        id="porcelain",
        is_dark=False,
        use_orb=False,
        bg=QColor(255, 255, 255, 242),
        bg_bottom=None,
        border=QColor(15, 23, 42, 24),
        top_highlight=QColor(255, 255, 255, 230),
        text=QColor(15, 23, 42),
        muted=QColor(100, 116, 139),
        accent=QColor(13, 148, 136),
        accent_glow=QColor(13, 148, 136, 46),
        check_fg=QColor(255, 255, 255),
        danger=QColor(220, 38, 38),
        warning=QColor(217, 119, 6),
        shadow=QColor(15, 23, 42, 48),
        orb_inner=QColor(94, 234, 212),
        orb_outer=QColor(13, 148, 136),
        orb_glow=QColor(13, 148, 136, 70),
        motion=MotionProfile(
            stiffness=165.0,
            damping=26.0,
            entry_scale=0.93,
            entry_offset_y=16.0,
            breath_speed=2.2,
            shimmer_mode="minimal",
            bar_smoothing=9.5,
            exit_rate=7.8,
        ),
    ),
    "pearl": PillStyle(
        id="pearl",
        is_dark=True,
        use_orb=False,
        bg=QColor(28, 30, 36, 228),
        bg_bottom=None,
        border=QColor(255, 255, 255, 40),
        top_highlight=QColor(255, 255, 255, 36),
        text=QColor(244, 244, 245),
        muted=QColor(161, 161, 170),
        accent=QColor(244, 244, 245),
        accent_glow=QColor(255, 255, 255, 46),
        check_fg=QColor(24, 24, 27),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 128),
        orb_inner=QColor(255, 255, 255),
        orb_outer=QColor(161, 161, 170),
        orb_glow=QColor(255, 255, 255, 70),
        full_radius=True,
        motion=MotionProfile(
            stiffness=210.0,
            damping=28.0,
            entry_scale=0.91,
            entry_offset_y=12.0,
            breath_speed=2.4,
            shimmer_mode="rim",
            bar_smoothing=10.5,
            exit_rate=8.8,
        ),
    ),
    "frost_island": PillStyle(
        id="frost_island",
        is_dark=False,
        use_orb=True,
        bg=QColor(255, 255, 255, 222),
        bg_bottom=None,
        border=QColor(15, 23, 42, 22),
        top_highlight=QColor(255, 255, 255, 235),
        text=QColor(15, 23, 42),
        muted=QColor(100, 116, 139),
        accent=QColor(2, 132, 199),
        accent_glow=QColor(14, 165, 233, 56),
        check_fg=QColor(255, 255, 255),
        danger=QColor(220, 38, 38),
        warning=QColor(217, 119, 6),
        shadow=QColor(15, 23, 42, 48),
        orb_inner=QColor(94, 234, 212),
        orb_outer=QColor(14, 165, 233),
        orb_glow=QColor(14, 165, 233, 98),
        full_radius=True,
        motion=MotionProfile(
            stiffness=250.0,
            damping=21.0,
            entry_scale=0.86,
            entry_offset_y=11.0,
            breath_speed=3.1,
            shimmer_mode="pulse",
            bar_smoothing=13.0,
            exit_rate=9.8,
        ),
    ),
    "titanium": PillStyle(
        id="titanium",
        is_dark=True,
        use_orb=False,
        bg=QColor(24, 27, 34, 246),
        bg_bottom=QColor(14, 16, 20, 250),
        border=QColor(203, 213, 225, 44),
        top_highlight=QColor(226, 232, 240, 72),
        text=QColor(248, 250, 252),
        muted=QColor(148, 163, 184),
        accent=QColor(56, 189, 248),
        accent_glow=QColor(56, 189, 248, 58),
        check_fg=QColor(8, 47, 73),
        danger=QColor(248, 113, 113),
        warning=QColor(251, 191, 36),
        shadow=QColor(0, 0, 0, 148),
        orb_inner=QColor(125, 211, 252),
        orb_outer=QColor(14, 165, 233),
        orb_glow=QColor(56, 189, 248, 95),
        motion=MotionProfile(
            stiffness=260.0,
            damping=28.0,
            entry_scale=0.92,
            entry_offset_y=10.0,
            breath_speed=2.5,
            shimmer_mode="specular",
            bar_smoothing=12.5,
            exit_rate=10.0,
        ),
    ),
}

PILL_STYLE_ORDER = ["obsidian", "island", "porcelain", "pearl", "frost_island", "titanium"]

PILL_MOTIONS: dict[str, dict[str, float | str]] = {
    "bloom": {"k": 225.0, "d": 15.5, "wk": 185.0, "wd": 14.5, "smooth": 13.0, "label": "Liquid Bloom"},
    "aurora": {"k": 145.0, "d": 18.5, "wk": 140.0, "wd": 18.0, "smooth": 8.0, "label": "Aurora Ribbon"},
    "eq": {"k": 340.0, "d": 28.0, "wk": 320.0, "wd": 26.0, "smooth": 18.0, "label": "Harmonic EQ"},
    "prism": {"k": 210.0, "d": 21.0, "wk": 210.0, "wd": 21.0, "smooth": 13.0, "label": "Magnetic Prism"},
    "morph": {"k": 260.0, "d": 18.0, "wk": 210.0, "wd": 17.5, "smooth": 13.0, "label": "Kinetic Morph"},
}
PILL_MOTION_ORDER = ["bloom", "aurora", "eq", "prism", "morph"]


def resolve_pill_motion(motion_id: str) -> str:
    return motion_id if motion_id in PILL_MOTIONS else "bloom"


PILL_TRANSITIONS: dict[str, dict[str, float | str]] = {
    "silk": {"k": 155.0, "d": 21.0, "wk": 145.0, "wd": 20.0, "col_rate": 3.4, "label": "Silk Drift"},
    "droplet": {"k": 270.0, "d": 15.0, "wk": 220.0, "wd": 14.0, "col_rate": 6.5, "label": "Droplet Snap"},
    "shutter": {"k": 390.0, "d": 34.0, "wk": 380.0, "wd": 34.0, "col_rate": 12.0, "label": "Aperture Shutter"},
    "carry": {"k": 230.0, "d": 19.0, "wk": 135.0, "wd": 16.0, "col_rate": 5.5, "label": "Fluid Carry"},
    "focus": {"k": 210.0, "d": 24.0, "wk": 220.0, "wd": 24.0, "col_rate": 5.0, "label": "Focus Pulse"},
}
PILL_TRANSITION_ORDER = ["silk", "droplet", "shutter", "carry", "focus"]


def resolve_pill_transition(transition_id: str) -> str:
    return transition_id if transition_id in PILL_TRANSITIONS else "droplet"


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
