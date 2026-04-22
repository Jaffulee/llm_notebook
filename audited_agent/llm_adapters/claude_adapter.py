import json
from typing import Any

import httpx

from audited_agent.actions import AgentAction, parse_action_json
from audited_agent.config import Settings
from audited_agent.llm_adapters.base import LLMProviderAdapter, ProviderRequestError
from audited_agent.llm_adapters.groq_adapter import FRAMEWORK_ACTION_TOOLS


class ClaudeAdapter(LLMProviderAdapter):
    def __init__(self, settings: Settings, model: str | None = None) -> None:
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for ClaudeAdapter.")
        self.api_key = settings.anthropic_api_key
        self.model = model or settings.claude_model
        self.max_tokens = settings.claude_max_tokens
        self.last_raw_content: str | None = None
        self.last_exposition: str | None = None
        self.last_usage: dict[str, Any] | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=self._payload(messages),
            timeout=60,
        )
        if response.status_code >= 400:
            raise ProviderRequestError(
                f"Claude request failed: {response.status_code} {response.text}",
                status_code=response.status_code,
                retryable=response.status_code in {429, 500, 502, 503, 504},
            )
        data = response.json()
        self.last_usage = data.get("usage")
        content = self._extract_action_content(data)
        self.last_raw_content = content
        return parse_action_json(content)

    def test_connection(self) -> dict[str, Any]:
        try:
            action = self.next_action(
                [
                    {
                        "role": "system",
                        "content": "Use one framework action. Return respond for this health check.",
                    },
                    {"role": "user", "content": "Reply with a short connection-test response."},
                ]
            )
        except Exception as exc:
            return {
                "ok": False,
                "provider": "claude",
                "model": self.model,
                "paid": True,
                "error": str(exc),
            }
        return {
            "ok": True,
            "provider": "claude",
            "model": self.model,
            "paid": True,
            "message": "Claude connection ok. This provider uses paid Anthropic credits.",
            "action": action.action,
            "usage": self.last_usage,
        }

    def _payload(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        system_text = "\n\n".join(
            message["content"] for message in messages if message["role"] == "system"
        )
        user_text = "\n\n".join(
            f"{message['role'].title()}:\n{message['content']}"
            for message in messages
            if message["role"] != "system"
        )
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": user_text}],
            "tools": _claude_tools(),
            "tool_choice": {"type": "any"},
        }
        if system_text:
            payload["system"] = system_text
        return payload

    def _extract_action_content(self, data: dict[str, Any]) -> str:
        texts: list[str] = []
        for part in data.get("content", []):
            if part.get("type") == "tool_use":
                payload = {
                    "name": part.get("name"),
                    "arguments": part.get("input", {}),
                }
                return json.dumps(payload)
            if part.get("type") == "text":
                texts.append(str(part.get("text", "")))
        content = "\n".join(texts).strip()
        self.last_exposition = content or None
        if not content:
            raise ValueError(f"Claude response did not include text or tool_use: {data}")
        return content


def _claude_tools() -> list[dict[str, Any]]:
    tools: list[dict[str, Any]] = []
    for tool in FRAMEWORK_ACTION_TOOLS:
        function = tool["function"]
        tools.append(
            {
                "name": function["name"],
                "description": function["description"],
                "input_schema": function["parameters"],
            }
        )
    return tools
