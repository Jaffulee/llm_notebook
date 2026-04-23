import json
import re
from pathlib import Path
from threading import Thread
from uuid import uuid4

import pytest

from audited_agent.actions import ACTION_ADAPTER, parse_action_json
from audited_agent.blocks import ResponseBlock
from audited_agent.config import Settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.base import LLMProviderAdapter
from audited_agent.llm_adapters.manual_adapter import ManualAdapter, ManualDecisionStore, ManualRequest
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from examples.database_explorer.db_core.config import RUNTIME_CONFIG_PATH
from examples.database_explorer.db_core.generator import generate_demo_db
from examples.database_explorer.suite import build_suite as build_database_suite
from examples.mcp_docs_explorer.suite import build_suite as build_docs_suite
from examples.wiki.suite import build_suite as build_wiki_suite

pytestmark = pytest.mark.controller


class _MalformedThenGoodAdapter(LLMProviderAdapter):
    def __init__(self, outputs: list[str]) -> None:
        self.outputs = outputs
        self.index = 0

    def next_action(self, messages: list[dict[str, str]]):  # type: ignore[override]
        output = self.outputs[self.index]
        self.index += 1
        self.last_raw_content = output
        if self.index == 3:
            return ACTION_ADAPTER.validate_python(json.loads(output))
        return parse_action_json(output)


def _start_manual_controller(controller: AgentController, prompt: str) -> Thread:
    thread = Thread(target=controller.submit, args=(prompt,), daemon=True)
    thread.start()
    return thread


def _request_text(request: ManualRequest) -> str:
    return "\n".join(message.get("content", "") for message in request.messages)


def _latest_evidence_id(request: ManualRequest) -> str:
    matches = re.findall(r'"block_id":\s*"(ev_[^"]+)"', _request_text(request))
    if not matches:
        raise AssertionError("Expected an evidence id in the model-visible request.")
    return matches[-1]


def _latest_plan_id(request: ManualRequest) -> str:
    matches = re.findall(r'"plan_id":\s*"(qp_[^"]+)"', _request_text(request))
    if not matches:
        raise AssertionError("Expected a query plan id in the model-visible request.")
    return matches[-1]


def _join_thread(thread: Thread, store: ManualDecisionStore) -> None:
    thread.join(timeout=5)
    if thread.is_alive():
        store.close()
        raise AssertionError("Manual controller thread did not finish.")


def test_manual_adapter_exposes_exact_model_messages_and_accepts_code_action() -> None:
    store = ManualDecisionStore()
    adapter = ManualAdapter(store)
    result: dict[str, object] = {}

    def run_adapter() -> None:
        result["action"] = adapter.next_action(
            [
                {"role": "system", "content": "system prompt"},
                {"role": "user", "content": "model-visible context"},
            ]
        )

    thread = Thread(target=run_adapter, daemon=True)
    thread.start()
    request = store.wait_for_request(timeout=2)

    assert request.messages == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "model-visible context"},
    ]

    store.submit_respond(request.request_id, "Manual answer.")
    _join_thread(thread, store)

    assert result["action"].action == "respond"


