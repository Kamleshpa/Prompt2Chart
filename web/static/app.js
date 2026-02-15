const messagesEl = document.getElementById("messages");
const formEl = document.getElementById("chat-form");
const promptEl = document.getElementById("prompt");
const pinnedEl = document.getElementById("pinned-charts");
const datasetSelectEl = document.getElementById("dataset-select");
const schemaSummaryEl = document.getElementById("schema-summary");
const llmStatusEl = document.getElementById("llm-status");
const GRID_COLS = 12;
const DEFAULT_W = 4;
const DEFAULT_H = 10;

let activeDataset = null;

function renderSchemaSummary(schema) {
  const cols = (schema?.columns_meta || []).map((c) => `${c.name}:${c.type}`);
  schemaSummaryEl.textContent = cols.length ? `Schema: ${cols.join(" | ")}` : "";
}

async function loadDatasets() {
  const res = await fetch("/api/datasets");
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Failed to load datasets");
  }

  datasetSelectEl.innerHTML = "";
  data.datasets.forEach((name) => {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    datasetSelectEl.appendChild(opt);
  });
  activeDataset = data.active_dataset;
  datasetSelectEl.value = activeDataset;
  llmStatusEl.textContent = data.llm_enabled
    ? "LLM planning: enabled"
    : "LLM planning: fallback mode";
  renderSchemaSummary(data.schema);
}

function addMessage(role, text) {
  const box = document.createElement("div");
  box.className = `msg ${role}`;
  box.innerHTML = `<div class="role">${role.toUpperCase()}</div><div class="text"></div>`;
  box.querySelector(".text").textContent = text;
  messagesEl.appendChild(box);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return box;
}

function inferChartType(chartData, prompt = "") {
  const xKey = chartData.x_key || "label";
  const lower = (prompt || "").toLowerCase();
  if (
    ["month", "date", "day", "week", "year", "time"].some((k) => xKey.toLowerCase().includes(k)) ||
    ["trend", "over time", "timeline"].some((k) => lower.includes(k))
  ) {
    return "line";
  }
  return "bar";
}

function renderEChart(container, chartData, prompt = "") {
  if (!window.echarts) {
    container.innerHTML = "<p class='error'>ECharts failed to load.</p>";
    return;
  }
  const rows = chartData.rows || [];
  const xKey = chartData.x_key || "label";
  const yKey = chartData.y_key || "value";
  const xData = rows.map((r) => String(r[xKey] ?? "-"));
  const yData = rows.map((r) => Number(r[yKey] ?? 0));
  const chartType = inferChartType(chartData, prompt);

  const chart = window.echarts.init(container);
  chart.setOption({
    backgroundColor: "transparent",
    tooltip: { trigger: "axis" },
    grid: { left: 40, right: 16, top: 20, bottom: 50 },
    xAxis: {
      type: "category",
      data: xData,
      axisLabel: { color: "#9ca3af", rotate: xData.length > 8 ? 35 : 0 },
      axisLine: { lineStyle: { color: "#2f3a63" } },
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#9ca3af" },
      splitLine: { lineStyle: { color: "#243154" } },
    },
    series: [
      {
        name: chartData.title || "Value",
        type: chartType,
        data: yData,
        smooth: chartType === "line",
        itemStyle: { color: "#4f8cff" },
        lineStyle: { width: 3, color: "#4f8cff" },
      },
    ],
  });

  window.addEventListener("resize", () => chart.resize());
}

