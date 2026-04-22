import json
import re

import pytest

from audited_agent.actions import (
    CallToolAction,
    FlagToolOutputAsEvidenceAction,
    RespondAction,
    SearchToolsAction,
    ThinkAction,
    UnflagToolOutputAsEvidenceAction,
)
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

pytestmark = pytest.mark.controller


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


class SearchToolsPlaceholderGroupAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return SearchToolsAction(query="what you need", group="optional_group")
        context = json.loads(messages[-1]["content"].split("Current audited session context:\n", 1)[1])
        compact_tools = context["available_tool_summaries"]
        assert compact_tools
        assert "full_description" not in compact_tools[0]
        assert "return_schema" in compact_tools[0]
        tools = context["recent_observations"][-1]["tools"]
        assert tools
        assert any(tool["name"] == "wiki_search_pages" for tool in tools)
        assert any("full_description" in tool for tool in tools)
        assert any("output_examples" in tool for tool in tools)
        return RespondAction(content="Done.")


class DuplicateEvidenceFlagAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "What does differential geometry study?"},
            )
        evidence_id = self._latest_evidence_id(messages)
        return FlagToolOutputAsEvidenceAction(evidence_ids=[evidence_id])

    def _latest_evidence_id(self, messages) -> str:
        content = messages[-1]["content"]
        matches = re.findall(r'"block_id":\s*"(ev_[^"]+)"', content)
        if not matches:
            raise AssertionError("Expected evidence id in model context")
        return matches[-1]


class MultipleEvidenceFlagAdapter(LLMProviderAdapter):
    def __init__(self) -> None:
        self.calls = 0

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "What does differential geometry study?"},
            )
        if self.calls == 2:
            return CallToolAction(
                tool_name="wiki_char_span",
                arguments={"start_char": 0, "end_char": 80},
            )
        if self.calls == 3:
            return FlagToolOutputAsEvidenceAction(evidence_ids=self._evidence_ids(messages))
        return RespondAction(content="Done.")

    def _evidence_ids(self, messages) -> list[str]:
        content = messages[-1]["content"]
        matches = re.findall(r'"block_id":\s*"(ev_[^"]+)"', content)
        if len(matches) < 2:
            raise AssertionError("Expected at least two evidence ids in model context")
        return matches[-2:]


class UnflagEvidenceAdapter(MultipleEvidenceFlagAdapter):
    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "What does differential geometry study?"},
            )
        if self.calls == 2:
            return CallToolAction(
                tool_name="wiki_char_span",
                arguments={"start_char": 0, "end_char": 80},
            )
        evidence_ids = self._evidence_ids(messages)
        if self.calls == 3:
            return FlagToolOutputAsEvidenceAction(evidence_ids=evidence_ids)
        if self.calls == 4:
            return UnflagToolOutputAsEvidenceAction(evidence_ids=[evidence_ids[0]])
        return RespondAction(content="Done.")


class UnsupportedResponseAdapter(LLMProviderAdapter):
    def next_action(self, messages):
        return RespondAction(content="Unsupported answer.")


class InlineEvidenceResponseAdapter(LLMProviderAdapter):
    def __init__(self, malformed: bool = False) -> None:
        self.calls = 0
        self.malformed = malformed

    def next_action(self, messages):
        self.calls += 1
        if self.calls == 1:
            return CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "What does differential geometry study?"},
            )
        evidence_id = self._latest_evidence_id(messages)
        content = f"Differential geometry studies smooth spaces {{{{ev:{evidence_id}}}}}."
        if self.malformed:
            content += " Broken marker {{ evidence:ev_missing }} and unknown {{ev:ev_missing}}."
        return RespondAction(content=content)

    def _latest_evidence_id(self, messages) -> str:
        content = messages[-1]["content"]
        matches = re.findall(r'"block_id":\s*"(ev_[^"]+)"', content)
        if not matches:
            raise AssertionError("Expected evidence id in model context")
        return matches[-1]


def test_controller_creates_user_evidence_and_response_blocks() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=ScriptedWikiAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2),
    )

    controller.submit("What does differential geometry study?")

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


