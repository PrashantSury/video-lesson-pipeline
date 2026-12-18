# Sprint 10 implementation report

Baseline `55b9f5d`. This change covers exact image placement in generated exam-prep lessons.

## From saved crops to slides

The existing crop workflow stores directives beside a lesson, PNGs in its assets
folder and checksums, measured geometry and provenance alongside each PNG.
Direct PDF crops have no directive. The old intended-slide slug can change
when slides are inserted. Exam-prep generation did not connect the crop evidence
to Sprint 9 content IDs. The baseline Planner had no interactive PDF crop editor.

- `src/vlp/figures.py` accepts optional positive paragraph or stanza numbers and named regions.
- `src/vlp/image_mapping.py` reads existing directives and direct crop provenance. It checks
  the actual source and PNG through the existing evidence functions. Direct crops use
  an episode-local key derived from the PNG name. No new crop store is needed.
- `src/vlp/exam_lesson.py` checks mapping drift during reconciliation, refreshes assignments
  on reuse of the same educational content and carries them across regeneration.
- `src/vlp/lesson.py` excludes the derived crop identifier from glyph checks.
  `src/vlp/pipeline.py` checks mapped figures before rendering. The existing
  lesson, chunk and PNG hashes handle cache invalidation. The original audio,
  QA, review and approval paths remain in use.
- `src/vlp/dashboard/planner.py`, `app.py` and `static/js/planner.js` add the
  row warning, crop and draft previews, section and content picker, manual move,
  removal and automatic reset. Writes require local origin, CSRF token, project
  lock and current lesson version. Protected lessons remain read-only.
- `tests/test_sprint10_image_mapping.py` covers matching, identity, persistence,
  source and image changes, approval protections, conflicts, legacy behavior,
  MCQ data, a synthetic PDF crop, preview rendering and incremental chunk hashes.
- The schema and handover are in TEMPLATES.md, PROGRESS.md and HANDOVER.md.

## Decision rules and storage

Manual choices take priority. Otherwise match document path, checksum and actual
PDF page plus every supplied source anchor. For external roots the older lesson
provenance contains only a basename, so the configured episode file must also
match. Without anchors, only a unique eligible educational slide qualifies.
Printed page labels never drive matching. No first-match tie breaking occurs.
Missing evidence, a changed target, conflicting images and unverified crops
produce warnings. The renderer supports one figure on text, steps, MCQ or
practice slides. The picker disables unsupported layouts. No extra slides,
educational content or narration are generated.

The authoritative choice lives in `meta.image_assignments[crop_id]` in lesson JSON.
The mode is auto, manual or removed. Target is a stable content ID, including
a split child's ID. Stored fingerprints detect source and educational changes.
Generated `figure` and `mapped_crop` are a projection of eligible verified choices.
A deliberate removal persists until reset. Previewing an unverified crop draws
a temporary frame without modifying the saved slide or verification record.

## Local Marathi acceptance

Isolated project under `output/s10-local/`, using the three existing Sprint 9
acceptance lessons and the configured Balbharati PDF. Original lessons, source
material and human records were left alone. The following files are local,
ignored evidence. They should not be committed.

| Lesson | Observed result | Evidence under output/s10-local |
| --- | --- | --- |
| lesson-0101 | Test crop of stanza two, PDF page 11, printed page 1, matched slide 3 automatically | automatic.png |
| lesson-0201 | PDF page 14, printed page 4, produced multiple candidates. A deliberate manual selection of slide 2 was corrected to slide 3. Both choices survived forced regeneration. | ambiguous.png, before.png, after.png |
| lesson-0301 | All 18 slides regenerated with no crop | text-only.png |

The isolated Planner returned crop previews and accepted both assignment updates over
HTTP. The before and after contact sheets use the real compositor with a temporary
in-memory figure for inspection. No overflow or missing glyphs were reported in
those frames. The two six-second comparison clips `draft-before.mp4` and
`draft-after.mp4` show those stills in sequence. They are silent placement
demonstrations. No human verification was available for the two test crops,
so normal Make videos output excludes them. The crop tool warned about possible
legacy-font extraction damage. Check the printed text and rights before reuse.

## Limits and validation

The browser host timed out and then reported no available browser. The local
Make videos endpoint accepted all three lessons with silent narration and no
skips. Browser click-through and UI screenshots remain unconfirmed. Direct
crops need a directive and human verification before production use. The existing
human verification step remains terminal-only. No real crop was verified or
rejected, and no lesson was signed off, approved or uploaded.

The initial combined focused run passed 63 cases including the Sprint 8.3
quality gate and Sprint 9 and 9.1 suites. The expanded Sprint 10 suite passed
25 cases separately. Ruff, MyPy (92 source files), JavaScript module syntax
and git diff checks passed. The PyMuPDF bound and .github/workflows/ are unchanged.
No push or remote CI result is claimed. Four-environment GitHub Actions
validation remains pending.

The full pytest run passed 1,168 cases with 6 skips and zero failures.
It collected the first 15 mapping cases before the suite was expanded.
The final run of all 25 mapping cases together with test_dashboard.py,
test_exam_outline_quality_gate.py, test_exam_lesson.py and test_sprint9_1_fixes.py
passed 86 cases with 1 skip. These counts overlap.

## Render checks

The isolated silent batch resumed after a stale workflow lease and ended with
three ready-for-review episodes. All three qa.json reports passed. All three
work/layout.json reports have empty overflow and missing-glyph collections.
The contact sheets show intact text, MCQ timers and answer reveals. The first
poem is 46 seconds in silent mode. Its existing duration exception applies
because the textbook has no word list or verified practice questions.
Review the existing source-anchor warnings and omitted unverified past questions.
The Planner preview endpoint returned the automatic and manual frames saved
as lesson-0101-planner.png and lesson-0201-planner.png under output/s10-local.
