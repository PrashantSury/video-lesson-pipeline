# Proposed persistence

Use output/autopilot.db for worker data. Keep LangGraph-managed checkpoint tables under the checkpointer's own migration control. Use a separate output/checkpoints.db if required by the selected backend.

| Table | Key | Essential columns |
|---|---|---|
| runs | run_id | series, created_utc, config_digest, pause_requested |
| jobs | run_id + episode | thread_id unique, stage, status, digest, attempt, next_utc, provider, error_code, sequence |
| leases | series + episode | worker_id, generation, expires_utc |
| events | event_id | run_id, episode, sequence, type, safe_payload, delivery_state, next_utc |
| controls | transport + update_id | run_id, action, processed_utc |
| migrations | version | applied_utc |

Use foreign keys from jobs and events to runs. Index jobs by status and next_utc. Claim leases transactionally and check generation before committing a result. Update job and append event in one transaction. Keep network and render calls outside transactions. Reconcile with VLP after crashes. Test schema upgrades on a disposable copy and refuse newer unknown schemas. Never copy secrets, approval flags or source text into checkpoints.
