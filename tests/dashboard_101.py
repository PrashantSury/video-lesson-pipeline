"""Run the optional local Chrome check with NODE_PATH pointing at existing playwright-core."""
import io
import os
import runpy
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import yaml
from PIL import Image, ImageDraw

from vlp.config import Project
from vlp.dashboard.app import create_server
from vlp.dashboard.planner import Plan
from vlp.figures import image_mapping
from vlp.orchestrator.checkpoints import WorkflowStore

snapshot = Plan.snapshot


def fixture_rows(plan, page=None):
    data = snapshot(plan, page)
    for row in data["rows"]:
        row.update(quality_warnings=["चित्राची परवानगी तपासा"], image_slides=[{"value": "s1", "label": "पान सात"}],
                   images=[dict(key="shape", page=7, printed=5, target="s1", status="Needs review",
                                reason="Check the source", can_preview=True)])
    return data


def sample(placement):
    img = Image.new("RGB", (320, 180) if placement else (160, 160), "white")
    pen = ImageDraw.Draw(img)
    pen.polygon([(80, 12), (12, 145), (148, 145)], fill="#217a8a")
    if placement:
        pen.text((168, 60), "Three sides", fill="black")
    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        os.environ["VLP_USER_DIR"] = str(root / "user")
        (root / "config").mkdir()
        (root / "config/channel.yaml").write_text(runpy.run_path("tests/conftest.py")["CHANNEL"])
        (root / "content/series").mkdir(parents=True)
        data = yaml.safe_load(Path("content/series/example.yaml").read_bytes())
        data.update(episodes=[dict(id=f"ex{i:03}", topic=f"त्रिकोणाचे गुणधर्म आणि उदाहरणे {i}") for i in range(1, 102)])
        (root / "content/series/example.yaml").write_text(yaml.safe_dump(data), encoding="utf8")
        # Seed only the disposable project, separately from the current Planner series.
        old = dict(data, name="older", playlist={"title": "Earlier lessons"}, episodes=data["episodes"][:1])
        (root / "content/series/older.yaml").write_text(yaml.safe_dump(old), encoding="utf8")
        store = WorkflowStore(Project(root).output_dir / "autopilot.db")
        for _ in range(11):
            run = store.start("content/series/older.yaml", ["ex001"], config={"tts": "silent"})
            with store._transaction() as db:
                db.execute("UPDATE jobs SET status='ready_for_review', stage='preview' WHERE run_id=?", (run,))
        Path("output").mkdir(exist_ok=True)
        with (
            patch.object(Plan, "snapshot", fixture_rows),
            patch.object(image_mapping, "preview", return_value=sample(False)),
            patch.object(image_mapping, "placement", return_value=sample(True)),
            create_server(Project(root), "", 0, ZoneInfo("UTC")) as server,
        ):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                subprocess.run(["node", "tests/dashboard_101.cjs", str(server.server_port)], check=True)
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
