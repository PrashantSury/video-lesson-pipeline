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
    for view in ("board", "chunks", "approval", "quota", "health", "planner", "sources"):
        link = html.split(f'data-view="{view}"', 1)[1].split("</a>", 1)[0]
        assert '<svg' in link and 'aria-hidden="true"' in link
        assert link.split("</svg>", 1)[1].strip()


def test_dashboard_theme_toggle_is_an_icon_button_applied_before_paint():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "theme-select" not in html and 'aria-label="Theme"' not in html
    topbar = html.split('class="topbar-right"', 1)[1].split("</header>", 1)[0]
    toggle = topbar.split('id="theme-toggle"', 1)[0].rsplit("<button", 1)[1]
    assert "theme-toggle" in toggle
    button = topbar.split('id="theme-toggle"', 1)[1].split("</button>", 1)[0]
    assert "icon-sun" in button and "icon-moon" in button and 'aria-hidden="true"' in button
    tag = topbar.split('id="theme-toggle"', 1)[0][-200:] + button
    assert "aria-label=" in tag and "title=" in tag
    # The toggle is the last control, at the top-right of the header.
    assert topbar.rindex("<button") == topbar.index('<button class="btn theme-toggle"')
    head = html.split("</head>", 1)[0]
    assert '<script src="js/theme-init.js"></script>' in head
    boot = (STATIC / "js/theme-init.js").read_text(encoding="utf-8")
    assert "prefers-contrast: more" in boot and "forced-colors: active" in boot
    assert "prefers-color-scheme: dark" in boot and "vlp-theme" in boot


def test_dashboard_disabled_buttons_keep_readable_labels():
    css = (STATIC / "css/themes.css").read_text(encoding="utf-8")
    for theme in ("light", "dark", "high-contrast"):
        palette = css.split(f'[data-theme="{theme}"]', 1)[1].split("}", 1)[0]
        colors = dict(re.findall(r"--([\w-]+):\s*(#[a-fA-F0-9]+)", palette))
        for fg, bg in (("disabled-text", "disabled-bg"), ("on-accent", "accent"), ("on-accent", "accent-hover")):
            low, high = sorted((luminance(colors[fg]), luminance(colors[bg])))
            assert (high + 0.05) / (low + 0.05) >= 4.5, (theme, fg, bg)
    base = (STATIC / "css/base.css").read_text(encoding="utf-8")
    disabled = base.split(".btn:disabled, .btn-primary:disabled", 1)[1].split("}", 1)[0]
    assert "var(--disabled-text)" in disabled and "var(--disabled-bg)" in disabled
    assert "opacity: .55" not in base
