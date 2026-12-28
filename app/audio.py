"""Microphone capture (16 kHz mono float32) with live RMS metering and soft sound cues."""

from __future__ import annotations

import threading
import winsound
from collections.abc import Callable

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

TARGET_RATE = 16000
CHUNK_SAMPLES = 640  # 40 ms at 16 kHz


def list_input_devices() -> list[tuple[int, str]]:
    """Return available microphone input devices as (index, name)."""
    devices: list[tuple[int, str]] = []
    try:
        for idx, info in enumerate(sd.query_devices()):
            if info.get("max_input_channels", 0) > 0:
                name = str(info.get("name", f"Device {idx}")).strip()
                devices.append((idx, name))
    except Exception:
        pass
    return devices


def play_cue(kind: str, enabled: bool = True) -> None:
    """Play a brief, non-blocking soft cue tone."""
    if not enabled:
        return

    def _beep() -> None:
        try:
            if kind == "start":
                winsound.Beep(660, 55)
            elif kind == "done":
                winsound.Beep(880, 65)
            elif kind == "cancel":
                winsound.Beep(380, 60)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


class MicRecorder(QObject):
    """Captures mono audio from the chosen microphone and resamples to 16 kHz."""

    chunk_ready = Signal(object)  # numpy float32 array (16 kHz)
    level_changed = Signal(float)  # normalized 0.0 .. 1.0 RMS
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._stream: sd.InputStream | None = None
        self._lock = threading.Lock()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._device_rate = TARGET_RATE
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self, device: int | None = None) -> bool:
        self.stop()
        try:
            rate = TARGET_RATE
            try:
                sd.check_input_settings(device=device, samplerate=TARGET_RATE, channels=1)
            except Exception:
                info = sd.query_devices(device, "input")
                rate = int(info.get("default_samplerate", 48000))

            self._device_rate = rate
            self._buffer = np.zeros(0, dtype=np.float32)
            self._running = True

            self._stream = sd.InputStream(
                device=device,
                samplerate=rate,
                channels=1,
                dtype="float32",
                blocksize=int(rate * 0.04),
                callback=self._callback,
            )
            self._stream.start()
            return True
        except Exception as exc:
            self._running = False
            self.error.emit(str(exc))
            return False

    def stop(self) -> None:
        self._running = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            if self._buffer.size > 0:
                self.chunk_ready.emit(self._buffer.copy())
            self._buffer = np.zeros(0, dtype=np.float32)
        self.level_changed.emit(0.0)

    def _callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:  # noqa: ANN001
        if not self._running:
            return
        mono = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(mono * mono) + 1e-12))
        level = min(1.0, max(0.0, (rms - 0.004) * 9.0))
        self.level_changed.emit(level)

        if self._device_rate != TARGET_RATE and mono.size > 1:
            target_len = max(1, int(round(mono.size * TARGET_RATE / self._device_rate)))
            xp = np.linspace(0.0, 1.0, mono.size, dtype=np.float32)
            x = np.linspace(0.0, 1.0, target_len, dtype=np.float32)
            mono = np.interp(x, xp, mono).astype(np.float32)

        emit_chunks: list[np.ndarray] = []
        with self._lock:
            self._buffer = np.concatenate([self._buffer, mono])
            while self._buffer.size >= CHUNK_SAMPLES:
                emit_chunks.append(self._buffer[:CHUNK_SAMPLES].copy())
                self._buffer = self._buffer[CHUNK_SAMPLES:]

        for ch in emit_chunks:
            self.chunk_ready.emit(ch)
