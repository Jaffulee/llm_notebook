# LLM Notebook - Audited Tool-Agent Framework v1

Provides a local-first audited, notebook-style tool-agent framework.

Users submit chat-like requests through a web UI. The controller asks an LLM for structured JSON actions, calls registered tools, renders tool outputs as immutable evidence blocks, and renders model-authored text as separate response blocks.

The first v1 vertical slice is a deterministic wiki citation demo backed by a local fixture. If `GROQ_API_KEY` is configured, the app uses Groq for action selection. If no key is configured, the app runs a scripted demo adapter so the UI and evidence flow can still be tested locally.

See `design_doc.md` for the full product and architecture design.

## Project Structure

```text
app/
  factory.py               # creates a UI app from any ToolSuite
  wiki.py                  # wiki-only UI entry point
  mcp_docs_explorer.py     # docs-only UI entry point
  main.py                  # combined development UI entry point
  templates/
    index.html             # notebook UI
  static/
    app.js                 # browser-side JSON requests
    styles.css             # notebook styling

audited_agent/
  actions.py               # strict JSON action schemas
  blocks.py                # notebook block schemas
  config.py                # .env-backed settings
  controller.py            # audited action loop
  session.py               # in-memory session store and event log
  visibility.py            # tool result visibility partitions
  tool_suite.py            # plug-and-play tool suite descriptor
  llm_adapters/
    base.py
    groq_adapter.py        # Groq provider adapter
    scripted_adapter.py    # deterministic local fallback
  tools/
    base.py                # Tool and ToolMetadata contracts
    registry.py            # tool registry and discovery

examples/
  wiki/
    suite.py               # wiki ToolSuite definition
    tools.py               # wiki citation tool
    fixtures/
      world_war_ii_excerpt.txt

legacy/
  llm_notebook.py          # original CLI prototype
  log.json
  notebook.md

tests/
  test_actions.py
  test_app.py
  test_controller.py
  test_wiki_tools.py

.env.example
requirements.txt
requirements-versionless.txt
design_doc.md
README.md
```

## Requirements

Recommended:

- Python 3.11+
- PowerShell on Windows
- Groq Cloud API key for real model-backed runs

The checked-in `requirements.txt` pins the currently installed packages. `requirements-versionless.txt` keeps the short unpinned package list.

Install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Groq Setup

Create a repo-root `.env` file:

```text
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile

APP_HOST=127.0.0.1
APP_PORT=8000

MAX_MODEL_TURNS=10
MAX_TOOL_CALLS=5
MAX_TOOL_RETRIES=2
```

`.env` is ignored by Git. Use `.env.example` as the committed template.

If `GROQ_API_KEY` is missing, the app runs in deterministic demo mode with `ScriptedWikiAdapter`.

The recommended Groq model for v1 is `llama-3.3-70b-versatile`, matching the model used successfully in the related documentation explorer project.

If Groq repeatedly fails to return valid action JSON for the initial wiki citation demo, the controller may use the deterministic wiki fixture fallback. This is deliberately signposted with:

- a warning status block
- `fallback: true` metadata
- a response banner in the UI
- response text prefixed with `Fallback result from the local wiki fixture`

If the header shows a different model, such as `openai/gpt-oss-20b`, that value is coming from the active environment configuration. Check the `.env` file or the file referenced by `LLM_NOTEBOOK_ENV_FILE` and update:

```text
GROQ_MODEL=llama-3.3-70b-versatile
```

### Use an External `.env` File

You can load secrets from a dotenv file outside this repository by setting `LLM_NOTEBOOK_ENV_FILE` before starting the app.

PowerShell example:

```powershell
$env:LLM_NOTEBOOK_ENV_FILE="C:\Users\jeffr\Documents\Jeffrey\JJ\groq\.env"
uvicorn app.main:app --reload
```

The external file should contain:

```text
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```

Do not put `LLM_NOTEBOOK_ENV_FILE` in this repo's `.env` if your goal is to avoid exposing secret configuration paths in the shared workspace. Set it in the shell that launches the app.

## Test the Groq Connection

After activating the virtual environment and creating `.env`, run:

```powershell
python -c "from dotenv import load_dotenv; import os; from groq import Groq; load_dotenv(); client = Groq(api_key=os.environ['GROQ_API_KEY']); model = os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile'); r = client.chat.completions.create(model=model, messages=[{'role':'user','content':'Reply with: Groq connection OK'}], temperature=0); print(r.choices[0].message.content)"
```

Expected output:

```text
Groq connection OK
```

If this fails:

- confirm `.env` exists in the repo root
- confirm `GROQ_API_KEY` is set correctly
- confirm the virtual environment is activated
- confirm `groq` and `python-dotenv` are installed
- confirm `GROQ_MODEL` is available in your Groq account

## Run an Example UI

Each example is a separate tool suite running through the same audited notebook framework.

Run the wiki citation example:

```powershell
.\.venv\Scripts\activate
$env:LLM_NOTEBOOK_ENV_FILE="C:\Users\jeffr\Documents\GitHub\MCP_Documentation_Explorer\.env"
uvicorn app.wiki:app --reload
```

Run the MCP documentation explorer example:

