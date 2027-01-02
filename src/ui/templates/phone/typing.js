// ------------------------------------------------------ typing for the screen
let typingId = null, typeTimer = null;
const typeText = $("#type-text");
function drawTyping(s) {
  const t = s.screen.typing;
  $("#s-typing").hidden = !t;
  if (!t) { typingId = null; return; }
  if (t.id !== typingId) { typingId = t.id; typeText.value = ""; fit(typeText); if (view === "screen" && !document.hidden) $("#screen").scrollTo({ top: 0 }); }
  $("#type-name").textContent = t.name;
  $("#type-go").textContent = t.sends ? "Send" : "Done";
}
typeText.addEventListener("input", () => { fit(typeText); typeTimer ??= setTimeout(() => { typeTimer = null; tell("/api/screen/type", { value: typeText.value }); }, 120); });
$("#type-form").addEventListener("submit", async e => {
  e.preventDefault();
  clearTimeout(typeTimer); typeTimer = null;
  if (typeText.value) await tell("/api/screen/type", { value: typeText.value });
  onScreen("enter"); typeText.value = ""; typeText.blur();
});
typeText.addEventListener("keydown", e => { if (e.key === "Enter" && !state.screen.typing?.long && !e.isComposing) { e.preventDefault(); $("#type-form").requestSubmit(); } });

// ---------------------------------------------------------------- trackpad
const pad = $("#pad"), area = $("#pad-area"), fingers = new Map();
let push = [0, 0], scroll = 0, flying = false, touch = null;
function openPad() { closeSheet(); pad.hidden = false; area.classList.remove("used"); }
async function fly() {          // One message at a time, with everything that came meanwhile
  if (flying) return;
  flying = true;
  while (push[0] || push[1] || scroll) {
    const [dx, dy] = push, by = Math.round(scroll);
    push = [0, 0]; scroll = 0;
    const wrong = dx || dy ? await send("/api/screen/move", { value: [Math.round(dx), Math.round(dy)] }) : by ? await send("/api/screen/wheel", { value: by }) : "";
    if (wrong) { showToast(wrong, "failed"); break; }
    await new Promise(done => setTimeout(done, 16));
  }
  flying = false;
}
area.addEventListener("pointerdown", e => {
  area.setPointerCapture(e.pointerId);
  fingers.set(e.pointerId, [e.clientX, e.clientY]);
  if (fingers.size === 1) touch = { at: performance.now(), far: 0, most: 1 };
  touch.most = Math.max(touch.most, fingers.size);
});
area.addEventListener("pointermove", e => {
  const from = fingers.get(e.pointerId);
  if (!from) return;
  const dx = e.clientX - from[0], dy = e.clientY - from[1], far = Math.hypot(dx, dy);
  fingers.set(e.pointerId, [e.clientX, e.clientY]);
  touch.far += far;
  if (touch.far < 6) return;
  area.classList.add("used");
  const box = area.getBoundingClientRect();
  area.style.setProperty("--x", `${e.clientX - box.left}px`); area.style.setProperty("--y", `${e.clientY - box.top}px`);
  if (touch.most > 1) scroll = Math.max(-1500, Math.min(1500, scroll - dy * 1.6));
  else { const speed = 1.7 + Math.min(2.6, far / 9); push = [push[0] + dx * speed, push[1] + dy * speed].map(v => Math.max(-1900, Math.min(1900, v))); }
  fly();
});
function lift(e) {
  if (!fingers.delete(e.pointerId) || fingers.size || !touch) return;
  if (e.type === "pointerup" && touch.far < 6 && performance.now() - touch.at < 350 && touch.most === 1) press();
  touch = null;
}
const press = async () => { while (flying) await new Promise(done => setTimeout(done, 10)); buzz(12); tell("/api/screen/tap", {}); };
area.addEventListener("pointerup", lift); area.addEventListener("pointercancel", lift);
$("#pad-tap").onclick = press;
$("#pad-back").onclick = () => onScreen("close");
$("#pad-done").onclick = () => { pad.hidden = true; };

