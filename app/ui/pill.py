"""Animated frameless Floating Pill HUD that never steals keyboard focus."""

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
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from app.ui.theme import DARK, Palette, ui_font

PILL_MIN_W = 290
PILL_MAX_W = 540
PILL_COMPACT_H = 54
PILL_EXPANDED_H = 92
BAR_COUNT = 9


class FloatingPill(QWidget):
    """Minimal floating glass capsule with live waveform and smooth state animations."""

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

        self._palette: Palette = DARK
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
            # DWMWA_NCRENDERING_POLICY (2) = DWMNCRP_DISABLED (1) -> kills outer box shadow
            nc_policy = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(nc_policy), ctypes.sizeof(nc_policy))
            # DWMWA_WINDOW_CORNER_PREFERENCE (33) = DWMWCP_DONOTROUND (1)
            pref = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            # DWMWA_BORDER_COLOR (34) = DWMWA_COLOR_NONE (0xFFFFFFFE)
            none_color = ctypes.c_uint(0xFFFFFFFE)
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(none_color), ctypes.sizeof(none_color))
            self._dwm_applied = True
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self._disable_win11_border()

    def apply_style(
        self,
        palette: Palette,
        rtl: bool,
        position_mode: str = "bottom-center",
        custom_pos: tuple[int, int] | None = None,
    ) -> None:
        self._palette = palette
        self._rtl = rtl
        self._position_mode = position_mode
        self._custom_pos = custom_pos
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
            start_offset = -14 if self._position_mode == "top-center" else 14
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
        x = geo.center().x() - self.width() // 2
        if self._position_mode == "top-center":
            y = geo.top() + 34
        else:
            y = geo.bottom() - self.height() - 34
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

    # Allow dragging pill to reposition cleanly.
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
        p = self._palette
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w, h = self._target_rect_size
        x0 = (self.width() - w) / 2.0 + self._shake_offset
        y0 = (self.height() - h) / 2.0
        radius = min(27.0, h / 2.0)
        rect = QRectF(x0, y0, w, h)

        # Soft layered shadow
        for spread, alpha in ((10, 0.22), (6, 0.32), (3, 0.42)):
            sc = QColor(p.shadow)
            sc.setAlpha(int(p.shadow.alpha() * alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sc)
            painter.drawRoundedRect(
                rect.adjusted(-spread, -spread + 3, spread, spread + 4),
                radius + spread,
                radius + spread,
            )

        # Glass capsule fill
        painter.setBrush(p.pill_bg)
        painter.setPen(QPen(p.pill_border, 1.2))
        painter.drawRoundedRect(rect, radius, radius)

        # Subtle top shimmer border while refining
        if self._state == "refining":
            grad = QLinearGradient(x0, y0, x0 + w, y0)
            pos = (math.sin(self._phase * 0.9) + 1.0) * 0.5
            glow = QColor(p.pill_accent)
            glow.setAlpha(200)
            clear = QColor(p.pill_accent)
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

        # Status text + hint
        if self._rtl:
            text_rect = QRectF(x0 + 22, top_center_y - 14, w - 88, 28)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            text_rect = QRectF(x0 + 64, top_center_y - 14, w - 88, 28)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        painter.setFont(ui_font(10, QFontWeight.DemiBold))
        painter.setPen(p.pill_text)
        label = ("\u202b" + self._status_text + "\u202c") if self._rtl else self._status_text
        painter.drawText(text_rect, align, label)

        # Hint on the opposite edge (compact, subtle)
        if self._hint_text and self._state == "listening" and h == PILL_COMPACT_H:
            painter.setFont(ui_font(8, QFontWeight.Normal))
            painter.setPen(p.pill_muted)
            if self._rtl:
                h_rect = QRectF(x0 + 20, top_center_y - 12, w * 0.44, 24)
                h_align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            else:
                h_rect = QRectF(x0 + w * 0.50, top_center_y - 12, w * 0.44 - 16, 24)
                h_align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(h_rect, h_align, self._hint_text)

        # Live streaming transcript preview
        if self._preview_text and h > PILL_COMPACT_H:
            painter.setFont(ui_font(10, QFontWeight.Normal))
            painter.setPen(p.pill_muted if self._state == "refining" else p.pill_text)
            prev_rect = QRectF(x0 + 22, y0 + 49, w - 44, 30)
            preview = self._preview_text
            if len(preview) > 78:
                preview = "..." + preview[-75:]
            # Auto-detect direction from first strong character
            has_rtl = any("\u0600" <= ch <= "\u06ff" for ch in preview)
            if has_rtl:
                preview = "\u202b" + preview + "\u202c"
            p_align = (
                (Qt.AlignmentFlag.AlignRight if has_rtl else Qt.AlignmentFlag.AlignLeft)
                | Qt.AlignmentFlag.AlignVCenter
            )
            painter.drawText(prev_rect, p_align, preview)

    def _draw_indicator(self, painter: QPainter, x: float, cy: float) -> None:
        p = self._palette
        if self._state in ("listening", "refining"):
            bar_w = 2.6
            gap = 2.4
            max_h = 22.0
            total_w = BAR_COUNT * bar_w + (BAR_COUNT - 1) * gap
            bx = x - 8.0 + (26.0 - total_w) / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            for i, val in enumerate(self._bars):
                bh = max(4.0, val * max_h)
                col = QColor(p.pill_accent)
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
            bg_pen = QPen(p.pill_border, 2.4)
            painter.setPen(bg_pen)
            painter.drawEllipse(QRectF(x, cy - r, r * 2, r * 2))
            arc_pen = QPen(p.pill_warning, 2.4)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            angle = int((-self._phase * 95) % 360) * 16
            painter.drawArc(QRectF(x, cy - r, r * 2, r * 2), angle, 110 * 16)
        elif self._state == "done":
            cx = x + 10.0
            r = 10.0 + math.sin(self._done_progress * math.pi) * 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(p.pill_accent_glow)
            painter.drawEllipse(QRectF(cx - r - 3, cy - r - 3, (r + 3) * 2, (r + 3) * 2))
            painter.setBrush(p.pill_accent)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            pen = QPen(QColor("#081214" if p.is_dark else "#FFFFFF"), 2.1)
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
            col = p.pill_danger if self._state == "error" else p.pill_muted
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))


# Alias for readability without extra imports at call sites.
from PySide6.QtGui import QFont as _QFont  # noqa: E402

QFontWeight = _QFont.Weight
