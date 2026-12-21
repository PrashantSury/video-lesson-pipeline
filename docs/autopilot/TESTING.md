# Testing and acceptance

From the repository root in PowerShell with the existing virtual environment, run each command and check its exit status.

```powershell
.venv/Scripts/vlp.exe doctor
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/ruff.exe check src tests
.venv/Scripts/mypy.exe src/vlp
git diff --check
```

For a fresh environment see [setup](../../AGENTS.md). Match the [CI matrix](../../.github/workflows/ci.yml) when changing dependencies. Run each task's focused test before the full phase suite. Use a unique disposable directory for pytest --basetemp because pytest clears it.

## Evidence required

- Record exact commands, revision, pass or failure and remaining checks. Separate pre-existing failures from regressions. Keep failed acceptance tasks open.
- Use temporary project roots, synthetic sources, fake credentials, mocked adapters and a controlled clock. Assert no live messages, paid calls, publication or human-only operations.
- Test schema changes and hash invalidation, interruptions, duplicate events and safe retries. Preserve manual and import behavior.
- For rendered fixtures inspect contact sheet, reveal frames, script, QA warnings, figure provenance and layout. Follow repository rules for chunk changes and review.
- Keep live model speed, Marathi quality, real notification delivery and scheduled restart as explicitly reported optional environment tests. Never claim live success based on mocks.

## Documentation checks

Inspect untracked files as well as git diff. Resolve local Markdown links relative to each document. Compare phase task headings with PROGRESS.md for missing, repeated or out-of-order IDs. Check proposed commands are clearly distinguished from shipped ones.


## Future acceptance by requirement

Follow [CI](../../.github/workflows/ci.yml) on Ubuntu and Windows with Python 3.11 and 3.12, FFmpeg and ffprobe. Run ruff check src tests, mypy src/vlp and pytest -q in the prepared environment. Record skips and failures. Preserve workflows.

1. Unit-test classification, pagination, association and stale hashes. Contract-test old YAML, lesson JSON, API errors and optional fields.
2. Integrate synthetic Fetch, upload and import through indexed lookup. Include scanned Marathi and English pages, extraction failure, malicious paths, invalid files and restricted redirects. Check page and question references manually.
3. Regress legacy CLI and dashboard against disposable copies. Dry-run migration, interrupt writes, restore, compare hashes and rerun. Measure cold and warm elapsed time, peak memory and duplicates under concurrent load.
4. Walk desktop and mobile through refresh, failed jobs and recovery. Run a fixture end to end through QA and mocked publishing denial. Inspect actual frames, timing, glyphs, complete stanzas, audio, rights and answer evidence using [visual guidance](../TEXTBOOK_VISUALS.md).
5. In the sprint ledger attach requirement → decision → component → actual commit → command and result → manual evidence → reviewer finding → issue and retest. Separate fixtures, configuration checks, authorized provider trials, real PDFs and educational review. No implied pass from a test filename.

## R-10.1D audio and workspace acceptance

Run `pytest -q tests/test_sprint2_automatic_run.py tests/test_chunks.py -k workspace` and `node tests/dashboard_ui.mjs`. The API test uses a temporary series and checks invalid input, wrong IDs, a valid JSON import and a duplicate request. The figure test supplies a generated PNG. The render test uses a synthetic tone and ffmpeg. It checks silent-to-voice reconciliation, a single new synthesis call after a Marathi line edit, and an unchanged chunk timestamp.

For a manual check, add a new episode in the Planner and expand its details. Select one finished lesson JSON whose ID matches the episode and all referenced PNGs together. Choose **Import workspace**, **Check lesson**, then **Make videos** with Silent preview. After completion, expand the episode and select **Generate audio** only if authorized to send its text to Edge. Review QA and the human review list. An MP4 alone belongs in the finished-video import flow.
