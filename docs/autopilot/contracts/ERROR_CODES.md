# Error handling

Proposed fields include code, stage, safe summary, attempt, optional retry_after and diagnostic reference. A park action sets needs_input and lets the queue continue.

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

Proposed default budget of three total attempts per stage and input digest, including fallbacks. Wait 30 then 60 seconds for transient retries, respecting longer provider delays. Persist counters across restarts. Never cycle through fallback routes or repeat an identical failed correction.
