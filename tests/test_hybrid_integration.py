import json
from pathlib import Path

import pytest
import yaml

from vlp.cli import main
from vlp.script.contract import ProviderFailure
from vlp.sources import answer_keys
from vlp.util import read_json


@pytest.fixture
def demo(project, monkeypatch):
    config = project.root / "content/series/example.yaml"
    data = yaml.safe_load(config.read_text("utf-8"))
    data.update(language="en", episodes=[dict(id="demo", topic="Shapes")])
    config.write_text(yaml.safe_dump(data), encoding="utf-8")
    series = project.series("example")
    path = series.lesson_path("demo")
    source = series.subject_dir / "templates/demo.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    rows = read_json(Path(__file__).parent / "fixtures/template_questions.json")
    source.write_text(json.dumps(rows), encoding="utf-8")
    key = answer_keys.key_path(series.sources_root, rows[0]["key"])
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text('{"answers":{"1":2}}', encoding="utf-8")
    cfg = {"hybrid": {"creative_explanation": ["codex", "ollama"], "allow_external_processing": True},
           "ollama": {"model": "demo"}}
    (project.root / "config/llm.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    def quota(self, payload):
        raise ProviderFailure("QUOTA")

    monkeypatch.setattr("vlp.script.codex.Codex.generate", quota)
    monkeypatch.setattr("vlp.script.ollama.Ollama.generate", lambda self, p: pytest.fail("unexpected generation"))
    root = ["--root", str(project.root)]
    assert main([*root, "plan", "--series", "example"]) == 0

    def run(action, *args):
        return main([*root, action, "--series", "example", "demo", *args])

    assert run("script", "--provider", "template") == 0
    return run, path, key, series.episode_dir("demo")


def test_hybrid_review_and_backup(demo, monkeypatch):
    run, path, _, out = demo
    base = path.read_bytes()
    assert run("script", "--provider", "hybrid", "--plan-only") == 0

    def reply(self, p):
        assert set(p) == {"slide_id", "task", "language", "input_hash", "correct_text", "why", "question"}
        assert p["correct_text"] == "Triangle"
        return dict(slide_id=p["slide_id"], input_hash=p["input_hash"], why="A triangle has three sides.")

    monkeypatch.setattr("vlp.script.ollama.Ollama.generate", reply)
    assert run("script", "--provider", "hybrid", "--use-plan") == 0
    data = read_json(path)
    assert data["meta"]["generated_by"] == "hybrid"
    assert data["meta"]["enrichment"][0]["provider"] == "ollama"
    assert data["meta"]["enrichment"][0]["model"] == "demo"
    assert data["slides"][1]["say"][-1]["cue"] == "why"
    assert path.with_suffix(".previous.json").read_bytes() == base
    assert run("review") == 0
    review = (out / "review.md").read_text("utf-8")
    assert "llm_script" in review and "Q1" in review
    prior = path.read_bytes()
    monkeypatch.setattr("vlp.script.ollama.Ollama.generate", lambda self, p: {"answer": 3})
    assert run("script", "--provider", "hybrid") == 2
    assert path.read_bytes() == prior and path.with_suffix(".previous.json").read_bytes() == base


def test_marathi_mixed_providers(demo, project, monkeypatch):
    run, path, _, out = demo
    source = project.series("example").subject_dir / "templates/demo.json"
    row = dict(read_json(source)[0], language="mr", prompt="कोणत्या आकाराला तीन बाजू असतात?",
               options=["चौरस", "त्रिकोण", "वर्तुळ"])
    source.write_text(json.dumps([row]), encoding="utf-8")
    settings = project.root / "config/llm.yaml"
    cfg = yaml.safe_load(settings.read_text("utf-8"))
    cfg["hybrid"].update(creative_explanation=["codex"], marathi_narration=["ollama"])
    cfg["codex"] = {"model": "test-model"}
    settings.write_text(yaml.safe_dump(cfg), encoding="utf-8")

    def explain(self, p):
        assert p["task"] == "creative_explanation" and p["correct_text"] == "त्रिकोण"
        return dict(slide_id=p["slide_id"], input_hash=p["input_hash"], why="त्रिकोणाला तीन बाजू असतात.")

    def narrate(self, p):
        assert p["task"] == "marathi_narration"
        phrases = [dict(item, text="त्रिकोणाच्या तीन बाजू मोजून पाहा.") if item["cue"] == "why"
                   else item for item in p["phrases"]]
        return dict(slide_id=p["slide_id"], input_hash=p["input_hash"], phrases=phrases)

    monkeypatch.setattr("vlp.script.codex.Codex.generate", explain)
    monkeypatch.setattr("vlp.script.ollama.Ollama.generate", narrate)
    assert run("script", "--provider", "hybrid") == 0
    lesson = read_json(path)
    slide = lesson["slides"][1]
    assert slide["answer"] == 2 and slide["options"] == row["options"]
    assert slide["why"] == "त्रिकोणाला तीन बाजू असतात."
    assert slide["say"][-1]["text"] == "त्रिकोणाच्या तीन बाजू मोजून पाहा."
    assert [step["model"] for step in lesson["meta"]["enrichment"]][:2] == ["test-model", "demo"]
    assert run("review") == 0 and "llm_script" in (out / "review.md").read_text("utf-8")


@pytest.mark.parametrize("change", ["key", "lesson"])
def test_concurrent_change(demo, monkeypatch, change):
    run, path, key, _ = demo
    base = path.read_bytes()

    def reply(self, p):
        if change == "key":
            key.write_text('{"answers":{"1":1}}', encoding="utf-8")
        else:
            path.write_bytes(base + b" ")
        return dict(slide_id=p["slide_id"], input_hash=p["input_hash"], why="Reason.")

    monkeypatch.setattr("vlp.script.ollama.Ollama.generate", reply)
    assert run("script", "--provider", "hybrid") == 2
    assert path.read_bytes() == (base if change == "key" else base + b" ")


@pytest.mark.parametrize("name", ["codex", "ollama"])
def test_direct_plan_and_invalid_answer(demo, name, monkeypatch):
    run, path, _, _out = demo
    target = "vlp.script." + name + "." + name.capitalize() + ".generate"
    original = read_json(path)

    def fake(self, payload):
        assert "research_file" not in payload["brief"]
        if payload["task"] == "plan":
            return {"markdown": "[Slide 1] id=hook\n[Slide 2] id=shape\n[Slide 3] id=recap"}
        return original

    monkeypatch.setattr(target, fake)
    assert run("script", "--provider", name, "--plan-only") == 0
    assert run("script", "--provider", name, "--use-plan") == 0
    saved = path.read_bytes()
    assert read_json(path)["meta"]["generated_by"] == name
    original["slides"][1]["answer"] = 1
    assert run("script", "--provider", name) == 2 and saved == path.read_bytes()
