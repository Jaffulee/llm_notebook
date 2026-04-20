import os
from typing import Any

from audited_agent.tools.base import Tool, ToolMetadata
from audited_agent.visibility import ToolResult
from examples.mcp_docs_explorer.docs_core.docs_store import list_docs, read_doc


def _formal_citation(source: str, start_char: int, end_char: int) -> str:
    return f"Source: {source}; characters {start_char}-{end_char}."


def _env_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(1, value)


def _truncate_text(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip(), True


def _docs_model_char_limit() -> int:
    return _env_int("DOCS_MODEL_CHAR_LIMIT", 500)


def _docs_display_char_limit() -> int:
    return _env_int("DOCS_DISPLAY_CHAR_LIMIT", 800)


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


class DocsListTool(Tool):
    metadata = ToolMetadata(
        name="docs_list",
        group="docs",
        short_description="Lists the available documentation files.",
        full_description=(
            "Lists filenames in the local MCP documentation explorer docs folder. "
            "Use this before reading specific documents when the user asks about "
            "project documents, employee profiles, notes, or design specs."
        ),
        args_schema={
            "type": "object",
            "properties": {},
            "required": [],
        },
        return_schema={
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string"}},
            },
        },
        visibility_model="full_output_to_model",
        examples=[{"arguments": {}, "returns": {"files": ["design-spec.md"]}}],
        tests=["Returns filenames from examples/mcp_docs_explorer/docs."],
        read_only=True,
        ui_renderer_hint="file_list",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        del arguments
        files = list_docs()
        displayed_text = "\n".join(files) if files else "(no documents found)"
        payload = {"files": files}

        return ToolResult(
            displayed_text=displayed_text,
            user_visible=payload,
            model_visible={
                **payload,
                "visibility_note": "The model saw the complete document filename list.",
            },
            raw_output=payload,
            metadata={
                "args": {},
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsReadTool(Tool):
    metadata = ToolMetadata(
        name="docs_read",
        group="docs",
        short_description="Reads one documentation file by filename.",
        full_description=(
            "Reads a document from the local MCP documentation explorer docs folder. "
            "Only filenames returned by docs_list are accepted. The raw audit output and "
            "user-visible payload retain the full document, but the model-visible content "
            "is capped by DOCS_MODEL_CHAR_LIMIT."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Filename to read, such as design-spec.md.",
                }
            },
            "required": ["path"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "char_count": {"type": "integer"},
            },
        },
        visibility_model="capped_document_prefix_to_model",
        examples=[
            {
                "arguments": {"path": "design-spec.md"},
                "returns": {"path": "design-spec.md", "content": "# Design Specification..."},
            }
        ],
        tests=["Rejects paths outside the docs folder.", "Reads known docs fixture files."],
        read_only=True,
        ui_renderer_hint="document",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        path = str(arguments.get("path", "")).strip()
        available = set(list_docs())
        if path not in available:
            return ToolResult(
                displayed_text=f"Document not found or not allowed: {path}",
                error=f"Document not found or not allowed: {path}",
                metadata={
                    "args": {"path": path},
                    "available_files": sorted(available),
                    "visibility_model": self.metadata.visibility_model,
                },
            )

        content = read_doc(path)
        model_limit = _docs_model_char_limit()
        display_limit = _docs_display_char_limit()
        model_content, model_truncated = _truncate_text(content, model_limit)
        preview, display_truncated = _truncate_text(content, display_limit)
        payload = {
            "path": path,
            "content": content,
            "char_count": len(content),
            "citation": _formal_citation(path, 0, len(content)),
        }
        if display_truncated:
            preview += (
                "\n\n[Preview truncated in top-level display. Full content is available "
                "in evidence details.]"
            )
        visibility_note = (
            f"The model saw only the first {len(model_content)} of {len(content)} "
            f"characters from this document. Use docs_char_span to inspect later or narrower spans."
            if model_truncated
            else "The model saw the complete document content because it fit within the configured cap."
        )

        return ToolResult(
            displayed_text=f"{path}\n\n{preview}",
            user_visible=payload,
            model_visible={
                "path": path,
                "content": model_content,
                "char_count": len(content),
                "visible_start_char": 0,
                "visible_end_char": len(model_content),
                "model_content_char_limit": model_limit,
                "model_content_truncated": model_truncated,
                "citation": _formal_citation(path, 0, len(model_content)),
                "visibility_note": visibility_note,
            },
            raw_output=payload,
            metadata={
                "args": {"path": path},
                "visibility_model": self.metadata.visibility_model,
                "model_content_char_limit": model_limit,
                "model_content_truncated": model_truncated,
                "model_visible_chars": len(model_content),
                "original_content_chars": len(content),
                "display_char_limit": display_limit,
                "display_truncated": display_truncated,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsCharSpanTool(Tool):
    metadata = ToolMetadata(
        name="docs_char_span",
        group="docs",
        short_description="Returns a character span from one documentation file.",
        full_description=(
            "Returns text between start_char and end_char from a local documentation "
            "file. If end_char is omitted or beyond the document length, the tool returns "
            "text until the end of the document. Only filenames returned by docs_list are accepted."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Filename to read, such as design-spec.md.",
                },
                "start_char": {"type": "integer", "description": "Inclusive start character."},
                "end_char": {
                    "type": "integer",
                    "description": "Exclusive end character. If too large, it is clamped to document length.",
                },
            },
            "required": ["path", "start_char"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
                "citation": {"type": "string"},
            },
        },
        visibility_model="bounded_span_to_model",
        examples=[{"arguments": {"path": "design-spec.md", "start_char": 0, "end_char": 300}}],
        tests=["Rejects paths outside the docs folder.", "Clamps overly large end_char."],
        read_only=True,
        ui_renderer_hint="document_span",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        path = str(arguments.get("path", "")).strip()
        available = set(list_docs())
        if path not in available:
            return ToolResult(
                displayed_text=f"Document not found or not allowed: {path}",
                error=f"Document not found or not allowed: {path}",
                metadata={
                    "args": arguments,
                    "available_files": sorted(available),
                    "visibility_model": self.metadata.visibility_model,
                },
            )

        source_text = read_doc(path)
        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(source_text, start_char, end_char)
        if error:
            return ToolResult(
                displayed_text=error,
                error=error,
                metadata={"args": arguments, "source": path},
            )

        content = source_text[start_char:end_char]
        citation = _formal_citation(path, start_char, end_char)
        model_limit = _docs_model_char_limit()
        display_limit = _docs_display_char_limit()
        model_content, model_truncated = _truncate_text(content, model_limit)
        preview, display_truncated = _truncate_text(content, display_limit)
        model_end_char = start_char + len(model_content)
        if display_truncated:
            preview += (
                "\n\n[Preview truncated in top-level display. Full content is available "
                "in evidence details.]"
            )
        visibility_note = (
            f"The model saw characters {start_char}-{model_end_char} from the requested span. "
            f"The span was capped by DOCS_MODEL_CHAR_LIMIT; call docs_char_span again for more."
            if model_truncated
            else "The model saw the requested document span and citation metadata."
        )
        payload = {
            "path": path,
            "content": content,
            "start_char": start_char,
            "end_char": end_char,
            "citation": citation,
        }

        return ToolResult(
            displayed_text=preview,
            user_visible=payload,
            model_visible={
                "path": path,
                "content": model_content,
                "start_char": start_char,
                "end_char": model_end_char,
                "requested_end_char": end_char,
                "model_content_char_limit": model_limit,
                "model_content_truncated": model_truncated,
                "citation": _formal_citation(path, start_char, model_end_char),
                "visibility_note": visibility_note,
            },
            raw_output={**payload, "source_text": source_text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "model_content_char_limit": model_limit,
                "model_content_truncated": model_truncated,
                "model_visible_chars": len(model_content),
                "display_char_limit": display_limit,
                "display_truncated": display_truncated,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
            },
        )


def build_docs_tools() -> list[Tool]:
    return [DocsListTool(), DocsReadTool(), DocsCharSpanTool()]
