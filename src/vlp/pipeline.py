"""Stage orchestration for one episode. Each stage is idempotent and can be run on its own."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vlp import __version__
from vlp.audio.speech import apply_voice_cfg
from vlp.config import DEFAULT_THEME, ConfigError, Series
from vlp.delivery import chunks, publish
from vlp.delivery.importer import THUMB_NAMES, content_fingerprint, discover, parse_video_id
from vlp.delivery.publish import limit_errors
from vlp.figures.figure_marks import resolve_marks
from vlp.lessons.lesson import Lesson, LessonError, validate
from vlp.manifest import EpisodeState, StateError, StateStore
from vlp.qa import qa
from vlp.qa.review import figure_items, review
from vlp.render.theme import check_theme, resolve_theme
from vlp.research.local import indexed_excerpts
from vlp.research.run import agent_request, research_paths, run_research
from vlp.script import visuals
from vlp.script.providers import LESSON_SPEC, PLAN_SPEC, get_provider
from vlp.util import atomic_write_json, atomic_write_text, log, now_iso, read_json, sha256_file, sha256_json

_profile_logged = False


class Pipeline:
    def __init__(self, series: Series, *, dry_run: bool = False, tts_provider: str | None = None,
                 theme: str | None = None):
        self.series = series
        self.project = series.project
        self.style = series.style()
        self.dry_run = dry_run
        self.tts_provider = tts_provider
        self.theme_override = check_theme(theme, "--theme") if theme else None
        self.store = StateStore(series.out_dir)

    @property
    def _voice_override(self) -> str | None:
        # A saved cloud preset applies to its language only, including in batch render hashes.
        if self.tts_provider in ("google", "gemini", "grok"):
            from vlp.audio.voice_presets import get_voice_preset

            preset = get_voice_preset(self.series.voice_preset)
            if preset and preset["provider"] == self.tts_provider:
                return None
        return self.tts_provider

    # ---- helpers
    def lesson(self, ep_id: str) -> Lesson:
        return Lesson.load(self.series.lesson_path(ep_id))

    def style_for(self, lesson: Lesson) -> dict[str, Any]:
        """Series style plus the lesson's own `voice_cfg` (rate, pitch, lift, pause_scale)."""
        return apply_voice_cfg(self.style, lesson.data)

    def theme(self, lesson: Lesson) -> str:
        """Most specific wins: CLI --theme > episode JSON "theme" > series `theme:` > style `theme:` > default."""
        return resolve_theme(self.theme_override, lesson.data.get("theme"), self.series.data.get("theme"),
                             self.style.get("theme", DEFAULT_THEME))

    def ep_dir(self, ep_id: str) -> Path:
        return self.series.episode_dir(ep_id)

    def sync(self, ep: EpisodeState) -> None:
        """Roll back if the lesson changed after it was scripted (or the imported files changed)."""
        if ep.imported:
            self._sync_imported(ep)
            self._sync_bundle(ep)
            return
        try:
            path = self.series.lesson_path(ep.id)
        except ConfigError:
            return  # not in the series file (e.g. recorded as uploaded by hand)
        if not ep.at_least("scripted") or not path.is_file():
            return
        lesson = Lesson.load(path)
        current = lesson.sha256()
        if ep.data["hashes"].get("lesson") != current:
            if ep.state == "uploaded":
                log.warning("%s: lesson changed after upload; uploaded episodes are frozen and won't be re-uploaded", ep.id)
                return
            ep.rollback("scripted", "lesson file changed")
            ep.data["hashes"]["lesson"] = current
        if ep.at_least("reviewed") and ep.state != "uploaded":
            from vlp.sources import source_review

            previous = ep.data["hashes"].get("source_review")
            if previous is not None or source_review.mode() == "enforce":
                root = self.series.sources_root
                current_sources = source_review.fingerprint(source_review.inputs(lesson, root), root)
                if previous != current_sources or (
                    source_review.mode() == "enforce" and ep.data["hashes"].get("review_mode") != "enforce"
                ):
                    ep.rollback("scripted", "review sources or verification policy changed")
        if ep.at_least("reviewed") and ep.state != "uploaded" and (lesson.data.get("meta") or {}).get("syllabus"):
            from vlp.sources import syllabus

            try:
                valid = syllabus.current(self.series, ep.id, lesson, syllabus.curriculum(self.series))
            except (LessonError, OSError):
                valid = False
            if not valid:
                ep.rollback("scripted", "syllabus evidence changed")
        if ep.at_least("reviewed") and ep.state != "uploaded" and any("figure" in s for s in lesson.slides):
            old = {i["id"]: i["fingerprint"] for i in ep.data["needs_review"] if i["kind"] == "figure"}
            live = figure_items(lesson, self.series.sources_root, publish.licence(self.series.data))
            if old != {i["id"]: i["fingerprint"] for i in live}:
                ep.rollback("scripted", "figure evidence changed, repeat review")
        self._sync_bundle(ep)

    def bundle_sha256(self, ep_id: str) -> str | None:
        """Digest of everything published besides the video: metadata.json and the thumbnail and captions files it
        names (file names and contents). None when there is no metadata.json yet."""
        out = self.ep_dir(ep_id)
        mpath = out / "metadata.json"
        if not mpath.is_file():
            return None
        files = self._files(ep_id, read_json(mpath))
        return sha256_json({"metadata": sha256_file(mpath),
                            **{k: [files[k].name, sha256_file(files[k])] if k in files else None
                               for k in ("thumbnail", "captions")}})

    @staticmethod
    def _tts_provenance(style: dict[str, Any], override: str | None) -> dict[str, Any]:
        voices = style.get("voices", {})
        voice_configs = list(voices.values()) if isinstance(voices, dict) else []
        if override:
            providers = {override}
        else:
            if not voice_configs or any(
                not isinstance(voice, dict) or not isinstance(voice.get("provider"), str)
                for voice in voice_configs
            ):
                raise StateError("render voice provider provenance is unavailable")
            providers = {voice["provider"] for voice in voice_configs}
        allowed = {"edge", "google", "gemini", "grok", "elevenlabs", "silent"}
        if not providers or not providers.issubset(allowed):
            raise StateError("render voice provider provenance is unavailable")
        ordered = sorted(providers)
        return {
            "tts_provider": ordered[0] if len(ordered) == 1 else "mixed",
            "tts_providers": ordered,
            "preview_only": "silent" in providers,
        }

    def _recorded_tts_provenance(self, ep_id: str) -> dict[str, Any] | None:
        out = self.ep_dir(ep_id)
        try:
            manifest = chunks.load_manifest(out / "chunks")
        except (AttributeError, OSError, TypeError, ValueError):
            return None
        if not isinstance(manifest, dict):
            return None
        provenance = {
            key: manifest.get(key) for key in ("tts_provider", "tts_providers", "preview_only")
        }
        try:
            metadata = read_json(out / "metadata.json")
            video_hash = sha256_file(out / "final.mp4")
        except (OSError, ValueError):
            return None
        providers = provenance["tts_providers"]
        stitched = manifest.get("stitched")
        allowed = {"edge", "google", "gemini", "grok", "elevenlabs", "silent"}
        if (
            not isinstance(providers, list) or not providers
            or any(not isinstance(provider, str) or provider not in allowed for provider in providers)
            or providers != sorted(set(providers))
            or provenance["tts_provider"] != (providers[0] if len(providers) == 1 else "mixed")
            or provenance["preview_only"] != ("silent" in providers)
            or not isinstance(metadata, dict) or not isinstance(stitched, dict)
            or metadata.get("tts_provider") != provenance["tts_provider"]
            or metadata.get("tts_providers") != providers
            or metadata.get("preview_only") != provenance["preview_only"]
            or manifest.get("episode") != ep_id
            or stitched.get("video_sha256") != video_hash
            or any(stitched.get(key) != value for key, value in provenance.items())
        ):
            return None
        return provenance

    def _sync_bundle(self, ep: EpisodeState) -> None:
        """QA and approval cover metadata.json, the thumbnail and the captions too: if any changed (or QA predates
        this check) the episode drops back to `rendered` and must pass QA and be approved again."""
        if ep.state not in ("qa_passed", "approved"):
            return
        now = self.bundle_sha256(ep.id)
        if now is None or ep.data["hashes"].get("bundle") != now:
            log.warning("%s: metadata.json, thumbnail or captions changed since QA (or QA predates this check); "
                        "QA and approval are revoked", ep.id)
            ep.rollback("rendered", "upload files (metadata, thumbnail, captions) changed")

    def episode_ids(self) -> list[str]:
        """Episodes in the series file, then imported or hand-recorded ones that only exist in the state."""
        ids = [e["id"] for e in self.series.data["episodes"]]
        with self.store.open(read_only=self.dry_run) as st:
            ids += [e.id for e in st.all() if e.id not in ids]
        return ids

    # ---- import (already-made videos)
    def _hashes_imported(self, ep: EpisodeState) -> tuple[str, str] | None:
        """(video sha, content fingerprint) of the files in the episode folder; None if the video is gone."""
        out = self.ep_dir(ep.id)
        video = out / "final.mp4"
        if not video.is_file():
            return None
        info = ep.data["imported"]
        stat = video.stat()
        if info.get("video_stat") == [stat.st_size, stat.st_mtime_ns] and info.get("video_sha"):
            vsha = info["video_sha"]
        else:
            vsha = sha256_file(video)
            info["video_stat"], info["video_sha"] = [stat.st_size, stat.st_mtime_ns], vsha
        meta = read_json(out / "metadata.json")
        thumb = out / meta["thumbnail"] if meta.get("thumbnail") else None
        caps = out / meta["captions"] if meta.get("captions") else None
        return vsha, content_fingerprint(meta, sha256_file(thumb) if thumb and thumb.is_file() else None,
                                         sha256_file(caps) if caps and caps.is_file() else None)

    def _imported_items(self, ep_id: str, found_notes: list[str], fingerprint: str) -> list[dict[str, Any]]:
        items = [{"id": "imported-content", "kind": "imported_unreviewed", "fingerprint": fingerprint,
                  "detail": "imported video: vlp did not make or check its narration, slides or answers. A person must "
                            "watch it, check the answers against an official key and the metadata, then sign off."}]
        for n, note in enumerate(found_notes, 1):
            items.append({"id": f"imported-note-{n}", "kind": "imported_note", "detail": note,
                          "fingerprint": sha256_json([note, fingerprint])})
        return items

    def _sync_imported(self, ep: EpisodeState) -> None:
        if ep.state == "uploaded":
            return
        now = self._hashes_imported(ep)
        if now is None:
            log.warning("%s: imported video is missing from %s; re-run `vlp import`", ep.id, self.ep_dir(ep.id))
            return
        vsha, fp = now
        if (vsha, fp) != (ep.data["hashes"].get("video"), ep.data["hashes"].get("lesson")):
            log.warning("%s: imported files changed since they were checked; approval and QA are revoked", ep.id)
            ep.import_rendered(vsha, fp, ep.data["imported"].get("source", ""))
            ep.set_review_items(self._imported_items(ep.id, ep.data["imported"].get("notes", []), fp))

    def import_episodes(self, path: Path, *, ep_id: str | None = None,
                        already_uploaded: dict[str | None, str] | None = None) -> list[dict[str, Any]]:
        """Import one episode folder, or every episode subfolder of `path` (sorted). Returns one row per episode.

        Nothing is approved or uploaded here. `already_uploaded` maps an episode id (or None for the
        single folder) to the YouTube video id of a manual upload, which marks it uploaded."""
        found = discover(path, ep_id)
        already_uploaded = already_uploaded or {}
        rows: list[dict[str, Any]] = []
        for f in found:
            vid = already_uploaded.get(f.ep_id) or (already_uploaded.get(None) if len(found) == 1 else None)
            row: dict[str, Any] = {"id": f.ep_id, "folder": str(f.folder), "video": f.video.name,
                                   "title": f.title, "warnings": list(f.warnings)}
            meta = f.metadata()
            problems = limit_errors(f.title, f.description, f.tags)
            row["limit_problems"] = problems
            if self.dry_run:
                row["action"] = "would mark uploaded" if vid else "would import"
                row["thumbnail"] = f.thumbnail.name if f.thumbnail else None
                row["captions"] = f.captions.name if f.captions else None
                rows.append(row)
                continue
            with self.store.open() as st:
                ep = st.episode(f.ep_id)
                if ep.state == "uploaded":
                    row["action"] = f"skipped: already uploaded as {ep.data.get('youtube_video_id')}"
                    rows.append(row)
                    continue
            out = self.ep_dir(f.ep_id)
            out.mkdir(parents=True, exist_ok=True)
            if vid:
                with self.store.open() as st:
                    st.episode(f.ep_id).mark_uploaded_manually(parse_video_id(vid), "import --already-uploaded")
                row["action"] = f"recorded as already uploaded: {parse_video_id(vid)}"
                rows.append(row)
                continue
            for src, dst in ((f.video, out / "final.mp4"), (f.thumbnail, out / f.thumbnail.name if f.thumbnail else None),
                             (f.captions, out / "captions.srt")):
                if src and dst and (not dst.is_file() or sha256_file(src) != sha256_file(dst)):
                    shutil.copy2(src, dst)
            for stale in THUMB_NAMES:  # a thumbnail that was dropped or changed format must not linger
                if (out / stale).is_file() and (not f.thumbnail or stale != f.thumbnail.name):
                    (out / stale).unlink()
            atomic_write_json(out / "metadata.json", meta)
            with self.store.open() as st:
                ep = st.episode(f.ep_id)
                ep.data["imported"] = {**ep.data.get("imported", {}), "source": str(f.folder), "notes": f.notes}
                ep.data["imported"].pop("video_stat", None)
                vsha, fp = self._hashes_imported(ep) or ("", "")
                result = ep.import_rendered(vsha, fp, str(f.folder))
                ep.data["imported"]["notes"] = f.notes
                ep.set_review_items(self._imported_items(f.ep_id, f.notes, fp))
            row.update(action={"new": "imported", "unchanged": "unchanged",
                               "updated": "updated: approval and QA revoked, check again"}[result],
                       video_sha256=vsha)
            rows.append(row)
        return rows

    def mark_uploaded(self, ep_id: str, video: str, by: str = "") -> str:
        vid = parse_video_id(video)
        if self.dry_run:
            return f"DRY RUN: would record {ep_id} as uploaded: https://youtu.be/{vid}"
        with self.store.open() as st:
            st.episode(ep_id).mark_uploaded_manually(vid, by)
        return f"{ep_id}: recorded as uploaded, https://youtu.be/{vid}; the uploader will skip it"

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
    def script(self, ep_id: str, provider: str | None = None, *, offline: bool = False,
               audience: str | None = None, plan_only: bool = False, use_plan: bool = False, create_only: bool = False) -> str:
        path = self.series.lesson_path(ep_id)
        plan_path = path.with_suffix(".slide-plan.md")
        name = provider or self.project.llm()["provider"]
        if name == "exam_prep":
            from vlp.lessons import exam_lesson

            result = exam_lesson.build_exam_lesson(self.series, ep_id)
            return f"{ep_id}: exam-prep lesson ({result.get('step')}) at {path}"
        from vlp.lessons import exam_lesson

        syllabus_ep = exam_lesson.syllabus_subtopic_episode(self.series, ep_id)
        if syllabus_ep is not None and not (plan_only or use_plan):
            # A syllabus sub-topic lesson comes from the teacher-written template, never from an
            # empty manual draft or a model. Existing teacher-written lessons are kept.
            if self.dry_run:
                return f"DRY RUN: would build the syllabus sub-topic lesson {path} from its teacher template"
            if path.is_file():
                try:
                    existing = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    existing = {}
                from vlp.dashboard.lesson_form import is_untouched_draft

                meta = existing.get("meta") if isinstance(existing.get("meta"), dict) else {}
                if meta.get("lesson_mode") != "syllabus_concept" and not is_untouched_draft(existing):
                    return (f"{ep_id}: existing lesson kept ({path}). It was not written by the syllabus "
                            "lesson builder; move it aside to rebuild it from the teacher template.")
            with self.store.open() as st:
                self._frozen(st.episode(ep_id))
            result = exam_lesson.build_syllabus_episode_lesson(
                self.series, ep_id, syllabus_ep, force=path.is_file(),
            )
            missing = result.get("missing_explanations") or []
            if result.get("render_blocked"):
                return (f"{ep_id}: syllabus sub-topic lesson written to {path}, but rendering is blocked. "
                        "MISSING teacher explanation: " + ", ".join(missing)
                        + ". Add it in the teacher template.")
            lesson = self.lesson(ep_id)
            with self.store.open() as st:
                ep = st.episode(ep_id)
                self.sync(ep)
                if ep.state == "planned":
                    ep.advance("scripted", note="syllabus_concept", lesson=lesson.sha256())
            return f"{ep_id}: syllabus sub-topic lesson ({result.get('step')}) at {path}"
        structured = name in ("template", "hybrid")
        model = name in ("hybrid", "codex", "ollama")
        if plan_only and use_plan:
            raise LessonError("choose either --plan-only or --use-plan")
        if name == "manual" and (plan_only or use_plan):
            raise LessonError("automatic slide planning and plan-based scripting require --provider openai or gemini "
                              "or template, hybrid, codex or ollama")
        writer = get_provider(name, self.project.llm())
        if name in ("ollama", "codex") and name not in writer.router.allowed:
            raise LessonError(f"{name}: POLICY_DENIED, external processing is disabled")
        if self.dry_run:
            target = plan_path if plan_only else path
            return f"DRY RUN: would write/validate {target} with provider {name}"
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            research_ref = ep.data.get("research")
        slide_plan = plan_path.read_text(encoding="utf-8") if use_plan and plan_path.is_file() else ""
        if use_plan and not slide_plan.strip():
            raise LessonError(f"no slide plan at {plan_path}; run script --plan-only first")
        if not structured and not research_ref and (not path.is_file() or name != "manual"):
            md = self.research(ep_id, offline=offline or model)
            research_ref = str(md.relative_to(self.project.root)).replace("\\", "/") \
                if md.is_relative_to(self.project.root) else str(md)
        if plan_only or not path.is_file() or name != "manual":
            brief = self._brief(ep_id, research_ref)
            if structured:
                from vlp.figures.figures import proposals, safe_path

                brief["template_path"] = safe_path(self.series.subject_dir, f"templates/{ep_id}.json")
                brief["sources_root"] = self.series.sources_root
                if plan_only:
                    brief["template_figures"] = proposals(path, self.series.sources_root)
            if audience:
                brief["audience"] = audience
            elif use_plan:
                brief.pop("audience")
            if slide_plan:
                brief["slide_plan"] = slide_plan
            watched = [path, plan_path, path.with_suffix(".figures.json")]
            if name == "hybrid" or (create_only and "template_path" in brief):
                watched.append(brief["template_path"])

            def snapshot() -> list[str | None]:
                return [sha256_file(p) if p.is_file() else None for p in watched] if model or create_only else []

            initial = snapshot()
            if create_only:
                from vlp.orchestrator.repairs import inputs, speech_patch

                source_digest = inputs(self, ep_id)
            if plan_only:
                result = writer.generate(PLAN_SPEC, brief)
                markdown = result.get("markdown")
                if not isinstance(markdown, str) or not markdown.strip():
                    raise LessonError(f"{name} returned an empty or invalid slide plan")
                from vlp.figures.figures import save_plan

                if model and not structured:
                    from vlp.figures.figures import plan_ids

                    plan_ids(markdown, required=True)
                if initial != snapshot():
                    raise LessonError("STALE_INPUT: files changed during planning")
                save_plan(path, self.series.sources_root, result)
                atomic_write_text(plan_path, markdown.strip() + "\n")
                return f"{ep_id}: slide plan written to {plan_path}"
            if name == "manual":
                if create_only:
                    brief["create_only"] = True
                writer.write(brief, path)
            else:
                available = visuals.inventory(path, self.series.sources_root)
                brief["verified_figures"] = available
                data = writer.generate(LESSON_SPEC, brief)
                if name == "template":
                    from vlp.sources.syllabus import attach

                    attach(self.series, ep_id, data)
                if (structured or model) and path.is_file():
                    note = self.lesson(ep_id).data.get("youtube", {}).get("sources_note")
                    if note:
                        data["youtube"]["sources_note"] = note
                candidate = Lesson(path, data)
                visuals.validate_generated(candidate, self.series.sources_root, slide_plan, available)
                try:
                    self._validate_script(candidate)
                except LessonError as exc:
                    if not create_only or name != "template" or not speech_patch(candidate, exc):
                        raise
                    self._validate_script(candidate)
                if model:
                    from vlp.script.hybrid import HybridProvider, check_keys

                    if isinstance(writer, HybridProvider):
                        data = writer.router.apply(data)
                        candidate = Lesson(path, data)
                        visuals.validate_generated(candidate, self.series.sources_root, slide_plan, available)
                        self._validate_script(candidate)
                    check_keys(candidate, self.series.sources_root)
                    if initial != snapshot():
                        raise LessonError("STALE_INPUT: files changed during generation")
                if create_only:
                    if path.exists() or initial != snapshot() or inputs(self, ep_id) != source_digest:
                        raise LessonError("STALE_INPUT: template or lesson changed")
                    brief["create_only"] = True
                writer.save_lesson(data, brief, path)
                if create_only:
                    digest = sha256_file(path)
                    if read_json(path) != data or inputs(self, ep_id) != source_digest:
                        raise LessonError("STALE_INPUT: generated lesson changed")
                    atomic_write_json(self.ep_dir(ep_id) / "generated-input.json", {"inputs":source_digest,"lesson":digest})
        lesson = self.lesson(ep_id)
        if (lesson.data.get("meta") or {}).get("status") == "draft":
            return (f"{path} is a draft scaffold. Fill it in (see AGENTS.md, 'Lesson format'), remove "
                    "meta.status, then run `vlp script` again.")
        if name == "manual":
            from vlp.figures.figures import proposals

            proposals(path, self.series.sources_root).validate_against_lesson(lesson)
            self._validate_script(lesson)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self.sync(ep)
            if ep.state == "planned":
                ep.advance("scripted", note=f"provider {name}", lesson=lesson.sha256())
        return f"{ep_id}: scripted ({path})"

    def _validate_script(self, lesson: Lesson) -> None:
        sty = self.style_for(lesson)
        errors = validate(lesson, sty.get("speech_rules", {}), sty["voices"], sty, theme=self.theme(lesson))
        if errors:
            raise LessonError("lesson is invalid:\n- " + "\n- ".join(errors))

    def _brief(self, ep_id: str, research_ref: str | None) -> dict[str, Any]:
        ep = self.series.episode(ep_id)
        text = ""
        excerpts = {}
        if research_ref:
            md = Path(research_ref)
            md = md if md.is_absolute() else self.project.root / md
            text = md.read_text(encoding="utf-8") if md.is_file() else ""
            report = md.with_suffix(".json")
            if report.is_file():
                data = read_json(report)
                if data.get("local"):
                    excerpts = indexed_excerpts(self.series.subject_dir, data["local"], data.get("query", ""))
        theme = resolve_theme(series=self.series.data.get("theme"), style=self.style.get("theme"))
        return {"episode": ep, "language": self.series.language, "theme": theme,
                "audience": ep.get("audience") or self.series.data.get("audience") or "students learning this topic",
                "duration_seconds": {key: self.style["qa"][key] for key in ("duration_min", "duration_max")},
                "header": self.series.data.get("header", {}), "labels": self.series.data.get("labels", {}),
                "sources": self.series.sources_ref, "research_file": research_ref, "research_text": text,
                "local_excerpts": excerpts}

    def _layout_errors(self, lesson: Any, style: dict[str, Any], theme: str) -> list[str]:
        """Draw every slide once in this theme and report any text that does not fit its box."""
        from vlp.render.compositor import Compositor

        compositor = Compositor(lesson, style, theme, self._logo())
        for index in range(len(lesson.slides)):
            slide = compositor.build_slide(index, {"start": 0, "cues": {"ans": 0}, "timers": []})
            compositor.frame(slide, 1)  # also fit the revealed answer option, including its check mark
        errors = []
        for problem in compositor.report.overflow:
            detail = f"{problem['where']} needs {problem['needed']}, available {problem['box']}"
            if problem.get("lines", 0) > problem.get("max_lines", 0):
                detail += f" ({problem['lines']} lines, max {problem['max_lines']})"
            errors.append(f"text overflow in theme {theme}: {detail}")
        return errors

    # ---- review
    def review(self, ep_id: str) -> dict[str, Any]:
        lesson = self.lesson(ep_id)
        style, theme = self.style_for(lesson), self.theme(lesson)
        from vlp.qa.review import _item
        from vlp.sources import source_review

        root = self.series.sources_root
        policy = source_review.mode()
        digest = source_review.fingerprint(source_review.inputs(lesson, root), root)
        result = review(lesson, style, root, theme, self.project.root, series=self.series.data)
        audit = None
        if not result.errors and policy != "off":
            cache = None if self.dry_run else self.project.root / "output" / ".cache" / "ai-enhancer"
            audit = source_review.audit(lesson, root, cache)
            if audit["sources"] != digest:
                raise StateError("Evidence changed during review. Repeat review.")
            if policy == "enforce" and audit["findings"]:
                detail = f"{len(audit['findings'])} source or teaching exceptions. See source-review.json"
                result.items.append(_item("source_review", "source-review", detail,
                                          [digest, lesson.data, audit["findings"]]))
        if (lesson.data.get("meta") or {}).get("syllabus"):
            from vlp.sources.syllabus import current, curriculum

            if not current(self.series, ep_id, lesson, curriculum(self.series)):
                result.errors.append("Syllabus evidence changed. Regenerate the mapped lesson before review.")
        note = publish.source_note(lesson, self.series.data, self.series.sources_root)
        if not result.errors:  # every theme, not only a --theme override
            result.errors.extend(self._layout_errors(lesson, style, theme))
        out = self.ep_dir(ep_id)
        with self.store.open(read_only=self.dry_run) as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("scripted"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp script {ep_id}` first")
            if self.lesson(ep_id).sha256() != lesson.sha256() or (
                source_review.fingerprint(source_review.inputs(lesson, root), root) != digest
            ):
                raise StateError("Lesson or evidence changed during review. Repeat review.")
            ep.set_review_items(result.items)
            if audit is not None and not self.dry_run:
                audit["errors"] = result.errors
                if result.errors:
                    audit["decision"] = "blocked"
                atomic_write_json(out / "source-review.json", audit)
                history = out / "review-history"
                history.mkdir(exist_ok=True)
                atomic_write_json(history / f"{sha256_json(audit)}.json", audit)
            if not result.errors and not self.dry_run:
                ep.data["hashes"].update(source_review=digest, review_mode=policy)
                if ep.state == "approved" and ep.open_review_items():
                    ep.rollback("reviewed", "new unresolved review items")
            if not self.dry_run:
                lines = [f"# Review: {ep_id}", ""]
                lines += ["## Errors (fix the lesson)", *(f"- {e}" for e in result.errors or ["none"]), ""]
                if audit:
                    lines += [f"## Source checks ({policy})", f"{len(audit['findings'])} exceptions in source-review.json", ""]
                if note:
                    lines += ["## Source note", note, ""]
                if result.warnings:
                    lines += ["## Advisory warnings", *(f"- {w}" for w in result.warnings), ""]
                lines += ["## Verified against official keys", *(f"- {v}" for v in result.verified or ["none"]), ""]
                todo = [f"- [{'x' if i.get('signed_off') else ' '}] {i['id']} ({i['kind']}): {i['detail']}"
                        for i in ep.data["needs_review"]]
                lines += ["## Needs human review (sign off with `vlp signoff`)", *(todo or ["- none"])]
                atomic_write_text(out / "review.md", "\n".join(lines) + "\n")
                atomic_write_text(out / "script.md", publish.script_md(
                    lesson.data, None, [lesson.items(s) for s in lesson.slides], ep.data["needs_review"]))
                if result.errors and ep.at_least("reviewed"):
                    # a failed review invalidates everything downstream: no render, QA, approval or upload until it passes
                    ep.rollback("scripted", "automated review found errors")
                if not result.errors and ep.state == "scripted":
                    ep.advance("reviewed", note="automated review passed", review=sha256_json(result.items))
            return {"errors": result.errors, "warnings": result.warnings, "verified": result.verified,
                    "needs_review": ep.data["needs_review"], "sources_note": note,
                    "state": ep.state}

    # ---- render (chunked: one cached MP4 per slide, stitched into final.mp4)
    def _logo(self) -> Path | None:
        logo = self.series.data.get("logo")
        path = (self.project.root / logo) if logo and not Path(logo).is_absolute() else (Path(logo) if logo else None)
        if path and not path.is_file():
            log.warning("logo %s not found; rendering without it", path)
            return None
        return path

    def _plan(self, ep_id: str) -> dict[str, Any]:
        """Everything render, `chunks list` and the edit commands need to know, without touching TTS or ffmpeg."""
        lesson = self.lesson(ep_id)
        style = self.style_for(lesson)
        theme = self.theme(lesson)
        cdir = self.ep_dir(ep_id) / "chunks"
        infos = chunks.derive(lesson.slides)
        customs = chunks.load_custom(cdir)
        provenance = self._tts_provenance(style, self._voice_override)
        ctx = chunks.hash_context(lesson.data, style, theme, self._logo(), self._voice_override)
        ctx["tts_provenance"] = provenance
        hashes = []
        line_boxes = {}
        evidence_layouts = {}
        for k, info in enumerate(infos):
            if info.id in customs:
                hashes.append(chunks.custom_hash(customs[info.id]["sha256"], ctx))
            else:
                slide_ctx = {**ctx, "figure": lesson.figure_digest(info.slide)} if "figure" in info.slide else ctx
                if info.slide.get("figure_layout") == "evidence":
                    from vlp.figures import figure_quality

                    evidence_layouts[info.id] = sha256_json([3, figure_quality.evidence(lesson, info.slide)])
                    slide_ctx = {**slide_ctx, "evidence_layout": evidence_layouts[info.id]}
                # The slide already covers mark definitions. Only resolved geometry lives outside it.
                marks = resolve_marks(lesson, info.slide)
                if marks and any("line" in mark for mark in info.slide["figure_marks"]):
                    boxes = [mark.box for mark in marks]
                    slide_ctx = {**slide_ctx, "figure_boxes": boxes}
                    line_boxes[info.id] = boxes
                hashes.append(chunks.chunk_hash(info, slide_ctx, k == 0, k == len(infos) - 1))
        key = sha256_json([lesson.sha256(), style, theme, provenance, __version__, chunks.LAYOUT_REVISION,
                           {i: c["sha256"] for i, c in customs.items()}])
        generated = publish.generated_note(lesson, self.series.data, self.series.sources_root)
        if generated:
            key = sha256_json([key, generated])
        if line_boxes:
            key = sha256_json([key, line_boxes])
        if evidence_layouts:
            key = sha256_json([key, evidence_layouts])
        return {"lesson": lesson, "style": style, "theme": theme, "cdir": cdir, "infos": infos, "customs": customs,
                "hashes": hashes, "key": key, "manifest": chunks.load_manifest(cdir)}

    @staticmethod
    def _record(manifest: dict[str, Any], info: chunks.ChunkInfo, h: str) -> dict[str, Any] | None:
        """The manifest record that matches this chunk: same hash (wherever it moved to), else same id."""
        recs = manifest.get("chunks", [])
        return next((r for r in recs if r["hash"] == h), None) or next((r for r in recs if r["id"] == info.id), None)

    def render(self, ep_id: str, *, force: bool = False, chunk: list[str] | None = None,
               no_stitch: bool = False) -> dict[str, Any]:
        """Incremental render. Chunks whose hash is unchanged and whose MP4 exists are reused; `force` redoes all of
        them, `chunk` redoes just the named ones (and, when stitching, any that are out of date)."""
        import time

        import numpy as np

        from vlp.audio.audio import build_timeline, produce_audio
        from vlp.audio.tts import SR, TTS, read_wav, write_wav
        from vlp.figures.image_mapping import check_current
        from vlp.render.compositor import Compositor
        from vlp.render.text import FontBook, RenderReport
        from vlp.render.thumbnail import render_thumbnail

        t_start = time.monotonic()
        plan = self._plan(ep_id)
        from vlp.lessons.exam_lesson import render_block_reason

        blocked = render_block_reason(plan["lesson"].data)
        if blocked:
            raise LessonError(f"{ep_id}: {blocked}")
        check_current(self.series, ep_id, plan["lesson"])
        lesson, style, theme, cdir = plan["lesson"], plan["style"], plan["theme"], plan["cdir"]
        infos, customs, hashes, manifest = plan["infos"], plan["customs"], plan["hashes"], plan["manifest"]
        provenance = self._tts_provenance(style, self._voice_override)
        picked = {chunks.resolve(s, infos).index for s in chunk or []}
        out = self.ep_dir(ep_id)
        work = out / "work"
        render_key = plan["key"]
        with self.store.open(read_only=self.dry_run) as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("reviewed"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp review {ep_id}` first")
            video = out / "final.mp4"
            if (not force and not picked and not no_stitch and ep.data["hashes"].get("render") == render_key
                    and video.is_file() and ep.data["hashes"].get("video") == sha256_file(video)):
                return {"skipped": True, "video": str(video)}
        if self.dry_run:
            return {"dry_run": f"would render {len(lesson.slides)} chunks with theme {theme} to {out}"}
        for stray in sorted(set(customs) - {i.id for i in infos}):
            log.warning("%s: replacement clip '%s' matches no slide id any more (kept in %s); give the slide that id "
                        "or run `vlp chunks restore`", ep_id, stray, chunks.custom_dir(cdir))
        fps = int(style["video"]["fps"])
        tts = TTS(self.project.output_dir / ".cache" / "tts", self._voice_override)
        clips = {k: (customs[i.id]["frames"], read_wav(chunks.custom_dir(cdir) / f"{i.id}.wav"))
                 for k, i in enumerate(infos) if i.id in customs}
        from vlp.qa.timeline_qa_adapter import build_lesson_cues_summary
        timeline, voice = build_timeline(lesson, style, tts, clips)
        atomic_write_json(work / "timeline.json", timeline)
        cues_summary = build_lesson_cues_summary(lesson, timeline, style, theme)
        atomic_write_json(work / "timeline_cues.json", cues_summary)
        scene_cues_by_id = {sc["slide_id"]: sc for sc in cues_summary["scenes"]}
        cdir.mkdir(parents=True, exist_ok=True)
        logo = self._logo()
        from concurrent.futures import ThreadPoolExecutor

        from vlp.visuals.render_profile import detect_render_profile

        profile = detect_render_profile(style.get("video"))
        effective_style = {**style, "video": {**style["video"], "preset": profile.preset}}
        global _profile_logged
        emit_profile = log.debug if _profile_logged else log.info
        _profile_logged = True
        emit_profile(
            "%s: render profile cpu=%d ram=%s/%s GB preset=%s workers=%d (%s) hw=%s",
            ep_id,
            profile.cpu_count,
            profile.available_ram_gb,
            profile.total_ram_gb,
            profile.preset,
            profile.max_workers,
            profile.reason,
            ",".join(profile.hw_encoders) or "none",
        )
        ticks = None
        if any(i.id not in customs for i in infos):
            from vlp.audio.audio import tick_sounds

            ticks = tick_sounds(timeline, len(voice))
        records_by_idx: dict[int, dict[str, Any]] = {}
        reused: list[str] = []
        skipped: list[str] = []
        dirty_jobs: list[tuple[int, chunks.ChunkInfo, dict[str, Any], float, int, str, Path, str]] = []
        for k, info in enumerate(infos):
            ts = timeline["slides"][k]
            t0 = 0.0 if k == 0 else ts["start"]
            frames = round((ts["end"] - t0) * fps)
            name = chunks.file_name(info, len(infos))
            path = cdir / name
            h = hashes[k]
            old = self._record(manifest, info, h)
            fresh = old is not None and old["hash"] == h and old.get("frames") == frames
            if fresh and old is not None and not path.is_file() and (cdir / old["file"]).is_file():
                chunks.copy_atomic(cdir / old["file"], path)  # the chunk moved (slides reordered or renamed)
            cached = fresh and path.is_file() and old is not None
            want = (info.index in picked) if picked else force
            if not want and not cached and picked and no_stitch:
                skipped.append(info.id)  # previewing other chunks only: leave this one dirty
                if old is not None:
                    records_by_idx[k] = old
                continue
            if cached and not want and old is not None:
                reused.append(info.id)
                records_by_idx[k] = {**old, "index": info.index, "file": name, "start": round(t0, 4),
                                     "end": round(ts["end"], 4), "duration": round(ts["end"] - t0, 4),
                                     "title": info.title}
                continue
            dirty_jobs.append((k, info, ts, t0, frames, name, path, h))

        def _render_one(
            job: tuple[int, chunks.ChunkInfo, dict[str, Any], float, int, str, Path, str],
            shared_comp: Compositor | None = None,
        ) -> tuple[int, str, dict[str, Any]]:
            k, info, ts, t0, frames, name, path, h = job
            log.info("%s: chunk %s (%d/%d) ...", ep_id, info.id, info.index, len(infos))
            report = RenderReport()
            used_engine = "pillow_ffmpeg"
            engine_fb = ""
            if info.id in customs:
                chunks.copy_atomic(chunks.custom_dir(cdir) / f"{info.id}.mp4", path)
            else:
                assert ticks is not None
                a, b = int(t0 * SR), int(ts["end"] * SR)
                local = {"start": round(ts["start"] - t0, 4), "end": round(ts["end"] - t0, 4),
                         "cues": {c: round(v - t0, 4) for c, v in ts["cues"].items()},
                         "timers": [(round(x - t0, 4), round(y - t0, 4)) for x, y in ts["timers"]],
                         "segs": [chunks.local_segment(g, t0) for g in ts.get("segs", [])]}
                wav = work / f"chunk-{k:02d}-audio.wav"
                work.mkdir(parents=True, exist_ok=True)
                write_wav(wav, np.pad((voice[a:b] + ticks[a:b]), (0, max(0, frames * SR // fps - (b - a))))[:frames * SR // fps])
                from vlp.visuals.visual_engine import ENGINE_PILLOW, try_render_optional_chunk

                slide_data = lesson.slides[info.index - 1]
                meta_block = lesson.data.get("meta") if isinstance(lesson.data.get("meta"), dict) else {}
                used_engine, engine_fb = try_render_optional_chunk(
                    slide_data,
                    meta=meta_block or {},
                    frames=frames,
                    fps=fps,
                    wav_path=wav,
                    out_path=path,
                    work_dir=work / f"chunk-{k:02d}-opt",
                    language=str(lesson.data.get("language") or "mr"),
                    width=int(effective_style["video"]["width"]),
                    height=int(effective_style["video"]["height"]),
                )
                if used_engine == ENGINE_PILLOW:
                    if engine_fb:
                        log.warning("%s: chunk %s %s", ep_id, info.id, engine_fb)
                    comp = shared_comp if shared_comp is not None else Compositor(
                        lesson, effective_style, theme, logo, report
                    )
                    comp.report = report
                    comp.render_chunk(
                        info.index - 1, local, frames, wav, path, work / f"chunk-{k:02d}-frames"
                    )
                else:
                    log.info("%s: chunk %s rendered with %s", ep_id, info.id, used_engine)
                wav.unlink(missing_ok=True)
            enc = chunks.probe_enc(path)
            if enc["frames"] not in (None, frames):
                raise StateError(f"{ep_id}: chunk {info.id} has {enc['frames']} frames, expected {frames}")
            rec = {"index": info.index, "id": info.id, "kind": info.kind, "title": info.title, "file": name,
                   "hash": h, "start": round(t0, 4), "end": round(ts["end"], 4),
                   "duration": round(ts["end"] - t0, 4), "frames": frames, "custom": info.id in customs,
                   "render_engine": "custom" if info.id in customs else used_engine,
                   "engine_fallback_reason": "" if info.id in customs else engine_fb,
                   "enc": enc, "layout": report.to_json(),
                   "cue_count": int(scene_cues_by_id.get(info.id, {}).get("cue_count", 0)),
                   "cue_kinds": list(scene_cues_by_id.get(info.id, {}).get("cue_kinds", [])),
                   "rendered_at": now_iso()}
            return k, info.id, rec

        rendered_by_idx: dict[int, str] = {}
        worker_count = min(profile.max_workers, len(dirty_jobs))
        if worker_count > 1:
            with ThreadPoolExecutor(max_workers=worker_count) as pool:
                for k, cid, rec in pool.map(_render_one, dirty_jobs):
                    rendered_by_idx[k] = cid
                    records_by_idx[k] = rec
        elif dirty_jobs:
            shared_comp = Compositor(lesson, effective_style, theme, logo)
            for job in dirty_jobs:
                k, cid, rec = _render_one(job, shared_comp=shared_comp)
                rendered_by_idx[k] = cid
                records_by_idx[k] = rec
        rendered = [rendered_by_idx[k] for k in sorted(rendered_by_idx)]
        records = [records_by_idx[k] for k in sorted(records_by_idx)]
        manifest.update({"episode": ep_id, "fps": fps, "width": int(style["video"]["width"]),
                         "height": int(style["video"]["height"]), "total": round(timeline["total"], 4),
                         "theme": theme, "chunks": records, "version_vlp": __version__,
                         "v2_cues": {"schema_version": cues_summary["schema_version"],
                                     "valid": cues_summary["valid"],
                                     "total_cues": cues_summary["total_cues"]}, **provenance})
        gone = chunks.prune(cdir, {r["file"] for r in records})
        result: dict[str, Any] = {"chunks": len(infos), "rendered": rendered, "reused": reused, "skipped_dirty": skipped,
                                  "removed": gone, "stitched": False}
        if no_stitch:
            chunks.save_manifest(cdir, manifest)
            result.update(seconds=round(time.monotonic() - t_start, 1),
                          note="chunks only: final.mp4 was not rebuilt (run `vlp render` to stitch it)")
            return result
        stats = produce_audio(timeline, voice, style, work)
        sigs = {json.dumps(chunks.signature(r["enc"]), sort_keys=True) for r in records}
        video_path = out / "final.mp4"
        names = [r["file"] for r in records]
        copy = len(sigs) == 1
        chunks.stitch(cdir, names, work / "final.wav", video_path, timeline["total"], style["video"], copy)
        if copy and abs(chunks.media_duration(video_path) - timeline["total"]) > 0.25:
            log.warning("%s: stream-copy stitch has the wrong length; re-encoding instead", ep_id)
            copy = False
            chunks.stitch(cdir, names, work / "final.wav", video_path, timeline["total"], style["video"], False)
        if not copy:
            log.warning("%s: chunks differ in encoding (%d variants); final.mp4 was re-encoded, not stream-copied",
                        ep_id, len(sigs))
        thumb_report = RenderReport()
        thumb = render_thumbnail(lesson.data, style, theme, out / "thumbnail.png", logo, thumb_report)
        layout = chunks.merge_layout([r["layout"] for r in records] + [thumb_report.to_json()])
        stills, labels = [], []
        for i, (s, t) in enumerate(zip(lesson.slides, timeline["slides"], strict=True), 1):
            pts = [(t["start"] + t["end"]) / 2]
            if s["kind"] in ("mcq", "practice") and t["timers"]:
                pts = [t["timers"][0][0] + 2.0, t["end"] - 0.6]
            for p in pts:
                stills.append(chunks.extract_frame(video_path, min(p, timeline["total"] - 0.1)))
                labels.append(f"{i}. {s['kind']} @ {publish.ts(p)}")
        qa.contact_sheet(stills, labels, out / "contact-sheet.png", FontBook(style, theme, RenderReport()))
        publish.write_captions(timeline, out / "captions.srt")
        try:
            channel_yt = self.project.channel()["youtube"]
        except ConfigError:
            channel_yt = None
        meta = publish.metadata(lesson, timeline, self.series.data, channel_yt, sources_root=self.series.sources_root)
        meta.update({
            "thumbnail": thumb.name, "captions": "captions.srt", "audio_mix": stats, **provenance,
        })
        atomic_write_json(out / "metadata.json", meta)
        atomic_write_json(work / "layout.json", layout)
        atomic_write_text(out / "script.md", publish.script_md(lesson.data, timeline,
                                                                 [lesson.items(s) for s in lesson.slides]))
        vsha = sha256_file(video_path)
        manifest["stitched"] = {
            "at": now_iso(), "render_key": render_key, "video_sha256": vsha, "stream_copy": copy,
            "theme": theme, "chunk_hashes": [r["hash"] for r in records], **provenance,
        }
        chunks.save_manifest(cdir, manifest)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            if ep.at_least("rendered"):  # any new final.mp4 needs fresh QA and a fresh approval
                ep.rollback("reviewed", "re-stitched")
            ep.data["render_provenance"] = provenance
            ep.advance("rendered", note=f"{timeline['total']:.1f}s", render=render_key, video=vsha)
        result.update(video=str(video_path), duration=round(timeline["total"], 1), stitched=True, stream_copy=copy,
                      seconds=round(time.monotonic() - t_start, 1), layout=layout, audio_mix=stats)
        return result

    # ---- chunks (list / export / apply / replace / restore)
    def chunks_list(self, ep_id: str) -> list[dict[str, Any]]:
        """One row per slide: status is cached (up-to-date MP4), dirty (needs render) or custom (replacement clip)."""
        plan = self._plan(ep_id)
        rows = []
        for info, h in zip(plan["infos"], plan["hashes"], strict=True):
            rec = self._record(plan["manifest"], info, h)
            path = plan["cdir"] / (rec["file"] if rec else chunks.file_name(info, len(plan["infos"])))
            ok = bool(rec and rec["hash"] == h and path.is_file())
            status = ("custom" if info.id in plan["customs"] else "cached") if ok else "dirty"
            if info.id in plan["customs"] and not ok:
                status = "dirty"
            rows.append({"index": info.index, "id": info.id, "kind": info.kind, "title": info.title, "status": status,
                         "custom": info.id in plan["customs"], "path": str(path), "stale": bool(rec) and not ok,
                         "start": rec["start"] if rec else None, "end": rec["end"] if rec else None,
                         "duration": rec["duration"] if rec else None})
        return rows

    def chunks_summary(self, ep_id: str) -> str:
        plan = self._plan(ep_id)
        rows = self.chunks_list(ep_id)
        dirty = [r["id"] for r in rows if r["status"] == "dirty"]
        stitched = plan["manifest"].get("stitched")
        video = self.ep_dir(ep_id) / "final.mp4"
        if not video.is_file() or not stitched:
            final = "final.mp4: not built yet"
        elif dirty or stitched["render_key"] != plan["key"]:
            final = "final.mp4: OUT OF DATE (run `vlp render`)"
        else:
            final = "final.mp4: up to date"
        return f"{len(rows)} chunk(s), {len(dirty)} dirty. {final}"

    def chunks_export(self, ep_id: str, select: list[str] | None, out: Path | None) -> list[Path]:
        lesson = self.lesson(ep_id)
        infos = chunks.derive(lesson.slides)
        picked = [chunks.resolve(s, infos) for s in select] if select else infos
        dest = out or self.ep_dir(ep_id) / "chunks" / "json"
        if self.dry_run:
            return [dest / f"{i.index:02d}_{i.id}.json" for i in picked]
        dest.mkdir(parents=True, exist_ok=True)
        paths = []
        for info in picked:
            path = dest / f"{info.index:02d}_{info.id}.json"
            atomic_write_json(path, chunks.export_doc(ep_id, info))
            paths.append(path)
        return paths

    def chunks_apply(self, ep_id: str, files: list[Path], *, select: str | None = None, render: bool = True,
                     stitch: bool = True, force: bool = False, guard: Callable[[], None] | None = None) -> dict[str, Any]:
        """Check edited chunk file(s), write them into the lesson JSON atomically, review, then render only what
        changed. Nothing is written if any file fails validation or the review finds errors."""
        path = self.series.lesson_path(ep_id)
        lesson = self.lesson(ep_id)
        with self.store.open(read_only=self.dry_run) as st:
            self._frozen(st.episode(ep_id))
        slides = list(lesson.slides)
        infos = chunks.derive(slides)
        done: dict[int, dict[str, Any]] = {}
        for f in files:
            doc = chunks.read_doc(Path(f))
            if doc.get("episode") not in (None, ep_id):
                raise chunks.ChunkError(f"{f}: this chunk is from episode '{doc['episode']}', not {ep_id}")
            wanted = select or (doc.get("id") if any(i.id == doc.get("id") for i in infos) else doc.get("index"))
            if wanted is None:
                raise chunks.ChunkError(f"{f}: no chunk id or index; use `vlp chunks update <ep> <id> --from-file ...`")
            info = chunks.resolve(str(wanted), infos)
            if info.index in done:
                raise chunks.ChunkError(f"chunk {info.id} given twice")
            base = doc.get("base_sha256")
            if base and base != sha256_json(info.slide) and not force:
                raise chunks.ChunkError(f"{f}: chunk {info.id} changed in the lesson after you exported it. Export it "
                                        "again, or use --force to overwrite it")
            new = dict(doc["slide"])
            if new.get("id") == info.id and "id" not in info.slide:
                new.pop("id")  # the derived id is not pinned into the lesson
            elif "id" in info.slide and "id" not in new:
                new["id"] = info.slide["id"]
            done[info.index] = new
        data = json.loads(json.dumps(lesson.data))
        for n, new in done.items():
            data["slides"][n - 1] = new
        candidate = Lesson(path, data)
        style = self.style_for(candidate)
        checked = review(candidate, style, self.series.sources_root, self.theme(candidate), self.project.root)
        if checked.errors:
            raise chunks.ChunkError("the edited chunk(s) were not applied; fix these first:\n  - "
                                    + "\n  - ".join(checked.errors))
        new_infos = chunks.derive(data["slides"])
        changed = [new_infos[n - 1].id for n, new in done.items() if new != slides[n - 1]]
        if not changed:
            return {"changed": [], "note": "no difference from the lesson; nothing written"}
        if self.dry_run:
            return {"dry_run": f"would update chunk(s) {changed} in {path}"}
        with self.store.open() as st:
            current = st.episode(ep_id)
            self._frozen(current)
            if guard:
                if current.at_least("approved") or current.imported or current.data.get("upload"):
                    raise StateError("protected episode")
                guard()
            if read_json(path) != lesson.data:
                raise chunks.ChunkError("lesson changed during apply, export it again")
            atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        out: dict[str, Any] = {"changed": changed, "lesson": str(path)}
        res = self.review(ep_id)  # the lesson changed: back to scripted, then the automated review again
        out["state"] = res["state"]
        if res["errors"]:
            out["errors"] = res["errors"]
            return out
        if render:
            out["render"] = self.render(ep_id, chunk=None if stitch else changed, no_stitch=not stitch)
            with self.store.open() as st:
                out["state"] = st.episode(ep_id).state
        else:
            out["note"] = "lesson updated; run `vlp render` to re-render the changed chunk(s) and stitch final.mp4"
        return out

    def _need_chunk(self, ep_id: str, select: str) -> tuple[Path, chunks.ChunkInfo]:
        lesson = self.lesson(ep_id)
        info = chunks.resolve(select, chunks.derive(lesson.slides))
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("reviewed"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp review {ep_id}` first")
        return self.ep_dir(ep_id) / "chunks", info

    def chunks_replace(self, ep_id: str, select: str, clip: Path, *, stitch: bool = True) -> dict[str, Any]:
        cdir, info = self._need_chunk(ep_id, select)
        if self.dry_run:
            return {"dry_run": f"would replace chunk {info.id} with {clip}"}
        video = self.style_for(self.lesson(ep_id))["video"]
        rec = chunks.normalise_clip(Path(clip), info.id, cdir, video)
        if "id" not in info.slide:
            log.warning("%s: the replacement is stored under the derived id '%s'; add \"id\": \"%s\" to that slide in "
                        "the lesson if you may edit its heading, or the clip stops matching", ep_id, info.id, info.id)
        res = self.render(ep_id, chunk=None if stitch else [info.id], no_stitch=not stitch)
        return {"replaced": info.id, "frames": rec["frames"], "seconds": rec["duration"], "render": res}

    def chunks_restore(self, ep_id: str, select: str, *, stitch: bool = True) -> dict[str, Any]:
        cdir, info = self._need_chunk(ep_id, select)
        if self.dry_run:
            return {"dry_run": f"would restore the generated slide for chunk {info.id}"}
        if not chunks.drop_custom(cdir, info.id):
            raise chunks.ChunkError(f"chunk {info.id} is not a replaced chunk; nothing to restore")
        res = self.render(ep_id, chunk=None if stitch else [info.id], no_stitch=not stitch)
        return {"restored": info.id, "render": res}

    # ---- qa
    def qa(self, ep_id: str) -> dict[str, Any]:
        out = self.ep_dir(ep_id)
        with self.store.open(read_only=self.dry_run) as st:
            ep = st.episode(ep_id)
            self._frozen(ep)
            self.sync(ep)
            if not ep.at_least("rendered"):
                raise StateError(f"{ep_id} is '{ep.state}'; run `vlp render {ep_id}` first")
            imported = ep.imported
        bundle = self.bundle_sha256(ep_id)
        meta = read_json(out / "metadata.json")
        if imported:
            result = qa.gate_imported(out, meta, self.style)
        else:
            lesson = self.lesson(ep_id)
            layout = read_json(out / "work" / "layout.json")
            thumb = out / meta.get("thumbnail", "thumbnail.png")
            result = qa.gate(out, lesson, meta, layout, meta.get("audio_mix", {}), self.style_for(lesson), thumb,
                             theme=self.theme(lesson), sources_root=self.series.sources_root)
        if self.dry_run:
            return result
        if not imported:
            from vlp.qa.semantic_artifacts import write_semantic_artifacts

            lesson_for_artifacts = {**lesson.data, "theme": self.theme(lesson)}
            written = write_semantic_artifacts(out, lesson_for_artifacts)
            result["_semantic_artifacts"] = sorted(written.keys())
        atomic_write_json(out / "qa.json", result)
        with self.store.open() as st:
            ep = st.episode(ep_id)
            video_hash = sha256_file(out / "final.mp4")
            if ep.data["hashes"].get("video") != video_hash:
                raise StateError(f"{ep_id}: final.mp4 changed since render; run `vlp render {ep_id}` again")
            if bundle != self.bundle_sha256(ep_id):
                raise StateError(f"{ep_id}: metadata.json, thumbnail or captions changed while QA ran; "
                                 f"run `vlp qa {ep_id}` again")
            if result["_pass"] and ep.state == "rendered":
                ep.advance("qa_passed", note="qa gate passed", qa=sha256_json(result), bundle=bundle)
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
        video = self.ep_dir(ep_id) / "final.mp4"
        with self.store.open() as st:
            ep = st.episode(ep_id)
            self.sync(ep)
            if ep.state != "qa_passed" or not video.is_file():
                raise StateError(f"{ep_id} is '{ep.state}'; only a qa_passed episode can be approved")
            if ep.imported:  # the approved "lesson" is the title, description, tags, thumbnail and captions
                _vsha, content = self._hashes_imported(ep) or ("", "")
                ep.approve(by, sha256_file(video), content, self.bundle_sha256(ep_id))
            else:
                provenance = self._recorded_tts_provenance(ep_id)
                if provenance is None:
                    raise StateError(f"{ep_id}: render voice provenance is unavailable; re-render before approval")
                if provenance["preview_only"]:
                    raise StateError(f"{ep_id}: silent preview is preview-only and cannot be approved")
                ep.approve(by, sha256_file(video), self.lesson(ep_id).sha256(), self.bundle_sha256(ep_id))

    def status(self) -> list[dict[str, Any]]:
        rows = []
        with self.store.open() as st:
            known = {ep["id"]: ep for ep in self.series.data["episodes"]}
            for ep_id in [*known, *(e.id for e in st.all() if e.id not in known)]:
                e = st.episode(ep_id)
                self.sync(e)
                topic = known.get(ep_id, {}).get("topic", "")
                if e.imported:
                    topic = f"[imported] {read_json(self.ep_dir(ep_id) / 'metadata.json')['title']}" \
                        if (self.ep_dir(ep_id) / "metadata.json").is_file() else "[imported]"
                elif e.data.get("manual_upload"):
                    topic = topic or "[uploaded by hand]"
                rows.append({"id": ep_id, "topic": topic, "state": e.state,
                             "open_review": len(e.open_review_items()),
                             "video_id": e.data.get("youtube_video_id")})
        return rows

    # ---- upload
    def upload(self, ep_ids: list[str] | None, *, limit: int | None, privacy: str | None, allow_public: bool,
               client: Any = None, media: Any = None) -> list[str]:
        from vlp.delivery.upload import Quota, Uploader, build_client, dry_run_report

        channel = self.project.channel()
        yt = channel["youtube"]
        privacy = privacy or yt["default_privacy"]
        if privacy == "public" and not (allow_public and yt.get("allow_public")):
            raise StateError("public upload needs allow_public: true in config/channel.yaml AND --allow-public")
        with self.store.open(read_only=self.dry_run) as st:
            order = ep_ids or self.episode_ids_locked(st)
            for e in order:
                self.sync(st.episode(e))
            # a dry run may preview QA-passed episodes so reviewers can see the payload before approving; a real
            # upload never goes past `approved`
            ok_states = ("approved", "qa_passed") if self.dry_run else ("approved",)
            candidates = [e for e in order if st.episode(e).state in ok_states]
            skipped = [e for e in (ep_ids or []) if st.episode(e).state not in ok_states]
            states = {e: st.episode(e).state for e in candidates}
            imported = {e: st.episode(e).imported for e in candidates}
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
                meta = self._prepared_metadata(e)
                files = self._files(e, meta)
                up = Uploader(None, channel, lambda: None, Quota(self.project.output_dir / ".quota.json", channel["quota"]))
                status = states[e] if states[e] == "approved" else \
                    f"{states[e]} (NOT YET APPROVED - run `vlp approve {e} --by NAME` before a real upload)"
                provenance = None if imported[e] else self._recorded_tts_provenance(e)
                if not imported[e] and (provenance is None or provenance["preview_only"]):
                    status += " (PREVIEW ONLY OR VOICE PROVENANCE UNAVAILABLE - not uploadable)"
                print(dry_run_report(meta, up.body(meta, privacy, "vlp-<hash>"), files, playlist.get("title"), status))
            return done
        client = client or build_client(channel)
        quota = Quota(self.project.output_dir / ".quota.json", channel["quota"])
        for e in candidates:
            with self.store.open() as st:
                ep = st.episode(e)
                meta = self._prepared_metadata(e)
                if not ep.imported:
                    provenance = self._recorded_tts_provenance(e)
                    if provenance is None or provenance["preview_only"]:
                        raise StateError(
                            f"{e}: render is preview-only or voice provenance is unavailable; re-render before upload"
                        )
                files = self._files(e, meta)
                uploader = Uploader(client, channel, st.save, quota, media) if media else \
                    Uploader(client, channel, st.save, quota)
                vid = uploader.upload(ep, files, meta, sha256_file(files["video"]), privacy, playlist.get("title"),
                                      playlist.get("id"), bundle_sha256=self.bundle_sha256(e))
                log.info("%s uploaded: https://youtu.be/%s (%s)", e, vid, privacy)
                done.append(vid)
        return done

    def episode_ids_locked(self, st: StateStore) -> list[str]:
        ids = [e["id"] for e in self.series.data["episodes"]]
        return ids + [e.id for e in st.all() if e.id not in ids]

    def _prepared_metadata(self, ep_id: str) -> dict[str, Any]:
        """Preview and actual delivery consume the exact same QA-fingerprinted bytes."""
        return read_json(self.ep_dir(ep_id) / "metadata.json")

    def _files(self, ep_id: str, meta: dict[str, Any]) -> dict[str, Path]:
        out = self.ep_dir(ep_id)
        files = {"video": out / "final.mp4"}
        for key, default in (("thumbnail", "thumbnail.png"), ("captions", "captions.srt")):
            path = out / (meta.get(key) or default)
            if meta.get(key, default) and path.is_file():
                files[key] = path
        return files

    def abandon_upload(self, ep_id: str) -> dict[str, Any]:
        with self.store.open() as st:
            ep = st.episode(ep_id)
            old = ep.data.pop("upload", {})
            ep.data.setdefault("abandoned_uploads", []).append(old)
            return old


def dump(obj: Any, *, ensure_ascii: bool = False) -> str:
    return json.dumps(obj, ensure_ascii=ensure_ascii, indent=1)
