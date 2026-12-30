# Phase 2 (Deep Pass) — Live YouTube Playlist & Transcript Study

**Inspection Date:** 2026-12-30  
**Scope:** Strictly structural/delivery analysis (zero verbatim scripts, zero copied worked solutions, zero invented metrics).  
**Method:** Live Chrome extraction of channel `/playlists` DOM + YouTube auto-generated transcript panels (`Show transcript`) across 4 representative videos (133, 813, 287, and 353 transcript segments respectively).  
**Data Limitation:** Both channels rely on auto-generated ASR captions (Hinglish/Hindi for Channel A, Marathi/English mixed for Channel B); exact visual worked-example counts and board slide layouts remain bounded by ASR quality.

---

## 1. Channel Summary

| Metric | Channel A — `@V_Maharashtra_9_10` (SSC 9–10 Board) | Channel B — `@harishshindelaturkar` (Scholarship 4–8 & NMMS) |
|---|---|---|
| URL | https://www.youtube.com/@V_Maharashtra_9_10/playlists | https://www.youtube.com/@harishshindelaturkar/playlists |
| Visible playlists / courses | **81** | **106** *(110 DOM cards minus 4 `list=RD...` music mixes)* |
| Flagship volume examples | English Grammar One Shot (41), Marathi Grammar (51), Maths 1 Full (39), Maths 10th Live (72), Science 2 Full (45), HOTS Maths (29) | NMMS (659), 8th Scholarship (376), 7th Scholarship (349), 7th Scholarship Maths (338), NMMS MAT & 7th IQ (318), 4th Scholarship (198), संख्याज्ञान (18) |
| Session format | Produced YouTube Live / One Shot / IMP checklists | Recorded live **Zoom + Smart Panel** classes |
| Medium | Hinglish (Hindi + English textbook terms) | **Bilingual Marathi + English** (reads MCQs in both mediums) |
| Time to first concept/question | **~1:26** (hype, series map, motivational pep talk) | **~0:54** (IMP drill) to **~4:09** (Zoom housekeeping + PPT load) |
| Dominant sequence pattern | `exam_weightage_first` / `concept_first` → `problem_first` | `problem_first` (theory delegated to earlier parts; drill + inline tricks) |
| Exam-cue signature | Board mark weightage (`1 mark`, `2 marks`, `10 marks`), *"stick to textbook examples only"*, notation formatting (`n(S)`) | **Basic method before shortcut trick**, MCQ option matching/simplification, mid-problem micro-lessons |
| Pauses & interaction | Rhetorical prompts + chat/comments (no silent countdown) | Notebook "try it" prompts, named Zoom calls, screenshot pauses (no silent countdown) |

---

## 2. Key Transcript-Coded Videos (4 Deep Samples)

### Channel A — Vedantu Maharashtra 9 & 10 (SSC Class 10)
- **Representative playlists inspected:**
  - `Maths 1 All Practice Set One Shot Class 10 MH Board 2027` — https://www.youtube.com/playlist?list=PLX8lYeU1rVPVOWpR9gEwlCrjAPZCSBm0b (7 listed; 5 visible with durations from 1:44:21 to 3:13:49)
  - `Science 1 All IMP Question Class 10 SSC Board 2027` — https://www.youtube.com/playlist?list=PLRWGhEFIrTko (10 listed; 7 visible from 2:03 shorts to 53:51 full sessions)

| `ref_id` | Video & Canonical URL | Duration | Transcript Segments | Hook & Start Time | Sequence | Exam Traps / Marks | Pause Behavior |
|---|---|---|---|---|---|---|---|
| `A1` | Science 1 Ch.3 IMP Questions — https://www.youtube.com/watch?v=KLwzDMjg4QE | 16:41 | 133 | Series framing + 5:30 AM pep talk; first chart at **~1:26** | `exam_weightage_first` / `checklist_first` (defers definitions to One Shot) | Strong board prioritization (3-mark chart, compulsory Qs, textbook-only examples, formula recall) | Chat/comment prompts only; no timed silent pause |
| `A2` | Maths 1 Ch.5 Probability All Practice Sets — https://www.youtube.com/watch?v=YBhbG_qwpN4 | 1:44:21 | 813 | Value promise + linked HOTS/PYQ map; first concept at **~1:26** | `concept_first` → `problem_first` (32+ practice-set/Q transitions) | Strong mark weightage (`1`/`2`/`10` marks), common-mistake warnings (`~7:42`, `~12:16`), exact `n(S)` notation rules | Rhetorical / chat prompts; no timed silent pause |

### Channel B — Harish Shinde Laturkar (Scholarship Class 4/7/8 & NMMS)
- **Focus playlist inspected:** `संख्याज्ञान` (Number Work, 18 videos) — https://www.youtube.com/playlist?list=PLp8OxK0vkMwYnYMQRveFqA30ktiUJcQwa  
  *(Note: no standalone playlist titled "स्थानिक किंमत" exists at playlist level; place value sits inside `संख्याज्ञान` and the 198-video 4th Scholarship playlist `PLp8OxK0vkMwb15E1GW2Qexqyi7oTg-p0g`.)*
- **Sample playlist durations observed:** 42:23 (`gk5Gp8LWMHU`), 48:59 (`ligtF2_qNpQ`), 48:13 (`Y0l5bDsJDMQ`), 45:01 (`AKRgDPQW2Wk`), 43:55 (`Azc0ehTpuWM`), 1:14:11 (`NwQlvpZ9WaA`).

