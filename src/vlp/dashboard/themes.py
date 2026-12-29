"""Dashboard video-theme management: catalog, preview cache, precedence, stale detection, and overrides.

Precedence mirrors `vlp.render.theme.resolve_theme`:
    CLI --theme > lesson JSON "theme" > series YAML "theme:" > style.yaml "theme:" > DEFAULT_THEME.

Changing a theme preference never touches or deletes an existing `final.mp4`, and never approves or
signs off an episode. Re-rendering through the pipeline updates `chunks/manifest.json` and revokes
any prior approval so the owner reviews the new video before upload.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from threading import Lock
from typing import Any

import yaml  # type: ignore[import-untyped]

from vlp.config import DEFAULT_THEME, ConfigError, Project
from vlp.lessons.lesson import Lesson, LessonError
from vlp.manifest import StateStore
from vlp.pipeline import Pipeline
from vlp.render.gallery import SCENES, render_scene
from vlp.render.theme import THEMES, UnknownThemeError, check_theme, resolve_theme, theme_names
from vlp.util import atomic_write_json, atomic_write_text

IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_PREVIEW_CACHE: dict[tuple[str, str], bytes] = {}
_PREVIEW_LOCK = Lock()
PREVIEW_SIZE = (480, 270)


class ThemeError(Exception):
    """A safe, request-level theme management error with an HTTP status."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def list_themes() -> list[dict[str, Any]]:
    """Return every registered visual theme in display order with its metadata."""
    out: list[dict[str, Any]] = []
    for name in theme_names():
        cls = THEMES[name]
        out.append({
            "name": name,
            "mode": getattr(cls, "mode", "legacy"),
            "vibe": getattr(cls, "vibe", "") or "",
            "best_for": getattr(cls, "best_for", "") or "",
            "default": name == DEFAULT_THEME,
            "shows_progress": bool(getattr(cls, "shows_progress", False)),
        })
    return out


def render_theme_preview(
    theme_name: str,
    scene: str = "hook",
    *,
    cache_dir: Path | None = None,
) -> bytes:
    """Render (and cache in memory + optional disk dir) a crisp 480x270 PNG preview."""
    try:
        valid = check_theme(theme_name, "preview")
    except UnknownThemeError as exc:
        raise ThemeError(404, str(exc)) from None
    scene_name = scene if scene in SCENES else "hook"
    key = (valid, scene_name)
    with _PREVIEW_LOCK:
        cached = _PREVIEW_CACHE.get(key)
        if cached is not None:
            return cached
    disk_path: Path | None = None
    if cache_dir is not None:
        disk_path = cache_dir / f"{valid}_{scene_name}_{PREVIEW_SIZE[0]}x{PREVIEW_SIZE[1]}.png"
        if disk_path.is_file() and not disk_path.is_symlink():
            try:
                data = disk_path.read_bytes()
                if data:
                    with _PREVIEW_LOCK:
                        _PREVIEW_CACHE[key] = data
                    return data
            except OSError:
                pass
    from PIL import Image

    image = render_scene(valid, scene_name)
    if image.size != PREVIEW_SIZE:
        image = image.resize(PREVIEW_SIZE, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, format="PNG", compress_level=3)
    data = buf.getvalue()
    with _PREVIEW_LOCK:
        _PREVIEW_CACHE[key] = data
    if disk_path is not None:
        try:
            disk_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = disk_path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(disk_path)
        except OSError:
            pass
    return data


def warm_theme_previews(cache_dir: Path, scene: str = "hook") -> None:
    """Pre-warm all theme preview thumbnails in the background (safe to ignore errors)."""
    for name in theme_names():
        try:
            render_theme_preview(name, scene, cache_dir=cache_dir)
        except (ThemeError, OSError, ValueError):
            continue


def _effective_source(lesson_theme: str | None, series_theme: str | None, style_theme: str | None) -> str:
    if lesson_theme:
        return "lesson"
    if series_theme:
        return "series"
    if style_theme:
        return "style"
    return "default"


def episode_theme_status(project: Project, series_key: str, ep_id: str) -> dict[str, Any]:
    """Compare the episode's effective selected theme against its last rendered theme and render key."""
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(ep_id):
        raise ThemeError(400, "Invalid series or episode identifier.")
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError):
        raise ThemeError(404, "Series not found.") from None
    series_theme = str(series.data["theme"]) if series.data.get("theme") else None
    try:
        style = series.style()
    except (ConfigError, OSError, ValueError):
        style = {}
    style_theme = str(style["theme"]) if style.get("theme") else None

    lesson_theme: str | None = None
    lesson_path = series.lesson_path(ep_id)
    has_lesson = lesson_path.is_file() and not lesson_path.is_symlink()
    if has_lesson:
        try:
            lesson = Lesson.load(lesson_path)
            raw = lesson.data.get("theme")
            lesson_theme = str(raw) if raw else None
        except (LessonError, OSError, ValueError):
            lesson_theme = None

    try:
        selected = resolve_theme(episode=lesson_theme, series=series_theme, style=style_theme)
    except UnknownThemeError as exc:
        raise ThemeError(422, str(exc)) from None
    source = _effective_source(lesson_theme, series_theme, style_theme)

    pipe = Pipeline(series)
    out = pipe.ep_dir(ep_id)
    has_video = (out / "final.mp4").is_file() and not (out / "final.mp4").is_symlink()
    rendered_theme: str | None = None
    state_name = "planned"
    recorded_render_key: str | None = None
    try:
        with StateStore(series.out_dir).open(read_only=True) as states:
            ep = states.episode(ep_id)
            state_name = ep.state
            recorded_render_key = (ep.data.get("hashes") or {}).get("render")
    except (OSError, ValueError):
        pass

    try:
        manifest_path = out / "chunks" / "manifest.json"
        if manifest_path.is_file() and not manifest_path.is_symlink():
            import json

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            stitched = manifest.get("stitched") if isinstance(manifest.get("stitched"), dict) else {}
            raw_theme = stitched.get("theme") or manifest.get("theme")
            rendered_theme = str(raw_theme) if raw_theme else None
    except (OSError, ValueError):
        rendered_theme = None

    key_mismatch = False
    if has_lesson and has_video and recorded_render_key:
        try:
            key_mismatch = pipe._plan(ep_id)["key"] != recorded_render_key
        except (ConfigError, LessonError, OSError, ValueError, KeyError, TypeError):
            key_mismatch = False

    theme_mismatch = bool(has_video and rendered_theme and rendered_theme != selected)
    render_stale = bool(has_video and (theme_mismatch or key_mismatch))
    needs_reapproval = bool(render_stale and state_name in {"approved", "uploaded"})

    return {
        "series": series_key,
        "episode": ep_id,
        "state": state_name,
        "has_lesson": has_lesson,
        "has_video": has_video,
        "selected_theme": selected,
        "source": source,
        "lesson_theme": lesson_theme,
        "series_theme": series_theme,
        "style_theme": style_theme,
        "rendered_theme": rendered_theme,
        "theme_mismatch": theme_mismatch,
        "render_stale": render_stale,
        "needs_reapproval": needs_reapproval,
    }


