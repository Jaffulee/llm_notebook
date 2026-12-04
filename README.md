# LLM Notebook - Audited Tool-Agent Framework v1

LLM Notebook is a local-first framework for building audited, notebook-style tool-agent applications.

The framework is not the wiki demo or the documentation explorer demo. Those are example tool suites that prove the same reusable template:

```text
user request
-> structured model action
-> registered tool call
-> immutable evidence block
-> model response block
-> inspectable audit log
```

The goal is to make tool-enabled LLM systems easier to audit. Tool outputs are rendered as evidence. Model-authored text is rendered separately as response. Each tool can decide what is visible to the user, what is visible to the model, what is stored as raw audit output, and what metadata is attached.

See [design_doc.md](design_doc.md) for the framework design. Example-specific designs live with their suites:
[wiki](examples/wiki/design.md), [MCP docs explorer](examples/mcp_docs_explorer/design.md),
[SQL database explorer](examples/database_explorer/design.md),
[search evidence explorer](examples/search_evidence_explorer/design.md), and
[data visualizer](examples/data_visualizer/design.md).

The wiki demo uses local test fixtures with [source attribution and licensing](examples/wiki/fixtures/ATTRIBUTION.md).

## What This Repo Contains

This repo contains:

- the reusable audited-agent framework
- a FastAPI/Jinja notebook UI
- Groq and Gemini LLM adapters
- a deterministic fallback adapter for local demos
- a manual LLM adapter and cockpit for human/code-driven end-to-end testing
- example tool suites showing how to plug different tools into the same framework

Current example suites:

- **Wiki Search Evidence Explorer**: hard-coded Wikipedia page search, candidate span ranking, and minimal quote evidence from local differential-geometry fixtures.
- **MCP Documentation Explorer**: local document search, candidate span ranking, context reads, and minimal quote evidence adapted from a documentation explorer project.
- **SQL Database Explorer**: generated local DuckDB data, node-based query-building tools including query-node self-joins, real user-visible results, stored result-row expansion, and capped model-visible result rows for the model.

Future suites, such as data visualization, should follow the same `ToolSuite` pattern.

## Development Principle: Manual-Testable Everything

Every framework addition and every example suite should be manually testable end to end without paid LLM calls.

That means new tools, suites, controller behavior, and UI flows should support:

- code-driven simulation with `ManualAdapter` and `ManualDecisionStore`, so Codex, Claude Code, or a developer can act as both the user and the LLM;
- CLI-runnable or pytest-runnable manual flows that submit a user message, inspect the exact model-visible request, choose framework actions, execute tools, and verify the final evidence and response blocks;
- the manual cockpit at `/dev/manual`, where a human can inspect exactly what the model sees and submit framework actions;
- normal audit logging, evidence blocks, and response rendering through the same controller path used by real LLM providers.

Manual mode must not expose hidden raw tool data. It should show the same model-visible request content a provider would receive, plus UI helpers derived from that content.

For new work, this is a design constraint rather than an optional convenience: if a feature cannot be driven by a human or coding agent without external LLM credentials, it is not yet easy enough to debug, audit, or regression-test.

## Quick Start

From the repository root, create and activate a virtual environment, then install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Run the wiki search evidence example:

```powershell
uvicorn app.wiki:app --reload
```

Run the documentation explorer example:

```powershell
uvicorn app.mcp_docs_explorer:app --reload
```

Run the SQL database explorer example:

```powershell
python -m examples.database_explorer.cli generate-db
uvicorn app.database_explorer:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

If you use an external dotenv file, set it before starting the app:

```powershell
$env:LLM_NOTEBOOK_ENV_FILE="path\to\.env"
uvicorn app.wiki:app --reload
```

## Project Structure

```text
app/
  factory.py                 # Creates a UI app from any ToolSuite
  wiki.py                    # Wiki-only example UI entry point
  mcp_docs_explorer.py       # Docs-only example UI entry point
  database_explorer.py       # Database-only example UI entry point
  main.py                    # Combined development UI entry point
  templates/
    index.html               # Notebook UI
    manual.html              # Manual LLM cockpit
  static/
    app.js
    manual.js
    styles.css

audited_agent/
  actions.py                 # Structured action schemas and action parsing
  blocks.py                  # Notebook block schemas
  config.py                  # Environment-backed settings
  controller.py              # Audited action loop
  session.py                 # In-memory session and event log
  tool_suite.py              # Plug-and-play ToolSuite descriptor
  visibility.py              # ToolResult visibility partitions
  llm_adapters/
    base.py
    catalog.py                  # Provider/model options shown in the UI
    gemini_adapter.py
    groq_adapter.py
    manual_adapter.py           # Human/code-driven LLM adapter for testing
    scripted_adapter.py
  tools/
    base.py                  # Tool and ToolMetadata contracts
    registry.py

