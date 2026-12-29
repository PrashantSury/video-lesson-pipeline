"""Milestone 1 integration: Dashboard prep workspace + /api/v2/prep/* + bulk prep against the REAL
vlp.lesson_prep and vlp.teaching_bank backends (no mocking of lesson_prep).

Uses the real local April 2026 Class 4 Marathi sources copied read-only into a temp project when
they are present on the machine; otherwise the module is skipped.
"""

from __future__ import annotations

import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from vlp.config import Project
from vlp.dashboard import prep_workspace
from vlp.dashboard.app import create_server
from vlp.dashboard.batches import load_bulk_prep_status, prepare_series_batch
from vlp.dashboard.prep_workspace import (
    PrepWorkspaceError,
    build_objective_lesson_preview,
    check_video_production_eligibility,
    inspect_objective,
    list_prep_catalog,
    prepare_objective_workspace,
    save_objective_field_edits,
)
from vlp.lessons import lesson_prep, teaching_bank
from vlp.manifest import StateStore
from vlp.qa.educational_qa import check_lesson_structure_and_explanations

REAL_SOURCES = Path("/workspace/vlp-six-tasks/sources")
REAL_PAPER = (
    REAL_SOURCES
    / "msce-scholarship/class-4/paper-1/marathi/previous-papers/0101_4th_MarathiI-P-1_26_A.pdf"
)
SERIES = "class4-scholarship-marathi"
REPO = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    not REAL_PAPER.is_file(), reason="Real April 2026 Class 4 Marathi sources not present"
)

REVIEWED = json.loads(
    json.dumps(
        {
            "concept.points": ["उलट अर्थ असणारे शब्द म्हणजे विरुद्धार्थी शब्द."],
            "concept.explanation": "दोन शब्द एकमेकांच्या अगदी उलट अर्थ दाखवत असतील तर त्यांना विरुद्धार्थी शब्द म्हणतात.",
            "examples.items": ["दिवस × रात्र", "विलंब × घाई"],
            "examples.explanation": "दिवसचा उलट अर्थ रात्र आणि विलंबचा उलट अर्थ घाई आहे.",
            "common_mistake.points": ["समानार्थी जोडी विरुद्धार्थी म्हणून निवडणे."],
            "common_mistake.explanation": "पर्यायांमध्ये समानार्थी जोड्या असतात, म्हणून प्रत्येक जोडी तपासा.",
            "mcqs[1].method": "प्रत्येक जोडीतील दोन्ही शब्दांचा अर्थ तपासा.",
            "mcqs[1].why_right": "विलंब म्हणजे उशीर आणि घाई म्हणजे लवकर करणे; हे उलट अर्थ आहेत.",
            "mcqs[1].why_wrong.1": "करूण्य आणि ममत्व यांचा अर्थ सारखाच आहे.",
            "mcqs[1].why_wrong.2": "नियंत्रण आणि संयम यांचा अर्थ जवळपास सारखाच आहे.",
            "mcqs[1].why_wrong.4": "भान आणि लक्ष यांचा अर्थ सारखाच आहे.",
        },
        ensure_ascii=False,
    )
)


def _project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    monkeypatch.setenv("VLP_SOURCE_INTELLIGENCE_CACHE", str(tmp_path / "si-cache"))
    shutil.copytree(REPO / "content", tmp_path / "content")
    shutil.copytree(REAL_SOURCES, tmp_path / "sources")
    (tmp_path / "output").mkdir()
    return Project(tmp_path)


def _gates_disabled(payload: dict[str, Any]) -> None:
    assert payload["approve_enabled"] is False
    assert payload["signoff_enabled"] is False
    assert payload["upload_enabled"] is False


