import pytest

from examples.wiki.tools import (
    WikiCharSpanTool,
    WikiFetchPageTool,
    WikiFindRelevantSpansTool,
    WikiQuoteSpanTool,
    WikiQuoteTool,
    WikiSearchPagesTool,
)

pytestmark = pytest.mark.wiki


def test_wiki_search_defaults_to_two_differential_geometry_pages() -> None:
    result = WikiSearchPagesTool().run({"query": "What does differential geometry study?"})

    assert result.succeeded
    assert result.model_visible["num_results"] == 2
    assert result.model_visible["results"][0]["page_id"] == "differential_geometry"
    assert "smooth" in result.model_visible["results"][0]["snippet"]


def test_wiki_search_loop_finds_and_quotes_minimal_span() -> None:
    search = WikiSearchPagesTool().run({"query": "What does curvature of a connection measure?"})
    page_id = search.model_visible["results"][0]["page_id"]
    fetched = WikiFetchPageTool().run({"page_id": page_id})
    spans = WikiFindRelevantSpansTool().run(
        {"page_id": page_id, "question": "What does curvature of a connection measure?"}
    )
    first = spans.model_visible["spans"][0]
    quote = WikiQuoteSpanTool().run(
        {
            "page_id": page_id,
            "start_char": first["start_char"],
            "end_char": first["end_char"],
            "question": "What does curvature of a connection measure?",
        }
    )

    assert fetched.succeeded
    assert fetched.user_visible["text_length"] > 3000
    assert quote.succeeded
    assert quote.user_visible["quote"] == first["quote_preview"]
    assert "failure of parallel transport" in quote.user_visible["quote"]
    assert quote.user_visible["start_char"] > len(fetched.model_visible["content_prefix"])
    assert quote.user_visible["quote_char_count"] < 180
    assert quote.metadata["eligible_final_evidence"] is True
    assert quote.user_visible["citation"].startswith("Source: https://en.wikipedia.org/wiki/Connection_")


def test_wiki_quote_span_minimizes_broad_requested_range() -> None:
    page = WikiFetchPageTool().run({"page_id": "riemannian_geometry"})
    quote = WikiQuoteSpanTool().run(
        {
            "page_id": "riemannian_geometry",
            "start_char": 0,
            "end_char": page.user_visible["text_length"],
            "question": "What is a Riemannian metric?",
        }
    )

    assert quote.succeeded
    assert quote.user_visible["quote_char_count"] < page.user_visible["text_length"]
    assert "inner product on the tangent space" in quote.user_visible["quote"]


def test_wiki_quote_tool_compatibility_wrapper_returns_exact_quote_and_offsets() -> None:
    result = WikiQuoteTool().run({"query": "What does differential geometry study?"})

    assert result.succeeded
    assert "smooth shapes" in result.displayed_text
    assert result.user_visible["start_char"] >= 0
    assert result.user_visible["end_char"] > result.user_visible["start_char"]
    assert result.user_visible["citation"].startswith("Source: https://en.wikipedia.org/wiki/Differential_geometry")
    assert result.model_visible["content"] == result.user_visible["content"]
    assert "source_text" in result.raw_output


def test_wiki_char_span_clamps_end_to_source_length() -> None:
    result = WikiCharSpanTool().run({"page_id": "differential_geometry", "start_char": 0, "end_char": 999999})

    assert result.succeeded
    assert result.user_visible["start_char"] == 0
    assert result.user_visible["end_char"] == len(result.raw_output["source_text"])
    assert "characters 0-" in result.user_visible["citation"]