def test_progress_blocks_are_replayed_to_model_context() -> None:
    session = SessionStore()
    session.add_block(ProgressSummaryBlock(content="Continuing from previous session."))

    assert session.model_context_blocks()[0]["block_type"] == "progress"
    assert session.model_context_blocks()[0]["content"] == "Continuing from previous session."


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


def test_search_tools_placeholder_group_returns_available_tools() -> None:
    session = SessionStore()
    adapter = SearchToolsPlaceholderGroupAdapter()
    controller = AgentController(
        adapter=adapter,
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=3, max_tool_calls=1),
    )

    controller.submit("What tools are available?")

    assert adapter.calls == 2
    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))
    assert response.content == "Done."


def test_controller_converts_duplicate_evidence_flag_to_response() -> None:
    session = SessionStore()
    adapter = DuplicateEvidenceFlagAdapter()
    controller = AgentController(
        adapter=adapter,
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=6, max_tool_calls=2),
    )

    controller.submit("What does differential geometry study?")

    responses = [block for block in session.blocks if isinstance(block, ResponseBlock)]
    evidence_events = [
        event.payload
        for event in session.events
        if event.event_type == "evidence_flagged"
    ]

    assert adapter.calls == 3
    assert len(responses) == 1
    assert responses[0].metadata["action"] == "auto_response_after_duplicate_evidence_flag"
    assert responses[0].support_ids
    assert "SQL" not in responses[0].content
    assert "query result" not in responses[0].content.lower()
    assert "selected evidence" in responses[0].content
    assert any(payload["evidence_ids"] for payload in evidence_events)
    assert not any(
        "Waiting for model action, turn 4" in json.dumps(event.payload)
        for event in session.events
    )


def test_controller_can_flag_multiple_evidence_blocks() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=MultipleEvidenceFlagAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=6, max_tool_calls=3),
    )

    controller.submit("Use two sources.")

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert len(response.support_ids) == 2
    assert len([block for block in session.evidence_blocks() if block.final_evidence_support]) == 2


def test_controller_can_unflag_evidence_before_response() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=UnflagEvidenceAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=7, max_tool_calls=3),
    )

    controller.submit("Use two sources, then remove one.")

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))
    flagged = [block.block_id for block in session.evidence_blocks() if block.final_evidence_support]

    assert len(response.support_ids) == 1
    assert response.support_ids == flagged
    assert any(event.event_type == "evidence_unflagged" for event in session.events)


def test_force_evidence_blocks_unsupported_response() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=UnsupportedResponseAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=1, max_tool_calls=1, force_evidence=True),
    )

    controller.submit("Answer without evidence.")

    assert not any(isinstance(block, ResponseBlock) for block in session.blocks)
    assert any(isinstance(block, StatusBlock) for block in session.blocks)


def test_force_evidence_allows_explicit_supported_response() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=MultipleEvidenceFlagAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=6, max_tool_calls=3, force_evidence=True),
    )

    controller.submit("Use two sources.")

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert len(response.support_ids) == 2


def test_controller_adds_valid_inline_evidence_refs_to_support_ids() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=InlineEvidenceResponseAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2, force_evidence=True),
    )

    controller.submit("Answer with inline evidence.")

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))

    assert response.support_ids
    assert response.metadata["inline_evidence"]["valid_inline_support_ids"] == response.support_ids
    assert not response.metadata["inline_evidence"]["unknown_inline_support_ids"]
    assert not response.metadata["inline_evidence"]["malformed_inline_evidence_tags"]


def test_controller_records_malformed_and_unknown_inline_evidence_refs() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=InlineEvidenceResponseAdapter(malformed=True),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2),
    )

    controller.submit("Answer with bad inline evidence.")

    response = next(block for block in session.blocks if isinstance(block, ResponseBlock))
    inline = response.metadata["inline_evidence"]

    assert response.support_ids
    assert inline["unknown_inline_support_ids"] == ["ev_missing"]
    assert inline["malformed_inline_evidence_tags"] == ["{{ evidence:ev_missing }}"]
    assert any(event.event_type == "inline_evidence_validation" for event in session.events)
