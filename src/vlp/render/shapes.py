"""Anti-aliased vector shapes (Pillow's own shape drawing has hard, jagged edges).

Each helper draws into a small supersampled RGBA layer and composites it onto the target image, so
1-2 px hairlines on cards and chips stay crisp after H.264 encoding. Works on RGB frames and on
transparent RGBA element images (translucent fills keep their alpha).
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

SS = 4  # supersampling factor


def _composite(im: Image.Image, layer: Image.Image, x0: int, y0: int) -> None:
    small = layer.resize((layer.width // SS, layer.height // SS), Image.Resampling.LANCZOS)
    if im.mode == "RGBA":
        # alpha_composite needs the layer fully inside the image; crop what hangs outside
        cx0, cy0 = max(0, -x0), max(0, -y0)
        cx1, cy1 = min(small.width, im.width - x0), min(small.height, im.height - y0)
        if cx1 > cx0 and cy1 > cy0:
            im.alpha_composite(small.crop((cx0, cy0, cx1, cy1)), (x0 + cx0, y0 + cy0))
    else:
        im.paste(small.convert("RGB"), (x0, y0), small.getchannel("A"))


ToLayer = Callable[[float, float], tuple[float, float]]
Painter = Callable[[ImageDraw.ImageDraw, ToLayer], None]


def draw_aa(im: Image.Image, bounds: tuple[float, float, float, float], paint: Painter, pad: int = 3) -> None:
    """Run `paint(draw, to_layer)` on a supersampled layer covering `bounds` (+pad) and composite it onto `im`."""
    x0, y0 = int(math.floor(bounds[0])) - pad, int(math.floor(bounds[1])) - pad
    x1, y1 = int(math.ceil(bounds[2])) + pad, int(math.ceil(bounds[3])) + pad
    if x1 <= x0 or y1 <= y0:
        return
    layer = Image.new("RGBA", ((x1 - x0) * SS, (y1 - y0) * SS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def to_layer(x: float, y: float) -> tuple[float, float]:
        return (x - x0) * SS, (y - y0) * SS
    paint(draw, to_layer)
    _composite(im, layer, x0, y0)


def rrect(im: Image.Image, box: Sequence[float], radius: float, fill: Any = None, outline: Any = None,
          width: float = 1) -> None:
    x0, y0, x1, y1 = box

    def paint(d: ImageDraw.ImageDraw, m: ToLayer) -> None:
        a, b = m(x0, y0), m(x1, y1)
        d.rounded_rectangle([a[0], a[1], b[0], b[1]], radius=radius * SS, fill=fill, outline=outline,
                            width=max(1, round(width * SS)))
    draw_aa(im, box, paint)


def circle(im: Image.Image, cx: float, cy: float, r: float, fill: Any = None, outline: Any = None, width: float = 1) -> None:
    rrect(im, (cx - r, cy - r, cx + r, cy + r), r, fill, outline, width)


def line(im: Image.Image, pts: Sequence[tuple[float, float]], fill: Any, width: float = 2, round_caps: bool = True) -> None:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    half = width / 2 + 1

    def paint(d: ImageDraw.ImageDraw, m: ToLayer) -> None:
        mapped = [m(x, y) for x, y in pts]
        w = max(1, round(width * SS))
        d.line(mapped, fill=fill, width=w, joint="curve")
        if round_caps:
            r = w / 2
            for x, y in (mapped[0], mapped[-1]):
                d.ellipse([x - r, y - r, x + r, y + r], fill=fill)
    draw_aa(im, (min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half), paint)


def polygon(im: Image.Image, pts: Sequence[tuple[float, float]], fill: Any) -> None:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]

    def paint(d: ImageDraw.ImageDraw, m: ToLayer) -> None:
        d.polygon([m(x, y) for x, y in pts], fill=fill)
    draw_aa(im, (min(xs), min(ys), max(xs), max(ys)), paint)


def arrow(im: Image.Image, p0: tuple[float, float], p1: tuple[float, float], fill: Any, width: float = 4,
          head: float = 22) -> None:
    """Straight shaft with an open chevron head (all vector: no font glyph needed)."""
    a = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    line(im, [p0, p1], fill, width)
    for da in (0.5, -0.5):
        line(im, [p1, (p1[0] - head * math.cos(a + da), p1[1] - head * math.sin(a + da))], fill, width)


def check(im: Image.Image, cx: float, cy: float, size: float, fill: Any, width: float = 4) -> None:
    line(im, [(cx - size * .5, cy + size * .02), (cx - size * .12, cy + size * .38), (cx + size * .55, cy - size * .38)],
         fill, width)


# ---------------------------------------------------------------- effects used by the extra themes (vlp.render.looks)
def _paste_layer(im: Image.Image, layer: Image.Image, x0: int, y0: int) -> None:
    """Composite a 1x RGBA layer at (x0, y0), cropping whatever hangs outside `im`."""
    cx0, cy0 = max(0, -x0), max(0, -y0)
    cx1, cy1 = min(layer.width, im.width - x0), min(layer.height, im.height - y0)
    if cx1 <= cx0 or cy1 <= cy0:
        return
    part = layer.crop((cx0, cy0, cx1, cy1))
    if im.mode == "RGBA":
        im.alpha_composite(part, (x0 + cx0, y0 + cy0))
    else:
        im.paste(part.convert("RGB"), (x0 + cx0, y0 + cy0), part.getchannel("A"))


def _soft(im: Image.Image, box: Sequence[float], radius: float, colour: Any, blur: float, *, outline: float = 0,
          offset: tuple[float, float] = (0, 0), strength: float = 1.0) -> None:
    pad = int(math.ceil(blur * 3 + outline + 2))
    bx0, by0, bx1, by1 = box[0] + offset[0], box[1] + offset[1], box[2] + offset[0], box[3] + offset[1]
    x0, y0 = int(math.floor(bx0)) - pad, int(math.floor(by0)) - pad
    x1, y1 = int(math.ceil(bx1)) + pad, int(math.ceil(by1)) + pad
    if x1 <= x0 or y1 <= y0:
        return
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    rect = [bx0 - x0, by0 - y0, bx1 - x0, by1 - y0]
    md = ImageDraw.Draw(mask)
    if outline:
        md.rounded_rectangle(rect, radius=radius, outline=255, width=max(1, round(outline)))
    else:
        md.rounded_rectangle(rect, radius=radius, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(blur))
    factor = strength * (colour[3] / 255 if len(colour) > 3 else 1.0)
    mask = mask.point(lambda v: min(255, int(v * factor)))
    layer = Image.new("RGBA", mask.size, (*colour[:3], 0))
    layer.putalpha(mask)
    _paste_layer(im, layer, x0, y0)


def glow(im: Image.Image, box: Sequence[float], radius: float, colour: Any, width: float = 3, blur: float = 7,
         strength: float = 1.0) -> None:
    """A soft neon halo around a rounded rectangle outline (draw the crisp outline on top afterwards)."""
    _soft(im, box, radius, colour, blur, outline=width, strength=strength)


def shadow(im: Image.Image, box: Sequence[float], radius: float, colour: Any, offset: tuple[float, float] = (0, 5),
           blur: float = 6) -> None:
    """A soft drop shadow under a rounded rectangle."""
    _soft(im, box, radius, colour, blur, offset=offset)


def bezier(p0: tuple[float, float], c: tuple[float, float], p1: tuple[float, float],
           n: int = 28) -> list[tuple[float, float]]:
    """Points along a quadratic Bezier curve."""
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, d = (1 - t) ** 2, 2 * (1 - t) * t, t * t
        out.append((a * p0[0] + b * c[0] + d * p1[0], a * p0[1] + b * c[1] + d * p1[1]))
    return out


def curve_arrow(im: Image.Image, p0: tuple[float, float], ctrl: tuple[float, float], p1: tuple[float, float],
                fill: Any, width: float = 4, head: float = 20) -> None:
    """A curved, hand-drawn-looking arrow (vector: never a font glyph)."""
    line(im, bezier(p0, ctrl, p1), fill, width)
    a = math.atan2(p1[1] - ctrl[1], p1[0] - ctrl[0])
    for da in (0.5, -0.5):
        line(im, [p1, (p1[0] - head * math.cos(a + da), p1[1] - head * math.sin(a + da))], fill, width)


def rough_line(im: Image.Image, p0: tuple[float, float], p1: tuple[float, float], fill: Any, width: float = 4,
               seed: int = 0, wobble: float = 1.6, passes: int = 2) -> None:
    """A chalk-like stroke: a few slightly jittered, slightly transparent passes."""
    rnd = random.Random(seed)
    n = max(2, int(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) / 40))
    col = tuple(fill[:3])
    for k in range(passes):
        pts = []
        for i in range(n + 1):
            t = i / n
            jx = rnd.uniform(-wobble, wobble) if 0 < i < n else 0.0
            jy = rnd.uniform(-wobble, wobble)
            pts.append((p0[0] + (p1[0] - p0[0]) * t + jx, p0[1] + (p1[1] - p0[1]) * t + jy))
        line(im, pts, (*col, 235 if k == 0 else 130), width if k == 0 else max(1.5, width * .55))