function renderChart(chartData, includePinButton = false, prompt = "", querySpec = null) {
  const card = document.createElement("div");
  card.className = "card";

  const title = document.createElement("h3");
  title.textContent = chartData.title || "Chart";
  card.appendChild(title);

  const chart = document.createElement("div");
  chart.className = "chart";
  const chartCanvas = document.createElement("div");
  chartCanvas.className = "chart-canvas";
  chart.appendChild(chartCanvas);

  card.appendChild(chart);
  setTimeout(() => renderEChart(chartCanvas, chartData, prompt), 0);

  if (includePinButton) {
    const row = document.createElement("div");
    row.className = "row";
    const pinBtn = document.createElement("button");
    pinBtn.className = "pin-btn";
    pinBtn.textContent = "Pin to dashboard";
    const status = document.createElement("span");

    pinBtn.addEventListener("click", async () => {
      pinBtn.disabled = true;
      status.textContent = "";
      try {
        const res = await fetch("/api/pins", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt, chart: chartData, query_spec: querySpec }),
        });
        const data = await res.json();
        if (!res.ok) {
          throw new Error(data.error || "Failed to pin chart");
        }
        status.className = "ok";
        status.textContent = `Pinned (#${data.pin_id})`;
        await loadPins();
      } catch (err) {
        status.className = "error";
        status.textContent = err.message;
      } finally {
        pinBtn.disabled = false;
      }
    });

    row.appendChild(pinBtn);
    row.appendChild(status);
    card.appendChild(row);
  }

  return card;
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function normalizeLayout(layout = {}, idx = 0) {
  const defaultX = (idx * DEFAULT_W) % GRID_COLS;
  const defaultY = Math.floor((idx * DEFAULT_W) / GRID_COLS) * DEFAULT_H;
  const w = clamp(Number(layout.w || DEFAULT_W), 2, GRID_COLS);
  const h = clamp(Number(layout.h || DEFAULT_H), 6, 30);
  const x = clamp(Number(layout.x ?? defaultX), 0, GRID_COLS - w);
  const y = clamp(Number(layout.y ?? defaultY), 0, 999);
  return { x, y, w, h };
}

function applyLayout(card, layout) {
  card.style.gridColumn = `${layout.x + 1} / span ${layout.w}`;
  card.style.gridRow = `${layout.y + 1} / span ${layout.h}`;
}

async function saveLayout(pinId, layout) {
  const res = await fetch("/api/pins/layout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pin_id: pinId, layout }),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Failed to save layout");
}

function getGridMetrics() {
  const style = window.getComputedStyle(pinnedEl);
  const colGap = parseFloat(style.columnGap || style.gap || "0") || 0;
  const rowGap = parseFloat(style.rowGap || style.gap || "0") || 0;
  const rowHeight = parseFloat(style.gridAutoRows || "28") || 28;
  const colWidth = (pinnedEl.clientWidth - colGap * (GRID_COLS - 1)) / GRID_COLS;
  return { colWidth, rowHeight, colGap, rowGap };
}

function attachDragAndResize(card, pin, layout, dragHandle, resizeHandle, sizeChip) {
  function updateSizeChip() {
    sizeChip.textContent = `${layout.w}x${layout.h}`;
  }

  function setupPointerInteraction(handleEl, mode) {
    handleEl.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      const startMouseX = event.clientX;
      const startMouseY = event.clientY;
      const start = { x: layout.x, y: layout.y, w: layout.w, h: layout.h };
      handleEl.setPointerCapture(event.pointerId);
      card.classList.add("dragging");

      function onPointerMove(moveEvent) {
        const metrics = getGridMetrics();
        const dx = moveEvent.clientX - startMouseX;
        const dy = moveEvent.clientY - startMouseY;
        const dCols = Math.round(dx / (metrics.colWidth + metrics.colGap));
        const dRows = Math.round(dy / (metrics.rowHeight + metrics.rowGap));

        if (mode === "move") {
          layout.x = clamp(start.x + dCols, 0, GRID_COLS - layout.w);
          layout.y = clamp(start.y + dRows, 0, 999);
        } else {
          layout.w = clamp(start.w + dCols, 2, GRID_COLS - layout.x);
          layout.h = clamp(start.h + dRows, 6, 40);
        }
        applyLayout(card, layout);
        updateSizeChip();
      }

      async function onPointerUp() {
        card.classList.remove("dragging");
        handleEl.releasePointerCapture(event.pointerId);
        handleEl.removeEventListener("pointermove", onPointerMove);
        handleEl.removeEventListener("pointerup", onPointerUp);
        handleEl.removeEventListener("pointercancel", onPointerUp);
        try {
          await saveLayout(pin.id, layout);
          window.dispatchEvent(new Event("resize"));
        } catch (err) {
          addMessage("assistant", `Error: ${err.message}`);
        }
      }

      handleEl.addEventListener("pointermove", onPointerMove);
      handleEl.addEventListener("pointerup", onPointerUp);
      handleEl.addEventListener("pointercancel", onPointerUp);
    });
  }

  setupPointerInteraction(dragHandle, "move");
  setupPointerInteraction(resizeHandle, "resize");
  updateSizeChip();
}

