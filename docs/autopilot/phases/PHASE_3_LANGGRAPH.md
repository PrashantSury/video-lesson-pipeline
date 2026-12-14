# Phase 3 · LangGraph orchestration

Run a batch through QA with durable pause and recovery. Prove one episode can wait while another finishes.

Start after Phase 2. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include orchestrator/graph.py, orchestrator/worker.py, orchestrator/checkpoints.py, cli.py. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P3-01 Persist runs

Series selection → unique batch and episode threads. Test duplicate starts, lock contention and schema migration on temporary SQLite.

Add or extend `tests/test_workflow_store.py` and run `python -m pytest -q tests/test_workflow_store.py`.

## P3-02 Wrap pipeline stages

Current VLP state → next valid stage. Test draft, imported, reviewed, QA passed, approved and frozen episodes. Never regenerate an existing human lesson automatically.

Add or extend `tests/test_workflow_nodes.py` and run `python -m pytest -q tests/test_workflow_nodes.py`.

## P3-03 Implement batch controls

Run, status, pause and resume → checkpointed progress. Test safe boundaries, parked episodes, finite queue and one active render.

Add or extend `tests/test_workflow_controls.py` and run `python -m pytest -q tests/test_workflow_controls.py`.

## P3-04 Recover after restart

Kill between stage write and checkpoint → reconcile hashes and skip completed effects. Test changed lesson and interrupted render.

Add or extend `tests/test_workflow_restart.py` and run `python -m pytest -q tests/test_workflow_restart.py`.

## P3-05 Stop at review

QA result → preview summary with review items and dry-run information. Test no calls to human-only actions or upload transport.

Add or extend `tests/test_workflow_gate.py` and run `python -m pytest -q tests/test_workflow_gate.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
