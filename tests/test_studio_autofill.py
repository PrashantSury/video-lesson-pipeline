"""Unit tests for Lesson Studio inline AI auto-fill and free cloud fallback order."""

from __future__ import annotations

from typing import Any

from vlp.config import Project
from vlp.dashboard import studio
from vlp.dashboard.prep_workspace import PrepWorkspaceError


def _patch_pipeline(
    monkeypatch: Any,
    *,
    ollama_available: bool,
    configured_cloud: dict[str, bool],
    cloud_calls: list[str],
    cloud_errors: dict[str, str] | None = None,
    missing_after: dict[str, int] | None = None,
) -> None:
    missing_map = missing_after or {}
    errors = cloud_errors or {}
    state = {"missing": 3}

    def fake_prepare(*_a: Any, **_kw: Any) -> dict[str, Any]:
        report = (
            [{"field": "concept.points", "status": "MISSING"}]
            if state["missing"] > 0
            else []
        )
        return {
            "status_summary": {"missing": state["missing"]},
            "video_status": {"protected": False, "video_exists": False, "lesson_exists": False},
            "missing_report": report,
        }

    def fake_inspect(*_a: Any, **_kw: Any) -> dict[str, Any]:
        report = (
            [{"field": "concept.points", "status": "MISSING"}]
            if state["missing"] > 0
            else []
        )
        return {"status_summary": {"missing": state["missing"]}, "blocking_fields": [], "missing_report": report}

    def fake_auto_heal(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {"changed": False, "repairs": 0, "evidence_promoted": 0}

    def fake_cloud_fill(*_a: Any, provider: str, consent: bool = False, **_kw: Any) -> dict[str, Any]:
        cloud_calls.append(provider)
        assert consent is True
        if provider in errors:
            raise PrepWorkspaceError(errors[provider], status=429)
        state["missing"] = missing_map.get(provider, 0)
        return {
            "status_summary": {"missing": state["missing"]},
            "filled_fields": ["concept", "examples", "common_mistake"],
        }

    def fake_build(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {"status": "built", "render_eligible": state["missing"] == 0, "message": "Built"}

    def fake_elig(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {"eligible": state["missing"] == 0, "block_reasons": []}

    monkeypatch.setattr(studio, "prepare_objective_workspace", fake_prepare)
    monkeypatch.setattr(studio, "inspect_objective", fake_inspect)
    monkeypatch.setattr(studio, "_auto_heal_prepared_objective", fake_auto_heal)
    monkeypatch.setattr(studio, "check_ollama_status", lambda: {"available": ollama_available, "recommended_model": "llama"})
    monkeypatch.setattr(
        studio,
        "cloud_ai_status",
        lambda: {"providers": {k: {"configured": v} for k, v in configured_cloud.items()}},
    )
    monkeypatch.setattr(studio, "fill_missing_explanations_with_cloud", fake_cloud_fill)
    monkeypatch.setattr(studio, "build_objective_lesson_preview", fake_build)
    monkeypatch.setattr(studio, "check_video_production_eligibility", fake_elig)
    monkeypatch.setattr(
        studio,
        "get_studio_topic_status",
        lambda *_a, **_kw: {"has_video": False, "steps": []},
    )


def test_auto_falls_back_gemini_then_groq_then_openrouter(monkeypatch: Any, unprepared_marathi_project: Project) -> None:
    calls: list[str] = []
    _patch_pipeline(
        monkeypatch,
        ollama_available=False,
        configured_cloud={"gemini": True, "groq": True, "openrouter": True},
        cloud_calls=calls,
        cloud_errors={"gemini": "quota reached"},
        missing_after={"groq": 0},
    )
    res = studio.run_studio_topic_pipeline(
        unprepared_marathi_project,
        {
            "series": "class4-scholarship-marathi",
            "episode": "st-1-4",
            "mode": "generate",
            "ai_provider": "auto",
            "cloud_consent": True,
        },
        queue_render_fn=lambda *_a: ("run-123", None),
    )
    assert calls == ["gemini", "groq"]
    assert res["status"] == "queued"
    assert res["run_id"] == "run-123"
    assert "Groq (free)" in res["steps"][1]["note"]


def test_auto_requires_cloud_consent_before_calling_cloud(monkeypatch: Any, unprepared_marathi_project: Project) -> None:
    calls: list[str] = []
    _patch_pipeline(
        monkeypatch,
        ollama_available=False,
        configured_cloud={"gemini": True, "groq": True, "openrouter": True},
        cloud_calls=calls,
    )
    res = studio.run_studio_topic_pipeline(
        unprepared_marathi_project,
        {
            "series": "class4-scholarship-marathi",
            "episode": "st-1-4",
            "mode": "generate",
            "ai_provider": "auto",
            "cloud_consent": False,
        },
    )
    assert calls == []
    assert res["steps"][1]["status"] == "attention"
    assert "consent" in res["steps"][1]["note"].lower()


def test_auto_drafts_missing_mcq_when_only_mcqs_missing(monkeypatch: Any, unprepared_marathi_project: Project) -> None:
    calls: list[str] = []
    mcq_calls: list[str] = []
    state = {"missing": 1}

    def fake_prepare(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {
            "status_summary": {"missing": state["missing"]},
            "video_status": {"protected": False, "video_exists": False, "lesson_exists": False},
            "missing_report": [{"field": "mcqs", "status": "MISSING"}] if state["missing"] else [],
        }

    def fake_inspect(*_a: Any, **_kw: Any) -> dict[str, Any]:
        return {
            "status_summary": {"missing": state["missing"]},
            "blocking_fields": [],
            "missing_report": [{"field": "mcqs", "status": "MISSING"}] if state["missing"] else [],
        }

    def fake_draft_mcq(*_a: Any, provider: str, consent: bool = False, **_kw: Any) -> dict[str, Any]:
        mcq_calls.append(provider)
        assert consent is True
        state["missing"] = 0
        return {"status": "drafted"}

    _patch_pipeline(
        monkeypatch,
        ollama_available=False,
        configured_cloud={"gemini": True, "groq": False, "openrouter": False},
        cloud_calls=calls,
    )
    monkeypatch.setattr(studio, "prepare_objective_workspace", fake_prepare)
    monkeypatch.setattr(studio, "inspect_objective", fake_inspect)
    monkeypatch.setattr(studio, "draft_practice_mcq_for_objective", fake_draft_mcq)
    monkeypatch.setattr(
        studio,
        "build_objective_lesson_preview",
        lambda *_a, **_kw: {"status": "built", "render_eligible": state["missing"] == 0, "message": "Built"},
    )
    monkeypatch.setattr(
        studio,
        "check_video_production_eligibility",
        lambda *_a, **_kw: {"eligible": state["missing"] == 0, "block_reasons": []},
    )

    res = studio.run_studio_topic_pipeline(
        unprepared_marathi_project,
        {
            "series": "class4-scholarship-marathi",
            "episode": "st-1-4",
            "mode": "generate",
            "ai_provider": "auto",
            "cloud_consent": True,
        },
        queue_render_fn=lambda *_a: ("run-mcq", None),
    )
    assert calls == []
    assert mcq_calls == ["gemini"]
    assert res["status"] == "queued"
    assert res["run_id"] == "run-mcq"
