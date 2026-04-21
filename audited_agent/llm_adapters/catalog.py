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
        ModelOption("groq/compound-mini", "Groq Compound Mini"),
        ModelOption("groq/compound", "Groq Compound"),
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
        ModelOption(
            "gemini-2.5-flash-lite-preview-09-2025",
            "Gemini 2.5 Flash-Lite Preview 09-2025",
            "Free tier, preview",
        ),
        ModelOption("gemini-2.0-flash", "Gemini 2.0 Flash", "Free tier, deprecated June 1 2026"),
        ModelOption(
            "gemini-3.1-flash-live-preview",
            "Gemini 3.1 Flash Live Preview",
            "Free tier, Live API model; may not work with generateContent",
        ),
        ModelOption(
            "gemini-2.5-flash-native-audio-preview-12-2025",
            "Gemini 2.5 Flash Native Audio Preview",
            "Free tier, Live API native audio",
        ),
        ModelOption(
            "gemini-3.1-flash-tts-preview",
            "Gemini 3.1 Flash TTS Preview",
            "Free tier, TTS",
        ),
        ModelOption(
            "gemini-2.5-flash-preview-tts",
            "Gemini 2.5 Flash Preview TTS",
            "Free tier, TTS",
        ),
    ],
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
    return {"groq": "Groq", "gemini": "Gemini", "demo": "Demo"}.get(provider, provider)