examples/
  wiki/
    suite.py                 # Wiki ToolSuite
    design.md                # Wiki-specific design notes
    tools.py
    fixtures/
      pages/                 # Local Wikipedia page fixtures
  mcp_docs_explorer/
    suite.py                 # Documentation ToolSuite
    design.md                # Docs-specific design notes
    tools.py
    docs/
    docs_core/
  database_explorer/
    suite.py                 # SQL Database ToolSuite
    design.md                # Database-specific design notes
    tools.py
    cli.py                   # Human CLI for the same tool implementation
    db_core/
    metadata/
    data/                    # Generated DB files ignored by Git
  combined/
    suite.py                 # Development-only combined suite

tests/
test_script.md               # Manual-adapter chat-flow examples and expected outcomes

.env.example
requirements.txt
requirements-versionless.txt
design_doc.md
README.md
```

## Requirements

Recommended:

- Python 3.11+
- Groq Cloud API key, Gemini API key, or Anthropic API key for real model-backed runs

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

The checked-in `requirements.txt` pins the current environment. `requirements-versionless.txt` contains the short unpinned package list.

## Environment Setup

You can either use a repo-local `.env` file or point the app at an external dotenv file.

### Option 1: Repo-Local `.env`

Create `.env` in the repo root:

```text
LLM_PROVIDER=groq

GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile

GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash

ANTHROPIC_API_KEY=...
CLAUDE_MODEL=claude-sonnet-4-6
CLAUDE_MAX_TOKENS=2048

APP_HOST=127.0.0.1
APP_PORT=8000

MAX_MODEL_TURNS=10
MAX_TOOL_CALLS=5
MAX_TOOL_RETRIES=2
MAX_CONSECUTIVE_THINKS=2
PROVIDER_MAX_RETRIES=2
PROVIDER_RETRY_DELAY_SECONDS=2.0

DOCS_MODEL_CHAR_LIMIT=500
DOCS_DISPLAY_CHAR_LIMIT=800
```

`.env` is ignored by Git. Use [.env.example](.env.example) as the committed template.

### Option 2: External `.env`

To avoid storing secrets in the repo workspace, set `LLM_NOTEBOOK_ENV_FILE` before starting the app:

```powershell
$env:LLM_NOTEBOOK_ENV_FILE="path\to\.env"
uvicorn app.wiki:app --reload
```

The external file should contain:

```text
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile

# Or:
LLM_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash

