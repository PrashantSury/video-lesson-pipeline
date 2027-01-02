from pathlib import Path

import pytest
import yaml

from vlp.lessons.lesson import LessonError
from vlp.orchestrator.graph import perform, reconcile
from vlp.orchestrator.repairs import repair_hook
from vlp.pipeline import Pipeline
from vlp.sources import answer_keys
from vlp.util import atomic_write_json, read_json, sha256_file


def setup_episode(project, mr=False, topic="Simple Shapes"):
    config = project.root / "content/series/example.yaml"
    data = yaml.safe_load(config.read_text("utf-8"))
    data["language"] = "mr" if mr else "en"
    data["episodes"] = [{"id": "demo", "topic": "अंक" if mr else topic}]
    data["style"]["qa"]["duration_min"] = 1
    data["style"]["video"] = {"preset": "ultrafast", "fps": 8}
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    series = project.series("example")
    rows = read_json(Path(__file__).parent / "fixtures/template_questions.json")
    if mr:
        rows[0].update(language="mr", prompt="दोन किती?", options=["1", "२", "3"], why="दोन")
    template = series.subject_dir / "templates/demo.json"
    atomic_write_json(template, rows)
    key = answer_keys.key_path(series.sources_root, rows[0]["key"])
    atomic_write_json(key, {"answers": {"1": 2}})
    pipe = Pipeline(series, tts_provider="silent")
    perform(pipe, reconcile(pipe, "demo"))
    return pipe, template, key


def test_only_generated_spoken_digits_change(project):
    pipe, _, _ = setup_episode(project, True)
    lesson = pipe.lesson("demo")
    q = lesson.slides[1]
    assert q["options"] == ["1", "२", "3"] and q["answer"] == 2
    assert [item["text"] for item in q["say"][1:4]] == ["एक", "दोन", "तीन"]
    assert q["say"][5]["text"] == "योग्य उत्तर आहे दोन"
    assert not pipe.review("demo")["errors"]


@pytest.mark.parametrize("changed", ["lesson", "template", "key"])
def test_changed_inputs_refused(project, changed):
    pipe, template, key = setup_episode(project)
    lesson = pipe.series.lesson_path("demo")
    path = {"template": template, "key": key, "lesson": lesson}[changed]
    path.write_bytes(path.read_bytes() + b" ")
    before = sha256_file(lesson)
    assert not repair_hook(pipe, "demo")
    assert sha256_file(lesson) == before


def test_review_repairs_real_overflow(project):
    topic = " ".join(["WWWWWWW"] * 12)
    pipe, _, _ = setup_episode(project, topic=topic)
    assert pipe.review("demo")["errors"]
    assert perform(pipe, reconcile(pipe, "demo")) == {}
    assert reconcile(pipe, "demo")["stage"] == "render"
    hook = pipe.lesson("demo").slides[0]
    assert hook["title"] + " " + hook["subtitle"] == topic + " · Practice"


def test_source_change_after_export(project, monkeypatch):
    pipe, _, key = setup_episode(project)
    lesson = pipe.series.lesson_path("demo")
    before = sha256_file(lesson)
    export = pipe.chunks_export

    def race(*args):
        paths = export(*args)
        key.write_bytes(key.read_bytes() + b" ")
        return paths

    monkeypatch.setattr(pipe, "chunks_export", race)
    with pytest.raises(LessonError, match="STALE_INPUT"):
        repair_hook(pipe, "demo")
    assert sha256_file(lesson) == before


def test_qa_chunk_repair(project, monkeypatch):
    pipe, _, _ = setup_episode(project)
    for stage in ("review", "render"):
        state = reconcile(pipe, "demo")
        assert state["stage"] == stage
        perform(pipe, state)

    def hashes():
        return [sha256_file(Path(row["path"])) for row in pipe.chunks_list("demo")]

    before = hashes()
    qa = pipe.qa
    monkeypatch.setattr(
        pipe, "qa", lambda _: {"_pass": False, "no_text_overflow": {"pass": False, "value": [{"where": "hook title"}]}}
    )
    assert perform(pipe, reconcile(pipe, "demo")) == {}
    monkeypatch.setattr(pipe, "qa", qa)
    assert not repair_hook(pipe, "demo")
    for stage in ("render", "qa"):
        state = reconcile(pipe, "demo")
        assert state["stage"] == stage
        result = perform(pipe, state)
    assert result["reason"] == "QA_FAILED"
    report = read_json(pipe.series.episode_dir("demo") / "qa.json")
    assert {k: v["value"] for k, v in report.items()
            if isinstance(v, dict) and v.get("pass") is False} == {"g1b_voice_sync": "BLOCKED"}
    assert reconcile(pipe, "demo")["stage"] == "qa"
    after = hashes()
    assert after[0] != before[0] and after[1:] == before[1:]
