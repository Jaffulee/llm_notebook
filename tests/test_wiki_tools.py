from examples.wiki.tools import WikiCharSpanTool, WikiQuoteTool


def test_wiki_quote_tool_returns_exact_quote_and_offsets() -> None:
    result = WikiQuoteTool().run({"query": "When did Japan surrender?"})

    assert result.succeeded
    assert "15 August" in result.displayed_text
    assert result.user_visible["start_char"] >= 0
    assert result.user_visible["end_char"] > result.user_visible["start_char"]
    assert result.user_visible["citation"].startswith("Source: https://en.wikipedia.org/wiki/World_War_II")
    assert result.model_visible["content"] == result.user_visible["content"]
    assert "source_text" in result.raw_output


def test_wiki_char_span_clamps_end_to_source_length() -> None:
    result = WikiCharSpanTool().run({"start_char": 0, "end_char": 999999})

    assert result.succeeded
    assert result.user_visible["start_char"] == 0
    assert result.user_visible["end_char"] == len(result.raw_output["source_text"])
    assert "characters 0-" in result.user_visible["citation"]
