from audited_agent.tool_suite import ToolSuite
from examples.mcp_docs_explorer.tools import build_docs_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="mcp_docs_explorer",
        name="MCP Documentation Explorer",
        description=(
            "A documentation-audit example adapted from the MCP documentation explorer. "
            "The toolset searches, reads, and quotes local documents with auditable evidence."
        ),
        tools=build_docs_tools(),
        instructions=(
            "This tool suite contains only local documentation tools. Use docs_search with short "
            "search terms to find relevant documents, or docs_list when the user asks what documents "
            "are available. Use docs_read for an initial capped prefix, docs_find_relevant_spans to "
            "rank candidate answer spans, docs_read_context when broader surrounding context is needed, "
            "and docs_char_span when you need to manually page through a known range. For final answers, "
            "use docs_quote_span or docs_quote_search for the smallest exact quote or quotes that support "
            "the answer. Write the answer in your own words and cite only minimized quote evidence."
        ),
        visibility_note=(
            "The documentation tools expose capped reads and context windows for exploration, then "
            "minimal quote evidence with document paths and character offsets for final support."
        ),
        example_prompts=[
            "List the docs and summarise design-spec.md in 3 bullets.",
            "Can you read my design document and tell me the main important parts of it?",
            "Find the minimal quote that explains the project goal.",
        ],
    )
