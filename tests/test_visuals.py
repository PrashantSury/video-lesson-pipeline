import sys

import pytest

from vlp.figures import figures, verification
from vlp.lessons.lesson import LessonError
from vlp.util import read_json


def test_batch(visual, capsys):
    v = visual
    bad = dict(v.d, id="absent", source="missing.pdf", name="bad.png")
    v.save(v.d, bad)
    assert v.run("crop", "--all", dry=True) == 1
    assert not v.png.parent.exists() and not v.lesson.with_suffix(".figures.status.json").exists()
    capsys.readouterr()
    assert v.run("crop", "--all") == 1
    log = capsys.readouterr().out
    assert log.index("absent:") < log.index("part:") and "prepared=1" in log and "failed=1" in log
    side = v.png.with_suffix(".provenance.json")
    old = side.read_bytes()
    assert v.run("list") == 0
    assert "absent: failed" in capsys.readouterr().out
    (v.root / "missing.pdf").write_bytes(v.source.read_bytes())
    assert v.run("crop", "--pending-only") == 0
    assert not (v.png.parent / "bad.png").exists()
    assert v.run("crop", "--retry-failed") == 0
    assert (v.png.parent / "bad.png").exists()
    assert v.run("crop", "--all") == 0 and side.read_bytes() == old
    assert v.run("crop", "--all", "--dpi", "200") == 1
    assert "stale=2" in capsys.readouterr().out
    assert v.run("crop", "--all", "--dpi", "200", "--force") == 0
    assert read_json(side)["dpi"] == 200
    v.png.write_bytes(b"edited")
    assert v.run("list") == 0
    assert "part: stale" in capsys.readouterr().out
    assert v.run("crop", "--all", "--name", "override.png") == 2


def test_preview(visual):
    from vlp.figures.figure_preview import preview

    v = visual
    name = "\u092e\u0930\u093e\u0920\u0940.pdf"
    v.source.rename(v.root / name)
    v.save(dict(v.d, source=name))
    assert v.run("crop", "--all") == 0
    original = {p: p.read_bytes() for p in v.png.parent.iterdir()}
    sheet = v.out / "figures-contact-sheet.png"
    assert v.run("preview", "--lines", dry=True) == 0 and not sheet.exists()
    report = preview(v.series, "ex01", lines=True, dry_run=False)
    assert not report.missing_glyphs
    assert sheet.read_bytes() != (v.out / "figures-lines.png").read_bytes()
    assert all(p.read_bytes() == data for p, data in original.items())


VERIFY = ["verify", "--directive", "part", "--by", "Tester", "--rights-basis", "permission", "--rights-note", "Synthetic only"]
REJECT = ["reject", "--directive", "part", "--reason", "wrong line"]


def terminal(monkeypatch, typed="part"):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: typed)


def test_guard(visual, monkeypatch, capsys):
    v = visual
    assert v.run("crop", "--all") == 0
    target = v.png.with_suffix(".verification.json")
    for action in (VERIFY, REJECT):
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
        assert v.run(*action) == 2
        assert v.run(*action, dry=True) == 0
        terminal(monkeypatch, "wrong")
        assert v.run(*action) == 2
        assert not target.exists()
    assert "sidecar_sha256=" in capsys.readouterr().out

    def changed(prompt):
        v.png.write_bytes(b"changed")
        return "part"

    monkeypatch.setattr("builtins.input", changed)
    assert v.run(*VERIFY) == 2 and not target.exists()


@pytest.fixture
def verified(visual, monkeypatch):
    terminal(monkeypatch)
    assert visual.run("crop", "--all") == 0
    assert visual.run(*VERIFY) == 0
    return visual


