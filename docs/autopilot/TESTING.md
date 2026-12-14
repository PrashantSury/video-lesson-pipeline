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
