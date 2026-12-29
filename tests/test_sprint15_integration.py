"""Sprint 15 (Phase C, Package C4): end-to-end visual pipeline integration tests."""

from __future__ import annotations

import copy
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from vlp.sprint15_visual_pipeline import (
    SUBJECTS,
    FrameVisualPlan,
    LessonVisualPlan,
    VisualPipelineError,
    build_lesson_visual_plan,
    build_visual_frame_plan,
    contact_sheet_external_references,
    render_contact_sheet_html,
    validate_visual_plan,
)
from vlp.visual_diagrams import generate_diagram
from vlp.visual_diagrams.base import extract_visible_text
from vlp.visuals.visual_assets import AssetRecord, CropBounds, VisualAssetRegistry

FIXTURES = Path(__file__).parent / "fixtures" / "sprint15" / "diagram_specs.json"
SPECS: dict[str, dict[str, Any]] = {
    s["diagram_id"]: {k: v for k, v in s.items() if k != "expected_labels"}
    for s in json.loads(FIXTURES.read_text(encoding="utf-8"))["specs"]
}
EXPECTED_LABELS: dict[str, list[str]] = {
    s["diagram_id"]: list(s.get("expected_labels", []))
    for s in json.loads(FIXTURES.read_text(encoding="utf-8"))["specs"]
}

DEVANAGARI = re.compile(r"[\u0900-\u097f]")

# subject -> (medium, diagram fixture id, Devanagari expected?)
SUBJECT_CASES: dict[str, tuple[str, str, bool]] = {
    "mathematics": ("mr", "s15-number-line-mr", True),
    "marathi_poetry": ("mr", "s15-language-structure-mr", True),
    "marathi_prose": ("mr", "s15-language-structure-mr", True),
    "english": ("en", "s15-timeline-en", False),
    "science": ("mr", "s15-science-cycle-mr", True),
    "iq": ("en", "s15-iq-pattern-grid-en", False),
}


def make_record(
    asset_id: str,
    *,
    review: str = "verified",
    rights: str = "permitted",
    tags: tuple[str, ...] = ("fraction",),
    subject: str = "mathematics",
    medium: str = "mr",
) -> AssetRecord:
    return AssetRecord(
        asset_id=asset_id,
        source_id="balbharati-demo",
        page=12,
        bounds=CropBounds(0.1, 0.1, 0.4, 0.3),
        rights_status=rights,
        review_status=review,
        concept_tags=list(tags),
        subject=subject,
        medium=medium,
        caption=" ".join(tags),
    )


def registry() -> VisualAssetRegistry:
    return VisualAssetRegistry(
        [
            make_record("crop-ok", tags=("fraction",)),
            make_record("crop-pending", review="pending_human_review", tags=("pending-fig",)),
            make_record("crop-rejected", review="rejected", tags=("rejected-fig",)),
            make_record("crop-restricted", rights="restricted", tags=("restricted-fig",)),
            make_record("crop-uncertain", review="uncertain", tags=("uncertain-fig",)),
            make_record("crop-rights-unknown", rights="unknown", tags=("unknown-rights-fig",)),
        ]
    )


def crop_beat(beat_id: str, **extra: Any) -> dict[str, Any]:
    beat = {
        "beat_id": beat_id,
        "stage": "concept",
        "title": "पाठ्यपुस्तक आकृती",
        "visual_intent": "source_excerpt",
        "on_screen_text": "पुस्तकातील चित्र पाहा.",
    }
    beat.update(extra)
    return beat


def diagram_beat(beat_id: str, spec_id: str, subject: str) -> dict[str, Any]:
    return {
        "beat_id": beat_id,
        "stage": "concept",
        "title": f"{subject} diagram",
        "visual_intent": "labelled_diagram",
        "on_screen_text": "आकृती पाहा / Look at the diagram.",
        "diagram_spec": copy.deepcopy(SPECS[spec_id]),
    }


def assert_geometry_ok(frame: FrameVisualPlan) -> None:
    layout = frame.layout
    assert not layout.has_overlaps(), frame.beat_id
    assert layout.is_within_canvas(), frame.beat_id
    boxes = layout.zones()
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert not a.overlaps(b), (frame.beat_id, a.name, b.name)


