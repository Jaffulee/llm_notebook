import os
import re
from dataclasses import dataclass
from typing import Any

from audited_agent.tools.base import Tool, ToolMetadata
from audited_agent.visibility import ToolResult
from examples.mcp_docs_explorer.docs_core.docs_store import list_docs, read_doc

DEFAULT_NUM_RESULTS = 2
MAX_QUOTE_CHARS = 500
CONTEXT_WINDOW_CHARS = 900
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "by",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "what",
    "when",
    "where",
    "which",
    "why",
    "with",
}


@dataclass(frozen=True)
class DocPage:
    path: str
    title: str
    text: str


@dataclass(frozen=True)
class SpanCandidate:
    doc: DocPage
    start_char: int
    end_char: int
    text: str
    score: float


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
    return text[:limit], True


def _docs_model_char_limit() -> int:
    return _env_int("DOCS_MODEL_CHAR_LIMIT", 500)


def _docs_display_char_limit() -> int:
    return _env_int("DOCS_DISPLAY_CHAR_LIMIT", 800)


def _truncation_note() -> str:
    return (
        "\n\n[Output truncated by the documentation tool. Use docs_char_span "
        "with a later start_char to inspect more content.]"
    )


def _load_docs() -> list[DocPage]:
    return [DocPage(path=path, title=path, text=read_doc(path)) for path in list_docs()]


def _doc_by_path(path: str) -> DocPage:
    for doc in _load_docs():
        if doc.path == path:
            return doc
    available = ", ".join(list_docs())
    raise ValueError(f"Unknown document path {path}. Available documents: {available}.")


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


def _tokens(text: str) -> set[str]:
    terms: set[str] = set()
    for token in re.findall(r"[a-zA-Z][a-zA-Z-]{2,}", text.lower()):
        if token in STOPWORDS:
            continue
        terms.add(token)
        if token.endswith("ies") and len(token) > 4:
            terms.add(token[:-3] + "y")
        elif token.endswith("es") and len(token) > 4:
            terms.add(token[:-2])
            terms.add(token[:-1])
        elif token.endswith("s") and len(token) > 4:
            terms.add(token[:-1])
    return terms


def _sentence_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for match in re.finditer(r"[^.!?\n]+[.!?]", text, flags=re.MULTILINE):
        start = match.start()
        end = match.end()
        while start < end and text[start].isspace():
            start += 1
        sentence = text[start:end].strip()
        if sentence:
            spans.append((start, end, sentence))
    for match in re.finditer(r"[^\n]+", text, flags=re.MULTILINE):
        start = match.start()
        end = match.end()
        while start < end and text[start].isspace():
            start += 1
        line = text[start:end].strip()
        if not line:
            continue
        if re.search(r"[.!?]", line):
            continue
        if any(existing_start <= start and existing_end >= end for existing_start, existing_end, _ in spans):
            continue
        spans.append((start, end, line))
    spans.sort(key=lambda item: item[0])
    return spans


def _is_heading_like(text: str) -> bool:
    raw = text.strip()
    if raw.startswith("#"):
        return True
    if re.fullmatch(r"\d+(\.\d+)*\.?\s+[A-Za-z0-9 &/()'_-]+", raw) and len(raw) < 90:
        return True
    stripped = raw.strip("#")
    if len(stripped) < 25:
        return True
    words = re.findall(r"[A-Za-z]+", stripped)
    return len(words) <= 3


def _score_text(query: str, text: str, title: str = "") -> float:
    query_terms = _tokens(query)
    if not query_terms:
        return 0.0
    text_terms = _tokens(text)
    title_terms = _tokens(title)
    overlap = len(query_terms & text_terms)
    title_bonus = 1.25 * len(query_terms & title_terms)
    phrase_bonus = 1.5 if query.lower() in text.lower() else 0.0
    quoted_phrases = re.findall(r"[a-zA-Z][a-zA-Z ]{4,}", query.lower())
    phrase_bonus += sum(1.0 for phrase in quoted_phrases if phrase.strip() and phrase.strip() in text.lower())
    return overlap + title_bonus + phrase_bonus


