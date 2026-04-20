from examples.wiki.tools import WikiQuoteTool


def test_wiki_quote_tool_returns_exact_quote_and_offsets() -> None:
    result = WikiQuoteTool().run({"query": "When did Japan surrender?"})

    assert result.succeeded
    assert "15 August" in result.displayed_text
    assert result.user_visible["start_char"] >= 0
    assert result.user_visible["end_char"] > result.user_visible["start_char"]
    assert result.model_visible["content"] == result.user_visible["content"]
    assert "source_text" in result.raw_output
