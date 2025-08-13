const grid = document.getElementById("grid");
const unitPriceInput = document.getElementById("unitPrice");
const btnUpdatePrice = document.getElementById("btnUpdatePrice");
const btnAdd = document.getElementById("btnAdd");
const btnDiscover = document.getElementById("btnDiscover"); // optional
const sortBy = document.getElementById("sortBy");
const btnRediscover = document.getElementById("btnRediscover");

// Modal elements
const modal = document.getElementById("modal");
const mClose = document.getElementById("mClose");
const mName = document.getElementById("mName");
const mStatus = document.getElementById("mStatus");
const mPower = document.getElementById("mPower");
const mVolt = document.getElementById("mVolt");
const mCurr = document.getElementById("mCurr");
const mEnergy = document.getElementById("mEnergy");
const mCost = document.getElementById("mCost");
const btnToggle = document.getElementById("btnToggle");
const btnEdit = document.getElementById("btnEdit");
const btnDelete = document.getElementById("btnDelete");
const dateStart = document.getElementById("dateStart");
const dateEnd = document.getElementById("dateEnd");
const btnLoadRange = document.getElementById("btnLoadRange");
const btnGoLive = document.getElementById("btnGoLive"); // NEW

// Add/Edit modal
const modalForm = document.getElementById("modalForm");
const fClose = document.getElementById("fClose");
const fTitle = document.getElementById("fTitle");
const devForm = document.getElementById("devForm");

// JSON paste (optional)
const jsonPaste = document.getElementById("jsonPaste");
const btnParseJson = document.getElementById("btnParseJson");

// Charts
let chartPower, chartVolt, chartCurr;
let modalPollTimer = null;
const MODAL_POLL_MS = 500;

let devices = [];
let currentId = null;
let currentCostAccTk = 0;
let unitPriceTk = 8.0;

// Live vs Range mode
let isLiveMode = true;

