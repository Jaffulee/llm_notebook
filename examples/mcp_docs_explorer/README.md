# MCP Documentation Explorer

This example shows how LLM Notebook searches and quotes local documents. The
notebook keeps source excerpts and their character offsets alongside the answer
so you can check its claims against the documents in [`docs/`](docs/).

## Run the notebook example

Follow the [repository Quick Start](../../README.md#quick-start) to install the
dependencies. From the repository root, run:

```powershell
python -m uvicorn app.mcp_docs_explorer:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Try asking the notebook to
find the main requirements in `design-spec.md` and cite the smallest excerpts
that support the answer. Use the framework's manual mode or configure a provider
using the instructions in the root README.

## Related examples

- [Standalone Groq tool-calling example](local_mcp/README.md) uses the same local documents.
- [Design notes](design.md) describe search, context reads, and citation behaviour.
- [MCP Documentation Explorer](https://github.com/Jaffulee/MCP_Documentation_Explorer)
  contains the standalone remote MCP server example.
