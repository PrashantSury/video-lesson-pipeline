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
import sys
import time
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
        out = subprocess.run(
            [node, "--version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=5, check=False,
        )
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


_STATUS_CACHE: tuple[float, dict[str, Any]] | None = None
_STATUS_CACHE_TTL_S = 60.0


def visual_engine_status(*, refresh: bool = False) -> dict[str, Any]:
    """Return non-secret capability status for all supported visual engines (cached 60s)."""
    global _STATUS_CACHE
    now = time.monotonic()
    if not refresh and _STATUS_CACHE is not None and (now - _STATUS_CACHE[0]) < _STATUS_CACHE_TTL_S:
        cached = _STATUS_CACHE[1]
        return {
            **cached,
            "selectable": list(cached["selectable"]),
            "engines": {k: dict(v) for k, v in cached["engines"].items()},
        }
    engines = {
        ENGINE_PILLOW: _probe_pillow(),
        ENGINE_HYPERFRAMES: _probe_hyperframes(),
        ENGINE_MANIM: _probe_manim(),
    }
    result: dict[str, Any] = {
        "default_engine": ENGINE_AUTO,
        "fallback_engine": ENGINE_PILLOW,
        "selectable": [
            {"id": ENGINE_AUTO, "label": "Auto (Best for subject)", "short_label": "Auto"},
            *[engines[eid] for eid in SUPPORTED_ENGINES],
        ],
        "engines": engines,
    }
    _STATUS_CACHE = (now, result)
    return {
        **result,
        "selectable": list(result["selectable"]),
        "engines": {k: dict(v) for k, v in result["engines"].items()},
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

    # Keep auto on the full ChaiCode Pillow+FFmpeg compositor until optional
    # engines (HyperFrames / Manim) support visual_asset_plan, diagrams, icons,
    # and full stage layouts. Explicit engine selection remains opt-in.
    candidates: list[str] = (
        [ENGINE_PILLOW]
        if raw in {ENGINE_AUTO, ENGINE_PILLOW}
        else [raw, ENGINE_PILLOW]
    )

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


_LIGHT_THEMES: frozenset[str] = frozenset({
    "light_whiteboard",
    "whiteboard",
    "workbook",
    "clear_sky",
    "editorial_cream",
    "classroom",
    "lilac_notes",
    "chai_light",
    "chai_hybrid",
    "cards",
})


def render_hyperframes_html(
    slide: Mapping[str, Any],
    *,
    title: str = "",
    language: str = "mr",
    theme: str = "",
    duration_s: float = 5.0,
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
) -> str:
    """Build a deterministic, XSS-safe, theme-aware HyperFrames HTML/CSS/SVG composition."""
    heading = html.escape(str(slide.get("heading") or title or slide.get("q") or ""))
    raw_items = slide.get("points") or slide.get("body") or slide.get("items") or slide.get("options") or []
    items = [html.escape(str(x).strip()) for x in raw_items if str(x).strip()]
    stage = html.escape(str(slide.get("stage") or slide.get("pedagogy_stage") or slide.get("kind") or "lesson"))
    lang_attr = html.escape((language or "mr")[:5])
    theme_name = (theme or str(slide.get("theme") or "light_whiteboard")).strip().lower()
    is_light = theme_name in _LIGHT_THEMES
    dur = max(0.5, round(float(duration_s), 3))
    if is_light:
        bg_css = "background:#fdfbf7;color:#0f172a;"
        badge_css = "background:#dbeafe;border:2px solid #2563eb;color:#1e3a8a;"
        bar_css = "background:linear-gradient(90deg,transparent,#2563eb,#d97706,transparent);"
        card_css = (
            "background:#ffffff;border:2px solid #cbd5e1;"
            "box-shadow:0 8px 24px rgba(15,23,42,.08);"
        )
        num_css = "background:#2563eb;color:#ffffff;"
        txt_css = "color:#0f172a;"
    else:
        bg_css = "background:radial-gradient(circle at 20% 20%,#1e293b 0%,#0f172a 60%,#090d16 100%);color:#f8fafc;"
        badge_css = "background:rgba(245,185,66,.16);border:2px solid #f5b942;color:#fde68a;"
        bar_css = "background:linear-gradient(90deg,transparent,#f5b942,#38bdf8,transparent);"
        card_css = (
            "background:linear-gradient(160deg,rgba(30,41,59,.92),rgba(15,23,42,.96));"
            "border:2px solid #38bdf8;box-shadow:0 18px 40px rgba(0,0,0,.4);"
        )
        num_css = "background:#f5b942;color:#0f172a;"
        txt_css = "color:#f1f5f9;"
    cards_html = "\n".join(
        f'    <div class="card" style="animation-delay:{round(0.15 * idx, 2)}s">'
        f'<div class="num">{idx}</div><div class="txt">{txt}</div></div>'
        for idx, txt in enumerate(items, 1)
    )
    return (
        f'<!doctype html>\n<html lang="{lang_attr}">\n<head>\n<meta charset="utf-8" />\n'
        "<style>\n"
        "*{box-sizing:border-box;margin:0;padding:0}"
        f'body{{width:{width}px;height:{height}px;overflow:hidden;'
        'font-family:"Nirmala UI","Noto Sans Devanagari",sans-serif;'
        f"{bg_css}display:flex;flex-direction:column;padding:56px 72px}}"
        f".badge{{align-self:flex-start;{badge_css}"
        "border-radius:999px;padding:8px 24px;font-size:24px;font-weight:700;margin-bottom:20px}"
        "h1{font-size:52px;font-weight:800;text-align:center;margin-bottom:14px}"
        f".bar{{width:640px;height:5px;border-radius:9px;{bar_css}margin:0 auto 42px}}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:24px}"
        "@keyframes rise{from{opacity:0;transform:translateY(22px)}to{opacity:1;transform:translateY(0)}}"
        f".card{{{card_css}border-radius:24px;padding:24px;display:flex;gap:18px;align-items:center;"
        "animation:rise 0.55s ease-out both}"
        f".num{{min-width:46px;height:46px;border-radius:50%;{num_css}"
        "font-size:26px;font-weight:900;display:grid;place-items:center}"
        f".txt{{font-size:26px;line-height:1.38;{txt_css}}}\n"
        "</style>\n</head>\n"
        f'<body data-composition-id="vlp-slide" data-theme="{html.escape(theme_name)}" '
        f'data-width="{width}" data-height="{height}" '
        f'data-duration="{dur}" data-fps="{fps}">\n'
        f'  <div class="badge">{stage}</div>\n'
        f"  <h1>{heading}</h1>\n"
        '  <div class="bar"></div>\n'
        '  <div class="grid">\n'
        f"{cards_html}\n"
        "  </div>\n</body>\n</html>\n"
    )


def _mux_chunk_with_audio(
    raw_video: Path,
    wav_path: Path,
    out_path: Path,
    *,
    frames: int,
    fps: int,
    width: int,
    height: int,
    timeout: int = 120,
) -> tuple[bool, str]:
    """Normalize an optional-engine MP4 to exact VLP chunk specs and mux narration audio."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False, "ffmpeg not found on PATH."
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_path.with_suffix(".engine-tmp.mp4")
    cmd = [
        ffmpeg, "-y", "-v", "error",
        "-i", str(raw_video),
        "-i", str(wav_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
               f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p",
        "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-ar", "48000", "-ac", "1",
        "-movflags", "+faststart",
        str(tmp_out),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        tmp_out.unlink(missing_ok=True)
        return False, f"ffmpeg mux failed: {exc}"
    if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size == 0:
        tmp_out.unlink(missing_ok=True)
        err = (proc.stderr or "").strip()[:240]
        return False, f"ffmpeg mux returned {proc.returncode}: {err}"
    tmp_out.replace(out_path)
    return True, ""


def render_hyperframes_chunk(
    slide: Mapping[str, Any],
    *,
    frames: int,
    fps: int,
    wav_path: Path,
    out_path: Path,
    work_dir: Path,
    language: str = "mr",
    width: int = 1920,
    height: int = 1080,
    timeout: int = 300,
) -> tuple[bool, str]:
    """Render one chunk MP4 via HyperFrames CLI, muxed with chunk audio. Never raises."""
    cli = shutil.which("hyperframes")
    if not cli:
        return False, "hyperframes CLI not found on PATH."
    duration_s = max(0.5, frames / max(1, fps))
    proj_dir = work_dir / "hf-chunk"
    proj_dir.mkdir(parents=True, exist_ok=True)
    html_path = proj_dir / "index.html"
    html_path.write_text(
        render_hyperframes_html(slide, language=language, duration_s=duration_s, fps=fps, width=width, height=height),
        encoding="utf-8",
    )
    raw_mp4 = proj_dir / "raw.mp4"
    raw_mp4.unlink(missing_ok=True)
    cmd = [
        cli, "render", str(proj_dir),
        "-o", str(raw_mp4),
        "-f", str(fps),
        "-q", "looks",
        "--no-browser-gpu",
        "--quiet",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"hyperframes render failed: {exc}"
    if proc.returncode != 0 or not raw_mp4.is_file() or raw_mp4.stat().st_size == 0:
        err = (proc.stderr or proc.stdout or "").strip()[:240]
        return False, f"hyperframes render exited {proc.returncode}: {err}"
    return _mux_chunk_with_audio(
        raw_mp4, wav_path, out_path, frames=frames, fps=fps, width=width, height=height,
    )


def render_manim_chunk(
    slide: Mapping[str, Any],
    *,
    frames: int,
    fps: int,
    wav_path: Path,
    out_path: Path,
    work_dir: Path,
    language: str = "mr",
    width: int = 1920,
    height: int = 1080,
    timeout: int = 180,
) -> tuple[bool, str]:
    """Render one chunk MP4 via Manim CE subprocess, muxed with chunk audio. Never raises."""
    if importlib.util.find_spec("manim") is None:
        return False, "Python package 'manim' is not installed."
    duration_s = max(1.0, frames / max(1, fps))
    heading = str(slide.get("heading") or slide.get("q") or "").strip()[:80]
    raw_items = slide.get("points") or slide.get("body") or slide.get("items") or []
    items = [str(x).strip()[:70] for x in raw_items if str(x).strip()][:4]
    font_name = "Nirmala UI" if language in {"mr", "hi"} else "Arial"
    m_dir = work_dir / "manim-chunk"
    m_dir.mkdir(parents=True, exist_ok=True)
    scene_py = m_dir / "vlp_scene.py"
    scene_py.write_text(
        "from manim import *\n\n"
        "class VlpSlideScene(Scene):\n"
        "    def construct(self):\n"
        '        self.camera.background_color = "#0f172a"\n'
        f"        heading = Text({heading!r}, font={font_name!r}, font_size=38, color=WHITE).to_edge(UP, buff=0.55)\n"
        '        bar = Line(LEFT * 4.5, RIGHT * 4.5, color="#f5b942", stroke_width=4).next_to(heading, DOWN, buff=0.18)\n'
        f"        items = {items!r}\n"
        "        cards = VGroup()\n"
        "        for i, txt in enumerate(items, 1):\n"
        '            box = RoundedRectangle(width=10.5, height=1.05, corner_radius=0.18, color="#38bdf8", '
        'fill_color="#1e293b", fill_opacity=0.95, stroke_width=2.5)\n'
        f"            lbl = Text(f'{{i}}. {{txt}}', font={font_name!r}, font_size=24, color=WHITE).move_to(box)\n"
        "            cards.add(VGroup(box, lbl))\n"
        "        if len(cards) > 0:\n"
        "            cards.arrange(DOWN, buff=0.28).next_to(bar, DOWN, buff=0.45)\n"
        "        self.play(FadeIn(heading), Create(bar), run_time=0.5)\n"
        "        for card in cards:\n"
        "            self.play(FadeIn(card, shift=UP * 0.18), run_time=0.35)\n"
        f"        elapsed = 0.5 + 0.35 * len(cards)\n"
        f"        rem = max(0.2, {duration_s:.3f} - elapsed)\n"
        "        self.wait(rem)\n",
        encoding="utf-8",
    )
    media_dir = m_dir / "media"
    cmd = [
        sys.executable, "-m", "manim",
        "-ql", "-r", f"{width},{height}",
        "--fps", str(fps),
        "--media_dir", str(media_dir),
        str(scene_py), "VlpSlideScene",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"manim render failed: {exc}"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:240]
        return False, f"manim exited {proc.returncode}: {err}"
    mp4s = sorted(media_dir.rglob("VlpSlideScene.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not mp4s:
        return False, "manim produced no MP4 output."
    return _mux_chunk_with_audio(
        mp4s[0], wav_path, out_path, frames=frames, fps=fps, width=width, height=height,
    )


def try_render_optional_chunk(
    slide: Mapping[str, Any],
    *,
    meta: Mapping[str, Any],
    frames: int,
    fps: int,
    wav_path: Path,
    out_path: Path,
    work_dir: Path,
    language: str = "mr",
    width: int = 1920,
    height: int = 1080,
) -> tuple[str, str]:
    """Attempt optional HyperFrames/Manim chunk rendering first.

    Returns ``(used_engine, fallback_reason)``. When ``used_engine == 'pillow_ffmpeg'``,
    the caller should fall back to ``Compositor(...).render_chunk(...)``.
    """
    ve = meta.get("visual_engine") if isinstance(meta, Mapping) else None
    engine = str((ve or {}).get("resolved") or ENGINE_PILLOW) if isinstance(ve, Mapping) else ENGINE_PILLOW
    if engine not in {ENGINE_HYPERFRAMES, ENGINE_MANIM}:
        return ENGINE_PILLOW, ""
    # Preserve exact frame-synced timers, options, and evidence cues on MCQ/practice slides.
    if str(slide.get("kind") or "") in {"mcq", "practice"}:
        return ENGINE_PILLOW, "mcq/practice slide kept on pillow_ffmpeg for exact cue/timer sync."
    runner = render_hyperframes_chunk if engine == ENGINE_HYPERFRAMES else render_manim_chunk
    ok, reason = runner(
        slide,
        frames=frames,
        fps=fps,
        wav_path=wav_path,
        out_path=out_path,
        work_dir=work_dir,
        language=language,
        width=width,
        height=height,
    )
    if ok:
        return engine, ""
    return ENGINE_PILLOW, f"{engine} failed, fell back to pillow_ffmpeg: {reason}"
