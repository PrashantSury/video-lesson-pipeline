"""Tests for concept-aware Advanced Content Editor backend intelligence."""

from __future__ import annotations

from vlp.dashboard.prep_workspace import (
    build_field_diagnostics,
    extract_candidate_snippets,
    normalize_edit_keys,
    supporting_material_spec,
)
from vlp.lessons.lesson_prep import _apply_edit_key


def test_normalize_edit_keys_allows_supporting_material_and_revision_tip() -> None:
    normalized = normalize_edit_keys({
        "dialogue": "राम: नमस्कार!",
        "source_passage": "एक छोटा उतारा.",
        "common_mistake.revision_tip": "संपूर्ण संवाद काळजीपूर्वक वाचा.",
        "mcqs[1].supporting_passage": "राम आणि श्याम बोलतात.",
        "mcqs[1].q": "कोण बोलत होते?",
        "mcqs[1].options": ["राम", "सीता"],
        "mcqs[1].answer": 1,
    })
    assert normalized["dialogue"] == "राम: नमस्कार!"
    assert normalized["source_passage"] == "एक छोटा उतारा."
    assert normalized["common_mistake.revision_tip"] == "संपूर्ण संवाद काळजीपूर्वक वाचा."
    assert normalized["mcqs.0.supporting_passage"] == "राम आणि श्याम बोलतात."
    assert normalized["mcqs.0.answer"] == 1


def test_apply_edit_key_keeps_teacher_answer_needs_review_without_official_key() -> None:
    template: dict = {"concept": {}, "examples": {}, "common_mistake": {}, "mcqs": []}
    statuses: dict[str, str] = {}
    _apply_edit_key(template, statuses, "dialogue", "आई: जेवायला ये.", "TEACHER_SUPPLIED")
    _apply_edit_key(template, statuses, "mcqs.0.q", "आई कोणास हाक मारते?", "TEACHER_SUPPLIED")
    _apply_edit_key(template, statuses, "mcqs.0.options", ["मुलाला", "बाबांना"], "TEACHER_SUPPLIED")
    _apply_edit_key(template, statuses, "mcqs.0.answer", 1, "TEACHER_SUPPLIED")

    assert template["dialogue"] == "आई: जेवायला ये."
    assert statuses["dialogue"] == "TEACHER_SUPPLIED"
    # Never auto-promote teacher-entered answers to VERIFIED without an official key.
    assert statuses["mcqs.0.answer"] == "TEACHER_SUPPLIED"
    assert statuses["mcqs.0.answer"] != "VERIFIED"


def test_supporting_material_spec_is_concept_aware() -> None:
    dlg = supporting_material_spec("comprehension_dialogue", "1.3 संवादावर आधारित प्रश्न")
    assert dlg["required"] is True
    assert dlg["key"] == "dialogue"

    poem = supporting_material_spec("comprehension_poetry", "1.2 कविता आकलन")
    assert poem["required"] is True
    assert poem["key"] == "poem"

    vocab = supporting_material_spec("antonyms", "2.2 विरुद्धार्थी शब्द")
    assert vocab["required"] is False


def test_build_field_diagnostics_catches_missing_dialogue_mcqs_and_filler_examples() -> None:
    template = {
        "concept": {"points": ["दिला गेलेला संवाद काळजीपूर्वक वाचा."], "explanation": "संवादावर आधारित प्रश्न."},
        "examples": {"items": ["दिलेल्या संवादातील पात्रे ओळखा.", "पात्रांमधील प्रश्नोत्तरे समजून घ्या."], "explanation": "वाचा."},
        "common_mistake": {"points": ["फक्त अर्धा संवाद वाचून घाईत उत्तर देणे."], "explanation": "चूक."},
        "mcqs": [],
    }
    diags = build_field_diagnostics(
        {},
        template,
        concept_family="comprehension_dialogue",
        topic_title="1.3 संवादावर आधारित प्रश्न",
        field_statuses={"mcqs": "MISSING"},
    )
    codes = {d["code"] for d in diags}
    assert "missing_source_passage" in codes
    assert "missing_mcqs" in codes
    assert "filler_example" in codes
    assert "missing_revision_tip" in codes


