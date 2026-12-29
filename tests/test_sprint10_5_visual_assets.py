"""Sprint 10.5 acceptance tests: 4-stage crop trace, reorder survival, blocked unverified assets, and poem stanzas."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from vlp.figures import image_mapping
from vlp.lessons.lesson import Lesson
from vlp.render.compositor import Compositor
from vlp.render.gallery import DEFAULT_STYLE, RenderReport, _timing
from vlp.util import atomic_write_json, sha256_file
from vlp.visuals.visual_assets import check_poem_integrity, trace_assets


def _make_png(path: Path, colour: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (320, 220), colour).save(path, format="PNG")


def _slide(cid: str, sid: str, text: str, page: int, *, intent: str | None = None, **extra) -> dict:
    s: dict = {
        "content_id": cid,
        "id": sid,
        "kind": "text",
        "heading": f"Slide {cid}",
        "body": [text],
        "provenance": {"source_path": "sources/book.pdf", "checksum": "chk1", "pdf_page": page},
    }
    if intent:
        s["teaching_intent"] = intent
    s.update(extra)
    return s


def test_reorder_keeps_permitted_crop_visible_and_blocks_unverified_crop(project, monkeypatch):
    """Acceptance: reorder slides, verify permitted crop renders visibly, unverified crop falls back to text_only."""
    series = project.series("example")
    lesson_path = series.lesson_path("ex01")
    assets_dir = lesson_path.with_suffix(".assets")
    _make_png(assets_dir / "flower.png", (200, 40, 40))
    _make_png(assets_dir / "draft_map.png", (40, 40, 200))

    crops = [
        {
            "id": "crop:flower", "name": "flower.png", "source": "book.pdf",
            "path": "sources/book.pdf", "checksum": "chk1", "page": 2,
            "verified": True, "state": "cropped", "evidence": "ev1",
        },
        {
            "id": "crop:draft", "name": "draft_map.png", "source": "book.pdf",
            "path": "sources/book.pdf", "checksum": "chk1", "page": 3,
            "verified": False, "state": "cropped", "evidence": "ev2",
        },
    ]
    monkeypatch.setattr(image_mapping, "inventory", lambda *args: crops)

    # Reordered lesson: poem (page 2) moved to second slide, page 3 first.
    data = {
        "id": "ex01",
        "title": "Poem & Visuals",
        "language": "mr",
        "theme": "chai_hybrid",
        "meta": {"generated_by": "exam_prep"},
        "slides": [
            _slide("cid-map", "s01-map", "नकाशा पाहा", 3),
            _slide("cid-poem", "s02-poem", "फुले फुलली बागेत", 2, intent="poem"),
        ],
    }
    image_mapping.apply_mapping(data, crops, {})
    atomic_write_json(lesson_path, data)

    # Permitted crop projected onto cid-poem; unverified crop blocked.
    assert data["slides"][1]["figure"] == "flower.png"
    assert "figure" not in data["slides"][0]

    # Render frames: permitted crop visibly changes rendered frame vs text-only slide.
    lesson_with_crop = Lesson.load(lesson_path)
    lesson_no_crop = Lesson(
        lesson_path,
        {**data, "slides": [{k: v for k, v in s.items() if k != "figure"} for s in data["slides"]]},
    )
    comp_yes = Compositor(lesson_with_crop, DEFAULT_STYLE, "chai_hybrid", None, RenderReport())
    comp_no = Compositor(lesson_no_crop, DEFAULT_STYLE, "chai_hybrid", None, RenderReport())
    frame_yes = comp_yes.frame(comp_yes.build_slide(1, _timing("text")), 5.0)
    frame_no = comp_no.frame(comp_no.build_slide(1, _timing("text")), 5.0)
    assert frame_yes.tobytes() != frame_no.tobytes()

    # Fake rendered artifact + manifest to verify all 4 trace stages.
    ep_dir = series.out_dir / "ex01"
    (ep_dir / "chunks").mkdir(parents=True, exist_ok=True)
    video = ep_dir / "final.mp4"
    video.write_bytes(b"synthetic-mp4")
    (ep_dir / "chunks" / "manifest.json").write_text(
        json.dumps({
            "episode": "ex01",
            "chunks": [{"id": "s02-poem"}, {"id": "s01-map"}],
            "stitched": {"video_sha256": sha256_file(video)},
        }),
        encoding="utf-8",
    )

    report = trace_assets(series, "ex01")
    assert report["total_crops"] == 2
    assert report["permitted_crops"] == 1
    assert report["blocked_crops"] == 1
    assert report["visible_in_render"] == 1
    assert report["poem_issues"] == []

    by_id = {item["crop_id"]: item for item in report["items"]}
    flower = by_id["crop:flower"]
    assert flower["chosen_slide"]["content_id"] == "cid-poem"
    assert flower["chosen_slide"]["slide_index"] == 2
    assert flower["projection"]["projected"] is True
    assert flower["projection"]["fallback"] == "render_crop"
    assert flower["rendered_frame"]["visible_in_render"] is True

    draft = by_id["crop:draft"]
    assert draft["projection"]["projected"] is False
    assert draft["projection"]["fallback"] == "text_only"
    assert draft["projection"]["reason_code"] == "unverified_or_missing_rights"
    assert draft["rendered_frame"]["visible_in_render"] is False


def test_missing_or_stale_asset_falls_back_to_text_only(project, monkeypatch):
    series = project.series("example")
    lesson_path = series.lesson_path("ex01")
    crops = [{
        "id": "crop:gone", "name": "gone.png", "source": "book.pdf",
        "path": "sources/book.pdf", "checksum": "chk1", "page": 2,
        "verified": True, "state": "stale", "evidence": "ev-gone",
    }]
    monkeypatch.setattr(image_mapping, "inventory", lambda *args: crops)
    data = {
        "id": "ex01", "title": "Missing", "language": "mr", "meta": {"generated_by": "exam_prep"},
        "slides": [_slide("cid-1", "s01", "मजकूर", 2)],
    }
    atomic_write_json(lesson_path, data)
    report = trace_assets(series, "ex01")
    item = report["items"][0]
    assert item["projection"]["fallback"] == "text_only"
    assert item["projection"]["reason_code"] == "missing_or_stale_asset"
    assert item["rendered_frame"]["visible_in_render"] is False


def test_poem_integrity_flags_truncated_or_blank_lines():
    assert check_poem_integrity({"teaching_intent": "poem", "body": ["पहिली ओळ", "दुसरी ओळ"]}) == []
    assert check_poem_integrity({"teaching_intent": "story", "body": ["..."]}) == []
    issues = check_poem_integrity({"teaching_intent": "poem", "body": ["पहिली ओळ...", ""]})
    assert len(issues) == 2
    assert "ellipsis" in issues[0].lower()
    assert "blank" in issues[1].lower()
