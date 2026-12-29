"""Constrain proposed evidence quotes to the passage attached to the question."""

import re
from argparse import Namespace
from pathlib import Path
from typing import Any

from PIL import Image

from vlp.config import Series
from vlp.figures import crop, figure_quality, figures, verification
from vlp.lessons.lesson import LessonError
from vlp.render.text import FontBook
from vlp.render.theme import make_theme, resolve_theme
from vlp.sources.pdf_lines import normalize
from vlp.util import sha256_file


def directive_for_quote(
    root: Path, slide_id: str, question: dict[str, Any]
) -> dict[str, Any]:
    quote = normalize(str(question.get("evidence_quote") or ""))
    passage = normalize(str(question.get("supporting_passage") or ""))
    source = question.get("supporting_passage_source")
    if not quote or passage.count(quote) != 1:
        raise LessonError("Choose an exact, unique quote from the mapped passage.")
    if not isinstance(source, dict) or not isinstance(source.get("file_path"), str):
        raise LessonError("The mapped passage needs a source PDF and page.")
    page = source.get("pdf_page")
    if type(page) is not int or page < 1 or source.get("last_pdf_page") != page:
        raise LessonError("Choose evidence from a mapped single-page passage.")
    file_path = Path(source["file_path"])
    try:
        relative = file_path.relative_to(root).as_posix()
    except ValueError as exc:
        raise LessonError("The mapped passage PDF is outside Sources.") from exc
    path = figures.source_path(root, relative)
    if not path.is_file() or sha256_file(path) != source.get("checksum"):
        raise LessonError("The mapped passage PDF changed. Prepare the source again.")
    return {
        "id": f"{slide_id}-evidence",
        "slide": slide_id,
        "source": relative,
        "source_sha256": source["checksum"],
        "page": page,
        "name": f"{slide_id}-evidence.png",
        "role": "evidence",
        "purpose": "explanation",
        "figure_layout": "evidence",
        "anchor_from": quote,
    }


def select_direct_quote(question: dict[str, Any]) -> str:
    """Only infer evidence for explicit location questions with a unique verbatim answer."""
    prompt = normalize(str(question.get("q") or ""))
    if not re.search(r"(?:कोठून|कुठून|कोठे|कुठे|कोणत्या ठिकाणी|\bwhere\b)", prompt, re.IGNORECASE):
        raise LessonError("Choose an evidence quote for this question.")
    if re.search(r"(?:नाही|नव्हते|अयोग्य|चुकीचे|वगळता|\bnot\b|\bexcept\b)", prompt, re.IGNORECASE):
        raise LessonError("Choose an evidence quote for this negative question.")
    options = question.get("options") or []
    answer = question.get("answer")
    if type(answer) is not int or not 1 <= answer <= len(options):
        raise LessonError("Choose an evidence quote for this question.")
    quote = normalize(str(options[answer - 1])).strip(".। ")
    passage = normalize(str(question.get("supporting_passage") or ""))
    word = r"[\w\u0900-\u097f]"
    if not quote or len(re.findall(rf"(?<!{word}){re.escape(quote)}(?!{word})", passage)) != 1:
        raise LessonError("Choose an evidence quote because the answer does not uniquely match the passage.")
    return quote


def prepare_slide_crop(series: Series, episode: str, slide: dict[str, Any], request: dict[str, Any]) -> None:
    """Prepare an opted-in pending crop and attach it only after existing human verification."""
    root = series.sources_root
    lesson = series.lesson_path(episode)
    evidence = verification.inspect(lesson, root, request)
    provenance = slide["provenance"]
    if evidence.state == "pending":
        args = Namespace(episode=episode, dpi=300, pad=12, no_trim=False, ocr_lang=None,
                         dry_run=False, force=False, directive=request["id"])
        try:
            try:
                crop.prepare(series, args, request)
            except LessonError as exc:
                if "anchor or occurrence missing" not in str(exc) and "readable evidence lines" not in str(exc):
                    raise
                args.ocr_lang = {"mr": "mar", "hi": "hin", "en": "eng"}.get(series.language.lower()[:2], "mar")
                crop.prepare(series, args, request)
        except (LessonError, OSError) as exc:
            provenance["evidence_review"] = str(exc)
            return
        evidence = verification.inspect(lesson, root, request)
    if evidence.state == "cropped":
        style = series.style()
        canvas = int(style["video"]["width"]), int(style["video"]["height"])
        theme_name = resolve_theme(series=series.data.get("theme"), style=style.get("theme"))
        theme = make_theme(theme_name, FontBook(style, theme_name), *canvas).for_kind("mcq", slide)
        with Image.open(evidence.png) as image:
            _, wide, estimate = figure_quality.evidence_placement(evidence.info, canvas, theme, image.size, style["qa"])
        if wide and estimate and "warning" not in estimate["band"]:
            provenance["evidence_readability"] = f"Wide answer reveal estimates evidence at {estimate['em_px']:g} px."
        elif estimate and "warning" in estimate["band"]:
            provenance["evidence_readability"] = (
                f"Evidence text is estimated at {estimate['em_px']:g} px. "
                f"The evidence text target is {estimate['threshold_px']:g} px."
            )
    if evidence.verification != "verified":
        provenance["evidence_review"] = f"Evidence crop is {evidence.state} and {evidence.verification}. Check it in Sources."
        return
    if "figure" not in slide:
        slide.update(figure=request["name"], figure_layout="evidence",
                     figure_marks=[{"cue": "ans", "line": line["id"]} for line in evidence.info["lines"]])