function makePinnedCard(pin, idx) {
  const layout = normalizeLayout(pin.layout || {}, idx);
  const card = renderChart(pin.chart, false, pin.prompt || "", pin.query_spec || null);
  card.classList.add("pinned-card");
  applyLayout(card, layout);

  const toolbar = document.createElement("div");
  toolbar.className = "row pinned-toolbar";
  toolbar.innerHTML =
    `<span class="drag-handle" title="Drag chart to move">Drag</span>
     <div class="toolbar-right">
       <span class="size-chip"></span>
       <button class="mini-btn danger-btn" data-op="remove" title="Remove chart">Remove</button>
     </div>`;
  card.appendChild(toolbar);

  const resizeHandle = document.createElement("div");
  resizeHandle.className = "resize-handle";
  resizeHandle.title = "Drag to resize";
  card.appendChild(resizeHandle);

  const meta = document.createElement("div");
  meta.className = "row";
  meta.innerHTML = `<small>${pin.prompt}</small><small>${pin.created_at}</small>`;
  card.appendChild(meta);

  const dragHandle = toolbar.querySelector(".drag-handle");
  const sizeChip = toolbar.querySelector(".size-chip");
  attachDragAndResize(card, pin, layout, dragHandle, resizeHandle, sizeChip);

  toolbar.addEventListener("click", async (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    const op = btn.dataset.op;
    try {
      if (op === "remove") {
        const res = await fetch(`/api/pins/${pin.id}`, { method: "DELETE" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Failed to remove pin");
        await loadPins();
        return;
      }
    } catch (err) {
      addMessage("assistant", `Error: ${err.message}`);
    }
  });

  return card;
}

async function loadPins() {
  pinnedEl.innerHTML = "";
  pinnedEl.classList.add("dashboard-grid");
  try {
    const res = await fetch("/api/pins");
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Failed to load pins");
    }

    if (!data.pins.length) {
      pinnedEl.innerHTML = "<p>No pinned charts yet.</p>";
      return;
    }

    const pins = [...data.pins].sort((a, b) => {
      const la = normalizeLayout(a.layout || {}, 0);
      const lb = normalizeLayout(b.layout || {}, 0);
      if (la.y !== lb.y) return la.y - lb.y;
      return la.x - lb.x;
    });
    pins.forEach((pin, idx) => pinnedEl.appendChild(makePinnedCard(pin, idx)));
  } catch (err) {
    pinnedEl.innerHTML = `<p class="error">${err.message}</p>`;
  }
}

formEl.addEventListener("submit", async (e) => {
  e.preventDefault();
  const prompt = promptEl.value.trim();
  if (!prompt) return;

  addMessage("user", prompt);
  promptEl.value = "";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Failed to process prompt");
    }

    const msg = addMessage("assistant", data.assistant_message);
    const plannerInfo = document.createElement("div");
    plannerInfo.className = "role";
    plannerInfo.textContent = `planner: ${data.planner_source || "unknown"}`;
    msg.appendChild(plannerInfo);
    if (data.chart && data.chart.show !== false && Array.isArray(data.chart.rows) && data.chart.rows.length) {
      msg.appendChild(renderChart(data.chart, true, prompt, data.query_spec));
    }
  } catch (err) {
    addMessage("assistant", `Error: ${err.message}`);
  }
});

datasetSelectEl.addEventListener("change", async () => {
  const selected = datasetSelectEl.value;
  try {
    const res = await fetch("/api/datasets/select", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dataset: selected }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Failed to switch dataset");
    }
    activeDataset = data.active_dataset;
    addMessage("assistant", `Switched to dataset: ${activeDataset}`);
    await loadDatasets();
    await loadPins();
  } catch (err) {
    addMessage("assistant", `Error: ${err.message}`);
  }
});

async function init() {
  try {
    await loadDatasets();
    await loadPins();
  } catch (err) {
    addMessage("assistant", `Error: ${err.message}`);
  }
}

init();
