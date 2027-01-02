# VLP production handoff

## Shared narrator (3 Jan 2027)

Replaced differing series defaults with Edge Aarohi at +10% and 0 Hz, matching
the Class 4 IQ reference before lesson pacing. All seven series resolved to
Aarohi. 32 focused tests and Ruff passed. Check English and Hindi pronunciation
on the next voiced renders. Existing MP4s were unchanged.

## English slides, Maths and IQ, Studio progress (2 Jan 2027)

Removed Marathi prompt labels from English examples and rebuilt Class 4 English ST-1-1
with cached voice. Verified the 00:34 frame, contact sheet, 173.7 s MP4 and passing QA.
Both English series now resolve English voices. Maths ST-1-3 passed expansion checks
after numeral normalization. ST-1-4 shared three teaching sections with ST-1-1 before
objective-specific preparation and shares none now. Rebuilt the two Maths and three IQ
JSONs with separate practice reveals. Checked first three slides for overflow and glyphs.
Studio returned 202 with a waiting worker, recovered from a simulated polling failure,
and listed 162 topics in 0.41 s cold. Static profile caching retains live RAM safety.
Focused checks passed (118 pytest, one missing-PDF skip, Ruff and Node).
Next, render and verify the five Marathi videos with authorized fresh speech.
Their existing videos predate these lesson changes. English final review remains open.

## Resumed regression run (2 Jan 2027)

Resumed at test_render_theme.py with overlap. The remaining 1,875 tests produced
1,853 passes, 14 failures and 8 Windows symlink skips. All reported failures
from both segments passed on focused reruns. Three HTTP timeouts passed without
code changes. Watch for recurrence under load. No second full run was performed.

Silent renders now have explicit regression checks for blocked voice QA, including
batch recovery. The successful checkpoint test uses a simulated voice evaluator.
Updated syllabus, independent practice and Studio fixtures, and excluded local
Marathi letter recordings from distribution. Production approval rules are unchanged.

## Offline voice verification (2 Jan 2027)

G1b previously received no transcript. The shared QA adapter now transcribes
work/final.wav with local faster-whisper and records evidence in qa.json.
Direct adapter runs on example/ex01 and Class 4 Maths ST-1-1 both flagged
spoken/displayed number mismatches. The example also flagged dead air.
Ruff, mypy and focused voice tests passed, including failed and empty decoding.
Tiny often rendered Marathi in Latin script. Compare a larger Marathi-capable
model against listening samples before attributing mismatches to the teacher.

## Independent practice (2 Jan 2027)

Class 4 IQ ST-1-2 repeated both solved sequences on slides 2 and 5. The shared
builder now reserves unseen prompts before composing examples. QA checks revealed
answers too. Frames from the saved template show +2 worked and +5 withheld until
practice, with २५ after the cue. Regression checks cover mixed digits, masked
duplicates and a single example. Ruff and mypy passed. The existing MP4 remains
unchanged. Verify the next full Studio regeneration with voiced timing.

## Planner loading (2 Jan 2027)

Reused cached series menu YAML and the fast safe parser for fresh active-series checks.
Class 4 Maths median backend rebuild fell from 896 to 712 ms over five warm runs per variant
with matching rows and menu. Planner and cache tests passed. Next measure browser paint and
profile the remaining syllabus status work.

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


### Studio render recovery

Studio used a previous MP4 to mark a stopped Gemini render complete. It now
tracks the latest workflow, hides stale previews and allows a replacement
voice run for a stopped provider mismatch. Reading layouts reserve crop space
even without a sequence diagram. Marathi ST-1-1 regenerated with Edge, passed
16/16 QA checks and served HTTP 206. Studio, workflow and renderer tests passed.
Next, review the local MP4 and source reuse rights before publication.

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

### QA gate and numeric normalization

The preserved Math ST-1-2 frame at 75 s shows the spoken “43 thousand” as `४३ हजार`
with its place-value grouping. G1a had falsely failed because mixed digit/unit text
was not normalized; it now recognizes the displayed value and the lesson check passes.
Root QA now blocks nested G1a failures and G1b statuses other than PASS. Script-derived
timeline text is no longer treated as an audio transcript. Read-only QA leaves G1b
BLOCKED where no genuine transcript is present; do not approve or call this a finished
video. The source revision for the preserved MP4s is unverified, and I did not listen
to the audio or regenerate outputs. Math ST-1-3 still has no final MP4 and its lesson
record remains an incomplete stub.

Focused G1a/G1b and root-gate regressions, Ruff, mypy, and `git diff --check` passed.
Next: provide a valid local transcript/listening evidence path, complete Math ST-1-3
through existing preparation, then safely regenerate and inspect representative output
and verify Dashboard/CLI reuse. Full release and output qualification remain outstanding.

### Universal visual teaching & practice QA completion (2 Jan 2027)

- Preserved all existing dirty edits on `feat/universal-semantic-visual-teaching-engine`
  (root QA blocking on nested G1a/G1b, honest G1b without real transcript, mixed
  digit+scale normalization such as `४३ हजार` / `43 thousand`).
- Hardened `educational_qa.check_lesson_structure_and_explanations` to catch partial
  `examples`→`practice` reuse (`duplicate_examples_practice`) and non-MCQ practice slides
  whose `reveal_body` is empty or repeats the prompt (`practice_missing_answer_reveal`).
- Added universal `advertisement_card` routing (`visual_asset_router.py`) and rendering
  (`v2_layouts.py:draw_diagram_panel`), preserving headline, date, time, place, offer,
  and condition rows instead of converting ads into generic `concept_flow` diagrams.
- Repaired local gitignored lesson JSONs for all 7 benchmark episodes (`class4-scholarship-marathi`
  `st-1-1..st-1-5`, `msce-scholarship-class-4-paper-1-maths` `st-1-1`, `st-1-2`): unseen
  practice with real answer reveals, dialogue/ordering/ad completeness, missing `टक्के`
  narration fixed, G1a `3` mismatch fixed, no pre-timer answer giveaway on `maths/st-1-2`,
  and `place_value` diagram wired on `maths/st-1-2/s02-examples`. All 7 now report
  `g1a=PASS (0)` and `ls=[]`.
- Rendered and inspected `advertisement_card` and Marathi `place_value` PNG previews
  (zero clipping/overlap). Focused regressions (`tests/test_universal_visual_teaching_qa.py`)
  and Ruff passed; mypy verification in progress.
- Remaining: regenerate full voiced MP4s outside the sandbox (Edge/Gemini TTS & Tesseract OCR)
  and provide genuine audio transcript evidence for G1b, plus complete Maths ST-1-3.