# Or:
LLM_PROVIDER=claude
ANTHROPIC_API_KEY=...
CLAUDE_MODEL=claude-sonnet-4-6
```

Do not put real API keys in committed files.

## Provider And Model Choice

The UI header includes provider and model dropdowns plus a **Test connection** button. The initial selection is loaded from the active environment:

- `LLM_PROVIDER=groq|gemini|claude|demo`
- `GROQ_MODEL=...`
- `GEMINI_MODEL=...`
- `CLAUDE_MODEL=...`

If `LLM_PROVIDER` is not set, the app prefers Claude when `ANTHROPIC_API_KEY` and `CLAUDE_MODEL` are present, then Gemini when `GEMINI_API_KEY` and `GEMINI_MODEL` are present, then Groq when `GROQ_API_KEY` is present; otherwise it uses the deterministic demo adapter.

The recommended Groq default model is:

```text
llama-3.3-70b-versatile
```

The recommended Gemini default for the current adapter is:

```text
gemini-2.5-flash
```

The recommended Claude default is:

```text
claude-sonnet-4-6
```

Claude models are paid and use Anthropic credits. The dropdown labels explicitly include `PAID: uses Anthropic credits` plus the input/output MTok price from the model notes used during implementation. Test Connection also reports token usage returned by Anthropic.

The Gemini dropdown includes text-oriented free-tier model IDs from the pricing guide used during development where the model is a reasonable candidate for the synchronous `generateContent` adapter. Live API, audio, video, TTS, deprecated, and known-missing preview aliases are intentionally excluded from the v1 dropdown. The **Test connection** button uses the same function-calling path as the audited agent loop, so it is the source of truth for whether the selected model works with this v1 adapter.

If the UI header shows another model, that value is coming from the active environment configuration or an in-process UI selection. Check either:

- the repo-local `.env`
- the file referenced by `LLM_NOTEBOOK_ENV_FILE`
- shell environment variables

and update the relevant model variable:

```text
GROQ_MODEL=llama-3.3-70b-versatile
GEMINI_MODEL=gemini-2.5-flash
CLAUDE_MODEL=claude-sonnet-4-6
```

If the selected provider key is missing, the UI still runs using the deterministic scripted adapter. That mode is only for local framework testing.

Provider requests with retryable transient failures, such as HTTP 429 or 503 from Gemini, are retried before the audited loop fails. Tune this with:

```text
PROVIDER_MAX_RETRIES=2
PROVIDER_RETRY_DELAY_SECONDS=2.0
```

Non-retryable provider failures, such as an unsupported model ID, fail immediately and are recorded as provider errors rather than model action-format errors.

The controller also blocks repeated `think` loops. `MAX_CONSECUTIVE_THINKS` controls how many progress-only model turns are allowed before the next repeated `think` is rejected and the model is pushed toward a tool call, response, or clarification.

## Test Provider Connections

The easiest path is the UI **Test connection** button. It makes a minimal provider call using the selected provider and model.

### Groq

After activating the virtual environment and configuring the environment, run:

```powershell
python -c "from dotenv import load_dotenv; import os; from groq import Groq; load_dotenv(os.getenv('LLM_NOTEBOOK_ENV_FILE') or '.env'); client = Groq(api_key=os.environ['GROQ_API_KEY']); model = os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile'); r = client.chat.completions.create(model=model, messages=[{'role':'user','content':'Reply with: Groq connection OK'}], temperature=0); print(r.choices[0].message.content)"
```

Expected output:

```text
Groq connection OK
```

### Gemini

After activating the virtual environment and configuring the environment, run:

```powershell
python -c "from dotenv import load_dotenv; import os, httpx; load_dotenv(os.getenv('LLM_NOTEBOOK_ENV_FILE') or '.env'); key=os.environ['GEMINI_API_KEY']; model=os.getenv('GEMINI_MODEL', 'gemini-2.5-flash'); url=f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}'; r=httpx.post(url, json={'contents':[{'role':'user','parts':[{'text':'Reply with: Gemini connection OK'}]}]}, timeout=30); r.raise_for_status(); print(r.json()['candidates'][0]['content']['parts'][0]['text'])"
```

Expected output:

```text
Gemini connection OK
```

### Claude

Claude support uses the existing `httpx` dependency and the Anthropic Messages API directly. No `anthropic` Python package is required for the current implementation.

The UI **Test connection** button is preferred because it exercises tool use and shows returned token usage. Claude requests are paid API calls.

## Run an Example UI

Each example is a separate `ToolSuite` running through the same audited framework.

The shortest commands are listed in the Quick Start near the top of this README. The equivalent explicit commands are:

Run the wiki search evidence example:

```powershell
.\.venv\Scripts\activate
$env:LLM_NOTEBOOK_ENV_FILE="path\to\.env"
uvicorn app.wiki:app --reload
```

Run the documentation explorer example:

```powershell
.\.venv\Scripts\activate
$env:LLM_NOTEBOOK_ENV_FILE="path\to\.env"
uvicorn app.mcp_docs_explorer:app --reload
```

Run the SQL database explorer example:

```powershell
.\.venv\Scripts\activate
$env:LLM_NOTEBOOK_ENV_FILE="path\to\.env"
python -m examples.database_explorer.cli generate-db
uvicorn app.database_explorer:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

There is also a combined development view:

```powershell
uvicorn app.main:app --reload
```

Use the separate example entry points for normal testing. The combined app loads multiple tool suites at once and is mainly for framework development.

## Example Tool Suites

### Wiki Search Evidence Explorer

Entry point:

```powershell
uvicorn app.wiki:app --reload
```

Tools:

- `wiki_search_pages`: searches local hard-coded differential-geometry Wikipedia page fixtures.
- `wiki_fetch_page`: loads one local page fixture and exposes normalized text metadata.
- `wiki_find_relevant_spans`: finds candidate answer spans.
- `wiki_quote_span`: returns a minimized quote span for final evidence.
- `wiki_quote_search`: searches pages and returns one or more minimized quote spans for final evidence.
- `wiki_char_span`: returns a known character range from a page, useful for reading through larger document sections before selecting final quote evidence.

Typical wiki workflows:

- Quick one-quote answer: call `wiki_quote_search` with a string query, then `respond` with that evidence ID.
- Multiple quote answer: call `wiki_quote_search` with an array of query strings, or call it repeatedly with targeted strings.
- Search-first answer: call `wiki_search_pages`, use the returned `candidate_spans` offsets to choose a page, optionally call `wiki_fetch_page` or `wiki_char_span` for broader context, then call `wiki_quote_span` with the chosen offsets.
- Read-through workflow: call `wiki_list_pages`, then `wiki_char_span` over a page range such as characters `0` to `1200`, then quote the smallest supporting sentence with `wiki_quote_span` or `wiki_quote_search`.

