# Architecture

## Existing boundaries

[CLI](../../src/vlp/cli.py) dispatches to [Pipeline](../../src/vlp/pipeline.py). Pipeline.script builds a brief, optionally saves or consumes a slide plan, validates a candidate and delegates saving to [providers](../../src/vlp/script/providers.py). Manual scaffolds can return normally while still in draft. Inspect episode state before proceeding.

[Manifest](../../src/vlp/manifest.py) owns the locked series store and content hashes. [Review](../../src/vlp/review.py) flags non-human providers. Preserve review obligations for generated content. Existing chunks own incremental rendering and restitching.

## Current authoring paths

The [hybrid router](../../src/vlp/script/hybrid.py) accepts a validated template lesson. Each task receives only the text it needs and the slide digest. It returns a checked patch. The pipeline revalidates the enriched copy and its current answer keys before saving. Direct Codex and Ollama authoring send a broader brief and consume full plan or lesson JSON. Both paths use the same adapters and the existing human review gate.

## Proposed worker flow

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


## Current integration at 7f1ff8f

The earlier worker diagram records design intent. See [checkpoint storage](DATABASE_SCHEMA.md) and [progress](PROGRESS.md) for implemented stages and the open P6-04 startup task. Workflow retries and leases are separate from episode approval. Planner can generate exam outlines, convert them through exam_lesson.py and apply image_mapping.py before rendering. Source jobs and Fetch keep [separate records](sprint-10/DOCUMENTATION_AUDIT.md). A dashboard publish action is distinct from approval.

## Proposed universal flow

```text
exam registry → discovery → Fetch / manual PDF / local import
→ unified ingestion → validation and classification → source master
→ catalog → indexing and extraction → syllabus mapping → lesson planning
→ structured JSON → contextual layout → permitted visuals → narration
→ render → educational QA → human review and approval
→ explicitly authorized publishing → activity and monitoring
```

Registry YAML defines applicability. Adapters only discover authorized candidates. Ingestion stages unknowns, checks confinement and digests and preserves original bytes. Catalog relationships describe scope and authority. Indexes remain rebuildable derivatives. Keep classification, indexing and human verification independent. Resume by comparing stored digest and actual bytes before retry. Surface orphaned records for reconciliation.

Planner tracks planned, generated, reviewed, approved and published coverage independently per syllabus objective. Keep existing JSON, series and source references readable. A material change returns output for QA and renewed approval. Preserve prior successful artifacts on failed replacement. Record job ID, source ID, episode, stage, elapsed time, retry reason and final outcome without credentials or source text. Reconcile uncertain publish results before any repeat. See [decisions](DECISIONS.md).
