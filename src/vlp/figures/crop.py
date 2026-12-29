"""Single-page extraction. No changes to lessons or approval state."""

from __future__ import annotations

import io
from argparse import Namespace
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from filelock import FileLock
from PIL import Image, ImageOps

from vlp.config import Series
from vlp.figures import figures
from vlp.figures.figure_provenance import complete, line_records
from vlp.lessons.lesson import LessonError
from vlp.sources.pdf_lines import check_size, damaged, extent, lines_for, select
from vlp.util import atomic_write_bytes, atomic_write_json, read_json, sha256_bytes, sha256_file, sha256_json


@contextmanager
def open_page(path: Path, number: int, dpi: int) -> Iterator[Any]:
    try:
        import pymupdf
    except ImportError as exc:
        raise LessonError("Install PDF support with pip install -e .[sources]") from exc
    if not 1 <= dpi <= 1200:
        raise LessonError("dpi must be 1..1200")
    if not path.is_file():
        raise LessonError(f"source PDF missing: {path.name}")
    try:
        with pymupdf.open(path) as doc:
            if not doc.is_pdf or doc.needs_pass:
                raise LessonError("expected an unlocked PDF")
            if not 1 <= number <= len(doc):
                raise LessonError(f"page must be in 1..{len(doc)}")
            yield doc[number - 1]
    except LessonError:
        raise
    except (RuntimeError, ValueError, OSError, OverflowError) as exc:
        raise LessonError(f"cannot process {path.name}: {exc}") from exc


