"""Animated frameless Floating Pill HUD with 6 skins × 5 motions × 6 transitions (incl. Edge Droplet)."""

from __future__ import annotations

import ctypes
import math
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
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

from app.ui.theme import (
    PILL_MOTIONS,
    PILL_STYLES,
    PILL_TRANSITIONS,
    PillStyle,
    resolve_pill_motion,
    resolve_pill_style,
    resolve_pill_transition,
    ui_font,
)

PILL_MIN_W = 240
PILL_MAX_W = 540
PILL_COMPACT_H = 50
PILL_EXPANDED_H = 92
SIDE_PILL_W = 48
SIDE_PILL_H = 168
BAR_COUNT = 9
PAD_X = 64
PAD_Y = 64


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

    def set_start(self, val: float) -> None:
        """Set starting value/velocity without overwriting target (for animated unfurl)."""
        self.value = float(val)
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


_KAPPA = 0.5522847  # Exact cubic Bézier circular-arc control factor


def _edge_droplet_path(cx: float, base_y: float, w: float, h: float, ear: float, on_top: bool) -> QPainterPath:
    """Build a bezel-fused droplet with constant-radius circular corners & straight flanks at ANY height."""
    hw = max(14.0, w / 2.0)
    h = max(3.0, h)
    sgn = 1.0 if on_top else -1.0
    # Smoothly scale corner radius & shoulder fillet so expanded droplets stay ultra-rounded
    # and compact/animating heights never collide or pinch
    r = min(42.0, hw * 0.48, h * 0.56)
    e = min(ear, 26.0, max(0.0, h - r))
    kr = r * _KAPPA

    path = QPainterPath()
    path.moveTo(cx - hw - e, base_y)
    # Left concave meniscus fillet (ends vertically at flank)
    if e > 0.5:
        path.cubicTo(
            cx - hw - e * (1.0 - _KAPPA), base_y,
            cx - hw, base_y + sgn * e * (1.0 - _KAPPA),
            cx - hw, base_y + sgn * e,
        )
    else:
        path.lineTo(cx - hw, base_y)

    # Straight parallel left flank
    flank_end = base_y + sgn * max(e, h - r)
    path.lineTo(cx - hw, flank_end)

    # Exact circular outer-left corner
    outer_y = base_y + sgn * h
    path.cubicTo(
        cx - hw, flank_end + sgn * kr,
        cx - hw + r - kr, outer_y,
        cx - hw + r, outer_y,
    )
    # Straight outer face
    path.lineTo(cx + hw - r, outer_y)
    # Exact circular outer-right corner
    path.cubicTo(
        cx + hw - r + kr, outer_y,
        cx + hw, flank_end + sgn * kr,
        cx + hw, flank_end,
    )
    # Straight parallel right flank
    path.lineTo(cx + hw, base_y + sgn * e)
    # Right concave meniscus fillet back into monitor bezel
    if e > 0.5:
        path.cubicTo(
            cx + hw, base_y + sgn * e * (1.0 - _KAPPA),
            cx + hw + e * (1.0 - _KAPPA), base_y,
            cx + hw + e, base_y,
        )
    else:
        path.lineTo(cx + hw, base_y)
    path.closeSubpath()
    return path


def _edge_side_droplet_path(base_x: float, cy: float, w: float, h: float, ear: float, on_left: bool) -> QPainterPath:
    """Build a side-edge droplet with constant-radius circular corners & straight flanks at ANY width."""
    hh = max(14.0, h / 2.0)
    w = max(3.0, w)
    sgn = 1.0 if on_left else -1.0
    r = min(38.0, hh * 0.82, w * 0.56)
    e = min(ear, 26.0, max(0.0, w - r))
    kr = r * _KAPPA
    tip_x = base_x + sgn * w
    neck_x = base_x + sgn * e
    flank_end_x = base_x + sgn * max(e, w - r)

    path = QPainterPath()
    path.moveTo(base_x, cy - hh - e)
    if e > 0.5:
        path.cubicTo(
            base_x, cy - hh - e * (1.0 - _KAPPA),
            base_x + sgn * e * (1.0 - _KAPPA), cy - hh,
            neck_x, cy - hh,
        )
    else:
        path.lineTo(base_x, cy - hh)

    path.lineTo(flank_end_x, cy - hh)
    path.cubicTo(
        flank_end_x + sgn * kr, cy - hh,
        tip_x, cy - hh + r - kr,
        tip_x, cy - hh + r,
    )
    path.lineTo(tip_x, cy + hh - r)
    path.cubicTo(
        tip_x, cy + hh - r + kr,
        flank_end_x + sgn * kr, cy + hh,
        flank_end_x, cy + hh,
    )
    path.lineTo(neck_x, cy + hh)
    if e > 0.5:
        path.cubicTo(
            base_x + sgn * e * (1.0 - _KAPPA), cy + hh,
            base_x, cy + hh + e * (1.0 - _KAPPA),
            base_x, cy + hh + e,
        )
    else:
        path.lineTo(base_x, cy + hh)
    path.closeSubpath()
    return path


