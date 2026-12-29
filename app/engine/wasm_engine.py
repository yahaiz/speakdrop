"""WebView2-backed wrapper around the multi-threaded TinyASR WASM engine."""

from __future__ import annotations

import base64
import subprocess
import sys
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal

from app.server import LocalAssetServer


def _build_host_cmd(flag: str, url: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, flag, url]
    return [sys.executable, sys.argv[0], flag, url]


class TinyASRWasmEngine(QObject):
    """Qt wrapper around the local TinyASR WebAssembly runtime hosted in WebView2.

    Keeps downloaded INT4 models warm in memory for instant start/stop dictation.
    """

    ready = Signal(int)  # thread count
    model_loading = Signal(str)  # model file
    model_loaded = Signal(str, int)  # model file, ms
    session_started = Signal(str, str)  # model file, lang
    committed_text = Signal(str)
    partial_text = Signal(str)
    final_text = Signal(str)
    file_progress = Signal(float)
    file_done = Signal(str, list)  # text, words
    tr_partial = Signal(str, str)  # req_id, partial_text
    tr_done = Signal(str, str, int)  # req_id, text, ms
    tr_error = Signal(str, str)  # req_id, message
    error = Signal(str)
    _event_received = Signal(dict)  # marshal HTTP thread callbacks onto Qt main thread

    def __init__(self, server: LocalAssetServer, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = server
        self._ready = False
        self._loaded_models: set[str] = set()
        self._active_model: str | None = None
        self._active_lang: str | None = None
        self._pending_start: tuple[str, str] | None = None
        self._in_session = False

        self._event_received.connect(self._on_event)
        self._server.set_handler("engine", self._on_http_event)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = _build_host_cmd("--webview-engine", self._server.engine_url)
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )

    @property
    def is_ready(self) -> bool:
        return self._ready

    def is_model_loaded(self, model_file: str) -> bool:
        return model_file in self._loaded_models

    def _on_http_event(self, _action: str, payload: dict[str, Any]) -> None:
        self._event_received.emit(payload)

    def _send(self, cmd: str, **kwargs: Any) -> None:
        msg = {"cmd": cmd, **kwargs}
        self._server.publish("engine", msg)

    def load_model(self, model_file: str) -> None:
        if not self._ready:
            return
        if model_file in self._loaded_models:
            self.model_loaded.emit(model_file, 0)
            return
        self._send("loadModel", file=model_file)

    def start_session(self, model_file: str, lang: str) -> None:
        self._active_model = model_file
        self._active_lang = lang
        if not self._ready:
            self._pending_start = (model_file, lang)
            return
        if model_file not in self._loaded_models:
            self._pending_start = (model_file, lang)
            self.load_model(model_file)
            return
        self._pending_start = None
        self._in_session = True
        self._send("startSession", file=model_file, lang=lang)

    def push_audio(self, samples: np.ndarray) -> None:
        if not self._in_session or samples.size == 0:
            return
        pcm = np.ascontiguousarray(samples, dtype=np.float32)
        b64 = base64.b64encode(pcm.tobytes()).decode("ascii")
        self._send("pushAudioBase64", b64=b64)

    def stop_session(self) -> None:
        self._pending_start = None
        if not self._in_session:
            return
        self._in_session = False
        self._send("stopSession")

    def transcribe_pcm_file(self, model_file: str, lang: str, pcm: np.ndarray) -> None:
        if not self._ready:
            self.error.emit("Engine is not ready yet.")
            return
        if model_file not in self._loaded_models:
            self.error.emit(f"Model {model_file} is not loaded yet.")
            return
        arr = np.ascontiguousarray(pcm, dtype=np.float32)
        self._send("beginFile")
        # Send in ~2s slices (32000 floats) so each SSE message stays small and responsive.
        step = 32000
        for i in range(0, arr.size, step):
            chunk = arr[i : i + step]
            b64 = base64.b64encode(chunk.tobytes()).decode("ascii")
            self._send("appendFileChunkBase64", b64=b64)
        self._send("runFile", file=model_file, lang=lang)

    def translate_text(self, req_id: str, text: str, src: str, tgt: str, ctrl: int = 0) -> None:
        self._send("translateText", id=req_id, text=text, src=src, tgt=tgt, ctrl=ctrl)

    def shutdown(self) -> None:
        self._in_session = False
        self._server.publish("engine_host", {"cmd": "shutdown"})
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except Exception:
                    pass

    def _on_event(self, payload: dict[str, Any]) -> None:
        etype = payload.get("type")
        if etype == "ready":
            self._ready = True
            self.ready.emit(int(payload.get("threads", 1)))
            if self._pending_start:
                mf, lg = self._pending_start
                self.start_session(mf, lg)
        elif etype == "model_loading":
            self.model_loading.emit(str(payload.get("file", "")))
        elif etype == "model_loaded":
            mf = str(payload.get("file", ""))
            self._loaded_models.add(mf)
            self.model_loaded.emit(mf, int(payload.get("ms", 0)))
            if self._pending_start and self._pending_start[0] == mf:
                _, lg = self._pending_start
                self._pending_start = None
                self.start_session(mf, lg)
        elif etype == "started":
            self.session_started.emit(
                str(payload.get("file", "")),
                str(payload.get("lang", "")),
            )
        elif etype == "committed":
            chunk = str(payload.get("text", "")).strip()
            if chunk:
                self.committed_text.emit(chunk)
        elif etype == "file_progress":
            self.file_progress.emit(float(payload.get("done", 0.0)))
        elif etype == "file_done":
            self.file_done.emit(
                str(payload.get("text", "")).strip(),
                list(payload.get("words") or []),
            )
        elif etype == "tr_partial":
            self.tr_partial.emit(str(payload.get("id", "")), str(payload.get("text", "")))
        elif etype == "tr_done":
            self.tr_done.emit(
                str(payload.get("id", "")),
                str(payload.get("text", "")),
                int(payload.get("ms", 0)),
            )
        elif etype == "tr_error":
            self.tr_error.emit(str(payload.get("id", "")), str(payload.get("message", "Translation error")))
        elif etype == "transcript":
            text = str(payload.get("text", "")).strip()
            if payload.get("is_final"):
                self.final_text.emit(text)
            else:
                self.partial_text.emit(text)
        elif etype == "error":
            self.error.emit(str(payload.get("message", "Unknown engine error")))
