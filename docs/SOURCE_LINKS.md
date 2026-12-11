# Official source research for the exam video pipeline (read-only, 2026-12-11)

Nothing was downloaded into the repo, no `vlp sources fetch/fetch-books` was run, nothing committed or pushed.
Only HTML pages were fetched, plus HTTP **HEAD** requests on a handful of PDFs (all returned `200 application/pdf`).
"Verified" = I fetched that URL myself. The `html_links` column comes from running vlp's real `html_links` adapter
over the saved pages offline (`offline_html_links_check.py`, output in `offline_html_links_check.out`).

Note: Prashant's PC was offline during this run, so all browsing went over this box's network (several Indian government
hosts were slow or timed out intermittently: ncert.nic.in fails TLS from here, www.mscepune.in, navodaya.gov.in assets and
dge.doamh.in timed out).

> **Update 2026-12-11 (evening):** the eBalbharati postback adapter described below is now built into `vlp`
> (`src/vlp/boards_ebalbharati.py`, registered as `ebalbharati` / `balbharati` / `ebalbharati_postback`) and is the default for
> the `balbharati` board, so `vlp sources fetch-books --board balbharati ...` works without a `board.yaml`. The NCERT adapter
> is unchanged (see the TLS note). Exam `book_sources` can now use `book_class:` and `subject_map:`; see `sources/boards/README.md`.

## A. Textbook boards (shared) — `authority: textbook_board`

| Source | Verified entry URL | allowed_domains | Gives | Built-in adapter can parse it? | Blocker / what the page really does |
|---|---|---|---|---|---|
| **Balbharati / eBalbharati** (Maharashtra) | `https://books.ebalbharati.in/ebook.aspx` (also `https://books.ebalbharati.in/`); PDFs on `https://ebooks.ebalbharati.in/pdfs/<id>.pdf` | `ebalbharati.in` | textbooks, Marathi/Hindi/English/Urdu... medium, classes 1–12 (2026 syllabus year: 912 books on the default list) | **NO** (would find 0 books) | ASP.NET WebForms UpdatePanel. PDF URLs are in `onclick='SaveToDisk("https://ebooks.ebalbharati.in/pdfs/403060004.pdf",...)'`, not `<a href>`; 12 books per page; class/medium/subject filters and paging are form POSTs (`__EVENTTARGET=upBtn`, `__EVENTARGUMENT=" 204 303#1"`, plus ViewState). I tested the POST by hand: class 4 + English medium = 8 books, class 5 + English = 14 (2 pages). **Needs a small adapter** — draft in `ebalbharati_postback_adapter_DRAFT.py` (parses a real page, subject mapping fixed because the trailing word of a title, e.g. "गणित मराठी", is the *medium*). Sample PDF HEAD: 200, 10.4 MB. robots.txt: 404 (no rules). |
| **NCERT** | `https://ncert.nic.in/textbook.php` | `ncert.nic.in` | textbooks Classes 1–12, Hindi/English/Urdu | **NO** | **Not fetched by me:** TLS fails from this box (server sends an incomplete certificate chain; `curl` exit 60 "unable to get local issuer certificate"), so everything here about the page comes from the open-source `ncert-cli` docs: the page is built entirely by inline JavaScript (class/subject/book dropdowns, chapter list from `location.search`), no `<a href=*.pdf>`; PDFs are `/textbook/pdf/{code}{nn}.pdf` (chapters), `{code}ps.pdf` (prelims), e.g. code `jesc1` = Class X Science. vlp's strict client may hit the same TLS error on your PC (test first). **UNVERIFIED** from here. NCERT's terms: personal use only, do not host/redistribute. |

### eBalbharati catalog sizes seen through the postback (2026 syllabus year; read from the live page)

| Class | Marathi medium | Hindi medium | English medium |
|---|---|---|---|
| 4 | 8 | 8 | 8 |
| 5 | 9 | 8 | 14 (2 pages) |
| 6 | 9 | 8 | 9 |
| 7 | 9 | 8 | 14 (2 pages) |
| 8 | 20 (2 pages) | 14 (2 pages) | 20 (2 pages) |
| 9 | 22 (2 pages) | 15 (2 pages) | 12+ (2 pages, page 2 not read) |
| 10 | 2 pages (12 on page 1; rest not read) | 2 pages | 2 pages |

(The run was cut short by slow responses from the site, so class 9 English page 2 and class 10 were not fully read.) The Marathi-medium list for class 4 is:
गणित, बालभारती, आपल्या सभोवतालचे जग भा १/२, माय इंग्लिश बुक, कार्यशिक्षण, शारीरिक शिक्षण, कला शिक्षण.

## B. Exams

Legend — **html_links**: yes/no with count of document links found by vlp's adapter. **ans-keys**: only `exam_authority` may supply them.

