# VLP dashboard development

Start with [project rules](../../AGENTS.md), [master plan](MASTER_PLAN.md), [progress](PROGRESS.md) and [handover](HANDOVER.md). Dashboard phase numbers are independent of [Autopilot](../autopilot/README.md).

## Run locally

From the repository root with the project virtual environment installed, run
`.venv/Scripts/vlp.exe autopilot dashboard --port 8765`. Open http://127.0.0.1:8765/ui/ in a browser. Use the printed port if different. The server reads static assets on each request. Refresh after CSS or JavaScript changes and restart after Python changes. Stop with Ctrl+C.

The Board shows recorded episodes. Select a series and refresh to read current state. The dot marks a successful local snapshot, with no background polling. Health checks local dependencies and database leases on demand. Use [the planner](../autopilot/DASHBOARD.md) for queue changes. Chunks and Quota currently use labelled examples. Choose **Preview** on a rendered Board row or select **Approval** and choose a series and episode. Playback starts manually. Use the native controls for seeking and fullscreen. Open the video in a new tab for an independent player. Changing episodes or views releases the embedded video.

## Troubleshooting

- No Preview button means no eligible manifest entry with a readable, nonempty final.mp4. Check the series output and refresh. Never edit state.json.
- A missing poster is optional. For playback errors check browser codec support, the selected episode and the current server version. Restart the dashboard after backend updates.
- Expand **Recorded checks** in Approval to see measurements and failures. Human review items and warnings appear separately. Layout reports missing glyphs and overflow when available. A stale or unavailable report requires investigation before any decision. Refresh only reads saved files. Use the CLI for fresh QA and read review.md before acting.

## Developer workflow

1. Inspect tracked, staged and untracked files. Preserve work in progress, including static assets.
2. Read [architecture](ARCHITECTURE.md), [routes](API_REFERENCE.md), [design](DESIGN_SYSTEM.md) and [security](SECURITY.md). Choose the first outstanding acceptance check for the current task.
3. Work with synthetic fixtures. Run [tests](TESTING.md). Record evidence and remaining gaps in both trackers and link any Autopilot impact. Never mark untested acceptance criteria complete.
4. Before distributing, verify the wheel includes every asset. Exclude output, local settings, sources, credentials and generated videos.
