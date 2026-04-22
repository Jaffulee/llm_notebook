import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class BaseAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str


class ThinkAction(BaseAction):
    action: Literal["think"] = "think"
    content: str


class SearchToolsAction(BaseAction):
    action: Literal["search_tools"] = "search_tools"
    query: str | None = None
    group: str | None = None


class CallToolAction(BaseAction):
    action: Literal["call_tool"] = "call_tool"
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class FlagToolOutputAsEvidenceAction(BaseAction):
    action: Literal["flag_tool_output_as_evidence"] = "flag_tool_output_as_evidence"
    evidence_ids: list[str]


class UnflagToolOutputAsEvidenceAction(BaseAction):
    action: Literal["unflag_tool_output_as_evidence"] = "unflag_tool_output_as_evidence"
    evidence_ids: list[str]


class RespondAction(BaseAction):
    action: Literal["respond"] = "respond"
    content: str
    support_ids: list[str] = Field(default_factory=list)


class ClarificationAction(BaseAction):
    action: Literal["clarification"] = "clarification"
    content: str


class FinishAction(BaseAction):
    action: Literal["finish"] = "finish"
    content: str | None = None
    support_ids: list[str] = Field(default_factory=list)


AgentAction = (
    ThinkAction
    | SearchToolsAction
    | CallToolAction
    | FlagToolOutputAsEvidenceAction
    | UnflagToolOutputAsEvidenceAction
    | RespondAction
    | ClarificationAction
    | FinishAction
)

ACTION_ADAPTER: TypeAdapter[AgentAction] = TypeAdapter(AgentAction)

FRAMEWORK_ACTIONS = {
    "think",
    "search_tools",
    "call_tool",
    "flag_tool_output_as_evidence",
    "unflag_tool_output_as_evidence",
    "respond",
    "clarification",
    "finish",
}


def parse_action_json(content: str) -> AgentAction:
    """Parse a model response into one strict action object."""
    data = _loads_action_json(content)
    data = normalize_action_payload(data)
    return ACTION_ADAPTER.validate_python(data)


def normalize_action_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Accept {"action": "tool_name", "arguments": {...}} as call_tool shorthand.

    Some general-purpose models interpret the tool name itself as the action.
    The framework action remains call_tool; this normalizer makes the controller
    more tolerant without weakening the downstream schema.
    """
    if "name" in data and "action" not in data:
        name = data.get("name")
        arguments = data.get("arguments", {})
        if name in FRAMEWORK_ACTIONS:
            if isinstance(arguments, dict):
                return {"action": name, **arguments}
            return {"action": name}
        return {
            "action": "call_tool",
            "tool_name": name,
            "arguments": arguments if isinstance(arguments, dict) else {},
        }

    data = _normalize_flattened_call_tool(data)
    action = data.get("action")
    if not isinstance(action, str) or action in FRAMEWORK_ACTIONS:
        return data
    if "tool_name" in data:
        return data
    return {
        "action": "call_tool",
        "tool_name": action,
        "arguments": data.get("arguments", {}),
    }


def _normalize_flattened_call_tool(data: dict[str, Any]) -> dict[str, Any]:
    """Move near-miss top-level tool arguments into call_tool.arguments.

    Models sometimes produce {"action":"call_tool","tool_name":"x","query":"..."}
    even after seeing the canonical nested shape. Treating that as recoverable
    avoids wasting correction turns while keeping framework actions strict.
    """
    if data.get("action") != "call_tool" or "tool_name" not in data:
        return data

    reserved = {"action", "tool_name", "arguments"}
    extras = {key: value for key, value in data.items() if key not in reserved}
    if not extras:
        return data

    arguments = data.get("arguments", {})
    if not isinstance(arguments, dict):
        arguments = {}
    normalised = {key: value for key, value in data.items() if key in reserved}
    normalised["arguments"] = {**arguments, **extras}
    return normalised


def _loads_action_json(content: str) -> dict[str, Any]:
    stripped = content.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)

    try:
        parsed = _json_loads_model_action(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if not match:
            raise
        parsed = _json_loads_model_action(match.group(0))

    if not isinstance(parsed, dict):
        raise ValueError("Model action must be a JSON object.")
    return parsed


def _json_loads_model_action(content: str) -> Any:
    decoder = json.JSONDecoder(strict=False)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        stripped = content.lstrip()
        parsed, _ = decoder.raw_decode(stripped)
        return parsed
