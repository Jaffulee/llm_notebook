from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Condition
from typing import Any
from uuid import uuid4

from audited_agent.actions import (
    ACTION_ADAPTER,
    AgentAction,
    CallToolAction,
    ClarificationAction,
    FinishAction,
    FlagToolOutputAsEvidenceAction,
    RespondAction,
    ThinkAction,
    UnflagToolOutputAsEvidenceAction,
    normalize_action_payload,
)
from audited_agent.llm_adapters.base import LLMProviderAdapter, ProviderRequestError


@dataclass(frozen=True)
class ManualRequest:
    request_id: str
    messages: list[dict[str, str]]
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    provider: str = "manual"
    model: str = "human-manual"

    def model_dump(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "messages": self.messages,
            "created_at": self.created_at.isoformat(),
            "provider": self.provider,
            "model": self.model,
        }


class ManualDecisionStore:
    """Thread-safe handoff between the controller loop and a human/code driver."""

    def __init__(self) -> None:
        self._condition = Condition()
        self._pending_request: ManualRequest | None = None
        self._submitted_actions: dict[str, AgentAction] = {}
        self._cancelled_request_ids: set[str] = set()
        self._closed = False

    @property
    def pending_request(self) -> ManualRequest | None:
        with self._condition:
            return self._pending_request

    def create_request(self, messages: list[dict[str, str]]) -> ManualRequest:
        request = ManualRequest(
            request_id=f"manual_{uuid4().hex[:10]}",
            messages=[dict(message) for message in messages],
        )
        with self._condition:
            if self._closed:
                raise ProviderRequestError("Manual decision store is closed.", retryable=False)
            self._pending_request = request
            self._condition.notify_all()
        return request

    def wait_for_request(
        self,
        *,
        timeout: float | None = None,
        after_request_id: str | None = None,
    ) -> ManualRequest:
        with self._condition:
            found = self._condition.wait_for(
                lambda: self._closed
                or (
                    self._pending_request is not None
                    and self._pending_request.request_id != after_request_id
                ),
                timeout=timeout,
            )
            if not found:
                raise TimeoutError("Timed out waiting for a manual model request.")
            if self._closed:
                raise ProviderRequestError("Manual decision store is closed.", retryable=False)
            if self._pending_request is None:  # pragma: no cover - defensive against spurious wakeups.
                raise TimeoutError("No pending manual model request is available.")
            return self._pending_request

    def wait_for_action(self, request_id: str, *, timeout: float | None = None) -> AgentAction:
        with self._condition:
            found = self._condition.wait_for(
                lambda: self._closed
                or request_id in self._submitted_actions
                or request_id in self._cancelled_request_ids,
                timeout=timeout,
            )
            if not found:
                raise TimeoutError(f"Timed out waiting for manual action for {request_id}.")
            if self._closed or request_id in self._cancelled_request_ids:
                raise ProviderRequestError(f"Manual request {request_id} was cancelled.", retryable=False)
            action = self._submitted_actions.pop(request_id)
            if self._pending_request and self._pending_request.request_id == request_id:
                self._pending_request = None
            self._condition.notify_all()
            return action

    def submit_action(self, request_id: str, action: AgentAction | dict[str, Any]) -> AgentAction:
        parsed_action = (
            action if not isinstance(action, dict) else ACTION_ADAPTER.validate_python(normalize_action_payload(action))
        )
        with self._condition:
            if self._closed:
                raise ProviderRequestError("Manual decision store is closed.", retryable=False)
            if self._pending_request is None or self._pending_request.request_id != request_id:
                raise ValueError(f"No pending manual request with id {request_id}.")
            self._submitted_actions[request_id] = parsed_action
            self._condition.notify_all()
        return parsed_action

    def submit_think(self, request_id: str, content: str) -> ThinkAction:
        return self.submit_action(request_id, ThinkAction(content=content))  # type: ignore[return-value]

    def submit_call_tool(self, request_id: str, tool_name: str, arguments: dict[str, Any] | None = None) -> CallToolAction:
        return self.submit_action(  # type: ignore[return-value]
            request_id,
            CallToolAction(tool_name=tool_name, arguments=arguments or {}),
        )

    def submit_flag_evidence(
        self,
        request_id: str,
        evidence_ids: list[str],
    ) -> FlagToolOutputAsEvidenceAction:
        return self.submit_action(  # type: ignore[return-value]
            request_id,
            FlagToolOutputAsEvidenceAction(evidence_ids=evidence_ids),
        )

    def submit_unflag_evidence(
        self,
        request_id: str,
        evidence_ids: list[str],
    ) -> UnflagToolOutputAsEvidenceAction:
        return self.submit_action(  # type: ignore[return-value]
            request_id,
            UnflagToolOutputAsEvidenceAction(evidence_ids=evidence_ids),
        )

    def submit_respond(
        self,
        request_id: str,
        content: str,
        support_ids: list[str] | None = None,
    ) -> RespondAction:
        return self.submit_action(  # type: ignore[return-value]
            request_id,
            RespondAction(content=content, support_ids=support_ids or []),
        )

    def submit_clarification(self, request_id: str, content: str) -> ClarificationAction:
        return self.submit_action(request_id, ClarificationAction(content=content))  # type: ignore[return-value]

    def submit_finish(
        self,
        request_id: str,
        content: str | None = None,
        support_ids: list[str] | None = None,
    ) -> FinishAction:
        return self.submit_action(  # type: ignore[return-value]
            request_id,
            FinishAction(content=content, support_ids=support_ids or []),
        )

    def cancel(self, request_id: str | None = None) -> None:
        with self._condition:
            target_id = request_id or (self._pending_request.request_id if self._pending_request else None)
            if target_id:
                self._cancelled_request_ids.add(target_id)
            self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    def reset(self) -> None:
        with self._condition:
            self._pending_request = None
            self._submitted_actions.clear()
            self._cancelled_request_ids.clear()
            self._closed = False
            self._condition.notify_all()


class ManualAdapter(LLMProviderAdapter):
    model = "human-manual"

    def __init__(self, store: ManualDecisionStore | None = None, *, action_timeout: float | None = None) -> None:
        self.store = store or ManualDecisionStore()
        self.action_timeout = action_timeout
        self.last_manual_request_id: str | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        request = self.store.create_request(messages)
        self.last_manual_request_id = request.request_id
        self.last_raw_content = f"Manual request pending: {request.request_id}"
        try:
            action = self.store.wait_for_action(request.request_id, timeout=self.action_timeout)
        except TimeoutError as exc:
            raise ProviderRequestError(str(exc), retryable=False) from exc
        self.last_raw_content = action.model_dump_json()
        return action
