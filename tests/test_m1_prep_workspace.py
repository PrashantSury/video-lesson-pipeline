"""Tests for Milestone 1 Step G: Dashboard Teacher-Review Workspace + Batch Bulk Prep."""

from __future__ import annotations

import json
import sys
import threading
import types
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.dashboard.batches import load_bulk_prep_status, prepare_series_batch
from vlp.dashboard.prep_workspace import (
    FIELD_STATUSES,
    build_objective_lesson_preview,
    check_video_production_eligibility,
    inspect_objective,
    list_prep_catalog,
    prepare_objective_workspace,
    save_objective_field_edits,
)
from vlp.manifest import StateStore


def _make_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "style.yaml").write_text(
        yaml.safe_dump({"theme": "chai_hybrid", "fps": 30, "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (tmp_path / "config" / "channel.yaml").write_text(
        yaml.safe_dump({"name": "Prep Channel", "language": "mr"}),
        encoding="utf-8",
    )
    subject_dir = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    for sub in ("syllabus", "answer-keys", "textbooks"):
        (subject_dir / sub).mkdir(parents=True, exist_ok=True)
    (subject_dir / "syllabus" / "syllabus.pdf").write_bytes(b"%PDF-1.4\n")
    (subject_dir / "answer-keys" / "2026-A.json").write_text('{"Q8": 3}', encoding="utf-8")

    series_cfg = {
        "name": "class4-marathi",
        "title": "Class 4 Marathi Scholarship",
        "language": "mr",
        "exam": "MSCE Scholarship",
        "paper": "Paper 1",
        "subject": "Marathi",
        "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
        "episodes": [
            {
                "id": "st-2-2",
                "syllabus_subtopic_id": "2.2",
                "topic": "विरुद्धार्थी शब्द",
            },
            {
                "id": "st-3-1",
                "syllabus_subtopic_id": "3.1",
                "topic": "वर्णमाला",
            },
        ],
    }
    (tmp_path / "content" / "series" / "class4-marathi.yaml").write_text(
        yaml.safe_dump(series_cfg, allow_unicode=True),
        encoding="utf-8",
    )
    return Project.find(tmp_path)


def test_catalog_and_fallback_keep_missing_honest(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    catalog = list_prep_catalog(project)
    # After merging feat/m1-source-prep-core the real vlp.lesson_prep backend is used.
    assert catalog["backend_mode"] == "lesson_prep"
    assert catalog["approve_enabled"] is False
    assert catalog["signoff_enabled"] is False
    assert catalog["upload_enabled"] is False
    assert len(catalog["exams"]) == 1
    assert catalog["series"][0]["series"] == "class4-marathi"
    assert len(catalog["series"][0]["objectives"]) == 2

    inspected = inspect_objective(project, "class4-marathi", "st-2-2")
    assert inspected["objective_id"] == "2.2"
    assert inspected["render_eligible"] is False
    assert inspected["field_statuses"]["concept.explanation"] == "MISSING"
    assert inspected["missing_report"]
    assert inspected["approve_enabled"] is False
    assert inspected["signoff_enabled"] is False
    assert inspected["guided_step"] == "review_missing"
    source_kinds = {s["kind"]: s["status"] for s in inspected["sources"]}
    assert source_kinds["syllabus"] == "AVAILABLE"
    assert source_kinds["answer-keys"] == "AVAILABLE"
    assert source_kinds["notes"] == "MISSING"


def test_fallback_teacher_edits_and_save_to_bank(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    prepared = prepare_objective_workspace(project, "class4-marathi", "st-2-2")
    assert prepared["render_eligible"] is False

    edits = {
        "concept.points": ["उलट अर्थ असणारे शब्द म्हणजे विरुद्धार्थी शब्द."],
        "common_mistake.points": ["समानार्थी जोडी विरुद्धार्थी म्हणून निवडणे."],
        "concept.explanation": "विरुद्धार्थी शब्द म्हणजे उलट अर्थाचे शब्द.",
        "examples.items": ["दिवस x रात्र", "मोठा x लहान"],
        "examples.explanation": "जोड्या लक्षात ठेवून अर्थ तपासा.",
        "common_mistake.explanation": "समानार्थी व विरुद्धार्थी यात गोंधळ करू नका.",
        "mcqs[1].q": "उंच या शब्दाचा विरुद्धार्थी शब्द कोणता?",
        "mcqs[1].options": ["लांब", "ठेंगणा", "रुंद", "मोठा"],
        "mcqs[1].answer": 2,
        "mcqs[1].paper_ref": "teacher_practice",
        "mcqs[1].answer_verification": {
            "status": "human_verified",
            "verified_by": "prashant",
            "detail": "Human-verified in test",
        },
        "mcqs[1].method": "अर्थ उलट करून पर्याय निवडा.",
        "mcqs[1].why_right": "उंच चा विरुद्धार्थी शब्द ठेंगणा आहे.",
        "mcqs[1].why_wrong": {"1": "लांब वेगळा अर्थ", "3": "रुंद वेगळा अर्थ", "4": "मोठा वेगळा अर्थ"},
    }
    saved = save_objective_field_edits(
        project, "class4-marathi", "st-2-2", edits, reviewer="prashant", save_to_bank=True
    )
    assert saved["render_eligible"] is True
    assert saved["saved_to_bank"] is True
    assert saved["field_statuses"]["concept.explanation"] == "TEACHER_REVIEWED"  # named reviewer
    assert [m for m in saved["missing_report"] if m.get("blocks_render")] == []
    # The real reusable teaching bank lives under sources/_teaching_bank/bank.json.
    from vlp.lessons import teaching_bank

    bank_file = teaching_bank.default_bank_path(project.series("class4-marathi").sources_root)
    assert bank_file.is_file()
    assert len(saved["bank_items_saved"]) == 3

    elig = check_video_production_eligibility(project, "class4-marathi", "st-2-2")
    assert elig["eligible"] is True
    assert elig["approve_enabled"] is False

    # Protected approved state must block production and rebuild
    series = project.series("class4-marathi")
    with StateStore(series.out_dir).open() as store:
        ep_state = store.episode("st-2-2")
        ep_state._set("approved", "test")
        store.save()
    blocked_elig = check_video_production_eligibility(project, "class4-marathi", "st-2-2")
    assert blocked_elig["eligible"] is False
    assert any("approved" in r for r in blocked_elig["block_reasons"])


def test_delegates_to_vlp_lesson_prep_contract(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    calls: list[tuple[str, dict[str, Any]]] = []

    fake_mod = types.ModuleType("vlp.lessons.lesson_prep")

    def _sample_payload(ep_id: str, *, eligible: bool = False) -> dict[str, Any]:
        return {
            "episode_id": ep_id,
            "objective_id": "2.2",
            "template": {"concept": {"explanation": "Teacher text"}},
            "field_statuses": {
                "concept.explanation": "TEACHER_REVIEWED" if eligible else "NEEDS_REVIEW",
                "mcqs[1].answer": "VERIFIED",
            },
            "missing_report": [] if eligible else [{"field": "concept.explanation", "status": "NEEDS_REVIEW"}],
            "sources": [{"kind": "syllabus", "status": "AVAILABLE", "verified": True}],
            "mapped_questions": [{"question": "Q8", "answer": 3, "answer_status": "VERIFIED"}],
            "render_eligible": eligible,
            "review_status": "ready" if eligible else "needs_review",
            "provenance": {"backend": "lesson_prep"},
        }

    def prepare_objective(series: Any, episode_id: str, *, force: bool = False) -> dict[str, Any]:
        calls.append(("prepare_objective", {"series": series.name, "episode_id": episode_id, "force": force}))
        return _sample_payload(episode_id, eligible=False)

    def load_prepared_objective(series: Any, episode_id: str) -> dict[str, Any]:
        calls.append(("load_prepared_objective", {"series": series.name, "episode_id": episode_id}))
        return _sample_payload(episode_id, eligible=False)

    def save_teacher_field_edits(
        series: Any, episode_id: str, edits: dict[str, Any], *, reviewer: str = "teacher", save_to_bank: bool = False
    ) -> dict[str, Any]:
        calls.append(
            (
                "save_teacher_field_edits",
                {"episode_id": episode_id, "edits": edits, "reviewer": reviewer, "save_to_bank": save_to_bank},
            )
        )
        return _sample_payload(episode_id, eligible=True)

    def prepare_series_bulk(series: Any, *, force: bool = False, resume: bool = True) -> dict[str, Any]:
        calls.append(("prepare_series_bulk", {"series": series.name, "force": force, "resume": resume}))
        return {
            "total_objectives": 2,
            "prepared": 2,
            "needs_review": 1,
            "missing_sources": 0,
            "missing_explanations": 1,
            "conflicting_keys": 0,
            "render_ready": 1,
            "failed": 0,
            "items": [
                {"episode_id": "st-2-2", "objective_id": "2.2", "render_eligible": False, "status": "needs_review"},
                {"episode_id": "st-3-1", "objective_id": "3.1", "render_eligible": True, "status": "render_ready"},
            ],
        }

    fake_mod.prepare_objective = prepare_objective  # type: ignore[attr-defined]
    fake_mod.load_prepared_objective = load_prepared_objective  # type: ignore[attr-defined]
    fake_mod.save_teacher_field_edits = save_teacher_field_edits  # type: ignore[attr-defined]
    fake_mod.prepare_series_bulk = prepare_series_bulk  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "vlp.lessons.lesson_prep", fake_mod)

    inspected = inspect_objective(project, "class4-marathi", "st-2-2")
    assert inspected["backend_mode"] == "lesson_prep"
    assert inspected["render_eligible"] is False

    prepared = prepare_objective_workspace(project, "class4-marathi", "st-2-2", force=True)
    assert prepared["backend_mode"] == "lesson_prep"

    saved = save_objective_field_edits(
        project, "class4-marathi", "st-2-2", {"concept.explanation": "Updated"}, reviewer="prashant", save_to_bank=True
    )
    assert saved["render_eligible"] is True

    bulk = prepare_series_batch(project, "class4-marathi", force=False, resume=True)
    assert bulk["backend_mode"] == "lesson_prep"
    assert bulk["total_objectives"] == 2
    assert bulk["render_ready"] == 1
    assert bulk["needs_review"] == 1
    assert bulk["auto_render_triggered"] is False
    assert len(bulk["blocked_objectives"]) == 1
    assert [name for name, _ in calls] == [
        "load_prepared_objective",
        "prepare_objective",
        "save_teacher_field_edits",
        "prepare_series_bulk",
    ]


def test_bulk_prep_fallback_resume_and_error_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)

    # First run prepares both objectives; neither is render_ready because explanations are missing
    first = prepare_series_batch(project, "class4-marathi", force=False, resume=True)
    assert first["total_objectives"] == 2
    assert first["prepared"] == 2
    assert first["render_ready"] == 0
    assert first["needs_review"] == 2
    assert first["failed"] == 0
    assert first["auto_render_triggered"] is False
    assert len(first["blocked_objectives"]) == 2

    # Second run with resume=True marks previously prepared items as skipped_by_resume
    second = prepare_series_batch(project, "class4-marathi", force=False, resume=True)
    assert all(item["skipped_by_resume"] is True for item in second["items"])

    # Error isolation: one failing objective must not abort the other
    from vlp.dashboard import prep_workspace

    real_fn = prep_workspace._fallback_load_or_prepare

    def flaky(series: Any, ep_id: str, *, force: bool = False, mark_prepared: bool = False) -> dict[str, Any]:
        if ep_id == "st-2-2":
            raise RuntimeError("Simulated PDF read error")
        return real_fn(series, ep_id, force=force, mark_prepared=mark_prepared)

    monkeypatch.setattr(prep_workspace, "_fallback_load_or_prepare", flaky)
    from vlp.lessons import lesson_prep

    real_prep = lesson_prep.prepare_objective

    def flaky_lesson_prep(series: Any, ep_id: str, *, force: bool = False) -> dict[str, Any]:
        if ep_id == "st-2-2":
            raise RuntimeError("Simulated PDF read error")
        return real_prep(series, ep_id, force=force)

    monkeypatch.setattr(lesson_prep, "prepare_objective", flaky_lesson_prep)
    isolated = prepare_series_batch(project, "class4-marathi", force=True, resume=False, max_retries=0)
    assert isolated["failed"] == 1
    assert isolated["prepared"] == 1
    assert isolated["status"] == "completed_with_errors"
    assert isolated["auto_render_triggered"] is False

    reloaded = load_bulk_prep_status(project, "class4-marathi")
    assert reloaded["failed"] == 1
    assert reloaded["approve_enabled"] is False


def test_dashboard_http_prep_endpoints_and_guards(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    with urllib.request.urlopen(base + "/ui/index.html", timeout=5) as index_resp:
        html = index_resp.read().decode("utf-8")
    csrf = html.split('name="csrf-token" content="', 1)[1].split('"', 1)[0]

    def req(method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        data = json.dumps(body).encode() if body is not None else None
        headers = (
            {"Content-Type": "application/json", "Origin": base, "X-VLP-Token": csrf}
            if body is not None
            else {}
        )
        request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    try:
        code, cat = req("GET", "/api/v2/prep/catalog")
        assert code == 200
        assert cat["exams"][0]["id"] == "msce-scholarship"
        assert cat["approve_enabled"] is False

        code, obj = req("GET", "/api/v2/prep/objective?series=class4-marathi&episode=st-2-2")
        assert code == 200
        assert obj["render_eligible"] is False

        code, prep = req("POST", "/api/v2/prep/prepare", {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 200
        assert prep["episode_id"] == "st-2-2"

        code, invalid = req("POST", "/api/v2/prep/review", {"series": "../invalid", "episode": "st-2-2"})
        assert code == 400 and invalid["error"]
        lesson_path = project.series("class4-marathi").lesson_path("st-2-2")
        lesson_path.parent.mkdir(parents=True, exist_ok=True)
        original = lesson_path.read_bytes() if lesson_path.exists() else None
        lesson_path.write_text(json.dumps({"slides": [{"id": "x", "kind": "text", "body": ["Fact"]}]}))
        try:
            code, report = req("POST", "/api/v2/prep/review", {"series": "class4-marathi", "episode": "st-2-2"})
            assert code == 200 and report["decision"] == "review"
            assert report["findings"][0]["slide"] == "x"
        finally:
            if original is None:
                lesson_path.unlink()
            else:
                lesson_path.write_bytes(original)

        # Blocked objective cannot enter video production
        code, blocked = req("POST", "/api/v2/prep/produce", {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 409
        assert blocked["status"] == "blocked"
        assert blocked["eligible"] is False
        assert blocked["approve_enabled"] is False
        assert blocked["signoff_enabled"] is False

        # Teacher field edits via HTTP
        code, edited = req(
            "POST",
            "/api/v2/prep/edits",
            {
                "series": "class4-marathi",
                "episode": "st-2-2",
                "edits": {"concept.explanation": "उलट अर्थाचे शब्द."},
                "reviewer": "teacher",
                "save_to_bank": True,
            },
        )
        assert code == 200
        assert edited["saved_to_bank"] is True
        assert edited["field_statuses"]["concept.explanation"] == "TEACHER_SUPPLIED"

        # Lesson preview build endpoint returns cleanly without crashing
        code, built = req("POST", "/api/v2/prep/build", {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 200
        assert built["approve_enabled"] is False

        # Bulk prep endpoint
        code, bulk = req("POST", "/api/v2/prep/bulk", {"series": "class4-marathi", "resume": True})
        assert code == 200
        assert bulk["total_objectives"] == 2
        assert bulk["auto_render_triggered"] is False

        code, bulk_get = req("GET", "/api/v2/prep/bulk?series=class4-marathi")
        assert code == 200
        assert bulk_get["total_objectives"] == 2

        # UI static asset served cleanly
        with urllib.request.urlopen(base + "/ui/js/prep.js", timeout=5) as resp:
            assert resp.status == 200
            assert "renderObjectiveDetail" in resp.read().decode("utf-8")
    finally:
        server.shutdown()
        server.server_close()


def test_all_nine_field_statuses_supported(tmp_path: Path) -> None:
    assert len(FIELD_STATUSES) == 9
    assert "SOURCE_EXTRACTED" in FIELD_STATUSES
    assert "DETERMINISTICALLY_PREPARED" in FIELD_STATUSES
    assert "CONFLICTING" in FIELD_STATUSES
    project = _make_project(tmp_path)
    preview = build_objective_lesson_preview(project, "class4-marathi", "st-2-2")
    assert preview["approve_enabled"] is False
    assert preview["signoff_enabled"] is False


def test_sources_not_marked_verified_without_mapped_questions() -> None:
    from vlp.dashboard.prep_workspace import _sources_from_inventory

    unmapped = _sources_from_inventory({
        "source_inventory": [
            {"kind": "previous-papers", "status": "FOUND", "file": "2026.pdf", "evidence_level": "available_file"},
            {"kind": "answer-keys", "status": "FOUND", "file": "2026-A.json", "evidence_level": "available_file"},
            {
                "kind": "textbook",
                "status": "FOUND",
                "file": "balbharati.pdf",
                "evidence_level": "available_file",
                "candidate_pages": [],
            },
        ],
        "mapped_questions": [],
    })
    by_kind = {row["kind"]: row for row in unmapped}
    assert by_kind["previous-papers"]["verified"] is False
    assert "no mapped questions" in by_kind["previous-papers"]["status_label"].lower()
    assert by_kind["answer-keys"]["verified"] is False
    assert "no mapped questions" in by_kind["answer-keys"]["status_label"].lower()
    assert by_kind["textbook"]["verified"] is False
    assert "no matching pages" in by_kind["textbook"]["status_label"].lower()

    mapped = _sources_from_inventory({
        "source_inventory": [
            {"kind": "previous-papers", "status": "FOUND", "file": "2026.pdf", "evidence_level": "available_file"},
            {"kind": "answer-keys", "status": "FOUND", "file": "2026-A.json", "evidence_level": "available_file"},
            {
                "kind": "textbook",
                "status": "FOUND",
                "file": "balbharati.pdf",
                "evidence_level": "available_file",
                "candidate_pages": [16, 21],
            },
        ],
        "mapped_questions": [
            {"provenance": {"source_document": "2026.pdf", "verification_status": "verified"}},
        ],
    })
    by_kind_m = {row["kind"]: row for row in mapped}
    assert by_kind_m["previous-papers"]["verified"] is True
    assert by_kind_m["previous-papers"]["verified_count"] == 1
    assert by_kind_m["answer-keys"]["verified"] is True
    assert by_kind_m["textbook"]["verified"] is True
    assert "2 candidate page" in by_kind_m["textbook"]["status_label"]


def test_series_initialization_failure_is_surfaced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vlp.dashboard import series_setup

    project = _make_project(tmp_path)
    exam_yaml = tmp_path / "sources" / "msce-scholarship" / "exam.yaml"
    exam_yaml.write_text(yaml.safe_dump({"name": "MSCE Scholarship", "medium": "marathi"}), encoding="utf-8")
    # Remove existing series YAML so create_series creates a fresh one
    (tmp_path / "content" / "series" / "class4-marathi.yaml").unlink()

    def _boom(_project: Project, _key: str) -> dict[str, Any]:
        raise ValueError("broken syllabus file")

    monkeypatch.setattr(series_setup, "initialize_series_for_preparation", _boom)
    key, created, msg = series_setup.create_series(
        project, "msce-scholarship", "class-4", "paper-1", "marathi", "mr"
    )
    assert created is True
    assert key == "msce-scholarship-class-4-paper-1-marathi"
    assert "initialization failed" in msg.lower()
    assert "broken syllabus file" in msg
