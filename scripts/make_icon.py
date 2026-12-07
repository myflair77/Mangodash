"""Generate MangoDash.png and MangoDash.ico using Pillow (no native cairo dependency)."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)


def make_icon(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    rad = int(size * 0.22)
    # Mango orange rounded background
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=rad,
        fill=(255, 138, 18, 255),
    )
    # Subtle highlight top-left
    draw.rounded_rectangle(
        [pad, pad, size - pad, int(size * 0.55)],
        radius=rad,
        fill=(255, 162, 42, 110),
    )

    # Bento grid cards (white)
    def card(x1, y1, x2, y2, alpha=245):
        draw.rounded_rectangle(
            [int(size * x1), int(size * y1), int(size * x2), int(size * y2)],
            radius=int(size * 0.075),
            fill=(255, 255, 255, alpha),
        )

    card(0.18, 0.20, 0.47, 0.56)
    card(0.53, 0.20, 0.82, 0.40)
    card(0.53, 0.46, 0.82, 0.80)
    card(0.18, 0.62, 0.47, 0.80, alpha=225)

    # Accent bars in top-left card
    draw.rounded_rectangle(
        [int(size * 0.23), int(size * 0.27), int(size * 0.41), int(size * 0.315)],
        radius=int(size * 0.02),
        fill=(249, 115, 22, 255),
    )
    draw.rounded_rectangle(
        [int(size * 0.23), int(size * 0.35), int(size * 0.37), int(size * 0.385)],
        radius=int(size * 0.015),
        fill=(253, 186, 116, 255),
    )
    draw.rounded_rectangle(
        [int(size * 0.23), int(size * 0.42), int(size * 0.40), int(size * 0.455)],
        radius=int(size * 0.015),
        fill=(254, 215, 170, 255),
    )

    # Checkmark circle in bottom-right card
    cx, cy, r = int(size * 0.675), int(size * 0.63), int(size * 0.085)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 237, 213, 255))
    w = max(2, int(size * 0.028))
    draw.line(
        [
            (int(size * 0.63), int(size * 0.635)),
            (int(size * 0.665), int(size * 0.67)),
            (int(size * 0.725), int(size * 0.59)),
        ],
        fill=(234, 88, 12, 255),
        width=w,
        joint="curve",
    )
    return img


def main() -> None:
    img256 = make_icon(256)
    img256.save(ASSETS / "MangoDash.png")
    img256.save(
        ASSETS / "MangoDash.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icons in {ASSETS}")


if __name__ == "__main__":
    main()