class FloatingPill(QWidget):
    """Minimal floating glass capsule with 6 skins × 5 motions × 6 choreographed transitions."""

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
        self._motion: str = "bloom"
        self._transition: str = "droplet"
        self._edge_attach: bool = False
        self._respect_taskbar: bool = True

        self._state: str = "hidden"
        self._prev_state: str = "hidden"
        self._status_text: str = ""
        self._old_label: str = ""
        self._text_prog: float = 1.0
        self._preview_text: str = ""
        self._hint_text: str = ""
        self._route_badge: str = ""
        self._rtl: bool = True
        self._position_mode: str = "bottom-center"
        self._custom_pos: tuple[int, int] | None = None

        # Choreographed 3-layer transition state
        self._last_tick: float = time.perf_counter()
        self._phase: float = 0.0
        self._beam_angle: float = 0.0
        self._shell_a: float = 0.0
        self._icon_a: float = 0.0
        self._text_a: float = 0.0
        self._enter_t: float = 10.0
        self._exit_t: float = 0.0
        self._exiting: bool = False
        self._wash_p: float = 1.0
        self._pulse_p: float = 0.0
        self._icon_scale = _Spring(1.0)
        self._cur_accent = QColor(self._style.accent)

        self._sx = _Spring(1.0)
        self._sy = _Spring(1.0)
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
        self._bar_vel: list[float] = [0.0] * BAR_COUNT
        self._peaks: list[float] = [0.18] * BAR_COUNT
        self._shake_time: float = 0.0
        self._shake_offset: float = 0.0
        self._drag_origin: QPoint | None = None

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(12)  # Up to ~83-120fps; physics uses real dt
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
        motion_mode: str = "bloom",
        transition_mode: str = "droplet",
        edge_attach: bool = False,
        respect_taskbar: bool = True,
    ) -> None:
        next_style = resolve_pill_style(style_id)
        if next_style.id != self._style.id:
            if self.isVisible() and self._shell_a > 0.05:
                self._prev_style = self._style
                self._style_mix = 0.0
                if not self._anim_timer.isActive():
                    self._last_tick = time.perf_counter()
                    self._anim_timer.start()
            else:
                self._prev_style = next_style
                self._style_mix = 1.0
            self._style = next_style
        self._motion = resolve_pill_motion(motion_mode)
        self._transition = resolve_pill_transition(transition_mode)
        self._edge_attach = bool(edge_attach)
        self._respect_taskbar = bool(respect_taskbar)
        self._rtl = rtl
        self._position_mode = position_mode
        self._custom_pos = custom_pos
        self._ensure_window_size()
        if self.isVisible():
            self.move(self._anchor_pos())
        self.update()

    def _is_vertical_edge(self) -> bool:
        return self._edge_attach and self._position_mode in ("middle-left", "middle-right")

    def _ensure_window_size(self) -> None:
        if self._is_vertical_edge():
            self.resize(PILL_MAX_W + PAD_X, max(SIDE_PILL_H + 56, PILL_EXPANDED_H) + PAD_Y)
        else:
            self.resize(PILL_MAX_W + PAD_X, PILL_EXPANDED_H + PAD_Y)

    def set_level(self, level: float) -> None:
        clamped = max(0.0, min(1.0, level))
        if clamped > 0.44 and clamped > self._target_level + 0.14 and self._voice_ripple <= 0.05:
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
        route_badge: str = "",
    ) -> None:
        was_hidden = not self.isVisible() or self._state == "hidden" or self._exiting
        re_interrupted = self._exiting and self.isVisible() and self._shell_a > 0.08
        self._prev_state = self._state
        self._state = state
        self._exiting = False
        self._exit_t = 0.0

        if status_text != self._status_text and not was_hidden:
            self._old_label = self._status_text
            self._text_prog = 0.0
            self._wash_p = 0.0
            self._pulse_p = 0.01
            if self._transition in ("droplet",) or self._edge_attach:
                self._icon_scale.set_start(0.24)
            elif self._transition == "carry":
                self._icon_scale.set_start(0.68)
                self._sx.velocity += 0.55
            elif self._transition == "focus":
                self._icon_scale.set_start(0.84)
        self._status_text = status_text
        self._hint_text = hint_text.strip()
        self._route_badge = route_badge.strip()

        if preview_text is not None:
            had_preview = bool(self._preview_text)
            self._preview_text = preview_text.strip()
            if not had_preview and self._preview_text:
                self._preview_alpha = 0.0

        if state == "done":
            self._done_progress = 0.0
            self._halo_progress = 0.01
            self._pulse_p = 0.01
        if state in ("error", "cancelled"):
            self._shake_time = 0.36

        self._recompute_target_size()
        if self.isVisible() and not self._exiting and self._position_mode != "custom":
            self.move(self._anchor_pos())
        self._hide_timer.stop()
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)

        self._sx.target = 1.0
        self._sy.target = 1.0
        self._offset_y.target = 0.0
        self._icon_scale.target = 1.0

        is_top = self._position_mode.startswith("top-")
        sgn = -1.0 if is_top else 1.0

        if was_hidden and not re_interrupted:
            self._enter_t = 0.001
            self._shell_a = 0.0
            self._icon_a = 0.0
            self._text_a = 0.0
            self._old_label = ""
            self._text_prog = 0.0
            self._pulse_p = 0.01
            self._cur_accent = self._target_accent_color()

            tr = self._transition
            is_side_edge = self._position_mode in ("middle-left", "middle-right")
            if self._edge_attach:
                if is_side_edge:
                    # Starts as a slim vertical meniscus clinging to left/right edge
                    self._width.set_start(5.0)
                    self._height.set_start(64.0)
                else:
                    # Starts as a tiny living meniscus bulge clinging to top/bottom edge
                    self._width.set_start(64.0)
                    self._height.set_start(6.0)
                self._sx.set_start(1.0)
                self._sy.set_start(1.0)
                self._offset_y.set_start(0.0)
                self._icon_scale.set_start(0.35)
            elif tr == "silk":
                self._width.set_start(max(190.0, self._width.target * 0.90))
                self._height.set_start(self._height.target)
                self._sx.set_start(0.94)
                self._sy.set_start(0.94)
                self._offset_y.set_start(22.0 * sgn)
            elif tr == "droplet":
                self._width.set_start(42.0)
                self._height.set_start(42.0)
                self._sx.set_start(0.72)
                self._sy.set_start(1.24)
                self._offset_y.set_start(18.0 * sgn)
                self._icon_scale.set_start(0.30)
            elif tr == "shutter":
                self._width.set_start(18.0)
                self._height.set_start(40.0)
                self._sx.set_start(1.0)
                self._sy.set_start(0.88)
                self._offset_y.set_start(0.0)
            elif tr == "carry":
                self._width.set_start(max(130.0, self._width.target * 0.58))
                self._height.set_start(40.0)
                self._sx.set_start(0.96)
                self._sy.set_start(0.82)
                self._offset_y.set_start(24.0 * sgn)
            else:  # focus
                self._width.set_start(self._width.target)
                self._height.set_start(self._height.target)
                self._sx.set_start(1.10)
                self._sy.set_start(1.10)
                self._offset_y.set_start(0.0)

            self._last_tick = time.perf_counter()
            self.move(self._anchor_pos())
            self.show()
        elif re_interrupted:
            # Smooth rapid-interrupt continuation from live physics velocity
            self._enter_t = 0.08
            self.move(self._anchor_pos())
        elif self._prev_state != state:
            if state == "done":
                self._sx.velocity += 1.25
                self._sy.velocity += 0.85
            elif state == "translating":
                self._sx.velocity += 0.80

        if not self._anim_timer.isActive():
            self._last_tick = time.perf_counter()
            self._anim_timer.start()
        self.update()

    def snap_visible(self) -> None:
        """Settle all springs and transition layers immediately (for deterministic screenshots)."""
        self._exiting = False
        self._enter_t = 10.0
        self._exit_t = 0.0
        self._shell_a = 1.0
        self._icon_a = 1.0
        self._text_a = 1.0
        self._text_prog = 1.0
        self._old_label = ""
        self._style_mix = 1.0
        self._sx.snap(1.0)
        self._sy.snap(1.0)
        self._icon_scale.snap(1.0)
        self._offset_y.snap(0.0)
        self._width.snap(self._width.target)
        self._height.snap(self._height.target)
        self._preview_alpha = 1.0 if self._preview_text else 0.0
        self._done_progress = 1.0
        self._halo_progress = 0.0
        self._wash_p = 1.0
        self._pulse_p = 0.0
        self._cur_accent = self._target_accent_color()
        self.move(self._anchor_pos())
        self.show()
        self.repaint()

    def fade_out(self) -> None:
        if not self.isVisible() or self._exiting:
            return
        self._hide_timer.stop()
        self._exiting = True
        self._exit_t = 0.001
        tr = self._transition
        is_top = self._position_mode.startswith("top-")
        sgn = -1.0 if is_top else 1.0

        if self._edge_attach:
            if self._position_mode in ("middle-left", "middle-right"):
                self._width.target = 3.0
                self._height.target = 58.0
            else:
                self._width.target = 54.0
                self._height.target = 3.0
        elif tr == "silk":
            self._offset_y.target = -15.0 * sgn
            self._sx.target = 0.96
            self._sy.target = 0.96
        elif tr == "droplet":
            self._width.target = 44.0
            self._height.target = 44.0
            self._offset_y.target = 12.0 * sgn
            self._sx.target = 0.72
            self._sy.target = 0.72
        elif tr == "shutter":
            self._width.target = 14.0
            self._height.target = 40.0
            self._sy.target = 0.85
        elif tr == "carry":
            self._offset_y.target = 24.0 * sgn
            self._sy.target = 0.70
            self._sx.target = 0.92
        else:  # focus
            self._sx.target = 0.94
            self._sy.target = 0.94
            self._offset_y.target = 0.0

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
        return float(fm.horizontalAdvance(self._hint_text)) + 18.0

    def _recompute_target_size(self) -> None:
        has_preview = bool(self._preview_text) and self._state in ("listening", "refining")
        status_w = self._measure_status_width()
        hint_w = self._measure_hint_width()

        # Sleek vertical side-edge droplet (middle-left / middle-right with edge_attach)
        if self._is_vertical_edge() and not has_preview:
            self._width.target = float(SIDE_PILL_W)
            self._height.target = float(SIDE_PILL_H if self._state in ("listening", "refining", "translating") else 108.0)
            return

        if self._motion == "morph" and self._state == "done":
            self._width.target = float(max(168.0, min(280.0, 58.0 + status_w + 26.0)))
            self._height.target = 44.0
            return

        content_w = 24.0 + 44.0 + 16.0 + status_w + 24.0
        if self._state == "translating" and self._route_badge:
            content_w += 84.0
        elif self._motion in ("bloom", "morph") and self._state == "listening" and not has_preview:
            content_w += 42.0
        elif hint_w > 0 and not has_preview and self._motion != "aurora":
            content_w += 20.0 + hint_w

        if self._motion == "eq" and self._state in ("listening", "refining"):
            content_w += 18.0

        if has_preview:
            self._width.target = float(max(PILL_MIN_W, min(PILL_MAX_W, max(440.0, content_w))))
            self._height.target = float(PILL_EXPANDED_H)
        elif self._edge_attach:
            self._width.target = float(max(256.0, min(430.0, content_w + 18.0)))
            self._height.target = 48.0
        elif self._style.id == "island":
            self._width.target = float(max(248.0, min(400.0, content_w)))
            self._height.target = 46.0
        else:
            self._width.target = float(max(PILL_MIN_W, min(PILL_MAX_W, content_w)))
            self._height.target = float(PILL_COMPACT_H)

    def _anchor_pos(self) -> QPoint:
        if self._position_mode == "custom" and self._custom_pos is not None:
            return QPoint(self._custom_pos[0], self._custom_pos[1])
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(400, 700)
        # Respect taskbar on any side (bottom, top, left, right) OR span full monitor geometry
        geo = screen.availableGeometry() if self._respect_taskbar else screen.geometry()
        # Pin the window directly to the chosen screen edge/corner so dynamic resizing in paintEvent()
        # ALWAYS expands INWARD toward the screen center — zero window jumping and zero edge overflow!
        if self._position_mode.endswith("-left"):
            x = geo.left()
        elif self._position_mode.endswith("-right"):
            x = geo.right() - self.width() + 1
        else:
            x = geo.center().x() - self.width() // 2

        if self._position_mode.startswith("top-"):
            y = geo.top()
        elif self._position_mode.startswith("middle-"):
            y = geo.center().y() - self.height() // 2
        else:
            y = geo.bottom() - self.height() + 1
        return QPoint(x, y)

    def _blended_colors(self) -> dict[str, QColor]:
        t = self._style_mix
        a, b = self._prev_style, self._style
        keys = (
            "bg", "border", "text", "muted", "accent", "accent_glow",
            "shadow", "check_fg", "danger", "warning", "orb_inner", "orb_outer", "orb_glow",
        )
        if t >= 0.999 or a.id == b.id:
            return {k: QColor(getattr(b, k)) for k in keys}
        return {k: _lerp_color(getattr(a, k), getattr(b, k), t) for k in keys}

    def _target_accent_color(self) -> QColor:
        if self._state == "loading":
            return QColor(self._style.warning)
        if self._state == "error":
            return QColor(self._style.danger)
        if self._state == "translating":
            return QColor(56, 189, 248)
        if self._state == "refining":
            return QColor(167, 139, 250)
        if self._state == "done":
            return QColor(16, 185, 129)
        return QColor(self._style.accent)

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        tr_cfg = PILL_TRANSITIONS.get(self._transition, PILL_TRANSITIONS["droplet"])
        mot_cfg = PILL_MOTIONS.get(self._motion, PILL_MOTIONS["bloom"])
        k, d = float(tr_cfg["k"]), float(tr_cfg["d"])
        wk, wd = float(tr_cfg["wk"]), float(tr_cfg["wd"])
        col_rate = float(tr_cfg["col_rate"])
        bar_smooth = float(mot_cfg["smooth"])

        speed = 3.8 if self._state in ("refining", "translating") else 2.8
        self._phase += dt * speed
        beam_speed = (
            3.2 if self._state == "refining"
            else 2.4 if self._state == "translating"
            else 5.0 if self._state == "done"
            else 1.0 + self._smooth_level * 1.8
        )
        self._beam_angle = (self._beam_angle + dt * beam_speed * 57.2958) % 360.0

        self._width.step(dt, wk, wd)
        self._height.step(dt, k, d)
        self._sx.step(dt, k, d)
        self._sy.step(dt, k, d)
        self._offset_y.step(dt, k, d)
        self._icon_scale.step(dt, 310.0, 17.0)

        # Choreographed 3-layer Enter / Exit timelines
        if self._exiting:
            self._exit_t += dt
            et = self._exit_t
            if self._transition == "droplet" or self._edge_attach:
                # Text vanishes FIRST, then shell collapses into droplet / monitor bezel
                self._text_a = max(0.0, min(1.0, 1.0 - et / 0.085))
                self._icon_a = max(0.0, min(1.0, 1.0 - (et - 0.12) / 0.11))
                self._shell_a = max(0.0, min(1.0, 1.0 - (et - 0.16) / 0.18))
            elif self._transition == "shutter":
                self._text_a = max(0.0, min(1.0, 1.0 - et / 0.08))
                self._icon_a = max(0.0, min(1.0, 1.0 - et / 0.10))
                self._shell_a = max(0.0, min(1.0, 1.0 - (et - 0.06) / 0.14))
            else:
                self._text_a = max(0.0, min(1.0, 1.0 - et / 0.15))
                self._icon_a = max(0.0, min(1.0, 1.0 - et / 0.18))
                self._shell_a = max(0.0, min(1.0, 1.0 - et / 0.25))
        else:
            self._enter_t += dt
            e = self._enter_t
            if self._transition == "silk":
                self._shell_a = max(0.0, min(1.0, e / 0.18))
                self._icon_a = max(0.0, min(1.0, (e - 0.06) / 0.18))
                self._text_a = max(0.0, min(1.0, (e - 0.12) / 0.22))
            elif self._transition == "droplet" or self._edge_attach:
                self._shell_a = max(0.0, min(1.0, e / 0.09))
                self._icon_a = max(0.0, min(1.0, (e - 0.03) / 0.12))
                self._text_a = max(0.0, min(1.0, (e - 0.12) / 0.14))
            elif self._transition == "shutter":
                self._shell_a = max(0.0, min(1.0, e / 0.08))
                self._icon_a = max(0.0, min(1.0, (e - 0.05) / 0.10))
                self._text_a = max(0.0, min(1.0, (e - 0.08) / 0.12))
            else:
                self._shell_a = max(0.0, min(1.0, e / 0.16))
                self._icon_a = max(0.0, min(1.0, (e - 0.04) / 0.16))
                self._text_a = max(0.0, min(1.0, (e - 0.09) / 0.18))

        mp_rate = 5.6 if self._transition == "shutter" else 3.2 if self._transition == "silk" else 4.4
        self._text_prog = min(1.0, self._text_prog + dt * mp_rate)
        self._wash_p = min(1.0, self._wash_p + dt * 2.8)
        if self._pulse_p > 0.0:
            self._pulse_p += dt * (1.9 if self._transition == "focus" else 2.2)
            if self._pulse_p >= 1.0:
                self._pulse_p = 0.0

        # Smooth continuous RGB color interpolation
        self._cur_accent = _lerp_color(self._cur_accent, self._target_accent_color(), min(1.0, col_rate * dt))

        if self._style_mix < 1.0:
            self._style_mix = min(1.0, self._style_mix + dt * 4.5)

        target_pa = 1.0 if (self._preview_text and self._state in ("listening", "refining")) else 0.0
        self._preview_alpha += (target_pa - self._preview_alpha) * min(1.0, 9.0 * dt)

        # Audio reactivity + per-bar spring + peak-hold physics
        self._smooth_level += (self._target_level - self._smooth_level) * min(1.0, bar_smooth * dt)
        self._target_level *= math.exp(-5.2 * dt)

        bk = 420.0 if self._motion == "eq" else 250.0
        bd = 21.0 if self._motion == "eq" else 17.0
        for i in range(BAR_COUNT):
            dist = abs(i - 4.0) / 4.0
            env = 1.0 - 0.48 * dist
            wave = 0.5 + 0.5 * math.sin(self._phase * 1.55 + i * 0.72)
            if self._state == "listening":
                target = 0.16 + 0.09 * wave + self._smooth_level * 0.84 * env * (0.45 + 0.55 * wave)
            elif self._state == "refining":
                target = 0.18 + 0.36 * (0.5 + 0.5 * math.sin(self._phase * 2.3 - i * 0.55))
            elif self._state == "translating":
                target = 0.18 + 0.32 * (0.5 + 0.5 * math.sin(self._phase * 2.1 + i * 0.70))
            else:
                target = 0.13
            target = max(0.1, min(1.0, target))
            drag = max(0.0, 1.0 - bd * dt)
            self._bar_vel[i] = (self._bar_vel[i] + (target - self._bars[i]) * bk * dt) * drag
            self._bars[i] = max(0.08, min(1.0, self._bars[i] + self._bar_vel[i] * dt))
            if self._bars[i] >= self._peaks[i]:
                self._peaks[i] = self._bars[i]
            else:
                self._peaks[i] = max(self._bars[i], self._peaks[i] - dt * 0.65)

        if self._voice_ripple > 0.0:
            self._voice_ripple += dt * 1.48
            if self._voice_ripple >= 1.0:
                self._voice_ripple = 0.0

        if self._state == "done":
            self._done_progress = min(1.0, self._done_progress + dt * 2.8)
            if self._halo_progress > 0.0:
                self._halo_progress += dt * 1.65
                if self._halo_progress >= 1.0:
                    self._halo_progress = 0.0

        if self._shake_time > 0.0:
            self._shake_time = max(0.0, self._shake_time - dt)
            self._shake_offset = math.sin(self._shake_time * 46.0) * 5.2 * (self._shake_time / 0.36)
        else:
            self._shake_offset = 0.0

        if self._exiting and self._shell_a <= 0.015:
            self._shell_a = 0.0
            self._exiting = False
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
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if self._drag_origin is not None:
            self._drag_origin = None
            self._position_mode = "custom"
            self._custom_pos = (self.x(), self.y())
            self.position_changed.emit(self.x(), self.y())
            event.accept()

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        if self._shell_a <= 0.008:
            return
        s = self._style
        c = self._blended_colors()
        acc = QColor(self._cur_accent)
        acc2 = QColor(167, 139, 250) if s.is_dark else QColor(14, 165, 233)
        is_edge = self._edge_attach
        on_top = self._position_mode.startswith("top-")

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setOpacity(max(0.0, min(1.0, self._shell_a)))

        if is_edge:
            # Rock-steady bezel attachment (no idle breathing wobble; reacts gently only to real voice energy)
            is_side = self._position_mode in ("middle-left", "middle-right")
            voice_h = (self._smooth_level * 3.5) if (not self._exiting and self._state == "listening") else 0.0
            voice_w = (self._smooth_level * 5.5) if (not self._exiting and self._state == "listening") else 0.0
            ear = 24.0 + self._smooth_level * 5.0

            if is_side:
                on_left = self._position_mode == "middle-left"
                w = max(4.0, self._width.value + voice_w)
                h = max(34.0, self._height.value + voice_h)
                cy_content = self.height() / 2.0 + self._offset_y.value
                base_x = -1.0 if on_left else float(self.width()) + 1.0
                shape_path = _edge_side_droplet_path(base_x, cy_content, w, h, ear, on_left)
                x0 = base_x if on_left else base_x - w
                y0 = cy_content - h / 2.0
                cx_win = x0 + w / 2.0
                if (self._transition == "focus" or self._state == "done") and self._pulse_p > 0.0:
                    pr = self._pulse_p
                    gp = _edge_side_droplet_path(base_x, cy_content, w + pr * 12.0, h + pr * 16.0, ear + pr * 5.0, on_left)
                    pc = QColor(acc)
                    pc.setAlpha(int((1.0 - pr) * 110))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(pc, 1.8))
                    painter.drawPath(gp)
            else:
                w = max(44.0, self._width.value + voice_w)
                h = max(3.0, self._height.value + voice_h)
                # Anchor horizontally so corner edge droplets grow INWARD (never clip off left/right screen edge!)
                if self._position_mode.endswith("-left"):
                    cx_win = ear + 10.0 + w / 2.0 + self._shake_offset
                elif self._position_mode.endswith("-right"):
                    cx_win = float(self.width()) - ear - 10.0 - w / 2.0 + self._shake_offset
                else:
                    cx_win = self.width() / 2.0 + self._shake_offset
                base_y = -1.0 if on_top else float(self.height()) + 1.0
                cy_content = (base_y + h / 2.0) if on_top else (base_y - h / 2.0)
                shape_path = _edge_droplet_path(cx_win, base_y, w, h, ear, on_top)
                x0 = cx_win - w / 2.0
                y0 = base_y if on_top else base_y - h
                if (self._transition == "focus" or self._state == "done") and self._pulse_p > 0.0:
                    pr = self._pulse_p
                    gp = _edge_droplet_path(cx_win, base_y, w + pr * 20.0, h + pr * 10.0, ear + pr * 6.0, on_top)
                    pc = QColor(acc)
                    pc.setAlpha(int((1.0 - pr) * 110))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(pc, 1.8))
                    painter.drawPath(gp)

            # Fill + clip
            painter.save()
            painter.setClipPath(shape_path)
            if s.bg_bottom is not None and self._style_mix > 0.6:
                bg_g = QLinearGradient(x0, y0, x0, y0 + h)
                bg_g.setColorAt(0.0, c["bg"])
                bg_g.setColorAt(1.0, s.bg_bottom)
                painter.setBrush(bg_g)
            else:
                painter.setBrush(c["bg"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(shape_path)
            rect = QRectF(x0, y0, w, h)
            self._paint_interior_fx(painter, rect, x0, y0, w, h, s, acc, acc2)
            painter.restore()

            # Border strictly follows selected PillStyle (e.g. Dynamic Island has alpha=0 -> no border)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if self._motion == "prism":
                cg = QConicalGradient(QPointF(cx_win, cy_content), -self._beam_angle)
                bcol = QColor(c["border"])
                cg.setColorAt(0.0, bcol)
                cg.setColorAt(0.18, QColor(acc.red(), acc.green(), acc.blue(), 235))
                cg.setColorAt(0.35, bcol)
                cg.setColorAt(1.0, bcol)
                painter.setPen(QPen(cg, 1.6))
                painter.drawPath(shape_path)
            elif self._state in ("refining", "translating") and c["border"].alpha() > 0:
                pos = max(0.12, min(0.88, (math.sin(self._phase * 1.1) + 1.0) * 0.5))
                lg = QLinearGradient(x0, y0, x0 + w, y0)
                lg.setColorAt(max(0.0, pos - 0.25), c["border"])
                lg.setColorAt(pos, QColor(acc.red(), acc.green(), acc.blue(), 228))
                lg.setColorAt(min(1.0, pos + 0.25), c["border"])
                painter.setPen(QPen(lg, 1.5))
                painter.drawPath(shape_path)
            else:
                bcol = QColor(c["border"])
                if self._transition == "focus" and self._pulse_p > 0.0 and bcol.alpha() > 0:
                    bcol = _lerp_color(bcol, acc, 0.55 * (1.0 - self._pulse_p))
                if bcol.alpha() > 0:
                    painter.setPen(QPen(bcol, 1.2))
                    painter.drawPath(shape_path)

            if is_side and w < 120.0:
                self._paint_vertical_contents(painter, cx_win, y0, w, h, s, c, acc, acc2)
                return

            if w < 112.0 or h < 28.0:
                if self._icon_a > 0.05:
                    cr = min(7.0, min(w, h) * 0.28)
                    painter.save()
                    painter.setOpacity(self._shell_a * self._icon_a)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(acc)
                    painter.drawEllipse(QRectF(cx_win - cr, cy_content - cr, cr * 2.0, cr * 2.0))
                    painter.restore()
                return

            self._paint_contents(painter, x0, y0, w, h, cy_content, s, c, acc, acc2)
            return

        # Standard floating pill (T1–T5): pinned to chosen corner/edge so resize NEVER overflows screen!
        w = max(16.0, self._width.value)
        h = max(28.0, self._height.value)
        vis_gap = 14.0
        if self._position_mode.endswith("-left"):
            pin_x = vis_gap + w / 2.0
        elif self._position_mode.endswith("-right"):
            pin_x = float(self.width()) - vis_gap - w / 2.0
        else:
            pin_x = self.width() / 2.0

        if self._position_mode.startswith("top-"):
            pin_y = vis_gap + h / 2.0
        elif self._position_mode.startswith("middle-"):
            pin_y = self.height() / 2.0
        else:
            pin_y = float(self.height()) - vis_gap - h / 2.0

        painter.translate(pin_x + self._shake_offset, pin_y + self._offset_y.value)
        sx = max(0.42, min(1.25, self._sx.value))
        sy = max(0.42, min(1.25, self._sy.value))
        painter.scale(sx, sy)

        x0 = -w / 2.0
        y0 = -h / 2.0
        radius = 26.0 if h > 64.0 else h / 2.0
        rect = QRectF(x0, y0, w, h)

        # Outer milestone halo (Focus Pulse / Done)
        if (self._transition == "focus" or self._state == "done") and self._pulse_p > 0.0:
            pr = self._pulse_p
            pc = QColor(acc)
            pc.setAlpha(int((1.0 - pr) * (155 if self._transition == "focus" else 120)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(pc, 1.9 if self._transition == "focus" else 1.5))
            painter.drawRoundedRect(
                rect.adjusted(-pr * 16.0, -pr * 10.0, pr * 16.0, pr * 10.0),
                radius + pr * 10.0, radius + pr * 10.0,
            )

        if self._motion == "bloom" and self._state == "listening" and self._voice_ripple > 0.0:
            rr = self._voice_ripple
            rc = QColor(acc)
            rc.setAlpha(int((1.0 - rr) * 125))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rc, 1.5))
            painter.drawRoundedRect(
                rect.adjusted(-rr * 13.0, -rr * 8.0, rr * 13.0, rr * 8.0),
                radius + rr * 8.0, radius + rr * 8.0,
            )

        if self._motion == "prism":
            glow = QColor(acc)
            glow.setAlpha(int(20 + self._smooth_level * 30))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawRoundedRect(rect.adjusted(-3.0, -3.0, 3.0, 3.0), radius + 3.0, radius + 3.0)

        if not s.is_dark:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(15, 23, 42, 16))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 2), radius + 1, radius + 1)

        painter.save()
        clip_path = QPainterPath()
        clip_path.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip_path)

        if s.bg_bottom is not None and self._style_mix > 0.6:
            bg_g = QLinearGradient(x0, y0, x0, y0 + h)
            bg_g.setColorAt(0.0, c["bg"])
            bg_g.setColorAt(1.0, s.bg_bottom)
            painter.setBrush(bg_g)
        else:
            painter.setBrush(c["bg"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, radius, radius)

        self._paint_interior_fx(painter, rect, x0, y0, w, h, s, acc, acc2)

        # Horizontal liquid color wash (Droplet Snap morph)
        if self._transition == "droplet" and self._wash_p < 0.99:
            wx = (x0 + w * (1.0 - self._wash_p)) if self._rtl else (x0 + w * self._wash_p)
            wg = QRadialGradient(QPointF(wx, 0.0), w * 0.52)
            wc = QColor(acc)
            wc.setAlpha(int(90 * (1.0 - self._wash_p)))
            wg.setColorAt(0.0, wc)
            wg.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(rect, wg)

        if s.top_highlight is not None and w > 84.0:
            pos = max(0.12, min(0.88, (math.sin(self._phase * 0.55) + 1.0) * 0.5))
            sg = QLinearGradient(x0 + radius, y0 + 1, x0 + w - radius, y0 + 1)
            dim = QColor(s.top_highlight)
            dim.setAlpha(18)
            bright = QColor(255, 255, 255, 95 if s.is_dark else 235)
            sg.setColorAt(0.0, dim)
            sg.setColorAt(pos, bright)
            sg.setColorAt(1.0, dim)
            painter.setPen(QPen(sg, 1.15))
            painter.drawLine(QPointF(x0 + radius, y0 + 1.0), QPointF(x0 + w - radius, y0 + 1.0))
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self._motion == "prism":
            cg = QConicalGradient(QPointF(0.0, 0.0), -self._beam_angle)
            bcol = QColor(c["border"])
            cg.setColorAt(0.0, bcol)
            cg.setColorAt(0.16, QColor(acc.red(), acc.green(), acc.blue(), 240))
            cg.setColorAt(0.30, QColor(acc2.red(), acc2.green(), acc2.blue(), 165))
            cg.setColorAt(0.46, bcol)
            cg.setColorAt(1.0, bcol)
            painter.setPen(QPen(cg, 1.9 if self._state == "done" else 1.6))
            painter.drawRoundedRect(rect, radius, radius)
        elif self._state in ("refining", "translating") and c["border"].alpha() > 0:
            pos = max(0.12, min(0.88, (math.sin(self._phase * 1.1) + 1.0) * 0.5))
            lg = QLinearGradient(x0, 0.0, x0 + w, 0.0)
            lg.setColorAt(max(0.0, pos - 0.25), c["border"])
            lg.setColorAt(pos, QColor(acc.red(), acc.green(), acc.blue(), 228))
            lg.setColorAt(min(1.0, pos + 0.25), c["border"])
            painter.setPen(QPen(lg, 1.5))
            painter.drawRoundedRect(rect, radius, radius)
        else:
            bcol = QColor(c["border"])
            if self._transition == "focus" and self._pulse_p > 0.0 and bcol.alpha() > 0:
                bcol = _lerp_color(bcol, acc, 0.55 * (1.0 - self._pulse_p))
            if bcol.alpha() > 0:
                painter.setPen(QPen(bcol, 1.2))
                painter.drawRoundedRect(rect, radius, radius)

        if w < 104.0:
            if self._icon_a > 0.05:
                cr = 7.0 + self._smooth_level * 3.0
                painter.save()
                painter.setOpacity(self._shell_a * self._icon_a)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(acc)
                painter.drawEllipse(QRectF(-cr, -cr, cr * 2.0, cr * 2.0))
                painter.restore()
            return

        self._paint_contents(painter, x0, y0, w, h, 0.0, s, c, acc, acc2)

    def _paint_interior_fx(
        self,
        painter: QPainter,
        rect: QRectF,
        x0: float,
        y0: float,
        w: float,
        h: float,
        s: PillStyle,
        acc: QColor,
        acc2: QColor,
    ) -> None:
        cy = y0 + h / 2.0
        if self._motion == "aurora":
            gx = x0 + w / 2.0 + math.sin(self._phase * 0.55) * (w * 0.30)
            mg = QRadialGradient(QPointF(gx, cy), w * 0.55)
            mcol = QColor(acc)
            mcol.setAlpha(int(42 + self._smooth_level * 56))
            mg.setColorAt(0.0, mcol)
            mg.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(rect, mg)

            if self._state in ("listening", "refining", "translating"):
                amp = (4.0 + self._smooth_level * 10.5) if self._state == "listening" else 4.8
                base_y = (y0 + h - 18.0) if h > 64.0 else cy + 5.5
                for scol, ph, freq, alp, lw in (
                    (acc, 0.0, 0.032, 125, 1.85),
                    (acc2, 1.7, 0.044, 95, 1.45),
                    (QColor(255, 255, 255), 3.1, 0.025, 60 if s.is_dark else 85, 1.1),
                ):
                    wp = QPainterPath()
                    step = 5
                    px = x0
                    first = True
                    while px <= x0 + w + step:
                        norm = max(0.0, min(1.0, (px - x0) / w))
                        env = math.sin(norm * math.pi)
                        py = base_y + math.sin(px * freq + self._phase * 2.1 + ph) * amp * env
                        if first:
                            wp.moveTo(px, py)
                            first = False
                        else:
                            wp.lineTo(px, py)
                        px += step
                    sc2 = QColor(scol)
                    sc2.setAlpha(alp)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(sc2, lw))
                    painter.drawPath(wp)
        elif self._motion == "bloom" and self._state in ("done", "translating", "refining"):
            gx = (math.sin(self._phase * 0.7) * 0.5 + 0.5) * w + x0
            wg = QRadialGradient(QPointF(gx, cy), w * 0.48)
            wc = QColor(acc)
            wc.setAlpha(52)
            wg.setColorAt(0.0, wc)
            wg.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.fillRect(rect, wg)

    def _paint_vertical_contents(
        self,
        painter: QPainter,
        cx: float,
        y0: float,
        w: float,
        h: float,
        s: PillStyle,
        c: dict[str, QColor],
        acc: QColor,
        acc2: QColor,
    ) -> None:
        """Sleek vertical Edge droplet layout: glowing orb + stacked voice-reactive meter bars + tiny badge."""
        if w < 22.0 or h < 56.0:
            if self._icon_a > 0.05:
                cr = min(5.5, w * 0.30)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(acc)
                painter.drawEllipse(QRectF(cx - cr, y0 + h / 2.0 - cr, cr * 2.0, cr * 2.0))
            return

        st = self._prev_state if (self._exiting and self._prev_state != "hidden") else self._state
        cy_mid = y0 + h / 2.0

        # Compact states (done / error / cancelled / loading): single centered living indicator
        if st in ("done", "error", "cancelled", "loading"):
            if self._icon_a > 0.02:
                painter.save()
                painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._icon_a)))
                self._draw_indicator(painter, cx, cy_mid, c, acc)
                painter.restore()
            return

        # Active vertical studio sliver: Orb on top + 7 horizontal voice-reactive bars below
        top_y = y0 + 30.0
        if self._icon_a > 0.02:
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._icon_a)))
            painter.translate(cx, top_y)
            isc = max(0.2, min(1.25, self._icon_scale.value))
            painter.scale(isc, isc)
            self._draw_indicator(painter, 0.0, 0.0, c, acc)
            painter.restore()

        if st == "translating" and self._route_badge and self._text_a > 0.05:
            parts = [p.strip() for p in self._route_badge.split("→")]
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a)))
            painter.setFont(ui_font(7, QFont.Weight.Bold))
            painter.setPen(acc)
            if len(parts) == 2:
                painter.drawText(QRectF(cx - 18, y0 + 62, 36, 18), Qt.AlignmentFlag.AlignCenter, parts[0])
                painter.drawText(QRectF(cx - 18, y0 + 78, 36, 14), Qt.AlignmentFlag.AlignCenter, "↓")
                painter.drawText(QRectF(cx - 18, y0 + 92, 36, 18), Qt.AlignmentFlag.AlignCenter, parts[1])
            else:
                painter.drawText(QRectF(cx - 18, y0 + 72, 36, 22), Qt.AlignmentFlag.AlignCenter, self._route_badge)
            painter.restore()
            return

        # Stacked horizontal voice-reactive bars (clean, vertical-native equalizer!)
        if self._text_a > 0.05:
            bar_h, gap, max_w = 3.0, 6.0, min(24.0, w - 16.0)
            n = 7
            total_h = n * bar_h + (n - 1) * gap
            by0 = y0 + 58.0 + max(0.0, (h - 76.0 - total_h) / 2.0)
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a)))
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(n):
                val = self._bars[i + 1]
                bw = max(5.0, val * max_w)
                col = QColor(acc) if i % 2 == 0 else QColor(acc2)
                col.setAlpha(int(140 + 110 * val))
                painter.setBrush(col)
                painter.drawRoundedRect(QRectF(cx - bw / 2.0, by0 + i * (bar_h + gap), bw, bar_h), bar_h / 2.0, bar_h / 2.0)
            painter.restore()

    def _paint_contents(
        self,
        painter: QPainter,
        x0: float,
        y0: float,
        w: float,
        h: float,
        default_cy: float,
        s: PillStyle,
        c: dict[str, QColor],
        acc: QColor,
        acc2: QColor,
    ) -> None:
        is_expanded = h > (PILL_COMPACT_H + 14.0)
        top_cy = (y0 + 27.0) if is_expanded else default_cy
        icon_cx = x0 + (w - 30.0 if self._rtl else 30.0)

        # Layer 2: Indicator with pop-morph scale spring
        if self._icon_a > 0.02:
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._icon_a)))
            painter.translate(icon_cx, top_cy)
            isc = max(0.15, min(1.3, self._icon_scale.value))
            painter.scale(isc, isc)
            self._draw_indicator(painter, 0.0, 0.0, c, acc)
            painter.restore()

        # Layer 3: Text with per-transition morph choreography
        text_edge = 68.0 if (self._motion == "eq" and self._state in ("listening", "refining")) else 54.0
        status_w = self._measure_status_width() + 14.0
        tx = (x0 + w - text_edge - status_w) if self._rtl else (x0 + text_edge)
        align = (Qt.AlignmentFlag.AlignRight if self._rtl else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        ease_out = 1.0 - (1.0 - self._text_prog) ** 3
        painter.setFont(ui_font(10, QFont.Weight.DemiBold))

        if self._text_a > 0.02:
            label = ("\u202b" + self._status_text + "\u202c") if self._rtl else self._status_text
            old_lbl = ("\u202b" + self._old_label + "\u202c") if (self._rtl and self._old_label) else self._old_label
            tr = self._transition

            if tr == "shutter":
                painter.save()
                mask_w = max(0.0, (w - 86.0) * ease_out)
                if self._rtl:
                    painter.setClipRect(QRectF(x0 + w - text_edge - mask_w, top_cy - 18.0, mask_w, 36.0))
                else:
                    painter.setClipRect(QRectF(tx, top_cy - 18.0, mask_w, 36.0))
                painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a)))
                painter.setPen(c["text"])
                painter.drawText(QRectF(tx, top_cy - 14.0, status_w, 28.0), align, label)
                painter.restore()
            elif tr == "carry":
                sgn = -1.0 if self._rtl else 1.0
                if old_lbl and self._text_prog < 0.99:
                    painter.save()
                    painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * (1.0 - ease_out))))
                    painter.setPen(c["muted"])
                    painter.drawText(QRectF(tx - sgn * ease_out * 18.0, top_cy - 14.0, status_w, 28.0), align, old_lbl)
                    painter.restore()
                painter.save()
                painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * ease_out)))
                painter.setPen(c["text"])
                painter.drawText(QRectF(tx + sgn * (1.0 - ease_out) * 18.0, top_cy - 14.0, status_w, 28.0), align, label)
                painter.restore()
            elif tr in ("silk", "droplet"):
                if old_lbl and self._text_prog < 0.99:
                    painter.save()
                    painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * (1.0 - ease_out))))
                    painter.setPen(c["muted"])
                    painter.drawText(QRectF(tx, top_cy - 14.0 - ease_out * 10.0, status_w, 28.0), align, old_lbl)
                    painter.restore()
                painter.save()
                painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * ease_out)))
                painter.setPen(c["text"])
                painter.drawText(QRectF(tx, top_cy - 14.0 + (1.0 - ease_out) * 10.0, status_w, 28.0), align, label)
                painter.restore()
            else:  # focus optical cross-fade
                if old_lbl and self._text_prog < 0.99:
                    painter.save()
                    painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * (1.0 - ease_out))))
                    painter.setPen(c["muted"])
                    painter.drawText(QRectF(tx, top_cy - 14.0, status_w, 28.0), align, old_lbl)
                    painter.restore()
                painter.save()
                painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a * ease_out)))
                painter.setPen(c["text"])
                painter.drawText(QRectF(tx, top_cy - 14.0, status_w, 28.0), align, label)
                painter.restore()

            # Opposite-edge chip
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._text_a)))
            if self._state == "translating" and self._route_badge:
                cw, ch = 72.0, 22.0
                cx = (x0 + 18.0) if self._rtl else (x0 + w - cw - 18.0)
                cr = QRectF(cx, top_cy - ch / 2.0, cw, ch)
                painter.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 42))
                painter.setPen(QPen(QColor(acc.red(), acc.green(), acc.blue(), 120), 1.0))
                painter.drawRoundedRect(cr, ch / 2.0, ch / 2.0)
                painter.setFont(ui_font(8, QFont.Weight.Bold))
                painter.setPen(acc)
                painter.drawText(cr, Qt.AlignmentFlag.AlignCenter, self._route_badge)
            elif self._motion in ("bloom", "morph") and self._state == "listening" and not is_expanded:
                mbw, mgap = 2.5, 3.0
                mx = (x0 + 20.0) if self._rtl else (x0 + w - (4 * mbw + 3 * mgap) - 20.0)
                painter.setPen(Qt.PenStyle.NoPen)
                for i in range(4):
                    bh = max(4.0, self._bars[i + 2] * 15.0)
                    bc = QColor(acc) if i % 2 == 0 else QColor(acc2)
                    bc.setAlpha(225)
                    painter.setBrush(bc)
                    painter.drawRoundedRect(QRectF(mx + i * (mbw + mgap), top_cy - bh / 2.0, mbw, bh), mbw / 2.0, mbw / 2.0)
            elif self._hint_text and self._state == "listening" and not is_expanded and self._motion != "aurora":
                hw = self._measure_hint_width()
                ch = 21.0
                cx = (x0 + 18.0) if self._rtl else (x0 + w - hw - 18.0)
                hr = QRectF(cx, top_cy - ch / 2.0, hw, ch)
                painter.setBrush(QColor(c["text"].red(), c["text"].green(), c["text"].blue(), 18 if s.is_dark else 14))
                painter.setPen(QPen(QColor(c["text"].red(), c["text"].green(), c["text"].blue(), 32 if s.is_dark else 24), 0.9))
                painter.drawRoundedRect(hr, ch / 2.0, ch / 2.0)
                painter.setFont(ui_font(8, QFont.Weight.Medium))
                painter.setPen(c["muted"])
                painter.drawText(hr, Qt.AlignmentFlag.AlignCenter, ("\u202b" + self._hint_text + "\u202c") if self._rtl else self._hint_text)
            painter.restore()

        # Live preview row (expanded)
        if self._preview_text and is_expanded and self._preview_alpha > 0.02:
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, self._shell_a * self._preview_alpha)))
            slide_y = (1.0 - self._preview_alpha) * 5.0
            painter.setFont(ui_font(10, QFont.Weight.Normal))
            painter.setPen(c["muted"] if self._state == "refining" else c["text"])
            pad_x = 28.0 if self._edge_attach else 22.0
            pr = QRectF(x0 + pad_x, y0 + 50.0 + slide_y, w - pad_x * 2.0, 30.0)
            pv = self._preview_text if len(self._preview_text) <= 78 else "..." + self._preview_text[-75:]
            has_rtl = any("\u0600" <= ch <= "\u06ff" for ch in pv)
            if has_rtl:
                pv = "\u202b" + pv + "\u202c"
            p_align = (Qt.AlignmentFlag.AlignRight if has_rtl else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(pr, p_align, pv)
            painter.restore()

    def _draw_indicator(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        c: dict[str, QColor],
        acc: QColor,
    ) -> None:
        st = self._prev_state if (self._exiting and self._prev_state != "hidden") else self._state
        if st == "loading":
            r = 8.5
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(c["border"], 2.2))
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2.0, r * 2.0))
            arc_pen = QPen(acc, 2.2)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            angle = int((-self._phase * 115.0) % 360) * 16
            painter.drawArc(QRectF(cx - r, cy - r, r * 2.0, r * 2.0), angle, 110 * 16)
            return

        if st == "done":
            p = max(0.0, min(1.0, self._done_progress))
            r = 9.5 + math.sin(p * math.pi) * 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(16, 185, 129, 58))
            painter.drawEllipse(QRectF(cx - r - 4.0, cy - r - 4.0, (r + 4.0) * 2.0, (r + 4.0) * 2.0))
            painter.setBrush(QColor(16, 185, 129))
            painter.drawEllipse(QRectF(cx - r, cy - r, r * 2.0, r * 2.0))
            pen = QPen(QColor(255, 255, 255), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            p0, p1, p2 = (cx - 4.0, cy + 0.2), (cx - 1.0, cy + 3.2), (cx + 4.3, cy - 2.9)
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
            return

        if st in ("error", "cancelled"):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(acc if st == "error" else c["muted"])
            painter.drawEllipse(QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0))
            return

        if self._motion == "eq":
            bw, gap, max_h = 2.4, 2.0, 21.0
            tot = BAR_COUNT * bw + (BAR_COUNT - 1) * gap
            bar_cx = (cx - 8.0) if self._rtl else (cx + 8.0)
            bx0 = bar_cx - tot / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(BAR_COUNT):
                val = self._bars[i]
                bh = max(3.5, val * max_h)
                col = QColor(acc)
                col.setAlpha(int(165 + 90 * val))
                painter.setBrush(col)
                bx = bx0 + i * (bw + gap)
                painter.drawRoundedRect(QRectF(bx, cy - bh / 2.0, bw, bh), bw / 2.0, bw / 2.0)
                if st == "listening":
                    py = cy - self._peaks[i] * (max_h / 2.0) - 2.6
                    pc = QColor(acc)
                    pc.setAlpha(230)
                    painter.setBrush(pc)
                    painter.drawEllipse(QRectF(bx + bw / 2.0 - 1.15, py - 1.15, 2.3, 2.3))
            return

        # Living glowing orb
        r = 8.2 + math.sin(self._phase * 1.4) * 0.9 + self._smooth_level * 2.8
        if self._voice_ripple > 0.0 and st == "listening":
            rr = r + self._voice_ripple * 10.5
            rc = QColor(acc)
            rc.setAlpha(int((1.0 - self._voice_ripple) * 140))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(rc, 1.3))
            painter.drawEllipse(QRectF(cx - rr, cy - rr, rr * 2.0, rr * 2.0))

        painter.setPen(Qt.PenStyle.NoPen)
        glow = QColor(acc)
        glow.setAlpha(int(58 + self._smooth_level * 62))
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(cx - r - 4.8, cy - r - 4.8, (r + 4.8) * 2.0, (r + 4.8) * 2.0))

        ox = cx + math.cos(self._phase * 1.1) * r * 0.30
        oy = cy + math.sin(self._phase * 1.1) * r * 0.30
        grad = QRadialGradient(QPointF(ox, oy), r * 1.25)
        grad.setColorAt(0.0, QColor(255, 255, 255, 215))
        grad.setColorAt(0.28, acc)
        grad.setColorAt(1.0, c["orb_outer"] if st == "listening" else acc)
        painter.setBrush(grad)
        painter.drawEllipse(QRectF(cx - r, cy - r, r * 2.0, r * 2.0))
