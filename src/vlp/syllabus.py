"""Opt-in subject syllabus, linked to template slides by stable objective IDs."""

import re
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.figures import safe_path
from vlp.lesson import SLIDE_ID, Lesson, LessonError
from vlp.manifest import EpisodeState
from vlp.textbook import open_pdf, page_text
from vlp.util import read_json, sha256_file, sha256_json

Row = dict[str, Any]
STAGES = ("Uncovered", "Planned", "Generated", "Reviewed", "Approved", "Published")
LINE = re.compile(r"(\d+(?:\.\d+)*|[a-zA-Z][\w-]*)[.)]\s+(.+)")


def extract(text: str) -> list[Row]:
    """Read numbered objectives. Unknown lines fail visibly instead of shrinking the denominator."""
    result: dict[str, Row] = {}
    topic = ""
    subject_weight = None
    for line, raw in enumerate(text.splitlines(), 1):
        raw = raw.strip()
        if not raw:
            continue
        if match := re.fullmatch(r"(?:Subject weight|भारांश)\s*=\s*(\d+(?:\.\d+)?)%", raw):
            if subject_weight is not None or float(match[1]) > 100:
                raise LessonError("Check the subject weight.")
            subject_weight = float(match[1])
            continue
        if raw.startswith("# "):
            topic = raw[2:].strip()
            continue
        match = LINE.fullmatch(raw)
        if not match or match[1] in result:
            raise LessonError(f"Syllabus line {line} needs a unique numbered objective.")
        key, title = match.groups()
        weight = re.search(r"\s+\[(\d+(?:\.\d+)?)%\]$", title)
        percent = float(weight[1]) if weight else None
        if percent is not None and percent > 100:
            raise LessonError(f"Invalid weight at syllabus line {line}.")
        label = title[:weight.start()].strip() if weight else title
        if not label or re.search(r"\[[^\]]*%\]$", label):
            raise LessonError(f"Invalid objective or weight at syllabus line {line}.")
        parent = key.rpartition(".")[0]
        if parent and parent not in result:
            raise LessonError(f"Missing parent {parent} at syllabus line {line}.")
        result[key] = dict(id=key, line=line, topic=result[parent]["topic"] if parent else topic or label,
                           subtopic=label if parent or topic else "", objective=label, weight=percent)
    if not result:
        raise LessonError("No syllabus objectives extracted. Check the source text.")
    return [dict(row, subject_weight=subject_weight) for row in result.values()]


def _document(path: Path) -> list[str]:
    if path.suffix.lower() != ".pdf":
        return path.read_text(encoding="utf-8-sig").split("\f")
    with open_pdf(path) as doc:
        return [page_text(doc, i + 1, allow_ocr=False)[0] for i in range(doc.page_count)]


def curriculum(series: Series) -> list[Row]:
    folder = series.subject_dir
    ref = f"templates/{series.name}.syllabus.json"
    if not (folder / ref).exists():
        return []
    try:
        mapping = read_json(safe_path(folder, ref))
        name = mapping["source"]
        if not re.fullmatch(r"[^/\\]+\.(?:txt|md|pdf)", name):
            raise LessonError("Expected a local syllabus filename.")
        source = safe_path(folder, f"syllabus/{name}")
        pages = _document(source)
        if not all(page.strip() for page in pages):
            raise LessonError("Check the empty syllabus page before mapping objectives.")
        rows = extract("\n".join(pages))
        files: dict[Path, tuple[str, int]] = {}
        digest = sha256_file(source)
        links = mapping.get("objectives", {})
        keys = {r["id"] for r in rows}
        if not isinstance(links, dict) or links.keys() - keys:
            raise LessonError("Unknown syllabus objective in the mapping.")
        dependencies: TopologicalSorter[str] = TopologicalSorter()
        episodes = {e["id"] for e in series.data["episodes"]}
        for row in rows:
            key = row["id"]
            link = links.get(key, {})
            if not isinstance(link, dict) or link.keys() - {"requires", "lessons"}:
                raise LessonError(f"Invalid syllabus mapping for {key}.")
            requires = link.get("requires", [])
            if not isinstance(requires, list) or set(requires) - keys:
                raise LessonError(f"Unknown prerequisite for {key}.")
            dependencies.add(key, *requires)
            lessons = link.get("lessons", {})
            if not isinstance(lessons, dict) or lessons.keys() - episodes:
                raise LessonError(f"Unknown episode for {key}.")
            evidence: Row = {}
            for episode, slides in lessons.items():
                if not isinstance(slides, dict) or not slides:
                    raise LessonError(f"Map objective {key} to at least one teaching slide.")
                evidence[episode] = {}
                for sid, item in slides.items():
                    if not SLIDE_ID.fullmatch(sid) or sid in {"hook", "recap"} or item["role"] not in {
                        "explanation", "example", "practice", "reading", "vocabulary", "revision"
                    }:
                        raise LessonError(f"Invalid teaching slide for {episode}.")
                    path = safe_path(series.sources_root, item["source"])
                    if type(item["page"]) is not int or item["page"] < 1 or path.suffix.lower() not in {
                        ".txt", ".md", ".pdf"
                    }:
                        raise LessonError(f"Invalid teaching reference for {episode}/{sid}.")
                    if path not in files:
                        if path.suffix.lower() == ".pdf":
                            with open_pdf(path) as book:
                                count = book.page_count
                        else:
                            count = len(_document(path))
                        files[path] = sha256_file(path), count
                    sha, count = files[path]
                    if item["page"] > count:
                        raise LessonError(f"Source page missing for {episode}/{sid}.")
                    evidence[episode][sid] = dict(role=item["role"], source=item["source"], page=item["page"],
                                                  checksum=sha)
            row.update(source=name, checksum=digest, requires=requires, lessons=evidence)
        dependencies.prepare()
        return rows
    except CycleError as exc:
        raise LessonError("Syllabus prerequisites form a cycle.") from exc
    except LessonError:
        raise
    except (OSError, KeyError, TypeError, AttributeError, ValueError, RuntimeError) as exc:
        raise LessonError("Check the syllabus map, episode IDs and local evidence files.") from exc


