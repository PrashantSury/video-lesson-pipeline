"""Lessons built from the textbook by fixed rules (Sprint 7). Synthetic books only; never the real book."""

import json
import threading
from zoneinfo import ZoneInfo

import pytest
import yaml

from test_dashboard_sources import request
from test_series_setup import sources  # noqa: F401 - fixture
from textbook_fixtures import make_book
from vlp.audio.marathi_numbers import number_words, spell_digits
from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.dashboard.generation_jobs import GenerationStore
from vlp.dashboard.generation_worker import process
from vlp.dashboard.planner import Plan
from vlp.dashboard.reasons import explain_generation_error, workflow_reason
from vlp.dashboard.series_setup import create_series, textbook_chapters
from vlp.lessons import textbook_lesson
from vlp.lessons.textbook_lesson import (
    TextbookLessonError,
    build_template,
    clean_chapter,
    read_status,
    records_for,
    source_text_path,
    template_path,
)
from vlp.orchestrator.recovery import classify

STORY = {
    1: ["हा पहिला धडा आहे."],
    5: ["आज सुट्टी होती. आम्ही बागेत गेलो.", "मीना हसली. सोनू 3 वेळा धावला.", "- लेखक नाव"],
    6: ["नवीन शब्द शिकू या.", "बाग - फुलांची जागा. सुट्टी - शाळा बंद असते तो दिवस.",
        "विचार करा व सांगा.", "प्र. १. तुम्हांला बाग का आवडते ते सांगा.",
        "स्वाध्याय", "प्र. २. हे प्रश्न व्हिडिओत येऊ नयेत."],
}


# ---------------------------------------------------------------- numbers
@pytest.mark.parametrize(("n", "words"), [
    (0, "शून्य"), (7, "सात"), (21, "एकवीस"), (99, "नव्याण्णव"), (100, "शंभर"), (105, "एकशे पाच"),
    (250, "दोनशे पन्नास"), (1000, "एक हजार"), (1999, "एक हजार नऊशे नव्याण्णव"), (100000, "एक लाख"),
    (25000000, "दोन कोटी पन्नास लाख"),
])
def test_number_words(n, words):
    assert number_words(n) == words


def test_spell_digits_handles_ascii_and_devanagari():
    assert spell_digits("रवी 3 वेळा ४२") == "रवी तीन वेळा बेचाळीस"
    assert spell_digits("कोणतेही अंक नाहीत") == "कोणतेही अंक नाहीत"
    assert spell_digits("") == ""


# ---------------------------------------------------------------- cleaning (plain strings)
def test_clean_chapter_keeps_story_words_and_book_questions_only():
    pages = [
        "३. कौतुकाची थाप\n   आज सुट्टी होती. आम्ही\nबागेत गेलो.\n\n   मीना हसली.\n8\n",
        "नवीन शब्द शिकू या.\nबाग - फुलांची जागा. सुट्टी - शाळा बंद असते तो दिवस.\n"
        "आम्हांला हे समजले.\nप्र. १. आकृती पूर्ण करा.\nविचार करा व सांगा.\nप्र. १. तुम्हांला बाग का आवडते ते सांगा.\n"
        "लिहिते होऊ या.\nप्र. १. संवाद पूर्ण करा.\n9\n",
    ]
    text = clean_chapter(pages, "कौतुकाची थाप")
    assert not text.poem
    assert text.paragraphs == [["आज सुट्टी होती.", "आम्ही बागेत गेलो."], ["मीना हसली."]]
    assert text.paragraph_pages == [[0], [0]]
    assert text.words == [("बाग", "फुलांची जागा."), ("सुट्टी", "शाळा बंद असते तो दिवस.")]
    assert text.word_pages == [1, 1]
    assert text.questions == ["तुम्हांला बाग का आवडते ते सांगा."]
    flat = json.dumps(text.paragraphs, ensure_ascii=False)
    assert "आकृती" not in flat and "संवाद" not in flat and "8" not in flat


