# Preparing textbook figures

Prepare a small reading excerpt or diagram for human inspection. Prefer a local source,
then a reusable web visual with recorded terms, then reconstruction from verified data.
Keep questions, options, equations, labels and tables in native Unicode. Limit an excerpt
to a stanza, paragraph or roughly three to six lines. Avoid whole pages.

## Supported local source files

Source paths are relative to the series' configured `sources_root`. The source engine
supports PDF, PNG/JPG/JPEG, and MD/TXT files. Absolute paths, traversal and symlinks
are refused. `figures.inspect_source(root, relative)` returns the detected `type`, safe
path and `page_count`; PDFs report their real page count, while images and text report one.

The internal `figures.save_uploaded_source(root, relative, data)` helper safely stores
bytes without replacing an existing source and writes a sibling `<filename>.meta.json`
sidecar (for example `chart.png.meta.json`) containing `type`, `size`, `uploaded_at`
and `sha256`. No CLI upload command or web uploader is provided.

PDF page previews and crop directives retain their existing behavior. Images produce
a single thumbnail in the episode's `page-previews` folder and can be cropped with a
directive such as:

```json
{
  "id": "chart",
  "slide": "diagram",
  "role": "diagram",
  "purpose": "diagram",
  "name": "chart-crop.png",
  "type": "image",
  "source": "diagrams/chart.png",
  "page": 1,
  "bbox": [0.1, 0.2, 0.9, 0.8]
}
```

For image crops, if all four bbox values are between 0 and 1 they are interpreted as
relative fractions of image width and height; otherwise they are pixel coordinates.
Image directives require a bbox and do not support text anchors. The optional `type`
defaults to `pdf`, so existing PDF directives need no changes. Text files are stored
byte-for-byte and have no visual preview or crop; inspect their `SourceFile.path` for
direct local use. Text is not a valid figure-crop directive because figure assets are PNGs.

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


## Batch preparation and inspection

The following examples use the PowerShell variables from the preview section.

```powershell
vlp --dry-run sources crop --series $s $ep --all
vlp sources crop --series $s $ep --pending-only
vlp sources crop --series $s $ep --retry-failed
vlp sources figures list --series $s $ep
vlp sources figures preview --series $s $ep --lines
```

Use one selection per call. The batch processes directives in ID order. `--all` checks
the entire file and skips matching prepared assets. Repeat any custom `--dpi`, `--pad`,
`--no-trim` and `--ocr-lang` settings to match a previous extraction. The list command
reports the state at the recorded settings. A batch also compares requested settings.
`--pending-only` selects missing crops. `--retry-failed` selects recorded extraction
failures for the unchanged directive. Correct the underlying problem first.

The summary counts all directives, newly prepared and already prepared assets,
failures and initially stale entries. A stale entry can also count as prepared
or failed. A failed operation returns a nonzero exit code after independent crops
finish. Check each message. To deliberately replace just one entry, use
`vlp sources crop --series $s $ep --directive intro --force`. Combining `--all` with
`--force` replaces every selected crop and invalidates existing verifications.

Inspect `output/<series>/<episode>/figures-contact-sheet.png` for the source page,
intended slide, purpose, current preparation and verification states and warnings.
`--lines` also writes `figures-lines.png` with numbered boxes on current crops.
Number 1 corresponds to line-01. Open the original PNG at full size to check fine
print, cropped accents and neighboring columns. Preview overlays never edit the PNG.

## Human verification

Only a person may record a decision on a real episode. Compare the PNG with
the original PDF, check the slide context, and independently confirm the right
to reuse the excerpt. Never infer permission from a citation. Run **one** of
these commands in an interactive terminal after replacing the placeholders.

```powershell
vlp sources figures verify --series $s $ep --directive intro --by "Your name" --rights-basis permission --rights-note "Describe the actual permission and its scope"
```

Choose the applicable basis from `licence`, `permission`, `public-domain` or `other`.
For an unsuitable crop, record why it needs replacement.

```powershell
vlp sources figures reject --series $s $ep --directive intro --reason "Describe the problem"
```

Rejection accepts an optional `--by`. Check the source, page, displayed file and
hash prefixes. Type the exact directive ID when prompted. There is no terminal
bypass. A global `--dry-run` previews the proposed decision without recording it.
A change during confirmation aborts the write. Re-crop rejected assets and inspect
them again before verifying. A fresh crop alone leaves the rejection in place.

