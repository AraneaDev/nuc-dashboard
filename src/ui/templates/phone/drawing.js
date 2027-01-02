// ------------------------------------------------------------------ drawing
function drawStatus(s) {
  const f = s.system.findings, tone = f.length ? s.system.tone : "rise";
  $("#st-dot").className = "dot " + tone;
  $("#st-text").textContent = f.length ? f[0].text : "All is well";
}
$("#st-text").onclick = () => { if (state) { show("screen"); $("#screen").scrollTo({ top: 0, behavior: "smooth" }); } };
function drawScreen(s) {
  const at = s.screen, id = pageNow(), old = !at?.page;
  for (const el of [$("#stage"), $("#places"), $("#keys4"), $("#pages")]) el.hidden = old;
  if (old) return put($("#s-part"), `<div class="cut glass"><p class="title">Almost there</p><p class="meta" style="margin:6px 0 14px">The dashboard still runs its older version. Restart it once to finish the update.</p><button class="btn cut signal" data-system="restart-app">Restart the dashboard</button></div>`);
  $("#pages").hidden = $("#places").hidden = !!at.sheet || at.locked;
  $$("[data-turn]").forEach(b => { b.disabled = !!at.sheet || at.locked; });
  drawTyping(s); drawStage();
  put($("#k-hold"), signed(at.paused ? "hold" : "turning", at.paused ? "Stays" : "Turning")); $("#k-hold").setAttribute("aria-pressed", at.paused);
  $("#k-hold").setAttribute("aria-label", at.paused ? "Pages stay. Tap to let them turn" : "Pages turn by themselves. Tap to keep this one");
  put($("#k-dark"), at.dark ? signed("sun", "Light") : signed("moon", "Dark"));
  const all = [...shownPages(), ...(s.page_order || []).filter(p => !shownPages().includes(p))], pages = $("#pages"), was = pages.now;
  put(pages, all.map(p => `<button class="btn cut" data-page="${esc(p)}">${esc(nameOf(p))}</button>`).join(""));
  [...pages.children].forEach(b => b.setAttribute("aria-pressed", b.dataset.page === id));
  if (was !== id) { pages.now = id; const b = $(`[data-page="${id}"]`, pages); if (b) pages.scrollTo({ left: b.offsetLeft - pages.clientWidth / 2 + b.offsetWidth / 2, behavior: was ? "smooth" : "auto" }); }
  put($("#s-part"), partOf(id));
  $("#s-timer").hidden = timer.state === "idle";
  if (timer.state !== "idle") put($("#s-timer"), `<div class="cut glass${timer.state === "over" ? " alarm" : ""}"><div class="card-head"><span style="width:26px;display:block" class="tone-rise">${sign("timer")}</span><span class="grow title">${timer.state === "over" ? "The time is over" : timer.state === "paused" ? "Timer waits" : "Timer"}</span><span class="stand ticks"></span></div><div class="row-of">${timerKeys()}</div></div>`);
}
function drawDue() { const html = dueCards(); $("#s-due").hidden = !html; put($("#s-due"), html); }
function render() {
  drawRead();
  if (!state?.ready) return;
  for (const step of [drawStatus, drawWrong, drawDue, drawScreen, renderMedia, () => renderChat(), renderFoot, () => sheetDraw?.()]) {
    try { step(state); } catch (e) { console.error(e); }
  }
}
setInterval(() => { if (state?.screen && !document.hidden) drawStage(); }, 5000);