# ---------------------------------------------------------------------------
# Six subjects: C2 diagrams placed into C3 contextual layouts
# ---------------------------------------------------------------------------


def test_subject_cases_cover_all_six_subjects() -> None:
    assert set(SUBJECT_CASES) == set(SUBJECTS)
    assert len(SUBJECTS) == 6


@pytest.mark.parametrize("subject", sorted(SUBJECT_CASES))
def test_subject_diagram_placed_in_contextual_layout(subject: str) -> None:
    medium, spec_id, devanagari = SUBJECT_CASES[subject]
    plan = build_lesson_visual_plan(
        {"lesson_id": f"L-{subject}", "subject": subject, "medium": medium,
         "beats": [diagram_beat("d1", spec_id, subject)]},
        registry=registry(),
    )
    assert validate_visual_plan(plan) == []
    (frame,) = plan.frames
    assert frame.visual_slot_state == "original_diagram"
    assert frame.requested_visual == "original_diagram"
    assert frame.subject == subject
    assert frame.diagram is not None
    assert frame.diagram_id == frame.diagram["diagram_id"]
    assert frame.layout.visual_box is not None
    assert frame.layout.rendered_asset_id is None
    assert_geometry_ok(frame)

    # Diagram equals the standalone C2 output (same digest, same markup).
    direct = generate_diagram(SPECS[spec_id]).to_dict()
    assert frame.diagram["svg_markup"] == direct["svg_markup"]
    assert frame.diagram["provenance_digest"] == direct["provenance_digest"]
    assert frame.visual_intent_trace["provenance_digest"] == direct["provenance_digest"]
    assert frame.visual_intent_trace["diagram_id"] == direct["diagram_id"]

    visible = " ".join(extract_visible_text(frame.diagram["svg_markup"]))
    labels = [str(x) for x in frame.diagram["labels"]]
    for expected in EXPECTED_LABELS[spec_id]:
        assert expected in visible or expected in labels, (subject, expected)
    if devanagari:
        assert DEVANAGARI.search(visible), subject


def test_all_subjects_in_one_contact_sheet() -> None:
    plans = [
        build_lesson_visual_plan(
            {"lesson_id": f"L-{s}", "subject": s, "medium": m, "beats": [diagram_beat("d1", sid, s)]}
        )
        for s, (m, sid, _) in SUBJECT_CASES.items()
    ]
    doc = render_contact_sheet_html(plans)
    for s in SUBJECTS:
        assert f'data-lesson-id="L-{s}"' in doc
    assert doc.count('data-slot-state="original_diagram"') == 6


# ---------------------------------------------------------------------------
# S10-02 crop gate
# ---------------------------------------------------------------------------


def test_verified_permitted_crop_is_placed_by_asset_id_and_by_concept() -> None:
    by_id = build_visual_frame_plan(crop_beat("c1", asset_id="crop-ok"), registry=registry(), subject="mathematics")
    by_tags = build_visual_frame_plan(
        crop_beat("c2", concept_tags=["fraction"]), registry=registry(), subject="mathematics", medium="mr"
    )
    for frame in (by_id, by_tags):
        assert frame.visual_slot_state == "verified_crop"
        assert frame.asset_id == "crop-ok"
        assert frame.asset is not None and frame.asset["review_status"] == "verified"
        assert frame.layout.rendered_asset_id == "crop-ok"
        assert frame.layout.layout_family == "crop_callout"
        assert frame.blocked_asset_id is None and frame.blocked_reason == ""
        assert_geometry_ok(frame)


