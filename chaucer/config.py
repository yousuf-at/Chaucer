"""Paths and persistent settings for Chaucer."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CHAUCER_DATA", ROOT / "data")).resolve()
TEMPLATES_DIR = Path(os.environ.get("CHAUCER_TEMPLATES", ROOT / "templates")).resolve()
JOBS_DIR = DATA_DIR / "jobs"
SECRETS_DIR = DATA_DIR / "secrets"
SETTINGS_FILE = DATA_DIR / "settings.json"
WEB_DIR = ROOT / "web"

for d in (DATA_DIR, JOBS_DIR, SECRETS_DIR, TEMPLATES_DIR):
    d.mkdir(parents=True, exist_ok=True)
try:
    os.chmod(SECRETS_DIR, 0o700)
except OSError:
    pass

APP_NAME = "Chaucer"
PORT = int(os.environ.get("CHAUCER_PORT", "8765"))

DEFAULT_SETTINGS: dict = {
    # LLM
    "llm_provider": "chatgpt",          # chatgpt | openai_api | mock
    "model": "",                        # empty = first model ChatGPT lists
    "vision_model": "",                 # empty = same as model
    "openai_api_key": "",               # only used when llm_provider == openai_api
    # Video / images
    "max_video_height": 720,
    "candidates_per_image": 12,
    "keep_alternates": 3,
    "image_format": "jpg",
    "image_max_width": 1600,
    # Sources
    "max_chars_per_source": 60000,
    # Publishing targets (see exporters/cms.py)
    "payload": {
        "base_url": "", "api_key": "", "auth_collection": "users",
        "posts_collection": "posts", "media_collection": "media",
        "content_format": "lexical",    # lexical | markdown | html
        "field_map": {"title": "title", "content": "content", "slug": "slug",
                       "excerpt": "excerpt", "hero_image": "heroImage",
                       "meta_description": ""},
        "status": "draft",
    },
    "wordpress": {"base_url": "", "username": "", "app_password": "", "status": "draft"},
    "webhook": {"url": "", "secret": ""},
    "google": {"folder_id": ""},
}

_lock = threading.Lock()


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict:
    with _lock:
        if SETTINGS_FILE.exists():
            try:
                return _merge(DEFAULT_SETTINGS, json.loads(SETTINGS_FILE.read_text()))
            except json.JSONDecodeError:
                pass
        return json.loads(json.dumps(DEFAULT_SETTINGS))


def save_settings(new: dict) -> dict:
    merged = _merge(load_settings(), new)
    with _lock:
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2))
        os.replace(tmp, SETTINGS_FILE)
        try:
            os.chmod(SETTINGS_FILE, 0o600)
        except OSError:
            pass
    return merged


SECRET_KEYS = {("openai_api_key",), ("payload", "api_key"), ("wordpress", "app_password"), ("webhook", "secret")}


def redacted(settings: dict) -> dict:
    """Settings safe to send to the browser: secrets replaced by a marker."""
    out = json.loads(json.dumps(settings))
    for path in SECRET_KEYS:
        node = out
        for key in path[:-1]:
            node = node.get(key, {})
        if node.get(path[-1]):
            node[path[-1]] = "__set__"
    return out


def strip_unchanged_secrets(incoming: dict) -> dict:
    """Drop '__set__' markers so saving the form doesn't wipe stored secrets."""
    out = json.loads(json.dumps(incoming))
    for path in SECRET_KEYS:
        node = out
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
            if node is None:
                break
        if isinstance(node, dict) and node.get(path[-1]) == "__set__":
            del node[path[-1]]
    return out
