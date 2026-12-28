"""Sprint 17 (Phase E / E4) end-to-end integration tests.

Verifies E1 (guarded slide editor), E2 (quick actions, read-only evidence, storyboard,
coverage workspace), E3 (manual edit persistence & cache recovery), and E4 (dashboard
workflow orchestration & additive /api/v2 HTTP routes).
"""

from __future__ import annotations

import copy
import http.client
import json
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pytest

from vlp.dashboard.app import create_server
from vlp.dashboard.edit_persistence import EditLedger, reapply_manual_edits
from vlp.dashboard.slide_editor import (
    SlideEditConflictError,
    SlideFieldValidationError,
    SlideReadOnlyError,
    SlideStructuralChangeError,
    compute_lesson_fingerprints,
    compute_lesson_revision,
)
from vlp.dashboard.sprint17_workflow import (
    WorkflowPathError,
    apply_quick_action_workflow,
    default_ledger_path,
    get_coverage_workspace_payload,
    load_lesson_editor_payload,
    recover_lesson_cache_workflow,
    resolve_workspace_lesson_path,
    save_slide_edit_workflow,
)

CLI_PATTERNS = ("vlp ", "python -m", "pytest ", "git ", "pip install", "npm ", "curl ")


def _assert_no_cli_commands(obj: Any) -> None:
    text = json.dumps(obj, ensure_ascii=False).lower()
    for pat in CLI_PATTERNS:
        assert pat not in text, f"Unexpected CLI token {pat!r} in response"


def _legacy_lesson() -> dict[str, Any]:
    return {
        "lesson_id": "msce-c4-math-ep01",
        "title": "अपूर्णांक ओळख",
        "exam": "msce-scholarship",
        "class_level": "class-4",
        "subject": "mathematics",
        "medium": "marathi",
        "theme": "chai_hybrid",
        "slides": [
            {
                "slide_id": "s1", "content_id": "s1",
                "kind": "hook",
                "title": "अपूर्णांक म्हणजे काय?",
                "on_screen_text": "भाकरीचे समान तुकडे करून आपण अपूर्णांक सहज समजू शकतो.",
                "say": ["नमस्कार विद्यार्थी मित्रांनो, [pause] आज आपण अपूर्णांक... शिकूया."],
            },
            {
                "slide_id": "s2", "content_id": "s2",
                "kind": "text",
                "heading": "अंश आणि छेद",
                "body": "वरचा अंक अंश असतो। खालचा अंक छेद असतो। दोन्ही मिळून अपूर्णांक बनतो।",
                "bullets": [
                    "अपूर्णांकामध्ये वर लिहिलेला अंक अंश असतो आणि तो निवडलेले समान भाग दाखवतो हे नेहमी लक्षात ठेवा",
                    "खालचा अंक छेद असतो.",
                ],
                "say": ["अंश आणि छेद समजून घ्या."],
                "source_mode": "textbook",
                "textbook_source": "Balbharati Class 4 Mathematics",
                "page_ref": "42",
                "mapped_crop": "crop-p42-fig1",
                "crop_blocked": True,
                "s10_02_review_status": "unverified",
                "crop": {"id": "crop-p42-fig1", "verified": False, "review_status": "unverified"},
            },
            {
                "slide_id": "s3", "content_id": "s3",
                "kind": "mcq",
                "title": "सराव प्रश्न",
                "question": "१/२ मध्ये छेद कोणता आहे?",
                "options": ["१", "२", "३", "४"],
                "correct_answer": 2,
                "rationale": "खालचा अंक २ हा छेद आहे.",
                "say": ["उत्तर निवडा."],
                "practice_pause_ms": 4000,
            },
            {
                "slide_id": "s4", "content_id": "s4",
                "kind": "custom_animation_legacy",
                "title": "असमर्थित स्लाईड",
            },
        ],
    }


