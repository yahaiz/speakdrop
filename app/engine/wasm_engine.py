"""Hidden QWebEngineView hosting the multi-threaded TinyASR WASM engine."""

from __future__ import annotations

import base64
import json
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView


class _EngineBridge(QObject):
    event_received = Signal(dict)

    @Slot(str)
    def onEngineEvent(self, raw_json: str) -> None:  # noqa: N802
        try:
            payload = json.loads(raw_json)
            if isinstance(payload, dict):
                self.event_received.emit(payload)
        except Exception:
            pass


class TinyASRWasmEngine(QObject):
    """Qt wrapper around the local TinyASR WebAssembly runtime.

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
    error = Signal(str)

    def __init__(self, engine_url: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._engine_url = engine_url
        self._ready = False
        self._loaded_models: set[str] = set()
        self._active_model: str | None = None
        self._active_lang: str | None = None
        self._pending_start: tuple[str, str] | None = None
        self._in_session = False

        self._view = QWebEngineView()
        self._view.setWindowTitle("TinyASR Engine (Hidden)")
        self._view.resize(1, 1)

        self._channel = QWebChannel(self._view.page())
        self._bridge = _EngineBridge(self)
        self._bridge.event_received.connect(self._on_event)
        self._channel.registerObject("bridge", self._bridge)
        self._view.page().setWebChannel(self._channel)

        self._view.load(QUrl(self._engine_url))

    @property
    def is_ready(self) -> bool:
        return self._ready

    def is_model_loaded(self, model_file: str) -> bool:
        return model_file in self._loaded_models

    def _run_js(self, script: str) -> None:
        self._view.page().runJavaScript(script)

    def load_model(self, model_file: str) -> None:
        if not self._ready:
            return
        if model_file in self._loaded_models:
            self.model_loaded.emit(model_file, 0)
            return
        js_file = json.dumps(model_file)
        self._run_js(f"window.TinyASREngine && window.TinyASREngine.loadModel({js_file});")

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
        self._run_js(
            f"window.TinyASREngine.startSession({json.dumps(model_file)}, {json.dumps(lang)});"
        )

    def push_audio(self, samples: np.ndarray) -> None:
        if not self._in_session or samples.size == 0:
            return
        pcm = np.ascontiguousarray(samples, dtype=np.float32)
        b64 = base64.b64encode(pcm.tobytes()).decode("ascii")
        self._run_js(f'window.TinyASREngine.pushAudioBase64("{b64}");')

    def stop_session(self) -> None:
        self._pending_start = None
        if not self._in_session:
            return
        self._in_session = False
        self._run_js("window.TinyASREngine.stopSession();")

    def transcribe_pcm_file(self, model_file: str, lang: str, pcm: np.ndarray) -> None:
        if not self._ready:
            self.error.emit("Engine is not ready yet.")
            return
        if model_file not in self._loaded_models:
            self.error.emit(f"Model {model_file} is not loaded yet.")
            return
        arr = np.ascontiguousarray(pcm, dtype=np.float32)
        self._run_js("window.TinyASREngine.beginFile();")
        # Send in ~2s slices (32000 floats) so each JS call stays small and responsive.
        step = 32000
        for i in range(0, arr.size, step):
            chunk = arr[i : i + step]
            b64 = base64.b64encode(chunk.tobytes()).decode("ascii")
            self._run_js(f'window.TinyASREngine.appendFileChunkBase64("{b64}");')
        self._run_js(f"window.TinyASREngine.runFile({json.dumps(model_file)}, {json.dumps(lang)});")

    def shutdown(self) -> None:
        self._in_session = False
        self._view.close()
        self._view.deleteLater()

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
        elif etype == "transcript":
            text = str(payload.get("text", "")).strip()
            if payload.get("is_final"):
                self.final_text.emit(text)
            else:
                self.partial_text.emit(text)
        elif etype == "error":
            self.error.emit(str(payload.get("message", "Unknown engine error")))
