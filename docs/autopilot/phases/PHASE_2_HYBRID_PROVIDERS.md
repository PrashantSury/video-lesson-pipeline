# Phase 2 · Hybrid providers

Allow either Codex CLI or Ollama for both creative explanations and Marathi narration. No hardware purchase or live credentials are prerequisites for mocked tests.

The [operator guide](../PROVIDERS.md) covers modes, permissions, setup and recovery.

Start after Phase 1. Each task builds on the preceding task. Suggested implementation files relative to `src/vlp/` include script/providers.py, script/codex.py, script/ollama.py, script/hybrid.py, config.py, cli.py. Use existing modules when appropriate.

Each section specifies the required behavior and acceptance checks. Test names are proposed. Record actual paths in the [handover](../HANDOVER.md) and follow the [test policy](../TESTING.md).

## P2-01 Define adapter interface

Task request → validated patch or typed failure. Use contracts/PROVIDER_INTERFACE.md. Test unknown fields and compatibility with existing providers.

Add or extend `tests/test_provider_contract.py` and run `python -m pytest -q tests/test_provider_contract.py`.

## P2-02 Implement Codex CLI adapter

Minimal task JSON via stdin → structured reply. Check installed CLI capabilities, isolated read-only execution, account auth, missing executable and malformed output with a fake executable.

Add or extend `tests/test_codex.py` and run `python -m pytest -q tests/test_codex.py`.

## P2-03 Implement Ollama adapter

Model and endpoint → bounded structured reply. Stub local and explicitly configured remote servers. Test unavailable model, truncated response and cancellation.

Add or extend `tests/test_ollama.py` and run `python -m pytest -q tests/test_ollama.py`.

## P2-04 Route tasks

Template lesson → enriched copy. Exercise both providers in both roles, mixed routes and disabled enrichment. Preserve source links and provenance.

Add or extend `tests/test_hybrid_routes.py` and run `python -m pytest -q tests/test_hybrid_routes.py`.

## P2-05 Bound fallback

Retryable failure → next distinct allowed provider or parked task. Test cycles, exhausted allowance, local-only content and denied paid fallback.

Add or extend `tests/test_provider_fallback.py` and run `python -m pytest -q tests/test_provider_fallback.py`.

## P2-06 Check health

Config → redacted capability report per adapter. Distinguish absent binary, login required, unreachable endpoint and missing model. No generation or downloads.

Add or extend `tests/test_provider_health.py` and run `python -m pytest -q tests/test_provider_health.py`.

## P2-07 Enforce timeouts

Hung adapter → terminated request with typed timeout. Test worker cleanup and late results ignored on Windows and POSIX.

Add or extend `tests/test_provider_timeout.py` and run `python -m pytest -q tests/test_provider_timeout.py`.

## P2-08 Protect facts

Malicious patch → rejected before saving. Test changed answer, question, option order, figure verification, citations and digits in Marathi speech.

Add or extend `tests/test_hybrid_integrity.py` and run `python -m pytest -q tests/test_hybrid_integrity.py`.

## P2-09 Expose configuration

CLI provider choice → validated config and dispatch. Document direct generation and hybrid enrichment separately. Reject unsupported planning flags explicitly.

Add or extend `tests/test_hybrid_cli.py` and run `python -m pytest -q tests/test_hybrid_cli.py`.

## P2-10 Exercise failure matrix

Fake adapters → deterministic contract suite covering success, schema errors, quota and authentication. Assert no secrets logged.

Add or extend `tests/test_provider_matrix.py` and run `python -m pytest -q tests/test_provider_matrix.py`.

## P2-11 Integrate with VLP

Synthetic lesson → enrichment → review. Test previous file recovery and human review items. Record optional live smoke results separately.

Add or extend `tests/test_hybrid_integration.py` and run `python -m pytest -q tests/test_hybrid_integration.py`.

## P2-12 Publish operator instructions

Example config → reproducible setup, switch and disable steps. Verify help examples and record untested live model quality.

Add or extend `tests/test_hybrid_docs.py` and run `python -m pytest -q tests/test_hybrid_docs.py`.

## Exit

Demonstrate the objective above on synthetic data, run regression checks, update operator instructions and reconcile the [checklist](../PROGRESS.md). Record any live checks still pending.
