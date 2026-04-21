from audited_agent.tool_suite import ToolSuite
from examples.wiki.tools import build_wiki_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="wiki",
        name="Wiki Search Evidence Explorer",
        description=(
            "A hard-coded Wikipedia search example using local differential-geometry page fixtures. "
            "The toolset mirrors a web search engine flow while enforcing minimal quote evidence."
        ),
        tools=build_wiki_tools(),
        instructions=(
            "This tool suite contains local Wikipedia search-evidence tools. For ordinary questions, "
            "use the search-engine-style loop: call wiki_search_pages with the user question "
            "(num_results defaults to 2), call wiki_fetch_page for the most relevant page or pages, "
            "call wiki_find_relevant_spans, then call wiki_quote_span for the smallest span that "
            "directly supports the answer. Use multiple wiki_quote_span calls when the answer needs "
            "multiple sources. Final answers should use only wiki_quote_span evidence as support. "
            "Do not use search snippets or full fetched pages as final answer evidence. "
            "wiki_quote_search and wiki_char_span are compatibility helpers; prefer the explicit loop."
        ),
        visibility_note=(
            "The model sees minimized quote spans and source offsets for final evidence. "
            "Full local fixture text is retained in audit details."
        ),
        example_prompts=[
            "What does differential geometry study? Give me a minimal quote.",
            "How does a Riemannian metric define geometric quantities?",
            "What does curvature of a connection measure?",
        ],
    )
