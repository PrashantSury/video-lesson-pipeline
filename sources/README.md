# sources/

Put your own reference material here. The folders are general for any exam, class, paper and subject:

```
sources/<exam>/<class>/<paper>/<subject>/
  syllabus/  books/  previous-papers/  answer-keys/  practice-papers/  notes/
```

Example: `sources/msce-scholarship/class-4/paper-2/english/previous-papers/2026-A-marathi.pdf`

* Create folders with
  `vlp sources init --exam msce-scholarship --class class-4 --papers paper-1,paper-2 --subjects marathi,maths`.
* Build the searchable index with `vlp sources index <exam>/<class>/<paper>/<subject>`
  (add `--ocr --ocr-lang mar` for scanned PDFs).
* Record an official answer key with
  `vlp sources key <exam>/<class>/<paper>/<subject> --year 2026 --set A --answers "1:1 2:1 3:2 ..."`.
* `web-research/` notes are written by `vlp research` when your material doesn't cover a topic.

**Never committed:** PDFs, images, extracted text, `index.json`, answer-key JSON and `web-research/`.
Only README.md, .gitkeep and *.yaml files are tracked. Textbooks and papers are copyrighted:
reference them, don't redistribute them.
