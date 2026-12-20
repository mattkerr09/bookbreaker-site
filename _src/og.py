"""Draw the social card from the site's local palette and type."""
from __future__ import annotations

import io
import re
from pathlib import Path

from stats import wilson

ROOT = Path(__file__).resolve().parents[1]
SIZE = (1200, 630)
MAX_BYTES = 300_000
FONT = ROOT / "fonts" / "geist.woff2"
SYSTEM_FONTS = Path("/System/Library/Fonts/Supplemental")


def palette(css: Path) -> dict[str, str]:
    root = css.read_text().split(":root{", 1)[1].split("}", 1)[0]
    return dict(re.findall(r"--([\w-]+):\s*(#[\da-fA-F]{6});", root))


def font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    from PIL import ImageFont
    try:
        face = ImageFont.truetype(str(FONT), size)
    except OSError:
        name = "Arial Bold.ttf" if weight >= 600 else "Arial.ttf"
        return ImageFont.truetype(str(SYSTEM_FONTS / name), size)
    face.set_variation_by_axes([weight])
    return face


def save_png(image: Image.Image, path: Path) -> None:
    with io.BytesIO() as buffer:
        image.save(buffer, format="PNG", optimize=True)
        data = buffer.getvalue()
    if not path.is_file() or path.read_bytes() != data:
        path.write_bytes(data)


def draw_card(path: Path, name: str, colours: dict[str, str]) -> None:
    from PIL import Image, ImageDraw
    image = Image.new("RGB", SIZE, colours["bg"])
    draw = ImageDraw.Draw(image)
    draw.text((80, 78), name, font=font(36, 650), fill=colours["accent-hi"], anchor="lt")
    draw.text((80, 150), "How often did it really happen?", font=font(64, 700), fill=colours["ink"], anchor="lt")

    draw.rounded_rectangle((80, 273, 1120, 550), radius=28, fill=colours["card"],
                           outline=colours["card-2"], width=2)
    reached, games = 7, 10
    lo, hi = (round(100 * value) for value in wilson(reached, games))
    draw.text((116, 307), f"{reached} of {games} games", font=font(78, 700), fill=colours["ink"], anchor="lt")
    draw.text((116, 410), f"range {lo}% to {hi}%", font=font(32, 500), fill=colours["ink-2"], anchor="lt")
    for i in range(games):
        x = 116 + i * 98
        draw.rounded_rectangle((x, 488, x + 86, 514), radius=6,
                               fill=colours["accent-hi"] if i < reached else colours["card-2"])
    save_png(image, path)


def draw_icon(source: Path, target: Path) -> None:
    from PIL import Image
    with Image.open(source) as icon:
        save_png(icon.resize((192, 192), Image.Resampling.LANCZOS), target)


if __name__ == "__main__":
    from build import NAME

    draw_card(ROOT / "og.png", NAME, palette(ROOT / "style.css"))
