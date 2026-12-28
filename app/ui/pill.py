"""Animated frameless Floating Pill HUD with 6 modern styles and 7 anchor positions."""

from __future__ import annotations

import ctypes
import math

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app.ui.theme import PILL_STYLES, PillStyle, resolve_pill_style, ui_font

PILL_MIN_W = 290
PILL_MAX_W = 540
PILL_COMPACT_H = 54
PILL_EXPANDED_H = 92
BAR_COUNT = 9


class FloatingPill(QWidget):
    """Minimal floating glass capsule with live waveform/orb and smooth state animations."""

    position_changed = Signal(int, int)

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._style: PillStyle = PILL_STYLES["obsidian"]
        self._state: str = "hidden"  # hidden, loading, listening, refining, done, cancelled, error
        self._status_text: str = ""
        self._preview_text: str = ""
        self._hint_text: str = ""
        self._rtl: bool = True
        self._position_mode: str = "bottom-center"
        self._custom_pos: tuple[int, int] | None = None

        # Animation state
        self._phase: float = 0.0
        self._target_level: float = 0.0
        self._smooth_level: float = 0.0
        self._bars: list[float] = [0.16] * BAR_COUNT
        self._done_progress: float = 0.0
        self._shake_offset: float = 0.0
        self._shake_step: int = 0
        self._drag_origin: QPoint | None = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)  # ~60fps
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(190)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.finished.connect(self._on_fade_finished)

        self._slide_anim = QPropertyAnimation(self, b"pos", self)
        self._slide_anim.setDuration(220)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutBack)

        self._target_rect_size = (PILL_MIN_W, PILL_COMPACT_H)
        self.resize(PILL_MIN_W + 32, PILL_COMPACT_H + 28)
        self.setWindowOpacity(0.0)
        self._dwm_applied = False

    def _disable_win11_border(self) -> None:
        """Disable Windows 11 DWM outer border, shadow, and automatic frame rounding."""
        if self._dwm_applied:
            return
        try:
            hwnd = int(self.winId())
            dwmapi = ctypes.windll.dwmapi
            nc_policy = ctypes.c_int(1)  # DWMNCRP_DISABLED
            dwmapi.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(nc_policy), ctypes.sizeof(nc_policy))
            pref = ctypes.c_int(1)  # DWMWCP_DONOTROUND
            dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            none_color = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(none_color), ctypes.sizeof(none_color))
            self._dwm_applied = True
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self._disable_win11_border()

    def apply_style(
        self,
        style_id: str,
        rtl: bool,
        position_mode: str = "bottom-center",
        custom_pos: tuple[int, int] | None = None,
    ) -> None:
        self._style = resolve_pill_style(style_id)
        self._rtl = rtl
        self._position_mode = position_mode
        self._custom_pos = custom_pos
        if self.isVisible():
            self.move(self._anchor_pos())
        self.update()

    def set_level(self, level: float) -> None:
        self._target_level = max(0.0, min(1.0, level))

    def set_preview(self, text: str) -> None:
        self._preview_text = text.strip()
        self._recompute_size()
        self.update()

    def show_state(
        self,
        state: str,
        status_text: str,
        hint_text: str = "",
        preview_text: str | None = None,
        auto_hide_ms: int = 0,
    ) -> None:
        was_hidden = not self.isVisible() or self._state == "hidden"
        self._state = state
        self._status_text = status_text
        self._hint_text = hint_text
        if preview_text is not None:
            self._preview_text = preview_text.strip()

        if state == "done":
            self._done_progress = 0.0
        if state in ("error", "cancelled"):
            self._shake_step = 10

        self._recompute_size()
        self._hide_timer.stop()
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)

        if not self._anim_timer.isActive():
            self._anim_timer.start()

        dest = self._anchor_pos()
        if was_hidden:
            self._fade_anim.stop()
            self._slide_anim.stop()
            start_offset = -14 if self._position_mode.startswith("top-") else 14
            self.move(dest.x(), dest.y() + start_offset)
            self.setWindowOpacity(0.0)
            self.show()
            self._fade_anim.setStartValue(0.0)
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.start()
            self._slide_anim.setStartValue(self.pos())
            self._slide_anim.setEndValue(dest)
            self._slide_anim.start()
        else:
            self.move(dest)
            if self.windowOpacity() < 1.0:
                self._fade_anim.stop()
                self.setWindowOpacity(1.0)
            self.show()

        self.update()

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._hide_timer.stop()
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.start()

    def _on_fade_finished(self) -> None:
        if self.windowOpacity() <= 0.01:
            self._state = "hidden"
            self._preview_text = ""
            self._anim_timer.stop()
            self.hide()

    def _recompute_size(self) -> None:
        has_preview = bool(self._preview_text) and self._state in ("listening", "refining")
        h = PILL_EXPANDED_H if has_preview else PILL_COMPACT_H
        w = PILL_MAX_W if has_preview else max(PILL_MIN_W, min(420, 210 + len(self._status_text) * 6))
        self._target_rect_size = (w, h)
        pad_x, pad_y = 32, 28
        if self.width() != w + pad_x or self.height() != h + pad_y:
            self.resize(w + pad_x, h + pad_y)
            if self.isVisible() and self._drag_origin is None:
                self.move(self._anchor_pos())

    def _anchor_pos(self) -> QPoint:
        if self._position_mode == "custom" and self._custom_pos is not None:
            return QPoint(self._custom_pos[0], self._custom_pos[1])
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(400, 700)
        geo = screen.availableGeometry()
        margin = 28

        if self._position_mode.endswith("-left"):
            x = geo.left() + margin
        elif self._position_mode.endswith("-right"):
            x = geo.right() - self.width() - margin
        else:
            x = geo.center().x() - self.width() // 2

        if self._position_mode.startswith("top-"):
            y = geo.top() + margin
        else:
            y = geo.bottom() - self.height() - margin
        return QPoint(x, y)

    def _tick(self) -> None:
        self._phase += 0.14
        self._smooth_level += (self._target_level - self._smooth_level) * 0.28
        self._target_level *= 0.92

        for i in range(BAR_COUNT):
            center = (BAR_COUNT - 1) / 2.0
            dist = abs(i - center) / max(1.0, center)
            envelope = 1.0 - 0.55 * dist
            wave = 0.5 + 0.5 * math.sin(self._phase * 1.45 + i * 0.72)
            if self._state == "listening":
                base = 0.18 + 0.08 * wave
                target = base + self._smooth_level * (0.85 * envelope) * (0.55 + 0.45 * wave)
            elif self._state == "refining":
                target = 0.22 + 0.30 * (0.5 + 0.5 * math.sin(self._phase * 2.1 + i * 0.55))
            else:
                target = 0.15
            self._bars[i] += (min(1.0, target) - self._bars[i]) * 0.32

        if self._state == "done" and self._done_progress < 1.0:
            self._done_progress = min(1.0, self._done_progress + 0.08)

        if self._shake_step > 0:
            self._shake_offset = math.sin(self._shake_step * 1.9) * (self._shake_step * 0.75)
            self._shake_step -= 1
        else:
            self._shake_offset = 0.0

        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        if self._drag_origin is not None:
            pos = event.globalPosition().toPoint() - self._drag_origin
            self.move(pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if self._drag_origin is not None:
            self._drag_origin = None
            self._position_mode = "custom"
            self._custom_pos = (self.x(), self.y())
            self.position_changed.emit(self.x(), self.y())
            event.accept()

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        s = self._style
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w, h = self._target_rect_size
        x0 = (self.width() - w) / 2.0 + self._shake_offset
        y0 = (self.height() - h) / 2.0
        radius = h / 2.0 if s.full_radius and h == PILL_COMPACT_H else min(27.0, h / 2.0)
        rect = QRectF(x0, y0, w, h)

        # Soft layered shadow around the rounded capsule only
        for spread, alpha in ((10, 0.22), (6, 0.32), (3, 0.42)):
            sc = QColor(s.shadow)
            sc.setAlpha(int(s.shadow.alpha() * alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sc)
            painter.drawRoundedRect(
                rect.adjusted(-spread, -spread + 3, spread, spread + 4),
                radius + spread,
                radius + spread,
            )

        # Capsule fill (solid or subtle vertical gradient)
        if s.bg_bottom is not None:
            grad = QLinearGradient(x0, y0, x0, y0 + h)
            grad.setColorAt(0.0, s.bg)
            grad.setColorAt(1.0, s.bg_bottom)
            painter.setBrush(grad)
        else:
            painter.setBrush(s.bg)
        painter.setPen(QPen(s.border, 1.2))
        painter.drawRoundedRect(rect, radius, radius)

        # Inner top metallic/glass highlight
        if s.top_highlight is not None:
            hl_pen = QPen(s.top_highlight, 1.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(hl_pen)
            painter.drawLine(
                QPoint(int(x0 + radius), int(y0 + 1)),
                QPoint(int(x0 + w - radius), int(y0 + 1)),
            )

        # Refining shimmer sweep
        if self._state == "refining":
            grad = QLinearGradient(x0, y0, x0 + w, y0)
            pos = (math.sin(self._phase * 0.9) + 1.0) * 0.5
            glow = QColor(s.accent)
            glow.setAlpha(200)
            clear = QColor(s.accent)
            clear.setAlpha(0)
            grad.setColorAt(max(0.0, pos - 0.18), clear)
            grad.setColorAt(pos, glow)
            grad.setColorAt(min(1.0, pos + 0.18), clear)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(grad, 1.8))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)

        # Top row geometry
        top_center_y = y0 + (27.0 if h > PILL_COMPACT_H else h / 2.0)
        icon_x = x0 + (w - 46.0 if self._rtl else 22.0)
        self._draw_indicator(painter, icon_x, top_center_y)

        # Status text
        if self._rtl:
            text_rect = QRectF(x0 + 22, top_center_y - 14, w - 88, 28)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            text_rect = QRectF(x0 + 64, top_center_y - 14, w - 88, 28)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        painter.setFont(ui_font(10, QFont.Weight.DemiBold))
        painter.setPen(s.text)
        label = ("\u202b" + self._status_text + "\u202c") if self._rtl else self._status_text
        painter.drawText(text_rect, align, label)

        # Subtle hint on opposite edge when compact
        if self._hint_text and self._state == "listening" and h == PILL_COMPACT_H:
            painter.setFont(ui_font(8, QFont.Weight.Normal))
            painter.setPen(s.muted)
            if self._rtl:
                h_rect = QRectF(x0 + 20, top_center_y - 12, w * 0.44, 24)
                h_align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            else:
                h_rect = QRectF(x0 + w * 0.50, top_center_y - 12, w * 0.44 - 16, 24)
                h_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(h_rect, h_align, self._hint_text)

        # Live streaming transcript preview
        if self._preview_text and h > PILL_COMPACT_H:
            painter.setFont(ui_font(10, QFont.Weight.Normal))
            painter.setPen(s.muted if self._state == "refining" else s.text)
            prev_rect = QRectF(x0 + 22, y0 + 49, w - 44, 30)
            preview = self._preview_text
            if len(preview) > 78:
                preview = "..." + preview[-75:]
            has_rtl = any("\u0600" <= ch <= "\u06ff" for ch in preview)
            if has_rtl:
                preview = "\u202b" + preview + "\u202c"
            p_align = (
                (Qt.AlignmentFlag.AlignRight if has_rtl else Qt.AlignmentFlag.AlignLeft)
                | Qt.AlignmentFlag.AlignVCenter
            )
            painter.drawText(prev_rect, p_align, preview)

    def _draw_indicator(self, painter: QPainter, x: float, cy: float) -> None:
        s = self._style
        if self._state == "listening" and s.use_orb:
            cx = x + 10.0
            pulse = 1.0 + 0.14 * math.sin(self._phase * 1.4) + self._smooth_level * 0.22
            r = 8.5 * pulse
            painter.setPen(Qt.PenStyle.NoPen)
            glow = QColor(s.orb_glow)
            glow.setAlpha(int(s.orb_glow.alpha() * (0.65 + 0.35 * min(1.0, self._smooth_level + 0.3))))
            painter.setBrush(glow)
            painter.drawEllipse(QRectF(cx - r - 4, cy - r - 4, (r + 4) * 2, (r + 4) * 2))

            grad = QRadialGradient(cx - r * 0.3, cy - r * 0.3, r * 1.35)
            grad.setColorAt(0.0, s.orb_inner)
            grad.setColorAt(1.0, s.orb_outer)
            painter.setBrush(grad)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        elif self._state in ("listening", "refining"):
            bar_w = 2.6
            gap = 2.4
            max_h = 22.0
            total_w = BAR_COUNT * bar_w + (BAR_COUNT - 1) * gap
            bx = x - 8.0 + (26.0 - total_w) / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            for i, val in enumerate(self._bars):
                bh = max(4.0, val * max_h)
                col = QColor(s.accent)
                if self._state == "refining":
                    col.setAlpha(int(120 + 135 * val))
                painter.setBrush(col)
                painter.drawRoundedRect(
                    QRectF(bx + i * (bar_w + gap), cy - bh / 2.0, bar_w, bh),
                    bar_w / 2.0,
                    bar_w / 2.0,
                )
        elif self._state == "loading":
            r = 9.0
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(s.border, 2.4))
            painter.drawEllipse(QRectF(x, cy - r, r * 2, r * 2))
            arc_pen = QPen(s.warning, 2.4)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            angle = int((-self._phase * 95) % 360) * 16
            painter.drawArc(QRectF(x, cy - r, r * 2, r * 2), angle, 110 * 16)
        elif self._state == "done":
            cx = x + 10.0
            r = 10.0 + math.sin(self._done_progress * math.pi) * 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(s.accent_glow)
            painter.drawEllipse(QRectF(cx - r - 3, cy - r - 3, (r + 3) * 2, (r + 3) * 2))
            painter.setBrush(s.accent)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            pen = QPen(s.check_fg, 2.1)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            path.moveTo(cx - 4.2, cy + 0.2)
            path.lineTo(cx - 1.1, cy + 3.4)
            path.lineTo(cx + 4.5, cy - 3.0)
            painter.drawPath(path)
        else:  # error / cancelled
            cx = x + 10.0
            col = s.danger if self._state == "error" else s.muted
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))
