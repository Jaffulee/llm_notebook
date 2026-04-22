# Search Evidence Explorer Design

This document contains the future web-search evidence example material split out from the root framework design document.

## 20. Search Evidence Explorer

The search evidence explorer should be a separate example tool suite that demonstrates web retrieval with quote-grounded answers. The intended result is similar to an AI search summary, but every final answer must be supported by a genuine source quote displayed as evidence.

Core principle:

- the model should not answer from its own knowledge
- the model should not use search-result snippets as final evidence
- the model should answer only from quoted spans extracted from fetched source pages
- the quoted span should be as short as possible while still directly supporting the answer
- each quote should carry source URL, title, and stable character offsets into normalized extracted text

Recommended tool set:

- `web_search`: searches the web for the user question and returns ranked metadata. Inputs should include `query` and optional `num_results`, defaulting to 2.
- `web_fetch_page`: fetches a result URL, extracts readable text, normalizes it, and stores stable character indices.
- `web_find_relevant_spans`: ranks candidate passages within fetched page text for the current question.
- `web_quote_span`: accepts `page_id`, `start_char`, and `end_char`, then returns the smallest valid quote span. This should be the only evidence type accepted for final answer support.

Provider model:

- define a `SearchProvider` interface so the suite can swap providers without changing the evidence workflow
- support `GoogleJsonSearchProvider` for Google Programmable Search JSON API
- support `BraveSearchProvider` or `TavilySearchProvider` as alternate API-backed options if configured
- support `ManualSeedProvider` where the user or tests provide URLs directly
- support `MockSearchProvider` for deterministic tests
- optionally support `ExperimentalGoogleHtmlProvider`, disabled by default, for local experiments only

Direct Google result scraping should not be the default. It is technically possible, but brittle: Google result markup changes, bot detection is common, CAPTCHA and consent interstitials can appear, and automated scraping may violate terms. For no-key development, use `ManualSeedProvider` and `MockSearchProvider`. Those providers still prove the important workflow: fetch pages, extract text, select minimal spans, create quote evidence, and force final answers to cite quote evidence.

Quote minimization should be enforced by tools or controller rules, not only by prompt wording:

- default `max_quote_chars`, such as 500
- reject or shrink quotes that include unrelated neighboring paragraphs
- return a smaller candidate when the requested span is too broad
- require final support IDs to refer to `web_quote_span` evidence, not search or fetch evidence
- store full fetched text in raw/user-visible evidence details while giving the model only capped projections and candidate spans
- preserve exact character offsets against the normalized extracted text

Typical final evidence block:

```json
{
  "source_title": "Example source title",
  "url": "https://example.com/page",
  "page_id": "page_abc123",
  "start_char": 1842,
  "end_char": 1927,
  "quote": "minimal quoted text here",
  "quote_char_count": 85
}
```

The top-level renderer should show the source title, domain or URL, quote, and character range. Expanded evidence should show search metadata, fetch metadata, extraction diagnostics, candidate spans, and raw audit details.

Search API options:

- Google Programmable Search JSON API is the cleanest Google-backed path and has a small free daily quota.
- Brave Search and Tavily may be easier to configure depending on current pricing and quotas.
- SerpAPI is convenient but usually mainly paid.
- Manual and mock providers should be included even when an API provider exists, because they make tests deterministic and keep the quote-evidence pipeline usable without external credentials.

Suggested dependencies for a proof of concept:

- `httpx` for fetching
- `beautifulsoup4` as a simple fallback extractor
- `trafilatura` or `readability-lxml` for better article extraction
- optional `rank-bm25` or a simple deterministic lexical scorer for span candidates

Acceptance tests:

- search defaults to two results
- manual/mock provider works without credentials
- fetched text has stable character indices
- `web_quote_span` returns text exactly matching the normalized source substring
- over-broad quote requests are rejected or minimized
- final response is blocked when no quote evidence is flagged, if `force_evidence` is enabled
- search snippets cannot be flagged as final answer evidence
- multiple quote spans can support synthesis, but each quote remains minimal

### 25.3 Search Evidence Example

User asks:

```text
What changed in the latest Python release?
```

Possible loop:

1. User input block is created.
2. Progress summary says the model is searching for source-backed evidence.
3. `call_tool` runs `web_search` with `num_results=2`.
4. `call_tool` runs `web_fetch_page` for one or more result URLs.
5. `call_tool` runs `web_find_relevant_spans` to locate candidate answer passages.
6. `call_tool` runs `web_quote_span` with the smallest character range that directly supports the answer.
7. Controller or tool marks the quote evidence as eligible final evidence.
8. Model responds using only the quoted evidence.

Rendered result:

- final evidence block with source title, URL, minimal quote, and character range
- expandable evidence details with search result metadata, fetch/extraction metadata, candidate spans, and raw audit data
- response block with a concise answer and support link to the quote evidence

Expected model-visible quote evidence:

- source title
- source URL or domain
- normalized quote text
- start and end character offsets
- visibility note explaining that the quote is the supportable source text

Expected model-invisible or compacted data:

- full fetched page text after initial extraction, except through quote or candidate-span tools
- raw HTML by default
- search-result snippets as final support

### Phase 5: Search Evidence Test Case

- add a `search_evidence_explorer` tool suite
- implement `ManualSeedProvider` and `MockSearchProvider` first so the quote workflow can be tested without external credentials
- add optional API-backed providers such as Google Programmable Search JSON API, Brave Search, or Tavily
- implement web page fetching and readable text extraction
- normalize extracted text and preserve stable character offsets
- implement candidate span ranking
- implement `web_quote_span` with quote minimization and max-length enforcement
- require quote-span evidence for final answers when `force_evidence` is enabled
- render quote evidence with source title, URL, quote, and character range
- test that search snippets and broad fetched pages cannot be used as final evidence

