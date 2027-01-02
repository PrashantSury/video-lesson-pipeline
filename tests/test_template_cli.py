import http.client
import json
import shutil
import threading
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from vlp.cli import main
from vlp.dashboard.app import create_server
from vlp.delivery import publish
from vlp.pipeline import Pipeline
from vlp.script.providers import ManualProvider, get_provider
from vlp.sources import answer_keys
from vlp.util import read_json


@pytest.fixture
def batch(project, monkeypatch):
    config = project.root / "content/series/example.yaml"
    data = yaml.safe_load(config.read_text("utf-8"))
    data["language"] = "en"
    data["style"]["qa"]["duration_min"] = 1  # Short synthetic lesson
    data["style"]["video"] = {"preset": "ultrafast", "fps": 8}
    data["episodes"] = [dict(id="demo", topic="Shapes")]
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    series = project.series("example")
    rows = read_json(Path(__file__).parent / "fixtures/template_questions.json")
    rows[0]["why"] = "A triangle has three sides."
    rows.append(dict(kind="vocabulary", id="side", word="Side", meaning="An edge of a polygon.", language="en"))
    rows.append(dict(kind="reading", id="read", heading="Try it", body=["Draw a triangle."], language="en"))
    path = series.subject_dir / "templates/demo.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    key = answer_keys.key_path(series.sources_root, rows[0]["key"])
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text('{"answers":{"1":2}}', encoding="utf-8")
    path.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(Pipeline, "research", lambda *a, **kw: pytest.fail("unexpected research"))
    root = ["--root", str(project.root)]
    assert main([*root, "plan", "--series", "example"]) == 0

    def run(action, *flags):
        return main([*root, action, "--series", "example", "demo", *flags])

    return run, series, path, key


def test_plan_reorder_review_and_repeat(batch):
    run, series, _, _ = batch
    script = ("script", "--provider", "template", "--offline")
    lesson = series.lesson_path("demo")
    plan = lesson.with_suffix(".slide-plan.md")
    assert run(*script, "--plan-only") == 0 and not lesson.exists()
    original = plan.read_bytes()
    assert run(*script, "--plan-only") == 0 and plan.read_bytes() == original
    lines = plan.read_text("utf-8").strip().split("\n\n")
    lines[2], lines[3] = lines[3], lines[2]
    plan.write_text("\n\n".join(lines), encoding="utf-8")
    assert run(*script, "--use-plan") == 0
    data = read_json(lesson)
    assert [s["id"] for s in data["slides"]] == ["hook", "side", "shape", "read", "recap"]
    assert data["meta"]["generated_by"] == "template"
    assert data["slides"][2]["answer"] == 2
    assert data["slides"][-1]["points"][1] == "A triangle has three sides."
    timeline = {"slides": [{"start": n * 15} for n in range(len(data["slides"]))]}
    assert len(publish.metadata(data, timeline, {}, None)["chapters"]) == 5
    timeline["slides"][1]["start"] = 3
    assert [t for t, _ in publish.chapters(data, timeline)] == [0, 30, 45, 60]
    saved = lesson.read_bytes()
    assert run(*script, "--use-plan") == 0 and lesson.read_bytes() == saved
    assert run("review") == 0
    review = (series.episode_dir("demo") / "review.md").read_text("utf-8")
    assert "template_script" in review and "llm_script" not in review and "Q1" in review
    plan.write_text("invalid", encoding="utf-8")
    assert run(*script, "--use-plan") == 2 and lesson.read_bytes() == saved


def test_marathi_config_and_validation(batch):
    run, series, source, _ = batch
    config = series.project.root / "content/series/example.yaml"
    data = yaml.safe_load(config.read_text("utf-8"))
    data["language"] = "mr"
    data["episodes"][0]["topic"] = "आकार"
    config.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    (series.project.root / "config/llm.yaml").write_text("provider: template\n", encoding="utf-8")
    question = dict(read_json(source)[0], language="mr", prompt="तीन बाजू कोणत्या आकाराला असतात?",
                    options=["चौरस", "त्रिकोण", "वर्तुळ"], why="त्रिकोणाला तीन बाजू असतात.")
    source.write_text(json.dumps([question]), encoding="utf-8")
    assert run("script") == 0
    path = series.lesson_path("demo")
    saved = path.read_bytes()
    lesson = read_json(path)
    assert lesson["labels"]["answer"] == "उत्तर"
    assert lesson["slides"][1]["say"][-2]["text"] == "योग्य उत्तर आहे त्रिकोण"
    assert run("review") == 0
    for prompt in ["३ बाजू", "quokkaxyz"]:
        source.write_text(json.dumps([dict(question, prompt=prompt)]), encoding="utf-8")
        assert run("script") == 2 and path.read_bytes() == saved


def test_missing_input_or_unverified_figure(batch):
    run, series, source, _ = batch
    path = series.lesson_path("demo")
    script = ("script", "--provider", "template")
    source.unlink()
    assert run(*script) == 2 and not path.exists()
    row = dict(kind="reading", id="river", language="en", heading="River", body=["Water."], figure="a.png")
    source.write_text(json.dumps([row]), encoding="utf-8")
    assert run(*script) == 2 and not path.exists()


def test_preserve_prior_lesson_and_source_note(batch, capsys):
    run, series, source, key = batch
    assert isinstance(get_provider(series.project.llm()["provider"], {}), ManualProvider)
    script = ("script", "--provider", "template")
    assert run(*script) == 0
    path = series.lesson_path("demo")
    data = read_json(path)
    data["youtube"]["sources_note"] = "Keep my citation."
    path.write_text(json.dumps(data), encoding="utf-8")
    assert run(*script) == 0
    assert read_json(path)["youtube"]["sources_note"] == "Keep my citation."
    saved = path.read_bytes()
    key.unlink()
    assert run(*script) == 2 and "needs_review" in capsys.readouterr().err
    assert path.read_bytes() == saved
    for invalid in ["garbage", "[]", '[{"kind":"reading"}]']:
        source.write_text(invalid, encoding="utf-8")
        assert run(*script) == 2 and path.read_bytes() == saved


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs FFmpeg")
def test_template_render(batch):
    run, series, _, _ = batch
    assert run("script", "--provider", "template", "--offline") == 0
    assert run("review") == 0
    assert run("render", "--tts", "silent") == 0
    assert run("qa") == 1
    out = series.episode_dir("demo")
    report = read_json(out / "qa.json")
    assert not report["_pass"]
    assert {k: v["value"] for k, v in report.items()
            if isinstance(v, dict) and v.get("pass") is False} == {"g1b_voice_sync": "BLOCKED"}
    assert not read_json(out / "metadata.json")["chapters"]
    assert main(["--root", str(series.project.root), "chunks", "list",
                 "--series", "example", "demo"]) == 0
    with create_server(series.project, "", 0, ZoneInfo("UTC")) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with closing(http.client.HTTPConnection(*server.server_address, timeout=5)) as conn:
                conn.request("GET", "/api/preview/example/demo/final.mp4")
                video = conn.getresponse()
                assert video.status == 200 and video.read()
                conn.request("GET", "/api/qa/example/demo")
                qa = conn.getresponse()
                assert qa.status == 200 and json.loads(qa.read())["status"] == "failed"
                conn.request("GET", "/api/review/example/demo")
                review = conn.getresponse()
                assert review.status == 200 and not json.loads(review.read())["ready"]
                conn.request("GET", "/api/approve")
                assert conn.getresponse().status == 404
        finally:
            server.shutdown()
