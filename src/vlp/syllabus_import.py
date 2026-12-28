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
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from vlp.syllabus import extract as extract_text_syllabus
from vlp.syllabus import normalize_syllabus_spec

_MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB safety guard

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


def parse_syllabus_bytes(filename: str, data: bytes) -> dict[str, Any]:
    """Parse a syllabus file (JSON, CSV, XLSX, TXT/MD, text PDF) into an editable review draft."""
    if len(data) > _MAX_UPLOAD_BYTES:
        raise ValueError(f"Syllabus file exceeds {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")
    safe_name = Path(filename or "syllabus").name
    ext = Path(safe_name).suffix.lower()
    warnings: list[str] = []
    units: list[dict[str, Any]] = []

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
        if len(compact) < 30:
            warnings.append(
                "This PDF appears to be scanned/image-only (no selectable syllabus text). "
                "Upload a CSV/XLSX/JSON version or add units manually in the review table."
            )
        else:
            extracted = extract_text_syllabus(full_text)
            units = _extracted_rows_to_units(extracted)
            if not units:
                warnings.append(
                    "Could not auto-detect numbered objectives from the PDF text layer. "
                    "Review and enter units manually or upload CSV/XLSX/JSON."
                )
    else:
        raise ValueError(f"Unsupported syllabus format '{ext}'. Use .json, .csv, .xlsx, .pdf, .txt, or .md.")

    weight_total = round(sum(float(u.get("weight") or 0.0) for u in units), 2)
    row_count = sum(len(u.get("subtopics") or []) for u in units)
    if units and weight_total > 0 and abs(weight_total - 100.0) > 0.01:
        warnings.append(f"Unit weights sum to {weight_total}% (expected 100%).")

    return {
        "source_name": safe_name,
        "format": ext.lstrip(".") or "unknown",
        "units": units,
        "unit_count": len(units),
        "row_count": row_count,
        "weight_total": weight_total,
        "warnings": warnings,
        "needs_review": True,
    }
