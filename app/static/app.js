const form = document.querySelector("#ask-form");
const message = document.querySelector("#message");
const statusLine = document.querySelector("#status-line");
const resetButton = document.querySelector("#reset-button");
const stopButton = document.querySelector("#stop-button");
const liveStatus = document.querySelector("#live-status");
const liveEvents = document.querySelector("#live-events");
const olderLiveEventsWrap = document.querySelector("#older-live-events-wrap");
const olderLiveEventsSummary = document.querySelector("#older-live-events-summary");
const olderLiveEvents = document.querySelector("#older-live-events");
const expandAudit = document.querySelector("#expand-audit");
const collapseAudit = document.querySelector("#collapse-audit");
const themeToggle = document.querySelector("#theme-toggle");
const providerSelect = document.querySelector("#provider-select");
const modelSelect = document.querySelector("#model-select");
const saveRuntime = document.querySelector("#save-runtime");
const testRuntime = document.querySelector("#test-runtime");
const runtimeTestResult = document.querySelector("#runtime-test-result");
const runtimeStatus = document.querySelector("#runtime-status");
const toggleEvidencePane = document.querySelector("#toggle-evidence-pane");
const workspace = document.querySelector(".workspace");
const paneDivider = document.querySelector("#pane-divider");
const auditEvents = document.querySelector("#audit-events");

const LIVE_EVENT_LIMIT = 3;
const TABLE_PREVIEW_ROWS = 10;
const THEME_KEY = "llm-notebook-theme";
let pollTimer = null;
let lastBlockCount = 0;
let modelCatalog = {};
const renderedAuditEventKeys = new Set();
const unsupportedToolCallingModels = new Set(["groq/compound-mini", "groq/compound"]);

function applyTheme(theme) {
  const normalisedTheme = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = normalisedTheme;
  if (themeToggle) {
    const nextTheme = normalisedTheme === "dark" ? "light" : "dark";
    themeToggle.textContent = normalisedTheme === "dark" ? "Light mode" : "Dark mode";
    themeToggle.setAttribute("aria-label", `Switch to ${nextTheme} mode`);
  }
}

function loadTheme() {
  const storedTheme = localStorage.getItem(THEME_KEY);
  if (storedTheme) {
    applyTheme(storedTheme);
    return;
  }
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(prefersDark ? "dark" : "light");
}

loadTheme();

