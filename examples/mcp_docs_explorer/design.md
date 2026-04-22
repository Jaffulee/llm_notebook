# MCP Documentation Explorer Design

This document contains the documentation explorer material split out from the root framework design document.

### 20.2 MCP Documentation Explorer

Purpose:

- demonstrate quote-grounded navigation over uploaded or local documents
- reuse the same source-text evidence pattern as the wiki and future web search examples
- test both prose documents and line-oriented documentation such as profiles, config notes, and structured text
- prove that broad reads and context windows remain intermediate while final answers cite minimized document quotes

Typical evidence:

- minimized quote evidence from `docs_quote_span` or `docs_quote_search`
- broad context evidence from `docs_read`, `docs_read_context`, or `docs_char_span` for intermediate reasoning
- document path
- character offsets into normalized document text
- combined source ranges when one evidence block contains multiple quotes

Typical response:

- short natural-language answer or paraphrase with inline evidence links and support IDs

Current local implementation:

- `docs_search` searches filenames and document text, returning ranked documents with candidate span offsets.
- `docs_read` exposes a capped document prefix.
- `docs_find_relevant_spans` ranks candidate answer spans inside one document.
- `docs_read_context` and `docs_char_span` provide broader intermediate context or manual paging.
- `docs_quote_span` minimizes known offsets to a final-evidence quote.
- `docs_quote_search` searches across documents for one or more minimized quote spans, including array queries and combined citations.

Manual simulation checks should include:

- a prose document query that avoids selecting Markdown headings as final evidence;
- a line-oriented document query that selects exact field lines rather than unrelated prose;
- a multi-quote answer spanning more than one document;
- confirmation that broad reads are not used as final support when a quote tool is available.

