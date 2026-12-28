"""Tactile, modern custom Qt widgets for TinyASR Desktop Dashboard (no boring dropdowns)."""

from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, Property, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import PILL_STYLES, Palette, PillStyle, ui_font


class ToggleSwitch(QWidget):
    """Smooth animated iOS/Linear-style pill toggle switch."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, accent: str = "#2DD4BF", is_dark: bool = True, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._checked = checked
        self._accent = QColor(accent)
        self._is_dark = is_dark
        self._knob_pos = 1.0 if checked else 0.0
        self.setFixedSize(42, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, checked: bool, animate: bool = True) -> None:  # noqa: N802
        if self._checked == checked:
            return
        self._checked = checked
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._knob_pos)
            self._anim.setEndValue(1.0 if checked else 0.0)
            self._anim.start()
        else:
            self._knob_pos = 1.0 if checked else 0.0
            self.update()
        self.toggled.emit(checked)

    def get_knob_pos(self) -> float:
        return self._knob_pos

    def set_knob_pos(self, val: float) -> None:
        self._knob_pos = val
        self.update()

    knobPos = Property(float, get_knob_pos, set_knob_pos)  # noqa: N815

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
            event.accept()

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        off_bg = QColor(48, 54, 68) if self._is_dark else QColor(203, 213, 225)
        r = int(off_bg.red() + (self._accent.red() - off_bg.red()) * self._knob_pos)
        g = int(off_bg.green() + (self._accent.green() - off_bg.green()) * self._knob_pos)
        b = int(off_bg.blue() + (self._accent.blue() - off_bg.blue()) * self._knob_pos)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(r, g, b))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12, 12)

        knob_d = 18.0
        x = 3.0 + self._knob_pos * (self.width() - knob_d - 6.0)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QRectF(x, 3.0, knob_d, knob_d))


class SettingRow(QFrame):
    """Clean horizontal row with title, subtle description, and right-aligned ToggleSwitch."""

    def __init__(self, title: str, subtitle: str, checked: bool, palette: Palette, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.setStyleSheet("background: transparent; border: none;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        lbl_t = QLabel(title)
        lbl_t.setFont(ui_font(10, QFont.Weight.Medium))
        lbl_t.setStyleSheet(f"color: {palette.text}; background: transparent;")
        text_col.addWidget(lbl_t)
        if subtitle:
            lbl_s = QLabel(subtitle)
            lbl_s.setFont(ui_font(8, QFont.Weight.Normal))
            lbl_s.setStyleSheet(f"color: {palette.text_muted}; background: transparent;")
            lbl_s.setWordWrap(True)
            text_col.addWidget(lbl_s)
        lay.addLayout(text_col, 1)

        self.toggle = ToggleSwitch(checked=checked, accent=palette.accent, is_dark=palette.is_dark)
        lay.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignVCenter)


class SegmentedControl(QFrame):
    """Clean sliding pill segmented selector replacing plain dropdowns."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], selected: str, palette: Palette, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._palette = palette
        self._selected = selected
        self._buttons: dict[str, QPushButton] = {}

        self.setStyleSheet(
            f"QFrame {{ background-color: {palette.surface_alt}; border: 1px solid {palette.border}; border-radius: 10px; padding: 2px; }}"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)

        for value, label in options:
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, v=value: self.set_selected(v, emit=True))
            self._buttons[value] = btn
            lay.addWidget(btn, 1)
        self._refresh_styles()

    def selected(self) -> str:
        return self._selected

    def set_selected(self, value: str, emit: bool = False) -> None:
        if value not in self._buttons:
            return
        self._selected = value
        self._refresh_styles()
        if emit:
            self.changed.emit(value)

    def _refresh_styles(self) -> None:
        p = self._palette
        for val, btn in self._buttons.items():
            if val == self._selected:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.accent}; color: #071315; border: none; border-radius: 7px; padding: 6px 10px; font-weight: 600; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: transparent; color: {p.text_muted}; border: none; border-radius: 7px; padding: 6px 10px; font-weight: 500; }}"
                    f"QPushButton:hover {{ color: {p.text}; }}"
                )


