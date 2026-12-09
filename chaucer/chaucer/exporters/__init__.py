"""Export helpers shared by the API."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import yaml

from ..pipeline import job_dir, render_markdown
from . import cms, docx_export


def safe_name(title: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", title or "post").strip()
    return re.sub(r"\s+", " ", s)[:80] or "post"


def hero_file(job: dict) -> str | None:
    h = job.get("images", {}).get("hero") or {}
    return (h.get("chosen") or {}).get("file")


def image_alts(job: dict) -> dict[str, str]:
    return {s["chosen"]["file"]: s["chosen"].get("alt", "") for s in job.get("images", {}).values() if s.get("chosen")}


def front_matter(job: dict) -> str:
    meta = {k: v for k, v in (job.get("meta") or {}).items() if v}
    if hero_file(job):
        meta["hero_image"] = hero_file(job)
    return "---\n" + yaml.safe_dump(meta, sort_keys=False, allow_unicode=True) + "---\n\n"


def markdown_zip(job: dict) -> bytes:
    d = job_dir(job["id"])
    md = render_markdown(job)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("post.md", front_matter(job) + md)
        z.writestr("post.html", cms.to_html(md))
        for rel in sorted(set(re.findall(r"\]\((images/[^)\s]+)\)", md)) | ({hero_file(job)} - {None})):
            p = d / rel
            if p.exists():
                z.write(p, rel)
    return buf.getvalue()


def word_file(job: dict) -> Path:
    d = job_dir(job["id"])
    out = d / "output"
    out.mkdir(exist_ok=True)
    path = out / f"{safe_name(job.get('meta', {}).get('title'))}.docx"
    return docx_export.build_docx(render_markdown(job), d, path, job.get("meta"))