| Exam slug / class | Publisher (authority) | Verified entry URL(s) | allowed_domains | Kinds provided | html_links | Pagination | Blockers |
|---|---|---|---|---|---|---|---|
| **msce-scholarship**, Std 5 & 8 (PUP/PSS) | MSCE Pune (exam_authority) | `https://mscepune.in/dtedola/scholarship_syllabusNew.aspx` | `mscepune.in` | syllabus (all mediums, per subject) | **yes, 52** unique PDFs, e.g. `https://mscepune.in/dtedola/SCHOLARSHIP_SYLLABUS_MEDIUMWISE%5CMARATHI%5CMARATHI%20MEDIUM_5th_MATHS.pdf` (HEAD 200) | none | hrefs use backslashes; vlp turns them into `%5C` and the IIS server accepts that. Std 5/8 only. |
| **msce-scholarship**, Std 4 & 7 (PSE/UPS) — what you call class-4 / class-7 | MSCE Pune (exam_authority) | portal `https://2026-2.puppssmsce.in/` (linked from mscepune.in) | PDFs on `mscepuppss.s3.ap-south-1.amazonaws.com` | question papers (Apr 2026) + final answer keys (Feb/Apr 2026), Paper 1/2, all mediums | **no** | – | Portal is a React SPA (HTML shell: "You need to enable JavaScript"); data comes from `api-2026-2.puppssmsce.in/api/`. The PDFs themselves are plain S3 files (HEAD 200), e.g. `.../Question_Papers/April_2026/4th_Paper-I/Marathi/0101_4th_MarathiI-P-1_26_A.pdf` and `.../Final_Answer_Key/FEB_2026/PSE_4th/PAPER_1/4_MARATHI_1.pdf`, but the bucket can't be listed (AccessDenied) and the URLs were only visible to me on a third-party page (mhtextbook.solutions: 56 links, all on that official bucket). **No official static catalog → manual inbox** (or a future adapter for the API). No class 4/7 syllabus found on the static pages. |
| **jnvst** (Class VI entry; taken in Std 5) | Navodaya Vidyalaya Samiti (exam_authority) | `https://navodaya.gov.in/nvs/en/Admission-JNVST/Admission-Notifications/` | `navodaya.gov.in` | prospectus (pattern + sample questions), one past paper | **no** | – | **UNVERIFIED.** Site is a Vite/React SPA: every page returns an 884-byte shell with `<div id="root">`; JS bundle download timed out. Third-party summary (not official): NVS has published only one real past paper (JNVST 2026 English Class VI booklet, no key) plus prospectuses. Needs a browser to read the notification list. |
| **aissee** (Class VI entry; taken in Std 5) | NTA for Sainik Schools Society (exam_authority) | `https://exams.nta.nic.in/sainik-school-society/` (AISSEE-2027 Information Bulletin + notices); `https://exams.nta.nic.in/document-category/aissee-2026-public-notices/`; `https://exams.nta.nic.in/aissee-2026-archive/` | `exams.nta.nic.in`, `cdnbbsr.s3waas.gov.in` | info bulletin (syllabus/pattern), final answer keys 2026 (Class VI, IX) | **yes**: 4 + 12 + 1 | none (notices page lists 12 items, no next link) | NTA does **not** publish question papers; only answer keys/OMR display. PDFs are on the gov CDN host (must be allowed). Example (HEAD 200): `https://cdnbbsr.s3waas.gov.in/s388a839f2f6f1427879fc33ee4acf4f66/uploads/2026/02/20260227512023012.pdf` ("Final Answer Keys of AISSEE-2026 (Class VI)"). robots: only /wp-admin/ blocked. |
| **homi-bhabha**, Std 6 & 9 | Mumbai Science Teachers' Association (exam_authority) | `https://msta.in/`, `https://msta.in/downloads/` | `msta.in` | previous papers (2021 and 2024 theory, Std 6/9, Marathi/English), final answer keys (2021, 2026-27), practical samples | **yes**: 20 + 12 document links, e.g. `https://msta.in/wp-content/uploads/2024/12/Revised-6th-Marathi_1511_1500Hrs.pdf`, `.../2026/12/DHBBVC-2026-27-Final-answer-key-VI-MARATHI.pdf` (both HEAD 200) | none | Syllabus is **text on `https://msta.in/homi-bhabha-exams/`** (no PDF). robots: only /wp-admin/ blocked. |
| **drawing-grade** (Elementary ~Std 7, Intermediate ~Std 8) | Maharashtra State Board of Art Education / Directorate of Art | `https://doa.maharashtra.gov.in/Site/1548/Examination` (verified, no PDF links); `https://msbae.ac.in/` (SPA) | – | syllabus only (practical exam) | **no** | – | DOA page has no PDF links; msbae.ac.in is a React shell; dge.doamh.in timed out (UNVERIFIED). Official **Drawing Grade Information Books** found via search and HEAD-verified (200 PDF): `https://doaadmin.bynaricexam.com/data/circular/1768380256142_Drawing_Grade_Information_Book_(Marathi).pdf` and `...1768380197318_Drawing_Grade_Information_Book_(English).pdf`. No papers/answer keys exist (practical exam). |
| **nmms**, Std 8 (Maharashtra) | MSCE Pune (exam_authority) | `https://mscepune.in/` | `mscepune.in`, `mscenmms.s3.ap-south-1.amazonaws.com` | exam notification (2026-27) only | partly: home page has 69 document links, only one is NMMS (the notification note, HEAD 200, 4.7 MB) | none | Portals `2027.mscenmms.in` / `2025.mscenmms.in` are React SPAs. Old NMMS answer keys (2017-18…2020-21) are only inside HTML comments (retired); the one I checked, `/NTSNmsSec/NMMS FINAL ANS. KEY-converted.pdf`, is 404. **No papers/keys online → manual.** |
| **mtse**, Std 8/9/10 | Modern Education Society's Centre for Talent Search & Excellence, N. Wadia College, Pune — **not MSCE** (exam_authority) | `https://www.mtsexam.org/Syllabus.aspx`, `https://www.mtsexam.org/PreviousQuestionPapers.aspx` | `mtsexam.org` | syllabus (text) | **no PDFs on the site** | – | Previous papers are **sold** (Rs 177 cash / 250 by post, last 5 years per standard); syllabus is plain text (MAT + SAT = school syllabus; Std 10 interview 50 marks). No robots.txt (404). |
| **ssc**, Std 10 | MSBSHSE Pune (exam_authority) | `https://www.mahahsscboard.in/en/questionPaper` (SPA), direct PDF `https://www.mahahsscboard.in/sscsyllabus.pdf` | `mahahsscboard.in` (+ `digitaloceanspaces.com` per third party, UNVERIFIED) | syllabus (direct PDF), question papers (via JS page) | **no** | – | SvelteKit app, 1 KB HTML shell. Syllabus PDF HEAD 200, 6.1 MB, but it's the 2012 "Syllabi for Standards IX and X" (check it is current). Papers (Mar/Jul 2024-25, Mar/Jun 2026) need the browser. |
| **cbse**, Class 10 | CBSE Academic Unit (exam_authority) | `https://cbseacademic.nic.in/SQP_CLASSX_2026-27.html`, `..._2025-26.html`, `..._2024-25.html`, `https://cbseacademic.nic.in/curriculum_2027.html` | `cbseacademic.nic.in` | sample papers + marking schemes (not actual board papers), syllabus/curriculum | **yes**: 103 / 132 / 126 SQP docs, 171 curriculum docs, e.g. `.../web_material/SQP/ClassX_2026_27/Science-SQP.pdf` (HEAD 200) | none | robots.txt returns a generic "inaccessible" page (verify vlp treats it as no rules). Curriculum page lists every class: vlp filters by class. |
| **ioqm** | HBCSE-TIFR (exam_authority) | `https://olympiads.hbcse.tifr.res.in/past-papers-sample-questions/` | `olympiads.hbcse.tifr.res.in` | past papers + keys: IOQM 2020–2024, PRMO 2017–2019, RMO/INMO | **yes**: 332 document links (all olympiads on one page), 2 refused (raw IP host `158.144.44.253`) | none | e.g. `.../wp-content/uploads/2026/10/IOQM-question-paper.pdf` (HEAD 200, 289 KB). Syllabus page is text. Page mixes all subjects (astronomy, biology…): vlp only keeps what matches the requested exam. |

