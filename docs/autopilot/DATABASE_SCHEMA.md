# Workflow persistence

The [SQLite store](../../src/vlp/orchestrator/checkpoints.py) creates runs and jobs in version 1, adds leases in version 2 and records the batch TTS choice and job update time in version 3. Version 4 adds attempt budgets and local notice deduplication. Version 5 adds the redacted event outbox, accepted Telegram update IDs, remote resume expiry and last summary time. Existing jobs produce events on their next stage transition.

Times are UTC Unix seconds. Position preserves the selected episode order. A start that overlaps any nonterminal job in the same series fails as one transaction. An expired lease allows another worker to claim the same thread. The worker renews a 30-second lease every ten seconds and checks its generation on writes and release.

Worker data lives in output/autopilot.db. LangGraph manages output/checkpoints.db separately.

| Table | Key | Essential columns |
|---|---|---|
| runs | run_id | series, created_utc, config_digest, pause_requested, tts, resume_requested (expiry or zero), summary_utc |
| jobs | run_id + episode | position, thread_id unique, stage, status, digest, attempt, next_utc, provider, error_code, sequence, updated_utc |
| leases | series + episode | thread_id, worker_id, generation, expires_utc |
| attempts | thread_id + stage + digest | count, exhausted |
| notices | thread_id + stage + digest + code | created_utc |
| events | event_id | run_id, type, safe_payload, created_utc, delivered_utc, next_utc |
| controls | bot_id + update_id | run_id, processed_utc |
| migrations | version | applied_utc |

Use foreign keys from jobs and events to runs. Index jobs by status and next_utc. Claim leases transactionally and check generation before committing a result. Update job and append event in one transaction. Keep network and render calls outside transactions. Reconcile with VLP after crashes. Test schema upgrades on a disposable copy and refuse newer unknown schemas. Never copy secrets, approval flags or source text into checkpoints.
