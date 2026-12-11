"""Anti-aliased vector shapes (Pillow's own shape drawing has hard, jagged edges).

Each helper draws into a small supersampled RGBA layer and composites it onto the target image, so
1-2 px hairlines on cards and chips stay crisp after H.264 encoding. Works on RGB frames and on
transparent RGBA element images (translucent fills keep their alpha).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

from PIL import Image, ImageDraw

SS = 4  # supersampling factor


def _composite(im: Image.Image, layer: Image.Image, x0: int, y0: int) -> None:
    small = layer.resize((layer.width // SS, layer.height // SS), Image.LANCZOS)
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
