"use strict";

const TOKEN = document.querySelector('meta[name="dashboard-token"]').content;
const PIPELINE = ["planner", "coder", "tester", "frontend", "reviewer", "docs-writer"];
const COLORS = {
  planner: "var(--planner)", coder: "var(--coder)", tester: "var(--tester)",
  frontend: "var(--frontend)", reviewer: "var(--reviewer)", "docs-writer": "var(--docs-writer)",
};
const ACTIVE = ["running", "starting", "stopping"];
const $ = (id) => document.getElementById(id);

const state = { current: null, since: 0, timer: null, runs: [] };

// ------------------------------------------------------------------ helpers
async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", "X-Dashboard-Token": TOKEN, ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "style") node.setAttribute("style", value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of [].concat(children)) if (child != null) node.append(child);
  return node;
}

const color = (agent) => COLORS[agent] || "var(--main)";
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const cleanPrompt = (p) => p.replace(/^\/build-app\s+/i, "");
const fmtTokens = (n) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1)}k` : String(n || 0));

function duration(seconds) {
  seconds = Math.max(0, Math.round(seconds));
  const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = seconds % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

function ago(t) {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "now";
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return new Date(t * 1000).toLocaleDateString();
}

function showError(message) {
  const box = $("composer-error");
  box.textContent = message || "";
  box.hidden = !message;
}

// ------------------------------------------------------------------ status & team
async function loadStatus() {
  try {
    const s = await api("/api/status");
    $("project-path").textContent = s.root;
    $("project-path").title = s.root;
    const pill = $("claude-status");
    if (s.claude) { pill.textContent = "Claude Code ready"; pill.className = "pill ok"; pill.title = s.claude; }
    else { pill.textContent = "Claude Code not found"; pill.className = "pill bad"; }
    const team = $("team-list");
    team.replaceChildren();
    for (const a of s.agents) {
      team.append(el("li", { style: `--c:${color(a.name)}` }, [el("b", { text: a.name }), a.description]));
    }
    if (!s.agents.length) team.append(el("li", { class: "error", text: "No agents found in .claude/agents" }));
    if (!s.has_build_app) team.append(el("li", { class: "error", text: "The build-app skill is missing from .claude/skills/build-app" }));
  } catch {
    $("claude-status").textContent = "Dashboard server not reachable";
    $("claude-status").className = "pill bad";
  }
}

// ------------------------------------------------------------------ apps (sidebar)
async function loadApps() {
  let apps;
  try { apps = await api("/api/apps"); } catch { return; }
  const list = $("apps");
  list.replaceChildren();
  if (!apps.length) { list.append(el("li", { class: "side-empty", text: "No apps built yet" })); return; }
  for (const app of apps) {
    const tests = { pass: ["Tests pass", "good"], fail: ["Tests fail", "bad"], none: ["No tests", ""] }[app.tests];
    const review = { approved: ["Approved", "good"], changes: ["Changes", "bad"], none: ["Not reviewed", ""] }[app.review];
    const actions = app.has_web
      ? el("div", { class: "app-actions" }, [
          el("button", { class: "btn primary small", type: "button", text: app.running_url ? "Open app ↗" : "Open app ↗",
            title: app.running_url ? "Open the running app in a new tab" : "Start the app's web page and open it",
            onclick: (e) => openApp(app.name, e.currentTarget) }),
          app.running_url ? el("button", { class: "btn ghost small", type: "button", text: "Stop", onclick: () => stopApp(app.name) }) : null,
          app.running_url ? el("span", { class: "running-dot", text: "running" }) : null,
        ])
      : el("span", { class: "app-noweb", text: "No web page" });
    const files = el("details", {}, [
      el("summary", { text: "Plan & reports" }),
      el("div", { class: "files" }, app.files.map((f) =>
        el("button", { class: "file-btn", type: "button", text: f.split("/").pop().replace(".md", ""), onclick: () => openFile(app.name, f) }))),
    ]);
    list.append(el("li", { class: "app" }, [
      el("div", { class: "app-top" }, [
        el("span", { class: "app-name", text: app.name }),
        el("div", { class: "tags" }, [el("span", { class: `tag ${tests[1]}`, text: tests[0] }), el("span", { class: `tag ${review[1]}`, text: review[0] })]),
      ]),
      app.goal ? el("p", { class: "app-goal", text: app.goal, title: app.goal }) : null,
      actions,
      files,
    ]));
  }
}

async function openApp(name, btn) {
  // Open the tab inside the click so the browser does not block it as a pop-up.
  const tab = window.open("", "_blank");
  if (tab) tab.document.write("<title>Starting…</title><body style='background:#131314;color:#e3e3e3;font:16px system-ui;padding:32px'>Starting " + name.replace(/[<>&]/g, "") + "…</body>");
  btn.disabled = true;
  btn.textContent = "Starting…";
  try {
    const { url } = await api("/api/apps/open", { method: "POST", body: JSON.stringify({ app: name }) });
    if (tab) tab.location.href = url; else window.open(url, "_blank");
  } catch (err) {
    if (tab) tab.close();
    alert(err.message);
  } finally {
    loadApps();
  }
}

async function stopApp(name) {
  try { await api("/api/apps/stop", { method: "POST", body: JSON.stringify({ app: name }) }); } catch (err) { alert(err.message); }
  loadApps();
}

async function openFile(app, file) {
  try {
    const data = await api(`/api/app-file?app=${encodeURIComponent(app)}&file=${encodeURIComponent(file)}`);
    $("viewer-title").textContent = `${app}/${file}`;
    $("viewer-body").textContent = data.text;
    $("viewer").showModal();
  } catch (err) { alert(err.message); }
}

// ------------------------------------------------------------------ runs (sidebar)
async function loadRuns() {
  try { state.runs = await api("/api/runs"); } catch { return; }
  const list = $("runs");
  list.replaceChildren();
  if (!state.runs.length) list.append(el("li", { class: "side-empty", text: "No runs yet" }));
  for (const run of state.runs) {
    list.append(el("li", {}, el("button", {
      class: `run-item ${state.current === run.id ? "active" : ""}`, type: "button", title: cleanPrompt(run.prompt),
      onclick: () => selectRun(run.id),
    }, [
      el("span", { class: `dot ${run.status}`, title: run.status }),
      el("span", { class: "p", text: cleanPrompt(run.prompt) }),
      el("span", { class: "m", text: ago(run.started) }),
    ])));
  }
  updateBeam();
}

function updateBeam() {
  $("composer").classList.toggle("active", state.runs.some((r) => ACTIVE.includes(r.status)));
}

// ------------------------------------------------------------------ views
function showWelcome() {
  clearTimeout(state.timer);
  state.current = null;
  $("welcome").hidden = false;
  $("run-view").hidden = true;
  document.querySelectorAll(".run-item").forEach((b) => b.classList.remove("active"));
  $("idea").focus();
}

function selectRun(id) {
  if (window.matchMedia("(max-width: 900px)").matches) $("shell").classList.add("side-closed");
  if (state.current === id) return;
  state.current = id;
  state.since = 0;
  $("log").replaceChildren();
  $("result").hidden = true;
  $("welcome").hidden = true;
  $("run-view").hidden = false;
  document.querySelectorAll(".run-item").forEach((b) => b.classList.remove("active"));
  pollRun();
  loadRuns();
}

function renderPipeline(agents) {
  const list = $("pipeline");
  list.replaceChildren();
  PIPELINE.forEach((name, i) => {
    const s = agents[name] || "waiting";
    const label = { waiting: "Waiting", running: "Working…", done: "Done", stopped: "Stopped" }[s] || s;
    list.append(el("li", { class: `step ${s}`, style: `--c:${color(name)}` }, [
      el("div", { class: "node", text: s === "done" ? "✓" : String(i + 1) }),
      el("div", { class: "step-name", text: name }),
      el("div", { class: "step-state", text: label }),
    ]));
  });
}

function renderRun(run) {
  $("run-prompt").textContent = run.kind === "build" ? cleanPrompt(run.prompt) : run.prompt;
  const badge = $("run-status");
  badge.textContent = run.kind === "build" ? `${run.status} · build` : `${run.status} · task`;
  badge.className = `badge ${run.status}`;
  $("stop-btn").hidden = !["running", "starting"].includes(run.status);
  renderPipeline(run.agents);
  $("run-timer").textContent = duration((run.ended || Date.now() / 1000) - run.started);

  if (run.result) {
    const r = run.result;
    const box = $("result");
    box.hidden = false;
    box.classList.toggle("error-result", r.is_error);
    const stats = $("result-stats");
    stats.replaceChildren();
    const stat = (label, value) => el("span", {}, [label + " ", el("b", { text: value })]);
    if (r.duration_ms) stats.append(stat("Time", duration(r.duration_ms / 1000)));
    if (r.turns) stats.append(stat("Turns", String(r.turns)));
    stats.append(stat("Tokens in", fmtTokens(r.input_tokens)), stat("Tokens out", fmtTokens(r.output_tokens)));
    if (r.cost_usd != null) stats.append(stat("Est. API value", `$${Number(r.cost_usd).toFixed(2)}`));
    $("result-text").textContent = r.text;
  }
}

function addEvents(events) {
  const scroll = $("scroll");
  const nearBottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 120;
  const log = $("log");
  for (const e of events) {
    let what;
    if (e.kind === "tool") what = el("span", {}, [el("b", { text: e.tool }), " " + e.text]);
    else if (e.kind === "agent_start") what = `▶ Started: ${e.text}`;
    else if (e.kind === "agent_done") what = `■ Finished: ${e.text}`;
    else what = e.text;
    log.append(el("li", { class: `ev-${e.kind}`, style: `--c:${color(e.agent)}` }, [
      el("span", { class: "time", text: clock(e.t).slice(0, 8) }),
      el("span", { class: "who", text: e.agent, title: e.agent }),
      el("span", { class: "what" }, what),
    ]));
  }
  if (events.length && nearBottom) scroll.scrollTop = scroll.scrollHeight;
}

async function pollRun() {
  clearTimeout(state.timer);
  const id = state.current;
  if (!id) return;
  try {
    const data = await api(`/api/runs/${id}?since=${state.since}`);
    if (id !== state.current) return;
    addEvents(data.events);
    state.since += data.events.length;
    renderRun(data.run);
    const known = state.runs.find((r) => r.id === id);
    if (known) { known.status = data.run.status; updateBeam(); }
    const active = ACTIVE.includes(data.run.status);
    if (!active) { loadRuns(); loadApps(); }
    state.timer = setTimeout(pollRun, active ? 1000 : 5000);
  } catch {
    state.timer = setTimeout(pollRun, 3000);
  }
}

// ------------------------------------------------------------------ composer
const idea = $("idea");

function autoGrow() {
  idea.style.height = "auto";
  idea.style.height = Math.min(idea.scrollHeight, 220) + "px";
  $("send-btn").disabled = !idea.value.trim();
}
idea.addEventListener("input", autoGrow);

idea.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("composer").requestSubmit();
  }
});

$("chips").addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip) return;
  idea.value = chip.dataset.idea;
  $("kind").value = "build";
  autoGrow();
  idea.focus();
});

$("composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = idea.value.trim();
  if (!text) return;
  showError("");
  const busy = state.runs.filter((r) => ["running", "starting"].includes(r.status)).length;
  if (busy && !confirm(`${busy} run is still working. Start another one at the same time? It uses your limits faster.`)) return;
  $("send-btn").disabled = true;
  try {
    const run = await api("/api/runs", {
      method: "POST",
      body: JSON.stringify({ text, kind: $("kind").value, model: $("model").value, mode: $("mode").value }),
    });
    idea.value = "";
    autoGrow();
    state.current = null;
    await loadRuns();
    selectRun(run.id);
  } catch (err) {
    showError(err.message);
  } finally {
    autoGrow();
  }
});

$("stop-btn").addEventListener("click", async () => {
  if (!state.current || !confirm("Stop this run? Work done so far stays in the folder.")) return;
  try { await api(`/api/runs/${state.current}/stop`, { method: "POST", body: "{}" }); } catch (err) { alert(err.message); }
});

$("show-tools").addEventListener("change", (e) => $("log").classList.toggle("hide-tools", !e.target.checked));
$("viewer-close").addEventListener("click", () => $("viewer").close());
$("new-btn").addEventListener("click", showWelcome);
$("side-toggle").addEventListener("click", () => $("shell").classList.toggle("side-closed"));
if (window.matchMedia("(max-width: 900px)").matches) $("shell").classList.add("side-closed");

// ------------------------------------------------------------------ dictation
(function setupDictation() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("mic-btn"), status = $("mic-status"), lang = $("mic-lang");
  const say = (text, err = false) => { status.textContent = text; status.classList.toggle("err", err); status.hidden = !text; };
  try { const saved = localStorage.getItem("dictation-lang"); if (saved) lang.value = saved; } catch {}
  lang.addEventListener("change", () => { try { localStorage.setItem("dictation-lang", lang.value); } catch {} });

  if (!SR) {
    btn.disabled = true;
    btn.title = "Voice typing works in Chrome or Edge";
    return;
  }

  let rec = null, listening = false, base = "", heard = false, failed = false;
  const ERRORS = {
    "not-allowed": "The microphone is blocked. Click the icon in the address bar and allow the microphone.",
    "service-not-allowed": "The microphone is blocked. Click the icon in the address bar and allow the microphone.",
    "no-speech": "I didn't hear anything. Click the microphone and try again.",
    "audio-capture": "No microphone found. Check that one is plugged in.",
    "network": "Voice typing needs an internet connection.",
    "language-not-supported": "This language isn't supported for voice typing. Pick another one.",
  };

  function setUi(on) {
    listening = on;
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", String(on));
    btn.title = on ? "Stop dictating" : "Dictate";
  }

  function start() {
    rec = new SR();
    rec.lang = lang.value;
    rec.continuous = true;
    rec.interimResults = true;
    base = idea.value.trim() ? idea.value.trim() + " " : "";
    heard = false;
    failed = false;
    rec.onstart = () => { setUi(true); say("Listening… say what the app should do, then click the microphone again."); };
    rec.onresult = (e) => {
      let finalText = "", interim = "";
      for (let i = 0; i < e.results.length; i++) {
        const part = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText += part; else interim += part;
      }
      heard = true;
      idea.value = (base + finalText + interim).replace(/\s+/g, " ").trimStart();
      autoGrow();
    };
    rec.onerror = (e) => {
      if (e.error === "aborted") return;
      failed = true;
      say(ERRORS[e.error] || `Voice typing stopped (${e.error}).`, true);
    };
    rec.onend = () => {
      setUi(false);
      idea.value = idea.value.trim();
      autoGrow();
      if (!failed) say(heard ? "" : "");
      rec = null;
      idea.focus();
    };
    try { rec.start(); } catch { say("Could not start the microphone. Try again.", true); setUi(false); }
  }

  btn.addEventListener("click", () => {
    if (listening && rec) { rec.stop(); return; }
    say("Starting the microphone…");
    start();
  });
})();

// ------------------------------------------------------------------ start
autoGrow();
loadStatus();
loadApps();
loadRuns();
setInterval(loadRuns, 4000);
setInterval(loadApps, 15000);