## Gaps (manual inbox, or a new adapter)

1. **Balbharati and NCERT textbooks** — both catalogs are JavaScript/postback pages; built-in adapters return 0 books. Balbharati can be fixed with the draft adapter; NCERT needs a catalog-parsing adapter plus a TLS check on your PC.
2. **MSCE scholarship Std 4 / Std 7 (your class-4/7)** — papers and final keys exist on the official S3 bucket but only behind a React portal; no syllabus found. Download by hand (class 5/8 syllabus *is* fetchable).
3. **JNVST** — official page is a JS SPA; needs a browser to list the prospectus and the single past paper. No answer keys published.
4. **Drawing grade** — only the two Information Books (direct PDFs); no papers/keys.
5. **NMMS** — only the 2026-27 notification note; no question papers or answer keys online.
6. **MTSE** — papers are sold by the organiser, syllabus is text only.
7. **SSC** — papers are behind a JS page; only the syllabus has a direct PDF link.
8. **Homi Bhabha syllabus** — text on a web page (save the page yourself); papers/keys are fetchable.
9. **AISSEE** — no question papers exist officially (answer keys only).

## Things to know before running `fetch`

* `html_links` works for: aissee, homi-bhabha, cbse, ioqm, msce-scholarship (Std 5/8 syllabus only), nmms (low yield).
* Always `vlp --dry-run sources fetch ...` first; the CBSE and HBCSE pages return hundreds of documents and only gap-matching ones are kept.
* Drafts: `board.yaml`, `exams/<slug>.exam.yaml` (all parse with `yaml.safe_load`; the 6 exams with a fetchable source also pass vlp's `load_sources`; `jnvst`, `drawing-grade`, `mtse`, `ssc` deliberately have no `official_sources`, so `fetch` says so instead of finding nothing).
* The `book_sources` blocks pass `read_exam_book_sources`.

---

## C. Follow-up (11 Dec 2026): relevance-only textbooks, DIKSHA, mental-ability books

Same rules as above: read-only, no PDFs downloaded into the repo, no repo changes, only URLs I fetched myself.
Prices are what the seller page showed on 11 Dec 2026 and can change.

### C1. Minimal list of exam-relevant textbook downloads

Yes, the plan is relevance-only: `fetch-books` downloads only the board, class, medium and subject you name, and each
`exam.yaml` `book_sources` limits classes and subjects. The table below turns the drafted `book_sources` into the actual
book list, using the live eBalbharati Marathi-medium titles I read earlier. Books that no exam tests are left out:
कार्यशिक्षण, शारीरिक शिक्षण, कला शिक्षण, व्यावसायिक शिक्षण, संरक्षणशास्त्र, स्व-विकास, and the second/third-language
books (Hindi, Sanskrit, Pali, etc.) unless the exam uses them.

| Exam | Board / medium | Class | Subjects → textbooks to download |
|---|---|---|---|
| msce-scholarship (Std 4, PSE) | Balbharati, Marathi | 4 | Marathi → ४ थी बालभारती; Maths → ४ थी गणित; English → ४ थी माय इंग्लिश बुक; EVS → ४ थी आपल्या सभोवतालचे जग भा १ + भा २ |
| msce-scholarship (Std 5, PUP) | Balbharati, Marathi | 5 | बालभारती; गणित; माय इंग्लिश बुक; परिसर अभ्यास भाग १ + भाग २ |
| msce-scholarship (Std 7, UPS) | Balbharati, Marathi | 7 | बालभारती; गणित; माय इंग्लिश बुक; सामान्य विज्ञान; (draft also lists `evs`, which doesn't exist in Std 7; science/history/geography replace it) |
| msce-scholarship (Std 8, PSS) | Balbharati, Marathi | 8 | बालभारती; गणित; माय इंग्लिश बुक; सामान्य विज्ञान |
| homi-bhabha (Std 6) | Balbharati, Marathi | 4, 5, 6 | 4: आपल्या सभोवतालचे जग भा १/२; 5: परिसर अभ्यास भाग १/२; 6: सामान्य विज्ञान |
| homi-bhabha (Std 9) | Balbharati, Marathi | 7, 8, 9 | 7, 8: सामान्य विज्ञान; 9: विज्ञान आणि तंत्रज्ञान (one book in the page-1 list) |
| jnvst Class 6 (arithmetic + language) | Balbharati, Marathi (Marathi-medium students) | 4, 5 | गणित; माय इंग्लिश बुक (the language section is on English) |
| jnvst / aissee (English-medium) | NCERT, English | 4, 5 | Maths (Class 4/5 "Maths Mela"), English (Class 4/5 "Santoor"). NCERT catalog not readable from this box (TLS/JS), so titles come from the DIKSHA NCERT list |
| aissee Class 6 (Maths, English; Intelligence has no textbook) | NCERT, English | 4, 5 | same as the row above |
| nmms Std 8 (SAT = school syllabus) | Balbharati, Marathi | 7, 8 | बालभारती; गणित; सामान्य विज्ञान; इतिहास व नागरिकशास्त्र; भूगोल; माय इंग्लिश बुक |
| mtse Std 8 / 9 / 10 (SAT = school syllabus) | Balbharati, Marathi | 8, 9, 10 | 8: as NMMS row; 9, 10: कुमारभारती; गणित भाग १ + भाग २; विज्ञान आणि तंत्रज्ञान (9) / सायन्स ऍन्ड टेक्नॉलॉजी भाग १/२ (10); इतिहास व राज्यशास्त्र; भूगोल; माय इंग्लिश कोर्स बुक |
| ssc Std 10 | Balbharati, Marathi | 10 | same as mtse Std 10 row |
| cbse Class 10 | NCERT, English | 10 | all Class 10 NCERT subjects (Maths, Science, Social Science, English, Hindi) |
| ioqm | NCERT, English | 10 (optionally 8, 9) | Mathematics only |
| drawing-grade | – | – | no textbooks (practical exam) |

Notes:
* The MAT / Intelligence / बुद्धिमत्ता papers have **no textbook**, which is why section C3 looks at guide books instead.
* Draft issue: `jnvst`, `nmms`, `mtse`, `ssc` `book_sources` have **no `subjects:` filter**, so as written they would pull
  every book of that class and medium, including co-curricular ones. Add the subject lists from this table before running.
* `nmms` and `mtse` drafts also list NCERT English for Class 7–10. That's only needed for English-medium students; for
  Marathi-medium, the Balbharati rows are enough.
* Std 7/8 scholarship draft includes `evs`; the adapter will simply find no EVS book for those classes.

### C2. DIKSHA

**Is "deeksha.in" DIKSHA?** Almost certainly yes. `https://deeksha.in/` resolves (198.18.128.1, same hosting range as
diksha.gov.in 198.18.128.3), but its HTTPS certificate expired on 8 Jul 2026, and with the check skipped it serves a
416-byte parked page titled "Personalized Emails and URLs" (frame to `jupiter.in/email`). It is **not** a textbook or
coaching site. DIKSHA = `https://diksha.gov.in/` (Govt of India / NCERT national platform).

**How content is reached (verified):**
* The public web portal needs a login. `/resources?...`, `/search/Library/...` and `/resources/play/collection/<id>` all
  redirect to "Log in to DIKSHA" (Keycloak). `/play/collection/<id>` returns an empty JS shell. So **`html_links` finds
  nothing** on DIKSHA pages.
* The public JSON APIs work without login:
  * `POST https://diksha.gov.in/api/content/v1/search` (filters: board, medium, gradeLevel, subject, primaryCategory;
    returns `identifier`, `name`, `mimeType`, `downloadUrl` = `.ecar` package, `license`).
  * `GET https://diksha.gov.in/action/content/v3/hierarchy/<do_id>` returns the full textbook tree with each leaf's file URL
    (PDFs on `obj.diksha.gov.in`). `GET /api/content/v1/read/<do_id>` also works; `/api/collection/v1/hierarchy/` returns 401.
  * → A DIKSHA adapter would have to call these JSON APIs; it's doable, but it's a new adapter, not `html_links`.

**Does it host Balbharati / NCERT textbooks for Class 4–10?**
* **Maharashtra (Balbharati) on DIKSHA: not as PDFs.** Maharashtra "Digital Textbook" = 681 items, but they are
  *energized* collections of videos, YouTube links and interactive HTML. Example: Class 4 गणित Marathi
  (`do_312528209279262720252122`) has 284 leaves: 132 mp4, 83 YouTube, 51 HTML archives, 17 ECML, **0 PDFs**. Some
  Marathi-medium books are missing from the DIKSHA list (e.g. no Class 4 / Class 7 मराठी बालभारती listed).
  **eBalbharati remains the source for Balbharati textbook PDFs.**
* **NCERT on DIKSHA: yes, with chapter PDFs.** NCERT Digital Textbooks = 1128 items; e.g. Class 4 "Maths Mela"
  (`do_314318032560775168120259`, 15 chapter PDFs such as `demm101.pdf`) and Class 10 Maths (`do_31307360978968576011742`,
  81 PDFs such as `jemh101.pdf`). English-medium Class 4/5 new books: Maths Mela, Santoor, Our Wondrous World, etc.
  License CC BY-NC-ND 4.0. This is a useful **fallback for NCERT** if `ncert.nic.in` keeps failing TLS from your PC,
  through a DIKSHA API adapter.

**Does DIKSHA offer anything extra?** Yes, one useful thing: free official **scholarship** material made by MSCERT
("IT MSCERT", org MITRA, CC BY 4.0, 2019–2020):

| Collection (hierarchy API, 200) | Contents | Viewer page |
|---|---|---|
| Scholarship 5th Paper 1 – स्कॉलरशिप इयत्ता पाचवी पेपर १, `do_312922256574193664117` | 68 PDFs + 39 YouTube; Marathi Paper I 2017/2018/2019 + OMR, Urdu practice tests | `https://diksha.gov.in/play/collection/do_312922256574193664117` (JS shell) |
| Scholarship 5th Paper 2 – ... पेपर २, `do_31292795321905971215490` | 49 PDFs + 22 YouTube; **बुद्धिमत्ता चाचणी (मराठी माध्यम)** unit with 26 topics (सूचना पालन, संख्यामालिका, आकृत्यांची मालिका, आरशातील प्रतिमा, जलप्रतिबिंब, रांगेतील स्थान, दिशा, दिनदर्शिका, वेन आकृती, भावनिक/सामाजिक बुद्धिमत्ता …) as videos/interactive; Paper II 2017, 2018, 2019 and चंद्रपूर 2020 practice paper | `https://diksha.gov.in/play/collection/do_31292795321905971215490` |
| Scholarship 8th Paper 1 – ... पेपर १, `do_312936051685826560133` | 44 PDFs + 19 YouTube; Paper I 2017–2019 + OMR | `https://diksha.gov.in/play/collection/do_312936051685826560133` |

Sample PDF HEAD 200 (9.8 MB): `https://obj.diksha.gov.in/ntp-content-production/content/assets/do_31293534767185100813/paper-2_2017.pdf`.
Caveats: these are for the **old Std 5 / Std 8** scholarship exams (the current Std 4 / Std 7 exams follow the same
Paper 1 / Paper 2 pattern, but check the topic lists match), there is **no Std 8 Paper 2** collection, and most of the
बुद्धिमत्ता material is video, not PDF. Also ~88 Marathi "शिष्यवृत्ती" explanation videos (Class 5 and 8), and Urdu
scholarship practice tests. **No Maharashtra NMMS, NTSE/MTSE, Navodaya or Sainik mental-ability material** was found on DIKSHA
(searches for "NMMS", "बौद्धिक क्षमता", "प्रज्ञाशोध" returned 0 Maharashtra items).

**Verdict:** DIKSHA does **not** replace Balbharati (no PDFs there) and is not readable by `html_links`. It is worth using
for two things: (1) a fallback source of NCERT chapter PDFs, and (2) free official MSCE scholarship practice, especially the
Std 5 Paper 2 बुद्धिमत्ता चाचणी topics and 2017–2019 Paper II papers. Both need a small JSON-API adapter, or manual download
of the PDFs into `sources/inbox/`.

### C3. Mental ability books

All of these are **paid printed books**: none has a legitimate free PDF, so they would be bought and, if wanted in the
pipeline, scanned or typed by hand. Seller pages were fetched on 11 Dec 2026; two candidates were dropped (Examcart JNV book
404; nakbook unreachable).

**MSCE scholarship, Std 4 & Std 7, Paper 2 (English + बुद्धिमत्ता चाचणी), Marathi medium**

| Pick | Book | Publisher / details | Price | URL (fetched 200) |
|---|---|---|---|---|
| Std 4 #1 | Std. 4th Scholarship Margdarshak Paper 2 (English & Buddhimatta) 2027 | Vidyabhartee Prakashan, Latur (Marathi) | ₹220 → ₹176 | `https://vidyabhartee.com/products/4th-scholarship-guide-p2` |
| Std 4 #2 | प्राथमिक शिष्यवृत्ती परीक्षा नवनीत सराव प्रश्नपत्रिका इयत्ता ४ थी (पेपर – २) इंग्रजी (तृतीय भाषा) 50 गुण, बुद्धिमत्ता चाचणी 100 गुण | Navneet, ISBN 9789373544144, 1st ed. 2026, 152 pp, Marathi | ₹140 | `https://pragationline.com/%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%be%e0%a4%a5%e0%a4%ae%e0%a4%bf%e0%a4%95-%e0%a4%b6%e0%a4%bf%e0%a4%b7%e0%a5%8d%e0%a4%af%e0%a4%b5%e0%a5%83%e0%a4%a4%e0%a5%8d%e0%a4%a4%e0%a5%80%e0%a4%9a%e0%a5%80-%e0%a4%aa/` |
| Std 4 practice | Std. 4th Scholarship 21+21 sarav prashna patrika | Vidyabhartee | ₹320 → ₹256 | `https://vidyabhartee.com/collections/4th-7th-scholarship-pariksha` |
| Std 7 #1 | Std. 7th Scholarship Margdarshak Paper 2 (Buddhimatta & English) | Vidyabhartee (Marathi) | ₹300 → ₹240 | `https://vidyabhartee.com/products/7th-scholarship-guide-p2` |
| Std 7 #2 | उच्च प्राथमिक शिष्यवृत्ती परीक्षा 2027 स्कॉलरशिप मार्गदर्शक व सराव पुस्तिका पेपर – २ इंग्रजी : बुद्धिमत्ता चाचणी इयत्ता 7 वी (C. S. Kathare) | Vidyabhartee, 1st ed. 2026, 280 pp, Marathi | ₹300 → ₹270 | `https://pragationline.com/%e0%a4%89%e0%a4%9a%e0%a5%8d%e0%a4%9a-%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%be%e0%a4%a5%e0%a4%ae%e0%a4%bf%e0%a4%95-%e0%a4%b6%e0%a4%bf%e0%a4%b7%e0%a5%8d%e0%a4%af%e0%a4%b5%e0%a5%83%e0%a4%a4%e0%a5%8d-2/` |
| Std 7 practice | Std. 7th Scholarship 11+11 sarav prashnapatrika | Vidyabhartee | ₹200 → ₹160 | `https://vidyabhartee.com/collections/4th-7th-scholarship-pariksha` |

English-medium editions (only if needed): Navneet Digest cum Practice Book Paper 2 Std 4, ISBN 9789373549590, ₹320 → ₹272
(`https://pragationline.com/primary-scholarship-examination-middle-school-scholarship-digest-cum-practice-book-paper-2-std-4-navneet/`);
Navneet Std 7 Paper 2, ISBN 9789373541440, ₹370 → ₹315
(`https://pragationline.com/upper-primary-scholarship-examination-high-school-scholarship-digest-cum-practice-book-std-7-paper-2-navneet/`);
Nirali Pragati Paper 2 Std 4, ISBN 9789369939503, ₹210 → ₹178.50
(`https://pragationline.com/pragati-primary-scholarship-examination-guide-marathi-thirs-language-and-intelligence-test-paper-2-for-std-4-mrs-sandhya-venkatesh-nirali-prakashan/`).
The Marathi-medium Nirali "प्रगती … पेपर २ इयत्ता चौथी" page (`pragationline.com/pragati-scholarship-4thstd-marathi-paper2/`)
now shows only the generic shop page, so I left it out.

**JNVST Class 6 entry (Mental Ability Test, mostly non-verbal)**

| Pick | Book | Details | Price | URL |
|---|---|---|---|---|
| #1 (Marathi) | Navneet Jawahar Navodaya Vidyalaya Entrance Exam 2027 For Class 6 (मराठी माध्यम) | Navneet, 2027 edition | ₹240 (**sold out** at this seller) | `https://mehtabookseller.com/products/navneet-jawahar-navodaya-vidyalaya-entrance-exam-2027-for-class-6-book-marathi-%e0%a4%9c%e0%a4%b5%e0%a4%be%e0%a4%b9%e0%a4%b0-%e0%a4%a8%e0%a4%b5%e0%a5%8b%e0%a4%a6%e0%a4%af-%e0%a4%b5%e0%a4%bf%e0%a4%a6%e0%a5%8d%e0%a4%af%e0%a4%be%e0%a4%b2%e0%a4%af-%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%b5%e0%a5%87%e0%a4%b6-%e0%a4%aa%e0%a4%b0%e0%a5%80%e0%a4%95%e0%a5%8d%e0%a4%b7%e0%a4%be-%e0%a4%ae%e0%a4%be%e0%a4%b0%e0%a5%8d%e0%a4%97%e0%a4%a6%e0%a4%b0%e0%a5%8d%e0%a4%b6%e0%a4%bf%e0%a4%95%e0%a4%be-%e0%a4%ae%e0%a4%b0%e0%a4%be%e0%a4%a0%e0%a5%80-%e0%a4%ae%e0%a4%be%e0%a4%a7%e0%a5%8d%e0%a4%af%e0%a4%ae-%e0%a5%ac-%e0%a4%b5%e0%a5%80` |
| #2 (Marathi) | Deepstambh Jawahar Navodaya Vidyalaya Pravesh Pariksha Class 6 (Marathi Edition), B. A. Maindurgez | S Chand, ISBN 9789369587988, 504 pp | ₹650 → ₹520 | `https://examswithschand.com/products/deepstambh-jawahar-navodaya-vidyalaya-pravesh-pariksha-class-6-marathi-edition` |
| #3 (Hindi; figures are language-neutral) | Arihant JNV Class 6 Entrance Exam 2027 Study Guide (Mental Ability, Arithmetic & English) | Arihant, ISBN-13 978-9373942100 | ₹232 (MRP ₹360) | `https://www.amazon.in/dp/9373942107` |

**AISSEE Class 6 (Intelligence)**

| Pick | Book | Details | Price | URL |
|---|---|---|---|---|
| #1 | AISSEE Sainik School Class 6 Entrance Exam 2027 Complete Study Guide + PYQs (2018–2026) | Arihant, ISBN 9789373948508, 469 pp, English | ₹360 (**sold out** on publisher site) | `https://arihantbooks.com/products/sainik-class-6-2027-guide` |
| #2 | Sainik School Guide Book Class 6 (AISSEE) 2027 (English Medium) | Radian Book Company, 5th ed., 9 Mar 2026, ISBN-13 978-9349905368 | ₹381 (MRP ₹525) | `https://www.amazon.in/dp/9349905361` |
| Marathi option | सैनिक स्कूल प्रवेश परीक्षा सराव प्रश्नपत्रिका संच (Shivaji Potdar) | Vidyabhartee, 2026, 215 pp, Marathi | ₹250 → ₹225 | `https://pragationline.com/%e0%a4%b8%e0%a5%88%e0%a4%a8%e0%a4%bf%e0%a4%95-%e0%a4%b8%e0%a5%8d%e0%a4%95%e0%a5%82%e0%a4%b2-%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%b5%e0%a5%87%e0%a4%b6-%e0%a4%aa%e0%a4%b0%e0%a5%80%e0%a4%95%e0%a5%8d-6/` |
| Marathi option | सैनिक शाळा प्रवेश परीक्षा मार्गदर्शक (D. A. Bodas) | Vidyabhartee, Marathi | ₹400 → ₹320 | `https://bookstation.in/mr/products/aeb14f21-53e7-41cd-8aca-d21b69d283ba` |

NTA doesn't recommend any book. AISSEE Class 6 is officially in English, so the English guides match the paper best.

**NMMS Std 8 and MTSE Std 8/9/10 (MAT = Paper 1), Marathi medium**

| Pick | Book | Details | Price | URL |
|---|---|---|---|---|
| NMMS #1 | NMMS नवनीत (मार्गदर्शक व सराव पुस्तिका) पेपर 1 (बौद्धिक क्षमता चाचणी MAT) 2026-2027 (मराठी माध्यम) इयत्ता आठवी | Navneet, ISBN 9789373541402, 288 pp, 2026 | ₹240 | `https://pragationline.com/nmms-%e0%a4%a8%e0%a4%b5%e0%a4%a8%e0%a5%80%e0%a4%a4-%e0%a4%ae%e0%a4%be%e0%a4%b0%e0%a5%8d%e0%a4%97%e0%a4%a6%e0%a4%b0%e0%a5%8d%e0%a4%b6%e0%a4%95-%e0%a4%b5-%e0%a4%b8%e0%a4%b0%e0%a4%be%e0%a4%b5-%e0%a4%aa-2/` |
| NMMS/MTSE #2 | 8th NMMS, MTSE, MAT Exam Guide Paper 1 Navneet Prakashan 2027 (मराठी माध्यम) | Navneet | ₹250 (**sold out**) | `https://mehtabookseller.com/products/8th-nmms-mtse-mat-exam-guide-paper-1-navneet-prakashan-2027-%e0%a4%ae%e0%a4%b0%e0%a4%be%e0%a4%a0%e0%a5%80-%e0%a4%ae%e0%a4%be%e0%a4%a7%e0%a5%8d%e0%a4%af%e0%a4%ae-%e0%a4%a8%e0%a4%b5%e0%a4%a8%e0%a5%80%e0%a4%a4-%e0%a4%ae%e0%a4%b9%e0%a4%be%e0%a4%b0%e0%a4%be%e0%a4%b7%e0%a5%8d%e0%a4%9f%e0%a5%8d%e0%a4%b0-%e0%a4%aa%e0%a5%8d%e0%a4%b0%e0%a4%9c%e0%a5%8d%e0%a4%9e%e0%a4%be-%e0%a4%b6%e0%a5%8b%e0%a4%a7-%e0%a4%aa%e0%a4%b0%e0%a5%80%e0%a4%95%e0%a5%8d%e0%a4%b7%e0%a4%be-%e0%a4%aa%e0%a5%87%e0%a4%aa%e0%a4%b0-1-%e0%a4%87%e0%a4%af%e0%a4%a4%e0%a5%8d%e0%a4%a4%e0%a4%be-8-%e0%a4%b5%e0%a5%80` |
| NMMS #3 | इयत्ता 8 साठी NMMS मार्गदर्शिका मानसिक क्षमता चाचणी (Pravin Bankar) | Genius Maths Publication, ISBN 9788195355310, Marathi | ₹360 → ₹323 | `https://bookstation.in/mr/products/9788195355310` |
| NMMS full guide | Atharvashree N.M.M.S इयत्ता 8 वी (मराठी माध्यम), Prof. Anant Waikar | Adarsh Vidyarthi Prakashan, 2026-27, 370 pp | ₹510 → ₹408 | `https://punebookdepo.com/product/atharvashree-n-m-m-s-%e0%a4%85%e0%a4%a5%e0%a4%b0%e0%a5%8d%e0%a4%b5%e0%a4%b6%e0%a5%8d%e0%a4%b0%e0%a5%80-n-m-m-s-%e0%a4%ae%e0%a4%b9%e0%a4%be%e0%a4%b0%e0%a4%be%e0%a4%b7%e0%a5%8d%e0%a4%9f%e0%a5%8d/` |
| MTSE Std 9 | अथर्वश्री M.T.S.E. महाराष्ट्र प्रज्ञाशोध परीक्षा (इयत्ता 9 वी मराठी माध्यम) | Adarsh Vidyarthi Prakashan | ₹350 | `https://www.nokarisandharbha.com/books/category/9th-std-scholarship-marathi-english--books/63` (listing) and `https://punebookdepo.com/product-tag/mtse/` |
| MTSE Std 10 | Atharvashree N.T.S.E and M.T.S.E इयत्ता 10 वी (मराठी माध्यम), Prof. Anant Waikar | Adarsh Vidyarthi Prakashan, 2026-27, 548 pp | ₹500 → ₹400 | `https://punebookdepo.com/product/atharvashree-n-t-s-e-and-m-t-s-e-%e0%a4%85%e0%a4%a5%e0%a4%b0%e0%a5%8d%e0%a4%b5%e0%a4%b6%e0%a5%8d%e0%a4%b0%e0%a5%80-n-t-s-e-%e0%a4%86%e0%a4%a3%e0%a4%bf-m-t-s-e-%e0%a4%ae%e0%a4%b9%e0%a4%be%e0%a4%b0-2/` |

**Free, legitimate practice material for mental ability**
* **MSCE scholarship (Marathi):** DIKSHA "Scholarship 5th Paper 2" (see C2): 26 बुद्धिमत्ता चाचणी topics plus Paper II
  2017/2018/2019 and the 2020 practice paper, CC BY 4.0, official MSCERT. Old Std 5 exam, close to today's Std 4 Paper 2.
* **NMMS / MTSE MAT:** Rajasthan government's ShalaDarpan NMMS page lists free past NMMS MAT+SAT papers:
  `https://rajshaladarpan.rajasthan.gov.in/SD4/NMMS/questionpapers.aspx` (200). Its PDFs return 404 to HEAD but 206 to a
  ranged GET, e.g. `https://rajshaladarpan.rajasthan.gov.in/SD4/NMMS/papers/SAT_MAT_202627.pdf` and
  `.../papers/NMMS%20MAT%20%26%20SAT%202023.pdf` (both real PDFs). These are Rajasthan papers (Hindi/English), not
  Maharashtra, but the NMMS MAT pattern is national. The HP SCERT NMMS MAT 2021 PDF found earlier now returns 404, so it's dropped.
* **JNVST:** the NVS prospectus with sample questions is on navodaya.gov.in, which is a JS app I couldn't read (unverified).
* **AISSEE:** NTA publishes only answer keys, no papers.
* Not official, not checked for reuse rights: private Marathi practice sites such as
  `https://www.scholarshipexamstudy.com/p/scholarship-exam-intelligence.html` (200). Don't use them as sources without checking.
