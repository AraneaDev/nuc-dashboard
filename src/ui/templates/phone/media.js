// ------------------------------------------------------------------- media
const devices = () => state?.remote?.devices || [];
const playing = () => devices().find(d => d.state === "PLAYING") || devices().find(d => d.busy || d.starting);
const stationOf = d => d.song ? undefined : state.remote.stations.find(x => x.name === (d.starting || d.title));
const logoOf = st => esc(st.letters) + (safeUrl(st.logo) ? `<img src="${esc(st.logo)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()"${st.name === "Sky Radio" ? ' class="sky"' : ""}>` : "");
function drawArt(el, d) {
  const st = stationOf(d);
  el.style.cssText = st ? `--paper:${st.paper};--ink2:${st.ink}` : "";
  put(el, st ? logoOf(st) : sign(d.kind === "speaker" ? "speaker" : "tv") + ((safeUrl(d.image) || /^\/api\/music\/cover\/\d+$/.test(d.image || "")) ? `<img src="${esc(d.image)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ""));
}
const actOf = d => d.state === "PLAYING" || d.starting ? (d.can_pause && !stationOf(d) ? "pause" : "stop") : "play";
let chosen = null, picked = false, tvMode = false, volumeUntil = 0;
const device = () => devices().find(d => d.id === chosen);
function renderMedia() {
  const { stations, apps } = state.remote;
  let d = device();
  if (!d || !picked && !d.busy && !d.starting) { d = playing() || d || devices()[0]; picked = false; }
  chosen = d?.id;
  $("#m-empty").hidden = !!d;
  const tv = !!d && tvMode && d.tv_remote;
  $("#m-devices").hidden = devices().length < 2; $("#m-modes").hidden = !d?.tv_remote; $("#m-music").hidden = !d || tv; $("#m-tv").hidden = !tv;
  if (!d) return;
  put($("#m-devices"), devices().map(x => `<button class="btn cut" data-device="${esc(x.id)}" aria-pressed="${x === d}">${signed(x.kind === "speaker" ? "speaker" : "tv", x.name)}</button>`).join(""));
  $$("#m-modes button").forEach(b => b.setAttribute("aria-pressed", (b.dataset.mode === "1") === !!tv));
  put($("#m-apps"), apps.map(a => `<button data-app="${esc(a.name)}" style="background:${esc(a.paper)};color:${esc(a.ink)}">${esc(a.name)}</button>`).join(""));
  const st = stationOf(d), act = actOf(d), on = d.state === "PLAYING";
  drawArt($("#m-cover"), d);
  $("#m-title").textContent = d.starting || d.title || (d.busy ? d.app : "Nothing is playing");
  $("#m-artist").textContent = d.starting ? `Starting on ${d.name}…` : !d.busy ? `${d.name}. ${ownShown(d) ? "Choose something to play" : "Tap a station to start"}.` : [(on && !st && d.artist) || { PAUSED: "Paused", BUFFERING: "Loading" }[d.state] || (st ? "Radio" : d.app), d.name].filter(Boolean).join(", ");
  const [previous, main, next, stop] = $("#m-keys").children;
  put(main, sign(act)); main.dataset.rm = act === "stop" ? "stop" : "play-pause"; main.setAttribute("aria-label", act === "stop" ? "Stop" : "Play or pause");
  main.hidden = !(d.state || d.starting); previous.hidden = next.hidden = !d.can_skip || !!d.starting; stop.hidden = !d.busy || !!d.starting || act === "stop";
  $("#m-keys").hidden = main.hidden && previous.hidden && stop.hidden;
  $("#vol").disabled = d.fixed_volume; $$("[data-step]").forEach(b => { b.disabled = d.fixed_volume; });
  if (Date.now() > volumeUntil) showVolume(d.volume);
  put($("#m-stations"), stations.map(x => `<button class="station" data-station="${esc(x.name)}" aria-label="${esc(x.name)}"><div class="art${x.letters.length > 3 ? " long" : ""}" style="--paper:${esc(x.paper)};--ink2:${esc(x.ink)}">${logoOf(x)}</div><div class="ellipsis">${esc(x.short)}</div></button>`).join(""));
  renderShelves(d);
  $$(".station").forEach(b => b.setAttribute("aria-pressed", b.dataset.station === st?.name));
}
// Your own music: the page walks through what the NUC has, a list at a time
let ownMode = kept("own") === "1", shelf = null, shelfPast = [], shelfAsked = 0, lastSong = 0;
const ownShown = d => d.id === "here" && ownMode && !!state.remote.music?.length;
function renderShelves(d) {
  const places = d.id === "here" && state.remote.music || [];
  if (d.song && !lastSong) ownMode = true;
  lastSong = d.song || 0;
  const own = ownShown(d);
  $("#m-sources").hidden = !places.length; $("#m-shelves").hidden = !own; $("#m-stations").hidden = own; $("#m-radio").hidden = own || places.length > 0;
  $$("#m-sources button").forEach(b => b.setAttribute("aria-pressed", (b.dataset.own === "1") === own));
  if (!own) return;
  put($("#m-places"), places.map((p, i) => `<button class="btn cut" data-place="${i}" aria-pressed="${JSON.stringify(shelf?.place) === JSON.stringify(p.place)}">${esc(p.name)}</button>`).join(""));
  if (!shelf) { shelf = { place: places[0].place, rows: [] }; openShelf(places[0].place); }
  $$("#m-rows .song").forEach(b => b.setAttribute("aria-pressed", d.song > 0 && +b.dataset.song === d.song));
}
async function openShelf(place, more = false) {
  const asked = ++shelfAsked, start = more ? shelf.rows.length : 0;
  try {
    const res = await fetch(`/api/music?place=${encodeURIComponent(JSON.stringify(place))}&start=${start}`);
    if (!res.ok) throw 0;
    const got = await res.json();
    if (asked !== shelfAsked) return;
    shelf = { ...got, place, rows: more ? shelf.rows.concat(got.rows) : got.rows };
  } catch (e) { if (asked === shelfAsked) showToast(AWAY, "failed"); return; }
  const top = state.remote.music.some(p => JSON.stringify(p.place) === JSON.stringify(place)), searching = place[0] === "search";
  put($("#m-where"), (shelfPast.length ? `<button class="btn cut square" data-back aria-label="Back">${sign("back")}</button>` : "")
    + `<div class="grow"><p class="ellipsis"><b>${esc(shelf.name)}</b></p><p class="meta ellipsis">${esc(shelf.about)}</p></div>`
    + (searching || !shelf.total ? "" : (top ? "" : `<button class="btn cut square" data-all aria-label="Play all of it">${sign("play")}</button>`) + `<button class="btn cut" data-shuffle>Shuffle</button>`));
  put($("#m-rows"), shelf.rows.map((r, i) => `<button class="song" data-row="${i}" data-song="${+r.song}"><span class="ellipsis grow">${esc(r.name)}</span><span class="meta ellipsis">${esc(r.note)}</span></button>`).join("")
    + (shelf.total > shelf.rows.length ? `<button class="btn cut" data-more style="width:100%;margin-top:12px">Show more</button>` : shelf.total ? "" : `<p class="meta">Nothing found.</p>`));
  render();
}
const playShelf = (song, shuffle) => { buzz(12); tell("/api/music/play", { place: shelf.place, song, shuffle }); };
$("#m-shelves").addEventListener("click", e => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.place) { shelfPast = []; $("#m-words").value = ""; openShelf(state.remote.music[+b.dataset.place].place); }
  else if ("back" in b.dataset) { const place = shelfPast.pop(); if (place[0] !== "search") $("#m-words").value = ""; openShelf(place); }
  else if ("more" in b.dataset) openShelf(shelf.place, true);
  else if ("all" in b.dataset) playShelf(0, false);
  else if ("shuffle" in b.dataset) playShelf(0, true);
  else if (b.dataset.row) {
    const row = shelf.rows[+b.dataset.row];
    if (row.song) playShelf(row.song, false);
    else { shelfPast.push(shelf.place); openShelf(row.go); }
  }
});
let wordsTimer = null;
$("#m-words").addEventListener("input", e => {
  clearTimeout(wordsTimer);
  const words = e.target.value.trim();
  wordsTimer = setTimeout(() => {
    if (!words) { if (shelf?.place[0] === "search") openShelf(shelfPast.pop() || state.remote.music[0].place); return; }
    if (shelf && shelf.place[0] !== "search") shelfPast.push(shelf.place);
    openShelf(["search", words]);
  }, 350);
});
$("#m-words").addEventListener("keydown", e => { if (e.key === "Enter") e.target.blur(); });
function showVolume(v) { const bar = $("#vol"); bar.value = v; bar.style.setProperty("--v", v + "%"); $("#vol-text").textContent = v; }
const toDevice = (id, action, value = "") => id && tell(`/api/remote/${encodeURIComponent(id)}/${action}?value=${encodeURIComponent(value)}`);
let volumeTimer = null;
function setVolume(v) {
  volumeUntil = Date.now() + 4000;      // The device's own report comes later
  showVolume(Math.max(0, Math.min(100, v)));
  volumeTimer ??= setTimeout(() => { volumeTimer = null; toDevice(chosen, "volume", $("#vol").value); }, 120);
}
$("#vol").addEventListener("input", e => setVolume(+e.target.value));
function playPause(d) {
  buzz(12);
  const act = actOf(d);
  if (act !== "stop") d.state = act === "pause" ? "PAUSED" : "PLAYING";        // Shows at once
  toDevice(d.id, act === "stop" ? "stop" : "play-pause");
  render();
}
$("#media").addEventListener("click", e => {
  const b = e.target.closest("button"), d = device();
  if (!b || b.dataset.key || b.dataset.step) return;
  const { device: id, mode, rm, station, app, own } = b.dataset;
  if (own) { ownMode = own === "1"; keep("own", ownMode ? "1" : undefined); buzz(5); renderMedia(); return; }
  if (id) { chosen = id; picked = true; volumeUntil = 0; buzz(5); renderMedia(); }
  else if (mode) { tvMode = mode === "1"; picked = true; keep("tv", tvMode ? "1" : undefined); buzz(5); renderMedia(); $("#media").scrollTo({ top: 0 }); }
  else if (b.id === "m-main") playPause(d);
  else if (rm) { buzz(); toDevice(chosen, rm); }
  else if (station && d) { buzz(12); d.starting = station; render(); toDevice(chosen, "station", station); }
  else if (app) { buzz(12); toDevice(chosen, "app", app); }
});
// Keys that go on for as long as they are held
let again = null;
const stopAgain = () => { clearTimeout(again); again = null; $$(".ring .down").forEach(b => b.classList.remove("down")); };
const doKey = b => { buzz(10); b.dataset.key ? toDevice(chosen, "key", b.dataset.key) : setVolume(+$("#vol").value + +b.dataset.step); };
$("#media").addEventListener("pointerdown", e => {
  const b = e.target.closest("[data-key], [data-step]");
  if (!b || b.disabled) return;
  stopAgain(); doKey(b);
  if (!/^(DPAD_(?!CENTER)|VOLUME_[UD])/.test(b.dataset.key || "VOLUME_U")) return;
  const go = wait => { again = setTimeout(() => { doKey(b); go(150); }, wait); };
  go(430);
});
for (const kind of ["pointerup", "pointercancel", "blur"]) addEventListener(kind, stopAgain);
$("#media").addEventListener("scroll", stopAgain, { passive: true });
$("#media").addEventListener("keydown", e => { const b = e.target.closest("[data-key], [data-step]"); if (b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); doKey(b); } });
$("#media").addEventListener("contextmenu", e => e.preventDefault());

function renderFoot() {
  const d = state && playing(), chatting = view === "chat" && !matchMedia("(min-width: 900px)").matches;
  $$(".talk").forEach(b => b.hidden = !state?.hearing);
  $("#askrow").hidden = chatting || view === "media" && !$("#m-tv").hidden;
  $("#mini").hidden = !d || chatting || view === "media";
  const open = (state?.chatOpen || 0) + 0, due = state ? dueNow().length : 0;
  badge("chat", open); badge("screen", view === "screen" ? 0 : due);
  if (!d) return;
  drawArt($("#mini-art"), d);
  $("#mini-title").textContent = d.starting || d.title || d.app;
  $("#mini-where").textContent = d.name;
  put($("#mini-key"), sign(actOf(d)));
  $("#mini-key").setAttribute("aria-label", actOf(d));
}
function badge(name, count) {
  const b = $(`#dock [data-view="${name}"]`);
  let mark = $(".badge", b);
  if (!count) return mark?.remove();
  if (!mark) b.append(mark = Object.assign(document.createElement("span"), { className: "badge" }));
  mark.textContent = count;
}
$("#mini-words").onclick = () => show("media");
$("#mini-key").onclick = () => { const d = playing(); if (d) playPause(d); };

