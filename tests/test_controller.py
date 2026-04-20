from audited_agent.blocks import EvidenceBlock, ResponseBlock, UserInputBlock
from audited_agent.actions import CallToolAction, RespondAction
from audited_agent.config import Settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.base import LLMProviderAdapter
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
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
