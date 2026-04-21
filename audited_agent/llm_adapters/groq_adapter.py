import ast
import json
from typing import Any

from groq import BadRequestError, Groq

from audited_agent.actions import AgentAction, parse_action_json
from audited_agent.config import Settings
from audited_agent.llm_adapters.base import LLMProviderAdapter


class GroqAdapter(LLMProviderAdapter):
    def __init__(self, settings: Settings, model: str | None = None) -> None:
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is required for GroqAdapter.")
        self.model = model or settings.groq_model
        self.client = Groq(api_key=settings.groq_api_key)
        self.last_raw_content: str | None = None
        self.last_exposition: str | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                tools=FRAMEWORK_ACTION_TOOLS,
                tool_choice="required",
            )
        except BadRequestError as exc:
            response = self._retry_or_raise_with_auto_tool_choice(exc, messages)
        message = response.choices[0].message
        self.last_exposition = message.content or None

        if message.tool_calls:
            tool_call = message.tool_calls[0]
            raw_arguments = getattr(tool_call.function, "arguments", "") or "{}"
            payload = {
                "name": tool_call.function.name,
                "arguments": _safe_json_loads(raw_arguments),
            }
            content = json.dumps(payload)
            self.last_raw_content = content
            return parse_action_json(content)

        content = message.content or ""
        self.last_raw_content = content
        return parse_action_json(content)

    def _recover_failed_generation(self, exc: BadRequestError) -> AgentAction | None:
        raw = str(exc)
        marker = " - "
        if marker not in raw:
            return None
        try:
            payload = ast.literal_eval(raw.split(marker, maxsplit=1)[1])
            failed_generation = payload.get("error", {}).get("failed_generation")
            if not failed_generation:
                return None
            self.last_raw_content = failed_generation
            return parse_action_json(failed_generation)
        except Exception:
            return None

    def _retry_or_raise_with_auto_tool_choice(
        self, exc: BadRequestError, messages: list[dict[str, str]]
    ) -> Any:
        if "tool_choice" in str(exc) and "required" in str(exc):
            return self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                tools=FRAMEWORK_ACTION_TOOLS,
                tool_choice="auto",
            )
        recovered_action = self._recover_failed_generation(exc)
        if recovered_action is not None:
            return _RecoveredActionResponse(recovered_action)
        if "output_parse_failed" in str(exc) or "tool_use_failed" in str(exc):
            raise ValueError(
                "Groq rejected the model output because it did not match the requested action format. "
                f"Provider details: {exc}"
            ) from exc
        raise exc


class _RecoveredActionResponse:
    def __init__(self, action: AgentAction) -> None:
        self.choices = [_RecoveredActionChoice(action)]


class _RecoveredActionChoice:
    def __init__(self, action: AgentAction) -> None:
        self.message = _RecoveredActionMessage(action)


class _RecoveredActionMessage:
    def __init__(self, action: AgentAction) -> None:
        self.content = action.model_dump_json()
        self.tool_calls = None


def _safe_json_loads(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


FRAMEWORK_ACTION_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "think",
            "description": "Emit a short user-visible progress summary.",
            "parameters": {
                "type": "object",
                "properties": {"content": {"type": "string"}},
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_tools",
            "description": "Request summarized metadata for available tools.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "group": {"type": "string"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "call_tool",
            "description": "Request execution of an audited registered tool.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tool_name": {"type": "string"},
                    "arguments": {"type": "object"},
                },
                "required": ["tool_name", "arguments"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "flag_tool_output_as_evidence",
            "description": "Mark one or more evidence blocks as final support for the response.",
            "parameters": {
                "type": "object",
                "properties": {
                    "evidence_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    }
                },
                "required": ["evidence_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "respond",
            "description": "Provide a final user-facing response with evidence support IDs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "support_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clarification",
            "description": "Ask the user a clarification question.",
            "parameters": {
                "type": "object",
                "properties": {"content": {"type": "string"}},
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Finish the current loop, optionally with final text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "support_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [],
            },
        },
    },
]
