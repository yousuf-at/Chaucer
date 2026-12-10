"""Job orchestration: sources → outline → draft → review → images → assemble."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import llm, prompts, sources as src, templates_lib, video as vid
from .config import JOBS_DIR, load_settings

_locks: dict[str, threading.RLock] = {}
_cancel: set[str] = set()


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ store

def job_dir(job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", job_id):
        raise ValueError("bad job id")
    return JOBS_DIR / job_id


def _lock(job_id: str) -> threading.RLock:
    return _locks.setdefault(job_id, threading.RLock())


def load_job(job_id: str) -> dict:
    return json.loads((job_dir(job_id) / "job.json").read_text(encoding="utf-8"))


def save_job(job: dict) -> None:
    d = job_dir(job["id"])
    with _lock(job["id"]):
        tmp = d / "job.json.tmp"
        tmp.write_text(json.dumps(job, indent=2, default=str), encoding="utf-8")
        os.replace(tmp, d / "job.json")


def list_jobs() -> list[dict]:
    out = []
    for d in JOBS_DIR.iterdir():
        f = d / "job.json"
        if f.exists():
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            out.append({"id": j["id"], "title": (j.get("meta") or {}).get("title") or j.get("brief", "")[:80],
                        "template": j.get("template_name"), "status": j["status"],
                        "stage": j.get("stage"), "created": j["created"]})
    return sorted(out, key=lambda j: j["created"], reverse=True)


def delete_job(job_id: str) -> None:
    _cancel.add(job_id)
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


def create_job(template_id: str, brief: str, source_urls: list[str], video_urls: list[str],
               uploaded: list[tuple[str, Path]], options: dict) -> dict:
    t = templates_lib.get_template(template_id)
    job_id = uuid.uuid4().hex[:12]
    d = job_dir(job_id)
    (d / "uploads").mkdir(parents=True)
    (d / "images").mkdir()
    files = []
    for name, tmp_path in uploaded:
        safe = re.sub(r"[^\w.\- ]", "_", name)[:120] or "file"
        dest = d / "uploads" / safe
        shutil.move(str(tmp_path), dest)
        files.append({"name": name, "path": str(dest)})
    job = {
        "id": job_id, "created": time.time(), "status": "queued", "stage": "queued",
        "template_id": template_id, "template_name": t["name"],
        "brief": brief.strip(),
        "source_urls": [u.strip() for u in source_urls if u.strip()],
        "video_urls": [u.strip() for u in video_urls if u.strip()],
        "files": files,
        "options": {"use_transcripts_as_sources": True, "self_review": True, "language": "en", **options},
        "sources": [], "videos": [], "outline": None, "draft": "", "review_issues": [],
        "images": {}, "meta": {}, "log": [], "error": "",
    }
    save_job(job)
    return job


# ------------------------------------------------------------------ runner

class Run:
    def __init__(self, job_id: str):
        self.job = load_job(job_id)
        self.dir = job_dir(job_id)
        self.settings = load_settings()
        self.template = templates_lib.get_template(self.job["template_id"])
        self.brief_text = templates_lib.render_brief(self.template)
        self._sources: list[src.Source] = []
        self._videos: list[vid.VideoInfo] = []

    def log(self, msg: str, stage: str | None = None):
        if self.job["id"] in _cancel:
            raise Cancelled()
        if stage:
            self.job["stage"] = stage
        self.job["log"].append({"t": time.time(), "msg": msg})
        save_job(self.job)

    # -- stage 1
    def gather(self):
        self.log("Reading sources…", "sources")
        max_chars = self.settings["max_chars_per_source"]
        items = []
        n = 0
        for u in self.job["source_urls"]:
            n += 1
            items.append(("url", u, f"S{n}"))
        for f in self.job["files"]:
            n += 1
            items.append(("file", f, f"S{n}"))

        def work(item):
            kind, val, sid = item
            if kind == "file":
                return src.from_file(Path(val["path"]), sid, max_chars, val["name"])
            if src.is_youtube(val):
                v = vid.probe(val, sid, self.job["options"]["language"])
                if v.error:
                    return src.Source(sid, "youtube", val, val, error=v.error)
                text = vid.chunk_transcript(v.transcript)
                return src.Source(sid, "youtube", v.title, v.url, text=text[:max_chars],
                                  error="" if text else "No transcript available.",
                                  meta={"channel": v.channel})
            return src.fetch_web(val, sid, max_chars)

        with ThreadPoolExecutor(6) as ex:
            self._sources = list(ex.map(work, items))
        for s in self._sources:
            self.log(f"{'⚠' if s.error else '✓'} {s.id} {s.title[:80]}" + (f" — {s.error}" if s.error else f" ({len(s.text):,} chars)"))

        self.log("Checking videos…", "videos")

        def probe(pair):
            i, u = pair
            return vid.probe(u, f"V{i}", self.job["options"]["language"])

        with ThreadPoolExecutor(4) as ex:
            self._videos = list(ex.map(probe, enumerate(self.job["video_urls"], 1)))
        for v in self._videos:
            self.log(f"{'⚠' if v.error else '✓'} {v.id} {v.title[:80]}"
                     + (f" — {v.error}" if v.error else f" ({vid.fmt_ts(v.duration)}, transcript: {'yes' if v.transcript else 'no'})"))
            if (self.job["options"]["use_transcripts_as_sources"] and v.transcript and not v.error):
                self._sources.append(src.Source(f"T{v.id[1:]}", "youtube", f"Transcript: {v.title}", v.url,
                                                text=vid.chunk_transcript(v.transcript)[:max_chars],
                                                meta={"channel": v.channel}))
        self.job["sources"] = [s.as_dict() for s in self._sources]
        self.job["videos"] = [v.as_dict() for v in self._videos]
        (self.dir / "sources.json").write_text(json.dumps([s.as_dict(True) for s in self._sources]), encoding="utf-8")
        (self.dir / "videos.json").write_text(json.dumps([{**v.as_dict(), "transcript": v.transcript,
                                                           "local_path": v.local_path} for v in self._videos]), encoding="utf-8")
        save_job(self.job)
        if not any(s.text for s in self._sources) and not self.job["brief"]:
            raise RuntimeError("No usable sources and no brief: nothing to write from.")

    def load_cached(self):
        self._sources = [src.Source(**{k: v for k, v in d.items() if k != "chars"})
                         for d in json.loads((self.dir / "sources.json").read_text(encoding="utf-8"))]
        self._videos = []
        for d in json.loads((self.dir / "videos.json").read_text(encoding="utf-8")):
            self._videos.append(vid.VideoInfo(d["id"], d["url"], d["title"], d.get("channel", ""),
                                              d.get("duration", 0), d.get("local_path", ""),
                                              [tuple(c) for c in d.get("transcript", [])], d.get("error", "")))

    def source_digest(self) -> str:
        budget = 120_000
        total = sum(len(s.text) for s in self._sources if not s.error)
        if total <= budget:
            return src.digest_for_prompt(self._sources, budget)
        # Too much material: condense each long source into notes first (cached).
        notes_file = self.dir / "notes.json"
        notes = json.loads(notes_file.read_text(encoding="utf-8")) if notes_file.exists() else {}
        condensed = []
        for s in self._sources:
            if s.error or not s.text:
                continue
            if len(s.text) > 8000:
                if s.id not in notes:
                    self.log(f"Condensing long source {s.id}…")
                    notes[s.id] = llm.complete(prompts.WRITER_SYSTEM, prompts.NOTES.format(
                        brief=self.job["brief"] or self.template["name"], sid=s.id, title=s.title,
                        text=s.text[:100_000]), task="notes", settings=self.settings)
                    notes_file.write_text(json.dumps(notes), encoding="utf-8")
                condensed.append(src.Source(s.id, s.kind, s.title, s.url, text=notes[s.id], meta=s.meta))
            else:
                condensed.append(s)
        return src.digest_for_prompt(condensed, budget)

    def video_list(self, with_transcript: bool = False, max_chars: int = 25_000) -> str:
        out = []
        for v in self._videos:
            if v.error:
                continue
            line = f"[{v.id}] \"{v.title}\" by {v.channel or 'unknown'} — duration {int(v.duration)}s"
            if with_transcript:
                tr = vid.chunk_transcript(v.transcript) if v.transcript else "(no transcript)"
                line += "\n" + (tr[:max_chars] + ("\n[…]" if len(tr) > max_chars else ""))
            out.append(line)
        return "\n\n".join(out) or "(no videos supplied: do not request images)"

    # -- stage 2
    def outline(self):
        self.log("Planning the outline…", "outline")
        o = llm.complete_json(prompts.WRITER_SYSTEM, prompts.OUTLINE.format(
            template=self.brief_text, brief=self.job["brief"] or "(none: infer from sources)",
            videos=self.video_list(), sources=self.source_digest()), task="outline", settings=self.settings)
        have_videos = any(not v.error for v in self._videos)
        slots, n = {}, 0
        if have_videos and self.template["images"].get("hero") and o.get("hero_image"):
            slots["hero"] = {"brief": o["hero_image"].get("brief", ""), "section": "Hero image"}
        for sec in o.get("sections", []):
            img = sec.get("image") or {}
            if have_videos and img.get("needed") and n < int(self.template["images"]["max"]):
                n += 1
                sec["image_id"] = f"img-{n}"
                slots[f"img-{n}"] = {"brief": img.get("brief", ""), "section": sec.get("heading", "")}
        self.job["outline"] = o
        self.job["meta"] = {k: o.get(k, "") for k in ("title", "slug", "meta_description", "excerpt")}
        self.job["images"] = {sid: {**s, "status": "pending", "chosen": None, "alternates": []}
                              for sid, s in slots.items()}
        self.log(f"Outline ready: {len(o.get('sections', []))} sections, {len(slots)} image slots.")

    # -- stage 3
    def draft(self):
        self.log("Writing the draft…", "draft")
        outline_text = json.dumps(self.job["outline"], indent=1)
        slots = ", ".join(f"{k} (in '{v['section']}')" for k, v in self.job["images"].items()) or "none"
        text = llm.complete(prompts.WRITER_SYSTEM, prompts.DRAFT.format(
            template=self.brief_text, brief=self.job["brief"] or "(none)", outline=outline_text,
            sources=self.source_digest(), image_slots=slots), task="draft", settings=self.settings)
        self.job["draft"] = ensure_placeholders(text.strip(), self.job["images"], self.job["outline"])
        self.log(f"Draft written ({word_count(self.job['draft'])} words).")
        if self.job["options"].get("self_review"):
            self.log("Editor pass: checking the draft against the template's dos and don'ts…", "review")
            r = llm.complete_json(prompts.WRITER_SYSTEM, prompts.REVIEW.format(
                template=self.brief_text, draft=self.job["draft"], sources=self.source_digest()),
                task="review", settings=self.settings)
            if isinstance(r, dict) and r.get("draft"):
                self.job["draft"] = ensure_placeholders(r["draft"].strip(), self.job["images"], self.job["outline"])
                self.job["review_issues"] = r.get("issues", [])
                self.log(f"Editor fixed {len(self.job['review_issues'])} issue(s).")
        self._sync_title()

    def _sync_title(self):
        m = re.match(r"#\s+(.+)", self.job["draft"])
        if m:
            self.job["meta"]["title"] = m.group(1).strip()

    # -- stage 4
    def images(self):
        slots = self.job["images"]
        if not slots:
            return
        self.log("Finding the right moments in the videos…", "images")
        slot_text = "\n".join(f"- {k}: section '{v['section']}' — should show: {v['brief']}" for k, v in slots.items())
        m = llm.complete_json(prompts.WRITER_SYSTEM, prompts.LOCATE.format(
            slots=slot_text, videos=self.video_list(with_transcript=True)), task="locate", settings=self.settings)
        matches = {x.get("slot"): x for x in (m.get("matches", []) if isinstance(m, dict) else []) if x.get("slot")}
        by_video: dict[str, list[tuple[str, dict]]] = {}
        vids = {v.id: v for v in self._videos if not v.error}
        for sid in slots:
            mt = matches.get(sid) or {}
            if mt.get("video") in vids:
                by_video.setdefault(mt["video"], []).append((sid, mt))
            else:
                slots[sid]["status"] = "no_match"
        save_job(self.job)
        tmp = self.dir / "tmp"
        for vid_id, wanted in by_video.items():
            v = vids[vid_id]
            path = None
            try:
                self.log(f"Opening local video {v.id} “{v.title[:60]}”…" if v.local_path
                         else f"Downloading {v.id} “{v.title[:60]}” (temporary)…")
                path = vid.download(v, tmp, self.settings["max_video_height"])
                if not v.duration:
                    v.duration = vid._duration(path)
                for sid, mt in wanted:
                    self._pick_for_slot(sid, mt, v, path)
            except Cancelled:
                raise
            except Exception as e:
                self.log(f"⚠ {v.id}: {e}")
                for sid, _ in wanted:
                    if slots[sid]["status"] == "pending":
                        slots[sid]["status"] = "failed"
            finally:
                vid.cleanup(v, path)
                if path is not None and not v.local_path:
                    self.log(f"Deleted video file for {v.id}.")
        shutil.rmtree(tmp, ignore_errors=True)
        got = sum(1 for s in slots.values() if s.get("chosen"))
        self.log(f"Images chosen: {got}/{len(slots)}.")

    def _pick_for_slot(self, sid: str, mt: dict, v: vid.VideoInfo, path: Path):
        slot = self.job["images"][sid]
        dur = v.duration or 0
        start = float(mt.get("start") or 0)
        end = float(mt.get("end") or dur or start + 60)
        if end - start < 20:
            start, end = max(0, start - 10), end + 10
        if dur:
            end = min(end, dur)
        self.log(f"{sid}: scanning {v.id} {vid.fmt_ts(start)}–{vid.fmt_ts(end)}…")
        frames = vid.sample_window(path, start, end)
        cands = vid.pick_diverse(frames, int(self.settings["candidates_per_image"]))
        if not cands:
            slot["status"] = "failed"
            self.log(f"⚠ {sid}: no usable frames in that window.")
            return
        sheet = vid.contact_sheet(cands)
        (self.dir / "images" / f"{sid}-sheet.jpg").write_bytes(sheet)
        r = llm.complete_json(prompts.WRITER_SYSTEM, prompts.PICK.format(
            section=slot["section"], brief=slot["brief"], video_title=v.title, n=len(cands)),
            images=[(sheet, "image/jpeg")], task="pick", settings=self.settings)
        r = r if isinstance(r, dict) else {}
        ranking = [int(x) for x in (r.get("ranking") or []) if str(x).isdigit()]
        choice = int(r.get("choice") or (ranking[0] if ranking else 1))
        order = [choice] + [x for x in ranking if x != choice]
        order += [i for i in range(1, len(cands) + 1) if i not in order]
        keep = 1 + int(self.settings["keep_alternates"])
        saved = []
        for idx in order:
            if len(saved) >= keep:
                break
            if not 1 <= idx <= len(cands):
                continue
            f = cands[idx - 1]
            out = vid.export_frame(path, f.t, self.dir / "images" / f"{sid}-{len(saved)}",
                                   self.settings["image_max_width"], self.settings["image_format"])
            saved.append({"file": f"images/{out.name}", "video": v.id, "t": round(f.t, 2),
                          "video_title": v.title, "channel": v.channel,
                          "url": v.timestamp_url(f.t), "timestamp": vid.fmt_ts(f.t)})
        if not saved:
            slot["status"] = "failed"
            return
        slot["chosen"] = {**saved[0], "alt": r.get("alt", slot["brief"]), "caption": r.get("caption", "")}
        slot["alternates"] = saved[1:]
        slot["status"] = "ok" if r.get("acceptable", True) else "weak"
        self.log(f"{'✓' if slot['status'] == 'ok' else '~'} {sid}: frame at {saved[0]['timestamp']}"
                 + ("" if slot["status"] == "ok" else " (model wasn't fully satisfied; check alternates)"))

    def run(self, from_stage: str = "sources"):
        self.job["status"], self.job["error"] = "running", ""
        save_job(self.job)
        order = ["sources", "outline", "draft", "images"]
        try:
            start = order.index(from_stage)
            if start == 0:
                self.gather()
            else:
                self.load_cached()
            if start <= 1:
                self.outline()
            if start <= 2:
                self.draft()
            if start <= 3:
                self.images()
            self.job["status"], self.job["stage"] = "done", "done"
            self.log("Done. Review the post, swap images if needed, then export.")
        except Cancelled:
            return
        except Exception as e:
            self.job["status"], self.job["error"] = "error", str(e)
            self.job["log"].append({"t": time.time(), "msg": f"✗ {e}"})
            (self.dir / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        if self.job["id"] not in _cancel:
            save_job(self.job)


def start(job_id: str, from_stage: str = "sources") -> None:
    _cancel.discard(job_id)
    threading.Thread(target=lambda: Run(job_id).run(from_stage), daemon=True).start()


def revise(job_id: str, feedback: str) -> dict:
    r = Run(job_id)
    r.load_cached()
    r.job["status"] = "running"
    r.log("Revising with your feedback…", "revise")
    try:
        text = llm.complete(prompts.WRITER_SYSTEM, prompts.REVISE.format(
            template=r.brief_text, feedback=feedback, draft=r.job["draft"], sources=r.source_digest()),
            task="revise", settings=r.settings)
        r.job["draft"] = text.strip()
        r._sync_title()
        r.job["status"], r.job["stage"] = "done", "done"
        r.log("Revision applied.")
    except Exception as e:
        r.job["status"], r.job["error"] = "done", ""
        r.log(f"✗ Revision failed: {e}")
    save_job(r.job)
    return r.job


# ------------------------------------------------------------------ helpers

PH = re.compile(r"\{\{IMAGE:([\w-]+)\}\}")


def word_count(md: str) -> int:
    return len(re.findall(r"\b\w+\b", PH.sub("", md)))


def ensure_placeholders(md: str, slots: dict, outline: dict | None) -> str:
    """Add any image placeholder the model forgot, after its section heading."""
    present = set(PH.findall(md))
    for sid, slot in slots.items():
        if sid in present:
            continue
        if sid == "hero":
            md = re.sub(r"^(# .+)$", r"\1\n\n{{IMAGE:hero}}", md, count=1, flags=re.M)
            continue
        heading = re.escape(slot.get("section", "")[:60])
        m = re.search(rf"^#{{2,3}}\s+{heading}.*$", md, flags=re.M | re.I) if heading else None
        if m:
            # after the first paragraph that follows the heading
            nxt = md.find("\n\n", m.end() + 2)
            pos = nxt if nxt != -1 else len(md)
            md = md[:pos] + f"\n\n{{{{IMAGE:{sid}}}}}" + md[pos:]
    return md


def render_markdown(job: dict, image_prefix: str = "") -> str:
    """Final post: placeholders → images with captions/credits, plus sources list."""
    def repl(m):
        slot = job["images"].get(m.group(1))
        if not slot or not slot.get("chosen"):
            return ""
        c = slot["chosen"]
        alt = (c.get("alt") or "").replace("]", ")").replace("\n", " ")
        credit = f"{c['video_title']}" + (f" ({c['channel']})" if c.get("channel") else "") + f", {c['timestamp']}"
        credit_md = f"[{credit}]({c['url']})" if c.get("url") else credit
        cap = (c.get("caption") or "").strip()
        # blank line keeps the caption as its own paragraph (needed for Word/Lexical order)
        return f"![{alt}]({image_prefix}{c['file']})\n\n*{cap + ' ' if cap else ''}Source: {credit_md}*"

    md = PH.sub(repl, job.get("draft", ""))
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    seen, used = set(), []
    for s in job.get("sources", []):
        if not s.get("error") and s.get("url") and s["url"] not in seen:
            seen.add(s["url"])
            used.append({**s, "title": s["title"].removeprefix("Transcript: ")})
    if used and job.get("options", {}).get("append_sources", True):
        md += "\n\n## Sources\n\n" + "\n".join(f"- [{s['title']}]({s['url']})" for s in used)
    return md + "\n"
