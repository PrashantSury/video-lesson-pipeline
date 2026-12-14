# Development handover

Updated 2026-12-14 · feature/phase-3-langgraph from main f72379e

## Current milestone

P3-01 implemented in src/vlp/orchestrator/checkpoints.py. WorkflowStore accepts a database path, reserves an ordered batch atomically, returns thread IDs through jobs(), and supports expiring worker leases. Only synthetic temporary databases were used. LangGraph, worker controls and the autopilot CLI are still pending.

Ran python -m pytest -p no:cacheprovider --tb=short with tests/test_workflow_store.py, tests/test_state.py and tests/test_provider_contract.py using a fresh short --basetemp under output. All 47 passed. Ruff check src tests and mypy src/vlp passed. Next implement P3-02 in phases/PHASE_3_LANGGRAPH.md. Reconcile each job against Pipeline and the manifest before deciding what can run. Keep stage side effects outside SQLite transactions. Require a current lease generation for future job updates.

## Phase 2 merge

All six jobs in [CI run 49205641362](https://github.com/PrashantSury/video-lesson-pipeline/actions/runs/49205641362) passed after the Windows test correction. Fast-forwarded main and pushed f72379e to origin/main. See [provider setup](PROVIDERS.md). Manual remains the default. No user configuration was changed.

Local regression with python -m pytest -p no:cacheprovider --tb=short -ra and a fresh short --basetemp passed 707 tests with 3 skips (Tesseract, symlink privilege and Pillow RAQM). It started before final hardening and the extra Marathi and transport cases. The focused run below covers those changes. At 1e1de23 Linux and macOS CI passed, while both Windows jobs failed inside the fake CLI. Replaced the fixture's path spelling comparison with samefile to handle equivalent Windows profile aliases. All eight local Codex and timeout tests passed after this change. Check the latest GitHub Actions run on the branch before merging.

Focused run passed 167 tests across Phases 1 and 2. Use python -m pytest -p no:cacheprovider with tests/test_codex.py, tests/test_ollama.py and all test_provider_*, test_hybrid_* and test_template_* modules under tests. On Windows provide a new disposable short --basetemp under output. Ruff check src tests and mypy src/vlp passed. Checked 91 local documentation links and 39 unique task IDs.

P2-08, P2-09, P2-11 and P2-12 cover the integrity checks, CLI, integration tests and guide. Local probes confirmed Codex CLI 0.177.4 account readiness and four installed Ollama tags without generating. No model was selected in VLP. No live model generation, external source transmission, downloads, voice evaluation or quota measurements were performed.

P2-04, P2-05, P2-06 and P2-10 implemented in script/hybrid.py. Tests for routing, fallback, health and failure matrix passed (32). External processing defaults off.

P2-02, P2-03 and P2-07 added codex.py, ollama.py, _ollama_http.py and transport.py under src/vlp/script at 6cf7868. The subsequent transport update uses temporary handles to enforce timeouts even when a Windows worker stops reading a large request.

P2-01 landed at b9f8044. The interface lives in src/vlp/script/contract.py. Read SECURITY.md before enabling any external processing.

Ran python -m pytest -p no:cacheprovider tests/test_provider_contract.py with 28 passing. Adding tests/test_template_input.py, tests/test_template_lesson.py, tests/test_template_plan.py and tests/test_template_speech.py gave 74 passing in total. Ruff check src tests and mypy src/vlp passed. No live requests or model downloads.

## Phase 1 merge

GitHub Actions push run 49187401562 succeeded for f149f94. Fast-forwarded main and pushed to origin/main. P1-03 through P1-06 landed in 52d421a. See [operator instructions](TEMPLATES.md) and [checklist](PROGRESS.md).

Regression command from the active virtual environment was `python -m pytest -p no:cacheprovider --tb=short --basetemp output/t8508049 -ra`. For any rerun choose a new disposable base directory. Result was 605 passed, 3 skipped in 732.88 seconds. Skips were Tesseract unavailable, missing Windows symlink privilege and Pillow without RAQM. This run started before final recap, chapter grouping and test refinements. The focused rerun below covers those edits.

The final focused run passed 65 tests. Use python -m pytest -p no:cacheprovider with the six tests/test_template_*.py files and a fresh short --basetemp under output. Ruff check src tests and mypy src/vlp passed. Confirmed all 39 task IDs and 76 local documentation links.

The parser, slide ordering, composition and speech builders live in src/vlp/script/template.py. TemplateProvider in script/providers.py implements the existing generate interface. Pipeline.script supplies local paths and verified inventory, validates before saving and retains authored source notes. Other changed surfaces include cli.py, review.py, publish.py and config/llm.example.yaml. The manual default is unchanged.

Verified saved-plan order, deterministic reruns, invalid input preservation, the Marathi config path, English and Marathi cue order, official references and template_script review. The synthetic mixed lesson rendered with silent TTS and a test-only one-second minimum. Inspected the contact sheet, answer reveal, script, review and work/layout.json. QA passed without warnings. No real voice, verified textbook asset or production-length lesson was exercised by this template demo.

## Earlier milestones

P1-02 complete on top of 46b524e.

The resolver in src/vlp/script/template.py uses answer_keys.load_key. A single valid official option overrides any proposed answer. Multiple accepted options need review because the current slide has one reveal. Missing or invalid data also returns no answer. Tests use synthetic keys only.

Ran python -m pytest tests/test_template_input.py tests/test_template_keys.py -p no:cacheprovider with a fresh short --basetemp under output. All 34 passed. Ruff check src tests and mypy src/vlp passed.

P1-01 complete at 46b524e. See src/vlp/script/template.py, tests/fixtures/template_questions.json and tests/test_template_input.py. The parser accepts structured records only. Python -m pytest tests/test_template_input.py passed 20 tests with a Windows pytest cache warning. Ruff check src tests and mypy src/vlp passed.

## Phase 0 history

Documentation and agent instructions pushed to origin/main at 984338c.

## Baseline evidence

Used the existing Windows .venv and commands in [testing](TESTING.md). Doctor reported no FAIL or WARN lines. Ruff passed and mypy passed on 51 files. The sandboxed pytest run encountered Windows access errors. A separate run uses a fresh output/phase0-<GUID> directory with -x -q --tb=short.

The separate run stopped at tests/test_render_looks.py::test_manual_scaffold_uses_style_theme with FileNotFoundError on a long temporary path. Retried from that test through the last six tests in that module and all subsequent test modules using python -m pytest --tb=short with a short unique output/tXXXXXXX base directory. Result: 179 passed, 1 skipped in that segment. Baseline covered in segments, no single uninterrupted green run.

Documentation validation passed for 23 files, 66 local links, balanced code fences and 39 unique task IDs matching the checklist in order. Git diff whitespace check passed.

## Update format

Keep the latest resume point at the top. For each milestone record date, revision, task ID, changed paths, actual commands and outcomes, unresolved issues, any live checks skipped and the first next action. Update PROGRESS.md in the same change. Never copy secrets or source content here.
