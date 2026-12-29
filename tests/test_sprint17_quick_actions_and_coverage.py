"""Sprint 17 (Phase E, Package E2) exhaustive tests: quick actions, evidence, storyboard & coverage."""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from typing import Any

import pytest

from vlp.dashboard.coverage_workspace import (
    COVERAGE_STATUSES,
    CoverageItem,
    build_coverage_workspace,
    summarize_bulk_selection,
    summarize_coverage,
)
from vlp.dashboard.coverage_workspace import (
    DEFAULT_DASHBOARD_THEME as COVERAGE_THEME,
)
from vlp.dashboard.slide_quick_actions import (
    APPROVED_LAYOUT_FAMILIES,
    DEFAULT_DASHBOARD_THEME,
    QUICK_ACTION_IDS,
    SLIDE_KIND_REGISTRY,
    SUPPORTED_SLIDE_KINDS,
    StoryboardContext,
    apply_quick_action,
    build_slide_evidence_view,
    build_storyboard_preview,
    get_slide_kind_spec,
    is_supported_slide_kind,
    list_quick_actions_for_slide,
)
from vlp.lessons.contextual_layouts import LAYOUT_FAMILIES, VisualIntentTrace

_CLI_COMMAND_RE = re.compile(r"\b(?:vlp|pytest|mypy|ruff|git|python3?)\s+[a-z-]", re.IGNORECASE)


def _assert_no_cli_commands(payload: Any) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    match = _CLI_COMMAND_RE.search(text)
    assert match is None, f"Unexpected terminal command in UI payload: {match.group(0)!r}"


def _sample_coverage_items() -> list[CoverageItem]:
    return [
        CoverageItem(
            item_id="cov-01",
            objective_id="MSCE-C4-MATH-01",
            exam="msce",
            class_level="class-4",
            subject="mathematics",
            topic="अपूर्णांक (Fractions)",
            status="READY",
            source_mode="textbook",
            textbook_required=True,
            series_id="msce-c4-math",
            lesson_id="ep01-fractions",
        ),
        CoverageItem(
            item_id="cov-02",
            objective_id="MSCE-C4-IQ-01",
            exam="msce",
            class_level="class-4",
            subject="iq",
            topic="Mirror and Water Images",
            status="READY",
            source_mode="textbookless_iq",
            textbook_required=False,
            reason="Verified IQ syllabus and approved concept bank.",
            series_id="msce-c4-iq",
            lesson_id="ep01-mirror",
        ),
        CoverageItem(
            item_id="cov-03",
            objective_id="MSCE-C4-MAR-02",
            exam="msce",
            class_level="class-4",
            subject="marathi",
            topic="व्याकरण - नाम व सर्वनाम",
            status="BLOCKED",
            source_mode="blocked",
            textbook_required=True,
            reason="Required Balbharati textbook edition missing.",
        ),
        CoverageItem(
            item_id="cov-04",
            objective_id="JNVST-C5-MATH-03",
            exam="jnvst",
            class_level="class-5",
            subject="mathematics",
            topic="Decimals and Place Value",
            status="BLOCKED",
            source_mode="syllabus",
            textbook_required=False,
            reason="Concept bank awaiting review.",
        ),
        CoverageItem(
            item_id="cov-05",
            objective_id="MSCE-C4-SCI-NA",
            exam="msce",
            class_level="class-4",
            subject="science",
            topic="Paper 3 Not Offered",
            status="NOT_APPLICABLE",
            source_mode="not_applicable",
            textbook_required=False,
            reason="Not part of Class 4 MSCE syllabus.",
        ),
        CoverageItem(
            item_id="cov-06",
            objective_id="JNVST-C5-HIS-NA",
            exam="jnvst",
            class_level="class-5",
            subject="history",
            topic="History Not Tested",
            status="NOT_APPLICABLE",
            source_mode="not_applicable",
            textbook_required=False,
        ),
        CoverageItem(
            item_id="cov-07",
            objective_id="AISSEE-C6-ENG-NA",
            exam="aissee",
            class_level="class-6",
            subject="english",
            topic="Optional Module Not Applicable",
            status="NOT_APPLICABLE",
            source_mode="not_applicable",
            textbook_required=False,
        ),
    ]