```powershell
.\.venv\Scripts\activate
$env:LLM_NOTEBOOK_ENV_FILE="C:\Users\jeffr\Documents\GitHub\MCP_Documentation_Explorer\.env"
uvicorn app.mcp_docs_explorer:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

There is also a combined development view:

```powershell
uvicorn app.main:app --reload
```

Use the separate entry points when testing an individual example. The combined app loads multiple tool suites at once and is mainly useful for development.

## Run Flow

Open **Terminal 1**:

```powershell
.\.venv\Scripts\activate
uvicorn app.wiki:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

Try:

```text
When did Japan surrender in World War II? Give me the source quote.
```

Each example app will:

- create a user input block
- ask Groq for one structured JSON action at a time, or use the scripted adapter if no key is present
- call only the tools registered for that active example
- render tool outputs as evidence blocks
- render the model response as a response block
- show user-visible and model-visible evidence partitions in the expansion panel

## Add a New Tool Suite

To add another plug-and-play example, such as a data visualization or database explorer:

1. Create `examples/<suite_name>/tools.py`.
2. Implement tools using the shared `Tool` interface.
3. Return `ToolResult` objects with project-specific `user_visible`, `model_visible`, `raw_output`, and `metadata`.
4. Create `examples/<suite_name>/suite.py` returning a `ToolSuite`.
5. Create `app/<suite_name>.py`:

```python
from app.factory import create_app
from examples.<suite_name>.suite import build_suite


app = create_app(build_suite())
```

This keeps toolsets isolated while reusing the same controller, block model, visibility contract, and notebook UI.

## Current Tool

### `wiki_quote_search`

Searches `examples/wiki/fixtures/world_war_ii_excerpt.txt` and returns an exact quote with source metadata.

Arguments:

```json
{
  "query": "When did Japan surrender in World War II?"
}
```

Evidence includes:

- exact quote
- source URL
- character offsets
- formal citation shown inline in the evidence block
- user-visible partition
- model-visible partition
- raw output for audit

The fixture is intentionally local for v1 so the first evidence workflow is deterministic.

### `wiki_char_span`

Returns a character range from the local World War II wiki fixture.

Arguments:

```json
{
  "start_char": 0,
  "end_char": 120
}
```

If `end_char` is omitted or beyond the source length, it is clamped to the end of the source text. The evidence block shows the source and character range directly.

### `docs_list`

Lists files from the local documentation explorer fixture folder:

```text
examples/mcp_docs_explorer/docs/
```

Arguments:

```json
{}
```

### `docs_read`

Reads one allowed document from the documentation explorer fixture folder.

Arguments:

```json
{
  "path": "design-spec.md"
}
```

Only filenames returned by `docs_list` are accepted. This prevents path traversal and keeps the example scoped to the fixture corpus.

### `docs_char_span`

Returns a character range from one allowed documentation file.

Arguments:

```json
{
  "path": "design-spec.md",
  "start_char": 0,
  "end_char": 300
}
```

If `end_char` is omitted or beyond the document length, it is clamped to the end of the document. The evidence block shows the document filename and character range directly.

Example docs prompt:

```text
List the docs and summarise design-spec.md in 3 bullets.
```

Example comparison prompt:

```text
I have a design document outlining a project I wish to work on. Additionally, I have employee profile documents. Please find me the most suitable employee to work on the project, and give a quick summary what the project is and why this employee is suitable.
```

If Groq is connected, the model should choose the docs tools through the same audited action loop. If no Groq key is available, the scripted demo adapter can exercise the docs flow for employee/design-doc prompts.

## Agent Actions

The model must emit exactly one JSON action per turn:

```text
think
search_tools
call_tool
flag_tool_output_as_evidence
respond
clarification
finish
```

Example `call_tool` action:

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "arguments": {
    "query": "When did Japan surrender in World War II?"
  }
}
```

Example `respond` action:

```json
{
  "action": "respond",
  "content": "Japan announced its unconditional surrender on 15 August 1945 and signed the surrender document on 2 September 1945.",
  "support_ids": ["ev_..."]
}
```

## Visibility Contract

Tools return a `ToolResult` with:

- `displayed_text`
- `user_visible`
- `model_visible`
- `raw_output`
- `metadata`
- optional `error`

The controller routes these partitions into an immutable `EvidenceBlock`.

The model receives only `model_visible` content in later turns. The UI can show `user_visible` and `raw_output` for audit.

## Evidence Inspection Layers

The UI uses three inspection levels:

1. **Inline evidence**: readable tool output, formal citation, tool name, group, and visibility labels.
2. **Inspect evidence**: readable tool metadata, evidence ID, citation, visibility note, and tool arguments.
3. **Raw Audit JSON**: `user_visible`, `model_visible`, `raw_output`, and evidence metadata.

The page also includes a **Full Audit Log** section containing controller events such as:

- full model request messages, including system prompt and context window
- parsed model actions
- raw model output when available
- model action-format errors
- provider errors
- tool-call records

## Run Tests

```powershell
.\.venv\Scripts\activate
pytest
```

Run linting:

```powershell
ruff check .
```

## Tearing Down

Terminate the FastAPI server with:

```text
Ctrl+C
```

## Development Notes

The highest-risk contract is:

```text
tool result
-> visibility partitions
-> evidence block
-> model-visible context
-> rendered notebook cell
-> session event log
```

Keep that contract stable before adding visualization, database tools, persistence, streaming, or MCP integration.
  mcp_docs_explorer/
    suite.py               # docs ToolSuite definition
    tools.py               # docs explorer tools
