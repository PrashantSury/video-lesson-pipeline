"""Resolve existing crop evidence against stable exam lesson identities."""

from __future__ import annotations

from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Any

from vlp.config import Series
from vlp.figures import figures, verification
from vlp.lessons.lesson import FIGURE_NAME, Lesson, LessonError
from vlp.util import atomic_write_json, read_json, sha256_file, sha256_json

Record = dict[str, Any]
SUPPORTED = {"text", "steps", "mcq", "practice"}
VERIFY = "A person must verify this crop and its reuse terms before rendering."
CHANGED = "The previously assigned slide has changed. Please review."


def signature(slide: Record) -> str:
    fields = (
        "kind",
        "section_id",
        "title",
        "heading",
        "body",
        "rows",
        "tip",
        "q",
        "q2",
        "options",
        "answer",
        "why",
        "points",
        "steps",
    )
    return sha256_json({k: slide[k] for k in fields if k in slide})


def match(crop: Record, slides: list[Record]) -> tuple[str, str, str]:
    page = crop.get("page")
    if crop.get("type", "pdf") != "pdf":
        return "", "none", "Choose a slide for this image source."
    if not crop.get("path") or not crop.get("checksum") or type(page) is not int or page < 1:
        return "", "none", "Source document or PDF page is missing."
    anchors = {k: crop[k] for k in ("paragraph", "stanza", "region") if crop.get(k) is not None}
    candidates = []
    for slide in slides:
        if not slide.get("content_id") or slide.get("kind") not in SUPPORTED:
            continue
        if not anchors and (
            slide["kind"] in {"mcq", "practice"} or slide.get("section_id") in {"hook", "quick_revision", "practice_mcqs"}
        ):
            continue
        for src in [slide.get("provenance"), *(slide.get("sources") or [])]:
            if not isinstance(src, dict) or src.get("location_precision", "exact") != "exact":
                continue
            if src.get("source_path") != crop["path"] or src.get("checksum") != crop["checksum"]:
                continue
            if page not in (src.get("pdf_pages") or [src.get("pdf_page")]):
                continue
            if all(src.get(key) == value for key, value in anchors.items()):
                candidates.append(slide["content_id"])
                break
    if len(candidates) > 1:
        return "", "ambiguous", "This image matches multiple slides. Choose the correct slide."
    if not candidates:
        return "", "none", "No matching slide for this source. Choose a slide."
    if anchors:
        return candidates[0], "region", "Same document, PDF page and source region."
    return candidates[0], "page", "Only eligible slide on this PDF page in the same document."


def inventory(series: Series, path: Path) -> list[Record]:
    root = series.sources_root
    crops = []
    names = set()
    figures.safe_path(path.parent, path.with_suffix(".figures.json").name)
    for directive in figures.proposals(path, root):
        evidence = verification.inspect(path, root, directive)
        names.add(directive["name"].casefold())
        crops.append(
            {
                **directive,
                "checksum": evidence.info.get("source_sha256"),
                "verified": evidence.verification == "verified",
                "state": evidence.state,
                "evidence": sha256_json([evidence.hashes, evidence.record_hash]),
                "line_ids": (
                    [line["id"] for line in evidence.info.get("lines", [])]
                    if directive.get("figure_layout") == "evidence" and evidence.verification == "verified" else []
                ),
            }
        )
    for side in sorted(path.with_suffix(".assets").glob("*.provenance.json")):
        name = side.name.removesuffix(".provenance.json") + ".png"
        if name.casefold() in names or not FIGURE_NAME.fullmatch(name):
            continue
        png = figures.asset(path, name)
        info, digest = verification.read_record(png.with_suffix(".provenance.json"))
        if not verification.valid_provenance(info) or info.get("directive_id"):
            continue
        source = figures.source_path(root, info["source"], info.get("source_type", "pdf"))
        current = (
            png.is_file()
            and source.is_file()
            and sha256_file(png) == info["png_sha256"]
            and sha256_file(source) == info["source_sha256"]
        )
        crops.append(
            {
                "id": "direct:" + name,
                "name": name,
                "source": info["source"],
                "type": info.get("source_type", "pdf"),
                "page": info["page"],
                "checksum": info["source_sha256"],
                "verified": False,
                "state": "cropped" if current else "stale",
                "evidence": digest,
            }
        )
    for crop in crops:
        source = figures.safe_path(root, crop["source"])
        if source.is_relative_to(series.project.root):
            crop["path"] = source.relative_to(series.project.root).as_posix()
        else:
            # External roots use basename-only provenance in Sprint 9. Bind it to the exact episode file.
            textbook = next(
                (ep.get("textbook") or {} for ep in series.data["episodes"] if series.lesson_path(ep["id"]) == path), {}
            )
            crop["path"] = source.name if textbook.get("file") == crop["source"] else ""
    return crops