# ---------------------------------------------------------------------------
# Slide kind registry & read-only unsupported handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kind",
    ["title", "concept", "worked_example", "mcq", "practice", "diagram", "recap", "summary"],
)
def test_all_eight_supported_slide_kinds_registered(kind: str) -> None:
    assert kind in SUPPORTED_SLIDE_KINDS
    assert is_supported_slide_kind(kind)
    assert is_supported_slide_kind(kind.upper())
    spec = get_slide_kind_spec(kind)
    assert spec.editable is True
    assert spec.default_layout_family in APPROVED_LAYOUT_FAMILIES
    assert spec.surface_role in {"dark", "warm_light"}
    descriptors = list_quick_actions_for_slide({"kind": kind})
    assert len(descriptors) >= 4
    for desc in descriptors:
        assert desc.theme == "chai_hybrid"
        _assert_no_cli_commands(desc.to_dict())


def test_registry_has_exact_eight_kinds_and_uses_sprint15_layouts() -> None:
    assert len(SLIDE_KIND_REGISTRY) == 8
    assert APPROVED_LAYOUT_FAMILIES == LAYOUT_FAMILIES
    assert DEFAULT_DASHBOARD_THEME == "chai_hybrid"
    assert COVERAGE_THEME == "chai_hybrid"


@pytest.mark.parametrize("unsupported_kind", ["legacy_animation", "custom_widget", "", None])
def test_unsupported_slide_kinds_are_strictly_read_only(unsupported_kind: Any) -> None:
    assert not is_supported_slide_kind(unsupported_kind)
    spec = get_slide_kind_spec(unsupported_kind)
    assert spec.editable is False
    assert spec.supported_actions == ()
    slide = {"kind": unsupported_kind, "title": "Legacy Slide", "bullets": ["A very long bullet"]}
    assert list_quick_actions_for_slide(slide) == []
    result = apply_quick_action(slide, "shorten_on_screen_text")
    assert result.applied is False
    assert result.no_op is True
    assert result.patch == {}
    assert result.warnings
    _assert_no_cli_commands(result.to_dict())


# ---------------------------------------------------------------------------
# Quick actions (positive, no-op, invalid, Devanagari, S10-02 safety)
# ---------------------------------------------------------------------------


def test_shorten_on_screen_text_english_and_devanagari_safe() -> None:
    long_marathi = (
        "अपूर्णांकांची बेरीज आणि वजाबाकी करताना समान छेद असणे अत्यंत आवश्यक असते "
        "आणि प्रत्येक पायरी काळजीपूर्वक तपासणे परीक्षेसाठी महत्त्वाचे ठरते"
    )
    slide = {
        "kind": "concept",
        "bullets": [long_marathi, "Short bullet"],
        "body": " ".join(["Important explanation word"] * 12),
    }
    snapshot = copy.deepcopy(slide)
    res = apply_quick_action(slide, "shorten_on_screen_text")
    assert slide == snapshot  # never mutates input
    assert res.applied is True
    assert res.no_op is False
    assert "bullets" in res.patch and "body" in res.patch
    shortened_mr = res.patch["bullets"][0]
    assert len(shortened_mr) <= 72
    assert shortened_mr.endswith("…")
    # Must not end on an orphaned combining mark right before ellipsis
    char_before_ellipsis = shortened_mr[-2]
    assert unicodedata.category(char_before_ellipsis) not in {"Me"}
    assert res.patch["bullets"][1] == "Short bullet"

    # Already concise -> no_op
    concise_slide = {"kind": "concept", "bullets": ["समान छेद घ्या"], "body": "लहान टिप"}
    noop = apply_quick_action(concise_slide, "shorten_on_screen_text")
    assert noop.applied is False
    assert noop.no_op is True
    assert noop.patch == {}

    # Invalid payload rejected cleanly
    bad = apply_quick_action(slide, "shorten_on_screen_text", {"max_bullet_chars": 4})
    assert bad.applied is False
    assert bad.no_op is False
    assert bad.patch == {}
    assert bad.warnings


