from audited_agent.actions import CallToolAction, RespondAction, ThinkAction
from audited_agent.blocks import EvidenceBlock, ProgressSummaryBlock, ResponseBlock, StatusBlock, UserInputBlock
from audited_agent.config import Settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.base import LLMProviderAdapter, ProviderRequestError
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from examples.database_explorer.tools import build_database_tools
from examples.wiki.tools import build_wiki_tools
from examples.mcp_docs_explorer.tools import build_docs_tools


class DuplicateDocsCallAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls <= 2:
            return CallToolAction(
                tool_name="docs_char_span",
                arguments={"path": "design-spec.md", "start_char": 0, "end_char": 500},
            )
        return RespondAction(content="Done.")


class DatabaseSchemaThenRespondAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(tool_name="db_schema", arguments={})
        return RespondAction(content="Done.")


class DatabaseBadSelectAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(tool_name="db_schema", arguments={})
        if self.calls == 2:
            return CallToolAction(
                tool_name="db_start_query",
                arguments={
                    "question": "Which segment had the highest average sales?",
                    "base_table": "orders",
                    "join_template": "sales",
                },
            )
        if self.calls == 3:
            return CallToolAction(
                tool_name="db_select",
                arguments={"plan_id": "missing", "columns": ["bad_column"]},
            )
        return RespondAction(content="Done.")


class RetryableProviderFailureAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            raise ProviderRequestError("busy", status_code=503, retryable=True)
        return RespondAction(content="Recovered.")


class NonRetryableProviderFailureAdapter(LLMProviderAdapter):
    def next_action(self, messages):
        raise ProviderRequestError("missing", status_code=404, retryable=False)


class RepeatedThinkAdapter(LLMProviderAdapter):
    model = "tiny-test-model"

    def next_action(self, messages):
        return ThinkAction(content="Continuing from previous session.")


def test_controller_creates_user_evidence_and_response_blocks() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=ScriptedWikiAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2),
    )

    controller.submit("When did Japan surrender in World War II?")

    assert any(isinstance(block, UserInputBlock) for block in session.blocks)
    assert any(isinstance(block, EvidenceBlock) for block in session.blocks)
    assert any(isinstance(block, ResponseBlock) for block in session.blocks)

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))
    assert response.support_ids


def test_controller_blocks_duplicate_tool_calls_without_spending_budget() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=DuplicateDocsCallAdapter(),
        registry=ToolRegistry(build_docs_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2),
    )

    controller.submit("Read the design spec twice.")

    evidence_blocks = [block for block in session.blocks if isinstance(block, EvidenceBlock)]
    assert len(evidence_blocks) == 1
    assert any(
        event.payload.get("existing_evidence_id") == evidence_blocks[0].block_id
        for event in session.events
        if event.event_type == "live_status"
    )


def test_database_tool_summaries_are_stage_gated() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=DatabaseSchemaThenRespondAdapter(),
        registry=ToolRegistry(build_database_tools()),
        session=session,
        settings=Settings(max_model_turns=3, max_tool_calls=2),
    )

    controller.submit("What can I query?")

    llm_requests = [event for event in session.events if event.event_type == "llm_request"]
    first_context = llm_requests[0].payload["messages"][1]["content"]
    second_context = llm_requests[1].payload["messages"][1]["content"]

    assert '"name": "db_schema"' in first_context
    assert '"name": "db_start_query"' not in first_context
    assert '"name": "db_start_query"' in second_context
    assert '"name": "db_generate"' not in first_context
    assert '"name": "db_generate"' not in second_context


def test_tool_failures_are_visible_to_model_for_recovery() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=DatabaseBadSelectAdapter(),
        registry=ToolRegistry(build_database_tools()),
        session=session,
        settings=Settings(max_model_turns=5, max_tool_calls=4),
    )

    controller.submit("Which segment had the highest average sales?")

    failed_evidence = [
        block for block in session.evidence_blocks() if block.metadata.get("error")
    ][0]
    model_visible = failed_evidence.context["model_visible"]
    assert model_visible["error"]
    assert model_visible["failed_tool"] == "db_select"
    assert "recovery_hint" in model_visible


def test_controller_retries_retryable_provider_errors() -> None:
    session = SessionStore()
    adapter = RetryableProviderFailureAdapter()
    controller = AgentController(
        adapter=adapter,
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(
            max_model_turns=2,
            max_tool_calls=1,
            provider_max_retries=1,
            provider_retry_delay_seconds=0,
        ),
    )

    controller.submit("Answer directly.")

    assert adapter.calls == 2
    assert any(event.event_type == "llm_provider_retry" for event in session.events)
    assert any(isinstance(block, ResponseBlock) for block in session.blocks)


def test_controller_does_not_retry_non_retryable_provider_errors() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=NonRetryableProviderFailureAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(
            max_model_turns=2,
            max_tool_calls=1,
            provider_max_retries=3,
            provider_retry_delay_seconds=0,
        ),
    )

    controller.submit("Answer directly.")

    assert not any(event.event_type == "llm_provider_retry" for event in session.events)
    assert any(event.event_type == "llm_provider_error" for event in session.events)


def test_progress_blocks_are_not_replayed_to_model_context() -> None:
    session = SessionStore()
    session.add_block(ProgressSummaryBlock(content="Continuing from previous session."))

    assert session.model_context_blocks() == []


def test_controller_blocks_repeated_think_loops_and_logs_model_metadata() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=RepeatedThinkAdapter(),
        registry=ToolRegistry(build_database_tools()),
        session=session,
        settings=Settings(
            max_model_turns=4,
            max_tool_calls=1,
            max_consecutive_thinks=1,
        ),
    )

    controller.submit("Can you continue where you left off?")

    assert any(isinstance(block, StatusBlock) for block in session.blocks)
    model_actions = [event for event in session.events if event.event_type == "model_action"]
    assert model_actions
    assert model_actions[0].payload["llm"]["model"] == "tiny-test-model"
    assert any(
        event.payload.get("message") == "Blocked repeated think action; waiting for a concrete next step."
        for event in session.events
    )