def apply_mapping(data: Record, crops: list[Record], previous: Record, edit: tuple[str, str, str] | None = None) -> Record:
    slides = data["slides"]
    targets = {s["content_id"]: s for s in slides if s.get("content_id")}
    if len(targets) != sum(bool(s.get("content_id")) for s in slides):
        raise LessonError("Slide identities must be unique before assigning images.")
    if edit:
        key, mode, target = edit
        if (
            key not in {c["id"] for c in crops}
            or mode not in {"manual", "removed", "auto"}
            or (mode == "manual" and target not in targets)
        ):
            raise LessonError("Choose an existing image and slide.")
    for slide in slides:
        if slide.pop("mapped_crop", None):
            slide.pop("figure", None)
            if slide.get("figure_layout") == "evidence":
                slide.pop("figure_layout")
                slide.pop("figure_marks", None)
    result: Record = {}
    for crop in crops:
        key = crop["id"]
        old = previous.get(key, {})
        mode = old.get("mode", "auto")
        target = old.get("target", "")
        if edit and edit[0] == key:
            _, mode, target = edit
            if mode != "manual":
                target = ""
            old = {}
        method = mode
        reason = "You chose this slide."
        if mode == "removed":
            target, reason = "", "Assignment removed. Choose a slide or return to automatic matching."
        elif mode == "auto":
            candidate, method, reason = match(crop, slides)
            if target and candidate != target:
                method, reason = "changed", CHANGED
            else:
                target = candidate
        selected = targets.get(target, {})
        stamp = old.get("signature") or signature(selected)
        source = sha256_json([crop.get("source"), crop.get("checksum"), crop.get("page")])
        if target and (not selected or signature(selected) != stamp or old.get("source", source) != source):
            method, reason = "changed", CHANGED
        warning = ""
        if not target or method == "changed":
            warning = reason
        elif selected["kind"] not in SUPPORTED:
            warning = "This slide layout has no room for an image. Choose another slide."
        if crop["state"] != "cropped":
            warning = "The crop or its source is missing or changed. Check the crop again."
        result[key] = dict(
            mode=mode,
            target=target,
            method=method,
            reason=reason,
            warning=warning,
            signature=stamp if target else "",
            name=crop["name"],
            evidence=crop["evidence"],
            source=old.get("source", source) if target else source,
        )
    counts = Counter(r["target"] for r in result.values() if not r["warning"])
    for crop in crops:
        row = result[crop["id"]]
        if row["warning"]:
            continue
        slide = targets[row["target"]]
        if counts[row["target"]] > 1 or "figure" in slide:
            row["warning"] = "This slide fits one image. Move an image to another slide."
        elif crop["name"] in {s.get("figure") for s in slides}:
            row["warning"] = "This image is already in the lesson. Check its existing placement."
        elif not crop["verified"]:
            row["warning"] = VERIFY
        elif crop.get("figure_layout") == "evidence" and (
            slide["kind"] != "mcq" or crop.get("type", "pdf") != "pdf" or not 1 <= len(crop.get("line_ids", [])) <= 2
        ):
            row["warning"] = "Design A requires an MCQ and a verified PDF crop of one or two evidence lines."
        else:
            slide.update(figure=crop["name"], mapped_crop=crop["id"])
            if crop.get("figure_layout") == "evidence":
                slide["figure_layout"] = "evidence"
                slide["figure_marks"] = [{"cue": "ans", "line": line} for line in crop["line_ids"]]
    if result:
        data["meta"]["image_assignments"] = result
    else:
        data["meta"].pop("image_assignments", None)
    return result


def refresh(series: Series, episode: str, data: Record, prior: Record, edit: tuple[str, str, str] | None = None) -> bool:
    path = series.lesson_path(episode)
    previous = prior.get("meta", {}).get("image_assignments", {})
    crops = inventory(series, path)
    if not crops and not previous and not edit:
        return False
    before = sha256_json(data)
    apply_mapping(data, crops, previous, edit)
    return before != sha256_json(data)


