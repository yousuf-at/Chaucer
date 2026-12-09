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


def slugify(s: str) -> str:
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
                out.append({"id": t["id"], "name": t["name"], "description": t["description"],
                            "target_words": t["target_words"]})
            except Exception as e:  # broken yaml shouldn't take the list down
                out.append({"id": d.name, "name": d.name, "description": f"⚠ {e}", "target_words": 0})
    return out


def get_template(slug: str) -> dict:
    d = _dir(slug)
    meta = yaml.safe_load((d / "template.yaml").read_text()) or {}
    t = {**FIELDS_DEFAULT, **meta, "id": slug}
    t["images"] = {**FIELDS_DEFAULT["images"], **(meta.get("images") or {})}
    t["seo"] = {**FIELDS_DEFAULT["seo"], **(meta.get("seo") or {})}
    t["instructions"] = (d / "instructions.md").read_text() if (d / "instructions.md").exists() else ""
    t["example"] = (d / "example.md").read_text() if (d / "example.md").exists() else ""
    t["yaml"] = (d / "template.yaml").read_text()
    return t


def save_template(slug: str | None, yaml_text: str, instructions: str, example: str = "") -> dict:
    meta = yaml.safe_load(yaml_text) or {}
    if not isinstance(meta, dict):
        raise ValueError("template.yaml must be a mapping")
    slug = slug or slugify(meta.get("name", "template"))
    d = _dir(slug)
    d.mkdir(parents=True, exist_ok=True)
    (d / "template.yaml").write_text(yaml_text)
    (d / "instructions.md").write_text(instructions)
    if example.strip():
        (d / "example.md").write_text(example)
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