/* -------------------- Helpers -------------------- */
function fmtHMS(ts) {
  const d = ts instanceof Date ? ts : new Date(ts);
  if (isNaN(d)) return String(ts);
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const ss = String(d.getSeconds()).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}
function localInputValue(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const da = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mi = String(d.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${da} ${hh}:${mi}`;
}

/* -------------------- Toast + helpers -------------------- */
function showToast(msg, kind = "ok", ms = 1800) {
  const el = document.getElementById("toast");
  if (!el) return alert(msg);
  el.textContent = msg;
  el.className = `toast ${kind}`;
  el.classList.remove("hidden");
  void el.offsetWidth;
  el.classList.add("show");
  setTimeout(() => {
    el.classList.remove("show");
    setTimeout(() => el.classList.add("hidden"), 200);
  }, ms);
}

async function reloadDevices() {
  const res = await api("/api/devices");
  devices = res.devices || [];
  renderGrid();
  updateStats();
  return devices;
}

function fmt(n, suf = "") {
  return n === null || n === undefined || Number.isNaN(n) ? "-" : `${n}${suf}`;
}
function badge(status) {
  if (status === "offline") return '<span class="badge offline">OFFLINE</span>';
  if (status === "on") return '<span class="badge on">ON</span>';
  return '<span class="badge off">OFF</span>';
}
function statusOf(d) {
  if (!d.is_online) return "offline";
  return d.is_on ? "on" : "off";
}

/* -------------------- Render & Stats -------------------- */
function renderGrid() {
  const key = sortBy.value;
  const sorted = [...devices].sort((a, b) => {
    if (key === "name") return (a.name || "").localeCompare(b.name || "");
    if (key === "status") return statusOf(a).localeCompare(statusOf(b));
    if (key === "power") return (b.last_power_w || 0) - (a.last_power_w || 0);
    if (key === "updated")
      return new Date(b.last_updated || 0) - new Date(a.last_updated || 0);
    return 0;
  });
  grid.innerHTML = sorted
    .map((d) => {
      const st = statusOf(d);
      const dot = st === "on" ? "dot-on" : st === "off" ? "dot-off" : "dot-offline";
      return `
      <div class="card" data-id="${d.id}">
        <div class="head">
          <div style="display:flex;align-items:center;gap:8px">
            <span class="status-dot ${dot}"></span>
            <div>${d.name || "(unnamed)"}</div>
          </div>
          ${badge(st)}
        </div>
        <div class="meta">P: ${fmt(d.last_power_w, " W")} · V: ${fmt(d.last_voltage_v, " V")} · I: ${fmt(d.last_current_ma, " mA")}</div>
        <div class="row">
          <button data-act="details">Details</button>
          <button data-act="toggle">${d.is_on ? "Turn OFF" : "Turn ON"}</button>
        </div>
      </div>`;
    })
    .join("");
}

function updateStats() {
  const total = devices.length;
  const on = devices.filter((d) => d.is_online && d.is_on).length;
  const offline = devices.filter((d) => !d.is_online).length;
  const off = total - on - offline;
  const totalPower = devices.reduce((s, d) => s + (d.last_power_w || 0), 0);
  const estCostTk = (totalPower / 1000) * (unitPriceTk / 3600);
  document.getElementById("statTotal").textContent = `Total: ${total}`;
  document.getElementById("statOn").textContent = `ON: ${on}`;
  document.getElementById("statOff").textContent = `OFF: ${off}`;
  document.getElementById("statOffline").textContent = `OFFLINE: ${offline}`;
  document.getElementById("statTotalPower").textContent = `Σ Power: ${Math.round(totalPower)} W`;
  document.getElementById("statCost").textContent = `Cost (today est.): ৳${estCostTk.toFixed(4)}`;
}

/* -------------------- WebSocket (with reconnect) -------------------- */
let wsRef = null;
function connectWS(retry = 0) {
  const ws = new WebSocket((location.protocol === "https:" ? "wss" : "ws") + `://${location.host}/ws/devices/`);
  wsRef = ws;

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);

    if (msg.type === "init") {
      unitPriceTk = msg.unit_price_tk;
      if (unitPriceInput) unitPriceInput.value = unitPriceTk;
      devices = Array.isArray(msg.devices) ? msg.devices : [];
      renderGrid();
      updateStats();
      return;
    }

    if (msg.type === "price_update") {
      unitPriceTk = msg.unit_price_tk;
      if (unitPriceInput) unitPriceInput.value = unitPriceTk;
      updateStats();
      return;
    }

    if (msg.type === "device_deleted") {
      const id = msg.id;
      const i = devices.findIndex(d => d.id === id);
      if (i >= 0) {
        devices.splice(i, 1);
        if (currentId === id) closeModal();
        renderGrid();
        updateStats();
      }
      return;
    }

    if (msg.type === "device_update") {
      const p = msg.payload || {};

      // Map live values to last_* so grid + stats update immediately
      const patch = {
        ...p,
        last_power_w: p.power_w ?? p.last_power_w ?? null,
        last_voltage_v: p.voltage_v ?? p.last_voltage_v ?? null,
        last_current_ma: p.current_ma ?? p.last_current_ma ?? null,
        last_energy_kwh: p.energy_kwh ?? p.last_energy_kwh ?? null
      };

      const i = devices.findIndex((x) => x.id === p.id);
      if (i >= 0) {
        devices[i] = { ...devices[i], ...patch, last_updated: p.last_updated || devices[i].last_updated };
      } else {
        // Ignore stray updates for unknown devices (prevents rollback after delete)
        console.debug("Ignoring update for unknown device", p.id);
      }


      // Live update details modal + stream chart points — ONLY in Live mode
      if (currentId === p.id && isLiveMode) {
        if (p.name != null) mName.textContent = p.name;
        if (p.is_online != null || p.is_on != null) {
          const stOn = p.is_online ? (p.is_on ? "ON" : "OFF") : "OFFLINE";
          mStatus.textContent = stOn;
          mStatus.className = "badge " + (p.is_online ? (p.is_on ? "on" : "off") : "offline");
          btnToggle.textContent = p.is_on ? "Turn OFF" : "Turn ON";
        }
        if (p.power_w != null) mPower.textContent = fmt(p.power_w, " W");
        if (p.voltage_v != null) mVolt.textContent = fmt(p.voltage_v, " V");
        if (p.current_ma != null) mCurr.textContent = fmt(p.current_ma, " mA");
        if (p.energy_kwh != null) mEnergy.textContent = fmt(p.energy_kwh, " kWh");

        if (p.power_w != null) {
          currentCostAccTk += (p.power_w / 1000) * (unitPriceTk / 3600);
          mCost.textContent = `৳${currentCostAccTk.toFixed(4)}`;
        }

        const ts = p.last_updated || new Date().toISOString();
        const tsLabel = fmtHMS(ts);
        appendLivePoint(chartPower, tsLabel, p.power_w ?? patch.last_power_w);
        appendLivePoint(chartVolt,  tsLabel, p.voltage_v ?? patch.last_voltage_v);
        appendLivePoint(chartCurr,  tsLabel, p.current_ma ?? patch.last_current_ma);
      }

      renderGrid();
      updateStats();
      return;
    }
  };

  ws.onclose = () => {
    const delay = Math.min(1000 * Math.pow(2, retry), 10000);
    setTimeout(() => connectWS(retry + 1), delay);
  };
  ws.onerror = () => ws.close();
}

