"""Tests for universal per-scope syllabus.json and multi-format syllabus import."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
import yaml

from vlp.config import Project
from vlp.dashboard.series_setup import sync_series_syllabus_episodes
from vlp.sources import syllabus
from vlp.sources.syllabus_import import parse_syllabus_bytes


def _make_minimal_xlsx(rows: list[list[str]]) -> bytes:
    """Create a valid minimal .xlsx workbook in memory using Python stdlib only."""
    buf = io.BytesIO()
    shared: list[str] = []
    shared_idx: dict[str, int] = {}

    def intern(text: str) -> int:
        if text not in shared_idx:
            shared_idx[text] = len(shared)
            shared.append(text)
        return shared_idx[text]

    sheet_rows_xml: list[str] = []
    for r_i, row in enumerate(rows, 1):
        cells_xml: list[str] = []
        for c_i, val in enumerate(row):
            col = chr(ord("A") + c_i)
            s_i = intern(val)
            cells_xml.append(f'<c r="{col}{r_i}" t="s"><v>{s_i}</v></c>')
        sheet_rows_xml.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')

    si_xml = "".join(f"<si><t>{s}</t></si>" for s in shared)
    shared_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"{si_xml}</sst>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def test_parse_csv_with_marathi_headers_and_weight_warning() -> None:
    csv_text = "घटक,उपघटक,भारांश\nइतिहास,प्राचीन भारत,40\n,आधुनिक भारत,\nभूगोल,भारताच्या नद्या,30\n"
    res = parse_syllabus_bytes("gk.csv", csv_text.encode("utf-8"))
    assert res["format"] == "csv"
    assert res["unit_count"] == 2
    assert res["row_count"] == 3
    assert res["weight_total"] == 70.0
    assert any("70.0%" in w for w in res["warnings"])
    assert res["needs_review"] is True


def test_parse_xlsx_stdlib_reader() -> None:
    xlsx = _make_minimal_xlsx([
        ["Unit", "Subtopic", "Weight"],
        ["Science", "Light and Shadow", "50"],
        ["Science", "Sound", ""],
        ["Civics", "Panchayat", "50"],
    ])
    res = parse_syllabus_bytes("aissee-gk.xlsx", xlsx)
    assert res["format"] == "xlsx"
    assert res["unit_count"] == 2
    assert res["row_count"] == 3
    assert res["weight_total"] == 100.0
    assert res["warnings"] == []


def test_parse_json_roundtrip_and_sync_without_official_registry(tmp_path: Path) -> None:
    spec = {
        "source": "aissee-gk.csv",
        "units": [
            {
                "id": "1",
                "title": "Indian History",
                "weight": 50.0,
                "subtopics": [
                    {"id": "1.1", "title": "Freedom Movement"},
                    {"id": "1.2", "title": "Great Leaders"},
                ],
            },
            {
                "id": "2",
                "title": "Geography",
                "weight": 50.0,
                "subtopics": [
                    {"id": "2.1", "title": "Rivers of India"},
                ],
            },
        ],
    }
    parsed = parse_syllabus_bytes("aissee-gk.json", json.dumps(spec).encode("utf-8"))
    assert parsed["unit_count"] == 2
    assert parsed["row_count"] == 3

    syl_path = tmp_path / "sources" / "aissee" / "class-5" / "single" / "gk" / "syllabus" / "syllabus.json"
    syllabus.save_syllabus_json(syl_path, spec)

    rows = syllabus.official_syllabus_rows("aissee", "class-5", "single", "gk", sources_root=tmp_path / "sources")
    assert len(rows) == 3
    assert all(r["verification_status"] == "verified_local_source" for r in rows)

    series_dir = tmp_path / "content" / "series"
    series_dir.mkdir(parents=True)
    series_path = series_dir / "aissee-c5-gk.yaml"
    series_path.write_text(
        yaml.safe_dump(
            {
                "name": "aissee-c5-gk",
                "language": "en",
                "sources": {"exam": "aissee", "class": "class-5", "paper": "single", "subject": "gk"},
                "episodes": [],
            }
        ),
        encoding="utf-8",
    )
    notes = sync_series_syllabus_episodes(Project(tmp_path), "aissee-c5-gk")
    assert any("Added 3 syllabus sub-topic lesson(s)." in n for n in notes)
    updated = yaml.safe_load(series_path.read_text(encoding="utf-8"))
    assert [e["id"] for e in updated["episodes"]] == ["st-1-1", "st-1-2", "st-2-1"]


def test_parse_scanned_pdf_warns_without_fabricating(monkeypatch: pytest.MonkeyPatch) -> None:
    import fitz  # type: ignore[import-untyped]

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "1 | Page")
    pdf_bytes = doc.tobytes()
    doc.close()

    monkeypatch.setattr("vlp.sources.syllabus_import._run_local_ocr", lambda *_: ("", "OCR unavailable"))
    res = parse_syllabus_bytes("scanned.pdf", pdf_bytes)
    assert res["units"] == []
    assert res["extraction_method"] == "scanned_pdf_unextracted"
    assert res["needs_review"] is True
    assert any("scanned/image-only" in w for w in res["warnings"])


def test_parse_image_uses_local_ocr_and_marks_needs_review(monkeypatch: object) -> None:
    from typing import Any

    from vlp.sources import syllabus_import

    mp: Any = monkeypatch
    mp.setattr(
        syllabus_import,
        "_run_local_ocr",
        lambda _data, _lang: ("1. संख्याज्ञान\n1.1 स्थानिक किंमत\n1.2 सम विषम संख्या", ""),
    )
    res = parse_syllabus_bytes("syllabus.png", b"\x89PNG\r\n\x1a\nfake", language="mr")
    assert res["format"] == "png"
    assert res["extraction_method"] == "tesseract_ocr"
    assert res["vision_used"] is False
    assert res["needs_review"] is True
    assert res["row_count"] >= 2


def test_scanned_pdf_never_calls_vision_without_consent(monkeypatch: object) -> None:
    from typing import Any

    import fitz  # type: ignore[import-untyped]

    from vlp.sources import syllabus_import

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "1 | Page")
    pdf_bytes = doc.tobytes()
    doc.close()

    mp: Any = monkeypatch
    mp.setattr(syllabus_import, "_run_local_ocr", lambda _data, _lang: ("", "tesseract not installed"))
    called = False

    def fake_vision(_data: bytes, _name: str, _lang: str) -> dict[str, Any]:
        nonlocal called
        called = True
        return {"units": [{"id": "1", "title": "Unit 1", "weight": 100, "subtopics": [{"id": "1.1", "title": "A"}]}]}

    # Without consent: vision_extractor must NOT be called.
    no_consent = parse_syllabus_bytes(
        "scanned.pdf", pdf_bytes, vision_consent=False, vision_extractor=fake_vision
    )
    assert called is False
    assert no_consent["vision_used"] is False
    assert no_consent["units"] == []

    # With explicit consent: vision_extractor runs and remains needs_review=True.
    with_consent = parse_syllabus_bytes(
        "scanned.pdf", pdf_bytes, vision_consent=True, vision_extractor=fake_vision
    )
    assert called is True
    assert with_consent["vision_used"] is True
    assert with_consent["extraction_method"] == "vision_draft"
    assert with_consent["needs_review"] is True
    assert with_consent["row_count"] == 1


def test_ensure_series_auto_populates_from_tabular_pdf_for_any_exam(tmp_path: Path) -> None:
    """Any newly created series (non-MSCE) auto-populates lessons from a selectable-text PDF syllabus."""
    import pymupdf

    from vlp.dashboard.series_setup import ensure_series_from_sources

    sources = tmp_path / "sources"
    exam_dir = sources / "custom-olympiad"
    subj_dir = exam_dir / "class-6" / "paper-1" / "science"
    syl_dir = subj_dir / "syllabus"
    syl_dir.mkdir(parents=True)
    (exam_dir / "exam.yaml").write_text(
        yaml.safe_dump({"name": "Custom Olympiad", "medium": "english"}, sort_keys=False),
        encoding="utf-8",
    )
    (exam_dir / "class-6" / "class.yaml").write_text(
        yaml.safe_dump({"label": "Class 6", "papers": ["paper-1"]}, sort_keys=False),
        encoding="utf-8",
    )
    (exam_dir / "class-6" / "paper-1" / "paper.yaml").write_text(
        yaml.safe_dump({"subjects": {"science": {"label": "Science"}}}, sort_keys=False),
        encoding="utf-8",
    )
    (tmp_path / "content" / "series").mkdir(parents=True)

    pdf_path = syl_dir / "custom-science-syllabus.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    lines = [
        "Sr. No.",
        "Unit",
        "Sub Units",
        "Weightage",
        "1.",
        "Matter",
        "1. States of matter",
        "2. Properties of solids and",
        "liquids",
        "40%",
        "2.",
        "Energy",
        "1. Light and shadow",
        "2. Simple circuits",
        "60%",
    ]
    y = 72
    for line in lines:
        page.insert_text((72, y), line)
        y += 18
    doc.save(pdf_path)
    doc.close()

    project = Project(tmp_path)
    key, created, msg = ensure_series_from_sources(
        project, "custom-olympiad", "class-6", "paper-1", "science", "en"
    )
    assert created is True
    assert "4 syllabus lesson(s)" in msg

    series_data = yaml.safe_load((tmp_path / "content" / "series" / f"{key}.yaml").read_text(encoding="utf-8"))
    eps = series_data["episodes"]
    assert [e["id"] for e in eps] == ["st-1-1", "st-1-2", "st-2-1", "st-2-2"]
    assert eps[1]["subtopic"] == "Properties of solids and liquids"
    assert eps[0]["unit"] == "Matter"
    assert eps[0]["unit_weight"] == 40.0
    assert eps[2]["unit"] == "Energy"
    assert eps[2]["unit_weight"] == 60.0
    assert all(e["syllabus_verification_status"] == "pdf_text_extracted" for e in eps)
