"""Local, resumable extraction. Rendered crops are candidates, never verified figures."""

from __future__ import annotations

import csv
import io
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from vlp.sources.source_destinations import validate_relative_path
from vlp.util import atomic_write_bytes, atomic_write_json, read_json, sha256_bytes, sha256_file, sha256_json

OCR_REVIEW_BELOW = 80
SCHEMA = 1
QUESTION = re.compile(r"(?m)^[ \t]*(?:(?:Q|प्र)\.?[ \t]*)?(\d{1,3})[.)][ \t]+(?=\S)", re.I)
DAMAGED = re.compile(r"[\ufffd\x00-\x08\x0e-\x1f]")
Row = dict[str, Any]


def ocr_text(page: Any, lang: str, clip: Any) -> tuple[str, float | None]:
    if not shutil.which("tesseract"):
        raise RuntimeError("Tesseract not found. Install Tesseract and the requested language data.")
    pix = page.get_pixmap(dpi=300, clip=clip)
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", lang, "--psm", "6", "tsv"],
            input=pix.tobytes("png"),
            capture_output=True,
            check=True,
            timeout=300,
        )
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"OCR failed for {lang}. Check Tesseract language data and retry.") from exc
    lines: dict[tuple[str, ...], list[str]] = {}
    scores = []
    for row in csv.DictReader(io.StringIO(result.stdout.decode("utf8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            key = (row["block_num"], row["par_num"], row["line_num"])
            lines.setdefault(key, []).append(row["text"])
            scores.append(float(row["conf"]))
    return "\n".join(" ".join(words) for words in lines.values()), min(scores) if scores else None


def _assets(page: Any, owner: Path, directory: Path, page_id: str, clips: list[Any]) -> list[Row]:
    import pymupdf

    candidates = [("image", pymupdf.Rect(info["bbox"])) for info in page.get_image_info()]
    candidates.extend(("figure", rect) for rect in page.cluster_drawings())
    assets: list[Row] = []
    seen = set()
    for kind, rect in candidates:
        if rect.is_empty or rect.is_infinite or not any(c is None or c.contains(rect) for c in clips):
            continue
        box = (rect.x0, rect.y0, rect.x1, rect.y1)
        identity = (kind, box)
        if identity in seen:
            continue
        seen.add(identity)
        scale = min(2, 1800 / max(rect.width, rect.height))
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=rect)
        if not pix.width or not pix.height:
            continue
        data = pix.tobytes("png")
        rel = directory / f"{page.number + 1}-{len(assets)}.png"
        atomic_write_bytes(validate_relative_path(owner, rel), data)
        assets.append(
            {
                "kind": kind,
                "page_id": page_id,
                "bbox": list(box),
                "path": rel.as_posix(),
                "sha256": sha256_bytes(data),
                "needs_review": True,
            }
        )
    return assets


def assets_current(owner: Path, row: Row) -> bool:
    try:
        for asset in row["assets"]:
            if asset["page_id"] != row["page_id"] or sha256_file(validate_relative_path(owner, asset["path"])) != asset["sha256"]:
                return False
        return True
    except (KeyError, TypeError, ValueError, OSError):
        return False


def _checkpoint(owner: Path, path: Path, page_id: str) -> Row | None:
    try:
        entry = read_json(path)
        row: Row = entry["page"]
        if entry["checksum"] == sha256_json(row) and row["page_id"] == page_id and assets_current(owner, row):
            return row
    except (KeyError, TypeError, ValueError, OSError):
        pass
    return None


def extract(pdf: Path, owner: Path, spec: Row, ocr: bool, lang: str) -> list[Row]:
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("PDF indexing needs PyMuPDF: pip install -e .[sources]") from exc

    from vlp.sources.sources import _clean

    digest = sha256_file(pdf)
    recipe = sha256_json([SCHEMA, pymupdf.VersionBind, digest, spec, ocr, lang, OCR_REVIEW_BELOW])
    directory = Path(".vlp-pages") / recipe[:24]
    offset = int(spec.get("page_offset", 0))
    wanted = {str(k): v for k, v in (spec.get("pages") or {}).items()}
    pages = []
    with pymupdf.open(pdf) as doc:
        if doc.needs_pass or not doc.page_count:
            raise ValueError(f"Cannot index encrypted or empty PDF: {pdf.name}")
        for number in range(1, doc.page_count + 1):
            printed = number - offset
            if wanted and str(printed) not in wanted:
                continue
            page_id = f"{digest}:{number}:{recipe}"
            checkpoint = validate_relative_path(owner, directory / f"{number}.json")
            cached = _checkpoint(owner, checkpoint, page_id)
            if cached is not None:
                pages.append(cached)
                continue
            page = doc[number - 1]
            clips: list[Any] = [pymupdf.Rect(r) for r in wanted.get(str(printed)) or []]
            if not clips:
                clips.append(None)
            texts, scores = [], []
            review = False
            for clip in clips:
                text = _clean(page.get_text(clip=clip, sort=True))
                if ocr and (not text or DAMAGED.search(text)):
                    text, score = ocr_text(page, lang, clip)
                    text = _clean(text)
                    scores.append(score)
                    review |= score is None or score < OCR_REVIEW_BELOW
                review |= not text or bool(DAMAGED.search(text))
                texts.append(text)
            combined = "\n\n".join(t for t in texts if t)
            row = dict(
                page=printed,
                pdf_page=number,
                page_id=page_id,
                text=combined,
                method="ocr" if scores else "native",
                ocr_scores=scores,
                needs_review=review,
                assets=_assets(page, owner, directory, page_id, clips),
            )
            atomic_write_json(checkpoint, {"page": row, "checksum": sha256_json(row)})
            pages.append(row)
    if sha256_file(pdf) != digest:
        raise ValueError(f"Source changed during extraction: {pdf.name}")
    return pages


def questions(pages: list[Row]) -> list[Row]:
    records = []
    for page in pages:
        matches = list(QUESTION.finditer(page["text"]))
        for i, match in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(page["text"])
            records.append(
                {
                    "number": str(int(match[1])),
                    "text": page["text"][match.end() : end].strip(),
                    "page": page["page"],
                    "pdf_page": page.get("pdf_page"),
                    "page_id": page.get("page_id"),
                    "needs_review": True,
                }
            )
    return records