def test_extract_candidate_snippets_ranks_and_deduplicates() -> None:
    raw = {
        "extracted_items": [
            {
                "kind": "supporting_passage",
                "source_kind": "textbook",
                "text": "एक छोटा नमुना संवाद जो खूप छान आणि स्पष्ट आहे.",
                "provenance": {"source_document": "book.pdf", "pdf_page": 12},
                "objective_mapping": {"score": 10},
            },
            {
                "kind": "supporting_passage",
                "source_kind": "textbook",
                "text": "एक छोटा नमुना संवाद जो खूप छान आणि स्पष्ट आहे.",
                "provenance": {"source_document": "book.pdf", "pdf_page": 12},
                "objective_mapping": {"score": 10},
            },
            {
                "kind": "supporting_passage",
                "source_kind": "syllabus",
                "text": "अधिक गुण असलेला अभ्यासक्रम संदर्भ मजकूर येथे आहे.",
                "provenance": {"source_document": "syllabus.pdf", "pdf_page": 1},
                "objective_mapping": {"score": 25},
            },
        ]
    }
    snippets = extract_candidate_snippets(raw)
    assert len(snippets) == 2
    assert snippets[0]["source_document"] == "syllabus.pdf"
    assert snippets[0]["pdf_page"] == 1


def test_validate_practice_mcq_draft_accepts_complete_and_rejects_bad_drafts() -> None:
    from vlp.ai.ai_enhancer import validate_practice_mcq_draft

    good = {
        "q": "४५,२३१ ही संख्या अक्षरांत कशी लिहावी?",
        "options": [
            "पंचेचाळीस हजार दोनशे एकतीस",
            "चार हजार पाचशे तेवीस",
            "पंचेचाळीस हजार तीनशे एकवीस",
            "पाच हजार चारशे एकतीस",
        ],
        "answer": 1,
        "method": "हजार व दशहजार गट एकत्र वाचा, नंतर शतक, दशक आणि एकक वाचा.",
        "why_right": "४५ हजार म्हणजे पंचेचाळीस हजार आणि २३१ म्हणजे दोनशे एकतीस.",
        "why_wrong": {
            "2": "यात हजार आणि दशहजार अंकांची स्थानिक किंमत चुकीची आहे.",
            "3": "शतक आणि दशक अंकांची अदलाबदल झाली आहे.",
            "4": "ही चार अंकी संख्या असल्यासारखी वाचली आहे.",
        },
    }
    draft, errs = validate_practice_mcq_draft(good)
    assert errs == []
    assert draft is not None
    assert draft["source"] == "ai_practice_draft"
    assert draft["answer"] == 1

    bad = {**good, "options": ["अ", "ब", "क"], "why_wrong": {"2": "चुकीचे आहे"}}
    bad_draft, bad_errs = validate_practice_mcq_draft(bad)
    assert bad_draft is None
    assert bad_errs


def test_draft_practice_mcq_enforces_consent_and_marks_review_required(monkeypatch, tmp_path) -> None:
    from vlp.ai import ai_enhancer, cloud_explainer

    no_consent = ai_enhancer.draft_practice_mcq(
        objective_id="1.2",
        objective_title="पाच अंकांपर्यंतच्या संख्यांचे वाचन व लेखन",
        subject="maths",
        language="mr",
        authoring_mode="cloud_hybrid",
        provider="gemini",
        external_consent=False,
        cache_dir=tmp_path,
    )
    assert no_consent["ok"] is False
    assert no_consent["provenance"]["blocked_reason"] == "consent_required"

    monkeypatch.setattr(
        cloud_explainer,
        "call_cloud_json",
        lambda prompt, provider="", model=None: {
            "ok": True,
            "data": {
                "q": "२३,४०५ ही संख्या अक्षरांत कशी लिहावी?",
                "options": [
                    "तेवीस हजार चारशे पाच",
                    "तेवीस हजार पंचेचाळीस",
                    "दोन हजार तीनशे पाच",
                    "तेवीस हजार पाचशे चार",
                ],
                "answer": 1,
                "method": "पहिले दोन अंक हजार गटात आणि शेवटचे तीन अंक शतक-दशक-एकक गटात वाचा.",
                "why_right": "२३ हजार म्हणजे तेवीस हजार आणि ४०५ म्हणजे चारशे पाच.",
                "why_wrong": {
                    "2": "शतक स्थानचा ४ अंक गहाळ आहे.",
                    "3": "ही पाच अंकी नसून चार अंकी वाचन आहे.",
                    "4": "शतक आणि एकक अंकांची अदलाबदल झाली आहे.",
                },
            },
        },
    )
    monkeypatch.setattr(ai_enhancer, "_resolve_provider_and_model", lambda mode, p, m: ("gemini", "gemini-test", ""))

    res = ai_enhancer.draft_practice_mcq(
        objective_id="1.2",
        objective_title="पाच अंकांपर्यंतच्या संख्यांचे वाचन व लेखन",
        subject="maths",
        language="mr",
        authoring_mode="cloud_hybrid",
        provider="gemini",
        external_consent=True,
        cache_dir=tmp_path,
    )
    assert res["ok"] is True
    assert res["mcq"]["source"] == "ai_practice_draft"
    assert res["provenance"]["review_required"] is True
    assert res["mcq"]["ai_drafted"]["provider"] == "gemini"


