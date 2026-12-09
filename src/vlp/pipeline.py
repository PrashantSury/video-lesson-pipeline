"""Stage orchestration for one episode. Each stage is idempotent and can be run on its own."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vlp import __version__, publish, qa
from vlp.config import ConfigError, Series
from vlp.lesson import Lesson, LessonError, validate
from vlp.manifest import EpisodeState, StateError, StateStore
from vlp.research.run import agent_request, research_paths, run_research
from vlp.review import review
from vlp.script.providers import get_provider
from vlp.util import atomic_write_json, atomic_write_text, log, read_json, sha256_file, sha256_json


class Pipeline:
    def __init__(self, series: Series, *, dry_run: bool = False, tts_provider: str | None = None):
        self.series = series
        self.project = series.project
        self.style = series.style()
        self.dry_run = dry_run
        self.tts_provider = tts_provider
        self.store = StateStore(series.out_dir)

    # ---- helpers
    def lesson(self, ep_id: str) -> Lesson:
        return Lesson.load(self.series.lesson_path(ep_id))

    def theme(self, lesson: Lesson) -> str:
        return str(lesson.data.get("theme") or self.series.data.get("theme") or self.style.get("theme", "whiteboard"))

    def ep_dir(self, ep_id: str) -> Path:
        return self.series.episode_dir(ep_id)

    def sync(self, ep: EpisodeState) -> None:
        """Roll back if the lesson changed after it was scripted."""
        path = self.series.lesson_path(ep.id)
        if not ep.at_least("scripted") or not path.is_file():
            return
        current = Lesson.load(path).sha256()
        if ep.data["hashes"].get("lesson") != current:
            if ep.state == "uploaded":
                log.warning("%s: lesson changed after upload; uploaded episodes are frozen and won't be re-uploaded", ep.id)
                return
            ep.rollback("scripted", "lesson file changed")
            ep.data["hashes"]["lesson"] = current

    def _frozen(self, ep: EpisodeState) -> None:
        if ep.state == "uploaded":
            raise StateError(f"{ep.id} is already uploaded (https://youtu.be/{ep.data.get('youtube_video_id')}). "
                             "It is frozen so a duplicate can never be uploaded. Make a new episode id for a new version.")

    # ---- plan / research
    def register(self, ep_ids: list[str]) -> None:
        with self.store.open() as st:
            for i in ep_ids:
                st.episode(i)

    def research(self, ep_id: str, *, offline: bool = False, force_web: bool = False, agent: bool = False,
                 registry: dict[str, Any] | None = None) -> Path:
        ep = self.series.episode(ep_id)
        topic = ep.get("topic", ep_id)
        if agent:
            return agent_request(topic, self.series.subject_dir, ep.get("keywords"))
        if self.dry_run:
            print(f"DRY RUN: would search {self.series.subject_dir}/index.json for '{topic}', then the web if needed")
            return research_paths(self.series.subject_dir, topic)[0]
        res, md = run_research(topic, self.series.subject_dir, keywords=ep.get("keywords"), lang=self.series.language,
                               cfg=self.series.data.get("research"), offline=offline, force_web=force_web,
                               provider_registry=registry)
        log.info("%s: %d local hit(s), %d web finding(s) -> %s", ep_id, len(res.local), len(res.web), md)
        with self.store.open() as st:
            st.episode(ep_id).data["research"] = str(md.relative_to(self.project.root)).replace("\\", "/") \
                if md.is_relative_to(self.project.root) else str(md)
        return md

    # ---- script
    def script(self, ep_id: str, provider: str | None = None, *, offline: bool = False) -> str:
        path = self.series.lesson_path(ep_id)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            research_ref = ep.data.get("research")
        if not research_ref and not path.is_file():
            md = self.research(ep_id, offline=offline)
            research_ref = str(md.relative_to(self.project.root)).replace("\\", "/") \
                if md.is_relative_to(self.project.root) else str(md)
        name = provider or self.project.llm()["provider"]
        if self.dry_run:
            return f"DRY RUN: would write/validate {path} with provider {name}"
        if not path.is_file() or name != "manual":
            brief = self._brief(ep_id, research_ref)
            get_provider(name, self.project.llm()).write(brief, path)
        lesson = self.lesson(ep_id)
        if (lesson.data.get("meta") or {}).get("status") == "draft":
            return (f"{path} is a draft scaffold. Fill it in (see AGENTS.md, 'Lesson format'), remove "
                    "meta.status, then run `vlp script` again.")
        errors = validate(lesson, self.style.get("speech_rules", {}), self.style["voices"])
        if errors:
            raise LessonError("lesson is invalid:\n- " + "\n- ".join(errors))
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self.sync(ep)
            if ep.state == "planned":
                ep.advance("scripted", note=f"provider {name}", lesson=lesson.sha256())
        return f"{ep_id}: scripted ({path})"

    def _brief(self, ep_id: str, research_ref: str | None) -> dict[str, Any]:
        ep = self.series.episode(ep_id)
        text = ""
        if research_ref:
            md = Path(research_ref)
            md = md if md.is_absolute() else self.project.root / md
            text = md.read_text(encoding="utf-8") if md.is_file() else ""
        return {"episode": ep, "language": self.series.language, "theme": self.series.data.get("theme", "whiteboard"),
                "header": self.series.data.get("header", {}), "labels": self.series.data.get("labels", {}),
                "sources": self.series.sources_ref, "research_file": research_ref, "research_text": text}

    # ---- review
    def review(self, ep_id: str) -> dict[str, Any]:
        lesson = self.lesson(ep_id)
        result = review(lesson, self.style, self.series.sources_root, self.theme(lesson), self.project.root)
        out = self.ep_dir(ep_id)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("scripted"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp script {ep_id}` first")
            if not self.dry_run:
                ep.set_review_items(result.items)
                lines = [f"# Review: {ep_id}", ""]
                lines += ["## Errors (fix the lesson)", *(f"- {e}" for e in result.errors or ["none"]), ""]
                lines += ["## Verified against official keys", *(f"- {v}" for v in result.verified or ["none"]), ""]
                todo = [f"- [{'x' if i.get('signed_off') else ' '}] {i['id']} ({i['kind']}): {i['detail']}"
                        for i in ep.data["needs_review"]]
                lines += ["## Needs human review (sign off with `vlp signoff`)", *(todo or ["- none"])]
                atomic_write_text(out / "review.md", "\n".join(lines) + "\n")
                atomic_write_text(out / "script.md", publish.script_md(
                    lesson.data, None, [lesson.items(s) for s in lesson.slides], ep.data["needs_review"]))
                if not result.errors and ep.state == "scripted":
                    ep.advance("reviewed", note="automated review passed", review=sha256_json(result.items))
            return {"errors": result.errors, "verified": result.verified, "needs_review": ep.data["needs_review"],
                    "state": ep.state}

    # ---- render
    def render(self, ep_id: str, *, force: bool = False) -> dict[str, Any]:
        from vlp.audio import produce_audio
        from vlp.render.compositor import Compositor
        from vlp.render.text import RenderReport
        from vlp.render.thumbnail import render_thumbnail
        from vlp.tts import TTS

        lesson = self.lesson(ep_id)
        out = self.ep_dir(ep_id)
        work = out / "work"
        theme = self.theme(lesson)
        render_key = sha256_json([lesson.sha256(), self.style, theme, self.tts_provider, __version__])
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("reviewed"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp review {ep_id}` first")
            video = out / "final.mp4"
            if (not force and ep.data["hashes"].get("render") == render_key and video.is_file()
                    and ep.data["hashes"].get("video") == sha256_file(video)):
                return {"skipped": True, "video": str(video)}
        if self.dry_run:
            return {"dry_run": f"would render {len(lesson.slides)} slides with theme {theme} to {out}"}
        tts = TTS(self.project.output_dir / ".cache" / "tts", self.tts_provider)
        timeline, stats = produce_audio(lesson, self.style, tts, work)
        atomic_write_json(work / "timeline.json", timeline)
        report = RenderReport()
        logo = self.series.data.get("logo")
        logo_path = (self.project.root / logo) if logo and not Path(logo).is_absolute() else (Path(logo) if logo else None)
        if logo_path and not logo_path.is_file():
            log.warning("logo %s not found; rendering without it", logo_path)
            logo_path = None
        comp = Compositor(lesson, self.style, theme, logo_path, report)
        stills, labels = [], []
        for i, (s, t) in enumerate(zip(lesson.slides, timeline["slides"], strict=True), 1):
            pts = [(t["start"] + t["end"]) / 2]
            if s["kind"] in ("mcq", "practice"):
                pts = ([t["timers"][0][0] + 2.0] if t["timers"] else []) + [t["end"] - 0.6]
            for p in pts:
                stills.append(p)
                labels.append(f"{i}. {s['kind']} @ {publish.ts(p)}")
        saved = comp.render(timeline, work / "final.wav", video, work, stills)
        thumb = render_thumbnail(lesson.data, self.style, theme, out / "thumbnail.png", logo_path, report)
        qa.contact_sheet([saved[p] for p in stills], labels, out / "contact-sheet.png", comp.book)
        publish.write_captions(timeline, out / "captions.srt")
        try:
            channel_yt = self.project.channel()["youtube"]
        except ConfigError:
            channel_yt = None
        meta = publish.metadata(lesson.data, timeline, self.series.data, channel_yt)
        meta.update({"thumbnail": thumb.name, "captions": "captions.srt", "audio_mix": stats})
        atomic_write_json(out / "metadata.json", meta)
        atomic_write_json(work / "layout.json", report.to_json())
        atomic_write_text(out / "script.md", publish.script_md(lesson.data, timeline,
                                                                 [lesson.items(s) for s in lesson.slides]))
        with self.store.open() as st:
            ep = st.episode(ep_id)
            if ep.at_least("rendered"):
                ep.rollback("reviewed", "re-rendered")
            ep.advance("rendered", note=f"{timeline['total']:.1f}s", render=render_key, video=sha256_file(video))
        return {"video": str(video), "duration": round(timeline["total"], 1), "layout": report.to_json(),
                "audio_mix": stats}

    # ---- qa
    def qa(self, ep_id: str) -> dict[str, Any]:
        lesson = self.lesson(ep_id)
        out = self.ep_dir(ep_id)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("rendered"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp render {ep_id}` first")
        meta = read_json(out / "metadata.json")
        layout = read_json(out / "work" / "layout.json")
        thumb = out / meta.get("thumbnail", "thumbnail.png")
        result = qa.gate(out, lesson, meta, layout, meta.get("audio_mix", {}), self.style, thumb)
        if self.dry_run:
            return result
        atomic_write_json(out / "qa.json", result)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            video_hash = sha256_file(out / "final.mp4")
            if ep.data["hashes"].get("video") != video_hash:
                raise StateError(f"{ep_id}: final.mp4 changed since render; run `vlp render {ep_id}` again")
            if result["_pass"] and ep.state == "rendered":
                ep.advance("qa_passed", note="qa gate passed", qa=sha256_json(result))
            elif not result["_pass"] and ep.at_least("qa_passed"):
                ep.rollback("rendered", "qa failed")
        return result

    # ---- human steps
    def signoff(self, ep_id: str, by: str, items: list[str] | None) -> list[str]:
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self.sync(ep)
            return ep.sign_off(by, items)

    def approve(self, ep_id: str, by: str) -> None:
        lesson = self.lesson(ep_id)
        video = self.ep_dir(ep_id) / "final.mp4"
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self.sync(ep)
            if ep.state != "qa_passed" or not video.is_file():
                raise StateError(f"{ep_id} is '{ep.state}'; only a qa_passed episode can be approved")
            ep.approve(by, sha256_file(video), lesson.sha256())

    def status(self) -> list[dict[str, Any]]:
        rows = []
        with self.store.open() as st:
            for ep in self.series.data["episodes"]:
                e = st.episode(ep["id"])
                self.sync(e)
                rows.append({"id": ep["id"], "topic": ep.get("topic", ""), "state": e.state,
                             "open_review": len(e.open_review_items()),
                             "video_id": e.data.get("youtube_video_id")})
        return rows

    # ---- upload
    def upload(self, ep_ids: list[str] | None, *, limit: int | None, privacy: str | None, allow_public: bool,
               client: Any = None, media: Any = None) -> list[str]:
        from vlp.upload import Quota, Uploader, build_client, dry_run_report

        channel = self.project.channel()
        yt = channel["youtube"]
        privacy = privacy or yt["default_privacy"]
        if privacy == "public" and not (allow_public and yt.get("allow_public")):
            raise StateError("public upload needs allow_public: true in config/channel.yaml AND --allow-public")
        with self.store.open() as st:
            order = ep_ids or [e["id"] for e in self.series.data["episodes"]]
            for e in order:
                self.sync(st.episode(e))
            candidates = [e for e in order if st.episode(e).state == "approved"]
            skipped = [e for e in (ep_ids or []) if st.episode(e).state != "approved"]
        for e in skipped:
            log.warning("%s is not approved; skipped (run `vlp approve %s --by NAME`)", e, e)
        if limit is not None:
            candidates = candidates[:limit]
        done: list[str] = []
        if not candidates:
            return done
        playlist = self.series.data.get("playlist", {})
        if self.dry_run:
            for e in candidates:
                meta = read_json(self.ep_dir(e) / "metadata.json")
                files = self._files(e, meta)
                up = Uploader(None, channel, lambda: None, Quota(self.project.output_dir / ".quota.json", channel["quota"]))
                print(dry_run_report(meta, up.body(meta, privacy, "vlp-<hash>"), files, playlist.get("title")))
            return done
        client = client or build_client(channel)
        quota = Quota(self.project.output_dir / ".quota.json", channel["quota"])
        for e in candidates:
            with self.store.open() as st:
                ep = st.episode(e)
                meta = read_json(self.ep_dir(e) / "metadata.json")
                files = self._files(e, meta)
                uploader = Uploader(client, channel, st.save, quota, media) if media else \
                    Uploader(client, channel, st.save, quota)
                vid = uploader.upload(ep, files, meta, sha256_file(files["video"]), privacy, playlist.get("title"),
                                      playlist.get("id"))
                log.info("%s uploaded: https://youtu.be/%s (%s)", e, vid, privacy)
                done.append(vid)
        return done

    def _files(self, ep_id: str, meta: dict[str, Any]) -> dict[str, Path]:
        out = self.ep_dir(ep_id)
        return {"video": out / "final.mp4", "thumbnail": out / meta.get("thumbnail", "thumbnail.png"),
                "captions": out / meta.get("captions", "captions.srt")}

    def abandon_upload(self, ep_id: str) -> dict[str, Any]:
        with self.store.open() as st:
            ep = st.episode(ep_id)
            old = ep.data.pop("upload", {})
            ep.data.setdefault("abandoned_uploads", []).append(old)
            return old


def dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1)
