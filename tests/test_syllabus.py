"""Synthetic learning objectives, two lessons on one topic and one uncovered prerequisite."""
import pytest
import yaml

from vlp.dashboard.planner import Plan
from vlp.lessons.lesson import LessonError
from vlp.pipeline import Pipeline
from vlp.sources.syllabus import STAGES, coverage, curriculum, extract
from vlp.util import atomic_write_json, read_json


@pytest.fixture
def mapped(project):
    path = project.root / "content/series/example.yaml"
    data = yaml.safe_load(path.read_bytes())
    data.update(language="en", episodes=[dict(id=e, topic="Triangles") for e in ("first", "second")])
    path.write_text(yaml.safe_dump(data), encoding="utf8")
    series = project.series("example")
    folder = series.subject_dir
    source = folder / "syllabus/course.md"
    source.parent.mkdir(exist_ok=True, parents=True)
    source.write_text("Subject weight = 25%\n# Geometry\n1. Count sides\n2. Recognize triangles [10%]", encoding="utf8")
    (series.sources_root / "geometry.txt").write_text("A triangle has three sides.", encoding="utf8")
    links = {}
    for episode, role in (("first", "explanation"), ("second", "example")):
        links[episode] = {"sides": dict(role=role, source="geometry.txt", page=1)}
        atomic_write_json(folder / f"templates/{episode}.json", [
            dict(kind="reading", id="sides", language="en", heading="Count the sides",
                 body=["A triangle has three sides."])
        ])
    atomic_write_json(folder / "templates/example.syllabus.json",
                      dict(source="course.md", objectives={"2": dict(requires=["1"], lessons=links)}))
    return Pipeline(series, tts_provider="silent")


def test_distinct_coverage_and_stale_source(mapped):
    pipe = mapped
    rows = coverage(pipe.series, {})
    assert [r["stage"] for r in rows] == ["Uncovered", "Planned"]
    assert rows[0]["weight"] is None and rows[1]["subject_weight"] == 25
    assert rows[1]["requires"] == ["1"] and len(rows[1]["episodes"]) == 2
    for ep in ("first", "second"):
        pipe.script(ep, provider="template", offline=True)
    lesson = pipe.lesson("first")
    assert lesson.data["meta"]["learning_objectives"] == ["Recognize triangles"]
    assert lesson.slides[1]["objective_refs"] == ["2"]
    pipe.script("first", provider="template", offline=True)
    assert lesson.sha256() == pipe.lesson("first").sha256()
    assert not pipe.review("first")["errors"]
    rows = Plan(pipe.project, "example").snapshot()["syllabus"]
    assert rows[1]["episodes"] == {"first": "Reviewed", "second": "Generated"}
    assert rows[0]["stage"] == "Uncovered"
    (pipe.series.sources_root / "geometry.txt").write_text("Changed", encoding="utf8")
    assert coverage(pipe.series, {})[1]["stage"] == "Planned"
    assert any("Syllabus" in err for err in pipe.review("first")["errors"])


@pytest.mark.parametrize(("stage", "index"), [("approved", 4), ("uploaded", 5)])
def test_coverage_reads_state_without_promoting_a_stale_lesson(mapped, stage, index):
    from types import SimpleNamespace

    from vlp.manifest import ORDER

    mapped.script("first", provider="template", offline=True)
    hashes = {"lesson": mapped.lesson("first").sha256()}
    snapshot = SimpleNamespace(imported=False, state=stage, data={"hashes": hashes},
                               at_least=lambda name: ORDER[stage] >= ORDER[name])
    assert coverage(mapped.series, {"first": snapshot})[1]["stage"] == STAGES[index]
    hashes["lesson"] = "changed"
    assert coverage(mapped.series, {"first": snapshot})[1]["stage"] == "Generated"


def test_structured_syllabus_extraction():
    rows = extract("१. आकार\n१.१. त्रिकोण [१०%]")
    assert rows[1]["topic"] == "आकार" and rows[1]["subtopic"] == "त्रिकोण"
    assert rows[1]["weight"] == 10
    for text in ("1. One\n1. Two", "lost page", "1.2. No parent", "1. Too high [101%]"):
        with pytest.raises(LessonError):
            extract(text)


def test_pdf_syllabus_and_evidence_page(mapped):
    import pymupdf

    folder = mapped.series.subject_dir
    path = folder / "templates/example.syllabus.json"
    data = read_json(path)
    data["source"] = "course.pdf"
    with pymupdf.open() as pdf:
        for text in ("1. Count sides", "2. Recognize triangles"):
            pdf.new_page().insert_text((72, 72), text)
        pdf.save(folder / "syllabus/course.pdf")
    atomic_write_json(path, data)
    assert curriculum(mapped.series)[1]["objective"] == "Recognize triangles"
    data["objectives"]["2"]["lessons"]["first"]["sides"]["page"] = 2
    atomic_write_json(path, data)
    with pytest.raises(LessonError, match="page missing"):
        curriculum(mapped.series)


def test_invalid_map_blocks_generation_without_overwriting(mapped):
    folder = mapped.series.subject_dir
    path = folder / "templates/example.syllabus.json"
    data = read_json(path)
    data["objectives"]["1"] = {"requires": ["2"]}
    atomic_write_json(path, data)
    with pytest.raises(LessonError, match="cycle"):
        curriculum(mapped.series)
    assert Plan(mapped.project, "example").snapshot()["syllabus_error"]
    del data["objectives"]["1"]
    slide = data["objectives"]["2"]["lessons"]["first"].pop("sides")
    data["objectives"]["2"]["lessons"]["first"]["missing"] = slide
    atomic_write_json(path, data)
    with pytest.raises(LessonError, match="missing slide"):
        mapped.script("first", provider="template", offline=True)
    assert not mapped.series.lesson_path("first").exists()
