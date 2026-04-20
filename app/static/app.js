const form = document.querySelector("#ask-form");
const message = document.querySelector("#message");
const statusLine = document.querySelector("#status-line");
const resetButton = document.querySelector("#reset-button");
const stopButton = document.querySelector("#stop-button");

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
    await postJson("/ask", { message: text });
    window.location.reload();
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    form.querySelector("button[type='submit']").disabled = false;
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
