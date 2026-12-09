"""Offline stand-in for the model, for testing the pipeline end to end."""
from __future__ import annotations

import json
import re


def _slots(prompt: str) -> list[str]:
    return sorted(set(re.findall(r"\b(hero|img-\d+)\b", prompt)), key=lambda s: (s != "hero", s))


def respond(task: str, instructions: str, prompt: str, n_images: int) -> str:
    if task == "outline":
        vids = re.findall(r"\[(V\d+)\]", prompt)
        return json.dumps({
            "title": "How to Do the Thing, Step by Step",
            "slug": "how-to-do-the-thing",
            "meta_description": "A practical walkthrough built from your sources.",
            "excerpt": "Everything you need, in order.",
            "hero_image": {"brief": "the finished result"},
            "sections": [
                {"heading": "Introduction", "points": ["the problem"], "source_ids": ["S1"],
                 "image": {"needed": False}},
                {"heading": "Step 1 — Set up", "points": ["setup"], "source_ids": ["S1"],
                 "image": {"needed": bool(vids), "brief": "the setup on screen"}},
                {"heading": "Step 2 — Do the work", "points": ["work"], "source_ids": ["S1"],
                 "image": {"needed": bool(vids), "brief": "the work in progress"}},
                {"heading": "Wrapping up", "points": ["recap"], "source_ids": [], "image": {"needed": False}},
            ],
        })
    if task == "draft":
        slots = re.search(r"Use exactly these image ids, each once, in the sections shown: (.*)", prompt)
        ids = re.findall(r"(hero|img-\d+)", slots.group(1)) if slots else []
        img = {i: f"\n\n{{{{IMAGE:{i}}}}}" for i in ids}
        return (f"# How to Do the Thing, Step by Step{img.get('hero', '')}\n\n"
                "You want the thing done. Here's how, in two steps.\n\n"
                "## Step 1 — Set up\n\nOpen **Settings** and prepare your workspace."
                f"{img.get('img-1', '')}\n\n"
                "## Step 2 — Do the work\n\nNow do the work, checking each part as you go."
                f"{img.get('img-2', '')}\n\n"
                "## Wrapping up\n\nYou've done the thing. Next, try it on a bigger project.\n")
    if task == "review":
        draft = prompt.split("## Draft", 1)[1].split("\nCheck:", 1)[0].strip()
        return json.dumps({"issues": ["Tightened the introduction (mock)."], "draft": draft})
    if task == "locate":
        vids = re.findall(r"\[(V\d+)\][^\n]*duration (\d+)s", prompt)
        out = []
        for i, s in enumerate(_slots(prompt.split("## Videos")[0])):
            if vids:
                v, dur = vids[i % len(vids)]
                dur = int(dur)
                start = (i * dur // max(1, len(_slots(prompt)))) % max(1, dur)
                out.append({"slot": s, "video": v, "start": start, "end": min(dur, start + 30), "why": "mock"})
            else:
                out.append({"slot": s, "video": None})
        return json.dumps({"matches": out})
    if task == "pick":
        return json.dumps({"choice": 2, "ranking": [2, 1, 3, 4], "acceptable": True,
                           "alt": "A test pattern frame from the video", "caption": "The moment described above."})
    if task == "revise":
        draft = prompt.split("## Current draft", 1)[1].split("## Sources", 1)[0].strip()
        return draft.replace("Here's how, in two steps.", "Here's how, in two quick steps (revised).")
    if task == "notes":
        return "- Mock note: key fact from the source."
    return "{}"
