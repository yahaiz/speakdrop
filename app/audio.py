"""Microphone capture (16 kHz mono float32) and stereo procedural micro-earcons."""

from __future__ import annotations

import io
import threading
import wave
import winsound

import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal

TARGET_RATE = 16000
CHUNK_SAMPLES = 640  # 40 ms at 16 kHz
SAMPLE_RATE = 44100
SOUND_PACKS = ("bubble", "wood", "glass", "click")
_CUE_CACHE: dict[tuple[str, str, int], bytes] = {}


def _one_pole_lowpass(sig: np.ndarray, cutoff_hz: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    """Gentle one-pole low-pass filter to roll off harsh high frequencies."""
    dt = 1.0 / rate
    rc = 1.0 / (2.0 * np.pi * max(40.0, cutoff_hz))
    alpha = dt / (rc + dt)
    out = np.empty_like(sig)
    prev = 0.0
    for i in range(sig.size):
        prev += alpha * (float(sig[i]) - prev)
        out[i] = prev
    return out


def _synth_voice(
    f_start: float,
    f_end: float,
    dur: float,
    overtone: float = 0.0,
    attack_s: float = 0.005,
    decay_k: float = 8.0,
    rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Generate a smooth pitch-bent voice with damped harmonic warmth."""
    n = max(1, int(rate * dur))
    t = np.arange(n, dtype=np.float32) / rate
    # Smooth exponential pitch glide
    k = min(1.0, 1.0)
    frac = 1.0 - np.exp(-t / max(0.012, dur * 0.35))
    freqs = f_start + (f_end - f_start) * frac
    phase = 2.0 * np.pi * np.cumsum(freqs) / rate
    attack = np.minimum(1.0, t / max(0.001, attack_s))
    env = attack * np.exp(-t * decay_k)
    sig = np.sin(phase) * env
    if overtone > 0.0:
        sig += np.sin(phase * 2.0) * overtone * (attack * np.exp(-t * decay_k * 2.1))
    return sig.astype(np.float32)


def _to_stereo_wav(mono: np.ndarray, cutoff_hz: float, volume: float, tail_ms: float = 15.0) -> bytes:
    """Filter mono signal, add subtle stereo room width, normalize, and encode WAV."""
    filtered = _one_pole_lowpass(mono, cutoff_hz)
    delay_l = int(SAMPLE_RATE * (tail_ms / 1000.0))
    delay_r = int(SAMPLE_RATE * ((tail_ms + 5.0) / 1000.0))
    pad = delay_r + 128

    left = np.zeros(filtered.size + pad, dtype=np.float32)
    right = np.zeros(filtered.size + pad, dtype=np.float32)
    left[: filtered.size] += filtered
    right[: filtered.size] += filtered
    # Soft decorrelated micro-reflection (-19 dB)
    left[delay_l : delay_l + filtered.size] += filtered * 0.11
    right[delay_r : delay_r + filtered.size] += filtered * 0.10

    peak = float(max(np.max(np.abs(left)), np.max(np.abs(right)), 1e-9))
    gain = min(0.32, max(0.0, volume) * 0.30)
    left = np.clip((left / peak) * gain, -1.0, 1.0)
    right = np.clip((right / peak) * gain, -1.0, 1.0)

    stereo = np.column_stack((left, right)).reshape(-1)
    pcm = (stereo * 32767.0).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _mix_at(base: np.ndarray, voice: np.ndarray, offset_s: float) -> np.ndarray:
    i0 = int(offset_s * SAMPLE_RATE)
    end = i0 + voice.size
    if end > base.size:
        grown = np.zeros(end, dtype=np.float32)
        grown[: base.size] = base
        base = grown
    base[i0:end] += voice
    return base


def _build_cue_wav(pack: str, kind: str, volume: float) -> bytes:
    pack = pack if pack in SOUND_PACKS else "bubble"
    vol_bucket = int(round(max(0.0, min(1.0, volume)) * 20)) * 5  # cache at 5% steps
    key = (pack, kind, vol_bucket)
    if key in _CUE_CACHE:
        return _CUE_CACHE[key]

    mix = np.zeros(1, dtype=np.float32)
    cutoff = 2400.0
    tail_ms = 14.0

    if pack == "bubble":
        cutoff, tail_ms = 2100.0, 16.0
        if kind == "start":
            mix = _mix_at(mix, _synth_voice(300, 520, 0.085, overtone=0.06, attack_s=0.006, decay_k=22.0), 0.0)
        elif kind == "done":
            mix = _mix_at(mix, _synth_voice(460, 620, 0.09, overtone=0.08, attack_s=0.005, decay_k=20.0), 0.0)
            mix = _mix_at(mix, _synth_voice(620, 740, 0.11, overtone=0.05, attack_s=0.005, decay_k=18.0), 0.045)
        else:
            mix = _mix_at(mix, _synth_voice(420, 270, 0.075, overtone=0.04, attack_s=0.005, decay_k=26.0), 0.0)

    elif pack == "wood":
        cutoff, tail_ms = 1450.0, 13.0
        if kind == "start":
            mix = _mix_at(mix, _synth_voice(310, 290, 0.095, overtone=0.14, attack_s=0.002, decay_k=28.0), 0.0)
        elif kind == "done":
            mix = _mix_at(mix, _synth_voice(330, 315, 0.085, overtone=0.12, attack_s=0.002, decay_k=30.0), 0.0)
            mix = _mix_at(mix, _synth_voice(440, 420, 0.115, overtone=0.10, attack_s=0.002, decay_k=24.0), 0.055)
        else:
            mix = _mix_at(mix, _synth_voice(260, 210, 0.09, overtone=0.12, attack_s=0.002, decay_k=30.0), 0.0)

    elif pack == "glass":
        cutoff, tail_ms = 3200.0, 20.0
        if kind == "start":
            mix = _mix_at(mix, _synth_voice(660, 680, 0.18, overtone=0.18, attack_s=0.004, decay_k=12.0), 0.0)
        elif kind == "done":
            mix = _mix_at(mix, _synth_voice(740, 745, 0.17, overtone=0.14, attack_s=0.004, decay_k=13.0), 0.0)
            mix = _mix_at(mix, _synth_voice(987, 992, 0.24, overtone=0.12, attack_s=0.004, decay_k=10.0), 0.055)
        else:
            mix = _mix_at(mix, _synth_voice(520, 470, 0.14, overtone=0.10, attack_s=0.004, decay_k=16.0), 0.0)

    else:  # "click"
        cutoff, tail_ms = 1900.0, 8.0
        if kind == "start":
            mix = _mix_at(mix, _synth_voice(580, 400, 0.024, overtone=0.15, attack_s=0.001, decay_k=85.0), 0.0)
        elif kind == "done":
            mix = _mix_at(mix, _synth_voice(720, 520, 0.022, overtone=0.12, attack_s=0.001, decay_k=90.0), 0.0)
            mix = _mix_at(mix, _synth_voice(900, 680, 0.024, overtone=0.10, attack_s=0.001, decay_k=85.0), 0.032)
        else:
            mix = _mix_at(mix, _synth_voice(400, 250, 0.022, overtone=0.12, attack_s=0.001, decay_k=90.0), 0.0)

    wav_bytes = _to_stereo_wav(mix, cutoff_hz=cutoff, volume=vol_bucket / 100.0, tail_ms=tail_ms)
    _CUE_CACHE[key] = wav_bytes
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


def play_cue(kind: str, enabled: bool = False, pack: str = "bubble", volume: float = 0.45) -> None:
    """Play a gentle, non-blocking stereo micro-earcon."""
    if not enabled or volume <= 0.0:
        return
    wav_bytes = _build_cue_wav(pack, kind, volume)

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
