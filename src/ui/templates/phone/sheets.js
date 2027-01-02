// ------------------------------------------------------------- everything else
const ASKS = {
  "restart-docker": { title: "Restart Docker?", body: "Every container stops and starts again. Sites and services are unavailable for a minute or so.", action: "Restart Docker", destructive: false },
  "update": { title: "Install updates?", body: "They install in the background. The dashboard keeps running while it works.", action: "Install updates", destructive: false },
  "restart-app": { title: "Restart the dashboard?", body: "Its screen goes blank for a few seconds and this app reconnects on its own.", action: "Restart", destructive: false },
  "reboot": { title: "Reboot the server?", body: "Everything on this machine goes offline for a few minutes, including all containers.", action: "Reboot now" },
  "shutdown": { title: "Shut down the server?", body: "It stays off until someone presses its power button.", action: "Shut down" },
};
function moreSheet() {
  if (!state) return;
  const tile = (key, name, text) => `<button class="btn cut" data-more="${key}">${signed(name, text)}</button>`;
  const server = (key, name, text, fault) => `<button class="btn cut${fault ? " fault" : ""}" data-system="${key}">${name ? signed(name, text) : text}</button>`;
  openSheet("NUC", "Everything else", `<div class="tiles">${tile("reminders", "bell", "Reminders")}${tile("timer", "timer", "Timer")}${tile("note", "note", "Note")}${tile("pad", "pad", "Trackpad")}${tile("share", "share", "Show there")}${tile("photos", "photo", "Photos")}${tile("days", "calendar", "Calendar")}${tile("containers", "box", "Containers")}${tile("calendars", "plus", "Add calendar")}${state.report ? tile("report", "share", "Report") : ""}</div>
    <p class="mono">Server</p><p class="meta">${esc(state.system.context)}</p><div class="row-of">${server("update", "", "Install updates")}${server("restart-docker", "", "Restart Docker")}</div><div class="row-of">${server("restart-app", "refresh", "Restart the dashboard")}</div><div class="row-of">${server("reboot", "refresh", "Reboot", true)}${server("shutdown", "power", "Shut down", true)}</div>`);
}
sheet.addEventListener("click", e => { const b = e.target.closest("[data-more]"); if (b) { buzz(5); MORE[b.dataset.more](); } });
const MORE = { reminders: remindersSheet, timer: timerSheet, note: noteSheet, pad: openPad, share: () => shareSheet(), photos: photosSheet, days: daysSheet, calendars: calendarsSheet, containers: containersSheet, report: reportSheet };
async function reportSheet() {
  const got = await fetch("/api/report").catch(() => null);
  if (!got || !got.ok) { showToast("The report is gone. Make it again on the dashboard", "fault"); return; }
  const text = await got.text();
  openSheet("Dashboard", "Report", `<p class="meta">Copy this and paste it in the issue. Nothing is sent by itself.</p><pre style="max-height:52dvh" tabindex="0">${esc(text)}</pre><div class="row-of"><a class="btn cut" href="https://github.com/AraneaDev/nuc-dashboard/issues/new?template=bug.md" target="_blank" rel="noopener">New issue</a><button class="btn cut signal" data-copy>Copy</button></div>`);
  $("[data-copy]", sheet).onclick = async () => { try { await navigator.clipboard.writeText(text); buzz(15); showToast("Copied", "done"); } catch { getSelection().selectAllChildren($("pre", sheet)); showToast("Hold the text to copy it", "fault"); } };
}
function containersSheet() {
  const draw = () => { if ($("#ct")) put($("#ct"), containerList(state)); else { openSheet("Docker", "Containers", `<div id="ct"></div>`, { draw }); put($("#ct"), containerList(state)); } };
  openSheet("Docker", "Containers", `<div id="ct"></div>`, { draw });
  draw();
}
function noteSheet() {
  openSheet("Desk", "Note", `<span class="cut box"><textarea id="note-text" rows="6" maxlength="4000" placeholder="Everyone sees this on the dashboard" aria-label="Note"></textarea></span><div class="row-of"><button class="btn cut" data-empty>Clear</button><button class="btn cut signal" data-keep>Save</button></div>`);
  const box = $("#note-text");
  box.value = state.note || "";
  $("[data-empty]", sheet).onclick = () => { box.value = ""; box.focus(); };
  $("[data-keep]", sheet).onclick = async () => { if (await tell("/api/desk/note", { value: box.value })) { state.note = box.value; buzz(15); closeSheet(); } };
}

