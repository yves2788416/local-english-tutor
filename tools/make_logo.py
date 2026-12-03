"""生成应用图标 assets/logo.png（侧边栏顶部用）。"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "assets"
OUT.mkdir(exist_ok=True)

SIZE = 512
TOP = (16, 148, 132)      # #109484
BOTTOM = (13, 104, 96)    # #0D6860


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def gradient(size: int) -> Image.Image:
    image = Image.new("RGB", (size, size), TOP)
    draw = ImageDraw.Draw(image)
    for y in range(size):
        ratio = y / (size - 1)
        color = tuple(round(TOP[i] + (BOTTOM[i] - TOP[i]) * ratio) for i in range(3))
        draw.line([(0, y), (size, y)], fill=color)
    return image


def draw_mic(draw: ImageDraw.ImageDraw, scale: float) -> None:
    white = (255, 255, 255)
    s = scale
    cx = 256

    # 麦克风主体
    body_w, body_h = 84 * s, 150 * s
    draw.rounded_rectangle(
        (cx - body_w / 2, 108 * s, cx + body_w / 2, 108 * s + body_h),
        radius=body_w / 2,
        fill=white,
    )

    # 支架（U 形弧）
    arc_box = (cx - 92 * s, 108 * s + 42 * s, cx + 92 * s, 108 * s + 210 * s)
    draw.arc(arc_box, start=0, end=180, fill=white, width=int(18 * s))

    # 竖杆 + 底座
    stem_top = 108 * s + 210 * s
    draw.rounded_rectangle(
        (cx - 9 * s, stem_top - 6 * s, cx + 9 * s, stem_top + 46 * s),
        radius=9 * s,
        fill=white,
    )
    draw.rounded_rectangle(
        (cx - 52 * s, stem_top + 40 * s, cx + 52 * s, stem_top + 58 * s),
        radius=9 * s,
        fill=white,
    )


def main() -> None:
    canvas = gradient(SIZE)
    draw = ImageDraw.Draw(canvas)
    draw_mic(draw, 1.0)
    canvas = canvas.convert("RGBA")
    canvas.putalpha(rounded_mask(SIZE, 118))
    canvas.save(OUT / "logo.png")

    small = canvas.resize((128, 128), Image.LANCZOS)
    small.save(OUT / "logo-128.png")
    print("written", OUT / "logo.png", OUT / "logo-128.png")


if __name__ == "__main__":
    main()