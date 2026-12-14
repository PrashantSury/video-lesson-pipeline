# Notification events

Emit batch_started, stage_completed, progress, provider_changed, retry_scheduled, needs_input, failed, ready_for_review and batch_summary.

```json
{"version":1,"event_id":"run1-ep01-4","run_id":"run1","series":"example","episode":"ep01","sequence":4,"type":"needs_input","stage":"script","code":"KEY_MISSING","at":"2026-12-14T09:00:00Z"}
```

Batch events omit episode. Use a stable unique event ID across retries. Commit the worker transition and outbox entry together. Send after commit. Record delivery separately and tolerate duplicate delivery after crashes. Summaries count each episode once by latest status. Never send transcripts, raw errors, files, secrets or local paths. Controls use separate authenticated update IDs.