The human-owned `<name>.verification.json` contains `schema_version` 1, `decision`
(verified or rejected), `by`, UTC `at`, `png_sha256`, `source_sha256`, `crop_params_hash`
and `sidecar_sha256` over the exact provenance bytes. Verification records
`rights_basis`, `rights_note` and three boolean `confirmations` named `source_correct`,
`crop_matches` and `reuse_terms_checked`. Rejection records `reason`.
Records stay local and separate from the plan and provenance. A change to a
bound input makes the previous verification stale. Replanning never rewrites
the decision. Hashes detect changes and do not authenticate the person's identity.

## Generate and review

```powershell
vlp script --series $s $ep --provider openai --use-plan
vlp review --series $s $ep
```

The generation brief's `verified_figures` list includes only current verified
assets. Each entry supplies `filename`, `slide`, `role`, `purpose`, `line_ids`,
`figure_layout`, a `source` reference with available publication fields and PDF page,
and `warnings`. This list omits local PDF paths and reviewer notes. Review the
plan and research separately before sending them to an external provider.
The layout recommendation remains advisory. Generation preserves explicit plan IDs
in order, validates directive targets and checks figure eligibility again before
saving. It can omit an unavailable image. Handwritten lessons can still use
their own prepared files without a directive.

Each placement adds a human review item, even for a verified asset. Confirm
that it belongs on this particular slide and that its use is covered. Check
missing, malformed or stale evidence before proceeding. Changes to a reviewed
image or its evidence require fresh episode review. Human figure decisions
never clear episode review items or grant upload approval.


## Reading slides and narration cues

The directive suggests a layout. The lesson's own `figure_layout` controls rendering.
Use the default `left` on text, steps, mcq or practice to keep the existing text column.
Use `full` on text for a centered reading panel below a heading. It preserves the image
aspect ratio and never enlarges a small image. A full slide can omit `body` or use one
caption that fits on one line in the selected theme. Do not combine it with the question
layout. Split longer explanations onto another slide.

Here is a synthetic English slide. Use line IDs from the actual prepared PNG's provenance.

```json
{
  "id": "read",
  "kind": "text",
  "heading": "From seed to shoot",
  "figure": "seed.png",
  "figure_layout": "full",
  "body": ["Follow each line as you read."],
  "figure_mark_mode": "active",
  "figure_marks": [
    {"cue": "l1", "line": "line-01", "style": "highlight", "opacity": 0.34},
    {"cue": "l2", "line": "line-02", "style": "underline"},
    {"cue": "l3", "line": "line-03", "style": "outline"}
  ],
  "say": [
    "@b1 Watch the seed grow.",
    "@l1 A seed rests in the soil.",
    {"cue": "l2", "text": "Rain softens its coat."},
    "@l3 A green shoot reaches for the sun."
  ]
}
```

Marks work with either layout on all four figure-capable kinds. The default
`active` mode clears the previous marks when the next marked cue starts.
Several marks can share a cue. In `accumulate` mode all revealed groups stay
visible until the slide ends. Use a distinct cue per narration moment. The
timeline stores one time per name. Names start with an ASCII letter and may
include letters, digits, underscores and hyphens. Omit the @ in mark definitions
and object cue fields. Avoid built-in names such as q, ans, why, o1, r1, b1 and p1.

Each mark needs a cue used in narration and exactly one target.

* `line` resolves against the sibling `<name>.provenance.json`. A stale PNG hash
  or missing line ID stops validation. Re-extract and inspect the line preview
  after a change. Never edit a hash to silence an error.
* For an independently measured region, use a mark like
  `{"cue":"detail","box":[0.12,0.25,0.8,0.4],"style":"outline"}`.
  Divide left and right pixel positions by the prepared PNG width and top
  and bottom by its height. Values run from 0 to 1, starting at the top left.
  Both dimensions must be positive. Include trim and padding in the measurement.
  PDF coordinates and screen pixels cannot be used directly.

Highlights default to 0.34 opacity and allow values above zero up to 0.6.
Outlines and underlines default to 0.9 and allow values above zero up to 1.
The theme supplies the colours. Inspect contrast against actual printed text.

### Edit one reading chunk