def _best_spans(query: str, docs: list[DocPage], max_spans: int = 3) -> list[SpanCandidate]:
    candidates: list[SpanCandidate] = []
    for doc in docs:
        for start, end, sentence in _sentence_spans(doc.text):
            if _is_heading_like(sentence):
                continue
            score = _score_text(query, sentence, doc.title)
            if score > 0:
                candidates.append(SpanCandidate(doc, start, end, sentence, score))
    candidates.sort(key=lambda item: (item.score, -len(item.text)), reverse=True)
    return candidates[: max(1, max_spans)]


def _normalise_limit(value: Any, default: int, *, maximum: int) -> int:
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return default
    if limit <= 0:
        return default
    return min(limit, maximum)


def _minimal_span_in_range(doc: DocPage, start_char: int, end_char: int, query: str = "") -> tuple[int, int]:
    sentence_candidates = [
        (start, end, sentence)
        for start, end, sentence in _sentence_spans(doc.text)
        if start >= start_char and end <= end_char and not _is_heading_like(sentence)
    ]
    if sentence_candidates and query:
        sentence_candidates.sort(
            key=lambda item: (_score_text(query, item[2], doc.title), -len(item[2])),
            reverse=True,
        )
        best = sentence_candidates[0]
        if _score_text(query, best[2], doc.title) > 0:
            return best[0], best[1]
    if sentence_candidates:
        return sentence_candidates[0][0], sentence_candidates[0][1]

    overlapping_sentences = [
        (start, end, sentence)
        for start, end, sentence in _sentence_spans(doc.text)
        if start < end_char and end > start_char and not _is_heading_like(sentence)
    ]
    if overlapping_sentences:
        if query:
            overlapping_sentences.sort(
                key=lambda item: (_score_text(query, item[2], doc.title), -len(item[2])),
                reverse=True,
            )
        return overlapping_sentences[0][0], overlapping_sentences[0][1]

    content = doc.text[start_char:end_char]
    stripped = content.strip()
    offset = content.find(stripped)
    start = start_char + max(0, offset)
    end = min(start + len(stripped), start + MAX_QUOTE_CHARS)
    return start, end


def _expand_sentence_span(doc: DocPage, start_char: int, end_char: int, sentence_count: int) -> tuple[int, int]:
    sentence_count = max(1, min(sentence_count, 6))
    if sentence_count == 1:
        return start_char, end_char
    spans = _sentence_spans(doc.text)
    for index, (sentence_start, sentence_end, _sentence) in enumerate(spans):
        if sentence_start < end_char and sentence_end > start_char:
            final_index = min(index + sentence_count - 1, len(spans) - 1)
            return spans[index][0], spans[final_index][1]
    return start_char, end_char


def _quote_payload(doc: DocPage, start_char: int, end_char: int) -> dict[str, Any]:
    quote = doc.text[start_char:end_char]
    return {
        "path": doc.path,
        "source_title": doc.title,
        "quote": quote,
        "start_char": start_char,
        "end_char": end_char,
        "quote_char_count": len(quote),
        "citation": _formal_citation(doc.path, start_char, end_char),
    }


def _content_payload(doc: DocPage, start_char: int, end_char: int) -> dict[str, Any]:
    content = doc.text[start_char:end_char]
    return {
        "path": doc.path,
        "source_title": doc.title,
        "content": content,
        "start_char": start_char,
        "end_char": end_char,
        "content_char_count": len(content),
        "citation": _formal_citation(doc.path, start_char, end_char),
    }


def _display_source_text(payload: dict[str, Any], *, text_key: str, limit: int = 1200) -> str:
    text = str(payload.get(text_key, ""))
    citation = str(payload.get("citation", ""))
    if len(text) <= limit:
        return f"{text}\n\n{citation}".strip()
    preview = text[:limit].rstrip()
    omitted = len(text) - len(preview)
    return (
        f"{preview}\n\n[Displayed preview truncated; {omitted} more character(s) are available "
        f"in Inspect evidence.]\n\n{citation}"
    )


