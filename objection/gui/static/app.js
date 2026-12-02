"use strict";

// ---------------------------------------------------------------------------
// session token: the server prints a URL with ?token=... once. We keep it in
// sessionStorage and strip it from the address bar.
// ---------------------------------------------------------------------------
const TOKEN = (() => {
  const url = new URL(location.href);
  const fromUrl = url.searchParams.get("token");
  if (fromUrl) {
    sessionStorage.setItem("objectionToken", fromUrl);
    url.searchParams.delete("token");
    history.replaceState(null, "", url.pathname + url.search);
  }
  return sessionStorage.getItem("objectionToken") || "";
})();

const QUICK_ACTIONS = [
  { label: "env", cmd: "env", platform: "any" },
  { label: "ls", cmd: "ls", platform: "any" },
  { label: "pwd", cmd: "pwd", platform: "any" },
  { label: "jobs", cmd: "jobs list", platform: "any" },
  { label: "modules", cmd: "memory list modules", platform: "any" },
  { label: "root off", cmd: "android root disable", platform: "android" },
  { label: "SSL pinning off", cmd: "android sslpinning disable", platform: "android" },
  { label: "activities", cmd: "android hooking list activities", platform: "android" },
  { label: "keystore", cmd: "android keystore list", platform: "android" },
  { label: "jailbreak off", cmd: "ios jailbreak disable", platform: "ios" },
  { label: "SSL pinning off", cmd: "ios sslpinning disable", platform: "ios" },
  { label: "keychain dump", cmd: "ios keychain dump", platform: "ios" },
  { label: "classes", cmd: "ios hooking list classes", platform: "ios" },
];

const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, children = []) => {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const c of children) node.append(c);
  return node;
};

// ---------------------------------------------------------------------------
// API helper
// ---------------------------------------------------------------------------
async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: { "X-Objection-Token": TOKEN } };
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

// ---------------------------------------------------------------------------
// console output
// ---------------------------------------------------------------------------
const consoleEl = $("console");
let lastSeq = 0;

function appendTo(container, entry) {
  const nearBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 40;
  container.append(el("div", { className: `line kind-${entry.kind}`, textContent: entry.text }));
  if (nearBottom) container.scrollTop = container.scrollHeight;
}

function report(message) {
  appendTo(consoleEl, { kind: "error", text: message });
}

async function pollLog() {
  try {
    const data = await api(`/api/log?since=${lastSeq}`);
    for (const entry of data.entries) appendTo(consoleEl, entry);
    lastSeq = Math.max(lastSeq, data.last);
  } catch (err) {
    // the server is probably gone; keep trying quietly
  } finally {
    setTimeout(pollLog, 400);
  }
}

// ---------------------------------------------------------------------------
// jobs: commands and connects are queued on the server. Wait for each to
// finish so we can refresh the status bar afterwards.
// ---------------------------------------------------------------------------
async function waitForJob(jobId) {
  for (let i = 0; i < 36000; i++) {
    const job = await api(`/api/jobs/${jobId}`);
    if (job.status === "done" || job.status === "failed") break;
    await new Promise((r) => setTimeout(r, 300));
  }
  await refreshStatus();
}

async function submit(path, body) {
  try {
    const { job } = await api(path, { method: "POST", body });
    waitForJob(job);
  } catch (err) {
    report(err.message);
  }
}

const runCommand = (command) => submit("/api/command", { command });

// ---------------------------------------------------------------------------
// status bar
// ---------------------------------------------------------------------------
let currentPlatform = null;

async function refreshStatus() {
  try {
    const s = await api("/api/status");
    const pill = $("status");
    pill.textContent = s.connected ? "connected" : "disconnected";
    pill.className = `pill ${s.connected ? "pill-on" : "pill-off"}`;

    const info = s.connected
      ? `${s.target || "?"} · pid ${s.pid} · ${s.device_name || "?"}${s.platform ? ` · ${s.platform} ${s.os_version || ""}` : ""}${s.resumed ? "" : " · paused"}`
      : "";
    $("target-info").textContent = info;
    $("pending").textContent = s.pending_jobs ? `${s.pending_jobs} job(s) running` : "";

    for (const id of ["btn-resume", "btn-reconnect", "btn-disconnect", "btn-eval"]) {
      $(id).disabled = !s.connected;
    }

    if (s.platform !== currentPlatform) {
      currentPlatform = s.platform;
      renderQuickActions();
    }
  } catch (err) {
    // ignore transient errors
  }
}

