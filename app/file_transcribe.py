"""Decode audio/video files to 16 kHz mono float32 PCM (built-in WAV + optional ffmpeg)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

from app.config import ROOT_DIR

SUPPORTED_EXTENSIONS = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus", ".mp4", ".webm", ".mkv", ".mov")


def find_ffmpeg() -> str | None:
    """Prefer a bundled ffmpeg.exe in SpeakDrop/bin (or root), then system PATH."""
    for candidate in (ROOT_DIR / "bin" / "ffmpeg.exe", ROOT_DIR / "ffmpeg.exe"):
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")


def get_ffmpeg_status() -> dict[str, Any]:
    path = find_ffmpeg()
    return {"available": path is not None, "path": path}


def _resample_linear(pcm: np.ndarray, src_rate: int, dst_rate: int = 16000) -> np.ndarray:
    if src_rate == dst_rate or pcm.size == 0:
        return pcm.astype(np.float32, copy=False)
    ratio = dst_rate / float(src_rate)
    out_len = max(1, int(round(pcm.size * ratio)))
    x_old = np.linspace(0.0, 1.0, num=pcm.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.interp(x_new, x_old, pcm).astype(np.float32)


def decode_wav_to_pcm16k(path: str | Path) -> np.ndarray:
    """Pure-Python PCM WAV decoder (8/16/24/32-bit, mono/multi-channel -> 16 kHz mono float32)."""
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if not raw:
        raise RuntimeError("No audio samples found in WAV file.")

    if sample_width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sample_width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sample_width == 3:
        usable = (len(raw) // 3) * 3
        b = np.frombuffer(raw[:usable], dtype=np.uint8).reshape(-1, 3)
        signed = (
            b[:, 0].astype(np.int32)
            | (b[:, 1].astype(np.int32) << 8)
            | (b[:, 2].astype(np.int32) << 16)
        )
        signed = np.where(signed & 0x800000, signed - 0x1000000, signed)
        data = signed.astype(np.float32) / 8388608.0
    elif sample_width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise RuntimeError(f"Unsupported WAV sample width: {sample_width} bytes.")

    if channels > 1:
        usable_samples = (data.size // channels) * channels
        data = data[:usable_samples].reshape(-1, channels).mean(axis=1)

    return _resample_linear(data, sample_rate, 16000)


def decode_media_to_pcm16k(
    path: str | Path,
    cancel_event: threading.Event | None = None,
) -> np.ndarray:
    """Return 16 kHz mono float32 samples from WAV (built-in) or any ffmpeg-supported format."""
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"File not found: {src}")

    if src.suffix.lower() == ".wav":
        try:
            pcm = decode_wav_to_pcm16k(src)
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Cancelled")
            return pcm
        except (wave.Error, EOFError, ValueError):
            # Fall through to ffmpeg for IEEE float / compressed / unusual WAV variants.
            pass

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg is required for this format (WAV works built-in). "
            "Install FFmpeg or place ffmpeg.exe in SpeakDrop\\bin."
        )

    cmd = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "-ac",
        "1",
        "-ar",
        "16000",
        "pipe:1",
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=creationflags,
    )
    out_chunks: list[bytes] = []
    err_chunks: list[bytes] = []

    def _read_stream(stream, buf: list[bytes]) -> None:  # noqa: ANN001
        if stream is None:
            return
        while True:
            data = stream.read(65536)
            if not data:
                break
            buf.append(data)

    t_out = threading.Thread(target=_read_stream, args=(proc.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_read_stream, args=(proc.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()

    while proc.poll() is None:
        if cancel_event:
            if cancel_event.wait(0.1):
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                raise RuntimeError("Cancelled")
        else:
            time.sleep(0.1)

    t_out.join(timeout=2)
    t_err.join(timeout=2)

    if proc.returncode != 0:
        err = b"".join(err_chunks).decode("utf-8", errors="replace").strip()
        raise RuntimeError(err or "ffmpeg failed to decode media file.")

    pcm = np.frombuffer(b"".join(out_chunks), dtype=np.float32).copy()
    if pcm.size == 0:
        raise RuntimeError("No audio stream found in file.")
    return pcm