```powershell
vlp sources figures preview --series $s $ep --lines
vlp chunks list --series $s $ep
vlp chunks export --series $s $ep --chunk read --out ./output/reading-edit
# Edit only the slide object in the exported file. Use its actual numbered filename.
vlp chunks apply --series $s $ep ./output/reading-edit/01_read.json
vlp qa --series $s $ep
```

If a slide changed since export, export it again. For an asset change, repeat
verification as needed and run review before incremental rendering. PNG bytes,
layout, caption, marks and referenced line geometry affect that slide's cache.
Citation text alone leaves the visual chunks reusable. Custom replacements retain
their own clip until restored. Inspect the contact sheet and frames just before
and after each cue. A changed episode still requires human review and approval.

## Check reading size

Review and QA use the actual image rectangle inside the panel. Effective em height is prepared em × rendered PNG height / prepared PNG height. The font-size method uses representative body font points × DPI / 72. When font sizes are sparse the line-pitch-estimate method uses median measured line height divided by the configured ratio. Isolated characters and unusually large headings are filtered. Missing measurements are skipped. DPI alone cannot establish readability.

At 1080p, em heights of 36 px or more are good, 28 to below 36 acceptable, 22 to below 28 a warning and below 22 a strong warning. Thresholds scale with video height. Override these keys under qa in config/style.yaml.

```yaml
qa:
  figure_good_px: 36
  figure_acceptable_px: 28
  figure_warning_px: 22
  figure_line_pitch_to_em: 1.5
```

Read review.md and inspect the advisory list in PowerShell after QA.

```powershell
(Get-Content -Raw output/leaves/garden/qa.json | ConvertFrom-Json)._warnings
```

For a small em estimate, split the passage or switch a text slide to full. Inspect a rendered frame on a phone. Warnings alone never fail QA.

## Credits and reuse

An authored `youtube.sources_note` takes precedence verbatim. Leave it empty for generated credits at metadata preparation. Check metadata.json before release. No generated credit is saved into lesson JSON. Only referenced figures with matching provenance contribute. Credits group by source digest and merge consecutive pages, giving human-supplied printed pages priority and explicitly labelling PDF page numbers otherwise. Missing book details stay absent. Supply an authored note for manual assets without provenance or to fit the 5,000-byte description limit.

If applicable, set `rights.licence_no` in the series YAML as a quoted string containing the exact public identifier supplied by the rights holder. Review shows it and generated credits include it verbatim. Never enter secrets. Changing description credits invalidates approval without changing slide pixels.

Attribution is not permission. Textbook reuse terms are the user's responsibility. For Balbharati, read the [official licensing page](https://services.ebalbharati.in/copyright) directly. Its terms may change.

## Four synthetic examples

Run `pytest -q tests/test_reading_flow.py` for the complete temporary project, including the directives, synthetic PDF, manual PNG, lesson and silent render. The following steps use that fixture's assets and cues.

| Example | Authoring steps | Frame check |
|---|---|---|
| Marathi poem | Crop the stanza on page 1. Use a full text slide with `{"cue":"l1","line":"line-01"}` for “@l1 थेंब थेंब पाऊस आला”. Continue through l4. Reuse the PNG on a left slide with the meaning. | Each new line replaces the previous highlight. |
| English passage | Place the page 2 raindrop passage on the left. Reveal “थेंब पडल्यावर पान वाकते.” with @b1 on the right. | Check the English lines remain complete beside the Marathi explanation. |
| Science | Crop the plant on page 3. Use steps with native labels पाने, खोड and मुळे. Stack @roots with @r3 and outline the roots using a measured PNG box. | Check the outline stays below the soil line. |
| Geometry | Supply a triangle PNG beside an MCQ. Ask “How many sides?” and reveal the options before the timer, then @ans and @why. | Check the answer stays hidden during the countdown and manually review the asset without a sidecar. |

## Check the selected lines

For a matching slide, filename and directive digest, review and QA compare unique words in the extracted crop with original parsed speech before voice transliteration. Reading warns below 30% coverage, explanation below 10%, and reference only with no overlap and at least ten words on each side. Translation and diagram are skipped. The check skips missing evidence, fewer than five words, mixed or differing scripts, detected font damage and low-confidence OCR. Script is only a language proxy. Same-script languages and paraphrases can trigger a false alarm.

If you see "Check that the right lines are shown.", compare the page and line preview with the script. The message is advisory and cannot judge correctness.
