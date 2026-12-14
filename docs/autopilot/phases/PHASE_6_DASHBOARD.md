# Phase 6 · Dashboard and scheduling

Display local production status and resume scheduled work without duplicate workers.

Start after Phase 5. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include dashboard/app.py, orchestrator/worker.py, cli.py, ../../docs/autopilot/CONFIGURATION.md. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P6-01 Build dashboard

Read-only snapshot → episode queue, stage, attempts, provider availability and last update. Test stale worker and empty batch.

Add or extend `tests/test_dashboard_snapshot.py` and run `python -m pytest -q tests/test_dashboard_snapshot.py`.

## P6-02 Display previews

Episode ID → bounded local thumbnail, contact sheet and review summary. Reject traversal and external paths.

Add or extend `tests/test_dashboard_preview.py` and run `python -m pytest -q tests/test_dashboard_preview.py`.

## P6-03 Connect controls

Validated settings and commands → same worker interface as CLI. Test duplicate start, local binding and secrets excluded.

Add or extend `tests/test_dashboard_controls.py` and run `python -m pytest -q tests/test_dashboard_controls.py`.

## P6-04 Schedule startup

Windows task definition → explicit working directory, interpreter and resume command. Test missed runs, overlapping starts, disable and removal in a disposable environment.

Add or extend `tests/test_scheduler.py` and run `python -m pytest -q tests/test_scheduler.py`.

## P6-05 Report production

Event history → daily totals, elapsed time and available provider metrics. Test timezone boundaries, unavailable usage and retried episodes counted once.

Add or extend `tests/test_dashboard_metrics.py` and run `python -m pytest -q tests/test_dashboard_metrics.py`.

## P6-06 Rehearse handover

Synthetic batch → interrupted run, parked episode, restart, QA summary and dashboard. Record evidence and remaining live checks in HANDOVER.md.

Add or extend `tests/test_autopilot_e2e.py` and run `python -m pytest -q tests/test_autopilot_e2e.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
