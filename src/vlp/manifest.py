"""Per-series episode state machine.

planned -> scripted -> reviewed -> rendered -> qa_passed -> approved -> uploaded

* Plan (the series YAML) is committed; state lives in output/<series>/state.json (gitignored).
* Every stage stores the hash of its inputs. If the lesson changes, the episode drops back to
  `scripted` and loses its review sign-offs and approval.
* `needs_review` items (web facts, answers without an official key, model-written scripts) block
  approval until a named human signs each one off.
* Nothing uploads unless it is `approved` and the video on disk still has the approved hash.
* An `uploaded` episode is frozen: it can't be regenerated, so a second copy is never uploaded.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from filelock import FileLock

from vlp.util import atomic_write_json, now_iso, read_json

STATES = ("planned", "scripted", "reviewed", "rendered", "qa_passed", "approved", "uploaded")
ORDER = {s: i for i, s in enumerate(STATES)}


class StateError(RuntimeError):
    pass


class EpisodeState:
    def __init__(self, store: StateStore, episode_id: str, data: dict[str, Any]):
        self.store = store
        self.id = episode_id
        self.data = data
        data.setdefault("state", "planned")
        data.setdefault("history", [])
        data.setdefault("needs_review", [])
        data.setdefault("hashes", {})

    @property
    def state(self) -> str:
        return self.data["state"]

    def at_least(self, state: str) -> bool:
        return ORDER[self.state] >= ORDER[state]

    def _set(self, state: str, note: str = "") -> None:
        if state not in STATES:
            raise StateError(f"unknown state {state}")
        self.data["history"].append({"at": now_iso(), "from": self.state, "to": state, "note": note})
        self.data["state"] = state

    def advance(self, to: str, *, note: str = "", **hashes: str) -> None:
        if self.state == "uploaded":
            raise StateError(f"{self.id} is already uploaded; it is frozen (no regeneration, no re-upload).")
        if to == "approved":
            raise StateError("use approve() to approve")
        if to == "uploaded":
            raise StateError("use mark_uploaded() to record an upload")
        if ORDER[to] > ORDER[self.state] + 1:
            raise StateError(f"{self.id}: cannot go from {self.state} to {to}; run the stages in order")
        self.data["hashes"].update(hashes)
        self._set(to, note)
        if ORDER[to] < ORDER["approved"]:
            self.data.pop("approval", None)

    def rollback(self, to: str, reason: str) -> None:
        """Drop back to an earlier state (inputs changed). Approval is always lost."""
        if self.state == "uploaded":
            raise StateError(f"{self.id} is uploaded; refusing to roll back ({reason}).")
        if ORDER[self.state] > ORDER[to]:
            self._set(to, f"rollback: {reason}")
            self.data.pop("approval", None)
            if ORDER[to] < ORDER["rendered"]:
                self.data["hashes"].pop("video", None)
                self.data.pop("render_provenance", None)
            if ORDER[to] < ORDER["qa_passed"]:
                self.data["hashes"].pop("bundle", None)  # the QA'd upload files (metadata, thumbnail, captions)

    # ---- review items
    def set_review_items(self, items: list[dict[str, Any]]) -> None:
        old = {i["id"]: i for i in self.data["needs_review"]}
        merged = []
        for item in items:
            prev = old.get(item["id"])
            if prev and prev.get("signed_off") and prev.get("fingerprint") == item.get("fingerprint"):
                item = {**item, "signed_off": prev["signed_off"]}
            merged.append(item)
        self.data["needs_review"] = merged

    def open_review_items(self) -> list[dict[str, Any]]:
        return [i for i in self.data["needs_review"] if not i.get("signed_off")]

    def sign_off(self, by: str, item_ids: list[str] | None) -> list[str]:
        if not by.strip():
            raise StateError("--by NAME is required: sign-off must name a person")
        done = []
        for item in self.data["needs_review"]:
            if (item_ids is None or item["id"] in item_ids) and not item.get("signed_off"):
                item["signed_off"] = {"by": by, "at": now_iso()}
                done.append(item["id"])
        unknown = set(item_ids or []) - {i["id"] for i in self.data["needs_review"]}
        if unknown:
            raise StateError(f"unknown review item(s): {', '.join(sorted(unknown))}")
        return done

    # ---- approval and upload
    def approve(self, by: str, video_sha256: str, lesson_sha256: str, bundle_sha256: str | None = None) -> None:
        if not by.strip():
            raise StateError("--by NAME is required: approval must name a person")
        if self.state != "qa_passed":
            raise StateError(f"{self.id} is '{self.state}'; only a qa_passed episode can be approved")
        open_items = self.open_review_items()
        if open_items:
            raise StateError(f"{self.id} has {len(open_items)} needs_review item(s) without sign-off: "
                             + ", ".join(i["id"] for i in open_items) + ". Run `vlp signoff` first.")
        if self.data["hashes"].get("video") != video_sha256:
            raise StateError(f"{self.id}: the video changed after QA. Re-run `vlp qa` first.")
        if self.data["hashes"].get("lesson") != lesson_sha256:
            raise StateError(f"{self.id}: the lesson changed after QA. Re-run the stages first.")
        if self.data["hashes"].get("bundle") != bundle_sha256:
            raise StateError(f"{self.id}: metadata.json, the thumbnail or the captions changed after QA. Re-run `vlp qa` first.")
        self.data["approval"] = {"by": by, "at": now_iso(), "video_sha256": video_sha256,
                                 "lesson_sha256": lesson_sha256, "bundle_sha256": bundle_sha256}
        self._set("approved", f"approved by {by}")

    # ---- imported (already-made) videos and videos uploaded by hand
    @property
    def imported(self) -> bool:
        return bool(self.data.get("imported"))

    def import_rendered(self, video_sha256: str, content_sha256: str, source: str) -> str:
        """Enter the state machine at `rendered` with an existing video (nothing to script or render).

        Returns "new", "unchanged" or "updated". Changed files drop the approval and the QA result,
        so the episode must pass QA and be signed off and approved again. Never touches uploaded."""
        if self.state == "uploaded":
            raise StateError(f"{self.id} is already uploaded (https://youtu.be/{self.data.get('youtube_video_id')}); "
                             "it is frozen and will not be imported again.")
        was = self.data["hashes"].copy()
        self.data["imported"] = {"source": source, "at": now_iso()}
        self.data.pop("render_provenance", None)
        self.data["hashes"].update({"video": video_sha256, "lesson": content_sha256})
        if self.state == "planned":
            self._set("rendered", f"imported from {source}")
            return "new"
        if was.get("video") == video_sha256 and was.get("lesson") == content_sha256 and self.at_least("rendered"):
            return "unchanged"
        if self.at_least("rendered"):
            self.rollback("rendered", "imported files changed")
            self.data["hashes"].update({"video": video_sha256, "lesson": content_sha256})
            return "updated"
        self._set("rendered", f"imported from {source}")
        return "new"

    def mark_uploaded_manually(self, video_id: str, by: str = "") -> None:
        """Record a video that was uploaded outside vlp so the uploader skips it. No approval is
        needed (a person already published it); the episode is then frozen like any uploaded one."""
        if self.state == "uploaded":
            if self.data.get("youtube_video_id") == video_id:
                return
            raise StateError(f"{self.id} is already recorded as uploaded with video id "
                             f"{self.data.get('youtube_video_id')}, not {video_id}.")
        self.data["youtube_video_id"] = video_id
        self.data["manual_upload"] = {"by": by, "at": now_iso()}
        self._set("uploaded", f"recorded as uploaded manually: https://youtu.be/{video_id}")

    def require_uploadable(self, video_sha256: str, bundle_sha256: str | None = None) -> None:
        if self.state != "approved" or not self.data.get("approval"):
            raise StateError(f"{self.id} is '{self.state}', not approved. Run `vlp approve {self.id} --by NAME`.")
        if self.data["approval"]["video_sha256"] != video_sha256:
            raise StateError(f"{self.id}: final.mp4 differs from the approved video. Re-run qa and approve.")
        if self.data["approval"].get("bundle_sha256") != bundle_sha256:
            raise StateError(f"{self.id}: metadata.json, the thumbnail or the captions differ from what was approved "
                             "(or the approval predates this check). Re-run `vlp qa` and approve again.")

    def mark_uploaded(self, video_id: str) -> None:
        if self.state != "approved":
            raise StateError(f"{self.id}: cannot mark uploaded from {self.state}")
        self.data["youtube_video_id"] = video_id
        self._set("uploaded", f"https://youtu.be/{video_id}")


class StateStore:
    """state.json for one series, guarded by a cross-platform file lock."""

    def __init__(self, series_dir: Path):
        self.dir = Path(series_dir)
        self.path = self.dir / "state.json"
        self.lock = FileLock(str(self.dir / ".state.lock"), timeout=60)
        self.data: dict[str, Any] = {}

    @contextmanager
    def open(self, *, read_only: bool = False) -> Iterator[StateStore]:
        if read_only:
            # Atomic manifest replacements allow a dry run to read a snapshot without creating a lock file.
            self.data = read_json(self.path) if self.path.exists() else {"episodes": {}}
            yield self
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.data = read_json(self.path) if self.path.exists() else {"episodes": {}}
            yield self
            self.save()

    def save(self) -> None:
        """Persist now (used for upload checkpoints while the lock is held)."""
        atomic_write_json(self.path, self.data)

    def episode(self, episode_id: str) -> EpisodeState:
        eps = self.data.setdefault("episodes", {})
        return EpisodeState(self, episode_id, eps.setdefault(episode_id, {}))

    def all(self) -> list[EpisodeState]:
        return [EpisodeState(self, k, v) for k, v in self.data.get("episodes", {}).items()]
