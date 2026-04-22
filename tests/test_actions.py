from audited_agent.actions import (
    CallToolAction,
    RespondAction,
    SearchToolsAction,
    UnflagToolOutputAsEvidenceAction,
    parse_action_json,
)


def test_parse_call_tool_action_from_json() -> None:
    action = parse_action_json(
        '{"action":"call_tool","tool_name":"wiki_quote_search","arguments":{"query":"differential geometry"}}'
    )

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "wiki_quote_search"
    assert action.arguments["query"] == "differential geometry"


def test_parse_flattened_call_tool_arguments() -> None:
    action = parse_action_json(
        '{"action":"call_tool","tool_name":"wiki_quote_search",'
        '"query":"candidates tournament wins recent","max_quotes":3}'
    )

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "wiki_quote_search"
    assert action.arguments == {"query": "candidates tournament wins recent", "max_quotes": 3}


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


def test_parse_name_arguments_framework_action_shape() -> None:
    action = parse_action_json('{"name":"search_tools","arguments":{"query":"developer profiles","group":"docs"}}')

    assert isinstance(action, SearchToolsAction)
    assert action.query == "developer profiles"
    assert action.group == "docs"


def test_parse_response_with_literal_newlines_in_content() -> None:
    action = parse_action_json('{"action":"respond","content":"- first point\n- second point"}')

    assert isinstance(action, RespondAction)
    assert action.content == "- first point\n- second point"


def test_parse_unflag_evidence_action() -> None:
    action = parse_action_json(
        '{"action":"unflag_tool_output_as_evidence","evidence_ids":["ev_123","ev_456"]}'
    )

    assert isinstance(action, UnflagToolOutputAsEvidenceAction)
    assert action.evidence_ids == ["ev_123", "ev_456"]


def test_parse_first_action_when_model_adds_extra_text() -> None:
    action = parse_action_json(
        '{"action":"search_tools","query":"design spec","group":"docs"}\n'
        'I will now inspect the available documentation tools.'
    )

    assert isinstance(action, SearchToolsAction)
    assert action.query == "design spec"
