from dataclasses import dataclass


@dataclass(frozen=True)
class ModelOption:
    model_id: str
    label: str
    note: str = ""


MODEL_CATALOG: dict[str, list[ModelOption]] = {
    "groq": [
        ModelOption("llama-3.3-70b-versatile", "Llama 3.3 70B Versatile"),
        ModelOption("llama-3.1-8b-instant", "Llama 3.1 8B Instant"),
        ModelOption("meta-llama/llama-4-scout-17b-16e-instruct", "Llama 4 Scout 17B"),
        ModelOption("qwen/qwen3-32b", "Qwen 3 32B"),
        ModelOption("openai/gpt-oss-20b", "GPT OSS 20B"),
        ModelOption("openai/gpt-oss-120b", "GPT OSS 120B"),
    ],
    "gemini": [
        ModelOption("gemini-2.5-flash", "Gemini 2.5 Flash", "Free tier, generateContent"),
        ModelOption("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite", "Free tier, generateContent"),
        ModelOption("gemini-2.5-pro", "Gemini 2.5 Pro", "Free tier, generateContent"),
        ModelOption("gemini-3-flash-preview", "Gemini 3 Flash Preview", "Free tier, preview"),
        ModelOption(
            "gemini-3.1-flash-lite-preview",
            "Gemini 3.1 Flash-Lite Preview",
            "Free tier, preview",
        ),
    ],
    "claude": [
        ModelOption(
            "claude-sonnet-4-6",
            "Claude Sonnet 4.6",
            "PAID: uses Anthropic credits ($3 input / $15 output per MTok)",
        ),
        ModelOption(
            "claude-haiku-4-5-20251001",
            "Claude Haiku 4.5",
            "PAID: uses Anthropic credits ($1 input / $5 output per MTok)",
        ),
        ModelOption(
            "claude-opus-4-7",
            "Claude Opus 4.7",
            "PAID: uses Anthropic credits ($5 input / $25 output per MTok)",
        ),
    ],
    "manual": [
        ModelOption(
            "human-manual",
            "Manual Human",
            "Dev: you act as the LLM; no provider credits used",
        ),
    ],
}

UNSUPPORTED_TOOL_CALLING_MODELS = {
    "groq/compound-mini",
    "groq/compound",
}


def catalog_for_ui() -> dict[str, list[dict[str, str]]]:
    return {
        provider: [
            {"model_id": option.model_id, "label": option.label, "note": option.note}
            for option in options
        ]
        for provider, options in MODEL_CATALOG.items()
    }


def provider_label(provider: str) -> str:
    return {
        "groq": "Groq",
        "gemini": "Gemini",
        "claude": "Claude",
        "manual": "Manual",
        "demo": "Demo",
    }.get(provider, provider)


def default_model_for_provider(provider: str) -> str:
    options = MODEL_CATALOG.get(provider) or []
    return options[0].model_id if options else "demo"


def is_known_unsupported_model(model: str) -> bool:
    return model in UNSUPPORTED_TOOL_CALLING_MODELS
