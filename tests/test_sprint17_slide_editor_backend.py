"""Sprint 17 Branch A: guarded slide editor backend (E1) and manual-edit persistence (E3)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from vlp.dashboard import edit_persistence as ep
from vlp.dashboard import slide_editor as se
from vlp.lessons.lesson import Lesson

EXAMPLE = Path(__file__).resolve().parents[1] / "content" / "lessons" / "example" / "ex01.json"


def legacy() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["slides"].insert(3, {"kind": "text", "heading": "टीप", "body": ["पहिली ओळ", "दुसरी ओळ"], "say": ["टीप वाचा."]})
    data["slides"].append({"kind": "video", "title": "custom", "say": ["x"]})
    for s in data["slides"]:
        if s["kind"] == "mcq":
            s["id"] = "mcq-q1"  # explicit stable id so removal is detectable
    return data


def beats() -> dict[str, Any]:
    return {
        "lesson_id": "L-S17",
        "subject": "mathematics",
        "medium": "marathi",
        "beats": [
            {"beat_id": "b1", "stage": "concept", "title": "स्थानिक किंमत", "teaching_text": "३४५ म्हणजे तीनशे."},
            {"beat_id": "b2", "stage": "guided_application", "title": "उदाहरण", "teaching_text": "पायऱ्या.",
             "steps": ["एक", "दोन"]},
            {"beat_id": "b3", "stage": "practice", "title": "सराव", "question": "२ + २ = ?",
             "options": ["३", "४", "५"], "answer": 2, "rationale": "दोन आणि दोन चार."},
            {"beat_id": "b4", "stage": "recap", "title": "उजळणी", "teaching_text": "आज शिकलो."},
            {"beat_id": "b5", "stage": "mystery", "title": "?", "teaching_text": "?"},
        ],
    }


def views(lesson: Any) -> dict[str, se.EditableSlideView]:
    return {v.kind + ":" + str(v.index): v for v in se.inspect_lesson_slides(lesson)}


def by_kind(lesson: Any, kind: str) -> se.EditableSlideView:
    return next(v for v in se.inspect_lesson_slides(lesson) if v.kind == kind)


def rev(lesson: Any) -> str:
    return se.compute_lesson_revision(lesson)


# ---------------------------------------------------------------------------
# Inspection
# ---------------------------------------------------------------------------


def test_inspect_legacy_example_kinds_and_fields() -> None:
    d = legacy()
    vs = se.inspect_lesson_slides(d)
    assert [v.index for v in vs] == list(range(1, len(d["slides"]) + 1))
    kinds = [v.kind for v in vs]
    assert kinds[:3] == ["hook", "steps", "flow"]
    assert {"mcq", "practice", "recap", "text"} <= set(kinds)
    hook = vs[0]
    assert hook.editable and not hook.read_only
    assert hook.editable_fields == se.ALLOWED_FIELDS_BY_KIND["hook"]
    assert hook.fields["title"] == d["slides"][0]["title"]
    assert hook.lesson_revision == rev(d)
    assert len(hook.revision) == 64


def test_inspect_pair_rows_are_editable_slide_points() -> None:
    d = legacy()
    steps = by_kind(d, "steps")
    assert "bullets" in steps.editable_fields
    assert steps.fields["bullets"][0] == "सोमवार – {{Monday}}"
    assert steps.fields["bullets"][3] == "गुरुवार · शुक्रवार · शनिवार · रविवार"
    assert "structured rows" not in steps.reason


def _vocab_lesson() -> dict[str, Any]:
    return {"id": "lesson-0303", "slides": [{
        "id": "s07-vocab",
        "kind": "steps",
        "heading": "शब्द आणि अर्थ",
        "rows": [
            {"pair": ["आवळणी पडणे", "सवय होणे."], "color": "blue"},
            {"pair": ["चिवोळा", "लहान थेंब."], "color": "blue"},
        ],
        "say": ["@r1 ex:आवळणी पडणे म्हणजे सवय होणे.|0.45", "@r2 ex:चिवोळा म्हणजे लहान थेंब.|0.45"],
    }]}


def test_vocab_pair_rows_show_and_save_as_pairs() -> None:
    d = _vocab_lesson()
    v = se.inspect_lesson_slides(d)[0]
    assert "bullets" in v.editable_fields
    assert v.fields["bullets"] == ["आवळणी पडणे – सवय होणे.", "चिवोळा – लहान थेंब."]
    same = se.apply_slide_edit(d, v.slide_id, {"bullets": list(v.fields["bullets"])}, v.lesson_revision)
    assert same.no_op
    edited = se.apply_slide_edit(
        d, v.slide_id,
        {"bullets": ["आवळणी पडणे – सवय होणे.", "चिवोळा – लहान थेंब."]},
        v.lesson_revision,
    )
    assert edited.no_op
    changed = se.apply_slide_edit(
        d, v.slide_id,
        {"bullets": ["आवळणी पडणे – सवय लागणे.", "चिवोळा – लहान थेंब."]},
        v.lesson_revision,
    )
    rows = changed.lesson["slides"][0]["rows"]
    assert rows[0] == {"pair": ["आवळणी पडणे", "सवय लागणे."], "color": "blue"}
    assert rows[1] == {"pair": ["चिवोळा", "लहान थेंब."], "color": "blue"}
    assert "tip" not in changed.lesson["slides"][0]


def test_inspect_unsupported_kind_is_read_only() -> None:
    v = by_kind(legacy(), "video")
    assert v.editable is False and v.read_only is True
    assert "read-only" in v.reason
    assert v.editable_fields == ()


def test_inspect_beats_lesson() -> None:
    vs = se.inspect_lesson_slides(beats())
    assert [v.slide_id for v in vs] == ["b1", "b2", "b3", "b4", "b5"]
    assert [v.kind for v in vs] == ["concept", "guided_application", "practice", "recap", "mystery"]
    assert vs[0].fields["body"] == "३४५ म्हणजे तीनशे."
    assert vs[2].fields["question"] == "२ + २ = ?"
    assert vs[4].read_only and not vs[4].editable


def test_inspect_chunks_key_and_wrapped_chunks_and_lesson_object(tmp_path: Path) -> None:
    d = legacy()
    as_chunks = {k: v for k, v in d.items() if k != "slides"}
    as_chunks["chunks"] = [{"slide": s} for s in d["slides"]]
    assert len(se.inspect_lesson_slides(as_chunks)) == len(d["slides"])
    p = tmp_path / "l.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    assert se.compute_lesson_revision(Lesson.load(p)) == rev(d)
    assert se.compute_lesson_revision(str(p)) == rev(d)


def test_inspect_rejects_lesson_without_slides() -> None:
    with pytest.raises(se.SlideEditorError):
        se.inspect_lesson_slides({"id": "x"})
    with pytest.raises(se.SlideEditorError):
        se.inspect_lesson_slides({"slides": []})
    with pytest.raises(se.SlideEditorError):
        se.inspect_lesson_slides(42)


def test_revisions_are_deterministic_and_ignore_protected_metadata() -> None:
    d = legacy()
    assert rev(d) == rev(copy.deepcopy(d))
    changed = copy.deepcopy(d)
    changed["slides"][0]["approval_status"] = "approved"
    changed["slides"][0]["provenance_digest"] = "a" * 64
    assert rev(changed) == rev(d)
    edited = copy.deepcopy(d)
    edited["slides"][0]["title"] = "वेगळे"
    assert rev(edited) != rev(d)
    assert se.compute_slide_revision(edited, se.inspect_lesson_slides(d)[1].slide_id) == \
        se.inspect_lesson_slides(d)[1].revision


def test_view_to_dict_keys() -> None:
    d = se.inspect_lesson_slides(legacy())[0].to_dict()
    assert set(d) == {"slide_id", "chunk_id", "index", "kind", "revision", "lesson_revision", "editable", "read_only",
                      "reason", "editable_fields", "fields", "protected"}


# ---------------------------------------------------------------------------
# Successful edits per kind
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "patch", "stored_key"),
    [
        ("hook", {"title": "नवीन शीर्षक"}, "title"),
        ("hook", {"on_screen_text": "उपशीर्षक"}, "subtitle"),
        ("steps", {"heading": "नवीन"}, "heading"),
        ("steps", {"body": "नवीन टीप"}, "tip"),
        ("flow", {"bullets": ["अ", "ब", "क"]}, "steps"),
        ("text", {"bullets": ["एक", "दोन", "तीन"]}, "body"),
        ("text", {"body": ["फक्त एक"]}, "body"),
        ("mcq", {"question": "नवीन प्रश्न?"}, "q"),
        ("mcq", {"rationale": "कारण"}, "why"),
        ("mcq", {"correct_answer": 3}, "answer"),
        ("mcq", {"title": "नवीन टॅग"}, "tag"),
        ("practice", {"options": ["अ", "ब", "क", "ड"]}, "options"),
        ("recap", {"on_screen_text": "पुढे"}, "next"),
        ("recap", {"bullets": ["अ", "ब"]}, "points"),
    ],
)
def test_legacy_edit_each_kind(kind: str, patch: dict[str, Any], stored_key: str) -> None:
    d = legacy()
    before = copy.deepcopy(d)
    v = by_kind(d, kind)
    r = se.apply_slide_edit(d, v.slide_id, patch, rev(d))
    assert d == before, "input lesson must not be mutated"
    assert not r.no_op
    assert r.changed_fields == tuple(patch)
    idx = v.index - 1
    stored = r.lesson["slides"][idx][stored_key]
    expected = next(iter(patch.values()))
    if kind in {"flow", "recap"} and "bullets" in patch:
        stored = [s["t"] if isinstance(s, dict) else s for s in stored]
    assert stored == expected
    assert r.after_revision == rev(r.lesson) != r.before_revision
    assert r.approval_invalidated and r.signoff_invalidated and r.requires_fresh_qa
    assert r.invalidation_reason
    assert r.dirty_chunk_ids == (v.chunk_id,)
    assert v.chunk_id not in r.unchanged_chunk_ids
    assert set(r.dirty_chunk_ids) | set(r.unchanged_chunk_ids) == {x.chunk_id for x in se.inspect_lesson_slides(d)}
    assert r.restitch_plan.restitch_required is True
    assert r.restitch_plan.artifacts_to_refresh == se.ARTIFACTS_TO_REFRESH


def test_narration_edit_legacy_and_string_form() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    r = se.apply_slide_edit(d, v.slide_id, {"narration": ["नवीन निवेदन."]}, rev(d))
    assert r.lesson["slides"][0]["say"] == ["नवीन निवेदन."]
    r2 = se.apply_slide_edit(d, v.slide_id, {"narration": "एकच वाक्य."}, rev(d))
    assert r2.lesson["slides"][0]["say"] == ["एकच वाक्य."]
    r3 = se.apply_slide_edit(d, v.slide_id, {"narration": [{"text": "ऑब्जेक्ट", "pause_after": 0.5}]}, rev(d))
    assert r3.lesson["slides"][0]["say"] == [{"text": "ऑब्जेक्ट", "pause_after": 0.5}]


def test_layout_family_and_practice_pause_edits() -> None:
    d = legacy()
    v = by_kind(d, "mcq")
    r = se.apply_slide_edit(d, v.slide_id, {"layout_family": "practice_mcq", "practice_pause_ms": 4000}, rev(d))
    s = r.lesson["slides"][v.index - 1]
    assert s["layout_family"] == "practice_mcq" and s["practice_pause_ms"] == 4000
    assert set(r.changed_fields) == {"layout_family", "practice_pause_ms"}


def test_practice_pause_boundaries_accepted() -> None:
    d = legacy()
    v = by_kind(d, "practice")
    for ms in (se.PRACTICE_PAUSE_MIN_MS, se.PRACTICE_PAUSE_MAX_MS):
        r = se.apply_slide_edit(d, v.slide_id, {"practice_pause_ms": ms}, rev(d))
        assert r.lesson["slides"][v.index - 1]["practice_pause_ms"] == ms


def test_flow_bullet_removal_drops_orphan_narration_cue() -> None:
    d = legacy()
    v = by_kind(d, "flow")
    r = se.apply_slide_edit(d, v.slide_id, {"bullets": ["अ", "ब"]}, rev(d))
    say = r.lesson["slides"][v.index - 1]["say"]
    assert not any("@r3" in s for s in say if isinstance(s, str))
    assert any("@r2" in s for s in say if isinstance(s, str))
    steps = r.lesson["slides"][v.index - 1]["steps"]
    assert [s["t"] for s in steps] == ["अ", "ब"]
    assert steps[0]["color"] == "blue"


def test_beats_edits() -> None:
    d = beats()
    r = se.apply_slide_edit(d, "b1", {"body": "नवीन मजकूर", "title": "नवीन"}, rev(d))
    assert r.lesson["beats"][0]["teaching_text"] == "नवीन मजकूर"
    assert r.dirty_chunk_ids == ("b1",)
    assert set(r.unchanged_chunk_ids) == {"b2", "b3", "b4", "b5"}
    r = se.apply_slide_edit(d, "b2", {"bullets": ["एक", "दोन", "तीन"]}, rev(d))
    assert r.lesson["beats"][1]["steps"] == ["एक", "दोन", "तीन"]
    r = se.apply_slide_edit(d, "b3", {"correct_answer": 3, "rationale": "नवीन कारण", "practice_pause_ms": 5000}, rev(d))
    assert r.lesson["beats"][2]["answer"] == 3
    assert r.lesson["beats"][2]["rationale"] == "नवीन कारण"
    assert r.dirty_chunk_ids == ("b3",)
    r = se.apply_slide_edit(d, "b4", {"narration": "निवेदन", "on_screen_text": "स्क्रीन"}, rev(d))
    assert r.lesson["beats"][3]["narration"] == "निवेदन"


def test_slide_can_be_addressed_by_chunk_id_and_slide_revision() -> None:
    d = legacy()
    v = by_kind(d, "mcq")
    r = se.apply_slide_edit(d, v.chunk_id, {"question": "दुसरा प्रश्न?"}, v.revision)
    assert r.slide_id == v.slide_id and not r.no_op


def test_wrapped_chunk_edit_keeps_wrapper() -> None:
    d = legacy()
    as_chunks = {k: v for k, v in d.items() if k != "slides"}
    as_chunks["chunks"] = [{"slide": s, "note": "keep"} for s in d["slides"]]
    v = by_kind(as_chunks, "hook")
    r = se.apply_slide_edit(as_chunks, v.slide_id, {"title": "बदल"}, rev(as_chunks))
    assert r.lesson["chunks"][0]["note"] == "keep"
    assert r.lesson["chunks"][0]["slide"]["title"] == "बदल"


# ---------------------------------------------------------------------------
# No-op
# ---------------------------------------------------------------------------


def test_noop_edit_changes_nothing() -> None:
    d = legacy()
    v = by_kind(d, "mcq")
    r = se.apply_slide_edit(d, v.slide_id, {"question": v.fields["question"], "correct_answer": 2}, rev(d))
    assert r.no_op is True
    assert r.dirty_chunk_ids == ()
    assert r.approval_invalidated is False and r.signoff_invalidated is False and r.requires_fresh_qa is False
    assert r.restitch_plan.restitch_required is False
    assert r.restitch_plan.artifacts_to_refresh == ()
    assert r.after_revision == r.before_revision
    assert r.lesson == d
    assert len(r.unchanged_chunk_ids) == len(d["slides"])


def test_noop_empty_patch_and_bullet_dict_equivalence() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    assert se.apply_slide_edit(d, v.slide_id, {}, rev(d)).no_op
    flow = by_kind(d, "flow")
    texts = [s["t"] for s in d["slides"][flow.index - 1]["steps"]]
    assert se.apply_slide_edit(d, flow.slide_id, {"bullets": texts}, rev(d)).no_op


def test_noop_still_checks_revision() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(d, v.slide_id, {"title": v.fields["title"]}, "0" * 64)


# ---------------------------------------------------------------------------
# Rejections
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["slides", "beats", "insert", "delete", "reorder", "move", "index", "order"])
def test_structural_changes_rejected(key: str) -> None:
    d = legacy()
    v = by_kind(d, "hook")
    with pytest.raises(se.SlideStructuralChangeError):
        se.apply_slide_edit(d, v.slide_id, {key: []}, rev(d))
    with pytest.raises(se.SlideStructuralChangeError):
        se.validate_slide_patch(d, v.slide_id, {key: []})


@pytest.mark.parametrize("field_name", sorted(se.PROTECTED_FIELDS))
def test_protected_fields_rejected(field_name: str) -> None:
    d = legacy()
    v = by_kind(d, "mcq")
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, v.slide_id, {field_name: "x"}, rev(d))


def test_protected_fields_cover_human_gates() -> None:
    assert {"slide_id", "chunk_id", "kind", "review_status", "rights_status", "approval_status", "signoff_status",
            "provenance_digest", "source_excerpt_raw"} <= se.PROTECTED_FIELDS


def test_edit_never_touches_gate_fields() -> None:
    d = legacy()
    d["slides"][0]["approval_status"] = "approved"
    d["slides"][0]["signoff_status"] = "signed"
    v = by_kind(d, "hook")
    r = se.apply_slide_edit(d, v.slide_id, {"title": "बदल"}, rev(d))
    assert r.lesson["slides"][0]["approval_status"] == "approved"
    assert r.lesson["slides"][0]["signoff_status"] == "signed"
    assert r.approval_invalidated is True  # caller must revoke; the editor never writes gate fields


def test_field_not_allowed_for_kind_rejected() -> None:
    d = legacy()
    hook = by_kind(d, "hook")
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, hook.slide_id, {"options": ["a", "b"]}, rev(d))
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, hook.slide_id, {"colour": "red"}, rev(d))
    steps = by_kind(d, "steps")
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, steps.slide_id, {"bullets": ["a"]}, rev(d))


def test_unsupported_kind_edit_rejected_read_only() -> None:
    d = legacy()
    v = by_kind(d, "video")
    with pytest.raises(se.SlideReadOnlyError):
        se.apply_slide_edit(d, v.slide_id, {"title": "x"}, rev(d))
    with pytest.raises(se.SlideReadOnlyError):
        se.apply_slide_edit(beats(), "b5", {"title": "x"}, rev(beats()))


def test_unknown_slide_rejected() -> None:
    d = legacy()
    with pytest.raises(se.SlideNotFoundError):
        se.apply_slide_edit(d, "no-such-slide", {"title": "x"}, rev(d))


@pytest.mark.parametrize(
    ("kind", "patch"),
    [
        ("hook", {"title": ""}),
        ("hook", {"title": "   "}),
        ("hook", {"title": 5}),
        ("hook", {"title": None}),
        ("hook", {"title": "x" * 2001}),
        ("hook", {"narration": []}),
        ("hook", {"narration": [1]}),
        ("hook", {"narration": 3}),
        ("hook", {"layout_family": "fancy_unapproved"}),
        ("hook", {"layout_family": 3}),
        ("flow", {"bullets": "not a list"}),
        ("flow", {"bullets": []}),
        ("flow", {"bullets": ["ok", ""]}),
        ("flow", {"bullets": [str(i) for i in range(13)]}),
        ("mcq", {"options": ["only one"]}),
        ("mcq", {"options": ["same", "same"]}),
        ("mcq", {"options": ["Same", "same "]}),
        ("mcq", {"correct_answer": 0}),
        ("mcq", {"correct_answer": 5}),
        ("mcq", {"correct_answer": True}),
        ("mcq", {"correct_answer": 2.0}),
        ("mcq", {"correct_answer": ""}),
        ("mcq", {"correct_answer": [1, 1]}),
        ("mcq", {"correct_answer": [9]}),
        ("mcq", {"practice_pause_ms": se.PRACTICE_PAUSE_MIN_MS - 1}),
        ("mcq", {"practice_pause_ms": se.PRACTICE_PAUSE_MAX_MS + 1}),
        ("mcq", {"practice_pause_ms": 0}),
        ("mcq", {"practice_pause_ms": -5}),
        ("mcq", {"practice_pause_ms": True}),
        ("mcq", {"practice_pause_ms": "3000"}),
        ("mcq", {"practice_pause_ms": 3000.5}),
    ],
)
def test_invalid_values_rejected(kind: str, patch: dict[str, Any]) -> None:
    d = legacy()
    v = by_kind(d, kind)
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, v.slide_id, patch, rev(d))


def test_options_shrink_below_existing_answer_rejected() -> None:
    d = legacy()
    v = by_kind(d, "mcq")  # answer 2
    se.apply_slide_edit(d, v.slide_id, {"options": ["अ", "ब"]}, rev(d))
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, v.slide_id, {"options": ["अ", "ब"], "correct_answer": 3}, rev(d))
    d["slides"][v.index - 1]["answer"] = 4
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, v.slide_id, {"options": ["अ", "ब"]}, rev(d))


def test_patch_must_be_mapping() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    with pytest.raises(se.SlideFieldValidationError):
        se.apply_slide_edit(d, v.slide_id, ["title"], rev(d))  # type: ignore[arg-type]


def test_error_hierarchy() -> None:
    for cls in (se.SlideEditConflictError, se.SlideReadOnlyError, se.SlideStructuralChangeError,
                se.SlideFieldValidationError, se.SlideNotFoundError):
        assert issubclass(cls, se.SlideEditorError)
    assert issubclass(se.SlideEditorError, ValueError)


def test_validate_slide_patch_returns_normalised() -> None:
    d = legacy()
    v = by_kind(d, "mcq")
    assert se.validate_slide_patch(d, v.slide_id, {"question": "प्रश्न?", "correct_answer": 1}) == {
        "question": "प्रश्न?", "correct_answer": 1}


# ---------------------------------------------------------------------------
# Optimistic locking and leases
# ---------------------------------------------------------------------------


def test_stale_revision_conflict() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    first = se.apply_slide_edit(d, v.slide_id, {"title": "पहिला बदल"}, rev(d))
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(first.lesson, v.slide_id, {"title": "दुसरा बदल"}, rev(d))


@pytest.mark.parametrize("bad", ["", None, 5])
def test_missing_revision_conflict(bad: Any) -> None:
    d = legacy()
    v = by_kind(d, "hook")
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(d, v.slide_id, {"title": "x"}, bad)


def test_lock_owner_checks() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    locked = copy.deepcopy(d)
    locked["edit_lock"] = {"owner": "teacher-a"}
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(locked, v.slide_id, {"title": "x"}, rev(locked), lock_owner="teacher-b")
    ok = se.apply_slide_edit(locked, v.slide_id, {"title": "x"}, rev(locked), lock_owner="teacher-a")
    assert not ok.no_op
    # no lock_owner supplied -> lease not checked
    assert not se.apply_slide_edit(locked, v.slide_id, {"title": "x"}, rev(locked)).no_op
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(d, v.slide_id, {"title": "x"}, rev(d), lock_owner="me", current_lock_owner="other")
    assert not se.apply_slide_edit(d, v.slide_id, {"title": "x"}, rev(d), lock_owner="me").no_op
    flat = copy.deepcopy(d)
    flat["lock_owner"] = "other"
    with pytest.raises(se.SlideEditConflictError):
        se.apply_slide_edit(flat, v.slide_id, {"title": "x"}, rev(flat), lock_owner="me")


def test_result_to_dict_contract() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    out = se.apply_slide_edit(d, v.slide_id, {"title": "x"}, rev(d)).to_dict()
    assert {"no_op", "dirty_chunk_ids", "unchanged_chunk_ids", "approval_invalidated", "requires_fresh_qa",
            "restitch_plan", "lesson", "before_revision", "after_revision"} <= set(out)
    assert set(out["restitch_plan"]) == {"dirty_chunk_ids", "unchanged_chunk_ids", "restitch_required",
                                         "artifacts_to_refresh"}
    json.dumps(out, ensure_ascii=False)


def test_exported_symbols_present() -> None:
    for name in ("SlideEditorError", "SlideEditConflictError", "SlideReadOnlyError", "SlideStructuralChangeError",
                 "SlideFieldValidationError", "EditableSlideView", "RestitchPlan", "SlideEditResult",
                 "SUPPORTED_SLIDE_KINDS", "ALLOWED_FIELDS_BY_KIND", "PROTECTED_FIELDS", "compute_lesson_revision",
                 "inspect_lesson_slides", "apply_slide_edit", "validate_slide_patch"):
        assert hasattr(se, name), name
    for name in ("EditProvenance", "ManualEditRecord", "EditLedger", "record_manual_edit", "reapply_manual_edits",
                 "verify_cache_dependencies", "recover_from_cache_mismatch", "mark_fresh_qa_completed"):
        assert hasattr(ep, name), name


# ---------------------------------------------------------------------------
# E3 persistence
# ---------------------------------------------------------------------------


def edited_ledger(lesson: dict[str, Any] | None = None) -> tuple[dict[str, Any], ep.EditLedger, se.SlideEditResult]:
    d = lesson if lesson is not None else legacy()
    v = by_kind(d, "mcq")
    r = se.apply_slide_edit(d, v.slide_id, {"question": "हाताने बदललेला प्रश्न?"}, rev(d))
    ledger = ep.record_manual_edit(ep.EditLedger(), r, renderer_id="pillow_ffmpeg", voice_id="mr-voice",
                                   theme_id="chai_hybrid", edited_at_utc="2026-12-23T06:00:00Z")
    return r.lesson, ledger, r


def test_record_manual_edit_provenance() -> None:
    _, ledger, r = edited_ledger()
    rec = ledger.edits[r.slide_id]
    p = rec.provenance
    assert p.renderer_id == "pillow_ffmpeg" and p.voice_id == "mr-voice" and p.theme_id == "chai_hybrid"
    assert p.before_revision == r.before_revision and p.after_revision == r.after_revision
    assert p.before_fingerprint == r.before_fingerprint != p.after_fingerprint
    assert p.changed_fields == ("question",)
    assert p.editor_actor == "owner"
    assert p.edited_at_utc == "2026-12-23T06:00:00Z"
    assert rec.requires_fresh_qa is True and rec.qa_verified_at_utc is None
    assert ledger.requires_fresh_qa and ledger.current_revision == r.after_revision
    assert len(ledger.provenance_log) == 1


def test_record_noop_leaves_ledger_unchanged() -> None:
    d = legacy()
    v = by_kind(d, "hook")
    noop = se.apply_slide_edit(d, v.slide_id, {}, rev(d))
    base = ep.EditLedger()
    out = ep.record_manual_edit(base, noop, renderer_id="r", voice_id="v", theme_id="t")
    assert out.edits == {} and out.provenance_log == []


def test_record_merges_repeated_edits_and_rejects_other_lesson() -> None:
    d, ledger, r = edited_ledger()
    r2 = se.apply_slide_edit(d, r.slide_id, {"rationale": "नवीन कारण"}, rev(d))
    ledger2 = ep.record_manual_edit(ledger, r2, renderer_id="pillow_ffmpeg", voice_id="mr-voice",
                                    theme_id="chai_hybrid", editor_actor="reviewer")
    assert ledger2.edits[r.slide_id].patch == {"question": "हाताने बदललेला प्रश्न?", "rationale": "नवीन कारण"}
    assert len(ledger2.provenance_log) == 2
    assert len(ledger.provenance_log) == 1, "original ledger not mutated"
    other = se.apply_slide_edit(beats(), "b1", {"title": "x"}, rev(beats()))
    with pytest.raises(ep.EditPersistenceError):
        ep.record_manual_edit(ledger2, other, renderer_id="r", voice_id="v", theme_id="t")


def test_ledger_roundtrip_and_atomic_save(tmp_path: Path) -> None:
    _, ledger, _ = edited_ledger()
    path = tmp_path / "sub" / "edits.json"
    assert ledger.save_json(path) == path
    loaded = ep.EditLedger.load_json(path)
    assert loaded.to_dict() == ledger.to_dict()
    assert [p.name for p in path.parent.iterdir()] == ["edits.json"], "no temp files left"
    ledger.save_json(path)  # overwrite works
    rec = ledger.edits[next(iter(ledger.edits))]
    assert ep.ManualEditRecord.from_dict(rec.to_dict()).to_dict() == rec.to_dict()
    assert ep.EditProvenance.from_dict(rec.provenance.to_dict()) == rec.provenance


def test_ledger_load_errors(tmp_path: Path) -> None:
    with pytest.raises(ep.EditPersistenceError):
        ep.EditLedger.load_json(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ep.EditPersistenceError):
        ep.EditLedger.load_json(bad)
    with pytest.raises(ep.EditPersistenceError):
        ep.EditLedger.from_dict({"schema_version": 99})
    with pytest.raises(ep.EditPersistenceError):
        ep.EditLedger.from_dict({"edits": []})


def test_reapply_preserves_manual_edit_after_regeneration() -> None:
    _, ledger, _r = edited_ledger()
    regenerated = legacy()  # upstream regeneration restored original text
    out, conflicts = ep.reapply_manual_edits(regenerated, ledger)
    assert conflicts == []
    idx = by_kind(regenerated, "mcq").index - 1
    assert out["slides"][idx]["q"] == "हाताने बदललेला प्रश्न?"
    assert regenerated["slides"][idx]["q"] != "हाताने बदललेला प्रश्न?"
    # idempotent on retry
    again, conflicts2 = ep.reapply_manual_edits(out, ledger)
    assert conflicts2 == [] and again == out


def test_reapply_reports_missing_slide_and_kind_change() -> None:
    _, ledger, r = edited_ledger()
    regenerated = legacy()
    idx = by_kind(regenerated, "mcq").index - 1
    removed = copy.deepcopy(regenerated)
    gone = removed["slides"].pop(idx)
    gone["id"] = r.slide_id
    _, conflicts = ep.reapply_manual_edits(removed, ledger)
    assert [c["code"] for c in conflicts] == ["slide_missing"]
    assert conflicts[0]["patch"] == {"question": "हाताने बदललेला प्रश्न?"}

    changed = copy.deepcopy(regenerated)
    changed["slides"][idx] = {"kind": "text", "id": r.slide_id, "heading": "h", "body": ["b"], "say": ["s"]}
    out, conflicts = ep.reapply_manual_edits(changed, ledger)
    assert [c["code"] for c in conflicts] == ["kind_changed"]
    assert out["slides"][idx]["kind"] == "text"


def test_reapply_beats() -> None:
    b = beats()
    r = se.apply_slide_edit(b, "b1", {"body": "हाताने"}, rev(b))
    ledger = ep.record_manual_edit(ep.EditLedger(), r, renderer_id="r", voice_id="v", theme_id="t")
    out, conflicts = ep.reapply_manual_edits(beats(), ledger)
    assert conflicts == [] and out["beats"][0]["teaching_text"] == "हाताने"


def test_reapply_patch_rejected_conflict() -> None:
    _, ledger, r = edited_ledger()
    ledger.edits[r.slide_id] = ep.ManualEditRecord(
        slide_id=r.slide_id, kind="mcq", patch={"approval_status": "approved"},
        provenance=ledger.edits[r.slide_id].provenance)
    _, conflicts = ep.reapply_manual_edits(legacy(), ledger)
    assert [c["code"] for c in conflicts] == ["patch_rejected"]


def test_verify_cache_dependencies() -> None:
    d, ledger, r = edited_ledger()
    before = se.compute_lesson_fingerprints(legacy())
    after = se.compute_lesson_fingerprints(d)
    rep = ep.verify_cache_dependencies(before, after, ledger=ledger)
    assert rep.stale_chunk_ids == r.dirty_chunk_ids
    assert set(rep.fresh_chunk_ids) == set(r.unchanged_chunk_ids)
    assert "slide content changed" in rep.mismatch_reasons[r.chunk_id]
    assert rep.requires_fresh_qa is True and rep.ok is False
    same = ep.verify_cache_dependencies(after, after)
    assert same.ok and same.stale_chunk_ids == () and same.requires_fresh_qa is False
    pending = ep.verify_cache_dependencies(after, after, ledger=ledger)
    assert pending.requires_fresh_qa is True  # manual edit still awaits fresh QA
    assert rep.to_dict()["stale_chunk_ids"] == list(r.dirty_chunk_ids)


def test_verify_cache_config_change_and_missing_removed() -> None:
    d = legacy()
    a = se.compute_lesson_fingerprints(d, voice_id="voice-a")
    b = se.compute_lesson_fingerprints(d, voice_id="voice-b")
    rep = ep.verify_cache_dependencies(a, b)
    assert len(rep.stale_chunk_ids) == len(d["slides"])
    assert all("configuration changed" in " ".join(v) or "renderer changed" in " ".join(v)
               for v in rep.mismatch_reasons.values())
    fewer = dict(list(a.items())[1:])
    rep2 = ep.verify_cache_dependencies(fewer, a)
    assert len(rep2.missing_chunk_ids) == 1
    rep3 = ep.verify_cache_dependencies(a, fewer)
    assert len(rep3.removed_chunk_ids) == 1 and rep3.requires_fresh_qa
    digest_only = {k: v.combined_digest for k, v in a.items()}
    assert ep.verify_cache_dependencies(digest_only, a).ok
    assert ep.verify_cache_dependencies({"fingerprints": a}, [v.to_dict() for v in a.values()]).ok


def test_recovery_preserves_edits_and_only_dirties_stale() -> None:
    _d, ledger, r = edited_ledger()
    cached = se.compute_lesson_fingerprints(legacy())
    plan = ep.recover_from_cache_mismatch({"fingerprints": cached}, legacy(), ledger)
    idx = by_kind(legacy(), "mcq").index - 1
    assert plan.lesson["slides"][idx]["q"] == "हाताने बदललेला प्रश्न?"
    assert plan.preserved_manual_slide_ids == (r.slide_id,)
    assert plan.dirty_chunk_ids == (r.chunk_id,)
    assert r.chunk_id not in plan.reused_chunk_ids
    assert len(plan.reused_chunk_ids) == len(legacy()["slides"]) - 1
    assert plan.requires_fresh_qa and plan.approval_invalidated and plan.signoff_invalidated
    assert plan.restitch_required and plan.artifacts_to_refresh
    assert plan.conflicts == ()
    json.dumps(plan.to_dict(), ensure_ascii=False)
    # deterministic
    again = ep.recover_from_cache_mismatch({"fingerprints": cached}, legacy(), ledger)
    assert again.to_dict() == plan.to_dict()


def test_recovery_when_cache_already_current_still_requires_pending_qa() -> None:
    d, ledger, _ = edited_ledger()
    cached = se.compute_lesson_fingerprints(d)
    plan = ep.recover_from_cache_mismatch(cached, d, ledger)
    assert plan.dirty_chunk_ids == ()
    assert plan.restitch_required is False
    assert plan.requires_fresh_qa is True


def test_recovery_reports_conflicts() -> None:
    _, ledger, r = edited_ledger()
    regenerated = legacy()
    idx = by_kind(regenerated, "mcq").index - 1
    regenerated["slides"][idx]["id"] = r.slide_id
    regenerated["slides"].pop(idx)
    plan = ep.recover_from_cache_mismatch(se.compute_lesson_fingerprints(legacy()), regenerated, ledger)
    assert [c["code"] for c in plan.conflicts] == ["slide_missing"]
    assert plan.preserved_manual_slide_ids == ()
    assert plan.requires_fresh_qa


def test_mark_fresh_qa_completed() -> None:
    _, ledger, r = edited_ledger()
    with pytest.raises(ep.EditPersistenceError):
        ep.mark_fresh_qa_completed(ledger, qa_digest=r.before_revision, verified_at_utc="2026-12-23T07:00:00Z")
    with pytest.raises(ep.EditPersistenceError):
        ep.mark_fresh_qa_completed(ledger, qa_digest="", verified_at_utc="2026-12-23T07:00:00Z")
    assert ledger.requires_fresh_qa
    done = ep.mark_fresh_qa_completed(ledger, qa_digest=r.after_revision, verified_at_utc="2026-12-23T07:00:00Z")
    assert done.requires_fresh_qa is False
    assert done.qa_digest == r.after_revision
    assert all(x.qa_verified_at_utc == "2026-12-23T07:00:00Z" for x in done.edits.values())
    assert ledger.requires_fresh_qa, "input ledger not mutated"
    # a later edit requires fresh QA again
    d2 = se.apply_slide_edit(legacy(), by_kind(legacy(), "hook").slide_id, {"title": "नवीन"}, rev(legacy()))
    later = ep.record_manual_edit(done, d2, renderer_id="r", voice_id="v", theme_id="t")
    assert later.requires_fresh_qa and later.qa_digest is None
    with pytest.raises(ep.EditPersistenceError):
        ep.mark_fresh_qa_completed(later, qa_digest=r.after_revision, verified_at_utc="x")


def test_beats_fingerprints_change_only_edited_chunk() -> None:
    b = beats()
    r = se.apply_slide_edit(b, "b3", {"practice_pause_ms": 6000}, rev(b))
    assert r.dirty_chunk_ids == ("b3",)
    assert r.before_fingerprint != r.after_fingerprint
