// ------------------------------------------------------------------ pairing
let pairRequest = null;
const pairBox = $("#pair");
// An iPad says it is a Mac, and an Android tablet only leaves out "Mobile"
const AGENT = navigator.userAgent, IPAD = /iPad/.test(AGENT) || /Macintosh/.test(AGENT) && navigator.maxTouchPoints > 1;
const IT = IPAD || /Android/.test(AGENT) && !/Mobile/.test(AGENT) ? "tablet" : "phone";
function guessName() { return IPAD ? "iPad" : /iPhone/.test(AGENT) ? "iPhone" : /Android/.test(AGENT) ? `Android ${IT}` : "Browser"; }
function pairStep(request, error = "") {
  pairRequest = request;
  $("#pair-name-field").hidden = !!request;
  $("#pair-code-field").hidden = $("#pair-back").hidden = !request;
  $("#pair-title").textContent = request ? "Enter the code" : `Pair this ${IT}`;
  $("#pair-go").textContent = request ? "Pair" : "Show the code";
  $("#pair-error").textContent = error;
  if (request) { $("#pair-code").value = ""; $("#pair-code").focus(); }
}
function showPairing() {
  stopLive();
  if (!pairBox.hidden) return;
  $("#pair-text").textContent = `Only paired ${IT}s can see and control the NUC. A code will appear on its screen.`;
  $("#pair-name-field .meta").textContent = `Name for this ${IT}`;
  if (!$("#pair-name").value) $("#pair-name").value = guessName();
  pairBox.hidden = false;
  pairStep(null);
}
async function pairCall(step, body) {
  const res = await fetch(`/api/pair/${step}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const answer = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(answer.detail || "That didn't work. Try again."), { refused: true });
  return answer;
}
$("#pair-form").addEventListener("submit", async e => {
  e.preventDefault();
  const go = $("#pair-go");
  go.disabled = true;
  try {
    if (!pairRequest) pairStep((await pairCall("start", { name: $("#pair-name").value })).request);
    else {
      await pairCall("confirm", { request: pairRequest, code: $("#pair-code").value.replace(/\D/g, "") });
      pairBox.hidden = true;
      buzz(20); showToast(`This ${IT} is paired`, "done");
      wake();
      if (getComputedStyle($(".backdrop")).backgroundImage.includes("/api/")) setTimeout(() => location.reload(), 1200);  // Refused until now
    }
  } catch (err) {
    const over = /again\.$/.test(err.message) && pairRequest;
    pairStep(over ? null : pairRequest, err.refused ? err.message : AWAY);
  } finally { go.disabled = false; }
});
$("#pair-back").onclick = () => { pairCall("cancel", { request: pairRequest }).catch(() => {}); pairStep(null); };

// --------------------------------------------------------------- connection
// The dashboard says what changes as it changes. The rest is asked now and then, and everything when that line is down
let source = null, live = false, failures = 0, pollTimer = null, chatTimer = null;
function startLive() {
  if (source || document.hidden || !pairBox.hidden || !state?.screen) return;
  source = new EventSource("/api/live");
  source.addEventListener("now", e => {
    live = true;
    const now = JSON.parse(e.data);
    if (!state?.ready) return;
    const { devices: found, timer: t, action, ...rest } = now;
    Object.assign(state, rest);
    state.remote.devices = found;
    takeTimer(t); syncAction(action); render();
  });
  source.addEventListener("chat", e => { live = true; chat = JSON.parse(e.data); renderChat(); renderFoot(); });
  source.onerror = () => { live = false; const shut = source?.readyState === EventSource.CLOSED; if (shut) stopLive(); poll(); };
}
function stopLive() { source?.close(); source = null; live = false; }
function offline(on) {
  document.body.classList.toggle("offline", on);
  if (!on) return state && render();
  $("#st-dot").className = "dot busy warn";
  $("#st-text").textContent = "Can't reach the dashboard…";
}
let asking = false;
async function poll() {
  clearTimeout(pollTimer);
  if (document.hidden || !pairBox.hidden || asking) return;
  asking = true;
  try {
    const res = await fetch("/api/state", { cache: "no-store" });
    if (res.status === 401) { failures = 0; return showPairing(); }
    if (!res.ok) throw new Error(res.status);
    const got = await res.json();
    if (live) { got.screen = state.screen; got.remote.devices = state.remote.devices; got.reminders = state.reminders; } else takeTimer(got.timer);
    state = got;
    const back = failures >= 2;
    failures = 0;
    if (state.ready) render(); else $("#st-text").textContent = "The dashboard is starting…";
    syncAction(state.action);
    if (back) offline(false);
    startLive();
    if (!live) pollChat();
  } catch (e) { if (++failures >= 2) offline(true); }
  finally { asking = false; pollTimer = setTimeout(poll, live ? 6000 : 2000); }
}
async function pollChat() {
  clearTimeout(chatTimer);
  if (live || document.hidden) return;
  try { const res = await fetch("/api/chat", { cache: "no-store" }); if (res.ok) { chat = await res.json(); renderChat(); renderFoot(); } } catch (e) { /* poll() says so */ }
  if (chat?.busy) chatTimer = setTimeout(pollChat, 600);
}
function wake() { if (document.hidden) { stopLive(); clearTimeout(pollTimer); } else poll(); }
document.addEventListener("visibilitychange", wake);
addEventListener("online", wake);
matchMedia("(min-width: 900px)").addEventListener("change", () => { if (matchMedia("(min-width: 900px)").matches && view === "chat") show("screen"); else renderFoot(); });

// Something shared from another app waits in a cache of the service worker. It shows here first: any website can open
// that address, so nothing goes to the dashboard without a tap
async function takeShared() {
  if (!new URLSearchParams(location.search).has("shared")) return;
  history.replaceState(null, "", "/");
  const box = await caches.open("shared"), photo = await box.match("/shared/photo"), words = await box.match("/shared/words");
  await caches.delete("shared");
  if (photo) {
    const file = await photo.blob();
    if (await sure({ title: "Show this photo?", body: "It opens on the dashboard and stays in its album.", action: "Show it", destructive: false })) showPhoto(file);
  } else if (words) shareSheet(await words.json());
}

tvMode = kept("tv") === "1";
show(kept("view") === "media" ? "media" : "screen");
poll();
takeShared();

// A service worker only registers when the certificate is trusted; without one the app can't be installed
function certHint() { if (!kept("certHintDismissed")) $("#cert-hint").hidden = false; }
$("#cert-hint-close").onclick = () => { $("#cert-hint").hidden = true; keep("certHintDismissed", "1"); };
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(certHint);
else if (!window.isSecureContext) certHint();
