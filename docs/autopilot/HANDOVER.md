# Development handover

Updated 2026-12-14 · baseline main at 80c3b5e · Phase 0

## Delivered

Documentation and agent instructions only. New files live under docs/autopilot/. The root AGENTS.md points here. No runtime changes, new dependencies, configured accounts or generated episodes. Changes are in the working tree. Include untracked documents when transferring the work.

## Resume here

Phase 0 is the authorized scope. Once implementation is requested, begin [P1-01](phases/PHASE_1_TEMPLATE_ENGINE.md). Read [progress](PROGRESS.md), then inspect Pipeline._brief, ScriptProvider, answer_keys.py and the example lesson. Design a synthetic structured input fixture first. Confirm how paper references map to options before writing a generator. No implementation task has started.

## Baseline evidence

Used the existing Windows .venv and commands in [testing](TESTING.md). Doctor reported no FAIL or WARN lines. Ruff passed and mypy passed on 51 files. The sandboxed pytest run encountered Windows access errors. A separate run uses a fresh output/phase0-<GUID> directory with -x -q --tb=short.

The separate run stopped at tests/test_render_looks.py::test_manual_scaffold_uses_style_theme with FileNotFoundError on a long temporary path. Retried from that test through the last six tests in that module and all subsequent test modules using python -m pytest --tb=short with a short unique output/tXXXXXXX base directory. Result: 179 passed, 1 skipped in that segment. Baseline covered in segments, no single uninterrupted green run.

Documentation validation passed for 23 files, 66 local links, balanced code fences and 39 unique task IDs matching the checklist in order. Git diff whitespace check passed.

## Update format

Keep the latest resume point at the top. For each milestone record date, revision, task ID, changed paths, actual commands and outcomes, unresolved issues, any live checks skipped and the first next action. Update PROGRESS.md in the same change. Never copy secrets or source content here.