def _v2_beats_lesson() -> dict[str, Any]:
    return {
        "lesson_id": "jnvst-c5-iq-ep01",
        "title": "संख्या मालिका",
        "exam": "jnvst",
        "class_level": "class-5",
        "subject": "iq",
        "medium": "marathi",
        "textbook_required": False,
        "source_mode": "textbookless_iq",
        "theme": "chai_hybrid",
        "beats": [
            {
                "beat_id": "b1",
                "stage": "hook",
                "title": "मालिका ओळखा",
                "body": "संख्या मालिकेतील पुढचा अंक शोधण्याची सोपी पद्धत.",
                "narration": "चला संख्या मालिका पाहूया.",
            },
            {
                "beat_id": "b2",
                "stage": "concept",
                "title": "फरक तपासणे",
                "body": "दोन संख्यांमधील फरक सतत समान राहतो का ते पहा.",
                "bullets": ["पहिला फरक काढा", "पुढचा फरक तपासा"],
                "narration": "प्रत्येक पायरीवर फरक मोजा.",
            },
            {
                "beat_id": "b3",
                "stage": "practice",
                "title": "सराव",
                "question": "२, ४, ६, ? पुढची संख्या कोणती?",
                "options": ["७", "८", "९", "१०"],
                "correct_answer": 2,
                "rationale": "दर वेळी २ मिळवले आहेत.",
                "narration": "थोडा विचार करा.",
                "practice_pause_ms": 5000,
            },
        ],
    }


