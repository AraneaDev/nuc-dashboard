// ------------------------------------------------------------------ places
let view = "screen";
function show(name, focus = false) {
  view = name;
  for (const v of ["screen", "media", "chat"]) $("#" + v).hidden = v !== name;
  $$("#dock button").forEach(b => b.setAttribute("aria-current", b.dataset.view === name));
  keep("view", name === "chat" ? undefined : name);
  if (name === "chat") { renderChat(true); if (focus) $("#c-text").focus(); }
  renderFoot();
}
$("#dock").addEventListener("click", e => { const b = e.target.closest("[data-view]"); if (b) { buzz(5); show(b.dataset.view); } });
$("#askbar").addEventListener("click", () => { about = view === "screen"; show("chat", true); });
$("#more").addEventListener("click", () => moreSheet());

// ------------------------------------------------------------- the screen
const PAGE_SIGNS = { home: "home", remote: "media", system: "screen", containers: "box", network: "share", markets: "turning", news: "note", logs: "note", ai: "chat", calendar: "calendar" };
let expected = null;        // { page, until }: what the dashboard will show in a moment, so nothing waits for it
const nameOf = id => state.pages[state.page_ids.indexOf(id)] || id;
const real = () => state.screen?.page;
function pageNow() {
  if (expected && (expected.page === real() || Date.now() > expected.until)) expected = null;
  return expected?.page || real();
}
const shownPages = () => state.shown || state.page_order;
function beside(id, by) {
  const all = shownPages(), at = all.indexOf(id);
  return at < 0 ? all[0] : all[(at + by + all.length) % all.length];
}
function expect(page) { expected = { page, until: Date.now() + 2500 }; setTimeout(render, 2600); render(); }
function turn(by) {
  if (!state?.screen || state.screen.sheet || state.screen.locked) return showToast(state?.screen?.locked ? "Unlock the dashboard on its own screen first" : "Close what is open on the dashboard first", "failed");
  buzz();
  expect(beside(pageNow(), by));
  tell(`/api/control/${by > 0 ? "next" : "prev"}`);
}
function openPage(id) { buzz(); expect(id); tell(`/api/control/page/${id}`); }

