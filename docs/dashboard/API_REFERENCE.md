# Local HTTP contracts

Use URLs relative to the displayed loopback origin. HTML and JSON are uncached. Inspect HTTP status before decoding. Treat unknown fields as optional. Never use GET for production mutations.

| Method and path | Result |
|---|---|
| GET /ui/ | Dashboard shell. /ui redirects here. CSS and modules use explicit paths under /ui/ |
| GET /api/snapshot | Object with episodes and skipped_series count. Rows contain series, id, topic, language, state, open_review, hash and nullable drift |
| GET /api/health | Array of name, status and note strings. OAuth is unchecked. Worker reports lease observations |
| GET /plan | Series planner with revision and request token |
| GET /?run=ID and /status.json?run=ID | Batch HTML and status JSON. Without a default run the root opens planning |
| GET /preview/EP/ASSET?run=ID | Existing batch-bound thumbnail, contact sheet or review summary |
| POST /plan, /pause, /resume | Same-origin form posts with token. Planner includes series, rev and action. Batch controls use run. Success redirects. A conflict requires fresh state |

## 5A media contract

Snapshot rows add preview (boolean) and poster (nullable thumbnail filename). GET or HEAD /api/preview/{series}/{episode}/{asset} accepts final.mp4, thumbnail.png or thumbnail.jpg. Use the series stem, never a filesystem path. Full GET returns 200. Single byte ranges return 206 with Content-Range and exact Content-Length. Invalid or unsatisfiable ranges return 416 with bytes */size. HEAD returns full metadata without a body. Missing or ineligible media returns 404. Invalid Host returns 403.

Future QA, quota, jobs and event endpoints require documented schemas and tests before use. No dashboard approval or upload endpoint exists.
