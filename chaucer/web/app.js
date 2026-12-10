// Chaucer UI: tiny hash router, no build step.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const view = $("#view");
let state = { status: null, pollTimer: null, jobTab: "preview", localFiles: [] };
// ------------------------------------------------------------------ icons (drawn inline so they follow the text colour)
const ICONS = {
  plus: '<path d="M12 5v14M5 12h14"/>',
  doc: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
  layout: '<rect x="3.5" y="3.5" width="17" height="17" rx="2.5"/><path d="M3.5 9.5h17M9.5 20.5v-11"/>',
  gear: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
  moon: '<path d="M20.5 13.2A8.5 8.5 0 1 1 10.8 3.5a6.6 6.6 0 0 0 9.7 9.7z"/>',
  check: '<circle cx="12" cy="12" r="9"/><path d="M8.3 12.4l2.5 2.5 4.9-5.1"/>',
  minus: '<circle cx="12" cy="12" r="9"/><path d="M8.5 12h7"/>',
  x: '<circle cx="12" cy="12" r="9"/><path d="M9.2 9.2l5.6 5.6M14.8 9.2l-5.6 5.6"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.8"/><path d="M20.5 16l-5-5-9.5 8.5"/>',
  words: '<path d="M4 6.5h16M4 12h16M4 17.5h10"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  video: '<rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="M16 10.5l5-3v9l-5-3"/>',
  spark: '<path d="M12 3.5l1.9 5.6 5.6 1.9-5.6 1.9L12 18.5l-1.9-5.6L4.5 11l5.6-1.9z"/>',
  list: '<path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>',
  quill: '<path d="M20 4c-6 0-11 4-12.5 11L6 20"/><path d="M8 15c4 0 8-3 9-8"/>',
  trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
};
const ic = name => `<i data-icon="${name}"></i>`;
function paintIcons(root = document) {
  root.querySelectorAll("i[data-icon]:empty").forEach(el => {
    el.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[el.dataset.icon] || ""}</svg>`;
  });
}
new MutationObserver(() => paintIcons()).observe(document.body, { childList: true, subtree: true });

function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("chaucer-theme", t); } catch {}
}
document.querySelectorAll("[data-theme-set]").forEach(b => b.onclick = () => setTheme(b.dataset.themeSet));

function crumbs(parts) {   // parts: [label, href?]
  $("#crumbs").innerHTML = [[`${ic("quill")}Chaucer`, "#new"], ...parts]
    .map(([t, h], i, a) => (i ? '<i class="sep"></i>' : "") + (h && i < a.length - 1 ? `<a href="${h}">${t}</a>` : `<span>${t}</span>`)).join("");
}
const fmtNum = n => Number(n || 0).toLocaleString();
const CHIPS = ["linear-gradient(135deg,#ffb07a,#f0427a)", "linear-gradient(135deg,#6b8cff,#8b5cf6)", "linear-gradient(135deg,#9aa0ad,#4d525e)", "linear-gradient(135deg,#3fd2c7,#2c8ce8)"];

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
    ? `<span class="dot ok"></span> ${esc(s.chatgpt.email || "ChatGPT connected")}`
    : `<span class="dot bad"></span> <a href="#settings">Sign in with ChatGPT</a>`;
  else html = `<span class="dot warn"></span> ${prov === "mock" ? "Offline test mode" : "OpenAI API key"}`;
  $("#connBadge").innerHTML = html;
  $("#connBadge").title = $("#connBadge").textContent.trim();
  $("#verLabel").textContent = s.version ? "v" + s.version : "";
}
async function refreshJobs(activeId) {
  const [{ jobs }, { templates }] = await Promise.all([api("/api/jobs"), api("/api/templates")]);
  state.jobs = jobs;
  $("#cntPosts").textContent = jobs.length || "";
  $("#cntTpl").textContent = templates.length || "";
  $("#jobList").innerHTML = jobs.slice(0, 8).map(j => `<a href="#job/${j.id}" class="${j.id === activeId ? "on" : ""}">
    <span class="dot ${esc(j.status)}"></span><span><b>${esc(j.title || "Untitled")}</b><small>${j.status === "running" ? "Working: " + esc(STAGE_NAMES[j.stage] || j.stage) : esc(j.template || "")}</small></span></a>`).join("")
    || `<div class="muted small" style="padding:4px 10px">Your posts will show up here.</div>`;
}
const STAGE_NAMES = { queued: "Queued", sources: "Reading sources", videos: "Checking videos", outline: "Outline", draft: "Draft",
  review: "Editor pass", images: "Picking images", revise: "Revising", done: "Done" };
function setNav(key) { document.querySelectorAll("[data-nav]").forEach(a => a.classList.toggle("on", a.dataset.nav === key)); }

// ------------------------------------------------------------------ router
async function route() {
  clearInterval(state.pollTimer);
  const h = location.hash.slice(1) || "new";
  const [page, arg, sub] = h.split(/[/?]/);
  const where = [page, arg, sub].join("/");
  if (where !== state.lastWhere) { const m = $(".main"); if (m) m.scrollTop = 0; state.lastWhere = where; }
  setNav(page);
  try {
    await refreshStatus();
    checkUpdateBar();
    await refreshJobs(page === "job" ? arg : null);
    if (page === "job") return renderJob(arg);
    if (page === "templates") return renderTemplates(arg, sub);
    if (page === "posts") return renderPosts();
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
  crumbs([["New post"]]);
  view.innerHTML = `
  <h1>New post</h1><p class="sub">Choose a template, add your research and videos, and Chaucer writes the draft and pulls the images.</p>
  ${warn}
  <div class="tpl-grid" id="tplGrid">${templates.map((t, i) => {
    const secs = t.sections || [], img = t.images || {};
    return `<button type="button" class="tpl ${i === 0 ? "on" : ""}" data-id="${esc(t.id)}" aria-pressed="${i === 0}">
      <div class="tpl-top"><span class="chip" style="background:${CHIPS[i % CHIPS.length]}">${ic("spark")}</span>
        <span class="tag">${i === 0 ? "Selected" : `${img.min ?? 0}–${img.max ?? 0} images`}</span></div>
      <h3>${esc(t.name)}</h3><p class="desc">${esc(t.description)}</p>
      <div class="metric"><b>${fmtNum(t.target_words)}</b><span>words, ${secs.length} sections</span></div>
      <ul class="ticks">${secs.slice(0, 3).map(h => `<li>${ic("check")}<span>${esc(h)}</span></li>`).join("")}
        ${secs.length > 3 ? `<li class="muted">${ic("plus")}<span>${secs.length - 3} more</span></li>` : ""}</ul>
    </button>`; }).join("")}
    <a class="tpl" href="#templates/new" style="text-decoration:none;align-items:center;justify-content:center;color:var(--muted);min-height:200px">
      ${ic("plus")}<span style="margin-top:8px">New template</span></a>
  </div>
  <div class="card">
    <div class="section-title"><h3>Brief</h3></div>
    <p class="hint">The topic, angle and keywords. Anything the template doesn't already say.</p>
    <textarea id="brief" placeholder="How to set up a home espresso workflow under $500. Target keyword: beginner espresso setup. Cover grind size and dialing in."></textarea>
    <hr class="div">
    <div class="row">
      <div><div class="section-title"><h3>Sources</h3></div>
        <p class="hint">One link per line: articles, PDFs, or YouTube videos for their transcripts.</p>
        <textarea id="sources" placeholder="https://…"></textarea>
        <label>Files <small>PDF, Word, text or Markdown</small></label>
        ${desktop() ? `<button class="btn alt small" id="addFiles">${ic("plus")}Add files</button><div id="fileList" class="small muted" style="margin-top:6px"></div>`
          : `<input type="file" id="files" multiple accept=".pdf,.docx,.txt,.md,.html">`}</div>
      <div><div class="section-title"><h3>Videos for images</h3></div>
        <p class="hint">One YouTube link or video file per line. Chaucer downloads them, picks frames, then deletes them.</p>
        <textarea id="videos" placeholder="https://www.youtube.com/watch?v=…"></textarea>
        ${desktop() ? `<div class="btns" style="margin-top:10px"><button class="btn alt small" id="addVid">${ic("video")}Add video files</button></div>` : ""}</div>
    </div>
    <hr class="div">
    <details><summary>Options</summary>
      <label class="check"><input type="checkbox" id="optTranscripts" checked> Use the videos' transcripts as sources too</label>
      <label class="check"><input type="checkbox" id="optReview" checked> Editor pass: check the draft against the template's dos and don'ts</label>
      <label class="check"><input type="checkbox" id="optSources" checked> Add a Sources list at the end</label>
      <label>Transcript language code</label><input type="text" id="optLang" value="en" style="max-width:120px">
    </details>
    <div class="btns"><button class="btn" id="go">${ic("quill")}Write the draft</button></div>
  </div>`;
  let tpl = templates[0]?.id;
  state.localFiles = [];
  if (desktop()) {
    const showFiles = () => $("#fileList").innerHTML = state.localFiles.map(f => esc(f.split(/[\\/]/).pop())).join(", ");
    $("#addFiles").onclick = async () => { const picked = await bridge().pick_files("sources");
      state.localFiles = [...new Set([...state.localFiles, ...picked])]; showFiles(); };
    $("#addVid").onclick = async () => { const picked = await bridge().pick_files("videos");
      const ta = $("#videos"); ta.value = [ta.value.trim(), ...picked].filter(Boolean).join("\n"); };
  }
  $("#tplGrid").onclick = e => { const c = e.target.closest("button.tpl"); if (!c) return;
    const imgs = id => templates.find(t => t.id === id)?.images || {};
    document.querySelectorAll("button.tpl").forEach(x => { x.classList.remove("on"); x.setAttribute("aria-pressed", "false");
      const im = imgs(x.dataset.id); x.querySelector(".tag").textContent = `${im.min ?? 0}–${im.max ?? 0} images`; });
    c.classList.add("on"); c.setAttribute("aria-pressed", "true"); c.querySelector(".tag").textContent = "Selected"; tpl = c.dataset.id; };
  $("#go").onclick = async () => {
    if (!tpl) return toast("Add a template first", true);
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
  const title = job.meta?.title || "Drafting your post";
  crumbs([["Posts", "#posts"], [esc(title)]]);
  view.innerHTML = `
    <div class="head-row"><div class="grow">
      <h1>${esc(title)}</h1>
      <p class="sub" style="margin-bottom:0;display:flex;gap:10px;align-items:center">${esc(job.template_name)} <span class="status ${esc(job.status)}">${running ? esc(STAGE_NAMES[job.stage] || job.stage) : job.status === "done" ? "Ready" : job.status === "error" ? "Stopped" : esc(job.status)}</span></p>
    </div><button class="btn alt small" id="delJob" title="Delete this post">${ic("trash")}Delete</button></div>
    ${stepper(job)}
    ${job.error ? `<div class="warnbox" style="margin-top:14px"><b>Stopped:</b> ${esc(job.error)}
       <div class="btns" style="margin-top:10px"><button class="btn small" data-rerun="${retryStage(job)}">Retry from ${esc(STAGE_NAMES[retryStage(job)] || retryStage(job))}</button></div></div>` : ""}
    ${job.draft && !running ? statTiles(job) : ""}
    ${running || !job.draft ? `<div class="log" id="log" style="margin-top:16px">${log}</div>` : renderJobDone(job, log)}`;
  $("#delJob").onclick = async () => { if (!confirm("Delete this post and its images?")) return;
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
const STEPS = [["sources", "Research"], ["outline", "Outline"], ["draft", "Draft"], ["review", "Editor pass"], ["images", "Images"]];
function stepper(job) {
  const order = { queued: -1, sources: 0, videos: 0, outline: 1, draft: 2, review: 3, images: 4, revise: 5, done: 5 };
  const at = job.status === "done" ? 5 : order[job.stage] ?? -1;
  return `<div class="steps" aria-label="Progress">${STEPS.map(([k, n], i) => {
    const cls = i < at ? "done" : i === at ? (job.status === "error" ? "err" : job.status === "running" ? "now" : "done") : "";
    return `<div class="${cls}"><div class="bar"></div><span>${n}</span></div>`; }).join("")}</div>`;
}
function statTiles(job) {
  const slots = Object.values(job.images || {}), got = slots.filter(x => x.chosen).length;
  const usable = (job.sources || []).filter(x => !x.error).length;
  const target = job.outline ? "" : "";
  return `<div class="stats">
    <div class="stat"><div class="k">${ic("words")}Words</div><div class="v">${fmtNum(job.word_count)}</div></div>
    <div class="stat"><div class="k">${ic("image")}Images</div><div class="v">${slots.length ? `${got}<small>of ${slots.length}</small>` : "None"}</div></div>
    <div class="stat"><div class="k">${ic("link")}Sources used</div><div class="v">${usable}<small>of ${(job.sources || []).length}</small></div></div>
    <div class="stat"><div class="k">${ic("video")}Videos</div><div class="v">${(job.videos || []).filter(v => !v.error).length}</div></div>
  </div>`;
}
function retryStage(job) {
  return ({ sources: "sources", videos: "sources", outline: "outline", draft: "draft", review: "draft", images: "images" })[job.stage] || "sources";
}

function renderJobDone(job, log) {
  const tabs = [["preview", "Preview"], ["edit", "Edit"], ["images", "Images"],
    ["sources", "Sources"], ["export", "Export & publish"], ["log", "Log"]];
  return `<div class="tabs" role="tablist">${tabs.map(([k, n]) => `<button role="tab" aria-selected="${state.jobTab === k}" data-tab="${k}" class="${state.jobTab === k ? "on" : ""}">${n}</button>`).join("")}</div>
    <div id="tab" style="padding-top:18px"></div><script type="text/plain" id="logText">${log}</script>`;
}

function wireJobDone(job) {
  view.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => { state.jobTab = b.dataset.tab; renderJob(job.id); });
  const tab = $("#tab"), id = job.id;
  const t = state.jobTab;
  if (t === "preview") {
    tab.innerHTML = `<div class="paper"><iframe id="pv" sandbox style="width:100%;border:0;min-height:70vh;background:transparent;display:block"></iframe></div>
      ${job.review_issues?.length ? `<div class="card small" style="margin-top:16px"><b>The editor pass fixed:</b><ul class="issues">${job.review_issues.map(i => `<li>${esc(i)}</li>`).join("")}</ul></div>` : ""}`;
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
      return `<div class="slot"><div>${c ? `<img class="main" src="${src(c.file)}">` : `<div class="empty-img">${s.status === "no_match" ? "No matching moment found" : s.status === "removed" ? "Removed" : "No image"}</div>`}
        ${s.alternates?.length ? `<div class="small muted" style="margin-top:8px">Alternates: click to swap</div><div class="alts">${s.alternates.map((a, i) => `<img src="${src(a.file)}" data-slot="${sid}" data-i="${i}" title="${esc(a.timestamp)}">`).join("")}</div>` : ""}</div>
        <div><b>${sid === "hero" ? "Hero image" : "Image " + esc(sid.replace("img-", ""))}</b><span class="pill">${esc(({ ok: "Good match", weak: "Check alternates", no_match: "No match", failed: "Failed", removed: "Removed", pending: "Pending" })[s.status] || s.status)}</span><div class="small muted">${esc(s.section)}: ${esc(s.brief)}</div>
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
    const kind = k => ({web:"Article",pdf:"PDF",docx:"Word",text:"Text",youtube:"Transcript",note:"Note"})[k] || k;
    tab.innerHTML = `<div class="card" style="padding:6px 8px"><table class="tbl">
      <tr><th>Source</th><th>Type</th><th>Used</th><th style="text-align:right">Length</th></tr>
      ${job.sources.map(s => `<tr><td><span class="num muted">${esc(s.id)}</span>&nbsp; ${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>` : esc(s.title)}
          ${s.error ? `<div class="small err">${esc(s.error)}</div>` : ""}</td>
        <td>${esc(kind(s.kind))}</td>
        <td>${s.error ? `<span class="no">${ic("minus")}No</span>` : `<span class="yes">${ic("check")}Yes</span>`}</td>
        <td class="num" style="text-align:right">${s.error ? "" : fmtNum(s.chars) + " chars"}</td></tr>`).join("")}
    </table></div>
    ${job.videos.length ? `<h2>Videos</h2><p class="sub">Downloaded only to pick frames, then deleted.</p><div class="card" style="padding:6px 8px"><table class="tbl">
      <tr><th>Video</th><th>Transcript</th></tr>
      ${job.videos.map(v => `<tr><td><span class="num muted">${esc(v.id)}</span>&nbsp; ${esc(v.title)}${v.error ? `<div class="small err">${esc(v.error)}</div>` : ""}</td>
        <td>${v.error ? "" : v.has_transcript ? `<span class="yes">${ic("check")}Yes</span>` : `<span class="no">${ic("minus")}No</span>`}</td></tr>`).join("")}
    </table></div>` : ""}`;
  } else if (t === "export") {
    const g = state.status.google, st = state.status.settings;
    const pub = job.published || [];
    tab.innerHTML = `<div class="card"><h2 style="margin-top:0;margin-bottom:12px">Download</h2>
      <div class="btns"><a class="btn" href="/api/jobs/${id}/export/docx">Word (.docx)</a>
      <a class="btn alt" href="/api/jobs/${id}/export/markdown">Markdown + images (.zip)</a></div></div>
      <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Publish</h2><p class="small muted">CMS targets are created as drafts unless you change that in Settings.</p>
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

// ------------------------------------------------------------------ posts
async function renderPosts() {
  crumbs([["Posts"]]);
  const jobs = state.jobs || [];
  view.innerHTML = `<div class="head-row"><div class="grow"><h1>Posts</h1><p class="sub">Everything you've drafted, newest first.</p></div>
    <a class="btn" href="#new">${ic("plus")}New post</a></div>
    ${jobs.length ? `<div class="card" style="padding:6px 8px"><table class="tbl">
      <tr><th>Title</th><th>Template</th><th>Status</th><th style="text-align:right">Created</th></tr>
      ${jobs.map(j => `<tr><td><a href="#job/${j.id}" style="text-decoration:none;color:var(--ink);font-weight:500">${esc(j.title || "Untitled")}</a></td>
        <td>${esc(j.template || "")}</td>
        <td><span class="status ${esc(j.status)}">${j.status === "running" ? esc(STAGE_NAMES[j.stage] || j.stage) : j.status === "done" ? "Ready" : j.status === "error" ? "Stopped" : esc(j.status)}</span></td>
        <td class="num muted" style="text-align:right">${when(j.created)}</td></tr>`).join("")}
    </table></div>` : `<div class="card" style="text-align:center;padding:48px 20px"><h3>No posts yet</h3>
      <p class="muted">Start one from a template. It takes a few minutes per post.</p><a class="btn" href="#new">${ic("plus")}New post</a></div>`}`;
}

// ------------------------------------------------------------------ templates
async function renderTemplates(tid, sub) {
  if (sub === "files") return renderTemplateFiles(tid);
  const { templates } = await api("/api/templates");
  if (!tid && templates.length) tid = templates[0].id;
  const isNew = tid === "new" || !tid;
  const f = isNew
    ? { name: "", description: "", target_words: 1200, audience: "", tone: "", images_min: 2, images_max: 5, hero: true,
        sections: [{ heading: "Introduction", image: false }, { heading: "Main section", image: true }, { heading: "Wrap-up", image: false }],
        dos: [], donts: [], notes: "", example: "" }
    : await api(`/api/templates/${tid}/form`);
  crumbs([["Templates", "#templates"], [esc(isNew ? "New template" : f.name)]]);
  const list = templates.map((x, i) => `<a href="#templates/${x.id}" class="${x.id === tid ? "on" : ""}">
      <span class="chip" style="width:22px;height:22px;border-radius:7px;background:${CHIPS[i % CHIPS.length]}"></span>
      <span class="grow">${esc(x.name)}</span><span class="num muted">${fmtNum(x.target_words)}</span></a>`).join("")
    + (isNew ? `<a class="on"><span class="chip" style="width:22px;height:22px;border-radius:7px;background:${CHIPS[templates.length % CHIPS.length]}"></span><span class="grow">New template</span></a>` : "");
  view.innerHTML = `<div class="head-row"><div class="grow"><h1>Templates</h1>
      <p class="sub">Each template sets the structure, length, voice, and the dos and don'ts for one kind of post.</p></div>
      <a class="btn" href="#templates/new">${ic("plus")}New template</a></div>
    <div class="row" style="align-items:flex-start">
      <nav class="card side-list tpl-list" aria-label="Templates" style="flex:1 1 220px;max-width:270px;padding:8px">${list}</nav>
      <form class="card" id="tForm" style="flex:999 1 480px;min-width:0">
        <div class="row">
          <div style="flex:2 1 240px"><label for="fName" style="margin-top:0">Name</label><input type="text" id="fName" value="${esc(f.name)}" placeholder="Recipe post" required></div>
          <div style="flex:1 1 110px;min-width:110px"><label for="fWords" style="margin-top:0">Target words</label><input type="number" id="fWords" min="100" step="100" value="${esc(f.target_words)}"></div>
          <div style="flex:1 1 150px;min-width:150px"><label style="margin-top:0">Images</label>
            <div style="display:flex;gap:6px;align-items:center"><input type="number" id="fImin" min="0" value="${esc(f.images_min)}" aria-label="Fewest images"><span class="muted">to</span><input type="number" id="fImax" min="0" value="${esc(f.images_max)}" aria-label="Most images"></div></div>
        </div>
        <label for="fDesc">What it's for</label><input type="text" id="fDesc" value="${esc(f.description)}" placeholder="One line about this kind of post">
        <div class="row">
          <div><label for="fAud">Audience <small>optional</small></label><input type="text" id="fAud" value="${esc(f.audience)}" placeholder="Who reads it"></div>
          <div><label for="fTone">Tone <small>optional</small></label><input type="text" id="fTone" value="${esc(f.tone)}" placeholder="Friendly, direct, confident"></div>
        </div>
        <label class="check"><input type="checkbox" id="fHero" ${f.hero ? "checked" : ""}> Start the post with a hero image</label>
        <hr class="div">
        <h3>Sections, in order</h3>
        <p class="hint">The headings the post must follow. Tick the ones that should get a video frame.</p>
        <div id="fSecs" class="secs"></div>
        <button type="button" class="btn small" id="fAddSec" style="margin-top:10px">${ic("plus")}Add section</button>
        <hr class="div">
        <div class="row">
          <div><label for="fDo" style="margin-top:0">Do <small>one rule per line</small></label><textarea id="fDo" style="min-height:130px">${esc(f.dos.join("\n"))}</textarea></div>
          <div><label for="fDont" style="margin-top:0">Don't <small>banned words and habits go here too</small></label><textarea id="fDont" style="min-height:130px">${esc(f.donts.join("\n"))}</textarea></div>
        </div>
        <label for="fNotes">Voice and other notes <small>optional</small></label>
        <textarea id="fNotes" style="min-height:80px" placeholder="How it should sound">${esc(f.notes)}</textarea>
        <label for="fEx">Example post <small>optional. Chaucer copies its voice, not its content</small></label>
        <textarea id="fEx" style="min-height:90px" placeholder="Paste a sample post…">${esc(f.example)}</textarea>
        <div class="btns">
          <button type="submit" class="btn" id="fSave">Save template</button>
          ${isNew ? "" : `<button type="button" class="btn" id="fDel">Delete</button><a class="muted small" href="#templates/${esc(tid)}/files" style="margin-left:auto">Edit the files directly</a>`}
        </div>
      </form>
    </div>`;
  let secs = f.sections.map(x => ({ heading: x.heading, image: !!x.image, purpose: x.purpose || "" }));
  const drawSecs = () => {
    $("#fSecs").innerHTML = secs.map((x, i) => `<div class="sec-row">
      <span class="num muted">${i + 1}</span>
      <input type="text" data-i="${i}" value="${esc(x.heading)}" aria-label="Section ${i + 1} heading" placeholder="Section heading">
      <label class="check" style="margin:0"><input type="checkbox" data-img="${i}" ${x.image ? "checked" : ""}> Image</label>
      <button type="button" class="icon-btn" data-rm="${i}" aria-label="Remove section ${i + 1}">${ic("x")}</button></div>`).join("")
      || `<p class="muted small">No sections yet. Add the first one.</p>`;
    $("#fSecs").querySelectorAll("input[data-i]").forEach(el => el.oninput = () => secs[+el.dataset.i].heading = el.value);
    $("#fSecs").querySelectorAll("input[data-img]").forEach(el => el.onchange = () => secs[+el.dataset.img].image = el.checked);
    $("#fSecs").querySelectorAll("[data-rm]").forEach(el => el.onclick = () => { secs.splice(+el.dataset.rm, 1); drawSecs(); });
  };
  drawSecs();
  $("#fAddSec").onclick = () => { secs.push({ heading: "", image: false, purpose: "" }); drawSecs(); [...$("#fSecs").querySelectorAll("input[data-i]")].pop().focus(); };
  const lines = v => v.split("\n").map(x => x.trim()).filter(Boolean);
  $("#tForm").onsubmit = async e => {
    e.preventDefault();
    const body = { name: $("#fName").value, description: $("#fDesc").value, target_words: $("#fWords").value,
      audience: $("#fAud").value, tone: $("#fTone").value, images_min: $("#fImin").value, images_max: $("#fImax").value,
      hero: $("#fHero").checked, sections: secs, dos: lines($("#fDo").value), donts: lines($("#fDont").value),
      notes: $("#fNotes").value, example: $("#fEx").value };
    $("#fSave").disabled = true;
    try {
      const r = await api(isNew ? "/api/templates-form" : `/api/templates/${tid}/form`, { method: isNew ? "POST" : "PUT", json: body });
      toast(isNew ? "Template created. It's on New post now." : "Template saved");
      if (location.hash === "#templates/" + r.id) route(); else location.hash = "templates/" + r.id;
    } catch (er) { toast(er.message, true); $("#fSave").disabled = false; }
  };
  if ($("#fDel")) $("#fDel").onclick = async () => {
    if (!confirm(`Delete the ${f.name} template? Posts already written with it are kept.`)) return;
    await api(`/api/templates/${tid}`, { method: "DELETE" }); toast("Template deleted"); location.hash = "templates";
  };
}

async function renderTemplateFiles(tid) {
  const { templates } = await api("/api/templates");
  const blank = { yaml: `name: My template\ndescription: What this kind of post is for.\ntarget_words: 1200\naudience: \ntone: \nimages:\n  min: 2\n  max: 5\n  hero: true\ncitations: inline-links\nsections:\n  - heading: Introduction\n    purpose: Hook and promise.\n  - heading: Main section\n    image: true\n  - heading: Wrap-up\n`,
    instructions: "## Do\n- \n\n## Don't\n- \n", example: "" };
  const t = tid === "new" ? blank : tid ? await api(`/api/templates/${tid}`) : null;
  crumbs([["Templates", "#templates"], [esc(t?.name || tid), tid ? "#templates/" + tid : ""], ["Files"]]);
  view.innerHTML = `<h1>Templates</h1><p class="sub">Each template sets the structure, length, voice, and the dos and don'ts for one kind of post.</p>
    <div class="row" style="align-items:flex-start">
      <div style="flex:0 0 240px;min-width:0;padding:8px" class="card side-list">${templates.map(x => `<a href="#templates/${x.id}" class="${x.id === tid ? "on" : ""}"><span>${esc(x.name)}</span><span class="num muted">${fmtNum(x.target_words)}</span></a>`).join("")}
        <div class="btns" style="margin:8px 4px 4px"><a class="btn alt small wide" href="#templates/new">${ic("plus")}New template</a></div></div>
      <div style="flex:1">${t ? `<div class="card">
        <label style="margin-top:0">template.yaml <small>— name, length, audience, tone, images, sections (heading / purpose / words / image / repeat)</small></label>
        <textarea class="code" id="tYaml">${esc(t.yaml)}</textarea>
        <label>instructions.md <small>— voice, dos and don'ts, banned words</small></label>
        <textarea class="code" id="tIns">${esc(t.instructions)}</textarea>
        <label>example.md <small>— optional sample post; the writer matches its voice, not its content</small></label>
        <textarea class="code" id="tEx" style="min-height:140px">${esc(t.example)}</textarea>
        <div class="btns"><button class="btn" id="tSave">Save template</button>${tid !== "new" ? `<button class="btn alt" id="tDel">Delete</button>` : ""}</div></div>`
        : `<div class="card muted">Pick a template on the left to edit it, or make a new one.</div>`}</div></div>`;
  if (!t) return;
  $("#tSave").onclick = async () => {
    try { const r = await api(tid === "new" ? "/api/templates" : `/api/templates/${tid}`, { method: tid === "new" ? "POST" : "PUT",
      json: { yaml: $("#tYaml").value, instructions: $("#tIns").value, example: $("#tEx").value } });
      toast("Template saved"); location.hash = "templates/" + r.id + "/files"; } catch (e) { toast(e.message, true); } };
  if ($("#tDel")) $("#tDel").onclick = async () => { if (!confirm("Delete this template?")) return;
    await api(`/api/templates/${tid}`, { method: "DELETE" }); location.hash = "templates"; };
}

// ------------------------------------------------------------------ update bar (watches the update folder)
async function checkUpdateBar() {
  let c; try { c = await api("/api/update/check"); } catch { return; }
  const bar = $("#updBar"), f = c.found;
  const restartBtn = desktop() ? `<button class="btn accent small" data-upd="restart">Restart now</button>` : `<span>Close and reopen Chaucer.</span>`;
  let html = "";
  if (f && f.needs_rebuild)
    html = `<b>Chaucer ${esc(f.version)}</b> is in your update folder, but it needs a one-time rebuild: run <code>packaging\\build_windows.bat</code> in that folder.`;
  else if (f && f.previously_failed)
    html = `Chaucer ${esc(f.version)} couldn't start last time, so you're still on ${esc(c.version)}. See Settings → Updates.`;
  else if (f && f.already_installed)
    html = `<b>Chaucer ${esc(f.version)}</b> is installed. Restart to start using it. ${restartBtn}`;
  else if (f && f.settling)
    html = `Found Chaucer ${esc(f.version)}. Waiting for the files to finish extracting…`;
  else if (f)
    html = `<b>Chaucer ${esc(f.version)}</b> is ready to install. <button class="btn accent small" data-upd="go">${desktop() ? "Update &amp; restart" : "Install update"}</button>`;
  else if (c.installed && c.installed !== c.version && !c.failed)
    html = `<b>Chaucer ${esc(c.installed)}</b> is installed. Restart to start using it. ${restartBtn}`;
  bar.innerHTML = html ? `<div class="updbar">${html}</div>` : "";
  bar.querySelectorAll("[data-upd]").forEach(b => b.onclick = async () => {
    if ((await api("/api/jobs")).jobs.some(j => j.status === "running") &&
        !confirm("A post is still being drafted. Restarting stops it (you can retry it afterwards). Continue?")) return;
    b.disabled = true;
    try {
      if (b.dataset.upd === "go") { b.textContent = "Installing…"; await api("/api/update/from-folder", { method: "POST" }); }
      if (desktop()) { b.textContent = "Restarting…"; await bridge().restart(); }
      else { toast("Installed. Close and reopen Chaucer to finish."); checkUpdateBar(); }
    } catch (e) { toast(e.message, true); b.disabled = false; checkUpdateBar(); }
  });
}
setInterval(checkUpdateBar, 15000);
window.addEventListener("focus", checkUpdateBar);

// ------------------------------------------------------------------ updates
async function renderUpdates(justInstalled) {
  const [u, c] = await Promise.all([api("/api/update"), api("/api/update/check")]), box = $("#updBody");
  if (!box) return;
  const restartBtn = desktop() ? `<button class="btn accent small" id="updRestart">Restart now</button>` : `<span>Close Chaucer and open it again.</span>`;
  box.className = "small";
  box.innerHTML = `
    <p style="margin-top:0">You're on <b>version ${esc(u.version)}</b>${u.running_update ? ` (an installed update; built-in version is ${esc(u.built_in_version)})` : ""}.</p>
    ${u.failed ? `<div class="warnbox">Update ${esc(u.failed.version)} couldn't start, so Chaucer went back to version ${esc(u.version)}. Nothing was lost. Send this error to whoever made the update: <code>${esc(u.failed.error)}</code></div>` : ""}
    ${justInstalled ? `<div class="okbox"><b>Version ${esc(justInstalled)} is installed.</b> Restart Chaucer to start using it. Your posts and settings stay as they are.<div class="btns">${restartBtn}</div></div>`
      : u.installed && u.installed !== u.version && !u.failed ? `<div class="warnbox">Version ${esc(u.installed)} is installed and will load the next time Chaucer starts.<div class="btns">${restartBtn}</div></div>` : ""}
    <p style="margin:0"><b>Update folder:</b> ${c.folder ? `<code>${esc(c.folder)}</code>` : `<span class="muted">not set</span>`}
      ${desktop() ? `<button class="btn alt small" id="updFolder" style="margin-left:6px">Change…</button>` : ""}</p>
    <p class="muted" style="margin:4px 0 0">Extract each new <b>Chaucer.zip</b> into this folder (replacing the old files). Chaucer notices it,
      shows an <b>Update &amp; restart</b> bar, and also installs it by itself the next time it opens.</p>
    ${c.found && !c.found.needs_rebuild && !c.found.already_installed ? `<p style="margin:6px 0 0">Found version <b>${esc(c.found.version)}</b> there.</p>` : ""}
    <p class="muted" style="margin:10px 0 0">You can also install a zip without extracting it:</p>
    <div class="btns">
      ${u.can_update ? (desktop() ? `<button class="btn alt" id="updPick">Install from zip…</button>`
        : `<label class="btn alt" style="margin:0">Install from zip…<input type="file" id="updFile" accept=".zip" hidden></label>`)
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
  if ($("#updFolder")) $("#updFolder").onclick = async () => {
    const folder = await bridge().pick_folder(); if (!folder) return;
    try { await api("/api/update/folder", { method: "POST", json: { folder } }); toast("Update folder set"); renderUpdates(); checkUpdateBar(); }
    catch (e) { toast(e.message, true); }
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
  crumbs([["Settings"]]);
  view.innerHTML = `<h1>Settings</h1><p class="sub">Everything here is saved on this computer.</p>
  <div class="card" id="updCard"><h2 style="margin-top:0;margin-bottom:12px">Updates</h2><div id="updBody" class="small muted">Checking…</div></div>
  ${!s.js_runtime ? `<div class="warnbox">YouTube downloads need a JavaScript runtime and none was found. Install <a href="https://deno.com" target="_blank">Deno</a> (or Node.js), then restart Chaucer.</div>` : ""}
  ${!s.host_ok && !desktop() ? `<div class="warnbox">Open Chaucer at <a href="http://127.0.0.1:${location.port}/#settings">http://127.0.0.1:${location.port}</a> (not localhost) so the ChatGPT and Google sign-ins can redirect back.</div>` : ""}
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">AI model</h2>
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
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Images</h2><div class="row">
    <div><label>Max video download height</label><input type="number" id="maxH" value="${st.max_video_height}"></div>
    <div><label>Candidate frames per image</label><input type="number" id="cands" value="${st.candidates_per_image}"></div>
    <div><label>Alternates to keep</label><input type="number" id="alts" value="${st.keep_alternates}"></div>
    <div><label>Image width (px)</label><input type="number" id="imgW" value="${st.image_max_width}"></div>
    <div><label>Format</label><select id="imgF"><option>jpg</option><option>webp</option></select></div></div></div>
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Google Docs</h2>
    ${g.connected ? `<p><span class="dot" style="background:var(--ok)"></span>Google Drive connected.</p><div class="btns"><button class="btn alt small" id="gOut">Disconnect</button></div>`
      : g.client_configured ? `<a class="btn" href="/auth/google/start">Connect Google Drive</a>`
      : `<p class="small">Upload an OAuth client JSON from Google Cloud Console (type <b>Desktop app</b>, Drive API enabled). See README.</p><input type="file" id="gClient" accept=".json">`}
    <label>Drive folder ID <small>— optional; where new docs go</small></label><input type="text" id="gFolder" value="${esc(st.google.folder_id)}"></div>
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Payload CMS</h2><div class="row">
    <div><label>Base URL</label><input type="text" id="pUrl" placeholder="https://cms.example.com" value="${esc(st.payload.base_url)}"></div>
    <div><label>API key</label><input type="password" id="pKey" value="${esc(secret(st.payload.api_key))}"></div>
    <div><label>API key's user collection</label><input type="text" id="pAuth" value="${esc(st.payload.auth_collection)}"></div></div>
    <div class="row"><div><label>Posts collection</label><input type="text" id="pPosts" value="${esc(st.payload.posts_collection)}"></div>
    <div><label>Media collection</label><input type="text" id="pMedia" value="${esc(st.payload.media_collection)}"></div>
    <div><label>Content format</label><select id="pFmt"><option value="lexical">Lexical rich text</option><option value="markdown">Markdown string</option><option value="html">HTML string</option></select></div>
    <div><label>Status</label><select id="pStatus"><option value="draft">draft</option><option value="">(collection has no drafts)</option></select></div></div>
    <label>Field mapping <small>— JSON: Chaucer field → your collection's field name (leave a value empty to skip)</small></label>
    <textarea class="code" id="pMap" style="min-height:110px">${esc(JSON.stringify(st.payload.field_map, null, 2))}</textarea></div>
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">WordPress</h2><div class="row">
    <div><label>Site URL</label><input type="text" id="wUrl" value="${esc(st.wordpress.base_url)}"></div>
    <div><label>Username</label><input type="text" id="wUser" value="${esc(st.wordpress.username)}"></div>
    <div><label>Application password</label><input type="password" id="wPass" value="${esc(secret(st.wordpress.app_password))}"></div></div></div>
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Webhook (any other platform)</h2><p class="small muted">POSTs JSON with meta, markdown, html and base64 images; signed with HMAC-SHA256 if a secret is set.</p><div class="row">
    <div><label>URL</label><input type="text" id="hUrl" value="${esc(st.webhook.url)}"></div>
    <div><label>Secret</label><input type="password" id="hSec" value="${esc(secret(st.webhook.secret))}"></div></div></div>
  <div class="card"><h2 style="margin-top:0;margin-bottom:12px">Your data</h2><p class="small">Settings, sign-ins and every post are kept in<br><code>${esc(s.data_dir)}</code><br>
    Templates are in <code>${esc(s.templates_dir)}</code>. Updating or reinstalling Chaucer never touches these folders.</p>
    ${desktop() ? `<div class="btns"><button class="btn alt small" id="openData">Open data folder</button><button class="btn alt small" id="openTpl">Open templates folder</button></div>` : ""}</div>
  <div class="savebar"><span class="muted small">Changes apply to new posts.</span><button class="btn" id="saveS">Save settings</button></div>`;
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
