"""Planner-owned crop requests. Never accept workflow state from a planner."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Literal

from vlp.lessons.lesson import FIGURE_NAME, SLIDE_ID, Lesson, LessonError
from vlp.util import atomic_write_bytes, atomic_write_json, is_windows_reserved, read_json, sha256_bytes, sha256_file, sha256_json

CHOICES = {
    "role": ["passage", "poem", "stanza", "evidence", "diagram", "illustration"],
    "purpose": ["reading", "explanation", "translation", "reference", "diagram"],
    "figure_layout": ["left", "full", "evidence"],
}
FIELDS = set(CHOICES) | set(
    ["id", "slide", "source", "source_sha256", "type", "page", "printed_page", "anchor_from", "anchor_to", "occurrence",
     "bbox", "name", "notes", "paragraph", "stanza", "region"]
)
SourceType = Literal["pdf", "image", "text"]
SOURCE_EXTENSIONS: dict[str, SourceType] = {
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".md": "text",
    ".txt": "text",
}


@dataclass(frozen=True)
class SourceFile:
    type: SourceType
    path: Path
    page_count: int


def _source_type(relative: str) -> SourceType:
    if not isinstance(relative, str):
        raise LessonError("source must be a relative path")
    kind = SOURCE_EXTENSIONS.get(PurePosixPath(relative.replace("\\", "/")).suffix.lower())
    if kind is None:
        raise LessonError("source extension must be PDF, PNG, JPG, JPEG, MD or TXT")
    return kind


def safe_path(root: Path, relative: str) -> Path:
    path = root
    for part in relative.replace("\\", "/").split("/"):
        if part in ("", ".", "..") or ":" in part or "\0" in part or part.endswith((" ", ".")) or is_windows_reserved(part):
            raise LessonError(f"unsafe relative path: {relative}")
        path /= part
        if path.is_symlink() or path.resolve() != root.resolve() / path.relative_to(root):
            raise LessonError(f"symlink or path escape: {relative}")
    return path


def source_path(root: Path, source: str, source_type: str = "pdf") -> Path:
    if not isinstance(source_type, str) or source_type not in {"pdf", "image", "text"}:
        raise LessonError("source type must be pdf, image or text")
    if _source_type(source) != source_type:
        label = "PDF" if source_type == "pdf" else source_type
        raise LessonError(f"source must be a relative {label} path")
    try:
        return safe_path(root, source)
    except (OSError, RuntimeError, ValueError) as exc:
        raise LessonError(f"source: {exc}") from exc


def inspect_source(root: Path, relative: str) -> SourceFile:
    """Resolve and inspect a supported local source without following symlinks."""
    kind = _source_type(relative)
    path = source_path(root, relative, kind)
    if not path.is_file():
        raise LessonError(f"source file missing: {path.name}")
    if kind == "pdf":
        try:
            import pymupdf
        except ImportError as exc:
            raise LessonError("Install PDF support with pip install -e .[sources]") from exc
        try:
            with pymupdf.open(path) as doc:
                if not doc.is_pdf or doc.needs_pass:
                    raise LessonError("expected an unlocked PDF")
                return SourceFile(kind, path, len(doc))
        except LessonError:
            raise
        except (RuntimeError, ValueError, OSError, OverflowError) as exc:
            raise LessonError(f"cannot inspect {path.name}: {exc}") from exc
    if kind == "image":
        from PIL import Image

        expected = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}[path.suffix.lower()]
        try:
            with Image.open(path) as image:
                if image.format != expected or getattr(image, "n_frames", 1) != 1:
                    raise LessonError("image source must be a single-page PNG or JPEG")
                image.verify()
        except LessonError:
            raise
        except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
            raise LessonError(f"cannot inspect image {path.name}: {exc}") from exc
    return SourceFile(kind, path, 1)


def save_uploaded_source(root: Path, relative: str, data: bytes) -> SourceFile:
    """Store an uploaded file without overwriting existing sources and record its local digest."""
    if not isinstance(data, bytes):
        raise LessonError("uploaded source content must be bytes")
    kind = _source_type(relative)
    path = source_path(root, relative, kind)
    sidecar = safe_path(root, relative.replace("\\", "/") + ".meta.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path = source_path(root, relative, kind)
    sidecar = safe_path(root, relative.replace("\\", "/") + ".meta.json")
    if path.exists() or sidecar.exists():
        raise LessonError("source or upload metadata already exists")
    try:
        atomic_write_bytes(path, data)
        source = inspect_source(root, relative)
        atomic_write_json(sidecar, {
            "type": source.type,
            "size": len(data),
            "uploaded_at": datetime.now(UTC).isoformat(),
            "sha256": sha256_bytes(data),
        })
    except (LessonError, OSError, ValueError):
        path.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)
        raise
    return source


def validate_crop(d: dict[str, Any], root: Path) -> None:
    kind = d.get("type", "pdf")
    if not isinstance(kind, str) or kind not in {"pdf", "image"}:
        raise LessonError("figure source type must be pdf or image; text sources are referenced directly")
    if d.get("figure_layout") == "evidence" and kind != "pdf":
        raise LessonError("evidence figure_layout requires a PDF source")
    source_path(root, d.get("source", ""), kind)
    if "source_sha256" in d and (
        not isinstance(d["source_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", d["source_sha256"])
    ):
        raise LessonError("source_sha256 must be a lowercase SHA-256 checksum")
    name = d.get("name")
    if not isinstance(name, str) or not FIGURE_NAME.fullmatch(name) or is_windows_reserved(name):
        raise LessonError("name must be a safe PNG filename like passage.png")
    for key in ("page", "occurrence"):
        value = d.get(key, 1 if key == "occurrence" else None)
        if type(value) is not int or value < 1:
            raise LessonError(f"{key} must be a positive integer")
    for key in ("anchor_from", "anchor_to", "printed_page", "notes"):
        value = d.get(key)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise LessonError(f"{key} must be a nonempty string")
    box = d.get("bbox")
    if kind == "image" and (d.get("anchor_from") or d.get("anchor_to") or "occurrence" in d):
        raise LessonError("image sources require bbox coordinates, not text anchors")
    if not d.get("anchor_from"):
        for key in ("anchor_to", "occurrence"):
            if key in d:
                raise LessonError(f"{key} requires anchor_from")
    if (box is None) == (not d.get("anchor_from")):
        raise LessonError("provide exactly one of bbox or anchor_from")
    if box is not None and not (
        isinstance(box, list)
        and len(box) == 4
        and all(type(x) in (float, int) and -math.inf < x < math.inf for x in box)
        and box[0] < box[2]
        and box[1] < box[3]
    ):
        raise LessonError("bbox requires four ordered finite PDF coordinates")


class Directives(list[dict[str, Any]]):
    def validate_against_lesson(self, lesson: Lesson) -> None:
        ids = {slide.get("id") for slide in lesson.slides}
        for d in self:
            if d["slide"] not in ids:
                raise LessonError(f"{d['id']}: unknown slide {d['slide']}")


def validate(data: Any, root: Path) -> Directives:
    if not isinstance(data, dict):
        raise LessonError("expected a versioned figures object")
    extra = data.keys() - {"version", "figures"}
    if extra:
        raise LessonError(f"unexpected fields: {sorted(extra)}")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise LessonError("figures version must be 1")
    if not isinstance(data.get("figures"), list):
        raise LessonError("figures must be a list")
    seen: set[str] = set()
    for i, d in enumerate(data["figures"]):
        if not isinstance(d, dict):
            raise LessonError(f"figures[{i}] must be an object")
        if d.keys() - FIELDS:
            raise LessonError(f"figures[{i}] forbidden fields: {sorted(d.keys() - FIELDS)}")
        for key in ("id", "slide"):
            if not isinstance(d.get(key), str) or not SLIDE_ID.fullmatch(d[key]):
                raise LessonError(f"figures[{i}].{key} must be a slide slug")
        for key, choices in CHOICES.items():
            if d.get(key, "left") not in choices:
                raise LessonError(f"{key} must be one of {choices}")
        for field in ("paragraph", "stanza"):
            if field in d and (type(d[field]) is not int or d[field] < 1):
                raise LessonError(f"{field} must be a positive integer")
        if "region" in d and (not isinstance(d["region"], str) or not d["region"].strip()):
            raise LessonError("region must be a nonempty string")
        validate_crop(d, root)
        for key in ("id", "name"):
            value = d[key].casefold()
            if value in seen:
                raise LessonError(f"duplicate {key}: {value}")
            seen.add(value)
    return Directives(data["figures"])


def load(path: Path, root: Path) -> Directives:
    if not path.exists():
        return Directives()
    try:
        data = read_json(path)
    except ValueError as exc:
        raise LessonError(f"{path}: invalid JSON: {exc}") from exc
    return validate(data, root)


def save(path: Path, root: Path, figures: Any) -> None:
    data = {"version": 1, "figures": figures}
    validate(data, root)
    atomic_write_json(path, data)


def save_plan(lesson: Path, root: Path, result: dict[str, Any]) -> None:
    data = {"version": 1, **{k: v for k, v in result.items() if k != "markdown"}}
    data.setdefault("figures", [])
    directives = validate(data, root)
    slides = plan_ids(result["markdown"], required=bool(directives))
    for d in directives:
        if d["slide"] not in slides:
            raise LessonError(f"missing plan slide id={d['slide']}")
    save(lesson.with_suffix(".figures.json"), root, directives)


def crop_hash(d: dict[str, Any], record: dict[str, Any]) -> str:
    if d.get("type", "pdf") == "image":
        return sha256_json([d, record["dpi"], record["padding"], True, None])
    return sha256_json([d, record["dpi"], record["padding"], record["no_trim"], record["ocr_lang"]])


def status(lesson: Path, root: Path, d: dict[str, Any]) -> str:
    """Join by directive id and compare immutable evidence, never reset assets on replanning."""
    failure = lesson.with_suffix(".figures.status.json")
    if failure.exists() and read_json(failure).get(d["id"], {}).get("directive_hash") == sha256_json(d):
        return "failed"
    png = asset(lesson, d["name"])
    if not png.is_file():
        return "pending"
    side = safe_path(lesson.parent, png.relative_to(lesson.parent).with_suffix(".provenance.json").as_posix())
    try:
        record = read_json(side)
        if (
            isinstance(record, dict)
            and record.get("schema_version") == 1
            and record.get("crop_params_hash") == crop_hash(d, record)
            and record.get("directive_id") == d["id"]
            and record.get("directive_hash") == sha256_json(d)
            and record.get("png_sha256") == sha256_file(png)
            and record.get("source_sha256") == sha256_file(source_path(root, d["source"], d.get("type", "pdf")))
        ):
            return "cropped"
    except (OSError, ValueError, KeyError):
        pass
    return "stale"


def proposals(lesson: Path, root: Path) -> Directives:
    return Directives(sorted(load(lesson.with_suffix(".figures.json"), root), key=lambda item: item["id"]))


def asset(lesson: Path, name: str) -> Path:
    return safe_path(lesson.parent, lesson.stem + ".assets/" + name)


def plan_ids(markdown: str, *, required: bool = False) -> list[str]:
    slides = re.findall(r"\[Slide [^\]]+\]\s+id=([\w-]+)", markdown)
    if (required or slides) and (
        not slides
        or len(slides) != len(set(slides))
        or any(not SLIDE_ID.fullmatch(x) for x in slides)
        or len(slides) != markdown.count("[Slide ")
    ):
        raise LessonError("each [Slide X] needs a unique id=slug")
    return slides
