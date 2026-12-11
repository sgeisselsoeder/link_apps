// SISIT – grafischer Anlageneditor (Vanilla JS, nutzt ausschließlich die eigene REST-API)
const W = 120, H = 58;
const $ = (id) => document.getElementById(id);
const svgNS = "http://www.w3.org/2000/svg";
let catalog = {}, plant = { components: [], connections: [] }, state = null, selected = null, peers = {};

async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) { toast(data.message || data.detail || JSON.stringify(data), true); throw data; }
  return data;
}
function toast(msg, err = false) {
  const t = document.createElement("div"); t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 3500);
}
function el(tag, attrs = {}, parent) {
  const e = document.createElementNS(svgNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e); return e;
}
const colors = { running: "#2e7d32", fault: "#c62828", stopped: "#90a4ae" };
const icons = { source: "⇢", conveyor: "═", machine: "⚙", buffer: "▤", sink: "⇥", asset: "◆" };

// ---------- Laden ----------
async function loadCatalog() {
  for (const c of await api("GET", "/api/catalog")) catalog[c.type] = c;
  const pal = $("palette"); pal.innerHTML = "";
  for (const c of Object.values(catalog)) {
    if (c.type === "asset") continue;
    const d = document.createElement("div"); d.className = "item"; d.draggable = true;
    d.innerHTML = `${icons[c.type]} <b>${c.label}</b><small>${c.description}</small>`;
    d.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/type", c.type));
    pal.appendChild(d);
  }
}
async function loadPlant() { plant = await api("GET", "/api/plant"); if (!drag) fitView(); render(); }
async function poll() {
  try {
    state = await api("GET", "/api/state");
    $("kTime").textContent = fmtTime(state.sim_time_s);
    $("kProd").textContent = state.produced; $("kTp").textContent = state.throughput_per_h.toFixed(0);
    $("kWip").textContent = state.wip; $("kEnergy").textContent = state.energy_kwh.toFixed(1);
    $("events").innerHTML = state.events.slice().reverse().map(e =>
      `<div><span class="muted">${fmtTime(e.t)}</span> ${e.component} <b>${e.event}</b> ${e.detail || ""}</div>`).join("");
    if (state.components.length !== plant.components.length) await loadPlant(); else render();
  } catch (e) { /* Toast bereits angezeigt */ }
}
const fmtTime = (s) => s < 120 ? `${s.toFixed(0)} s` : s < 7200 ? `${(s / 60).toFixed(1)} min` : `${(s / 3600).toFixed(2)} h`;

