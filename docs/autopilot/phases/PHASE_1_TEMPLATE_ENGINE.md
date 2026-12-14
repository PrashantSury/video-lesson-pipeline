# Phase 1 · Template lesson generation

Build a complete offline lesson from structured input. Start with one keyed MCQ before expanding coverage.

For the implemented input format, CLI workflow, review rules and failure handling see [Offline template lessons](../TEMPLATES.md).

Start after Phase 0. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include script/template.py, pipeline.py, answer_keys.py, cli.py, script/providers.py. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P1-01 Define structured input

A synthetic question with paper key, q, ordered options and language → validated record. Reject duplicate IDs, invalid option counts and ambiguous mappings. Document one fixture and its source path.

Add or extend `tests/test_template_input.py` and run `python -m pytest -q tests/test_template_input.py`.

The [synthetic input](../../../tests/fixtures/template_questions.json) is a JSON array consumed by `vlp.script.template.parse_questions`. Supply a unique slide id, paper key, positive integer q, prompt, language (en or mr) and at least two distinct strings in printed option order. Each key and q pair must be unique. An optional one-based proposed_answer is advisory only. Do not supply answer. This fixture has no real paper or official key.

## P1-02 Resolve official answers

Record + answer_keys lookup → one-based answer and question_ref. Test conflicting proposed answer, missing key and out-of-range key. Park unresolved records for review without guessing.

Add or extend `tests/test_template_keys.py` and run `python -m pytest -q tests/test_template_keys.py`.

## P1-03 Plan slides

Records → ordered hook, MCQ and recap with stable IDs. Save and reuse a plan through the existing plan flow. Test repeatability and edited plan order.

Add or extend `tests/test_template_plan.py` and run `python -m pytest -q tests/test_template_plan.py`.

## P1-04 Compose lessons

Plan → native lesson fields, labels, chapters, thumbnail and YouTube metadata. Add structured vocabulary and reading templates with supplied text and verified figures only. Reject unsupported prose.

Add or extend `tests/test_template_lesson.py` and run `python -m pytest -q tests/test_template_lesson.py`.

## P1-05 Build speech cues

English and Marathi records → say sequences. Test forbidden digits, unknown transliterations, option order, thinking timer before answer and reveal cues.

Add or extend `tests/test_template_speech.py` and run `python -m pytest -q tests/test_template_speech.py`.

## P1-06 Connect CLI and review

Register template, keep manual default, run offline against synthetic inputs. Two identical runs produce equivalent JSON. Invalid input leaves prior lesson intact. Confirm review and provenance.

Add or extend `tests/test_template_cli.py` and run `python -m pytest -q tests/test_template_cli.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
