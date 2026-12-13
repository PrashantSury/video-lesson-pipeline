# Textbook visuals

Planner directives describe proposed crops. The tool owns PNGs, provenance and failure reports.
Human verification will live separately. Nothing here grants reuse rights or changes episode approval.

- [x] A1 Versioned directives and safe paths
- [x] A2 Planner output and reconciliation
- [x] A3 Single crop and optional OCR
- [x] A4 Coordinate previews
- [ ] A5 Provenance, line geometry and operator guide
- [ ] B After A merges, batch preparation, preview, human verification and review
- [ ] C After B merges, shared layout, reading slides, cue highlights and chunk hashing
- [ ] D After C merges, readability, citations, offline regression and documentation

Use synthetic tests throughout. Before production compare a normal page and a legacy-font page
against the originals, including printed page, column boundaries, line boxes and OCR accuracy.
Check attribution and reuse permission independently.

## A1

Use figures.load(path, series.sources_root) for {version: 1, figures: [...]}. Missing files are empty. Lesson IDs can be checked separately. pytest tests/test_figures.py passed 26, skipped one Windows symlink test. Baseline lint clean, sandbox pytest denied temporary access, unrestricted baseline running.

## A2

vlp script --series example ex01 --provider openai --plan-only adds .figures.json. Structured proposals reference [Slide X] id=slug. Legacy markdown works. Compare directive_hash, source and PNG by ID without deleting old files. 27 passed, one symlink skip.

## A3

Baseline rerun with Windows temp access passed 444, skipped 1. vlp sources crop --series example ex01 --directive part uses displayed points and atomic file replacement with PNG rollback. Failure map keys are directive IDs with directive_hash and error. Five crop tests passed, live Tesseract skipped. No crash-atomic guarantee across two files.

## A4

vlp sources page-image --series example ex01 --pdf demo.pdf --page 2 --find Example prints displayed boxes. Preview paths use a source path digest and page number. Six crop and preview tests passed, real OCR skipped.
