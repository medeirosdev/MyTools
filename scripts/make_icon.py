"""Generate the app icon (PNG + ICO) into src/mytools/assets."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "src" / "mytools" / "assets"
S = 1024


def draw() -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # red rounded square with a subtle vertical gradient
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        gd.line([(0, y), (S, y)], fill=(int(240 - 40 * t), int(70 - 30 * t), int(60 - 25 * t), 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((40, 40, S - 40, S - 40), radius=220, fill=255)
    im.paste(grad, (0, 0), mask)
    # document with folded corner
    x0, y0, x1, y1, fold = 290, 210, 734, 814, 140
    d.polygon([(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)], fill=(255, 255, 255, 255))
    d.polygon([(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)], fill=(255, 205, 200, 255))
    # text lines
    for i, w in enumerate((300, 340, 260)):
        y = 520 + i * 70
        d.rounded_rectangle((x0 + 60, y, x0 + 60 + w, y + 30), radius=15, fill=(229, 50, 45, 255))
    # spark (tools)
    cx, cy, r = 450, 380, 70
    d.polygon([(cx, cy - r), (cx + 18, cy - 18), (cx + r, cy), (cx + 18, cy + 18),
               (cx, cy + r), (cx - 18, cy + 18), (cx - r, cy), (cx - 18, cy - 18)], fill=(229, 50, 45, 255))
    return im


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
    big.resize((512, 512), Image.LANCZOS).save(OUT / "icon-512.png")
    big.save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
