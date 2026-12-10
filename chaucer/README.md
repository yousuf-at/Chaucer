# Chaucer

*Named after Geoffrey Chaucer, the father of English literature.*

A desktop app (Windows and macOS) that drafts blog posts from **templates** (structure + dos and don'ts), **sources**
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

## Look and feel

Chaucer has a light and a dark theme. Switch between them with the sun and moon buttons at the bottom of
the sidebar. It starts in your system's setting and remembers your choice.

## Get the app

Chaucer is a normal desktop app with its own window and icon. ffmpeg and Deno (which yt-dlp needs
for YouTube) are bundled inside it, so there's nothing else to install.

### Option A: let GitHub build the installers (no tools needed on your computer)

1. Create a GitHub repository and upload this folder to it, including the hidden `.github` folder.
2. Open the repo's **Actions** tab, choose **Build desktop app**, then click **Run workflow**.
3. After about 10 minutes, download **Chaucer-Windows** (`Chaucer-Setup.exe`) and/or **Chaucer-macOS**
   (`Chaucer.dmg`) from the finished run. If you push a tag such as `v0.2.0`, the workflow also attaches
   both to a GitHub Release.

### Option B: build on your own computer

You need Python 3.10+ for this.
- **Windows:** double-click `packaging\build_windows.bat`. This gives you `dist\Chaucer\Chaucer.exe`, plus
  `dist\Chaucer-Setup.exe` if [Inno Setup](https://jrsoftware.org/isdl.php) is installed.
- **macOS:** run `packaging/build_mac.sh`. This gives you `dist/Chaucer.app` and `dist/Chaucer.dmg`.

### First launch

The app isn't code-signed, so both systems warn you the first time you open it:
- **Windows SmartScreen:** click **More info**, then **Run anyway**.
- **macOS:** right-click Chaucer.app, choose **Open**, then click **Open**. On newer macOS versions you may
  instead need System Settings → Privacy & Security → **Open Anyway**.

Windows uses the Edge WebView2 component to draw the window. It's already part of Windows 10 and 11.

### Run from source (for development)

Run `start.bat` or `./start.sh` to open the desktop window, or `python run.py --browser` to use the same
app in a browser tab.

## Updating Chaucer

You build or install the app **once**. After that, an update works like this:

1. **Extract the new Chaucer.zip into the same place as before**, replacing the old files.
2. That's it. Chaucer installs it by itself:
   - If Chaucer is **closed**, it starts on the new version the next time you open it.
   - If Chaucer is **open**, a bar appears within a few seconds saying *Chaucer X is ready*. Click
     **Update & restart**.

Chaucer watches the folder you built it from. You can see or change that folder in
**Settings → Updates → Update folder**. Use Change… if you move the project or used the GitHub build.
It doesn't matter whether you extract to the folder itself or to its parent: if Windows' "Extract All"
adds an extra `chaucer` folder level, Chaucer looks inside that too. It waits until extraction has
finished before installing.

Your posts, settings, sign-ins and templates aren't touched. Any new starter templates in an update are
added alongside yours, and your edited templates are never overwritten. The built app in `dist\` also
stays where it is when you extract over the folder.

You can also skip extracting: **Settings → Updates → Install from zip…** takes the zip directly.

**Safety checks**
- Chaucer ignores or refuses anything that isn't a Chaucer update, has a code error, or isn't newer
  than the version you already have.
- If an update installs but fails to start, Chaucer automatically goes back to the version you had
  before and shows the error in Settings → Updates.
- **Go back to built-in version** in Settings undoes all installed updates.

**When you'd need to rebuild:** only when an update adds a new component the app doesn't already
contain, such as a new library. Chaucer checks for this (`min_shell` in `version.json`). Instead of
installing, the update bar tells you to run `build_windows.bat` once in the folder. Everyday changes like new features, fixes, prompts, UI changes and
new publishing targets don't need this.

**How it works:** the installed app is a fixed "shell" (Python, all libraries, ffmpeg, Deno and the
window). Chaucer's own code (`chaucer/`, `web/`, `templates/`, `version.json`) ships as plain files.
Updates are unpacked into `<your data folder>/code/<version>/`, and the launcher (`run.py`) picks the
newest one that works with your shell each time Chaucer starts.

## Connect ChatGPT

Settings → **Sign in with ChatGPT**. Your normal browser opens, because OpenAI and Google don't allow
sign-in inside app windows. Approve **"Use your ChatGPT plan"**, close the tab, and Chaucer notices
on its own that you're connected.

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

Each template is a folder in your templates folder (Settings → **Open templates folder**). You can edit
templates in the app or directly on disk:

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

## Where your work is saved

Everything you make is kept in your computer's app-data folder, separate from the app itself:

| | Folder |
|---|---|
| Windows | `%APPDATA%\Chaucer` |
| macOS | `~/Library/Application Support/Chaucer` |

```
settings.json        your settings (API keys/passwords stored here, readable only by your user)
secrets/             ChatGPT + Google sign-ins
templates/           your templates (the 3 starters are copied here on first launch)
jobs/<id>/job.json   each post: sources, outline, draft, edits, image choices, publish history
jobs/<id>/images/    chosen frames, alternates, and the contact sheets the model saw
```

Installing a new version, reinstalling or uninstalling never touches this folder. To back up or move to
another computer, copy the folder. Settings → **Your data** shows its location and has a button to open it.

If you close Chaucer while a post is being drafted, that post is marked "stopped". Open it and click
**Retry** to continue from the stage where it stopped.

Downloaded videos are stored temporarily inside the post's folder and deleted right after frame picking,
even if something fails. Local video files you add are never deleted.

## If something goes wrong

Chaucer writes a log, since the app has no console window:

| | Log folder |
|---|---|
| Windows | `%APPDATA%\Chaucer\logs` |
| macOS | `~/Library/Application Support/Chaucer/logs` |

`chaucer.log` has normal errors and `crash.log` has hard crashes. If Chaucer won't open, it shows a page
with this location instead of an empty window. Send the files along when reporting a problem.

## Adding more video sources later

`chaucer/video.py` uses yt-dlp, which already supports Vimeo, TikTok, X, Instagram, Facebook and
1,000+ other sites, so most links work as they are. A local file path in the Videos box also works.
