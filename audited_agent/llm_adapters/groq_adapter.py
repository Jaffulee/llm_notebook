import ast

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
        self.last_raw_content: str | None = None

    def next_action(self, messages: list[dict[str, str]]) -> AgentAction:
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0,
                response_format={"type": "json_object"},
            )
        except BadRequestError as exc:
            recovered_action = self._recover_failed_generation(exc)
            if recovered_action is not None:
                return recovered_action
            if "output_parse_failed" in str(exc) or "tool_use_failed" in str(exc):
                raise ValueError(
                    "Groq rejected the model output because it did not match the requested action format. "
                    f"Provider details: {exc}"
                ) from exc
            raise
        content = response.choices[0].message.content or ""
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
