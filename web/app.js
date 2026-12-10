// Chaucer UI: tiny hash router, no build step.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const view = $("#view");
let state = { status: null, pollTimer: null, jobTab: "preview", localFiles: [] };
// Running inside the desktop window? (pywebview exposes window.pywebview.api)
const desktop = () => !!(window.pywebview && window.pywebview.api);
const bridge = () => window.pywebview.api;

// In the desktop app: open web links and sign-ins in the real browser, save exports via a Save dialog.
document.addEventListener("click", async e => {
  const a = e.target.closest("a[href]");
  if (!a || !desktop()) return;
  const href = a.getAttribute("href");
  if (href.includes("/export/")) {
    e.preventDefault();
    const r = await bridge().save_export(href);
    if (r.ok) toast("Saved to " + r.path); else if (!r.cancelled) toast(r.error || "Couldn't save", true);
  } else if (href.startsWith("/auth/")) {
    e.preventDefault();
    await bridge().open_external(href);
    toast("Finish signing in in your browser, then come back here.");
    waitForSignIn();
  } else if (a.target === "_blank" || /^https?:/.test(href)) {
    e.preventDefault();
    bridge().open_external(href);
  }
});
function waitForSignIn() {
  const before = JSON.stringify([state.status?.chatgpt?.connected, state.status?.google?.connected]);
  let n = 0;
  const t = setInterval(async () => {
    const s = await api("/api/status");
    if (JSON.stringify([s.chatgpt.connected, s.google.connected]) !== before || ++n > 150) {
      clearInterval(t); if (n <= 150) toast("Connected"); route();
    }
  }, 2000);
}

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.json !== undefined) { o.body = JSON.stringify(o.json); o.headers = { "content-type": "application/json" }; delete o.json; }
  const r = await fetch(path, o);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.detail) || r.statusText);
  return data;
}
function toast(msg, bad = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : "");
  clearTimeout(t._h); t._h = setTimeout(() => t.className = "", 3800);
}
const when = ts => new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

// ------------------------------------------------------------------ chrome
async function refreshStatus() {
  state.status = await api("/api/status");
  const s = state.status, prov = s.settings.llm_provider;
  let html;
  if (prov === "chatgpt") html = s.chatgpt.connected
    ? `<span class="dot" style="background:var(--ok)"></span>ChatGPT: ${esc(s.chatgpt.email || "connected")}`
    : `<span class="dot" style="background:var(--bad)"></span><a href="#settings">Sign in with ChatGPT</a>`;
  else html = `<span class="dot" style="background:var(--warn)"></span>Model: ${prov === "mock" ? "offline mock" : "OpenAI API key"}`;
  $("#connBadge").innerHTML = html + (s.version ? `<div style="margin-top:4px">Chaucer ${esc(s.version)}</div>` : "");
}
async function refreshJobs(activeId) {
  const { jobs } = await api("/api/jobs");
  $("#jobList").innerHTML = jobs.map(j => `<a href="#job/${j.id}" class="${j.id === activeId ? "on" : ""}">
    ${esc(j.title || "Untitled")}<small>${esc(j.template || "")} · ${j.status === "running" ? "⏳ " + esc(j.stage) : esc(j.status)} · ${when(j.created)}</small></a>`).join("")
    || `<div class="muted small" style="padding:4px 10px">No posts yet.</div>`;
}
function setNav(key) { document.querySelectorAll("[data-nav]").forEach(a => a.classList.toggle("on", a.dataset.nav === key)); }