const clockText = () => new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
function pane(id) {
  const s = state, sys = s.system, at = id === real() ? s.screen : {};
  const big = (text, small, extra = "") => `${extra}<div class="big">${esc(text)}</div>${small ? `<div class="meta two-lines">${esc(small)}</div>` : ""}`;
  if (id === "home") return `<div class="big clock">${clockText()}</div><div class="meta">${new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</div>`;
  if (id === "news" && at.story) {
    const src = safeUrl(at.story.image_url);
    return `${src ? `<img src="${esc(src)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()"><div class="veil"></div>` : ""}<div class="big story">${esc(at.story.title)}</div><div class="meta">${esc(at.story.source)}, ${at.story.index} of ${at.story.count}</div>`;
  }
  if (id === "containers") { const up = s.containers.filter(c => c.running).length; return big(nameOf(id), s.containers.length ? `${up} of ${s.containers.length} running` : ""); }
  if (id === "system") return big(nameOf(id), sys.findings[0]?.text || sys.context);
  if (id === "markets") { const q = s.quotes?.find(x => x.key === at.quote); return big(nameOf(id), q ? `${q.name} ${q.price}` : ""); }
  if (id === "remote") { const d = playing(); return big(nameOf(id), d ? `${d.title || d.app} on ${d.name}` : "Nothing is playing"); }
  if (id === "network") { const t = s.speedtest || {}; return big(nameOf(id), t.down != null ? `Last test ${t.down} down, ${t.up} up` : "No speed test yet"); }
  if (id === "calendar") { const d = s.calendar?.days.find(x => x.events.length), e = d?.events[0]; return big(nameOf(id), e ? `${d.name === "Today" ? "" : `${d.name}, `}${e.time} ${e.title}` : s.calendar?.calendars.length ? "Nothing coming up" : "No calendar yet"); }
  if (id === "ai") { const low = (s.usage || []).flatMap(u => u.limits.map(x => ({ ...x, who: u.name }))).sort((a, b) => a.left - b.left)[0]; return big(nameOf(id), low ? `${low.who}, ${low.name.toLowerCase()}: ${low.text}` : ""); }
  return big(nameOf(id), "");
}
const track = $("#track");
let dragging = null, sliding = false;
function drawStage() {
  if (dragging || sliding) return;
  const s = state.screen, id = pageNow(), dark = s.dark && !expected;
  if (dark || s.locked) put(track, `<div class="pane night"><div class="big">${clockText()}</div><div class="meta">${s.locked ? "Locked. Unlock it on its own screen." : "Dark. Tap to light it up."}</div></div>`);
  else if (s.sheet) put(track, `<div class="pane"><div class="big">${esc(s.sheet.private ? "Something private" : s.sheet.title)}</div><div class="meta">${s.sheet.private ? "Finish this on the dashboard itself, or close it." : `Open over ${esc(nameOf(id))}`}</div></div>`);
  else put(track, `<div class="pane">${pane(id)}</div>`);
  track.style.transform = "";
  const tags = dark ? [] : s.sheet ? [["Sheet"]] : [[nameOf(id)], ...(s.paused ? [["Stays", 1]] : s.held ? [["Waits for you", 1]] : [])];
  put($("#tags"), tags.map(([t, quiet]) => `<span class="tag${quiet ? " quiet" : ""}">${esc(t)}</span>`).join(""));
  put($("#places"), shownPages().map(p => `<i class="${p === id ? "on" : ""}"></i>`).join(""));
}
// The next page comes along with the finger; letting go turns the dashboard's page at once
$("#stage").addEventListener("pointerdown", e => {
  if (!state?.screen || sliding || e.button) return;
  dragging = { x: e.clientX, y: e.clientY, at: performance.now(), dx: 0, moved: false, id: e.pointerId };
});
addEventListener("pointermove", e => {
  if (!dragging || e.pointerId !== dragging.id) return;
  const dx = e.clientX - dragging.x, s = state.screen;
  if (!dragging.moved) {
    if (Math.abs(dx) < 9) return;
    if (s.sheet || s.locked) return;
    dragging.moved = true;
    const id = pageNow();
    track.shown = null;
    track.innerHTML = [-1, 0, 1].map(by => `<div class="pane" style="left:${by * 100}%;right:${-by * 100}%">${pane(by ? beside(id, by) : id)}</div>`).join("");
    track.style.overflow = "visible";
    $("#tags").style.opacity = 0;
  }
  dragging.dx = dx;
  track.style.transform = `translateX(${dx}px)`;
});
function letGo(e, cancelled) {
  if (!dragging || e.pointerId !== dragging.id) return;
  const { dx, at, moved } = dragging, s = state.screen, wide = track.clientWidth, fast = Math.abs(dx) / (performance.now() - at) > 0.45;
  dragging = null;
  const end = () => { track.style.overflow = ""; track.style.transition = ""; $("#tags").style.opacity = ""; sliding = false; track.shown = null; render(); };
  if (!moved) { if (!cancelled && s.dark && !s.locked) onScreen("dark", false); return render(); }
  const by = !cancelled && (Math.abs(dx) > wide * 0.24 || fast && Math.abs(dx) > 24) ? (dx < 0 ? 1 : -1) : 0;
  sliding = true;
  track.style.transition = "transform 0.2s cubic-bezier(0.2, 0.8, 0.2, 1)";
  track.style.transform = `translateX(${-by * 100}%)`;
  if (by) turn(by);
  setTimeout(end, 210);
}
addEventListener("pointerup", e => letGo(e, false));
addEventListener("pointercancel", e => letGo(e, true));
$("#keys4").addEventListener("click", e => {
  const b = e.target.closest("button"), s = state?.screen;
  if (!b || !s) return;
  if (b.dataset.turn) return turn(+b.dataset.turn);
  if (b.id === "k-hold") { s.paused = !s.paused; onScreen("pause", s.paused); }
  else { s.dark = !s.dark; onScreen("dark", s.dark); }
  render();
});
$("#pages").addEventListener("click", e => { const b = e.target.closest("[data-page]"); if (b) openPage(b.dataset.page); });