@pytest.mark.parametrize(
    ("asset_id", "match_status", "review", "rights"),
    [
        ("crop-pending", "blocked_pending_review", "pending_human_review", "permitted"),
        ("crop-rejected", "blocked_rejected", "rejected", "permitted"),
        ("crop-restricted", "blocked_rights", "verified", "restricted"),
        ("crop-uncertain", "uncertain", "uncertain", "permitted"),
        ("crop-rights-unknown", "blocked_rights", "verified", "unknown"),
        ("crop-does-not-exist", "missing", "missing", "unknown"),
    ],
)
def test_unverified_crops_are_explicitly_blocked(asset_id: str, match_status: str, review: str, rights: str) -> None:
    frame = build_visual_frame_plan(crop_beat("c", asset_id=asset_id), registry=registry(), subject="mathematics")
    assert frame.visual_slot_state == "blocked_unverified_crop"
    assert frame.is_blocked
    assert frame.blocked_asset_id == asset_id
    assert frame.blocked_reason
    assert frame.match_status == match_status
    assert frame.blocked_review_status == review
    assert frame.blocked_rights_status == rights
    assert frame.asset_id is None and frame.asset is None
    assert frame.layout.rendered_asset_id is None
    assert frame.layout.rendered_diagram is None
    assert frame.diagram is None


@pytest.mark.parametrize("tags", [["pending-fig"], ["rejected-fig"], ["restricted-fig"], ["uncertain-fig"]])
def test_concept_match_to_blocked_crop_is_blocked(tags: list[str]) -> None:
    frame = build_visual_frame_plan(crop_beat("c", concept_tags=tags), registry=registry(), subject="mathematics")
    assert frame.visual_slot_state == "blocked_unverified_crop"
    assert frame.blocked_asset_id is not None


def test_missing_concept_match_and_crop_required_without_registry_are_blocked() -> None:
    no_match = build_visual_frame_plan(
        crop_beat("m1", concept_tags=["nothing-like-this"]), registry=registry(), subject="mathematics"
    )
    empty = build_visual_frame_plan(
        crop_beat("m2", visual_intent={"kind": "source_excerpt", "crop_required": True}), registry=None
    )
    for frame in (no_match, empty):
        assert frame.visual_slot_state == "blocked_unverified_crop"
        assert frame.match_status == "missing"
        assert frame.blocked_review_status == "missing"
        assert frame.blocked_reason


def test_ambiguous_match_between_usable_crops_is_blocked_not_guessed() -> None:
    reg = VisualAssetRegistry([make_record("twin-a", tags=("triangle",)), make_record("twin-b", tags=("triangle",))])
    frame = build_visual_frame_plan(crop_beat("a", concept_tags=["triangle"]), registry=reg, subject="mathematics")
    assert frame.match_status == "uncertain"
    assert frame.visual_slot_state == "blocked_unverified_crop"
    assert frame.layout.rendered_asset_id is None


def test_blocked_crop_is_not_silently_replaced_by_supplied_diagram() -> None:
    beat = crop_beat("x", asset_id="crop-pending", diagram_spec=copy.deepcopy(SPECS["s15-number-line-mr"]))
    frame = build_visual_frame_plan(beat, registry=registry(), subject="mathematics")
    assert frame.visual_slot_state == "blocked_unverified_crop"
    assert frame.diagram is None
    assert any("not substituted" in w for w in frame.warnings)


def test_verified_crop_wins_over_diagram_when_both_supplied() -> None:
    beat = crop_beat("x", asset_id="crop-ok", diagram_spec=copy.deepcopy(SPECS["s15-number-line-mr"]))
    frame = build_visual_frame_plan(beat, registry=registry(), subject="mathematics")
    assert frame.visual_slot_state == "verified_crop"


def test_pipeline_never_changes_registry_review_state() -> None:
    reg = registry()
    before = reg.to_dict()
    build_lesson_visual_plan(
        [crop_beat("a", asset_id="crop-pending"), crop_beat("b", asset_id="crop-rejected")],
        registry=reg,
        subject="mathematics",
    )
    assert reg.to_dict() == before
    pending = reg.get("crop-pending")
    assert pending is not None and pending.review_status == "pending_human_review"


def test_registry_accepts_list_and_dict_payloads() -> None:
    reg = registry()
    beat = crop_beat("c", asset_id="crop-ok")
    a = build_visual_frame_plan(beat, registry=reg, subject="mathematics")
    b = build_visual_frame_plan(beat, registry=reg.to_dict(), subject="mathematics")
    c = build_visual_frame_plan(beat, registry=[r.to_dict() for r in reg.list_assets()], subject="mathematics")
    assert a.provenance_digest == b.provenance_digest == c.provenance_digest
    with pytest.raises(VisualPipelineError):
        build_visual_frame_plan(beat, registry={"nope": 1})