def test_web_research_snippets_and_consent_guard(tmp_path) -> None:
    import json
    from pathlib import Path
    from types import SimpleNamespace

    import pytest
    import yaml

    from vlp.config import Project
    from vlp.dashboard.prep_workspace import (
        PrepWorkspaceError,
        extract_web_research_snippets,
        run_web_research_for_objective,
    )
    from vlp.research.run import research_paths

    # 1. extract_web_research_snippets reads saved JSON notes with needs_review status.
    subject_dir = tmp_path / "sources" / "demo-exam" / "class-7" / "paper-1" / "science"
    _, json_path = research_paths(subject_dir, "Photosynthesis")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps({
            "topic": "Photosynthesis",
            "accessed": "2026-12-29T00:50:00+05:30",
            "web": [
                {
                    "title": "Photosynthesis — Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Photosynthesis",
                    "provider": "wikipedia",
                    "snippet": "Plants convert light energy into chemical energy.",
                }
            ],
        }),
        encoding="utf-8",
    )
    fake_series = SimpleNamespace(subject_dir=subject_dir)
    snippets = extract_web_research_snippets(fake_series, "Photosynthesis")  # type: ignore[arg-type]
    assert len(snippets) == 1
    assert snippets[0]["source_kind"] == "web_research"
    assert snippets[0]["ref_id"] == "W1"
    assert snippets[0]["verification_status"] == "needs_review"
    assert "wikipedia.org" in snippets[0]["url"]

    # 2. run_web_research_for_objective requires explicit consent.
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "style.yaml").write_text(yaml.safe_dump({"theme": "chai_hybrid"}), encoding="utf-8")
    (tmp_path / "content" / "series" / "demo-sci.yaml").write_text(
        yaml.safe_dump({
            "name": "demo-sci",
            "language": "en",
            "sources": {"exam": "demo-exam", "class": "class-7", "paper": "paper-1", "subject": "science"},
            "episodes": [{"id": "ep1", "topic": "Photosynthesis"}],
        }),
        encoding="utf-8",
    )
    project = Project.find(Path(tmp_path))
    with pytest.raises(PrepWorkspaceError) as exc:
        run_web_research_for_objective(project, "demo-sci", "ep1", consent=False)
    assert exc.value.status == 400


def test_bulk_draft_missing_explanations_consent_quota_and_isolation(monkeypatch, tmp_path) -> None:
    from pathlib import Path

    import pytest
    import yaml

    from vlp.ai import ai_enhancer
    from vlp.config import Project
    from vlp.dashboard import prep_workspace
    from vlp.dashboard.batches import bulk_draft_missing_explanations
    from vlp.dashboard.prep_workspace import PrepWorkspaceError

    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "series").mkdir(parents=True, exist_ok=True)
    (tmp_path / "output").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "style.yaml").write_text(yaml.safe_dump({"theme": "chai_hybrid"}), encoding="utf-8")
    (tmp_path / "content" / "series" / "demo-all.yaml").write_text(
        yaml.safe_dump({
            "name": "demo-all",
            "language": "en",
            "sources": {"exam": "demo-exam", "class": "class-7", "paper": "paper-1", "subject": "science"},
            "episodes": [
                {"id": "ep1", "topic": "Topic 1"},
                {"id": "ep2", "topic": "Topic 2"},
                {"id": "ep3", "topic": "Topic 3"},
            ],
        }),
        encoding="utf-8",
    )
    project = Project.find(Path(tmp_path))

    # Consent guard for cloud provider
    with pytest.raises(PrepWorkspaceError) as exc:
        bulk_draft_missing_explanations(project, "demo-all", provider="gemini", consent=False)
    assert exc.value.status == 400

    # Quota cap stops cleanly and marks remaining episodes deferred_quota; error is isolated
    monkeypatch.setattr(prep_workspace, "_video_revision_status", lambda s, e: {"protected": False})
    calls: list[str] = []

    def fake_quota(_cache_dir):
        return {"providers": {"gemini": {"exhausted": len(calls) >= 2}}}

    def fake_fill(proj, sk, ep_id, *, provider, model=None, consent=False):
        calls.append(ep_id)
        if ep_id == "ep2":
            raise PrepWorkspaceError("Transient provider error", status=503)
        return {"filled_fields": ["concept.explanation", "common_mistake.revision_tip"]}

    monkeypatch.setattr(ai_enhancer, "read_quota_status", fake_quota)
    monkeypatch.setattr(prep_workspace, "fill_missing_explanations_with_cloud", fake_fill)

    res = bulk_draft_missing_explanations(project, "demo-all", provider="gemini", consent=True)
    assert res["ok"] is True
    assert res["drafted_objectives"] == 1
    assert res["total_filled_fields"] == 2
    assert res["failed"] == 1
    assert res["deferred_quota"] == 1
    assert res["quota_exhausted"] is True
    assert [i["status"] for i in res["items"]] == ["drafted", "error", "deferred_quota"]


