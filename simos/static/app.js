// SIMOS – Bedienoberfläche. Eingriffe laufen über den gewählten Kanal (SIMOS-Backend /api/ops/*).
const $ = (id) => document.getElementById(id);
let channel = "rest", state = null, plant = null, peers = {}, contextId = null;
const lat = { rest: [], mcp: [], agent: [] }, errs = { rest: 0, mcp: 0, agent: 0 };

function toast(msg, err = false) {
  const t = document.createElement("div"); t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 4500);
}
async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json(); if (!r.ok) throw data; return data;
}

// Eingriff über den gewählten Kanal
async function op(action, args = {}) {
  const ch = channel;
  try {
    const r = await post(`/api/ops/${action}`, { channel: ch, args });
    lat[ch].push(r.duration_ms); if (!r.ok) errs[ch]++;
    if (!r.ok) toast(`${ch}: ${r.error.code} – ${r.error.message}`, true);
    else if (ch === "agent") toast(`Agent: ${(r.result.reply || "").slice(0, 220)}`);
    renderStats(); loadJournal(); monitor();
    return r;
  } catch (e) { toast(e.message || JSON.stringify(e), true); }
}

// Monitoring liest immer per REST direkt aus SISIT (Lesen ist nicht Gegenstand des Eingriffsvergleichs)
async function monitor() {
  try {
    state = await (await fetch(`${peers.sisit}/api/state?events=false`)).json();
    if (!plant || plant.components.length !== state.components.length) plant = await (await fetch(`${peers.sisit}/api/plant`)).json();
  } catch { $("monitorInfo").textContent = "SISIT nicht erreichbar"; return; }
  $("monitorInfo").textContent = "Monitoring: REST, 1 s";
  $("plantName").textContent = state.plant_name;
  $("kTime").textContent = `${(state.sim_time_s / 60).toFixed(1)} min`; $("kProd").textContent = state.produced;
  $("kTp").textContent = state.throughput_per_h.toFixed(0); $("kRun").textContent = state.running ? "läuft" : "steht";
  $("comps").innerHTML = state.components.map(c => `<tr>
    <td><b>${c.id}</b> <span class="muted">${c.type}</span></td>
    <td><span class="pill ${c.state}">${c.state}</span> ${c.fault ? `<span class="bad">${c.fault}</span>` : ""}</td>
    <td>${c.queue}</td><td>${c.processed}</td>
    <td><span class="bar"><i style="width:${Math.round(c.utilization * 100)}%"></i></span> ${(c.utilization * 100).toFixed(0)}%</td>
    <td>${c.temperature_c != null ? c.temperature_c.toFixed(1) + " °C" : ""}</td>
    <td><div class="row">
      ${c.state === "stopped" ? `<button onclick="op('command',{component_id:'${c.id}',command:'start'})">Start</button>`
                              : `<button onclick="op('command',{component_id:'${c.id}',command:'stop'})">Stopp</button>`}
      ${c.state === "fault" ? `<button onclick="op('clear_fault',{component_id:'${c.id}'})">Quittieren</button>`
                            : `<button onclick="op('inject_fault',{component_id:'${c.id}',reason:'simos'})">Störung</button>`}
    </div></td></tr>`).join("");
  fillParamSelect();
}
function fillParamSelect() {
  const sel = $("pComp"), cur = sel.value;
  const ids = state.components.map(c => c.id).join();
  if (sel.dataset.ids !== ids) {
    sel.innerHTML = state.components.filter(c => Object.keys(c.params).length).map(c => `<option>${c.id}</option>`).join("");
    sel.dataset.ids = ids; if (cur) sel.value = cur; fillParams();
  }
}
function fillParams() {
  const c = state.components.find(x => x.id === $("pComp").value); if (!c) return;
  $("pParam").innerHTML = Object.keys(c.params).map(p => `<option>${p}</option>`).join("");
  $("pValue").value = c.params[$("pParam").value];
}
$("pComp").onchange = fillParams;
$("pParam").onchange = () => { const c = state.components.find(x => x.id === $("pComp").value); $("pValue").value = c.params[$("pParam").value]; };
$("pSet").onclick = () => op("set_param", { component_id: $("pComp").value, param: $("pParam").value, value: Number($("pValue").value) });
$("estop").onclick = () => op("emergency_stop", { reason: "SIMOS-Bediener" });