| `ref_id` | Video & Canonical URL | Duration | Transcript Segments | Hook & Start Time | Sequence | Trap Contrast / Tricks | Pause Behavior |
|---|---|---|---|---|---|---|---|
| `B1` | 7th Scholarship संख्याज्ञान Navneet Ex 1.1 — https://www.youtube.com/watch?v=gk5Gp8LWMHU | 42:23 | 287 | Greeting + app plug + Zoom mic/camera rules; recap **~1:41**, Q1 at **~4:09–4:41** | `problem_first` (~30 Q/next-Q transitions in live class) | Explicitly teaches **basic method before shortcut trick** (`~5:30`, `~9:07`); MCQ option matching & simplification checks | Tells students to try in Navneet book (`~4:18`, `~20:43`); calls Zoom students by name |
| `B2` | 7th Scholarship संख्याज्ञान IMP Exam Qs — https://www.youtube.com/watch?v=ligtF2_qNpQ | 48:59 | 353 | Greeting + continuity note ("4 theory classes done, now IMP Qs"); Q1 at **~0:54** | `problem_first` (4 major Q transitions: `0:54`, `20:14`, `38:34`, `47:15` — deeply scaffolded) | Bilingual MCQ reading; mid-problem **square-trick micro-lesson** (`~32:04–37:45`) | Chat checks, named student calls (`~26:25`), screenshot pauses (`~6:25`, `~15:36`) |

---

## 3. Concrete Actionable Insights for VLP's `DeliveryPolicy`

1. **Beat live-channel dead air:** Both benchmark channels spend **0:54 to 4:09** on intros, app plugs, and Zoom housekeeping. VLP can start teaching or posing Q1 in **under 10 seconds**.
2. **Real silent thinking pauses are VLP's edge:** Neither channel provides structured silent countdown timers for asynchronous self-study. Keep `DeliveryPolicy.thinking_pause_sec` (3.0s `whiteboard`, 6.0s `quiz`) as a core differentiator.
3. **Bilingual MCQ reading (Scholarship insight):** Channel B reads MCQs in **both Marathi & English** so Marathi, English, and Semi-English students follow the same lesson. Consider optional bilingual stem/term display for future Scholarship series.
4. **Basics before shortcuts (Scholarship insight):** Channel B explicitly warns that first-time learners need the **concept/basic method before shortcut tricks**. Aligns with `whiteboard` (foundation) → `exam_coaching` (trick/trap contrast).
5. **Mark-weightage & formatting cues (SSC Board insight):** Channel A repeatedly anchors every problem to board marks (`1 mark`, `2 marks`), textbook-only examples, and exact notation formatting (`n(S)`). Directly justifies adding `answer_frame` / step-marking layouts in Phase 5 for SSC/CBSE.
6. **Two-format split confirmed:** Both channels strictly separate **concept/One-Shot** videos from **practice/IMP drill** videos — reinforcing VLP's Phase 3 A/B pilot (`whiteboard` vs `quiz`).

## 4. Notable Key Playlist IDs (Reference Index)

- **Channel A (SSC 10):** Maths 1 Full (`PLX8lYeU1rVPXbezEYjnq2E-_efO0kEsvZ`, 39), Maths 2 Full (`PLX8lYeU1rVPUc393LfipYZOOUtLYTzW9W`, 22), HOTS 10th Maths (`PLX8lYeU1rVPUH94hoUTkaDjn7w5epAG6Q`, 29), Science 1 Full (`PLX8lYeU1rVPWyIgoWmt7CT06ijW0lURbF`, 34), Science 2 Full (`PLX8lYeU1rVPUhFC-iHGPreI8KbNS3gXp0`, 45), Science 2 Top PYQs 2019–2025 (`PLX8lYeU1rVPUwKgrUE0055d9BSTJPUKom`, 5), Marathi Grammar (`PLX8lYeU1rVPV9nyTRePtd4fKwNtjiGTrD`, 51), English Grammar (`PLX8lYeU1rVPUP_8YCuRojyQK7nBMBOdzC`, 53).
- **Channel B (Scholarship/NMMS):** 4th Scholarship (`PLp8OxK0vkMwb15E1GW2Qexqyi7oTg-p0g`, 198), 5th Scholarship (`PLp8OxK0vkMwYenpAE3n_SVFUWnyhnKiKP`, 4), 7th Scholarship Maths (`PLp8OxK0vkMwb2lYB8Q2IPROgrVjimCbTW`, 338), 7th Scholarship (`PLp8OxK0vkMwY2PWFsyUhRCZ3Hm5bfiT0j`, 349), 8th Scholarship (`PLp8OxK0vkMwai4jfhEuHOA6C14VUy4HEh`, 376), NMMS (`PLp8OxK0vkMwb5jFsPgW_0E0dxkPvhy046`, 659), NMMS MAT & 7th IQ (`PLp8OxK0vkMwYH0ardu42Qe8HSRZHogJIk`, 318), संख्याज्ञान (`PLp8OxK0vkMwYnYMQRveFqA30ktiUJcQwa`, 18), संख्यारेषा (`PLp8OxK0vkMwbDBpm6Eox5pnXJxvB5J3I3`, 3), AnswerKey (`PLGiHBw8pfrB8`, 8).
