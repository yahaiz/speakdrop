"""In-app GitHub update checker with silent Inno Setup updater + SHA-256 verification."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from app import __version__
from app.config import ROOT_DIR

GITHUB_REPO = "yahaiz/speakdrop"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def _parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:3]) if nums else (0,)


def is_newer_version(latest: str, current: str = __version__) -> bool:
    return _parse_version(latest) > _parse_version(current)


def find_setup_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the SpeakDrop-Setup-*.exe installer asset from a GitHub Release."""
    for asset in assets or []:
        name = str(asset.get("name") or "")
        if name.startswith("SpeakDrop-Setup-") and name.lower().endswith(".exe"):
            return asset
    return None


def extract_sha256_digest(asset: dict[str, Any]) -> str:
    """Extract lowercase hex SHA-256 from GitHub's asset `digest` field if present."""
    digest = str(asset.get("digest") or "").strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[len("sha256:") :]
    return digest if re.fullmatch(r"[0-9a-f]{64}", digest) else ""


def verify_sha256(file_path: Path, expected_hex: str) -> bool:
    """Verify a downloaded file matches the expected SHA-256 hex digest."""
    expected = (expected_hex or "").strip().lower()
    if not expected:
        return True
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(256 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest() == expected


def is_frozen_install() -> bool:
    return bool(getattr(sys, "frozen", False))


class AppUpdater(QObject):
    """Checks GitHub Releases and runs the official Setup installer silently (or git pull in dev)."""

    update_checked = Signal(dict)
    update_progress = Signal(int, int)  # done, total
    update_finished = Signal(bool, str)  # ok, message
    restart_requested = Signal()  # emitted after launching silent Setup so the app exits cleanly

    def __init__(self, repo_dir: Path = ROOT_DIR, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._repo_dir = repo_dir
        self._latest_release_url: str = f"https://github.com/{GITHUB_REPO}/releases"
        self._latest_setup_url: str = ""
        self._latest_setup_name: str = ""
        self._latest_setup_sha256: str = ""

    def check(self) -> None:
        threading.Thread(target=self._check_worker, daemon=True).start()

    def apply_update(self) -> None:
        if is_frozen_install():
            threading.Thread(target=self._setup_worker, daemon=True).start()
        elif (self._repo_dir / ".git").exists():
            threading.Thread(target=self._pull_worker, daemon=True).start()
        else:
            webbrowser.open(self._latest_release_url)
            self.update_finished.emit(True, "Opened releases page.")

    def _check_worker(self) -> None:
        try:
            req = urllib.request.Request(
                RELEASES_API,
                headers={
                    "User-Agent": f"SpeakDrop/{__version__}",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            tag = str(data.get("tag_name") or "").strip()
            html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases")
            setup = find_setup_asset(data.get("assets") or [])
            self._latest_release_url = html_url
            self._latest_setup_url = str(setup.get("browser_download_url") or "") if setup else ""
            self._latest_setup_name = str(setup.get("name") or "SpeakDrop-Setup.exe") if setup else ""
            self._latest_setup_sha256 = extract_sha256_digest(setup) if setup else ""
            setup_size_mb = round(float(setup.get("size") or 0) / (1024 * 1024), 1) if setup else 0.0

            if not tag:
                self.update_checked.emit({"status": "no_release", "version": __version__, "url": html_url})
                return

            if is_newer_version(tag, __version__):
                mode = (
                    "setup"
                    if (is_frozen_install() and self._latest_setup_url)
                    else ("git" if (self._repo_dir / ".git").exists() else "release")
                )
                self.update_checked.emit(
                    {
                        "status": "available",
                        "version": tag,
                        "url": html_url,
                        "mode": mode,
                        "size_mb": setup_size_mb,
                    }
                )
            else:
                self.update_checked.emit({"status": "latest", "version": __version__, "url": html_url})
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self.update_checked.emit(
                    {
                        "status": "latest",
                        "version": __version__,
                        "url": f"https://github.com/{GITHUB_REPO}",
                    }
                )
            else:
                self.update_checked.emit({"status": "error", "message": f"HTTP {exc.code}"})
        except Exception as exc:
            self.update_checked.emit({"status": "error", "message": str(exc)})

    def _setup_worker(self) -> None:
        """Download SpeakDrop-Setup-*.exe, verify SHA-256 if provided, and run it silently."""
        if not self._latest_setup_url:
            webbrowser.open(self._latest_release_url)
            self.update_finished.emit(True, "Opened releases page.")
            return

        tmp_dir = Path(tempfile.gettempdir()) / "speakdrop_update"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(self._latest_setup_name).name or "SpeakDrop-Setup.exe"
        setup_path = tmp_dir / safe_name

        try:
            req = urllib.request.Request(
                self._latest_setup_url,
                headers={"User-Agent": f"SpeakDrop/{__version__}"},
            )
            with urllib.request.urlopen(req, timeout=120) as resp, open(setup_path, "wb") as out:
                total = int(resp.headers.get("Content-Length") or 0)
                done = 0
                last_pct = -1
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    pct = int((done / total) * 100) if total > 0 else 0
                    if pct != last_pct or (total > 0 and done >= total):
                        last_pct = pct
                        self.update_progress.emit(done, total)

            if self._latest_setup_sha256 and not verify_sha256(setup_path, self._latest_setup_sha256):
                try:
                    setup_path.unlink(missing_ok=True)
                except Exception:
                    pass
                self.update_finished.emit(False, "SHA-256 verification failed.")
                return

            subprocess.Popen([str(setup_path), "/SILENT", "/CLOSEAPPLICATIONS"])
            self.update_finished.emit(True, "Installing update and restarting...")
            self.restart_requested.emit()
        except Exception as exc:
            self.update_finished.emit(False, str(exc))

    def _pull_worker(self) -> None:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["git", "pull", "--ff-only", "origin", "main"],
                cwd=str(self._repo_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                text=True,
                check=False,
            )
            if proc.returncode == 0:
                self.update_finished.emit(True, proc.stdout.strip() or "Updated.")
            else:
                self.update_finished.emit(False, proc.stderr.strip() or "Update failed.")
        except Exception as exc:
            self.update_finished.emit(False, str(exc))
