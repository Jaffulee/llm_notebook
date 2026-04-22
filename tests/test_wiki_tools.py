import pytest

from examples.wiki.tools import (
    WikiCharSpanTool,
    WikiFetchPageTool,
    WikiFindRelevantSpansTool,
    WikiListPagesTool,
    WikiQuoteSpanTool,
    WikiQuoteTool,
    WikiReadContextTool,
    WikiSearchPagesTool,
)

pytestmark = pytest.mark.wiki


def test_wiki_search_defaults_to_two_differential_geometry_pages() -> None:
    result = WikiSearchPagesTool().run({"query": "What does differential geometry study?"})

    assert result.succeeded
    assert result.model_visible["num_results"] == 2
    assert result.model_visible["results"][0]["page_id"] == "differential_geometry"
    assert "smooth" in result.model_visible["results"][0]["snippet"]
    assert result.model_visible["results"][0]["snippet_start_char"] >= 0
    assert result.model_visible["results"][0]["snippet_end_char"] > result.model_visible["results"][0]["snippet_start_char"]
    assert result.model_visible["results"][0]["candidate_spans"]


def test_wiki_search_zero_result_request_uses_default_limit() -> None:
    result = WikiSearchPagesTool().run({"query": "differential geometry", "num_results": 0})

    assert result.succeeded
    assert result.model_visible["num_results"] == 2
    assert result.model_visible["requested_num_results"] == 0


def test_wiki_list_pages_returns_available_titles() -> None:
    result = WikiListPagesTool().run({})

    assert result.succeeded
    titles = {page["title"] for page in result.model_visible["pages"]}
    assert "Geodesic" in titles
    assert "Parallel transport" in titles
    assert "Riemannian geometry" in titles
    assert "World Chess Championship" in titles
    assert "Magnus Carlsen" in titles
    assert "Ian Nepomniachtchi" in titles
    assert "- candidates_tournament: Candidates Tournament" in result.displayed_text


def test_wiki_search_finds_chess_championship_fixture() -> None:
    result = WikiSearchPagesTool().run({"query": "world chess championship most wins last thirty years", "num_results": 3})

    assert result.succeeded
    assert result.model_visible["results"][0]["page_id"] == "world_chess_championship"
    assert "Magnus Carlsen has five" in result.model_visible["results"][0]["snippet"]


def test_wiki_quote_search_can_answer_chess_champion_age_support() -> None:
    result = WikiQuoteTool().run(
        {
            "query": [
                "Counting classical world championship title wins and successful title defences from 22 April 1996 through 22 April 2026, Magnus Carlsen has five",
                "As of 22 April 2026, Magnus Carlsen is 35 years old",
            ]
        }
    )

    assert result.succeeded
    assert result.model_visible["quote_count"] == 2
    quotes = [item["quote"] for item in result.model_visible["quotes"]]
    assert any("Magnus Carlsen has five" in quote for quote in quotes)
    assert any("35 years old" in quote for quote in quotes)
    assert "World_Chess_Championship" in result.model_visible["combined_citation"]
    assert "Magnus_Carlsen" in result.model_visible["combined_citation"]


def test_wiki_quote_search_can_answer_recent_candidates_winner_and_age() -> None:
    result = WikiQuoteTool().run(
        {
            "query": [
                "Among recent Candidates winners listed here Ian Nepomniachtchi is the only player named twice",
                "As of 22 April 2026 Ian Nepomniachtchi is 35 years old",
            ]
        }
    )

    assert result.succeeded
    quotes = [item["quote"] for item in result.model_visible["quotes"]]
    assert any("only player named twice" in quote for quote in quotes)
    assert any("35 years old" in quote for quote in quotes)


def test_wiki_search_ranks_recent_candidates_question_toward_specific_fixtures() -> None:
    result = WikiSearchPagesTool().run(
        {"query": "Which player won the most Candidates tournaments in recent time and how old are they now?", "num_results": 3}
    )

    assert result.succeeded
    page_ids = [item["page_id"] for item in result.model_visible["results"]]
    assert "candidates_tournament" in page_ids
    assert "ian_nepomniachtchi" in page_ids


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


def test_wiki_quote_span_expands_partial_sentence_range() -> None:
    quote = WikiQuoteSpanTool().run(
        {
            "page_id": "geodesic",
            "start_char": 0,
            "end_char": 110,
            "question": "What are geodesics?",
        }
    )

    assert quote.succeeded
    assert quote.user_visible["quote"].endswith("Riemannian manifold.")
    assert "shortest path between two points" in quote.user_visible["quote"]


def test_wiki_relevant_spans_skip_heading_only_candidates_and_fixture_notes() -> None:
    spans = WikiFindRelevantSpansTool().run(
        {"page_id": "geodesic", "question": "what are geodesics examples applications", "max_spans": 8}
    )
    previews = [span["quote_preview"] for span in spans.model_visible["spans"]]

    assert "Examples." not in previews
    assert "Applications." not in previews
    assert not any("local quote-search testing" in preview for preview in previews)


