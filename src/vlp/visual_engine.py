"""Optional subject-aware Visual Engine registry, probe, and adapter (V2-D6).

Supports three rendering engines with mandatory fallback to ``pillow_ffmpeg``:
- ``pillow_ffmpeg`` (default baseline — zero new dependencies, proven HarfBuzz shaping).
- ``hyperframes`` (Apache-2.0, HTML/CSS/SVG + headless Chrome; requires Node >= 22.19.0).
- ``manim`` (MIT, Manim Community Edition; best for Mathematics/Geometry/IQ motion clips).

``auto`` mode chooses the best available engine for the lesson's subject:
- Language / reading / vocabulary / general -> prefers ``hyperframes``, else ``pillow_ffmpeg``.
- Mathematics / science / geometry / IQ -> prefers ``manim``, else ``hyperframes``, else ``pillow_ffmpeg``.

Never installs packages, never crashes when an optional engine is absent, and always
records honest ``fallback_used`` + ``fallback_reason`` metadata.
"""

from __future__ import annotations

import html
import importlib.util
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ENGINE_AUTO = "auto"
ENGINE_PILLOW = "pillow_ffmpeg"
ENGINE_HYPERFRAMES = "hyperframes"
ENGINE_MANIM = "manim"

SUPPORTED_ENGINES: tuple[str, ...] = (ENGINE_PILLOW, ENGINE_HYPERFRAMES, ENGINE_MANIM)
SELECTABLE_ENGINES: tuple[str, ...] = (ENGINE_AUTO, *SUPPORTED_ENGINES)

MIN_HYPERFRAMES_NODE: tuple[int, int] = (22, 19)

MATH_MOTION_SUBJECTS: frozenset[str] = frozenset({
    "mathematics", "math", "maths", "geometry", "science", "iq", "intelligence",
})
LANGUAGE_STORY_SUBJECTS: frozenset[str] = frozenset({
    "marathi", "english", "hindi", "language", "literature",
})

ENGINE_SPECS: dict[str, dict[str, Any]] = {
    ENGINE_PILLOW: {
        "id": ENGINE_PILLOW,
        "label": "Illustrated Slides (Pillow + FFmpeg)",
        "short_label": "Standard Illustrated",
        "license": "Existing VLP deps",
        "best_for": "All subjects (default, offline, fast, proven Devanagari shaping)",
        "requires_d6": False,
    },
    ENGINE_HYPERFRAMES: {
        "id": ENGINE_HYPERFRAMES,
        "label": "Animated Storytelling (HyperFrames HTML/CSS/SVG)",
        "short_label": "HyperFrames",
        "license": "Apache-2.0",
        "best_for": "Languages, comprehension, poetry, vocabulary, storytelling timelines",
        "requires_d6": True,
        "min_node": "22.19.0",
    },
    ENGINE_MANIM: {
        "id": ENGINE_MANIM,
        "label": "Math & Motion Clips (Manim CE)",
        "short_label": "Manim CE",
        "license": "MIT",
        "best_for": "Mathematics, geometry, number lines, science cycles, IQ patterns",
        "requires_d6": True,
    },
}


