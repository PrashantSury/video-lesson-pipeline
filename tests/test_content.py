import copy
import json

import pytest

from vlp.config import DEFAULT_STYLE
from vlp.delivery.publish import DESCRIPTION_MAX_BYTES, limit_errors, metadata, tag_len
from vlp.lessons.lesson import Lesson, LessonError, Pause, Speech, parse_say, validate
from vlp.qa.review import review
from vlp.research.providers import SearchProvider, WebResult
from vlp.research.run import import_agent_md, run_research
from vlp.sources.answer_keys import AnswerKeyError, accepted, check_slide, parse_compact
from vlp.sources.sources import init_tree

VOICES = DEFAULT_STYLE["voices"]
RULES = DEFAULT_STYLE["speech_rules"]


def lesson(data, tmp_path):
    p = tmp_path / "l.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return Lesson.load(p)


# ---------------------------------------------------------------- say parser
def test_say_parser_forms():
    items = parse_say(["@title नमस्कार", "en[rate=-15%,pitch=+2Hz]: Hello", "~1.5", "@ans ~5t",
                       {"text": "हळू", "rate": "-20%", "pause_after": 0.8}, {"pause": 0.3}, {"timer": 4}], "mr")
    assert isinstance(items[0], Speech) and items[0].cues == ["title"] and items[0].lang == "mr"
    assert items[1].lang == "en" and items[1].overrides == {"rate": "-15%", "pitch": "+2Hz"}
    assert isinstance(items[2], Pause) and items[2].duration == 1.5 and not items[2].timer
    assert items[3].timer and items[3].duration == 5 and "ans" in items[3].cues
    assert items[4].overrides == {"rate": "-20%"} and items[4].pause_after == 0.8
    assert items[5].duration == 0.3 and items[6].timer


@pytest.mark.parametrize("bad", ["en[rate=fast]: x", "en[pitch=2]: x", "[volume=loud]: x", {"text": "x", "rate": "1"}])
def test_say_parser_rejects_bad_overrides(bad):
    with pytest.raises(LessonError):
        parse_say([bad], "mr")


def test_example_lesson_is_valid(lesson_data, tmp_path):
    assert validate(lesson(lesson_data, tmp_path), RULES, VOICES) == []


def test_validation_catches_digits_and_missing_timer(lesson_data, tmp_path):
    d = copy.deepcopy(lesson_data)
    d["slides"][3]["say"] = [s for s in d["slides"][3]["say"] if s != "~5t"]
    d["slides"][0]["say"][0] = "@title आज 3 प्रश्न"
    errs = validate(lesson(d, tmp_path), RULES, VOICES)
    assert any("digits" in e for e in errs) and any("timer" in e for e in errs)


# ---------------------------------------------------------------- answer keys
def test_parse_compact():
    assert parse_compact("1:1 2=3 70:2/4") == {"1": 1, "2": 3, "70": [2, 4]}
    with pytest.raises(AnswerKeyError):
        parse_compact("nothing here")


def test_accepted_handles_multi_answers():
    assert accepted({"1": 2, "3": [1, 4]}, 3) == [1, 4]
    assert accepted({"1": 2}, 9) is None


def test_check_slide(project):
    root = project.root / "examples/demo-sources"
    ref = {"key": "demo-exam/class-5/paper-1/reasoning/2026-A", "q": 1}
    assert check_slide(root, {"answer": 2, "question_ref": ref}).status == "match"
    assert check_slide(root, {"answer": 3, "question_ref": ref}).status == "mismatch"
    assert check_slide(root, {"answer": 1, "question_ref": {**ref, "q": 3}}).status == "match"  # either of [1, 4]
    assert check_slide(root, {"answer": 1, "question_ref": {**ref, "q": 99}}).status == "no_question"
    assert check_slide(root, {"answer": 1, "question_ref": {**ref, "key": "x/y/z/w/1999-A"}}).status == "no_key"
    assert check_slide(root, {"answer": 1}).status == "unreferenced"