def test_split_bullet_points_english_and_devanagari_danda() -> None:
    slide = {
        "kind": "concept",
        "bullets": ["अपूर्णांकाचे दोन भाग असतात। वरचा अंक अंश असतो। खालचा अंक छेद असतो."],
    }
    res = apply_quick_action(slide, "split_bullet_points")
    assert res.applied is True
    assert res.no_op is False
    assert len(res.patch["bullets"]) == 3
    assert res.patch["bullets"][0] == "अपूर्णांकाचे दोन भाग असतात"

    # Paragraph body promoted to bullets
    para_slide = {
        "kind": "worked_example",
        "body": "Read the question carefully. Identify the given values; compute the final answer.",
    }
    res2 = apply_quick_action(para_slide, "split_bullet_points")
    assert res2.applied is True
    assert res2.patch["bullets"] == [
        "Read the question carefully",
        "Identify the given values",
        "compute the final answer",
    ]
    assert res2.patch["body"] == ""

    # Already split -> no_op
    clean = {"kind": "concept", "bullets": ["Step one", "Step two"]}
    noop = apply_quick_action(clean, "split_bullet_points")
    assert noop.applied is False
    assert noop.no_op is True

    # Invalid max_bullets
    bad = apply_quick_action(slide, "split_bullet_points", {"max_bullets": 1})
    assert bad.applied is False
    assert bad.no_op is False


def test_tighten_narration_pace_positive_noop_and_invalid() -> None:
    slide = {
        "kind": "worked_example",
        "say": "Basically, [pause] let us solve this...   carefully.",
        "target_duration_sec": 30,
        "pace": "slow",
    }
    res = apply_quick_action(slide, "tighten_narration_pace")
    assert res.applied is True
    assert res.no_op is False
    assert "[pause]" not in res.patch["say"]
    assert "Basically" not in res.patch["say"]
    assert res.patch["target_duration_sec"] < 30
    assert res.patch["pace"] == "brisk"

    # Already tight -> no_op
    tight = {"kind": "concept", "say": "Find the common denominator.", "target_duration_sec": 15, "pace": "brisk"}
    noop = apply_quick_action(tight, "tighten_narration_pace")
    assert noop.applied is False
    assert noop.no_op is True

    # Invalid duration_ratio
    bad = apply_quick_action(slide, "tighten_narration_pace", {"duration_ratio": 1.5})
    assert bad.applied is False
    assert bad.no_op is False


def test_toggle_practice_pause_practice_mcq_and_rejected_on_non_practice() -> None:
    practice = {"kind": "practice", "pause_enabled": False, "pause_sec": 0}
    on_res = apply_quick_action(practice, "toggle_practice_pause")
    assert on_res.applied is True
    assert on_res.patch == {"pause_enabled": True, "pause_sec": 8}

    mcq = {"kind": "mcq", "pause_enabled": True, "pause_sec": 8}
    off_res = apply_quick_action(mcq, "toggle_practice_pause")
    assert off_res.applied is True
    assert off_res.patch == {"pause_enabled": False, "pause_sec": 0}

    # Explicit same state -> no_op
    noop = apply_quick_action(mcq, "toggle_practice_pause", {"enabled": True, "pause_sec": 8})
    assert noop.applied is False
    assert noop.no_op is True

    # Non-practice slide -> cleanly rejected as no_op with warning
    concept = {"kind": "concept"}
    non_prac = apply_quick_action(concept, "toggle_practice_pause")
    assert non_prac.applied is False
    assert non_prac.no_op is True
    assert non_prac.patch == {}
    assert non_prac.warnings

    # Invalid pause_sec
    bad = apply_quick_action(practice, "toggle_practice_pause", {"enabled": True, "pause_sec": 999})
    assert bad.applied is False
    assert bad.no_op is False


