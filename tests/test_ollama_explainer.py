"""Tests for local Ollama drafting of missing teacher explanations (HTTP mocked)."""

from __future__ import annotations

import copy
import io
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from test_m1_prep_workspace import _make_project
from vlp.ai import ollama_explainer
from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.lessons.lesson_prep import prepared_objective_path


def _lesson() -> dict[str, Any]:
    return {
        "episode_id": "st-2-2",
        "template": {
            "id": "st-2-2",
            "concept": {"heading": "विरुद्धार्थी शब्द", "points": ["उलट अर्थ"], "explanation": "MISSING"},
            "examples": {"heading": "उदाहरणे", "items": ["दिवस - रात्र"], "explanation": "शिक्षकांचे स्पष्टीकरण."},
            "common_mistake": {"heading": "सामान्य चूक", "points": [], "explanation": ""},
            "mcqs": [
                {
                    "q": "'दिवस' या शब्दाचा विरुद्धार्थी शब्द कोणता?",
                    "options": ["सकाळ", "रात्र", "दुपार", "संध्याकाळ"],
                    "answer": 2,
                    "method": "MISSING",
                    "why_right": "MISSING",
                    "why_wrong": {"1": "MISSING", "3": "शिक्षकांनी लिहिलेले कारण.", "4": ""},
                }
            ],
        },
        "field_statuses": {},
    }


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def _mock_http(monkeypatch: pytest.MonkeyPatch, *, tags: Any = None, generate: Any = None, error: Exception | None = None,
               calls: list[dict[str, Any]] | None = None) -> None:
    class _Opener:
        def open(self, req: Any, timeout: float = 0) -> _Resp:
            if calls is not None:
                calls.append({"url": req.full_url, "timeout": timeout,
                              "body": json.loads(req.data.decode()) if req.data else None})
            if error is not None:
                raise error
            payload = tags if req.full_url.endswith("/api/tags") else generate
            return _Resp(json.dumps(payload).encode())

    monkeypatch.setattr(ollama_explainer, "build_opener", lambda *a, **k: _Opener())


def _gen(obj: Any) -> dict[str, Any]:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
    return {"response": text, "done": True}


FULL_REPLY = {
    "concept.explanation": "विरुद्धार्थी शब्द म्हणजे उलट अर्थाचा शब्द.",
    "common_mistake.explanation": "समानार्थी शब्दाला विरुद्धार्थी समजणे ही चूक आहे.",
    "mcqs.0.method": "शब्दाचा अर्थ पहा आणि उलट अर्थ शोधणाऱ्या शब्दाचा पर्याय निवडा.",
    "mcqs.0.why_right": "'रात्र' हा 'दिवस' चा उलट अर्थ आहे.",
    "mcqs.0.why_wrong.1": "'सकाळ' हा दिवसाचा एक भाग आहे, उलट अर्थ नाही.",
    "mcqs.0.why_wrong.4": "'संध्याकाळ' ही दिवस संपण्याची वेळ आहे.",
    "examples.explanation": "ही जागा भरू नये.",
    "mcqs.0.why_wrong.3": "ही जागा भरू नये.",
}


