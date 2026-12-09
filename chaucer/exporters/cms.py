"""Publish to CMSs: Payload (REST + Lexical rich text), WordPress, or any webhook.

All publish as drafts by default so nothing goes live without a human look.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import re
from pathlib import Path

import httpx
import markdown as mdlib

from . import mdast


def to_html(md: str) -> str:
    return mdlib.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])


def _strip_h1(md: str) -> str:
    """CMSs render the title themselves; drop the H1 line from the body."""
    return re.sub(r"\A\s*# .+\n+", "", md, count=1)


def _drop_hero(md: str, hero_file: str) -> str:
    """Remove the hero image and its caption line from the body (it goes on its own field)."""
    return re.sub(r"!\[[^\]]*\]\(" + re.escape(hero_file) + r"\)\s*(\*[^\n]*\*\n?)?", "", md, count=1)


def _image_blocks(md: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", md)))


# ------------------------------------------------------------- Payload CMS

def _lex_text(i: dict) -> dict:
    fmt = (1 if i["bold"] else 0) | (2 if i["italic"] else 0) | (4 if i.get("strike") else 0) | (16 if i.get("code") else 0)
    return {"type": "text", "text": i["text"], "format": fmt, "detail": 0, "mode": "normal",
            "style": "", "version": 1}


def _lex_inlines(inlines: list[dict]) -> list[dict]:
    out = []
    for i in inlines:
        if i.get("t") != "text":
            continue
        node = _lex_text(i)
        if i.get("link"):
            if out and out[-1]["type"] == "link" and out[-1]["fields"]["url"] == i["link"]:
                out[-1]["children"].append(node)
                continue
            out.append({"type": "link", "version": 3, "format": "", "indent": 0, "direction": "ltr",
                        "fields": {"url": i["link"], "newTab": True, "linkType": "custom"},
                        "children": [node]})
        else:
            out.append(node)
    return out


def _el(type_: str, children: list, **extra) -> dict:
    return {"type": type_, "format": "", "indent": 0, "version": 1, "direction": "ltr",
            "children": children, **extra}


def to_lexical(md: str, media_ids: dict[str, object], media_collection: str) -> dict:
    def conv(blocks) -> list[dict]:
        out = []
        for b in blocks:
            t = b["type"]
            if t == "heading":
                out.append(_el("heading", _lex_inlines(b["inlines"]), tag=f"h{min(b['level'], 6)}"))
            elif t == "paragraph":
                out.append(_el("paragraph", _lex_inlines(b["inlines"]), textFormat=0))
            elif t == "image":
                mid = media_ids.get(b["src"])
                if mid is not None:
                    out.append({"type": "upload", "version": 3, "format": "", "relationTo": media_collection,
                                "value": mid, "fields": None})
            elif t == "list":
                items = []
                for n, item in enumerate(b["items"], 1):
                    kids = []
                    for sub in item:
                        if sub["type"] == "paragraph":
                            kids += _lex_inlines(sub["inlines"])
                        else:
                            kids += conv([sub])
                    items.append(_el("listitem", kids, value=n))
                out.append(_el("list", items, listType="number" if b["ordered"] else "bullet",
                               tag="ol" if b["ordered"] else "ul", start=b["start"]))
            elif t == "quote":
                kids = []
                for sub in b["blocks"]:
                    if sub["type"] == "paragraph":
                        kids += _lex_inlines(sub["inlines"])
                out.append(_el("quote", kids))
            elif t == "code":
                out.append(_el("paragraph", [_lex_text({"text": b["text"], "bold": False, "italic": False, "code": True})], textFormat=0))
            elif t == "hr":
                out.append({"type": "horizontalrule", "version": 1})
            elif t == "table":
                # Tables aren't in Payload's default Lexical features: emit one paragraph per row.
                for r, row in enumerate(b["rows"]):
                    cells = [mdast.plain(c) for c in row]
                    out.append(_el("paragraph", [_lex_text({"text": " | ".join(cells), "bold": r == 0,
                                                             "italic": False})], textFormat=0))
        return out

    return {"root": _el("root", conv(mdast.parse(md)))}


def publish_payload(md: str, base_dir: Path, meta: dict, hero_file: str | None, cfg: dict,
                    image_alts: dict[str, str]) -> dict:
    base = cfg["base_url"].rstrip("/")
    if not base or not cfg.get("api_key"):
        raise ValueError("Set the Payload base URL and API key in Settings → Publishing.")
    headers = {"Authorization": f"{cfg.get('auth_collection', 'users')} API-Key {cfg['api_key']}"}
    body_md = _strip_h1(md)
    media_ids: dict[str, object] = {}
    with httpx.Client(timeout=120, headers=headers) as c:
        for rel in _image_blocks(md) + ([hero_file] if hero_file else []):
            if rel in media_ids:
                continue
            path = (base_dir / rel).resolve()
            if not path.exists():
                continue
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            r = c.post(f"{base}/api/{cfg['media_collection']}",
                       files={"file": (path.name, path.read_bytes(), mime)},
                       data={"_payload": json.dumps({"alt": image_alts.get(rel, meta.get("title", ""))[:250]})})
            if r.status_code >= 300:
                raise RuntimeError(f"Payload media upload failed ({r.status_code}): {r.text[:300]}")
            media_ids[rel] = r.json()["doc"]["id"]

        fm = cfg["field_map"]
        if hero_file and hero_file in media_ids:
            # the hero is stored on its own field; don't repeat it in the body
            body_md = _drop_hero(body_md, hero_file)
        fmt = cfg.get("content_format", "lexical")
        content = (to_lexical(body_md, media_ids, cfg["media_collection"]) if fmt == "lexical"
                   else to_html(body_md) if fmt == "html" else body_md)
        doc = {fm["title"]: meta.get("title", "")}
        if fm.get("content"):
            doc[fm["content"]] = content
        for key in ("slug", "excerpt"):
            if fm.get(key) and meta.get(key):
                doc[fm[key]] = meta[key]
        if fm.get("meta_description") and meta.get("meta_description"):
            doc[fm["meta_description"]] = meta["meta_description"]
        if fm.get("hero_image") and hero_file in media_ids:
            doc[fm["hero_image"]] = media_ids[hero_file]
        params = {}
        if cfg.get("status") == "draft":
            doc["_status"] = "draft"
            params["draft"] = "true"
        r = c.post(f"{base}/api/{cfg['posts_collection']}", json=doc, params=params)
        if r.status_code >= 300:
            raise RuntimeError(f"Payload create failed ({r.status_code}): {r.text[:500]}")
        created = r.json().get("doc", {})
    return {"ok": True, "id": created.get("id"),
            "admin_url": f"{base}/admin/collections/{cfg['posts_collection']}/{created.get('id')}",
            "media_uploaded": len(media_ids)}


# ------------------------------------------------------------- WordPress

def publish_wordpress(md: str, base_dir: Path, meta: dict, hero_file: str | None, cfg: dict,
                      image_alts: dict[str, str]) -> dict:
    base = cfg["base_url"].rstrip("/")
    if not base or not cfg.get("username") or not cfg.get("app_password"):
        raise ValueError("Set the WordPress URL, username and application password in Settings → Publishing.")
    auth = (cfg["username"], cfg["app_password"].replace(" ", ""))
    body_md = _strip_h1(md)
    urls, ids = {}, {}
    with httpx.Client(timeout=120, auth=auth) as c:
        for rel in _image_blocks(md) + ([hero_file] if hero_file else []):
            if rel in urls:
                continue
            path = (base_dir / rel).resolve()
            if not path.exists():
                continue
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            r = c.post(f"{base}/wp-json/wp/v2/media", content=path.read_bytes(),
                       headers={"Content-Type": mime, "Content-Disposition": f'attachment; filename="{path.name}"'})
            if r.status_code >= 300:
                raise RuntimeError(f"WordPress media upload failed ({r.status_code}): {r.text[:300]}")
            j = r.json()
            urls[rel], ids[rel] = j["source_url"], j["id"]
            if image_alts.get(rel):
                c.post(f"{base}/wp-json/wp/v2/media/{j['id']}", json={"alt_text": image_alts[rel]})
        if hero_file in urls:
            body_md = _drop_hero(body_md, hero_file)
        for rel, u in urls.items():
            body_md = body_md.replace(f"]({rel})", f"]({u})")
        post = {"title": meta.get("title", ""), "content": to_html(body_md), "status": cfg.get("status", "draft"),
                "excerpt": meta.get("excerpt", ""), "slug": meta.get("slug", "")}
        if hero_file in ids:
            post["featured_media"] = ids[hero_file]
        r = c.post(f"{base}/wp-json/wp/v2/posts", json=post)
        if r.status_code >= 300:
            raise RuntimeError(f"WordPress create failed ({r.status_code}): {r.text[:500]}")
        j = r.json()
    return {"ok": True, "id": j.get("id"), "admin_url": f"{base}/wp-admin/post.php?post={j.get('id')}&action=edit",
            "media_uploaded": len(urls)}


# ------------------------------------------------------------- Webhook

def publish_webhook(md: str, base_dir: Path, meta: dict, hero_file: str | None, cfg: dict,
                    image_alts: dict[str, str]) -> dict:
    if not cfg.get("url"):
        raise ValueError("Set the webhook URL in Settings → Publishing.")
    images = []
    for rel in _image_blocks(md) + ([hero_file] if hero_file and hero_file not in _image_blocks(md) else []):
        path = (base_dir / rel).resolve()
        if path.exists():
            images.append({"path": rel, "filename": path.name,
                           "mime": mimetypes.guess_type(path.name)[0] or "image/jpeg",
                           "alt": image_alts.get(rel, ""), "hero": rel == hero_file,
                           "base64": base64.b64encode(path.read_bytes()).decode()})
    payload = {"meta": meta, "markdown": md, "html": to_html(_strip_h1(md)), "images": images}
    body = json.dumps(payload).encode()
    headers = {"content-type": "application/json"}
    if cfg.get("secret"):
        headers["x-chaucer-signature"] = "sha256=" + hmac.new(cfg["secret"].encode(), body, hashlib.sha256).hexdigest()
    r = httpx.post(cfg["url"], content=body, headers=headers, timeout=120)
    if r.status_code >= 300:
        raise RuntimeError(f"Webhook returned {r.status_code}: {r.text[:300]}")
    return {"ok": True, "status": r.status_code}
