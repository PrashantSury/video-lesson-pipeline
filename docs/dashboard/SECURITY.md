# Operating boundaries

Follow [AGENTS.md](../../AGENTS.md) and [Autopilot boundaries](../autopilot/SECURITY.md). Bind only to 127.0.0.1. Do not expose through a proxy. Localhost is shared with local processes. Stop the server when finished on a shared workstation.

- Check Host for reads and Origin, token, length and content type for controls. Keep same-origin resources, no cross-origin API access and no framing. Never relax the planner policy for the SPA.
- Treat identifiers, YAML, lesson text and metadata as untrusted. Resolve identifiers through the project. Allow only fixed asset names and reject filesystem escapes and aliases. Never serve arbitrary source paths or directory listings.
- Stream with bounded memory. Reject unsupported ranges, close handles on cancellation and avoid raw paths or exception details in responses. Keep media reads independent of the worker lock.
- Never expose tokens, account details, raw environment variables or unfiltered logs. No external checks or notifications without authorization.
- Only humans run signoff, approve and real figure verification or rejection. Preserve private or unlisted defaults. Do not edit state files, bypass prompts or publish. Show recorded decisions without offering mutation controls.
- Use the chunk workflow for media edits. Re-run required QA and return changed work to human review. A preview never establishes approval.
