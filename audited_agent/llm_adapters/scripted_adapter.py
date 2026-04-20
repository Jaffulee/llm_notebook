from audited_agent.actions import AgentAction, CallToolAction, RespondAction
from audited_agent.llm_adapters.base import LLMProviderAdapter


class ScriptedWikiAdapter(LLMProviderAdapter):
    """Deterministic fallback for local UI testing without a Groq key."""

    def __init__(self) -> None:
        self._step = 0
        self.last_raw_content: str | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        user_request = self._extract_user_request(messages).lower()
        if "employee" in user_request or "design-spec" in user_request or "document" in user_request:
            action = self._docs_action()
            self.last_raw_content = action.model_dump_json()
            return action

        if self._step == 0:
            self._step += 1
            action = CallToolAction(
                tool_name="wiki_quote_search",
                arguments={"query": "When did Japan surrender in World War II?"},
            )
            self.last_raw_content = action.model_dump_json()
            return action
        self._step += 1
        action = RespondAction(
            content=(
                "Japan announced its unconditional surrender on 15 August 1945 and "
                "signed the surrender document on 2 September 1945."
            ),
            support_ids=[],
        )
        self.last_raw_content = action.model_dump_json()
        return action

    def _docs_action(self) -> AgentAction:
        actions: list[AgentAction] = [
            CallToolAction(tool_name="docs_list", arguments={}),
            CallToolAction(tool_name="docs_read", arguments={"path": "design-spec.md"}),
            CallToolAction(tool_name="docs_read", arguments={"path": "employee-profile-JT.txt"}),
            CallToolAction(tool_name="docs_read", arguments={"path": "employee-profile-VB.txt"}),
            RespondAction(
                content=(
                    "The project is a RAG data pipeline for an MCP + Groq documentation "
                    "assistant. Based on the local documents, JT is the stronger fit because "
                    "the profile emphasizes data pipeline ownership, BI delivery, data model "
                    "design, technical documentation, and quality assurance."
                ),
                support_ids=[],
            ),
        ]
        index = min(self._step, len(actions) - 1)
        self._step += 1
        return actions[index]

    def _extract_user_request(self, messages: list[dict[str, str]]) -> str:
        if not messages:
            return ""
        content = messages[-1]["content"]
        marker = "Current audited session context:"
        if marker in content:
            content = content.split(marker, maxsplit=1)[0]
        prefix = "User request:"
        if prefix in content:
            content = content.split(prefix, maxsplit=1)[1]
        return content.strip()
