# Decision log

Phase 0 proposals dated 2026-12-14. Append superseding decisions with rationale, affected tasks and migration impact.

| ID | Decision | Reason |
|---|---|---|
| D01 | Keep manual as default. Add opt-in templates and hybrid routing. | Preserve current scripts and limit model usage. |
| D02 | Permit Codex or Ollama for either enrichment task. | Model choice can change independently of hardware and lesson structure. |
| D03 | Disable automatic paid fallback. Require explicit permission for external processing. | Avoid unexpected cost and source disclosure. |
| D04 | Keep the manifest authoritative. Store worker progress separately. | Existing invalidation and approval rules remain in force. |
| D05 | Stop unattended processing after QA and preview. | Human verification, sign-off and publishing stay separate. |
| D06 | Start with one local worker and one render. | Simplifies recovery and avoids duplicate writes. Revisit after contention tests. |
| D07 | Hybrid planning stays deterministic. Limit rewriting to explanations and eligible Marathi narration. | Preserve official wording, options and answer reveals. Direct authoring remains an explicit separate choice. |
| D08 | Require HTTPS for remote Ollama and native Codex account authentication. | Avoid plaintext remote prompts and accidental fallback to an API key. Local loopback HTTP is supported. |
