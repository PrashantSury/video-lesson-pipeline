# Operating boundaries

Follow [AGENTS.md](../../AGENTS.md) and [Autopilot boundaries](../autopilot/SECURITY.md). Bind only to 127.0.0.1. Do not expose through a proxy. Localhost is shared with local processes. Stop the server when finished on a shared workstation.

- Check Host for reads and Origin, token, length and content type for controls. Keep same-origin resources, no cross-origin API access and no framing. Planner topic batches allow at most 96 KiB for percent-encoded multilingual text; legacy and other control forms remain at 4 KiB.
- Treat identifiers, YAML, lesson text and metadata as untrusted. Resolve identifiers through the project. Allow only fixed asset names and reject filesystem escapes and aliases. Never serve arbitrary source paths or directory listings.
- Stream with bounded memory. Reject unsupported ranges, close handles on cancellation and avoid raw paths or exception details in responses. Keep media reads independent of the worker lock.
- PDF intake accepts one raw `application/pdf` body with a declared, bounded length. Require exact loopback Host/Origin and the dashboard token; reject duplicate or unknown upload fields, unsafe names, corrupt/encrypted PDFs, and symlinked staging or destination paths. Stage under `sources/inbox/dashboard/`, then file and index only through the existing ingest code and project lock. Never overwrite an existing source.
- OCR is optional and user-selected; it requires local Tesseract. Do not send uploaded source material to external services.
- Dashboard lesson generation is restricted to local `manual`/`template` providers with offline mode. It is asynchronous, bounded to 32 episode IDs, protects existing lessons and plans, and records durable per-episode results. Workflow status reads are bounded and read-only; active child work shares the project lock and child slot.
- Silent preview render provenance is recorded in the manifest, metadata bundle and episode state. Missing or silent provenance fails closed at approval and upload; the review view must not present preview-only media as eligible for human approval.
- Never expose tokens, account details, raw environment variables or unfiltered logs. No external checks or notifications without authorization.
- Only humans run signoff, approve and real figure verification or rejection. Preserve private or unlisted defaults. Do not edit state files, bypass prompts or publish. Show recorded decisions without offering mutation controls.
- Use the chunk workflow for media edits. Re-run required QA and return changed work to human review. A preview never establishes approval.
