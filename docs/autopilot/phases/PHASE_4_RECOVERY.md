# Phase 4 · Bounded recovery

Correct supported failures without overwriting human work or changing official facts.

Start after Phase 3. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include orchestrator/recovery.py, pipeline.py, chunks.py, review.py, qa.py. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P4-01 Classify failures

Stage error → stable code and action. Test every row in contracts/ERROR_CODES.md including unknown errors.

Add or extend `tests/test_recovery_codes.py` and run `python -m pytest -q tests/test_recovery_codes.py`.

## P4-02 Schedule retries

Transient error → persisted next attempt. Simulate clock, restart, quota reset, capped attempts and cancellation.

Add or extend `tests/test_recovery_retry.py` and run `python -m pytest -q tests/test_recovery_retry.py`.

## P4-03 Repair content

Layout or speech diagnostic → scoped patch on generated content. Reject source changes or human edits since snapshot. Run validation again.

Add or extend `tests/test_recovery_content.py` and run `python -m pytest -q tests/test_recovery_content.py`.

## P4-04 Repair chunks

Affected slide → export, validate, apply, restitch and repeat QA. Assert unchanged chunk hashes, stale export refusal and revoked approvals.

Add or extend `tests/test_recovery_chunks.py` and run `python -m pytest -q tests/test_recovery_chunks.py`.

## P4-05 Park unresolved work

Repeated error → one actionable notification and next episode. Test identical failure loop and unsupported QA failure.

Add or extend `tests/test_recovery_park.py` and run `python -m pytest -q tests/test_recovery_park.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
