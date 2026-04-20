const form = document.querySelector("#ask-form");
const message = document.querySelector("#message");
const statusLine = document.querySelector("#status-line");
const resetButton = document.querySelector("#reset-button");
const stopButton = document.querySelector("#stop-button");
const liveStatus = document.querySelector("#live-status");
const liveEvents = document.querySelector("#live-events");
const expandAudit = document.querySelector("#expand-audit");
const collapseAudit = document.querySelector("#collapse-audit");

let pollTimer = null;
let lastBlockCount = 0;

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

  liveEvents.innerHTML = "";
  state.events.forEach((event) => {
    const item = document.createElement("li");
    item.textContent = event.message;
    liveEvents.appendChild(item);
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
