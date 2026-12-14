"""Regression checks for the shipped dashboard palettes and navigation."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src/vlp/dashboard/static"


def luminance(color: str) -> float:
    digits = color.removeprefix("#")
    if len(digits) == 3:
        digits = "".join(char * 2 for char in digits)
    channels = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def test_dashboard_palette_contrast():
    css = (STATIC / "css/themes.css").read_text(encoding="utf-8")
    for theme in ("light", "dark", "high-contrast"):
        palette = css.split(f'[data-theme="{theme}"]', 1)[1].split("}", 1)[0]
        colors = dict(re.findall(r"--([\w-]+):\s*(#[a-fA-F0-9]+)", palette))
        pairs = [(name, name + "-bg") for name in ("success", "warning", "danger")]
        pairs.append(("info", "bg-hover"))
        pairs.extend((fg, bg) for fg in ("text", "text-muted", "accent") for bg in ("bg", "bg-hover", "bg-elevated"))
        for fg, bg in pairs:
            low, high = sorted((luminance(colors[fg]), luminance(colors[bg])))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (theme, fg, bg)


def test_dashboard_navigation_icons_are_decorative():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for view in ("board", "chunks", "approval", "quota", "health"):
        link = html.split(f'data-view="{view}"', 1)[1].split("</a>", 1)[0]
        assert '<svg' in link and 'aria-hidden="true"' in link
        assert link.split("</svg>", 1)[1].strip()
