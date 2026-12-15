"""Local series planning. Only explicit starts reserve workflow jobs."""

import hashlib
import json
import sqlite3
from contextlib import closing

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

    def snapshot(self) -> dict:
        rows = []
        for i, e in enumerate(self.ids):
            label, run = self.rows[e]
            rows.append({
                "position": i + 1,
                "episode": e,
                "topic": self.topics[e],
                "status": label,
                "run_id": run or None,
                "can_move_up": i > 0,
                "can_move_down": i + 1 < len(self.ids),
            })
        recent = list(dict.fromkeys(run for _, _, run in reversed(self.runs)))[:5]
        return {
            "series": self.key,
            "series_options": self.keys,
            "revision": self.rev,
            "available_count": len(self.ready),
            "total_count": len(self.ids),
            "rows": rows,
            "recent_runs": recent,
        }
