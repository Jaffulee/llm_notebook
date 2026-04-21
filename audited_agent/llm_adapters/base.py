from abc import ABC, abstractmethod

from audited_agent.actions import AgentAction


class LLMProviderAdapter(ABC):
    last_raw_content: str | None = None

    @abstractmethod
    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        raise NotImplementedError


class ProviderRequestError(RuntimeError):
    """Raised when the provider request itself fails before action parsing."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
