from abc import ABC, abstractmethod

from audited_agent.actions import AgentAction


class LLMProviderAdapter(ABC):
    @abstractmethod
    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        raise NotImplementedError