def test_status_reachable_with_models(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    _mock_http(monkeypatch, tags={"models": [{"name": "llama3.2:3b"}, {"name": "qwen2.5:7b"}]}, calls=calls)
    status = ollama_explainer.check_ollama_status("http://127.0.0.1:11434")
    assert status["available"] is True
    assert status["models"] == ["llama3.2:3b", "qwen2.5:7b"]
    assert status["recommended_model"] == "qwen2.5:7b"
    assert status["error"] is None
    assert calls[0]["timeout"] <= 3


def test_status_unreachable_or_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    for err in (urllib.error.URLError("refused"), TimeoutError("slow")):
        _mock_http(monkeypatch, error=err)
        status = ollama_explainer.check_ollama_status()
        assert status["available"] is False
        assert status["models"] == []
        assert "not running" in status["error"]


def test_status_rejects_non_local_address() -> None:
    status = ollama_explainer.check_ollama_status("http://example.com:11434")
    assert status["available"] is False
    assert "local" in status["error"]


def test_host_env_without_scheme(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:11434")
    assert ollama_explainer.resolve_base_url() == "http://127.0.0.1:11434"


def test_only_missing_fields_filled_and_human_text_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    _mock_http(monkeypatch, generate=_gen(FULL_REPLY), calls=calls)
    lesson = _lesson()
    before = copy.deepcopy(lesson)
    out = ollama_explainer.draft_missing_explanations(lesson, model="qwen2.5:7b", language="mr")
    assert lesson == before  # input not mutated
    tpl = out["lesson"]["template"]
    orig = before["template"]
    assert out["filled_count"] == 6
    assert tpl["concept"]["explanation"] == FULL_REPLY["concept.explanation"]
    assert tpl["common_mistake"]["explanation"] == FULL_REPLY["common_mistake.explanation"]
    mcq = tpl["mcqs"][0]
    assert mcq["method"] == FULL_REPLY["mcqs.0.method"]
    assert mcq["why_right"] == FULL_REPLY["mcqs.0.why_right"]
    assert mcq["why_wrong"]["1"] == FULL_REPLY["mcqs.0.why_wrong.1"]
    assert mcq["why_wrong"]["4"] == FULL_REPLY["mcqs.0.why_wrong.4"]
    # human text preserved byte-for-byte
    assert tpl["examples"]["explanation"] == orig["examples"]["explanation"]
    assert mcq["why_wrong"]["3"] == orig["mcqs"][0]["why_wrong"]["3"]
    assert mcq["answer"] == 2 and mcq["options"] == orig["mcqs"][0]["options"]
    assert out["remaining_missing"] == 2  # common_mistake.points and revision_tip not in mock FULL_REPLY
    meta = out["lesson"]["meta"]["ollama_drafted"]
    assert meta["model"] == "qwen2.5:7b" and meta["filled_count"] == 6
    prompt = calls[0]["body"]["prompt"]
    assert "Marathi" in prompt
    assert calls[0]["body"]["format"] == "json"


def test_fenced_and_nested_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    nested = {"mcqs": [{"index": 0, "method": "पद्धत", "why_wrong": {"1": "चूक कारण"}}],
              "concept": {"explanation": "संकल्पना"}}
    fenced = "Here you go:\n\x60\x60\x60json\n" + json.dumps(nested, ensure_ascii=False) + "\n\x60\x60\x60"
    _mock_http(monkeypatch, generate=_gen(fenced))
    out = ollama_explainer.draft_missing_explanations(_lesson(), model="m", language="mr")
    tpl = out["lesson"]["template"]
    assert tpl["concept"]["explanation"] == "संकल्पना"
    assert tpl["mcqs"][0]["method"] == "पद्धत"
    assert tpl["mcqs"][0]["why_wrong"]["1"] == "चूक कारण"
    assert out["filled_count"] == 3
    assert out["remaining_missing"] == 5  # includes common_mistake.points and revision_tip


@pytest.mark.parametrize("bad", ["not json at all", "[1, 2", "", "{\"concept.explanation\": 5}"])
def test_malformed_reply_does_not_corrupt(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    _mock_http(monkeypatch, generate=_gen(bad))
    lesson = _lesson()
    out = ollama_explainer.draft_missing_explanations(lesson, model="m", language="mr")
    assert out["filled_count"] == 0
    assert out["lesson"] == lesson
    assert out["warnings"]


def test_generate_failure_is_graceful(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_http(monkeypatch, error=TimeoutError("slow"))
    lesson = _lesson()
    out = ollama_explainer.draft_missing_explanations(lesson, model="m")
    assert out["ok"] is False and out["lesson"] == lesson


def test_unverified_answer_skips_why_fields() -> None:
    lesson = _lesson()
    lesson["template"]["mcqs"][0]["answer"] = "MISSING"
    fields = {s["field"] for s in ollama_explainer.find_missing_explanations(lesson)}
    assert "mcqs.0.method" in fields
    assert not any("why_" in f for f in fields)


def _prepare(project: Project) -> tuple[Any, Path]:
    series = project.series("class4-marathi")
    from vlp.lessons import lesson_prep

    lesson_prep.prepare_objective(series, "st-2-2")
    path = prepared_objective_path(series, "st-2-2")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["template"]["concept"]["explanation"] = "MISSING"
    record["template"]["common_mistake"]["explanation"] = "MISSING"
    record["template"]["mcqs"] = copy.deepcopy(_lesson()["template"]["mcqs"])
    for key in list(record.get("field_statuses") or {}):
        if key.endswith("explanation") or ".method" in key or "why_" in key:
            record["field_statuses"][key] = "MISSING"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return series, path


def _serve(project: Project) -> tuple[Any, str, str]:
    server = create_server(project, "", 0, ZoneInfo("Asia/Kolkata"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    with urllib.request.urlopen(base + "/ui/index.html", timeout=5) as resp:
        html = resp.read().decode("utf-8")
    csrf = html.split('name="csrf-token" content="', 1)[1].split('"', 1)[0]
    return server, base, csrf


def _req(base: str, csrf: str, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "Origin": base, "X-VLP-Token": csrf} if body is not None else {}
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_dashboard_status_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    server, base, csrf = _serve(project)
    try:
        _mock_http(monkeypatch, tags={"models": [{"name": "gemma3:4b"}]})
        code, status = _req(base, csrf, "GET", "/api/ollama/status")
        assert code == 200 and status["available"] is True and status["recommended_model"] == "gemma3:4b"
        _mock_http(monkeypatch, error=urllib.error.URLError("refused"))
        code, status = _req(base, csrf, "GET", "/api/ollama/status")
        assert code == 200 and status["available"] is False and status["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_fill_endpoint_fills_backs_up_and_marks_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    series, path = _prepare(project)
    server, base, csrf = _serve(project)
    try:
        _mock_http(monkeypatch, tags={"models": [{"name": "qwen2.5:7b"}]}, generate=_gen(FULL_REPLY))
        before = json.loads(path.read_text(encoding="utf-8"))
        code, res = _req(base, csrf, "POST", "/api/v2/prep/ollama-fill",
                         {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 200, res
        assert res["filled_count"] >= 4
        assert res["approve_enabled"] is False and res["signoff_enabled"] is False
        after = json.loads(path.read_text(encoding="utf-8"))
        assert after["template"]["concept"]["explanation"] == FULL_REPLY["concept.explanation"]
        assert after["template"]["mcqs"][0]["why_wrong"]["3"] == before["template"]["mcqs"][0]["why_wrong"]["3"]
        assert after["field_statuses"]["concept.explanation"] == "NEEDS_REVIEW"
        assert after["meta"]["ollama_drafted"]["model"] == "qwen2.5:7b"
        assert res["ollama_drafted"]["filled_count"] == res["filled_count"]
        backup = res["ollama"]["backup"]
        assert backup["backed_up"] is True and "prepared.json" in backup["files"]
        rev = series.episode_dir("st-2-2") / "revisions" / backup["revision_id"] / "prepared.json"
        assert json.loads(rev.read_text(encoding="utf-8")) == before

        # Drafted fields still need teacher review, so the video stays blocked.
        assert res["render_eligible"] is False

        # Teacher edits afterwards are kept by a second Ollama run.
        code, _ = _req(base, csrf, "POST", "/api/v2/prep/edits",
                       {"series": "class4-marathi", "episode": "st-2-2",
                        "edits": {"concept.explanation": "माझे स्वतःचे स्पष्टीकरण"}})
        assert code == 200
        code, _res2 = _req(base, csrf, "POST", "/api/v2/prep/ollama-fill",
                          {"series": "class4-marathi", "episode": "st-2-2", "model": "qwen2.5:7b"})
        assert code == 200
        final = json.loads(path.read_text(encoding="utf-8"))
        assert final["template"]["concept"]["explanation"] == "माझे स्वतःचे स्पष्टीकरण"
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_fill_when_ollama_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _make_project(tmp_path)
    _, path = _prepare(project)
    before = path.read_bytes()
    server, base, csrf = _serve(project)
    try:
        _mock_http(monkeypatch, error=urllib.error.URLError("refused"))
        code, res = _req(base, csrf, "POST", "/api/v2/prep/ollama-fill",
                         {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 503
        assert "not running" in res["error"]
        assert path.read_bytes() == before
        code, _ = _req(base, csrf, "GET", "/api/v2/prep/objective?series=class4-marathi&episode=st-2-2")
        assert code == 200
    finally:
        server.shutdown()


def test_recommend_model_skips_coder_and_catalog_marks_installed() -> None:
    from vlp.ai.ollama_explainer import list_model_catalog, recommend_model

    assert recommend_model(["qwen2.5-coder:14b", "gemma3:12b"]) == "gemma3:12b"
    assert recommend_model(["qwen2.5-coder:14b", "llama3.2:1b"]) == "llama3.2:1b"
    assert recommend_model(["qwen2.5-coder:14b"]) == "qwen2.5-coder:14b"

    catalog = list_model_catalog(["gemma3:4b", "qwen2.5-coder:14b"])
    by_name = {item["name"]: item for item in catalog}
    assert by_name["gemma3:4b"]["installed"] is True
    assert by_name["gemma3:12b"]["installed"] is False
    assert by_name["qwen2.5-coder:14b"]["recommended"] is False


def test_pull_endpoint_requires_consent_and_allowlist(tmp_path: Path) -> None:
    from vlp.ai.ollama_explainer import pull_ollama_model

    rejected = pull_ollama_model("random-unvetted:latest")
    assert rejected["ok"] is False
    assert rejected["status"] == "rejected"

    project = _make_project(tmp_path)
    server, base, csrf = _serve(project)
    try:
        code, res = _req(base, csrf, "POST", "/api/ollama/pull", {"model": "gemma3:12b", "consent": False})
        assert code == 400
        assert "consent" in res["error"].lower()

        code2, res2 = _req(base, csrf, "POST", "/api/ollama/pull", {"model": "evil:latest", "consent": True})
        assert code2 == 400
        assert res2["status"] == "rejected"
    finally:
        server.shutdown()
        server.server_close()
        server.server_close()


def test_dashboard_fill_requires_token(tmp_path: Path) -> None:
    project = _make_project(tmp_path)
    server, base, _csrf = _serve(project)
    try:
        code, _ = _req(base, "wrong", "POST", "/api/v2/prep/ollama-fill", {"series": "class4-marathi", "episode": "st-2-2"})
        assert code == 403
    finally:
        server.shutdown()
        server.server_close()


def test_ui_has_ollama_controls() -> None:
    js = (Path(__file__).resolve().parents[1] / "src/vlp/dashboard/static/js/prep.js").read_text(encoding="utf-8")
    assert "prep-ollama-fill" in js and "/api/v2/prep/ollama-fill" in js and "/api/ollama/status" in js
    assert 'signoffBtn.disabled = true' in js and 'approveBtn.disabled = true' in js
