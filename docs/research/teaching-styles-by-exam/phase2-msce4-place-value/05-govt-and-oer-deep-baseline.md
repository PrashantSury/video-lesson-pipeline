# Phase 2 (Deep Pass) — Official Govt Baseline, Free OER & Benchmark Channels

Date: 30 December 2026 · Branch: `feat/p2-deep-govt-and-channels`

> **Content-truth firewall:** Official government portals are the sole source of truth for syllabi, terminology, textbooks, and answer keys. Free platforms and YouTube benchmark channels are referenced strictly for **pedagogical structure, sequencing, and delivery conventions** — never to copy scripts, questions, or answers.

## 1. Official Government & Curriculum Baselines

| Body / Portal | URL | Accessed | Verified Pedagogy & Exam Facts | Relevance to VLP `DeliveryPolicy` |
|---|---|---|---|---|
| **MSCE Pune** (Scholarship Exams) | https://www.mscepune.in / https://www.mscepuppss.in | 2026-12-30 | Official portal for **Class 4 (PSE) / Class 5 (PUP)** and **Class 7 (UPS) / Class 8 (PSS)**. Two-paper format: **Paper 1** (First Language + Maths), **Paper 2** (Third Language + Intelligence Test). Previous papers (Set A–D) published across Marathi, English, Urdu, Hindi, Kannada, Telugu, Gujarati. | Confirms separate strategies for Paper 1 Maths (`whiteboard`/`quiz`), Language (`storytelling`/`contextual_hybrid`), and Intelligence Test (`visual_concept`). |
| **Balbharati** (e-Library) | https://www.ebalbharati.in | 2026-12-30 | Official Class 4 Maths textbooks (Marathi, English, Semi-English, regional mediums) aligned with NEP/SCF. Embeds *"To the Teacher"* sections emphasizing activity-based learning (counters, beads, everyday measurement), FLN/NIPUN Bharat, and CCE. | Grounds Class 4 place-value visual models in official textbook progressions rather than rote shortcuts. |
| **SCERT Maharashtra (MSCERT)** | https://www.maa.ac.in | 2026-12-30 | Hosts official **Question Banks** and competency-based learning sets (`घटकसंच` / Learning Outcome sets) for primary classes, plus Maths Department guidance on mental math and problem solving. | Supports `worked_example` + `common_mistake` + practice progression. |
| **NCERT — NCF-FS 2022 & NCF-SE 2023** | https://ncert.nic.in | 2026-12-30 | Explicitly mandates the **ELPS** sequence for foundational numeracy and **place value**: **E**xperience (concrete manipulatives/bundling) → **L**anguage (spoken description in learner's medium) → **P**ictures (grouping cards, mats, visual diagrams) → **S**ymbols (digits, columns, expanded form). Warns against introducing place value purely as procedural tricks ("carry over"). | Directly maps onto VLP's `DeliveryPolicy`: `visual_role="diagram_lead"` + `reveal_mode="step_by_step"` (Pictures → Symbols) and short native-language narration (`speech_rate_offset`). |
| **DIKSHA** (Ministry of Education + Balbharati) | https://diksha.gov.in | 2026-12-30 | QR-code-linked textbook videos, audio, and interactive quizzes mapped directly to Maharashtra Board Class 4 Maths (Marathi & English mediums). | Strong reference for short, textbook-aligned lesson chunking and concept-to-quiz flow. |

## 2. Free Open / Public Educational Content (OER & Non-Profit)

| Platform | URL | Accessed | What It Offers (Free) | How VLP Should Reference It |
|---|---|---|---|---|
| **Khan Academy Marathi** | https://mr.khanacademy.org | 2026-12-30 | Dedicated **Maharashtra State Board Class 4 Maths** course (*इयत्ता 4 गणित MH*): Geometrical figures, Number systems, Place value, Operations, Measurement, Patterns, Data Handling — with videos, mastery quizzes, and unit tests. | Benchmark for **short single-concept videos paired with immediate active-recall quizzes** (`quiz` style + `thinking_pause_sec`). |
| **ePathshala** (NCERT) | https://epathshala.nic.in | 2026-12-30 | Free multilingual NCERT e-books, periodic supplements, and teacher pedagogical guides. | Cross-check terminology for English/Hindi future series. |
| **NROER** (NCERT) | https://nroer.gov.in | 2026-12-30 | Open repository of elementary maths documents, interactive modules, maps, and audio-visual aids. | Reference for non-proprietary visual/activity ideas (still verify license per item before reuse). |

## 3. Benchmark YouTube Channels (Requested by Owner — Structure Pass)

| Channel | URL | Accessed | Observed Curriculum & Delivery Organization (from search) | VLP Style Implication |
|---|---|---|---|---|
| **Vedantu Maharashtra 9 & 10** (`@V_Maharashtra_9_10`) | https://www.youtube.com/@V_Maharashtra_9_10/playlists | 2026-12-30 | Organizes SSC Class 9–10 into: (1) **Maths 1 (Algebra) & Maths 2 (Geometry)** practice sets & board Qs, (2) **Science 1 & 2** concept + PYQ + One-Shot revisions, (3) **Social Sciences** one-shots + map/answer-writing tips, (4) **Language grammar** one-shots, (5) **Exam strategy / paper presentation / crash courses** (e.g. *Revise India*). | Confirms Board Exams (SSC 10) need **two distinct formats**: conceptual/one-shot lesson (`whiteboard`) + board-style PYQ & **paper-presentation / step-marking** session (`answer_frame` expansion). |
| **Harish Shinde Laturkar** (`@harishshindelaturkar`) | https://www.youtube.com/@harishshindelaturkar/playlists | 2026-12-30 | Covers Maharashtra competitive exams across grades: **Class 4 Scholarship** (Maths, Intelligence Test, Language, coding-decoding), **Class 7 Scholarship** (Maths topics like volume, surface area, percentage, profit-loss, decimals + live Intelligence Test revisions + PYQ solving), and **Class 8 NMMS** (MAT + SAT live revisions & exam strategy). | Confirms Scholarship exams combine **topic-wise concept lectures**, **live Intelligence Test drills** (`visual_concept` / `quiz`), and **previous-paper solving** (`exam_coaching` / trap contrast). |

## 4. What Still Requires Chrome Remote Debugging (Transcript Pass Blocker)

The `browser` subagent attempted to open both `/playlists` pages and read YouTube's **"Show transcript"** panel, but could not connect to Chrome:

> `Could not find DevToolsActivePort for chrome at C:\Users\Prashant Suryawanshi\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`

**To complete the real playlist + transcript coding pass:**
1. Open Google Chrome and go to `chrome://inspect/#remote-debugging`, enable remote debugging.
2. Re-run the browser subagent on:
   - `https://www.youtube.com/@V_Maharashtra_9_10/playlists`
   - `https://www.youtube.com/@harishshindelaturkar/playlists`
3. Pull exact playlist counts, video durations, canonical URLs, and transcript-based delivery metrics (hook timing, worked-example count, pause prompts, trap/marking-scheme mentions) to replace every `unknown` row in `03-youtube-coding-log.md`.
