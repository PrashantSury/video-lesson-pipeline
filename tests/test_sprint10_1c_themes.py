"""Sprint 10.1C: Theme management, override precedence, stale render detection, and preview API."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlencode

import pytest

from test_dashboard_sources import dashboard, request, token_for  # noqa: F401
from vlp.config import DEFAULT_THEME
from vlp.dashboard.themes import (
    ThemeError,
    episode_theme_status,
    list_themes,
    render_theme_preview,
    set_lesson_theme,
    set_series_theme,
)
from vlp.manifest import StateStore
from vlp.pipeline import Pipeline


def _post_form(srv, path: str, fields: dict[str, str]):
    origin = f"http://127.0.0.1:{srv.server_port}"
    data = urlencode(fields).encode()
    req = urllib.request.Request(
        origin + path,
        data=data,
        headers={"Origin": origin, "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


@pytest.mark.parametrize("name", ["forest_study", "clear_sky", "lilac_notes", "exam_focus"])
def test_study_theme_previews(name):
    entry = next(item for item in list_themes() if item["name"] == name)
    assert entry["vibe"] and entry["best_for"]
    for scene in ("hook", "steps"):
        assert render_theme_preview(name, scene).startswith(b"\x89PNG")


def test_list_themes_and_preview_png_cache():
    themes = list_themes()
    names = [t["name"] for t in themes]
    assert DEFAULT_THEME in names
    assert "whiteboard" in names
    assert "masterji" in names
    png1 = render_theme_preview(DEFAULT_THEME, "hook")
    png2 = render_theme_preview(DEFAULT_THEME, "hook")
    assert png1.startswith(b"\x89PNG\r\n\x1a\n")
    assert png1 == png2
    with pytest.raises(ThemeError) as exc:
        render_theme_preview("nonexistent_theme_xyz", "hook")
    assert exc.value.status == 404


def test_theme_precedence_stale_detection_and_preserves_video(project):
    series = project.series("example")
    pipe = Pipeline(series)
    ep_dir = pipe.ep_dir("ex01")
    ep_dir.mkdir(parents=True, exist_ok=True)
    video = ep_dir / "final.mp4"
    video.write_bytes(b"fake-previous-video")
    chunks_dir = ep_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    (chunks_dir / "manifest.json").write_text(
        json.dumps({"episode": "ex01", "theme": "chai_hybrid", "stitched": {"theme": "chai_hybrid"}}),
        encoding="utf-8",
    )
    with StateStore(series.out_dir).open() as states:
        ep = states.episode("ex01")
        ep.data["state"] = "approved"

    # Ensure ex01 inherits from series/style (sample lesson may set an explicit theme)
    set_lesson_theme(project, "example", "ex01", None)
    # Baseline matches rendered theme -> not stale
    st0 = episode_theme_status(project, "example", "ex01")
    assert st0["selected_theme"] == "chai_hybrid"
    assert st0["rendered_theme"] == "chai_hybrid"
    assert st0["theme_mismatch"] is False
    assert st0["render_stale"] is False

    # Series preference changes -> stale + needs_reapproval, previous final.mp4 untouched
    set_series_theme(project, "example", "chalkboard")
    st1 = episode_theme_status(project, "example", "ex01")
    assert st1["selected_theme"] == "chalkboard"
    assert st1["source"] == "series"
    assert st1["theme_mismatch"] is True
    assert st1["render_stale"] is True
    assert st1["needs_reapproval"] is True
    assert video.read_bytes() == b"fake-previous-video"

    # Lesson override wins over series preference
    st2 = set_lesson_theme(project, "example", "ex01", "masterji")
    assert st2["selected_theme"] == "masterji"
    assert st2["source"] == "lesson"
    assert st2["lesson_theme"] == "masterji"

    # Clearing lesson override falls back to series preference
    st3 = set_lesson_theme(project, "example", "ex01", "")
    assert st3["selected_theme"] == "chalkboard"
    assert st3["source"] == "series"
    assert st3["lesson_theme"] is None

    # Clearing series preference falls back to style/default
    set_series_theme(project, "example", None)
    st4 = episode_theme_status(project, "example", "ex01")
    assert st4["selected_theme"] == "chai_hybrid"
    assert st4["source"] in {"style", "default"}


def test_theme_validation_and_uploaded_protection(project):
    with pytest.raises(ThemeError) as exc1:
        set_series_theme(project, "example", "not-a-theme")
    assert exc1.value.status == 400

    with pytest.raises(ThemeError) as exc2:
        set_lesson_theme(project, "example", "ex01", "not-a-theme")
    assert exc2.value.status == 400

    series = project.series("example")
    with StateStore(series.out_dir).open() as states:
        states.episode("ex01").data["state"] = "uploaded"
    with pytest.raises(ThemeError) as exc3:
        set_lesson_theme(project, "example", "ex01", "chalkboard")
    assert exc3.value.status == 409


def test_theme_http_endpoints(project, dashboard):  # noqa: F811
    status, data = request(dashboard, "GET", "/api/themes")
    assert status == 200
    payload = json.loads(data)
    assert any(t["name"] == DEFAULT_THEME for t in payload["themes"])

    status, data = request(dashboard, "GET", "/api/themes?series=example")
    assert status == 200
    snap = json.loads(data)
    assert snap["series"] == "example"
    assert any(e["episode"] == "ex01" for e in snap["episodes"])

    status, png = request(dashboard, "GET", "/api/themes/preview/chai_hybrid?scene=hook")
    assert status == 200
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    tok = token_for(dashboard)
    # Bad CSRF token rejected
    code, _ = _post_form(dashboard, "/api/themes/series", {"token": "wrong", "series": "example", "theme": "chalkboard"})
    assert code == 403

    # Set & clear series theme
    code, body = _post_form(dashboard, "/api/themes/series", {"token": tok, "series": "example", "theme": "chalkboard"})
    assert code == 200
    assert body["series_theme"] == "chalkboard"

    code, body = _post_form(
        dashboard,
        "/api/themes/lesson",
        {"token": tok, "series": "example", "episode": "ex01", "theme": "masterji"},
    )
    assert code == 200
    assert body["selected_theme"] == "masterji"
    assert body["source"] == "lesson"

    code, body = _post_form(dashboard, "/api/themes/lesson", {"token": tok, "series": "example", "episode": "ex01", "theme": ""})
    assert code == 200
    assert body["selected_theme"] == "chalkboard"
    assert body["source"] == "series"
