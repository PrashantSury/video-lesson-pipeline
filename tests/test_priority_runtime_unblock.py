from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from vlp.dashboard.planner import Plan
from vlp.dashboard.prep_workspace import _enrich_objective_payload, _recover_source_passage_from_lesson


def _fake_plan(
    *,
    ep_state: str | None,
    workflow_run: str | None = "run-123",
    workflow_status: str | None = "paused",
    parked: bool = True,
    reason: str | None = "Some text in st-1-1 is too long to fit on its slide.",
    preview_only: bool = True,
    provenance: bool = False,
    lesson_exists: bool = True,
    generation_active: bool = False,
    imported: bool = False,
    upload: dict[str, Any] | None = None,
) -> Plan:
    plan = Plan.__new__(Plan)
    ep = None
    if ep_state is not None:
        order = {"draft": 0, "scripted": 1, "rendered": 2, "qa_passed": 3, "approved": 4, "uploaded": 5}
        ep = SimpleNamespace(
            state=ep_state,
            imported=imported,
            data={"upload": upload or {}, "hashes": {}},
            at_least=lambda target, _s=ep_state: order.get(_s, -1) >= order.get(target, 99),
        )
    plan.series = SimpleNamespace(lesson_path=lambda _e: Path("nonexistent.json"))  # type: ignore[assignment]
    plan.exam_info = {}
    plan.reasons = {"st-1-1": reason} if reason else {}
    plan.unchanged = {}
    plan.info = {
        "st-1-1": {
            "state": ep,
            "draft": False,
            "lesson_exists": lesson_exists,
            "lesson_error": False,
            "template_exists": False,
            "blockers": [],
            "generation_active": generation_active,
            "workflow_status": workflow_status,
            "workflow_run": workflow_run,
            "parked": parked,
            "preview_only": preview_only,
            "provenance": provenance,
            "textbook_ready": False,
        }
    }
    return plan


def test_stale_paused_batch_unblocked_for_rendered_episode() -> None:
    plan = _fake_plan(ep_state="rendered", parked=True, workflow_status="paused")
    assert plan.readiness("st-1-1", validate=False) is None


def test_stale_paused_batch_unblocked_for_qa_passed_preview() -> None:
    plan = _fake_plan(ep_state="qa_passed", parked=True, workflow_status="paused", preview_only=True)
    assert plan.readiness("st-1-1", validate=False) is None


def test_stale_paused_batch_reports_qa_passed_instead_of_stale_error() -> None:
    plan = _fake_plan(
        ep_state="qa_passed",
        parked=True,
        workflow_status="paused",
        preview_only=False,
        provenance=True,
    )
    msg = plan.readiness("st-1-1", validate=False)
    assert msg is not None
    assert "already passed QA" in msg
    assert "paused in batch" not in msg


def test_active_batch_and_approved_and_unrendered_paused_remain_blocked() -> None:
    running = _fake_plan(ep_state="rendered", parked=False, workflow_status="running")
    msg_running = running.readiness("st-1-1", validate=False)
    assert msg_running is not None and "already running in batch" in msg_running

    approved = _fake_plan(ep_state="approved", parked=True, workflow_status="paused")
    msg_approved = approved.readiness("st-1-1", validate=False)
    assert msg_approved is not None and "paused in batch" in msg_approved

    approved_no_batch = _fake_plan(ep_state="approved", workflow_run=None, parked=False, workflow_status=None)
    msg_protected = approved_no_batch.readiness("st-1-1", validate=False)
    assert msg_protected is not None and "approved" in msg_protected.lower()

    unrendered_paused = _fake_plan(ep_state="scripted", parked=True, workflow_status="paused")
    msg_paused = unrendered_paused.readiness("st-1-1", validate=False)
    assert msg_paused is not None and "paused in batch run-123" in msg_paused


