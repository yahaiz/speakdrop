"""Streaming background downloader for TinyASR INT4 model weights and helper files."""

from __future__ import annotations

import os
import re
import threading
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.config import MODELS_DIR

RAW_MODEL_BASE = "https://raw.githubusercontent.com/dkaraush/tinyasr/main/models"
CHUNK_SIZE = 128 * 1024  # 128 KB
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def is_safe_model_name(name: str) -> bool:
    return bool(name) and ".." not in name and bool(_SAFE_NAME_RE.match(name))


class ModelDownloader(QObject):
    """Downloads gzipped .tzf.gz models and helper assets atomically into models/."""

    progress = Signal(str, int, int)  # key, bytes_done, bytes_total
    finished = Signal(str)  # key
    cancelled = Signal(str)  # key
    failed = Signal(str, str)  # key, error_message

    def __init__(self, models_dir: Path = MODELS_DIR, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._models_dir = models_dir
        self._active: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def is_downloading(self, model_file: str) -> bool:
        with self._lock:
            return model_file in self._active

    def cancel(self, key: str) -> bool:
        with self._lock:
            ev = self._active.get(key)
            if ev is None:
                return False
            ev.set()
            return True

    def download(self, model_file: str) -> bool:
        """Download a speech model such as 'en-fa.tzf' (fetches 'en-fa.tzf.gz')."""
        if not is_safe_model_name(model_file):
            self.failed.emit(model_file, "Invalid model filename.")
            return False
        return self._start(model_file, f"{model_file}.gz")

    def download_raw(self, filename: str) -> bool:
        """Download an exact helper filename such as 'silero_vad.onnx.gz'."""
        if not is_safe_model_name(filename):
            self.failed.emit(filename, "Invalid filename.")
            return False
        return self._start(filename, filename)

    def _start(self, key: str, remote_name: str) -> bool:
        cancel_ev = threading.Event()
        with self._lock:
            if key in self._active:
                return False
            self._active[key] = cancel_ev

        threading.Thread(target=self._worker, args=(key, remote_name, cancel_ev), daemon=True).start()
        return True

    def _worker(self, key: str, remote_name: str, cancel_ev: threading.Event) -> None:
        self._models_dir.mkdir(parents=True, exist_ok=True)
        url = f"{RAW_MODEL_BASE}/{remote_name}"
        dest = self._models_dir / remote_name
        part = self._models_dir / f"{remote_name}.part"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SpeakDrop/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                last_emit = 0.0
                with open(part, "wb") as fh:
                    while True:
                        if cancel_ev.is_set():
                            raise InterruptedError("cancelled")
                        chunk = resp.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        now = time.monotonic()
                        if now - last_emit >= 0.15 or (total > 0 and done >= total):
                            self.progress.emit(key, done, total)
                            last_emit = now
            if cancel_ev.is_set():
                raise InterruptedError("cancelled")
            os.replace(part, dest)
            self.finished.emit(key)
        except InterruptedError:
            try:
                if part.exists():
                    part.unlink()
            except Exception:
                pass
            self.cancelled.emit(key)
        except Exception as exc:
            try:
                if part.exists():
                    part.unlink()
            except Exception:
                pass
            self.failed.emit(key, str(exc))
        finally:
            with self._lock:
                self._active.pop(key, None)