def test_clean_chapter_poem_keeps_lines_and_drops_instructions():
    pages = ["२. पावसाची गंमत (कविता)\nऐका. म्हणा. वाचा.\nपाऊस आला पाऊस आला\nनाचू आपण सारे\n\n"
             "ढग आले ढग आले\nवाहू लागले वारे\n- कवी नाव\n"]
    text = clean_chapter(pages, "पावसाची गंमत (कविता)")
    assert text.poem
    assert text.paragraphs == [["पाऊस आला पाऊस आला", "नाचू आपण सारे"], ["ढग आले ढग आले", "वाहू लागले वारे"]]
    assert text.author == "कवी नाव"


def test_records_spell_digits_and_shorten_long_chapters(project, sources):  # noqa: F811
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    series = project.series(key)
    text = textbook_lesson.ChapterText(paragraphs=[["सोनू 3 वेळा धावला."]], words=[("बाग", "फुलांची जागा.")])
    records, shortened = records_for(text, series)
    assert not shortened
    assert records[0]["body"] == ["सोनू तीन वेळा धावला."] and records[0]["heading"] == "पाठ"
    assert records[-1] == {"kind": "vocabulary", "id": "word-01", "word": "बाग", "meaning": "फुलांची जागा.", "language": "mr"}
    long = textbook_lesson.ChapterText(paragraphs=[[f"हे वाक्य क्रमांक {i} आहे आणि ते थोडे लांब आहे." for i in range(400)]])
    records, shortened = records_for(long, series)
    spoken = json.dumps([[r.get("heading"), r.get("body")] for r in records], ensure_ascii=False)
    assert shortened and not any(c.isdigit() for c in spoken)


# ---------------------------------------------------------------- building from a synthetic book
@pytest.fixture
def book_series(project, sources):  # noqa: F811
    make_book(sources / "boards/balbharati/class-4/marathi/marathi/book.pdf", body=STORY)
    # Add minimal versioned exam & subject profiles required by the Sprint 9 exam-prep workflow.
    (sources / "demo-exam" / "class-4" / "exam-profile.yaml").write_text(
        yaml.safe_dump({
            "version": 1,
            "id": "demo-exam-class-4",
            "exam": "demo-exam",
            "class": "class-4",
            "name": "Demo Scholarship — Class 4",
            "medium": "marathi",
            "medium_source": "https://example.invalid/demo",
            "papers": [{"id": "paper-1", "name": "Paper 1", "questions": 50, "marks": 100,
                        "options_per_question": 4, "source": "https://example.invalid/demo"}],
            "lesson_sections": {
                "marathi": ["hook", "key_points", "words_and_meanings", "poem_notes",
                            "how_its_asked", "practice_mcqs", "quick_revision"],
            },
        }, allow_unicode=True),
        encoding="utf-8",
    )
    (sources / "subjects").mkdir(parents=True, exist_ok=True)
    (sources / "subjects" / "marathi.yaml").write_text(
        yaml.safe_dump({
            "version": 1,
            "id": "marathi",
            "sections": ["hook", "key_points", "words_and_meanings", "poem_notes",
                         "how_its_asked", "practice_mcqs", "quick_revision"],
            "poem_detection": "title",
            "vocabulary": "book_word_list",
            "mcq_templates": ["word_meaning"],
        }, allow_unicode=True),
        encoding="utf-8",
    )
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "marathi", "mr")
    chapters = textbook_chapters(project.series(key), allow_ocr=False)["chapters"]
    plan = Plan(project, key)
    plan.change({"action": "add_chapters", "chapters": json.dumps([chapters[2]["ref"]]), "rev": plan.rev})
    return project.series(key)


def add_episode(series, episode, topic):
    data = yaml.safe_load(series.path.read_text(encoding="utf-8"))
    data["episodes"].append({"id": episode, "topic": topic})
    series.path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_build_template_from_stored_pages_never_overwrites(project, book_series):
    series = book_series
    episode = series.data["episodes"][0]["id"]
    assert textbook_lesson.can_build(series, episode)
    status = build_template(series, episode)
    assert status["step"] == "ready" and status["chapter"] == "कौतुकाची थाप" and status["pages"] == "5–8"
    records = json.loads(template_path(series, episode).read_text(encoding="utf-8"))
    kinds = [(r["kind"], r["id"]) for r in records]
    assert kinds == [("reading", "part-01"), ("reading", "think-01"), ("vocabulary", "word-01"),
                     ("vocabulary", "word-02")]
    flat = json.dumps(records, ensure_ascii=False)
    assert "तीन वेळा" in flat and "3" not in flat and "स्वाध्याय" not in flat and "व्हिडिओत" not in flat
    assert all(r["kind"] != "question" for r in records)  # MCQs need an official key; never made here
    text = source_text_path(series, episode).read_text(encoding="utf-8")
    assert "Chapter: कौतुकाची थाप" in text and "Author: लेखक नाव" in text and "== Text as read from the pages ==" in text
    before = template_path(series, episode).read_bytes()
    again = build_template(series, episode)
    assert again["step"] == "kept" and template_path(series, episode).read_bytes() == before
    assert not textbook_lesson.can_build(series, episode)


