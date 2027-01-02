# VLP production handoff

## Workspace access (2 Jan 2027)

The loopback Dashboard previously trusted any local visitor. Projects initialized
with `vlp access` now check sessions before GET, HEAD and POST. A project-local
SQLite database stores invitations, permissions, audit events and Planner credits.
The founder keeps the existing Dashboard. Other members use the scoped account
portal. No existing project was enrolled automatically.

HTTP tests exercise login, logout, direct media denial and scoped creator actions.
Planner tests verify workflow creation with worker launch mocked. The combined
regression run passed 74 tests and skipped one Windows symlink test. Five failures
from the earlier complete run passed on focused retest, including the Windows
review-history paths and Studio status checks. Ruff and mypy passed.

Keep deployment local. Direct shell access is trusted. The portal reconciles
long-video charges after QA and can exceed the initial one-credit reservation.
Before hosted use, isolate operator credentials, enforce provider budgets and
implement durable settlement independent of account-page visits.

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

## Progress on main (31 Dec 2026)

- **M0 (`d8c51d3`)**: Committed baseline handoff, `conflicting_descriptor_reason` verifier,
  and Planner inspector syllabus action controls.
- **M1 (`ef6c180`)**: Committed independent `local_answer_evidence()` across `truth_verifier`,
  `exam_lesson`, `lesson_prep`, `prep_workspace`, and `educational_qa`. Locally solved items
  proceed without intermediate human answer approval; unkeyed official items remain
  `needs_review`; official key mismatches still block. Crop router stays rights-safe and falls
  back to code diagrams/contextual layouts.
- **M3 (`asset_plan.py`)**: Added `_bottom_band_box()` / `_choose_visual_box()` reflow when
  the right-hand visual panel overlaps existing text, instead of silently dropping routed
  diagrams or permitted crops.
- **M4 (`teaching_styles.py`)**: Raised `storytelling` `thinking_pause_sec` from `2.5` to
  `3.0` to match `voice_sync_qa.DEFAULT_MIN_PRACTICE_PAUSE_MS` (resolves the 3 Marathi
  ST-1-1 2500 ms practice-pause warnings).
- **M5 (`truth_verifier.py`)**: Added `_check_place_value_unit_definitions()` catching wrong
  Indian place-value unit definitions (such as `दशलक्ष = १०,००,००,०००` found in local
  Maths ST-1-2 `s04-mcq-1` instead of `१०,००,०००`).

## Remaining real content / verification work

- Fix local Maths `st-1-2.json` (`दशलक्ष` definition, `स्थानक` typo, duplicate practice item)
  and Maths `st-1-1.json` (duplicate `s05-practice`), and author full Maths `st-1-3` beyond
  its 3-slide stub.
- Regenerate representative voiced videos outside the sandbox (Edge TTS / Tesseract OCR
  needed for full render + HTTP loopback tests) and inspect frames/audio.
- Run full release suite (`ruff check src tests`, `mypy src/vlp`, `pytest -q`, `tests/*.mjs`)
  and push `main` once authorized/verified.


### Cleaner reading slides

Automatic reading panels previously crowded out labels with groups of icons.
Keep text visible, show only the focused illustration during its cue and skip
incidental nouns. The Marathi ST-1-1 preview in output/clean-icons shows one
injured bird and a full-width second passage with no overflow or missing glyphs.
Focused renderer and routing tests cover new series. Check the small original
textbook crop for legibility during the next full lesson review.

### Shared classroom icons
The 27 original icons mapped every bird to the same drawing. All series now share 1,588 packaged Fluent illustrations, the original icons and three additional bird poses. Marathi, Hindi and English matches feed vocabulary cards, passage rows and cue-timed diagrams. The ST-1-1 local preview reuses the existing Edge audio and shows the injured bird beside the source crop. See output/icon-build/gallery.html and Marathi-reading-preview.mp4. All 1,618 images were distinct at 56 px. Verified the wheel, Dashboard, focused rendering tests, Ruff and mypy. Word matching still needs review for ambiguous terms. Check the next full generation for missed nouns and pose changes.

### Cloud voice selection
Planner previously forced Edge. Marathi Google presets and English Grok Naksh now use series routing and cached public demos. All five demos decoded. Ruff, mypy, JS syntax and focused voice tests passed. The one Windows long-path failure in the broader Planner/voice/orchestrator selection passed with a short temp root. Live Google Cloud and Grok synthesis remain unverified. Set GOOGLE_TTS_API_KEY and XAI_API_KEY locally before testing real narration. Marathi Naksh remains unverified.

### Gemini Marathi narration
The Planner drawer previously offered only real/silent mode at the top. It now lists six Gemini voices and saves the selected series voice with a refreshed Planner revision. Local Marathi default and both active Class 4 series use Kore. Verified six live preview decodes, a cached 8.52 s Kore maths clip and all six selections through a temporary Dashboard with a two-lesson queue. Focused tests, Dashboard JS, Ruff and mypy passed. The full run had two failures. Both passed in the focused rerun after binding each question to its own source slides and including light_whiteboard in the gallery and scene checks. Gemini previews use the local output/voice-audition/gemini WAVs, excluded from git. Check quota during the first full Gemini episode render.