/* -------------------- Live chart helpers -------------------- */
function appendLivePoint(chart, label, value, maxPoints = 300) {
  if (!chart || value == null) return;
  const ds = chart.data.datasets[0];
  chart.data.labels.push(label);
  ds.data.push(value);
  if (ds.data.length > maxPoints) {
    ds.data.splice(0, ds.data.length - maxPoints);
    chart.data.labels.splice(0, chart.data.labels.length - maxPoints);
  }
  chart.update('none');
}

/* -------------------- Modal open/close + charts -------------------- */
function openModal(id) {
  currentId = id;
  currentCostAccTk = 0;
  isLiveMode = true;
  btnGoLive.classList.add("hidden");

  const d = devices.find((x) => x.id === id);
  if (!d) return;

  if (!window.Chart) {
    showToast("Charts unavailable (Chart.js failed to load).", "err", 3000);
  }

  // Fill header and fields
  mName.textContent = d.name || "(unnamed)";
  mStatus.textContent = d.is_online ? (d.is_on ? "ON" : "OFF") : "OFFLINE";
  mStatus.className = "badge " + (d.is_online ? (d.is_on ? "on" : "off") : "offline");
  mPower.textContent = fmt(d.last_power_w, " W");
  mVolt.textContent = fmt(d.last_voltage_v, " V");
  mCurr.textContent = fmt(d.last_current_ma, " mA");
  mEnergy.textContent = fmt(d.last_energy_kwh, " kWh");
  btnToggle.textContent = d.is_on ? "Turn OFF" : "Turn ON";
  modal.classList.remove("hidden");

  // Default time window (last 1h) for the inputs
  const now = new Date();
  const prev = new Date(now.getTime() - 3600 * 1000);
  if (window.flatpickr) {
    flatpickr(dateStart, { enableTime: true, dateFormat: "Y-m-d H:i", defaultDate: prev });
    flatpickr(dateEnd,   { enableTime: true, dateFormat: "Y-m-d H:i", defaultDate: now  });
  } else {
    dateStart.value = localInputValue(prev);
    dateEnd.value   = localInputValue(now);
  }

  // Init charts (LINES ONLY; NO POINTS)
  const ctxP = document.getElementById("chartPower");
  const ctxV = document.getElementById("chartVolt");
  const ctxC = document.getElementById("chartCurr");
  chartPower && chartPower.destroy();
  chartVolt && chartVolt.destroy();
  chartCurr && chartCurr.destroy();

  if (ctxV?.parentElement) ctxV.parentElement.style.marginTop = "18px";
  if (ctxC?.parentElement) ctxC.parentElement.style.marginTop = "18px";

  const baseOptions = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    spanGaps: true,
    elements: {
      point: { radius: 0 },         // <- remove circular markers globally
      line: { borderWidth: 2, fill: false, tension: 0.25 }
    },
    scales: {
      x: { ticks: { maxTicksLimit: 8, autoSkip: true, maxRotation: 0 } }
    },
    layout: { padding: { top: 4, bottom: 6 } }
  };

  chartPower = new Chart(ctxP, {
    type: "line",
    data: { labels: [], datasets: [{ label: "Power (W)", data: [], pointRadius: 0 }] },
    options: baseOptions
  });
  chartVolt = new Chart(ctxV, {
    type: "line",
    data: { labels: [], datasets: [{ label: "Voltage (V)", data: [], pointRadius: 0 }] },
    options: baseOptions
  });
  chartCurr = new Chart(ctxC, {
    type: "line",
    data: { labels: [], datasets: [{ label: "Current (mA)", data: [], pointRadius: 0 }] },
    options: baseOptions
  });

  // Seed charts with last hour
  (async () => {
    try {
      const s = localInputValue(prev);
      const e = localInputValue(now);
      const res = await api(`/api/history/${currentId}?start=${encodeURIComponent(s.replace(" ","T"))}&end=${encodeURIComponent(e.replace(" ","T"))}`);

      const labels = res.points.map(p => fmtHMS(p.ts));
      chartPower.data.labels = labels;
      chartPower.data.datasets[0].data = res.points.map(p => p.power_w);
      chartPower.update();

      chartVolt.data.labels = labels;
      chartVolt.data.datasets[0].data = res.points.map(p => p.voltage_v);
      chartVolt.update();

      chartCurr.data.labels = labels;
      chartCurr.data.datasets[0].data = res.points.map(p => p.current_ma);
      chartCurr.update();
    } catch(_) { /* no history yet is fine */ }
  })();

  // Start polling loop (live)
  startLiveLoop();
}

