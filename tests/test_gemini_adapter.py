from audited_agent.actions import CallToolAction, FinishAction
from audited_agent.config import Settings
from audited_agent.llm_adapters.gemini_adapter import GeminiAdapter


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