def test_review_key_mismatch_is_an_error_and_original_needs_review(project, lesson_data, tmp_path):
    root = project.root / "examples/demo-sources"
    r = review(lesson(lesson_data, tmp_path), DEFAULT_STYLE, root, "whiteboard", project.root)
    assert not r.errors and len(r.verified) == 1
    assert [i["kind"] for i in r.items] == ["original_question"]
    bad = copy.deepcopy(lesson_data)
    bad["slides"][3]["answer"] = 1
    r = review(lesson(bad, tmp_path), DEFAULT_STYLE, root, "whiteboard", project.root)
    assert any("contradicts the official key" in e for e in r.errors)


def test_llm_written_script_needs_review(project, lesson_data, tmp_path):
    d = copy.deepcopy(lesson_data)
    d["meta"]["generated_by"] = "openai"
    r = review(lesson(d, tmp_path), DEFAULT_STYLE, project.root / "examples/demo-sources", "whiteboard", project.root)
    assert "llm_script" in [i["kind"] for i in r.items]


# ---------------------------------------------------------------- research: local first, then web
class FakeWeb(SearchProvider):
    name = "fake"
    calls = 0

    def search(self, query, *, lang="en", limit=5):
        FakeWeb.calls += 1
        return [WebResult("Week - Wikipedia", "https://en.wikipedia.org/wiki/Week", "A week is seven days.", "fake")]


class BrokenWeb(SearchProvider):
    name = "broken"

    def search(self, query, *, lang="en", limit=5):
        raise OSError("offline")


def test_research_falls_back_to_web_and_marks_needs_review(tmp_path):
    FakeWeb.calls = 0
    res, md = run_research("days of the week", tmp_path / "subject", cfg={"providers": ["broken", "fake"]},
                           provider_registry={"fake": FakeWeb, "broken": BrokenWeb})
    assert FakeWeb.calls == 1 and res.web_used
    assert md.parent.name == "web-research"
    data = json.loads(md.with_suffix(".json").read_text(encoding="utf-8"))
    assert data["status"] == "needs_review" and data["web_ids"] == ["W1"]
    text = md.read_text(encoding="utf-8")
    assert "https://en.wikipedia.org/wiki/Week" in text and "Accessed:" in text
    assert any("broken: failed" in n for n in res.notes)


def test_research_uses_local_sources_first(tmp_path):
    subject = tmp_path / "subject"
    subject.mkdir()
    page = {"page": 1, "text": "days of the week: Monday Tuesday Wednesday. A week has seven days."}
    index = {"documents": [{"path": "books/a.pdf", "folder": "books", "pages": [page] * 3}]}
    (subject / "index.json").write_text(json.dumps(index), encoding="utf-8")
    FakeWeb.calls = 0
    res, _ = run_research("days of the week", subject, cfg={"providers": ["fake"], "min_local_score": 0.1},
                          provider_registry={"fake": FakeWeb})
    assert res.local and FakeWeb.calls == 0 and not res.web


def test_offline_never_searches(tmp_path):
    FakeWeb.calls = 0
    res, _ = run_research("x", tmp_path, offline=True, cfg={"providers": ["fake"]}, provider_registry={"fake": FakeWeb})
    assert FakeWeb.calls == 0 and any("--offline" in n for n in res.notes)


def test_web_facts_create_needs_review_items(project, lesson_data, tmp_path):
    subject = project.root / "sources/x"
    _res, md = run_research("days", subject, cfg={"providers": ["fake"]}, provider_registry={"fake": FakeWeb})
    d = copy.deepcopy(lesson_data)
    d["meta"]["research"] = str(md.relative_to(project.root))
    d["slides"][1]["research_refs"] = ["W1"]
    r = review(lesson(d, tmp_path), DEFAULT_STYLE, project.root / "examples/demo-sources", "whiteboard", project.root)
    kinds = [i["kind"] for i in r.items]
    assert "web_fact" in kinds
    d["slides"][1]["research_refs"] = ["W9"]
    r = review(lesson(d, tmp_path), DEFAULT_STYLE, project.root / "examples/demo-sources", "whiteboard", project.root)
    assert any("W9" in e for e in r.errors)


