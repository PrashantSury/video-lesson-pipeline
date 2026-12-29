"""Read-only view of existing source YAML. Folder IDs remain the storage keys."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vlp.sources.fetch import read_yaml_strict

from .exam_profiles import load_exam_profile


class RegistryError(ValueError):
    """An invalid definition or an unresolved paper reference."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise RegistryError(f"{field}: expected non-empty text without surrounding whitespace")
    return value


def _names(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise RegistryError(f"{field}: expected a non-empty list")
    names = tuple(_text(item, field) for item in value)
    if len(set(names)) != len(names):
        raise RegistryError(f"{field}: duplicate entry")
    return names


def _child(parent: Path, name: str) -> Path:
    _text(name, str(parent))
    if name in (".", "..") or any(c in name for c in r"/\:") or name.endswith("."):
        raise RegistryError(f"{parent}: invalid component {name!r}")
    path = parent / name
    if path.resolve().parent != parent.resolve() or path.resolve().name != name:
        raise RegistryError(f"{path}: redirected path")
    return path


def _optional(data: dict, key: str, path: Path) -> str | None:
    return _text(data[key], f"{path}: {key}") if key in data else None


def _resources(data: dict, path: Path) -> dict[str, bool]:
    requirements = data.get("resources", {})
    if not isinstance(requirements, dict) or any(type(v) is not bool for v in requirements.values()):
        raise RegistryError(f"{path}: resources must map names to booleans")
    return {_text(k, f"{path}: resources"): v for k, v in requirements.items()}


@dataclass(frozen=True)
class Paper:
    id: str
    name: str
    stage: str | None
    subjects: tuple[str, ...]
    sections: dict[str, str]
    sets: tuple[str, ...]
    resources: dict[str, bool]


@dataclass(frozen=True)
class Level:
    exam: str
    level: str
    preparation_level: str | None
    admission_level: str | None
    medium: tuple[str, ...]
    exam_year: int | None
    academic_year: str | None
    syllabus_version: str | None
    stages: tuple[str, ...]
    papers: tuple[Paper, ...]
    resources: dict[str, bool]
    conflicts: tuple[str, ...]

    def resolve(self, reference: str, stage: str | None = None) -> Paper:
        matches = [p for p in self.papers if reference in (p.id, p.name) and (stage is None or p.stage == stage)]
        if len(matches) != 1:
            reason = "ambiguous" if matches else "unknown"
            raise RegistryError(f"{self.exam}/{self.level}: {reason} paper {reference!r} in stage {stage!r}")
        return matches[0]


def _paper(folder: Path, paper_id: str, subjects: tuple[str, ...], stages: tuple[str, ...], resources: dict) -> Paper:
    path = _child(_child(folder, paper_id), "paper.yaml")
    data = read_yaml_strict(path)
    stage = _optional(data, "stage", path)
    if stage is not None and stage not in stages:
        raise RegistryError(f"{path}: undeclared stage {stage!r}")
    mapping = data.get("subjects", {})
    if not isinstance(mapping, dict):
        raise RegistryError(f"{path}: subjects must be a mapping")
    names = _names(list(mapping), f"{path}: subjects") if mapping else subjects
    if not names:
        raise RegistryError(f"{path}: missing subjects")
    sections = data.get("sections", {})
    if not isinstance(sections, dict):
        raise RegistryError(f"{path}: sections must map section IDs to subjects")
    for key, subject in sections.items():
        _text(key, f"{path}: sections")
        if subject not in names:
            raise RegistryError(f"{path}: section {key} references unknown subject {subject!r}")
    sets = _names(data["sets"], f"{path}: sets") if "sets" in data else ()
    return Paper(
        paper_id, _optional(data, "name", path) or paper_id, stage, names, sections, sets, resources | _resources(data, path)
    )


def _conflicts(root: Path, exam: str, level: str, papers: tuple[Paper, ...], medium: tuple[str, ...]) -> tuple[str, ...]:
    path = _child(root / exam / level, "exam-profile.yaml")
    if not path.is_file():
        return ()
    profile = load_exam_profile(root, exam, level)
    issues = []
    languages = profile.data.get("medium", "unknown")
    if isinstance(languages, str):
        languages = [languages]
    if medium and any(lang != "unknown" and lang not in medium for lang in languages):
        issues.append(f"{path}: review profile medium {languages} against configured {medium}")
    by_id = {p.id: p for p in papers}
    for item in profile.papers:
        paper = by_id.get(item["id"])
        if paper is None:
            issues.append(f"{path}: unknown paper {item['id']}")
            continue
        subjects = {section["subject"] for section in item.get("sections", [])}
        if subjects and subjects != set(paper.subjects):
            issues.append(f"{path}: {paper.id} profile subjects {sorted(subjects)} differ from {paper.subjects}")
    return tuple(issues)


def load_level(root: Path, exam: str, level: str) -> Level:
    """Read one level without creating folders, a catalog or default stages."""
    directory = _child(root, exam)
    folder = _child(directory, level)
    exam_path = _child(directory, "exam.yaml")
    path = _child(folder, "class.yaml")
    definitions = read_yaml_strict(exam_path)
    data = read_yaml_strict(path)
    ids = _names(data.get("papers"), f"{path}: papers")
    if len({pid.casefold() for pid in ids}) != len(ids):
        raise RegistryError(f"{path}: paper folders differ only by case")
    subjects = _names(data["subjects"], f"{path}: subjects") if "subjects" in data else ()
    stages = _names(data["stages"], f"{path}: stages") if "stages" in data else ()
    year = data.get("exam_year")
    if "exam_year" in data and (type(year) is not int or not 1000 <= year <= 9999):
        raise RegistryError(f"{path}: exam_year must be a four-digit integer")
    medium: tuple[str, ...] = ()
    for source, file in ((definitions, exam_path), (data, path)):
        if "medium" in source:
            value = source["medium"]
            medium = _names([value] if isinstance(value, str) else value, f"{file}: medium")
    resources = _resources(definitions, exam_path) | _resources(data, path)
    papers = tuple(_paper(folder, pid, subjects, stages, resources) for pid in ids)
    seen = set()
    for paper in papers:
        key = paper.stage, paper.name
        if key in seen or (paper.name != paper.id and paper.name in ids):
            raise RegistryError(f"{path}: ambiguous paper {paper.name!r} in stage {paper.stage!r}")
        seen.add(key)
    return Level(
        exam,
        level,
        _optional(data, "preparation_level", path),
        _optional(data, "admission_level", path),
        medium,
        year,
        _optional(data, "academic_year", path),
        _optional(data, "syllabus_version", path),
        stages,
        papers,
        resources,
        _conflicts(root, exam, level, papers, medium),
    )


def load_registry(root: Path) -> tuple[Level, ...]:
    """Enumerate configured exam and level pairs in stable order."""
    return tuple(
        load_level(root, path.parent.parent.name, path.parent.name)
        for path in sorted(root.glob("*/*/class.yaml"))
        if (path.parent.parent / "exam.yaml").is_file()
    )
