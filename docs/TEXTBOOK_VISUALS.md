# Preparing textbook figures

Prepare a small reading excerpt or diagram for human inspection. Prefer a local source,
then a reusable web visual with recorded terms, then reconstruction from verified data.
Keep questions, options, equations, labels and tables in native Unicode. Limit an excerpt
to a stanza, paragraph or roughly three to six lines. Avoid whole pages.

## Plan the crop

Write UTF-8 JSON beside the lesson as `<episode>.figures.json`. No provider is required.
Alternatively, `vlp script --series S EP --provider openai --plan-only` writes both
`EP.slide-plan.md` and the directive file. Replanning replaces planner-owned content,
including hand edits. Preserve any edits you want to keep before regenerating.
A markdown-only response produces an empty list. Missing directive files also mean no proposals.

This synthetic example assumes you supply a PDF with matching anchors.

```json
{
  "version": 1,
  "figures": [
    {
      "id": "intro",
      "slide": "read",
      "role": "passage",
      "purpose": "reading",
      "source": "books/demo.pdf",
      "page": 2,
      "printed_page": null,
      "anchor_from": "Start here",
      "anchor_to": "Last line",
      "occurrence": 1,
      "name": "excerpt.png",
      "figure_layout": "full",
      "notes": "Check the right edge."
    }
  ]
}
```

* Use unique directive IDs and refer to plan slides such as `[Slide 1] id=read`.
  IDs start with a lowercase ASCII letter or digit. Use up to 40 lowercase letters,
  digits, underscores or hyphens. Use unique PNG filenames ignoring case, with only
  ASCII letters, digits, underscores or hyphens before the lowercase extension.
* Choose a role from passage, poem, stanza, evidence, diagram or illustration.
  Choose a purpose from reading, explanation, translation, reference or diagram.
  Optional `figure_layout` (left or full) and `notes` describe intent only.
* Supply a PDF path relative to the series' configured `sources_root`. Absolute paths,
  traversal and symlinks are refused. PDF page numbers start at 1.
  Only supply a printed page string if checked against the book.
* Replace all anchor fields with `"bbox": [36,72,310,182]` for a rectangle.
  Coordinates are displayed PDF points from the top left after page rotation.
  X increases rightward and Y downward. One inch equals 72 points.
* The planner cannot set `status`, `verification` or `verified`.
  A proposal or successful crop never adds a lesson figure. A person must check
  the source and reuse rights independently. Attribution alone grants no permission.

## Preview and extract in PowerShell

Run from the project root with the virtual environment active. Replace the example
values with the series, episode and PDF path you use.

```powershell
pip install -e ".[sources]"
$s = "example"
$ep = "ex01"
$pdf = "books/demo.pdf"
vlp sources page-image --series $s $ep --pdf $pdf --page 2 --find "Start here"
vlp --dry-run sources crop --series $s $ep --directive intro
vlp sources crop --series $s $ep --directive intro
```

The preview goes to `output/<series>/<episode>/page-previews/`. It defaults to
100 DPI and a 50-point grid. Use `--grid 25 --dpi 150` for finer placement.
Repeated previews of the same file and page replace the preview. The PDF is read-only.

For a direct crop without a directive, choose either form below. Quote comma-separated
coordinates in PowerShell.

```powershell
vlp sources crop --series $s $ep --pdf $pdf --page 2 --bbox "36,72,310,182" --name diagram.png
vlp sources crop --series $s $ep --pdf $pdf --page 2 --from "Start here" --to "Last line" --occurrence 1 --name reading.png
```

The default is 300 DPI with near-white margins trimmed and 12 white pixels added
on each edge. Use `--no-trim --pad 0` to preserve the requested raster.
DPI must be 1–1200 and padding 0–4096. Reduce the rectangle or DPI if the estimate
exceeds 40 megapixels or 32,000 pixels on an axis. Empty crops fail. Inspect warnings
for crops above 60% of the page or narrower than 600 pixels.
Use `--force` only for deliberate replacement. A failed sidecar write attempts to
restore the previous PNG. After interruption, compare both hashes before relying on a pair.

## Anchors and OCR

Matching is case-sensitive, normalizes Unicode to NFC, ignores joiners and collapses
whitespace. The selection includes the entire starting and ending lines. Omit `--to`
to continue through the same text block. For multiple starts, compare the printed
boxes with the grid and use a 1-based `--occurrence`. Use a unique end phrase.
Complex columns, unusual reading order and overlapping blocks may need a manual box.

If the text layer is missing, contains private-use or replacement characters, or
does not match visible text, inspect the page. Try OCR explicitly or use a box.
The existing indexing OCR settings remain independent.

```powershell
winget install UB-Mannheim.TesseractOCR
# Reopen PowerShell with Tesseract on PATH and install mar and eng traineddata in tessdata.
tesseract --list-langs
vlp sources page-image --series $s $ep --pdf $pdf --page 2 --ocr-lang mar+eng --find "Start here"
vlp sources crop --series $s $ep --pdf $pdf --page 2 --ocr-lang mar+eng --from "Start here" --name scan.png
```

Ubuntu users can install `tesseract-ocr tesseract-ocr-mar tesseract-ocr-eng` with apt.
On macOS use `brew install tesseract tesseract-lang`. OCR processes a 300 DPI
full-page raster and groups TSV words into lines. Check recognized text against
the original, especially Marathi conjuncts. OCR confidence measures recognition,
never reuse rights or factual accuracy.

## Tool-owned files

The PNG and `<name>.provenance.json` share the adjacent `<episode>.assets/` folder.
Keep both private. Version 1 sidecars contain the following fields.

| Group | Fields and interpretation |
| --- | --- |
| Identity | `schema_version`, `directive_id` (null for direct crops), `directive_hash`, `source`, `source_sha256`, `png_sha256`, `crop_params_hash` (request plus DPI, padding, trim setting and OCR language) |
| Coordinates | `page`, `printed_page`, `bbox`, `anchor_from`, `anchor_to`, `occurrence`, `method` (bbox, text-anchor or ocr-anchor) |
| Raster | `dpi`, `ocr_lang`, `no_trim`, `raster_size`, `final_size` in width-height order, `trim_offsets` in left-top-right-bottom order and `padding` per side in pixels |
| Evidence | `lines`, `extracted_text`, `warnings`, UTC `created_at`, `vlp_version` |
| Book | `book_title`, `publisher`, `subject`, `class`, `edition`, `source_url` from matching local index or download records, otherwise null |

Each line carries `id` (line-01 onward), `text`, `box` normalized to the final PNG
in x0,y0,x1,y1 order, `height_px`, `font_size_pt` when uniform and available,
and `confidence` (mean available OCR word score, otherwise null). Manual boxes may
intersect partial lines. The text describes the intersecting source line, so inspect
the visible crop before using it. A pure diagram may have no lines.

Preparation state is derived. A missing PNG is pending. Matching directive, parameters,
source and PNG hashes mean cropped. Missing evidence or mismatches mean stale.
A failed extraction for the same request takes precedence until successful retry.
`<episode>.figures.status.json` holds only last failures keyed by directive ID.
Changing an output name leaves the old pair in place. Direct crops have no directive
status. Global `--dry-run` writes nothing. Keep all generated files out of Git.
