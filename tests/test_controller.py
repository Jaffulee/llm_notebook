from audited_agent.blocks import EvidenceBlock, ResponseBlock, UserInputBlock
from audited_agent.config import Settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.scripted_adapter import ScriptedWikiAdapter
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from examples.wiki.tools import build_wiki_tools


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