def objectives(rows: list[Row], episode: str) -> list[Row]:
    return [{**{k: v for k, v in row.items() if k != "lessons"}, "slides": deepcopy(row["lessons"][episode])}
            for row in rows if episode in row["lessons"]]


def attach(series: Series, episode: str, data: Row) -> None:
    targets = objectives(curriculum(series), episode)
    if not targets:
        return
    slides = {s["id"]: s for s in data["slides"]}
    for target in targets:
        for sid, evidence in target["slides"].items():
            if sid not in slides:
                raise LessonError(f"Objective {target['id']} references missing slide {sid}.")
            slide = slides[sid]
            if evidence["role"] == "practice" and "question_ref" not in slide:
                raise LessonError(f"Practice slide {sid} needs a question reference.")
            slide.setdefault("objective_refs", []).append(target["id"])
            if "question_ref" in slide:
                evidence["question_ref"] = slide["question_ref"]
    template = safe_path(series.subject_dir, f"templates/{episode}.json")
    data.setdefault("meta", {}).update(syllabus=targets, learning_objectives=[r["objective"] for r in targets],
                                       template_sha256=sha256_file(template))


def current(series: Series, episode: str, lesson: Lesson, rows: list[Row]) -> bool:
    expected = objectives(rows, episode)
    recorded = (lesson.data.get("meta") or {}).get("syllabus")
    if not expected:
        return not recorded
    template = safe_path(series.subject_dir, f"templates/{episode}.json")
    if not template.is_file() or sha256_file(template) != lesson.data.get("meta", {}).get("template_sha256"):
        return False
    # Question references are derived from the lesson, never supplied by the syllabus map.
    slides = {s.get("id"): s for s in lesson.slides}
    for target in expected:
        for sid, evidence in target["slides"].items():
            if sid not in slides or target["id"] not in slides[sid].get("objective_refs", []):
                return False
            if "question_ref" in slides[sid]:
                evidence["question_ref"] = slides[sid]["question_ref"]
    return sha256_json(expected) == sha256_json(recorded)


def coverage(series: Series, states: dict[str, EpisodeState]) -> list[Row]:
    rows = curriculum(series)
    stages: dict[str, int] = {}
    for episode in {ep for row in rows for ep in row["lessons"]}:
        stages[episode] = 1
        state = states.get(episode)
        if state and state.imported:
            continue
        try:
            lesson = Lesson.load(series.lesson_path(episode))
            if (lesson.data.get("meta") or {}).get("status") == "draft" or not current(series, episode, lesson, rows):
                continue
            stages[episode] = 2
            if state and state.data["hashes"].get("lesson") == lesson.sha256():
                if state.at_least("approved"):
                    stages[episode] = 5 if state.state == "uploaded" else 4
                elif state.at_least("reviewed"):
                    stages[episode] = 3
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            continue
    fields = ("id", "topic", "subtopic", "objective", "weight", "subject_weight", "requires", "line", "source")
    return [{**{k: row[k] for k in fields},
             "episodes": {ep: STAGES[stages[ep]] for ep in row["lessons"]},
             "stage": STAGES[max((stages[ep] for ep in row["lessons"]), default=0)]} for row in rows]
