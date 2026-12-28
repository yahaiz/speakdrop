"""Direct Unicode text injection via Win32 SendInput (no clipboard race conditions).

Primary strategy:
  - Type characters directly with KEYEVENTF_UNICODE (layout-independent, preserves
    the user's clipboard, works with Persian, English, ZWNJ, and punctuation).
Fallback:
  - If SendInput fails (for example, an elevated target window blocked by UIPI),
    the text is placed on the clipboard and inject_text returns "copied" so the
    UI accurately informs the user instead of claiming it was inserted.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

import pyperclip

# Win32 SendInput constants
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_RETURN = 0x0D
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C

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


def _unicode_event(code_unit: int, keyup: bool = False) -> _INPUT:
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if keyup else 0)
    inp.union.ki = _KEYBDINPUT(
        wVk=0,
        wScan=code_unit,
        dwFlags=flags,
        time=0,
        dwExtraInfo=0,
    )
    return inp


def _send_inputs(events: list[_INPUT]) -> int:
    if not events:
        return 0
    arr = (_INPUT * len(events))(*events)
    return int(_user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT)))


def _release_modifiers() -> None:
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


def _wait_for_modifiers_release(timeout_s: float = 0.5) -> None:
    """Wait briefly until Alt/Ctrl/Win are physically released after Hold-to-Talk."""
    deadline = time.monotonic() + timeout_s
    watched = (VK_MENU, VK_LMENU, VK_RMENU, VK_CONTROL, VK_LCONTROL, VK_RCONTROL, VK_LWIN, VK_RWIN)
    while time.monotonic() < deadline:
        if not any(_user32.GetAsyncKeyState(vk) & 0x8000 for vk in watched):
            return
        time.sleep(0.02)


def _build_unicode_events(text: str) -> list[_INPUT]:
    events: list[_INPUT] = []
    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            events.append(_vk_event(VK_RETURN, False))
            events.append(_vk_event(VK_RETURN, True))
            continue
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i : i + 2], "little")
            events.append(_unicode_event(unit, False))
            events.append(_unicode_event(unit, True))
    return events


def copy_text(text: str) -> None:
    pyperclip.copy(text)


def inject_text(
    text: str,
    auto_paste: bool = True,
    restore_clipboard: bool = True,  # kept for signature compatibility
) -> str:
    """Insert text into the active window.

    Returns:
      - "inserted": typed directly via Win32 KEYEVENTF_UNICODE
      - "copied":   placed on the clipboard only (auto_paste off or SendInput blocked)
      - "failed":   empty text or both typing and clipboard failed
    """
    del restore_clipboard
    if not text:
        return "failed"

    if not auto_paste:
        try:
            pyperclip.copy(text)
            return "copied"
        except Exception:
            return "failed"

    _wait_for_modifiers_release(0.5)
    _release_modifiers()
    time.sleep(0.03)

    events = _build_unicode_events(text)
    if not events:
        return "failed"

    # Send in small batches so target apps never overflow their input queue.
    batch_size = 64
    total_sent = 0
    for i in range(0, len(events), batch_size):
        chunk = events[i : i + batch_size]
        sent = _send_inputs(chunk)
        total_sent += sent
        if sent != len(chunk):
            break
        if len(events) > batch_size:
            time.sleep(0.008)

    if total_sent == len(events):
        return "inserted"

    # Fallback: copy to clipboard and report honestly.
    try:
        pyperclip.copy(text)
        return "copied"
    except Exception:
        return "failed"
