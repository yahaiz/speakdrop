"""Generate polished royal-indigo Inno Setup wizard artwork from the SpeakDrop logo."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "installer"
LOGO = ROOT / "docs" / "assets" / "speakdrop-logo.png"


def _gradient_bg(w: int, h: int, c_top: tuple[int, int, int], c_bot: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(c_top[0] + (c_bot[0] - c_top[0]) * t)
        g = int(c_top[1] + (c_bot[1] - c_top[1]) * t)
        b = int(c_top[2] + (c_bot[2] - c_top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return img


def make_sidebar() -> None:
    """Classic modern Inno Setup left banner (164x314, scaled by DPI automatically)."""
    w, h = 328, 628  # 2x resolution for crisp rendering on HiDPI displays
    bg = _gradient_bg(w, h, (26, 35, 102), (40, 53, 147)).convert("RGBA")

    # Subtle ambient glow behind logo
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((w // 2 - 120, 120, w // 2 + 120, 360), fill=(124, 140, 248, 85))
    glow = glow.filter(ImageFilter.GaussianBlur(42))
    bg = Image.alpha_composite(bg, glow)

    # Subtle geometric rings
    rings = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rings)
    for rad, alpha in ((110, 28), (150, 18), (195, 10)):
        rd.ellipse(
            (w // 2 - rad, 240 - rad, w // 2 + rad, 240 + rad),
            outline=(255, 255, 255, alpha),
            width=2,
        )
    bg = Image.alpha_composite(bg, rings)

    if LOGO.exists():
        logo = Image.open(LOGO).convert("RGBA").resize((148, 148), Image.Resampling.LANCZOS)
        # Soft drop shadow under logo
        shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.ellipse((w // 2 - 74, 174, w // 2 + 74, 322), fill=(10, 14, 48, 110))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        bg = Image.alpha_composite(bg, shadow)
        bg.alpha_composite(logo, (w // 2 - 74, 166))

    # Minimal bottom decorative soundwave bars
    waves = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wd = ImageDraw.Draw(waves)
    heights = [16, 28, 44, 24, 52, 34, 62, 30, 48, 22, 38, 18]
    gap = 14
    total_w = len(heights) * 6 + (len(heights) - 1) * gap
    start_x = (w - total_w) // 2
    base_y = h - 76
    for i, bh in enumerate(heights):
        x0 = start_x + i * (6 + gap)
        wd.rounded_rectangle(
            (x0, base_y - bh // 2, x0 + 6, base_y + bh // 2),
            radius=3,
            fill=(197, 206, 255, 110),
        )
    bg = Image.alpha_composite(bg, waves)

    OUT.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(OUT / "wizard_side.bmp", format="BMP")


def make_small() -> None:
    """Modern Inno Setup top-right small header image (55x55 -> 110x110 crisp)."""
    size = 110
    bg = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    if LOGO.exists():
        logo = Image.open(LOGO).convert("RGBA").resize((92, 92), Image.Resampling.LANCZOS)
        bg.alpha_composite(logo, (9, 9))
    OUT.mkdir(parents=True, exist_ok=True)
    bg.convert("RGB").save(OUT / "wizard_small.bmp", format="BMP")


if __name__ == "__main__":
    make_sidebar()
    make_small()
    print("Generated wizard_side.bmp and wizard_small.bmp")
