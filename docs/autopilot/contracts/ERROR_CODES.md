# Error handling

The [classifier](../../../src/vlp/orchestrator/recovery.py) returns a stable code and action. A park action sets needs_input and lets the queue continue. The worker records the stage and code without storing exception messages. Unknown failures log the stage and traceback line numbers locally.

Cancellation pauses the job. A stale patch returns to reconciliation and a repeated stale failure on the same input parks the job. Existing hybrid routing still enforces its own provider policy. The foreground worker uses local templates and the [documented repair limits](../CLI_REFERENCE.md).

| Code | Action |
|---|---|
| KEY_MISSING / KEY_CONFLICT | Park for official source review. Never generate an answer. |
| DRAFT / FIGURE_PENDING | Park for author or human verification. |
| AUTH_REQUIRED / NOT_CONFIGURED / MODEL_MISSING | Try permitted alternative once or park with setup guidance. |
| BINARY_MISSING / UNSUPPORTED / UNREACHABLE | Check the native CLI, required isolation options or server. Hybrid may try another eligible provider. |
| CANCELLED | Discard the result and stop without fallback. |
| QUOTA | Use permitted fallback or wait for known reset. Park if unknown. |
| TIMEOUT / TRANSIENT | Retry only safe operations with bounded backoff. |
| INVALID_OUTPUT / SPEECH / OVERFLOW | Validate a scoped repair or park. |
| STALE_INPUT | Discard patch and reconcile. |
| RENDER_FAILED / QA_FAILED | Retry identified recoverable chunks only. Otherwise park. |
| POLICY_DENIED | Park. No fallback across trust boundaries. |
| UNKNOWN | Fail episode, retain local diagnostic and continue batch. |

The worker allows three attempts for automatic transient recovery per episode thread, stage and input digest. Wait 30 then 60 seconds, respecting longer provider delays. Counters and deadlines persist across restarts. RETRY_LIMIT parks exhausted work. Hybrid fallback remains a separate manual authoring path.
