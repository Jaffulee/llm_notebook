from audited_agent.tool_suite import ToolSuite
from examples.wiki.tools import build_wiki_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="wiki",
        name="Wiki Search Evidence Explorer",
        description=(
            "A hard-coded Wikipedia search example using local differential-geometry page fixtures. "
            "The toolset searches local pages, reads context, and enforces minimal quote evidence."
        ),
        tools=build_wiki_tools(),
        instructions=(
            "This tool suite contains local Wikipedia search-evidence tools. For ordinary questions, "
            "use the search-engine-style loop: call wiki_search_pages with the user question "
            "(num_results defaults to 2), call wiki_fetch_page for the most relevant page or pages, "
            "call wiki_find_relevant_spans, optionally call wiki_read_context when you need broader "
            "surrounding context for synthesis, or wiki_char_span when you want to read a known page range. "
            "Then call wiki_quote_span or wiki_quote_search for the smallest span that directly supports "
            "the answer. Use multiple quote calls, or wiki_quote_search with an array of query strings, "
            "when the answer needs multiple sources. Final answers should be written in your own words and should use only "
            "minimized quote evidence from wiki_quote_span or wiki_quote_search as support. Do not merely repeat the quote unless the user asks "
            "for an exact wording. For explanatory questions, give a concise plain-language answer, "
            "then short bullets for definitions, examples, and applications as relevant. Add inline "
            "evidence markers like {{ev:ev_...}} beside the claims they support when possible. "
            "Do not use search snippets, fetched pages, or wiki_read_context outputs as final answer evidence. "
            "If the user asks which pages, articles, or topics are available, call wiki_list_pages. "
            "Use wiki_quote_search for simple one-quote answers when the full search and span-selection loop "
            "is unnecessary."
        ),
        visibility_note=(
            "The model can inspect broader intermediate context, but only minimized quote spans "
            "are eligible as final evidence. Full local fixture text is retained in audit details."
        ),
        example_prompts=[
            "What does differential geometry study? Give me a minimal quote.",
            "How does a Riemannian metric define geometric quantities?",
            "What does curvature of a connection measure?",
            "Give examples and applications of geodesics.",
            "How are parallel transport and curvature related?",
        ],
    )
