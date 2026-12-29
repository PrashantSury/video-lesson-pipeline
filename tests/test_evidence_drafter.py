"""Tests for structured passage-evidence drafting (inference & negative questions)."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest
import yaml

from vlp.ai import cloud_explainer, evidence_drafter, ollama_explainer
from vlp.config import Project
from vlp.lessons import lesson_prep
from vlp.util import sha256_file

PASSAGE_MR = (
    "चिमणीच्या पिलाला जखम झाली होती. "
    "सकाळपर्यंत पिल्लू बरे झाले आणि पंख फडफडू लागले. "
    "त्यानंतर आईने त्याला भिजवलेली डाळ खायला दिली."
)

NEGATIVE_Q = {
    "q": "उताऱ्यानुसार खालीलपैकी कोणते विधान चुकीचे आहे?",
    "options": [
        "पिलाला जखम झाली होती.",
        "सकाळी पिल्लू बरे झाले.",
        "भिजवलेली डाळ खाल्ल्यानंतर पिल्लू बरे झाले.",
        "आईने पिलाला डाळ दिली.",
    ],
    "answer": 3,
    "supporting_passage": PASSAGE_MR,
}


def _make_pdf(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 synthetic source revision 1")
    return sha256_file(path)


def test_direct_location_question_uses_local_match_without_calling_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    def _must_not_call(*_a: Any, **_kw: Any) -> str:
        raise AssertionError("AI provider must not be called for a unique direct location match")

    monkeypatch.setattr(cloud_explainer, "_call_gemini", _must_not_call)
    monkeypatch.setattr(ollama_explainer, "_generate", _must_not_call)
    question = {
        "q": "मुलांनी पाणी कोठून आणले?",
        "options": ["घरून", "शाळेतून"],
        "answer": 1,
        "supporting_passage": "मुलांनी घरून पाणी आणले. त्यांनी बागेला पाणी दिले.",
    }
    res = evidence_drafter.draft_question_evidence(question, provider="gemini", consent=True)
    assert res["ok"] is True
    assert res["status"] == "local_match"
    assert res["provider"] == "local_rule"
    assert res["evidence_quote"] == "घरून"
    assert res["needs_review"] is False


def test_teacher_supplied_evidence_quote_is_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    def _must_not_call(*_a: Any, **_kw: Any) -> str:
        raise AssertionError("AI provider must not overwrite teacher-supplied evidence_quote")

    monkeypatch.setattr(ollama_explainer, "_generate", _must_not_call)
    res = evidence_drafter.draft_question_evidence(
        {**NEGATIVE_Q, "evidence_quote": "सकाळपर्यंत पिल्लू बरे झाले"},
        provider="ollama",
        model="qwen2.5:7b",
    )
    assert res["ok"] is True
    assert res["status"] == "teacher_supplied"
    assert res["evidence_quote"] == "सकाळपर्यंत पिल्लू बरे झाले"


def test_prompt_sends_only_excerpt_and_never_paths_or_coordinates() -> None:
    question = {
        **NEGATIVE_Q,
        "supporting_passage_source": {
            "file_path": "/secret/local/sources/2026-A-marathi.pdf",
            "pdf_page": 4,
            "last_pdf_page": 4,
            "checksum": "abc123",
        },
        "bbox": [10, 20, 300, 400],
    }
    candidates = evidence_drafter.passage_candidates(PASSAGE_MR)
    assert len(candidates) == 3
    assert [c["id"] for c in candidates] == ["L1", "L2", "L3"]
    prompt = evidence_drafter.build_evidence_prompt(question, candidates, language="mr")
    assert "L1" in prompt and "L2" in prompt and "L3" in prompt
    assert "/secret/local" not in prompt
    assert "2026-A-marathi.pdf" not in prompt
    assert "bbox" not in prompt
    assert "abc123" not in prompt


def test_validate_evidence_draft_rejects_hallucinated_ids_and_unknown_visual_types() -> None:
    candidates = evidence_drafter.passage_candidates(PASSAGE_MR)
    with pytest.raises(ValueError, match="line_id"):
        evidence_drafter.validate_evidence_draft(
            {"line_ids": ["L99"], "teaching_explanation": "कारण...", "visual_type": "evidence_crop"},
            candidates,
            PASSAGE_MR,
        )
    with pytest.raises(ValueError, match="visual_type"):
        evidence_drafter.validate_evidence_draft(
            {"line_ids": ["L2"], "teaching_explanation": "कारण...", "visual_type": "run_shell_script"},
            candidates,
            PASSAGE_MR,
        )
    with pytest.raises(ValueError, match="1 to 2"):
        evidence_drafter.validate_evidence_draft(
            {"line_ids": ["L1", "L2", "L3"], "teaching_explanation": "कारण...", "visual_type": "evidence_crop"},
            candidates,
            PASSAGE_MR,
        )


def test_consecutive_lines_resolve_exact_passage_span() -> None:
    candidates = evidence_drafter.passage_candidates(PASSAGE_MR)
    validated = evidence_drafter.validate_evidence_draft(
        {
            "line_ids": ["L2", "L3"],
            "teaching_explanation": "पिल्लू आधीच बरे झाले होते; डाळ नंतर दिली.",
            "visual_type": "evidence_with_distractor",
        },
        candidates,
        PASSAGE_MR,
    )
    assert validated["line_ids"] == ["L2", "L3"]
    assert validated["evidence_quote"] in PASSAGE_MR
    assert PASSAGE_MR.count(validated["evidence_quote"]) == 1
    assert "सकाळपर्यंत पिल्लू बरे झाले" in validated["evidence_quote"]
    assert "भिजवलेली डाळ खायला दिली" in validated["evidence_quote"]
    assert validated["visual_type"] == "evidence_with_distractor"


def test_cloud_draft_requires_consent_caches_and_invalidates_on_source_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "sources" / "paper.pdf"
    checksum = _make_pdf(pdf_path)
    question = {
        **NEGATIVE_Q,
        "supporting_passage_source": {
            "file_path": str(pdf_path),
            "pdf_page": 4,
            "last_pdf_page": 4,
            "checksum": checksum,
        },
    }
    cache_dir = tmp_path / "cache"

    # 1. Without consent, cloud provider is never called.
    calls: list[str] = []

    def _fake_gemini(prompt: str, **_kw: Any) -> str:
        calls.append(prompt)
        return json.dumps({
            "line_ids": ["L2", "L3"],
            "teaching_explanation": "पिल्लू डाळ देण्याआधीच बरे झाले होते.",
            "visual_type": "evidence_with_distractor",
        })

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(cloud_explainer, "_call_gemini", _fake_gemini)

    denied = evidence_drafter.draft_question_evidence(
        question, provider="gemini", consent=False, cache_dir=cache_dir, sources_root=tmp_path / "sources"
    )
    assert denied["ok"] is False
    assert denied["status"] == "needs_review"
    assert "consent" in denied["reason"].lower()
    assert calls == []

    # 2. With consent, drafts and caches.
    first = evidence_drafter.draft_question_evidence(
        question, provider="gemini", consent=True, cache_dir=cache_dir, sources_root=tmp_path / "sources"
    )
    assert first["ok"] is True
    assert first["status"] == "drafted"
    assert first["needs_review"] is True
    assert first["line_ids"] == ["L2", "L3"]
    assert len(calls) == 1

    # 3. Repeat call hits cache without re-calling provider.
    second = evidence_drafter.draft_question_evidence(
        question, provider="gemini", consent=True, cache_dir=cache_dir, sources_root=tmp_path / "sources"
    )
    assert second["ok"] is True
    assert second["status"] == "cached"
    assert second["cached"] is True
    assert len(calls) == 1

    # 4. Changing the source PDF invalidates and refuses stale checksum.
    pdf_path.write_bytes(b"%PDF-1.4 modified source revision 2")
    stale = evidence_drafter.draft_question_evidence(
        question, provider="gemini", consent=True, cache_dir=cache_dir, sources_root=tmp_path / "sources"
    )
    assert stale["ok"] is False
    assert stale["status"] == "needs_review"
    assert "changed" in stale["reason"].lower()
    assert len(calls) == 1


def test_quota_429_falls_back_to_ollama_then_teacher_review(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def _rate_limited(_prompt: str, **_kw: Any) -> str:
        raise urllib.error.HTTPError("https://api.groq.com", 429, "Too Many Requests", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(cloud_explainer, "_call_groq", _rate_limited)
    monkeypatch.setattr(
        ollama_explainer,
        "_generate",
        lambda _url, _model, _prompt, _timeout: (
            json.dumps({
                "line_ids": ["L2", "L3"],
                "teaching_explanation": "ओलामा मसुदा: पिल्लू आधीच बरे झाले.",
                "visual_type": "evidence_crop",
            }),
            None,
        ),
    )

    with_fallback = evidence_drafter.draft_question_evidence(
        NEGATIVE_Q,
        provider="groq",
        consent=True,
        fallback_ollama_model="qwen2.5:7b",
    )
    assert with_fallback["ok"] is True
    assert with_fallback["status"] == "drafted"
    assert with_fallback["provider"] == "ollama"
    assert with_fallback["fallback_from"] == "groq"
    assert with_fallback["needs_review"] is True

    # Without fallback, returns plain teacher-review item.
    no_fallback = evidence_drafter.draft_question_evidence(NEGATIVE_Q, provider="groq", consent=True)
    assert no_fallback["ok"] is False
    assert no_fallback["status"] == "needs_review"
    assert "429" in no_fallback["reason"]


def test_evidence_draft_endpoint_requires_consent_and_marks_needs_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_ollama_explainer import _req, _serve  # type: ignore[import-not-found]

    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "content" / "series").mkdir(parents=True)
    (tmp_path / "output").mkdir(parents=True)
    (tmp_path / "config" / "style.yaml").write_text(
        yaml.safe_dump({"theme": "chai_hybrid", "fps": 30, "width": 1280, "height": 720}),
        encoding="utf-8",
    )
    (tmp_path / "config" / "channel.yaml").write_text(
        yaml.safe_dump({"name": "Test Channel", "language": "mr"}),
        encoding="utf-8",
    )
    subj = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    pdf_path = subj / "previous-papers" / "2026-A-marathi.pdf"
    checksum = _make_pdf(pdf_path)
    (subj / "syllabus").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series" / "class4-marathi.yaml").write_text(
        yaml.safe_dump({
            "name": "class4-marathi",
            "language": "mr",
            "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
            "episodes": [{"id": "st-2-2", "syllabus_subtopic_id": "2.2", "topic": "उतारा आकलन"}],
        }, allow_unicode=True),
        encoding="utf-8",
    )
    project = Project.find(tmp_path)
    series = project.series("class4-marathi")
    record = {
        "episode_id": "st-2-2",
        "template": {
            "id": "st-2-2",
            "title": "उतारा आकलन",
            "mcqs": [{
                **NEGATIVE_Q,
                "supporting_passage_source": {
                    "file_path": str(pdf_path),
                    "pdf_page": 4,
                    "last_pdf_page": 4,
                    "checksum": checksum,
                },
            }],
        },
        "field_statuses": {"mcqs.0.answer": "VERIFIED"},
        "sources_searched": [],
        "extracted_items": [],
        "optional_missing_sources": [],
    }
    rec_path = lesson_prep.prepared_objective_path(series, "st-2-2")
    lesson_prep.atomic_write_json(rec_path, record)

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        cloud_explainer,
        "_call_gemini",
        lambda _p, **_kw: json.dumps({
            "line_ids": ["L2", "L3"],
            "teaching_explanation": "पिल्लू आधीच बरे झाले होते.",
            "visual_type": "evidence_with_distractor",
        }),
    )

    server, base, csrf = _serve(project)
    try:
        code_denied, denied = _req(base, csrf, "POST", "/api/v2/prep/evidence-draft", {
            "series": "class4-marathi",
            "episode": "st-2-2",
            "provider": "gemini",
            "consent": False,
        })
        assert code_denied == 400
        assert "consent" in denied["error"].lower()

        code_ok, res = _req(base, csrf, "POST", "/api/v2/prep/evidence-draft", {
            "series": "class4-marathi",
            "episode": "st-2-2",
            "provider": "gemini",
            "consent": True,
        })
        assert code_ok == 200
        assert res["ok"] is True
        assert res["drafted_count"] == 1
        saved = json.loads(rec_path.read_text(encoding="utf-8"))
        mcq = saved["template"]["mcqs"][0]
        assert "सकाळपर्यंत पिल्लू बरे झाले" in mcq["evidence_quote"]
        assert mcq["evidence_draft"]["line_ids"] == ["L2", "L3"]
        assert mcq["evidence_draft"]["visual_type"] == "evidence_with_distractor"
        assert saved["field_statuses"]["mcqs.0.evidence_quote"] == "NEEDS_REVIEW"
        assert res["field_statuses"]["mcqs.0.evidence_quote"] == "NEEDS_REVIEW"
        assert "सकाळपर्यंत पिल्लू बरे झाले" in res["template"]["mcqs"][0]["evidence_quote"]
    finally:
        server.shutdown()
        server.server_close()


def test_normalize_edit_keys_allows_evidence_quote() -> None:
    from vlp.dashboard.prep_workspace import normalize_edit_keys

    assert normalize_edit_keys({"mcqs[1].evidence_quote": "सकाळपर्यंत पिल्लू बरे झाले"}) == {
        "mcqs.0.evidence_quote": "सकाळपर्यंत पिल्लू बरे झाले"
    }


def test_non_consecutive_lines_keep_separate_quotes_without_spanning() -> None:
    candidates = evidence_drafter.passage_candidates(PASSAGE_MR)
    validated = evidence_drafter.validate_evidence_draft(
        {
            "line_ids": ["L1", "L3"],
            "teaching_explanation": "पहिली आणि तिसरी ओळ एकत्र पाहून उत्तर ठरते.",
            "visual_type": "contextual_layout",
        },
        candidates,
        PASSAGE_MR,
    )
    assert validated["line_ids"] == ["L1", "L3"]
    assert validated["span_mode"] == "multi_line"
    assert validated["evidence_quote"] == ""
    assert len(validated["evidence_quotes"]) == 2


def test_unverified_answer_is_refused_by_draft_evidence_for_objective(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vlp.dashboard.prep_workspace import draft_evidence_for_objective

    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "content" / "series").mkdir(parents=True)
    (tmp_path / "output").mkdir(parents=True)
    (tmp_path / "config" / "style.yaml").write_text(yaml.safe_dump({"theme": "chai_hybrid"}), encoding="utf-8")
    (tmp_path / "config" / "channel.yaml").write_text(yaml.safe_dump({"name": "Test"}), encoding="utf-8")
    subj = tmp_path / "sources" / "msce-scholarship" / "class-4" / "paper-1" / "marathi"
    (subj / "syllabus").mkdir(parents=True)
    (tmp_path / "content" / "series" / "class4-marathi.yaml").write_text(
        yaml.safe_dump({
            "name": "class4-marathi",
            "language": "mr",
            "sources": {"exam": "msce-scholarship", "class": "class-4", "paper": "paper-1", "subject": "marathi"},
            "episodes": [{"id": "st-2-2", "syllabus_subtopic_id": "2.2", "topic": "उतारा आकलन"}],
        }, allow_unicode=True),
        encoding="utf-8",
    )
    project = Project.find(tmp_path)
    series = project.series("class4-marathi")
    record = {
        "episode_id": "st-2-2",
        "template": {"id": "st-2-2", "title": "उतारा आकलन", "mcqs": [dict(NEGATIVE_Q)]},
        "field_statuses": {"mcqs.0.answer": "NEEDS_REVIEW"},
        "sources_searched": [],
        "extracted_items": [],
        "optional_missing_sources": [],
    }
    lesson_prep.atomic_write_json(lesson_prep.prepared_objective_path(series, "st-2-2"), record)

    def _must_not_call(*_a: Any, **_kw: Any) -> tuple[Any, str | None]:
        raise AssertionError("Provider must not run for an unverified answer")

    monkeypatch.setattr(ollama_explainer, "_generate", _must_not_call)
    res = draft_evidence_for_objective(project, "class4-marathi", "st-2-2", provider="ollama", model="qwen2.5:7b")
    assert res["drafted_count"] == 0
    assert res["results"][0]["status"] == "needs_review"
    assert "official answer" in res["results"][0]["reason"].lower()


def test_preserve_teacher_mcqs_handles_evidence_quote_and_source_change() -> None:
    prev_mcq = {
        **NEGATIVE_Q,
        "evidence_quote": "सकाळपर्यंत पिल्लू बरे झाले",
        "evidence_draft": {"provider": "gemini", "line_ids": ["L2"], "visual_type": "evidence_crop"},
        "supporting_passage_source": {"checksum": "rev-1", "pdf_page": 4, "last_pdf_page": 4},
        "paper_ref": "2026-A",
        "provenance": {"question_number": 15},
    }
    # 1. Unchanged source preserves teacher-supplied evidence_quote.
    cur_same: dict[str, Any] = {
        "mcqs": [{
            **NEGATIVE_Q,
            "supporting_passage_source": {"checksum": "rev-1", "pdf_page": 4, "last_pdf_page": 4},
            "paper_ref": "2026-A",
            "provenance": {"question_number": 15},
        }]
    }
    statuses_same: dict[str, str] = {}
    lesson_prep._preserve_teacher_mcqs(
        cur_same,
        statuses_same,
        [prev_mcq],
        {"mcqs.0.evidence_quote": "TEACHER_SUPPLIED"},
        sources_changed=False,
    )
    assert cur_same["mcqs"][0]["evidence_quote"] == "सकाळपर्यंत पिल्लू बरे झाले"
    assert statuses_same["mcqs.0.evidence_quote"] == "TEACHER_SUPPLIED"

    # 2. Changed passage checksum refuses stale evidence_quote and stale AI evidence_draft.
    cur_changed: dict[str, Any] = {
        "mcqs": [{
            **NEGATIVE_Q,
            "supporting_passage_source": {"checksum": "rev-2", "pdf_page": 4, "last_pdf_page": 4},
            "paper_ref": "2026-A",
            "provenance": {"question_number": 15},
        }]
    }
    statuses_changed: dict[str, str] = {}
    lesson_prep._preserve_teacher_mcqs(
        cur_changed,
        statuses_changed,
        [prev_mcq],
        {"mcqs.0.evidence_quote": "TEACHER_SUPPLIED"},
        sources_changed=True,
    )
    assert "evidence_quote" not in cur_changed["mcqs"][0]
    assert "evidence_draft" not in cur_changed["mcqs"][0]
    assert "mcqs.0.evidence_quote" not in statuses_changed