def series_themes_snapshot(project: Project, series_key: str) -> dict[str, Any]:
    """Return theme catalog, series preference, and per-episode theme/stale status."""
    if not IDENT.fullmatch(series_key):
        raise ThemeError(400, "Invalid series identifier.")
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError):
        raise ThemeError(404, "Series not found.") from None
    episodes = []
    for item in series.data.get("episodes") or []:
        ep_id = str(item.get("id") or "")
        if IDENT.fullmatch(ep_id):
            episodes.append(episode_theme_status(project, series_key, ep_id))
    return {
        "series": series_key,
        "series_theme": str(series.data["theme"]) if series.data.get("theme") else None,
        "themes": list_themes(),
        "scenes": list(SCENES),
        "episodes": episodes,
    }


def set_series_theme(project: Project, series_key: str, theme_name: str | None) -> dict[str, Any]:
    """Set or clear `theme:` in `content/series/<series>.yaml`, preserving comments and layout."""
    if not IDENT.fullmatch(series_key):
        raise ThemeError(400, "Invalid series identifier.")
    cleaned = (theme_name or "").strip() or None
    if cleaned is not None:
        try:
            cleaned = check_theme(cleaned, "series theme")
        except UnknownThemeError as exc:
            raise ThemeError(400, str(exc)) from None
    path = project.root / "content" / "series" / f"{series_key}.yaml"
    if not path.is_file() or path.is_symlink():
        raise ThemeError(404, "Series file not found.")
    text = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict):
        raise ThemeError(500, "Series YAML could not be parsed.")
    # Preserve comments and layout by editing only a top-level `theme:` line when possible.
    lines = text.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in text else "\n"
    theme_idx = next((i for i, line in enumerate(lines) if re.match(r"^theme\s*:", line)), None)
    if cleaned is None:
        if theme_idx is not None:
            del lines[theme_idx]
    else:
        entry = f"theme: {cleaned}{newline}"
        if theme_idx is not None:
            lines[theme_idx] = entry
        else:
            if lines and not lines[-1].endswith(("\n", "\r\n")):
                lines[-1] += newline
            lines.append(entry)
    atomic_write_text(path, "".join(lines))
    return {"series": series_key, "series_theme": cleaned}


def set_lesson_theme(project: Project, series_key: str, ep_id: str, theme_name: str | None) -> dict[str, Any]:
    """Set or clear `"theme"` on a lesson JSON. Refuses to edit uploaded lessons."""
    if not IDENT.fullmatch(series_key) or not IDENT.fullmatch(ep_id):
        raise ThemeError(400, "Invalid series or episode identifier.")
    cleaned = (theme_name or "").strip() or None
    if cleaned is not None:
        try:
            cleaned = check_theme(cleaned, "lesson theme")
        except UnknownThemeError as exc:
            raise ThemeError(400, str(exc)) from None
    try:
        series = project.series(series_key)
    except (ConfigError, OSError, ValueError):
        raise ThemeError(404, "Series not found.") from None
    try:
        with StateStore(series.out_dir).open(read_only=True) as states:
            if states.episode(ep_id).state == "uploaded":
                raise ThemeError(409, "Uploaded episodes cannot have their theme changed.")
    except ThemeError:
        raise
    except (OSError, ValueError):
        pass
    # Serialize with guarded slide-editor saves so neither write overwrites the other.
    from vlp.dashboard.sprint17_workflow import lesson_write_lock

    with lesson_write_lock():
        return _set_lesson_theme_locked(project, series, series_key, ep_id, cleaned)


def _set_lesson_theme_locked(
    project: Project, series: Any, series_key: str, ep_id: str, cleaned: str | None,
) -> dict[str, Any]:
    lesson_path = series.lesson_path(ep_id)
    if not lesson_path.is_file() or lesson_path.is_symlink():
        raise ThemeError(404, "Lesson file not found.")
    try:
        lesson = Lesson.load(lesson_path)
    except (LessonError, OSError, ValueError):
        raise ThemeError(422, "Lesson JSON could not be loaded.") from None
    data = dict(lesson.data)
    if cleaned is None:
        data.pop("theme", None)
    else:
        data["theme"] = cleaned
    atomic_write_json(lesson_path, data)
    return episode_theme_status(project, series_key, ep_id)
