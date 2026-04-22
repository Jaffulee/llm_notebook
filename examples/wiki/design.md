# Wiki Example Design

This document contains the wiki/source-quote example material split out from the root framework design document.

### 20.1 Wiki Citation Creator

Purpose:

- demonstrate direct evidence citation
- prove quote provenance workflow
- show minimized quote plus metadata in an evidence block
- demonstrate broader intermediate reading before selecting final evidence

Typical evidence:

- minimized quote evidence from `wiki_quote_span` or `wiki_quote_search`
- broad context evidence from `wiki_fetch_page`, `wiki_read_context`, or `wiki_char_span` for intermediate reasoning
- URL
- character offsets
- combined source ranges when one evidence block contains multiple quotes

Typical response:

- short natural-language answer or paraphrase with inline evidence links and support IDs

Current local implementation:

- `wiki_search_pages` ranks local page fixtures and returns candidate span offsets.
- `wiki_fetch_page` exposes page metadata and a capped prefix.
- `wiki_find_relevant_spans` ranks sentence-level spans inside one page.
- `wiki_read_context` and `wiki_char_span` provide broader intermediate context.
- `wiki_quote_span` minimizes a requested source range to the smallest supporting sentence or adjacent sentence group.
- `wiki_quote_search` searches across pages for one or more minimized quote spans, including array queries and combined citations.

### 25.1 Wiki Example

User asks:

```text
What does differential geometry study? Give me a minimal quote.
```

Possible loop:

1. User input block is created.
2. Progress summary says the model is looking for the relevant page and quote.
3. The compact tool cards show available wiki tools.
4. If needed, `search_tools` returns full wiki tool docs and examples.
5. `call_tool` runs `wiki_search_pages` with short search terms such as `differential geometry smooth manifolds`.
6. The model uses candidate span offsets to choose whether to read broader context with `wiki_char_span` or quote directly.
7. `call_tool` runs `wiki_quote_span` or `wiki_quote_search`.
8. Evidence block is created with minimized quote text, URL, character range, and citation metadata.
9. Model emits `respond` with support IDs and optional inline evidence markers.

Rendered result:

- evidence block with minimized quote, URL, character range, and metadata expansion
- response block with short natural-language answer and evidence links

The user can compare the model's answer against the quote.

### Phase 2: Wiki Test Case

- implement wiki evidence tools
- validate quote provenance workflow
- test evidence promotion
- test progress summary behavior

