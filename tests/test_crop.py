import shutil
from types import SimpleNamespace

import pytest
from PIL import Image

from vlp.cli import main
from vlp.figures import crop, figures
from vlp.sources import pdf_lines
from vlp.util import read_json

pdf = pytest.importorskip("pymupdf")


@pytest.fixture
def book(project):
    series = project.series("example")
    path = series.sources_root / "demo.pdf"
    with pdf.open() as doc:
        for angle in (0, 90, 180, 270):
            page = doc.new_page(width=400, height=300)
            for x in (24, 220):
                page.insert_text((x, 40), "Example start\nMiddle line\nFinal line", fontsize=14)
            page.set_rotation(angle)
        doc.save(path)
    lesson = series.lesson_path("ex01")

    def run(*args, dry=False, command="crop"):
        return main(
            [
                "--root",
                str(project.root),
                *(["--dry-run"] if dry else []),
                "sources",
                command,
                "--series",
                "example",
                "ex01",
                *args,
            ]
        )

    return SimpleNamespace(
        pdf=path, lesson=lesson, run=run, png=lesson.with_suffix(".assets") / "test.png", output=series.episode_dir("ex01")
    )


DIRECT = ["--pdf", "demo.pdf", "--page", "1", "--name", "test.png"]
BOX = ["--bbox", "0,0,144,144"]


def test_crop(book, monkeypatch):
    original = book.lesson.read_bytes()
    args = DIRECT + BOX + ["--no-trim", "--pad", "0"]
    assert book.run(*args, dry=True) == 0
    assert not book.png.parent.exists()
    assert book.run(*args) == 0
    with Image.open(book.png) as im:
        assert im.size == (600, 600)
    assert book.run(*args) == 2
    prior = book.png.read_bytes()
    with monkeypatch.context() as m:

        def fail(*args):
            raise OSError("simulated")

        m.setattr(crop, "atomic_write_json", fail)
        with pytest.raises(OSError):
            crop.publish(book.png, book.png.with_suffix(".provenance.json"), b"new", {}, True)
    assert book.png.read_bytes() == prior
    assert book.run(*DIRECT, *BOX, "--force") == 0
    with Image.open(book.png) as im:
        assert im.width < 600 and im.height < 600
        assert im.getpixel((11, 11)) == (255, 255, 255)
    assert book.lesson.read_bytes() == original


def test_anchor(book, capsys):
    args = [*DIRECT, "--from", "Example   start", "--to", "Middle"]
    assert book.run(*args) == 2
    assert "2: (" in capsys.readouterr().err
    assert book.run(*args, "--occurrence", "2") == 0
    record = read_json(book.png.with_suffix(".provenance.json"))
    assert 219 < record["bbox"][0] < 221 and 60 < record["bbox"][3] < 70
    assert pdf_lines.normalize("e\u0301\u200d \u200c x") == "\u00e9 x"
    with pdf.open(book.pdf) as doc:
        for page in doc:
            lines = pdf_lines.lines_for(page, None)
            selected = pdf_lines.select(lines, dict(anchor_from="Example", occurrence=1), page)
            assert [line.text for line in selected] == ["Example start", "Middle line", "Final line"]
            assert page.rect.contains(pdf_lines.extent(selected))


def test_invalid(book):
    for opts in (
        ["--bbox", "1,1,10,10"],
        ["--bbox", "1,1,999,999"],
        ["--from", "missing"],
        [*BOX, "--dpi", "0"],
        [*BOX, "--pad", "-1"],
        [*BOX, "--page", "9"],
        [*BOX, "--name", "../test.png"],
        [*BOX, "--pdf", "../demo.pdf"],
        [*BOX, "--dpi", "1201"],
        ["--bbox", "bad"],
    ):
        assert book.run(*DIRECT, *opts) == 2
    assert not book.png.exists()


def test_failure_status(book):
    d = dict(
        id="poem", slide="read", source="demo.pdf", page=1, name="test.png", role="poem", purpose="reading", anchor_from="missing"
    )
    root = book.pdf.parent
    path = book.lesson.with_suffix(".figures.json")
    figures.save(path, root, [d])
    assert book.run("--directive", "poem", dry=True) == 2
    assert figures.status(book.lesson, root, d) == "pending"
    assert book.run("--directive", "poem") == 2
    assert figures.status(book.lesson, root, d) == "failed"
    d.update(anchor_from="Example", occurrence=1)
    figures.save(path, root, [d])
    assert book.run("--directive", "poem") == 0
    assert figures.status(book.lesson, root, d) == "cropped"
    original = book.pdf.read_bytes()
    book.pdf.write_bytes(b"changed")
    assert figures.status(book.lesson, root, d) == "stale"
    book.pdf.write_bytes(original)
    book.png.write_bytes(b"edit")
    assert figures.status(book.lesson, root, d) == "stale"