Use `wiki_search_pages` like a search engine: short keyword queries such as `geodesic examples applications` usually work better than pasted paragraphs. Use the returned page IDs and character offsets to read or quote more precisely.

Example prompts:

```text
What does differential geometry study? Give me a minimal quote.
```

```text
What does curvature of a connection measure?
```

### MCP Documentation Explorer

Entry point:

```powershell
uvicorn app.mcp_docs_explorer:app --reload
```

Tools:

- `docs_list`: lists available documents.
- `docs_search`: searches filenames and document text, returning ranked documents with candidate spans.
- `docs_read`: reads one allowed document, but only sends a capped prefix back to the model.
- `docs_find_relevant_spans`: ranks likely answer spans in one document.
- `docs_read_context`: reads broader surrounding context around known offsets.
- `docs_quote_span`: returns a minimized final-evidence quote from known offsets.
- `docs_quote_search`: searches documents and returns one or more minimized quote evidence blocks.
- `docs_char_span`: manually pages through text between character offsets from an allowed document.

Example prompts:

```text
List the docs and summarise design-spec.md in 3 bullets.
```

```text
Can you read my design document and tell me the main important parts of it?
```

```text
Find the minimal quote that explains the project goal.
```

### SQL Database Explorer

Entry point:

```powershell
uvicorn app.database_explorer:app --reload
```

Generate the local DuckDB file:

```powershell
python -m examples.database_explorer.cli generate-db
```

Human CLI examples:

```powershell
python -m examples.database_explorer.cli schema
python -m examples.database_explorer.cli describe-table orders
python -m examples.database_explorer.cli demo-highest-revenue-segment
```

Tools:

- `db_schema`: returns model-safe schema, row counts, relationships, and data dictionary summaries.
- `db_describe_table`: describes one table without exposing raw rows.
- `db_start_query`: creates a reusable query plan.
- `db_select`: selects columns.
- `db_filter`: adds validated filters.
- `db_aggregate`: adds group-by and aggregate steps.
- `db_pivot`: creates a pivot-style grouped aggregation.
- `db_sort`: sorts by selected columns or aggregate aliases.
- `db_limit`: applies a safe row limit.
- `db_preview_sql`: renders generated SQL without execution. This is still available for audit, but query-plan tools also include SQL previews directly so a model can continue without an extra preview step.
- `db_run_query`: executes validated SQL against the real database for the user, then runs the same SQL against model-safe fake tables so the model can inspect a capped obfuscated preview without seeing raw real rows.
- `db_search_results`: searches saved result metadata.

Example prompts:

```text
Which customer segment had the highest revenue last quarter?
```

```text
Show the generated SQL for revenue by region.
```

The database file is generated locally under `examples/database_explorer/data/` and is ignored by Git. The generator script and metadata are committed.

The evidence panel shows the real **Query Result** by default. The inspectable details include **Model Saw**, a fake or placeholder preview used only for checking query shape, row counts, schema, and answer logic.

## Add a New Tool Suite

To add a new plug-and-play framework example, such as a data visualization suite or database explorer:

1. Create `examples/<suite_name>/tools.py`.
2. Implement tools using the shared `Tool` interface from `audited_agent.tools.base`.
3. Return `ToolResult` objects with suite-specific:
   - `displayed_text`
   - `user_visible`
   - `model_visible`
   - `raw_output`
   - `metadata`
4. Create `examples/<suite_name>/suite.py` returning a `ToolSuite`.
5. Create `app/<suite_name>.py`:

```python
from app.factory import create_app
from examples.<suite_name>.suite import build_suite


app = create_app(build_suite())
```

This keeps toolsets isolated while reusing the controller, block model, visibility contract, session log, and notebook UI.

Every new suite should also include a manual-driver path:

- add or update a `ManualAdapter` test that runs the suite through the real `AgentController`;
- document at least one human-readable flow in `test_script.md`;
- make sure the flow can be run from the command line without external provider keys;
- keep any manual UI helpers derived from the model-visible request, not hidden audit-only state.

## Tool Contract

Each tool exposes `ToolMetadata` and implements:

```python
def run(self, arguments: dict[str, Any]) -> ToolResult:
    ...
```

Each `ToolResult` may contain:

- `displayed_text`: readable top-level evidence text
- `user_visible`: content visible to the user
- `model_visible`: content sent back to the model
- `raw_output`: raw audit data
- `metadata`: suite-specific metadata
- `error`: safe error text if execution failed