function startLiveLoop() {
  clearInterval(modalPollTimer);
  modalPollTimer = setInterval(async () => {
    if (currentId == null || !isLiveMode) return;
    try {
      const res = await api(`/api/device/${currentId}/snapshot`);
      if (!res || !res.ok) return;
      const p = res.device;

      // Update header & metrics (LIVE ONLY)
      const stOn = p.is_online ? (p.is_on ? "ON" : "OFF") : "OFFLINE";
      mStatus.textContent = stOn;
      mStatus.className = "badge " + (p.is_online ? (p.is_on ? "on" : "off") : "offline");
      btnToggle.textContent = p.is_on ? "Turn OFF" : "Turn ON";

      mPower.textContent = fmt(p.power_w, " W");
      mVolt.textContent  = fmt(p.voltage_v, " V");
      mCurr.textContent  = fmt(p.current_ma, " mA");
      mEnergy.textContent= fmt(p.energy_kwh, " kWh");

      // Accumulate cost tick
      if (typeof p.power_w === "number") {
        currentCostAccTk += (p.power_w / 1000) * (p.unit_price_tk / 3600) * (MODAL_POLL_MS / 1000);
        mCost.textContent = `৳${currentCostAccTk.toFixed(4)}`;
      }

      // Stream points
      const ts = p.last_updated || new Date().toISOString();
      const tsLabel = fmtHMS(ts);
      appendLivePoint(chartPower, tsLabel, p.power_w);
      appendLivePoint(chartVolt,  tsLabel, p.voltage_v);
      appendLivePoint(chartCurr,  tsLabel, p.current_ma);

      // Keep 'devices' entry fresh
      const i = devices.findIndex(x => x.id === p.id);
      if (i >= 0) {
        devices[i] = {
          ...devices[i],
          is_online: p.is_online,
          is_on: p.is_on,
          last_power_w: p.power_w,
          last_voltage_v: p.voltage_v,
          last_current_ma: p.current_ma,
          last_energy_kwh: p.energy_kwh,
          last_updated: p.last_updated
        };
        renderGrid();
        updateStats();
      }
    } catch(_) {}
  }, MODAL_POLL_MS);
}

function closeModal() {
  modal.classList.add("hidden");
  currentId = null;
  clearInterval(modalPollTimer);
  modalPollTimer = null;
  isLiveMode = true;
  btnGoLive.classList.add("hidden");
}

/* -------------------- Add/Edit Form -------------------- */
function openForm(dev) {
  modalForm.classList.remove("hidden");
  fTitle.textContent = dev ? "Edit Device" : "Add Device";
  devForm.reset();
  if (jsonPaste) jsonPaste.value = "";

  if (dev) {
    devForm.dataset.id = dev.id;
    devForm.name.value = dev.name || "";
    devForm.is_dummy.checked = !!dev.is_dummy;
    devForm.device_id.value = dev.device_id || "";
    devForm.uuid.value = dev.uuid || "";
    devForm.ip.value = dev.ip || "";
    devForm.local_key.value = dev.local_key || "";
    devForm.version.value = dev.version || "3.5";
    devForm.category.value = dev.category || "";
    devForm.unit_price_override_tk.value = dev.unit_price_override_tk ?? "";
  } else {
    delete devForm.dataset.id;
  }
}
function closeForm() {
  modalForm.classList.add("hidden");
}

/* -------------------- API helper -------------------- */
async function api(path, method = "GET", body = null) {
  const resp = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : null,
  });
  if (!resp.ok) {
    throw new Error(await resp.text());
  }
  return resp.json();
}

