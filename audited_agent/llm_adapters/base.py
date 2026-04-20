from abc import ABC, abstractmethod

from audited_agent.actions import AgentAction


class LLMProviderAdapter(ABC):
    last_raw_content: str | None = None

    @abstractmethod
    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        raise NotImplementedError
