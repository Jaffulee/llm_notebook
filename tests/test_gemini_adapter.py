import pytest

from audited_agent.actions import CallToolAction, FinishAction
from audited_agent.config import Settings
from audited_agent.llm_adapters.catalog import catalog_for_ui
from audited_agent.llm_adapters.base import ProviderRequestError
from audited_agent.llm_adapters.gemini_adapter import GeminiAdapter

pytestmark = pytest.mark.adapter


class DummyResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self) -> dict:
        return self.payload


def test_gemini_adapter_parses_function_call(monkeypatch) -> None:
    def fake_post(url, json, timeout):
        assert "gemini-2.5-flash" in url
        assert json["tools"][0]["functionDeclarations"]
        return DummyResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "call_tool",
                                        "args": {
                                            "tool_name": "db_schema",
                                            "arguments": {},
                                        },
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.gemini_adapter.httpx.post", fake_post)
    adapter = GeminiAdapter(
        Settings(gemini_api_key="key", gemini_model="gemini-2.5-flash")
    )

    action = adapter.next_action(
        [
            {"role": "system", "content": "Use tools."},
            {"role": "user", "content": "List schema."},
        ]
    )

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "db_schema"


def test_gemini_adapter_parses_json_text(monkeypatch) -> None:
    def fake_post(url, json, timeout):
        return DummyResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "{\"action\":\"finish\"}"},
                            ]
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.gemini_adapter.httpx.post", fake_post)
    adapter = GeminiAdapter(Settings(gemini_api_key="key"))

    action = adapter.next_action([{"role": "user", "content": "Finish."}])

    assert isinstance(action, FinishAction)


def test_gemini_adapter_provider_errors_are_not_action_parse_errors(monkeypatch) -> None:
    def fake_post(url, json, timeout):
        return DummyResponse({"error": {"message": "not found"}}, status_code=404)

    monkeypatch.setattr("audited_agent.llm_adapters.gemini_adapter.httpx.post", fake_post)
    adapter = GeminiAdapter(Settings(gemini_api_key="key"))

    try:
        adapter.next_action([{"role": "user", "content": "Finish."}])
    except ProviderRequestError as exc:
        assert "Gemini request failed: 404" in str(exc)
    else:
        raise AssertionError("Expected ProviderRequestError")


def test_gemini_connection_test_uses_function_calling_path(monkeypatch) -> None:
    seen_tools = []

    def fake_post(url, json, timeout):
        seen_tools.append(json.get("tools"))
        return DummyResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "functionCall": {
                                        "name": "respond",
                                        "args": {"content": "Connection OK."},
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.gemini_adapter.httpx.post", fake_post)
    adapter = GeminiAdapter(Settings(gemini_api_key="key"))

    result = adapter.test_connection()

    assert result["ok"] is True
    assert result["action"] == "respond"
    assert seen_tools[0][0]["functionDeclarations"]
    tool_names = {tool["name"] for tool in seen_tools[0][0]["functionDeclarations"]}
    assert "finish" not in tool_names


def test_gemini_catalog_only_lists_text_generate_content_candidates() -> None:
    model_ids = {option["model_id"] for option in catalog_for_ui()["gemini"]}

    assert "gemini-2.5-flash" in model_ids
    assert "gemini-2.5-flash-lite" in model_ids
    assert "gemini-live-2.5-flash-preview" not in model_ids
    assert "gemini-3.1-flash-live-preview" not in model_ids
    assert "gemini-2.5-flash-native-audio-preview-12-2025" not in model_ids
    assert "gemini-2.5-flash-preview-tts" not in model_ids


def test_groq_catalog_excludes_compound_models_without_tool_calling() -> None:
    model_ids = {option["model_id"] for option in catalog_for_ui()["groq"]}

    assert "groq/compound-mini" not in model_ids
    assert "groq/compound" not in model_ids
