"""Turn source URLs and files into clean text the writer can use."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
YOUTUBE_RE = re.compile(r"(youtube\.com/(watch|shorts|live)|youtu\.be/)", re.I)


@dataclass
class Source:
    id: str
    kind: str            # web | pdf | docx | text | youtube | note
    title: str
    url: str = ""
    text: str = ""
    error: str = ""
    meta: dict = field(default_factory=dict)

    def as_dict(self, with_text: bool = False) -> dict:
        d = {"id": self.id, "kind": self.kind, "title": self.title, "url": self.url,
             "chars": len(self.text), "error": self.error, "meta": self.meta}
        if with_text:
            d["text"] = self.text
        return d


def is_youtube(url: str) -> bool:
    return bool(YOUTUBE_RE.search(url))


def fetch_web(url: str, sid: str, max_chars: int) -> Source:
    import trafilatura
    try:
        r = httpx.get(url, headers={"user-agent": UA}, follow_redirects=True, timeout=30)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return Source(sid, "web", url, url, error=f"Could not fetch: {e}")
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        s = from_pdf_bytes(r.content, sid, url, max_chars)
        s.url = url
        return s
    html = r.text
    text = trafilatura.extract(html, url=url, include_links=False, include_tables=True,
                               include_comments=False, favor_precision=True) or ""
    meta = trafilatura.extract_metadata(html, default_url=url)
    title = (meta.title if meta and meta.title else url)
    info = {}
    if meta:
        info = {k: v for k, v in {"author": meta.author, "date": meta.date, "site": meta.sitename}.items() if v}
    if not text.strip():
        return Source(sid, "web", title, url, error="No readable article text found (page may need JavaScript).", meta=info)
    return Source(sid, "web", title, url, text=text[:max_chars], meta=info)


def from_pdf_bytes(data: bytes, sid: str, name: str, max_chars: int) -> Source:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception as e:
        return Source(sid, "pdf", name, error=f"Could not read PDF: {e}")
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else name)
    return Source(sid, "pdf", title, text=text[:max_chars], meta={"pages": len(reader.pages)})


def from_file(path: Path, sid: str, max_chars: int, display_name: str | None = None) -> Source:
    name = display_name or path.name
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return from_pdf_bytes(path.read_bytes(), sid, name, max_chars)
    if suffix == ".docx":
        from docx import Document
        doc = Document(str(path))
        text = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return Source(sid, "docx", name, text=text[:max_chars])
    if suffix in (".html", ".htm"):
        import trafilatura
        text = trafilatura.extract(path.read_text(encoding="utf-8", errors="replace")) or ""
        return Source(sid, "web", name, text=text[:max_chars])
    return Source(sid, "text", name, text=path.read_text(encoding="utf-8", errors="replace")[:max_chars])


def digest_for_prompt(sources: list[Source], budget_chars: int = 120_000) -> str:
    """Concatenate sources with ids, trimming evenly to fit a budget."""
    usable = [s for s in sources if s.text and not s.error]
    if not usable:
        return "(no sources supplied)"
    per = max(4000, budget_chars // len(usable))
    blocks = []
    for s in usable:
        head = f"[{s.id}] {s.title}" + (f" — {s.url}" if s.url else "")
        extra = ", ".join(f"{k}: {v}" for k, v in s.meta.items() if k in ("author", "date", "site", "channel"))
        if extra:
            head += f" ({extra})"
        body = s.text if len(s.text) <= per else s.text[:per] + "\n[…trimmed…]"
        blocks.append(f"<source id=\"{s.id}\">\n{head}\n\n{body}\n</source>")
    return "\n\n".join(blocks)
