"""In-process localhost HTTP server with COOP/COEP headers, allowlist, and token-protected SSE/POST bridge."""

from __future__ import annotations

import http.server
import json
import mimetypes
import queue
import secrets
import socket
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable

MAX_POST_BYTES = 8 * 1024 * 1024  # 8 MB cap for JSON API payloads
MAX_QUEUE_SIZE = 512


class _EventChannel:
    """Thread-safe bounded fan-out queue for Server-Sent Events (Python -> WebView2 JS)."""

    def __init__(self, maxsize: int = MAX_QUEUE_SIZE) -> None:
        self._lock = threading.Lock()
        self._maxsize = maxsize
        self._subscribers: list[queue.Queue[str]] = []

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=self._maxsize)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def publish(self, payload: dict[str, Any]) -> None:
        msg = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(msg)
            except queue.Full:
                # Drop oldest message so a stalled subscriber cannot exhaust RAM.
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _find_desktop_wallpaper() -> Path | None:
    import ctypes
    import os

    candidates: list[Path] = []
    try:
        buf = ctypes.create_unicode_buffer(520)
        if ctypes.windll.user32.SystemParametersInfoW(0x0073, len(buf), buf, 0) and buf.value:
            candidates.append(Path(buf.value))
    except Exception:
        pass
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        candidates.append(Path(appdata) / "Microsoft" / "Windows" / "Themes" / "TranscodedWallpaper")
    for p in candidates:
        try:
            if p.is_file() and p.stat().st_size > 0:
                return p
        except OSError:
            continue
    return None


def _safe_subpath(base: Path, rel: str) -> Path | None:
    try:
        base_resolved = base.resolve()
        target = (base_resolved / rel.lstrip("/")).resolve()
        target.relative_to(base_resolved)
        return target
    except Exception:
        return None


class _IsolatedHandler(http.server.BaseHTTPRequestHandler):
    root_dir: Path = Path(".")
    models_dir: Path = Path(".")
    server_ref: "LocalAssetServer"

    extensions_map = {
        ".wasm": "application/wasm",
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".ico": "image/x-icon",
        ".svg": "image/svg+xml",
        ".json": "application/json",
        ".tzf": "application/octet-stream",
        ".ttpack": "application/octet-stream",
        ".gz": "application/octet-stream",
        ".onnx": "application/octet-stream",
        ".tpar": "application/octet-stream",
        ".bin": "application/octet-stream",
    }

    def end_headers(self) -> None:
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_json(self, code: int, data: dict[str, Any]) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _check_token(self, parsed: urllib.parse.SplitResult) -> bool:
        expected = self.server_ref.token
        qs = urllib.parse.parse_qs(parsed.query)
        provided = (qs.get("t") or [""])[0] or self.headers.get("X-SpeakDrop-Token", "")
        return secrets.compare_digest(provided, expected)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/api/wallpaper":
            if not self._check_token(parsed):
                self._send_json(403, {"error": "forbidden"})
                return
            self._serve_wallpaper()
            return

        if path.startswith("/api/events/"):
            if not self._check_token(parsed):
                self._send_json(403, {"error": "forbidden"})
                return
            channel = path[len("/api/events/") :].strip("/")
            if channel not in ("engine", "dashboard", "dashboard_host", "engine_host"):
                self._send_json(404, {"error": "unknown channel"})
                return
            self._serve_sse(channel)
            return

        if path.startswith("/models/"):
            name = Path(urllib.parse.unquote(path[len("/models/") :])).name
            if not name or ".." in name:
                self._send_json(400, {"error": "bad model path"})
                return
            for base in (self.models_dir, self.root_dir / "models"):
                candidate = _safe_subpath(base, name)
                if candidate and candidate.is_file():
                    self._serve_file(candidate)
                    return
            self._send_json(404, {"error": f"model not found: {name}"})
            return

        # Strict allowlist: only /web/* and /docs/assets/* are served (never .git, source, or user data).
        if path.startswith("/web/"):
            target = _safe_subpath(self.root_dir / "web", urllib.parse.unquote(path[len("/web/") :]))
            if target and target.is_file():
                self._serve_file(target)
                return
        elif path.startswith("/docs/assets/"):
            target = _safe_subpath(
                self.root_dir / "docs" / "assets",
                urllib.parse.unquote(path[len("/docs/assets/") :]),
            )
            if target and target.is_file():
                self._serve_file(target)
                return

        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        if not self._check_token(parsed):
            self._send_json(403, {"error": "forbidden"})
            return

        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 3 or parts[0] != "api":
            self._send_json(404, {"error": "not found"})
            return

        _, channel, action = parts
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_json(400, {"error": "invalid content-length"})
            return
        if length < 0 or length > MAX_POST_BYTES:
            self._send_json(413, {"error": "payload too large"})
            return

        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(payload, dict):
                payload = {"value": payload}
        except Exception:
            self._send_json(400, {"error": "invalid json"})
            return

        ok = self.server_ref.dispatch(channel, action, payload)
        self._send_json(200 if ok else 404, {"ok": ok})

    def _serve_wallpaper(self) -> None:
        """Read-only endpoint serving the user's current Windows desktop wallpaper (or 204 if none)."""
        wp = _find_desktop_wallpaper()
        if wp is None:
            try:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            return
        try:
            size = wp.stat().st_size
            if size <= 0 or size > 25 * 1024 * 1024:
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with open(wp, "rb") as fh:
                head = fh.read(16)
            if head.startswith(b"\x89PNG\r\n\x1a\n"):
                ctype = "image/png"
            elif head.startswith(b"\xff\xd8\xff"):
                ctype = "image/jpeg"
            elif head.startswith(b"RIFF") and head[8:12] == b"WEBP":
                ctype = "image/webp"
            elif head.startswith(b"BM"):
                ctype = "image/bmp"
            else:
                ctype = self.extensions_map.get(wp.suffix.lower()) or "image/jpeg"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(wp, "rb") as fh:
                while True:
                    chunk = fh.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _serve_file(self, file_path: Path) -> None:
        size = file_path.stat().st_size
        ctype = (
            self.extensions_map.get(file_path.suffix.lower())
            or mimetypes.guess_type(str(file_path))[0]
            or "application/octet-stream"
        )
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            with open(file_path, "rb") as fh:
                while True:
                    chunk = fh.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass

    def _serve_sse(self, channel: str) -> None:
        q = self.server_ref.subscribe(channel)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while not self.server_ref._stopping.is_set():
                try:
                    msg = q.get(timeout=10.0)
                    data = f"data: {msg}\n\n".encode("utf-8")
                except queue.Empty:
                    data = b": ping\n\n"
                self.wfile.write(data)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.server_ref.unsubscribe(channel, q)


