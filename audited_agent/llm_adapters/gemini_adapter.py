import json
from typing import Any

import httpx

from audited_agent.actions import AgentAction, parse_action_json
from audited_agent.config import Settings
from audited_agent.llm_adapters.base import LLMProviderAdapter, ProviderRequestError
from audited_agent.llm_adapters.groq_adapter import FRAMEWORK_ACTION_TOOLS


class GeminiAdapter(LLMProviderAdapter):
    def __init__(self, settings: Settings, model: str | None = None) -> None:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required for GeminiAdapter.")
        self.api_key = settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.last_raw_content: str | None = None
        self.last_exposition: str | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        payload = self._payload(messages)
        response = httpx.post(
            self._url(),
            json=payload,
            timeout=60,
        )
        if response.status_code >= 400:
            raise ProviderRequestError(
                f"Gemini request failed: {response.status_code} {response.text}",
                status_code=response.status_code,
                retryable=response.status_code in {429, 500, 502, 503, 504},
            )
        data = response.json()
        content = self._extract_action_content(data)
        self.last_raw_content = content
        return parse_action_json(content)

    def test_connection(self) -> dict[str, Any]:
        try:
            action = self.next_action(
                [
                    {
                        "role": "system",
                        "content": (
                            "Use one framework action. Return respond for this health check."
                        ),
                    },
                    {"role": "user", "content": "Reply with a short connection-test response."},
                ]
            )
        except Exception as exc:
            return {
                "ok": False,
                "provider": "gemini",
                "model": self.model,
                "error": str(exc),
            }
        return {
            "ok": True,
            "provider": "gemini",
            "model": self.model,
            "action": action.action,
        }

    def _url(self) -> str:
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )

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
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "tools": [{"functionDeclarations": _gemini_function_declarations()}],
            "toolConfig": {
                "functionCallingConfig": {
                    "mode": "ANY",
                    "allowedFunctionNames": [
                        tool["function"]["name"] for tool in FRAMEWORK_ACTION_TOOLS
                    ],
                }
            },
            "generationConfig": {"temperature": 0},
        }
        if system_text:
            payload["systemInstruction"] = {"parts": [{"text": system_text}]}
        return payload

    def _extract_action_content(self, data: dict[str, Any]) -> str:
        parts = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [])
        )
        texts: list[str] = []
        for part in parts:
            function_call = part.get("functionCall")
            if function_call:
                payload = {
                    "name": function_call.get("name"),
                    "arguments": function_call.get("args", {}),
                }
                return json.dumps(payload)
            if "text" in part:
                texts.append(str(part["text"]))
        content = "\n".join(texts).strip()
        self.last_exposition = content or None
        if not content:
            raise ValueError(f"Gemini response did not include text or functionCall: {data}")
        return content


def _gemini_function_declarations() -> list[dict[str, Any]]:
    declarations: list[dict[str, Any]] = []
    for tool in FRAMEWORK_ACTION_TOOLS:
        function = tool["function"]
        declarations.append(
            {
                "name": function["name"],
                "description": function["description"],
                "parameters": _clean_schema(function["parameters"]),
            }
        )
    return declarations


def _clean_schema(schema: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(schema)
    schema_type = cleaned.get("type")
    if isinstance(schema_type, str):
        cleaned["type"] = {
            "object": "OBJECT",
            "array": "ARRAY",
            "string": "STRING",
            "integer": "INTEGER",
            "number": "NUMBER",
            "boolean": "BOOLEAN",
        }.get(schema_type, schema_type)
    if cleaned.get("type") == "OBJECT" and "properties" not in cleaned:
        cleaned["properties"] = {}
    properties = cleaned.get("properties")
    if isinstance(properties, dict):
        cleaned["properties"] = {
            name: _clean_schema(value) if isinstance(value, dict) else value
            for name, value in properties.items()
        }
    items = cleaned.get("items")
    if isinstance(items, dict):
        cleaned["items"] = _clean_schema(items)
    return cleaned
