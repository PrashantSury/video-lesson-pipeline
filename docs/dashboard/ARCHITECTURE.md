# Architecture

| Owner | Responsibility |
|---|---|
| src/vlp/dashboard/app.py | Loopback HTTP, fixed asset routes, request validation and worker launch |
| snapshot.py | Read-only StateStore snapshots, drift, workflow leases and daily metrics |
| planner.py and scheduler.py | Series planning, order, batch reservation and optional scheduled resume |
| static/index.html, css and js | Persistent shell, theme preferences, view rendering and interaction |
| media.py (5A) | Resolve approved filenames for registered episodes and stream bounded byte ranges |

## Data flow

The series filename stem identifies a configuration. Its internal name identifies the output directory. Join an episode by series key and episode ID. Include manifest-only imports. A snapshot reads atomically replaced manifests without taking writer locks. The recorded state can lag files. Never invoke pipeline sync from a GET. Check current registration and file availability again on each media request.

A browser view owns its requests, timers and media. Discard late responses after navigation. Pause and release old video sources. Keep control requests serialized even when media transfers run concurrently. The worker file lock remains authoritative across processes.

## Extension points

artifacts.py joins episode records and rendered artifacts. snapshot.py also reports usage and diagnostics. views.js handles the details drawer, chunk inspector and quota view. Keep JSON contracts small. Split JS by view as it grows and register each new asset in app.py and pyproject.toml. Prefer a single reader per artifact format. Derive data using existing pipeline functions without triggering generation. Keep settings browser-local unless explicitly authorized.
