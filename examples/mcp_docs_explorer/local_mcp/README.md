# Standalone local documentation tool calling

This companion example sends a prompt to Groq and lets the model call two local
Python tools to list and read the bundled [example documents](../docs/).

Follow the [repository Quick Start](../../../README.md#quick-start) to install
dependencies. Set `GROQ_API_KEY` in your shell or local `.env`, then run this
command from the repository root:

```powershell
python examples/mcp_docs_explorer/call-local-docs-mcp.py
```

The script prints the answer and saves a trace under
`examples/mcp_docs_explorer/logs/`. The trace can include prompts and document
contents.

For the notebook interface, see the [documentation explorer guide](../README.md).
The [standalone MCP repository](https://github.com/Jaffulee/MCP_Documentation_Explorer)
contains the remote server walkthrough.