def test_lifecycle(verified):
    v = verified

    def evidence():
        return verification.inspect(v.lesson, v.root, v.d)

    original = evidence()
    assert original.verification == "verified" and original.record["by"] == "Tester"
    assert original.record["rights_note"] == "Synthetic only"
    assert all(original.record["confirmations"].values())
    for file in (v.png, v.source, v.png.with_suffix(".provenance.json")):
        prior = file.read_bytes()
        file.write_bytes(prior + b" ")
        assert evidence().verification == "stale verification"
        file.write_bytes(prior)
    plan = dict(markdown="[Slide 1] id=read", figures=[v.d])
    figures.save_plan(v.lesson, v.root, plan)
    with pytest.raises(LessonError, match="verification"):
        figures.save_plan(v.lesson, v.root, dict(plan, figures=[dict(v.d, verification=original.record)]))
    assert evidence() == original
    assert v.run("crop", "--directive", "part") == 2
    assert v.run("crop", "--all", "--force") == 0
    assert evidence().verification == "stale verification"
    assert v.run(*REJECT) == 0
    assert evidence().verification == "rejected"
    assert v.run(*VERIFY) == 2
    assert v.run("crop", "--all", "--force") == 0
    assert evidence().verification == "rejected"
    assert v.run(*VERIFY) == 0 and evidence().verification == "verified"


def test_generator(verified, monkeypatch, lesson_data):
    from copy import deepcopy

    from vlp.pipeline import Pipeline
    from vlp.script.providers import ScriptProvider

    v = verified
    ids = ["intro", "read", "flow", "quiz", "try", "end"]
    for slide, ident in zip(lesson_data["slides"], ids, strict=True):
        slide["id"] = ident
    lesson_data["slides"][1]["figure"] = "piece.png"
    v.lesson.with_suffix(".slide-plan.md").write_text("\n".join(f"[Slide {n}] id={sid}" for n, sid in enumerate(ids, 1)))
    sent = []

    class Fake(ScriptProvider):
        name = "openai"

        def generate(self, instructions, brief):
            sent.append(brief["verified_figures"])
            return deepcopy(lesson_data)

    monkeypatch.setattr("vlp.pipeline.get_provider", lambda *_: Fake())
    pipe = Pipeline(v.series)

    def generate():
        pipe.script("ex01", provider="openai", offline=True, use_plan=True)

    generate()
    saved = v.lesson.read_bytes()
    (entry,) = sent[-1]
    assert entry == dict(
        filename="piece.png",
        slide="read",
        role="poem",
        purpose="reading",
        figure_layout="left",
        source={"page": 1, "type": "pdf"},
        line_ids=["line-01"],
        warnings=["crop under 600 px wide"],
    )
    lesson_data["slides"][0]["id"] = "different"
    with pytest.raises(LessonError, match="preserve"):
        generate()
    lesson_data["slides"][0]["id"] = "intro"
    lesson_data["slides"][1]["figure"] = "other.png"
    with pytest.raises(LessonError, match="unknown"):
        generate()
    lesson_data["slides"][1]["figure"] = "piece.png"
    assert v.run(*REJECT) == 0
    with pytest.raises(LessonError, match="rejected"):
        generate()
    assert sent[-1] == []
    assert v.run("crop", "--all", "--force") == 0 and v.run(*VERIFY) == 0
    v.source.write_bytes(b"edit")
    with pytest.raises(LessonError, match="stale"):
        generate()
    assert sent[-1] == [] and v.lesson.read_bytes() == saved


def test_manual(visual, lesson_data):
    from vlp.pipeline import Pipeline
    from vlp.script.visuals import inventory
    from vlp.util import atomic_write_json

    v = visual
    assert v.run("crop", "--all") == 0
    assert inventory(v.lesson, v.root) == []
    pipe = Pipeline(v.series)
    before = v.lesson.read_bytes()
    with pytest.raises(LessonError, match="unknown slide"):
        pipe.script("ex01", provider="manual")
    assert v.lesson.read_bytes() == before
    v.save()
    lesson_data["slides"][1]["figure"] = "hand.png"
    v.png.rename(v.png.parent / "hand.png")
    atomic_write_json(v.lesson, lesson_data)
    before = v.lesson.read_bytes()
    pipe.script("ex01", provider="manual")
    assert v.lesson.read_bytes() == before


