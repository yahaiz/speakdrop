"""Safe clipboard copy and layout-independent Win32 Ctrl+V text injection."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

import pyperclip

# Win32 SendInput constants
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_V = 0x56  # Works regardless of active keyboard layout (EN/FA/AR/RU/DE).

ULONG_PTR = ctypes.c_size_t


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT
_user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
_user32.GetAsyncKeyState.restype = wintypes.SHORT


def _vk_event(vk: int, keyup: bool = False) -> _INPUT:
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki = _KEYBDINPUT(
        wVk=vk,
        wScan=0,
        dwFlags=KEYEVENTF_KEYUP if keyup else 0,
        time=0,
        dwExtraInfo=0,
    )
    return inp


def _send_inputs(events: list[_INPUT]) -> int:
    arr = (_INPUT * len(events))(*events)
    return int(_user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT)))


def _release_modifiers() -> None:
    """Release Alt/Shift/Win/Ctrl if still held from the global hotkey."""
    events = [
        _vk_event(VK_LMENU, True),
        _vk_event(VK_RMENU, True),
        _vk_event(VK_MENU, True),
        _vk_event(VK_LSHIFT, True),
        _vk_event(VK_RSHIFT, True),
        _vk_event(VK_SHIFT, True),
        _vk_event(VK_LWIN, True),
        _vk_event(VK_RWIN, True),
        _vk_event(VK_LCONTROL, True),
        _vk_event(VK_RCONTROL, True),
        _vk_event(VK_CONTROL, True),
    ]
    _send_inputs(events)


def _send_ctrl_v() -> bool:
    """Send layout-independent Ctrl+V via Win32 SendInput."""
    _release_modifiers()
    time.sleep(0.03)
    sent = _send_inputs(
        [
            _vk_event(VK_CONTROL, False),
            _vk_event(VK_V, False),
            _vk_event(VK_V, True),
            _vk_event(VK_CONTROL, True),
        ]
    )
    return sent == 4


def _wait_for_alt_release(timeout_s: float = 0.6) -> None:
    """Wait briefly if the user is still holding Alt right after Hold-to-Talk."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        alt_down = (
            (_user32.GetAsyncKeyState(VK_MENU) & 0x8000)
            or (_user32.GetAsyncKeyState(VK_LMENU) & 0x8000)
            or (_user32.GetAsyncKeyState(VK_RMENU) & 0x8000)
        )
        if not alt_down:
            return
        time.sleep(0.02)


def copy_text(text: str) -> None:
    pyperclip.copy(text)


def inject_text(
    text: str,
    auto_paste: bool = True,
    restore_clipboard: bool = True,
) -> bool:
    """Copy text and optionally send layout-independent Win32 Ctrl+V."""
    if not text:
        return False

    previous: str | None = None
    if auto_paste and restore_clipboard:
        try:
            previous = pyperclip.paste()
        except Exception:
            previous = None

    try:
        pyperclip.copy(text)
    except Exception:
        return False

    if not auto_paste:
        return True

    def _paste() -> None:
        # Give Windows a moment to return focus and let Alt release naturally.
        _wait_for_alt_release(0.5)
        time.sleep(0.05)
        _send_ctrl_v()

        if restore_clipboard and previous is not None:
            # Wait long enough for slow Electron/Office apps to read the clipboard.
            time.sleep(0.75)
            try:
                if pyperclip.paste() == text:
                    pyperclip.copy(previous)
            except Exception:
                pass

    threading.Thread(target=_paste, daemon=True).start()
    return True
