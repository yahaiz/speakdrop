"""Global hotkey listener supporting both Hold-to-Talk and Toggle modes."""

from __future__ import annotations

import threading

import keyboard
from PySide6.QtCore import QObject, Signal


def format_hotkey_display(hotkey: str) -> str:
    """Turn 'alt+space' into 'Alt + Space'."""
    return " + ".join(part.strip().capitalize() for part in hotkey.split("+") if part.strip())


def _parse_hotkey(hotkey: str) -> tuple[list[str], str]:
    parts = [p.strip().lower() for p in hotkey.split("+") if p.strip()]
    if not parts:
        return ["alt"], "space"
    return parts[:-1], parts[-1]


class GlobalHotkeyManager(QObject):
    """Registers a configurable global hotkey plus Esc-to-cancel."""

    activated = Signal()
    released = Signal()
    cancelled = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hotkey = "ctrl+space"
        self._mode = "hold"  # "hold" or "toggle"
        self._hook_handle = None
        self._esc_handle = None
        self._active = False
        self._lock = threading.Lock()
        self._modifiers: list[str] = ["ctrl"]
        self._trigger = "space"

    def configure(self, hotkey: str, mode: str) -> None:
        self.stop()
        self._hotkey = hotkey.strip().lower() or "ctrl+space"
        self._mode = "toggle" if mode == "toggle" else "hold"
        self._modifiers, self._trigger = _parse_hotkey(self._hotkey)
        self.start()

    def start(self) -> None:
        self.stop()
        try:
            self._hook_handle = keyboard.hook(self._on_key_event, suppress=False)
            self._esc_handle = keyboard.on_press_key("esc", self._on_esc, suppress=False)
        except Exception:
            pass

    def stop(self) -> None:
        if self._hook_handle is not None:
            try:
                keyboard.unhook(self._hook_handle)
            except Exception:
                pass
            self._hook_handle = None
        if self._esc_handle is not None:
            try:
                keyboard.unhook(self._esc_handle)
            except Exception:
                pass
            self._esc_handle = None
        with self._lock:
            self._active = False

    def _modifiers_pressed(self) -> bool:
        for mod in self._modifiers:
            if mod in ("alt", "left alt", "right alt"):
                if not (keyboard.is_pressed("alt") or keyboard.is_pressed("left alt") or keyboard.is_pressed("right alt")):
                    return False
            elif mod in ("ctrl", "control"):
                if not (keyboard.is_pressed("ctrl") or keyboard.is_pressed("left ctrl") or keyboard.is_pressed("right ctrl")):
                    return False
            elif mod in ("shift",):
                if not (keyboard.is_pressed("shift") or keyboard.is_pressed("left shift") or keyboard.is_pressed("right shift")):
                    return False
            elif mod in ("win", "windows", "super"):
                if not (keyboard.is_pressed("left windows") or keyboard.is_pressed("right windows")):
                    return False
            else:
                if not keyboard.is_pressed(mod):
                    return False
        return True

    def _on_key_event(self, event: keyboard.KeyboardEvent) -> None:
        name = (event.name or "").lower()
        is_trigger = name == self._trigger or (self._trigger == "space" and name == "space")
        is_modifier = name in self._modifiers or (
            "alt" in self._modifiers and name in ("alt", "left alt", "right alt")
        ) or (
            "ctrl" in self._modifiers and name in ("ctrl", "left ctrl", "right ctrl")
        ) or (
            "shift" in self._modifiers and name in ("shift", "left shift", "right shift")
        )

        if event.event_type == "down" and is_trigger:
            if self._modifiers_pressed():
                with self._lock:
                    if not self._active:
                        self._active = True
                        self.activated.emit()
                    elif self._mode == "toggle":
                        self._active = False
                        self.released.emit()
        elif event.event_type == "up" and self._mode == "hold":
            if is_trigger or is_modifier:
                with self._lock:
                    if self._active:
                        self._active = False
                        self.released.emit()

    def _on_esc(self, _event: keyboard.KeyboardEvent) -> None:
        with self._lock:
            if self._active:
                self._active = False
                self.cancelled.emit()
