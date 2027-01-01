"""Constrain proposed evidence quotes to the passage attached to the question."""

import logging
import re
from argparse import Namespace
from collections.abc import Callable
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

logger = logging.getLogger(__name__)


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


def prepare_passage_crop(
    series: Series,
    episode: str,
    lesson: dict[str, Any],
    *,
    progress_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Automatically crop the full supporting passage at 300 DPI for the first source_material slide.

    Reuses a cached PNG when newer than the source PDF, tries instant native text matching first,
    falls back to auto-discovered Tesseract OCR when needed, logs plain-English status, and never
    blocks the rebuild or forges human reuse-rights approval.
    """
    def _notify(msg: str) -> None:
        logger.info("%s: %s", episode, msg)
        if progress_cb is not None:
            progress_cb(msg)

    slides = lesson.get("slides") or []
    src_slide = next((sl for sl in slides if isinstance(sl, dict) and sl.get("stage") == "source_material"), None)
    if src_slide is None:
        return {"status": "not_applicable", "detail": "Lesson has no source_material slide."}

    # Preserve crisp rendered concept_flow sequence diagrams when already routed; do not overwrite with a scan crop.
    existing_vap = src_slide.get("visual_asset_plan")
    if isinstance(existing_vap, dict) and existing_vap.get("selected_source") == "code_diagram":
        return {"status": "skipped_diagram", "detail": "Keeping rendered concept_flow diagram on source_material slide."}

    # Locate the source PDF & page from provenance.supporting_passage on any slide.
    prov_src: dict[str, Any] | None = None
    for sl in slides:
        if not isinstance(sl, dict):
            continue
        cand = (sl.get("provenance") or {}).get("supporting_passage")
        if isinstance(cand, dict) and isinstance(cand.get("file_path"), str) and type(cand.get("pdf_page")) is int:
            prov_src = cand
            break
    if prov_src is None:
        return {"status": "fallback_text", "detail": "No source PDF page linked; using typed passage text."}

    pdf_path = Path(prov_src["file_path"])
    page_num = int(prov_src["pdf_page"])
    if not pdf_path.is_file() or page_num < 1:
        return {"status": "fallback_text", "detail": f"Source PDF missing ({pdf_path.name}); using typed text."}

    lesson_path = series.lesson_path(episode)
    assets_dir = lesson_path.with_suffix(".assets")
    assets_dir.mkdir(parents=True, exist_ok=True)
    out_png = assets_dir / "source-passage-300dpi.png"

    def _attach(status: str, detail: str) -> dict[str, Any]:
        src_slide["visual_asset_plan"] = {
            "schema_version": 1,
            "selected_source": "textbook_crop",
            "reason": detail,
            "fallback_action": "render_crop",
            "crop": {
                "asset_id": "source-passage-300dpi",
                "image_path": out_png.name,
                "rights_status": "pending_owner_review",
            },
        }
        info = {"status": status, "detail": detail, "path": out_png.name, "page": page_num, "source": pdf_path.name}
        lesson.setdefault("meta", {})["passage_crop_status"] = info
        return info

    if out_png.is_file() and out_png.stat().st_size > 0 and out_png.stat().st_mtime >= pdf_path.stat().st_mtime:
        _notify(f"Reusing cached 300 DPI passage crop ({out_png.name}).")
        return _attach("cached", "Reused cached 300 DPI passage crop.")

    # Build tokens from the slide's own body text to match start/end lines in the PDF.
    body_lines = [normalize(str(x)) for x in (src_slide.get("body") or []) if normalize(str(x))]
    if not body_lines:
        return {"status": "fallback_text", "detail": "Source slide has no body text to anchor crop."}
    first_words = [w for w in body_lines[0].split() if len(w) >= 3][:3]
    last_words = [w for w in body_lines[-1].split() if len(w) >= 3][-3:]
    if not first_words:
        return {"status": "fallback_text", "detail": "Could not extract anchor words for passage crop."}

    try:
        import pymupdf as pdf

        from vlp.sources import pdf_lines

        doc = pdf.open(str(pdf_path))
        try:
            if page_num > len(doc):
                return {"status": "fallback_text", "detail": f"PDF page {page_num} out of range."}
            page = doc[page_num - 1]
            # Try instant native text layer first, then fall back to Tesseract OCR.
            lines = pdf_lines.native(page)

            def _find_span(candidates: list[Any]) -> tuple[int, int] | None:
                s_idx = e_idx = None
                for i, ln in enumerate(candidates):
                    nt = normalize(ln.text)
                    if s_idx is None and any(w in nt for w in first_words):
                        s_idx = i
                    if s_idx is not None and any(w in nt for w in last_words):
                        e_idx = i
                if s_idx is not None and e_idx is not None and e_idx >= s_idx:
                    return s_idx, e_idx
                return None

            span = _find_span(lines)
            if span is None:
                ocr_lang = {"mr": "mar", "hi": "hin", "en": "eng"}.get(series.language.lower()[:2], "mar")
                _notify(
                    f"Cropping passage from {pdf_path.name} p.{page_num} at 300 DPI "
                    f"(running {ocr_lang} OCR, may take a few seconds)..."
                )
                lines = pdf_lines.lines_for(page, ocr_lang)
                span = _find_span(lines)
            if span is None:
                detail = f"Could not locate full passage bounds on {pdf_path.name} p.{page_num}; using typed text."
                _notify(detail)
                info = {"status": "fallback_text", "detail": detail, "page": page_num, "source": pdf_path.name}
                lesson.setdefault("meta", {})["passage_crop_status"] = info
                return info

            s_idx, e_idx = span
            x0 = max(0.0, min(lines[i].rect.x0 for i in range(s_idx, e_idx + 1)) - 10.0)
            y0 = max(0.0, lines[s_idx].rect.y0 - 3.0)
            x1 = min(float(page.rect.width), max(lines[i].rect.x1 for i in range(s_idx, e_idx + 1)) + 10.0)
            y1 = min(float(page.rect.height), max(lines[i].rect.y1 for i in range(s_idx, e_idx + 1)) + 8.0)
            pix = page.get_pixmap(dpi=300, clip=pdf.Rect(x0, y0, x1, y1), alpha=False)
            pix.save(str(out_png))
        finally:
            doc.close()
    except (LessonError, OSError, ValueError, RuntimeError) as exc:
        detail = f"Passage crop unavailable ({exc}); using typed text."
        _notify(detail)
        info = {"status": "fallback_text", "detail": detail, "page": page_num, "source": pdf_path.name}
        lesson.setdefault("meta", {})["passage_crop_status"] = info
        return info

    detail = f"Cropped full passage from {pdf_path.name} p.{page_num} at 300 DPI."
    _notify(detail)
    return _attach("cropped", detail)