def test_wiki_span_extractor_does_not_promote_numbered_headings() -> None:
    quote = WikiQuoteSpanTool().run(
        {
            "page_id": "differential_geometry",
            "start_char": 0,
            "end_char": 700,
            "question": "What does differential geometry study?",
        }
    )

    assert quote.succeeded
    assert not quote.user_visible["quote"].startswith("#")
    assert "smooth shapes" in quote.user_visible["quote"]


def test_wiki_context_tool_exposes_broader_intermediate_context_only() -> None:
    spans = WikiFindRelevantSpansTool().run(
        {"page_id": "geodesic", "question": "What are examples and applications of geodesics?", "max_spans": 12}
    )
    application_span = next(span for span in spans.model_visible["spans"] if "Geodesics are used" in span["quote_preview"])

    context = WikiReadContextTool().run(
        {
            "page_id": "geodesic",
            "start_char": application_span["start_char"],
            "end_char": application_span["end_char"],
            "context_chars": 1200,
        }
    )
    quote = WikiQuoteSpanTool().run(
        {
            "page_id": "geodesic",
            "start_char": application_span["start_char"],
            "end_char": application_span["end_char"],
            "question": "What are applications of geodesics?",
        }
    )

    assert context.succeeded
    assert "Great circles are geodesics" in context.model_visible["context"]
    assert "general relativity" in context.model_visible["context"]
    assert context.metadata["intermediate"] is True
    assert context.metadata["eligible_final_evidence"] is False
    assert quote.succeeded
    assert quote.metadata["eligible_final_evidence"] is True
    assert quote.user_visible["quote_char_count"] < len(context.model_visible["context"])


def test_wiki_search_covers_added_application_fixture() -> None:
    result = WikiSearchPagesTool().run({"query": "How are parallel transport and curvature related?"})

    assert result.succeeded
    assert result.model_visible["results"][0]["page_id"] == "parallel_transport"
    assert "curvature" in result.model_visible["results"][0]["snippet"].lower()


def test_wiki_quote_search_returns_exact_quote_and_offsets() -> None:
    result = WikiQuoteTool().run({"query": "What does differential geometry study?"})

    assert result.succeeded
    assert "smooth shapes" in result.displayed_text
    assert result.user_visible["start_char"] >= 0
    assert result.user_visible["end_char"] > result.user_visible["start_char"]
    assert result.user_visible["citation"].startswith("Source: https://en.wikipedia.org/wiki/Differential_geometry")
    assert result.model_visible["quote"] == result.user_visible["quote"]
    assert "content" not in result.model_visible
    assert "source_text" in result.raw_output


def test_wiki_quote_search_accepts_multiple_queries() -> None:
    result = WikiQuoteTool().run(
        {
            "query": [
                "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes",
                "The subject translates questions about curved objects",
                "Differential geometry appears in general relativity",
            ]
        }
    )

    assert result.succeeded
    assert result.model_visible["quote_count"] == 3
    assert len(result.model_visible["quotes"]) == 3
    assert "smooth shapes" in result.model_visible["quotes"][0]["quote"]
    assert "differentiable functions" in result.model_visible["quotes"][1]["quote"]
    assert "general relativity" in result.model_visible["quotes"][2]["quote"]
    assert "\n\n...\n\n" in result.displayed_text
    assert "characters 0-149, 244-411" in result.model_visible["combined_citation"]


def test_wiki_quote_search_can_return_adjacent_sentences() -> None:
    result = WikiQuoteTool().run(
        {
            "query": "Differential geometry appears in general relativity",
            "sentence_count": 2,
        }
    )

    assert result.succeeded
    assert "Differential geometry appears in general relativity" in result.model_visible["quote"]
    assert "In general relativity" in result.model_visible["quote"]


def test_wiki_char_span_clamps_end_to_source_length() -> None:
    result = WikiCharSpanTool().run({"page_id": "differential_geometry", "start_char": 0, "end_char": 999999})

    assert result.succeeded
    assert result.user_visible["start_char"] == 0
    assert result.user_visible["end_char"] == len(result.raw_output["source_text"])
    assert "characters 0-" in result.user_visible["citation"]
    assert "content" in result.model_visible
    assert "quote" not in result.model_visible


def test_wiki_char_span_truncates_top_level_display_but_keeps_full_content() -> None:
    result = WikiCharSpanTool().run({"page_id": "differential_geometry", "start_char": 0, "end_char": 3234})

    assert result.succeeded
    assert len(result.user_visible["content"]) > 2500
    assert len(result.displayed_text) < len(result.user_visible["content"])
    assert "Inspect evidence" in result.displayed_text
