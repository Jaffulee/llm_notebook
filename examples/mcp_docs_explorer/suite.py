from audited_agent.tool_suite import ToolSuite
from examples.mcp_docs_explorer.tools import build_docs_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="mcp_docs_explorer",
        name="MCP Documentation Explorer",
        description=(
            "A documentation-audit example adapted from the MCP documentation explorer. "
            "The toolset lists and reads files from a local docs corpus and exposes each "
            "tool result as notebook evidence."
        ),
        tools=build_docs_tools(),
        instructions=(
            "This tool suite contains only local documentation tools. Use docs_list before "
            "reading documents unless the exact filename is already known from context. Use "
            "docs_read for an initial capped prefix of a file. Use docs_char_span to inspect "
            "later sections or specific character ranges from a document. For questions about "
            "this repo's design document, use design-spec.md unless the user names another file. "
            "docs_read outputs are normally intermediate evidence. For the final response, "
            "prefer calling docs_char_span for concise snippets of 200 characters or fewer, "
            "and flag those snippet evidence blocks as final support."
        ),
        visibility_note=(
            "The model sees only a capped document prefix for docs_read. Full document text is "
            "kept in user-visible and raw audit details, and docs_char_span provides targeted "
            "bounded spans when the model needs more context."
        ),
        example_prompts=[
            "List the docs and summarise design-spec.md in 3 bullets.",
            "Can you read my design document and tell me the main important parts of it?",
            "Show me characters 0 to 300 from design-spec.md.",
        ],
    )
