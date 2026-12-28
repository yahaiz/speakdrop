"""Animated frameless Floating Pill HUD with liquid-glass transitions and zero DWM box shadow."""

from __future__ import annotations

import ctypes
import math

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app.ui.theme import PILL_STYLES, PillStyle, resolve_pill_style, ui_font

PILL_MIN_W = 240
PILL_MAX_W = 540
PILL_COMPACT_H = 52
PILL_EXPANDED_H = 92
BAR_COUNT = 9
PAD_X = 36
PAD_Y = 36


class FloatingPill(QWidget):
    """Minimal floating glass capsule with silky liquid-glass morphing and live audio reactivity."""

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

        # Liquid-glass continuous animation state (NO setWindowOpacity -> NO Windows DWM ghost box)
        self._phase: float = 0.0
        self._opacity: float = 0.0
        self._target_opacity: float = 0.0
        self._offset_y: float = 14.0
        self._target_offset_y: float = 0.0
        self._cur_w: float = float(PILL_MIN_W)
        self._cur_h: float = float(PILL_COMPACT_H)
        self._target_w: float = float(PILL_MIN_W)
        self._target_h: float = float(PILL_COMPACT_H)
        self._target_level: float = 0.0
        self._smooth_level: float = 0.0
        self._bars: list[float] = [0.16] * BAR_COUNT
        self._done_progress: float = 0.0
        self._shake_step: int = 0
        self._shake_offset: float = 0.0
        self._drag_origin: QPoint | None = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)  # ~60fps
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

        self.resize(PILL_MAX_W + PAD_X, PILL_EXPANDED_H + PAD_Y)
        self._dwm_applied = False

    def _disable_win11_border(self) -> None:
        """Eliminate Windows 11 DWM border, rounding, and CS_DROPSHADOW ghost box."""
        if self._dwm_applied:
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi

            # Strip CS_DROPSHADOW (0x00020000) from window class (GCL_STYLE = -26).
            gcl_style = -26
            cs_dropshadow = 0x00020000
            if ctypes.sizeof(ctypes.c_void_p) == 8:
                get_cls = user32.GetClassLongPtrW
                set_cls = user32.SetClassLongPtrW
                get_cls.restype = ctypes.c_ulonglong
                set_cls.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_ulonglong)
            else:
                get_cls = user32.GetClassLongW
                set_cls = user32.SetClassLongW
            style = get_cls(hwnd, gcl_style)
            if style & cs_dropshadow:
                set_cls(hwnd, gcl_style, style & ~cs_dropshadow)

            # Disable DWM non-client rendering, corner rounding, and border color.
            nc_disabled = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(nc_disabled), ctypes.sizeof(nc_disabled))
            no_round = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(no_round), ctypes.sizeof(no_round))
            no_color = ctypes.c_uint(0xFFFFFFFE)
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(no_color), ctypes.sizeof(no_color))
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
        self._recompute_target_size()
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
        self._hint_text = hint_text.strip()
        if preview_text is not None:
            self._preview_text = preview_text.strip()

        if state == "done":
            self._done_progress = 0.0
        if state in ("error", "cancelled"):
            self._shake_step = 10

        self._recompute_target_size()
        self._hide_timer.stop()
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)

        self._target_opacity = 1.0
        self._target_offset_y = 0.0

        if was_hidden:
            self._opacity = 0.0
            self._cur_w = self._target_w * 0.94
            self._cur_h = self._target_h * 0.94
            self._offset_y = -12.0 if self._position_mode.startswith("top-") else 12.0
            self.move(self._anchor_pos())
            self.show()

        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def snap_visible(self) -> None:
        """Immediately settle animations (useful for deterministic screenshot captures)."""
        self._opacity = 1.0
        self._target_opacity = 1.0
        self._offset_y = 0.0
        self._target_offset_y = 0.0
        self._cur_w = self._target_w
        self._cur_h = self._target_h
        self._done_progress = 1.0
        self.show()
        self.repaint()

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._hide_timer.stop()
        self._target_opacity = 0.0
        self._target_offset_y = -8.0 if self._position_mode.startswith("top-") else 8.0
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _measure_status_width(self) -> float:
        fm = QFontMetricsF(ui_font(10, QFont.Weight.DemiBold))
        return float(fm.horizontalAdvance(self._status_text))

    def _measure_hint_width(self) -> float:
        if not self._hint_text or self._state != "listening":
            return 0.0
        fm = QFontMetricsF(ui_font(8, QFont.Weight.Medium))
        return float(fm.horizontalAdvance(self._hint_text)) + 16.0  # chip padding

    def _recompute_target_size(self) -> None:
        has_preview = bool(self._preview_text) and self._state in ("listening", "refining")
        status_w = self._measure_status_width()
        hint_w = self._measure_hint_width()

        # Guaranteed breathing room between icon (waveform is ~43px wide), status label, and optional hint chip.
        content_w = 24.0 + 44.0 + 14.0 + status_w + 22.0
        if hint_w > 0 and not has_preview:
            content_w += 22.0 + hint_w

        if has_preview:
            self._target_w = float(max(PILL_MIN_W, min(PILL_MAX_W, max(440.0, content_w))))
            self._target_h = float(PILL_EXPANDED_H)
        else:
            self._target_w = float(max(PILL_MIN_W, min(PILL_MAX_W, content_w)))
            self._target_h = float(PILL_COMPACT_H)

    def _anchor_pos(self) -> QPoint:
        if self._position_mode == "custom" and self._custom_pos is not None:
            return QPoint(self._custom_pos[0], self._custom_pos[1])
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(400, 700)
        geo = screen.availableGeometry()
        margin = 24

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
        # Calm, liquid-glass damping curves (60fps)
        self._phase += 0.095
        self._opacity += (self._target_opacity - self._opacity) * 0.16
        self._offset_y += (self._target_offset_y - self._offset_y) * 0.16
        self._cur_w += (self._target_w - self._cur_w) * 0.18
        self._cur_h += (self._target_h - self._cur_h) * 0.18

        self._smooth_level += (self._target_level - self._smooth_level) * 0.22
        self._target_level *= 0.90

        for i in range(BAR_COUNT):
            center = (BAR_COUNT - 1) / 2.0
            dist = abs(i - center) / max(1.0, center)
            envelope = 1.0 - 0.50 * dist
            wave = 0.5 + 0.5 * math.sin(self._phase * 1.35 + i * 0.68)
            if self._state == "listening":
                base = 0.18 + 0.09 * wave
                target = base + self._smooth_level * (0.82 * envelope) * (0.55 + 0.45 * wave)
            elif self._state == "refining":
                target = 0.20 + 0.26 * (0.5 + 0.5 * math.sin(self._phase * 1.9 + i * 0.52))
            else:
                target = 0.14
            self._bars[i] += (min(1.0, target) - self._bars[i]) * 0.22

        if self._state == "done" and self._done_progress < 1.0:
            self._done_progress = min(1.0, self._done_progress + 0.055)

        if self._shake_step > 0:
            self._shake_offset = math.sin(self._shake_step * 1.7) * (self._shake_step * 0.55)
            self._shake_step -= 1
        else:
            self._shake_offset = 0.0

        # Hide cleanly once fade-out completes.
        if self._target_opacity <= 0.001 and self._opacity <= 0.015:
            self._opacity = 0.0
            self._state = "hidden"
            self._preview_text = ""
            self._anim_timer.stop()
            self.hide()
            return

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
        if self._opacity <= 0.005:
            return
        s = self._style
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setOpacity(max(0.0, min(1.0, self._opacity)))

        w = self._cur_w
        h = self._cur_h
        x0 = (self.width() - w) / 2.0 + self._shake_offset
        y0 = (self.height() - h) / 2.0 + self._offset_y
        radius = h / 2.0 if s.full_radius and h < 62.0 else min(26.0, h / 2.0)
        rect = QRectF(x0, y0, w, h)

        # Very subtle soft capsule shadow (stays strictly inside widget bounds, no rectangular edge)
        for spread, alpha in ((9, 0.14), (5, 0.24), (2, 0.34)):
            sc = QColor(s.shadow)
            sc.setAlpha(int(s.shadow.alpha() * alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sc)
            painter.drawRoundedRect(
                rect.adjusted(-spread, -spread + 2, spread, spread + 4),
                radius + spread,
                radius + spread,
            )

        # Capsule fill (solid or liquid vertical gradient)
        if s.bg_bottom is not None:
            grad = QLinearGradient(x0, y0, x0, y0 + h)
            grad.setColorAt(0.0, s.bg)
            grad.setColorAt(1.0, s.bg_bottom)
            painter.setBrush(grad)
        else:
            painter.setBrush(s.bg)
        painter.setPen(QPen(s.border, 1.1))
        painter.drawRoundedRect(rect, radius, radius)

        # Liquid-glass top specular highlight
        if s.top_highlight is not None:
            hl_pen = QPen(s.top_highlight, 1.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(hl_pen)
            inset = max(radius, 18.0)
            if w > inset * 2 + 8:
                painter.drawLine(
                    QPoint(int(x0 + inset), int(y0 + 1)),
                    QPoint(int(x0 + w - inset), int(y0 + 1)),
                )

        # Refining liquid shimmer sweep
        if self._state == "refining":
            grad = QLinearGradient(x0, y0, x0 + w, y0)
            pos = (math.sin(self._phase * 0.85) + 1.0) * 0.5
            glow = QColor(s.accent)
            glow.setAlpha(190)
            clear = QColor(s.accent)
            clear.setAlpha(0)
            grad.setColorAt(max(0.0, pos - 0.20), clear)
            grad.setColorAt(pos, glow)
            grad.setColorAt(min(1.0, pos + 0.20), clear)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(grad, 1.6))
            painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), radius, radius)

        # Top row geometry
        is_expanded = h > (PILL_COMPACT_H + 10)
        top_center_y = y0 + (26.0 if is_expanded else h / 2.0)
        icon_x = x0 + (w - 46.0 if self._rtl else 20.0)
        self._draw_indicator(painter, icon_x, top_center_y)

        # Status label (guaranteed gap from indicator and hint chip)
        status_w = self._measure_status_width() + 10.0
        if self._rtl:
            text_rect = QRectF(x0 + w - 74.0 - status_w, top_center_y - 14, status_w, 28)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            text_rect = QRectF(x0 + 62.0, top_center_y - 14, status_w, 28)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        painter.setFont(ui_font(10, QFont.Weight.DemiBold))
        painter.setPen(s.text)
        label = ("\u202b" + self._status_text + "\u202c") if self._rtl else self._status_text
        painter.drawText(text_rect, align, label)

        # Minimal rounded hint chip on the opposite edge (compact listening state only)
        if self._hint_text and self._state == "listening" and not is_expanded:
            hint_w = self._measure_hint_width()
            chip_h = 22.0
            chip_x = x0 + 18.0 if self._rtl else x0 + w - hint_w - 18.0
            chip_rect = QRectF(chip_x, top_center_y - chip_h / 2.0, hint_w, chip_h)

            chip_bg = QColor(s.text)
            chip_bg.setAlpha(18 if s.is_dark else 14)
            chip_border = QColor(s.text)
            chip_border.setAlpha(32 if s.is_dark else 24)
            painter.setBrush(chip_bg)
            painter.setPen(QPen(chip_border, 0.9))
            painter.drawRoundedRect(chip_rect, chip_h / 2.0, chip_h / 2.0)

            painter.setFont(ui_font(8, QFont.Weight.Medium))
            painter.setPen(s.muted)
            hint_str = ("\u202b" + self._hint_text + "\u202c") if self._rtl else self._hint_text
            painter.drawText(chip_rect, Qt.AlignmentFlag.AlignCenter, hint_str)

        # Live streaming transcript preview
        if self._preview_text and is_expanded:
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
            pulse = 1.0 + 0.11 * math.sin(self._phase * 1.0) + self._smooth_level * 0.22
            r = 8.5 * pulse
            painter.setPen(Qt.PenStyle.NoPen)
            glow = QColor(s.orb_glow)
            glow.setAlpha(int(s.orb_glow.alpha() * (0.60 + 0.40 * min(1.0, self._smooth_level + 0.25))))
            painter.setBrush(glow)
            painter.drawEllipse(QRectF(cx - r - 5, cy - r - 5, (r + 5) * 2, (r + 5) * 2))

            grad = QRadialGradient(cx - r * 0.3, cy - r * 0.3, r * 1.35)
            grad.setColorAt(0.0, s.orb_inner)
            grad.setColorAt(1.0, s.orb_outer)
            painter.setBrush(grad)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        elif self._state in ("listening", "refining"):
            bar_w = 2.6
            gap = 2.4
            max_h = 20.0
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
            r = 8.5
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(s.border, 2.2))
            painter.drawEllipse(QRectF(x + 1, cy - r, r * 2, r * 2))
            arc_pen = QPen(s.warning, 2.2)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            angle = int((-self._phase * 95) % 360) * 16
            painter.drawArc(QRectF(x + 1, cy - r, r * 2, r * 2), angle, 110 * 16)
        elif self._state == "done":
            cx = x + 10.0
            r = 9.5 + math.sin(self._done_progress * math.pi) * 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(s.accent_glow)
            painter.drawEllipse(QRectF(cx - r - 3.5, cy - r - 3.5, (r + 3.5) * 2, (r + 3.5) * 2))
            painter.setBrush(s.accent)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            pen = QPen(s.check_fg, 2.1)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            path.moveTo(cx - 4.0, cy + 0.2)
            path.lineTo(cx - 1.0, cy + 3.2)
            path.lineTo(cx + 4.3, cy - 2.9)
            painter.drawPath(path)
        else:  # error / cancelled
            cx = x + 10.0
            col = s.danger if self._state == "error" else s.muted
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(cx - 5.5, cy - 5.5, 11, 11))
