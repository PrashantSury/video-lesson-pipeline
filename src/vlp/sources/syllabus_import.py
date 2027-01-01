"""Format-agnostic syllabus parser normalizing JSON, CSV, XLSX, TXT/MD, and text PDFs.

Zero new external dependencies: uses Python stdlib for JSON, CSV, and XLSX (zipfile + XML)
and PyMuPDF (fitz) for text-layer PDF extraction. Scanned/image-only PDFs return an explicit
warning and empty units list so a human can review or supply structured input instead of
fabricating objectives.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from vlp.sources.syllabus import extract as extract_text_syllabus
from vlp.sources.syllabus import normalize_syllabus_spec

_MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety guard
_MAX_OCR_PAGES = 6
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_OCR_LANG_MAP = {"mr": "mar+eng", "hi": "hin+eng", "en": "eng"}

_UNIT_ID_HEADERS = {"unit_id", "unit id", "unit_no", "unit no", "अ. क्र.", "अ.क्र.", "क्र.", "sr", "sr no"}
_UNIT_TITLE_HEADERS = {"unit", "unit_title", "unit title", "topic", "chapter", "घटक", "विभाग"}
_SUB_ID_HEADERS = {"subtopic_id", "subtopic id", "id", "code", "उपघटक क्र."}
_SUB_TITLE_HEADERS = {"subtopic", "subtopic_title", "subtopic title", "objective", "title", "उपघटक", "विषय"}
_WEIGHT_HEADERS = {"weight", "weightage", "weight_pct", "marks", "percent", "percentage", "भारांश", "गुण"}

_XLSX_NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _clean_header(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _parse_weight(raw: Any) -> float:
    s = str(raw or "").strip().replace("%", "").replace(",", "")
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _rows_to_units(table: list[list[str]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Convert a 2D spreadsheet/CSV table into normalized syllabus units."""
    warnings: list[str] = []
    non_empty = [r for r in table if any(str(c or "").strip() for c in r)]
    if not non_empty:
        return [], ["File has no non-empty rows."]

    header = [_clean_header(c) for c in non_empty[0]]
    col_unit_id: int | None = None
    col_unit: int | None = None
    col_sub_id: int | None = None
    col_sub: int | None = None
    col_weight: int | None = None
    for idx, h in enumerate(header):
        if col_unit_id is None and h in _UNIT_ID_HEADERS:
            col_unit_id = idx
        elif col_unit is None and h in _UNIT_TITLE_HEADERS:
            col_unit = idx
        elif col_sub_id is None and h in _SUB_ID_HEADERS:
            col_sub_id = idx
        elif col_sub is None and h in _SUB_TITLE_HEADERS:
            col_sub = idx
        elif col_weight is None and h in _WEIGHT_HEADERS:
            col_weight = idx

    data_rows = non_empty[1:] if any(x is not None for x in (col_unit, col_sub)) else non_empty
    if col_unit is None and col_sub is None:
        warnings.append("No standard headers found; assuming columns: Unit, Subtopic, Weight.")
        col_unit = 0
        col_sub = 1 if len(non_empty[0]) > 1 else 0
        col_weight = 2 if len(non_empty[0]) > 2 else None

    units_map: dict[str, dict[str, Any]] = {}
    unit_order: list[str] = []
    last_unit_key = ""
    def _cell(r: list[str], idx: int | None) -> str:
        if idx is None or idx >= len(r):
            return ""
        return str(r[idx] or "").strip()

    for row in data_rows:
        raw_u_id = _cell(row, col_unit_id)
        raw_u_title = _cell(row, col_unit)
        raw_sub_id = _cell(row, col_sub_id)
        raw_sub = _cell(row, col_sub)
        raw_w = _cell(row, col_weight)

        if not raw_u_title and not raw_sub:
            continue

        if raw_u_title:
            unit_key = raw_u_id or raw_u_title
            last_unit_key = unit_key
            if unit_key not in units_map:
                units_map[unit_key] = {
                    "id": raw_u_id or str(len(unit_order) + 1),
                    "title": raw_u_title,
                    "weight": _parse_weight(raw_w),
                    "subtopics": [],
                }
                unit_order.append(unit_key)
            elif raw_w and units_map[unit_key]["weight"] == 0.0:
                units_map[unit_key]["weight"] = _parse_weight(raw_w)
        elif last_unit_key:
            unit_key = last_unit_key
        else:
            unit_key = "1"
            last_unit_key = unit_key
            units_map[unit_key] = {"id": "1", "title": raw_sub or "General", "weight": _parse_weight(raw_w), "subtopics": []}
            unit_order.append(unit_key)

        u_obj = units_map[unit_key]
        sub_title = raw_sub or raw_u_title
        if sub_title:
            s_idx = len(u_obj["subtopics"]) + 1
            st_id = raw_sub_id or f"{u_obj['id']}.{s_idx}"
            u_obj["subtopics"].append({"id": st_id, "title": sub_title})

    return [units_map[k] for k in unit_order], warnings