def test_agent_research_import(tmp_path):
    md = tmp_path / "days.md"
    md.write_text("# Research\n\n### W1 Week\n- URL: https://example.org/week\n- Accessed: 2026-12-09\n"
                  "- Provider: agent\n- Snippet: seven days\n", encoding="utf-8")
    res = import_agent_md(md, "days")
    assert res.web[0].url == "https://example.org/week"
    assert json.loads(md.with_suffix(".json").read_text(encoding="utf-8"))["status"] == "needs_review"


# ---------------------------------------------------------------- YouTube limits
def test_description_limit_counts_bytes():
    marathi = "अ" * 1700  # 1,700 characters, 5,100 bytes
    assert len(marathi) < DESCRIPTION_MAX_BYTES
    assert any("bytes" in e for e in limit_errors("t", marathi, []))
    assert not limit_errors("t", "a" * 5000, [])
    assert limit_errors("t" * 101, "", [])
    assert limit_errors("a <b>", "", [])


def test_tag_length_counts_quotes_and_commas():
    assert tag_len(["ab", "c d"]) == 2 + (3 + 2) + 1


def test_metadata_has_chapters_and_byte_count(lesson_data):
    timeline = {"slides": [{"start": float(i * 20)} for i in range(len(lesson_data["slides"]))]}
    meta = metadata(lesson_data, timeline, {"labels": {"chapters": "अध्याय"}}, None)
    assert meta["chapters"][0] == (0.0, "सुरुवात · Introduction")
    assert "अध्याय:\n0:00 " in meta["description"]
    assert meta["description_bytes"] == len(meta["description"].encode("utf-8"))
    assert meta["privacyStatus"] == "unlisted" and meta["selfDeclaredMadeForKids"] is None


# ---------------------------------------------------------------- sources tree
def test_sources_init_creates_general_tree(tmp_path):
    made = init_tree(tmp_path / "sources", "any-exam", "class-8", ["paper-1"], ["maths", "science"])
    subject = tmp_path / "sources/any-exam/class-8/paper-1/maths"
    for folder in ("syllabus", "books", "previous-papers", "answer-keys", "notes"):
        assert (subject / folder).is_dir()
    assert all(p.exists() for p in made)
    assert not init_tree(tmp_path / "s2", "e", "c", ["p"], ["s"], dry_run=True)[0].exists()


def test_inline_language_switch():
    items = parse_say(["@r1 पहिला वार सोमवार. en: Monday.", "time: 5 pm"], "mr")
    assert [(i.text, i.lang, i.cues) for i in items] == [
        ("पहिला वार सोमवार.", "mr", ["r1"]), ("Monday.", "en", []), ("time: 5 pm", "mr", [])]


def test_unknown_cue_is_an_error(lesson_data, tmp_path):
    d = copy.deepcopy(lesson_data)
    d["slides"][0]["say"][0] = "@subtitle नमस्कार"
    assert any("unknown cue" in e for e in validate(lesson(d, tmp_path), RULES, VOICES))


def test_forbidden_words(lesson_data, tmp_path):
    rules = {"mr": {"forbid_digits": True, "forbid_words": ["नमस्कार"]}}
    assert any("forbid_words" in e for e in validate(lesson(lesson_data, tmp_path), rules, VOICES))


def test_wikipedia_splits_scripts(monkeypatch):
    import vlp.research.providers as prov

    seen = []

    def fake_get(url, headers=None, timeout=20):
        seen.append(url.split("//")[1].split(".")[0])
        return json.dumps({"query": {"search": [{"title": f"T{len(seen)}", "snippet": "<b>x</b>"}]}}).encode()

    monkeypatch.setattr(prov, "http_get", fake_get)
    out = prov.WikipediaProvider().search("week वार", lang="mr")
    assert seen == ["mr", "en"] and [r.snippet for r in out] == ["x", "x"]
