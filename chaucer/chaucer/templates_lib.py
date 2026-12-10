"""Template library.

Each template is a folder in templates/:
    template.yaml     structure + settings (name, target length, sections, images)
    instructions.md   how it should be written: voice, dos and don'ts
    example.md        (optional) a sample post whose style the writer should match
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import yaml

from .config import TEMPLATES_DIR

FIELDS_DEFAULT = {
    "name": "Untitled template",
    "description": "",
    "target_words": 1200,
    "audience": "",
    "tone": "",
    "images": {"min": 2, "max": 5, "hero": True},
    "sections": [],
    "seo": {"meta_description": True, "slug": True, "excerpt": True},
    "citations": "inline-links",   # inline-links | footnotes | none
}


def _read(p: Path) -> str:
    """Templates are UTF-8; fall back for any file an older Windows build saved as cp1252."""
    data = p.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def slugify(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()   # Café → Cafe
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s.lower()).strip("-")
    return s or "template"


def _dir(slug: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", slug):
        raise ValueError("Bad template id")
    return TEMPLATES_DIR / slug


def list_templates() -> list[dict]:
    out = []
    for d in sorted(TEMPLATES_DIR.iterdir()):
        if (d / "template.yaml").exists():
            try:
                t = get_template(d.name)
                heads = []
                for sec in t.get("sections") or []:
                    h = sec if isinstance(sec, str) else sec.get("heading", "")
                    heads.append(str(h).replace("<", "").replace(">", ""))
                out.append({"id": t["id"], "name": t["name"], "description": t["description"],
                            "target_words": t["target_words"], "images": t["images"],
                            "sections": heads, "tone": t.get("tone", "")})
            except Exception as e:  # broken yaml shouldn't take the list down
                out.append({"id": d.name, "name": d.name, "description": f"⚠ {e}", "target_words": 0})
    return out


def get_template(slug: str) -> dict:
    d = _dir(slug)
    meta = yaml.safe_load(_read(d / "template.yaml")) or {}
    t = {**FIELDS_DEFAULT, **meta, "id": slug}
    t["images"] = {**FIELDS_DEFAULT["images"], **(meta.get("images") or {})}
    t["seo"] = {**FIELDS_DEFAULT["seo"], **(meta.get("seo") or {})}
    t["instructions"] = _read(d / "instructions.md") if (d / "instructions.md").exists() else ""
    t["example"] = _read(d / "example.md") if (d / "example.md").exists() else ""
    t["yaml"] = _read(d / "template.yaml")
    return t


def save_template(slug: str | None, yaml_text: str, instructions: str, example: str = "") -> dict:
    meta = yaml.safe_load(yaml_text) or {}
    if not isinstance(meta, dict):
        raise ValueError("template.yaml must be a mapping")
    slug = slug or slugify(meta.get("name", "template"))
    d = _dir(slug)
    d.mkdir(parents=True, exist_ok=True)
    (d / "template.yaml").write_text(yaml_text, encoding="utf-8")
    (d / "instructions.md").write_text(instructions, encoding="utf-8")
    if example.strip():
        (d / "example.md").write_text(example, encoding="utf-8")
    elif (d / "example.md").exists():
        (d / "example.md").unlink()
    return get_template(slug)


def delete_template(slug: str) -> None:
    shutil.rmtree(_dir(slug))


def render_brief(t: dict) -> str:
    """The template as a block of text for the model."""
    lines = [f"# Template: {t['name']}"]
    if t.get("description"):
        lines.append(t["description"])
    lines.append(f"Target length: about {t['target_words']} words.")
    if t.get("audience"):
        lines.append(f"Audience: {t['audience']}")
    if t.get("tone"):
        lines.append(f"Tone: {t['tone']}")
    img = t["images"]
    lines.append(f"Images: between {img['min']} and {img['max']} in-body images"
                 + ("; plus one hero image at the top." if img.get("hero") else "."))
    lines.append(f"Citations style: {t.get('citations', 'inline-links')}")
    if t.get("sections"):
        lines.append("\n## Required structure (in order)")
        for i, s in enumerate(t["sections"], 1):
            if isinstance(s, str):
                lines.append(f"{i}. {s}")
                continue
            line = f"{i}. **{s.get('heading', 'Section')}**"
            if s.get("repeat"):
                line += f" (repeat {s['repeat']})"
            if s.get("words"):
                line += f" ~{s['words']} words"
            if s.get("image"):
                line += " [needs an image]"
            lines.append(line)
            if s.get("purpose"):
                lines.append(f"   - {s['purpose']}")
    if t.get("instructions"):
        lines.append("\n## Writing instructions, dos and don'ts\n" + t["instructions"].strip())
    if t.get("example"):
        lines.append("\n## Style reference (match the voice, NOT the content)\n" + t["example"].strip()[:6000])
    return "\n".join(lines)


# ---------------------------------------------------------------- form editor
# The Templates page edits templates as a form. These map between that form and
# the files, keeping anything the form doesn't show (tone, audience, a section's
# purpose or word count, extra instruction headings) exactly as it was.

_DO = re.compile(r"^##\s*do\s*$", re.I)
_DONT = re.compile(r"^##\s*don[’']?t\s*$", re.I)


def _split_instructions(text: str) -> tuple[list[str], list[str], str]:
    dos, donts, other, cur = [], [], [], None
    for line in (text or "").splitlines():
        s = line.strip()
        if _DO.match(s):
            cur = dos
            continue
        if _DONT.match(s):
            cur = donts
            continue
        if s.startswith("## "):
            cur = None
        if cur is not None:
            if s.startswith(("- ", "* ")):
                cur.append(s[2:].strip())
            elif s:
                cur.append(s)
        else:
            other.append(line)
    return [d for d in dos if d], [d for d in donts if d], "\n".join(other).strip()


def get_form(slug: str) -> dict:
    t = get_template(slug)
    dos, donts, other = _split_instructions(t["instructions"])
    sections = []
    for sec in t.get("sections") or []:
        sec = {"heading": sec} if isinstance(sec, str) else dict(sec)
        sections.append({"heading": str(sec.get("heading", "")), "image": bool(sec.get("image")),
                         "purpose": str(sec.get("purpose", ""))})
    img = t["images"]
    return {"id": slug, "name": t["name"], "description": t.get("description", ""),
            "target_words": t["target_words"], "audience": t.get("audience", ""), "tone": t.get("tone", ""),
            "images_min": img.get("min", 0), "images_max": img.get("max", 0), "hero": bool(img.get("hero", True)),
            "sections": sections, "dos": dos, "donts": donts, "notes": other, "example": t.get("example", "")}


def save_form(slug: str | None, f: dict) -> dict:
    name = str(f.get("name", "")).strip()
    if not name:
        raise ValueError("Give the template a name.")
    old_meta, old_secs = {}, []
    if slug:
        d = _dir(slug)
        if (d / "template.yaml").exists():
            old_meta = yaml.safe_load(_read(d / "template.yaml")) or {}
            old_secs = [s if isinstance(s, dict) else {"heading": s} for s in old_meta.get("sections") or []]
    else:
        slug = slugify(name)
        base, n = slug, 2
        while (TEMPLATES_DIR / slug).exists():
            slug, n = f"{base}-{n}", n + 1

    def num(v, default):
        try:
            return max(0, int(str(v).replace(",", "").strip()))
        except ValueError:
            return default

    # Keep each section's extra keys (words, repeat…) by matching on its old heading.
    by_heading = {str(s.get("heading", "")).strip().lower(): s for s in old_secs}
    sections = []
    for s in f.get("sections") or []:
        heading = str(s.get("heading", "")).strip()
        if not heading:
            continue
        sec = {k: v for k, v in by_heading.get(heading.lower(), {}).items() if k not in ("heading", "image", "purpose")}
        sec = {"heading": heading, **sec}
        if str(s.get("purpose", "")).strip():
            sec["purpose"] = str(s["purpose"]).strip()
        if s.get("image"):
            sec["image"] = True
        sections.append(sec)

    meta = dict(old_meta)
    meta.update({
        "name": name, "description": str(f.get("description", "")).strip(),
        "target_words": num(f.get("target_words"), 1200),
        "audience": str(f.get("audience", "")).strip(), "tone": str(f.get("tone", "")).strip(),
        "images": {**(old_meta.get("images") or {}), "min": num(f.get("images_min"), 2),
                   "max": max(num(f.get("images_min"), 2), num(f.get("images_max"), 5)), "hero": bool(f.get("hero", True))},
        "sections": sections,
    })
    meta.setdefault("citations", "inline-links")
    yaml_text = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100)

    lines = []
    notes = str(f.get("notes", "")).strip()
    if notes:
        lines += [notes, ""]
    lines += ["## Do"] + [f"- {x.strip()}" for x in f.get("dos") or [] if str(x).strip()] + [""]
    lines += ["## Don't"] + [f"- {x.strip()}" for x in f.get("donts") or [] if str(x).strip()] + [""]
    return save_template(slug, yaml_text, "\n".join(lines), str(f.get("example", "")))
