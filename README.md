# Chaucer

*Named after Geoffrey Chaucer, the father of English literature.*

A local web app that drafts blog posts from **templates** (structure + dos and don'ts), **sources**
(URLs, PDFs, Word/text notes, YouTube transcripts) and **videos** (it downloads them temporarily,
picks the right frames as images, then deletes the video).

The writing and frame picking run on **your ChatGPT plan** through *Sign in with ChatGPT*: no API key.

```
Template + brief + sources + videos
        │
        ▼
 1. Read sources ─ web articles (trafilatura), PDFs, .docx/.txt/.md, YouTube transcripts
 2. Plan outline ─ follows the template's sections; decides where images go
 3. Write draft  ─ full post in Markdown with {{IMAGE:…}} placeholders
 4. Editor pass  ─ re-checks the draft against the template's dos / don'ts
 5. Images       ─ match each image to a moment in a video (via transcript)
                   → download video (video-only, ≤720p) → sample frames with ffmpeg
                   → drop blurry/dark/duplicate frames → numbered contact sheet
                   → vision model picks the best + writes alt text and caption
                   → save the frame plus 3 alternates → DELETE the video
 6. Review       ─ preview, edit, ask for revisions, swap images
 7. Export       ─ Word, Markdown+images zip, Google Docs, Payload CMS, WordPress, webhook
```

## Install

You need **Python 3.10+**, **ffmpeg**, and a **JavaScript runtime** (yt-dlp needs one for YouTube).

| | Windows | macOS |
|---|---|---|
| ffmpeg | `winget install Gyan.FFmpeg` | `brew install ffmpeg` |
| JS runtime | `winget install DenoLand.Deno` (or have Node.js installed) | `brew install deno` |

Then double-click **`start.bat`** (Windows) or run **`./start.sh`** (macOS/Linux).
The first run creates a virtual environment and installs everything. Afterwards it opens
**http://127.0.0.1:8765**.

> Use `127.0.0.1`, not `localhost`. ChatGPT and Google sign-in redirect back to that exact address.

## Connect ChatGPT

Settings → **Sign in with ChatGPT** → approve **"Use your ChatGPT plan"**.

- Needs a ChatGPT **Plus or Pro** plan. (OpenAI's help page also lists Go and Business. Eligibility can vary by app.)
- Requests count toward your plan's Codex / ChatGPT work usage. In ChatGPT settings you can cap the app at
  10–100% of your weekly usage or disconnect it.
- This uses OpenAI's open-source / local-app flow (the same protocol as their
  `sign-in-with-chatgpt-devkit`). This flow is for local personal projects. If you later host
  Chaucer for other people, OpenAI requires you to apply for commercial access.
- Then click **Load models** and choose a writing model and a frame-picking model. The frame-picking model must accept images.
- There's also an **OpenAI API key** fallback and an **offline mock** mode for testing the pipeline.

Preview limits that Chaucer already works around: no temperature/max-tokens controls, no
server-side conversation state, and no video input. That's why frames are picked locally and sent as images.

## Templates

Each template is a folder in `templates/`. You can edit them in the app (Templates) or on disk:

```
templates/how-to-guide/
  template.yaml     # name, target_words, audience, tone, images (min/max/hero), citations, sections
  instructions.md   # voice, dos, don'ts, banned words
  example.md        # optional: a sample post. The writer copies its voice, not its content.
```

Section entries can have `heading`, `purpose`, `words`, `image: true`, and `repeat: "4-8 times"`.
There are three starter templates: How-to guide, Listicle and Product review.

## Publishing targets

**Word**: download a .docx (H2 → Heading 1, images embedded, captions in italics).

**Markdown zip**: `post.md` with YAML front matter (title, slug, meta description, excerpt, hero),
plus `post.html` and `images/`.

**Google Docs**: uploads the Word file to Drive and converts it into a native Google Doc.
One-time setup:
1. Go to <https://console.cloud.google.com/> and create a project, then enable the **Google Drive API**.
2. Set up the OAuth consent screen (External, add yourself as a test user).
3. Under Credentials, create an **OAuth client ID** of type **Desktop app** and download the JSON.
4. In Chaucer, go to Settings → Google Docs, upload that JSON, then click **Connect Google Drive**.
   It only asks for the `drive.file` scope, so it can see only files it created.

**Payload CMS** (v2/v3 REST API):
- In Payload, turn on API keys for your users collection (`auth: { useAPIKey: true }`) and copy a key.
- In Settings, set the base URL, the API key, and the posts and media collection slugs.
- **Content format**: `lexical` converts the post into Payload's Lexical rich-text JSON (headings, lists,
  links, bold/italic, quotes, and images as `upload` nodes pointing to the uploaded media). Use
  `markdown` or `html` if your content field is a plain text/code field.
- **Field mapping** maps Chaucer's fields to your collection's field names, for example
  `{"title":"title","content":"content","slug":"slug","excerpt":"excerpt","hero_image":"heroImage","meta_description":""}`.
  Leave a value empty to skip that field.
- Images are uploaded to the media collection with their alt text. Posts are created as drafts (`_status: draft`).
  If your collection doesn't use drafts, set Status to "(collection has no drafts)".

**WordPress**: site URL, username, and an Application Password (Users → Profile → Application Passwords).
Images go to the Media Library, the hero becomes the featured image, and posts are created as drafts.

**Webhook** (for anything else: Ghost, Strapi, Notion, Zapier, Make, n8n…): POSTs
`{meta, markdown, html, images:[{filename, mime, alt, hero, base64}]}`. If you set a secret, it adds an
`x-chaucer-signature: sha256=<HMAC of body>` header.

## Images and the law

Chaucer keeps a credit for every frame (video title, channel, timestamp link) and adds it to the
caption. Frames from other people's videos are still their copyrighted work, and downloading from
YouTube may go against its Terms of Service. Use it with your own videos, videos you have permission to use,
or where you're confident fair use / fair dealing applies. You decide what gets published.

## Where things live

```
data/settings.json          settings (secrets are kept here; file is chmod 600)
data/secrets/               ChatGPT + Google tokens
data/jobs/<id>/job.json     each post: sources, outline, draft, image choices, log
data/jobs/<id>/images/      chosen frames, alternates, and the contact sheets the model saw
```

Downloaded videos go to `data/jobs/<id>/tmp/` and are deleted right after frame picking, even if something fails.
Local video files you point to are never deleted.

## Adding more video sources later

`chaucer/video.py` uses yt-dlp, which already supports Vimeo, TikTok, X, Instagram, Facebook and
1,000+ other sites, so most links work as they are. A local file path in the Videos box also works.