def check_current(series: Series, episode: str, lesson: Lesson) -> None:
    """Block rendering a stale derived figure, including direct CLI renders."""
    if not any("mapped_crop" in slide for slide in lesson.slides):
        return
    from copy import deepcopy

    if refresh(series, episode, deepcopy(lesson.data), lesson.data):
        raise LessonError("Image assignments have changed. Refresh the lesson in Planner before rendering.")


def update(series: Series, episode: str, edit: tuple[str, str, str], version: str) -> None:
    from vlp.lessons.exam_lesson import _approved_or_protected, classify_lesson_origin

    path = series.lesson_path(episode)
    if path.is_symlink() or not path.resolve().is_relative_to(series.project.root.resolve()):
        raise LessonError("Unsafe lesson path.")
    data = read_json(path)
    if (
        _approved_or_protected(series, episode)
        or classify_lesson_origin(data) != "auto_exam_prep"
        or version != sha256_json(data)
    ):
        raise LessonError("Lesson is protected or changed.")
    if refresh(series, episode, data, data, edit):
        atomic_write_json(path, data)


def placement(series: Series, episode: str, key: str, theme: str | None = None) -> bytes:
    """Draw a temporary review frame. Never write the draft figure into the lesson."""
    from vlp.pipeline import Pipeline
    from vlp.render.compositor import Compositor

    path = series.lesson_path(episode)
    if path.is_symlink() or not path.resolve().is_relative_to(series.project.root.resolve()):
        raise LessonError("Unsafe lesson path.")
    lesson = Lesson.load(path)
    crops = inventory(series, path)
    rows = apply_mapping(lesson.data, crops, lesson.data["meta"].get("image_assignments", {}))
    row = rows.get(key)
    if not row or not row["target"] or (row["warning"] and row["warning"] != VERIFY):
        raise LessonError("Choose an available slide first.")
    index = next(i for i, s in enumerate(lesson.slides) if s.get("content_id") == row["target"])
    lesson.slides[index]["figure"] = row["name"]
    pipe = Pipeline(series, theme=theme)
    comp = Compositor(lesson, pipe.style_for(lesson), pipe.theme(lesson))
    built = comp.build_slide(index, {"start": 0, "cues": {"ans": 0}, "timers": []})
    frame = comp.frame(built, 1)
    if comp.report.overflow or comp.report.missing_glyphs:
        raise LessonError("Image and text do not fit safely.")
    frame.thumbnail((960, 540))
    buffer = BytesIO()
    frame.save(buffer, format="PNG")
    return buffer.getvalue()


def preview(series: Series, episode: str, key: str) -> bytes:
    path = series.lesson_path(episode)
    if path.is_symlink() or not path.resolve().is_relative_to(series.project.root.resolve()):
        raise LessonError("Unsafe lesson path.")
    for crop in inventory(series, path):
        if crop["id"] == key:
            return figures.asset(path, crop["name"]).read_bytes()
    raise LessonError("Unknown image.")


def panel(series: Series, episode: str, data: Record) -> Record:
    crops = inventory(series, series.lesson_path(episode))
    if not crops:
        return {}
    version = sha256_json(data)
    rows = apply_mapping(data, crops, data["meta"].get("image_assignments", {}))
    options = []
    for number, slide in enumerate(data["slides"], 1):
        if not slide.get("content_id"):
            continue
        pairs = [" - ".join(r.get("pair", [])) or r.get("t", "") for r in slide.get("rows", [])]
        sample = (
            slide.get("q")
            or " ".join(pairs)
            or " ".join(slide.get("body", []))
            or slide.get("title")
            or slide.get("heading")
            or ""
        )
        section = str(slide.get("section_id", "")).replace("_", " ").capitalize()
        options.append(
            {
                "value": slide["content_id"],
                "label": f"{number}. {section} - {sample[:85]}",
                "disabled": slide["kind"] not in SUPPORTED,
            }
        )
    images = []
    for crop in crops:
        row = rows[crop["id"]]
        images.append(
            {
                "key": crop["id"],
                "page": crop["page"] if crop.get("type", "pdf") == "pdf" else None,
                "printed": crop.get("printed_page"),
                "can_preview": bool(row["target"]) and row["warning"] in ("", VERIFY),
                "target": row["target"],
                "reason": row["reason"],
                "warning": row["warning"],
                "status": "Needs review" if row["warning"] else "Manual" if row["mode"] == "manual" else "Automatic",
            }
        )
    count = sum(bool(i["warning"]) for i in images)
    warning = ("1 image needs review." if count == 1 else f"{count} images need review.") if count else ""
    return dict(images=images, image_warning=warning, image_slides=options, image_version=version)
