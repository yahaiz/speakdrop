"""Safe clipboard copy and Ctrl+V text injection into the active Windows window."""

from __future__ import annotations

import threading
import time

import pyperclip
from pynput.keyboard import Controller, Key

_kb = Controller()


def copy_text(text: str) -> None:
    pyperclip.copy(text)


def inject_text(
    text: str,
    auto_paste: bool = True,
    restore_clipboard: bool = True,
) -> bool:
    """Copy text and optionally simulate Ctrl+V into the currently focused window."""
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
        # Release any lingering modifier keys (e.g. Alt from Alt+Space) briefly.
        time.sleep(0.06)
        for mod in (Key.alt, Key.alt_l, Key.alt_r):
            try:
                _kb.release(mod)
            except Exception:
                pass
        time.sleep(0.03)
        try:
            with _kb.pressed(Key.ctrl):
                _kb.press("v")
                _kb.release("v")
        except Exception:
            return

        if restore_clipboard and previous is not None:
            time.sleep(0.28)
            try:
                if pyperclip.paste() == text:
                    pyperclip.copy(previous)
            except Exception:
                pass

    threading.Thread(target=_paste, daemon=True).start()
    return True
