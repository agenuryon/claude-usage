"""Gera as imagens do assistente de instalação (Inno Setup): lateral e canto superior."""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(__file__)
ASSETS = os.path.join(HERE, "..", "assets")
icon = Image.open(os.path.join(ASSETS, "icon.png")).convert("RGBA")


def font(size, bold=True):
    for name in (("seguisb.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def side(scale):
    w, h = 164 * scale, 314 * scale
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    top, bottom = (240, 140, 100), (190, 82, 50)
    for y in range(h):
        k = y / (h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
    s = 96 * scale
    ic = icon.resize((s, s), Image.LANCZOS)
    # sombra suave
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    shadow.putalpha(ic.getchannel("A").point(lambda v: v * 60 // 255))
    x, y = (w - s) // 2, 70 * scale
    img.paste(Image.new("RGB", (s, s), (120, 50, 30)), (x, y + 6 * scale), shadow)
    img.paste(ic, (x, y), ic)
    for text, size, yy, bold in (("Claude Usage", 17, 190, True), ("Seu uso do Claude", 10, 216, False), ("na bandeja do Windows", 10, 231, False)):
        f = font(size * scale, bold)
        tw = d.textlength(text, font=f)
        d.text(((w - tw) / 2, yy * scale), text, font=f, fill=(255, 255, 255) if bold else (255, 235, 225))
    img.save(os.path.join(ASSETS, f"wizard-side-{scale}x.bmp"))


def small(scale):
    s = 55 * scale
    img = Image.new("RGB", (s, s), (255, 255, 255))
    ic = icon.resize((s - 6 * scale, s - 6 * scale), Image.LANCZOS)
    img.paste(ic, (3 * scale, 3 * scale), ic)
    img.save(os.path.join(ASSETS, f"wizard-small-{scale}x.bmp"))


for k in (1, 2):
    side(k)
    small(k)
