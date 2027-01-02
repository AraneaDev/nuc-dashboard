// ------------------------------------------------------------------ talking
// Hold the button and talk. The sound goes to the NUC as plain samples, which writes it down and forgets it
const RATE = 16000, LONGEST_MS = 29000, AWAY_PX = 90;
let talk = null;
async function startTalk(b) {
  if (talk) return;
  const mine = talk = { b, about: b.dataset.talk === "screen" ? view === "screen" : about, parts: [], x: 0, y: 0 };
  buzz();
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { talk = null; return showToast("The browser only gives its microphone to a page it trusts. Install the certificate first.", "failed"); }
  send("/api/hear/ready");
  try {
    mine.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) {
    if (talk === mine) talk = null;
    return showToast(e.name === "NotAllowedError" ? "Allow the microphone for this page in the settings of the browser." : "There is no microphone to use.", "failed");
  }
  if (talk !== mine) { quiet(mine); return showToast("Hold the button while you talk", "done"); }      // Let go already, or the browser asked first
  mine.recorder = new MediaRecorder(mine.stream);
  mine.recorder.ondataavailable = e => mine.parts.push(e.data);
  mine.recorder.start();
  mine.from = Date.now();
  mine.stop = setTimeout(() => endTalk(true), LONGEST_MS);
  b.classList.add("on");
  showToast("Listening. Let go to send, slide away to cancel");
  try {
    mine.context = new AudioContext();
    const meter = mine.context.createAnalyser(), seen = new Uint8Array(meter.fftSize = 512);
    mine.context.createMediaStreamSource(mine.stream).connect(meter);
    const look = () => { if (talk !== mine) return; meter.getByteTimeDomainData(seen); b.style.setProperty("--level", Math.min(1, Math.max(...seen.map(v => Math.abs(v - 128))) / 40)); requestAnimationFrame(look); };
    look();
  } catch (e) { /* Only the glow of the button is missing */ }
}
function quiet(one) { one.stream?.getTracks().forEach(t => t.stop()); one.context?.close(); one.b.classList.remove("on", "off"); clearTimeout(one.stop); }
async function endTalk(keep) {
  const mine = talk;
  talk = null;
  if (!mine?.recorder) return;        // The microphone wasn't there yet; startTalk says so
  if (keep && Date.now() - mine.from < 300) { keep = false; showToast("Hold the button while you talk", "done"); } else if (!keep) showToast("Not sent", "done");
  if (keep) { buzz(5); showToast("One moment…"); await new Promise(done => setTimeout(done, 200)); }      // The end of the last word
  const whole = new Promise(done => { mine.recorder.onstop = () => done(new Blob(mine.parts)); });
  mine.recorder.stop();
  const sound = await whole;
  quiet(mine);
  if (!keep) return;
  try {
    const heard = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(await sound.arrayBuffer());      // Also brings it to this rate
    const from = heard.getChannelData(0), samples = new DataView(new ArrayBuffer(from.length * 2));
    from.forEach((v, i) => samples.setInt16(i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
    const res = await fetch(`/api/hear${mine.about && subject() ? "?about=true" : ""}`, { method: "POST", body: samples.buffer });
    if (res.status === 401) { toast.click(); return showPairing(); }
    const got = await res.json();
    if (!res.ok) return showToast(String(got.detail || AWAY), "failed");
    if (got.kind === "chat") { toast.click(); if (view !== "chat" && !matchMedia("(min-width: 900px)").matches) show("chat"); if (!live) pollChat(); return; }
    if (got.kind === "done") return showSaid(got.text, got.heard);
    showToast(got.heard ? `“${got.heard}” ${got.text}` : got.text, "failed");
    if (got.kind === "failed" && got.heard && !text.value) { text.value = got.heard; fit(text); }      // To change or send after all
  } catch (e) { showToast(AWAY, "failed"); }
}
const strayed = e => Math.hypot(e.clientX - talk.x, e.clientY - talk.y) > AWAY_PX;
$$(".talk").forEach(b => {
  b.addEventListener("pointerdown", e => { e.preventDefault(); b.setPointerCapture(e.pointerId); startTalk(b); if (talk) { talk.x = e.clientX; talk.y = e.clientY; } });
  b.addEventListener("pointermove", e => { if (talk?.recorder) b.classList.toggle("off", strayed(e)); });
  b.addEventListener("pointerup", e => { if (talk) endTalk(!strayed(e)); });
  b.addEventListener("pointercancel", () => { if (talk) endTalk(false); });
  b.addEventListener("contextmenu", e => e.preventDefault());
  b.addEventListener("keydown", e => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); startTalk(b); } });
  b.addEventListener("keyup", e => { if (e.key === " " || e.key === "Enter") endTalk(true); });
});
document.addEventListener("visibilitychange", () => { if (document.hidden && talk) endTalk(false); });

