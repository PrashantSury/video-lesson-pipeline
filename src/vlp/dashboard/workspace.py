"""Create a lesson from selected JSON and PNG files, never from rendered media."""

import base64
import io
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image

from vlp.config import Series
from vlp.dashboard.lesson_form import FormError
from vlp.lessons.lesson import FIGURE_NAME, Lesson
from vlp.pipeline import Pipeline
from vlp.qa.review import review
from vlp.util import atomic_write_json, is_windows_reserved


def _references(data: dict[str, Any]) -> set[str]:
    meta = data.get("meta", {})
    if meta.get("status") == "draft":
        raise FormError("Finish the draft before importing it.")
    if meta.get("research"):
        raise FormError("External research paths cannot be imported. Attach research locally.")
    names: set[str] = set()
    for slide in data["slides"]:
        if "figure" in slide:
            name = slide["figure"]
            if not FIGURE_NAME.fullmatch(name) or is_windows_reserved(name):
                raise FormError("Use plain PNG filenames for figures.")
            names.add(name)
        if "question_ref" in slide:
            ref = slide["question_ref"]
            if (not re.fullmatch(r"(?:[\w-]+/){4}[\w-]+", ref["key"])
                    or type(ref["q"]) is not int or ref["q"] < 1):
                raise FormError("Invalid question reference.")
    if len({n.casefold() for n in names}) != len(names):
        raise FormError("Figure names must be distinct even on Windows.")
    return names


def _stage(lesson: Lesson, assets: dict[str, str], series: Series) -> None:
    names = _references(lesson.data)
    if not isinstance(assets, dict) or names != set(assets):
        raise FormError("Select exactly the PNG files referenced by the lesson.")
    folder = lesson.path.with_suffix(".assets")
    folder.mkdir()
    pixels = 0
    for name in names:
        raw = base64.b64decode(assets[name], validate=True)
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
            pixels += image.width * image.height
            if pixels > 24_000_000 or getattr(image, "is_animated", False):
                raise FormError("Use still PNGs totalling at most 24 megapixels.")
            image.load()
        (folder / name).write_bytes(raw)
    pipe = Pipeline(series)
    report = review(lesson, pipe.style_for(lesson), series.sources_root, pipe.theme(lesson),
                    series.project.root, series=series.data)
    if report.errors:
        raise FormError(report.errors[0])
    atomic_write_json(lesson.path, lesson.data)


def import_workspace(series: Series, episode: str, source: str, figures: str) -> None:
    target = series.lesson_path(episode)
    root = series.project.root.resolve() / "content" / "lessons"
    assets = target.with_suffix(".assets")
    if (target.suffix != ".json" or not target.resolve().is_relative_to(root)
            or any(p.exists() or p.is_symlink() for p in (target, assets))
            or any(other["id"] != episode and series.lesson_path(other["id"]).resolve() == target.resolve()
                   for other in series.data["episodes"])):
        raise FormError("Choose an empty, unshared lesson location under content/lessons.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        try:
            data = json.loads(source)
            if not isinstance(data, dict) or not isinstance(data.get("slides"), list):
                raise FormError("Select a structured lesson JSON. MP4 alone cannot be edited.")
            if data.get("id") != episode:
                raise FormError(f"The lesson ID must match {episode}.")
            lesson = Lesson(Path(tmp) / target.name, data)
            _stage(lesson, json.loads(figures), series)
        except FormError:
            raise
        except (ValueError, TypeError, LookupError, AttributeError, OverflowError, RecursionError,
                OSError, Image.DecompressionBombError) as exc:
            raise FormError("Invalid lesson JSON or PNG. An MP4 cannot supply editable slides.") from exc
        # Publish the JSON last. Hard links fail if another writer created the destination.
        staged = lesson.path.with_suffix(".assets")
        linked: list[Path] = []
        if any(staged.iterdir()):
            assets.mkdir()
        try:
            for png in staged.iterdir():
                os.link(png, assets / png.name)
                linked.append(assets / png.name)
            os.link(lesson.path, target)
        except OSError:
            for path in linked:
                path.unlink()
            if any(staged.iterdir()):
                assets.rmdir()
            raise
