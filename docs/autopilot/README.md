# Autopilot development guide

[Roadmap](../ROADMAP.md) · [Active task](../autopilot/sprint-10/NEXT_TASK.md) · [Current ledger](../autopilot/sprint-10/PROGRESS.md)

Use [offline templates](TEMPLATES.md) for deterministic lessons and the [provider guide](PROVIDERS.md) for Codex, Ollama and hybrid mode. Read the [adapter contract](contracts/PROVIDER_INTERFACE.md) before changing provider behavior.

## Start a session

1. Read [AGENTS.md](../../AGENTS.md) in full, then [scope](MASTER_PLAN.md) and [architecture](ARCHITECTURE.md).
2. Check [progress](PROGRESS.md), [handover](HANDOVER.md), [decisions](DECISIONS.md) and [open issues](KNOWN_ISSUES.md).
3. Run `git status --short`, `git diff` and `git diff --cached`. Inspect untracked files separately. Preserve unrelated edits. Resolve discrepancies against actual code and tests.
4. Open the active phase from the checklist. Follow [testing](TESTING.md) and [security](SECURITY.md). Work within the user's authorized scope.
5. After each task or partial milestone, record files, test results and the next concrete action in the handover. Check off only accepted tasks. Never assume a clean working tree means the previous agent committed its work.

## Reference

- [Technology choices](TECH_STACK.md), [database](DATABASE_SCHEMA.md), [configuration](CONFIGURATION.md), [CLI](CLI_REFERENCE.md)
- [Providers](contracts/PROVIDER_INTERFACE.md), [workflow](contracts/WORKFLOW_STATE.md), [events](contracts/NOTIFICATION_EVENTS.md), [errors](contracts/ERROR_CODES.md)
- [Existing pipeline](../PIPELINE.md) and [textbook visuals](../TEXTBOOK_VISUALS.md)

## Prompt for a new agent

> Read AGENTS.md and docs/ROADMAP.md. Follow the active next-task pointer, verify the current repository state and continue the next approved task using the documented Learn by Building methodology.

An agent on another machine needs the same repository revision and pending changes. Transfer reviewed code and docs only. Keep secrets, lesson outputs and source materials local.
