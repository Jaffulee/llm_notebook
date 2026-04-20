from audited_agent.actions import AgentAction, CallToolAction, RespondAction
from audited_agent.llm_adapters.base import LLMProviderAdapter


class ScriptedWikiAdapter(LLMProviderAdapter):
    """Deterministic fallback for local UI testing without a Groq key."""

    def __init__(self) -> None:
        self._called_tool = False

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        del messages
        if not self._called_tool:
            self._called_tool = True
            return CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "When did Japan surrender in World War II?"},
            )
        return RespondAction(
            content=(
                "Japan announced its unconditional surrender on 15 August 1945 and "
                "signed the surrender document on 2 September 1945."
            ),
            support_ids=[],
        )