def test_switch_constrained_layout_strictly_enforces_sprint15_families() -> None:
    slide = {"kind": "concept", "layout_family": "concept_split"}
    for family in APPROVED_LAYOUT_FAMILIES:
        res = apply_quick_action(slide, "switch_constrained_layout", {"layout_family": family})
        if family == "concept_split":
            assert res.applied is False and res.no_op is True
        else:
            assert res.applied is True and res.no_op is False
            assert res.patch == {"layout_family": family}

    # Unapproved layout rejected cleanly
    bad = apply_quick_action(slide, "switch_constrained_layout", {"layout_family": "unapproved_freeform"})
    assert bad.applied is False
    assert bad.no_op is False
    assert bad.patch == {}
    assert bad.warnings
    _assert_no_cli_commands(bad.to_dict())

    # Missing layout rejected cleanly
    missing = apply_quick_action(slide, "switch_constrained_layout", {})
    assert missing.applied is False
    assert missing.patch == {}


def test_request_original_diagram_for_blocked_crop_never_auto_approves() -> None:
    blocked_slide = {
        "kind": "diagram",
        "mapped_crop": "crop-p42-fig1",
        "visual_slot_state": "blocked_unverified_crop",
        "crop": {"id": "crop-p42-fig1", "verified": False, "review_status": "blocked"},
    }
    snapshot = copy.deepcopy(blocked_slide)
    res = apply_quick_action(
        blocked_slide,
        "request_original_diagram_for_blocked_crop",
        {"diagram_kind": "fraction_bar"},
    )
    assert blocked_slide == snapshot  # input untouched
    assert res.applied is True
    assert res.no_op is False
    assert res.patch["visual_mode"] == "original_diagram_requested"
    assert res.patch["diagram_request"]["status"] == "requested"
    assert res.patch["diagram_request"]["diagram_kind"] == "fraction_bar"
    assert res.patch["diagram_request"]["replaces_crop_id"] == "crop-p42-fig1"
    assert res.patch["diagram_request"]["human_review_required"] is True
    # Strictly verify NO crop approval field is ever emitted
    forbidden_keys = {"verified", "s10_02_approved", "s10_02_verified", "approved", "signoff"}
    assert forbidden_keys.isdisjoint(res.patch.keys())
    assert res.warnings
    assert "not approved" in res.warnings[0].lower()

    # Slide without blocked crop -> no_op
    clean_slide = {"kind": "diagram", "visual_slot_state": "original_diagram"}
    noop = apply_quick_action(clean_slide, "request_original_diagram_for_blocked_crop")
    assert noop.applied is False
    assert noop.no_op is True


def test_unknown_quick_action_is_rejected_cleanly() -> None:
    assert len(QUICK_ACTION_IDS) == 6
    res = apply_quick_action({"kind": "concept"}, "auto_approve_everything")
    assert res.applied is False
    assert res.no_op is False
    assert res.patch == {}
    assert res.warnings


# ---------------------------------------------------------------------------
# Read-only evidence view & Storyboard / Planner Concept B context
# ---------------------------------------------------------------------------


def test_build_slide_evidence_view_read_only_and_s10_02_safe() -> None:
    trace = VisualIntentTrace(
        beat_id="beat-2",
        stage="concept",
        requested_visual_intent="textbook_figure",
        selected_layout_family="crop_callout",
        visual_slot_state="blocked_unverified_crop",
        decision_reason="Crop has not passed human S10-02 verification.",
        provenance_digest="abc123",
    )
    visual_frame = {
        "visual_slot_state": "blocked_unverified_crop",
        "visual_intent_trace": trace.to_dict(),
    }
    slide = {
        "content_id": "s-02",
        "kind": "concept",
        "source_mode": "textbook",
        "textbook_source": "Balbharati Class 4 Mathematics",
        "page_ref": "42",
        "mapped_crop": "crop-p42-fig1",
        "crop_bounds": {"x": 100, "y": 120, "width": 400, "height": 260},
        "crop": {"id": "crop-p42-fig1", "verified": False, "review_status": "blocked"},
    }
    slide_before = copy.deepcopy(slide)
    frame_before = copy.deepcopy(visual_frame)

    view = build_slide_evidence_view(slide, visual_frame=visual_frame)
    assert slide == slide_before
    assert visual_frame == frame_before
    assert view.read_only is True
    assert view.approval_actions_enabled is False
    assert view.source_mode == "textbook_backed"
    assert view.textbook_source == "Balbharati Class 4 Mathematics"
    assert view.page_ref == "42"
    assert view.crop_id == "crop-p42-fig1"
    assert view.crop_bounds == {"x": 100, "y": 120, "width": 400, "height": 260}
    assert view.s10_02_review_status == "blocked"
    assert view.s10_02_verified is False
    assert view.visual_slot_state == "blocked_unverified_crop"
    assert view.visual_intent_trace == trace.to_dict()
    assert view.theme == "chai_hybrid"
    assert len(view.provenance_digest) == 64
    _assert_no_cli_commands(view.to_dict())

    # Verify syllabus_only and mixed normalization
    iq_view = build_slide_evidence_view({"content_id": "s-iq", "kind": "practice", "source_mode": "textbookless_iq"})
    assert iq_view.source_mode == "syllabus_only"
    mixed_view = build_slide_evidence_view({"content_id": "s-mix", "kind": "concept", "source_mode": "combined"})
    assert mixed_view.source_mode == "mixed"