# ---------------------------------------------------------------------------
# Text-only beats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "beat",
    [
        {"beat_id": "t1", "stage": "recap", "visual_intent": "text_only", "on_screen_text": "सारांश"},
        {"beat_id": "t2", "stage": "recap", "visual_intent": "recap_points", "on_screen_text": "Recap"},
        {"beat_id": "t3", "stage": "concept", "visual_intent": "structured_text", "on_screen_text": "Explain"},
        {
            "beat_id": "t4",
            "stage": "concept",
            "visual_intent": "text_only",
            "visual_source": "text_only",
            "diagram_spec": None,
        },
    ],
)
def test_text_only_beats_have_no_forced_image(beat: dict[str, Any]) -> None:
    frame = build_visual_frame_plan(beat, registry=registry(), subject="english", medium="en")
    assert frame.visual_slot_state == "text_only"
    assert frame.layout.visual_box is None
    assert frame.diagram is None and frame.asset_id is None
    assert not frame.is_blocked
    assert_geometry_ok(frame)


def test_text_only_intent_ignores_matching_registry_crop() -> None:
    beat = {"beat_id": "t", "stage": "concept", "visual_intent": "text_only", "concept_tags": ["fraction"]}
    frame = build_visual_frame_plan(beat, registry=registry(), subject="mathematics")
    assert frame.visual_slot_state == "text_only"
    assert frame.requested_visual == "text_only"


def test_invalid_diagram_spec_falls_back_to_text_only_with_warning() -> None:
    beat = diagram_beat("bad", "s15-number-line-mr", "mathematics")
    beat["diagram_spec"]["kind"] = "not_a_kind"
    frame = build_visual_frame_plan(beat, subject="mathematics")
    assert frame.visual_slot_state == "text_only"
    assert any("rejected by C2" in w for w in frame.warnings)


# ---------------------------------------------------------------------------
# Lesson plan, determinism, provenance
# ---------------------------------------------------------------------------


def mixed_lesson() -> dict[str, Any]:
    return {
        "lesson_id": "L-mixed",
        "subject": "mathematics",
        "medium": "mr",
        "beats": [
            diagram_beat("d1", "s15-number-line-mr", "mathematics"),
            diagram_beat("d2", "s15-place-value-mr", "mathematics"),
            crop_beat("c1", asset_id="crop-ok"),
            crop_beat("c2", asset_id="crop-pending"),
            crop_beat("c3", asset_id="crop-rejected"),
            crop_beat("c4", asset_id="crop-restricted"),
            crop_beat("c5", asset_id="missing-crop"),
            {"beat_id": "t1", "stage": "recap", "visual_intent": "text_only", "on_screen_text": "सारांश"},
        ],
    }


def test_mixed_lesson_slot_counts_and_validation() -> None:
    plan = build_lesson_visual_plan(mixed_lesson(), registry=registry())
    assert isinstance(plan, LessonVisualPlan)
    assert plan.slot_counts() == {
        "verified_crop": 1,
        "original_diagram": 2,
        "text_only": 1,
        "blocked_unverified_crop": 4,
    }
    assert [f.beat_id for f in plan.blocked_frames] == ["c2", "c3", "c4", "c5"]
    assert validate_visual_plan(plan) == []
    data = plan.to_dict()
    assert data["blocked_beat_ids"] == ["c2", "c3", "c4", "c5"]
    json.dumps(data, ensure_ascii=False)


def test_determinism_and_provenance_consistency() -> None:
    a = build_lesson_visual_plan(mixed_lesson(), registry=registry())
    b = build_lesson_visual_plan(copy.deepcopy(mixed_lesson()), registry=registry())
    assert a.to_dict() == b.to_dict()
    assert a.provenance_digest == b.provenance_digest
    for fa, fb in zip(a.frames, b.frames, strict=True):
        assert fa.provenance_digest == fb.provenance_digest
        assert len(fa.provenance_digest) == 64
        assert fa.visual_intent_trace["provenance_digest"]
    digests = [f.provenance_digest for f in a.frames]
    assert len(set(digests)) == len(digests)

    changed = mixed_lesson()
    changed["beats"][3]["asset_id"] = "crop-ok"
    c = build_lesson_visual_plan(changed, registry=registry())
    assert c.frames[3].provenance_digest != a.frames[3].provenance_digest
    assert c.provenance_digest != a.provenance_digest
    assert c.frames[0].provenance_digest == a.frames[0].provenance_digest


