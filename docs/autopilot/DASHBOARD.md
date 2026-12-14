# Local dashboard and scheduled resume

## Dashboard development (2026-12-14)

See [the dashboard guides](../dashboard/README.md) and [tracking](../dashboard/PROGRESS.md). Phase 4 added local health checks. Dashboard and workflow regression tests gave 25 passed and one symlink skip. Browser review remains partial. Use **Preview** on the Board to play a rendered episode and inspect recorded QA, layout and outstanding review items. [Player instructions](../dashboard/README.md).

## Dashboard Phase 3 (2026-12-14)

At `/ui/`, the original Phase 3 placeholder has been replaced by the Phase 5A player. Signoff and approval remain human-only terminal actions. Quota displays a sample upload gauge and queue with audience settings. These views do not access YouTube or modify episode state.

## Pipeline Board and Chunks QA (2026-12-14)

Run `vlp autopilot dashboard` and choose **Pipeline Board** or open `http://127.0.0.1:8765/ui/` using the displayed port. Refresh reads `/api/snapshot` from local series manifests. Drift compares saved and current lesson hashes where available. Imported media is not rehashed. An unavailable API triggers labelled sample data. Chunks QA uses three sample slides and preview-only theme changes. Use **Lesson planner** for production work.

## Plan lessons and start a batch

From the project root in PowerShell, start the planner without a run ID.

```powershell
.\.venv\Scripts\vlp.exe autopilot dashboard --timezone Asia/Kolkata
```

Open [Lesson planner](http://127.0.0.1:8765/plan). Restart older dashboard processes first.

1. Select the series. The planner lists simple filenames such as `example.yaml` in `content/series`.
2. Enter a unique ID such as `lesson-02` and the topic. **Add lesson** appends an episode to the series YAML.
   Enter only a topic suitable for that file. Keep source text in the ignored input folder.
3. Supply [structured input](TEMPLATES.md) in the displayed template folder, for example
   `lesson-02.json`, or provide the authored lesson at `content/lessons/<series>/lesson-02.json`.
   Refresh the page. Available means an input file exists. The worker checks its contents.
4. Use **Up** and **Down** to change future planner order. This is stored locally in
   `output/<series>/planner-order.json`. CLI runs still use YAML order.
5. Choose 1–100 lessons and click **Start silent batch**. The planner selects up to that many available
   episodes in order, skipping existing reservations, imports, missing files and QA-passed or protected work.
   Wait for the worker to finish before editing. Use **Open batch** to resume parked work after correcting inputs.
6. Bookmark the resulting batch URL. Recent batches are also linked from each series.
   If launching the worker fails after reservation, reopen that batch and choose Resume.
   New planner runs use silent audio. Resuming an existing batch preserves its original voice settings.
   A silent preview needs a voiced render and fresh QA before publication.

## Monitor an existing batch

Start a batch normally. While it runs (or after it exits), open a second terminal in the same project environment.

```powershell
vlp autopilot dashboard --run RUN --timezone Asia/Kolkata
```

Open `http://127.0.0.1:8765` on that computer. Use the displayed address if you passed a different `--port`. The dashboard binds to IPv4 loopback only. Do not proxy it or expose it to your network; use the opt-in [Telegram monitor](TELEGRAM.md) for phone updates. The page shows the episode, stage, most recent job update via `/status.json`, attempt and the recorded provider. It reports an expired render/worker lease as stale; it does not probe external providers or estimate API spend. Counts are unique episodes per event type on the selected timezone's calendar day. An episode can appear in more than one category if its status changed. Elapsed time is the span of recorded events, not CPU time.

Preview links serve known PNG/JPG thumbnails, contact sheets and QA review counts for episodes in this run. Missing files return “Preview unavailable.” Pause and Resume use the existing workflow controls. A duplicate worker is prevented by the same per-project lock as the CLI. Pause takes effect at a safe boundary. Neither control can sign off, approve or publish a video.

## Optional Windows scheduling

On Windows, activate the project virtual environment first so the exported task uses its Python interpreter. Export for an existing **silent** batch:

```powershell
vlp autopilot schedule-export --run RUN --at 09:15 --out .\vlp-silent-resume.xml
```

This only writes a new XML file. It does not schedule anything or overwrite an existing file. In Task Scheduler, use **Import Task**, give it a unique name, and review the interpreter, working directory, local trigger time and user account before saving. The definition asks Windows to start after a missed trigger and ignore overlapping instances. The CLI also uses the normal worker lock. A scheduled resume does not clear an explicit pause or restart a batch configured for Edge narration. It leaves parked episodes and human review unchanged. A scheduled run does not turn a powered-off PC into a cloud worker.

To stop future runs, choose **Disable** in Task Scheduler. To remove the schedule, stop any active instance, then choose **Delete**. Neither action removes the batch, previews or workflow database. Re-export if you move the project or change its Python interpreter. Windows registration and missed-trigger behavior must be checked on a disposable task before using a production batch.