def test_manual_adapter_can_drive_wiki_example_via_code() -> None:
    suite = build_wiki_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=8, max_tool_calls=6),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(controller, "What are geodesics?")

    request = store.wait_for_request(timeout=2)
    store.submit_call_tool(request.request_id, "wiki_search_pages", {"query": "what are geodesics"})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "wiki_fetch_page", {"page_id": "geodesic"})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "wiki_find_relevant_spans",
        {"page_id": "geodesic", "question": "What are geodesics?", "max_spans": 3},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "wiki_quote_span",
        {"page_id": "geodesic", "start_char": 0, "end_char": 170, "question": "What are geodesics?"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        f"A geodesic is a curved-space analogue of a shortest path {{{{ev:{evidence_id}}}}}.",
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert response.support_ids == [evidence_id]
    assert "{{ev:" in response.content


def test_manual_adapter_can_drive_chess_reasoning_stress_case_via_code() -> None:
    suite = build_wiki_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=10, max_tool_calls=8),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(
        controller,
        "Who won the world chess championship the most times in the last 30 years and how old are they now?",
    )

    request = store.wait_for_request(timeout=2)
    store.submit_think(
        request.request_id,
        "I need championship counts within the last 30 years and then the winning player's current age.",
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "wiki_search_pages",
        {"query": "world chess championship most wins last thirty years current age", "num_results": 3},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "wiki_fetch_page", {"page_id": "world_chess_championship"})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "wiki_quote_search",
        {
            "query": [
                "Counting classical world championship title wins and successful title defences from 22 April 1996 through 22 April 2026, Magnus Carlsen has five",
                "As of 22 April 2026, Magnus Carlsen is 35 years old",
            ]
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        (
            "Using 22 April 1996 to 22 April 2026 as the last-30-years window, "
            f"Magnus Carlsen has the most classical world championship wins or defences in that period. "
            f"He is 35 years old as of 22 April 2026 {{{{ev:{evidence_id}}}}}."
        ),
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert response.support_ids == [evidence_id]
    assert "Magnus Carlsen" in response.content
    assert "35 years old" in response.content
    assert response.metadata["inline_evidence"]["valid_inline_support_ids"] == [evidence_id]


def test_manual_adapter_can_drive_docs_example_via_code() -> None:
    suite = build_docs_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=7, max_tool_calls=5),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(controller, "Summarise design-spec.md.")

    request = store.wait_for_request(timeout=2)
    store.submit_call_tool(request.request_id, "docs_list", {})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "docs_read", {"path": "design-spec.md"})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "docs_char_span", {"path": "design-spec.md", "start_char": 0, "end_char": 180})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        f"The design document introduces the project scope {{{{ev:{evidence_id}}}}}.",
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert response.support_ids == [evidence_id]
    assert response.metadata["inline_evidence"]["valid_inline_support_ids"] == [evidence_id]


def test_controller_injects_targeted_tool_docs_after_malformed_tool_submission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_dir = Path("pytest-cache-files-manual-adapter")
    db_dir.mkdir(exist_ok=True)
    db_file = db_dir / f"manual_malformed_recovery_{uuid4().hex}.duckdb"
    runtime_config_file = db_dir / f"runtime_config_{uuid4().hex}.json"
    runtime_config = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
    runtime_config_file.write_text(json.dumps(runtime_config), encoding="utf-8")
    monkeypatch.setenv("DATABASE_EXPLORER_DB_PATH", str(db_file))
    monkeypatch.setenv("DATABASE_EXPLORER_RUNTIME_CONFIG_PATH", str(runtime_config_file))
    generate_demo_db(db_file)

    suite = build_database_suite()
    session = SessionStore()
    adapter = _MalformedThenGoodAdapter(
        [
            '{"action":"call_tool","tool_name":"db_schema","arguments":{}}',
            '{"action":"call_tool","tool_name":"db_start_query","arguments":{"question":"Refund trend by month","base_table":"refunds"}}',
            (
                '{"action":"call_tool","tool_name":"db_derive_column","plan_id":"qp_example",'
                '"function":"date_trunc","arguments":"[{\\"column\\":\\"refunds.refund_date\\",\\"date_part\\":\\"month\\"}]",'
                '"alias":"refund_month"}'
            ),
            '{"action":"search_tools","query":"db_derive_column"}',
            '{"action":"respond","content":"Need the exact derive docs before continuing.","support_ids":[]}',
        ]
    )
    controller = AgentController(
        adapter=adapter,
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=8, max_tool_calls=4),
        suite_instructions=suite.instructions,
    )

    controller.submit("Can you give me a trend analysis on number of refunds over months?")

    llm_requests = [event.payload for event in session.events if event.event_type == "llm_request"]
    assert len(llm_requests) >= 4
    recovery_messages = llm_requests[3]["messages"]
    recovery_text = "\n".join(message.get("content", "") for message in recovery_messages)

    assert '"type": "tool_action_help"' in recovery_text
    assert '"tool_name": "db_derive_column"' in recovery_text
    assert '"expected_action_shape"' in recovery_text
    assert '"examples"' in recovery_text
    assert "search_tools" in recovery_text