def test_tsv(book, monkeypatch):
    data = (
        b"level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        b"5\t1\t1\t1\t100\t100\t100\t80\t92\tExample\n5\t1\t1\t1\t210\t100\t120\t80\t90\tstart\n"
    )
    monkeypatch.setattr(shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(
        pdf_lines.subprocess, "run", lambda cmd, **kw: SimpleNamespace(stdout=b"eng\nmar" if "--list-langs" in cmd else data)
    )
    (line,) = pdf_lines.parse_tsv(data.decode(), 300)
    assert line.confidence == 91 and line.text == "Example start" and line.rect.x0 == pytest.approx(24)
    assert book.run(*DIRECT, "--from", "Example", "--ocr-lang", "mar+eng") == 0
    info = read_json(book.png.with_suffix(".provenance.json"))
    assert info["method"] == "ocr-anchor"
    assert info["lines"][0]["confidence"] == 91 and info["lines"][0]["font_size_pt"] is None
    assert book.run(*DIRECT, "--from", "Example", "--ocr-lang", "zzz", "--force") == 2


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract unavailable")
def test_ocr(book):
    with pdf.open(book.pdf) as doc:
        assert any("Example" in line.text for line in pdf_lines.lines_for(doc[0], "eng"))


def test_preview(book, capsys):
    args = ["--pdf", "demo.pdf", "--page", "2", "--find", "Example"]
    folder = book.output / "page-previews"
    before = book.pdf.read_bytes()
    assert book.run(*args, dry=True, command="page-image") == 0
    assert not folder.exists()
    assert capsys.readouterr().out.count("--bbox") == 2
    assert book.run(*args, "--grid", "0", command="page-image") == 2
    assert book.run(*args, "--dpi", "72", command="page-image") == 0
    with Image.open(next(folder.glob("*.png"))) as image:
        assert image.size == (300, 400)
        assert image.getpixel((50, 231)) != image.getpixel((51, 231))
    assert book.pdf.read_bytes() == before


def test_provenance(book):
    from datetime import datetime

    from PIL import ImageOps

    from vlp import __version__
    from vlp.util import sha256_file

    for n in (1, 2, 3, 4):
        assert book.run(*DIRECT, "--page", str(n), "--from", "Example", "--occurrence", "1", "--force", "--pad", "17") == 0
        info = read_json(book.png.with_suffix(".provenance.json"))
        assert info["schema_version"] == 1 and info["vlp_version"] == __version__
        assert info["page"] == n and info["printed_page"] is None
        assert info["source_sha256"] == sha256_file(book.pdf) and info["png_sha256"] == sha256_file(book.png)
        assert info["book_title"] is info["publisher"] is info["source_url"] is None
        assert datetime.fromisoformat(info["created_at"]).utcoffset().total_seconds() == 0
        assert info["method"] == "text-anchor" and info["anchor_from"] == "Example"
        assert len(info["crop_params_hash"]) == 64 and info["occurrence"] == 1
        assert info["extracted_text"].splitlines() == ["Example start", "Middle line", "Final line"]
        with Image.open(book.png) as image:
            w, h = image.size
            assert info["final_size"] == [w, h]
            centers = []
            for i, line in enumerate(info["lines"], 1):
                assert line["id"] == f"line-{i:02}" and line["font_size_pt"] == 14 and line["confidence"] is None
                x, y, r, b = [v * size for v, size in zip(line["box"], [w, h, w, h], strict=True)]
                assert 16.99 <= x < r <= w - 16.99 and 16.99 <= y < b <= h - 16.99
                assert line["height_px"] == pytest.approx(b - y, abs=0.001)
                assert ImageOps.grayscale(image.crop((x, y, r, b))).getextrema()[0] < 50
                centers.append(x + r if n % 2 == 0 else y + b)
            assert centers == sorted(centers, reverse=n in (2, 3))


def test_book_metadata(book):
    import json

    from vlp.util import atomic_write_json, sha256_file

    root = book.pdf.parent
    row = dict(sha256=sha256_file(book.pdf), filename="demo.pdf", title="Sample", url="https://example.invalid/test")
    (root / "provenance.jsonl").write_text(json.dumps(row) + "\n" + json.dumps(dict(row, sha256="bad", title="Ignore")))
    atomic_write_json(root / "index.json", dict(documents=[dict(path="demo.pdf", sha256=row["sha256"], edition="First")]))
    assert book.run(*DIRECT, *BOX) == 0
    info = read_json(book.png.with_suffix(".provenance.json"))
    assert info["book_title"] == "Sample" and info["source_url"] == row["url"] and info["edition"] == "First"
    assert info["publisher"] is None