def test_theme_does_not_change_plan() -> None:
    a = build_lesson_visual_plan(mixed_lesson(), registry=registry(), theme="chai_hybrid")
    b = build_lesson_visual_plan(mixed_lesson(), registry=registry(), theme="whiteboard")
    assert [f.layout.to_dict() for f in a.frames] == [f.layout.to_dict() for f in b.frames]


def test_lesson_input_shapes_and_errors() -> None:
    beats = mixed_lesson()["beats"]
    plan = build_lesson_visual_plan(beats, registry=registry(), subject="mathematics", medium="mr")
    assert len(plan.frames) == len(beats)
    with pytest.raises(VisualPipelineError):
        build_lesson_visual_plan({"beats": "nope"})
    with pytest.raises(VisualPipelineError):
        build_visual_frame_plan("nope")  # type: ignore[arg-type]


def test_pedagogy_plan_input_from_sprint14() -> None:
    from vlp.lessons.pedagogy_plan import PedagogyBeat, VisualIntent

    beat = PedagogyBeat(
        beat_id="pb1",
        stage="concept",
        role="explain",
        title="Number line",
        teaching_text="Count jumps.",
        visual_intent=VisualIntent("labelled_diagram", semantic={"diagram_spec": SPECS["s15-number-line-mr"]}),
    )
    frame = build_visual_frame_plan(beat, subject="mathematics", medium="mr")
    assert frame.beat_id == "pb1"
    assert frame.visual_slot_state == "original_diagram"


# ---------------------------------------------------------------------------
# Contact sheet
# ---------------------------------------------------------------------------


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attrs.extend(attrs)


def test_contact_sheet_is_self_contained_and_shows_traces_and_blocked_badges() -> None:
    plan = build_lesson_visual_plan(mixed_lesson(), registry=registry())
    doc = render_contact_sheet_html(plan)
    assert doc == render_contact_sheet_html(build_lesson_visual_plan(mixed_lesson(), registry=registry()))
    assert doc.startswith("<!DOCTYPE html>")
    assert doc.rstrip().endswith("</html>")

    parser = _Collector()
    parser.feed(doc)
    assert "script" not in parser.tags
    assert "link" not in parser.tags
    assert "img" not in parser.tags
    for name, value in parser.attrs:
        if name in ("src", "href"):
            pytest.fail(f"external reference attribute {name}={value}")
    assert contact_sheet_external_references(doc) == []
    assert "http://" not in doc.replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert "https://" not in doc

    assert "visual intent trace" in doc
    for frame in plan.frames:
        assert f'data-beat-id="{frame.beat_id}"' in doc
        assert frame.provenance_digest in doc
        assert frame.visual_intent_trace["provenance_digest"] in doc
    assert plan.provenance_digest in doc
    assert doc.count("BLOCKED crop badge: blocked_unverified_crop") == 4
    for blocked in plan.blocked_frames:
        assert blocked.blocked_asset_id is not None
        assert blocked.blocked_asset_id in doc
    assert "S10-02" in doc
    assert "संख्यारेषेवर बेरीज" in doc  # Devanagari diagram title survives inline SVG embedding


def test_contact_sheet_escapes_beat_text() -> None:
    lesson = {"lesson_id": "<L>", "subject": "english", "medium": "en", "beats": [
        {"beat_id": "e1", "stage": "concept", "title": "<b>bold</b>", "visual_intent": "text_only",
         "on_screen_text": "a <script>alert(1)</script>"},
    ]}
    doc = render_contact_sheet_html(build_lesson_visual_plan(lesson))
    assert "<script>" not in doc
    assert "&lt;b&gt;bold&lt;/b&gt;" in doc