// The timer: what is left counts down here between two messages
let timer = { state: "idle", left: 0, length: 0 }, timerAt = 0;
function takeTimer(t) { timer = t; timerAt = performance.now(); }
function timerText() {
  const left = Math.ceil(timer.state === "running" ? Math.max(0, timer.left - (performance.now() - timerAt) / 1000) : timer.left);
  const h = Math.floor(left / 3600), m = Math.floor(left % 3600 / 60), two = n => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(left % 60)}` : `${m}:${two(left % 60)}`;
}
setInterval(() => $$(".ticks").forEach(e => { e.textContent = timerText(); }), 250);
const desk = (action, value = null) => { buzz(); return tell(`/api/desk/${action}`, { value }); };
const timerKeys = () => timer.state === "over" ? `<button class="btn cut signal" data-desk="stop">Done</button>` : `<button class="btn cut" data-desk="${timer.state === "paused" ? "resume" : "pause"}">${timer.state === "paused" ? "Go on" : "Pause"}</button><button class="btn cut" data-desk="add" data-value="60">+1 min</button><button class="btn cut" data-desk="stop">Stop</button>`;
document.addEventListener("click", e => { const b = e.target.closest("[data-desk]"); if (b) desk(b.dataset.desk, b.dataset.value ? +b.dataset.value : null); });
function timerSheet() {
  const html = () => `<div class="time ticks${timer.state === "over" ? " tone-warn" : ""}">${timerText()}</div>${timer.state === "idle" ? "" : `<div class="row-of">${timerKeys()}</div>`}
    <div class="tiles">${[1, 3, 5, 10, 15, 20, 30, 45, 60].map(m => `<button class="btn cut" style="min-height:62px" data-desk="timer" data-value="${m * 60}">${m} min</button>`).join("")}</div>`;
  let known = timer.state;
  openSheet("Desk", "Timer", html(), { draw: () => { if (timer.state !== known) { known = timer.state; $(".sheet-body").innerHTML = html(); } } });
}

// Something to look at on the dashboard: a link opens as an article, text large on the screen
function shareSheet({ title = "", text = "", url = "" } = {}) {
  openSheet("Phone", "Show it there", `<p class="meta">Paste a link to read it on the big screen, or type a message for whoever is there.</p><span class="cut box"><textarea id="sh-text" rows="4" maxlength="4000" aria-label="A link or a text"></textarea></span><div class="row-of"><button class="btn cut" data-pick>${signed("photo", "A photo")}</button><button class="btn cut signal" data-send>Show it</button></div><input type="file" accept="image/*" id="sh-photo" hidden>`);
  const box = $("#sh-text"), given = [...new Set([text, url].filter(Boolean))].join("\n") || title;
  box.value = given;
  if (!given) box.focus();
  $("[data-send]", sheet).onclick = async () => { const now = box.value.trim(); if (now && await tell("/api/share", { text: now, title: now === given.trim() && title !== given ? title : "" })) { buzz(15); closeSheet(); showToast("It is on the dashboard", "done"); } };
  $("[data-pick]", sheet).onclick = () => $("#sh-photo").click();
  $("#sh-photo").onchange = async e => { const file = e.target.files[0]; if (file) { closeSheet(); await showPhoto(file); } };
}
async function showPhoto(file) {
  showToast("Sending the photo…");
  const small = await smaller(file).catch(() => null);
  if (!small) return showToast("That photo can't be read", "failed");
  try {
    const res = await fetch("/api/photos", { method: "POST", body: small }), got = await res.json();
    if (!res.ok) return showToast(String(got.detail || AWAY), "failed");
    if (await tell("/api/share", { photo: got.id })) showToast("It is on the dashboard", "done");
  } catch (e) { showToast(AWAY, "failed"); }
}
async function smaller(file) {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" }), scale = Math.min(1, 2000 / Math.max(picture.width, picture.height));
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(picture.width * scale), height: Math.round(picture.height * scale) });
  canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  return new Promise(done => canvas.toBlob(done, "image/jpeg", 0.86));
}
async function photosSheet() {
  openSheet("Album", "Photos", `<p class="meta">They take turns on a page with the photo widget. Those from phones can be removed here.</p><div class="photos" id="ph"></div><button class="btn cut signal" data-pick>${signed("plus", "Add photos")}</button><input type="file" accept="image/*" multiple id="ph-files" hidden>`);
  const fill = async () => {
    try {
      const got = await (await fetch("/api/photos")).json();
      if ($("#ph")) $("#ph").innerHTML = got.photos.filter(p => /^[0-9a-f]+$/.test(p.id)).slice(0, 60).map(p => `<div><img src="/api/photos/${p.id}" alt="" loading="lazy">${p.mine ? `<button data-gone="${p.id}" aria-label="Remove">×</button>` : ""}</div>`).join("") || `<p class="meta">No photos yet</p>`;
    } catch (e) { showToast(AWAY, "failed"); }
  };
  $("[data-pick]", sheet).onclick = () => $("#ph-files").click();
  $("#ph-files").onchange = async e => {
    for (const file of e.target.files) {
      showToast("Sending…");
      const small = await smaller(file).catch(() => null), wrong = small ? await send("/api/photos", small, true) : "That photo can't be read";
      if (wrong) return showToast(wrong, "failed"), fill();
    }
    showToast("Sent", "done"); fill();
  };
  $("#ph").onclick = async e => { const b = e.target.closest("[data-gone]"); if (b && await tell(`/api/photos/${b.dataset.gone}/remove`)) b.parentElement.remove(); };
  fill();
}
const COLORS = { mint: "#3bff9e", violet: "#b3a1ff", sky: "#5cc8ff", pink: "#ff8ad1", sand: "#e8c48a", lime: "#c6f24e" };
const hueOf = id => COLORS[state.calendar.calendars.find(x => x.id === id)?.color] || COLORS.mint;
function daysSheet() {
  const c = state.calendar;
  if (!c?.calendars.length) return calendarsSheet();
  openSheet("Calendar", "Coming up", c.days.map(d => `<div><p class="day${d.name === "Today" ? " today" : ""}">${esc(d.name)}</p>${d.events.map(e => `<div class="event"><span class="meta">${esc(e.time)}</span><i style="background:${hueOf(e.calendar)}"></i><span>${esc(e.title)}${e.place || e.end ? `<br><span class="meta">${esc([e.end ? `until ${e.end}` : "", e.place].filter(Boolean).join(", "))}</span>` : ""}</span></div>`).join("")}</div>`).join("") || `<p class="meta">Nothing planned in the coming weeks</p>`);
}
const howRead = x => x.why || (!x.at ? "Reading…" : state.calendar.days.some(d => d.events.some(e => e.calendar === x.id)) ? "Up to date" : "Up to date, nothing coming up");
// Reading takes a moment, so the open sheet follows along; drawing it again would take away what someone is typing
function drawRead() {
  $$("[data-read]", sheet).forEach(p => { const x = state.calendar.calendars.find(c => c.id === p.dataset.read); if (x) { p.textContent = howRead(x); p.classList.toggle("tone-warn", !!x.why); } });
}
function calendarsSheet(problem = "", typed = {}) {
  const c = state.calendar;
  openSheet("Calendar", "Calendars", `<div class="list">${c.calendars.map(x => `<div class="item"><button class="hue" data-paint="${esc(x.id)}" aria-label="Another colour for ${esc(x.name)}"><i style="background:${hueOf(x.id)}"></i></button><div class="grow wrap"><p class="title">${esc(x.name)}</p><p class="meta${x.why ? " tone-warn" : ""}" data-read="${esc(x.id)}">${esc(howRead(x))}</p></div><button class="btn cut square" data-drop="${esc(x.id)}" aria-label="Remove ${esc(x.name)}">${sign("close")}</button></div>`).join("")}</div>
    <span class="cut box"><input id="cal-name" maxlength="20" placeholder="Name" aria-label="Name"></span><span class="cut box"><input id="cal-url" type="url" autocapitalize="off" autocomplete="off" maxlength="2000" placeholder="Private iCal link" aria-label="Private iCal link"></span>
    <p class="meta tone-warn" id="cal-problem">${esc(problem)}</p><button class="btn cut signal" id="cal-add">Add this calendar</button>
    <p class="meta">Google Calendar on a computer: Settings, your calendar, “Secret address in iCal format”. Not the public address: that one only says “Busy”. Outlook on the web: Settings, Shared calendars, Publish a calendar, ICS link. Whoever has the link can read the calendar; it stays on the NUC.</p>
    ${c.agents.length ? `<div><p class="title">May read your calendar</p>${c.agents.map(a => `<label class="item"><span class="grow">${esc(a.name)}</span><input type="checkbox" class="check" data-reader="${esc(a.id)}" ${a.on ? "checked" : ""}></label>`).join("")}</div>` : ""}`);
  $("#cal-name").value = typed.name || ""; $("#cal-url").value = typed.url || "";
  const change = async (action, body, keepTyped) => {
    const now = { name: $("#cal-name").value, url: $("#cal-url").value }, wrong = await send(`/api/calendar/${action}`, body);
    if (wrong) { if ($("#cal-problem")) $("#cal-problem").textContent = wrong; return; }
    await new Promise(done => setTimeout(done, 200)); await poll();
    if ($("#cal-name")) calendarsSheet("", keepTyped ? now : {});
  };
  $("#cal-add").onclick = () => change("add", { name: $("#cal-name").value, url: $("#cal-url").value });
  $$("[data-paint]", sheet).forEach(b => b.onclick = () => { const all = Object.keys(COLORS), now = c.calendars.find(x => x.id === b.dataset.paint).color; change("paint", { id: b.dataset.paint, color: all[(all.indexOf(now) + 1) % all.length] }, true); });
  $$("[data-drop]", sheet).forEach(b => b.onclick = async () => { const x = c.calendars.find(y => y.id === b.dataset.drop); if (await sure({ title: `Remove ${x.name}?`, body: "Its appointments disappear from the dashboard. The calendar itself stays as it is.", action: "Remove" })) { await tell("/api/calendar/remove", { id: x.id }); await poll(); } calendarsSheet(); });
  $$("[data-reader]", sheet).forEach(b => b.onchange = () => change("agent", { agent: b.dataset.reader, on: b.checked }, true));
}