def raster(page: Any, box: Any, dpi: int, pad: int = 0) -> tuple[Any, Image.Image]:
    check_size(box.width * dpi / 72 + 2 + 2 * pad, box.height * dpi / 72 + 2 + 2 * pad)
    pix = page.get_pixmap(clip=box, dpi=dpi)
    return pix, Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def encode(image: Image.Image, dpi: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG", dpi=(dpi, dpi))
    return buffer.getvalue()


def extract_image(path: Path, d: dict[str, Any], args: Namespace) -> tuple[bytes, dict[str, Any]]:
    if not 1 <= args.dpi <= 1200 or not 0 <= args.pad <= 4096:
        raise LessonError("dpi must be 1..1200 and pad must be 0..4096")
    if args.ocr_lang:
        raise LessonError("OCR anchors are only supported for PDF sources")
    try:
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise LessonError(f"cannot read image {path.name}: {exc}") from exc

    width, height = image.size
    requested = d["bbox"]
    relative = all(0 <= value <= 1 for value in requested)
    if relative:
        box = [
            round(requested[0] * width),
            round(requested[1] * height),
            round(requested[2] * width),
            round(requested[3] * height),
        ]
    else:
        box = [round(value) for value in requested]
    x0, y0, x1, y1 = box
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height or x0 >= x1 or y0 >= y1:
        raise LessonError(f"image bbox must fit within {width}x{height} pixels")
    final = ImageOps.expand(image.crop((x0, y0, x1, y1)), args.pad, fill="white")
    record = {
        "method": "image-bbox-relative" if relative else "image-bbox-pixels",
        "bbox": box,
        "dpi": args.dpi,
        "padding": args.pad,
        "raster_size": [width, height],
        "final_size": list(final.size),
        "trim_offsets": [0, 0, 0, 0],
        "warnings": [],
        "ocr_lang": None,
        "no_trim": True,
        "lines": [],
    }
    return encode(final, args.dpi), record


def extract(page: Any, d: dict[str, Any], args: Namespace) -> tuple[bytes, dict[str, Any]]:
    import pymupdf

    if not 0 <= args.pad <= 4096:
        raise LessonError("pad must be 0..4096")
    lines = lines_for(page, args.ocr_lang)
    warnings = []
    if damaged(lines):
        warnings.append("possible corrupt legacy font, check --ocr-lang mar+eng or --bbox")
    if d.get("bbox"):
        box = pymupdf.Rect(d["bbox"])
        if box.is_empty or not page.rect.contains(box):
            raise LessonError("bbox must be inside displayed page")
        method = "bbox"
        selected = [line for line in lines if box.intersects(line.rect)]
    else:
        selected = select(lines, d, page)
        box = extent(selected) & page.rect
        method = "ocr-anchor" if args.ocr_lang else "text-anchor"
    if d.get("figure_layout") == "evidence" and (not 1 <= len(selected) <= 2 or damaged(selected)):
        raise LessonError("Design A needs one or two readable evidence lines; narrow the anchor or use Marathi OCR")
    if box.get_area() > 0.6 * page.rect.get_area():
        warnings.append("crop exceeds 60 percent of page")
    pix, image = raster(page, box, args.dpi, args.pad)
    ink = ImageOps.grayscale(image).point(lambda p: 255 if p < 245 else 0).getbbox()
    if not ink:
        raise LessonError("empty crop, check --bbox")
    trim = (0, 0, *image.size) if args.no_trim else ink
    final = ImageOps.expand(image.crop(trim), args.pad, fill="white")
    if final.width < 600:
        warnings.append("crop under 600 px wide")
    record = dict(
        method=method,
        bbox=[box.x0, box.y0, box.x1, box.y1],
        dpi=args.dpi,
        padding=args.pad,
        raster_size=list(image.size),
        final_size=list(final.size),
        trim_offsets=[trim[0], trim[1], image.width - trim[2], image.height - trim[3]],
        warnings=warnings,
        ocr_lang=args.ocr_lang,
        no_trim=args.no_trim,
    )
    record["lines"] = line_records(selected, pix, trim, record)
    return encode(final, args.dpi), record


def publish(png: Path, side: Path, data: bytes, record: dict[str, Any], force: bool) -> None:
    if not force and (png.exists() or side.exists()):
        raise LessonError("PNG or provenance already exists, use --force")
    previous = png.read_bytes() if png.exists() else None
    atomic_write_bytes(png, data)
    try:
        atomic_write_json(side, record)
    except BaseException:
        if previous is None:
            png.unlink(missing_ok=True)
        else:
            atomic_write_bytes(png, previous)
        raise


def request(lesson: Path, root: Path, args: Namespace) -> dict[str, Any]:
    d = {
        k: v
        for k, v in dict(
            source=args.pdf,
            page=args.page,
            name=args.name,
            anchor_from=args.anchor_from,
            anchor_to=args.to,
            occurrence=args.occurrence,
        ).items()
        if v is not None
    }
    if args.directive is not None:
        if d or args.bbox is not None:
            raise LessonError("--directive cannot be combined with direct crop fields")
        for item in figures.load(lesson.with_suffix(".figures.json"), root):
            if item["id"] == args.directive:
                return item
        raise LessonError(f"unknown directive {args.directive}")
    if args.bbox is not None:
        try:
            d["bbox"] = [float(v) for v in args.bbox.split(",")]
        except ValueError as exc:
            raise LessonError("--bbox requires x0,y0,x1,y1") from exc
    figures.validate_crop(d, root)
    return d


def prepare(series: Series, args: Namespace, directive: dict[str, Any] | None = None) -> Path:
    lesson = series.lesson_path(args.episode)
    root = series.sources_root
    d = directive or request(lesson, root, args)
    png = figures.asset(lesson, d["name"])
    side = figures.safe_path(png.parent, png.with_suffix(".provenance.json").name)
    failure = figures.safe_path(lesson.parent, lesson.with_suffix(".figures.status.json").name)
    source_type = d.get("type", "pdf")
    source = figures.source_path(root, d["source"], source_type)

    def run() -> None:
        digest = sha256_file(source) if source.is_file() else None
        if d.get("source_sha256") and d["source_sha256"] != digest:
            raise LessonError("The evidence source changed. Prepare the mapped passage again.")
        if source_type == "pdf":
            with open_page(source, d["page"], args.dpi) as page:
                data, record = extract(page, d, args)
        else:
            asset = figures.inspect_source(root, d["source"])
            if not 1 <= d["page"] <= asset.page_count:
                raise LessonError(f"page must be in 1..{asset.page_count}")
            data, record = extract_image(source, d, args)
        if sha256_file(source) != digest:
            raise LessonError("source changed during extraction")
        record.update(
            schema_version=1,
            directive_id=d.get("id"),
            directive_hash=sha256_json(d),
            source=d["source"].replace("\\", "/"),
            **({"source_type": source_type} if source_type != "pdf" else {}),
            page=d["page"],
            source_sha256=digest,
            png_sha256=sha256_bytes(data),
        )
        complete(record, d, root, source)
        for warning in record["warnings"]:
            print(f"warning: {warning}")
        if not args.dry_run:
            publish(png, side, data, record, args.force)

    if args.dry_run:
        if not args.force and (png.exists() or side.exists() or png.with_suffix(".verification.json").exists()):
            raise LessonError("PNG or provenance already exists, use --force")
        run()
        return png
    png.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(figures.safe_path(png.parent, ".crop.lock")), timeout=30):
        failures = read_json(failure) if failure.is_file() else {}
        if not args.force and (png.exists() or side.exists() or png.with_suffix(".verification.json").exists()):
            raise LessonError("PNG or provenance already exists, use --force")
        try:
            run()
        except (LessonError, OSError) as exc:
            if args.directive:
                failures[args.directive] = dict(directive_hash=sha256_json(d), error=str(exc))
                atomic_write_json(failure, failures)
            raise
        if args.directive and failures.pop(args.directive, None) is not None:
            atomic_write_json(failure, failures)
    return png