def _quote_from_candidate(candidate: SpanCandidate, sentence_count: int = 1) -> dict[str, Any]:
    start_char, end_char = _expand_sentence_span(
        candidate.doc,
        candidate.start_char,
        candidate.end_char,
        sentence_count,
    )
    if end_char - start_char > MAX_QUOTE_CHARS:
        end_char = start_char + MAX_QUOTE_CHARS
    return _quote_payload(candidate.doc, start_char, end_char)


def _combined_quote_citations(quotes: list[dict[str, Any]]) -> list[str]:
    grouped: dict[str, list[str]] = {}
    for quote in quotes:
        path = str(quote["path"])
        grouped.setdefault(path, []).append(f"{quote['start_char']}-{quote['end_char']}")
    return [f"Source: {path}; characters {', '.join(ranges)}." for path, ranges in grouped.items()]


def _multi_quote_payload(quotes: list[dict[str, Any]]) -> dict[str, Any]:
    citations = _combined_quote_citations(quotes)
    return {
        "quotes": quotes,
        "quote_count": len(quotes),
        "citations": citations,
        "combined_citation": "\n".join(citations),
        "visibility_note": "The model saw minimized quotes, document paths, and source offsets.",
    }


def _multi_quote_display(quotes: list[dict[str, Any]]) -> str:
    quote_text = "\n\n...\n\n".join(str(item["quote"]) for item in quotes)
    return f"{quote_text}\n\n{chr(10).join(_combined_quote_citations(quotes))}"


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
        displayed_text = (
            "Available documentation files:\n\n" + "\n".join(f"- {file}" for file in files)
            if files
            else "(no documents found)"
        )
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
            "Reads a capped prefix of a document from the local MCP documentation explorer "
            "docs folder. Only filenames returned by docs_list are accepted. The tool does "
            "not return full document text; use docs_char_span for later ranges."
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
        output_content, output_truncated = _truncate_text(content, model_limit)
        preview, display_truncated = _truncate_text(output_content, display_limit)
        payload = {
            "path": path,
            "content": output_content,
            "visible_start_char": 0,
            "visible_end_char": len(output_content),
            "source_char_count": len(content),
            "content_truncated": output_truncated,
            "char_limit": model_limit,
            "citation": _formal_citation(path, 0, len(output_content)),
        }
        if display_truncated:
            preview += _truncation_note()
        visibility_note = (
            f"The tool returned only the first {len(output_content)} of {len(content)} "
            f"characters from this document. Use docs_char_span to inspect later or narrower spans."
            if output_truncated
            else "The tool returned the complete document content because it fit within the configured cap."
        )

        return ToolResult(
            displayed_text=f"{path}\n\n{preview}",
            user_visible=payload,
            model_visible={
                **payload,
                "model_content_char_limit": model_limit,
                "model_content_truncated": output_truncated,
                "visibility_note": visibility_note,
            },
            raw_output=payload,
            metadata={
                "args": {"path": path},
                "visibility_model": self.metadata.visibility_model,
                "model_content_char_limit": model_limit,
                "model_content_truncated": output_truncated,
                "model_visible_chars": len(output_content),
                "original_content_chars": len(content),
                "display_char_limit": display_limit,
                "display_truncated": display_truncated,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsSearchTool(Tool):
    metadata = ToolMetadata(
        name="docs_search",
        group="docs",
        short_description="Searches local documentation files and returns ranked documents with candidate spans.",
        full_description=(
            "Searches document filenames and normalized document text. Use short search terms, then use "
            "docs_read, docs_find_relevant_spans, docs_read_context, or docs_quote_span to inspect and cite results."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Short search query."},
                "num_results": {
                    "type": "integer",
                    "description": "Number of ranked documents to return. Defaults to 2.",
                },
            },
            "required": ["query"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "results": {"type": "array"},
            },
        },
        visibility_model="ranked_document_metadata_to_model",
        examples=[{"arguments": {"query": "design pipeline", "num_results": 2}}],
        output_examples=[
            {
                "results": [
                    {
                        "rank": 1,
                        "path": "design-spec.md",
                        "title": "design-spec.md",
                        "snippet": "The product is an internal RAG data pipeline...",
                        "candidate_spans": [{"start_char": 0, "end_char": 120, "quote_preview": "..."}],
                    }
                ]
            }
        ],
        tests=["Searches filenames and document content.", "Returns character offsets for candidate spans."],
        read_only=True,
        ui_renderer_hint="search_results",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments.get("query", "")).strip()
        num_results = _normalise_limit(arguments.get("num_results"), DEFAULT_NUM_RESULTS, maximum=10)
        docs = _load_docs()
        ranked: list[tuple[DocPage, float, list[SpanCandidate]]] = []
        for doc in docs:
            spans = _best_spans(query, [doc], max_spans=3)
            doc_score = _score_text(query, doc.text, doc.title)
            title_score = _score_text(query, doc.title, doc.title)
            best_span_score = spans[0].score if spans else 0.0
            score = max(doc_score, best_span_score) + title_score
            if score > 0:
                ranked.append((doc, score, spans))
        ranked.sort(key=lambda item: (item[1], -len(item[0].text)), reverse=True)

        results = []
        for rank, (doc, score, spans) in enumerate(ranked[:num_results], start=1):
            snippet = spans[0].text if spans else doc.text[:180].strip()
            results.append(
                {
                    "rank": rank,
                    "path": doc.path,
                    "title": doc.title,
                    "source_char_count": len(doc.text),
                    "snippet": snippet,
                    "score": round(score, 3),
                    "candidate_spans": [
                        {
                            "start_char": span.start_char,
                            "end_char": span.end_char,
                            "quote_preview": span.text,
                            "score": round(span.score, 3),
                        }
                        for span in spans
                    ],
                }
            )

        payload = {
            "query": query,
            "num_results": num_results,
            "results": results,
            "usage_note": (
                "Use path with docs_read, docs_find_relevant_spans, docs_read_context, and docs_quote_span. "
                "Use docs_quote_span or docs_quote_search for final evidence."
            ),
        }
        return ToolResult(
            displayed_text=f"Found {len(results)} local document result(s).",
            user_visible=payload,
            model_visible=payload,
            raw_output={**payload, "source_documents": {doc.path: doc.text for doc in docs}},
            metadata={
                "args": {"query": query, "num_results": num_results},
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsFindRelevantSpansTool(Tool):
    metadata = ToolMetadata(
        name="docs_find_relevant_spans",
        group="docs",
        short_description="Finds candidate answer spans in one documentation file.",
        full_description=(
            "Ranks sentence-level candidate spans in a selected document. Pass candidate offsets to "
            "docs_read_context for broader understanding or docs_quote_span for final evidence."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Document filename."},
                "question": {"type": "string", "description": "Question or claim to support."},
                "max_spans": {"type": "integer", "description": "Maximum candidate spans to return."},
            },
            "required": ["path", "question"],
        },
        return_schema={"type": "object", "properties": {"spans": {"type": "array"}}},
        visibility_model="candidate_spans_to_model",
        examples=[{"arguments": {"path": "design-spec.md", "question": "What is the pipeline design?"}}],
        output_examples=[
            {
                "spans": [
                    {
                        "start_char": 0,
                        "end_char": 120,
                        "quote_preview": "The product is an internal RAG data pipeline...",
                    }
                ]
            }
        ],
        tests=["Ranks sentence spans by overlap with the question."],
        read_only=True,
        ui_renderer_hint="span_candidates",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        path = str(arguments.get("path", "")).strip()
        question = str(arguments.get("question", "")).strip()
        max_spans = _normalise_limit(arguments.get("max_spans"), 5, maximum=10)
        try:
            doc = _doc_by_path(path)
        except ValueError as exc:
            return ToolResult(displayed_text=str(exc), error=str(exc), metadata={"args": arguments})

        spans = _best_spans(question, [doc], max_spans=max_spans)
        payload = {
            "path": doc.path,
            "title": doc.title,
            "question": question,
            "spans": [
                {
                    "path": doc.path,
                    "title": doc.title,
                    "start_char": span.start_char,
                    "end_char": span.end_char,
                    "quote_preview": span.text,
                    "score": round(span.score, 3),
                }
                for span in spans
            ],
            "usage_note": "Call docs_quote_span with the smallest candidate range that directly supports the answer.",
        }
        return ToolResult(
            displayed_text=f"Found {len(spans)} candidate quote span(s) in {doc.path}.",
            user_visible=payload,
            model_visible=payload,
            raw_output={**payload, "source_text": doc.text},
            metadata={
                "args": {"path": path, "question": question, "max_spans": max_spans},
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsReadContextTool(Tool):
    metadata = ToolMetadata(
        name="docs_read_context",
        group="docs",
        short_description="Reads broader document context around a candidate span.",
        full_description=(
            "Returns surrounding context around known character offsets. Use this for synthesis, then "
            "call docs_quote_span for final minimal evidence."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Document filename."},
                "start_char": {"type": "integer", "description": "Inclusive start character."},
                "end_char": {"type": "integer", "description": "Exclusive end character."},
                "context_chars": {
                    "type": "integer",
                    "description": "Approximate total characters of surrounding context. Defaults to 900.",
                },
            },
            "required": ["path", "start_char", "end_char"],
        },
        return_schema={"type": "object", "properties": {"content": {"type": "string"}}},
        visibility_model="context_window_to_model",
        examples=[{"arguments": {"path": "design-spec.md", "start_char": 0, "end_char": 120, "context_chars": 900}}],
        output_examples=[{"content": "Broader context around the selected span...", "start_char": 0, "end_char": 900}],
        tests=["Returns bounded context around candidate offsets."],
        read_only=True,
        ui_renderer_hint="document_span",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        path = str(arguments.get("path", "")).strip()
        try:
            doc = _doc_by_path(path)
        except ValueError as exc:
            return ToolResult(displayed_text=str(exc), error=str(exc), metadata={"args": arguments})

        start_char = int(arguments.get("start_char", 0))
        end_char = int(arguments.get("end_char", start_char + 1))
        context_chars = _normalise_limit(arguments.get("context_chars"), CONTEXT_WINDOW_CHARS, maximum=4000)
        start_char, end_char, error = _clamped_span(doc.text, start_char, end_char)
        if error:
            return ToolResult(displayed_text=error, error=error, metadata={"args": arguments})

        pad = max(0, (context_chars - (end_char - start_char)) // 2)
        context_start = max(0, start_char - pad)
        context_end = min(len(doc.text), end_char + pad)
        payload = _content_payload(doc, context_start, context_end)
        payload["requested_start_char"] = start_char
        payload["requested_end_char"] = end_char
        payload["usage_note"] = (
            "Use this broader context to synthesize the answer, then call docs_quote_span "
            "for the smallest exact quote or quotes that support the final response."
        )
        return ToolResult(
            displayed_text=_display_source_text(payload, text_key="content"),
            user_visible=payload,
            model_visible={**payload, "visibility_note": "The model saw a bounded context window."},
            raw_output={**payload, "source_text": doc.text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": True,
            },
        )


class DocsQuoteSpanTool(Tool):
    metadata = ToolMetadata(
        name="docs_quote_span",
        group="docs",
        short_description="Returns a minimized quote span from a documentation file.",
        full_description=(
            "Returns the smallest exact quote span from normalized document text. Prefer spans of 500 "
            "characters or fewer and quote only text that directly supports the answer."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Document filename."},
                "start_char": {"type": "integer", "description": "Inclusive start character."},
                "end_char": {"type": "integer", "description": "Exclusive end character."},
                "question": {"type": "string", "description": "Optional question used to shrink broad spans."},
                "sentence_count": {
                    "type": "integer",
                    "description": "Number of adjacent sentences to quote after minimization. Defaults to 1.",
                },
            },
            "required": ["path", "start_char", "end_char"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "quote": {"type": "string"},
                "path": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
                "citation": {"type": "string"},
            },
        },
        visibility_model="minimal_quote_to_model",
        examples=[
            {
                "arguments": {
                    "path": "design-spec.md",
                    "start_char": 0,
                    "end_char": 300,
                    "question": "What is the design goal?",
                }
            }
        ],
        output_examples=[
            {
                "quote": "The product is an internal RAG data pipeline...",
                "citation": "Source: design-spec.md; characters 0-120.",
            }
        ],
        tests=["Minimizes broad ranges to relevant sentences.", "Returns source offsets."],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        path = str(arguments.get("path", "")).strip()
        try:
            doc = _doc_by_path(path)
        except ValueError as exc:
            return ToolResult(displayed_text=str(exc), error=str(exc), metadata={"args": arguments})

        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(doc.text, start_char, end_char)
        if error:
            return ToolResult(displayed_text=error, error=error, metadata={"args": arguments})

        question = str(arguments.get("question", "")).strip()
        sentence_count = _normalise_limit(arguments.get("sentence_count"), 1, maximum=6)
        start_char, end_char = _minimal_span_in_range(doc, start_char, end_char, question)
        start_char, end_char = _expand_sentence_span(doc, start_char, end_char, sentence_count)
        if end_char - start_char > MAX_QUOTE_CHARS:
            end_char = start_char + MAX_QUOTE_CHARS
        payload = _quote_payload(doc, start_char, end_char)
        return ToolResult(
            displayed_text=_display_source_text(payload, text_key="quote"),
            user_visible=payload,
            model_visible={**payload, "visibility_note": "The model saw the minimized quote and source offsets."},
            raw_output={**payload, "source_text": doc.text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
                "eligible_final_evidence": True,
            },
        )


class DocsQuoteSearchTool(Tool):
    metadata = ToolMetadata(
        name="docs_quote_search",
        group="docs",
        short_description="Searches local documentation files and returns minimized quote evidence.",
        full_description=(
            "Searches available documents and returns minimized quote evidence with source offsets. Pass a string "
            "query for one quote, or an array of query strings to retrieve one quote per query. Use max_quotes "
            "to request several matches for one query."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": ["string", "array"],
                    "description": "Search text, or an array of search texts for multiple quotes.",
                },
                "max_quotes": {"type": "integer", "description": "Maximum quotes for a single string query. Defaults to 1."},
                "sentence_count": {"type": "integer", "description": "Number of adjacent sentences per quote. Defaults to 1."},
            },
            "required": ["query"],
        },
        return_schema={"type": "object", "properties": {"quote": {"type": "string"}, "quotes": {"type": "array"}}},
        visibility_model="minimal_quote_to_model",
        examples=[
            {"arguments": {"query": "pipeline ownership"}},
            {"arguments": {"query": ["pipeline ownership", "risk controls"], "sentence_count": 1}},
        ],
        output_examples=[
            {"quote": "The product is an internal RAG data pipeline...", "citation": "Source: design-spec.md; characters 0-120."},
            {"quotes": [{"quote": "First quote..."}, {"quote": "Second quote..."}]},
        ],
        tests=["Returns exact quote and offsets.", "Can return one quote per query when passed an array."],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        raw_query = arguments.get("query", "")
        sentence_count = _normalise_limit(arguments.get("sentence_count"), 1, maximum=6)
        docs = _load_docs()
        if isinstance(raw_query, list):
            quotes = []
            for item in raw_query[:5]:
                query = str(item).strip()
                candidates = _best_spans(query, docs, max_spans=1)
                if not candidates:
                    continue
                quote_payload = _quote_from_candidate(candidates[0], sentence_count)
                quote_payload["query"] = query
                quotes.append(quote_payload)
            if not quotes:
                return ToolResult(
                    displayed_text="No relevant documentation quote found.",
                    error="No relevant documentation quote found.",
                    metadata={"args": arguments},
                )
            payload = _multi_quote_payload(quotes)
            return ToolResult(
                displayed_text=_multi_quote_display(quotes),
                user_visible=payload,
                model_visible=payload,
                raw_output={**payload, "source_documents": {quote["path"]: _doc_by_path(quote["path"]).text for quote in quotes}},
                metadata={
                    "args": arguments,
                    "visibility_model": self.metadata.visibility_model,
                    "tests_passed": True,
                    "side_effects": False,
                    "intermediate": False,
                    "eligible_final_evidence": True,
                },
            )

        query = str(raw_query).strip()
        max_quotes = _normalise_limit(arguments.get("max_quotes"), 1, maximum=5)
        candidates = _best_spans(query, docs, max_spans=max_quotes)
        if not candidates:
            return ToolResult(
                displayed_text="No relevant documentation quote found.",
                error="No relevant documentation quote found.",
                metadata={"args": arguments},
            )
        quotes = [_quote_from_candidate(candidate, sentence_count) for candidate in candidates]
        if max_quotes > 1:
            payload = _multi_quote_payload(quotes)
            displayed_text = _multi_quote_display(quotes)
            raw_output = {**payload, "source_documents": {quote["path"]: _doc_by_path(quote["path"]).text for quote in quotes}}
        else:
            payload = quotes[0]
            displayed_text = _display_source_text(payload, text_key="quote")
            raw_output = {**payload, "source_text": _doc_by_path(payload["path"]).text}

        return ToolResult(
            displayed_text=displayed_text,
            user_visible=payload,
            model_visible={**payload, "visibility_note": "The model saw minimized quote evidence."},
            raw_output=raw_output,
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
                "eligible_final_evidence": True,
            },
        )


class DocsCharSpanTool(Tool):
    metadata = ToolMetadata(
        name="docs_char_span",
        group="docs",
        short_description="Returns a character span from one documentation file.",
        full_description=(
            "Returns a capped text span from a local documentation file. If end_char is omitted "
            "or beyond the document length, the requested range is clamped to the document length, "
            "then the actual returned text is capped by DOCS_MODEL_CHAR_LIMIT. Only filenames "
            "returned by docs_list are accepted."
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
        model_limit = _docs_model_char_limit()
        display_limit = _docs_display_char_limit()
        output_content, output_truncated = _truncate_text(content, model_limit)
        preview, display_truncated = _truncate_text(output_content, display_limit)
        output_end_char = start_char + len(output_content)
        if display_truncated:
            preview += _truncation_note()
        visibility_note = (
            f"The tool returned characters {start_char}-{output_end_char} from the requested span. "
            f"The span was capped by DOCS_MODEL_CHAR_LIMIT; call docs_char_span again for more."
            if output_truncated
            else "The tool returned the requested document span and citation metadata."
        )
        payload = {
            "path": path,
            "content": output_content,
            "start_char": start_char,
            "end_char": output_end_char,
            "requested_end_char": end_char,
            "source_char_count": len(source_text),
            "content_truncated": output_truncated,
            "char_limit": model_limit,
            "citation": _formal_citation(path, start_char, output_end_char),
        }

        return ToolResult(
            displayed_text=preview,
            user_visible=payload,
            model_visible={
                **payload,
                "model_content_char_limit": model_limit,
                "model_content_truncated": output_truncated,
                "visibility_note": visibility_note,
            },
            raw_output=payload,
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "model_content_char_limit": model_limit,
                "model_content_truncated": output_truncated,
                "model_visible_chars": len(output_content),
                "display_char_limit": display_limit,
                "display_truncated": display_truncated,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
            },
        )


def build_docs_tools() -> list[Tool]:
    return [
        DocsListTool(),
        DocsSearchTool(),
        DocsReadTool(),
        DocsFindRelevantSpansTool(),
        DocsReadContextTool(),
        DocsQuoteSpanTool(),
        DocsQuoteSearchTool(),
        DocsCharSpanTool(),
    ]
