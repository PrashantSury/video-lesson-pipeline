# sources/boards/

Shared Class 4-10 textbooks (Balbharati, NCERT, ...), stored once and reused by every exam:

```
sources/boards/<board>/<class>/<medium>/<subject>/<book>.pdf
```

Fetch with `vlp sources fetch-books --board balbharati --class class-4 --medium marathi [--subject english] [--index]`
(add `--dry-run` first; `--delay 2` spaces requests). Only hosts in the board's `allowed_domains` (default: the
catalog host) are fetched. Re-index one folder with `vlp sources index boards/<board>/<class>/<medium>/<subject>`.
Link an exam with `book_sources:` in its `exam.yaml`; see `board.example.yaml`. `book_class:` makes an exam search
other classes' textbooks (a Std 6 exam that tests the Std 4-6 books), and `subject_map:` links exam subjects whose names
differ from the textbook folders (`arithmetic` -> `maths`).

Balbharati: the built-in `ebalbharati` adapter reads the live eBalbharati catalog (no board.yaml needed). It files
history/geography/civics books under `social-science` and skips work/physical/art education unless you pass
`--subject co-curricular`.

Never committed: PDFs, `index.json`, `provenance.jsonl` and `.runs/`. Textbooks are copyrighted: use them for your own study.
