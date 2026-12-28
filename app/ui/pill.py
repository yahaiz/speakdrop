"""Animated frameless Floating Pill HUD with frame-rate-independent spring physics and per-style motion."""

from __future__ import annotations

import ctypes
import math
import time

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
PAD_X = 44
PAD_Y = 44


class _Spring:
    """2nd-order damped harmonic spring for silky, frame-rate-independent motion."""

    __slots__ = ("value", "target", "velocity")

    def __init__(self, initial: float = 0.0) -> None:
        self.value = float(initial)
        self.target = float(initial)
        self.velocity = 0.0

    def snap(self, val: float) -> None:
        self.value = float(val)
        self.target = float(val)
        self.velocity = 0.0

    def step(self, dt: float, stiffness: float, damping: float) -> float:
        force = (self.target - self.value) * stiffness
        drag = max(0.0, 1.0 - damping * dt)
        self.velocity = (self.velocity + force * dt) * drag
        self.value += self.velocity * dt
        return self.value


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


class FloatingPill(QWidget):
    """Minimal floating glass capsule with 6 distinct motion personalities and zero DWM ghost box."""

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
        self._prev_style: PillStyle = PILL_STYLES["obsidian"]
        self._style_mix: float = 1.0

        self._state: str = "hidden"  # hidden, loading, listening, refining, done, cancelled, error
        self._status_text: str = ""
        self._preview_text: str = ""
        self._hint_text: str = ""
        self._rtl: bool = True
        self._position_mode: str = "bottom-center"
        self._custom_pos: tuple[int, int] | None = None

        # Spring-driven continuous state (all opacity inside QPainter -> zero DWM ghost box)
        self._last_tick: float = time.perf_counter()
        self._phase: float = 0.0
        self._opacity: float = 0.0
        self._target_opacity: float = 0.0
        self._scale = _Spring(1.0)
        self._offset_y = _Spring(0.0)
        self._width = _Spring(float(PILL_MIN_W))
        self._height = _Spring(float(PILL_COMPACT_H))
        self._preview_alpha: float = 0.0
        self._done_progress: float = 0.0
        self._halo_progress: float = 0.0
        self._voice_ripple: float = 0.0

        self._target_level: float = 0.0
        self._smooth_level: float = 0.0
        self._bars: list[float] = [0.16] * BAR_COUNT
        self._shake_time: float = 0.0
        self._shake_offset: float = 0.0
        self._drag_origin: QPoint | None = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(12)  # Smooth up to ~83-120fps; physics uses real dt
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

        self.resize(PILL_MAX_W + PAD_X, PILL_EXPANDED_H + PAD_Y)

    def _disable_win11_border(self) -> None:
        """Eliminate Windows 11 DWM border, rounding, and CS_DROPSHADOW ghost box on every show."""
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi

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

            nc_disabled = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 2, ctypes.byref(nc_disabled), ctypes.sizeof(nc_disabled))
            no_round = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(no_round), ctypes.sizeof(no_round))
            no_color = ctypes.c_uint(0xFFFFFFFE)
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(no_color), ctypes.sizeof(no_color))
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
        next_style = resolve_pill_style(style_id)
        if next_style.id != self._style.id:
            if self.isVisible() and self._opacity > 0.05:
                self._prev_style = self._style
                self._style_mix = 0.0
                if not self._anim_timer.isActive():
                    self._last_tick = time.perf_counter()
                    self._anim_timer.start()
            else:
                self._prev_style = next_style
                self._style_mix = 1.0
            self._style = next_style
        self._rtl = rtl
        self._position_mode = position_mode
        self._custom_pos = custom_pos
        if self.isVisible():
            self.move(self._anchor_pos())
        self.update()

    def set_level(self, level: float) -> None:
        clamped = max(0.0, min(1.0, level))
        # Trigger expanding voice ripple on energy peaks for orb styles
        if clamped > 0.42 and clamped > self._target_level + 0.14 and self._voice_ripple <= 0.05:
            self._voice_ripple = 0.01
        self._target_level = clamped

    def set_preview(self, text: str) -> None:
        was_empty = not bool(self._preview_text)
        self._preview_text = text.strip()
        if was_empty and self._preview_text:
            self._preview_alpha = 0.0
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
            had_preview = bool(self._preview_text)
            self._preview_text = preview_text.strip()
            if not had_preview and self._preview_text:
                self._preview_alpha = 0.0

        if state == "done":
            self._done_progress = 0.0
            self._halo_progress = 0.01
        if state in ("error", "cancelled"):
            self._shake_time = 0.36

        self._recompute_target_size()
        self._hide_timer.stop()
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)

        m = self._style.motion
        self._target_opacity = 1.0
        self._scale.target = 1.0
        self._offset_y.target = 0.0

        if was_hidden:
            self._opacity = 0.0
            self._scale.snap(m.entry_scale)
            self._scale.target = 1.0
            dy = -m.entry_offset_y if self._position_mode.startswith("top-") else m.entry_offset_y
            self._offset_y.snap(dy)
            self._offset_y.target = 0.0
            self._width.snap(self._width.target)
            self._height.snap(self._height.target)
            self._last_tick = time.perf_counter()
            self.move(self._anchor_pos())
            self.show()

        if not self._anim_timer.isActive():
            self._last_tick = time.perf_counter()
            self._anim_timer.start()
        self.update()

    def snap_visible(self) -> None:
        """Settle all springs immediately (for deterministic screenshot captures)."""
        self._opacity = 1.0
        self._target_opacity = 1.0
        self._style_mix = 1.0
        self._scale.snap(1.0)
        self._offset_y.snap(0.0)
        self._width.snap(self._width.target)
        self._height.snap(self._height.target)
        self._preview_alpha = 1.0 if self._preview_text else 0.0
        self._done_progress = 1.0
        self._halo_progress = 0.0
        self.show()
        self.repaint()

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._hide_timer.stop()
        m = self._style.motion
        self._target_opacity = 0.0
        self._scale.target = max(0.92, m.entry_scale + 0.04)
        self._offset_y.target = -7.0 if self._position_mode.startswith("top-") else 7.0
        if not self._anim_timer.isActive():
            self._last_tick = time.perf_counter()
            self._anim_timer.start()

    def _measure_status_width(self) -> float:
        fm = QFontMetricsF(ui_font(10, QFont.Weight.DemiBold))
        return float(fm.horizontalAdvance(self._status_text))

    def _measure_hint_width(self) -> float:
        if not self._hint_text or self._state != "listening":
            return 0.0
        fm = QFontMetricsF(ui_font(8, QFont.Weight.Medium))
        return float(fm.horizontalAdvance(self._hint_text)) + 16.0

    def _recompute_target_size(self) -> None:
        has_preview = bool(self._preview_text) and self._state in ("listening", "refining")
        status_w = self._measure_status_width()
        hint_w = self._measure_hint_width()

        content_w = 24.0 + 44.0 + 14.0 + status_w + 22.0
        if hint_w > 0 and not has_preview:
            content_w += 22.0 + hint_w

        if has_preview:
            self._width.target = float(max(PILL_MIN_W, min(PILL_MAX_W, max(440.0, content_w))))
            self._height.target = float(PILL_EXPANDED_H)
        elif self._style.id == "island":
            # Balanced, generous Apple Dynamic Island proportions.
            island_w = 22.0 + 28.0 + 14.0 + status_w + 22.0 + 26.0 + 22.0
            self._width.target = float(max(248.0, min(380.0, island_w)))
            self._height.target = 44.0
        else:
            self._width.target = float(max(PILL_MIN_W, min(PILL_MAX_W, content_w)))
            self._height.target = float(PILL_COMPACT_H)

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
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        m = self._style.motion
        self._phase += dt * m.breath_speed

        # Frame-rate-independent springs
        self._scale.step(dt, m.stiffness, m.damping)
        self._offset_y.step(dt, m.stiffness, m.damping)
        self._width.step(dt, m.stiffness * 0.85, m.damping + 2.0)
        self._height.step(dt, m.stiffness * 0.85, m.damping + 2.0)

        # Opacity fade (relaxed, smooth)
        op_rate = 10.5 if self._target_opacity > self._opacity else m.exit_rate
        self._opacity += (self._target_opacity - self._opacity) * min(1.0, op_rate * dt)

        # Live style cross-fade
        if self._style_mix < 1.0:
            self._style_mix = min(1.0, self._style_mix + dt * 4.5)

        # Smooth preview text fade-in
        target_pa = 1.0 if (self._preview_text and self._state in ("listening", "refining")) else 0.0
        self._preview_alpha += (target_pa - self._preview_alpha) * min(1.0, 9.0 * dt)

        # Audio reactivity
        self._smooth_level += (self._target_level - self._smooth_level) * min(1.0, m.bar_smoothing * dt)
        self._target_level *= math.exp(-5.2 * dt)

        for i in range(BAR_COUNT):
            center = (BAR_COUNT - 1) / 2.0
            dist = abs(i - center) / max(1.0, center)
            envelope = 1.0 - 0.50 * dist
            wave = 0.5 + 0.5 * math.sin(self._phase * 1.35 + i * 0.68)
            if self._state == "listening":
                base = 0.18 + 0.09 * wave
                target = base + self._smooth_level * (0.82 * envelope) * (0.55 + 0.45 * wave)
            elif self._state == "refining":
                target = 0.20 + 0.26 * (0.5 + 0.5 * math.sin(self._phase * 2.1 + i * 0.52))
            else:
                target = 0.14
            self._bars[i] += (min(1.0, target) - self._bars[i]) * min(1.0, 12.0 * dt)

        # Expanding voice peak ripple for orb styles
        if self._voice_ripple > 0.0:
            self._voice_ripple += dt * 1.65
            if self._voice_ripple >= 1.0:
                self._voice_ripple = 0.0

        # Progressive stroke-drawn checkmark + completion halo ripple
        if self._state == "done":
            self._done_progress = min(1.0, self._done_progress + dt * 3.1)
            if self._halo_progress > 0.0:
                self._halo_progress += dt * 1.9
                if self._halo_progress >= 1.0:
                    self._halo_progress = 0.0

        # Damped sinusoidal shake on error / cancel
        if self._shake_time > 0.0:
            self._shake_time = max(0.0, self._shake_time - dt)
            env = self._shake_time / 0.36
            self._shake_offset = math.sin(self._shake_time * 48.0) * 5.0 * env
        else:
            self._shake_offset = 0.0

        # Clean idle pause (0% CPU) once hidden
        if self._target_opacity <= 0.001 and self._opacity <= 0.015:
            self._opacity = 0.0
            self._state = "hidden"
            self._preview_text = ""
            self._preview_alpha = 0.0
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

    def _blended_colors(self) -> dict[str, QColor]:
        t = self._style_mix
        a, b = self._prev_style, self._style
        if t >= 0.999 or a.id == b.id:
            return {
                "bg": b.bg,
                "border": b.border,
                "text": b.text,
                "muted": b.muted,
                "accent": b.accent,
                "accent_glow": b.accent_glow,
                "shadow": b.shadow,
                "check_fg": b.check_fg,
                "danger": b.danger,
                "warning": b.warning,
                "orb_inner": b.orb_inner,
                "orb_outer": b.orb_outer,
                "orb_glow": b.orb_glow,
            }
        return {
            "bg": _lerp_color(a.bg, b.bg, t),
            "border": _lerp_color(a.border, b.border, t),
            "text": _lerp_color(a.text, b.text, t),
            "muted": _lerp_color(a.muted, b.muted, t),
            "accent": _lerp_color(a.accent, b.accent, t),
            "accent_glow": _lerp_color(a.accent_glow, b.accent_glow, t),
            "shadow": _lerp_color(a.shadow, b.shadow, t),
            "check_fg": _lerp_color(a.check_fg, b.check_fg, t),
            "danger": _lerp_color(a.danger, b.danger, t),
            "warning": _lerp_color(a.warning, b.warning, t),
            "orb_inner": _lerp_color(a.orb_inner, b.orb_inner, t),
            "orb_outer": _lerp_color(a.orb_outer, b.orb_outer, t),
            "orb_glow": _lerp_color(a.orb_glow, b.orb_glow, t),
        }

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        if self._opacity <= 0.005:
            return
        s = self._style
        m = s.motion
        c = self._blended_colors()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setOpacity(max(0.0, min(1.0, self._opacity)))

        # Apply subtle center-origin spring scale
        cx_win = self.width() / 2.0 + self._shake_offset
        cy_win = self.height() / 2.0 + self._offset_y.value
        painter.translate(cx_win, cy_win)
        sc = max(0.55, min(1.12, self._scale.value))
        painter.scale(sc, sc)

        w = max(80.0, self._width.value)
        h = max(34.0, self._height.value)
        x0 = -w / 2.0
        y0 = -h / 2.0
        radius = h / 2.0 if s.full_radius and h < 62.0 else (30.0 if s.id == "island" else min(26.0, h / 2.0))
        rect = QRectF(x0, y0, w, h)

        # Shadow removed for crisp, clean edge on all capsules.
        if not s.is_dark:
            # Whisper-soft 1px outer separation only for light pills on bright wallpapers.
            scol = QColor(15, 23, 42, 18)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(scol)
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 2), radius + 1, radius + 1)

        # Capsule fill (solid or vertical metallic gradient)
        if s.bg_bottom is not None and self._style_mix > 0.6:
            grad = QLinearGradient(x0, y0, x0, y0 + h)
            grad.setColorAt(0.0, c["bg"])
            grad.setColorAt(1.0, s.bg_bottom)
            painter.setBrush(grad)
        else:
            painter.setBrush(c["bg"])

        border_col = QColor(c["border"])
        if m.shimmer_mode == "rim" and self._state == "listening":
            rim_boost = int(18 + 20 * (0.5 + 0.5 * math.sin(self._phase * 0.9)))
            border_col.setAlpha(min(255, border_col.alpha() + rim_boost))
        painter.setPen(QPen(border_col, 1.15))
        painter.drawRoundedRect(rect, radius, radius)

        # Top glass/metallic highlight + Titanium specular sheen
        if s.top_highlight is not None:
            inset = max(radius, 18.0)
            if w > inset * 2 + 8:
                if m.shimmer_mode == "specular":
                    pos = (math.sin(self._phase * 0.6) + 1.0) * 0.5
                    sg = QLinearGradient(x0 + inset, y0 + 1, x0 + w - inset, y0 + 1)
                    dim = QColor(s.top_highlight)
                    dim.setAlpha(28)
                    bright = QColor(255, 255, 255, 165)
                    sg.setColorAt(max(0.0, pos - 0.16), dim)
                    sg.setColorAt(pos, bright)
                    sg.setColorAt(min(1.0, pos + 0.16), dim)
                    painter.setPen(QPen(sg, 1.2))
                else:
                    painter.setPen(QPen(s.top_highlight, 1.0))
                painter.drawLine(QPoint(int(x0 + inset), int(y0 + 1)), QPoint(int(x0 + w - inset), int(y0 + 1)))

        # Per-style refining / listening shimmer sweep
        if self._state == "refining" or (self._state == "listening" and m.shimmer_mode == "sweep"):
            grad = QLinearGradient(x0, y0, x0 + w, y0)
            speed = 0.95 if self._state == "refining" else 0.45
            pos = (math.sin(self._phase * speed) + 1.0) * 0.5
            glow = QColor(c["accent"])
            glow.setAlpha(190 if self._state == "refining" else 72)
            clear = QColor(c["accent"])
            clear.setAlpha(0)
            grad.setColorAt(max(0.0, pos - 0.22), clear)
            grad.setColorAt(pos, glow)
            grad.setColorAt(min(1.0, pos + 0.22), clear)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(grad, 1.5))
            painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), radius, radius)

        # Content row geometry (match clearance to the indicator actually drawn in this state)
        is_expanded = h > (PILL_COMPACT_H + 10)
        top_center_y = y0 + (26.0 if is_expanded else h / 2.0)
        is_wide_wave = self._state in ("listening", "refining") and not (
            self._state == "listening" and s.use_orb
        )
        icon_x = x0 + (w - 44.0 if self._rtl else 20.0)
        self._draw_indicator(painter, icon_x, top_center_y, c)

        status_w = self._measure_status_width() + 10.0
        if self._rtl:
            gap_from_edge = 74.0 if is_wide_wave else 56.0
            text_rect = QRectF(x0 + w - gap_from_edge - status_w, top_center_y - 14, status_w, 28)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        else:
            gap_from_edge = 68.0 if is_wide_wave else 52.0
            text_rect = QRectF(x0 + gap_from_edge, top_center_y - 14, status_w, 28)
            align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        painter.setFont(ui_font(10, QFont.Weight.DemiBold))
        painter.setPen(c["text"])
        label = ("\u202b" + self._status_text + "\u202c") if self._rtl else self._status_text
        painter.drawText(text_rect, align, label)

        # Authentic Dynamic Island: crisp, subtle 4-bar equalizer on opposite edge (compact & expanded)
        if s.id == "island" and self._state == "listening":
            mbw, mgap = 2.4, 3.0
            mx = x0 + 22.0 if self._rtl else x0 + w - (4 * mbw + 3 * mgap) - 22.0
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(4):
                val = self._bars[i + 2]
                bh = max(4.0, val * 14.0)
                bar_col = QColor(103, 232, 249) if i % 2 == 0 else QColor(167, 139, 250)
                bar_col.setAlpha(210)
                painter.setBrush(bar_col)
                painter.drawRoundedRect(
                    QRectF(mx + i * (mbw + mgap), top_center_y - bh / 2.0, mbw, bh),
                    mbw / 2.0,
                    mbw / 2.0,
                )
        elif self._hint_text and self._state == "listening" and not is_expanded:
            hint_w = self._measure_hint_width()
            chip_h = 22.0
            chip_x = x0 + 18.0 if self._rtl else x0 + w - hint_w - 18.0
            chip_rect = QRectF(chip_x, top_center_y - chip_h / 2.0, hint_w, chip_h)

            chip_bg = QColor(c["text"])
            chip_bg.setAlpha(18 if s.is_dark else 14)
            chip_border = QColor(c["text"])
            chip_border.setAlpha(32 if s.is_dark else 24)
            painter.setBrush(chip_bg)
            painter.setPen(QPen(chip_border, 0.9))
            painter.drawRoundedRect(chip_rect, chip_h / 2.0, chip_h / 2.0)

            painter.setFont(ui_font(8, QFont.Weight.Medium))
            painter.setPen(c["muted"])
            hint_str = ("\u202b" + self._hint_text + "\u202c") if self._rtl else self._hint_text
            painter.drawText(chip_rect, Qt.AlignmentFlag.AlignCenter, hint_str)

        # Smooth fading/sliding live transcript preview
        if self._preview_text and is_expanded and self._preview_alpha > 0.02:
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._opacity * self._preview_alpha)))
            slide_y = (1.0 - self._preview_alpha) * 5.0
            painter.setFont(ui_font(10, QFont.Weight.Normal))
            painter.setPen(c["muted"] if self._state == "refining" else c["text"])
            prev_rect = QRectF(x0 + 22, y0 + 49 + slide_y, w - 44, 30)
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
            painter.restore()

    def _draw_indicator(self, painter: QPainter, x: float, cy: float, c: dict[str, QColor]) -> None:
        s = self._style
        if self._state == "listening" and s.use_orb:
            cx = x + 10.0
            pulse = 1.0 + 0.12 * math.sin(self._phase * 1.1) + self._smooth_level * 0.24
            r = 8.5 * pulse

            # Expanding voice-peak ripple ring
            if self._voice_ripple > 0.0:
                rr = r + 3.0 + self._voice_ripple * 11.0
                rp_col = QColor(c["orb_outer"])
                rp_col.setAlpha(int((1.0 - self._voice_ripple) * 140))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(rp_col, 1.4))
                painter.drawEllipse(QRectF(cx - rr, cy - rr, rr * 2, rr * 2))

            # Soft outer glow
            painter.setPen(Qt.PenStyle.NoPen)
            glow = QColor(c["orb_glow"])
            glow.setAlpha(int(c["orb_glow"].alpha() * (0.58 + 0.42 * min(1.0, self._smooth_level + 0.28))))
            painter.setBrush(glow)
            painter.drawEllipse(QRectF(cx - r - 5, cy - r - 5, (r + 5) * 2, (r + 5) * 2))

            # Main orb with gently orbiting highlight center
            ox = cx + math.cos(self._phase * 0.9) * r * 0.28
            oy = cy + math.sin(self._phase * 0.9) * r * 0.28
            grad = QRadialGradient(ox, oy, r * 1.35)
            grad.setColorAt(0.0, c["orb_inner"])
            grad.setColorAt(1.0, c["orb_outer"])
            painter.setBrush(grad)
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        elif self._state in ("listening", "refining"):
            bar_w = 2.6
            gap = 2.4
            max_h = 20.0
            total_w = BAR_COUNT * bar_w + (BAR_COUNT - 1) * gap
            # Center cleanly relative to the capsule edge (never overlap text or border).
            icon_center_x = x + 3.0 if self._rtl else x + 19.0
            bx = icon_center_x - total_w / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            for i, val in enumerate(self._bars):
                bh = max(4.0, val * max_h)
                col = QColor(c["accent"])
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
            painter.setPen(QPen(c["border"], 2.2))
            painter.drawEllipse(QRectF(x + 1, cy - r, r * 2, r * 2))
            arc_pen = QPen(c["warning"], 2.2)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            angle = int((-self._phase * 115) % 360) * 16
            painter.drawArc(QRectF(x + 1, cy - r, r * 2, r * 2), angle, 110 * 16)
        elif self._state == "done":
            cx = x + 10.0
            p = max(0.0, min(1.0, self._done_progress))
            r = 9.5 + math.sin(p * math.pi) * 1.8

            # Expanding completion halo ripple
            if self._halo_progress > 0.0:
                hr = r + 2.0 + self._halo_progress * 13.0
                hc = QColor(c["accent"])
                hc.setAlpha(int((1.0 - self._halo_progress) * 120))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(hc, 1.5))
                painter.drawEllipse(QRectF(cx - hr, cy - hr, hr * 2, hr * 2))

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(c["accent_glow"])
            painter.drawEllipse(QRectF(cx - r - 3.5, cy - r - 3.5, (r + 3.5) * 2, (r + 3.5) * 2))
            painter.setBrush(c["accent"])
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

            # Progressive stroke-drawn checkmark (two segments: 0..0.42 and 0.42..1.0)
            pen = QPen(c["check_fg"], 2.1)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            p0 = (cx - 4.0, cy + 0.2)
            p1 = (cx - 1.0, cy + 3.2)
            p2 = (cx + 4.3, cy - 2.9)
            path = QPainterPath()
            path.moveTo(*p0)
            if p <= 0.42:
                k = p / 0.42
                path.lineTo(p0[0] + (p1[0] - p0[0]) * k, p0[1] + (p1[1] - p0[1]) * k)
            else:
                path.lineTo(*p1)
                k = (p - 0.42) / 0.58
                path.lineTo(p1[0] + (p2[0] - p1[0]) * k, p1[1] + (p2[1] - p1[1]) * k)
            painter.drawPath(path)
        else:  # error / cancelled
            cx = x + 10.0
            col = c["danger"] if self._state == "error" else c["muted"]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(col)
            painter.drawEllipse(QRectF(cx - 5.5, cy - 5.5, 11, 11))
