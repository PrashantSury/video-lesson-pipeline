# `src/vlp/` — Package Map

One-screen overview of the Video Lesson Pipeline codebase so a newly onboarded developer can find any module in seconds.

## End-to-end flow

```text
sources/ (PDFs, syllabi, answer keys, teacher edits)
  └─▶ lessons/ (lesson prep -> lesson JSON -> schema validation)
        ├─▶ ai/       (optional local Ollama / cloud drafting & advisory review)
        ├─▶ figures/  (textbook crops, marks, human verification)
        └─▶ visuals/ + render/ + visual_diagrams/  (diagrams, icons, Pillow compositor)
              └─▶ audio/   (TTS, speech rules, Marathi numbers, voice sync)
                    └─▶ qa/      (review, technical & educational QA gates)
                          └─▶ delivery/  (chunks, import, publish, YouTube upload)
```

## Folders (target layout — migrated one domain per commit)

| Folder | Responsibility |
|---|---|
| *root (`src/vlp/`)* | Entrypoints, core orchestration & config (`cli.py`, `pipeline.py`, `config.py`, `manifest.py`, `doctor.py`, `util.py`, `yaml_cache.py`, `process_memory.py`) |
| `ai/` | Optional local Ollama & cloud AI orchestration (`ai_enhancer`, `cloud_explainer`, `ollama_explainer`, `evidence_drafter`) |
| `audio/` | TTS synthesis, speech rules, Marathi numbers, voice presets & sync QA (`audio`, `tts`, `speech`, `marathi_numbers`, `voice_presets`, `voice_sync_qa`) |
| `figures/` | Textbook crop extraction, marks, preview & human verification (`figures`, `crop`, `figure_marks`, `figure_preview`, `figure_provenance`, `figure_quality`, `image_mapping`, `verification`) |
| `qa/` | Review, technical/educational QA & release readiness (`review`, `qa`, `educational_qa`, `production_readiness`, `quality_regression_matrix`) |
| `delivery/` | Slide chunks, import, publish & YouTube upload (`chunks`, `importer`, `publish`, `upload`) |
| `visuals/` | Visual asset routing, optional engines, render profile & cues (`visual_assets`, `visual_asset_router`, `visual_engine`, `renderer_benchmark`, `render_profile`, `timeline_cues`) |
| `sources/` | PDFs, textbooks, syllabi, answer keys, ingestion & reading evidence |
| `lessons/` | Lesson schema, prep, exam/textbook builders, pedagogy & teaching styles |
| `render/` | Pure-Pillow compositor, themes, ChaiCode layouts, vector icons & thumbnails |
| `visual_diagrams/` | Deterministic code-drawn diagram generators |
| `dashboard/` | Local web UI (Lesson Studio, Lesson Prep, Planner, Admin Board) |
| `notifications/` | Operator notifications |
| `orchestrator/` | Workflow/orchestration helpers |
| `research/` | Local-first & web research helpers |
| `script/` | Narration/script helpers |
| `subject_strategies/` | Subject-specific authoring strategies |

## Migration status
- **Done:** `README.md`, `ai/`, `audio/`, `figures/`, `qa/`, `delivery/`, `visuals/`, `sources/`, `lessons/` (branch `refactor/vlp-folder-layout`)
- **Remaining optional follow-up:** rename the 6 `sprint*` modules to domain names after reviewing the zero-caller facades.
- **Retained pending review (0 callers in `src/vlp/`, still imported by tests):**
  `lesson_segmentation.py`, `practice.py`, `sprint15_visual_pipeline.py`, `sprint16_render_pipeline.py`, `sprint18_release_readiness.py`.
