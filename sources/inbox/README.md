# sources/inbox/

Drop any syllabus, textbook, past paper, answer key, practice paper or notes file (PDF, .txt, .md)
here, then run from the project folder:

```powershell
vlp --dry-run sources ingest     # preview: shows where every file would go, changes nothing
vlp sources ingest               # move each file into sources/<exam>/<class>/<paper>/<subject>/<kind>/ and index it
```

`vlp` reads the file name and the first 3 PDF pages (English and Marathi) to detect the exam, class,
paper, subject and kind. For scanned PDFs add `--ocr --ocr-lang mar`.

* A file it cannot classify stays here; the message lists the missing field(s) and the override, e.g.
  `vlp sources ingest --subject marathi --kind syllabus`.
* Overrides for one run: `--exam`, `--class`, `--paper`, `--subject`, `--kind`.
* `--copy` keeps the original here; `--force` replaces a different file with the same name;
  `--no-index` skips rebuilding `index.json`; `--inbox DIR` reads another drop folder.

Everything dropped here is gitignored; only this README is committed.
