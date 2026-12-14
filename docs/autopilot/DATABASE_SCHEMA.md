# Workflow persistence

P3-01 provides the [SQLite store](../../src/vlp/orchestrator/checkpoints.py). Version 1 creates runs and jobs. Version 2 adds leases. The migrations table tracks both. Events and controls below are planned. The database is created when a caller constructs WorkflowStore. The CLI does not start workers yet.

Times are UTC Unix seconds. Position preserves the selected episode order. A start that overlaps any nonterminal job in the same series fails as one transaction. An expired lease allows another worker to claim the same thread. A new generation prevents a stale release, even when worker IDs repeat. The future worker must renew leases during long tasks and check generation in the transaction that records a result.

Use output/autopilot.db for worker data. Keep LangGraph-managed checkpoint tables under the checkpointer's own migration control. Use a separate output/checkpoints.db if required by the selected backend.

| Table | Key | Essential columns |
|---|---|---|
| runs | run_id | series, created_utc, config_digest, pause_requested |
| jobs | run_id + episode | position, thread_id unique, stage, status, digest, attempt, next_utc, provider, error_code, sequence |
| leases | series + episode | thread_id, worker_id, generation, expires_utc |
| events | event_id | run_id, episode, sequence, type, safe_payload, delivery_state, next_utc |
| controls | transport + update_id | run_id, action, processed_utc |
| migrations | version | applied_utc |

Use foreign keys from jobs and events to runs. Index jobs by status and next_utc. Claim leases transactionally and check generation before committing a result. Update job and append event in one transaction. Keep network and render calls outside transactions. Reconcile with VLP after crashes. Test schema upgrades on a disposable copy and refuse newer unknown schemas. Never copy secrets, approval flags or source text into checkpoints.
