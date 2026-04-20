from audited_agent.tool_suite import ToolSuite
from examples.mcp_docs_explorer.suite import build_suite as build_docs_suite
from examples.wiki.suite import build_suite as build_wiki_suite


def build_suite() -> ToolSuite:
    wiki = build_wiki_suite()
    docs = build_docs_suite()
    return ToolSuite(
        suite_id="combined",
        name="Combined Development Toolset",
        description=(
            "A development-only combined view that loads both the wiki and documentation "
            "tool suites. Use the separate app entry points for isolated examples."
        ),
        tools=[*wiki.tools, *docs.tools],
        instructions=wiki.instructions + "\n\n" + docs.instructions,
        visibility_note=(
            "This combined app inherits the visibility policy of each loaded tool. "
            "Use isolated suites when testing a specific example."
        ),
        example_prompts=[*wiki.example_prompts, *docs.example_prompts],
    )
