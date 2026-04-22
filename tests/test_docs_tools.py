import pytest

from examples.mcp_docs_explorer.tools import DocsCharSpanTool, DocsListTool, DocsReadTool

pytestmark = pytest.mark.docs


def test_docs_list_tool_returns_fixture_filenames() -> None:
    result = DocsListTool().run({})

    assert result.succeeded
    assert "design-spec.md" in result.user_visible["files"]
    assert result.model_visible["files"] == result.user_visible["files"]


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
