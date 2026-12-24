# 07 — Visual Intelligence Engine

## Current integration direction — 24 Dec 2026

Style-aware visual composition and semantic cues must support contextual storytelling, whiteboard, diagrams, dialogue and quiz reveals; preserve asset rights and crop gates. See [20](20-educational-quality-wiring.md).


[Index](README.md) · Proposed (Phase C)

## Lifecycle

```text
PDF → Figure Extraction → Asset Registry → Concept Matching → Scene Assignment → Rendering → Visual QA
```

| Stage | What happens | Existing base |
|---|---|---|
| Figure extraction | Page images, crops, bounding boxes | `crop.py`, `figures.py`, `page_extraction.py` |
| Asset registry | One record per asset: source file, page, bbox, PNG hash, rights, human verification state | `figure_provenance.py`, `visual_assets.py` |
| Concept matching | Match asset captions/nearby text/keywords to scene concepts; rank | `image_mapping.py` |
| Scene assignment | Choose layout slot; record intended scene ID | `image_mapping.py`, Planner placement |
| Rendering | Place asset in slide/scene | `render/figure_layout.py`, compositor |
| Visual QA | Confirm asset pixels are present in the intended rendered chunk | `visual_assets.trace_assets()` |

**Rule:** a successfully cropped image is not "integrated" until it appears in its intended rendered scene (`visible_in_render: True`). This directly addresses open issue **S10-02**.

## Capabilities

- Textbook figure discovery and existing crop integration.
- Figure metadata with source page and bounding box.
- Concept-to-figure matching and relevance ranking (keyword/caption overlap, page proximity, section match).
- Automatic scene placement with layout-aware sizing.
- Generated SVG diagrams: number lines, place-value charts, fraction bars, step ladders, flow charts, simple graphs, Venn diagrams, timelines.
- Mathematical visualisations, scientific diagrams (labelled parts), reasoning patterns (series, matrices), maps (only from permitted sources), contextual language illustrations (authored/permitted icon sets only).
- Fallback order: verified textbook figure → generated diagram → structured text layout. Never decorative filler (D38).
- Asset caching keyed by source hash + crop + render settings.
- Visual quality validation: resolution at placement size, clipping, contrast, small text.
- Human review for uncertain matches and all rights/verification gates.

## Safety

Human figure verification and reuse-rights gates stay unchanged. Unverified assets fall back to text-only.

## Multi-subject placement and fallback

Use visual intent from each objective/strategy: preserve poetry lines alongside verified crops; highlight grammar spans; use non-verbal pattern grids, scientific labels/process arrows, chronology, permitted map labels/legend, civic/economic relationships, original drawing steps or GK fact illustrations. Match source/edition/chapter and relevance before ranking; explain low-confidence matches. If no permitted crop, generate an appropriate original validated visual when supported; otherwise structured text with explicit missing-visual warning. Never use unverified crops or call an asset integrated unless frame trace and human evidence confirm the intended scene. S10-02 remains open.

## Sprint 13.2 visual regression requirements

[Q132-05/06](phase-a/09-sprint-13.2-video-audit.md) respond to the four sampled language videos with no pedagogical images in the reviewed teaching frames. This does not prove the crop failed at extraction or rendering; diagnose using D38 trace and owner-local artifacts. Each strategy declares visual need and purpose per teaching beat, including annotated text or contextual original art for prose/poetry when appropriate. Deterministic matching requires verified rights and relevant source/edition/objective; uncertain candidates need human review. If a needed crop cannot be used, try a validated original diagram/illustration then documented structured-text fallback; missing required visual is a quality blocker/review item, not a hidden success. Record eligible/required/placed/visible/teacher-accepted counts and failure reasons, not a raw number of images. Compare stable frames at mobile size; text-only may be pedagogically appropriate with explicit reason. Preserve human verification and cache invalidation.

## Sprint 13.3 — Visuals when no textbook exists

[Q133-06](phase-a/10-sprint-13.3-syllabus-driven-content.md): in a syllabus-based IQ objective, source crop availability is not a prerequisite for original generated figures. Prefer mathematically/semantically accurate programmatic geometry, labels/arrays, grids, transforms, coordinate paths, trees/graphs, cube views and original contextual images from approved data/rights; keep visual spec editable and linked to the exact question/solution. A crop is N/A only when no relevant required crop exists; missing necessary explanatory visual still blocks/needs review. Render SVG/Pillow/other approved local candidates in existing layout/chunk pipeline; inspect actual frame, label and meaning, detect duplicate/confusing option images, clipping and mismatch. For assigned permitted crop preserve D38. Do not reuse reference images/branding or use a generic decorative drawing as teaching evidence. No technology choice approved in Sprint 13.3.
