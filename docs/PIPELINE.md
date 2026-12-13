# How the pipeline works

The [newcomer guide](GETTING_STARTED.md) walks through the commands. This page shows where each stage gets its inputs, which files it produces, and what happens when an episode changes.

## From source material to an episode

```mermaid
flowchart TD
    Inbox["Local PDFs and notes"] --> Ingest["sources ingest"]
    ExamCatalog["Official exam catalogs"] --> Fetch["sources fetch"]
    BoardCatalog["Official board catalogs"] --> FetchBooks["sources fetch-books"]
    Ingest --> ExamIndex["Exam subject index.json"]
    Fetch --> ExamIndex
    FetchBooks --> BoardIndex["Shared board textbook index.json"]
    Series["Series YAML with source scope and episode topics"] --> Plan["plan"]
    Plan --> Research["research"]
    ExamIndex --> Research
    BoardIndex -->|"Linked by exam.yaml book_sources"| Research
    Web["Web research with source references"] -->|"When needed and enabled"| Research
    Research --> Script["script and lesson authoring"]
    Research --> Outline["Optional slide plan for the audience"]
    Outline --> Script
    Script --> Lesson["Episode lesson JSON"]
    Lesson --> Review["review"]
    Key["Recorded official answer key"] --> Review
```

The index supports topic search. The answer-key JSON supports exact checks by key and question number. The lesson JSON connects those inputs to the content viewers see and hear through question references, slide text, narration, and reveal cues.

## From lesson JSON to video files

```mermaid
flowchart LR
    Lesson["Lesson JSON and style settings"] --> Speech["Synthesize narration and pauses"]
    Lesson --> Slides["Draw slides and reveal elements"]
    Speech --> Timing["Time reveals to narration"]
    Slides --> Timing
    Timing --> Clips["Render one clip per slide"]
    Clips --> Stitch["Stitch clips with FFmpeg"]
    Stitch --> Video["final.mp4"]
    Timing --> Captions["captions.srt"]
    Lesson --> Assets["Thumbnail and upload metadata"]
    Clips --> Check["Contact sheet and layout report"]
```

Rendered clips are cached. Editing one slide through `vlp chunks apply` regenerates the affected clip and re-stitches the episode. Captions and thumbnail are separate upload files. The contact sheet and layout report are for local inspection.

## Episode states and upload approval

```mermaid
flowchart TD
    Planned["planned"] -->|"Validate lesson"| Scripted["scripted"]
    Scripted -->|"Pass content review"| Reviewed["reviewed"]
    Reviewed -->|"Render video"| Rendered["rendered"]
    Imported["Finished MP4 and optional metadata"] -->|"Import"| Rendered
    Rendered -->|"Pass file QA"| QA["qa_passed"]
    QA -.->|"Optional preview"| Preview["Dry-run upload"]
    QA -->|"Human clears any open review items and approves"| Approved["approved"]
    Approved -->|"Upload to the configured channel"| Uploaded["uploaded"]
    Approved -->|"Video or upload files change before upload"| Rendered
```

The episode remains at `qa_passed` while a person checks and signs off on review items. Approval records fingerprints for the reviewed upload package. A change to the video or upload files can invalidate that approval. Lesson edits can send the episode back to an earlier stage so content review and rendering are repeated as needed. Use `vlp status` to see the current state and outstanding review items.

## File map

| Path | What to look for |
| --- | --- |
| `config/` | Channel, style, and script-provider templates |
| `content/series/<series>.yaml` | Episode queue, source scope, narration language, and optional playlist |
| `content/lessons/<series>/<episode>.json` | Slide text, spoken phrases, reveal cues, and evidence references |
| `sources/<exam>/<class>/<paper>/<subject>/` | Exam material, extracted index, answer keys, and web research notes |
| `sources/boards/<board>/<class>/<medium>/<subject>/` | Shared textbook PDFs, index, and download provenance |
| `output/<series>/<episode>/` | Video, captions, thumbnail, metadata, and QA and review reports |
| `output/<series>/state.json` | Episode states, review sign-offs, approval fingerprints, and upload checkpoints. Inspect state through `vlp status`. |
| `output/vlp.log` | Run diagnostics |

## Code map

| If you want to trace… | Start here |
| --- | --- |
| Commands, flags, and orchestration | [cli.py](../src/vlp/cli.py), [pipeline.py](../src/vlp/pipeline.py) |
| Local ingestion and official downloads | [ingest.py](../src/vlp/ingest.py), [sources.py](../src/vlp/sources.py), [fetch.py](../src/vlp/fetch.py), [boards.py](../src/vlp/boards.py) |
| Research, lesson loading, and review | [research/run.py](../src/vlp/research/run.py), [lesson.py](../src/vlp/lesson.py), [review.py](../src/vlp/review.py) |
| Narration, video composition, and file checks | [tts.py](../src/vlp/tts.py), [render/compositor.py](../src/vlp/render/compositor.py), [qa.py](../src/vlp/qa.py) |
| State transitions and YouTube uploads | [manifest.py](../src/vlp/manifest.py), [upload.py](../src/vlp/upload.py) |

## Maintenance notes

- A future split of `fetch.py` could separate catalog adapters, download policy and resume bookkeeping.
- A future split of `boards.py` could separate board configuration and textbook indexing from discovery and downloads.
- A future split of `pipeline.py` could move render and chunk assembly, import handling and upload coordination into separate modules while keeping episode state transitions in the orchestration layer.

### Figure quality and credits

Review and QA call figure_quality with PNG-matched provenance and the compositor's placement. Advisory messages appear in review.md and qa.json under `_warnings`. Check small text on the target screen even if QA passes. Publishing resolves the source note from referenced assets when the author leaves it empty. The description participates in the metadata fingerprint. Changing credits requires renewed approval and leaves visual chunks reusable. See [Textbook visuals](TEXTBOOK_VISUALS.md).