def test_build_template_by_title_and_missing_chapter(project, book_series):
    add_episode(book_series, "lesson-09", "पहिला धडा")
    add_episode(book_series, "lesson-10", "नसलेला धडा")
    series = project.series(book_series.name)
    assert build_template(series, "lesson-09")["pages"] == "1–2"
    with pytest.raises(TextbookLessonError) as info:
        build_template(series, "lesson-10")
    assert info.value.code == "TEXTBOOK_CHAPTER_NOT_FOUND" and "नसलेला धडा" in info.value.message
    status = read_status(series, "lesson-10")
    assert status["step"] == "failed" and status["code"] == "TEXTBOOK_CHAPTER_NOT_FOUND"
    assert not template_path(series, "lesson-10").exists()
    assert workflow_reason("TEXTBOOK_CHAPTER_NOT_FOUND", "lesson-10", series) == info.value.message
    assert explain_generation_error(info.value, "lesson-10") == ("TEXTBOOK_CHAPTER_NOT_FOUND", info.value.message)
    failure = classify("script", info.value)
    assert (failure.code, failure.action) == ("TEXTBOOK_CHAPTER_NOT_FOUND", "park")


def no_tesseract(monkeypatch):
    """Behave like a PC without Tesseract, whether or not it is installed."""
    from vlp.sources import textbook

    monkeypatch.delenv("VLP_TESSERACT", raising=False)
    real = textbook.shutil.which
    monkeypatch.setattr(textbook.shutil, "which", lambda name, *a, **k: None if name == "tesseract" else real(name))
    monkeypatch.setattr(textbook, "WINDOWS_TESSERACT", ())


def test_damaged_pages_without_ocr_say_install_tesseract(project, book_series, monkeypatch):
    series = book_series
    episode = series.data["episodes"][0]["id"]
    no_tesseract(monkeypatch)
    monkeypatch.setattr(textbook_lesson, "damage", lambda text: 1.0)  # as if the text layer were broken
    with pytest.raises(TextbookLessonError) as info:
        build_template(series, episode)
    assert info.value.code == "TEXTBOOK_OCR_MISSING"
    assert info.value.message == "Marathi OCR isn't installed on this PC — install Tesseract with Marathi once."
    assert not template_path(series, episode).exists()


def test_readable_text_layer_needs_no_ocr_even_with_letterless_pages(project, book_series, monkeypatch):
    """The synthetic chapter ends on pages that hold only a page number; without Tesseract it still builds."""
    no_tesseract(monkeypatch)
    series = book_series
    episode = series.data["episodes"][0]["id"]
    status = build_template(series, episode)
    assert status["step"] == "ready" and status["method"] == "text layer"
    assert build_template(project.series(series.name), episode)["step"] == "kept"
    add_episode(series, "lesson-09", "पहिला धडा")
    assert build_template(project.series(series.name), "lesson-09")["pages"] == "1–2"


def test_no_textbook_on_this_pc(project, sources):  # noqa: F811
    key, _, _ = create_series(project, "demo-exam", "class-4", "paper-1", "maths", "mr")
    add_episode(project.series(key), "lesson-01", "बेरीज")
    series = project.series(key)
    assert not textbook_lesson.can_build(series, "lesson-01")
    with pytest.raises(TextbookLessonError) as info:
        build_template(series, "lesson-01")
    assert info.value.code == "TEXTBOOK_MISSING"


def test_unsafe_episode_ids_are_rejected(book_series):
    with pytest.raises(ValueError):
        template_path(book_series, "../../evil")


