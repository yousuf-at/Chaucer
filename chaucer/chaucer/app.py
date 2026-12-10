"""Chaucer local web app (FastAPI). Run: python run.py → http://127.0.0.1:8765"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import chatgpt_auth, llm, pipeline, templates_lib, updater
from .config import DATA_DIR, TEMPLATES_DIR, WEB_DIR, code_version, load_settings, redacted, save_settings, strip_unchanged_secrets
from .exporters import cms, gdocs, hero_file, image_alts, markdown_zip, safe_name, word_file

app = FastAPI(title="Chaucer")
DESKTOP = os.environ.get("CHAUCER_DESKTOP") == "1"


@app.on_event("startup")
def recover_interrupted_jobs():
    """Jobs that were mid-run when the app closed can't continue: mark them so they can be retried."""
    for j in pipeline.list_jobs():
        if j["status"] in ("running", "queued"):
            job = pipeline.load_job(j["id"])
            job["status"], job["error"] = "error", "Stopped because Chaucer was closed."
            pipeline.save_job(job)


def _done_page(what: str) -> HTMLResponse:
    """Shown in the browser after a sign-in when running as the desktop app."""
    return HTMLResponse(f"""<!doctype html><meta charset=utf-8><title>Connected</title>
<body style="font:17px system-ui;max-width:30rem;margin:18vh auto;color:#1d1b16;background:#f6f4ef">
<h2 style="font-family:Georgia,serif">{what} connected ✓</h2>
<p>You can close this tab and go back to Chaucer.</p></body>""")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Block cross-site requests from other web pages to this local server."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin request blocked"}, status_code=403)
    return await call_next(request)


def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _job(job_id: str) -> dict:
    try:
        return pipeline.load_job(job_id)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Job not found")


@app.exception_handler(chatgpt_auth.AuthError)
async def auth_error(_req, e: chatgpt_auth.AuthError):
    return JSONResponse({"detail": e.message, "code": e.code}, status_code=401)


@app.exception_handler(llm.LLMError)
async def llm_error(_req, e: llm.LLMError):
    return JSONResponse({"detail": str(e)}, status_code=502)