class CapsuleStyleCard(QWidget):
    """Visual card showing a real miniature rendering of a capsule style."""

    clicked = Signal(str)

    def __init__(self, style_id: str, label: str, selected: bool, palette: Palette, parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._style_id = style_id
        self._pill_style: PillStyle = PILL_STYLES[style_id]
        self._label = label
        self._selected = selected
        self._palette = palette
        self._hovered = False
        self.setFixedHeight(96)
        self.setMinimumWidth(150)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def enterEvent(self, _e) -> None:  # noqa: ANN001
        self._hovered = True
        self.update()

    def leaveEvent(self, _e) -> None:  # noqa: ANN001
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self._style_id)
            event.accept()

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        p = self._palette
        s = self._pill_style
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        border_col = QColor(p.accent) if self._selected else (QColor(p.text_muted) if self._hovered else QColor(p.border))
        border_w = 1.8 if self._selected else 1.0
        painter.setBrush(QColor(p.surface_alt) if not self._selected else QColor(p.surface))
        painter.setPen(QPen(border_col, border_w))
        painter.drawRoundedRect(rect, 14, 14)

        # Mini pill backdrop stage
        stage_bg = QColor("#0d111a") if s.is_dark else QColor("#e5eaf2")
        stage = QRectF(10, 10, self.width() - 20, 50)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(stage_bg)
        painter.drawRoundedRect(stage, 10, 10)

        # Draw miniature pill inside stage
        pw = min(116.0, stage.width() - 20.0)
        ph = 26.0
        px = stage.center().x() - pw / 2.0
        py = stage.center().y() - ph / 2.0
        prect = QRectF(px, py, pw, ph)
        pr = ph / 2.0

        if s.bg_bottom is not None:
            g = QLinearGradient(px, py, px, py + ph)
            g.setColorAt(0.0, s.bg)
            g.setColorAt(1.0, s.bg_bottom)
            painter.setBrush(g)
        else:
            painter.setBrush(s.bg)
        painter.setPen(QPen(s.border, 1.0))
        painter.drawRoundedRect(prect, pr, pr)

        # Indicator (orb or mini waveform)
        if s.use_orb:
            cx, cy = px + 14.0, py + ph / 2.0
            rg = QRadialGradient(cx - 1.5, cy - 1.5, 6.5)
            rg.setColorAt(0.0, s.orb_inner)
            rg.setColorAt(1.0, s.orb_outer)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(rg)
            painter.drawEllipse(QRectF(cx - 5.0, cy - 5.0, 10.0, 10.0))
            bar_end = px + 26.0
        else:
            heights = (4.0, 9.0, 13.0, 7.0, 10.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(s.accent)
            bx = px + 11.0
            for i, bh in enumerate(heights):
                painter.drawRoundedRect(
                    QRectF(bx + i * 3.8, py + ph / 2.0 - bh / 2.0, 2.0, bh), 1.0, 1.0
                )
            bar_end = px + 36.0

        # Faux text line inside mini pill
        line_col = QColor(s.text)
        line_col.setAlpha(155)
        painter.setBrush(line_col)
        painter.drawRoundedRect(QRectF(bar_end, py + ph / 2.0 - 2.0, pw - (bar_end - px) - 12.0, 4.0), 2.0, 2.0)

        # Label below stage
        painter.setFont(ui_font(9, QFont.Weight.DemiBold if self._selected else QFont.Weight.Medium))
        painter.setPen(QColor(p.accent) if self._selected else QColor(p.text))
        painter.drawText(QRectF(8, 64, self.width() - 16, 24), Qt.AlignmentFlag.AlignCenter, self._label)


class MonitorPositionPicker(QWidget):
    """Interactive miniature monitor showing all 6 snap zones with animated pill preview."""

    position_selected = Signal(str)

    ZONES = (
        ("top-left", 0.0, 0.0),
        ("top-center", 0.5, 0.0),
        ("top-right", 1.0, 0.0),
        ("bottom-left", 0.0, 1.0),
        ("bottom-center", 0.5, 1.0),
        ("bottom-right", 1.0, 1.0),
    )

    def __init__(self, position: str, palette: Palette, pill_style_id: str = "obsidian", parent=None) -> None:  # noqa: ANN001
        super().__init__(parent)
        self._position = position
        self._palette = palette
        self._pill_style = PILL_STYLES.get(pill_style_id, PILL_STYLES["obsidian"])
        self._hover_zone: str | None = None
        self.setFixedHeight(196)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_position(self, pos: str) -> None:
        self._position = pos
        self.update()

    def set_pill_style(self, style_id: str) -> None:
        self._pill_style = PILL_STYLES.get(style_id, PILL_STYLES["obsidian"])
        self.update()

    def _screen_rect(self) -> QRectF:
        w = min(380.0, self.width() - 24.0)
        h = 152.0
        return QRectF((self.width() - w) / 2.0, 10.0, w, h)

    def _zone_rect(self, zone_id: str) -> QRectF:
        sr = self._screen_rect()
        zw, zh = sr.width() / 3.0, sr.height() / 2.0
        col = 0 if zone_id.endswith("left") else (2 if zone_id.endswith("right") else 1)
        row = 0 if zone_id.startswith("top") else 1
        return QRectF(sr.left() + col * zw + 8, sr.top() + row * zh + 8, zw - 16, zh - 16)

    def _pill_preview_rect(self, zone_id: str) -> QRectF:
        sr = self._screen_rect()
        pw, ph = 66.0, 16.0
        margin = 14.0
        if zone_id.endswith("left"):
            x = sr.left() + margin
        elif zone_id.endswith("right"):
            x = sr.right() - pw - margin
        else:
            x = sr.center().x() - pw / 2.0
        if zone_id.startswith("top"):
            y = sr.top() + margin
        else:
            y = sr.bottom() - ph - margin - 14.0  # leave room for tiny taskbar
        return QRectF(x, y, pw, ph)

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        pt = event.position()
        found = None
        for zid, _, _ in self.ZONES:
            if self._zone_rect(zid).contains(pt):
                found = zid
                break
        if found != self._hover_zone:
            self._hover_zone = found
            self.update()

    def leaveEvent(self, _e) -> None:  # noqa: ANN001
        self._hover_zone = None
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position()
            for zid, _, _ in self.ZONES:
                if self._zone_rect(zid).contains(pt):
                    self._position = zid
                    self.position_selected.emit(zid)
                    self.update()
                    return

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        p = self._palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        sr = self._screen_rect()

        # Monitor stand
        stand_col = QColor(p.border)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(stand_col)
        painter.drawRect(QRectF(sr.center().x() - 18, sr.bottom() + 2, 36, 12))
        painter.drawRoundedRect(QRectF(sr.center().x() - 48, sr.bottom() + 14, 96, 6), 3, 3)

        # Monitor frame + wallpaper gradient
        wg = QLinearGradient(sr.left(), sr.top(), sr.right(), sr.bottom())
        if p.is_dark:
            wg.setColorAt(0.0, QColor("#151925"))
            wg.setColorAt(1.0, QColor("#0d1018"))
        else:
            wg.setColorAt(0.0, QColor("#e8eef6"))
            wg.setColorAt(1.0, QColor("#d9e3f0"))
        painter.setBrush(wg)
        painter.setPen(QPen(QColor(p.border), 2.0))
        painter.drawRoundedRect(sr, 12, 12)

        # Tiny taskbar strip at bottom of mini screen
        tb = QRectF(sr.left() + 6, sr.bottom() - 14, sr.width() - 12, 9)
        tb_col = QColor(255, 255, 255, 16) if p.is_dark else QColor(15, 23, 42, 18)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tb_col)
        painter.drawRoundedRect(tb, 4, 4)

        # Clickable snap dots
        for zid, _, _ in self.ZONES:
            zr = self._zone_rect(zid)
            is_active = self._position == zid
            is_hover = self._hover_zone == zid
            if is_hover and not is_active:
                hov = QColor(p.accent)
                hov.setAlpha(30)
                painter.setBrush(hov)
                painter.setPen(QPen(QColor(p.accent), 1.0))
                painter.drawRoundedRect(zr, 8, 8)
            elif not is_active:
                dot = QColor(p.text_muted)
                dot.setAlpha(95)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(dot)
                c = self._pill_preview_rect(zid).center()
                painter.drawEllipse(QRectF(c.x() - 3.5, c.y() - 3.5, 7, 7))

        # Active miniature capsule preview
        active_zone = self._position if any(z == self._position for z, _, _ in self.ZONES) else "bottom-center"
        pr = self._pill_preview_rect(active_zone)
        ps = self._pill_style
        painter.setBrush(ps.bg)
        painter.setPen(QPen(QColor(p.accent), 1.5))
        painter.drawRoundedRect(pr, pr.height() / 2.0, pr.height() / 2.0)

        # Tiny accent dot inside the mini pill
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ps.accent)
        painter.drawEllipse(QRectF(pr.left() + 7, pr.center().y() - 3.0, 6.0, 6.0))
        bar = QColor(ps.text)
        bar.setAlpha(170)
        painter.setBrush(bar)
        painter.drawRoundedRect(QRectF(pr.left() + 18, pr.center().y() - 1.8, 36, 3.6), 1.8, 1.8)
