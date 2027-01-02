// -------------------------------------------------------------------- chat
// The same conversation as on the dashboard
const list = $("#c-list"), text = $("#c-text");
let chat = null, chatShown = "", about = true;
const inline = s => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
// The little Markdown agents use: paragraphs, bullets, bold and code. Everything is escaped first
function rich(said) {
  return said.split(/\n{2,}/).map(part => {
    let out = "", items = [], words = [], kind = "ul";
    const flush = () => { if (items.length) out += `<${kind}>${items.map(i => `<li>${i}</li>`).join("")}</${kind}>`; items = []; };
    const speak = () => { if (words.length) out += `<p>${words.join("<br>")}</p>`; words = []; };
    for (const row of part.split("\n")) {
      const item = /^\s*(?:[-*]|\d+\.)\s+(.*)/.exec(row);
      if (item) { speak(); const now = /^\s*\d/.test(row) ? "ol" : "ul"; if (now !== kind) flush(); kind = now; items.push(inline(item[1])); } else if (row.trim()) { flush(); words.push(inline(row.replace(/^#+\s*/, ""))); }
    }
    speak(); flush();
    return out;
  }).join("");
}
function message(m) {
  if (m.role === "you") return `<div class="msg you cut">${m.about ? `<div class="meta">About ${esc(m.about)}</div>` : ""}${m.spoken ? `<div class="heard"><span class="grow">Spoken message</span><button class="btn cut square" data-heard aria-label="Show what was heard" aria-expanded="false">${sign("mic")}</button></div><div hidden>${esc(m.text)}</div>` : esc(m.text)}</div>`;
  if (m.role === "agent") return `<div class="msg">${rich(m.text)}</div>`;
  if (m.role === "did") return `<div class="msg did"><span class="dot rise"></span><span class="meta grow">${esc(m.text)}</span>${m.undo ? `<button class="btn cut" data-undo="${m.id}">Undo</button>` : ""}</div>`;
  if (m.role === "ask") return `<div class="msg ask cut glass"><div class="title">${esc(m.text)}</div>${(m.details.length ? m.details : [[m.command, ""]]).map(([command, about]) => `<div class="mono">${esc(command)}</div>${about ? `<div class="meta">${esc(about)}</div>` : ""}`).join("")}${
    m.state === "open" ? `<div class="row-of"><button class="btn cut" data-no="${m.id}">No</button><button class="btn cut signal" data-yes="${m.id}">Yes, do it</button></div>` : `<div class="meta">You said ${esc(m.state)}</div>`}</div>`;
  return `<div class="msg meta">${esc(m.text)}</div>`;
}
const IDEAS = {
  home: ["What should I know today?", "Remind me tomorrow at 8 to…", "Make the text larger"], news: ["Summarise this story", "What else is in the news?", "Show news for 5 minutes"],
  system: ["Why is it busy?", "Is anything wrong?", "Compare with yesterday"], containers: ["Which one uses the most?", "Is anything wrong here?", "Restart…"],
  network: ["Is the internet slow?", "Run a speed test"], markets: ["What moved today?", "Put Ethereum first"], logs: ["Explain the errors", "Is anything serious here?"],
  ai: ["How much is left this week?"], calendar: ["What is on tomorrow?", "Remind me an hour before"], remote: ["Play some radio", "Turn it down"],
};
function subject() {
  const s = state?.screen;
  if (!s || s.locked || s.sheet?.private) return null;
  return s.sheet?.title || nameOf(real());
}
const atEnd = () => list.scrollHeight - list.scrollTop - list.clientHeight < 90;
function renderChat(jump = false) {
  const { agents = [], messages = [], busy, doing: at, agent } = chat || {};
  const what = subject();
  if (state) state.chatOpen = messages.filter(m => m.role === "ask" && m.state === "open").length;
  $("#c-doing").hidden = !busy;
  $("#c-doing-text").textContent = at ? `Looking at: ${at}` : "Thinking…";
  put($("#c-ideas"), `${what ? `<button class="btn cut" data-about aria-pressed="${about}">${signed("screen", `About ${what}`)}</button>` : ""}${busy || text.value ? "" : (IDEAS[real()] || IDEAS.home).map(t => `<button class="btn cut" data-idea="${esc(t)}">${esc(t)}</button>`).join("")}`);
  $("#c-go").setAttribute("aria-label", busy ? "Stop" : "Send"); put($("#c-go"), sign(busy ? "stop" : "send"));
  $("#c-go").disabled = !agents.length; $("#c-new").disabled = !messages.length;
  const now = JSON.stringify([agents, messages, busy, agent]);
  if (now === chatShown && !jump) return;
  const low = jump || atEnd();
  if (now !== chatShown) {
    chatShown = now;
    list.shown = null;
    put($("#c-agents"), agents.map(a => `<button class="btn cut" data-agent="${esc(a.id)}" aria-pressed="${a.id === agent}"${busy && a.id !== agent ? " disabled" : ""}>${esc(a.name)}</button>`).join(""));
    const html = messages.map(message);
    // Entries that didn't change stay as they are
    while (list.children.length > html.length || list.firstElementChild?.classList.contains("hello")) list.lastElementChild.remove();
    html.forEach((h, i) => { const old = list.children[i]; if (old?.made === h) return; const box = document.createElement("template"); box.innerHTML = h; const fresh = box.content.firstElementChild; fresh.made = h; old ? old.replaceWith(fresh) : list.append(fresh); });
    if (!messages.length) put(list, `<div class="hello"><p class="headline">${agents.length ? "What can I do?" : "No agent here"}</p><p class="meta">${agents.length ? "Ask about the server, have something changed on the dashboard, or let me remind you. What I look up goes to the company that runs the agent." : "Install Claude, Codex or Antigravity on the NUC to chat here."}</p></div>`);
  }
  if (low) list.scrollTop = list.scrollHeight;
}
const tellChat = (action, body = {}) => tell(`/api/chat/${action}`, body).then(ok => { if (ok && !live) setTimeout(pollChat, 150); return ok; });
async function say(words, withPage = about) {
  buzz();
  text.value = ""; fit(text);
  if (!await tellChat("send", withPage && subject() ? { text: words, about: "screen" } : { text: words })) { text.value = words; fit(text); }
  list.scrollTop = list.scrollHeight;
}
