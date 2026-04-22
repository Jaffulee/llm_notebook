import pytest

from audited_agent.actions import CallToolAction, FinishAction
from audited_agent.config import Settings
from audited_agent.llm_adapters.catalog import catalog_for_ui
from audited_agent.llm_adapters.claude_adapter import ClaudeAdapter
from audited_agent.llm_adapters.base import ProviderRequestError

pytestmark = pytest.mark.adapter


class DummyResponse:
    def __init__(self, payload: dict, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self) -> dict:
        return self.payload


def test_claude_adapter_parses_tool_use_and_records_usage(monkeypatch) -> None:
    def fake_post(url, headers, json, timeout):
        assert url == "https://api.anthropic.com/v1/messages"
        assert headers["anthropic-version"] == "2023-06-01"
        assert json["tools"][0]["name"] == "think"
        assert json["tool_choice"] == {"type": "any"}
        return DummyResponse(
            {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "call_tool",
                        "input": {"tool_name": "db_schema", "arguments": {}},
                    }
                ],
                "usage": {"input_tokens": 123, "output_tokens": 12},
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.claude_adapter.httpx.post", fake_post)
    adapter = ClaudeAdapter(Settings(anthropic_api_key="key", claude_model="claude-sonnet-4-6"))

    action = adapter.next_action([{"role": "user", "content": "List schema."}])

    assert isinstance(action, CallToolAction)
    assert action.tool_name == "db_schema"
    assert adapter.last_usage == {"input_tokens": 123, "output_tokens": 12}


def test_claude_adapter_parses_json_text(monkeypatch) -> None:
    def fake_post(url, headers, json, timeout):
        return DummyResponse(
            {
                "content": [{"type": "text", "text": "{\"action\":\"finish\"}"}],
                "usage": {"input_tokens": 10, "output_tokens": 3},
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.claude_adapter.httpx.post", fake_post)
    adapter = ClaudeAdapter(Settings(anthropic_api_key="key"))

    action = adapter.next_action([{"role": "user", "content": "Finish."}])

    assert isinstance(action, FinishAction)


def test_claude_adapter_provider_errors_are_retryable_for_429(monkeypatch) -> None:
    def fake_post(url, headers, json, timeout):
        return DummyResponse({"error": {"message": "rate limit"}}, status_code=429)

    monkeypatch.setattr("audited_agent.llm_adapters.claude_adapter.httpx.post", fake_post)
    adapter = ClaudeAdapter(Settings(anthropic_api_key="key"))

    try:
        adapter.next_action([{"role": "user", "content": "Finish."}])
    except ProviderRequestError as exc:
        assert exc.status_code == 429
        assert exc.retryable is True
    else:
        raise AssertionError("Expected ProviderRequestError")


def test_claude_connection_test_flags_paid_usage(monkeypatch) -> None:
    def fake_post(url, headers, json, timeout):
        tool_names = {tool["name"] for tool in json["tools"]}
        assert "finish" not in tool_names
        return DummyResponse(
            {
                "content": [{"type": "tool_use", "name": "respond", "input": {"content": "Connection OK."}}],
                "usage": {"input_tokens": 20, "output_tokens": 5},
            }
        )

    monkeypatch.setattr("audited_agent.llm_adapters.claude_adapter.httpx.post", fake_post)
    adapter = ClaudeAdapter(Settings(anthropic_api_key="key"))

    result = adapter.test_connection()

    assert result["ok"] is True
    assert result["paid"] is True
    assert result["usage"] == {"input_tokens": 20, "output_tokens": 5}


def test_claude_catalog_flags_paid_credit_usage() -> None:
    options = catalog_for_ui()["claude"]

    assert any(option["model_id"] == "claude-sonnet-4-6" for option in options)
    assert all("PAID: uses Anthropic credits" in option["note"] for option in options)