@app.middleware("http")
async def no_stale_files(request: Request, call_next):
    """The app window keeps a disk cache between versions; make it re-check every file
    so an update never shows an old stylesheet or script with a new page."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


@app.get("/", response_class=HTMLResponse)
def index():
    v = code_version()
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for asset in ("style.css", "app.js", "icon.png"):    # version-stamped URLs bypass any old cache
        html = html.replace(f"/static/{asset}", f"/static/{asset}?v={v}")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------ status / settings

@app.get("/api/status")
def api_status(request: Request):
    s = load_settings()
    from .video import js_runtime_name
    return {"settings": redacted(s), "chatgpt": chatgpt_auth.status(), "google": gdocs.status(),
            "host_ok": request.url.hostname == "127.0.0.1", "js_runtime": js_runtime_name(),
            "data_dir": str(DATA_DIR), "templates_dir": str(TEMPLATES_DIR), "version": code_version()}


@app.post("/api/settings")
async def api_settings(request: Request):
    body = await request.json()
    return {"settings": redacted(save_settings(strip_unchanged_secrets(body)))}


@app.get("/api/models")
def api_models():
    return {"models": llm.list_models()}


# ------------------------------------------------------------ ChatGPT sign-in

@app.get("/auth/chatgpt/start")
def chatgpt_start(request: Request, reconsent: bool = False):
    if request.url.hostname != "127.0.0.1":
        port = request.url.port or 80
        return RedirectResponse(f"http://127.0.0.1:{port}/auth/chatgpt/start")
    try:
        return RedirectResponse(chatgpt_auth.begin(_base(request), reconsent))
    except chatgpt_auth.AuthError as e:
        return HTMLResponse(f"<h2>Couldn't start ChatGPT sign-in</h2><p>{e.message}</p><p><a href='/#settings'>Back</a></p>",
                            status_code=502)


@app.get(chatgpt_auth.CALLBACK_PATH)
def chatgpt_callback(request: Request):
    try:
        chatgpt_auth.complete(dict(request.query_params))
        return _done_page("ChatGPT") if DESKTOP else RedirectResponse("/#settings?chatgpt=connected")
    except chatgpt_auth.AuthError as e:
        return HTMLResponse(f"<h2>ChatGPT sign-in failed</h2><p>{e.message}</p><p><a href='/'>Back to Chaucer</a></p>",
                            status_code=400)


@app.post("/api/chatgpt/signout")
def chatgpt_signout():
    chatgpt_auth.sign_out()
    return chatgpt_auth.status()


# ------------------------------------------------------------ Google

@app.post("/api/google/client")
async def google_client(file: UploadFile = File(...)):
    try:
        gdocs.save_client(await file.read())
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(400, str(e))
    return gdocs.status()


@app.get("/auth/google/start")
def google_start(request: Request):
    try:
        return RedirectResponse(gdocs.begin(_base(request)))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get(gdocs.CALLBACK_PATH)
def google_callback(request: Request, state: str = ""):
    try:
        gdocs.complete(str(request.url), state)
    except Exception as e:
        return HTMLResponse(f"<h2>Google sign-in failed</h2><p>{e}</p><a href='/'>Back</a>", status_code=400)
    return _done_page("Google Drive") if DESKTOP else RedirectResponse("/#settings?google=connected")


@app.post("/api/google/disconnect")
def google_disconnect():
    gdocs.disconnect()
    return gdocs.status()


# ------------------------------------------------------------ updates

@app.get("/api/update")
def update_status():
    return updater.status()


@app.post("/api/update")
async def update_install(request: Request):
    """Install from a local zip path (desktop file picker) or an uploaded zip (browser)."""
    ctype = request.headers.get("content-type", "")
    tmp = None
    try:
        if ctype.startswith("multipart/"):
            form = await request.form()
            f = form.get("file")
            if not f:
                raise HTTPException(400, "No file")
            tmp = Path(tempfile.mkstemp(suffix=".zip")[1])
            tmp.write_bytes(await f.read())
            path = tmp
        else:
            path = (await request.json()).get("path", "")
        return updater.install(path)
    except updater.UpdateError as e:
        raise HTTPException(400, str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Update failed: {type(e).__name__}: {e}")
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


@app.get("/api/update/check")
def update_check():
    return {**updater.check_folder(), **updater.status()}


@app.post("/api/update/from-folder")
def update_from_folder():
    try:
        return updater.install_from_folder()
    except updater.UpdateError as e:
        raise HTTPException(400, str(e))


@app.post("/api/update/folder")
async def update_set_folder(request: Request):
    folder = str((await request.json()).get("folder", "")).strip()
    if folder and not Path(folder).expanduser().is_dir():
        raise HTTPException(400, "That folder doesn't exist.")
    save_settings({"update_folder": folder})
    return updater.check_folder()


@app.post("/api/update/revert")
def update_revert():
    return updater.revert()


# ------------------------------------------------------------ templates

@app.get("/api/templates")
def tpl_list():
    return {"templates": templates_lib.list_templates()}


@app.get("/api/templates/{tid}")
def tpl_get(tid: str):
    try:
        return templates_lib.get_template(tid)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Template not found")


@app.post("/api/templates")
@app.put("/api/templates/{tid}")
async def tpl_save(request: Request, tid: str | None = None):
    body = await request.json()
    try:
        return templates_lib.save_template(tid, body.get("yaml", ""), body.get("instructions", ""),
                                           body.get("example", ""))
    except Exception as e:
        raise HTTPException(400, f"Template not saved: {e}")


@app.get("/api/templates/{tid}/form")
def tpl_form(tid: str):
    try:
        return templates_lib.get_form(tid)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Template not found")


@app.post("/api/templates-form")
@app.put("/api/templates/{tid}/form")
async def tpl_form_save(request: Request, tid: str | None = None):
    try:
        t = templates_lib.save_form(tid, await request.json())
    except Exception as e:
        raise HTTPException(400, f"Template not saved: {e}")
    return {"id": t["id"], "name": t["name"]}


@app.delete("/api/templates/{tid}")
def tpl_delete(tid: str):
    templates_lib.delete_template(tid)
    return {"ok": True}


# ------------------------------------------------------------ jobs

@app.get("/api/jobs")
def jobs_list():
    return {"jobs": pipeline.list_jobs()}


@app.post("/api/jobs")
async def jobs_create(template_id: str = Form(...), brief: str = Form(""), sources: str = Form(""),
                      videos: str = Form(""), options: str = Form("{}"), local_files: str = Form(""),
                      files: list[UploadFile] = File(default=[])):
    uploaded = []
    for line in local_files.splitlines():          # paths picked with the desktop file dialog
        p = Path(line.strip())
        if line.strip() and p.is_file():
            tmp = Path(tempfile.mkstemp(prefix="bs-up-")[1])
            shutil.copyfile(p, tmp)
            uploaded.append((p.name, tmp))
    for f in files:
        if not f.filename:
            continue
        tmp = Path(tempfile.mkstemp(prefix="bs-up-")[1])
        tmp.write_bytes(await f.read())
        uploaded.append((f.filename, tmp))
    try:
        job = pipeline.create_job(template_id, brief, sources.splitlines(), videos.splitlines(),
                                  uploaded, json.loads(options or "{}"))
    except FileNotFoundError:
        raise HTTPException(400, "Unknown template")
    pipeline.start(job["id"])
    return {"id": job["id"]}


@app.get("/api/jobs/{job_id}")
def jobs_get(job_id: str):
    job = _job(job_id)
    job["word_count"] = pipeline.word_count(job.get("draft", ""))
    return job


@app.delete("/api/jobs/{job_id}")
def jobs_delete(job_id: str):
    _job(job_id)
    pipeline.delete_job(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/rerun")
async def jobs_rerun(job_id: str, request: Request):
    body = await request.json()
    stage = body.get("from_stage", "sources")
    if stage not in ("sources", "outline", "draft", "images"):
        raise HTTPException(400, "Bad stage")
    if _job(job_id)["status"] == "running":
        raise HTTPException(409, "Job is already running")
    pipeline.start(job_id, stage)
    return {"ok": True}


@app.put("/api/jobs/{job_id}/draft")
async def jobs_save_draft(job_id: str, request: Request):
    body = await request.json()
    job = _job(job_id)
    if "draft" in body:
        job["draft"] = body["draft"]
    if isinstance(body.get("meta"), dict):
        job["meta"].update({k: str(v) for k, v in body["meta"].items()
                            if k in ("title", "slug", "meta_description", "excerpt")})
    pipeline.save_job(job)
    return {"ok": True, "word_count": pipeline.word_count(job["draft"])}


@app.post("/api/jobs/{job_id}/revise")
async def jobs_revise(job_id: str, request: Request):
    body = await request.json()
    if not body.get("feedback", "").strip():
        raise HTTPException(400, "Write some feedback first")
    if _job(job_id)["status"] == "running":
        raise HTTPException(409, "Job is busy")
    threading.Thread(target=pipeline.revise, args=(job_id, body["feedback"]), daemon=True).start()
    return {"ok": True}


@app.post("/api/jobs/{job_id}/images/{slot}")
async def jobs_image(job_id: str, slot: str, request: Request):
    body = await request.json()
    job = _job(job_id)
    s = job["images"].get(slot)
    if not s:
        raise HTTPException(404, "No such image slot")
    if body.get("action") == "use_alternate" and s.get("chosen"):
        i = int(body["index"])
        alt = s["alternates"][i]
        old = s["chosen"]
        s["chosen"] = {**alt, "alt": old.get("alt", ""), "caption": old.get("caption", "")}
        s["alternates"][i] = {k: v for k, v in old.items() if k not in ("alt", "caption")}
    elif body.get("action") == "remove":
        s["chosen"], s["status"] = None, "removed"
    elif body.get("action") == "edit" and s.get("chosen"):
        for k in ("alt", "caption"):
            if k in body:
                s["chosen"][k] = str(body[k])
    pipeline.save_job(job)
    return s


@app.get("/api/jobs/{job_id}/preview")
def jobs_preview(job_id: str):
    job = _job(job_id)
    md = pipeline.render_markdown(job, image_prefix=f"/api/jobs/{job_id}/files/")
    return {"markdown": md, "html": cms.to_html(md)}


@app.get("/api/jobs/{job_id}/files/{rel:path}")
def jobs_file(job_id: str, rel: str):
    d = pipeline.job_dir(job_id).resolve()
    p = (d / rel).resolve()
    if d not in p.parents or not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)


# ------------------------------------------------------------ export / publish

@app.get("/api/jobs/{job_id}/export/markdown")
def export_md(job_id: str):
    job = _job(job_id)
    name = safe_name(job["meta"].get("title"))
    return Response(markdown_zip(job), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


@app.get("/api/jobs/{job_id}/export/docx")
def export_docx(job_id: str):
    path = word_file(_job(job_id))
    return FileResponse(path, filename=path.name,
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@app.post("/api/jobs/{job_id}/publish/{target}")
def publish(job_id: str, target: str):
    job = _job(job_id)
    s = load_settings()
    d = pipeline.job_dir(job_id)
    md = pipeline.render_markdown(job)
    try:
        if target == "gdocs":
            res = gdocs.upload_as_doc(word_file(job), job["meta"].get("title", ""), s["google"].get("folder_id", ""))
        elif target == "payload":
            res = cms.publish_payload(md, d, job["meta"], hero_file(job), s["payload"], image_alts(job))
        elif target == "wordpress":
            res = cms.publish_wordpress(md, d, job["meta"], hero_file(job), s["wordpress"], image_alts(job))
        elif target == "webhook":
            res = cms.publish_webhook(md, d, job["meta"], hero_file(job), s["webhook"], image_alts(job))
        else:
            raise HTTPException(404, "Unknown target")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, str(e))
    job.setdefault("published", []).append({"target": target, **res})
    pipeline.save_job(job)
    return res