// ------------------------------------------------------------------ router
async function route() {
  clearInterval(state.pollTimer);
  const h = location.hash.slice(1) || "new";
  const [page, arg] = h.split(/[/?]/);
  setNav(page);
  try {
    await refreshStatus();
    await refreshJobs(page === "job" ? arg : null);
    if (page === "job") return renderJob(arg);
    if (page === "templates") return renderTemplates(arg);
    if (page === "settings") return renderSettings();
    return renderNew();
  } catch (e) { view.innerHTML = `<div class="card">Error: ${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ new post
async function renderNew() {
  const { templates } = await api("/api/templates");
  const s = state.status;
  const warn = s.settings.llm_provider === "chatgpt" && !s.chatgpt.connected
    ? `<div class="warnbox">You're not signed in with ChatGPT yet. <a href="#settings">Go to Settings</a> to connect your account.</div>` : "";
  view.innerHTML = `
  <h1>New post</h1><p class="sub">Pick a template, point it at your sources and videos, and Chaucer drafts the post with frames from the videos.</p>
  ${warn}
  <div class="card">
    <label>Template</label>
    <div class="tpl-grid" id="tplGrid">${templates.map((t, i) => `
      <div class="tpl ${i === 0 ? "on" : ""}" data-id="${esc(t.id)}"><b>${esc(t.name)}</b><span>${esc(t.description)}</span></div>`).join("")}
    </div>
    <label>Brief <small>— topic, angle, keywords, anything the template doesn't cover</small></label>
    <textarea id="brief" placeholder="e.g. How to set up a home espresso workflow under $500. Target keyword: 'beginner espresso setup'. Mention grind size and dialing in."></textarea>
    <div class="row">
      <div><label>Sources <small>— one URL per line (articles, PDFs, YouTube for transcripts)</small></label>
        <textarea id="sources" placeholder="https://…"></textarea></div>
      <div><label>Videos for images <small>— one YouTube URL (or local file path) per line</small></label>
        <textarea id="videos" placeholder="https://www.youtube.com/watch?v=…"></textarea></div>
    </div>
    ${desktop() ? `<div class="btns" style="margin-top:8px"><button class="btn alt small" id="addVid">＋ Add video files from this computer</button></div>` : ""}
    <label>Files <small>— PDF, Word, text or Markdown notes</small></label>
    ${desktop() ? `<div class="btns" style="margin-top:0"><button class="btn alt small" id="addFiles">＋ Add files…</button></div><div id="fileList" class="small muted" style="margin-top:6px"></div>`
      : `<input type="file" id="files" multiple accept=".pdf,.docx,.txt,.md,.html">`}
    <details style="margin-top:14px"><summary>Options</summary>
      <label class="check"><input type="checkbox" id="optTranscripts" checked> Use the videos' transcripts as research sources too</label>
      <label class="check"><input type="checkbox" id="optReview" checked> Editor pass: check the draft against the template's dos and don'ts</label>
      <label class="check"><input type="checkbox" id="optSources" checked> Add a "Sources" list at the end</label>
      <label>Transcript language code</label><input type="text" id="optLang" value="en" style="max-width:120px">
    </details>
    <div class="btns"><button class="btn accent" id="go">Create draft</button></div>
  </div>`;
  let tpl = templates[0]?.id;
  state.localFiles = [];
  if (desktop()) {
    const showFiles = () => $("#fileList").innerHTML = state.localFiles.map(f => esc(f.split(/[\\/]/).pop())).join(" · ");
    $("#addFiles").onclick = async () => { const picked = await bridge().pick_files("sources");
      state.localFiles = [...new Set([...state.localFiles, ...picked])]; showFiles(); };
    $("#addVid").onclick = async () => { const picked = await bridge().pick_files("videos");
      const ta = $("#videos"); ta.value = [ta.value.trim(), ...picked].filter(Boolean).join("\n"); };
  }
  $("#tplGrid").onclick = e => { const c = e.target.closest(".tpl"); if (!c) return;
    document.querySelectorAll(".tpl").forEach(x => x.classList.remove("on")); c.classList.add("on"); tpl = c.dataset.id; };
  $("#go").onclick = async () => {
    if (!tpl) return toast("Create a template first", true);
    const fd = new FormData();
    fd.append("template_id", tpl); fd.append("brief", $("#brief").value);
    fd.append("sources", $("#sources").value); fd.append("videos", $("#videos").value);
    fd.append("options", JSON.stringify({ use_transcripts_as_sources: $("#optTranscripts").checked,
      self_review: $("#optReview").checked, append_sources: $("#optSources").checked, language: $("#optLang").value || "en" }));
    if (desktop()) fd.append("local_files", state.localFiles.join("\n"));
    else for (const f of $("#files").files) fd.append("files", f);
    $("#go").disabled = true;
    try { const { id } = await api("/api/jobs", { method: "POST", body: fd }); location.hash = "job/" + id; }
    catch (e) { toast(e.message, true); $("#go").disabled = false; }
  };
}

// ------------------------------------------------------------------ job
async function renderJob(id) {
  const job = await api(`/api/jobs/${id}`);
  const running = job.status === "running" || job.status === "queued";
  const log = job.log.map(l => esc(l.msg)).join("\n");
  view.innerHTML = `
    <h1>${esc(job.meta?.title || "Drafting…")}</h1>
    <p class="sub">${esc(job.template_name)} · <span class="status ${esc(job.status)}">${running ? "working: " + esc(job.stage) : esc(job.status)}</span>
      ${job.word_count ? ` · ${job.word_count} words` : ""} · <a href="#" id="delJob">delete</a></p>
    ${job.error ? `<div class="warnbox"><b>Stopped:</b> ${esc(job.error)}
       <div class="btns"><button class="btn small" data-rerun="${retryStage(job)}">Retry from ${retryStage(job)}</button></div></div>` : ""}
    ${running || !job.draft ? `<div class="log" id="log">${log}</div>` : renderJobDone(job, log)}`;
  $("#delJob").onclick = async e => { e.preventDefault(); if (!confirm("Delete this post and its images?")) return;
    await api(`/api/jobs/${id}`, { method: "DELETE" }); location.hash = "new"; };
  view.querySelectorAll("[data-rerun]").forEach(b => b.onclick = async () => {
    try { await api(`/api/jobs/${id}/rerun`, { method: "POST", json: { from_stage: b.dataset.rerun } }); route(); }
    catch (e) { toast(e.message, true); } });
  if (running) {
    const l = $("#log"); if (l) l.scrollTop = l.scrollHeight;
    state.pollTimer = setInterval(async () => {
      const j = await api(`/api/jobs/${id}`);
      if (j.status !== "running" && j.status !== "queued") return route();
      const l = $("#log"); if (l) { l.textContent = j.log.map(x => x.msg).join("\n"); l.scrollTop = l.scrollHeight; }
    }, 1500);
  } else if (job.draft) wireJobDone(job);
}
function retryStage(job) {
  return ({ sources: "sources", videos: "sources", outline: "outline", draft: "draft", review: "draft", images: "images" })[job.stage] || "sources";
}

function renderJobDone(job, log) {
  const tabs = [["preview", "Preview"], ["edit", "Edit"], ["images", `Images (${Object.values(job.images).filter(s => s.chosen).length}/${Object.keys(job.images).length})`],
    ["sources", "Sources"], ["export", "Export & publish"], ["log", "Log"]];
  return `<div class="tabs">${tabs.map(([k, n]) => `<button data-tab="${k}" class="${state.jobTab === k ? "on" : ""}">${n}</button>`).join("")}</div>
    <div id="tab" style="padding-top:18px"></div><script type="text/plain" id="logText">${log}</script>`;
}

function wireJobDone(job) {
  view.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => { state.jobTab = b.dataset.tab; renderJob(job.id); });
  const tab = $("#tab"), id = job.id;
  const t = state.jobTab;
  if (t === "preview") {
    tab.innerHTML = `<iframe id="pv" sandbox style="width:100%;border:0;min-height:70vh;background:transparent"></iframe>
      ${job.review_issues?.length ? `<div class="card small"><b>Editor pass fixed:</b><ul class="issues">${job.review_issues.map(i => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}`;
    api(`/api/jobs/${id}/preview`).then(p => {
      const css = `<style>body{font:18px/1.7 Georgia,serif;max-width:720px;margin:0 auto;color:#1d1b16}h1{font-size:34px;line-height:1.2}h2{font-size:25px;margin-top:34px}
        img{max-width:100%;border-radius:8px;display:block;margin:18px 0 4px}em{color:#6d685c;font-size:15px}a{color:#b4441f}
        table{border-collapse:collapse;font:14px system-ui}td,th{border:1px solid #e3ded2;padding:6px 10px}</style>`;
      const f = $("#pv"); f.srcdoc = css + p.html;
      f.onload = () => { try { f.style.height = (f.contentDocument?.body?.scrollHeight || 1200) + 60 + "px"; } catch { f.style.height = "1800px"; } };
    });
  } else if (t === "edit") {
    const m = job.meta || {};
    tab.innerHTML = `<div class="card">
      <div class="row"><div><label>Title</label><input type="text" id="mTitle" value="${esc(m.title)}"></div>
        <div><label>Slug</label><input type="text" id="mSlug" value="${esc(m.slug)}"></div></div>
      <label>Meta description <small id="mdLen"></small></label><input type="text" id="mDesc" value="${esc(m.meta_description)}">
      <label>Excerpt</label><input type="text" id="mEx" value="${esc(m.excerpt)}">
      <label>Post (Markdown) <small>— keep the {{IMAGE:…}} lines where images go</small></label>
      <textarea class="code" id="draft" style="min-height:520px">${esc(job.draft)}</textarea>
      <div class="btns"><button class="btn" id="save">Save</button></div></div>
      <div class="card"><label style="margin-top:0">Ask for a revision <small>— e.g. "make the intro punchier", "add a section on cost", "shorten step 3"</small></label>
      <textarea id="fb"></textarea><div class="btns"><button class="btn accent" id="rev">Revise draft</button>
      <button class="btn alt" data-rerun="draft">Rewrite from outline</button><button class="btn alt" data-rerun="outline">Re-plan & rewrite</button></div></div>`;
    const len = () => $("#mdLen").textContent = `— ${$("#mDesc").value.length}/155`; len(); $("#mDesc").oninput = len;
    $("#save").onclick = async () => {
      try { const r = await api(`/api/jobs/${id}/draft`, { method: "PUT", json: { draft: $("#draft").value,
        meta: { title: $("#mTitle").value, slug: $("#mSlug").value, meta_description: $("#mDesc").value, excerpt: $("#mEx").value } } });
        toast(`Saved · ${r.word_count} words`); } catch (e) { toast(e.message, true); } };
    $("#rev").onclick = async () => {
      try { await api(`/api/jobs/${id}/revise`, { method: "POST", json: { feedback: $("#fb").value } }); route(); }
      catch (e) { toast(e.message, true); } };
    tab.querySelectorAll("[data-rerun]").forEach(b => b.onclick = async () => {
      if (!confirm("This replaces the current draft. Continue?")) return;
      await api(`/api/jobs/${id}/rerun`, { method: "POST", json: { from_stage: b.dataset.rerun } }); route(); });
  } else if (t === "images") {
    const slots = Object.entries(job.images);
    tab.innerHTML = slots.length ? `<div class="btns" style="margin:0 0 14px"><button class="btn alt small" data-rerun="images">Re-pick all images (downloads videos again)</button></div>
      <div class="imgs">${slots.map(([sid, s]) => {
      const c = s.chosen, src = f => `/api/jobs/${id}/files/${f}`;
      return `<div class="slot"><div>${c ? `<img class="main" src="${src(c.file)}">` : `<div class="muted small" style="padding:40px 10px;text-align:center;background:#f3efe6;border-radius:8px">${s.status === "no_match" ? "No matching moment found" : s.status === "removed" ? "Removed" : "No image"}</div>`}
        ${s.alternates?.length ? `<div class="small muted" style="margin-top:8px">Alternates: click to swap</div><div class="alts">${s.alternates.map((a, i) => `<img src="${src(a.file)}" data-slot="${sid}" data-i="${i}" title="${esc(a.timestamp)}">`).join("")}</div>` : ""}</div>
        <div><b>${esc(sid)}</b><span class="pill">${esc(s.status)}</span><div class="small muted">${esc(s.section)}: ${esc(s.brief)}</div>
        ${c ? `<label>Alt text</label><input type="text" data-alt="${sid}" value="${esc(c.alt)}">
          <label>Caption</label><input type="text" data-cap="${sid}" value="${esc(c.caption)}">
          <p class="small muted">From <a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.video_title)}</a> at ${esc(c.timestamp)}</p>
          <div class="btns"><button class="btn small" data-savecap="${sid}">Save text</button><button class="btn small alt" data-rm="${sid}">Remove image</button>
          <a class="btn small alt" href="/api/jobs/${id}/files/images/${sid}-sheet.jpg" target="_blank">See all candidates</a></div>` : ""}</div></div>`;
    }).join("")}</div>` : `<p class="muted">No image slots in this post (no videos were supplied, or the outline didn't call for images).</p>`;
    const post = (sid, body) => api(`/api/jobs/${id}/images/${sid}`, { method: "POST", json: body });
    tab.querySelectorAll(".alts img").forEach(im => im.onclick = async () => { await post(im.dataset.slot, { action: "use_alternate", index: +im.dataset.i }); renderJob(id); });
    tab.querySelectorAll("[data-rm]").forEach(b => b.onclick = async () => { await post(b.dataset.rm, { action: "remove" }); renderJob(id); });
    tab.querySelectorAll("[data-savecap]").forEach(b => b.onclick = async () => { const sid = b.dataset.savecap;
      await post(sid, { action: "edit", alt: $(`[data-alt="${sid}"]`).value, caption: $(`[data-cap="${sid}"]`).value }); toast("Saved"); });
    tab.querySelectorAll("[data-rerun]").forEach(b => b.onclick = async () => {
      await api(`/api/jobs/${id}/rerun`, { method: "POST", json: { from_stage: "images" } }); route(); });
  } else if (t === "sources") {
    tab.innerHTML = `<div class="card"><table style="width:100%;border-collapse:collapse;font-size:14px">${job.sources.map(s => `<tr style="border-bottom:1px solid var(--line)">
      <td style="padding:6px 8px"><b>${esc(s.id)}</b></td><td>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>` : esc(s.title)}</td>
      <td class="small muted">${esc(s.kind)}</td><td class="small">${s.error ? `<span style="color:var(--bad)">${esc(s.error)}</span>` : s.chars.toLocaleString() + " chars"}</td></tr>`).join("")}</table></div>
      ${job.videos.length ? `<h2>Videos</h2><div class="card small">${job.videos.map(v => `<div>${esc(v.id)} · ${esc(v.title)} ${v.error ? `<span style="color:var(--bad)">${esc(v.error)}</span>` : `· transcript: ${v.has_transcript ? "yes" : "no"}`}</div>`).join("")}</div>` : ""}`;
  } else if (t === "export") {
    const g = state.status.google, st = state.status.settings;
    const pub = job.published || [];
    tab.innerHTML = `<div class="card"><h2 style="margin-top:0">Download</h2>
      <div class="btns"><a class="btn" href="/api/jobs/${id}/export/docx">Word (.docx)</a>
      <a class="btn alt" href="/api/jobs/${id}/export/markdown">Markdown + images (.zip)</a></div></div>
      <div class="card"><h2 style="margin-top:0">Publish</h2><p class="small muted">CMS targets are created as drafts unless you change that in Settings.</p>
      <div class="btns">
        <button class="btn" data-pub="gdocs" ${g.connected ? "" : "disabled"}>Google Docs</button>
        <button class="btn" data-pub="payload" ${st.payload.base_url ? "" : "disabled"}>Payload CMS</button>
        <button class="btn" data-pub="wordpress" ${st.wordpress.base_url ? "" : "disabled"}>WordPress</button>
        <button class="btn" data-pub="webhook" ${st.webhook.url ? "" : "disabled"}>Webhook</button></div>
      <p class="small muted">Greyed out = not set up yet. <a href="#settings">Settings</a></p>
      ${pub.length ? `<h2>Published</h2>${pub.map(p => `<div class="small">${esc(p.target)} → ${p.url || p.admin_url ? `<a href="${esc(p.url || p.admin_url)}" target="_blank" rel="noopener">${esc(p.url || p.admin_url)}</a>` : "ok"}</div>`).join("")}` : ""}</div>`;
    tab.querySelectorAll("[data-pub]").forEach(b => b.onclick = async () => {
      b.disabled = true; const old = b.textContent; b.textContent = "Publishing…";
      try { const r = await api(`/api/jobs/${id}/publish/${b.dataset.pub}`, { method: "POST" });
        toast("Published"); if (r.url || r.admin_url) window.open(r.url || r.admin_url, "_blank"); renderJob(id); }
      catch (e) { toast(e.message, true); b.disabled = false; b.textContent = old; } });
  } else {
    tab.innerHTML = `<div class="log">${$("#logText").textContent}</div>`;
  }
}

// ------------------------------------------------------------------ templates
async function renderTemplates(tid) {
  const { templates } = await api("/api/templates");
  const blank = { yaml: `name: My template\ndescription: What this kind of post is for.\ntarget_words: 1200\naudience: \ntone: \nimages:\n  min: 2\n  max: 5\n  hero: true\ncitations: inline-links\nsections:\n  - heading: Introduction\n    purpose: Hook and promise.\n  - heading: Main section\n    image: true\n  - heading: Wrap-up\n`,
    instructions: "## Do\n- \n\n## Don't\n- \n", example: "" };
  const t = tid === "new" ? blank : tid ? await api(`/api/templates/${tid}`) : null;
  view.innerHTML = `<h1>Templates</h1><p class="sub">Each template is a folder on your computer: structure in YAML, writing rules in Markdown, and an optional example post for voice.</p>
    <div class="row" style="align-items:flex-start">
      <div style="flex:0 0 240px;min-width:0" class="card">${templates.map(x => `<a href="#templates/${x.id}" style="display:block;padding:6px 0;${x.id === tid ? "font-weight:700" : ""}">${esc(x.name)}</a>`).join("")}
        <div class="btns"><a class="btn small" href="#templates/new">＋ New template</a></div></div>
      <div style="flex:1">${t ? `<div class="card">
        <label style="margin-top:0">template.yaml <small>— name, length, audience, tone, images, sections (heading / purpose / words / image / repeat)</small></label>
        <textarea class="code" id="tYaml">${esc(t.yaml)}</textarea>
        <label>instructions.md <small>— voice, dos and don'ts, banned words</small></label>
        <textarea class="code" id="tIns">${esc(t.instructions)}</textarea>
        <label>example.md <small>— optional sample post; the writer matches its voice, not its content</small></label>
        <textarea class="code" id="tEx" style="min-height:140px">${esc(t.example)}</textarea>
        <div class="btns"><button class="btn" id="tSave">Save template</button>${tid !== "new" ? `<button class="btn alt" id="tDel">Delete</button>` : ""}</div></div>`
        : `<div class="card muted">Choose a template to edit, or create a new one.</div>`}</div></div>`;
  if (!t) return;
  $("#tSave").onclick = async () => {
    try { const r = await api(tid === "new" ? "/api/templates" : `/api/templates/${tid}`, { method: tid === "new" ? "POST" : "PUT",
      json: { yaml: $("#tYaml").value, instructions: $("#tIns").value, example: $("#tEx").value } });
      toast("Template saved"); location.hash = "templates/" + r.id; } catch (e) { toast(e.message, true); } };
  if ($("#tDel")) $("#tDel").onclick = async () => { if (!confirm("Delete this template?")) return;
    await api(`/api/templates/${tid}`, { method: "DELETE" }); location.hash = "templates"; };
}

// ------------------------------------------------------------------ updates
async function renderUpdates(justInstalled) {
  const u = await api("/api/update"), box = $("#updBody");
  if (!box) return;
  const restartBtn = desktop() ? `<button class="btn accent small" id="updRestart">Restart now</button>` : `<span>Close Chaucer and open it again.</span>`;
  box.className = "small";
  box.innerHTML = `
    <p style="margin-top:0">You're on <b>version ${esc(u.version)}</b>${u.running_update ? ` (an installed update; built-in version is ${esc(u.built_in_version)})` : ""}.</p>
    ${u.failed ? `<div class="warnbox">Update ${esc(u.failed.version)} couldn't start, so Chaucer went back to version ${esc(u.version)}. Nothing was lost. Send this error to whoever made the update: <code>${esc(u.failed.error)}</code></div>` : ""}
    ${justInstalled ? `<div class="warnbox" style="background:#e5f3ea;border-color:#a9d4b8"><b>Version ${esc(justInstalled)} is installed.</b> Restart Chaucer to start using it. Your posts and settings stay as they are.<div class="btns">${restartBtn}</div></div>`
      : u.installed && u.installed !== u.version && !u.failed ? `<div class="warnbox">Version ${esc(u.installed)} is installed and will load the next time Chaucer starts.<div class="btns">${restartBtn}</div></div>` : ""}
    <p class="muted" style="margin:0">When you get a new <b>Chaucer.zip</b>, install it here. There's no need to unzip or rebuild anything.</p>
    <div class="btns">
      ${u.can_update ? (desktop() ? `<button class="btn" id="updPick">Install update…</button>`
        : `<label class="btn" style="margin:0">Install update…<input type="file" id="updFile" accept=".zip" hidden></label>`)
        : `<span class="muted">Start Chaucer normally (not as a development server) to install updates.</span>`}
      ${u.running_update ? `<button class="btn alt small" id="updRevert">Go back to built-in version ${esc(u.built_in_version)}</button>` : ""}
    </div>`;
  const busy = async () => (await api("/api/jobs")).jobs.some(j => j.status === "running");
  const done = async r => { toast(`Version ${r.version} installed`); renderUpdates(r.version); };
  const fail = e => toast(e.message, true);
  if ($("#updPick")) $("#updPick").onclick = async () => {
    const [path] = await bridge().pick_files("update");
    if (!path) return;
    $("#updPick").disabled = true; $("#updPick").textContent = "Installing…";
    try { await done(await api("/api/update", { method: "POST", json: { path } })); } catch (e) { fail(e); renderUpdates(); }
  };
  if ($("#updFile")) $("#updFile").onchange = async e => {
    const fd = new FormData(); fd.append("file", e.target.files[0]);
    try { await done(await api("/api/update", { method: "POST", body: fd })); } catch (er) { fail(er); }
  };
  if ($("#updRestart")) $("#updRestart").onclick = async () => {
    if (await busy() && !confirm("A post is still being drafted. Restarting stops it (you can retry it afterwards). Restart anyway?")) return;
    $("#updRestart").disabled = true; $("#updRestart").textContent = "Restarting…";
    await bridge().restart();
  };
  if ($("#updRevert")) $("#updRevert").onclick = async () => {
    if (!confirm(`Go back to version ${u.built_in_version}? This takes effect after a restart.`)) return;
    await api("/api/update/revert", { method: "POST" }); toast("Done. Restart Chaucer to switch back."); renderUpdates();
  };
}

// ------------------------------------------------------------------ settings
async function renderSettings() {
  const s = state.status, st = s.settings, c = s.chatgpt, g = s.google;
  const secret = v => v === "__set__" ? "__set__" : (v || "");
  view.innerHTML = `<h1>Settings</h1><p class="sub">Everything is stored on this computer.</p>
  <div class="card" id="updCard"><h2 style="margin-top:0">Updates</h2><div id="updBody" class="small muted">Checking…</div></div>
  ${!s.js_runtime ? `<div class="warnbox">YouTube downloads need a JavaScript runtime and none was found. Install <a href="https://deno.com" target="_blank">Deno</a> (or Node.js), then restart Chaucer.</div>` : ""}
  ${!s.host_ok && !desktop() ? `<div class="warnbox">Open Chaucer at <a href="http://127.0.0.1:${location.port}/#settings">http://127.0.0.1:${location.port}</a> (not localhost) so the ChatGPT and Google sign-ins can redirect back.</div>` : ""}
  <div class="card"><h2 style="margin-top:0">AI model</h2>
    <label>Provider</label><select id="prov">
      <option value="chatgpt">Sign in with ChatGPT (uses your Plus/Pro plan)</option>
      <option value="openai_api">OpenAI API key</option><option value="mock">Offline mock (testing only)</option></select>
    <div id="cgBox" style="margin-top:14px">${c.connected
      ? `<p><span class="dot" style="background:var(--ok)"></span>Connected as <b>${esc(c.email || c.name || "ChatGPT user")}</b>${c.plan_usage ? "" : " — <span style='color:var(--bad)'>plan usage not granted</span>"}</p>
         <div class="btns"><button class="btn alt small" id="cgOut">Sign out</button><a class="btn alt small" href="/auth/chatgpt/start?reconsent=true">Re-authorize</a></div>`
      : `<a class="btn" href="/auth/chatgpt/start">Sign in with ChatGPT</a><p class="small muted">Approve <b>“Use your ChatGPT plan”</b> on the consent screen. Usage counts toward your plan's limits; you can cap or revoke it in ChatGPT settings.</p>`}</div>
    <div id="keyBox"><label>OpenAI API key</label><input type="password" id="apiKey" value="${esc(secret(st.openai_api_key))}"></div>
    <div class="row"><div><label>Writing model</label><select id="model"><option value="">Default (first available)</option></select></div>
      <div><label>Frame-picking model <small>— needs image input</small></label><select id="vmodel"><option value="">Same as writing model</option></select></div></div>
    <div class="btns"><button class="btn alt small" id="loadModels">Load models</button></div>
  </div>
  <div class="card"><h2 style="margin-top:0">Images</h2><div class="row">
    <div><label>Max video download height</label><input type="number" id="maxH" value="${st.max_video_height}"></div>
    <div><label>Candidate frames per image</label><input type="number" id="cands" value="${st.candidates_per_image}"></div>
    <div><label>Alternates to keep</label><input type="number" id="alts" value="${st.keep_alternates}"></div>
    <div><label>Image width (px)</label><input type="number" id="imgW" value="${st.image_max_width}"></div>
    <div><label>Format</label><select id="imgF"><option>jpg</option><option>webp</option></select></div></div></div>
  <div class="card"><h2 style="margin-top:0">Google Docs</h2>
    ${g.connected ? `<p><span class="dot" style="background:var(--ok)"></span>Google Drive connected.</p><div class="btns"><button class="btn alt small" id="gOut">Disconnect</button></div>`
      : g.client_configured ? `<a class="btn" href="/auth/google/start">Connect Google Drive</a>`
      : `<p class="small">Upload an OAuth client JSON from Google Cloud Console (type <b>Desktop app</b>, Drive API enabled). See README.</p><input type="file" id="gClient" accept=".json">`}
    <label>Drive folder ID <small>— optional; where new docs go</small></label><input type="text" id="gFolder" value="${esc(st.google.folder_id)}"></div>
  <div class="card"><h2 style="margin-top:0">Payload CMS</h2><div class="row">
    <div><label>Base URL</label><input type="text" id="pUrl" placeholder="https://cms.example.com" value="${esc(st.payload.base_url)}"></div>
    <div><label>API key</label><input type="password" id="pKey" value="${esc(secret(st.payload.api_key))}"></div>
    <div><label>API key's user collection</label><input type="text" id="pAuth" value="${esc(st.payload.auth_collection)}"></div></div>
    <div class="row"><div><label>Posts collection</label><input type="text" id="pPosts" value="${esc(st.payload.posts_collection)}"></div>
    <div><label>Media collection</label><input type="text" id="pMedia" value="${esc(st.payload.media_collection)}"></div>
    <div><label>Content format</label><select id="pFmt"><option value="lexical">Lexical rich text</option><option value="markdown">Markdown string</option><option value="html">HTML string</option></select></div>
    <div><label>Status</label><select id="pStatus"><option value="draft">draft</option><option value="">(collection has no drafts)</option></select></div></div>
    <label>Field mapping <small>— JSON: Chaucer field → your collection's field name (leave a value empty to skip)</small></label>
    <textarea class="code" id="pMap" style="min-height:110px">${esc(JSON.stringify(st.payload.field_map, null, 2))}</textarea></div>
  <div class="card"><h2 style="margin-top:0">WordPress</h2><div class="row">
    <div><label>Site URL</label><input type="text" id="wUrl" value="${esc(st.wordpress.base_url)}"></div>
    <div><label>Username</label><input type="text" id="wUser" value="${esc(st.wordpress.username)}"></div>
    <div><label>Application password</label><input type="password" id="wPass" value="${esc(secret(st.wordpress.app_password))}"></div></div></div>
  <div class="card"><h2 style="margin-top:0">Webhook (any other platform)</h2><p class="small muted">POSTs JSON with meta, markdown, html and base64 images; signed with HMAC-SHA256 if a secret is set.</p><div class="row">
    <div><label>URL</label><input type="text" id="hUrl" value="${esc(st.webhook.url)}"></div>
    <div><label>Secret</label><input type="password" id="hSec" value="${esc(secret(st.webhook.secret))}"></div></div></div>
  <div class="card"><h2 style="margin-top:0">Your data</h2><p class="small">Settings, sign-ins and every post are kept in<br><code>${esc(s.data_dir)}</code><br>
    Templates are in <code>${esc(s.templates_dir)}</code>. Updating or reinstalling Chaucer never touches these folders.</p>
    ${desktop() ? `<div class="btns"><button class="btn alt small" id="openData">Open data folder</button><button class="btn alt small" id="openTpl">Open templates folder</button></div>` : ""}</div>
  <div class="btns" style="position:sticky;bottom:16px"><button class="btn accent" id="saveS">Save settings</button></div>`;
  renderUpdates();
  if ($("#openData")) { $("#openData").onclick = () => bridge().reveal("data"); $("#openTpl").onclick = () => bridge().reveal("templates"); }
  $("#prov").value = st.llm_provider; $("#imgF").value = st.image_format; $("#pFmt").value = st.payload.content_format; $("#pStatus").value = st.payload.status;
  const prov = () => { $("#cgBox").style.display = $("#prov").value === "chatgpt" ? "" : "none"; $("#keyBox").style.display = $("#prov").value === "openai_api" ? "" : "none"; };
  prov(); $("#prov").onchange = prov;
  const addOpt = (sel, v) => { if (v && ![...sel.options].some(o => o.value === v)) sel.add(new Option(v, v)); sel.value = v || ""; };
  addOpt($("#model"), st.model); addOpt($("#vmodel"), st.vision_model);
  $("#loadModels").onclick = async () => {
    try { await saveSettings(true); const { models } = await api("/api/models");
      for (const sel of [$("#model"), $("#vmodel")]) { const cur = sel.value; models.forEach(m => addOpt(sel, m.slug)); sel.value = cur; }
      toast(`${models.length} models available`); } catch (e) { toast(e.message, true); } };
  if ($("#cgOut")) $("#cgOut").onclick = async () => { await api("/api/chatgpt/signout", { method: "POST" }); route(); };
  if ($("#gOut")) $("#gOut").onclick = async () => { await api("/api/google/disconnect", { method: "POST" }); route(); };
  if ($("#gClient")) $("#gClient").onchange = async e => { const fd = new FormData(); fd.append("file", e.target.files[0]);
    try { await api("/api/google/client", { method: "POST", body: fd }); toast("Google client saved"); route(); } catch (er) { toast(er.message, true); } };
  async function saveSettings(quiet) {
    let fmap; try { fmap = JSON.parse($("#pMap").value); } catch { throw new Error("Payload field mapping isn't valid JSON"); }
    await api("/api/settings", { method: "POST", json: {
      llm_provider: $("#prov").value, model: $("#model").value, vision_model: $("#vmodel").value, openai_api_key: $("#apiKey").value,
      max_video_height: +$("#maxH").value, candidates_per_image: +$("#cands").value, keep_alternates: +$("#alts").value,
      image_max_width: +$("#imgW").value, image_format: $("#imgF").value,
      google: { folder_id: $("#gFolder").value },
      payload: { base_url: $("#pUrl").value, api_key: $("#pKey").value, auth_collection: $("#pAuth").value, posts_collection: $("#pPosts").value,
        media_collection: $("#pMedia").value, content_format: $("#pFmt").value, status: $("#pStatus").value, field_map: fmap },
      wordpress: { base_url: $("#wUrl").value, username: $("#wUser").value, app_password: $("#wPass").value },
      webhook: { url: $("#hUrl").value, secret: $("#hSec").value } } });
    if (!quiet) toast("Settings saved");
    await refreshStatus();
  }
  $("#saveS").onclick = () => saveSettings(false).catch(e => toast(e.message, true));
}

// Give the desktop bridge a moment to attach before the first render.
if (window.pywebview || /pywebview/i.test(navigator.userAgent)) {
  let started = false; const go = () => { if (!started) { started = true; route(); } };
  window.addEventListener("pywebviewready", go); setTimeout(go, 1500);
} else route();