const fit = box => { box.style.height = "auto"; box.style.height = `${box.scrollHeight}px`; };
$("#c-form").addEventListener("submit", e => { e.preventDefault(); if (chat?.busy) return tellChat("stop"); const words = text.value.trim(); if (words) say(words); });
$("#c-go").addEventListener("pointerdown", e => e.preventDefault());        // The keyboard stays
text.addEventListener("input", () => { fit(text); renderChat(); });
text.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!chat?.busy) $("#c-form").requestSubmit(); } });
$("#c-ideas").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if ("about" in b.dataset) { about = !about; return renderChat(); }
  const idea = b.dataset.idea;
  if (idea.endsWith("…")) { text.value = idea.slice(0, -1); fit(text); text.focus(); renderChat(); } else say(idea);
});
$("#c-new").onclick = () => tellChat("new");
$("#c-agents").addEventListener("click", e => { const b = e.target.closest("[data-agent]"); if (b) tellChat("agent", { agent: b.dataset.agent }); });
list.addEventListener("click", e => {
  const heard = e.target.closest("[data-heard]");
  if (heard) { const words = heard.parentElement.nextElementSibling; words.hidden = !words.hidden; heard.setAttribute("aria-expanded", !words.hidden); return; }
  const b = e.target.closest("[data-yes], [data-no], [data-undo]");
  if (!b) return;
  buzz(12); b.disabled = true;
  if (b.dataset.undo) tellChat("undo", { id: +b.dataset.undo }); else tellChat("answer", { id: +(b.dataset.yes || b.dataset.no), yes: !!b.dataset.yes });
});
// While someone types, the keyboard takes the place of everything else at the foot
document.addEventListener("focusin", e => document.body.classList.toggle("keys", e.target === text && !matchMedia("(pointer: fine)").matches));
document.addEventListener("focusout", () => document.body.classList.remove("keys"));
// An iPhone lays its keyboard over the page instead of making it smaller
visualViewport?.addEventListener("resize", () => { document.body.style.setProperty("--tall", `${visualViewport.height}px`); scrollTo(0, 0); if (view === "chat") list.scrollTop = list.scrollHeight; });

// A short tap with two fingers opens and closes the chat, as on the dashboard
let two = null;
document.addEventListener("touchstart", e => {
  if (e.touches.length === 1) two = { at: Date.now(), count: 1, good: pad.hidden && scrim.hidden, from: {} };
  if (!two) return;
  two.count = Math.max(two.count, e.touches.length);
  for (const t of e.changedTouches) two.from[t.identifier] = [t.clientX, t.clientY];
}, { passive: true });
document.addEventListener("touchmove", e => { for (const t of e.changedTouches) { const from = two?.from[t.identifier]; if (from && Math.hypot(t.clientX - from[0], t.clientY - from[1]) > 24) two.good = false; } }, { passive: true });
document.addEventListener("touchcancel", () => { two = null; });
let before = "screen";
document.addEventListener("touchend", e => {
  if (e.touches.length || !two) return;
  const tapped = two.good && two.count === 2 && Date.now() - two.at < 450;
  two = null;
  if (!tapped || !$("#pair").hidden) return;
  e.preventDefault();      // No click on what was under a finger
  if (view === "chat") show(before); else { before = view; about = true; show("chat"); }
}, { passive: false });

