# Designing Evidence-Aligned Teaching Styles for Exam-Prep Video Lessons: Architecture, Field Audit, and Pilot Study

**Project:** Video Lesson Pipeline (VLP) · **Date:** 30 December 2026 · **Status:** Phase 4 Complete Draft (pre-learner A/B data collection)  
**Companion files:** [01-citations-and-evidence-matrix.md](01-citations-and-evidence-matrix.md) · [02-methodology-and-limitations.md](02-methodology-and-limitations.md) · [03-cross-exam-mapping-and-findings.md](03-cross-exam-mapping-and-findings.md)

---

## Abstract

Automated educational video pipelines often apply a single static slide structure across wildly different exams—treating a Class 4 foundational scholarship lesson identically to a Class 10 board exam or a math olympiad. This paper documents a structured, accuracy-first methodology for designing and engineering **exam-aligned teaching styles** inside the local-first Video Lesson Pipeline (VLP) without compromising factual correctness. We introduce a **two-layer content-truth firewall** separating official government syllabi and answer keys from delivery/pedagogy references (free OER and public YouTube channels). Using a shared `DeliveryPolicy` contract across lesson building, visual routing, audio pacing, and QA, we audit 187 playlists and 4 auto-generated transcripts across two major Maharashtra exam channels (`@V_Maharashtra_9_10` for SSC 9–10 and `@harishshindelaturkar` for Scholarship 4–8/NMMS), synthesize official NCERT ELPS and MSCE Pune baselines, and run a deep full-slide A/B pilot build comparing `whiteboard` and `quiz` on MSCE Class 4 Place Value. Output-based auditing caught **five real defects**—including a high-severity Marathi spoken-number bug (`४,५२७` spoken as *"four, five hundred twenty-seven"*) and hardcoded 5-second timers overriding style pacing—both of which are remediated with regression tests in this release.

## 1. Problem Statement & Research Questions

Prior to Phase 1, VLP stored 6 named teaching styles (`whiteboard`, `visual_concept`, `storytelling`, `exam_coaching`, `quiz`, `contextual_hybrid`), yet **downstream engines did not read `teaching_style`**: all styles shared identical layout families, identical audio pacing, and zero style-compliance QA. Meanwhile, `number_system` maths lessons emitted zero auto-generated diagrams.

This study addresses three questions:
1. **RQ1 (Effectiveness — pending learner scores):** Does matching `stage_order`, `reveal_mode`, `visual_role`, `thinking_pause_sec`, and `speech_rate_offset` to the target exam group improve comprehension and 7-day retention over a generic format?
2. **RQ2 (Practitioner Alignment):** Which delivery structures recur across official government guidance, peer-reviewed learning science, free OER, and high-volume Maharashtra YouTube teachers?
3. **RQ3 (Accuracy Preservation):** Can VLP support diverse teaching styles while enforcing zero factual drift from official syllabi, textbooks, and answer keys?

## 2. Core Findings (Evidence-Backed vs. Untested)

- **Official alignment (evidence_backed):** NCERT's NCF-FS 2022 Section 4.5.2.1 prescribes the **ELPS** sequence (*Experience → Language → Pictures → Symbols*) for foundational numeracy and place value, aligning directly with VLP's `diagram_lead` + `step_by_step` policy. MSCE Pune's 2027 PSE/UPS notice gives Paper 1 a shared 90 minutes (25 Language Qs / 50 marks + 50 Maths Qs / 100 marks) and explicitly prescribes no single wait-time per question.
- **Live-channel benchmark insights (evidence_backed):**
  - Both `@V_Maharashtra_9_10` (81 playlists, SSC 9–10) and `@harishshindelaturkar` (106 playlists, Scholarship 4–8/NMMS) strictly separate **concept/One-Shot** lessons from **practice/IMP drill** sessions.
  - Both lose **0:54 to 4:09** at the start to intros, app plugs, and Zoom housekeeping—giving VLP a clear self-study advantage by opening directly on content (< 10 seconds).
  - Neither provides timed silent countdown pauses; both rely on live chat or named Zoom calls.
  - Scholarship teaching uniquely emphasizes **bilingual Marathi + English MCQ reading** and **basics before shortcut tricks**; SSC teaching emphasizes **mark weightage** (`1`/`2`/`10` marks), *textbook-only examples*, and exact notation (`n(S)`).
- **Automated engine validation (evidence_backed):**
  - Auto-generated `place_value` diagrams (`0..999999`, Devanagari + ASCII + comma-grouped extraction, `fit()` headers) now render with `overflow: []` and `missing_glyphs: {}` across both `mr` and `en`.
  - Full-slide Phase 3 audit caught and led to fixing: (a) Marathi comma-grouped spoken number splitting (`४,५२७` → `"चार, पाचशे सत्तावीस"` fixed to `"चार हजार पाचशे सत्तावीस"` in `marathi_numbers.py`), and (b) hardcoded `{"timer": 5}` in `exam_lesson.py` replaced by `style_obj.delivery_policy.thinking_pause_sec` (`3s` `whiteboard` vs `6s` `quiz`).
- **Learner score gain (hypothesis_untested):** No student A/B scores have been collected yet. Zero fabricated score claims are made in this paper.

## 3. VLP Architecture Implementation Summary

| Phase | Key Milestone | Status |
|---|---|---|
| Pre-pilot | Series-agnostic `number_system` `place_value` auto-diagrams, 6-digit `fit()` headers, drop/review warnings | Merged (`16e8183`) |
| Phase 1 | Frozen `DeliveryPolicy` contract + wiring across `exam_lesson`, `educational_qa`, `visual_asset_router`, `audio` | Merged (`ce4a746`) |
| Phase 2 | Official MSCE/NCERT/OER baselines + teacher interview kit + pilot test pack + 187-playlist / 4-transcript live YouTube study | Merged (`73267ff`, `ee813f1`) |
| Phase 3 | Full-reveal `whiteboard` vs `quiz` visual audit catching 5 real defects + `test_phase3_ab_pilot.py` | Pushed (`35067ab`) |
| Phase 4 | Remediation of spoken-number & hardcoded-timer defects + complete research paper | This branch (`feat/p4-paper-and-defect-fixes`) |
| Phase 5 | Verified `exam-profile.yaml` for remaining 9 exams + validated structural layouts (`answer_frame`, `hint_ladder`, `demo_steps`) | Next (parallel branch) |

## 4. Next Steps to Finalize Empirical Results

1. Collect anonymized teacher checklists (`02-teacher-interview-kit.md`) from 3–5 practicing Class 4 teachers.
2. Run the approved MSCE Class 4 Place Value A/B pilot (`04-pilot-test-pack.md`) with comparable small groups (pre-test, immediate post-test, 7-day delayed test) after human verification of all MCQs.
3. Repeat on a second topic before locking exam-group defaults inside `recommend_teaching_style()`.
