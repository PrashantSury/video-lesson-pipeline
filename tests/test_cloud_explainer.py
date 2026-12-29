"""Tests for optional free-tier cloud AI drafters (Gemini & Groq)."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest
import yaml

from vlp.ai import cloud_explainer
from vlp.config import Project


def _make_project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "style.yaml").write_text(
        yaml.safe_dump({"theme": "chai_hybrid", "fps": 30, "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (tmp_path / "config" / "channel.yaml").write_text(
        yaml.safe_dump({"name": "Test Channel", "language": "mr"}),
        encoding="utf-8",
    )
    subj = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    (subj / "syllabus").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series" / "class4-marathi.yaml").write_text(
        yaml.safe_dump({
            "name": "class4-marathi",
            "language": "mr",
            "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
            "episodes": [{"id": "st-2-2", "syllabus_subtopic_id": "2.2", "topic": "विरुद्धार्थी शब्द"}],
        }, allow_unicode=True),
        encoding="utf-8",
    )
    return Project.find(tmp_path)


def test_cloud_status_never_exposes_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET-GEMINI-KEY-123")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    status = cloud_explainer.cloud_ai_status()
    assert status["providers"]["gemini"]["configured"] is True
    assert status["providers"]["groq"]["configured"] is False
    assert "SECRET-GEMINI-KEY-123" not in json.dumps(status)


def test_cloud_draft_fills_only_missing_and_preserves_teacher_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        cloud_explainer,
        "_call_gemini",
        lambda _p, **_kw: json.dumps({
            "concept.explanation": "teacher should NOT lose this",
            "common_mistake.explanation": "समानार्थी व विरुद्धार्थी यात गोंधळ करू नका.",
        }),
    )
    lesson = {
        "template": {
            "concept": {"heading": "H", "explanation": "माझे स्वतःचे स्पष्टीकरण"},
            "examples": {"items": ["दिवस × रात्र"], "explanation": "उदाहरणाचे स्पष्टीकरण"},
            "common_mistake": {"explanation": "MISSING"},
            "mcqs": [],
        }
    }
    res = cloud_explainer.draft_missing_explanations_cloud(lesson, provider="gemini", language="mr")
    assert res["ok"] is True
    assert res["filled_fields"] == ["common_mistake.explanation"]
    tpl = res["lesson"]["template"]
    assert tpl["concept"]["explanation"] == "माझे स्वतःचे स्पष्टीकरण"
    assert tpl["common_mistake"]["explanation"] == "समानार्थी व विरुद्धार्थी यात गोंधळ करू नका."


def test_cloud_draft_handles_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def _boom(_p: str, **_kw: Any) -> str:
        raise urllib.error.HTTPError("https://api.groq.com", 429, "Too Many Requests", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(cloud_explainer, "_call_groq", _boom)
    lesson = {"template": {"concept": {"explanation": "MISSING"}, "mcqs": []}}
    res = cloud_explainer.draft_missing_explanations_cloud(lesson, provider="groq", language="mr")
    assert res["ok"] is False
    assert "429" in res["warnings"][0]


def test_cloud_fill_endpoint_requires_consent(tmp_path: Path) -> None:
    from test_ollama_explainer import _req, _serve  # type: ignore[import-not-found]

    project = _make_project(tmp_path)
    server, base, csrf = _serve(project)
    try:
        code, res = _req(base, csrf, "POST", "/api/v2/prep/cloud-fill", {
            "series": "class4-marathi",
            "episode": "st-2-2",
            "provider": "gemini",
            "consent": False,
        })
        assert code == 400
        assert "consent" in res["error"].lower()

        code2, status = _req(base, csrf, "GET", "/api/ai/status")
        assert code2 == 200
        assert "gemini" in status["cloud"]["providers"]
        assert "groq" in status["cloud"]["providers"]
    finally:
        server.shutdown()
        server.server_close()
