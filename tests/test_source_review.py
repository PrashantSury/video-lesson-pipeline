import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from vlp.ai import ai_enhancer
from vlp.cli import main
from vlp.dashboard.cache import get_cached, invalidate_cache
from vlp.delivery.publish import captions_srt
from vlp.lessons.lesson import Lesson
from vlp.pipeline import Pipeline
from vlp.qa.qa import delivery_issues
from vlp.sources import answer_keys, source_review
from vlp.util import sha256_file


def test_invalidation_during_read():
    entered, resume = Event(), Event()

    def slow():
        entered.set()
        assert resume.wait(3)
        return {"old": True}

    with ThreadPoolExecutor() as pool:
        request = pool.submit(get_cached, "concurrent-view", slow)
        assert entered.wait(3)
        invalidate_cache()
        resume.set()
        assert request.result()["old"]
    assert get_cached("concurrent-view", lambda: {"old": False}) == {"old": False}


def mapped(tmp_path):
    path = tmp_path / "book.txt"
    path.write_text("The river flows east.\n", encoding="utf-8")
    ref = {"file_path": "book.txt", "pdf_page": 1, "checksum": sha256_file(path)}
    slide = {"id": "example", "kind": "text", "body": ["The river flows east."], "say": ["The river flows east."]}
    return Lesson(tmp_path / "lesson.json", {"meta": {"review_sources": {"example": ref}}, "slides": [slide]})


def test_source_and_speech_are_checked_independently(tmp_path):
    lesson = mapped(tmp_path)
    assert source_review.audit(lesson, tmp_path)["decision"] == "checks_passed"
    lesson.slides[0]["say"] = ["The river flows west."]
    report = source_review.audit(lesson, tmp_path)
    assert report["decision"] == "review"
    assert "say.0" in report["findings"][-1]["message"]
    (tmp_path / "book.txt").write_text("The river flows west.")
    changed = source_review.audit(lesson, tmp_path)
    assert changed["sources"] != report["sources"]
    assert not changed["records"][0]["matched"]


@pytest.mark.parametrize("path", ["../book.txt", "unknown.pdf", "/outside.pdf"])
def test_untrusted_paths(tmp_path, path):
    lesson = mapped(tmp_path)
    lesson.data["meta"]["review_sources"]["example"]["file_path"] = path
    assert source_review.audit(lesson, tmp_path)["decision"] == "review"


def test_local_suggestion_is_only_a_draft(tmp_path, monkeypatch):
    lesson = mapped(tmp_path)
    lesson.slides[0]["body"] = ["Wrong"]
    monkeypatch.setenv("VLP_REVIEW_OLLAMA", "1")
    engine = ai_enhancer.ollama_explainer
    monkeypatch.setattr(engine, "check_ollama_status", lambda: {"base_url": "local", "recommended_model": "test"})
    reply = {"status": "review", "field": "body.0", "replacement": "The river flows east."}
    answers = iter(["bad", "bad", json.dumps(reply)])
    monkeypatch.setattr(engine, "_generate", lambda *_: (next(answers), None))
    report = source_review.audit(lesson, tmp_path, tmp_path / "cache")
    assert report["model_calls"] == 3
    assert report["findings"][-1]["after"] == "The river flows east."
    assert lesson.slides[0]["body"] == ["Wrong"]


def test_changed_key_revokes_review(project, monkeypatch):
    monkeypatch.setenv("VLP_SOURCE_REVIEW", "enforce")
    pipe = Pipeline(project.series("example"))
    for step in [["plan"], ["script", "ex01", "--offline"]]:
        assert main(["--root", str(project.root), step[0], "--series", "example", *step[1:]]) == 0
    report = pipe.review("ex01")
    assert report["state"] == "reviewed"
    assert any(i["kind"] == "source_review" for i in report["needs_review"])
    lesson = pipe.lesson("ex01")
    summary = source_review.editor_summary(pipe.ep_dir("ex01"), lesson.path)
    assert summary["decision"] == "review"
    key = answer_keys.key_path(pipe.series.sources_root, lesson.questions()[0][1]["question_ref"]["key"])
    key.write_text(key.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    updated = source_review.editor_summary(pipe.ep_dir("ex01"), lesson.path, pipe.series.sources_root)
    assert updated["decision"] == "stale"
    with pipe.store.open() as store:
        ep = store.episode("ex01")
        pipe.sync(ep)
        assert ep.state == "scripted"


def test_caption_tampering(tmp_path, project):
    pipe = Pipeline(project.series("example"))
    lesson = mapped(tmp_path)
    (tmp_path / "work").mkdir()
    row = {"segs": [{"t0": 0, "t1": 2, "lang": "en", "text": "The river flows east."}]}
    timeline = {"slides": [row], "total": 3}
    (tmp_path / "work/timeline.json").write_text(json.dumps(timeline))
    captions = tmp_path / "captions.srt"
    captions.write_text(captions_srt(timeline))
    assert delivery_issues(tmp_path, lesson, pipe.style, 3) == []
    captions.write_text("wrong")
    assert delivery_issues(tmp_path, lesson, pipe.style, 3)


def test_recover_verified_excerpt_preserves_authored_text(tmp_path, project):
    import pymupdf

    pipe = Pipeline(project.series("example"))
    root = pipe.series.sources_root
    path = root / "location.pdf"
    passage = "The box was in the hall."
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), passage)
        pdf.save(path)
    question = {"q": "Where was the box?", "options": ["yard", "hall"], "answer": 2,
                "question_ref": pipe.lesson("ex01").questions()[0][1]["question_ref"],
                "supporting_passage_source": {"file_path": str(path), "pdf_page": 1, "last_pdf_page": 1,
                                              "checksum": sha256_file(path)}}
    assert source_review.recover_evidence(root, question, passage) == passage
    assert source_review.recover_evidence(root, {**question, "answer": 1}, passage) is None
    assert source_review.recover_evidence(root, {**question, "evidence": ["teacher"]}, passage) is None
    assert source_review.recover_evidence(root, question, "It was in the hall.") is None