/* -------------------- JSON paste autofill -------------------- */
function parseTuyaJson(text) {
  try {
    const obj = JSON.parse(text.trim());
    const item = Array.isArray(obj)
      ? obj[0]
      : obj && Array.isArray(obj.result)
      ? obj.result[0]
      : obj && obj.result && typeof obj.result === "object" && !Array.isArray(obj.result)
      ? obj.result
      : obj;

    if (!item || typeof item !== "object") throw new Error("No object found to parse");

    const icon = item.icon || item.icon_url || "";
    const icon_url = icon && !/^https?:\/\//i.test(icon) ? `https://images.tuyaeu.com/${icon}` : icon;

    return {
      name: item.name || item.custom_name || "",
      device_id: item.id || item.device_id || "",
      uuid: item.uuid || "",
      ip: item.ip || "",
      local_key: item.local_key || item.key || "",
      version: String(item.version || "3.5"),
      category: item.category || "",
      time_zone: item.time_zone || "",
      icon_url,
      product_id: item.product_id || "",
      product_name: item.product_name || "",
    };
  } catch (e) {
    throw new Error("Invalid JSON: " + e.message);
  }
}
function fillDeviceFormFromParsed(parsed) {
  devForm.name.value = parsed.name || "";
  devForm.device_id.value = parsed.device_id || "";
  devForm.uuid.value = parsed.uuid || "";
  devForm.ip.value = parsed.ip || "";
  devForm.local_key.value = parsed.local_key || "";
  devForm.version.value = parsed.version || "3.5";
  devForm.category.value = parsed.category || "";
}
btnParseJson?.addEventListener("click", () => {
  const txt = jsonPaste.value || "";
  if (!txt.trim()) {
    showToast("Paste JSON first", "err");
    return;
  }
  try {
    const parsed = parseTuyaJson(txt);
    fillDeviceFormFromParsed(parsed);
    showToast("JSON parsed and form filled", "ok");
  } catch (err) {
    showToast(err.message, "err", 2800);
  }
});

/* -------------------- Grid events -------------------- */
grid.addEventListener("click", async (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  const id = Number(card.dataset.id);
  const act = e.target.dataset.act;
  if (act === "details") {
    openModal(id);
  } else if (act === "toggle") {
    try {
      const target = devices.find((d) => d.id === id);
      const want = !target.is_on;
      await api(`/api/device/${id}/toggle`, "POST", { on: want });

      // Optimistic UI
      target.is_on = want;
      renderGrid();
      updateStats();
    } catch (err) {
      showToast("Toggle failed: " + err.message, "err", 2600);
    }
  }
});

/* -------------------- Modal actions -------------------- */
mClose.onclick = closeModal;
modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });

btnToggle.onclick = async () => {
  try {
    const target = devices.find((d) => d.id === currentId);
    const want = !target.is_on;
    await api(`/api/device/${currentId}/toggle`, "POST", { on: want });

    // Optimistic UI
    target.is_on = want;
    mStatus.textContent = target.is_on ? "ON" : "OFF";
    mStatus.className = "badge " + (target.is_on ? "on" : "off");
    btnToggle.textContent = target.is_on ? "Turn OFF" : "Turn ON";
    renderGrid();
    updateStats();
  } catch (err) {
    showToast("Toggle failed: " + err.message, "err", 2600);
  }
};

btnEdit.onclick = () => {
  const d = devices.find((x) => x.id === currentId);
  openForm(d);
};

btnDelete.onclick = async () => {
  if (!confirm("Delete this device?")) return;
  try {
    await api(`/api/device/${currentId}/delete`, "POST");
    const idx = devices.findIndex(d => d.id === currentId);
    if (idx >= 0) devices.splice(idx, 1);
    closeModal();
    renderGrid();
    updateStats();
    showToast("Deleted successfully", "ok");
  } catch (err) {
    showToast("Delete failed: " + err.message, "err", 2600);
  }
};

// Load a historical range → pause live, show Go Live button, freeze charts to range
btnLoadRange.onclick = async () => {
  const s = dateStart.value.replace(" ", "T");
  const e = dateEnd.value.replace(" ", "T");
  try {
    const res = await api(`/api/history/${currentId}?start=${encodeURIComponent(s)}&end=${encodeURIComponent(e)}`);
    const labels = res.points.map((p) => fmtHMS(p.ts));

    chartPower.data.labels = labels;
    chartPower.data.datasets[0].data = res.points.map((p) => p.power_w);
    chartPower.update();
    chartVolt.data.labels = labels;
    chartVolt.data.datasets[0].data = res.points.map((p) => p.voltage_v);
    chartVolt.update();
    chartCurr.data.labels = labels;
    chartCurr.data.datasets[0].data = res.points.map((p) => p.current_ma);
    chartCurr.update();

    showToast(`Range kWh=${res.kwh.toFixed(4)} • Cost=৳${res.cost_tk.toFixed(2)} @ ৳${res.unit_price_tk}/kWh`, "ok", 2600);

    // Switch to RANGE mode
    isLiveMode = false;
    btnGoLive.classList.remove("hidden");
    clearInterval(modalPollTimer);
    modalPollTimer = null;
  } catch (err) {
    showToast("Load failed: " + err.message, "err", 2600);
  }
};