function initialiseExpandableTables() {
  document.querySelectorAll(".evidence-table").forEach((table) => {
    const body = table.querySelector("tbody");
    if (!body || table.dataset.expandableReady === "true") {
      return;
    }
    const rows = Array.from(body.querySelectorAll("tr"));
    if (rows.length <= TABLE_PREVIEW_ROWS) {
      return;
    }
    rows.slice(TABLE_PREVIEW_ROWS).forEach((row) => {
      row.hidden = true;
    });
    table.dataset.expandableReady = "true";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "table-expand-button";
    button.textContent = `Show all ${rows.length} rows`;
    button.addEventListener("click", () => {
      const expanded = button.dataset.expanded === "true";
      const nextExpanded = !expanded;
      rows.slice(TABLE_PREVIEW_ROWS).forEach((row) => {
        row.hidden = !nextExpanded;
      });
      button.dataset.expanded = nextExpanded ? "true" : "false";
      button.textContent = nextExpanded ? `Show first ${TABLE_PREVIEW_ROWS} rows` : `Show all ${rows.length} rows`;
    });
    table.closest(".evidence-table-wrap")?.after(button);
  });
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function highlightSqlBlocks() {
  const keywords = new Set([
    "WITH", "AS", "SELECT", "DISTINCT", "FROM", "JOIN", "ON", "WHERE", "GROUP", "BY",
    "ORDER", "LIMIT", "COUNT", "SUM", "AVG", "MIN", "MAX", "AND", "OR", "DESC", "ASC",
  ]);
  document.querySelectorAll(".sql-block code").forEach((code) => {
    if (code.dataset.highlighted === "true") {
      return;
    }
    const text = code.textContent || "";
    const parts = text.split(/(--[^\n]*|'[^']*'|\b[A-Z_]+\b|\b\d+(?:\.\d+)?\b)/g);
    code.innerHTML = parts.map((part) => {
      if (!part) {
        return "";
      }
      if (part.startsWith("--")) {
        return `<span class="sql-comment">${escapeHtml(part)}</span>`;
      }
      if (part.startsWith("'")) {
        return `<span class="sql-string">${escapeHtml(part)}</span>`;
      }
      if (/^\d/.test(part)) {
        return `<span class="sql-number">${escapeHtml(part)}</span>`;
      }
      if (keywords.has(part)) {
        return `<span class="sql-keyword">${escapeHtml(part)}</span>`;
      }
      return escapeHtml(part);
    }).join("");
    code.dataset.highlighted = "true";
  });
}

function initialiseQueryGraphs() {
  document.querySelectorAll(".query-graph[data-graph]").forEach((target) => {
    if (target.dataset.rendered === "true") {
      return;
    }
    let graph = null;
    try {
      graph = JSON.parse(target.dataset.graph || "{}");
    } catch {
      target.textContent = "Could not render query graph.";
      return;
    }
    const nodes = graph.nodes || [];
    const edges = graph.edges || [];
    if (!nodes.length) {
      target.textContent = "No graph nodes.";
      return;
    }
    const byId = new Map(nodes.map((node) => [node.id, node]));
    const incoming = new Map(nodes.map((node) => [node.id, 0]));
    const outgoing = new Map(nodes.map((node) => [node.id, []]));
    edges.forEach((edge) => {
      if (!byId.has(edge.from) || !byId.has(edge.to)) {
        return;
      }
      incoming.set(edge.to, (incoming.get(edge.to) || 0) + 1);
      outgoing.get(edge.from).push(edge.to);
    });
    const levels = new Map();
    const queue = nodes.filter((node) => (incoming.get(node.id) || 0) === 0).map((node) => node.id);
    queue.forEach((id) => levels.set(id, 0));
    while (queue.length) {
      const id = queue.shift();
      const level = levels.get(id) || 0;
      outgoing.get(id).forEach((nextId) => {
        const nextLevel = Math.max(levels.get(nextId) || 0, level + 1);
        levels.set(nextId, nextLevel);
        queue.push(nextId);
      });
    }
    nodes.forEach((node) => {
      if (!levels.has(node.id)) {
        levels.set(node.id, 0);
      }
    });
    const grouped = new Map();
    nodes.forEach((node) => {
      const level = levels.get(node.id);
      if (!grouped.has(level)) {
        grouped.set(level, []);
      }
      grouped.get(level).push(node);
    });
    const nodeWidth = 190;
    const nodeHeight = 76;
    const gapX = 70;
    const gapY = 34;
    const positions = new Map();
    [...grouped.entries()].forEach(([level, group]) => {
      group.forEach((node, index) => {
        positions.set(node.id, {
          x: 18 + level * (nodeWidth + gapX),
          y: 18 + index * (nodeHeight + gapY),
        });
      });
    });
    const maxLevel = Math.max(...Array.from(levels.values()));
    const maxGroup = Math.max(...Array.from(grouped.values()).map((group) => group.length));
    const width = 42 + (maxLevel + 1) * nodeWidth + maxLevel * gapX;
    const height = 42 + Math.max(1, maxGroup) * nodeHeight + Math.max(0, maxGroup - 1) * gapY;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", "100%");
    svg.setAttribute("height", String(Math.max(360, Math.min(height, 720))));
    svg.setAttribute("viewBox", `0 0 ${Math.max(width, 640)} ${Math.max(height, 360)}`);
    svg.classList.add("query-graph-svg");
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    const marker = document.createElementNS("http://www.w3.org/2000/svg", "marker");
    marker.setAttribute("id", `query-graph-arrow-${Math.random().toString(16).slice(2)}`);
    marker.setAttribute("viewBox", "0 0 10 10");
    marker.setAttribute("refX", "9");
    marker.setAttribute("refY", "5");
    marker.setAttribute("markerWidth", "8");
    marker.setAttribute("markerHeight", "8");
    marker.setAttribute("orient", "auto-start-reverse");
    const markerPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
    markerPath.setAttribute("d", "M 0 0 L 10 5 L 0 10 z");
    markerPath.classList.add("query-graph-arrow");
    marker.appendChild(markerPath);
    defs.appendChild(marker);
    svg.appendChild(defs);
    const viewport = document.createElementNS("http://www.w3.org/2000/svg", "g");
    viewport.classList.add("query-graph-viewport");
    svg.appendChild(viewport);
    edges.forEach((edge) => {
      const start = positions.get(edge.from);
      const end = positions.get(edge.to);
      if (!start || !end) {
        return;
      }
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      const x1 = start.x + nodeWidth;
      const y1 = start.y + nodeHeight / 2;
      const x2 = end.x;
      const y2 = end.y + nodeHeight / 2;
      const mid = Math.max(24, (x2 - x1) / 2);
      path.setAttribute("d", `M ${x1} ${y1} C ${x1 + mid} ${y1}, ${x2 - mid} ${y2}, ${x2} ${y2}`);
      path.setAttribute("marker-end", `url(#${marker.id})`);
      path.classList.add("query-graph-link");
      viewport.appendChild(path);
    });
    nodes.forEach((node) => {
      const pos = positions.get(node.id);
      const group = document.createElementNS("http://www.w3.org/2000/svg", "g");
      group.setAttribute("transform", `translate(${pos.x}, ${pos.y})`);
      group.classList.add("query-graph-svg-node", `query-graph-svg-node-${node.type || "step"}`);
      const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
      title.textContent = `${node.label}\n${node.cte_alias || node.id}\n${node.description || ""}`;
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("width", String(nodeWidth));
      rect.setAttribute("height", String(nodeHeight));
      rect.setAttribute("rx", "8");
      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", "12");
      label.setAttribute("y", "25");
      label.classList.add("query-graph-svg-label");
      label.textContent = node.label || node.id;
      const alias = document.createElementNS("http://www.w3.org/2000/svg", "text");
      alias.setAttribute("x", "12");
      alias.setAttribute("y", "50");
      alias.classList.add("query-graph-svg-alias");
      alias.textContent = node.cte_alias || node.id;
      group.append(title, rect, label, alias);
      viewport.appendChild(group);
    });
    let scale = 1;
    let translateX = 0;
    let translateY = 0;
    let dragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    const applyTransform = () => {
      viewport.setAttribute("transform", `translate(${translateX} ${translateY}) scale(${scale})`);
    };
    applyTransform();
    svg.addEventListener("wheel", (event) => {
      event.preventDefault();
      const delta = event.deltaY < 0 ? 1.1 : 0.9;
      scale = Math.max(0.35, Math.min(3, scale * delta));
      applyTransform();
    });
    svg.addEventListener("pointerdown", (event) => {
      dragging = true;
      dragStartX = event.clientX - translateX;
      dragStartY = event.clientY - translateY;
      svg.setPointerCapture(event.pointerId);
      svg.classList.add("is-dragging");
    });
    svg.addEventListener("pointermove", (event) => {
      if (!dragging) {
        return;
      }
      translateX = event.clientX - dragStartX;
      translateY = event.clientY - dragStartY;
      applyTransform();
    });
    const stopDragging = (event) => {
      if (!dragging) {
        return;
      }
      dragging = false;
      svg.classList.remove("is-dragging");
      if (event && svg.hasPointerCapture(event.pointerId)) {
        svg.releasePointerCapture(event.pointerId);
      }
    };
    svg.addEventListener("pointerup", stopDragging);
    svg.addEventListener("pointerleave", stopDragging);
    target.replaceChildren(svg);
    target.dataset.rendered = "true";
  });
}

function loadModelCatalog() {
  const catalogNode = document.querySelector("#model-catalog");
  if (!catalogNode) {
    return;
  }
  try {
    modelCatalog = JSON.parse(catalogNode.textContent || "{}");
  } catch {
    modelCatalog = {};
  }
}

function renderModelOptions() {
  if (!providerSelect || !modelSelect) {
    return;
  }
  const provider = providerSelect.value;
  const currentModel = modelSelect.dataset.currentModel || "";
  const options = provider === "demo" ? [{ model_id: "demo", label: "Demo", note: "" }] : modelCatalog[provider] || [];
  const currentModelIsUnsupported = unsupportedToolCallingModels.has(currentModel);
  const known = options.some((option) => option.model_id === currentModel);
  const allOptions = known || !currentModel || currentModel === "demo" || currentModelIsUnsupported
    ? options
    : [{ model_id: currentModel, label: `${currentModel} (from .env)`, note: "Custom" }, ...options];
  modelSelect.innerHTML = "";
  allOptions.forEach((option) => {
    const item = document.createElement("option");
    item.value = option.model_id;
    item.textContent = option.note ? `${option.label} - ${option.note}` : option.label;
    if (option.model_id === currentModel) {
      item.selected = true;
    }
    modelSelect.appendChild(item);
  });
  modelSelect.disabled = provider === "demo";
}

function updateRuntimeStatus(provider, model) {
  if (!runtimeStatus) {
    return;
  }
  if (provider === "demo") {
    runtimeStatus.innerHTML = '<span class="runtime-dot warn"></span> Demo mode: configure an LLM provider';
    return;
  }
  if (provider === "manual") {
    runtimeStatus.innerHTML = '<span class="runtime-dot ok"></span> Manual mode selected: human-manual <a class="manual-cockpit-inline" href="/dev/manual" target="_blank" rel="noreferrer">Open manual cockpit</a>';
    return;
  }
  const label = provider === "claude" ? "Claude" : provider === "gemini" ? "Gemini" : provider === "groq" ? "Groq" : provider;
  runtimeStatus.innerHTML = `<span class="runtime-dot ok"></span> ${label} selected: ${model}`;
}

function usageSuffix(result) {
  if (!result.usage) {
    return result.paid ? " This provider uses paid credits." : "";
  }
  const input = result.usage.input_tokens ?? result.usage.prompt_token_count ?? "?";
  const output = result.usage.output_tokens ?? result.usage.candidates_token_count ?? "?";
  const paid = result.paid ? " Paid credits used." : "";
  return ` Usage: ${input} input tokens, ${output} output tokens.${paid}`;
}

async function postJson(url, payload = {}) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return response.json();
}

async function saveSelectedRuntime() {
  if (!providerSelect || !modelSelect) {
    return null;
  }
  return postJson("/runtime", {
    provider: providerSelect.value,
    model: modelSelect.value,
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = message.value.trim();
  if (!text) {
    statusLine.textContent = "Enter a message first.";
    return;
  }

  statusLine.textContent = "Running agent loop...";
  form.querySelector("button[type='submit']").disabled = true;

  try {
    await saveSelectedRuntime();
    const result = await postJson("/ask", { message: text });
    if (result.running) {
      startPolling();
    } else {
      window.location.reload();
    }
  } catch (error) {
    statusLine.textContent = error.message;
    form.querySelector("button[type='submit']").disabled = false;
  }
});

async function fetchState() {
  const response = await fetch("/state");
  if (!response.ok) {
    throw new Error(`State request failed: ${response.status}`);
  }
  return response.json();
}

function startPolling() {
  clearInterval(pollTimer);
  pollTimer = setInterval(pollState, 750);
  pollState();
}

async function pollState() {
  try {
    const state = await fetchState();
    renderLiveState(state);
    if (!state.running) {
      clearInterval(pollTimer);
      pollTimer = null;
      form.querySelector("button[type='submit']").disabled = false;
      statusLine.textContent = "Run complete. Refreshing notebook...";
      setTimeout(() => window.location.reload(), 600);
    }
  } catch (error) {
    statusLine.textContent = error.message;
    clearInterval(pollTimer);
    pollTimer = null;
    form.querySelector("button[type='submit']").disabled = false;
  }
}

function renderLiveState(state) {
  lastBlockCount = state.block_count || lastBlockCount;
  const prefix = state.running ? "Running" : "Idle";
  liveStatus.textContent = `${prefix}. ${state.latest_status || "Waiting for activity."}`;
  statusLine.textContent = state.running ? "Agent loop running..." : "Agent loop idle.";

  const events = state.events || [];
  const recentEvents = events.slice(-LIVE_EVENT_LIMIT);
  const olderEvents = events.slice(0, Math.max(0, events.length - LIVE_EVENT_LIMIT));
  const recentStart = Math.max(1, events.length - recentEvents.length + 1);

  renderEventList(liveEvents, recentEvents, recentStart);

  if (olderLiveEventsWrap && olderLiveEvents && olderLiveEventsSummary) {
    olderLiveEventsWrap.hidden = olderEvents.length === 0;
    olderLiveEventsSummary.textContent = `Show older activity (${olderEvents.length})`;
    renderEventList(olderLiveEvents, olderEvents, 1);
  }
  renderAuditEvents(state.audit_events || []);
}

function renderEventList(target, events, startNumber) {
  target.innerHTML = "";
  target.start = startNumber;
  events.forEach((event) => {
    const item = document.createElement("li");
    item.className = `live-event live-event-${event.kind || "status"}`;
    item.textContent = event.message;
    target.appendChild(item);
  });
}

function initialiseAuditEventKeys() {
  if (!auditEvents) {
    return;
  }
  auditEvents.querySelectorAll(".event-entry").forEach((entry) => {
    if (entry.dataset.eventKey) {
      renderedAuditEventKeys.add(entry.dataset.eventKey);
    }
  });
}

function renderAuditEvents(events) {
  if (!auditEvents) {
    return;
  }
  events.forEach((event) => {
    const key = `${event.created_at}-${event.event_type}`;
    if (renderedAuditEventKeys.has(key)) {
      return;
    }
    renderedAuditEventKeys.add(key);
    const detail = document.createElement("details");
    detail.className = "event-entry";
    detail.dataset.eventKey = key;
    const summary = document.createElement("summary");
    summary.textContent = `${event.time || event.created_at} - ${event.event_type}`;
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(event.payload || {}, null, 2);
    detail.append(summary, pre);
    auditEvents.appendChild(detail);
  });
}

window.addEventListener("load", async () => {
  try {
    const state = await fetchState();
    renderLiveState(state);
    if (state.running) {
      form.querySelector("button[type='submit']").disabled = true;
      startPolling();
    }
  } finally {
    return;
  }
});

resetButton.addEventListener("click", async () => {
  statusLine.textContent = "Resetting session...";
  await postJson("/reset");
  window.location.reload();
});

stopButton.addEventListener("click", async () => {
  statusLine.textContent = "Stopping loop...";
  await postJson("/stop");
  window.location.reload();
});

document.querySelectorAll(".prompt-button").forEach((button) => {
  button.addEventListener("click", () => {
    message.value = button.dataset.prompt || "";
    message.focus();
  });
});

if (expandAudit) {
  expandAudit.addEventListener("click", () => {
    document.querySelectorAll(".audit-log details").forEach((detail) => {
      detail.open = true;
    });
  });
}

if (collapseAudit) {
  collapseAudit.addEventListener("click", () => {
    document.querySelectorAll(".audit-log details").forEach((detail, index) => {
      detail.open = index === 0;
    });
  });
}

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_KEY, nextTheme);
    applyTheme(nextTheme);
  });
}

