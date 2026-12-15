# Textbook visuals

Planner directives describe proposed crops. The tool owns PNGs, provenance and failure reports.
Human verification lives in a separate record. Nothing here grants reuse rights or changes episode approval.

- [x] A1 Versioned directives and safe paths
- [x] A2 Planner output and reconciliation
- [x] A3 Single crop and optional OCR
- [x] A4 Coordinate previews
- [x] A5 Provenance, line geometry and operator guide
- [x] B Batch preparation, preview, human verification and review
- [x] C Shared layout, reading slides, cue highlights and chunk hashing
- [x] D Readability, citations, offline regression and documentation

Use synthetic tests throughout. Before production compare a normal page and a legacy-font page
against the originals, including printed page, column boundaries, line boxes and OCR accuracy.
Check attribution and reuse permission independently.

## A1

Use figures.load(path, series.sources_root) for {version: 1, figures: [...]}. Missing files are empty. Lesson IDs can be checked separately. pytest tests/test_figures.py passed 26, skipped one Windows symlink test. Baseline lint clean, sandbox pytest denied temporary access, see A3 for the completed rerun.

## A2

vlp script --series example ex01 --provider openai --plan-only adds .figures.json. Structured proposals reference [Slide X] id=slug. Legacy markdown works. Compare directive_hash, source and PNG by ID without deleting old files. 27 passed, one symlink skip.

## A3

Baseline rerun with Windows temp access passed 444, skipped 1. vlp sources crop --series example ex01 --directive part uses displayed points and atomic file replacement with PNG rollback. Failure map keys are directive IDs with directive_hash and error. Five crop tests passed, live Tesseract skipped. No crash-atomic guarantee across two files.

## A4

vlp sources page-image --series example ex01 --pdf demo.pdf --page 2 --find Example prints displayed boxes. Preview paths use a source path digest and page number. Six crop and preview tests passed, real OCR skipped.

## A5

See [the operator guide](TEXTBOOK_VISUALS.md) for the version 1 schema and PowerShell examples.
Line rectangles use displayed PDF points, the actual raster origin, trim offsets and padding.
Book fields remain null without matching local evidence. A fresh UTC timestamp changes the sidecar
even when re-extraction produces identical pixels. Run B should bind verification to the sidecar hash.

Final checks with the project virtual environment and Windows temp access

- Ruff clean. Mypy passed all 45 source files.
- Focused tests passed 35 with 2 skips. Full pytest passed 479 with 3 skips.
- Tesseract unavailable, Windows denied symlink creation, and Pillow lacks RAQM.
  Mocked TSV and separate simulated rotated OCR and linked-parent checks passed.
- Synthetic PDFs only. No live provider, real textbook or rights assessment.

### Manual validation before use

- [ ] Preview a normal page and a legacy-font page with page-image. Check PDF and printed numbering.
- [ ] Compare candidate boxes with the grid. Check the first and last lines and adjacent columns.
- [ ] Compare OCR with the original on the legacy page, including Marathi conjuncts. Use a manual box if needed.
- [ ] Open both PNGs, check legibility, trim and padding, and compare normalized line boxes with visible text.
- [ ] Check all available attribution fields and reuse terms independently. Keep generated files private.

## B preparation and human verification

- [x] B1 Use `vlp sources crop --series S EP --all` or `--pending-only` or `--retry-failed`, then `vlp sources figures list --series S EP`. Stale counts describe inputs. Replacements require --force. One synthetic batch test passed including dry run, partial failure and retry. Baseline lint clean.

- [x] B2 `vlp sources figures preview --series S EP --lines` adds figures-lines.png alongside figures-contact-sheet.png. Bundled FontBook renders Marathi. Two tests passed, including unchanged originals. B3 supplies live verification labels.

- [x] B3 Baseline 479 passed, 3 skipped (Tesseract, symlink privilege, RAQM). `sources figures verify` and `reject` create human-owned .verification.json with decision, UTC at, by, hashes, and confirmations and rights or rejection reason. List and preview now read live decisions. Four synthetic tests passed, including mocked terminal checks and force invalidation. No episode state changes.

- [x] B4 `vlp script --series S EP --provider openai --use-plan` supplies verified_figures with filename, slide, purpose, role, figure_layout, line_ids, source and warnings. Recheck before writing. Preserve plan IDs and manual assets. Six tests passed with an offline fake provider. No live SDK calls.

- [x] B5 `vlp review --series S EP` adds one figure item per placement. Fingerprints cover slide, PNG and evidence. Dry-run review uses a read-only snapshot. Synthetic visual inspection caught overlapping line numbers, now in a separate margin with a pixel regression test.

Final pytest passed 489, skipped the same three as baseline. All ten Run B tests passed. Ruff and mypy clean (48 source files). Synthetic decisions only. Before real use compare the page and line preview with the source, check reuse terms, confirm the exact ID in a terminal and review each placement independently. See [operator guide](TEXTBOOK_VISUALS.md). Run B merged into local main at 50e3439.

## C Reading layouts and cue highlights

