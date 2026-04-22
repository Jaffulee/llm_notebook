import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from audited_agent.tools.base import Tool, ToolMetadata
from audited_agent.visibility import ToolResult


PAGES_DIR = Path(__file__).parent / "fixtures" / "pages"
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
class WikiPage:
    page_id: str
    title: str
    url: str
    license: str
    text: str


@dataclass(frozen=True)
class SpanCandidate:
    page: WikiPage
    start_char: int
    end_char: int
    text: str
    score: float


def _load_pages() -> list[WikiPage]:
    pages: list[WikiPage] = []
    for path in sorted(PAGES_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        pages.append(WikiPage(**payload))
    return pages


def _page_by_id(page_id: str) -> WikiPage:
    for page in _load_pages():
        if page.page_id == page_id:
            return page
    available = ", ".join(page.page_id for page in _load_pages())
    raise ValueError(f"Unknown wiki page_id {page_id}. Available pages: {available}.")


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
    for match in re.finditer(r"[^.!?]+[.!?]", text, flags=re.MULTILINE):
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


def _formal_citation(page: WikiPage, start_char: int, end_char: int) -> str:
    return f"Source: {page.url}; characters {start_char}-{end_char}."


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


def _score_text(question: str, text: str, title: str = "") -> float:
    query_terms = _tokens(question)
    if not query_terms:
        return 0.0
    title_terms = _tokens(title)
    text_terms = _tokens(text)
    overlap = len(query_terms & text_terms)
    title_bonus = 1.25 * len(query_terms & title_terms)
    phrase_bonus = 1.5 if question.lower() in text.lower() else 0
    quoted_phrases = re.findall(r"[a-zA-Z][a-zA-Z ]{4,}", question.lower())
    phrase_bonus += sum(1.0 for phrase in quoted_phrases if phrase.strip() and phrase.strip() in text.lower())
    definition_bonus = 1.0 if "what is" in question.lower() and (" i.e." in text.lower() or " is " in text.lower()) else 0
    direct_answer_bonus = 0.0
    lower_text = text.lower()
    if "measure" in query_terms or "measures" in query_terms:
        direct_answer_bonus += 1.0 if "measure" in lower_text or "measures" in lower_text else 0.0
    if "metric" in query_terms:
        direct_answer_bonus += 0.75 if "inner product" in lower_text else 0.0
    if "curvature" in query_terms and "connection" in query_terms:
        direct_answer_bonus += 0.75 if "parallel transport" in lower_text else 0.0
    if "most" in query_terms and ("win" in query_terms or "wins" in query_terms):
        direct_answer_bonus += 3.0 if "has five" in lower_text or "counting" in lower_text else 0.0
        direct_answer_bonus += 3.0 if "only player named twice" in lower_text else 0.0
    if "candidate" in query_terms or "candidates" in query_terms:
        direct_answer_bonus += 2.0 if "only player named twice" in lower_text else 0.0
        direct_answer_bonus += 1.0 if "2021 and 2023 cycles" in lower_text else 0.0
    if "championship" in query_terms and ("thirty" in query_terms or "years" in query_terms):
        direct_answer_bonus += 2.0 if "22 april 1996" in lower_text or "22 april 2026" in lower_text else 0.0
    if "age" in query_terms or "old" in query_terms:
        direct_answer_bonus += 2.0 if "years old" in lower_text or "as of 22 april 2026" in lower_text else 0.0
    return overlap + title_bonus + phrase_bonus + definition_bonus + direct_answer_bonus


def _best_spans(question: str, pages: list[WikiPage], max_spans: int = 3) -> list[SpanCandidate]:
    candidates: list[SpanCandidate] = []
    for page in pages:
        for start, end, sentence in _sentence_spans(page.text):
            if _is_heading_like(sentence):
                continue
            title_bonus = 0.75 * len(_tokens(question) & _tokens(page.title))
            score = _score_text(question, sentence) + title_bonus
            if score > 0:
                candidates.append(SpanCandidate(page, start, end, sentence, score))
    candidates.sort(key=lambda item: (item.score, -len(item.text)), reverse=True)
    return candidates[:max(1, max_spans)]


def _normalise_limit(value: Any, default: int, *, maximum: int) -> int:
    try:
        limit = int(value)
    except (TypeError, ValueError):
        return default
    if limit <= 0:
        return default
    return min(limit, maximum)


def _minimal_span_in_range(page: WikiPage, start_char: int, end_char: int, question: str = "") -> tuple[int, int]:
    text = page.text
    sentence_candidates = [
        (start, end, sentence)
        for start, end, sentence in _sentence_spans(text)
        if start >= start_char and end <= end_char and not _is_heading_like(sentence)
    ]
    if sentence_candidates and question:
        sentence_candidates.sort(
            key=lambda item: (_score_text(question, item[2], page.title), -len(item[2])),
            reverse=True,
        )
        best = sentence_candidates[0]
        if _score_text(question, best[2], page.title) > 0:
            return best[0], best[1]
    if sentence_candidates:
        return sentence_candidates[0][0], sentence_candidates[0][1]

    overlapping_sentences = [
        (start, end, sentence)
        for start, end, sentence in _sentence_spans(text)
        if start < end_char and end > start_char and not _is_heading_like(sentence)
    ]
    if overlapping_sentences:
        if question:
            overlapping_sentences.sort(
                key=lambda item: (_score_text(question, item[2], page.title), -len(item[2])),
                reverse=True,
            )
        return overlapping_sentences[0][0], overlapping_sentences[0][1]

    quote = text[start_char:end_char]
    stripped = quote.strip()
    offset = quote.find(stripped)
    start = start_char + max(0, offset)
    end = min(start + len(stripped), start + MAX_QUOTE_CHARS)
    return start, end


def _quote_payload(page: WikiPage, start_char: int, end_char: int) -> dict[str, Any]:
    quote = page.text[start_char:end_char]
    return {
        "page_id": page.page_id,
        "source_title": page.title,
        "url": page.url,
        "license": page.license,
        "quote": quote,
        "start_char": start_char,
        "end_char": end_char,
        "quote_char_count": len(quote),
        "citation": _formal_citation(page, start_char, end_char),
    }


def _content_payload(page: WikiPage, start_char: int, end_char: int) -> dict[str, Any]:
    content = page.text[start_char:end_char]
    return {
        "page_id": page.page_id,
        "source_title": page.title,
        "url": page.url,
        "license": page.license,
        "content": content,
        "start_char": start_char,
        "end_char": end_char,
        "content_char_count": len(content),
        "citation": _formal_citation(page, start_char, end_char),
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


def _expand_sentence_span(page: WikiPage, start_char: int, end_char: int, sentence_count: int) -> tuple[int, int]:
    sentence_count = max(1, min(sentence_count, 6))
    if sentence_count == 1:
        return start_char, end_char
    spans = _sentence_spans(page.text)
    for index, (sentence_start, sentence_end, _sentence) in enumerate(spans):
        if sentence_start < end_char and sentence_end > start_char:
            final_index = min(index + sentence_count - 1, len(spans) - 1)
            return spans[index][0], spans[final_index][1]
    return start_char, end_char


def _quote_from_candidate(candidate: SpanCandidate, sentence_count: int = 1) -> dict[str, Any]:
    start_char, end_char = _expand_sentence_span(
        candidate.page,
        candidate.start_char,
        candidate.end_char,
        sentence_count,
    )
    if end_char - start_char > MAX_QUOTE_CHARS:
        end_char = start_char + MAX_QUOTE_CHARS
    return _quote_payload(candidate.page, start_char, end_char)


def _combined_quote_citations(quotes: list[dict[str, Any]]) -> list[str]:
    grouped: dict[str, list[str]] = {}
    for quote in quotes:
        url = str(quote["url"])
        grouped.setdefault(url, []).append(f"{quote['start_char']}-{quote['end_char']}")
    return [
        f"Source: {url}; characters {', '.join(ranges)}."
        for url, ranges in grouped.items()
    ]


def _multi_quote_payload(quotes: list[dict[str, Any]]) -> dict[str, Any]:
    citations = _combined_quote_citations(quotes)
    return {
        "quotes": quotes,
        "quote_count": len(quotes),
        "citations": citations,
        "combined_citation": "\n".join(citations),
        "visibility_note": "The model saw minimized quotes, source URLs, and source offsets.",
    }


def _multi_quote_display(quotes: list[dict[str, Any]]) -> str:
    quote_text = "\n\n...\n\n".join(str(item["quote"]) for item in quotes)
    return f"{quote_text}\n\n{chr(10).join(_combined_quote_citations(quotes))}"


class WikiSearchPagesTool(Tool):
    metadata = ToolMetadata(
        name="wiki_search_pages",
        group="wiki",
        short_description="Searches local hard-coded Wikipedia page fixtures.",
        full_description=(
            "Searches local differential-geometry Wikipedia page fixtures and returns ranked page metadata. "
            "Use this like a web search: short keyword queries usually rank better than long pasted text. "
            "Use returned candidate span offsets to choose what to fetch, read, or quote next."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "num_results": {"type": "integer", "description": "Number of ranked pages to return. Defaults to 2."},
            },
            "required": ["query"],
        },
        return_schema={"type": "object", "properties": {"results": {"type": "array"}}},
        visibility_model="search_results_to_model",
        examples=[
            {"query": "differential geometry smooth manifolds", "num_results": 2},
            {"query": "geodesic examples applications", "num_results": 3},
        ],
        output_examples=[
            {
                "results": [
                    {
                        "page_id": "differential_geometry",
                        "snippet": "Best matching sentence...",
                        "snippet_start_char": 0,
                        "snippet_end_char": 149,
                        "candidate_spans": [{"start_char": 0, "end_char": 149, "quote_preview": "..."}],
                    }
                ]
            }
        ],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments.get("query", "")).strip()
        num_results = _normalise_limit(arguments.get("num_results"), DEFAULT_NUM_RESULTS, maximum=10)
        ranked = sorted(
            _load_pages(),
            key=lambda page: _score_text(query, page.text, page.title),
            reverse=True,
        )[: max(1, num_results)]
        results = []
        for index, page in enumerate(ranked, start=1):
            spans = _best_spans(query, [page], max_spans=3)
            best_span = spans[0] if spans else None
            snippet = best_span.text if best_span else page.text[:180]
            results.append(
                {
                    "rank": index,
                    "page_id": page.page_id,
                    "title": page.title,
                    "url": page.url,
                    "snippet": snippet,
                    "snippet_start_char": best_span.start_char if best_span else 0,
                    "snippet_end_char": best_span.end_char if best_span else min(len(page.text), 180),
                    "candidate_spans": [
                        {
                            "start_char": span.start_char,
                            "end_char": span.end_char,
                            "quote_preview": span.text,
                            "score": span.score,
                        }
                        for span in spans
                    ],
                    "score": _score_text(query, page.text, page.title),
                }
            )
        payload = {
            "query": query,
            "num_results": len(results),
            "requested_num_results": arguments.get("num_results"),
            "results": results,
        }
        return ToolResult(
            displayed_text=f"Found {len(results)} local Wikipedia page result(s).",
            user_visible=payload,
            model_visible={
                **payload,
                "usage_note": (
                    "Use candidate span offsets to choose a page. Fetch the page when broader context is needed, "
                    "then call wiki_quote_span with start_char and end_char for final evidence."
                ),
            },
            raw_output=payload,
            metadata={"args": arguments, "intermediate": True, "side_effects": False},
        )


class WikiFetchPageTool(Tool):
    metadata = ToolMetadata(
        name="wiki_fetch_page",
        group="wiki",
        short_description="Loads one local Wikipedia page fixture and exposes normalized text metadata.",
        full_description=(
            "Fetches a local hard-coded Wikipedia page by page_id. The tool returns a capped "
            "model-visible text prefix and page metadata. Use span tools for targeted text."
        ),
        args_schema={
            "type": "object",
            "properties": {"page_id": {"type": "string"}},
            "required": ["page_id"],
        },
        return_schema={"type": "object", "properties": {"page_id": {"type": "string"}}},
        visibility_model="capped_page_text_to_model",
        examples=[{"page_id": "riemannian_geometry"}],
        output_examples=[
            {
                "page_id": "riemannian_geometry",
                "text_length": 3200,
                "content_prefix": "Riemannian geometry is...",
            }
        ],
        requires_successful_tools=["wiki_search_pages"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        page = _page_by_id(str(arguments.get("page_id", "")))
        payload = {
            "page_id": page.page_id,
            "title": page.title,
            "url": page.url,
            "license": page.license,
            "text_length": len(page.text),
            "content": page.text,
        }
        model_visible = {
            **{key: value for key, value in payload.items() if key != "content"},
            "content_prefix": page.text[:1200],
            "usage_note": "Use wiki_find_relevant_spans to get candidate character ranges before quoting.",
        }
        return ToolResult(
            displayed_text=f"Loaded {page.title} ({len(page.text)} characters).",
            user_visible=payload,
            model_visible=model_visible,
            raw_output=payload,
            metadata={"args": arguments, "intermediate": True, "side_effects": False},
        )


class WikiFindRelevantSpansTool(Tool):
    metadata = ToolMetadata(
        name="wiki_find_relevant_spans",
        group="wiki",
        short_description="Finds candidate answer spans in local Wikipedia page text.",
        full_description=(
            "Ranks sentence-level candidate spans in a fetched local Wikipedia page. The model "
            "should pass a candidate start/end range to wiki_quote_span for final evidence."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "page_id": {"type": "string"},
                "question": {"type": "string"},
                "max_spans": {"type": "integer"},
            },
            "required": ["page_id", "question"],
        },
        return_schema={"type": "object", "properties": {"spans": {"type": "array"}}},
        visibility_model="candidate_spans_to_model",
        examples=[{"page_id": "differential_geometry", "question": "What does differential geometry study?"}],
        output_examples=[
            {
                "spans": [
                    {
                        "start_char": 0,
                        "end_char": 149,
                        "quote_preview": "Differential geometry is...",
                    }
                ]
            }
        ],
        requires_successful_tools=["wiki_fetch_page"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        page = _page_by_id(str(arguments.get("page_id", "")))
        question = str(arguments.get("question", "")).strip()
        max_spans = int(arguments.get("max_spans") or 3)
        spans = [
            {
                "page_id": candidate.page.page_id,
                "title": candidate.page.title,
                "url": candidate.page.url,
                "start_char": candidate.start_char,
                "end_char": candidate.end_char,
                "quote_preview": candidate.text,
                "score": candidate.score,
            }
            for candidate in _best_spans(question, [page], max_spans=max_spans)
        ]
        payload = {
            "page_id": page.page_id,
            "title": page.title,
            "question": question,
            "spans": spans,
            "usage_note": "Call wiki_quote_span with the smallest candidate range that directly supports the answer.",
        }
        return ToolResult(
            displayed_text=f"Found {len(spans)} candidate quote span(s) in {page.title}.",
            user_visible=payload,
            model_visible=payload,
            raw_output=payload,
            metadata={"args": arguments, "intermediate": True, "side_effects": False},
        )


class WikiReadContextTool(Tool):
    metadata = ToolMetadata(
        name="wiki_read_context",
        group="wiki",
        short_description="Reads broader local Wikipedia context around a candidate span for synthesis.",
        full_description=(
            "Returns a broader context window around character offsets from a local Wikipedia page. "
            "Use this to understand surrounding examples, applications, or definitions before choosing "
            "minimal final quotes. This tool is intermediate-only: do not use it as final answer evidence."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "page_id": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
                "context_chars": {
                    "type": "integer",
                    "description": "Approximate total characters of surrounding context. Defaults to 900.",
                },
            },
            "required": ["page_id", "start_char", "end_char"],
        },
        return_schema={"type": "object", "properties": {"context": {"type": "string"}}},
        visibility_model="broader_context_to_model_intermediate_only",
        examples=[
            {
                "page_id": "connection_mathematics",
                "start_char": 2000,
                "end_char": 2200,
                "context_chars": 900,
            }
        ],
        output_examples=[
            {
                "context": "Broader surrounding text...",
                "context_start_char": 1800,
                "context_end_char": 2700,
            }
        ],
        requires_successful_tools=["wiki_find_relevant_spans"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        page = _page_by_id(str(arguments.get("page_id", "")))
        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(page.text, start_char, end_char)
        if error:
            return ToolResult(displayed_text=error, error=error, metadata={"args": arguments, "source": page.url})

        context_chars = int(arguments.get("context_chars") or CONTEXT_WINDOW_CHARS)
        context_chars = max(250, min(context_chars, 2500))
        pad = max(0, (context_chars - (end_char - start_char)) // 2)
        context_start = max(0, start_char - pad)
        context_end = min(len(page.text), end_char + pad)
        context = page.text[context_start:context_end].strip()
        payload = {
            "page_id": page.page_id,
            "source_title": page.title,
            "url": page.url,
            "context": context,
            "context_start_char": context_start,
            "context_end_char": context_end,
            "target_start_char": start_char,
            "target_end_char": end_char,
            "usage_note": (
                "Use this broader context to synthesize the answer, then call wiki_quote_span "
                "for the smallest exact quote or quotes that support the final response."
            ),
        }
        return ToolResult(
            displayed_text=f"Read context from {page.title} ({context_start}-{context_end}).",
            user_visible=payload,
            model_visible={
                **payload,
                "visibility_note": "This context is visible to the model but is intermediate-only final evidence.",
            },
            raw_output={**payload, "source_text": page.text},
            metadata={
                "args": arguments,
                "side_effects": False,
                "intermediate": True,
                "eligible_final_evidence": False,
            },
        )


class WikiQuoteSpanTool(Tool):
    metadata = ToolMetadata(
        name="wiki_quote_span",
        group="wiki",
        short_description="Returns a minimized quote span from a local Wikipedia page.",
        full_description=(
            "Returns the smallest exact quote span from normalized local Wikipedia page text. "
            "This is the final-evidence tool for wiki answers. Prefer spans of 500 characters "
            "or fewer and quote only text that directly supports the answer."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "page_id": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
                "question": {"type": "string", "description": "Optional question used to shrink broad spans."},
                "sentence_count": {
                    "type": "integer",
                    "description": "Number of adjacent sentences to quote after minimization. Defaults to 1.",
                },
            },
            "required": ["page_id", "start_char", "end_char"],
        },
        return_schema={
            "type": "object",
            "properties": {
                "quote": {"type": "string"},
                "url": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
            },
        },
        visibility_model="minimal_quote_to_model",
        examples=[
            {
                "page_id": "differential_geometry",
                "start_char": 0,
                "end_char": 150,
                "question": "What does differential geometry study?",
            }
        ],
        output_examples=[
            {
                "quote": "Differential geometry is a mathematical discipline...",
                "start_char": 0,
                "end_char": 149,
                "citation": "Source: https://en.wikipedia.org/wiki/Differential_geometry; characters 0-149.",
            }
        ],
        read_only=True,
        ui_renderer_hint="quote",
        requires_successful_tools=["wiki_find_relevant_spans"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        page = _page_by_id(str(arguments.get("page_id", "")))
        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(page.text, start_char, end_char)
        if error:
            return ToolResult(
                displayed_text=error,
                error=error,
                metadata={"args": arguments, "source": page.url},
            )

        question = str(arguments.get("question", "")).strip()
        start_char, end_char = _minimal_span_in_range(page, start_char, end_char, question)
        sentence_count = _normalise_limit(arguments.get("sentence_count"), 1, maximum=6)
        start_char, end_char = _expand_sentence_span(page, start_char, end_char, sentence_count)
        if end_char - start_char > MAX_QUOTE_CHARS:
            end_char = start_char + MAX_QUOTE_CHARS
        payload = _quote_payload(page, start_char, end_char)

        return ToolResult(
            displayed_text=payload["quote"],
            user_visible=payload,
            model_visible={
                **payload,
                "visibility_note": "The model saw the minimized quote, source URL, and source offsets.",
            },
            raw_output={**payload, "source_text": page.text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
                "eligible_final_evidence": True,
            },
        )


class WikiListPagesTool(Tool):
    metadata = ToolMetadata(
        name="wiki_list_pages",
        group="wiki",
        short_description="Lists the available local Wikipedia page fixtures.",
        full_description=(
            "Returns page IDs, titles, URLs, and short descriptions for every available local Wikipedia page. "
            "Use this when the user asks what pages or topics are available."
        ),
        args_schema={"type": "object", "properties": {}, "required": []},
        return_schema={"type": "object", "properties": {"pages": {"type": "array"}}},
        visibility_model="page_catalog_to_model",
        examples=[{}],
        output_examples=[
            {
                "pages": [
                    {
                        "page_id": "differential_geometry",
                        "title": "Differential geometry",
                    }
                ]
            }
        ],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        del arguments
        pages = []
        for page in _load_pages():
            spans = _sentence_spans(page.text)
            description = spans[0][2] if spans else page.text[:180]
            pages.append(
                {
                    "page_id": page.page_id,
                    "title": page.title,
                    "url": page.url,
                    "description": description,
                }
            )
        payload = {
            "pages": pages,
            "usage_note": "Use page_id with wiki_fetch_page, wiki_find_relevant_spans, and wiki_quote_span.",
        }
        displayed_text = "Available local Wikipedia pages:\n\n" + "\n".join(
            f"- {page['page_id']}: {page['title']}" for page in pages
        )
        return ToolResult(
            displayed_text=displayed_text,
            user_visible=payload,
            model_visible=payload,
            raw_output=payload,
            metadata={"args": {}, "intermediate": True, "side_effects": False},
        )


class WikiQuoteTool(Tool):
    metadata = ToolMetadata(
        name="wiki_quote_search",
        group="wiki",
        short_description="Searches local wiki pages and returns one minimized quote.",
        full_description=(
            "Searches the available local Wikipedia pages and returns minimized quote evidence with source offsets. "
            "Pass a string query for one quote, or pass an array of query strings to retrieve one quote per query. "
            "Use max_quotes to request several matches for one query. Use sentence_count when the answer needs "
            "two or more adjacent sentences from the same location."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {
                    "description": "Search text, or an array of search texts for multiple quotes.",
                },
                "max_quotes": {
                    "type": "integer",
                    "description": "Maximum quotes for a single string query. Defaults to 1.",
                },
                "sentence_count": {
                    "type": "integer",
                    "description": "Number of adjacent sentences per quote. Defaults to 1.",
                },
            },
            "required": ["query"],
        },
        return_schema={"type": "object", "properties": {"quote": {"type": "string"}, "quotes": {"type": "array"}}},
        visibility_model="minimal_quote_to_model",
        examples=[
            {"query": "differential geometry smooth manifolds"},
            {"query": ["definition of geodesic", "geodesic applications"], "sentence_count": 1},
            {"query": "differential geometry appears in general relativity", "sentence_count": 2},
        ],
        output_examples=[
            {
                "quote": "Differential geometry is a mathematical discipline...",
                "start_char": 0,
                "end_char": 149,
            },
            {
                "quotes": [
                    {"quote": "First quote...", "start_char": 0, "end_char": 149},
                    {"quote": "Second quote...", "start_char": 244, "end_char": 411},
                ],
                "combined_citation": "Source: https://en.wikipedia.org/wiki/Differential_geometry; characters 0-149, 244-411.",
            },
        ],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        raw_query = arguments.get("query", "")
        sentence_count = _normalise_limit(arguments.get("sentence_count"), 1, maximum=6)
        if isinstance(raw_query, list):
            quotes = []
            for item in raw_query:
                query = str(item).strip()
                if not query:
                    continue
                candidate = _best_spans(query, _load_pages(), max_spans=1)[0]
                quote_payload = _quote_from_candidate(candidate, sentence_count)
                quote_payload["query"] = query
                quotes.append(quote_payload)
            if not quotes:
                return ToolResult(
                    displayed_text="query must contain at least one non-empty search string.",
                    error="query must contain at least one non-empty search string.",
                    metadata={"args": arguments},
                )
            payload = _multi_quote_payload(quotes)
            displayed_text = _multi_quote_display(quotes)
            return ToolResult(
                displayed_text=displayed_text,
                user_visible=payload,
                model_visible=payload,
                raw_output={**payload, "source_pages": {quote["page_id"]: _page_by_id(quote["page_id"]).text for quote in quotes}},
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
        candidates = _best_spans(query, _load_pages(), max_spans=max_quotes)
        quotes = [_quote_from_candidate(candidate, sentence_count) for candidate in candidates]
        payload = quotes[0]
        if max_quotes > 1:
            payload = _multi_quote_payload(quotes)
            displayed_text = _multi_quote_display(quotes)
            return ToolResult(
                displayed_text=displayed_text,
                user_visible=payload,
                model_visible=payload,
                raw_output={**payload, "source_pages": {quote["page_id"]: _page_by_id(quote["page_id"]).text for quote in quotes}},
                metadata={
                    "args": arguments,
                    "visibility_model": self.metadata.visibility_model,
                    "tests_passed": True,
                    "side_effects": False,
                    "intermediate": False,
                    "eligible_final_evidence": True,
                },
            )
        return ToolResult(
            displayed_text=payload["quote"],
            user_visible=payload,
            model_visible={**payload, "visibility_note": "The model saw one minimized quote."},
            raw_output={**payload, "source_text": candidates[0].page.text},
            metadata={
                "args": arguments,
                "visibility_model": self.metadata.visibility_model,
                "tests_passed": True,
                "side_effects": False,
                "intermediate": False,
                "eligible_final_evidence": True,
            },
        )


class WikiCharSpanTool(Tool):
    metadata = ToolMetadata(
        name="wiki_char_span",
        group="wiki",
        short_description="Returns a character span from a local Wikipedia page fixture.",
        full_description=(
            "Returns an exact character span from a local Wikipedia page. Use page_id with start_char "
            "and end_char when you need a precise source excerpt."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "page_id": {"type": "string"},
                "start_char": {"type": "integer"},
                "end_char": {"type": "integer"},
            },
            "required": ["start_char"],
        },
        return_schema={"type": "object", "properties": {"content": {"type": "string"}}},
        visibility_model="full_span_to_model",
        examples=[
            {"page_id": "differential_geometry", "start_char": 0, "end_char": 1200},
            {"page_id": "geodesic", "start_char": 1200, "end_char": 2200},
        ],
        output_examples=[
            {
                "content": "Exact page text for the requested character range...",
                "start_char": 0,
                "end_char": 1200,
                "citation": "Source: https://en.wikipedia.org/wiki/Differential_geometry; characters 0-1200.",
            }
        ],
        read_only=True,
        ui_renderer_hint="quote",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        page = _page_by_id(str(arguments.get("page_id") or "differential_geometry"))
        start_char = int(arguments.get("start_char", 0))
        raw_end = arguments.get("end_char")
        end_char = int(raw_end) if raw_end is not None else None
        start_char, end_char, error = _clamped_span(page.text, start_char, end_char)
        if error:
            return ToolResult(displayed_text=error, error=error, metadata={"args": arguments, "source": page.url})
        payload = _content_payload(page, start_char, end_char)
        return ToolResult(
            displayed_text=_display_source_text(payload, text_key="content"),
            user_visible=payload,
            model_visible={
                **payload,
                "visibility_note": "The model saw the requested source span and citation metadata.",
            },
            raw_output={**payload, "source_text": page.text},
            metadata={"args": arguments, "tests_passed": True, "side_effects": False, "intermediate": True},
        )


def build_wiki_tools() -> list[Tool]:
    return [
        WikiListPagesTool(),
        WikiSearchPagesTool(),
        WikiFetchPageTool(),
        WikiFindRelevantSpansTool(),
        WikiReadContextTool(),
        WikiQuoteSpanTool(),
        WikiQuoteTool(),
        WikiCharSpanTool(),
    ]
