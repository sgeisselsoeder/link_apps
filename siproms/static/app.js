// SIPROMS – Asset-Simulation (Vanilla JS)
const $ = (id) => document.getElementById(id);
let types = {}, assets = [], current = null, result = null, channel = "rest", peers = {};
const hidden = new Set();
const palette = ["#00838f", "#ef6c00", "#6a1b9a", "#2e7d32", "#c62828", "#1565c0", "#795548", "#546e7a"];

async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json();
  if (!r.ok) { toast(data.message || JSON.stringify(data.detail || data), true); throw data; }
  return data;
}
function toast(msg, err = false) {
  const t = document.createElement("div"); t.className = "toast" + (err ? " err" : ""); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 4000);
}

async function loadAssets(selectId) {
  assets = await api("GET", "/api/assets");
  $("assets").innerHTML = assets.map(a => `<div class="asset ${a.asset_id === current?.asset_id ? "sel" : ""}" data-id="${a.asset_id}">
    <b>${a.name}</b><small>${a.asset_id} · ${types[a.asset_type].label}</small></div>`).join("");
  $("assets").querySelectorAll(".asset").forEach(d => d.onclick = () => selectAsset(d.dataset.id));
  const id = selectId || current?.asset_id || assets[0]?.asset_id;
  if (id) selectAsset(id);
}
async function selectAsset(id) {
  current = await api("GET", `/api/assets/${id}`);
  document.querySelectorAll(".asset").forEach(d => d.classList.toggle("sel", d.dataset.id === id));
  const t = types[current.asset_type];
  $("simTitle").textContent = `Simulation · ${current.name}`;
  $("params").innerHTML = t.params.map(p => `<label class="field"><span>${p.name} <small>${p.unit}</small></span>
    <input type="number" step="any" data-p="${p.name}" value="${current.parameters[p.name]}" title="${p.description}"></label>`).join("");
  $("inputFields").innerHTML = Object.entries(t.inputs).map(([k, d]) =>
    `<label title="${d}">${k} <input data-in="${k}" value="${k === "load" ? "0:1.0, 300:1.4" : "1.0"}" style="width:120px"></label>`).join("");
  showOperatingPoint();
  result = null; drawChart(); $("summary").innerHTML = "";
}
async function showOperatingPoint() {
  const exp = await api("GET", `/api/assets/${current.asset_id}/export`);
  $("op").innerHTML = Object.entries(exp.operating_point).map(([k, v]) => `<span>${k}</span><span>${v}</span>`).join("");
  $("iface").textContent = JSON.stringify(exp.plant_interface, null, 1);
}

function parseInput(v) {
  v = v.trim();
  if (!v.includes(":")) return Number(v);
  return v.split(",").map(p => p.split(":").map(Number));
}
$("btnSim").onclick = async () => {
  const inputs = {};
  document.querySelectorAll("[data-in]").forEach(i => inputs[i.dataset.in] = parseInput(i.value));
  $("btnSim").disabled = true; $("btnSim").textContent = "rechnet…";
  try {
    result = await api("POST", `/api/assets/${current.asset_id}/simulate`, { duration_s: Number($("duration").value), inputs, samples: 400 });
    drawChart(); showSummary();
  } finally { $("btnSim").disabled = false; $("btnSim").textContent = "Simulieren"; }
};
function showSummary() {
  const s = result.summary;
  const rows = Object.keys(s.final).map(k => `<tr><td>${k}</td><td>${s.final[k]}</td><td>${s.max[k]}</td><td>${s.limits[k] ?? ""}</td></tr>`).join("");
  const v = s.limit_exceeded
    ? `<div class="verdict bad">Grenzwert verletzt: ${Object.entries(s.first_violation_s).map(([k, t]) => `${k} bei t = ${t} s`).join(", ")}</div>`
    : `<div class="verdict ok">Alle Grenzwerte eingehalten.</div>`;
  $("summary").innerHTML = `${v}<table style="margin-top:8px"><tr><th>Signal</th><th>Ende</th><th>Max</th><th>Grenze</th></tr>${rows}</table>`;
}

