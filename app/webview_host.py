"""Dedicated Windows Edge WebView2 subprocess host (pywebview edgechromium backend).

Running WebView2 in its own lightweight subprocess (using the same SpeakDrop.exe binary)
avoids WinForms/Qt event-loop conflicts and removes the entire ~350 MB QtWebEngine bundle.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def _apply_win11_titlebar(hwnd: int, use_dark: bool) -> None:
    if not hwnd:
        return
    try:
        val = ctypes.c_int(1 if use_dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)
        )
    except Exception:
        pass


def _get_native_hwnd(window) -> int:  # noqa: ANN001
    """Return the exact Win32 HWND from pywebview's WinForms handle (never FindWindowW)."""
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            return int(native.Handle.ToInt64())
    except Exception:
        pass
    return 0


def _split_url_and_token(url: str) -> tuple[str, str]:
    parts = urllib.parse.urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""
    qs = urllib.parse.parse_qs(parts.query)
    token = (qs.get("t") or [""])[0]
    return base, token


def _listen_sse(sse_url: str, on_message, stop_flag: threading.Event) -> None:  # noqa: ANN001
    """Simple stdlib SSE client listening for host control commands from LocalAssetServer."""
    while not stop_flag.is_set():
        try:
            req = urllib.request.Request(sse_url, headers={"Accept": "text/event-stream"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                for raw_line in resp:
                    if stop_flag.is_set():
                        return
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data:
                        continue
                    try:
                        payload = json.loads(data)
                        if isinstance(payload, dict):
                            on_message(payload)
                    except Exception:
                        pass
        except Exception:
            if stop_flag.wait(0.8):
                return


def _watch_parent_stdin(on_exit) -> None:  # noqa: ANN001
    """Exit automatically if the parent SpeakDrop process dies unexpectedly."""
    def _wait() -> None:
        try:
            while True:
                chunk = sys.stdin.buffer.read(1)
                if not chunk:
                    break
        except Exception:
            pass
        on_exit()

    threading.Thread(target=_wait, daemon=True).start()


def run_engine_webview(url: str, storage_dir: Path) -> int:
    """Host the hidden TinyASR WASM engine inside a tiny frameless WebView2 window."""
    import webview

    base_url, token = _split_url_and_token(url)
    if not base_url:
        return 1

    storage_dir.mkdir(parents=True, exist_ok=True)
    stop_flag = threading.Event()
    destroy_lock = threading.Lock()
    destroyed = {"done": False}

    window = webview.create_window(
        "SpeakDrop Engine",
        url=url,
        width=16,
        height=16,
        x=-32000,
        y=-32000,
        hidden=True,
        frameless=True,
        resizable=False,
    )

    def _shutdown() -> None:
        with destroy_lock:
            if destroyed["done"]:
                return
            destroyed["done"] = True
        stop_flag.set()
        try:
            window.destroy()
        except Exception:
            pass

    def _on_cmd(cmd: dict[str, Any]) -> None:
        if cmd.get("cmd") == "shutdown":
            _shutdown()

    threading.Thread(
        target=_listen_sse,
        args=(f"{base_url}/api/events/engine_host?t={urllib.parse.quote(token)}", _on_cmd, stop_flag),
        daemon=True,
    ).start()
    _watch_parent_stdin(_shutdown)

    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=str(storage_dir),
    )
    stop_flag.set()
    return 0


def run_dashboard_webview(
    url: str,
    storage_dir: Path,
    title: str = "SpeakDrop",
    dark: bool = False,
    icon_path: str | None = None,
) -> int:
    """Host the SpeakDrop HTML/CSS dashboard inside a native Windows WebView2 window."""
    import webview

    base_url, token = _split_url_and_token(url)
    if not base_url:
        return 1

    storage_dir.mkdir(parents=True, exist_ok=True)
    stop_flag = threading.Event()
    destroy_lock = threading.Lock()
    destroyed = {"done": False}
    allow_close = {"value": False}
    current_dark = {"value": dark}

    window = webview.create_window(
        title,
        url=url,
        width=980,
        height=660,
        min_size=(860, 580),
        text_select=True,
        resizable=True,
        background_color="#111113" if dark else "#F4F5F7",
    )

    def _sync_theme(use_dark: bool) -> None:
        current_dark["value"] = use_dark
        _apply_win11_titlebar(_get_native_hwnd(window), use_dark)

    def _on_closing() -> bool:
        if allow_close["value"] or stop_flag.is_set():
            return True
        try:
            window.hide()
        except Exception:
            pass
        return False

    def _on_shown() -> None:
        _sync_theme(current_dark["value"])

    window.events.closing += _on_closing
    window.events.shown += _on_shown

    def _force_quit() -> None:
        with destroy_lock:
            if destroyed["done"]:
                return
            destroyed["done"] = True
        stop_flag.set()
        allow_close["value"] = True
        try:
            window.destroy()
        except Exception:
            pass

    def _on_cmd(cmd: dict[str, Any]) -> None:
        ctype = cmd.get("cmd")
        if ctype == "shutdown":
            _force_quit()
        elif ctype == "show":
            try:
                window.show()
                window.restore()
                hwnd = _get_native_hwnd(window)
                if hwnd:
                    ctypes.windll.user32.SetForegroundWindow(hwnd)
                _sync_theme(current_dark["value"])
            except Exception:
                pass
        elif ctype == "hide":
            try:
                window.hide()
            except Exception:
                pass
        elif ctype == "title":
            new_title = str(cmd.get("title") or "SpeakDrop")
            try:
                window.set_title(new_title)
            except Exception:
                pass
        elif ctype == "theme":
            _sync_theme(bool(cmd.get("dark")))

    threading.Thread(
        target=_listen_sse,
        args=(f"{base_url}/api/events/dashboard_host?t={urllib.parse.quote(token)}", _on_cmd, stop_flag),
        daemon=True,
    ).start()
    _watch_parent_stdin(_force_quit)

    kwargs: dict[str, Any] = {
        "gui": "edgechromium",
        "private_mode": False,
        "storage_path": str(storage_dir),
    }
    if icon_path and Path(icon_path).is_file():
        kwargs["icon"] = icon_path

    webview.start(**kwargs)
    stop_flag.set()
    return 0