def parse_node_version(raw: str) -> tuple[int, int, int] | None:
    """Parse ``v22.16.0`` or ``22.19.1`` into ``(major, minor, patch)``."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", raw or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def detect_node_version() -> tuple[int, int, int] | None:
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=5, check=False)
        if out.returncode != 0:
            return None
        return parse_node_version(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return None


def _has_chrome_or_edge() -> bool:
    for cmd in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        if shutil.which(cmd):
            return True
    for win_path in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if Path(win_path).is_file():
            return True
    return False


def _probe_hyperframes(*, node_version: tuple[int, int, int] | None = None) -> dict[str, Any]:
    cli_path = shutil.which("hyperframes")
    has_cli = bool(cli_path)
    has_browser = _has_chrome_or_edge()
    ver = node_version if node_version is not None else detect_node_version()
    node_ok = ver is not None and (ver[0], ver[1]) >= MIN_HYPERFRAMES_NODE
    ver_str = f"{ver[0]}.{ver[1]}.{ver[2]}" if ver else None
    reasons: list[str] = []
    if not ver:
        reasons.append("Node.js not found.")
    elif not node_ok:
        reasons.append(
            f"Node.js >= {MIN_HYPERFRAMES_NODE[0]}.{MIN_HYPERFRAMES_NODE[1]}.0 required (found {ver_str})."
        )
    if not has_browser:
        reasons.append("Chrome/Chromium/Edge not found.")
    if not has_cli:
        reasons.append("hyperframes CLI not installed on PATH.")
    available = node_ok and has_browser and has_cli
    return {
        **ENGINE_SPECS[ENGINE_HYPERFRAMES],
        "available": available,
        "node_version": ver_str,
        "node_ok": node_ok,
        "browser_found": has_browser,
        "cli_found": has_cli,
        "unavailable_reason": " ".join(reasons),
    }


def _probe_manim() -> dict[str, Any]:
    available = importlib.util.find_spec("manim") is not None
    return {
        **ENGINE_SPECS[ENGINE_MANIM],
        "available": available,
        "unavailable_reason": "" if available else "Python package 'manim' is not installed in this environment.",
    }


def _probe_pillow() -> dict[str, Any]:
    has_pil = importlib.util.find_spec("PIL") is not None
    has_ffmpeg = shutil.which("ffmpeg") is not None
    available = has_pil and has_ffmpeg
    reasons: list[str] = []
    if not has_pil:
        reasons.append("Pillow (PIL) not installed.")
    if not has_ffmpeg:
        reasons.append("ffmpeg not found on PATH.")
    return {
        **ENGINE_SPECS[ENGINE_PILLOW],
        "available": available,
        "unavailable_reason": " ".join(reasons),
    }


def visual_engine_status() -> dict[str, Any]:
    """Return live non-secret capability status for all supported visual engines."""
    engines = {
        ENGINE_PILLOW: _probe_pillow(),
        ENGINE_HYPERFRAMES: _probe_hyperframes(),
        ENGINE_MANIM: _probe_manim(),
    }
    return {
        "default_engine": ENGINE_AUTO,
        "fallback_engine": ENGINE_PILLOW,
        "selectable": [
            {"id": ENGINE_AUTO, "label": "Auto (Best for subject)", "short_label": "Auto"},
            *[engines[eid] for eid in SUPPORTED_ENGINES],
        ],
        "engines": engines,
    }


def preferred_engine_for_subject(subject: str = "", concept_family: str = "") -> tuple[str, str]:
    """Return ``(preferred_engine_id, reason)`` for a subject / concept family."""
    subj = (subject or "").strip().lower()
    fam = (concept_family or "").strip().lower()
    if subj in MATH_MOTION_SUBJECTS or fam in {
        "arithmetic", "fractions", "geometry", "place_value", "series", "classification", "analogy",
    }:
        return ENGINE_MANIM, f"Subject '{subject or concept_family}' benefits from animated math/motion diagrams."
    if subj in LANGUAGE_STORY_SUBJECTS or fam.startswith("comprehension") or fam in {
        "antonyms", "synonyms", "vocabulary_pairs", "grammar",
    }:
        return (
            ENGINE_HYPERFRAMES,
            f"Subject '{subject or concept_family}' benefits from HTML/CSS/SVG storytelling scenes.",
        )
    return ENGINE_PILLOW, "Defaulting to Illustrated Slides (Pillow + FFmpeg)."


def resolve_visual_engine(
    requested: str | None = None,
    *,
    subject: str = "",
    concept_family: str = "",
    availability: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve the effective visual engine with safe deterministic fallback to ``pillow_ffmpeg``."""
    raw = (requested or ENGINE_AUTO).strip().lower() or ENGINE_AUTO
    if raw not in SELECTABLE_ENGINES:
        return {
            "requested": raw,
            "resolved": ENGINE_PILLOW,
            "fallback_used": True,
            "fallback_reason": f"Unknown visual engine '{raw}'; fell back to {ENGINE_PILLOW}.",
            "recommendation_reason": "",
            "available": True,
        }

    status_map = (
        dict(availability)
        if availability is not None
        else visual_engine_status()["engines"]
    )
    preferred, rec_reason = preferred_engine_for_subject(subject, concept_family)

    candidates: list[str]
    if raw == ENGINE_AUTO:
        if preferred == ENGINE_MANIM:
            candidates = [ENGINE_MANIM, ENGINE_HYPERFRAMES, ENGINE_PILLOW]
        elif preferred == ENGINE_HYPERFRAMES:
            candidates = [ENGINE_HYPERFRAMES, ENGINE_PILLOW]
        else:
            candidates = [ENGINE_PILLOW]
    else:
        candidates = [raw, ENGINE_PILLOW] if raw != ENGINE_PILLOW else [ENGINE_PILLOW]

    fallback_notes: list[str] = []
    for cand in candidates:
        info = status_map.get(cand) or {}
        if info.get("available") is True:
            used_fallback = (raw != ENGINE_AUTO and cand != raw) or (raw == ENGINE_AUTO and cand != preferred)
            return {
                "requested": raw,
                "resolved": cand,
                "preferred": preferred,
                "fallback_used": used_fallback,
                "fallback_reason": " ".join(fallback_notes),
                "recommendation_reason": rec_reason,
                "available": True,
            }
        reason = str(info.get("unavailable_reason") or f"{cand} is unavailable.")
        fallback_notes.append(f"{cand}: {reason}")

    return {
        "requested": raw,
        "resolved": ENGINE_PILLOW,
        "preferred": preferred,
        "fallback_used": raw != ENGINE_PILLOW,
        "fallback_reason": " ".join(fallback_notes),
        "recommendation_reason": rec_reason,
        "available": bool((status_map.get(ENGINE_PILLOW) or {}).get("available", False)),
    }