@pytest.fixture
def live_dashboard(project):
    content_dir = project.root / "content" / "lessons"
    content_dir.mkdir(parents=True, exist_ok=True)
    legacy_path = content_dir / "msce-c4-math-ep01.json"
    legacy_path.write_text(json.dumps(_legacy_lesson(), ensure_ascii=False, indent=2), encoding="utf-8")
    iq_path = content_dir / "jnvst-c5-iq-ep01.json"
    iq_path.write_text(json.dumps(_v2_beats_lesson(), ensure_ascii=False, indent=2), encoding="utf-8")

    na_lesson = {
        "lesson_id": "aissee-c6-na-ep01",
        "title": "Out-of-scope practical",
        "exam": "aissee",
        "class_level": "class-6",
        "subject": "practical",
        "coverage_status": "NOT_APPLICABLE",
        "coverage_reason": "Not applicable to this exam track.",
        "slides": [{"content_id": "p1", "kind": "hook", "title": "Intro", "say": ["Hi"]}],
    }
    (content_dir / "aissee-c6-na-ep01.json").write_text(
        json.dumps(na_lesson, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    # Fetch CSRF token from /ui/index.html
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/ui/")
    resp = conn.getresponse()
    html = resp.read().decode("utf-8")
    conn.close()
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match is not None, "Could not locate CSRF token in /ui/index.html"
    csrf_token = match.group(1)

    try:
        yield {
            "project": project,
            "port": port,
            "token": csrf_token,
            "legacy_rel": "content/lessons/msce-c4-math-ep01.json",
            "iq_rel": "content/lessons/jnvst-c5-iq-ep01.json",
            "legacy_path": legacy_path,
            "iq_path": iq_path,
        }
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def _http_get_json(port: int, path: str) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read().decode("utf-8")
    conn.close()
    return resp.status, json.loads(body)


def _http_post_json(
    port: int,
    path: str,
    payload: dict[str, Any],
    token: str | None,
    *,
    origin: str | None = None,
) -> tuple[int, dict[str, Any]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {
        "Content-Type": "application/json",
        "Origin": origin if origin is not None else f"http://127.0.0.1:{port}",
    }
    if token is not None:
        headers["X-VLP-Token"] = token
    conn.request("POST", path, body=json.dumps(payload).encode("utf-8"), headers=headers)
    resp = conn.getresponse()
    body = resp.read().decode("utf-8")
    conn.close()
    return resp.status, json.loads(body)


# ---------------------------------------------------------------------------
# 1. Loading & Inspection (Legacy + V2 Beats + Read-Only + Human Gates)
# ---------------------------------------------------------------------------


def test_load_legacy_lesson_editor_payload_and_human_gates(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson_path.write_text(json.dumps(_legacy_lesson(), ensure_ascii=False), encoding="utf-8")

    payload = load_lesson_editor_payload(
        lesson_path,
        planner_context={"exam": "msce-scholarship", "series_id": "msce-c4", "return_view": "planner"},
    )
    assert payload["lesson_id"] == "msce-c4-math-ep01"
    assert payload["theme"] == "chai_hybrid"
    assert payload["approve_enabled"] is False
    assert payload["signoff_enabled"] is False
    assert payload["upload_enabled"] is False
    assert payload["slide_count"] == 4
    assert payload["slides"][3]["read_only"] is True
    assert payload["slides"][3]["editable"] is False
    assert payload["slides"][3]["quick_actions"] == []
    assert payload["slides"][1]["evidence"]["read_only"] is True
    assert payload["slides"][1]["evidence"]["approval_actions_enabled"] is False
    assert payload["slides"][1]["evidence"]["s10_02_verified"] is False
    assert payload["storyboard"]["planner_context"]["return_view"] == "planner"
    assert payload["storyboard"]["approve_enabled"] is False
    assert payload["edit_ledger"]["requires_fresh_qa"] is False
    _assert_no_cli_commands(payload)


def test_load_v2_beats_lesson_editor_payload(tmp_path: Path) -> None:
    lesson_path = tmp_path / "iq01.json"
    lesson_path.write_text(json.dumps(_v2_beats_lesson(), ensure_ascii=False), encoding="utf-8")

    payload = load_lesson_editor_payload(lesson_path)
    assert payload["lesson_id"] == "jnvst-c5-iq-ep01"
    assert payload["slide_count"] == 3
    assert all(slide["editable"] for slide in payload["slides"])
    assert payload["storyboard"]["slide_count"] == 3
    assert payload["approve_enabled"] is False
    _assert_no_cli_commands(payload)


@pytest.mark.parametrize("container", ["slides", "beats", "chunks", "scenes"])
def test_editor_targets_second_slide_and_rechecks_repairs(tmp_path: Path, container: str) -> None:
    path = tmp_path / "lesson.json"
    second = {"slide_id": "second", "kind": "concept", "explanation": "MISSING"}
    items = [{"id": "first", "kind": "hook"}, second]
    lesson = {"lesson_id": "probe", container: [{"slide": s} for s in items] if container == "chunks" else items}
    path.write_text(json.dumps(lesson), encoding="utf-8")
    payload = load_lesson_editor_payload(path)
    report = payload["diagnostics"]
    assert report["status"] == "blocked"
    assert report["items"][0]["slide_id"] == payload["slides"][1]["slide_id"] == "second"
    assert json.loads(path.read_text(encoding="utf-8")) == lesson
    second["explanation"] = "Each value increases by two."
    path.write_text(json.dumps(lesson), encoding="utf-8")
    assert load_lesson_editor_payload(path)["diagnostics"]["status"] == "ready"


def test_editor_payload_exposes_shared_quality_diagnostics(tmp_path: Path) -> None:
    lesson_path = tmp_path / "incomplete.json"
    lesson_path.write_text(json.dumps({
        "lesson_id": "msce-c4-marathi-ep01",
        "title": "संवाद आकलन",
        "meta": {"lesson_mode": "syllabus_concept", "concept_family": "comprehension_dialogue"},
        "slides": [{"id": "hook", "kind": "hook", "title": "ओळख", "say": ["सुरुवात"]}],
    }, ensure_ascii=False), encoding="utf-8")

    payload = load_lesson_editor_payload(lesson_path)

    assert payload["diagnostics"]["status"] == "blocked"
    assert payload["diagnostics"]["blocking_count"] >= 1
    assert any(item["code"] == "missing_required_stage" for item in payload["diagnostics"]["items"])
    assert any(item["code"] == "missing_source_passage" for item in payload["diagnostics"]["items"])


def test_http_get_editor_lesson_by_path_and_by_lesson_id(live_dashboard) -> None:
    port = live_dashboard["port"]
    code1, data1 = _http_get_json(
        port,
        "/api/v2/editor/lesson?" + urlencode({"path": live_dashboard["legacy_rel"], "series": "msce-c4"}),
    )
    assert code1 == 200
    assert data1["lesson_id"] == "msce-c4-math-ep01"
    assert data1["storyboard"]["planner_context"]["series_id"] == "msce-c4"
    assert data1["approve_enabled"] is False

    code2, data2 = _http_get_json(
        port,
        "/api/v2/editor/lesson?" + urlencode({"lesson_id": "jnvst-c5-iq-ep01"}),
    )
    assert code2 == 200
    assert data2["lesson_id"] == "jnvst-c5-iq-ep01"
    assert data2["slide_count"] == 3
    _assert_no_cli_commands(data2)


# ---------------------------------------------------------------------------
# 2. Guarded Slide Edit Workflow + Dirty Chunk Diff + Persistence + No-Op
# ---------------------------------------------------------------------------


def test_save_slide_edit_workflow_dirties_only_edited_chunk_and_persists_ledger(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    rev = compute_lesson_revision(lesson)

    res = save_slide_edit_workflow(
        lesson_path,
        "s1",
        {"title": "अपूर्णांकाची सोपी ओळख"},
        rev,
    )
    assert res["ok"] is True
    assert res["no_op"] is False
    assert res["changed_fields"] == ["title"]
    assert len(res["dirty_chunk_ids"]) == 1
    assert len(res["unchanged_chunk_ids"]) == 3
    assert res["restitch_plan"]["restitch_required"] is True
    assert res["approval_invalidated"] is True
    assert res["signoff_invalidated"] is True
    assert res["requires_fresh_qa"] is True
    assert res["manual_edit_count"] == 1
    assert res["approve_enabled"] is False
    assert res["signoff_enabled"] is False

    # Atomic JSON save verified on disk
    reloaded = json.loads(lesson_path.read_text(encoding="utf-8"))
    assert reloaded["slides"][0]["title"] == "अपूर्णांकाची सोपी ओळख"
    assert reloaded["slides"][1]["heading"] == "अंश आणि छेद"

    # E3 EditLedger persisted
    ledger_path = default_ledger_path(lesson_path)
    assert ledger_path.is_file()
    ledger = EditLedger.load_json(ledger_path)
    assert ledger.requires_fresh_qa is True
    assert "s1" in ledger.edits
    _assert_no_cli_commands(res)


def test_save_slide_edit_noop_does_not_dirty_chunks_or_invalidate_approval(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    rev = compute_lesson_revision(lesson)

    res = save_slide_edit_workflow(
        lesson_path,
        "s1",
        {"title": lesson["slides"][0]["title"]},
        rev,
    )
    assert res["ok"] is True
    assert res["no_op"] is True
    assert res["dirty_chunk_ids"] == []
    assert res["approval_invalidated"] is False
    assert res["signoff_invalidated"] is False
    assert res["requires_fresh_qa"] is False
    assert not default_ledger_path(lesson_path).exists()
    _assert_no_cli_commands(res)


def test_http_post_slide_edit_success_and_stale_revision_409(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["legacy_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    rev1 = loaded["lesson_revision"]

    code, res = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {
            "path": rel,
            "slide_id": "s1",
            "patch": {"title": "नवीन शीर्षक"},
            "expected_revision": rev1,
        },
        token,
    )
    assert code == 200
    assert res["no_op"] is False
    assert len(res["dirty_chunk_ids"]) == 1
    assert res["approval_invalidated"] is True
    assert res["approve_enabled"] is False

    # Reusing stale rev1 must return HTTP 409
    code_stale, err_stale = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {
            "path": rel,
            "slide_id": "s1",
            "patch": {"title": "आणखी बदल"},
            "expected_revision": rev1,
        },
        token,
    )
    assert code_stale == 409
    assert "error" in err_stale
    _assert_no_cli_commands(err_stale)


def test_http_post_slide_edit_lock_owner_conflict_returns_409(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["iq_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    code, err = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {
            "path": rel,
            "slide_id": "b1",
            "patch": {"title": "बदल"},
            "expected_revision": loaded["lesson_revision"],
            "lock_owner": "tab-a",
            "current_lock_owner": "tab-b",
        },
        token,
    )
    assert code == 409
    assert "error" in err
    _assert_no_cli_commands(err)


# ---------------------------------------------------------------------------
# 3. Guardrails: Protected Fields, Structural Changes, Read-Only, Path Traversal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_patch",
    [
        {"review_status": "verified"},
        {"approval_status": "approved"},
        {"signoff_status": "signed_off"},
        {"provenance_digest": "fake"},
        {"mapped_crop": "other-crop"},
        {"insert": {"kind": "hook"}},
        {"delete": True},
        {"reorder": [2, 1, 0]},
        {"slides": []},
    ],
)
def test_http_post_slide_edit_rejects_protected_and_structural_patches(live_dashboard, bad_patch) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["legacy_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    code, err = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {
            "path": rel,
            "slide_id": "s1",
            "patch": bad_patch,
            "expected_revision": loaded["lesson_revision"],
        },
        token,
    )
    assert code == 400
    assert "error" in err
    _assert_no_cli_commands(err)


def test_http_post_slide_edit_rejects_readonly_slide_and_missing_slide(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["legacy_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    rev = loaded["lesson_revision"]

    code_ro, err_ro = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {"path": rel, "slide_id": "s4", "patch": {"title": "Try"}, "expected_revision": rev},
        token,
    )
    assert code_ro == 400
    assert "read-only" in err_ro["error"].lower()

    code_404, err_404 = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {"path": rel, "slide_id": "does-not-exist", "patch": {"title": "Try"}, "expected_revision": rev},
        token,
    )
    assert code_404 == 404
    assert "error" in err_404


@pytest.mark.parametrize(
    "bad_path,expected_status",
    [
        ("../outside.json", 403),
        ("/etc/passwd", 403),
        ("content/series/example.yaml", 400),
        ("content/lessons/missing.json", 404),
    ],
)
def test_http_get_editor_lesson_rejects_path_traversal_and_invalid_paths(live_dashboard, bad_path, expected_status) -> None:
    port = live_dashboard["port"]
    code, err = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": bad_path}))
    assert code == expected_status
    assert "error" in err
    _assert_no_cli_commands(err)


def test_resolve_workspace_lesson_path_blocks_symlink_escape(tmp_path: Path) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "secret.json"
    outside.write_text("{}", encoding="utf-8")
    link = ws / "escape.json"
    try:
        link.symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows symlink privilege unavailable")
        raise

    with pytest.raises(WorkflowPathError) as exc_info:
        resolve_workspace_lesson_path(ws, path="escape.json")
    assert exc_info.value.status == 403


def test_http_post_requires_csrf_token_and_local_origin(live_dashboard) -> None:
    port = live_dashboard["port"]
    rel = live_dashboard["legacy_rel"]

    code_no_tok, _ = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {"path": rel, "slide_id": "s1", "patch": {"title": "X"}, "expected_revision": "abc"},
        token=None,
    )
    assert code_no_tok == 403

    code_bad_origin, _ = _http_post_json(
        port,
        "/api/v2/editor/slide/edit",
        {"path": rel, "slide_id": "s1", "patch": {"title": "X"}, "expected_revision": "abc"},
        token=live_dashboard["token"],
        origin="http://evil.example.com",
    )
    assert code_bad_origin == 403


# ---------------------------------------------------------------------------
# 4. Quick Actions End-to-End (E2 -> E1 -> E3 Persistence)
# ---------------------------------------------------------------------------


def test_quick_action_shorten_on_screen_text_end_to_end(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["legacy_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    rev = loaded["lesson_revision"]

    code, res = _http_post_json(
        port,
        "/api/v2/editor/slide/quick-action",
        {
            "path": rel,
            "slide_id": "s2",
            "action_id": "shorten_on_screen_text",
            "expected_revision": rev,
            "payload": {"max_bullet_chars": 40},
        },
        token,
    )
    assert code == 200
    assert res["no_op"] is False
    assert "bullets" in res["changed_fields"]
    assert len(res["dirty_chunk_ids"]) == 1
    assert res["approval_invalidated"] is True
    assert res["requires_fresh_qa"] is True
    assert res["manual_edit_count"] == 1
    assert res["approve_enabled"] is False
    _assert_no_cli_commands(res)


def test_quick_action_switch_constrained_layout_valid_and_invalid(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["iq_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    rev = loaded["lesson_revision"]

    # Unapproved layout rejected with 400
    code_bad, err_bad = _http_post_json(
        port,
        "/api/v2/editor/slide/quick-action",
        {
            "path": rel,
            "slide_id": "b2",
            "action_id": "switch_constrained_layout",
            "expected_revision": rev,
            "payload": {"layout_family": "not_an_approved_layout"},
        },
        token,
    )
    assert code_bad == 400
    assert "error" in err_bad

    # Approved layout succeeds and dirties only b2
    code_ok, res_ok = _http_post_json(
        port,
        "/api/v2/editor/slide/quick-action",
        {
            "path": rel,
            "slide_id": "b2",
            "action_id": "switch_constrained_layout",
            "expected_revision": rev,
            "payload": {"layout_family": "worked_example_steps"},
        },
        token,
    )
    assert code_ok == 200
    assert res_ok["no_op"] is False
    assert res_ok["changed_fields"] == ["layout_family"]
    assert len(res_ok["dirty_chunk_ids"]) == 1
    assert len(res_ok["unchanged_chunk_ids"]) == 2
    _assert_no_cli_commands(res_ok)


def test_quick_action_request_original_diagram_never_auto_approves_crop(live_dashboard) -> None:
    port = live_dashboard["port"]
    token = live_dashboard["token"]
    rel = live_dashboard["legacy_rel"]

    _, loaded = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    rev = loaded["lesson_revision"]

    code, res = _http_post_json(
        port,
        "/api/v2/editor/slide/quick-action",
        {
            "path": rel,
            "slide_id": "s2",
            "action_id": "request_original_diagram_for_blocked_crop",
            "expected_revision": rev,
            "payload": {"diagram_kind": "fraction_bar"},
        },
        token,
    )
    assert code == 200
    assert res["no_op"] is False
    assert set(res["changed_fields"]) == {"visual_mode", "diagram_request"}
    assert len(res["dirty_chunk_ids"]) == 1
    assert res["approval_invalidated"] is True
    assert res["approve_enabled"] is False
    assert res["signoff_enabled"] is False

    # Reload from disk & API: crop is STILL unverified, diagram_request is persisted
    reloaded_disk = json.loads(live_dashboard["legacy_path"].read_text(encoding="utf-8"))
    s2 = reloaded_disk["slides"][1]
    assert s2["visual_mode"] == "original_diagram_requested"
    assert s2["diagram_request"]["diagram_kind"] == "fraction_bar"
    assert s2["diagram_request"]["human_review_required"] is True
    assert s2["s10_02_review_status"] == "unverified"
    assert s2["crop"]["verified"] is False

    _, reloaded_api = _http_get_json(port, "/api/v2/editor/lesson?" + urlencode({"path": rel}))
    assert reloaded_api["slides"][1]["evidence"]["s10_02_verified"] is False
    assert reloaded_api["slides"][1]["evidence"]["approval_actions_enabled"] is False
    assert reloaded_api["edit_ledger"]["requires_fresh_qa"] is True
    _assert_no_cli_commands(res)


def test_quick_action_split_bullets_and_tighten_narration_and_toggle_pause(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")

    # Tighten narration on s1 (has filler "um")
    rev1 = compute_lesson_revision(lesson)
    r1 = apply_quick_action_workflow(lesson_path, "s1", "tighten_narration_pace", rev1)
    assert r1["no_op"] is False
    assert "narration" in r1["changed_fields"]

    # Toggle practice pause on s3 (mcq)
    rev2 = r1["after_revision"]
    r2 = apply_quick_action_workflow(
        lesson_path, "s3", "toggle_practice_pause", rev2, payload={"enabled": True, "pause_sec": 6}
    )
    assert r2["no_op"] is False
    assert "practice_pause_ms" in r2["changed_fields"]
    reloaded = json.loads(lesson_path.read_text(encoding="utf-8"))
    assert reloaded["slides"][2]["practice_pause_ms"] == 6000

    # Split bullets on s2 when bullets has a multi-sentence Marathi string

    reloaded["slides"][1]["bullets"] = ["वरचा अंक अंश असतो। खालचा अंक छेद असतो।"]
    lesson_path.write_text(json.dumps(reloaded, ensure_ascii=False), encoding="utf-8")
    rev3 = compute_lesson_revision(reloaded)
    r3 = apply_quick_action_workflow(lesson_path, "s2", "split_bullet_points", rev3)
    assert r3["no_op"] is False
    assert "bullets" in r3["changed_fields"]
    reloaded_view = load_lesson_editor_payload(lesson_path)
    assert len(reloaded_view["slides"][1]["fields"]["bullets"]) == 2


def test_quick_action_stale_revision_and_readonly_errors(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    rev = compute_lesson_revision(lesson)

    with pytest.raises(SlideEditConflictError):
        apply_quick_action_workflow(lesson_path, "s1", "tighten_narration_pace", "stale-rev")

    with pytest.raises(SlideReadOnlyError):
        apply_quick_action_workflow(lesson_path, "s4", "shorten_on_screen_text", rev)


def test_direct_workflow_validation_and_structural_errors(tmp_path: Path) -> None:
    lesson_path = tmp_path / "ep01.json"
    lesson = _legacy_lesson()
    lesson_path.write_text(json.dumps(lesson, ensure_ascii=False), encoding="utf-8")
    rev = compute_lesson_revision(lesson)

    with pytest.raises(SlideStructuralChangeError):
        save_slide_edit_workflow(lesson_path, "s1", {"insert": {"kind": "hook"}}, rev)

    with pytest.raises(SlideFieldValidationError):
        save_slide_edit_workflow(lesson_path, "s1", {"approval_status": "approved"}, rev)


# ---------------------------------------------------------------------------
# 5. Upstream Regeneration & Cache Mismatch Recovery (E3 + E4)
# ---------------------------------------------------------------------------


def test_recover_lesson_cache_workflow_preserves_manual_edits_after_regeneration(tmp_path: Path) -> None:
    lesson_path = tmp_path / "iq01.json"
    original = _v2_beats_lesson()
    lesson_path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    rev0 = compute_lesson_revision(original)

    fps_before = compute_lesson_fingerprints(
        original, renderer_id="pillow_ffmpeg", voice_id="mr-v1", theme_id="chai_hybrid"
    )
    cached_state = {"fingerprints": {cid: fp.to_dict() for cid, fp in fps_before.items()}}

    saved = save_slide_edit_workflow(
        lesson_path,
        "b1",
        {"title": "हाताने सुधारलेले शीर्षक"},
        rev0,
        renderer_id="pillow_ffmpeg",
        voice_id="mr-v1",
        theme_id="chai_hybrid",
    )
    assert saved["no_op"] is False

    regenerated = copy.deepcopy(original)
    regenerated["beats"][1]["title"] = "सुधारित फरक तपासणे"
    lesson_path.write_text(json.dumps(regenerated, ensure_ascii=False), encoding="utf-8")

    plan = recover_lesson_cache_workflow(
        lesson_path,
        cached_state,
        renderer_id="pillow_ffmpeg",
        voice_id="mr-v1",
        theme_id="chai_hybrid",
    )
    assert "b1" in plan["preserved_manual_slide_ids"]
    assert plan["requires_fresh_qa"] is True
    assert plan["approval_invalidated"] is True
    assert plan["signoff_invalidated"] is True
    assert plan["approve_enabled"] is False
    assert len(plan["reused_chunk_ids"]) >= 1

    recovered_disk = json.loads(lesson_path.read_text(encoding="utf-8"))
    assert recovered_disk["beats"][0]["title"] == "हाताने सुधारलेले शीर्षक"
    assert recovered_disk["beats"][1]["title"] == "सुधारित फरक तपासणे"
    _assert_no_cli_commands(plan)


def test_reapply_manual_edits_direct_contract_with_ledger(tmp_path: Path) -> None:
    lesson_path = tmp_path / "iq01.json"
    original = _v2_beats_lesson()
    lesson_path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    rev0 = compute_lesson_revision(original)

    save_slide_edit_workflow(lesson_path, "b2", {"title": "कस्टम संकल्पना"}, rev0)
    ledger = EditLedger.load_json(default_ledger_path(lesson_path))

    reapplied, conflicts = reapply_manual_edits(copy.deepcopy(original), ledger)
    assert conflicts == []
    assert reapplied["beats"][1]["title"] == "कस्टम संकल्पना"


# ---------------------------------------------------------------------------
# 6. Curriculum Coverage Workspace (GET /api/v2/coverage + Honest Denominators)
# ---------------------------------------------------------------------------


def test_http_get_coverage_honest_denominators_and_filters(live_dashboard) -> None:
    port = live_dashboard["port"]

    code, data = _http_get_json(port, "/api/v2/coverage")
    assert code == 200
    assert data["theme"] == "chai_hybrid"
    assert data["approve_enabled"] is False
    assert data["signoff_enabled"] is False
    assert data["upload_enabled"] is False

    overall = data["overall_summary"]
    assert overall["total_items"] >= 3
    assert overall["blocked_count"] == 1
    assert overall["not_applicable_count"] == 1
    assert overall["applicable_total"] == overall["ready_count"] + overall["blocked_count"]
    assert overall["applicable_total"] == overall["total_items"] - overall["not_applicable_count"]
    assert overall["textbookless_iq_count"] == 1
    _assert_no_cli_commands(data)

    code_b, data_b = _http_get_json(port, "/api/v2/coverage?" + urlencode({"status": "BLOCKED"}))
    assert code_b == 200
    assert len(data_b["items"]) == 1
    assert data_b["items"][0]["lesson_id"] == "msce-c4-math-ep01"

    code_q, data_q = _http_get_json(port, "/api/v2/coverage?" + urlencode({"query": "संख्या मालिका"}))
    assert code_q == 200
    assert len(data_q["items"]) == 1
    assert data_q["items"][0]["source_mode"] == "textbookless_iq"

    code_p, data_p = _http_get_json(port, "/api/v2/coverage?" + urlencode({"page": "1", "page_size": "2"}))
    assert code_p == 200
    assert len(data_p["items"]) == 2
    assert data_p["pagination"]["has_next"] is True

    code_err, err = _http_get_json(port, "/api/v2/coverage?" + urlencode({"page": "0"}))
    assert code_err == 400
    assert "error" in err
    _assert_no_cli_commands(err)


def test_get_coverage_workspace_payload_reads_manifest_and_preserves_not_applicable(tmp_path: Path) -> None:
    manifest = tmp_path / "output" / "coverage_items.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "item_id": "m1",
                        "objective_id": "obj1",
                        "exam": "msce",
                        "class_level": "class-4",
                        "subject": "mathematics",
                        "topic": "Fractions",
                        "status": "READY",
                        "source_mode": "textbook_backed",
                    },
                    {
                        "item_id": "m2",
                        "objective_id": "obj2",
                        "exam": "msce",
                        "class_level": "class-4",
                        "subject": "iq",
                        "topic": "Mirror Image",
                        "status": "READY",
                        "source_mode": "textbookless_iq",
                        "textbook_required": False,
                    },
                    {
                        "item_id": "m3",
                        "objective_id": "obj3",
                        "exam": "msce",
                        "class_level": "class-4",
                        "subject": "science",
                        "topic": "Lab",
                        "status": "NOT_APPLICABLE",
                        "source_mode": "syllabus_only",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    payload = get_coverage_workspace_payload(tmp_path, exam="msce")
    assert payload["summary"]["total_items"] == 3
    assert payload["summary"]["applicable_total"] == 2
    assert payload["summary"]["readiness_percent"] == 100.0
    assert payload["summary"]["textbookless_iq_count"] == 1
    assert payload["approve_enabled"] is False
    _assert_no_cli_commands(payload)


# ---------------------------------------------------------------------------
# 7. Packaging / Zero New Third-Party Dependencies Guardrail
# ---------------------------------------------------------------------------


def test_sprint17_adds_zero_new_third_party_dependencies() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    sprint17_modules = [
        repo_root / "src/vlp/dashboard/slide_editor.py",
        repo_root / "src/vlp/dashboard/edit_persistence.py",
        repo_root / "src/vlp/dashboard/slide_quick_actions.py",
        repo_root / "src/vlp/dashboard/coverage_workspace.py",
        repo_root / "src/vlp/dashboard/sprint17_workflow.py",
    ]
    for mod in sprint17_modules:
        src = mod.read_text(encoding="utf-8").lower()
        forbidden_imports = (
            "import openai", "import anthropic", "import fastapi",
            "import flask", "import django", "import playwright", "import manim",
        )
        for forbidden in forbidden_imports:
            assert forbidden not in src, f"Forbidden dependency {forbidden!r} found in {mod.name}"


def test_concurrent_writers_share_one_revision(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "lesson.json"
    lesson = _legacy_lesson()
    path.write_text(json.dumps(lesson))
    revision = compute_lesson_revision(lesson)

    def change(title):
        try:
            save_slide_edit_workflow(path, "s1", {"title": title}, revision)
            return "saved"
        except SlideEditConflictError:
            return "conflict"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(change, ["First", "Second"])) == ["conflict", "saved"]


def test_ledger_failure_restores_lesson(tmp_path, monkeypatch):
    path = tmp_path / "lesson.json"
    lesson = _legacy_lesson()
    path.write_text(json.dumps(lesson))

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(EditLedger, "save_json", fail)
    with pytest.raises(OSError, match="disk full"):
        save_slide_edit_workflow(path, "s1", {"title": "Changed"}, compute_lesson_revision(lesson))
    assert json.loads(path.read_text(encoding="utf8")) == lesson
