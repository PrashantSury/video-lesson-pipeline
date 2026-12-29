"""Synthetic bilingual PDFs, local OCR doubles and restart boundaries for R-10.2H."""

from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from vlp.research.local import indexed_excerpts, load_index, search_index
from vlp.sources import page_extraction as pages
from vlp.sources.sources import build_index
from vlp.util import sha256_file

pdf = pytest.importorskip("pymupdf")
FONT = Path(__file__).resolve().parents[1] / "src/vlp/assets/fonts/Mukta-Regular.ttf"


def make_book(path, word="Sunlight"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pdf.open() as doc:
        first = doc.new_page()
        first.insert_font(fontname="mukta", fontfile=str(FONT))
        first.insert_text((20, 70), f"१. मराठी {word}", fontname="mukta", fontsize=16)
        first.draw_rect((50, 100, 130, 180), fill=(0, 0.5, 0))
        image = pdf.Pixmap(pdf.csRGB, pdf.IRect(0, 0, 24, 24), False)
        image.clear_with(100)
        first.insert_image((30, 210, 60, 240), pixmap=image)
        doc.new_page()
        doc.save(path)


def test_restart_and_replace(tmp_path, monkeypatch):
    path = tmp_path / "previous-papers/year-2026/set-A/book.PDF"
    make_book(path)
    original = pages._assets
    visited = []

    def interrupted(page, *args):
        visited.append(page.number)
        if visited == [0, 1]:
            raise KeyboardInterrupt
        return original(page, *args)

    monkeypatch.setattr(pages, "_assets", interrupted)
    with pytest.raises(KeyboardInterrupt):
        build_index(tmp_path)
    assert not (tmp_path / "index.json").exists()
    doc = build_index(tmp_path)["documents"][0]
    assert visited == [0, 1, 1]
    first = doc["pages"][0]
    assert "मराठी" in first["text"] and "Sunlight" in first["text"]
    assert doc["questions"] == {"1": 1}
    assert doc["question_records"][0]["page_id"] == first["page_id"]
    assert {a["kind"] for a in first["assets"]} == {"image", "figure"}
    assert all(a["needs_review"] and a["sha256"] == sha256_file(tmp_path / a["path"]) for a in first["assets"])
    assert doc["pages"][1]["needs_review"]
    old_hit = asdict(search_index(load_index(tmp_path), "Sunlight")[0])
    (tmp_path / first["assets"][0]["path"]).write_bytes(b"damaged")
    assert not load_index(tmp_path)["documents"][0]["pages"][0]["assets"]
    build_index(tmp_path)
    assert visited == [0, 1, 1, 0]
    make_book(path, "Moonlight")
    assert not load_index(tmp_path)["documents"]
    updated = build_index(tmp_path)["documents"][0]
    assert visited[-2:] == [0, 1]
    assert updated["pages"][0]["page_id"] != first["page_id"]
    assert updated["pages"][0]["assets"][0]["path"] != first["assets"][0]["path"]
    assert not indexed_excerpts(tmp_path, [old_hit], "Moonlight")


def test_ocr_threshold_and_recipe(tmp_path, monkeypatch):
    path = tmp_path / "books/book.pdf"
    make_book(path)
    calls = []
    monkeypatch.setattr(pages.shutil, "which", lambda _: "tesseract")

    def fake_run(argv, **kwargs):
        calls.append(argv[4])
        score = 79 if len(calls) == 1 else 80
        output = f"level\tblock_num\tpar_num\tline_num\tconf\ttext\n5\t1\t1\t1\t{score}\tमराठी\n5\t1\t1\t1\t96\tEnglish\n"
        return SimpleNamespace(stdout=output.encode())

    monkeypatch.setattr(pages.subprocess, "run", fake_run)
    for _ in range(2):
        doc = build_index(tmp_path, ocr=True, ocr_lang="mar+eng")["documents"][0]
        assert doc["pages"][0]["method"] == "native"
        page = doc["pages"][1]
        assert page["text"] == "मराठी English" and page["needs_review"]
    assert calls == ["mar+eng"]
    from vlp.research.run import render_md, run_research

    research, _ = run_research("English", tmp_path, offline=True)
    assert research.to_json()["status"] == "needs_review"
    assert "uncertain extraction" in render_md(research)
    other = build_index(tmp_path, ocr=True, ocr_lang="eng")["documents"][0]
    assert not other["pages"][1]["needs_review"]
    assert calls == ["mar+eng", "eng"]
    (tmp_path / "regions.yaml").write_text("book.pdf:\n  page_offset: 1\n  pages:\n    1: []\n")
    selected = build_index(tmp_path, ocr=True, ocr_lang="eng")["documents"][0]["pages"]
    assert len(selected) == 1 and selected[0]["page"] == 1 and selected[0]["pdf_page"] == 2
    assert len(calls) == 3


def test_missing_ocr_and_recovery(tmp_path, monkeypatch):
    make_book(tmp_path / "model-drawings/book.pdf")
    monkeypatch.setattr(pages.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="Tesseract"):
        build_index(tmp_path, ocr=True)
    assert not (tmp_path / "index.json").exists()
    assert build_index(tmp_path)["documents"][0]["review_pages"] == 1


def test_changed_during_extraction(tmp_path, monkeypatch):
    path = tmp_path / "books/book.pdf"
    make_book(path)
    real = pages.sha256_file

    def changed(p):
        return "0" * 64 if p == path and list(tmp_path.rglob("1.json")) else real(p)

    monkeypatch.setattr(pages, "sha256_file", changed)
    with pytest.raises(ValueError, match="changed"):
        build_index(tmp_path)
    assert not (tmp_path / "index.json").exists()
