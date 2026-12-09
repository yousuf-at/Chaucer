"""Prompts for each pipeline stage."""

WRITER_SYSTEM = """You are a senior blog writer and editor. You write original posts from research
sources, following the user's template exactly: its structure, length, tone, and every do and don't.
Ground every factual claim in the supplied sources; never invent facts, numbers, quotes, prices or
experiences. When sources disagree, say so or pick the better-supported claim. Write in clean Markdown."""

NOTES = """Extract research notes from ONE source for a blog post.

Post topic / brief:
{brief}

Return concise bullet notes (max ~600 words): key facts, numbers, steps, names, quotes worth using
(verbatim, short), and anything surprising. Keep each bullet traceable to this source. Skip fluff.

SOURCE [{sid}] {title}
{text}"""

OUTLINE = """Plan a blog post.

{template}

## User's brief for this post
{brief}

## Videos available for images
{videos}

## Sources
{sources}

Produce the outline as JSON with this shape:
{{
  "title": "post title",
  "slug": "url-slug",
  "meta_description": "<=155 chars",
  "excerpt": "1-2 sentence teaser",
  "hero_image": {{"brief": "what the hero image should show"}},
  "sections": [
    {{
      "heading": "section heading as it will appear",
      "points": ["what this section must cover", "..."],
      "source_ids": ["S1", "S3"],
      "image": {{"needed": true, "brief": "what the frame should show, concretely"}}
    }}
  ]
}}
Rules: follow the template's section structure and order. Request images only where a video
frame could realistically show it (on-screen product, step being performed, a scene). Stay within
the template's image count. Use only source ids that exist."""

DRAFT = """Write the full blog post now.

{template}

## User's brief for this post
{brief}

## Approved outline
{outline}

## Sources (cite with links to their URLs where the template asks for citations)
{sources}

Output rules:
- Markdown only. Start with the H1 title line ("# Title").
- Where an image belongs, put the placeholder on its own line exactly like: {{{{IMAGE:img-2}}}}
  Use exactly these image ids, each once, in the sections shown: {image_slots}
  Put {{{{IMAGE:hero}}}} directly under the H1 title if a hero slot is listed.
- Do not write image captions or alt text; those are added later.
- Do not add a sources list at the end; it is added automatically.
- Hit the template's target length (±15%)."""

REVIEW = """You are the editor. Check this draft against the template's rules and fix every violation.

{template}

## Draft
{draft}

Check: required structure and order, target length, tone, every "do" and every "don't", banned
words or phrases, invented facts not found in the sources below, repetition, weak opening.

## Sources
{sources}

Return JSON: {{"issues": ["short description of each problem you fixed"], "draft": "the full corrected markdown"}}
Keep every {{{{IMAGE:...}}}} placeholder line exactly as it is."""

REVISE = """Revise this blog post according to the user's feedback. Keep everything that the
feedback doesn't touch. Keep the template's rules.

{template}

## User feedback
{feedback}

## Current draft
{draft}

## Sources
{sources}

Return the full revised post in Markdown. Keep every {{{{IMAGE:...}}}} placeholder line exactly as
it is unless the feedback asks to move or remove an image."""

LOCATE = """Match each needed image to a moment in one of the videos.

## Images needed
{slots}

## Videos (with timestamped transcripts where available)
{videos}

For each image, choose the video and a time window (in seconds, 15-90s long) where the narration
suggests the right visual is on screen. If a video has no transcript, you may pick a window from
its title/context or use the whole video (start 0, end = duration). If nothing fits, use null.

Return JSON: {{"matches": [{{"slot": "img-1", "video": "V1", "start": 120, "end": 165, "why": "..."}}, {{"slot": "img-2", "video": null}}]}}"""

PICK = """You are choosing a still frame from a video to illustrate a blog post.

Section: {section}
The image should show: {brief}
Video: "{video_title}"

The attached contact sheet shows {n} numbered candidate frames. Pick the best one for a blog:
clearly shows the subject, sharp, well-framed, no motion blur, minimal on-screen text or
subtitles, no awkward mid-blink faces, not a transition. Then rank the next best.

Return JSON: {{"choice": 3, "ranking": [3, 7, 1], "acceptable": true,
"alt": "concise alt text describing the image for screen readers",
"caption": "short caption that adds context (no 'image of')"}}
Set "acceptable": false if none of the frames fit the brief."""
