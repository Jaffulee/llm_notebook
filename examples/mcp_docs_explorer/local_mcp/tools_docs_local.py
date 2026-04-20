# local_mcp/tools_docs_local.py

import json
from typing import Any, Callable, Dict, List

from docs_core import list_docs as core_list_docs, read_doc as core_read_doc

# 1) Tool schemas for Groq's local tool calling -----------------------------

LIST_DOCS_TOOL_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "list_docs",
        "description": "List document files available in the shared docs folder.",
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}

READ_DOC_TOOL_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "read_doc",
        "description": "Read the full text content of a document by filename.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Filename of the document to read, e.g. 'design-spec.md'.",
                }
            },
            "required": ["path"],
        },
    },
}

TOOLS_SCHEMAS: List[Dict[str, Any]] = [
    LIST_DOCS_TOOL_SCHEMA,
    READ_DOC_TOOL_SCHEMA,
]


# 2) Python implementations used when Groq calls tools ----------------------


def tool_list_docs() -> str:
    """Wrapper for the shared core list_docs."""
    files = core_list_docs()
    return "\n".join(files) if files else "(no documents found)"


def tool_read_doc(path: str) -> str:
    """Wrapper for the shared core read_doc."""
    try:
        return core_read_doc(path)
    except FileNotFoundError as e:
        return f"Error: {e}"


# 3) Function registry + generic executor ----------------------------------


AVAILABLE_FUNCTIONS: Dict[str, Callable[..., str]] = {
    "list_docs": tool_list_docs,      # no args
    "read_doc": tool_read_doc,        # expects path=<str>
}


def execute_tool_call(tool_call) -> str:
    """
    Parse and execute a single tool call object from Groq's chat.completions,
    returning the string result to send back as tool output.
    """
    function_name = tool_call.function.name
    if function_name not in AVAILABLE_FUNCTIONS:
        raise ValueError(f"Unknown tool: {function_name}")

    function_to_call = AVAILABLE_FUNCTIONS[function_name]

    raw_args = getattr(tool_call.function, "arguments", None)

    # Groq may send:
    #   - '{}'            → dict
    #   - '{"path": ...}' → dict
    #   - 'null'          → None
    #   - '' or None      → no args
    try:
        if raw_args and raw_args.strip():
            parsed = json.loads(raw_args)
        else:
            parsed = {}
    except json.JSONDecodeError:
        parsed = {}

    # If JSON was 'null', parsed will be None → treat as no args
    if parsed is None:
        parsed = {}

    # Ensure it's a mapping for **kwargs, otherwise treat as no-args
    if not isinstance(parsed, dict):
        parsed = {}

    # For zero-arg tools (like list_docs), call with no kwargs
    if not parsed:
        return function_to_call()

    # For tools with parameters (like read_doc)
    return function_to_call(**parsed)