def _make_fake_series(tmp_path: Path, slides: list[dict[str, Any]]) -> Any:
    lesson_path = tmp_path / "st-1-1.json"
    lesson_path.write_text(json.dumps({"id": "st-1-1", "slides": slides}, ensure_ascii=False), encoding="utf-8")
    ep_dir = tmp_path / "ep"
    ep_dir.mkdir(exist_ok=True)
    return SimpleNamespace(
        name="class4-scholarship-marathi",
        language="mr",
        data={
            "title": "Class 4 Marathi",
            "exam": "MSCE Scholarship",
            "paper": "Paper 1",
            "subject": "Marathi",
            "episodes": [{"id": "st-1-1", "topic": "उतारा व त्यावर आधारित प्रश्न"}],
        },
        sources_root=tmp_path / "sources",
        subject_dir=tmp_path / "subject",
        episode=lambda _e: {"id": "st-1-1", "topic": "उतारा व त्यावर आधारित प्रश्न"},
        episode_dir=lambda _e: ep_dir,
        lesson_path=lambda _e: lesson_path,
        out_dir=tmp_path / "out",
    )


def test_recover_source_passage_from_lesson_and_enrich(tmp_path: Path) -> None:
    slides = [
        {"id": "s00-source-1", "stage": "source_material", "source_passage": "पहिले वाक्य."},
        {"id": "s00-source-2", "stage": "source_material", "body": ["दुसरे वाक्य.", "तिसरे वाक्य."]},
        {"id": "s01-concept", "stage": "concept", "body": ["इतर मजकूर"]},
    ]
    series = _make_fake_series(tmp_path, slides)

    recovered = _recover_source_passage_from_lesson(series, "st-1-1")
    assert recovered == "पहिले वाक्य.\n\nदुसरे वाक्य.\nतिसरे वाक्य."

    raw = {
        "episode_id": "st-1-1",
        "concept_family": "comprehension_passage",
        "template": {"id": "st-1-1", "concept": {"points": ["a"]}, "mcqs": []},
        "field_statuses": {"source_passage": "MISSING"},
        "missing_report": [],
        "render_eligible": False,
    }
    payload = _enrich_objective_payload(series, "st-1-1", raw, backend_mode="local")
    assert payload["passage_recovered_from_lesson"] is True
    assert payload["template"]["source_passage"] == "पहिले वाक्य.\n\nदुसरे वाक्य.\nतिसरे वाक्य."
    assert payload["field_statuses"]["source_passage"] == "NEEDS_REVIEW"
    assert not any(d.get("code") == "missing_source_passage" for d in payload["field_diagnostics"])


def test_enrich_does_not_overwrite_teacher_saved_passage(tmp_path: Path) -> None:
    slides = [
        {"id": "s00-source-1", "stage": "source_material", "source_passage": "पाठ्यपुस्तक उतारा."},
    ]
    series = _make_fake_series(tmp_path, slides)
    raw = {
        "episode_id": "st-1-1",
        "concept_family": "comprehension_passage",
        "template": {"id": "st-1-1", "source_passage": "शिक्षकांचा स्वतःचा उतारा.", "mcqs": []},
        "field_statuses": {"source_passage": "TEACHER_WRITTEN"},
        "missing_report": [],
        "render_eligible": True,
    }
    payload = _enrich_objective_payload(series, "st-1-1", raw, backend_mode="local")
    assert payload["passage_recovered_from_lesson"] is False
    assert payload["template"]["source_passage"] == "शिक्षकांचा स्वतःचा उतारा."
    assert payload["field_statuses"]["source_passage"] == "TEACHER_WRITTEN"


def test_enrich_backfills_top_level_passage_from_mcq_supporting_passage(tmp_path: Path) -> None:
    series = _make_fake_series(tmp_path, [])
    raw = {
        "episode_id": "st-1-1",
        "concept_family": "comprehension_passage",
        "template": {
            "id": "st-1-1",
            "mcqs": [{"q": "प्रश्न?", "supporting_passage": "प्रश्नातील पूर्ण उतारा."}],
        },
        "field_statuses": {},
        "missing_report": [],
        "render_eligible": True,
    }
    payload = _enrich_objective_payload(series, "st-1-1", raw, backend_mode="local")
    assert payload["passage_recovered_from_lesson"] is True
    assert payload["template"]["source_passage"] == "प्रश्नातील पूर्ण उतारा."
    assert payload["field_statuses"]["source_passage"] == "NEEDS_REVIEW"
