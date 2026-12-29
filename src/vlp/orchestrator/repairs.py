"""Deterministic repairs confined to worker-generated template lessons."""

import re
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from vlp.delivery import chunks
from vlp.figures.figures import safe_path
from vlp.lessons.lesson import Lesson, LessonError
from vlp.script.hybrid import check_keys
from vlp.script.template import Question, parse_records
from vlp.sources import answer_keys
from vlp.util import atomic_write_json, read_json, sha256_file, sha256_json

if TYPE_CHECKING:
    from vlp.pipeline import Pipeline


def inputs(pipe: "Pipeline", name: str) -> str:
    series = pipe.series
    path = series.lesson_path(name)
    template = safe_path(series.subject_dir, f"templates/{name}.json")
    files = [series.path, template, path.with_suffix(".slide-plan.md"), path.with_suffix(".figures.json")]
    src = dict(series.data.get("sources") or {})
    exam = str(series.data.get("exam") or src.get("exam") or "").strip()
    class_ = str(series.data.get("class") or src.get("class") or "").strip()
    subject = str(series.data.get("subject") or src.get("subject") or "").strip()
    if exam and class_:
        exam_profile_path = series.sources_root / exam / class_ / "exam-profile.yaml"
        files.append(exam_profile_path)
        if exam_profile_path.is_file():
            try:
                from vlp.lessons.exam_profiles import load_exam_profile

                ep_prof = load_exam_profile(series.sources_root, exam, class_)
                for group in ep_prof.verified_questions():
                    ref = str(group.get("key") or "").strip()
                    if ref:
                        files.append(answer_keys.key_path(series.sources_root, ref))
            except Exception:
                pass
    if subject:
        files.append(series.sources_root / "subjects" / f"{subject}.yaml")
    from vlp.lessons import textbook_lesson

    try:
        _, pdf_path, _ = textbook_lesson.find_chapter(series, name)
        files.append(pdf_path)
    except (textbook_lesson.TextbookLessonError, KeyError, ValueError, OSError):
        pass
    if template.is_file():
        from vlp.lessons import exam_lesson

        if not exam_lesson.can_build_exam_lesson(series, name):
            for record in parse_records(read_json(template)).values():
                if isinstance(record, Question):
                    files.append(answer_keys.key_path(series.sources_root, record.key))
    hashes = [sha256_file(p) if p.is_file() else None for p in files]
    if (series.subject_dir / "templates" / f"{series.name}.syllabus.json").is_file():
        from vlp.sources.syllabus import curriculum, objectives

        mapped = objectives(curriculum(series), name)
        if mapped:
            hashes.append(sha256_json(mapped))
    return sha256_json(hashes)


def speech_patch(candidate: Lesson, error: LessonError) -> bool:
    """Spell only single standalone numbers in generated Marathi phrases."""
    if not str(error).startswith("lesson is invalid:") or "digits or % in 'mr' speech" not in str(error):
        return False
    words = ["शून्य", "एक", "दोन", "तीन", "चार", "पाच", "सहा", "सात", "आठ", "नऊ"]
    changed = False
    for slide in candidate.slides:
        for item in slide["say"]:
            if not isinstance(item, dict) or item.get("lang") != "mr":
                continue
            match = re.fullmatch(r"(योग्य उत्तर आहे )?([0-9०-९])", item.get("text", ""))
            if match:
                item["text"] = (match[1] or "") + words[int(match[2])]
                changed = True
    return changed


def repair_hook(pipe: "Pipeline", name: str) -> bool:
    """Wrap a generated hook title once, keeping every word and the original narration."""
    out = pipe.ep_dir(name)
    evidence = out / "generated-input.json"
    if not evidence.is_file() or pipe.tts_provider != "silent":
        return False
    expected = read_json(evidence)
    lesson = pipe.lesson(name)
    if any("figure" in s for s in lesson.slides) or lesson.data.get("meta", {}).get("generated_by") != "template":
        return False
    hook = lesson.slides[0]
    if hook.get("id") != "hook" or hook["kind"] != "hook" or hook["title"] != lesson.data["title"]:
        return False
    title = hook["title"]
    spaces = [i for i, c in enumerate(title) if c == " "]
    if not spaces or any(c in title for c in "[]{}"):
        return False

    def guard() -> None:
        if (
            sha256_file(lesson.path) != expected["lesson"]
            or inputs(pipe, name) != expected["inputs"]
            or chunks.load_custom(out / "chunks")
            or ((out / "final.mp4").exists() and any(row["status"] != "cached" for row in pipe.chunks_list(name)))
        ):
            raise LessonError("STALE_INPUT: generated lesson or sources changed")

    try:
        guard()
    except LessonError:
        return False
    # Reserve one correction per generated snapshot, even across worker restarts.
    marker = out / ("hook-repair-" + sha256_json(expected))
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    cut = min(spaces, key=lambda i: abs(i - len(title) / 2))
    candidate = Lesson(lesson.path, deepcopy(lesson.data))
    patched = candidate.slides[0]
    patched["title"] = title[:cut]
    patched["subtitle"] = title[cut + 1 :] + " · " + hook["subtitle"]
    pipe._validate_script(candidate)
    check_keys(candidate, pipe.series.sources_root)
    if pipe._layout_errors(candidate, pipe.style_for(candidate), pipe.theme(candidate)):
        return False
    with TemporaryDirectory(dir=out) as folder:
        (path,) = pipe.chunks_export(name, ["hook"], Path(folder))
        doc = read_json(path)
        doc["slide"] = patched
        atomic_write_json(path, doc)
        result = pipe.chunks_apply(name, [path], render=False, guard=guard)
        return bool(result.get("changed")) and not result.get("errors")