// Resume LIVE mode
btnGoLive.onclick = () => {
  // Clear charts for a fresh live stream
  [chartPower, chartVolt, chartCurr].forEach(ch => {
    ch.data.labels = [];
    ch.data.datasets[0].data = [];
    ch.update();
  });

  currentCostAccTk = 0;
  isLiveMode = true;
  btnGoLive.classList.add("hidden");
  startLiveLoop();
  showToast("Live resumed", "ok");
};

/* -------------------- Add/Edit device -------------------- */
btnAdd.onclick = () => openForm(null);
fClose.onclick = closeForm;
modalForm.addEventListener("click", (e) => { if (e.target === modalForm) closeForm(); });

devForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(devForm).entries());
  data.is_dummy = !!devForm.is_dummy?.checked;
  if (data.unit_price_override_tk === "") delete data.unit_price_override_tk;

  const isEdit = !!devForm.dataset.id;
  try {
    if (isEdit) {
      const id = devForm.dataset.id;
      await api(`/api/device/${id}/update`, "POST", data);
      const idx = devices.findIndex(d => String(d.id) === String(id));
      if (idx >= 0) {
        devices[idx] = { ...devices[idx], ...data, id: Number(id) };
      }
      renderGrid();
      updateStats();
      showToast(`Saved`, "ok");
    } else {
      await api("/api/device/create", "POST", data);
      await reloadDevices();
      showToast(`Saved`, "ok");
    }
    closeForm();
  } catch (err) {
    const msg = ("" + err.message).replace(/<[^>]+>/g, "").slice(0, 200);
    showToast(`Save failed: ${msg}`, "err", 2600);
  }
});

btnRediscover && (btnRediscover.onclick = async () => {
  try {
    const res = await api(`/api/device/${currentId}/rediscover`, "POST");
    await reloadDevices();
    showToast(`IP ${res.changed ? 'updated to ' + res.ip : 'confirmed: ' + res.ip} (v${res.version||'?'})`, 'ok');
  } catch (err) {
    showToast(("Re-find failed: " + err.message).slice(0, 200), 'err', 2600);
  }
});

/* -------------------- Discover button (optional) -------------------- */
btnDiscover && (btnDiscover.onclick = async () => {
  try {
    const preview = await api("/api/discover", "POST", { commit: false });
    if (!preview.ok) throw new Error(preview.error || "Preview failed");
    const found = preview.found || 0;
    const withKeys = (preview.candidates || []).filter(c => c.has_key).length;
    const missing = (preview.missing_keys || []).length;

    const go = confirm(
      `Found ${found} device(s) on LAN.\n` +
      `${withKeys} have local keys (controllable); ${missing} missing keys (skipped).\n\n` +
      `Do you want to add/update the ${withKeys} controllable device(s)?`
    );
    if (!go) return;

    const res = await api("/api/discover", "POST", { commit: true });
    await reloadDevices();
    showToast(`Discover: added ${res.added}, updated ${res.updated}`, "ok");
    if (res.missing_keys?.length) {
      console.warn("Devices skipped (no local_key):", res.missing_keys);
    }
  } catch (err) {
    showToast(("Discover failed: " + err.message).slice(0, 200), "err", 2600);
  }
});

/* -------------------- Unit price update -------------------- */
btnUpdatePrice?.addEventListener("click", async () => {
  try {
    const val = parseFloat(unitPriceInput.value);
    if (!isFinite(val) || val < 0) throw new Error("Enter a valid price");
    const res = await api("/api/price", "POST", { unit_price_tk: val });
    unitPriceTk = res.unit_price_tk;
    showToast("Price updated", "ok");
    updateStats();
  } catch (err) {
    showToast(("Update failed: " + err.message).slice(0, 200), "err", 2600);
  }
});

/* -------------------- Sort dropdown -------------------- */
sortBy.onchange = () => { renderGrid(); };

/* -------------------- Boot: REST first, then WS + light fallback -------------------- */
(async function boot() {
  try { await reloadDevices(); } catch (e) { /* ignore */ }
  connectWS();
  setInterval(() => {
    if (!wsRef || wsRef.readyState !== 1) {
      reloadDevices().catch(()=>{});
    }
  }, 10000);
})();
