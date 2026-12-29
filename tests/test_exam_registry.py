from pathlib import Path

import pytest
import yaml

from vlp.lessons.exam_registry import RegistryError, load_level, load_registry
from vlp.sources.fetch import Scope, _paper_subjects
from vlp.sources.ingest import KnownTree


def write(path, **data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data), encoding="utf8")


@pytest.fixture
def level(tmp_path):
    folder = tmp_path / "demo" / "junior"
    write(folder.parent / "exam.yaml", medium="english", resources={"book": True})
    write(folder / "class.yaml", papers=["first", "second"], subjects=["maths"])
    write(folder / "first" / "paper.yaml", subjects={"maths": {}})
    return folder


def snapshot(root: Path):
    return {p: p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


def test_legacy(level, tmp_path):
    before = snapshot(tmp_path)
    (item,) = load_registry(tmp_path)
    assert item.stages == () and item.resolve("first").stage is None
    assert item.admission_level is item.preparation_level is item.exam_year is None
    assert item.resolve("second").subjects == ("maths",)
    assert item.medium == ("english",)
    assert item.conflicts == ()
    assert snapshot(tmp_path) == before
    assert _paper_subjects(tmp_path, Scope("demo", "junior", "english")) == [(p.id, s) for p in item.papers for s in p.subjects]
    assert KnownTree.load(tmp_path).papers_by_subject["demo", "junior", "maths"] == {"first"}


def test_distinct_stages(level, tmp_path):
    write(
        level / "class.yaml",
        papers=["first", "second"],
        stages=["local", "final"],
        preparation_level="V",
        admission_level="VI",
        medium=["english", "marathi"],
        exam_year=2027,
        academic_year="2026-27",
        syllabus_version="v2",
        resources={"key": True},
    )
    for pid, stage in zip(["first", "second"], ["local", "final"], strict=True):
        write(
            level / pid / "paper.yaml",
            name="Theory",
            stage=stage,
            subjects={"maths": {}},
            sections={"arithmetic": "maths"},
            sets=["A", "B"],
            resources={"book": False},
        )
    item = load_level(tmp_path, "demo", "junior")
    assert (item.preparation_level, item.admission_level, item.exam_year) == ("V", "VI", 2027)
    assert (item.academic_year, item.syllabus_version, item.medium) == ("2026-27", "v2", ("english", "marathi"))
    assert item.resolve("Theory", "local").id == "first"
    paper = item.resolve("Theory", "final")
    assert paper == item.resolve("second")
    assert paper.sections == {"arithmetic": "maths"} and paper.sets == ("A", "B")
    assert paper.resources == {"book": False, "key": True}
    assert item.resources["book"] is True
    with pytest.raises(RegistryError, match="ambiguous"):
        item.resolve("Theory")
    with pytest.raises(RegistryError, match="unknown"):
        item.resolve("first", "final")


@pytest.mark.parametrize(
    "field,value",
    [
        ("papers", ["../escape"]),
        ("papers", ["a", "a"]),
        ("papers", "first"),
        ("stages", ["a", "a"]),
        ("medium", [""]),
        ("exam_year", True),
        ("academic_year", 2027),
        ("syllabus_version", None),
        ("resources", {"book": "yes"}),
    ],
)
def test_invalid_level(field, value, level, tmp_path):
    write(level / "class.yaml", **{"papers": ["first"], field: value})
    with pytest.raises(RegistryError):
        load_registry(tmp_path)


@pytest.mark.parametrize(
    "data",
    [
        {"stage": "missing"},
        {"sections": {"part": "unknown"}},
        {"sets": ["A", "A"]},
        {"subjects": "maths"},
        {"name": "second"},
        {"sections": []},
    ],
)
def test_invalid_paper(data, level, tmp_path):
    write(level / "first" / "paper.yaml", **data)
    with pytest.raises(RegistryError):
        load_registry(tmp_path)


def test_profile_review(level, tmp_path):
    write(
        level / "exam-profile.yaml",
        version=1,
        id="demo",
        exam="demo",
        name="Demo",
        papers=[
            {"id": "first", "source": "fixture", "sections": [{"subject": "science"}]},
            {"id": "missing", "source": "fixture"},
        ],
        lesson_sections={"science": ["hook"]},
        medium="marathi",
        medium_source="fixture",
        **{"class": "junior"},
    )
    (item,) = load_registry(tmp_path)
    assert len(item.conflicts) == 3
    assert item.resolve("first").subjects == ("maths",)
    assert item.medium == ("english",)