function drawChart() {
  const c = $("chart"), ctx = c.getContext("2d");
  const w = c.width, h = c.height, pad = { l: 50, r: 16, t: 14, b: 28 };
  ctx.clearRect(0, 0, w, h);
  $("legend").innerHTML = "";
  if (!result) { ctx.fillStyle = "#6b7684"; ctx.font = "14px system-ui"; ctx.fillText("Noch keine Simulation.", pad.l, h / 2); return; }
  const keys = Object.keys(result.signals);
  const t = result.t, tmax = t[t.length - 1] || 1;
  // jede Kurve auf ihr eigenes Maximum normiert (Mehrgrößen-Übersicht), Achse in % vom Max
  ctx.strokeStyle = "#dde2e8"; ctx.lineWidth = 1; ctx.font = "12px system-ui"; ctx.fillStyle = "#6b7684";
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (h - pad.t - pad.b) * i / 4;
    ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke(); ctx.fillText(`${100 - i * 25}%`, 8, y + 4);
  }
  for (let i = 0; i <= 6; i++) { const x = pad.l + (w - pad.l - pad.r) * i / 6; ctx.fillText(`${Math.round(tmax * i / 6)} s`, x - 12, h - 8); }
  keys.forEach((k, idx) => {
    const color = palette[idx % palette.length];
    const lab = document.createElement("label");
    const vals = result.signals[k], vmax = Math.max(...vals.map(Math.abs), 1e-9);
    lab.innerHTML = `<input type="checkbox" ${hidden.has(k) ? "" : "checked"}><i style="background:${color}"></i>${k} <span class="muted">(max ${vmax.toFixed(1)})</span>`;
    lab.querySelector("input").onchange = (e) => { e.target.checked ? hidden.delete(k) : hidden.add(k); drawChart(); };
    $("legend").appendChild(lab);
    if (hidden.has(k)) return;
    const X = (tt) => pad.l + (w - pad.l - pad.r) * tt / tmax, Y = (v) => pad.t + (h - pad.t - pad.b) * (1 - v / vmax);
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.beginPath();
    vals.forEach((v, i) => i ? ctx.lineTo(X(t[i]), Y(v)) : ctx.moveTo(X(t[i]), Y(v))); ctx.stroke();
    const lim = result.summary.limits[k];
    if (lim != null) { ctx.setLineDash([6, 4]); ctx.beginPath(); ctx.moveTo(pad.l, Y(lim)); ctx.lineTo(w - pad.r, Y(lim)); ctx.stroke(); ctx.setLineDash([]); }
  });
}

$("btnSave").onclick = async () => {
  const params = {};
  document.querySelectorAll("[data-p]").forEach(i => params[i.dataset.p] = Number(i.value));
  current = await api("PATCH", `/api/assets/${current.asset_id}/params`, { params });
  toast("Parameter gespeichert"); showOperatingPoint();
};
$("btnCreate").onclick = async () => {
  const a = await api("POST", "/api/assets", { asset_type: $("newType").value, name: $("newName").value });
  $("newName").value = ""; loadAssets(a.asset_id);
};
$("btnDownload").onclick = async () => {
  const exp = await api("GET", `/api/assets/${current.asset_id}/export`);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(exp, null, 2)], { type: "application/json" }));
  a.download = `${current.asset_id}.json`; a.click();
};
document.querySelectorAll("#channelSeg button").forEach(b => b.onclick = () => {
  channel = b.dataset.ch; document.querySelectorAll("#channelSeg button").forEach(x => x.classList.toggle("on", x === b));
});
$("btnPublish").onclick = async () => {
  $("btnPublish").disabled = true;
  try {
    const r = await api("POST", `/api/assets/${current.asset_id}/publish`, {
      channel, component_id: $("pubId").value || null, connect_from: $("pubFrom").value || null, connect_to: $("pubTo").value || null });
    const text = r.ok ? (r.result?.id ? `als ${r.result.id} eingebunden` : (r.reply || "").slice(0, 300)) : JSON.stringify(r.error || r.reply).slice(0, 300);
    const div = document.createElement("div");
    div.innerHTML = `<span class="${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✗"}</span> <b>${channel}</b> ${r.duration_ms} ms – ${text}`;
    $("pubResult").prepend(div); loadSisitComponents();
  } finally { $("btnPublish").disabled = false; }
};
async function loadSisitComponents() {
  try {
    const plant = await (await fetch(peers.sisit + "/api/plant")).json();
    const opts = `<option value="">–</option>` + plant.components.map(c => `<option>${c.id}</option>`).join("");
    $("pubFrom").innerHTML = opts; $("pubTo").innerHTML = opts;
    $("peerInfo").textContent = `SISIT verbunden: ${peers.sisit}`;
  } catch { $("peerInfo").textContent = "SISIT nicht erreichbar (SIPROMS läuft eigenständig)"; }
}

(async () => {
  peers = await api("GET", "/api/peers");
  for (const t of await api("GET", "/api/asset-types")) types[t.asset_type] = t;
  $("newType").innerHTML = Object.values(types).map(t => `<option value="${t.asset_type}">${t.label}</option>`).join("");
  await loadAssets(); loadSisitComponents();
})();
