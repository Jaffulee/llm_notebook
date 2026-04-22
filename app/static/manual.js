const manualStatus = document.querySelector("#manual-status");
const manualRequest = document.querySelector("#manual-request");
const manualRefresh = document.querySelector("#manual-refresh");
const manualActionJson = document.querySelector("#manual-action-json");
const manualSubmit = document.querySelector("#manual-submit");
const manualSubmitResult = document.querySelector("#manual-submit-result");
const manualToolSelect = document.querySelector("#manual-tool-select");
const manualToolHelp = document.querySelector("#manual-tool-help");
const manualEvidenceSelect = document.querySelector("#manual-evidence-select");

let currentRequest = null;
let currentHelpers = {};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function prettyJson(value) {
  return JSON.stringify(value, null, 2);
}

async function fetchManualState() {
  const response = await fetch("/dev/manual/state");
  if (!response.ok) {
    throw new Error(`Manual state request failed: ${response.status}`);
  }
  return response.json();
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `Request failed: ${response.status}`);
  }
  return data;
}

function renderMessages(messages) {
  return messages.map((message, index) => `
    <details class="manual-message" ${index === messages.length - 1 ? "open" : ""}>
      <summary>${escapeHtml(message.role)} message ${index + 1}</summary>
      <pre>${escapeHtml(message.content)}</pre>
    </details>
  `).join("");
}

function renderToolOptions(tools) {
  manualToolSelect.innerHTML = '<option value="">Select a tool...</option>';
  tools.forEach((tool) => {
    const option = document.createElement("option");
    option.value = tool.name;
    option.textContent = `${tool.name} - ${tool.short_description || ""}`;
    option.dataset.tool = JSON.stringify(tool);
    manualToolSelect.appendChild(option);
  });
}

function renderEvidenceOptions(evidenceIds) {
  manualEvidenceSelect.innerHTML = "";
  evidenceIds.forEach((evidenceId) => {
    const option = document.createElement("option");
    option.value = evidenceId;
    option.textContent = evidenceId;
    manualEvidenceSelect.appendChild(option);
  });
}

function selectedEvidenceIds() {
  return Array.from(manualEvidenceSelect.selectedOptions).map((option) => option.value);
}

function emptyArgsFromSchema(schema) {
  const args = {};
  const properties = schema?.properties || {};
  Object.entries(properties).forEach(([name, spec]) => {
    if (spec.enum && spec.enum.length) {
      args[name] = spec.enum[0];
    } else if (spec.type === "integer") {
      args[name] = 0;
    } else if (spec.type === "number") {
      args[name] = 0;
    } else if (spec.type === "boolean") {
      args[name] = false;
    } else if (spec.type === "array") {
      args[name] = [];
    } else if (spec.type === "object") {
      args[name] = {};
    } else {
      args[name] = "";
    }
  });
  return args;
}

function setActionTemplate(actionName) {
  const supportIds = selectedEvidenceIds();
  const templates = {
    think: { action: "think", content: "Short progress summary." },
    call_tool: { action: "call_tool", tool_name: "", arguments: {} },
    flag_tool_output_as_evidence: { action: "flag_tool_output_as_evidence", evidence_ids: supportIds },
    respond: {
      action: "respond",
      content: supportIds.length ? `Answer text {{ev:${supportIds[0]}}}.` : "Answer text.",
      support_ids: supportIds,
    },
    clarification: { action: "clarification", content: "Clarifying question." },
    finish: { action: "finish", content: "Final note.", support_ids: supportIds },
  };
  manualActionJson.value = prettyJson(templates[actionName] || templates.respond);
}

function renderState(state) {
  currentRequest = state.pending;
  currentHelpers = state.helpers || {};
  if (!currentRequest) {
    manualStatus.textContent = state.running
      ? "Agent loop is running; waiting for a model request."
      : "No pending manual model request.";
    manualRequest.innerHTML = "";
    renderToolOptions([]);
    renderEvidenceOptions([]);
    return;
  }

  manualStatus.textContent = `Pending request ${currentRequest.request_id}`;
  manualRequest.innerHTML = `
    <dl class="metadata-grid wide">
      <dt>Request ID</dt>
      <dd><code>${escapeHtml(currentRequest.request_id)}</code></dd>
      <dt>Created</dt>
      <dd>${escapeHtml(currentRequest.created_at)}</dd>
      <dt>Model</dt>
      <dd>${escapeHtml(currentRequest.model)}</dd>
    </dl>
    ${renderMessages(currentRequest.messages || [])}
  `;
  renderToolOptions(currentHelpers.available_tool_summaries || []);
  renderEvidenceOptions(currentHelpers.evidence_ids || []);
}

async function refreshState() {
  try {
    const state = await fetchManualState();
    renderState(state);
  } catch (error) {
    manualStatus.textContent = error.message;
  }
}

manualRefresh.addEventListener("click", refreshState);

document.querySelectorAll("[data-action-template]").forEach((button) => {
  button.addEventListener("click", () => setActionTemplate(button.dataset.actionTemplate));
});

manualToolSelect.addEventListener("change", () => {
  const selected = manualToolSelect.selectedOptions[0];
  if (!selected || !selected.dataset.tool) {
    manualToolHelp.innerHTML = "";
    return;
  }
  const tool = JSON.parse(selected.dataset.tool);
  manualToolHelp.innerHTML = `
    <p>${escapeHtml(tool.full_description || tool.short_description || "")}</p>
    ${tool.examples ? `<pre>${escapeHtml(prettyJson(tool.examples))}</pre>` : ""}
  `;
  manualActionJson.value = prettyJson({
    action: "call_tool",
    tool_name: tool.name,
    arguments: emptyArgsFromSchema(tool.args_schema),
  });
});

manualEvidenceSelect.addEventListener("change", () => {
  try {
    const action = JSON.parse(manualActionJson.value || "{}");
    if (Array.isArray(action.support_ids)) {
      action.support_ids = selectedEvidenceIds();
    }
    if (Array.isArray(action.evidence_ids)) {
      action.evidence_ids = selectedEvidenceIds();
    }
    manualActionJson.value = prettyJson(action);
  } catch {
    return;
  }
});

manualSubmit.addEventListener("click", async () => {
  if (!currentRequest) {
    manualSubmitResult.textContent = "No pending manual request.";
    return;
  }
  let action = null;
  try {
    action = JSON.parse(manualActionJson.value);
  } catch (error) {
    manualSubmitResult.textContent = `Invalid JSON: ${error.message}`;
    return;
  }
  manualSubmitResult.textContent = "Submitting action...";
  try {
    const result = await postJson("/dev/manual/submit", {
      request_id: currentRequest.request_id,
      action,
    });
    manualSubmitResult.textContent = `Submitted ${result.action.action}.`;
    setTimeout(refreshState, 200);
  } catch (error) {
    manualSubmitResult.textContent = error.message;
  }
});

setActionTemplate("respond");
refreshState();
setInterval(refreshState, 1000);
