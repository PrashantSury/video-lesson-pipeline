# Phase 3 — Controlled A/B Pilot Build & Visual/Correctness Audit (MSCE Class 4 Place Value)

**Date:** 2026-12-30 · **Branch:** `feat/p3-pilot-render-and-qa` · **Engine:** `pillow_ffmpeg` / `chai_hybrid`

> **Content-truth note:** Both pilot variants (`whiteboard` and `quiz`) were built from the **exact same single teacher template** covering MSCE objective `1.3` (face value, place value, expanded form with `4527`, `42` vs `24`, and `4204`). All synthetic MCQs remain strictly `needs_review` until verified by a human teacher against official papers/keys. No real lessons or approvals were touched.

## 1. Side-by-Side Variant Verification

| Property | Variant A (`whiteboard`) | Variant B (`quiz`) |
|---|---|---|
| Slides generated | 7 | 7 |
| `stage_order` | `concept -> examples -> common_mistake -> mcq -> practice -> revision` | `concept -> mcq -> examples -> common_mistake -> practice -> revision` |
| `delivery_policy.visual_role` | `diagram_lead` | `minimal_prompt` |
| `delivery_policy.reveal_mode` | `step_by_step` | `prompt_then_reveal` |
| `delivery_policy.thinking_pause_sec` | `3.0` | `6.0` |
| `resolve_delivery_pacing()` | `(3.0, "+0%")` | `(6.0, "+0%")` |
| `defer_visual_to_reveal` flags | All `False` | `True` on `s04-mcq-1`, `s04-mcq-2`, `s05-practice` |
| `s01-concept` diagram | Auto `place_value` (`4527`, Marathi headers `हजार शतक दशक एकक`) | Same (`4527`, Marathi headers) |
| Layout `overflow` | `[]` (0) | `[]` (0) |
| Layout `missing_glyphs` | `{}` (0) | `{}` (0) |
| Layout `fallback_font_chars` | `{}` (0) | `{}` (0) |
| `qa_non_blocking` | `[]` (all required checks satisfied) | `[]` (all required checks satisfied) |
| Hard Gate `G1a` numeric check | **`FAIL` (see Defect A & E below)** | **`FAIL` (see Defect A & E below)** |

## 2. Five Real Defects Caught (Must Fix Before Showing Students)

This deep full-slide audit caught defects that a metadata-only check would have missed:

1. **Defect A (HIGH — Spoken Marathi Number Error):**  
   In `s05-practice.say`, Devanagari comma-grouped `४,५२७` was spoken as **`"चार, पाचशे सत्तावीस"`** (*four, five hundred twenty-seven*) instead of `"चार हजार पाचशे सत्तावीस"`. Comma grouping with Devanagari digits must be stripped/normalized before Marathi number-to-words conversion.
2. **Defect B (HIGH — Hardcoded Timer Ignores `DeliveryPolicy`):**  
   `exam_lesson.py` emits `{"timer": 5}` on both `whiteboard` and `quiz` slides instead of reading `delivery_policy.thinking_pause_sec` (`3.0s` vs `6.0s`).
3. **Defect C (MEDIUM — Mixed English Pills on Marathi Slides):**  
   Visual inspection of the full-reveal contact sheets showed English corner badges **`● Exam question`** on MCQ slides and **`● Recap`** on the revision slide alongside Marathi headings.
4. **Defect D (MEDIUM — Duplicate Callout Text / Low Diagram Density After Slide 1):**  
   Only `s01-concept` rendered a `code_diagram` (`place_value`). On `s02-examples`, the right-hand callout (`लक्षात ठेवा`) simply repeated item 1 verbatim instead of displaying a comparative diagram (e.g., `42` vs `24`).
5. **Defect E (MEDIUM — `G1a` False Positives + `MISSING` Narration Line):**  
   - `check_g1a_numeric_consistency()` reported `420`, `4020`, `4240`, `4002`, `4200` on `s04-mcq-2` (`"चार हजार + दोनशे + चार"`) and `527`/`4520` on `s05-practice` due to comma/plus handling in spoken Marathi.
   - `s04-mcq-2.say` emitted a literal `MISSING` line immediately after `{"timer": 5}` because no separate answer-reveal narration was supplied.

## 3. Readiness Decision

- **Visual typography & layout:** Pass (`overflow: []`, `missing_glyphs: {}`, crisp Devanagari shaping on all 7 slides in both variants).
- **Audio/factual release readiness:** **HOLD until Defects A, B, and E are fixed** (do not distribute to students while `"चार, पाचशे सत्तावीस"` is spoken or `timer` is hardcoded to `5s`).
- **Next step:** Fix Defects A–E in a small targeted bugfix PR before recording actual learner A/B scores using Agent 3's evaluation guide.
