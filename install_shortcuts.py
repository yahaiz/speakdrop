"""Build Windows .ico from SpeakDrop's logo and install Desktop + Start Menu shortcuts."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "docs" / "assets"
LOGO_PNG = ASSETS / "speakdrop-logo.png"
ICON_PATH = ASSETS / "speakdrop.ico"


def build_icon_from_logo(logo_path: Path, icon_path: Path) -> Path:
    if not logo_path.exists():
        raise FileNotFoundError(f"Logo not found: {logo_path}")
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(str(logo_path)).convert("RGBA")
    im.save(
        str(icon_path),
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return icon_path


def create_shortcut(lnk_path: Path, target: str, args: str, work_dir: Path, icon: Path) -> None:
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{target.replace(chr(39), chr(39)*2)}'; "
        f"$s.Arguments = '{args.replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(icon).replace(chr(39), chr(39)*2)},0'; "
        "$s.Description = 'SpeakDrop — Local Voice Dictation'; "
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def main() -> int:
    icon = build_icon_from_logo(LOGO_PNG, ICON_PATH)
    print(f"Built icon from logo: {icon}")

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    target = str(pythonw if pythonw.exists() else sys.executable)
    args = f'"{ROOT / "app" / "main.py"}"'

    desktop = Path(os.environ["USERPROFILE"]) / "Desktop"
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"

    for old_dir in (desktop, start_menu):
        old_lnk = old_dir / "TinyASR Desktop.lnk"
        if old_lnk.exists():
            old_lnk.unlink()

    desktop_lnk = desktop / "SpeakDrop.lnk"
    start_lnk = start_menu / "SpeakDrop.lnk"
    create_shortcut(desktop_lnk, target, args, ROOT, icon)
    create_shortcut(start_lnk, target, args, ROOT, icon)
    print(f"Created Desktop shortcut: {desktop_lnk}")
    print(f"Created Start Menu shortcut: {start_lnk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
