# Methodology, Ethics, Copyright Firewall & Threats to Validity

## 1. Two-Layer Content-Truth Firewall
- **Content Truth Layer:** Solely official syllabi, Balbharati/NCERT textbooks, SCERT resources, and official answer keys. Unkeyed or synthetic MCQs stay `needs_review` and **never** have answers spoken aloud when unverified (verified in Phase 3: `exam_lesson.py` line 2214 emits `MISSING` rather than fabricating spoken answers).
- **Delivery / Pedagogy Layer:** Public YouTube channels, free OER platforms, and classroom teacher interviews inform **how** concepts are sequenced, paused, and framed—zero verbatim scripts, questions, or textbook images are copied.

## 2. Sampling & Data-Collection Limits
- **Auto-generated ASR transcripts:** Both `@V_Maharashtra_9_10` (Hinglish) and `@harishshindelaturkar` (Marathi/English mixed) rely on YouTube auto-generated captions. Exact visual worked-example counts and board layouts cannot be guaranteed from transcripts alone.
- **Channel selection bias:** Two high-volume Maharashtra channels do not represent all Indian boards, mediums, or offline coaching norms.
- **Small-group pilot caveat:** Planned Phase 3 learner A/B tests serve only as directional signal and must be repeated on a second topic before changing global defaults.
- **Privacy & anonymization:** Learner evaluation sheets (`04-pilot-test-pack.md`) and teacher checklists (`02-teacher-interview-kit.md`) permit anonymized IDs only (`L01..`, `T1..T5`)—no names, phone numbers, schools, or personal data.

## 3. Output-Based QA Evidence (Defects Caught & Status)

| Defect | Severity | Evidence | Status |
|---|---|---|---|
| **A.** `४,५२७` spoken as `"चार, पाचशे सत्तावीस"` | HIGH | Phase 3 `s05-practice.say` audit | **Fixed** (`marathi_numbers.py` + regression test) |
| **B.** Hardcoded `{"timer": 5}` ignores `DeliveryPolicy` | HIGH | Phase 3 `exam_lesson.py` lines 2196, 2351, 2445 | **Fixed** (`exam_lesson.py` + regression test) |
| **C.** English corner pills (`Exam question`, `Recap`) on Marathi slides | MEDIUM | Phase 3 full-reveal contact sheets | Open (Phase 5 polish) |
| **D.** Low diagram density after slide 1 (`s02-examples` repeats text) | MEDIUM | Phase 3 full-reveal contact sheets | Open (Phase 5 layout expansion) |
| **E.** `G1a` false positives on spoken `+` expressions + `MISSING` line for unverified MCQ | MEDIUM | Phase 3 `G1a` report (`420`/`4020`/etc.) | **Documented** (`MISSING` is an intentional safety gate; `+` expression parsing tracked for Phase 5 QA polish) |