def test_workspace_uses_real_backend_and_maps_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, monkeypatch)
    assert prep_workspace.resolve_lesson_prep_backend() is lesson_prep
    catalog = list_prep_catalog(project)
    assert catalog["backend_mode"] == "lesson_prep"
    _gates_disabled(catalog)

    ws = prepare_objective_workspace(project, SERIES, "st-2-2")
    assert ws["backend_mode"] == "lesson_prep"
    assert ws["objective_id"] == "2.2"
    assert ws["render_eligible"] is False
    _gates_disabled(ws)

    sources = {s["kind"]: s for s in ws["sources"]}
    assert sources["syllabus"]["status"] == "AVAILABLE"
    assert sources["textbook"]["status"] == "AVAILABLE"
    assert sources["textbook"]["candidate_pages"]
    assert sources["previous-papers"]["files"] == ["0101_4th_MarathiI-P-1_26_A.pdf"]
    assert sources["practice-papers"]["status"] == "MISSING" and sources["practice-papers"]["optional"]
    assert sources["notes"]["status"] == "MISSING" and sources["notes"]["optional"]
    assert set(ws["optional_missing_sources"]) >= {"practice-papers", "notes"}
    assert ws["mandatory_missing_sources"] == []

    assert len(ws["mapped_questions"]) == 1
    q = ws["mapped_questions"][0]
    assert q["question_number"] == 8
    assert q["answer"] == 3
    assert q["answer_status"] == "VERIFIED"
    assert q["paper_ref"] == "2026-A"
    assert q["options"] == ["करूण्य > ममत्व", "नियंत्रण > संयम", "विलंब > घाई", "भान > लक्ष"]
    assert q["option_order_preserved"] is True

    blocking = {m["field"] for m in ws["missing_report"] if m["blocks_render"]}
    assert {"concept.explanation", "examples.items", "mcqs.0.why_wrong.1"} <= blocking
    assert all(
        m["blocks_render"] is False for m in ws["missing_report"] if m["field"].startswith("source.")
    )
    assert not any(r.startswith("source.") for r in ws["render_block_reasons"])
    assert ws["field_statuses"]["concept.explanation"] == "MISSING"
    assert ws["guided_step"] == "review_missing"


def test_dashboard_edit_keys_reach_real_lesson_prep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, monkeypatch)
    prepare_objective_workspace(project, SERIES, "st-2-2")
    saved = save_objective_field_edits(
        project, SERIES, "st-2-2", REVIEWED, reviewer="Prashant", save_to_bank=True
    )
    assert saved["backend_mode"] == "lesson_prep"
    rec = lesson_prep.load_prepared_objective(project.series(SERIES), "st-2-2")
    mcq = rec["template"]["mcqs"][0]
    assert mcq["method"] == REVIEWED["mcqs[1].method"]
    assert mcq["why_wrong"]["1"] == REVIEWED["mcqs[1].why_wrong.1"]
    assert mcq["options"][2] == "विलंब > घाई" and mcq["answer"] == 3
    assert saved["render_eligible"] is True
    assert saved["blocking_fields"] == []
    assert len(saved["bank_items_saved"]) == 3
    bank = teaching_bank.load_bank(teaching_bank.default_bank_path(project.series(SERIES).sources_root))
    assert set(saved["bank_items_saved"]) <= set(bank["items"])
    _gates_disabled(saved)

    with pytest.raises(PrepWorkspaceError):
        save_objective_field_edits(project, SERIES, "st-2-2", {"bogus.field": "x"})


def test_build_preview_and_production_eligibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, monkeypatch)
    prepare_objective_workspace(project, SERIES, "st-2-2")
    before = check_video_production_eligibility(project, SERIES, "st-2-2")
    assert before["eligible"] is False
    save_objective_field_edits(project, SERIES, "st-2-2", REVIEWED, reviewer="Prashant", save_to_bank=True)
    built = build_objective_lesson_preview(project, SERIES, "st-2-2", force=True)
    assert built["status"] == "built"
    assert built["render_eligible"] is True
    _gates_disabled(built)
    series = project.series(SERIES)
    lesson = json.loads(series.lesson_path("st-2-2").read_text(encoding="utf-8"))
    assert lesson["meta"]["authoring_mode"] == "prepared_record"
    assert [f for f in check_lesson_structure_and_explanations(lesson) if f.severity == "blocking"] == []
    budget = lesson["meta"]["duration_budget"]
    assert budget["target_seconds"] <= budget["max_seconds"]
    after = check_video_production_eligibility(project, SERIES, "st-2-2")
    assert after["eligible"] is True
    _gates_disabled(after)


def test_bulk_prep_summary_contract_with_real_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, monkeypatch)
    summary = prepare_series_batch(project, SERIES, resume=True)
    assert summary["backend_mode"] == "lesson_prep"
    episodes = project.series(SERIES).data["episodes"]
    syllabus_eps = [e for e in episodes if e.get("syllabus_objective_id")]
    assert summary["total_objectives"] == len(syllabus_eps) == 28
    assert len(summary["items"]) == summary["total_objectives"]
    assert summary["prepared"] == summary["total_objectives"]
    assert summary["failed"] == 0
    assert summary["render_ready"] == 0
    assert summary["needs_review"] == summary["total_objectives"]
    assert summary["missing_explanations"] >= 1
    row = next(i for i in summary["items"] if i["episode_id"] == "st-2-2")
    assert row["objective_id"] == "2.2"
    assert row["status"] == "partially_prepared"
    assert row["auto_render_triggered"] is False
    assert summary["auto_render_triggered"] is False
    _gates_disabled(summary)

    again = prepare_series_batch(project, SERIES, resume=True)
    assert all(i["skipped_by_resume"] for i in again["items"])
    loaded = load_bulk_prep_status(project, SERIES)
    assert loaded["total_objectives"] == summary["total_objectives"]