def test_figure_review(verified, lesson_data):
    from vlp.lessons.lesson import Lesson
    from vlp.qa.review import review

    v = verified
    lesson_data["slides"][1].update(id="read", figure="piece.png")
    lesson = Lesson(v.lesson, lesson_data)

    def item():
        result = review(lesson, v.series.style(), v.root, "cards", v.series.project.root)
        assert not result.errors
        (entry,) = [i for i in result.items if i["kind"] == "figure"]
        assert entry["signed_off"] is None and "THIS slide" in entry["detail"]
        return entry

    first = item()
    assert "demo.pdf PDF page 1, verified by Tester" in first["detail"]
    assert item() == first
    decision = v.png.with_suffix(".verification.json")
    prior = decision.read_bytes()
    decision.write_bytes(prior + b" ")
    assert item()["id"] == first["id"] and item()["fingerprint"] != first["fingerprint"]
    decision.write_text("{}")
    assert "malformed verification" in item()["detail"]
    decision.unlink()
    assert "unverified" in item()["detail"]
    side = v.png.with_suffix(".provenance.json")
    side.write_bytes(side.read_bytes() + b" ")
    decision.write_bytes(prior)
    assert "stale verification" in item()["detail"]
    v.png.write_bytes(v.png.read_bytes() + b" ")
    assert "stale provenance" in item()["detail"]
    side.write_text("{")
    assert "malformed provenance" in item()["detail"]
    side.unlink()
    assert "no provenance" in item()["detail"]


def test_figure_sync(verified, lesson_data):
    from vlp.manifest import EpisodeState
    from vlp.pipeline import Pipeline
    from vlp.qa.review import figure_items
    from vlp.util import atomic_write_json

    v = verified
    pipe = Pipeline(v.series)
    lesson_data["slides"][1].update(id="read", figure="piece.png")
    atomic_write_json(v.lesson, lesson_data)
    lesson = pipe.lesson("ex01")
    original = lesson.sha256()
    items = figure_items(lesson, v.root)

    # Exercise rollback on a detached in-memory state only.
    def previous():
        return EpisodeState(
            pipe.store, "ex01", dict(state="approved", approval={}, hashes=dict(lesson=original), needs_review=items)
        )

    state = previous()
    assert v.run(*REJECT) == 0
    pipe.sync(state)
    assert state.state == "scripted" and "approval" not in state.data
    state = previous()
    v.png.write_bytes(v.png.read_bytes() + b"changed")
    assert lesson.sha256() != original
    pipe.sync(state)
    assert state.state == "scripted" and "approval" not in state.data


def test_review_snapshot(verified, lesson_data, monkeypatch):
    from vlp.pipeline import Pipeline
    from vlp.util import atomic_write_json

    v = verified
    lesson_data["slides"][1].update(id="read", figure="piece.png")
    atomic_write_json(v.lesson, lesson_data)
    pipe = Pipeline(v.series)
    pipe.script("ex01", provider="manual")
    monkeypatch.setattr(Pipeline, "_layout_errors", lambda *_: [])
    snapshot = pipe.store.path.stat().st_mtime_ns

    def figures_only(pipeline):
        return [i for i in pipeline.review("ex01")["needs_review"] if i["kind"] == "figure"]

    first = figures_only(Pipeline(v.series, dry_run=True))
    assert len(first) == 1 and pipe.store.path.stat().st_mtime_ns == snapshot
    assert not (v.out / "review.md").exists()
    assert figures_only(pipe) == figures_only(pipe) == first
    assert (v.out / "review.md").read_text(encoding="utf8").count("figure-id-read") == 1


def test_number_margin(visual):
    from PIL import Image

    from vlp.figures.figure_preview import overlay
    from vlp.render.text import FontBook

    thumb = Image.new("RGB", (200, 60), "white")
    thumb.putpixel((5, 5), (0, 0, 0))
    marked = overlay(thumb, [{"box": [0, 0, 1, 1]}], FontBook(visual.series.style(), "cards"))
    margin = marked.width - thumb.width
    assert margin > 0 and marked.getpixel((margin + 5, 5)) == (0, 0, 0)
    assert marked.getpixel((3, 30)) == (155, 51, 0)
