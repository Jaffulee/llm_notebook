from groq import BadRequestError, Groq

from audited_agent.actions import AgentAction, parse_action_json
from audited_agent.config import Settings
from audited_agent.llm_adapters.base import LLMProviderAdapter


class GroqAdapter(LLMProviderAdapter):
    def __init__(self, settings: Settings) -> None:
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is required for GroqAdapter.")
        self.model = settings.groq_model
        self.client = Groq(api_key=settings.groq_api_key)

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                response_format={"type": "json_object"},
            )
        except BadRequestError as exc:
            if "output_parse_failed" in str(exc):
                raise ValueError(
                    "Groq rejected the model output because it was not valid JSON. "
                    f"Provider details: {exc}"
                ) from exc
            raise
        content = response.choices[0].message.content or ""
        return parse_action_json(content)