def test_lesson_prep_and_exam_lesson_share_render_eligible_contract() -> None:
    from vlp.lessons.exam_lesson import _verify_syllabus_mcq_answer
    from vlp.lessons.lesson_prep import _recompute_record_statuses

    base_mcq = {
        "q": "खालीलपैकी आंतरराष्ट्रीय संख्याचिन्हातील संख्या कोणती?",
        "options": ["२५", "47", "९", "१२"],
        "answer": 2,
        "method": "इंग्रजी अंकांप्रमाणे दिसणारी संख्याचिन्हे म्हणजे आंतरराष्ट्रीय संख्याचिन्हे.",
        "why_right": "पर्याय २ मधील '47' ही आंतरराष्ट्रीय संख्याचिन्हातील संख्या आहे.",
        "why_wrong": {
            "1": "देवनागरी अंक आहेत.",
            "3": "देवनागरी अंक आहे.",
            "4": "देवनागरी अंक आहेत.",
        },
    }
    record = {
        "template": {
            "concept": {"heading": "H", "points": ["P"], "explanation": "E"},
            "examples": {"heading": "H", "items": ["I"], "explanation": "E"},
            "common_mistake": {"heading": "H", "points": ["M"], "explanation": "E"},
            "mcqs": [dict(base_mcq)],
        },
        "field_statuses": {
            "concept.heading": "TEACHER_SUPPLIED",
            "concept.points": "TEACHER_SUPPLIED",
            "concept.explanation": "TEACHER_SUPPLIED",
            "examples.heading": "TEACHER_SUPPLIED",
            "examples.items": "TEACHER_SUPPLIED",
            "examples.explanation": "TEACHER_SUPPLIED",
            "common_mistake.heading": "TEACHER_SUPPLIED",
            "common_mistake.points": "TEACHER_SUPPLIED",
            "common_mistake.explanation": "TEACHER_SUPPLIED",
            "mcqs": "TEACHER_SUPPLIED",
            "mcqs.0.q": "TEACHER_SUPPLIED",
            "mcqs.0.options": "TEACHER_SUPPLIED",
            "mcqs.0.answer": "TEACHER_SUPPLIED",
            "mcqs.0.method": "TEACHER_SUPPLIED",
            "mcqs.0.why_right": "TEACHER_SUPPLIED",
            "mcqs.0.why_wrong.1": "TEACHER_SUPPLIED",
            "mcqs.0.why_wrong.3": "TEACHER_SUPPLIED",
            "mcqs.0.why_wrong.4": "TEACHER_SUPPLIED",
        },
        "sources_searched": [],
        "extracted_items": [],
        "optional_missing_sources": [],
    }

    # 1. Missing paper_ref + answer_verification => BOTH engines block.
    _recompute_record_statuses(record)
    assert record["render_eligible"] is False
    assert "mcqs.0.paper_ref" in record["blocking_fields"]
    assert "mcqs.0.answer_verification" in record["blocking_fields"]
    _, ex_missing, ex_errors = _verify_syllabus_mcq_answer(
        record["template"]["mcqs"][0], base_mcq["options"], 1, sources_root=None
    )
    assert ex_missing and ex_errors

    # 2. Add paper_ref + explicit human_verified => BOTH engines pass.
    record["template"]["mcqs"][0]["paper_ref"] = "ai_practice_draft"
    record["template"]["mcqs"][0]["answer_verification"] = {
        "status": "human_verified",
        "verified_by": "Prashant",
        "detail": "Human-verified in Lesson Prep",
    }
    _recompute_record_statuses(record)
    assert record["render_eligible"] is True
    assert record["blocking_fields"] == []
    verification, ex_missing2, ex_errors2 = _verify_syllabus_mcq_answer(
        record["template"]["mcqs"][0], base_mcq["options"], 1, sources_root=None
    )
    assert verification["status"] == "human_verified"
    assert ex_missing2 == []
    assert ex_errors2 == []