def test_review_preview_read_only(project):
    from vlp.dashboard.prep_workspace import review_built_objective

    path = project.series("example").lesson_path("ex01")
    before = sha256_file(path)
    assert review_built_objective(project, "example", "ex01")["findings"]
    assert sha256_file(path) == before


def test_studio_rebuild_respects_backup_and_blocked_preview(project, monkeypatch):
    from vlp.dashboard import studio

    events = []
    prepared = {"video_status": {"lesson_exists": True}}
    monkeypatch.setattr(studio, "prepare_objective_workspace", lambda *a, **kw: prepared)
    monkeypatch.setattr(studio, "backup_existing_revision", lambda *a, **kw: events.append("backup") or {"backed_up": True})
    monkeypatch.setattr(studio, "build_objective_lesson_preview", lambda *a, **kw:
                        events.append("build") or {"status": "blocked", "message": "Incorrect answer"})
    monkeypatch.setattr(studio, "check_video_production_eligibility", lambda *a: {"eligible": True})
    monkeypatch.setattr(studio, "get_studio_topic_status", lambda *a: {})
    monkeypatch.setattr(studio, "inspect_objective", lambda *a: {})
    params = {"series": "example", "episode": "ex01", "mode": "regenerate"}
    result = studio.run_studio_topic_pipeline(project, params, queue_render_fn=lambda *a: pytest.fail("unexpected render"))
    assert events == ["backup", "build"]
    assert result["status"] == "needs_content"
    assert result["steps"][2]["note"] == "Incorrect answer"
    monkeypatch.setattr(studio, "backup_existing_revision", lambda *a, **kw: {"backed_up": False})
    with pytest.raises(studio.StudioError):
        studio.run_studio_topic_pipeline(project, params)
    assert events == ["backup", "build"]


def test_alert_on_reordered_options(tmp_path):
    root = tmp_path
    path = root / "book.txt"
    path.write_text("Where?\nHere\nThere\nHere is the place.", encoding="utf-8")
    ref = {"file_path": "book.txt", "pdf_page": 1, "checksum": sha256_file(path)}
    slide = {"id": "q", "kind": "mcq", "q": "Where?", "options": ["There", "Here"], "answer": 2,
             "why": "Here is the place."}
    lesson = Lesson(tmp_path / "lesson.json", {"meta": {"review_sources": {"q": ref}}, "slides": [slide]})
    assert any("option order" in f["message"] for f in source_review.audit(lesson, root)["findings"])


def test_ai_cannot_clear_missing_evidence(tmp_path, monkeypatch):
    lesson = mapped(tmp_path)
    lesson.slides[0]["body"] = ["The river flows west."]
    monkeypatch.setenv("VLP_REVIEW_OLLAMA", "1")
    engine = ai_enhancer.ollama_explainer
    monkeypatch.setattr(engine, "check_ollama_status", lambda: {"base_url": "local", "recommended_model": "test"})
    monkeypatch.setattr(engine, "_generate", lambda *_: ('{"status":"consistent"}', None))
    report = source_review.audit(lesson, tmp_path, tmp_path / "cache")
    assert report["decision"] == "review"
    assert report["records"][0]["local_review"] == "consistent"


def test_manifest_option_numbers_not_taught_as_facts(tmp_path):
    from vlp.qa.timeline_qa_adapter import _collect_displayed_text

    lesson = Lesson(tmp_path / "lesson.json", {"slides": [
        {"kind": "mcq", "options": ["Two", "Three", "Four"], "answer": 2},
    ]})
    assert _collect_displayed_text(lesson) == "Two Three Four Three"


def test_cold_misses_share_a_single_snapshot():
    calls = []
    invalidate_cache()

    def load():
        calls.append("started")
        return get_cached("nested-test-catalog", lambda: {"items": []})

    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda _: get_cached("nested-test-studio", load), range(24)))
    assert len(calls) == 1
    values[0]["items"].append("edited")
    assert all(not v["items"] for v in values[1:])


def test_incomplete_style_and_stale_material_cannot_pass(tmp_path):
    from vlp.lessons.teaching_styles import list_teaching_styles

    lesson = mapped(tmp_path)
    lesson.data["meta"].update(lesson_mode="syllabus_concept", teaching_style=list_teaching_styles()[0]["style_id"],
                               stale_bank_items=["concept"])
    report = source_review.audit(lesson, tmp_path)
    assert report["decision"] == "review"
    messages = [item["message"] for item in report["findings"]]
    assert any("stage" in message for message in messages)
    assert any("stale" in message for message in messages)
    assert report["records"][0]["lines"]["body.0"] == 1