// ---------- Zeichnen ----------
function compState(id) { return state?.components.find(c => c.id === id); }
function render() {
  const gN = $("nodes"), gE = $("edges"); gN.innerHTML = ""; gE.innerHTML = "";
  const pos = Object.fromEntries(plant.components.map(c => [c.id, c.position]));
  for (const cn of plant.connections) {
    const a = pos[cn.source], b = pos[cn.target]; if (!a || !b) continue;
    const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x - 4, y2 = b.y + H / 2, mx = (x1 + x2) / 2;
    const moving = state?.running && compState(cn.source)?.state === "running";
    const p = el("path", { d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`,
      class: "edge" + (moving ? " flow" : "") + (selected?.edge === cn ? " sel" : "") }, gE);
    p.addEventListener("click", (e) => { e.stopPropagation(); select({ edge: cn }); });
  }
  for (const c of plant.components) {
    const st = compState(c.id), spec = catalog[c.type];
    const g = el("g", { class: "node" + (selected?.id === c.id ? " sel" : ""), transform: `translate(${c.position.x},${c.position.y})` }, gN);
    el("rect", { class: "body", width: W, height: H }, g);
    el("rect", { class: "stripe", width: 6, height: H, fill: colors[st?.state] || "#90a4ae" }, g);
    const t1 = el("text", { x: 14, y: 18, class: "title" }, g); t1.textContent = `${icons[c.type]} ${c.name || c.id}`;
    const t2 = el("text", { x: 14, y: 34, class: "sub" }, g); t2.textContent = c.id;
    const t3 = el("text", { x: 14, y: 49, class: "sub" }, g); t3.textContent = statLine(c, st);
    if (spec?.has_input) el("circle", { class: "port", cx: 0, cy: H / 2, r: 6, "data-in": c.id }, g);
    if (spec?.has_output) {
      const o = el("circle", { class: "port", cx: W, cy: H / 2, r: 6 }, g);
      o.addEventListener("mousedown", (e) => startConnect(e, c));
    }
    g.addEventListener("mousedown", (e) => startDrag(e, c));
    g.addEventListener("click", (e) => { e.stopPropagation(); select({ id: c.id }); });
  }
  if (selected?.id) renderInspector();
}
function statLine(c, st) {
  if (!st) return "";
  if (st.state === "fault") return `STÖRUNG: ${st.fault}`;
  const parts = [`Q ${st.queue}`, `✓ ${st.processed}`];
  if (["machine", "asset"].includes(c.type)) parts.push(`${Math.round(st.utilization * 100)}%`);
  if (st.temperature_c != null) parts.push(`${st.temperature_c.toFixed(0)}°C`);
  return parts.join(" · ");
}

// ---------- Interaktion ----------
function svgPoint(e) {
  const svg = $("canvas"), pt = svg.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
  const p = pt.matrixTransform(svg.getScreenCTM().inverse()); return { x: p.x, y: p.y };
}
// Zeichenfläche wächst mit der Anlage (viewBox), Ziehen bleibt über getScreenCTM korrekt
function fitView() {
  const svg = $("canvas"), r = svg.getBoundingClientRect();
  const maxX = Math.max(0, ...plant.components.map(c => c.position.x + W + 40));
  const maxY = Math.max(0, ...plant.components.map(c => c.position.y + H + 60));
  svg.setAttribute("viewBox", `0 0 ${Math.max(r.width, maxX)} ${Math.max(r.height, maxY)}`);
}
let drag = null;
function startDrag(e, c) {
  if (e.target.classList.contains("port")) return;
  const p = svgPoint(e); drag = { c, dx: p.x - c.position.x, dy: p.y - c.position.y, moved: false };
}
let connecting = null;
function startConnect(e, c) { e.stopPropagation(); connecting = c; $("tmpEdge").style.display = ""; }
window.addEventListener("mousemove", (e) => {
  if (drag) {
    const p = svgPoint(e); drag.c.position = { x: Math.max(0, p.x - drag.dx), y: Math.max(0, p.y - drag.dy) };
    drag.moved = true; render();
  } else if (connecting) {
    const p = svgPoint(e), a = connecting.position;
    $("tmpEdge").setAttribute("d", `M${a.x + W},${a.y + H / 2} L${p.x},${p.y}`);
  }
});
window.addEventListener("mouseup", async (e) => {
  if (drag) {
    const d = drag; drag = null;
    if (d.moved) await api("PATCH", `/api/components/${d.c.id}/position`, d.c.position);
  }
  if (connecting) {
    const src = connecting; connecting = null; $("tmpEdge").style.display = "none";
    const target = document.elementsFromPoint(e.clientX, e.clientY).map(n => n.closest?.(".node")).find(Boolean);
    const tgtComp = target && plant.components[[...$("nodes").children].indexOf(target)];
    if (tgtComp && tgtComp.id !== src.id) {
      await api("POST", "/api/connections", { source: src.id, target: tgtComp.id }).catch(() => {});
      await loadPlant();
    }
  }
});
$("canvas").addEventListener("click", () => select(null));
$("canvas").addEventListener("dragover", (e) => e.preventDefault());
$("canvas").addEventListener("drop", async (e) => {
  e.preventDefault(); const type = e.dataTransfer.getData("text/type"); if (!type) return;
  const p = svgPoint(e);
  const c = await api("POST", "/api/components", { type, x: p.x - W / 2, y: p.y - H / 2 });
  await loadPlant(); select({ id: c.id });
});
window.addEventListener("keydown", async (e) => {
  if (e.key !== "Delete" || !selected || ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  if (selected.edge) await api("DELETE", `/api/connections?source=${selected.edge.source}&target=${selected.edge.target}`);
  else await api("DELETE", `/api/components/${selected.id}`);
  select(null); await loadPlant();
});

function select(s) { selected = s; $("inspector").dataset.ver = ""; render(); if (!s) $("inspector").innerHTML = `<h2>Auswahl</h2><p class="muted">Komponente oder Verbindung anklicken.</p>`;
  if (s?.edge) $("inspector").innerHTML = `<h2>Verbindung</h2><p class="mono">${s.edge.source} → ${s.edge.target}</p>
    <button onclick="delEdge()">Verbindung löschen</button>`; }
async function delEdge() {
  await api("DELETE", `/api/connections?source=${selected.edge.source}&target=${selected.edge.target}`); select(null); loadPlant();
}
function renderInspector() {
  const c = plant.components.find(x => x.id === selected.id); if (!c) return;
  const insp = $("inspector");
  const ver = c.id + JSON.stringify(c.params);
  if (insp.dataset.ver === ver || (insp.dataset.id === c.id && insp.contains(document.activeElement))) { updateLive(c); return; }
  insp.dataset.id = c.id; insp.dataset.ver = ver;
  const spec = catalog[c.type], st = compState(c.id);
  let html = `<h2>${spec.label}</h2><div class="row"><b>${c.name}</b><span class="mono muted">${c.id}</span>
    <span id="insState" class="pill ${st?.state}">${st?.state || "-"}</span></div><div style="margin:10px 0">`;
  for (const p of spec.params) {
    const v = c.params[p.name] ?? p.default;
    html += `<label class="field"><span>${p.name} <small>${p.unit}</small></span>
      <input type="number" step="any" value="${v}" data-param="${p.name}" title="${p.description}"></label>`;
  }
  html += `</div><div class="row">
    <button onclick="cmd('start')">Start</button><button onclick="cmd('stop')">Stopp</button>
    <button onclick="fault(true)">Störung</button><button onclick="fault(false)">Quittieren</button>
    <button onclick="delComp()">Löschen</button></div><div id="insLive" class="mono muted" style="margin-top:10px"></div>`;
  if (c.asset) html += `<details style="margin-top:10px"><summary>Asset (${c.asset.asset_type})</summary>
    <pre class="mono" style="white-space:pre-wrap">${JSON.stringify(c.asset.plant_interface, null, 1)}</pre></details>`;
  insp.innerHTML = html;
  insp.querySelectorAll("input[data-param]").forEach(inp => inp.addEventListener("change", async () => {
    await api("PUT", `/api/components/${c.id}/params/${inp.dataset.param}`, { value: Number(inp.value) }).catch(() => {});
    loadPlant();
  }));
  updateLive(c);
}
function updateLive(c) {
  const st = compState(c.id); if (!st || !$("insLive")) return;
  $("insState").className = "pill " + st.state; $("insState").textContent = st.state;
  $("insLive").textContent = `Warteschlange ${st.queue} · bearbeitet ${st.processed} · Auslastung ${(st.utilization * 100).toFixed(1)} %` +
    ` · ${st.energy_kwh} kWh` + (st.temperature_c != null ? ` · ${st.temperature_c} °C` : "") + (st.fault ? ` · Störung: ${st.fault}` : "");
}
async function cmd(c) { await api("POST", `/api/components/${selected.id}/command`, { command: c }); poll(); }
async function fault(on) {
  if (on) await api("POST", `/api/components/${selected.id}/fault`, { reason: "manual" });
  else await api("DELETE", `/api/components/${selected.id}/fault`).catch(() => {});
  poll();
}
async function delComp() { await api("DELETE", `/api/components/${selected.id}`); select(null); loadPlant(); }

// ---------- Kopfzeile ----------
$("btnStart").onclick = () => api("POST", "/api/sim/start").then(poll);
$("btnStop").onclick = () => api("POST", "/api/sim/stop").then(poll);
$("btnStep").onclick = () => api("POST", "/api/sim/step", { seconds: 60 }).then(poll);
$("btnReset").onclick = () => api("POST", "/api/sim/reset").then(poll);
$("speed").onchange = (e) => api("PUT", "/api/sim/speed", { speed: Number(e.target.value) });
$("btnEstop").onclick = () => api("POST", "/api/emergency-stop", { reason: "SISIT-UI" }).then(() => { toast("NOT-HALT ausgelöst"); poll(); });
$("btnExport").onclick = async () => {
  const blob = new Blob([JSON.stringify(await api("GET", "/api/plant"), null, 2)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "plant.json"; a.click();
};
$("btnImportPlant").onclick = () => $("filePlant").click();
$("filePlant").onchange = async (e) => {
  const text = await e.target.files[0].text(); await api("PUT", "/api/plant", JSON.parse(text)); loadPlant(); toast("Anlage geladen");
};

// ---------- Asset-Dialog ----------
$("btnAsset").onclick = async () => {
  $("siPromsUrl").textContent = peers.siproms; $("assetDlg").showModal(); $("assetList").innerHTML = "lade…";
  try {
    const assets = await (await fetch(peers.siproms + "/api/assets")).json();
    $("assetList").innerHTML = assets.map(a => `<div class="row" style="justify-content:space-between">
      <span><b>${a.name}</b> <span class="muted">${a.asset_id} · ${a.asset_type}</span></span>
      <button onclick="importFromSiproms('${a.asset_id}')">Einbinden</button></div>`).join("") || "keine Assets";
  } catch { $("assetList").innerHTML = `<span class="bad">SIPROMS nicht erreichbar – JSON einfügen.</span>`; }
};
async function importFromSiproms(id) {
  const asset = await (await fetch(`${peers.siproms}/api/assets/${id}/export`)).json();
  await importAsset(asset);
}
async function importAsset(asset) {
  const c = await api("POST", "/api/assets", { asset, x: 380, y: 360 });
  $("assetDlg").close(); toast(`Asset als ${c.id} eingebunden`); await loadPlant(); select({ id: c.id });
}
$("assetImport").onclick = () => { try { importAsset(JSON.parse($("assetJson").value)); } catch (e) { toast("Ungültiges JSON", true); } };
$("assetCancel").onclick = () => $("assetDlg").close();

(async () => {
  peers = await api("GET", "/api/peers");
  await loadCatalog(); await loadPlant(); await poll();
  setInterval(poll, 700); setInterval(() => { if (!drag && !connecting) loadPlant(); }, 4000);
})();
