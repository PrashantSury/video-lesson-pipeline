# Planner · Concept B

Audited main at 22ce60b on 2026-12-22. The implementation spec, HTML preview (B only)
and preservation matrix were supplied in Downloads. The two local content edits are unrelated.
Only B.1 is authorised. Each later phase depends on acceptance of the previous one.

| Phase | Work | Acceptance evidence required |
| --- | --- | --- |
| B.1 | Group existing controls, add navigation, live guidance, summary and sticky actions | Valid series opens Lessons, empty selection blocks progression, Back preserves inputs, Monitor reachable, browser checks |
| B.2 | Series hierarchy and lesson selection | Validate stale series, paperless exams, filtered selection, pagination, reorder and topic intake |
| B.3 | Drawer, individual themes and assets | Verify overrides, conflicts, off-page placements, focus return and catalog failures |
| B.4 | Review both creation paths | Verify readiness, limits, partial saves, duplicate submission and retries |
| B.5 | Production, review and guarded publishing | Restore persisted runs, exercise filters, history, pause and gated private/unlisted publishing |
| B.6 | Regression, accessibility, responsive checks and docs | Verify keyboard, zoom, Marathi, both palettes and all four specified widths |

## Audit and preservation map

Plan.snapshot supplies series keys, counts, readiness and paged rows. It does not give a
complete display hierarchy or ETA. Keep setup.js and the resource library responsible for
series creation, chapters and PDFs. Preserve listControls, selectionMap, production ordering,
topic IDs, syllabus, quick view and the existing per-lesson editor and import tools.
Selection excludes uploads. Availability is series-wide and cannot predict selected skips.

The preview combines two independent operations. planner.js posts run_selected with voice
and revision after confirmVideos, which writes themes separately and previews loaded pages.
Lesson and plan creation uses /api/generation with provider restrictions. Keep these controls
separate until B.3–4. Image changes use version checks. Monitor uses jobs and batch polling.
There is no approval endpoint. Keep the human guide, silent restrictions and opt-in publish.js
checks. No changes to JSON, APIs, locks, authentication or pipeline state.

## B.1 implementation and checks

The five buttons navigate mounted panels in planner.js. Valid snapshots open Choose Lessons,
an unavailable saved key retries without a key and opens Select Series, and a batch link opens
Monitor. Changing steps leaves the current inputs in the DOM. Confirm invokes the existing
video dialog and Escape restores the prior step. The sticky action never submits a batch.
The separate lesson creation button retains its existing submission semantics. Monitor is
available independently of selection. Chai variables style the shell in base.css.

Learning note — Keeping the forms mounted preserves event listeners, unsaved text and voice
settings. Only the active panel participates in keyboard navigation. The selection map owns IDs,
and changing a step does not change backend readiness or human approval. A sticky footer follows
its closest scroll container. At narrow widths the document scrolls, so Planner releases the
inner overflow container. The first 360 px screenshot caught this and the test now checks it.

| Coverage | Evidence |
| --- | --- |
| Existing JS contracts and missing/stale series, empty results, batch links | node --experimental-default-type=module tests/dashboard_ui.mjs passed |
| Steps, disabled CTA, Back, voice retention, cross-page IDs, drawer themes, placement, dialog Escape, viewport | python tests/dashboard_101.py passed at 360 and 1440 px in Chrome with local playwright-core and synthetic data |
| Planner handover, generation, publishing and themes | 63 baseline cases completed at 100% with no failure markers |
| Static checks | ruff check src tests passed. mypy src/vlp found no issues in 107 files |

Run the focused suite with the project virtual environment activated.

~~~powershell
python -m pytest -q tests/test_sprint3_planner_handover.py tests/test_dashboard_generation.py tests/test_dashboard_publish.py tests/test_sprint10_1c_themes.py
~~~

Local screenshots are in ignored output/planner-before-{360,1440}.png and
output/planner-after-{360,1440}.png. No generated files belong in git.
Open checks for B.6 include additional widths, dark mode visual inspection, zoom and assistive
technology. B.2 awaits owner approval.
