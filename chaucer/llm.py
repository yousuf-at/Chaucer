"""Model access through the Responses API.

Providers:
  chatgpt     - Sign in with ChatGPT; requests count against the user's ChatGPT plan.
  openai_api  - A normal OpenAI API key (fallback).
  mock        - Offline deterministic responses for testing the pipeline.

ChatGPT plan usage preview rules honoured here: store=false, stream=true, no
temperature / max_output_tokens, system guidance goes in `instructions`, no
previous_response_id (full context is sent each time). Images are sent as
input_image data URLs; video/audio input isn't supported, which is why frames
are extracted locally.
"""
from __future__ import annotations

import base64
import json
import re
import time
from typing import Callable, Iterable

import httpx

from . import chatgpt_auth
from .config import load_settings

API = "https://api.openai.com/v1"


class LLMError(Exception):
    pass


def _auth_header(settings: dict) -> str:
    provider = settings["llm_provider"]
    if provider == "chatgpt":
        return f"Bearer {chatgpt_auth.access_token()}"
    if provider == "openai_api":
        if not settings.get("openai_api_key"):
            raise LLMError("No OpenAI API key set (Settings → Model).")
        return f"Bearer {settings['openai_api_key']}"
    raise LLMError(f"Unknown provider {provider}")


def list_models(settings: dict | None = None) -> list[dict]:
    settings = settings or load_settings()
    if settings["llm_provider"] == "mock":
        return [{"slug": "mock", "display_name": "Mock (offline test)"}]
    r = httpx.get(f"{API}/models", headers={"authorization": _auth_header(settings), "accept": "application/json"}, timeout=30)
    if r.status_code != 200:
        raise LLMError(f"Model list failed ({r.status_code}): {r.text[:300]}")
    body = r.json()
    if isinstance(body.get("models"), list):          # ChatGPT plan catalog
        return [{"slug": m["slug"], "display_name": m.get("display_name", m["slug"])}
                for m in body["models"] if m.get("visibility", "list") == "list" and m.get("slug")]
    return [{"slug": m["id"], "display_name": m["id"]} for m in body.get("data", [])
            if re.match(r"^(gpt|o\d|chatgpt)", m.get("id", ""))]


def _resolve_model(settings: dict, vision: bool) -> str:
    m = (settings.get("vision_model") if vision else "") or settings.get("model")
    if m:
        return m
    models = list_models(settings)
    if not models:
        raise LLMError("No models available for this account.")
    return models[0]["slug"]


def _image_part(img: bytes, mime: str = "image/jpeg") -> dict:
    return {"type": "input_image", "image_url": f"data:{mime};base64,{base64.b64encode(img).decode()}"}


def complete(instructions: str, prompt: str, *, images: Iterable[tuple[bytes, str]] = (),
             task: str = "", on_delta: Callable[[str], None] | None = None,
             settings: dict | None = None, retries: int = 2) -> str:
    settings = settings or load_settings()
    images = list(images)
    if settings["llm_provider"] == "mock":
        from .mock_llm import respond
        return respond(task, instructions, prompt, len(images))

    content = [{"type": "input_text", "text": prompt}] + [_image_part(b, m) for b, m in images]
    body = {
        "model": _resolve_model(settings, vision=bool(images)),
        "instructions": instructions,
        "input": [{"role": "user", "content": content}],
        "store": False,
        "stream": True,
    }
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return _stream(body, settings, on_delta)
        except LLMError as e:
            last = e
            msg = str(e)
            if "429" in msg or "rate" in msg.lower() or "usage limit" in msg.lower():
                raise   # plan limit reached; retrying won't help
            time.sleep(2 * (attempt + 1))
        except httpx.HTTPError as e:
            last = LLMError(f"Network error: {e}")
            time.sleep(2 * (attempt + 1))
    raise last or LLMError("Unknown model error")


def _stream(body: dict, settings: dict, on_delta) -> str:
    headers = {"authorization": _auth_header(settings), "accept": "text/event-stream",
               "content-type": "application/json"}
    text, completed = [], False
    with httpx.stream("POST", f"{API}/responses", json=body, headers=headers,
                      timeout=httpx.Timeout(300, connect=20), follow_redirects=False) as r:
        if r.status_code != 200:
            raise LLMError(f"Model request failed ({r.status_code}): {r.read().decode(errors='replace')[:500]}")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                ev = json.loads(payload)
            except json.JSONDecodeError:
                continue
            t = ev.get("type")
            if t == "response.output_text.delta":
                text.append(ev.get("delta", ""))
                if on_delta:
                    on_delta(ev.get("delta", ""))
            elif t in ("response.failed", "error"):
                detail = ev.get("response", {}).get("error") if t == "response.failed" else ev.get("error", ev)
                raise LLMError(f"Model error: {json.dumps(detail)[:500]}")
            elif t == "response.incomplete":
                raise LLMError("The model stopped before finishing (incomplete response).")
            elif t == "response.completed":
                completed = True
                break
    if not completed:
        raise LLMError("The response stream ended before completion.")
    return "".join(text)


def extract_json(text: str):
    """Pull the first JSON object/array out of a model reply."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    candidate = m.group(1) if m else text
    for opener, closer in (("{", "}"), ("[", "]")):
        start = candidate.find(opener)
        end = candidate.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(candidate[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("Model reply was not valid JSON.")


def complete_json(instructions: str, prompt: str, **kw):
    instructions = instructions + "\n\nRespond with JSON only. No prose, no markdown fences."
    reply = complete(instructions, prompt, **kw)
    try:
        return extract_json(reply)
    except LLMError:
        fix = complete("You repair malformed JSON. Output valid JSON only.",
                       f"Fix this so it is valid JSON, keeping all content:\n\n{reply}",
                       task="fix_json", settings=kw.get("settings"))
        return extract_json(fix)