def test_manual_adapter_can_drive_database_example_via_code(monkeypatch: pytest.MonkeyPatch) -> None:
    db_dir = Path("pytest-cache-files-manual-adapter")
    db_dir.mkdir(exist_ok=True)
    db_file = db_dir / f"manual_demo_{uuid4().hex}.duckdb"
    monkeypatch.setenv("DATABASE_EXPLORER_DB_PATH", str(db_file))
    generate_demo_db(db_file)

    suite = build_database_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=10, max_tool_calls=8),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(controller, "Show top products by revenue.")

    request = store.wait_for_request(timeout=2)
    store.submit_call_tool(request.request_id, "db_schema", {})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_start_query",
        {"question": "Show top products by revenue.", "base_table": "orders", "join_template": "sales"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    plan_id = _latest_plan_id(request)
    store.submit_call_tool(
        request.request_id,
        "db_aggregate",
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}],
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_sort",
        {"plan_id": plan_id, "column_or_alias": "total_revenue", "direction": "desc"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "db_limit", {"plan_id": plan_id, "limit": 3})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "db_run_query", {"plan_id": plan_id})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        f"The query produced a top-products result artifact {{{{ev:{evidence_id}}}}}.",
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert response.support_ids == [evidence_id]
    assert session.artifacts.all()