const RANGES = [[0, "10 min"], [24, "24 h"], [168, "7 days"]], FILTERS = ["Everything", "Warnings", "Errors"];
const seg = (action, choices, chosen) => `<div class="seg">${choices.map(([v, t]) => `<button class="btn cut" data-do="${action}" data-value="${esc(JSON.stringify(v))}" aria-pressed="${v === chosen}">${esc(t)}</button>`).join("")}</div>`;
const doing = (action, value, name, text, extra = "") => `<button class="btn cut${extra}" data-do="${action}" data-value="${esc(JSON.stringify(value))}">${name ? signed(name, text) : esc(text)}</button>`;
let unfolded = null;
const byState = list => [...list].sort((a, b) => a.running - b.running);
function containerList(s) {
  return `<div class="list cols">${byState(s.containers).map(c => `<div><button class="item" data-fold="${esc(c.id)}" aria-expanded="${unfolded === c.id}"><span class="dot ${c.running ? "rise" : "warn"}"></span><span class="grow ellipsis title">${esc(c.name)}</span><span class="meta${c.running ? "" : " tone-warn"}">${c.running ? esc(c.mem) : "Stopped"}</span></button>
    ${unfolded === c.id ? `<div class="unfold row-of">${c.running ? `<button class="btn cut" data-ctr="restart" data-id="${esc(c.id)}">Restart</button><button class="btn cut fault" data-ctr="stop" data-id="${esc(c.id)}">Stop</button>` : `<button class="btn cut signal" data-ctr="start" data-id="${esc(c.id)}">Start</button>`}<button class="btn cut" data-ctr="logs" data-id="${esc(c.id)}">Logs</button></div>` : ""}</div>`).join("") || `<p class="meta">No containers</p>`}</div>`;
}
const PARTS = {
  home: () => `<div class="row-of">${doing("open", "forecast", "sun", "Forecast")}${state.calendar?.calendars.length ? doing("open", "calendar", "calendar", "Calendar") : `<button class="btn cut" data-more="calendars">${signed("calendar", "Calendar")}</button>`}</div><div class="row-of">${doing("open", "briefing", "note", "Briefing")}${doing("open", "reminders", "bell", "Reminders")}</div>`,
  news: (s, at) => { const link = safeUrl(at.story?.link);
    return `<div class="row-of">${doing("story", -1, "up", "Story back")}${doing("story", 1, "down", "Next story")}</div><div class="row-of">${doing("read", null, "screen", "Read there")}${link ? `<a class="btn cut" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${signed("note", "Read here")}</a>` : ""}</div>`; },
  system: (s, at) => seg("range", RANGES, at.range) + `<div class="row-of">${doing("open", "processes", "", "Programs")}${doing("open", "storage", "", "Disks")}${doing("open", "system", "", "Details")}</div><div class="row-of">${doing("open", "controls", "more", "Controls")}</div>`,
  network: (s, at) => { const t = s.speedtest || {};
    return seg("range", RANGES, at.range) + `<div class="row-of"><button class="btn cut" data-speed ${t.running ? "disabled" : ""}>${t.running ? "Testing, about 30 s…" : "Speed test"}</button>${doing("open", "connections", "", "Connections")}</div>${
      t.failed ? `<p class="meta tone-warn">The speed test failed. Try again.</p>` : t.down != null ? `<p class="meta">${t.down} Mbps down, ${t.up} up, ${t.ping} ms. ${esc(t.when_text || "")}</p>` : ""}`; },
  markets: (s, at) => `<div class="list cols">${(s.quotes || []).map(q => `<button class="item" data-do="quote" data-value="${esc(JSON.stringify(q.key))}" aria-pressed="${q.key === at.quote}"><span class="dot ${q.key === at.quote ? "rise" : ""}"></span><span class="grow title">${esc(q.name)}</span><span class="meta ${q.change == null ? "" : q.change < 0 ? "tone-fault" : "tone-rise"}">${q.change == null ? "" : `${q.change < 0 ? "▼" : "▲"} ${Math.abs(q.change).toFixed(1)}%`}</span><span class="title price">${esc(q.price)}</span></button>`).join("")}</div>`,
  containers: containerList,
  logs: (s, at) => seg("filter", FILTERS.map((t, i) => [i, t]), at.filter),
  remote: () => `<button class="btn cut signal" data-view="media">${signed("media", "Open the controls")}</button>`,
  ai: s => `<div class="usage">${(s.usage || []).map(u => `<div><div class="row"><span class="grow title">${esc(u.name)}</span><span class="meta">${esc(u.about)}</span></div>${u.limits.map(x => `<div><div class="row"><span class="grow">${esc(x.name)}</span><span class="meta">${esc(x.resets)}</span><span class="left${x.tone ? ` tone-${x.tone}` : ""}">${esc(x.text)}</span></div><div class="gauge"><i class="${x.tone}" style="width:${x.left}%;--whole:${10000 / Math.max(x.left, 1)}%"></i></div></div>`).join("")}</div>`).join("") || `<p class="meta">No AI agents on this machine, or they haven't answered yet.</p>`}</div>`,
  calendar: s => s.calendar?.calendars.length ? `<div class="row-of">${doing("month", -1, "left", "Month back")}${doing("month", 1, "right", "Next month")}</div><button class="btn cut" data-more="days">${signed("calendar", "What is coming up")}</button><button class="btn cut" data-more="calendars">${signed("calendar", "Add or change calendars")}</button>` : `<button class="btn cut signal" data-more="calendars">${signed("calendar", "Add your calendar")}</button>`,
};
const WIDGETS = {
  timer: () => `<button class="btn cut" data-more="timer">${signed("timer", "Timer")}</button>`, note: () => `<button class="btn cut" data-more="note">${signed("note", "Note")}</button>`,
  calendar: () => `<button class="btn cut" data-more="days">${signed("calendar", "Calendar")}</button>`, photo: () => `<button class="btn cut" data-more="photos">${signed("photo", "Photos")}</button>`,
  containers: () => `<button class="btn cut" data-more="containers">${signed("box", "Containers")}</button>`,
};
function partOf(id) {
  const s = state, at = s.screen, sheetAt = at.sheet;
  if (at.locked) return "";
  if (sheetAt) return sheetAt.private ? doing("close", null, "close", "Close it there") : `${sheetAt.pages ? `<div class="row-of">${doing("scroll", -1, "up", "Up")}${doing("scroll", 1, "down", "Down")}</div>` : ""}<div class="row-of"><button class="btn cut" data-more="pad">${signed("pad", "Trackpad")}</button>${doing("close", null, "close", "Close it", " signal")}</div>`;
  const own = (s.own_pages || []).find(p => p.id === id);
  if (own) return `<div class="row-of" style="flex-wrap:wrap">${[...new Set(own.widgets)].map(w => WIDGETS[w]?.() || "").join("")}</div>`;
  return PARTS[id]?.(s, at) || "";
}
$("#screen").addEventListener("click", async e => {
  const b = e.target.closest("button, a");
  if (!b || !state) return;
  const d = b.dataset;
  if (d.do) {
    const value = JSON.parse(d.value);
    if (["range", "quote", "filter"].includes(d.do)) { state.screen[d.do] = value; render(); }
    onScreen(d.do, value);
  }
  else if (d.view) show(d.view);
  else if (d.more) MORE[d.more]();
  else if (d.go) openPage(d.go);
  else if ("speed" in d) { buzz(); state.speedtest = { ...state.speedtest, running: true, failed: false }; render(); tell("/api/speedtest"); }
});
// Containers unfold on the screen's part and on their own sheet alike
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-fold], [data-ctr], [data-system], [data-due]");
  if (!b || !state) return;
  const { fold, ctr, id, system, due, value } = b.dataset;
  if (fold) { buzz(5); unfolded = unfolded === fold ? null : fold; render(); }
  else if (ctr === "logs") containerLogs(id);
  else if (ctr) {
    const name = state.containers.find(c => c.id === id)?.name;
    const back = sheetDraw;
    if (ctr === "stop" && !await sure({ title: `Stop ${name}?`, body: "It stays off until someone starts it again.", action: "Stop" })) return back?.();
    buzz(); unfolded = null; render(); tell(`/api/docker/${ctr}/${encodeURIComponent(id)}`);
  }
  else if (system) { if (await sure(ASKS[system])) { buzz(); tell(`/api/system/${system}`); } }
  else if (due) answerReminder(due, value);
});
async function containerLogs(id) {
  const name = state.containers.find(c => c.id === id)?.name || "";
  openSheet("Logs", name, `<p class="meta">Fetching…</p>`);
  let text = "";
  try { const res = await fetch(`/api/docker/logs/${encodeURIComponent(id)}`); if (!res.ok) throw 0; text = await res.text() || "It wrote nothing yet."; } catch (e) { text = AWAY; }
  if ($("#sheet-title")?.textContent !== name) return;
  $(".sheet-body").innerHTML = `<pre style="max-height:64dvh">${esc(text)}</pre>`;
  $("pre", sheet).scrollTop = 1e9;
}

