"""Gera assets/icon.ico (ícone do app e do instalador): squircle coral com anéis brancos."""
import math
import os

from PIL import Image, ImageDraw

S = 1024
OUT = os.path.join(os.path.dirname(__file__), "..", "assets")


def squircle_mask(size, n=5.0):
    mask = Image.new("L", (size, size), 0)
    pts = []
    r = size / 2
    for i in range(720):
        t = 2 * math.pi * i / 720
        c, s = math.cos(t), math.sin(t)
        x = r + r * math.copysign(abs(c) ** (2 / n), c)
        y = r + r * math.copysign(abs(s) ** (2 / n), s)
        pts.append((x, y))
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    return mask


def build():
    # fundo com degradê vertical
    grad = Image.new("RGB", (S, S))
    top, bottom = (240, 140, 100), (196, 88, 56)
    for y in range(S):
        k = y / (S - 1)
        col = tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3))
        ImageDraw.Draw(grad).line([(0, y), (S, y)], fill=col)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), squircle_mask(S))

    # três anéis (sessão, semana, modelo) com trilha translúcida
    c = S / 2
    width = 96
    fills = [0.80, 0.62, 0.42]
    for i, frac in enumerate(fills):
        r = 384 - i * (width + 18)
        ring = Image.new("L", (S, S), 0)
        dr = ImageDraw.Draw(ring)
        dr.ellipse((c - r, c - r, c + r, c + r), fill=255)
        dr.ellipse((c - r + width, c - r + width, c + r - width, c + r - width), fill=0)
        # trilha translúcida
        track = Image.new("RGBA", (S, S), (255, 255, 255, 0))
        track.putalpha(ring.point(lambda v: v * 64 // 255))
        img = Image.alpha_composite(img, track)
        # parte preenchida: anel ∩ fatia, com pontas redondas
        wedge = Image.new("L", (S, S), 0)
        dw = ImageDraw.Draw(wedge)
        start, end = -90, -90 + 360 * frac
        dw.pieslice((0, 0, S, S), start, end, fill=255)
        arc = Image.new("L", (S, S), 0)
        arc.paste(ring, (0, 0), wedge)
        da = ImageDraw.Draw(arc)
        rr = r - width / 2
        for ang in (start, end):
            a = math.radians(ang)
            x, y = c + rr * math.cos(a), c + rr * math.sin(a)
            da.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=255)
        layer = Image.new("RGBA", (S, S), (255, 255, 255, 0))
        layer.putalpha(arc)
        img = Image.alpha_composite(img, layer)

    os.makedirs(OUT, exist_ok=True)
    img.resize((256, 256), Image.LANCZOS).save(os.path.join(OUT, "icon.png"))
    img.save(os.path.join(OUT, "icon.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    build()