loadModelCatalog();
renderModelOptions();
initialiseExpandableTables();
initialiseAuditEventKeys();
highlightSqlBlocks();
initialiseQueryGraphs();

if (providerSelect) {
  providerSelect.addEventListener("change", () => {
    if (modelSelect) {
      const firstOption = (modelCatalog[providerSelect.value] || [])[0];
      modelSelect.dataset.currentModel = firstOption ? firstOption.model_id : "demo";
    }
    renderModelOptions();
  });
}

if (saveRuntime) {
  saveRuntime.addEventListener("click", async () => {
    runtimeTestResult.textContent = "Saving model selection...";
    const result = await saveSelectedRuntime();
    modelSelect.dataset.currentModel = result.model;
    updateRuntimeStatus(result.provider, result.model);
    runtimeTestResult.textContent = `Using ${result.provider}: ${result.model}`;
    if (result.provider === "manual") {
      window.open("/dev/manual", "_blank", "noopener,noreferrer");
    }
  });
}

if (testRuntime) {
  testRuntime.addEventListener("click", async () => {
    runtimeTestResult.textContent = "Testing connection...";
    try {
      const result = await postJson("/runtime/test", {
        provider: providerSelect.value,
        model: modelSelect.value,
      });
      runtimeTestResult.textContent = result.ok
        ? `Connection ok: ${result.provider} ${result.model}.${usageSuffix(result)}`
        : `Connection failed: ${result.error}`;
      if (result.ok) {
        const saved = await saveSelectedRuntime();
        modelSelect.dataset.currentModel = saved.model;
        updateRuntimeStatus(saved.provider, saved.model);
        runtimeTestResult.textContent = `Connection ok and selected: ${saved.provider} ${saved.model}.${usageSuffix(result)}`;
        if (saved.provider === "manual") {
          window.open("/dev/manual", "_blank", "noopener,noreferrer");
        }
      }
    } catch (error) {
      runtimeTestResult.textContent = error.message;
    }
  });
}

