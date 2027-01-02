"""Planner loading reuses unchanged YAML and PDF reads instead of repeating them for every sub-topic."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import yaml

from vlp.config import Project
from vlp.dashboard import series_setup
from vlp.dashboard.planner import Plan
from vlp.sources import boards, source_pages
from vlp.yaml_cache import load_yaml_cached

REPO = Path(__file__).resolve().parents[1]
SERIES = "class4-scholarship-marathi"


def _project(tmp_path: Path) -> Project:
    (tmp_path / "config").mkdir()
    (tmp_path / "content" / "series").mkdir(parents=True)
    # Local PDFs and keys must not change the evidence available in a fixture.
    for config in (REPO / "sources" / "msce-scholarship").rglob("*.yaml"):
        if config.name in {"exam.yaml", "class.yaml", "paper.yaml"}:
            target = tmp_path / config.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(config, target)
    for name in (SERIES, "msce-scholarship-class-4-paper-1-maths"):
        src = REPO / "content" / "series" / f"{name}.yaml"
        if src.is_file():
            shutil.copy(src, tmp_path / "content" / "series" / src.name)
    return Project(tmp_path)


def _load(project: Project, key: str) -> dict:
    series_setup.discover_series_from_sources(project)
    return Plan(project, key).snapshot()


def test_series_menu_refreshes_after_external_edit(tmp_path: Path) -> None:
    project = _project(tmp_path)
    other = tmp_path / "content/series/other.yaml"
    other.write_text("", encoding="utf-8")
    plan = Plan(project, SERIES)

    def menu_entry() -> dict:
        return next(row for row in plan.snapshot()["series_catalog"] if row["key"] == "other")

    assert menu_entry()["invalid"]
    other.write_text("playlist: {title: Updated}", encoding="utf-8")
    assert menu_entry()["title"] == "Updated"


def test_yaml_cache_returns_fresh_copies_and_sees_file_changes(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("items: [1, 2]\n", encoding="utf-8")
    first = load_yaml_cached(path)
    first["items"].append(3)
    assert load_yaml_cached(path) == {"items": [1, 2]}
    path.write_text("items: [9]\n", encoding="utf-8")
    assert load_yaml_cached(path) == {"items": [9]}


def test_planner_repeat_load_does_not_reparse_or_rehash(tmp_path: Path, monkeypatch) -> None:
    project = _project(tmp_path)
    monkeypatch.setenv("VLP_SOURCE_PAGE_CACHE", str(tmp_path / "page-cache"))
    import pymupdf

    maths_key = "msce-scholarship-class-4-paper-1-maths"
    for key in (SERIES, maths_key):
        papers = project.series(key).subject_dir / "previous-papers"
        papers.mkdir(parents=True, exist_ok=True)
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), key)
            doc.embfile_add("fixture.txt", key.encode() * 6000)
            doc.save(papers / "sample.pdf", expand=255)
        assert (papers / "sample.pdf").stat().st_size > 100_000

    parses = {"n": 0}
    real_load = yaml.safe_load

    def counting_load(*args, **kwargs):
        parses["n"] += 1
        return real_load(*args, **kwargs)

    monkeypatch.setattr(yaml, "safe_load", counting_load)
    hashes = {"n": 0}
    real_sha = hashlib.sha256

    def counting_sha(*args, **kwargs):
        data = args[0] if args else kwargs.get("data", b"")
        if len(data) > 100_000:  # whole-PDF reads only; short revision hashes are not counted
            hashes["n"] += 1
        return real_sha(*args, **kwargs)

    monkeypatch.setattr(source_pages.hashlib, "sha256", counting_sha)
    # First access to a distinct subject is a cold load.
    first = _load(project, SERIES)
    _load(project, maths_key)
    assert hashes["n"] >= 1, "fixture must exercise PDF hashing before measuring reuse"
    hashes["n"] = parses["n"] = 0
    second = _load(project, SERIES)
    maths = _load(project, "msce-scholarship-class-4-paper-1-maths")

    assert hashes["n"] == 0, "unchanged PDFs were hashed again"
    # Series files and a few uncached reads remain; the hundreds of repeated exam/profile reads must not.
    assert parses["n"] < 20, f"YAML parsed {parses['n']} times on a repeat Planner load"

    def lessons(snap: dict) -> dict:
        return {row["episode"]: row.get("syllabus_lesson") for row in snap["rows"]}

    assert lessons(first) == lessons(second)
    assert first["grouped_videos"] == second["grouped_videos"]
    statuses = [v for v in lessons(second).values() if isinstance(v, dict)]
    assert statuses, "syllabus sub-topic status missing"
    assert any("MISSING" in str(v) for v in statuses)
    assert maths["series"] == "msce-scholarship-class-4-paper-1-maths"
    assert SERIES in maths["series_options"]


def test_boards_yaml_read_still_reports_invalid_yaml(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("a: [unclosed\n", encoding="utf-8")
    try:
        boards._load_yaml(bad)
    except boards.BoardError:
        pass
    else:
        raise AssertionError("invalid YAML must raise BoardError")
