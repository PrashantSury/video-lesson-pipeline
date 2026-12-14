# Architecture

## Existing boundaries

[CLI](../../src/vlp/cli.py) dispatches to [Pipeline](../../src/vlp/pipeline.py). Pipeline.script builds a brief, optionally saves or consumes a slide plan, validates a candidate and delegates saving to [providers](../../src/vlp/script/providers.py). Manual scaffolds can return normally while still in draft. Inspect episode state before proceeding.

[Manifest](../../src/vlp/manifest.py) owns the locked series store and content hashes. [Review](../../src/vlp/review.py) flags non-human providers. Preserve review obligations for generated content. Existing chunks own incremental rendering and restitching.

## Proposed flow

```mermaid
flowchart TD
  CLI --> Worker
  Dashboard --> Worker
  Telegram --> Controls --> Worker
  Worker <--> Checkpoints
  Worker --> Graph --> Pipeline
  Pipeline --> Template --> Enrichment --> Validation
  Template --> Validation
  Validation --> Review --> Render --> QA --> Handoff
  Pipeline <--> Manifest
  Graph --> Outbox --> Telegram
```

The worker selects an eligible episode and invokes a graph node for one stage. Reconcile the manifest after the call before checkpointing. Never hold a series lock during model calls. Check input hashes again before writing. Serialize mutations per episode, with one render at a time initially.

A blocked episode yields the worker to the queue. The graph stops at a review packet. Neither the dashboard nor Telegram can approve an episode. Use the [workflow contract](contracts/WORKFLOW_STATE.md) for restart rules.