def test_storyboard_context_and_preview_preserve_planner_return_state() -> None:
    ctx_in = StoryboardContext(
        exam="msce",
        class_level="class-4",
        subject="mathematics",
        series_id="msce-c4-math",
        lesson_id="ep01-fractions",
        status_filter="READY",
        source_mode_filter="textbook",
        search_query="अपूर्णांक",
        page=2,
        page_size=10,
        return_view="planner",
    )
    roundtrip = StoryboardContext.from_dict(ctx_in.to_dict())
    assert roundtrip == ctx_in
    assert roundtrip.theme == "chai_hybrid"

    lesson = {
        "lesson_id": "ep01-fractions",
        "title": "अपूर्णांक ओळख",
        "theme": "chai_hybrid",
        "slides": [
            {"content_id": "s1", "kind": "title", "title": "अपूर्णांक", "subtitle": "इयत्ता चौथी"},
            {"content_id": "s2", "kind": "concept", "title": "अंश व छेद", "bullets": ["वरचा अंक अंश असतो"]},
            {"content_id": "s3", "kind": "practice", "title": "सराव प्रश्न", "question": "१/२ म्हणजे किती?"},
            {"content_id": "s4", "kind": "legacy_custom", "title": "जुनी स्लाईड"},
        ],
    }
    preview = build_storyboard_preview(lesson, planner_context=ctx_in)
    assert preview.slide_count == 4
    assert preview.supported_slide_count == 3
    assert preview.read_only_slide_count == 1
    assert preview.theme == "chai_hybrid"
    assert preview.approve_enabled is False
    assert preview.signoff_enabled is False
    assert preview.upload_enabled is False
    assert preview.planner_context == ctx_in
    assert preview.cards[3].supported is False
    assert preview.cards[3].read_only is True
    assert preview.cards[3].quick_action_count == 0
    _assert_no_cli_commands(preview.to_dict())


# ---------------------------------------------------------------------------
# Coverage workspace (R-11.6 honest denominators, search/filter/pagination, bulk)
# ---------------------------------------------------------------------------


def test_coverage_honest_denominators_and_textbookless_iq() -> None:
    items = _sample_coverage_items()
    summary = summarize_coverage(items)
    # 2 READY (including 1 textbookless_iq), 2 BLOCKED, 3 NOT_APPLICABLE
    assert summary.total_items == 7
    assert summary.ready_count == 2
    assert summary.blocked_count == 2
    assert summary.not_applicable_count == 3
    assert summary.applicable_total == 4  # excludes NOT_APPLICABLE
    assert summary.readiness_percent == 50.0  # 2 / 4, NOT 2 / 7 or 5 / 7
    assert summary.textbookless_iq_count == 1
    assert summary.theme == "chai_hybrid"
    _assert_no_cli_commands(summary.to_dict())

    # Zero applicable items edge case (only NOT_APPLICABLE)
    na_only = [i for i in items if i.status == "NOT_APPLICABLE"]
    na_summary = summarize_coverage(na_only)
    assert na_summary.total_items == 3
    assert na_summary.applicable_total == 0
    assert na_summary.readiness_percent == 0.0


