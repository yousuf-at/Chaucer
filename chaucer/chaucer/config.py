"""Paths and persistent settings for Chaucer."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "Chaucer"

# Read-only resources (web UI, starter templates). Inside a packaged app these
# live in PyInstaller's unpack folder; when run from source, in the repo.
RESOURCES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
WEB_DIR = RESOURCES / "web"
STARTER_TEMPLATES = RESOURCES / "templates"

# Everything you create lives in the OS app-data folder, outside the app itself,
# so installing a new version never touches it:
#   Windows  %APPDATA%\Chaucer          macOS  ~/Library/Application Support/Chaucer
#   Linux    ~/.local/share/Chaucer
DATA_DIR = Path(os.environ.get("CHAUCER_DATA") or user_data_dir(APP_NAME, appauthor=False, roaming=True)).resolve()
TEMPLATES_DIR = Path(os.environ.get("CHAUCER_TEMPLATES") or DATA_DIR / "templates").resolve()
JOBS_DIR = DATA_DIR / "jobs"
SECRETS_DIR = DATA_DIR / "secrets"
SETTINGS_FILE = DATA_DIR / "settings.json"


def _first_run_setup() -> None:
    fresh = not DATA_DIR.exists()
    for d in (DATA_DIR, JOBS_DIR, SECRETS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(SECRETS_DIR, 0o700)
    except OSError:
        pass
    # Bring over work from the earlier web-app version (data/ next to the code).
    legacy = Path(__file__).resolve().parent.parent / "data"
    if fresh and legacy.is_dir() and legacy != DATA_DIR:
        shutil.copytree(legacy, DATA_DIR, dirs_exist_ok=True)
    # Starter templates are copied once; after that the folder is yours to edit or prune.
    marker = DATA_DIR / ".templates-seeded"
    if not marker.exists():
        TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        if STARTER_TEMPLATES.is_dir():
            for t in STARTER_TEMPLATES.iterdir():
                if t.is_dir() and not (TEMPLATES_DIR / t.name).exists():
                    shutil.copytree(t, TEMPLATES_DIR / t.name)
        marker.write_text("1")
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)


_first_run_setup()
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
