from audited_agent.actions import CallToolAction, RespondAction, parse_action_json


def test_parse_call_tool_action_from_json() -> None:
    action = parse_action_json(
        '{"action":"call_tool","tool_name":"wiki_quote_search","arguments":{"query":"Japan surrender"}}'
    )

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "wiki_quote_search"
    assert action.arguments["query"] == "Japan surrender"


def test_parse_response_action_from_markdown_fence() -> None:
    action = parse_action_json(
        '```json\n{"action":"respond","content":"Done","support_ids":["ev_123"]}\n```'
    )

    assert isinstance(action, RespondAction)
    assert action.content == "Done"
    assert action.support_ids == ["ev_123"]


def test_parse_tool_name_shorthand_as_call_tool() -> None:
    action = parse_action_json('{"action":"docs_list","arguments":{}}')

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "docs_list"
    assert action.arguments == {}
