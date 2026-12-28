"""Microphone capture (16 kHz mono float32) with live RMS metering and soft sound cues."""

from __future__ import annotations

import io
import threading
import wave
import winsound
from collections.abc import Callable

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

TARGET_RATE = 16000
CHUNK_SAMPLES = 640  # 40 ms at 16 kHz
_CUE_CACHE: dict[str, bytes] = {}


def _synth_chime_wav(notes: list[tuple[float, float, float]], rate: int = 44100) -> bytes:
    """Synthesize a soft, warm sine-wave chime into an in-memory 16-bit WAV.

    Each note tuple is (frequency_hz, start_sec, duration_sec).
    """
    total_sec = max(start + dur for _, start, dur in notes) + 0.04
    t_all = np.linspace(0.0, total_sec, int(rate * total_sec), endpoint=False, dtype=np.float32)
    mix = np.zeros_like(t_all)

    for freq, start, dur in notes:
        i0 = int(start * rate)
        n = int(dur * rate)
        t = np.arange(n, dtype=np.float32) / rate
        # Soft attack (8ms) and smooth exponential decay (no clicks).
        attack = np.minimum(1.0, t / 0.008)
        decay = np.exp(-t * (5.2 / max(0.05, dur)))
        env = attack * decay
        tone = np.sin(2.0 * np.pi * freq * t) + 0.16 * np.sin(2.0 * np.pi * (freq * 2.0) * t)
        mix[i0 : i0 + n] += tone * env

    # Keep volume gentle and pleasant.
    peak = float(np.max(np.abs(mix)) + 1e-9)
    samples = np.clip((mix / peak) * 0.22, -1.0, 1.0)
    pcm = (samples * 32767.0).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _get_cue_wav(kind: str) -> bytes | None:
    if kind in _CUE_CACHE:
        return _CUE_CACHE[kind]
    presets = {
        "start": [(523.25, 0.0, 0.14), (659.25, 0.045, 0.16)],   # Soft C5 -> E5
        "done": [(783.99, 0.0, 0.16), (1046.50, 0.05, 0.22)],   # Gentle G5 -> C6
        "cancel": [(493.88, 0.0, 0.11), (392.00, 0.045, 0.14)], # Muted B4 -> G4
    }
    notes = presets.get(kind)
    if not notes:
        return None
    wav_bytes = _synth_chime_wav(notes)
    _CUE_CACHE[kind] = wav_bytes
    return wav_bytes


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
    """Play a gentle, non-blocking synthesized chime."""
    if not enabled:
        return
    wav_bytes = _get_cue_wav(kind)
    if not wav_bytes:
        return

    def _play() -> None:
        try:
            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
        except Exception:
            pass

    threading.Thread(target=_play, daemon=True).start()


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
