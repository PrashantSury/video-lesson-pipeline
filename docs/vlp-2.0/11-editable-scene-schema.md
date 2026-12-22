# 11 — Editable scene schema

[Index](README.md) · Proposed; needs owner approval before implementation.

## Approach

- Keep lesson JSON `schema_version` 1 and 2 loading and rendering unchanged.
- Add **optional** scene fields (a proposed `schema_version: 3`, or optional fields tolerated by v2 readers). Unknown optional fields must not break v1/v2 rendering.
- Existing slide `kind`, `id`, `content_id`, `say`, `figure` semantics stay.
- The editable scene specification is the source of truth; renders are derived artifacts.

## Proposed scene fields

| Field | Purpose |
|---|---|
| `learning_objectives` | Objective IDs taught in the scene |
| `concept_refs` | Concepts covered |
| `scene_type` | explain, worked_example, practice, mistake, revision… |
| `content_blocks` | Structured text blocks with roles |
| `teaching_layout` | One of the [Learning Studio layouts](09-learning-studio-design-system.md) |
| `visual_assets` / `asset_positions` | Registry asset IDs and layout slots |
| `diagram` | Declarative SVG diagram specification |
| `animation` | Reveal/highlight instructions tied to cues |
| `narration` | Existing `say` items |
| `subtitles` | Optional caption overrides |
| `timeline` / `scene_duration` | Cue timing and estimated/actual duration |
| `question` / `answer` | Existing MCQ/practice structures |
| `provenance` | Source file, page, lines |
| `revisions` | Manual edit history reference |
| `quality_flags` | Thin content, missing visual, needs review |

## Representative examples (illustrative, synthetic)

Mathematics — worked example:
```json
{"id": "s04", "kind": "steps", "scene_type": "worked_example", "teaching_layout": "step_by_step_solver",
 "concept_refs": ["place_value"], "rows": [{"t": "३४५ = ३०० + ४० + ५"}],
 "diagram": {"type": "place_value_chart", "value": 345},
 "say": ["@r1 तीनशे पंचेचाळीस म्हणजे तीनशे, चाळीस आणि पाच."],
 "provenance": {"source": "textbook", "page": 12}}
```

Marathi — poem:
```json
{"id": "s03", "kind": "text", "scene_type": "reading", "teaching_layout": "poetry_language_explorer",
 "body": ["<stanza line 1>", "<stanza line 2>"], "teaching_intent": "poem",
 "say": ["<stanza line 1>", "~1.0", "<stanza line 2>"]}
```

English — vocabulary:
```json
{"id": "s05", "kind": "steps", "scene_type": "explain", "teaching_layout": "compare_and_contrast",
 "rows": [{"pair": ["big", "large"]}, {"pair": ["small", "little"]}],
 "say": ["Big and large mean the same.", "Small and little mean the same."]}
```

Reasoning — pattern:
```json
{"id": "s06", "kind": "practice", "scene_type": "practice", "teaching_layout": "exam_arena",
 "diagram": {"type": "series", "items": [2, 4, 6, "?"]},
 "q": "पुढील संख्या कोणती?", "options": ["७", "८", "९", "१०"], "answer": 2,
 "say": ["@q पुढील संख्या कोणती?", {"timer": 6}, "@ans उत्तर आहे आठ."]}
```

Science — labelled diagram:
```json
{"id": "s07", "kind": "text", "scene_type": "explain", "teaching_layout": "visual_discovery",
 "visual_assets": [{"asset_id": "fig-plant-01", "slot": "main"}],
 "animation": [{"cue": "l1", "action": "highlight_label", "target": "root"}],
 "say": ["@l1 वनस्पतीचा खालचा भाग म्हणजे मूळ."]}
```

## Migration and validation

- Migration is additive: a v1/v2 lesson gains scene fields only when regenerated or edited, with a backup (`previous-lesson.json` pattern).
- Validation extends `lesson.py` rules: known layouts, asset IDs exist in the registry, diagram specs well-formed, cues referenced exist.
- Compatibility tests render every existing fixture lesson before and after the change.

## Syllabus and semantic cue extension (proposal for V2-D5)

Add optional versioned `curriculum_ref` (exam/board, edition, medium, level, paper/section, subject/strand, objective IDs, source digest), `strategy_ref`, `visual_intent`, `assessment_format`, `semantic_cues` (cue ID, concept/value role, normalized expected operand/result/unit/label, display target, time span), `coverage_status`, and evidence references. Reuse existing `objective_refs` rather than maintaining two authorities. G1a checks linked values, not all digits on every frame. G1b uses voiced output timestamps/ASR plus reviewed uncertain cases; signed-off artifact identity matters. Decide additive schema before Sprint 14 persistence, not after introducing fields. Examples in this document are illustrations, not validated runtime fixtures.
