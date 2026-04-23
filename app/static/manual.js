const manualStatus = document.querySelector("#manual-status");
const manualRequest = document.querySelector("#manual-request");
const manualRefresh = document.querySelector("#manual-refresh");
const manualActionJson = document.querySelector("#manual-action-json");
const manualSubmit = document.querySelector("#manual-submit");
const manualSubmitResult = document.querySelector("#manual-submit-result");
const manualToolSelect = document.querySelector("#manual-tool-select");
const manualToolHelp = document.querySelector("#manual-tool-help");
const manualEvidenceSelect = document.querySelector("#manual-evidence-select");
const manualContextSummary = document.querySelector("#manual-context-summary");
const manualActionHelp = document.querySelector("#manual-action-help");
const themeToggle = document.querySelector("#theme-toggle");

let currentRequest = null;
let currentHelpers = {};
let renderedRequestId = null;
const THEME_KEY = "llm-notebook-theme";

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

function renderContextSummary(helpers) {
  const observations = helpers.recent_observations || [];
  const evidenceIds = helpers.evidence_ids || [];
  const budget = helpers.remaining_budget || {};
  const toolContextNote = helpers.context?.tool_context_note || "";
  manualContextSummary.innerHTML = `
    <details class="manual-context" open>
      <summary>Model-visible tool results and evidence</summary>
      <p class="muted">These are parsed from the pending model request. They are not read from hidden audit data.</p>
      ${toolContextNote ? `<p class="muted">${escapeHtml(toolContextNote)}</p>` : ""}
      <dl class="metadata-grid wide">
        <dt>Evidence IDs</dt>
        <dd>${evidenceIds.length ? evidenceIds.map(escapeHtml).join(", ") : "None in current model context"}</dd>
        <dt>Tool calls</dt>
        <dd>${escapeHtml(budget.tool_calls_used ?? "?")} used, ${escapeHtml(budget.tool_calls_remaining ?? "?")} remaining</dd>
        <dt>Model turns</dt>
        <dd>${escapeHtml(budget.model_turns_used ?? "?")} used, ${escapeHtml(budget.model_turns_remaining_including_this_turn ?? "?")} remaining</dd>
      </dl>
      ${observations.map((observation, index) => `
        <details class="manual-observation">
          <summary>${index + 1}. ${escapeHtml(observation.type || "observation")} ${observation.tool_name ? `- ${escapeHtml(observation.tool_name)}` : ""} ${observation.evidence_id ? `(${escapeHtml(observation.evidence_id)})` : ""}</summary>
          <pre>${escapeHtml(prettyJson(observation))}</pre>
        </details>
      `).join("")}
    </details>
  `;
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

function appendMissingInlineMarkers(action, evidenceIds) {
  if (action.action !== "respond" || typeof action.content !== "string") {
    return action;
  }
  const missingMarkers = evidenceIds
    .map((evidenceId) => `{{ev:${evidenceId}}}`)
    .filter((marker) => !action.content.includes(marker));
  if (!missingMarkers.length) {
    return action;
  }
  const spacer = action.content.trim() ? " " : "";
  action.content = `${action.content.trimEnd()}${spacer}${missingMarkers.join(" ")}`;
  return action;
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
    think: { action: "think", content: "Short visible progress note or plan." },
    search_tools: { action: "search_tools", query: "" },
    call_tool: { action: "call_tool", tool_name: "", arguments: {} },
    flag_tool_output_as_evidence: { action: "flag_tool_output_as_evidence", evidence_ids: supportIds },
    unflag_tool_output_as_evidence: { action: "unflag_tool_output_as_evidence", evidence_ids: supportIds },
    respond: {
      action: "respond",
      content: supportIds.length
        ? `Answer text. ${supportIds.map((evidenceId) => `{{ev:${evidenceId}}}`).join(" ")}`
        : "Answer text.",
      support_ids: supportIds,
    },
    clarification: { action: "clarification", content: "Clarifying question." },
  };
  const help = {
    think:
      "Creates a visible progress note and includes it in later model-visible context. Use it for a short plan or request rewrite, not private reasoning.",
    search_tools:
      "Documentation explorer for tools. Empty query returns all currently available full tool docs, including schemas and examples. Search by tool name or capability.",
    call_tool:
      "Runs one registered tool. Select a tool below to prefill the action with its model-visible argument schema.",
    flag_tool_output_as_evidence:
      "Marks selected evidence as final-answer support. After flagging evidence, the next action should normally be respond.",
    unflag_tool_output_as_evidence:
      "Removes selected evidence from the final support set when it was flagged by mistake.",
    respond:
      "Writes the normal final answer and stops the loop. Include support_ids and optional inline markers like {{ev:ev_...}}.",
    clarification:
      "Asks the user a question and stops the current loop until they answer.",
  };
  if (manualActionHelp) {
    manualActionHelp.textContent = help[actionName] || "";
  }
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
    manualContextSummary.innerHTML = "";
    renderToolOptions([]);
    renderEvidenceOptions([]);
    renderedRequestId = null;
    return;
  }

  manualStatus.textContent = `Pending request ${currentRequest.request_id}`;
  if (renderedRequestId === currentRequest.request_id) {
    return;
  }
  renderedRequestId = currentRequest.request_id;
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
  renderContextSummary(currentHelpers);
  renderToolOptions(currentHelpers.available_tool_summaries || []);
  renderEvidenceOptions(currentHelpers.evidence_ids || []);
}

async function refreshState({ force = false } = {}) {
  try {
    if (force) {
      renderedRequestId = null;
    }
    const state = await fetchManualState();
    renderState(state);
  } catch (error) {
    manualStatus.textContent = error.message;
  }
}

manualRefresh.addEventListener("click", () => refreshState({ force: true }));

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
    <p class="muted">For a tool call action, set <code>tool_name</code> to <code>${escapeHtml(tool.name)}</code>.</p>
    ${tool.full_description ? "" : "<p class=\"muted\">This is the compact model-visible tool card. Use search_tools for full documentation and examples.</p>"}
    <details>
      <summary>Model-visible tool metadata in this request</summary>
      <pre>${escapeHtml(prettyJson(tool))}</pre>
    </details>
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
    appendMissingInlineMarkers(action, selectedEvidenceIds());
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

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_KEY, nextTheme);
    applyTheme(nextTheme);
  });
}
