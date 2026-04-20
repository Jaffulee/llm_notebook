# LLM Notebook - Audited Tool-Agent Framework v1

Provides a local-first prototype for an audited, notebook-style tool-agent framework.

The v1 design goal is to preserve the normal experience of using a tool-enabled LLM while rendering model responses, tool outputs, and audit evidence as separate notebook blocks. Tool outputs can later expose different views to the user and to the model, allowing users to inspect evidence that the model may only see in restricted or summarized form.

See `design_doc.md` for the full v1 design.

## Project Structure

```text
design_doc.md       # v1 product and technical design
llm_notebook.py     # current minimal local notebook prototype
notebook.md         # generated notebook output from local runs
log.json            # generated structured log from local runs
.gitignore
```

Planned v1 structure:

```text
app/                        # FastAPI/Jinja2 notebook web app
  main.py
  templates/
  static/
audited_agent/              # framework package
  controller.py             # action loop and orchestration
  llm_adapters/
    groq_adapter.py         # Groq provider adapter
  tools/
    base.py                 # tool interface and metadata contracts
    registry.py             # tool registry and discovery
  blocks.py                 # user, evidence, response, status block models
  session.py                # in-memory session store and logs
examples/
  wiki/                     # initial wiki citation tool suite
  visualization/            # fixed dataset + chart evidence demo
  database/                 # database explorer demo
requirements.txt
README.md
```

## Current Prototype

The current repository contains a small CLI notebook prototype in `llm_notebook.py`.

It supports:

- text entries
- simple local tool entries
- notebook output written to `notebook.md`
- structured log output written to `log.json`

Available toy tools:

- `addition`
- `subtraction`

Run it from the repo root:

```powershell
python llm_notebook.py
```

Example interaction:

```text
What type of entry would you like to add? ('text'/'tool') or type 'exit' to quit:
>>> tool
Available tools: addition, subtraction
Enter the tool name or index (e.g., 'addition' or '0'):
>>> addition
Enter the tool arguments (comma-separated):
>>> 2, 3
Tool output: 5.0
```

After a run:

- `notebook.md` contains the notebook-style rendered output.
- `log.json` contains the structured entry log.

## Requirements

Recommended local environment:

- Python 3.11+
- PowerShell on Windows
- Groq Cloud API key for the planned v1 LLM adapter

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
```

The current CLI prototype uses only the Python standard library.

For Groq connection testing and the planned v1 adapter, install:

```powershell
pip install groq python-dotenv
```

When a `requirements.txt` file is added, prefer:

```powershell
pip install -r requirements.txt
```

## Groq Setup

A Groq Cloud API key must be set in a repo-root `.env` file:

```text
GROQ_API_KEY=gsk_...
```

`.env` is ignored by Git and should not be committed.

Recommended optional settings for v1 development:

```text
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.3-70b-versatile
```

The exact model can be changed later in the Groq adapter. Keep the model name in configuration rather than hard-coding it throughout the app.

## Test the Groq Connection

Use this from the repo root after activating the virtual environment and creating `.env`:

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
- confirm the configured `GROQ_MODEL` is available in your Groq account

## Planned v1 Local Web App Flow

The intended v1 application will run as a local FastAPI web app.

Open **Terminal 1**:

```powershell
.\.venv\Scripts\activate
uvicorn app.main:app --reload
```

This should start the local app on:

```text
http://127.0.0.1:8000
```

Leave this running, then open the URL in a browser.

The v1 app should:

- accept user input through a CLI-style input area
- call Groq through a provider adapter
- request structured JSON actions from the model
- call registered tools
- render tool outputs as immutable evidence blocks
- render LLM text as separate response blocks
- show whether the model saw full or restricted tool output

## Planned v1 Agent Loop

The model will emit one structured action at a time:

- `think`
- `search_tools`
- `call_tool`
- `flag_tool_output_as_evidence`
- `respond`
- `clarification`
- `finish`

The controller will:

- validate each action
- execute tools only through registered tool interfaces
- create immutable evidence blocks from tool results
- pass only `model_visible` tool output back to the model
- keep user-visible and raw audit output available for inspection
- stop on completion, user interrupt, or loop budget limits

## Initial Demo: Wiki Citation Creator

The first v1 demo should prove the basic audit workflow.

Example query:

```text
When did Japan surrender in World War II? Give me the source quote.
```

Expected flow:

- model searches available wiki tools
- model calls a quote/span retrieval tool
- tool returns exact quote, URL, and character offsets
- UI renders the quote as an evidence block
- model responds with a short answer linked to the evidence block

Example evidence:

```text
Japan announced its unconditional surrender on 15 August and signed a surrender document on 2 September 1945.
Source: https://en.wikipedia.org/wiki/World_War_II
Characters: 1076-1300
```

## Example Current CLI Queries

Text entry:

```text
text
This is my first notebook entry.
```

Tool entry:

```text
tool
addition
2, 3
```

Tool entry by index:

```text
tool
0
10, 4
```

Exit:

```text
exit
```

## Generated Files

The current CLI prototype overwrites `notebook.md` at startup and writes `log.json` after entries are added.

Treat these as local run artifacts during early development unless a specific example output is intentionally committed.

## Tearing Down

For the current CLI prototype:

```text
Type exit at the prompt.
```

For the planned FastAPI v1 app:

```text
Press Ctrl+C in the terminal running uvicorn.
```

## Development Notes

The most important v1 contract is between:

- tool result visibility partitions
- evidence block creation
- model-visible context assembly
- session logging

Implement and test that contract before expanding the number of tools.

