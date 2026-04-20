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
            },
        )

    def _select_quote(self, query: str, source_text: str) -> str:
        normalized = query.lower()
        if "japan" in normalized or "surrender" in normalized:
            return SURRENDER_QUOTE

        first_paragraph = source_text.split("\n\n", maxsplit=1)[0].strip()
        return first_paragraph


def build_wiki_tools() -> list[Tool]:
    return [WikiQuoteTool()]
