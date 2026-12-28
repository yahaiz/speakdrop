"""Streaming background downloader for TinyASR INT4 model weights."""

from __future__ import annotations

import os
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.config import MODELS_DIR

RAW_MODEL_BASE = "https://raw.githubusercontent.com/dkaraush/tinyasr/main/models"
CHUNK_SIZE = 128 * 1024  # 128 KB


class ModelDownloader(QObject):
    """Downloads a gzipped .tzf.gz model atomically into models/ with live progress."""

    progress = Signal(str, int, int)  # model_file, bytes_done, bytes_total
    finished = Signal(str)  # model_file
    failed = Signal(str, str)  # model_file, error_message

    def __init__(self, models_dir: Path = MODELS_DIR, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._models_dir = models_dir
        self._active: set[str] = set()
        self._lock = threading.Lock()

    def is_downloading(self, model_file: str) -> bool:
        with self._lock:
            return model_file in self._active

    def download(self, model_file: str) -> bool:
        with self._lock:
            if model_file in self._active:
                return False
            self._active.add(model_file)

        threading.Thread(target=self._worker, args=(model_file,), daemon=True).start()
        return True

    def _worker(self, model_file: str) -> None:
        self._models_dir.mkdir(parents=True, exist_ok=True)
        url = f"{RAW_MODEL_BASE}/{model_file}.gz"
        dest = self._models_dir / f"{model_file}.gz"
        part = self._models_dir / f"{model_file}.gz.part"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "TinyASR-Desktop/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                with open(part, "wb") as fh:
                    while True:
                        chunk = resp.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        fh.write(chunk)
                        done += len(chunk)
                        self.progress.emit(model_file, done, total)
            os.replace(part, dest)
            self.finished.emit(model_file)
        except Exception as exc:
            try:
                if part.exists():
                    part.unlink()
            except Exception:
                pass
            self.failed.emit(model_file, str(exc))
        finally:
            with self._lock:
                self._active.discard(model_file)