- [x] C1 `figure_layout(kind, layout, canvas, theme, image_size)` yields pixel rectangles (x, y, width, height). Three full-frame comparisons against the original left layout passed. Baseline Ruff clean. No revision bump.

- [x] C2 `figure_layout: full` on text uses a heading and optional body caption, measured by fit during layout review. 17 placement/reading tests passed across all themes, then both caption tests passed including the minimum font width boundary. Existing left layout remains the default.

- [x] C3 Baseline 489 passed with three skips. All 37 figure tests passed. `figure_marks` accepts cue, box or line, style and opacity. Active groups switch on cue, accumulate keeps earlier groups. An extra sample at the first eligible frame prevents missed sub-frame cues. Light strokes use darkened theme accents on paper. No automatic guesses for extraction coordinates.

- [x] C4 `vlp chunks list --series S EP` reflects referenced line boxes in addition to existing PNG bytes and slide JSON. Citation edits preserve visual chunk hashes. LAYOUT_REVISION stays at 1. FFmpeg tests reused the unrelated chunk after independent PNG, mark and caption edits. Oversized captions fail before chunk writes.

Final pytest passed 528 and skipped 3 (Tesseract absent, symlink privilege unavailable, Pillow without RAQM). Ruff clean and mypy passed 50 files. The 32.6 second synthetic demo used `vlp render --series reading seed --tts silent` with a demo-only 5 to 90 second duration range. QA passed. Inspected the contact sheet and four decoded frames before and after cues. No missing glyphs, overflow, clipping or header/footer collisions observed. The three placement reviews and one synthetic question remain open. Human checks still needed for real narration, contrast, line alignment and reuse permission. C merged locally at e9c3713.

## D Quality and attribution

Effective text height is the representative body em on the final video frame in pixels.
Ignore lines with fewer than two letters or digits and a clear oversized heading.
Multiply the median body font size in points by DPI / 72 (font-size). When unavailable,
divide median prepared line height by qa.figure_line_pitch_to_em (line-pitch-estimate,
default 1.5). Multiply this prepared em by fitted PNG height / original PNG height.
Skip unmeasurable text. Resolution scales the 36, 28 and 22 px boundaries by height / 1080.

- [x] D1 `vlp review --series S EP` and QA share fitted-image measurements. qa.json `_warnings` are outside the pass calculation. Eight focused tests passed including both measurement methods and all bands. Size alone cannot establish legibility.

- [x] D2 Baseline 528 passed, three environment skips. `vlp review --series S EP` previews the note. Authored youtube.sources_note takes precedence. Generated notes merge ranges by source digest and append series rights.licence_no when supplied. Prepared metadata is shared by preview and delivery. Over-budget generated descriptions require shortening. Three tests passed including detached bundle rollback. No upload performed.

- [x] D3 Offline regression (2 passed). Run pytest -q tests/test_reading_flow.py. Inspected contact sheet and six decoded frames of the 32.6 s silent demo. QA passed without overflow or missing glyphs. Line cues switched, roots aligned, timer cleared question and answer appeared afterwards. Editing a mark dirtied only plant and revoked QA. Live speech and human approvals excluded.

- [x] D5 Expanded guide and entry points with PowerShell inspection, thresholds, rights, citation precedence and four synthetic examples. Checked command examples against existing workflow and git diff --check passed. Read current licensing terms directly.

- [x] D4 Review and QA use matched directives and original speech. Reading below 30 percent, explanation below 10 percent and reference with zero overlap prompt a line check only. Skip translations, diagrams, short text, different scripts and unreliable extraction. Script cannot distinguish all languages. Run pytest -q tests/test_narration_match.py tests/test_figure_quality.py (10 passed after final lint cleanup). Full suite 543 passed, 3 skipped as at baseline (Tesseract, Windows symlink privilege, RAQM). Ruff and mypy clean. Real pages, permissions and voice timing still need human checks.

## E Multi-format local sources

- [x] E1 Add a path-safe source inspector and byte-based upload storage for PDF, PNG/JPG/JPEG, MD and TXT, with local metadata sidecars.
- [x] E2 Keep PDF page-image and crop behavior; add single-image previews and bbox crops. Text stays byte-for-byte and has no visual crop.
- [x] E3 Preserve legacy PDF directives by defaulting a missing `type` to `pdf`; include `type: image` only for image crop directives.
- [x] E4 Add focused upload, path-safety, preview, text, image-crop and PDF-regression tests; document current behavior and uploader boundary in [the operator guide](TEXTBOOK_VISUALS.md).

No public upload CLI, web/API uploader, or cloud processing was added. A future uploader must enforce request-level size and authorization policy before passing local bytes to `figures.save_uploaded_source`; keep its storage target within the selected series' `sources_root`. Text is accepted as a direct source, not a PNG figure directive.

Focused source/crop/figure/review/quality tests passed with three environment-dependent skips. Ruff and mypy passed. A full-suite run was stopped at 42% after dashboard HTTP tests logged failures; rerun the full suite separately before release.