def test_coverage_item_validation_and_roundtrip() -> None:
    item = _sample_coverage_items()[0]
    assert CoverageItem.from_dict(item.to_dict()) == item
    assert COVERAGE_STATUSES == ("READY", "BLOCKED", "NOT_APPLICABLE")
    with pytest.raises(ValueError):
        CoverageItem(
            item_id="",
            objective_id="o",
            exam="msce",
            class_level="4",
            subject="math",
            topic="t",
            status="READY",
            source_mode="textbook",
        )
    with pytest.raises(ValueError):
        CoverageItem(
            item_id="c1",
            objective_id="o",
            exam="msce",
            class_level="4",
            subject="math",
            topic="t",
            status="APPROVED",
            source_mode="textbook",
        )


def test_coverage_workspace_search_filter_and_deterministic_pagination() -> None:
    items = _sample_coverage_items()

    # Devanagari search
    mr_ws = build_coverage_workspace(items, search="व्याकरण")
    assert mr_ws.pagination.total_items == 1
    assert mr_ws.items[0].item_id == "cov-03"
    assert mr_ws.overall_summary.total_items == 7

    # Multi-filter: exam=msce, status=READY, source_mode=textbookless_iq
    iq_ws = build_coverage_workspace(items, exam="MSCE", status="ready", source_mode="textbookless_iq")
    assert iq_ws.pagination.total_items == 1
    assert iq_ws.items[0].item_id == "cov-02"
    assert iq_ws.summary.readiness_percent == 100.0

    # Deterministic pagination across pages
    p1 = build_coverage_workspace(items, page=1, page_size=3, sort_by="item_id")
    p2 = build_coverage_workspace(items, page=2, page_size=3, sort_by="item_id")
    p3 = build_coverage_workspace(items, page=3, page_size=3, sort_by="item_id")
    assert p1.pagination.total_items == 7
    assert p1.pagination.total_pages == 3
    assert p1.pagination.has_previous is False and p1.pagination.has_next is True
    assert p2.pagination.has_previous is True and p2.pagination.has_next is True
    assert p3.pagination.has_previous is True and p3.pagination.has_next is False
    assert [i.item_id for i in p1.items] == ["cov-01", "cov-02", "cov-03"]
    assert [i.item_id for i in p2.items] == ["cov-04", "cov-05", "cov-06"]
    assert [i.item_id for i in p3.items] == ["cov-07"]

    # Out-of-range page clamps cleanly to last page
    clamped = build_coverage_workspace(items, page=99, page_size=3)
    assert clamped.pagination.page == 3
    assert [i.item_id for i in clamped.items] == ["cov-07"]

    # Human gates disabled on workspace
    assert p1.approve_enabled is False
    assert p1.signoff_enabled is False
    assert p1.upload_enabled is False
    _assert_no_cli_commands(p1.to_dict())

    # Invalid pagination / sort / status arguments raise ValueError
    with pytest.raises(ValueError):
        build_coverage_workspace(items, page=0)
    with pytest.raises(ValueError):
        build_coverage_workspace(items, page_size=0)
    with pytest.raises(ValueError):
        build_coverage_workspace(items, sort_by="invalid_field")
    with pytest.raises(ValueError):
        build_coverage_workspace(items, status="INVALID")


def test_summarize_bulk_selection_never_enables_approve_signoff_or_upload() -> None:
    items = _sample_coverage_items()
    bulk = summarize_bulk_selection(items, ["cov-01", "cov-03", "cov-05", "cov-01", "missing-99"])
    assert bulk.requested_count == 4
    assert bulk.selected_count == 3
    assert bulk.selected_ids == ("cov-01", "cov-03", "cov-05")
    assert bulk.missing_ids == ("missing-99",)
    assert bulk.ready_count == 1
    assert bulk.blocked_count == 1
    assert bulk.not_applicable_count == 1
    assert bulk.approve_allowed is False
    assert bulk.signoff_allowed is False
    assert bulk.upload_allowed is False
    assert bulk.theme == "chai_hybrid"
    action_ids = {a['action_id'] for a in bulk.allowed_actions}
    assert "approve" not in action_ids
    assert "signoff" not in action_ids
    assert "upload" not in action_ids
    _assert_no_cli_commands(bulk.to_dict())
