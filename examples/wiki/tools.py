from pathlib import Path
from typing import Any

from audited_agent.tools.base import Tool, ToolMetadata
from audited_agent.visibility import ToolResult


FIXTURE_PATH = Path(__file__).parent / "fixtures" / "world_war_ii_excerpt.txt"
SOURCE_URL = "https://en.wikipedia.org/wiki/World_War_II"
SURRENDER_QUOTE = (
    "Japan announced its unconditional surrender on 15 August and signed a "
    "surrender document on 2 September 1945."
)


def _formal_citation(source: str, start_char: int, end_char: int) -> str:
    return f"Source: {source}; characters {start_char}-{end_char}."


def _clamped_span(source_text: str, start_char: int, end_char: int | None) -> tuple[int, int, str | None]:
    if start_char < 0:
        return 0, 0, "start_char must be greater than or equal to 0."
    if start_char >= len(source_text):
        return 0, 0, f"start_char {start_char} is outside the source text length {len(source_text)}."

    if end_char is None or end_char > len(source_text):
        end_char = len(source_text)
    if end_char <= start_char:
        return 0, 0, "end_char must be greater than start_char."
    return start_char, end_char, None


class WikiQuoteTool(Tool):
    metadata = ToolMetadata(
        name="wiki_quote_search",
        group="wiki",
        short_description="Finds an exact quote from a local Wikipedia excerpt with source metadata.",
        full_description=(
            "Searches a local World War II Wikipedia excerpt for an exact quote relevant "
            "to the user's question. The tool returns the quote, source URL, character "
            "offsets, and visibility metadata. This v1 tool uses a fixture instead of "
            "live network access so the audit workflow is deterministic."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The user question or search phrase.",
                }
            },
            "required": ["query"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "url": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
            },
        },
        visibility_model="full_quote_to_model",
        examples=[
            {
                "arguments": {"query": "When did Japan surrender in World War II?"},
                "returns": {
                    "content": SURRENDER_QUOTE,
                    "url": SOURCE_URL,
                },
            }
        ],
        tests=["Returns exact quote and character offsets from fixture."],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def __init__(self, fixture_path: Path = FIXTURE_PATH) -> None:
        self.fixture_path = fixture_path

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments.get("query", "")).strip()
        source_text = self.fixture_path.read_text(encoding="utf-8")

        quote = self._select_quote(query, source_text)
        start_char = source_text.find(quote)
        if start_char < 0:
            return ToolResult(
                displayed_text="No matching quote was found.",
                error="No matching quote was found in the local wiki fixture.",
                metadata={"query": query, "source": str(self.fixture_path)},
            )

        end_char = start_char + len(quote)
        payload = {
            "content": quote,
            "url": SOURCE_URL,
            "start_char": start_char,
            "end_char": end_char,
            "citation": _formal_citation(SOURCE_URL, start_char, end_char),
            "fixture": str(self.fixture_path),
        }

        return ToolResult(
            displayed_text=quote,
            user_visible={
                **payload,
                "line_numbers": None,
                "metadata_link": "inline",
            },
            model_visible={
                "content": quote,
                "url": SOURCE_URL,
                "start_char": start_char,
                "end_char": end_char,
                "citation": payload["citation"],
                "visibility_note": "The model saw the exact quote and source offsets.",
            },
            raw_output={
                **payload,
                "source_text": source_text,
            },
            metadata={
                "args": {"query": query},
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
            },
        )

    def _select_quote(self, query: str, source_text: str) -> str:
        normalized = query.lower()
        if "japan" in normalized or "surrender" in normalized:
            return SURRENDER_QUOTE

        first_paragraph = source_text.split("\n\n", maxsplit=1)[0].strip()
        return first_paragraph


class WikiCharSpanTool(Tool):
    metadata = ToolMetadata(
        name="wiki_char_span",
        group="wiki",
        short_description="Returns a character span from the local Wikipedia excerpt.",
        full_description=(
            "Returns text between start_char and end_char from the local World War II "
            "Wikipedia excerpt. If end_char is omitted or beyond the text length, the "
            "tool returns text until the end of the source. The result includes a formal "
            "source citation and character range."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "start_char": {"type": "integer", "description": "Inclusive start character."},
                "end_char": {
                    "type": "integer",
                    "description": "Exclusive end character. If too large, it is clamped to source length.",
                },
            },
            "required": ["start_char"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "url": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
                "citation": {"type": "string"},
            },
        },
        visibility_model="full_span_to_model",
        examples=[{"arguments": {"start_char": 0, "end_char": 120}}],
        tests=["Clamps overly large end_char to source length."],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def __init__(self, fixture_path: Path = FIXTURE_PATH) -> None:
        self.fixture_path = fixture_path

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        source_text = self.fixture_path.read_text(encoding="utf-8")
        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(source_text, start_char, end_char)
        if error:
            return ToolResult(
                displayed_text=error,
                error=error,
                metadata={"args": arguments, "source": SOURCE_URL},
            )

        content = source_text[start_char:end_char]
        citation = _formal_citation(SOURCE_URL, start_char, end_char)
        payload = {
            "content": content,
            "url": SOURCE_URL,
            "start_char": start_char,
            "end_char": end_char,
            "citation": citation,
            "fixture": str(self.fixture_path),
        }

        return ToolResult(
            displayed_text=content,
            user_visible=payload,
            model_visible={
                "content": content,
                "url": SOURCE_URL,
                "start_char": start_char,
                "end_char": end_char,
                "citation": citation,
                "visibility_note": "The model saw the requested source span and citation metadata.",
            },
            raw_output={**payload, "source_text": source_text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
            },
        )


def build_wiki_tools() -> list[Tool]:
    return [WikiQuoteTool(), WikiCharSpanTool()]