def render_hyperframes_html(
    slide: Mapping[str, Any],
    *,
    title: str = "",
    language: str = "mr",
) -> str:
    """Build a deterministic, XSS-safe 1920x1080 HTML/CSS/SVG scene for HyperFrames rendering."""
    heading = html.escape(str(slide.get("heading") or title or slide.get("q") or ""))
    raw_items = slide.get("points") or slide.get("body") or slide.get("items") or slide.get("options") or []
    items = [html.escape(str(x).strip()) for x in raw_items if str(x).strip()][:6]
    stage = html.escape(str(slide.get("stage") or slide.get("kind") or "lesson"))
    lang_attr = html.escape((language or "mr")[:5])
    cards_html = "\n".join(
        f'    <div class="card"><div class="num">{idx}</div><div class="txt">{txt}</div></div>'
        for idx, txt in enumerate(items, 1)
    )
    return (
        f'<!doctype html>\n<html lang="{lang_attr}">\n<head>\n<meta charset="utf-8" />\n'
        "<style>\n"
        "*{box-sizing:border-box;margin:0;padding:0}"
        'body{width:1920px;height:1080px;overflow:hidden;font-family:"Nirmala UI","Noto Sans Devanagari",sans-serif;'
        "background:radial-gradient(circle at 20% 20%,#1e293b 0%,#0f172a 60%,#090d16 100%);"
        "color:#f8fafc;display:flex;flex-direction:column;padding:56px 72px}"
        ".badge{align-self:flex-start;background:rgba(245,185,66,.16);border:2px solid #f5b942;"
        "color:#fde68a;border-radius:999px;padding:8px 24px;font-size:24px;font-weight:700;margin-bottom:20px}"
        "h1{font-size:52px;font-weight:800;text-align:center;margin-bottom:14px}"
        ".bar{width:640px;height:5px;border-radius:9px;"
        "background:linear-gradient(90deg,transparent,#f5b942,#38bdf8,transparent);margin:0 auto 42px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:28px}"
        ".card{background:linear-gradient(160deg,rgba(30,41,59,.92),rgba(15,23,42,.96));"
        "border:2px solid #38bdf8;border-radius:24px;padding:28px;display:flex;gap:18px;align-items:center;"
        "box-shadow:0 18px 40px rgba(0,0,0,.4)}"
        ".num{min-width:46px;height:46px;border-radius:50%;background:#f5b942;color:#0f172a;"
        "font-size:26px;font-weight:900;display:grid;place-items:center}"
        ".txt{font-size:28px;line-height:1.4;color:#f1f5f9}\n"
        "</style>\n</head>\n<body>\n"
        f'  <div class="badge">{stage}</div>\n'
        f"  <h1>{heading}</h1>\n"
        '  <div class="bar"></div>\n'
        '  <div class="grid">\n'
        f"{cards_html}\n"
        "  </div>\n</body>\n</html>\n"
    )
