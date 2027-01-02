"use strict";
const $ = (sel, root = document) => root.querySelector(sel), $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : null;
const buzz = (ms = 8) => navigator.vibrate?.(ms);
const keep = (key, value) => { try { value === undefined ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch (e) {} };
const kept = key => { try { return localStorage.getItem(key); } catch (e) { return null; } };
// Only touch the page when something changed: a redraw would swallow a tap or reload a picture
function put(el, html) { if (el.shown !== html) { el.shown = html; el.innerHTML = html; } }
const AWAY = "The dashboard didn't answer. Check the connection and try again.";
let state = null;

// ------------------------------------------------------------------ signs
const line = (d, w = 2.2) => `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
const solid = d => `<path d="${d}" fill="currentColor" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>`;
const SPEAKER = solid("M3 9.5h3L11 5v14l-5-4.5H3z");
const SIGNS = {
  play: solid("M7 4.5v15l12-7.5z"), pause: solid("M6 5h3.5v14H6zM14.5 5H18v14h-3.5z"), stop: solid("M6 6h12v12H6z"),
  next: solid("M5 6v12l9-6z") + line("M18.5 6v12"), previous: solid("M19 6v12l-9-6z") + line("M5.5 6v12"),
  up: line("M5 15l7-7 7 7"), down: line("M5 9l7 7 7-7"), left: line("M15 5l-7 7 7 7"), right: line("M9 5l7 7-7 7"),
  power: line("M12 3v9M6.5 6.5a8 8 0 1 0 11 0"), back: line("M8 4L3.5 8.5 8 13M3.5 8.5H15a5.5 5.5 0 0 1 0 11H8"),
  home: line("M3 11.5L12 4l9 7.5M6 10v10h12V10"), plus: line("M12 4v16M4 12h16"), minus: line("M4 12h16"),
  sound: SPEAKER + line("M15 9a4.2 4.2 0 0 1 0 6M18 6a8.4 8.4 0 0 1 0 12", 2), mute: SPEAKER + line("M15.5 9.5l5 5M20.5 9.5l-5 5", 2),
  tv: line("M3 5h18v12H3zM8 21h8", 2), speaker: line("M6 3h12v18H6zM12 18a3 3 0 1 0 0-6 3 3 0 0 0 0 6M12 7h.01", 2),
  screen: line("M3 5h18v12H3zM9 21h6M12 17v4", 2), media: solid("M9 17.5a2.8 2.3 0 1 1-1-1.7zM20 15.5a2.8 2.3 0 1 1-1-1.7z") + line("M9 17V5.5l11-2V15", 2),
  chat: line("M3 4h18v13H11l-5 4v-4H3z", 2), more: solid("M5 11h.01v2H5zM12 11h.01v2H12zM19 11h.01v2H19z"), close: line("M5 5l14 14M19 5L5 19"),
  moon: line("M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z", 2), sun: line("M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4", 2),
  hold: line("M7 11V7a5 5 0 0 1 10 0v4M5 11h14v9H5z", 2), turning: line("M20 12a8 8 0 1 1-2.5-5.8M18 2.5v4h-4", 2),
  box: line("M12 3l8.5 4.5v9L12 21l-8.5-4.5v-9zM3.5 7.5L12 12l8.5-4.5M12 12v9", 2), timer: line("M12 6a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15M12 10v4l2.5 1.5M9.5 2.5h5", 2),
  note: line("M5 3h14v12l-5 6H5zM14 21v-6h5M8.5 8h7M8.5 12h4", 2), bell: line("M5 17c2-2 1.5-4.5 1.8-7a5.2 5.2 0 0 1 10.4 0c.300 2.5-.200 5 1.8 7zM10 20.5h4", 2),
  photo: line("M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 5M15.5 9h.01", 2), calendar: line("M4 5h16v15H4zM4 10h16M8 2.5V7M16 2.5V7", 2),
  mic: line("M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7", 2), pad: line("M4 4h16v16H4zM4 15h16M12 15v5", 2), share: line("M12 15V3.5M7.5 8L12 3.5 16.5 8M5 12v8.5h14V12", 2), update: line("M12 3.5V15M7.5 10.5L12 15l4.5-4.5M5 20h14", 2),
  refresh: line("M20 12a8 8 0 1 1-2.5-5.8M18 2.5v4h-4", 2), send: line("M12 20V4.5M5.5 11L12 4.5 18.5 11"), warn: line("M12 4L2.5 20h19zM12 10v4.5M12 17.3h.01", 2),
};
const sign = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${SIGNS[name]}</svg>`;
const signed = (name, text) => `${sign(name)}<span>${esc(text)}</span>`;
put($("#more"), sign("more")); put($("#cert-hint-close"), sign("close")); put($("#c-go"), sign("send")); put($("#c-new"), sign("plus"));
put($("#askbar"), signed("chat", "Ask or tell me…")); $$(".talk").forEach(b => put(b, sign("mic")));
put($('[data-turn="-1"]'), sign("left")); put($('[data-turn="1"]'), sign("right"));
for (const [view, text] of [["screen", "Screen"], ["media", "Media"], ["chat", "Chat"]]) put($(`#dock [data-view="${view}"]`), signed(view, text));
for (const [key, name] of Object.entries({ POWER: "power", VOLUME_MUTE: "mute", VOLUME_DOWN: "minus", VOLUME_UP: "plus", BACK: "back", HOME: "home", MEDIA_PLAY_PAUSE: "play", DPAD_UP: "up", DPAD_DOWN: "down", DPAD_LEFT: "left", DPAD_RIGHT: "right" })) put($(`[data-key="${key}"]`), sign(name));
for (const name of ["previous", "next", "stop"]) put($(`[data-rm="${name}"]`), sign(name));
put($('[data-step="-4"]'), sign("minus")); put($('[data-step="4"]'), sign("plus"));

// ---------------------------------------------------------------- sending
// Gives "" when it went well, else what to tell the person
async function send(url, body, raw) {
  try {
    const res = await fetch(url, { method: "POST", ...(raw ? { body } : body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
    if (res.status === 401) { showPairing(); return "Pair this phone first."; }
    if (res.ok) return "";
    if (res.status === 403) {        // Away from home the NUC wants the PIN before anything that interrupts it
      const { detail } = await res.json();
      if (detail?.pin && await givePin()) return send(url, body, raw);
      return detail?.pin ? "" : String(detail?.text || detail || AWAY);
    }
    return [413, 422].includes(res.status) ? String((await res.json()).detail) : AWAY;
  } catch (e) { return AWAY; }
}
async function tell(url, body) {
  const wrong = await send(url, body);
  if (wrong) showToast(wrong, "failed");
  return !wrong;
}
const onScreen = (action, value = null) => { buzz(); return tell(`/api/screen/${action}`, { value }); };

// ---------------------------------------------------------- sheet, toast
const scrim = $("#scrim"), sheet = $("#sheet");
let lastFocus = null, sheetDraw = null;     // sheetDraw: draws the open sheet anew when the state changes
function openSheet(area, title, html, { alarm = false, draw = null } = {}) {
  if (scrim.hidden) lastFocus = document.activeElement;
  sheet.className = `cut glass sheet${alarm ? " alarm" : ""}`;
  sheet.innerHTML = `<div class="sheet-head"><span class="mono">${esc(area)}<i>//</i></span><h2 class="grow ellipsis" id="sheet-title">${esc(title)}</h2><button class="icon" data-close aria-label="Close">${sign("close")}</button></div><div class="sheet-body">${html}</div>`;
  scrim.hidden = false;
  sheetDraw = draw;
}
function closeSheet() { if (scrim.hidden) return; scrim.hidden = true; sheetDraw = null; sheet.innerHTML = ""; lastFocus?.focus?.({ preventScroll: true }); scrim.dispatchEvent(new Event("gone")); }
scrim.addEventListener("click", e => { if (e.target === scrim || e.target.closest("[data-close]")) closeSheet(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeSheet(); });
function sure({ title, body, action, destructive = true }) {
  return new Promise(resolve => {
    openSheet("Sure?", title, `<p>${esc(body)}</p><div class="row-of"><button class="btn cut" data-close>Cancel</button><button class="btn cut ${destructive ? "fault" : "signal"}" id="sheet-go">${esc(action)}</button></div>`, { alarm: destructive });
    let yes = false;
    scrim.addEventListener("gone", () => resolve(yes), { once: true });
    $("#sheet-go").onclick = () => { yes = true; closeSheet(); };
  });
}
// True once the NUC took the PIN; it then counts for ten minutes
function givePin() {
  return new Promise(resolve => {
    openSheet("Away", "Your PIN", `<p>Away from home this needs the PIN of the dashboard.</p><form class="part" id="pin-form"><span class="cut box"><input id="pin" type="password" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" autocomplete="off" placeholder="Four digits" aria-label="PIN"></span><p class="meta" id="pin-wrong" role="alert"></p><button class="btn cut signal">Go on</button></form>`);
    let right = false;
    scrim.addEventListener("gone", () => resolve(right), { once: true });
    $("#pin").focus();
    $("#pin-form").onsubmit = async e => {
      e.preventDefault();
      const wrong = /^\d{4}$/.test($("#pin").value) ? await send("/api/away/unlock", { pin: $("#pin").value }) : "A PIN has four digits.";
      if (!$("#pin")) return;       // Closed meanwhile
      if (!wrong) { right = true; closeSheet(); } else { $("#pin").value = ""; $("#pin-wrong").textContent = wrong; $("#pin").focus(); }
    };
  });
}
const toast = $("#toast");
let toastTimer = null, seenAction = null;
function showToast(message, kind = "busy") {
  $("#toast-text").textContent = message; $("#toast-heard").hidden = true;
  $("#toast-dot").className = "dot " + (kind === "busy" ? "busy" : kind === "failed" ? "fault" : "rise");
  toast.classList.toggle("alarm", kind === "failed");
  toast.classList.remove("gone");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.add("gone"), kind === "busy" ? 120000 : 3800);
}
// The result of something said. The words are behind a sign, as they may be a little off
function showSaid(result, heard) {
  showToast(result, "done");
  const b = $("#toast-heard");
  b.hidden = false; put(b, sign("mic"));
  const later = ms => { clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.classList.add("gone"), ms); };
  later(5000);
  b.onclick = e => { e.stopPropagation(); const open = $("#toast-text").textContent === result; $("#toast-text").textContent = open ? `I heard: “${heard}”` : result; later(6000); };
}
toast.addEventListener("click", () => toast.classList.add("gone"));
function syncAction(action) {
  if (!action?.id) return;
  const first = seenAction === null;
  if (action.id === seenAction) return;
  seenAction = action.id;
  if (first && !(action.state === "busy" && Date.now() / 1000 - action.at < 120)) return;     // Old news
  showToast(action.message, action.state);
}