function drawWrong(s) {
  const f = s.system.findings, box = $("#s-wrong");
  box.hidden = !f.length;
  if (!f.length) return;
  const page = f[0].page, look = page === "containers" ? `<button class="btn cut" data-more="containers">Containers</button>` : `<button class="btn cut" data-go="${esc(page)}">Show it there</button>`;
  put(box, `<div class="cut glass alarm"><div class="card-head"><span class="tone-${f[0].tone}" style="width:26px;display:block">${sign("warn")}</span><div class="grow"><p class="title">${esc(f[0].text)}</p>${f.length > 1 ? `<p class="meta">and ${esc(f.slice(1).map(x => x.text).join(", "))}</p>` : ""}</div></div>
    <div class="row-of">${look}<button class="btn cut signal" data-help>What to do?</button></div></div>`);
}
$("#s-wrong").addEventListener("click", e => { if (e.target.closest("[data-help]")) { show("chat"); say(`${state.system.findings[0]?.text}. What is going on, and what can I do?`, true); } });

// ---------------------------------------------------------------- reminders
const gone = new Map();      // Answered here; the dashboard's own news comes a moment later
function dueNow() {
  for (const [id, at] of gone) if (Date.now() - at > 3000) gone.delete(id);
  return (state?.reminders?.due || []).filter(r => !gone.has(r.id));
}
function dueCards() {
  return dueNow().map(r => `<div class="cut glass"><div class="card-head"><span style="width:26px;display:block" class="tone-rise">${sign("bell")}</span><div class="grow"><p class="title">${esc(r.text)}</p><p class="meta">${esc(r.when)}</p></div></div>
    <div class="row-of">${r.event ? "" : `<button class="btn cut" data-due="later" data-value="${esc(r.id)}">Later</button>`}<button class="btn cut signal" data-due="done" data-value="${esc(r.id)}">${r.event ? "OK" : "Done"}</button></div></div>`).join("");
}
function inSeconds(key) {
  const at = new Date();
  if (key === "evening") { at.setHours(20, 0, 0, 0); if (at <= new Date()) at.setDate(at.getDate() + 1); }
  else { at.setDate(at.getDate() + 1); at.setHours(9, 0, 0, 0); }
  return Math.max(60, Math.round((at - new Date()) / 1000));
}
const LATER = [["10 minutes", () => 600], ["30 minutes", () => 1800], ["1 hour", () => 3600], ["3 hours", () => 10800], ["Evening", () => inSeconds("evening")], ["Tomorrow", () => inSeconds("tomorrow")]];
function answerReminder(action, id) {
  if (action === "done") { buzz(15); gone.set(id, Date.now()); render(); return tell("/api/reminders/done", { id }); }
  openSheet("Later", dueNow().find(r => r.id === id)?.text || "", `<div class="tiles">${LATER.map(([t], i) => `<button class="btn cut" style="min-height:64px" data-i="${i}">${t}</button>`).join("")}</div>`);
  $$("[data-i]", sheet).forEach(b => b.onclick = () => { buzz(); gone.set(id, Date.now()); closeSheet(); render(); tell("/api/reminders/later", { id, seconds: LATER[+b.dataset.i][1]() }); });
}
const forInput = d => new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
function remindersSheet() {
  const list = () => (state.reminders?.coming || []).map(r => `<div class="item"><div class="grow wrap"><p class="title">${esc(r.text)}</p><p class="meta">${esc(r.when)}</p></div><button class="btn cut square" data-drop="${esc(r.id)}" aria-label="Remove ${esc(r.text)}">${sign("close")}</button></div>`).join("");
  const draw = () => { const box = $("#re-list"); if (box) put(box, list()); };
  openSheet("Desk", "Reminders", `<form class="part" id="re-form"><span class="cut box"><input id="re-text" maxlength="200" placeholder="What should I remind you of?" aria-label="Reminder"></span>
    <div class="scroller" style="margin:0;padding:0">${LATER.map(([t], i) => `<button type="button" class="btn cut" data-i="${i}">${t}</button>`).join("")}</div>
    <span class="cut box"><input type="datetime-local" id="re-at" aria-label="When"></span><span class="cut box"><select id="re-every" aria-label="How often"><option value="">Once</option><option value="day">Every day</option><option value="weekday">Weekdays</option><option value="week">Every week</option><option value="month">Every month</option></select></span>
    <button class="btn cut signal">Remind me</button></form><div class="list" id="re-list"></div>`, { draw });
  draw();
  const at = $("#re-at");
  at.value = forInput(new Date(Date.now() + 3600e3));
  $$("[data-i]", sheet).forEach(b => b.onclick = () => { at.value = forInput(new Date(Date.now() + LATER[+b.dataset.i][1]() * 1000)); $$("[data-i]", sheet).forEach(x => x.setAttribute("aria-pressed", x === b)); });
  at.oninput = () => $$("[data-i]", sheet).forEach(x => x.setAttribute("aria-pressed", false));
  $("#re-form").onsubmit = async e => {
    e.preventDefault();
    const text = $("#re-text").value.trim();
    if (!text) return $("#re-text").focus();
    if (new Date(at.value) <= new Date()) return showToast("That time is already over", "failed");
    if (await tell("/api/reminders/add", { text, at: at.value, every: $("#re-every").value })) { buzz(15); $("#re-text").value = ""; showToast("I will remind you", "done"); }
  };
  $("#re-list").onclick = e => { const b = e.target.closest("[data-drop]"); if (b) { b.closest(".item").remove(); tell("/api/reminders/remove", { id: b.dataset.drop }); } };
}

