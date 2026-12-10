"""Draws the app icon (blue rounded square with a white down arrow)."""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def draw(size):
    s = 4 * size
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    for y in range(s):
        t = y / s
        gd.line([(0, y), (s, y)], fill=(int(31 + 10 * t), int(142 - 60 * t), int(241 - 40 * t), 255))
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    w = s * 0.14
    cx = s / 2
    d.rectangle([cx - w / 2, s * 0.18, cx + w / 2, s * 0.52], fill="white")
    d.polygon([(s * 0.26, s * 0.46), (s * 0.74, s * 0.46), (cx, s * 0.72)], fill="white")
    d.rounded_rectangle([s * 0.22, s * 0.78, s * 0.78, s * 0.85], radius=int(s * 0.03), fill="white")
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    for n in (16, 32, 48, 128):
        draw(n).save(os.path.join(ROOT, "extension", "icons", f"icon{n}.png"))
    big = draw(256)
    big.save(os.path.join(ROOT, "assets", "icon.png"))
    big.save(os.path.join(ROOT, "assets", "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icons done")