def page_image(series: Series, args: Namespace) -> Path:
    from PIL import ImageDraw

    from vlp.sources.pdf_lines import matches

    series.episode(args.episode)
    source = figures.source_path(series.sources_root, args.pdf)
    dest = figures.safe_path(
        series.project.output_dir,
        f"{series.name}/{args.episode}/page-previews/{sha256_bytes(args.pdf.encode())[:12]}-p{args.page}.png",
    )
    with open_page(source, args.page, args.dpi) as page:
        if args.grid < 1:
            raise LessonError("grid must be positive")
        if args.find is not None:
            lines = lines_for(page, args.ocr_lang)
            found = matches(lines, args.find)
            if not found:
                print("No matches. Check legacy fonts or try --ocr-lang mar+eng.")
            for i, (start, end) in enumerate(found, 1):
                print(f"{i}: --bbox " + ",".join(f"{v:.3f}" for v in extent(lines[start : end + 1])))
        _, image = raster(page, page.rect, args.dpi)
        draw = ImageDraw.Draw(image, "RGBA")
        for axis, length in enumerate((page.rect.width, page.rect.height)):
            for point in range(0, int(length) + 1, args.grid):
                pos = round(point * args.dpi / 72)
                path = (0, pos, image.width, pos) if axis else (pos, 0, pos, image.height)
                draw.line(path, fill=(0, 80, 190, 100))
                location = (1, pos + 1) if axis else (pos + 1, 1)
                draw.text(location, str(point), fill="navy", stroke_width=1, stroke_fill="white")
        if not args.dry_run:
            atomic_write_bytes(dest, encode(image, args.dpi))
    return dest


def preview_source(
    series: Series, episode: str, relative: str, *, page: int = 1, dpi: int = 100, grid: int = 50,
) -> Path | None:
    """Render a PDF page or one image thumbnail; text files have no visual preview."""
    series.episode(episode)
    source = figures.inspect_source(series.sources_root, relative)
    if source.type != "pdf" and page != 1:
        raise LessonError(f"{source.type} sources have only page 1")
    if source.type == "text":
        return None
    if source.type == "pdf":
        return page_image(series, Namespace(
            episode=episode, pdf=relative, page=page, dpi=dpi, grid=grid,
            find=None, ocr_lang=None, dry_run=False,
        ))
    if not 1 <= dpi <= 1200:
        raise LessonError("dpi must be 1..1200")
    digest = sha256_bytes(relative.encode())[:12]
    dest = figures.safe_path(
        series.project.output_dir,
        f"{series.name}/{episode}/page-previews/{digest}-p1.png",
    )
    try:
        with Image.open(source.path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
            image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise LessonError(f"cannot preview image {source.path.name}: {exc}") from exc
    atomic_write_bytes(dest, encode(image, dpi))
    return dest


def batch(series: Series, args: Namespace) -> int:
    lesson = series.lesson_path(args.episode)
    root = series.sources_root
    items = figures.proposals(lesson, root)
    listing = args.sources_cmd == "figures"
    if not listing and any(
        getattr(args, k) is not None for k in ("name", "pdf", "page", "anchor_from", "to", "occurrence", "bbox")
    ):
        raise LessonError("batch selection cannot be combined with direct crop fields")
    counts = {"prepared": 0, "already prepared": 0, "failed": 0, "stale": 0}
    for d in items:
        ident = d["id"]
        try:
            from vlp.figures.verification import inspect

            evidence = inspect(lesson, root, d)
            state = evidence.state
            if not listing and state == "cropped":
                params = dict(dpi=args.dpi, padding=args.pad, no_trim=args.no_trim, ocr_lang=args.ocr_lang)
                record = evidence.info
                if figures.crop_hash(d, params) != record["crop_params_hash"]:
                    state = "stale"
            if state == "stale":
                counts["stale"] += 1
            if listing:
                print(f"{ident}: {state} {d['name']} slide={d['slide']} {evidence.verification}")
                continue
            selected = args.batch == "all" or state == {"pending-only": "pending", "retry-failed": "failed"}[args.batch]
            if state == "cropped" and not (args.force and selected):
                counts["already prepared"] += 1
                print(f"{ident}: already prepared")
            elif selected:
                prepare(series, Namespace(**{**vars(args), "directive": ident}), d)
                counts["prepared"] += 1
                print(f"{ident}: {state} -> {'would prepare' if args.dry_run else 'prepared'}")
            else:
                print(f"{ident}: {state} (skipped)")
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"{ident}: failed ({exc})")
            counts["failed"] += 1
    if not listing:
        print(f"total={len(items)} " + ", ".join(f"{key}={value}" for key, value in counts.items()))
    return int(counts["failed"] > 0)