if (toggleEvidencePane && workspace) {
  toggleEvidencePane.addEventListener("click", () => {
    const collapsed = workspace.classList.toggle("evidence-collapsed");
    toggleEvidencePane.textContent = collapsed ? "Expand" : "Collapse";
  });
}

if (paneDivider && workspace) {
  let dragging = false;

  paneDivider.addEventListener("pointerdown", (event) => {
    if (workspace.classList.contains("evidence-collapsed")) {
      return;
    }
    dragging = true;
    paneDivider.setPointerCapture(event.pointerId);
    document.body.classList.add("pane-resizing");
  });

  paneDivider.addEventListener("pointermove", (event) => {
    if (!dragging) {
      return;
    }
    const rect = workspace.getBoundingClientRect();
    const rawWidth = event.clientX - rect.left;
    const minWidth = 280;
    const maxWidth = Math.max(minWidth, rect.width * 0.65);
    const nextWidth = Math.min(Math.max(rawWidth, minWidth), maxWidth);
    workspace.style.setProperty("--evidence-pane-width", `${nextWidth}px`);
  });

  function stopDragging(event) {
    if (!dragging) {
      return;
    }
    dragging = false;
    if (event?.pointerId !== undefined) {
      paneDivider.releasePointerCapture(event.pointerId);
    }
    document.body.classList.remove("pane-resizing");
  }

  paneDivider.addEventListener("pointerup", stopDragging);
  paneDivider.addEventListener("pointercancel", stopDragging);
}