class _QuietThreadingServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class LocalAssetServer:
    """Serves allowlisted assets and the token-protected localhost SSE/POST bridge on 127.0.0.1."""

    def __init__(self, root_dir: Path, models_dir: Path | None = None) -> None:
        self.root_dir = root_dir
        self.models_dir = models_dir if models_dir is not None else (root_dir / "models")
        self.port = _free_port()
        self.token = secrets.token_urlsafe(24)
        self._stopping = threading.Event()
        self._channels: dict[str, _EventChannel] = {
            "engine": _EventChannel(),
            "dashboard": _EventChannel(),
            "dashboard_host": _EventChannel(),
            "engine_host": _EventChannel(),
        }
        self._handlers_lock = threading.Lock()
        self._handlers: dict[str, Callable[[str, dict[str, Any]], None]] = {}

        handler = type(
            "_BoundIsolatedHandler",
            (_IsolatedHandler,),
            {
                "root_dir": root_dir,
                "models_dir": self.models_dir,
                "server_ref": self,
            },
        )
        self._server = _QuietThreadingServer(("127.0.0.1", self.port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def engine_url(self) -> str:
        return f"{self.base_url}/web/desktop_engine.html?t={self.token}"

    @property
    def dashboard_url(self) -> str:
        return f"{self.base_url}/web/dashboard.html?t={self.token}"

    def set_handler(self, channel: str, callback: Callable[[str, dict[str, Any]], None]) -> None:
        with self._handlers_lock:
            self._handlers[channel] = callback

    def dispatch(self, channel: str, action: str, payload: dict[str, Any]) -> bool:
        with self._handlers_lock:
            cb = self._handlers.get(channel)
        if cb is None:
            return False
        cb(action, payload)
        return True

    def subscribe(self, channel: str) -> queue.Queue[str]:
        return self._channels[channel].subscribe()

    def unsubscribe(self, channel: str, q: queue.Queue[str]) -> None:
        self._channels[channel].unsubscribe(q)

    def publish(self, channel: str, payload: dict[str, Any]) -> None:
        ch = self._channels.get(channel)
        if ch is not None:
            ch.publish(payload)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._server.shutdown()
        self._server.server_close()
