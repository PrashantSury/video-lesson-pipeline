# Source review and rollout

VLP runs the additional source audit in **shadow mode** by default. The audit records exceptions and leaves existing review decisions intact. Local model calls are opt-in. No mode signs a review item, verifies a figure, authorizes publication or replaces a teacher edit.

## Review a build

Open Lesson Prep, select an objective and build its preview. A separate request checks the saved lesson and returns exceptions. The preview check does not update episode state. After pipeline review, the Advanced Content Editor shows the last saved findings, source locations and any supported suggestions. Use **Show all fields** to inspect resolved content. Rebuild after editing a template. The last saved report describes that build only.

For a CLI review, use the existing script and review commands on a prepared episode. The offline example can be checked locally with the following commands.

```sh
vlp plan --series example
vlp script --series example ex01 --offline
vlp review --series example ex01
```

Look in the episode output directory for `source-review.json`. The `review-history` subdirectory keeps distinct report snapshots by digest. Reports can contain lesson excerpts and should stay in private output storage. A record contains the slide ID, checked fields, exact matches and mapped document checksum. An exception identifies the slide and any missing fields. The existing review report remains authoritative for structural errors, official keys, human checks and rights.

## Supply source evidence

Generated passage slides and questions can reuse their existing `supporting_passage_source`. For other slides, add `review_sources` to the syllabus teacher template, or to a manual lesson's `meta`. The keys must match the actual slide IDs. Each entry identifies one original document under the configured sources root. Use a real SHA-256 digest of the file, a one-based PDF page, or a form-feed-delimited page for UTF-8 text.

```json
{
  "review_sources": {
    "example-slide": {
      "file_path": "textbooks/example.pdf",
      "pdf_page": 12,
      "checksum": "<SHA-256 of the source file>"
    }
  }
}
```

Only choose material the teacher trusts. The checksum detects subsequent changes. It cannot establish the authority of a new mapping. Unmapped content, multiple pages, missing native PDF text, ambiguous matches, paraphrases and changed files require review. Candidate search results never count as proof. The audit compares normalized, unique lines including spoken segments. It checks question and option order on the mapped page, key agreement, teaching-stage order, explanation structure and numeric consistency. Exact matches establish textual correspondence only. They do not prove implications, pedagogical suitability or attribution.

## Configuration and rollback

| Setting | Effect |
|---|---|
| `VLP_SOURCE_REVIEW=shadow` | Gather findings and retain the normal human workflow. |
| `VLP_SOURCE_REVIEW=enforce` | Add unresolved exceptions to the human sign-off queue and require additional delivery checks. Re-review older episodes before rendering. |
| `VLP_SOURCE_REVIEW=off` | Disable new audit reports, preview checks and extra QA. Existing approvals remain subject to source-change checks. |
| `VLP_REVIEW_OLLAMA=1` | Enable advisory loopback Ollama review on mapped pages during normal pipeline review. Leave unset for deterministic operation. |

Restart the dashboard and workers together after changing settings. Local review uses the existing model selector, quota store and a cache keyed by model and prompt content. It allows up to three attempts per eligible slide and twelve generation calls per review. Invalid, oversized or unavailable results require inspection. Model output cannot clear a deterministic finding. A replacement must appear uniquely on the source page before the editor can display it. The model never writes the lesson.

In enforcement mode a generated question missing an excerpt may recover one unambiguous source line for a direct location question. This requires a matching official key, a verified single-page passage, a unique answer and no authored excerpt. The normal lesson review runs afterwards. Other proposed changes remain drafts. To roll back enforcement, return to shadow mode and re-review. Preserve original revisions and inspect existing sign-offs before changing policy.

## Integration and qualification

| Batch | Runtime path | Regression coverage |
|---|---|---|
| A | Dashboard modules, planner and preparation caches, Studio status, revision backup | Concurrent reads and invalidation, route switching, blocked builds, dashboard HTTP tests |
| B | Syllabus builder, lesson evidence, answer keys and educational QA | Changed keys, stale documents, wrong option order, unsupported narration |
| C | Pipeline review, optional local model, sign-off queue and report history | Model test doubles, retries, teacher preservation, invalidation |
| D | Lesson Prep and Studio, chunk layout, captions, timeline, decoded MP4 | Preview route, source excerpts, timing, rendered demo and frame comparisons |
| E | Rollback, shadow evaluation and staged rollout | Run lint, typing, tests and performance checks before enabling enforcement |

Full rebuilds use the same builder and audit. Studio backs up existing artifacts before generation and stops on backup failure. Render-only operations preserve authored text. Source changes roll a previously audited active episode back to scripted on synchronization. Imported videos keep their separate file review because they lack a lesson timeline. Uploaded episodes remain frozen.

Enforcement compares actual captions to the timeline and resolved narration, and checks synchronized speech, pronunciation, encoded speech waveform agreement with the mix, and a representative frame per slide against its chunk. It fails closed for unverifiable delivery, including custom clips and audio at least one hour long. The comparison is not an independent speech transcription or a semantic check of every diagram. Existing figure checks remain necessary.

Before expanding automation, compare shadow results with independently reviewed lessons across real subjects, styles and languages. Measure missed factual errors, false alerts, source coverage, edit burden, and cold and warm p95 under representative concurrency. Review disagreements before enabling enforcement. Automatic human sign-off and publication are outside this rollout.

## Verification on the local feature branch

Base commit `692ef1dbea14c99c76c32498c8c092ee48f14e61`. Ruff passed and mypy checked 168 source files successfully.

- The broad run excluded the separately run chunk file. It finished with 2,725 passed, 11 skipped, and three initial failures. Two exposed a changed PDF reader call signature. One exposed a new warning in a legacy lesson. The fixes preserve the original full-scan call and keep shadow output separate.
- A 71-test run including the chunk suite passed. The final targeted run passed all 193 tests, including those three cases. Counts overlap. A second complete suite run after the fixes was not performed.
- The synthetic six-slide offline demo passed caption, speech-plan, voice-sync, decoded audio and sampled-frame comparison checks. A separate two-frame check showed the answer banner clearing at the explanation cue, with the selected option still highlighted.
- Headless Chromium exercised all ten dashboard routes against a temporary Marathi fixture. Publishing status returned the expected 403 with publishing disabled. No page script exceptions or provider status requests were observed during the final route run. The fixture has no real uploaded content.
- The final browser measurement from navigation to an attached editor form took 2,002 ms cold. Across 20 repeat visits, p95 was 557 ms. An earlier run measured 2,736 ms cold and 180 ms warm p95. Under concurrent encoding a previous run reached 1,096 ms warm p95. These observations do not establish the one-second cold, 200 ms cached or 500 ms editor targets. Save, search and queue latency remain unqualified.
- No production source corpus, actual local language model or independently graded lessons were available. No claim about the reduction in teacher workload or real-world false approvals has been established. Keep shadow mode enabled. The local model was tested with synthetic replies. The worker retains mandatory teacher and publishing gates.

The next qualification step is to run the same checks on representative, rights-cleared lessons and compare flagged and missed errors by subject and teaching style. The principal latency risk is preparing a previously unseen objective while the machine is encoding video.
