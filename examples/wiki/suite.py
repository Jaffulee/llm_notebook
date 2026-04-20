from audited_agent.tool_suite import ToolSuite
from examples.wiki.tools import build_wiki_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="wiki",
        name="Wiki Citation Explorer",
        description=(
            "A source-citation example using a local World War II Wikipedia excerpt. "
            "The toolset demonstrates exact quote evidence and character-span citation."
        ),
        tools=build_wiki_tools(),
        instructions=(
            "This tool suite contains only wiki citation tools. Use wiki_quote_search "
            "when the user asks a citation question about World War II or Japan's surrender. "
            "Use wiki_char_span when the user asks for a specific character range from the wiki source."
        ),
        visibility_note=(
            "The model sees the same quoted span or requested character span that the user sees. "
            "Raw fixture text is retained in audit details."
        ),
        example_prompts=[
            "When did Japan surrender in WW2? Give me source quote.",
            "Show me characters 0 to 120 from the wiki source.",
        ],
    )
