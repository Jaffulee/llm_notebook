import pytest

from audited_agent.config import Settings
from audited_agent.controller import AgentController
from audited_agent.llm_adapters.base import LLMProviderAdapter
from audited_agent.session import SessionStore
from audited_agent.tools.registry import ToolRegistry
from examples.wiki.tools import build_wiki_tools

pytestmark = pytest.mark.controller


class AlwaysInvalidJsonAdapter(LLMProviderAdapter):
    def next_action(self, messages):
        del messages
        raise ValueError("Groq rejected the model output because it was not valid JSON.")


def test_controller_uses_wiki_fallback_after_action_parse_failures() -> None:
    session = SessionStore()
    controller = AgentController(
        adapter=AlwaysInvalidJsonAdapter(),
        registry=ToolRegistry(build_wiki_tools()),
        session=session,
        settings=Settings(max_model_turns=4, max_tool_calls=2, max_tool_retries=1),
    )

    controller.submit("What does differential geometry study? Give me source quote")

    block_types = [block.block_type for block in session.blocks]
    assert "status" in block_types
    assert "evidence" in block_types
    assert "response" in block_types
    fallback_blocks = [block for block in session.blocks if block.metadata.get("fallback")]
    assert fallback_blocks
