"""In-process localhost HTTP server with COOP/COEP headers for multi-threaded WASM."""

from __future__ import annotations

import http.server
import socket
import threading
from pathlib import Path


class _IsolatedHandler(http.server.SimpleHTTPRequestHandler):
    root_dir: Path = Path(".")

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".wasm": "application/wasm",
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".html": "text/html; charset=utf-8",
        ".tzf": "application/octet-stream",
        ".gz": "application/octet-stream",
        ".onnx": "application/octet-stream",
        ".tpar": "application/octet-stream",
        ".bin": "application/octet-stream",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(self.root_dir), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # Silence per-request stdout noise inside the desktop app.
        return


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LocalAssetServer:
    """Serves `web/` and `models/` over 127.0.0.1 on a free ephemeral port."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.port = _free_port()
        handler = type(
            "_BoundIsolatedHandler",
            (_IsolatedHandler,),
            {"root_dir": root_dir},
        )
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def engine_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/web/desktop_engine.html"

    @property
    def dashboard_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/web/dashboard.html"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