// ---------------------------------------------------------------------------
// quick actions
// ---------------------------------------------------------------------------
function renderQuickActions() {
  const box = $("quick");
  box.replaceChildren();
  if (!currentPlatform) return;

  for (const action of QUICK_ACTIONS) {
    if (action.platform !== "any" && action.platform !== currentPlatform) continue;
    box.append(el("button", {
      textContent: action.label,
      title: action.cmd,
      onclick: () => runCommand(action.cmd),
    }));
  }
}

// ---------------------------------------------------------------------------
// command tree
// ---------------------------------------------------------------------------
let commandTree = [];

function flatten(nodes, out = []) {
  for (const n of nodes) {
    if (n.runnable) out.push(n);
    flatten(n.children, out);
  }
  return out;
}

function showHelp(path) {
  $("help").textContent = "Loading...";
  api(`/api/help?command=${encodeURIComponent(path)}`)
    .then((d) => { $("help").textContent = d.help || "No help available."; })
    .catch((e) => { $("help").textContent = e.message; });
}

function selectCommand(path) {
  $("cmd-input").value = path;
  $("cmd-input").focus();
  showHelp(path);
}

function leafButton(node) {
  return el("div", {
    className: "leaf",
    title: node.meta,
    onclick: () => selectCommand(node.path),
    ondblclick: () => runCommand(node.path),
  }, [
    el("span", { textContent: node.path }),
    el("small", { textContent: node.meta }),
  ]);
}

function renderTree(nodes, container) {
  for (const node of nodes) {
    if (node.children.length === 0) {
      if (node.runnable) container.append(leafButton(node));
      continue;
    }

    const details = el("details");
    const summary = el("summary", {
      textContent: node.name + (node.meta ? `  -  ${node.meta}` : ""),
      onclick: () => showHelp(node.path),
    });
    details.append(summary);
    renderTree(node.children, details);
    container.append(details);
  }
}

function renderCommands(filter) {
  const box = $("cmd-tree");
  box.replaceChildren();
  const q = filter.trim().toLowerCase();

  if (q) {
    for (const node of flatten(commandTree)) {
      if (node.path.includes(q) || node.meta.toLowerCase().includes(q)) box.append(leafButton(node));
    }
  } else {
    renderTree(commandTree, box);
  }
}

async function loadCommands() {
  const data = await api("/api/commands");
  commandTree = data.commands;
  renderCommands($("cmd-filter").value);
}

// ---------------------------------------------------------------------------
// command prompt with history
// ---------------------------------------------------------------------------
const cmdInput = $("cmd-input");
const cmdHistory = [];
let cmdHistoryIndex = 0;

$("cmd-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const command = cmdInput.value.trim();
  if (!command) return;
  cmdHistory.push(command);
  cmdHistoryIndex = cmdHistory.length;
  cmdInput.value = "";
  runCommand(command);
});

cmdInput.addEventListener("keydown", (e) => {
  if (e.key === "ArrowUp" && cmdHistoryIndex > 0) {
    cmdHistoryIndex -= 1;
    cmdInput.value = cmdHistory[cmdHistoryIndex];
    e.preventDefault();
  } else if (e.key === "ArrowDown") {
    cmdHistoryIndex = Math.min(cmdHistory.length, cmdHistoryIndex + 1);
    cmdInput.value = cmdHistoryIndex < cmdHistory.length ? cmdHistory[cmdHistoryIndex] : "";
    e.preventDefault();
  }
});

$("btn-clear").addEventListener("click", () => consoleEl.replaceChildren());
$("cmd-filter").addEventListener("input", (e) => renderCommands(e.target.value));

$("btn-resume").addEventListener("click", () => runCommand("resume"));
$("btn-reconnect").addEventListener("click", () => runCommand("reconnect"));
$("btn-disconnect").addEventListener("click", () => submit("/api/disconnect", {}));
$("btn-eval").addEventListener("click", () => {
  const source = $("js-src").value;
  if (source.trim()) submit("/api/evaluate", { source });
});

// ---------------------------------------------------------------------------
// connect form
// ---------------------------------------------------------------------------
const form = $("connect-form");

form.elements.connection.addEventListener("change", (e) => {
  $("network-fields").hidden = e.target.value !== "network";
});

async function loadDevices() {
  const select = $("device-select");
  try {
    const { devices } = await api("/api/devices");
    select.replaceChildren(el("option", { value: "", textContent: "(automatic)" }));
    for (const d of devices) {
      select.append(el("option", { value: d.id, textContent: `${d.name} [${d.type}] ${d.id}` }));
    }
  } catch (err) {
    report(err.message);
  }
}

