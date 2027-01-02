import itertools
import json
import shutil

import pytest
from PIL import Image

from vlp.cli import main
from vlp.manifest import StateError
from vlp.pipeline import Pipeline
from vlp.qa.qa import probe

pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg and ffprobe are required"
)


def test_sample_renders_offline_and_requires_voice_for_qa(project):
    root = ["--root", str(project.root)]
    series = ["--series", "example"]
    episode = [*series, "ex01"]
    (project.root / "config/style.yaml").write_text("video: {preset: ultrafast}\n", encoding="utf-8")
    assert main([*root, "plan", *series]) == 0
    assert main([*root, "script", *episode, "--offline"]) == 0
    assert main([*root, "review", *episode]) == 0
    assert main([*root, "render", *episode, "--tts", "silent"]) == 0

    out = project.root / "output/example/ex01"
    metadata = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
    manifest = json.loads((out / "chunks/manifest.json").read_text(encoding="utf-8"))
    assert metadata["tts_provider"] == manifest["tts_provider"] == "silent"
    assert metadata["preview_only"] is manifest["preview_only"] is True
    video = out / "final.mp4"
    assert video.is_file()
    media = probe(video)
    assert {"video", "audio"} <= {stream["codec_type"] for stream in media["streams"]}
    assert float(media["format"]["duration"]) > 0
    assert main([*root, "qa", *episode]) == 1
    report = json.loads((out / "qa.json").read_text(encoding="utf-8"))
    assert report["_pass"] is False
    assert {k: v["value"] for k, v in report.items()
            if isinstance(v, dict) and v.get("pass") is False} == {"g1b_voice_sync": "BLOCKED"}
    chapters = json.loads((out / "metadata.json").read_text(encoding="utf-8"))["chapters"]
    assert all(b[0] - a[0] >= 10 for a, b in itertools.pairwise(chapters))
    with Image.open(out / "thumbnail.png") as thumbnail:
        assert thumbnail.size == (1280, 720)

    pipe = Pipeline(project.series("example"))
    assert pipe.status()[0]["state"] == "rendered"
    with pytest.raises(StateError, match="only a qa_passed episode"):
        pipe.approve("ex01", "P")
    bundle = pipe.bundle_sha256("ex01")
    assert bundle
    captions = out / "captions.srt"
    captions.write_text(captions.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert pipe.bundle_sha256("ex01") != bundle
    assert pipe.status()[0]["state"] == "rendered"
