# sources/boards/

Shared Class 4-10 textbooks (Balbharati, NCERT, ...), stored once and reused by every exam:

```
sources/boards/<board>/<class>/<medium>/<subject>/<book>.pdf
```

Fetch with `vlp sources fetch-books --board balbharati --class class-4 --medium marathi [--subject english] [--index]`
(add `--dry-run` first). Link an exam with `book_sources:` in its `exam.yaml`; see `board.example.yaml`.

Never committed: PDFs, `index.json`, `provenance.jsonl` and `.runs/`. Textbooks are copyrighted: use them for your own study.
