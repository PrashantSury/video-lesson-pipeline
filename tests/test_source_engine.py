from __future__ import annotations

import io
from argparse import Namespace

import pytest
from PIL import Image

from vlp.cli import main
from vlp.figures import crop, figures, verification
from vlp.lessons.lesson import LessonError
from vlp.util import read_json, sha256_bytes


@pytest.mark.parametrize(("extension", "format_name"), [(".png", "PNG"), (".jpg", "JPEG"), (".jpeg", "JPEG")])
def test_image_upload_inspection_and_preview(project, extension, format_name):
    series = project.series("example")
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), "navy").save(buffer, format_name)
    data = buffer.getvalue()
    relative = "uploads/chart" + extension

    source = figures.save_uploaded_source(series.sources_root, relative, data)

    assert source.type == "image" and source.page_count == 1
    assert source.path.read_bytes() == data
    meta = read_json(source.path.with_name(source.path.name + ".meta.json"))
    assert meta["type"] == "image" and meta["size"] == len(data)
    assert meta["sha256"] == sha256_bytes(data) and meta["uploaded_at"]
    preview = crop.preview_source(series, "ex01", relative)
    assert preview is not None and preview.parent.name == "page-previews"
    with Image.open(preview) as thumbnail:
        assert thumbnail.size == (120, 80)


def test_text_upload_is_stored_as_is_without_visual_preview(project):
    series = project.series("example")
    data = b"# Local notes\r\nKeep the original bytes.\r\n"

    source = figures.save_uploaded_source(series.sources_root, "notes/lesson.md", data)

    assert source.type == "text" and source.page_count == 1
    assert source.path.read_bytes() == data
    assert crop.preview_source(series, "ex01", "notes/lesson.md") is None
    with pytest.raises(LessonError, match="only page 1"):
        crop.preview_source(series, "ex01", "notes/lesson.md", page=2)


def test_source_path_rejects_traversal_absolute_and_unsupported(project, tmp_path):
    root = project.series("example").sources_root
    root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not used")
    for relative in ("../outside.png", str(outside), r"C:\outside.png", "unsupported.svg"):
        with pytest.raises(LessonError):
            figures.inspect_source(root, relative)
    link = root / "linked.png"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(LessonError, match="symlink"):
        figures.inspect_source(root, "linked.png")
    assert not verification.valid_provenance({"source_type": [], "lines": [], "warnings": []})


def test_image_figure_directive_crops_relative_bbox(project):
    series = project.series("example")
    image = Image.new("RGB", (100, 80), "white")
    for x in range(25, 75):
        for y in range(20, 60):
            image.putpixel((x, y), (10, 40, 90))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    figures.save_uploaded_source(series.sources_root, "diagrams/area.png", buffer.getvalue())

    directive = {
        "id": "area",
        "slide": "diagram",
        "source": "diagrams/area.png",
        "type": "image",
        "page": 1,
        "name": "area.png",
        "role": "diagram",
        "purpose": "diagram",
        "bbox": [0.25, 0.25, 0.75, 0.75],
    }
    lesson = series.lesson_path("ex01")
    figures.save(lesson.with_suffix(".figures.json"), series.sources_root, [directive])
    args = Namespace(
        episode="ex01", directive="area", pdf=None, page=None, name=None, anchor_from=None, to=None,
        occurrence=None, bbox=None, dpi=300, pad=0, no_trim=False, ocr_lang=None, dry_run=False, force=False,
    )

    output = crop.prepare(series, args)

    assert figures.status(lesson, series.sources_root, directive) == "cropped"
    with Image.open(output) as result:
        assert result.size == (50, 40)
        assert result.getpixel((25, 20)) == (10, 40, 90)
    info = read_json(output.with_suffix(".provenance.json"))
    assert info["source_type"] == "image"
    assert info["method"] == "image-bbox-relative" and info["bbox"] == [25, 20, 75, 60]


def test_existing_pdf_source_inspection_and_crop_compatibility(project):
    pymupdf = pytest.importorskip("pymupdf")
    series = project.series("example")
    source_path = series.sources_root / "demo.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=300)
        page.insert_text((24, 40), "PDF crop remains supported", fontsize=14)
        document.save(source_path)
    source = figures.inspect_source(series.sources_root, "demo.pdf")
    assert source.type == "pdf" and source.page_count == 1

    assert main([
        "--root", str(project.root), "sources", "crop", "--series", "example", "ex01",
        "--pdf", "demo.pdf", "--page", "1", "--name", "pdf-compat.png",
        "--bbox", "0,0,144,72", "--no-trim", "--pad", "0",
    ]) == 0
    assert (series.lesson_path("ex01").with_suffix(".assets") / "pdf-compat.png").is_file()
