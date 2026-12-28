"""Generate app icon (.ico) and install Desktop + Start Menu shortcuts on Windows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
ICON_PATH = ROOT / "docs" / "assets" / "tinyasr.ico"


def generate_icon(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Dark rounded tile
    d.rounded_rectangle([14, 14, 242, 242], radius=60, fill=(18, 22, 30, 255), outline=(255, 255, 255, 38), width=6)

    # Crisp teal waveform bars
    teal = (45, 212, 191, 255)
    bars = [(72, 68), (112, 134), (152, 92)]
    for x, h in bars:
        y0 = 128 - h // 2
        y1 = 128 + h // 2
        d.rounded_rectangle([x, y0, x + 28, y1], radius=14, fill=teal)

    # Save multi-size Windows .ico
    img.save(str(out_path), format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return out_path


def create_shortcut(lnk_path: Path, target: str, args: str, work_dir: Path, icon: Path) -> None:
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{target.replace(chr(39), chr(39)*2)}'; "
        f"$s.Arguments = '{args.replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(icon).replace(chr(39), chr(39)*2)},0'; "
        "$s.Description = 'TinyASR Desktop — Local Voice Dictation'; "
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def main() -> int:
    icon = generate_icon(ICON_PATH)
    print(f"Generated icon: {icon}")

    pythonw = Path(sys.executable).with_name("pythonw.exe")
    target = str(pythonw if pythonw.exists() else sys.executable)
    args = f'"{ROOT / "app" / "main.py"}"'

    desktop = Path(os.environ["USERPROFILE"]) / "Desktop"
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"

    desktop_lnk = desktop / "TinyASR Desktop.lnk"
    start_lnk = start_menu / "TinyASR Desktop.lnk"

    create_shortcut(desktop_lnk, target, args, ROOT, icon)
    create_shortcut(start_lnk, target, args, ROOT, icon)

    print(f"Created Desktop shortcut: {desktop_lnk}")
    print(f"Created Start Menu shortcut: {start_lnk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