def _read_xlsx_rows(data: bytes) -> list[list[str]]:
    """Read the first worksheet of an .xlsx file using Python stdlib only."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("main:si", _XLSX_NS):
                parts = [t.text or "" for t in si.findall(".//main:t", _XLSX_NS)]
                shared.append("".join(parts))

        sheet_name = next(
            (n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")),
            "",
        )
        if not sheet_name:
            raise ValueError("Excel workbook contains no worksheets.")

        sheet_root = ET.fromstring(zf.read(sheet_name))
        rows: list[list[str]] = []
        for row_el in sheet_root.findall(".//main:sheetData/main:row", _XLSX_NS):
            cells: list[tuple[int, str]] = []
            max_col = -1
            for c_el in row_el.findall("main:c", _XLSX_NS):
                ref = c_el.attrib.get("r", "")
                col_letters = "".join(ch for ch in ref if ch.isalpha()).upper()
                col_idx = 0
                for ch in col_letters:
                    col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                col_idx = max(0, col_idx - 1) if col_letters else (max_col + 1)
                max_col = max(max_col, col_idx)

                c_type = c_el.attrib.get("t", "")
                val = ""
                if c_type == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.findall(".//main:t", _XLSX_NS))
                else:
                    v_el = c_el.find("main:v", _XLSX_NS)
                    raw_v = v_el.text if v_el is not None and v_el.text is not None else ""
                    if c_type == "s" and raw_v.isdigit():
                        idx = int(raw_v)
                        val = shared[idx] if 0 <= idx < len(shared) else raw_v
                    else:
                        val = raw_v
                cells.append((col_idx, val.strip()))
            row_vals = [""] * (max_col + 1)
            for ci, v in cells:
                row_vals[ci] = v
            rows.append(row_vals)
        return rows


def _extracted_rows_to_units(extracted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units_map: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for r in extracted:
        topic = str(r.get("topic") or "General").strip()
        if topic not in units_map:
            units_map[topic] = {
                "id": str(len(order) + 1),
                "title": topic,
                "weight": float(r.get("unit_weight") or 0.0),
                "subtopics": [],
            }
            order.append(topic)
        u = units_map[topic]
        sub_title = str(r.get("subtopic") or r.get("objective") or "").strip()
        if sub_title:
            u["subtopics"].append({
                "id": str(r.get("id") or f"{u['id']}.{len(u['subtopics']) + 1}"),
                "title": sub_title,
            })
    return [units_map[k] for k in order]


def _run_local_ocr(png_bytes: bytes, ocr_lang: str) -> tuple[str, str]:
    """Run local Tesseract OCR via vlp.textbook. Returns (text, error_reason)."""
    from vlp.sources.textbook import OcrUnavailable, _tesseract, ocr_status

    ready, reason = ocr_status(ocr_lang)
    if not ready:
        return "", reason
    try:
        return _tesseract(png_bytes, ocr_lang, ["--psm", "6"]), ""
    except (OcrUnavailable, OSError, RuntimeError) as exc:
        return "", str(exc)


_LOOSE_UNIT_RE = re.compile(r"^\s*(\d+)\s*[.)]\s+(.+)$")
_LOOSE_SUB_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\s*[.)]?\s+(.+)$")
_STANDALONE_NUM_RE = re.compile(r"^\s*(\d+)\s*[.)]\s*$")
_STANDALONE_PCT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")
_PAGE_FOOTER_RE = re.compile(r"^\s*(?:\d+\s*\|\s*(?:p\s*a\s*g\s*e|page)|page\s+\d+(?:\s+of\s+\d+)?)\s*$", re.I)
_TABLE_HEADER_TOKENS = {
    "sr. no.", "sr.no.", "sr no", "sr no.", "s. no.", "s.no.", "no.",
    "unit", "units", "unit name", "topic", "topics",
    "sub unit", "sub units", "sub-unit", "sub-units", "subunit", "subunits",
    "subtopic", "subtopics", "sub-topic", "sub-topics",
    "weightage", "weight", "weightage (%)", "marks", "%",
}


def _parse_tabular_unit_text(text: str) -> list[dict[str, Any]]:
    """Parse sequential table-extracted PDF text with standalone unit numbers and % weights.

    Handles layouts such as::

        Sr. No. / Unit / Sub Units / Weightage
        1.
        Letters of Alphabets
        1. First sub-unit
        2. Second sub-unit
        04%

    Exam-agnostic: relies only on structural cues (header keywords, standalone unit numbers,
    numbered sub-units, and trailing percentage weights).
    """
    raw_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not raw_lines:
        return []

    has_header = any(line.lower() in _TABLE_HEADER_TOKENS for line in raw_lines[:30])
    pct_count = sum(1 for line in raw_lines if _STANDALONE_PCT_RE.match(line))
    standalone_num_count = sum(1 for line in raw_lines if _STANDALONE_NUM_RE.match(line))
    if not (has_header or (pct_count >= 2 and standalone_num_count >= 2)):
        return []

    units_list: list[dict[str, Any]] = []
    current_unit: dict[str, Any] | None = None
    reading_unit_title = False
    unit_title_parts: list[str] = []
    current_sub: dict[str, Any] | None = None

    def _flush_unit() -> None:
        nonlocal current_unit, reading_unit_title, unit_title_parts, current_sub
        if current_unit is not None:
            if unit_title_parts and not current_unit["title"]:
                current_unit["title"] = re.sub(r"\s+", " ", " ".join(unit_title_parts)).strip()
            if current_sub is not None:
                current_sub["title"] = re.sub(r"\s+", " ", current_sub["title"]).strip()
            if current_unit["title"] and current_unit["subtopics"]:
                units_list.append(current_unit)
        current_unit = None
        reading_unit_title = False
        unit_title_parts = []
        current_sub = None

    for line in raw_lines:
        if _PAGE_FOOTER_RE.match(line) or line.lower() in _TABLE_HEADER_TOKENS:
            continue

        m_pct = _STANDALONE_PCT_RE.match(line)
        if m_pct and current_unit is not None:
            current_unit["weight"] = float(m_pct.group(1))
            _flush_unit()
            continue

        m_unit_num = _STANDALONE_NUM_RE.match(line)
        if m_unit_num:
            _flush_unit()
            current_unit = {"id": m_unit_num.group(1), "title": "", "weight": 0.0, "subtopics": []}
            reading_unit_title = True
            unit_title_parts = []
            continue

        if current_unit is None:
            continue

        m_dotted = _LOOSE_SUB_RE.match(line)
        if m_dotted:
            if reading_unit_title and unit_title_parts:
                current_unit["title"] = re.sub(r"\s+", " ", " ".join(unit_title_parts)).strip()
                reading_unit_title = False
            if current_sub is not None:
                current_sub["title"] = re.sub(r"\s+", " ", current_sub["title"]).strip()
            current_sub = {"id": m_dotted.group(1), "title": m_dotted.group(2).strip()}
            current_unit["subtopics"].append(current_sub)
            continue

        m_item = _LOOSE_UNIT_RE.match(line)
        if m_item:
            if reading_unit_title and unit_title_parts:
                current_unit["title"] = re.sub(r"\s+", " ", " ".join(unit_title_parts)).strip()
                reading_unit_title = False
            if current_sub is not None:
                current_sub["title"] = re.sub(r"\s+", " ", current_sub["title"]).strip()
            st_num = m_item.group(1)
            st_id = f"{current_unit['id']}.{st_num}"
            current_sub = {"id": st_id, "title": m_item.group(2).strip()}
            current_unit["subtopics"].append(current_sub)
            continue

        if reading_unit_title:
            unit_title_parts.append(line)
        elif current_sub is not None:
            current_sub["title"] = f"{current_sub['title']} {line}".strip()

    _flush_unit()
    if len(units_list) >= 2 and all(u["subtopics"] for u in units_list):
        return units_list
    return []


def _draft_units_from_text(text: str) -> list[dict[str, Any]]:
    """Best-effort draft parser for imperfect OCR / PDF text layers (always needs human review)."""
    from vlp.lessons.lesson import LessonError

    try:
        extracted = extract_text_syllabus(text)
        units = _extracted_rows_to_units(extracted)
        if units:
            return units
    except LessonError:
        pass

    tabular_units = _parse_tabular_unit_text(text)
    if tabular_units:
        return tabular_units

    units_list: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m_sub = _LOOSE_SUB_RE.match(line)
        if m_sub:
            st_id, st_title = m_sub.group(1), m_sub.group(2).strip()
            if current is None:
                u_id = st_id.split(".", 1)[0]
                current = {"id": u_id, "title": f"Unit {u_id}", "weight": 0.0, "subtopics": []}
                units_list.append(current)
            current["subtopics"].append({"id": st_id, "title": st_title})
            continue
        m_unit = _LOOSE_UNIT_RE.match(line)
        if m_unit:
            u_id, u_title = m_unit.group(1), m_unit.group(2).strip()
            current = {"id": u_id, "title": u_title, "weight": 0.0, "subtopics": []}
            units_list.append(current)
    return [u for u in units_list if u["subtopics"] or u["title"]]


def parse_syllabus_bytes(
    filename: str,
    data: bytes,
    *,
    language: str = "mr",
    ocr_lang: str | None = None,
    vision_consent: bool = False,
    vision_extractor: Callable[[bytes, str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Parse a syllabus file (JSON, CSV, XLSX, TXT/MD, PDF, image) into an editable review draft.

    Scanned PDFs and images try local Tesseract OCR first. External vision extraction runs ONLY
    when ``vision_consent=True`` and a ``vision_extractor`` callable is supplied. Output is always
    marked ``needs_review=True`` and never fabricates missing objectives.
    """
    if len(data) > _MAX_UPLOAD_BYTES:
        raise ValueError(f"Syllabus file exceeds {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    safe_name = Path(filename or "syllabus").name
    ext = Path(safe_name).suffix.lower()
    lang_code = ocr_lang or _OCR_LANG_MAP.get((language or "mr").strip().lower(), "mar+eng")
    warnings: list[str] = []
    units: list[dict[str, Any]] = []
    extraction_method = "structured"
    vision_used = False

    if ext == ".json":
        parsed = json.loads(data.decode("utf-8-sig"))
        spec = normalize_syllabus_spec(parsed, default_source=safe_name)
        for u in spec["units"]:
            units.append({
                "id": u["id"],
                "title": u["title"],
                "weight": u["weight"],
                "subtopics": [{"id": s[0], "title": s[1]} for s in u["subtopics"]],
            })
    elif ext == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        table = list(csv.reader(io.StringIO(text)))
        units, warnings = _rows_to_units(table)
    elif ext == ".xlsx":
        table = _read_xlsx_rows(data)
        units, warnings = _rows_to_units(table)
    elif ext in {".txt", ".md"}:
        extraction_method = "text"
        text = data.decode("utf-8-sig", errors="replace")
        extracted = extract_text_syllabus(text)
        units = _extracted_rows_to_units(extracted)
        if not units:
            warnings.append("No numbered syllabus objectives found in text file.")
    elif ext == ".pdf":
        import fitz  # type: ignore[import-untyped]

        with fitz.open(stream=data, filetype="pdf") as doc:
            full_text = "\n".join(page.get_text("text") or "" for page in doc)
            compact = re.sub(r"[\s|0-9]+|page", "", full_text, flags=re.I)
            if len(compact) >= 30:
                extraction_method = "pdf_text"
                units = _draft_units_from_text(full_text)
                if not units:
                    warnings.append(
                        "Could not auto-detect numbered objectives from the PDF text layer. "
                        "Review and enter units manually or upload CSV/XLSX/JSON."
                    )
            else:
                # Scanned/image-only PDF: try local Tesseract OCR first.
                ocr_parts: list[str] = []
                ocr_err = ""
                for page_idx in range(min(len(doc), _MAX_OCR_PAGES)):
                    png_bytes = doc[page_idx].get_pixmap(dpi=250).tobytes("png")
                    page_txt, err = _run_local_ocr(png_bytes, lang_code)
                    if err:
                        ocr_err = err
                        break
                    if page_txt.strip():
                        ocr_parts.append(page_txt)
                if ocr_parts:
                    extraction_method = "tesseract_ocr"
                    units = _draft_units_from_text("\n".join(ocr_parts))
                    warnings.append("Draft created via local OCR. Verify every unit, sub-topic, and weight.")
                elif vision_consent and vision_extractor is not None:
                    v_res = vision_extractor(data, safe_name, language)
                    extraction_method = "vision_draft"
                    vision_used = True
                    units = list(v_res.get("units") or [])
                    warnings.append("Draft created via consent-gated vision model. Verify every line before saving.")
                else:
                    extraction_method = "scanned_pdf_unextracted"
                    detail = f" Local OCR unavailable ({ocr_err})." if ocr_err else ""
                    warnings.append(
                        "This PDF appears to be scanned/image-only (no selectable syllabus text)."
                        f"{detail} Upload a CSV/XLSX/JSON version, enable Tesseract OCR, "
                        "or add units manually in the review table."
                    )
    elif ext in _IMAGE_EXTS:
        ocr_txt, ocr_err = _run_local_ocr(data, lang_code)
        if ocr_txt.strip():
            extraction_method = "tesseract_ocr"
            units = _draft_units_from_text(ocr_txt)
            warnings.append("Draft created from image via local OCR. Verify every unit, sub-topic, and weight.")
            if not units:
                warnings.append("OCR read text from the image but could not detect numbered objectives.")
        elif vision_consent and vision_extractor is not None:
            v_res = vision_extractor(data, safe_name, language)
            extraction_method = "vision_draft"
            vision_used = True
            units = list(v_res.get("units") or [])
            warnings.append("Draft created via consent-gated vision model. Verify every line before saving.")
        else:
            extraction_method = "image_unextracted"
            detail = f" ({ocr_err})" if ocr_err else ""
            warnings.append(
                f"Could not extract syllabus text from image because local OCR is unavailable{detail}. "
                "Install Tesseract OCR, upload CSV/XLSX/JSON, or add units manually in the review table."
            )
    else:
        raise ValueError(
            f"Unsupported syllabus format '{ext}'. Use .json, .csv, .xlsx, .pdf, .png, .jpg, .webp, .txt, or .md."
        )

    weight_total = round(sum(float(u.get("weight") or 0.0) for u in units), 2)
    row_count = sum(len(u.get("subtopics") or []) for u in units)
    if units and weight_total > 0 and abs(weight_total - 100.0) > 0.01:
        warnings.append(f"Unit weights sum to {weight_total}% (expected 100%).")

    return {
        "source_name": safe_name,
        "format": ext.lstrip(".") or "unknown",
        "extraction_method": extraction_method,
        "vision_used": vision_used,
        "units": units,
        "unit_count": len(units),
        "row_count": row_count,
        "weight_total": weight_total,
        "warnings": warnings,
        "needs_review": True,
    }
