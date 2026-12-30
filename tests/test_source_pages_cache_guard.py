"""Tests ensuring source_pages never poisons its OCR cache when Tesseract fails or is absent."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from vlp.sources import source_pages, textbook


def _make_legacy_ascii_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "01. Imbrb dm3mVrb CX2Xoim ^mJ AmoiIm.")
    doc.save(path)
    doc.close()
    return path


def test_pdf_page_texts_does_not_cache_when_tesseract_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("VLP_SOURCE_PAGE_CACHE", str(cache_dir))
    monkeypatch.setattr(textbook, "tesseract_command", lambda: None)

    pdf = _make_legacy_ascii_pdf(tmp_path / "legacy.pdf")
    texts = source_pages.pdf_page_texts(pdf, tmp_path, ocr_lang="mar")
    assert len(texts) == 1
    assert list(cache_dir.glob("*.json")) == []


def test_pdf_page_texts_does_not_cache_when_ocr_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("VLP_SOURCE_PAGE_CACHE", str(cache_dir))
    monkeypatch.setattr(textbook, "tesseract_command", lambda: "tesseract")

    def _fail(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args=[], returncode=1, stdout=b"", stderr=b"Failed loading language 'mar'")

    monkeypatch.setattr(source_pages.subprocess, "run", _fail)

    pdf = _make_legacy_ascii_pdf(tmp_path / "legacy_fail.pdf")
    texts = source_pages.pdf_page_texts(pdf, tmp_path, ocr_lang="mar")
    assert len(texts) == 1
    assert list(cache_dir.glob("*.json")) == []


def test_pdf_page_texts_caches_when_ocr_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("VLP_SOURCE_PAGE_CACHE", str(cache_dir))
    monkeypatch.setattr(textbook, "tesseract_command", lambda: "tesseract")

    def _ok(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        out = "खालील वाक्यातील उद्देश्य भाग ओळखा. स्वच्छ केलेल्या फरशीचे मोठे चौकोन".encode()
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=out, stderr=b"")

    monkeypatch.setattr(source_pages.subprocess, "run", _ok)

    pdf = _make_legacy_ascii_pdf(tmp_path / "legacy_ok.pdf")
    texts = source_pages.pdf_page_texts(pdf, tmp_path, ocr_lang="mar")
    assert "खालील वाक्यातील" in texts[0]
    assert len(list(cache_dir.glob("*.json"))) == 1


def test_candidate_matching_ignores_joiners_without_merging_words() -> None:
    pages = ["\u0935\u093f\u0930\u0942\u0926\u094d\u200c\u0927 \u0905\u0930\u094d\u0925", "a\u200db", "a b"]
    assert source_pages.find_pages(pages, source_pages.SUBTOPIC_PAGE_TERMS["2.2"]) == [1]
    assert source_pages.find_pages(pages, ("ab",)) == [2]
    assert source_pages.find_pages(pages, ("\u200c",)) == []
    assert "\u200c" in pages[0]