$("aRun").onclick = async () => {
  $("aResult").innerHTML = "rechnet…";
  const r = await op("asset_check", { asset_id: $("aId").value, duration_s: Number($("aDur").value), load: Number($("aLoad").value) });
  if (!r) return;
  if (!r.ok) { $("aResult").innerHTML = `<span class="bad">${r.error.message}</span>`; return; }
  if (r.result.reply !== undefined) { $("aResult").innerHTML = `<div class="msg bot">${escapeHtml(r.result.reply)}</div>`; return; }
  const s = r.result.summary;
  $("aResult").innerHTML = (s.limit_exceeded
      ? `<b class="bad">Grenzwert verletzt</b>: ${Object.entries(s.first_violation_s).map(([k, t]) => `${k} nach ${t} s`).join(", ")}`
      : `<b class="ok">Grenzwerte eingehalten</b>`) +
    `<div class="mono muted">max: ${Object.entries(s.max).map(([k, v]) => `${k}=${v}`).join(" · ")}</div>`;
};
async function loadAssets() {
  try {
    const assets = await (await fetch(`${peers.siproms}/api/assets`)).json();
    $("aId").innerHTML = assets.map(a => `<option value="${a.asset_id}">${a.name} (${a.asset_id})</option>`).join("");
  } catch { $("aId").innerHTML = `<option>SIPROMS nicht erreichbar</option>`; }
}

async function loadJournal() {
  const j = await (await fetch("/api/journal?limit=40")).json();
  $("journal").innerHTML = j.slice().reverse().map(e => `<div><span class="${e.ok ? "ok" : "bad"}">${e.ok ? "✓" : "✗"}</span>
    <span class="muted">${e.time.slice(11, 19)}</span> <b>${e.channel}</b> ${e.action}
    <span class="muted">${JSON.stringify(e.args)}</span> – ${e.duration_ms} ms</div>`).join("");
}
function renderStats() {
  const med = (a) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
  $("stats").innerHTML = ["rest", "mcp", "agent"].map(ch => `<div class="stat"><span class="muted">${ch.toUpperCase()}</span>
    <b>${med(lat[ch]) != null ? med(lat[ch]).toFixed(1) + " ms" : "–"}</b>
    <span class="muted">${lat[ch].length} Eingriffe · ${errs[ch]} Fehler</span></div>`).join("");
}

document.querySelectorAll("#channelSeg button").forEach(b => b.onclick = () => {
  channel = b.dataset.ch; document.querySelectorAll("#channelSeg button").forEach(x => x.classList.toggle("on", x === b));
});

// Freitext-Chat mit dem SIMOS-Agenten
$("chatSend").onclick = sendChat;
$("chatIn").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChat(); });
async function sendChat() {
  const text = $("chatIn").value.trim(); if (!text) return;
  $("chatIn").value = ""; addMsg("me", text);
  const t0 = performance.now();
  try {
    const r = await post("/api/chat", { message: text, context_id: contextId });
    contextId = r.context_id || contextId;
    const tot = r.trace?.totals || {};
    addMsg("bot", r.ok ? r.reply : `Fehler: ${r.error || r.reply}`,
      `${(performance.now() - t0).toFixed(0)} ms · ${tot.llm_calls ?? 0} LLM-Aufrufe · ${tot.agents_involved ?? 0} Agenten · ${(tot.prompt_tokens ?? 0) + (tot.completion_tokens ?? 0)} Tokens`);
    monitor();
  } catch (e) { addMsg("bot", "Fehler: " + (e.detail || JSON.stringify(e))); }
}
function addMsg(cls, text, meta) {
  const d = document.createElement("div"); d.className = "msg " + cls; d.textContent = text;
  if (meta) { const m = document.createElement("div"); m.className = "meta"; m.textContent = meta; d.appendChild(m); }
  $("chat").appendChild(d); $("chat").scrollTop = 1e9;
}
const escapeHtml = (s) => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

(async () => {
  peers = await (await fetch("/api/peers")).json();
  renderStats(); await monitor(); loadAssets(); loadJournal();
  setInterval(monitor, 1000);
})();
