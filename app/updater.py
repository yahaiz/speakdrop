"""In-app GitHub update checker and fast-forward updater for yahaiz/speakdrop."""

from __future__ import annotations

import json
import re
import subprocess
import threading
import urllib.request
from pathlib import Path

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


class AppUpdater(QObject):
    """Checks GitHub Releases for newer versions and applies updates via git pull."""

    update_checked = Signal(dict)  # {status: "latest"|"available"|"no_release"|"error", version, url, message}
    update_finished = Signal(bool, str)  # ok, message

    def __init__(self, repo_dir: Path = ROOT_DIR, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._repo_dir = repo_dir

    def check(self) -> None:
        threading.Thread(target=self._check_worker, daemon=True).start()

    def apply_update(self) -> None:
        threading.Thread(target=self._pull_worker, daemon=True).start()

    def _check_worker(self) -> None:
        try:
            req = urllib.request.Request(
                RELEASES_API,
                headers={
                    "User-Agent": "SpeakDrop/1.0",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name") or "").strip()
            html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases")
            if not tag:
                self.update_checked.emit({"status": "no_release", "version": __version__, "url": html_url})
                return
            if is_newer_version(tag, __version__):
                self.update_checked.emit({"status": "available", "version": tag, "url": html_url})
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

    def _pull_worker(self) -> None:
        if not (self._repo_dir / ".git").exists():
            self.update_finished.emit(False, "Not a git installation.")
            return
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
