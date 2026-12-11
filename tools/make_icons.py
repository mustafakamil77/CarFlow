"""Generate the PWA / favicon icons from the CarFlow logo (car glyph on blue).

    python tools/make_icons.py      # writes static/pwa/*.png and static/favicon.ico

The glyph is the 24x24 stroke icon used in the sidebar, drawn with Pillow at
8x and downsampled so edges stay smooth at every size.
"""

from pathlib import Path

from PIL import Image, ImageDraw

BASE_DIR = Path(__file__).resolve().parent.parent
OUT = BASE_DIR / "static" / "pwa"
ACCENT = (31, 79, 209, 255)  # #1F4FD1
WHITE = (255, 255, 255, 255)
SCALE = 8

# Car glyph on a 24x24 grid: polylines and circles (centre, radius).
POLYLINES = [
    [(5, 17), (19, 17)],
    [(6, 17), (7.5, 11), (16.5, 11), (18, 17)],
    [(8, 11), (9.5, 7), (14.5, 7), (16, 11)],
]
CIRCLES = [((8, 17), 2), ((16, 17), 2)]
STROKE = 2


def draw_glyph(draw, origin, size):
    """Draw the glyph so its 24-unit grid fills ``size`` pixels at ``origin``."""
    unit = size / 24
    width = max(1, round(STROKE * unit))
    ox, oy = origin

    def pt(x, y):
        return (ox + x * unit, oy + y * unit)

    for line in POLYLINES:
        points = [pt(*p) for p in line]
        draw.line(points, fill=WHITE, width=width, joint="curve")
        for x, y in points:  # round caps
            r = width / 2
            draw.ellipse((x - r, y - r, x + r, y + r), fill=WHITE)
    for (cx, cy), radius in CIRCLES:
        x, y = pt(cx, cy)
        r = radius * unit + width / 2  # SVG strokes are centred on the path
        # Fill with the background so the axle line does not show through.
        draw.ellipse((x - r, y - r, x + r, y + r), fill=ACCENT, outline=WHITE, width=width)


def render(size, *, full_bleed, glyph_ratio, corner_ratio=0.22):
    big = size * SCALE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if full_bleed:
        draw.rectangle((0, 0, big, big), fill=ACCENT)
    else:
        draw.rounded_rectangle((0, 0, big - 1, big - 1), radius=big * corner_ratio, fill=ACCENT)
    glyph = big * glyph_ratio
    offset = (big - glyph) / 2
    # The glyph's ink sits between y=7 and y=19; shift it to look centred.
    draw_glyph(draw, (offset, offset - glyph / 24), glyph)
    return image.resize((size, size), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    outputs = {
        "icon-192.png": render(192, full_bleed=False, glyph_ratio=0.62),
        "icon-512.png": render(512, full_bleed=False, glyph_ratio=0.62),
        # Maskable: content must stay inside the central 80% safe zone.
        "icon-maskable-512.png": render(512, full_bleed=True, glyph_ratio=0.5),
        # iOS applies its own rounding.
        "apple-touch-icon.png": render(180, full_bleed=True, glyph_ratio=0.6),
        "favicon-32.png": render(32, full_bleed=False, glyph_ratio=0.72),
    }
    for name, image in outputs.items():
        image.save(OUT / name, optimize=True)
        print(f"wrote static/pwa/{name}")
    ico = render(64, full_bleed=False, glyph_ratio=0.72)
    ico.save(BASE_DIR / "static" / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
    print("wrote static/favicon.ico")


if __name__ == "__main__":
    main()
