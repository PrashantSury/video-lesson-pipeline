# Phase 5 · Telegram monitoring

Provide private progress updates and limited controls. Transport failure must leave production progress intact.

Start after Phase 4. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include notifications/events.py, notifications/telegram.py, orchestrator/worker.py, cli.py. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P5-01 Record events

Stage changes → durable redacted outbox entries. Test deduplication and replay after restart.

Add or extend `tests/test_notification_events.py` and run `python -m pytest -q tests/test_notification_events.py`.

## P5-02 Deliver alerts

Queued events → configurable periodic summary and immediate blockers. Test rate limits, offline transport and expired credentials with fake responses.

Add or extend `tests/test_telegram_delivery.py` and run `python -m pytest -q tests/test_telegram_delivery.py`.

## P5-03 Authorize commands

Incoming updates → exact allowlist checks on sender and private chat. Test forged, repeated, stale and unknown commands.

Add or extend `tests/test_telegram_auth.py` and run `python -m pytest -q tests/test_telegram_auth.py`.

## P5-04 Connect controls

Allowed request → status, running, pending, failed, providers, summary, pause or resume. Prove resume cannot clear a review requirement.

Add or extend `tests/test_telegram_commands.py` and run `python -m pytest -q tests/test_telegram_commands.py`.

## P5-05 Document onboarding

Disabled example → opt-in setup, private test notification procedure, token rotation and disable steps. No real messages in CI.

Add or extend `tests/test_telegram_setup.py` and run `python -m pytest -q tests/test_telegram_setup.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
