# Getting started with Video Lesson Pipeline

Video Lesson Pipeline (`vlp`) turns study material into narrated lesson videos with slides, captions, a thumbnail, and YouTube metadata. A **series** groups related topics and stores their source and playlist settings. An **episode** is one video in that series.

## 1. Set up and try the bundled lesson

Install Python 3.11 or newer and FFmpeg using the instructions for your operating system in the [README](../README.md#setup). From the repository root, with your virtual environment active, run:

```powershell
python -m pip install -e ".[youtube,sources]"
vlp doctor
```

Resolve any failures that affect the stage you're trying. You can run the bundled synthetic lesson before configuring YouTube or adding sources. The silent render below lets you inspect the slides and timing without calling the narration service.

```powershell
vlp plan --series example
vlp script --series example ex01
vlp review --series example ex01
vlp render --series example ex01 --tts silent
vlp status --series example
```

Open `output/example/ex01/contact-sheet.png` for a visual summary and `final.mp4` to see the timed reveals. For the narrated version, run `vlp render --series example ex01` with internet access for the default voice, then run `vlp qa --series example ex01` and read `qa.json`. A silent preview is for visual inspection.

## 2. Add sources and make them searchable

| What you have | How to add it |
| --- | --- |
| Local PDFs, text files, or notes | Drop them into `sources/inbox/` and use `sources ingest`. See the [inbox guide](../sources/inbox/README.md) for classification overrides. |
| An official exam catalog | Configure `official_sources` in `sources/<exam>/exam.yaml`, then use `sources fetch` with `--index`. See the [catalog notes](SOURCE_LINKS.md). |
| Official board textbooks | Use `sources fetch-books` with `--index`. Books go into the shared board library and can serve several exams. |
| Files already in a subject directory | Run `vlp sources index <exam>/<class>/<paper>/<subject>`. For scanned pages, install Tesseract and add `--ocr --ocr-lang mar+eng` if both language packs are installed. |

For this walkthrough, use a Class 5 English series called `class5-english` and an exam ID called `my-exam`. Create the source folders. If you have a local textbook, drop it in the inbox and preview where it will go. These overrides apply to **every file in the inbox for this run**, so use an inbox containing only the English books you want filed this way.

```powershell
vlp sources init --exam my-exam --class class-5 --papers paper-1 --subjects english
vlp --dry-run sources ingest --exam my-exam --class class-5 --paper paper-1 --subject english --kind books
vlp sources ingest --exam my-exam --class class-5 --paper paper-1 --subject english --kind books
```

Ingest moves files by default and rebuilds the subject index. Add `--copy` to keep the originals in the inbox. The subject's `index.json` contains searchable extracted text. If a document is missing from research results, check its filing location and whether its pages have searchable text.

For the same example using Balbharati books, preview the catalog results and then fetch and index the books.

```powershell
vlp --dry-run sources fetch-books --board balbharati --class class-5 --medium marathi --subject english
vlp sources fetch-books --board balbharati --class class-5 --medium marathi --subject english --index
```

Add this to `sources/my-exam/exam.yaml` so research can include the shared books. Here `medium` is the textbook medium and `subjects` selects English as the subject.

```yaml
book_sources:
  - board: balbharati
    class: class-5
    medium: marathi
    subjects: [english]
```

For past-paper questions, a person checks the official key PDF and records its answers using `vlp sources key`. A downloaded key PDF gives the reviewer evidence. The recorded key JSON gives automated review a way to compare a lesson answer with that evidence.

## 3. Configure your series and write an episode

Create `content/series/class5-english.yaml`, adapting the [bundled example](../content/series/example.yaml). Use the real source path shown below. The example template uses a separate demo source root.

```yaml
name: class5-english
language: en
sources:
  exam: my-exam
  class: class-5
  paper: paper-1
  subject: english
episodes:
  - id: ep01
    topic: Singular and plural nouns
    keywords: [noun, singular, plural]
    lesson: content/lessons/class5-english/ep01.json
```

Choose a topic and keywords that match your material. Then run:

```powershell
$series = "class5-english"
$episode = "ep01"
vlp plan --series $series
vlp research --series $series $episode --offline
vlp script --series $series $episode --provider manual
```

Research searches the local indexes. Without `--offline`, it can look on the web if local material is insufficient. Web facts need a research note with URLs and access dates, a `research_refs` entry such as `W1` on each relevant slide, and human verification.

For a new lesson, manual scripting creates an episode brief and a scaffold. Write the slides and narration in `content/lessons/class5-english/ep01.json`, remove the scaffold's `meta.status`, and rerun `script` to validate it. In a quiz slide, `~5t` gives viewers five seconds to think and `@ans` reveals the answer at the start of the associated narration. Reference official past-paper questions with `question_ref`. The [lesson format](../AGENTS.md#lesson-format) and [sample JSON](../content/lessons/example/ex01.json) show the available slide types and narration syntax.

## 4. Review, render, and run QA

```powershell
vlp review --series $series $episode
vlp render --series $series $episode
vlp qa --series $series $episode
vlp status --series $series
```

Run these in order. Resolve review errors before rendering, including any disagreement with the official answer key. Under `output/<series>/<episode>/`, read `review.md` and `qa.json`. Check `layout.json` for missing glyphs or overflow, scan the contact sheet for clipped text or wrong highlights, and watch `final.mp4` for narration, pacing, and answer timing. Fix failing checks and rerun QA. For a change to one rendered slide, use the [chunk workflow](../README.md#edit-one-slide-without-redoing-the-episode-chunks).

If you already have a finished MP4, follow the [import workflow](../README.md#import-videos-you-already-made). Import enters at the rendered stage, and the video still goes through QA and human approval.

## 5. Preview and upload to your YouTube channel

For the first upload, copy [the channel template](../config/channel.example.yaml) to `config/channel.yaml`. Set the expected channel handle or ID, explicitly set `made_for_kids`, and use `unlisted` or `private` for `default_privacy`. Follow the [OAuth setup](../README.md#first-upload) to configure a Desktop app client for the YouTube Data API and run `vlp auth` as the intended channel.

Preview the upload once QA passes. The preview shows the planned payload without sending it to YouTube.

```powershell
vlp --dry-run upload --series $series $episode
```

Review the open items shown by `vlp status`. A person runs `signoff` for the items they verified and then runs `approve`. Use `--all` only after checking all open items, or use `--item <id>` for specific ones. If there are zero open items, move directly to approval.

```powershell
vlp signoff --series $series $episode --by "Your Name" --all
vlp approve --series $series $episode --by "Your Name"
vlp upload --series $series $episode --limit 1
vlp status --series $series
```

After the upload, look for the `uploaded` state and verify the video and its visibility in YouTube Studio. Keep credentials, source materials, and generated outputs out of version control.

See [How the pipeline works](PIPELINE.md) for the file map, rendering flow, and episode states.
