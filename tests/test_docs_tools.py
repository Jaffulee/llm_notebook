import pytest

from examples.mcp_docs_explorer.tools import (
    DocsCharSpanTool,
    DocsFindRelevantSpansTool,
    DocsListTool,
    DocsQuoteSearchTool,
    DocsQuoteSpanTool,
    DocsReadContextTool,
    DocsReadTool,
    DocsSearchTool,
)

pytestmark = pytest.mark.docs


def test_docs_list_tool_returns_fixture_filenames() -> None:
    result = DocsListTool().run({})

    assert result.succeeded
    assert "design-spec.md" in result.user_visible["files"]
    assert result.model_visible["files"] == result.user_visible["files"]
    assert "Available documentation files:" in result.displayed_text
    assert "- design-spec.md" in result.displayed_text


def test_docs_read_tool_reads_allowed_file() -> None:
    result = DocsReadTool().run({"path": "design-spec.md"})

    assert result.succeeded
    assert result.user_visible["path"] == "design-spec.md"
    assert "RAG Data Pipeline" in result.user_visible["content"]
    assert result.user_visible["citation"].startswith("Source: design-spec.md")
    assert result.model_visible["content"] == result.user_visible["content"]
    assert result.model_visible["model_content_truncated"] is True
    assert result.model_visible["model_content_char_limit"] == 500
    assert len(result.model_visible["content"]) == 500
    assert result.raw_output == result.user_visible
    assert result.user_visible["source_char_count"] > len(result.user_visible["content"])


def test_docs_read_tool_rejects_unknown_file() -> None:
    result = DocsReadTool().run({"path": "../.env"})

    assert not result.succeeded
    assert "not found or not allowed" in result.displayed_text


def test_docs_char_span_returns_requested_range() -> None:
    result = DocsCharSpanTool().run({"path": "design-spec.md", "start_char": 0, "end_char": 50})

    assert result.succeeded
    assert result.user_visible["start_char"] == 0
    assert result.user_visible["end_char"] == 50
    assert result.user_visible["content"] == result.raw_output["content"]
    assert result.model_visible["content"] == result.user_visible["content"]
    assert result.user_visible["citation"] == "Source: design-spec.md; characters 0-50."


def test_docs_char_span_clamps_end_to_document_length() -> None:
    result = DocsCharSpanTool().run({"path": "design-spec.md", "start_char": 10, "end_char": 999999})

    assert result.succeeded
    assert result.user_visible["end_char"] == 10 + 500
    assert result.user_visible["requested_end_char"] == result.user_visible["source_char_count"]
    assert result.user_visible["content_truncated"] is True


def test_docs_search_returns_ranked_results_with_candidate_spans() -> None:
    result = DocsSearchTool().run({"query": "retrieval augmented generation pipeline", "num_results": 2})

    assert result.succeeded
    assert result.model_visible["results"]
    first = result.model_visible["results"][0]
    assert first["path"] == "design-spec.md"
    assert first["candidate_spans"]
    assert {"start_char", "end_char", "quote_preview"} <= set(first["candidate_spans"][0])


def test_docs_find_relevant_spans_then_quote_span_minimizes_evidence() -> None:
    spans = DocsFindRelevantSpansTool().run(
        {"path": "design-spec.md", "question": "What does the pipeline support?", "max_spans": 3}
    )

    assert spans.succeeded
    candidate = spans.model_visible["spans"][0]
    quote = DocsQuoteSpanTool().run(
        {
            "path": "design-spec.md",
            "start_char": candidate["start_char"],
            "end_char": candidate["end_char"],
            "question": "What does the pipeline support?",
        }
    )

    assert quote.succeeded
    assert quote.metadata["eligible_final_evidence"] is True
    assert quote.user_visible["quote_char_count"] <= 500
    assert quote.user_visible["citation"].startswith("Source: design-spec.md; characters ")


def test_docs_quote_span_avoids_markdown_headings_when_minimizing() -> None:
    quote = DocsQuoteSpanTool().run(
        {
            "path": "design-spec.md",
            "start_char": 0,
            "end_char": 450,
            "question": "What is the goal of the design spec?",
        }
    )

    assert quote.succeeded
    assert not quote.user_visible["quote"].startswith("#")
    assert "This document describes" in quote.user_visible["quote"]


def test_docs_read_context_returns_broader_intermediate_context() -> None:
    result = DocsReadContextTool().run(
        {"path": "design-spec.md", "start_char": 0, "end_char": 120, "context_chars": 600}
    )

    assert result.succeeded
    assert result.metadata["intermediate"] is True
    assert result.model_visible["content"]
    assert result.model_visible["requested_start_char"] == 0
    assert result.model_visible["citation"].startswith("Source: design-spec.md")


def test_docs_quote_search_accepts_multiple_queries_and_combines_citations() -> None:
    result = DocsQuoteSearchTool().run(
        {
            "query": [
                "Retrieval-Augmented Generation data pipeline",
                "Searching for relevant passages given a query",
            ]
        }
    )

    assert result.succeeded
    assert result.model_visible["quote_count"] == 2
    assert len(result.model_visible["quotes"]) == 2
    assert "..." in result.displayed_text
    assert "Source: design-spec.md; characters " in result.model_visible["combined_citation"]


def test_docs_quote_search_handles_line_oriented_documents() -> None:
    result = DocsQuoteSearchTool().run(
        {
            "query": [
                "Role Title Data Engineer and Scientist",
                "Role Title Human Resources Partner",
            ]
        }
    )

    assert result.succeeded
    quotes = [quote["quote"] for quote in result.model_visible["quotes"]]
    assert any("Data Engineer and Scientist" in quote for quote in quotes)
    assert any("Human Resources Partner" in quote for quote in quotes)
    assert "employee-profile-JT.txt" in result.model_visible["combined_citation"]
    assert "employee-profile-VB.txt" in result.model_visible["combined_citation"]
