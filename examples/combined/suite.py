from audited_agent.tool_suite import ToolSuite
from examples.database_explorer.suite import build_suite as build_database_suite
from examples.mcp_docs_explorer.suite import build_suite as build_docs_suite
from examples.wiki.suite import build_suite as build_wiki_suite


def build_suite() -> ToolSuite:
    wiki = build_wiki_suite()
    docs = build_docs_suite()
    database = build_database_suite()
    return ToolSuite(
        suite_id="combined",
        name="Combined Development Toolset",
        description=(
            "A development-only combined view that loads the wiki, documentation, and database "
            "tool suites. Use the separate app entry points for isolated examples."
        ),
        tools=[*wiki.tools, *docs.tools, *database.tools],
        instructions=wiki.instructions + "\n\n" + docs.instructions + "\n\n" + database.instructions,
        visibility_note=(
            "This combined app inherits the visibility policy of each loaded tool. "
            "Use isolated suites when testing a specific example."
        ),
        example_prompts=[*wiki.example_prompts, *docs.example_prompts, *database.example_prompts],
    )
