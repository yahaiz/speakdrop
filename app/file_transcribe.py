"""Decode audio/video files to 16 kHz mono float32 PCM using ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

SUPPORTED_EXTENSIONS = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".opus", ".mp4", ".webm", ".mkv", ".mov")


def find_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def decode_media_to_pcm16k(path: str | Path) -> np.ndarray:
    """Return 16 kHz mono float32 samples from any audio/video file supported by ffmpeg."""
    src = Path(path)
    if not src.exists():
        raise FileNotFoundError(f"File not found: {src}")

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed or not in PATH.")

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
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=creationflags,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(err or "ffmpeg failed to decode media file.")

    pcm = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if pcm.size == 0:
        raise RuntimeError("No audio stream found in file.")
    return pcm