$("btn-refresh-devices").addEventListener("click", loadDevices);

$("btn-load-apps").addEventListener("click", async () => {
  const f = form.elements;
  const params = new URLSearchParams({ connection: f.connection.value, host: f.host.value, port: f.port.value, serial: f.serial.value });
  try {
    const { applications } = await api(`/api/applications?${params}`);
    const list = $("app-list");
    list.replaceChildren();
    for (const a of applications) {
      list.append(el("option", { value: a.identifier, label: `${a.name}${a.pid ? ` (pid ${a.pid})` : ""}` }));
    }
    report(`Loaded ${applications.length} application(s) from the device.`);
  } catch (err) {
    report(`Could not list applications: ${err.message}`);
  }
});

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const f = form.elements;
  submit("/api/connect", {
    connection: f.connection.value,
    host: f.host.value,
    port: f.port.value,
    serial: f.serial.value,
    target: f.target.value,
    spawn: f.spawn.checked,
    no_pause: f.no_pause.checked,
    foremost: f.foremost.checked,
  });
});

// ---------------------------------------------------------------------------
// device screen: adb screenshots, refreshed about once a second
// ---------------------------------------------------------------------------
const screenImg = $("screen-img");
const screenMsg = $("screen-msg");
const SCREEN_IDLE = "Off. Press Start to mirror the device.";
let screenTimer = null;
let screenBusy = false;
let screenUrl = null;

async function refreshScreen() {
  if (screenBusy) return;
  screenBusy = true;
  try {
    const params = new URLSearchParams();
    const serial = form.elements.serial.value;
    if (serial) params.set("serial", serial);

    // <img src> cannot send the token header, so fetch the PNG and show a blob URL
    const res = await fetch(`/api/screen?${params}`, { headers: { "X-Objection-Token": TOKEN } });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    if (!screenTimer) return; // stopped while the request was in flight

    const url = URL.createObjectURL(await res.blob());
    screenImg.src = url;
    screenImg.hidden = false;
    screenMsg.textContent = "";
    if (screenUrl) URL.revokeObjectURL(screenUrl);
    screenUrl = url;
  } catch (err) {
    if (screenTimer) {
      screenImg.hidden = true;
      screenMsg.textContent = err.message;
    }
  } finally {
    screenBusy = false;
  }
}

function stopScreen() {
  clearInterval(screenTimer);
  screenTimer = null;
  screenImg.hidden = true;
  screenMsg.textContent = SCREEN_IDLE;
  $("btn-screen").textContent = "Start";
}

$("btn-screen").addEventListener("click", () => {
  if (screenTimer) {
    stopScreen();
    return;
  }
  $("btn-screen").textContent = "Stop";
  screenMsg.textContent = "Loading...";
  refreshScreen();
  screenTimer = setInterval(refreshScreen, 1000);
});

// ---------------------------------------------------------------------------
// start
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// intro: the objection logo appears line by line, then a tip is typed out
// ---------------------------------------------------------------------------
const LOGO = [
  "     _   _         _   _",
  " ___| |_|_|___ ___| |_|_|___ ___",
  "| . | . | | -_|  _|  _| | . |   |",
  "|___|___| |___|___|_| |_|___|_|_|",
  "      |___|(object)inject(ion)",
];

const TIPS = [
  "Double-click a command in the tree to run it right away.",
  "Up and Down recall earlier commands.",
  "Filter the command tree by name or by description.",
  "Attach to an app that is already running; spawning needs the app to be launchable.",
  "Click a command in the tree to read its help in the right-hand panel.",
  "The device screen works with the platform-tools you passed via --adb-path.",
];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function playIntro() {
  for (const line of LOGO) {
    const node = el("div", { className: "line kind-logo", textContent: "" });
    consoleEl.append(node);
    node.textContent = line;
    consoleEl.scrollTop = consoleEl.scrollHeight;
    await sleep(70);
  }

  const tip = TIPS[Math.floor(Math.random() * TIPS.length)];
  const tipNode = el("div", { className: "line kind-tip", textContent: "" });
  consoleEl.append(tipNode);
  for (let i = 1; i <= tip.length; i++) {
    tipNode.textContent = `tip: ${tip.slice(0, i)}`;
    await sleep(16);
  }
  const hint = el("div", { className: "line kind-tip", textContent: "Pick a device and target, then Connect." });
  consoleEl.append(hint);
}

async function start() {
  playIntro();
  pollLog();
  await Promise.all([loadDevices(), loadCommands().catch((e) => report(e.message)), refreshStatus()]);
  setInterval(refreshStatus, 2000);
}

start();