def test_http_prep_routes_against_real_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path, monkeypatch)
    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    base = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(base + "/ui/index.html", timeout=10) as resp:
            html = resp.read().decode("utf-8")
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
                with urllib.request.urlopen(request, timeout=120) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read().decode("utf-8"))

        code, cat = req("GET", "/api/v2/prep/catalog")
        assert code == 200 and cat["backend_mode"] == "lesson_prep"

        code, prep = req("POST", "/api/v2/prep/prepare", {"series": SERIES, "episode": "st-2-2"})
        assert code == 200
        assert prep["backend_mode"] == "lesson_prep"
        assert prep["objective_id"] == "2.2"
        assert prep["sources"] and prep["mapped_questions"][0]["answer_status"] == "VERIFIED"
        assert prep["render_eligible"] is False

        code, blocked = req("POST", "/api/v2/prep/produce", {"series": SERIES, "episode": "st-2-2"})
        assert code == 409 and blocked["eligible"] is False
        _gates_disabled(blocked)

        # CSRF guard still enforced
        bad = urllib.request.Request(
            base + "/api/v2/prep/prepare",
            data=json.dumps({"series": SERIES, "episode": "st-2-2"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(bad, timeout=30)
        assert err.value.code in (400, 403)

        code, edited = req(
            "POST",
            "/api/v2/prep/edits",
            {
                "series": SERIES,
                "episode": "st-2-2",
                "edits": REVIEWED,
                "reviewer": "Prashant",
                "save_to_bank": True,
            },
        )
        assert code == 200
        assert edited["render_eligible"] is True
        assert edited["template"]["mcqs"][0]["why_right"] == REVIEWED["mcqs[1].why_right"]

        code, obj = req("GET", f"/api/v2/prep/objective?series={SERIES}&episode=st-2-2")
        assert code == 200 and obj["render_eligible"] is True

        code, built = req("POST", "/api/v2/prep/build", {"series": SERIES, "episode": "st-2-2"})
        assert code == 200 and built["status"] == "built"

        code, bulk = req("POST", "/api/v2/prep/bulk", {"series": SERIES, "resume": True})
        assert code == 200
        assert bulk["backend_mode"] == "lesson_prep"
        assert bulk["total_objectives"] > 0 and bulk["items"]
        code, bulk_get = req("GET", f"/api/v2/prep/bulk?series={SERIES}")
        assert code == 200 and bulk_get["total_objectives"] == bulk["total_objectives"]
    finally:
        server.shutdown()
        server.server_close()


def test_stale_approval_rollback_on_edit_and_bank_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, monkeypatch)
    series = project.series(SERIES)
    prepare_objective_workspace(project, SERIES, "st-2-2")
    save_objective_field_edits(project, SERIES, "st-2-2", REVIEWED, reviewer="Prashant", save_to_bank=True)
    store = StateStore(series.out_dir)

    def approve() -> None:
        with store.open() as st:
            ep = st.episode("st-2-2")
            ep.data["state"] = "approved"
            ep.data["approval"] = {"by": "test-simulation", "at": "2026-12-25T00:00:00Z"}

    def state() -> str:
        with store.open(read_only=True) as st:
            return str(st.episode("st-2-2").state)

    approve()
    edited = save_objective_field_edits(
        project, SERIES, "st-2-2", {"concept.explanation": REVIEWED["concept.explanation"] + " "}
    )
    assert edited["approval_invalidated"] is True
    assert state() == "reviewed"

    approve()
    bank_path = teaching_bank.default_bank_path(series.sources_root)
    bank = teaching_bank.load_bank(bank_path)
    item_id = next(k for k, v in bank["items"].items() if v["kind"] == "definition")
    item = bank["items"][item_id]
    up = teaching_bank.upsert_bank_item(
        bank_path,
        kind="definition",
        concept_family=item["concept_family"],
        language=item["language"],
        class_level=item["class_level"],
        subject=item["subject"],
        content={"points": ["सुधारित मुद्दा"], "explanation": "सुधारित व्याख्या."},
        review_status="teacher_reviewed",
        reviewer="Prashant",
        item_id=item_id,
        project_root=tmp_path,
    )
    assert up["invalidated_consumers"][0]["approval_rolled_back"] is True
    assert state() == "reviewed"
    ws = inspect_objective(project, SERIES, "st-2-2")
    assert ws["stale_bank_items"]
    assert ws["render_eligible"] is False
    assert check_video_production_eligibility(project, SERIES, "st-2-2")["eligible"] is False
