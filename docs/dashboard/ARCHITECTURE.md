# Architecture

| Owner | Responsibility |
|---|---|
| src/vlp/dashboard/app.py | Loopback HTTP, fixed asset routes, planner API, request validation and worker launch |
| snapshot.py | Read-only StateStore snapshots, drift, workflow leases and daily metrics |
| planner.py and scheduler.py | Series planning, order, batch reservation and optional scheduled resume |
| static/index.html, css and js | Persistent shell, theme preferences, view rendering, planner queue and interaction |
| media.py (5A) | Resolve approved filenames for registered episodes and stream bounded byte ranges |

## Data flow

The series filename stem identifies a configuration. Its internal name identifies the output directory. Join an episode by series key and episode ID. Include manifest-only imports. A snapshot reads atomically replaced manifests without taking writer locks. The recorded state can lag files. Never invoke pipeline sync from a GET. Check current registration and file availability again on each media request.

A browser view owns its requests and media. A single local snapshot poller backs off after failures, and its timer is cancelled when the page is left. Notifications are browser-local, explicitly enabled and deduplicated. Discard late view responses after navigation. Pause and release old video sources. Keep control requests serialized even when media transfers run concurrently. The worker file lock remains authoritative across processes.

## Extension points

artifacts.py joins episode records and rendered artifacts. snapshot.py also reports usage, diagnostics and bounded workflow events. The review endpoint summarizes saved evidence without making decisions. views.js handles the details drawer, chunk inspector and quota view. Keep JSON contracts small. Split JS by view as it grows and register each new asset in app.py and pyproject.toml. Prefer a single reader per artifact format. Derive data using existing pipeline functions without triggering generation. Keep settings browser-local unless explicitly authorized.


## Sprint 10 boundary

Today source_jobs.py joins direct subject PDFs with index hashes and upload records. sources_worker.py checks series mapping before processing. Planner filters browser rows. A card preview does not establish the theme of a saved render.

Proposed [dashboard and library requirements](../autopilot/sprint-10/REQUIREMENTS.md) retain the English ChaiCode-inspired shell and existing loopback security. Derive counts and ordering before slicing pages. Keep selection by stable ID, reconcile it on refresh, and validate each mutation server-side. Show selected versus rendered theme and partial failures. Read catalog projections across applicable scopes while keeping staging, index freshness, rights, human verification and publishing eligibility distinct. Preserve old contracts until migration tests pass.

## Implemented Planner list behavior (10.1A)

PlannerPage in planner.py projects the existing snapshot through the [list contract](API_REFERENCE.md#planner-list-controls-r-101a). Plan still computes full series metadata. Paging reduces detailed row transfer and browser rendering but summary, reserved IDs and snapshot preparation scale with series size.

list-controls.js supplies reusable controls, validated preferences and an ID selection Map. Persist selected IDs and list settings per series in browser localStorage for the same origin. An in-memory fallback supports restricted storage within the tab. Expansion starts collapsed on a fresh load. Keep alerts distinct after trimming repeated text. Page requests ignore late responses and refuse to replace open lesson or topic editors. Selection spans filters. Review IDs and Clear selection expose hidden choices. Reconcile deleted and uploaded lessons when mounting the Planner. Backend actions remain responsible for eligibility and revision checks.
