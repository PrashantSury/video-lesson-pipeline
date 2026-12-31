# VLP production handoff

[AGENTS.md](../AGENTS.md) controls local production. Preserve local series edits, original
revisions and teacher records. Only the owner confirms rights, signs off, approves and publishes.

## M0 baseline (31 Dec 2026, starting at 2a0a0d0)

Preserved available benchmark MP4s, lesson JSON, contact sheets, timelines, QA and
review files under ignored output/m0-baseline. Local lesson revisions are untracked.
The original dark frames and QA reports disagreed with the intended teaching.

- Marathi ST-1-1 slide 8 denied the passage's description of the bird. The official
  key accepts options 1 and 2. Distinguish the opening adjectives from the later
  condition. Forced light_whiteboard Edge render showed the correction at 3:56.
  Changed speech used a different cached WAV while unchanged speech reused its key.
  The shared truth verifier now blocks conflicting modifier explanations even with a key.
- Maths ST-1-1 measured 297.3 s (reported 303.2 s not reproduced). The 16% unit budget
  allows 282 s. A 48 s method repeated the options. Shortened duplicate reasoning and
  corrected the notation in the second worked example without changing the QA limit.
- Maths ST-1-2 accepted the reading of 25,311 for 52,311. The current teacher lesson
  already replaced this item. Regenerated 178.5 s video shows the 43,215 group question
  and counts places from the right. Numeric QA warnings still need investigation.
- Maths ST-1-3 has local syllabus and textbook PDFs but no baseline MP4. The three-slide
  draft has missing explanations. Confirm relevant pages and build actual teaching.
- Planner inspector now shares syllabus action controls and inline error reporting.
  The paused-job and passage-backfill regressions passed. Slide Editor uses the shared
  verifier and optional blind critic. Notebook panels are reachable via asset_plan,
  which can still drop a routed visual on overlap or missing files.

## Next execution order

1. M1 align preparation, key and crop validation, local eligibility and bounded recovery.
2. M2 restore evidence, methods, unseen practice and syllabus coverage across subjects.
3. M3 check actual visual placement, diagram labels, evidence and phone readability.
4. M4 synchronize steady narration and thinking time. Investigate 2.5 s pause warnings.
5. M5 recheck actual frames, audio, correctness and automatic repairs against the baseline.
6. M6 exercise Studio, Planner, Batch, CLI and editor revisions, full upgrades and cache
   reuse. Verify poem, vocabulary and IQ transfer. Keep unresolved critical failures isolated.
