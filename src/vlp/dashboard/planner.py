"""Local series planning. Only explicit starts reserve workflow jobs."""

import hashlib
import json
import sqlite3
from contextlib import closing
from html import escape

import yaml  # type: ignore[import-untyped]

from vlp.config import Project
from vlp.dashboard.snapshot import IDENT
from vlp.manifest import StateStore
from vlp.orchestrator.checkpoints import WorkflowStore
from vlp.util import atomic_write_bytes, atomic_write_json


class Plan:
    def __init__(self, project: Project, key: str):
        folder = project.root / "content/series"
        self.keys = sorted(p.stem for p in folder.glob("*.yaml")
                           if IDENT.fullmatch(p.stem) and p.resolve().parent == folder.resolve()
                           and not p.is_symlink())
        if not self.keys or (key and key not in self.keys):
            raise ValueError("Select an existing series.")
        self.key = key or self.keys[0]
        s = self.series = project.series(self.key)
        if not IDENT.fullmatch(s.name) or not s.out_dir.resolve().is_relative_to(project.output_dir.resolve()):
            raise ValueError("Invalid series name.")
        self.source = s.path.read_bytes()
        if yaml.safe_load(self.source) != s.data:
            raise ValueError("Series changed. Refresh the planner.")
        self.path = s.path.relative_to(project.root).as_posix()
        self.order = s.out_dir / "planner-order.json"
        self.db = project.output_dir / "autopilot.db"
        self.runs: list[tuple[str, str, str]] = []
        if self.db.exists():
            with closing(sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self.runs = db.execute(
                    """SELECT episode,status,run_id FROM jobs JOIN runs USING(run_id)
                       WHERE series=? ORDER BY created_utc""", (self.path,)
                ).fetchall()
        active = {e: (status, run) for e, status, run in self.runs
                  if status not in ("failed", "ready_for_review", "skipped")}
        with StateStore(s.out_dir).open(read_only=True) as store:
            states = {ep.id: ep for ep in store.all()}
        self.topics = {ep["id"]: str(ep.get("topic", "")) for ep in s.data["episodes"]}
        self.reserved = {e.casefold() for e in [*states, *self.topics]}
        saved = json.loads(self.order.read_bytes()) if self.order.exists() else []
        self.ids = list(dict.fromkeys([e for e in saved if e in self.topics] + list(self.topics)))
        self.ready: list[str] = []
        self.rows = {}
        for e in self.ids:
            ep = states.get(e)
            run = ""
            if not IDENT.fullmatch(e):
                label = "Check ID"
            elif e in active:
                label, run = active[e]
            elif ep and (ep.at_least("qa_passed") or ep.data.get("upload") or ep.imported):
                label = ep.state
            elif s.lesson_path(e).is_file() or (s.subject_dir / "templates" / f"{e}.json").is_file():
                label = "Available"
                self.ready.append(e)
            else:
                label = "Needs input"
            self.rows[e] = (label, run)
        self.rev = hashlib.sha256(self.source + json.dumps(self.rows).encode()).hexdigest()

    def change(self, fields: dict[str, str]) -> str:
        if fields.get("rev") != self.rev or self.series.path.read_bytes() != self.source:
            raise ValueError("Queue changed. Refresh and try again.")
        action = fields.get("action")
        e = fields.get("episode", "").strip()
        if action == "start":
            limit = int(fields.get("limit", "0"))
            if not 1 <= limit <= 100 or not self.ready:
                raise ValueError("Choose 1 to 100 available lessons.")
            return WorkflowStore(self.db).start(self.path, self.ready[:limit], config={"tts": "silent"})
        if action in ("up", "down") and e in self.ids:
            i = self.ids.index(e)
            j = i + (1 if action == "down" else -1)
            if 0 <= j < len(self.ids):
                self.ids[i], self.ids[j] = self.ids[j], self.ids[i]
                atomic_write_json(self.order, self.ids)
        elif action == "add":
            topic = fields.get("topic", "").strip()
            if (not IDENT.fullmatch(e) or e.casefold() in self.reserved or not 0 < len(topic) <= 200
                    or not topic.isprintable()):
                raise ValueError("Use a unique episode ID and a short topic.")
            record = {"id": e, "topic": topic, "lesson": f"content/lessons/{self.series.name}/{e}.json"}
            # Insert only the new item. Preserve comments, quoting and unrelated YAML.
            text = self.source.decode("utf-8")
            root = yaml.compose(text)
            assert isinstance(root, yaml.MappingNode)
            node = next(v for k, v in root.value if k.value == "episodes")
            item = json.dumps(record, ensure_ascii=False)
            if node.flow_style:
                pos = node.end_mark.index - 1
                insert = (", " if self.ids else "") + item
            else:
                pos = node.end_mark.index - node.end_mark.column
                if node.end_mark.index == len(text):
                    pos = len(text)
                nl = "\r\n" if "\r\n" in text else "\n"
                insert = ("" if text[:pos].endswith("\n") else nl) + " " * node.start_mark.column + "- " + item + nl
            updated = text[:pos] + insert + text[pos:]
            if yaml.safe_load(updated) != {**self.series.data, "episodes": [*self.series.data["episodes"], record]}:
                raise ValueError("Unsupported YAML layout. Add the lesson manually.")
            atomic_write_bytes(self.series.path, updated.encode())
        else:
            raise ValueError("Invalid queue action.")
        return ""

    def html(self, token: str) -> bytes:
        hidden = "".join(f'<input type=hidden name="{k}" value="{v}">'
                         for k, v in (("token", token), ("series", self.key), ("rev", self.rev)))
        nav = "".join(f'<a href="/plan?series={k}">{k}</a> ' for k in self.keys)
        rows = []
        for i, e in enumerate(self.ids):
            label, run = self.rows[e]
            link = f'<a href="/?run={escape(run)}">Open batch</a>' if run else ""
            rows.append(f"""<tr><td>{i+1}</td><td><b>{escape(self.topics[e])}</b><br>{escape(e)}</td>
<td>{escape(label)} {link}</td><td><form method=post action="/plan">{hidden}
<input type=hidden name=episode value="{escape(e)}">
<button name=action value=up {'disabled' if not i else ''}>↑ Up</button>
<button name=action value=down {'disabled' if i+1 == len(self.ids) else ''}>↓ Down</button></form></td></tr>""")
        recent = list(dict.fromkeys(run for _, _, run in reversed(self.runs)))[:5]
        history = " ".join(f'<a href="/?run={escape(r)}">{escape(r[:10])}</a>' for r in recent)
        return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Lesson planner</title><style>
body{{background:#f2f6fa;color:#19334a;font:16px system-ui;max-width:960px;margin:3rem auto;padding:0 16px}}
section,article{{background:white;padding:20px;border:1px solid #dae4eb;border-radius:14px;margin:16px 0;overflow:auto}}
article{{background:#12354b;color:white}}form,nav{{display:flex;gap:8px;flex-wrap:wrap;align-items:center}}
input,button{{font:inherit;padding:8px;border:1px solid #bdd0db;border-radius:7px}}
button{{cursor:pointer;background:#eaf3fa;color:#153850}}button:disabled{{opacity:.4;cursor:default}}
.primary{{color:white;background:#087568;border-color:#087568}}a{{color:#0868a1;margin-right:12px}}
table{{width:100%;border-collapse:collapse}}td,th{{padding:12px;text-align:left;border-bottom:1px solid #e2ebf1}}
h2{{margin-top:0;font-size:19px}}</style><nav><a href="/ui/">Pipeline Board</a>{nav}</nav><h1>Lesson planner</h1>
<article><h2>{self.key} · {len(self.ready)} available of {len(rows)}</h2>
<form method=post action="/plan">{hidden}Next <input aria-label="Batch size" type=number name=limit min=1 max=100
value="{max(1,min(5,len(self.ready)))}"> available lessons
<button class=primary name=action value=start {'disabled' if not self.ready else ''}>Start silent batch</button></form>
<p>Skips missing inputs, imported videos, active jobs and lessons that passed QA.</p></article>
<section><h2>Add a lesson</h2><form method=post action="/plan">{hidden}
<input name=episode required placeholder="lesson-02" aria-label="Episode ID" maxlength=128>
<input name=topic required placeholder="Lesson topic" aria-label="Topic" maxlength=200>
<button class=primary name=action value=add>Add lesson</button></form>
<p>Adding a topic updates the series file. Supply lesson JSON or a template to enable processing.</p>
Template folder · <code>{escape(str(self.series.subject_dir / "templates"))}</code> · use the episode ID plus .json</section>
<section><h2>Production order</h2><p>Changes apply to future planner batches only.</p>
<table><tr><th>#</th><th>Lesson</th><th>Status</th><th>Move</th></tr>{''.join(rows)}</table></section>
Recent batches · {history or 'None yet'}""".encode()
