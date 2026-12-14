# Workflow state

One graph thread per (run_id, series, episode). Persist stage, input digest, attempt, next eligible UTC time, current provider, last error code, pause request and last event sequence. Keep artifact references relative to the project.

| Worker status | Transition |
|---|---|
| queued | Acquire exclusive episode lease, reconcile VLP and select stage |
| running | Complete one stage, persist evidence, then queue next stage |
| retry_wait | Requeue when eligible and within budget |
| paused | Resume only after control request and reconciliation |
| needs_input | Recheck prerequisite after intervention. Leave blocked if unchanged. |
| ready_for_review | Stop after QA and prepare local handoff |
| failed | Stop after unrecoverable failure and record remedy |
| skipped | Record already frozen, approved or ineligible work |

VLP alone owns planned → scripted → reviewed → rendered → qa_passed → approved → uploaded. No worker transition grants approval. Preserve imported episode handling and existing human edits.

On restart compare current VLP state, hashes and artifacts to checkpoint evidence. A completed stage with valid output can advance after a lost checkpoint. Dirty inputs invalidate downstream progress. An ambiguous provider call with no saved result requires reconciliation before another billable call. Never replay an upload. Pause at a safe boundary and release the lease.