def test_manual_adapter_can_drive_monthly_refund_trend_query_via_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_dir = Path("pytest-cache-files-manual-adapter")
    db_dir.mkdir(exist_ok=True)
    db_file = db_dir / f"manual_refunds_{uuid4().hex}.duckdb"
    runtime_config_file = db_dir / f"runtime_config_{uuid4().hex}.json"
    runtime_config = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
    runtime_config.update(
        {
            "user_preview_rows": 10,
            "user_max_rows": 100,
            "model_result_row_limit": 35,
            "model_result_cell_limit": 175,
        }
    )
    runtime_config_file.write_text(json.dumps(runtime_config), encoding="utf-8")
    monkeypatch.setenv("DATABASE_EXPLORER_DB_PATH", str(db_file))
    monkeypatch.setenv("DATABASE_EXPLORER_RUNTIME_CONFIG_PATH", str(runtime_config_file))
    monkeypatch.setenv("DB_MODEL_VALUE_POLICY", "real")
    generate_demo_db(db_file)

    suite = build_database_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=14, max_tool_calls=12),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(
        controller,
        "I am curious about trends of count of refunds over months for each product. I want data that lets me analyse this.",
    )

    request = store.wait_for_request(timeout=2)
    store.submit_call_tool(request.request_id, "db_schema", {})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_start_query",
        {"question": "Monthly refund count by product", "base_table": "refunds"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    plan_id = _latest_plan_id(request)
    store.submit_call_tool(request.request_id, "db_join", {"plan_id": plan_id, "table": "orders", "from_table": "refunds"})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_join",
        {"plan_id": plan_id, "table": "order_items", "from_table": "orders"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_join",
        {"plan_id": plan_id, "table": "products", "from_table": "order_items"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_derive_column",
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_aggregate",
        {
            "plan_id": plan_id,
            "group_by": ["refund_month", "products.product_name"],
            "aggregates": [
                {"function": "count_distinct", "column": "refunds.refund_id", "alias": "refund_count"}
            ],
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_sort",
        {"plan_id": plan_id, "column_or_alias": "refund_month", "direction": "asc"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "db_run_query", {"plan_id": plan_id})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    request_text = _request_text(request)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        f"The executed result artifact contains a month-by-product refund count table {{{{ev:{evidence_id}}}}}.",
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert "model_visible_result_rows" in request_text
    assert "available_columns" in request_text
    assert "db_join_query_node" not in request_text
    assert len(request_text) < 60000
    assert response.support_ids == [evidence_id]
    assert session.artifacts.all()


def test_manual_adapter_can_drive_month_over_month_refund_change_stress_case_via_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_dir = Path("pytest-cache-files-manual-adapter")
    db_dir.mkdir(exist_ok=True)
    db_file = db_dir / f"manual_refund_change_{uuid4().hex}.duckdb"
    runtime_config_file = db_dir / f"runtime_config_{uuid4().hex}.json"
    runtime_config = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
    runtime_config.update(
        {
            "user_preview_rows": 10,
            "user_max_rows": 100,
            "model_result_row_limit": 35,
            "model_result_cell_limit": 175,
        }
    )
    runtime_config_file.write_text(json.dumps(runtime_config), encoding="utf-8")
    monkeypatch.setenv("DATABASE_EXPLORER_DB_PATH", str(db_file))
    monkeypatch.setenv("DATABASE_EXPLORER_RUNTIME_CONFIG_PATH", str(runtime_config_file))
    monkeypatch.setenv("DB_MODEL_VALUE_POLICY", "real")
    generate_demo_db(db_file)

    suite = build_database_suite()
    store = ManualDecisionStore()
    session = SessionStore()
    controller = AgentController(
        adapter=ManualAdapter(store),
        registry=ToolRegistry(suite.tools),
        session=session,
        settings=Settings(max_model_turns=18, max_tool_calls=16),
        suite_instructions=suite.instructions,
    )
    thread = _start_manual_controller(
        controller,
        "Show month over month percent change in refund counts using the previous month for comparison.",
    )

    request = store.wait_for_request(timeout=2)
    store.submit_call_tool(request.request_id, "db_schema", {})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_start_query",
        {"question": "Month over month refund count change", "base_table": "refunds"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    plan_id = _latest_plan_id(request)
    store.submit_call_tool(
        request.request_id,
        "db_derive_column",
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_aggregate",
        {
            "plan_id": plan_id,
            "group_by": ["refund_month"],
            "aggregates": [
                {"function": "count_distinct", "column": "refunds.refund_id", "alias": "refund_count"}
            ],
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    request_text = _request_text(request)
    node_match = re.findall(r'"query_node":\s*\{[^}]*"node_id":\s*"(qn_[^"]+)"', request_text, re.DOTALL)
    if not node_match:
        raise AssertionError("Expected a query node id after monthly aggregate.")
    monthly_node_id = node_match[-1]
    store.submit_call_tool(
        request.request_id,
        "db_derive_column",
        {
            "plan_id": plan_id,
            "function": "date_add",
            "arguments": [
                {"type": "derived", "value": "refund_month"},
                {"type": "number", "value": -1},
                {"type": "literal", "value": "month"},
            ],
            "alias": "previous_refund_month",
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_join",
        {
            "plan_id": plan_id,
            "right_node_id": monthly_node_id,
            "join_type": "left",
            "right_prefix": "prev_",
            "conditions": [{"left_column": "previous_refund_month", "operator": "=", "right_column": "refund_month"}],
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_derive_column",
        {
            "plan_id": plan_id,
            "function": "subtract",
            "arguments": [
                {"type": "derived", "value": "refund_count"},
                {"type": "derived", "value": "prev_refund_count"},
            ],
            "alias": "refund_count_delta",
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_derive_column",
        {
            "plan_id": plan_id,
            "function": "safe_divide",
            "arguments": [
                {"type": "derived", "value": "refund_count_delta"},
                {"type": "derived", "value": "prev_refund_count"},
            ],
            "alias": "refund_count_pct_change",
        },
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(
        request.request_id,
        "db_sort",
        {"plan_id": plan_id, "column_or_alias": "refund_month", "direction": "asc"},
    )

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    store.submit_call_tool(request.request_id, "db_run_query", {"plan_id": plan_id})

    request = store.wait_for_request(timeout=2, after_request_id=request.request_id)
    request_text = _request_text(request)
    evidence_id = _latest_evidence_id(request)
    store.submit_respond(
        request.request_id,
        f"The result includes refund_month, refund_count, prev_refund_count, and refund_count_pct_change {{{{ev:{evidence_id}}}}}.",
        support_ids=[evidence_id],
    )

    _join_thread(thread, store)
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert '"name": "db_join"' in request_text
    assert "db_join_query_node" not in request_text
    assert "available_columns" in request_text
    assert len(request_text) < 60000
    assert response.support_ids == [evidence_id]
    assert "refund_count_pct_change" in response.content
    assert session.artifacts.all()