The controller routes these partitions into immutable evidence blocks. The controller does not mutate raw tool output.

## Agent Actions

The model is asked to choose one framework action per turn:

```text
think
search_tools
call_tool
flag_tool_output_as_evidence
unflag_tool_output_as_evidence
respond
clarification
```

Example tool call action:

```json
{
  "action": "call_tool",
  "tool_name": "docs_read",
  "arguments": {
    "path": "design-spec.md"
  }
}
```

The parser also tolerates common model shorthand such as:

```json
{
  "action": "docs_list",
  "arguments": {}
}
```

and normalizes it into a `call_tool` action.

### Tool Documentation in Model Context

Each model turn includes compact tool cards for currently available tools:

- tool name and group
- short description
- argument schema
- return schema

Full tool documentation is intentionally not injected automatically for every tool. The model should call `search_tools` when it needs more detail:

```json
{"action": "search_tools", "query": ""}
```

An empty `query` returns all currently available full tool docs. A non-empty query can match a tool name, capability, description, schema, or example. The returned documentation includes full descriptions, examples, output examples, workflow requirements, and visibility notes where available.

Developers can tune this per tool. `exposed_to_model=False` hides a tool from the model entirely; `auto_context=False` keeps the tool out of the automatic compact list while still allowing it to appear through `search_tools` when available.

With Groq, the adapter uses native chat-completion tool calls for these framework actions. The domain tools are still executed by the audited controller, not directly by the provider. This keeps the framework provider-adaptable while allowing Groq to return structured tool-call arguments and assistant exposition when available.

## Evidence Inspection Layers

The UI has three evidence inspection levels:

1. **Inline evidence**: readable tool output, formal citation, tool name, group, and visibility labels.
2. **Inspect evidence**: readable tool metadata, evidence ID, citation, visibility note, and tool arguments.
3. **Raw Audit JSON**: `user_visible`, `model_visible`, `raw_output`, and evidence metadata.

The page also includes a **Full Audit Log** section with controller events:

- full model request messages, including system prompt and context window
- parsed model actions
- raw model output when available
- action-format errors
- provider errors
- tool-call records

For the documentation example, `DOCS_MODEL_CHAR_LIMIT` controls how much document text `docs_read` and large `docs_char_span` calls can return. Full document text is not returned by these tools in one call; the model must request additional character spans when it needs more context.

`DOCS_DISPLAY_CHAR_LIMIT` separately controls the top-level UI preview for documentation evidence. It does not change raw audit output.

## Live Run Status

The browser starts an agent run through `/ask` and polls `/state` while the loop is active.

The live status panel shows short updates such as:

- requesting a model action
- model action received
- thinking summary
- reading tool metadata
- calling a tool
- one-line truncated tool output
- clarification requested
- response complete
- turn or tool-call budget reached

This makes long or ambiguous requests easier to inspect while they are still running. The current implementation cannot interrupt a provider request that is already in flight; pressing stop is observed by the controller at the next loop boundary.

Common reasons a run may take a while or stop:

- the model spends turns on `think` or `search_tools`
- the model asks for clarification instead of reading more documents
- the request needs more tool calls than `MAX_TOOL_CALLS`
- the request needs more model turns than `MAX_MODEL_TURNS`
- Groq returns output that needs action-shape recovery
- the provider request itself is slow or fails

## Fallback Behavior

If Groq repeatedly fails to return valid action JSON for the initial wiki citation demo, the controller may use the deterministic wiki fixture fallback.

Fallback use is deliberately signposted with:

- a warning status block
- `fallback: true` metadata
- a response banner in the UI
- response text prefixed with `Fallback result from the local wiki fixture`

Fallback behavior is intended for demo resilience, not for production-quality evidence generation.

## Run Tests

Run code-driven manual adapter flows when changing a suite or tool contract:

```powershell
pytest tests/test_manual_adapter.py -q
```

The manual adapter drives the real controller loop without provider calls. It is the preferred check that an AI coding agent or developer can simulate a complete conversation as both user and LLM.

Run only the example suite you are changing when the framework/controller contract has not changed:

```powershell
pytest -m wiki
pytest -m docs
pytest -m database
```

Useful targeted paths:

```powershell
pytest tests/test_wiki_tools.py
pytest tests/database_explorer/test_database_explorer.py
```

Run shared framework and UI tests when changing the controller, action parsing, session behavior, or app rendering:

```powershell
pytest -m controller
pytest -m app
```

Run the full suite before merging broad framework changes:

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

Keep that contract stable before adding visualization, persistence, streaming, or full external MCP integration.