# ---------------------------------------------------------------- planner, generation, orchestrator, endpoint
def test_planner_offers_lessons_from_the_textbook(project, book_series):
    episode = book_series.data["episodes"][0]["id"]
    plan = Plan(project, book_series.name)
    snap = plan.snapshot()
    row = snap["rows"][0]
    assert snap["textbook_available"] is True
    assert row["display_status"] == "Ready (from textbook)" and row["can_run"] is True
    assert "Make videos" in row["next_action"] and row["textbook"] is None
    assert plan.readiness(episode, validate=False) is None
    build_template(book_series, episode)
    row = Plan(project, book_series.name).snapshot()["rows"][0]
    assert row["textbook"]["chapter"] == "कौतुकाची थाप" and row["textbook"]["has_text"] is True


def test_planner_snapshot_exposes_lesson_exists_and_has_textbook(project, book_series):
    episode = book_series.data["episodes"][0]["id"]
    snap_before = Plan(project, book_series.name).snapshot()
    assert snap_before["textbook_available"] is True
    assert snap_before["has_textbook"] is True
    row_before = next(r for r in snap_before["rows"] if r["episode"] == episode)
    assert row_before["lesson_exists"] is False

    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create(book_series.name, [episode], "textbook", "script")
    process(project, job["id"])

    snap_after = Plan(project, book_series.name).snapshot()
    assert snap_after["has_textbook"] is True
    row_after = next(r for r in snap_after["rows"] if r["episode"] == episode)
    assert row_after["lesson_exists"] is True


def test_generation_job_builds_lesson_from_textbook(project, book_series):
    episode = book_series.data["episodes"][0]["id"]
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create(book_series.name, [episode], "textbook", "script")
    process(project, job["id"])
    result = store.get(job["id"])
    assert result["status"] == "completed", result
    lesson = json.loads(book_series.lesson_path(episode).read_text(encoding="utf-8"))
    spoken = json.dumps(lesson, ensure_ascii=False)
    assert "आज सुट्टी होती." in spoken and "फुलांची जागा" in spoken
    with pytest.raises(ValueError):
        store.create(book_series.name, [episode], "textbook", "plan-only")


def test_generation_job_reports_missing_chapter(project, book_series):
    add_episode(book_series, "lesson-10", "नसलेला धडा")
    store = GenerationStore(project.output_dir / "dashboard-generation.sqlite")
    job = store.create(book_series.name, ["lesson-10"], "textbook", "script")
    process(project, job["id"])
    result = store.get(job["id"])["results"][0]
    assert result["status"] == "failed" and result["error_code"] == "TEXTBOOK_CHAPTER_NOT_FOUND"
    assert "नसलेला धडा" in result["message"]


def test_orchestrator_script_stage_builds_from_textbook(project, book_series):
    from vlp.orchestrator.graph import perform
    from vlp.pipeline import Pipeline

    episode = book_series.data["episodes"][0]["id"]
    perform(Pipeline(book_series), {"episode": episode, "stage": "script"})
    assert (book_series.episode_dir(episode) / "exam-outline.json").is_file()
    assert book_series.lesson_path(episode).is_file()


@pytest.fixture
def dashboard(project):
    with create_server(project, "", 0, ZoneInfo("UTC")) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(3)


def test_textbook_text_endpoint(project, book_series, dashboard):
    key, episode = book_series.name, book_series.data["episodes"][0]["id"]
    url = f"/api/textbook-text?series={key}&episode={episode}"
    assert request(dashboard, "GET", url)[0] == 404
    build_template(book_series, episode)
    status, body = request(dashboard, "GET", url)
    assert status == 200 and "कौतुकाची थाप" in body.decode("utf-8")
    assert request(dashboard, "GET", f"/api/textbook-text?series={key}&episode=..%2F..%2Fx")[0] == 400
    assert request(dashboard, "GET", f"/api/textbook-text?series={key}&episode=lesson-99")[0] == 400
    assert request(dashboard, "GET", "/api/textbook-text?series=../x&episode=lesson-01")[0] == 400


def test_real_project_unaffected_without_textbook(project):
    plan = Plan(project, "example")
    assert plan.snapshot()["textbook_available"] is False
    assert all(row["textbook"] is None for row in plan.snapshot()["rows"])
    assert isinstance(Project, type)
