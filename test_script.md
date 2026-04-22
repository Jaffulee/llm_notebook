# Manual Adapter Test Script

This script documents manual-adapter flows that can be driven through code with `ManualDecisionStore` or through the manual cockpit UI. The goal is to verify that each example suite can be exercised without an external LLM while exposing the exact request context the model would see.

The existing automated entry point is:

```powershell
python -m pytest tests\test_manual_adapter.py -q
```

The manual adapter pattern is:

```python
store = ManualDecisionStore()
adapter = ManualAdapter(store)
controller = AgentController(adapter=adapter, registry=ToolRegistry(suite.tools), ...)

thread = Thread(target=controller.submit, args=("User prompt",), daemon=True)
thread.start()

request = store.wait_for_request(timeout=2)
store.submit_call_tool(request.request_id, "tool_name", {"arg": "value"})
```

Every `ManualRequest.messages` value should be treated as the complete model-visible context. Test helpers and the manual UI should derive all tool/evidence helpers from that message content, not from hidden session internals.

## Wiki Search Evidence Explorer

### Flow W1: Define Geodesics

User prompt:

```text
What are geodesics?
```

Manual actions:

1. `wiki_search_pages`

```json
{"query": "what are geodesics", "num_results": 2}
```

2. `wiki_fetch_page`

```json
{"page_id": "geodesic"}
```

3. `wiki_find_relevant_spans`

```json
{"page_id": "geodesic", "question": "What are geodesics?", "max_spans": 3}
```

4. `wiki_quote_span`

```json
{"page_id": "geodesic", "start_char": 0, "end_char": 170, "question": "What are geodesics?"}
```

5. `respond`

```json
{
  "content": "A geodesic is the curved-space analogue of a shortest path {{ev:REPLACE_WITH_EVIDENCE_ID}}.",
  "support_ids": ["REPLACE_WITH_EVIDENCE_ID"]
}
```

Expected outcome:

- The quote should expand to a complete sentence, not a cut-off phrase.
- Inline evidence should render as a numbered link such as `[1]`.
- The final evidence pane should show the evidence ID and citation number.

Failure signals:

- A quote ends mid-sentence.
- The response repeats raw source text without synthesis.
- The response mentions SQL or query result details in the wiki suite.

### Flow W2: Examples and Applications of Geodesics

User prompt:

```text
Give examples and applications of geodesics, as well as what they are.
```

Manual actions:

1. `wiki_search_pages`

```json
{"query": "geodesics definition examples applications", "num_results": 3}
```

2. `wiki_fetch_page`

```json
{"page_id": "geodesic"}
```

3. `wiki_find_relevant_spans`

```json
{"page_id": "geodesic", "question": "geodesics definition examples applications", "max_spans": 8}
```

4. Optional context read around the applications span:

```json
{"page_id": "geodesic", "start_char": 1600, "end_char": 2100, "context_chars": 1200}
```

5. `wiki_quote_span` for definition.

6. `wiki_quote_span` for examples/applications.

7. `respond` with concise explanation and inline evidence markers beside supported claims.

Expected outcome:

- Final support should come only from `wiki_quote_span`, not `wiki_read_context`.
- The answer should synthesize:
  - what a geodesic is;
  - simple examples such as lines or great circles;
  - applications such as navigation, relativity, graphics, robotics, or optimization.

Failure signals:

- The model flags `wiki_read_context` as final evidence.
- Heading-only spans such as `Examples.` or `Applications.` are quoted.
- Test-fixture wording appears in final evidence.

### Flow W3: Read a Page, Then Select Several Minimal Quotes

User prompt:

```text
What does differential geometry study? Give me a minimal quote.
```

This flow tests a manual, human-like workflow where the model first reads a larger page range, then selects several short final evidence quotes.

Manual actions:

1. Optional planning note with `think`.

```json
{"action": "think", "content": "I will search for the relevant page, read enough context, then select minimal supporting quotes."}
```

Expected behavior:

- The progress note should appear in later model-visible context as a `progress` block.
- It should not be treated as hidden private reasoning.

2. Search available pages. `num_results: 0` should normalize to the default of 2.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_search_pages",
  "arguments": {
    "query": "differential geometry what does it do",
    "num_results": 0
  }
}
```

Expected behavior:

- The result should include ranked pages.
- Each result should include candidate span offsets such as `snippet_start_char`, `snippet_end_char`, and `candidate_spans`.

3. Read through a larger range with `wiki_char_span`.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_char_span",
  "arguments": {
    "page_id": "differential_geometry",
    "start_char": 0,
    "end_char": 3234
  }
}
```

Expected behavior:

- The top-level evidence display should be truncated.
- The full `content` should remain available in Inspect evidence.
- The model-visible payload should use `content`, not duplicate `content` and `quote`.

4. Select multiple final quotes in one call.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "arguments": {
    "query": [
      "Differential geometry is a mathematical discipline that studies the geometry of smooth shapes and smooth spaces",
      "The subject translates questions about curved objects into questions about differentiable functions, tangent vectors, differential forms, and local coordinate systems.",
      "Differential geometry appears in general relativity, classical mechanics, geometric analysis, topology, optimization, computer vision, robotics, and shape analysis."
    ]
  }
}
```

Expected behavior:

- The tool should return one minimized quote per query string.
- The model-visible payload should include a `quotes` array and `quote_count`.
- Quote payloads should use `quote`; broad read payloads should use `content`.
- The evidence can support a final answer with several claims.

5. Alternative: select a two-sentence quote with `sentence_count`.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "arguments": {
    "query": "Differential geometry appears in general relativity",
    "sentence_count": 2
  }
}
```

Expected behavior:

- The returned quote should include the best matching sentence plus one adjacent sentence.

6. Respond with correct inline evidence syntax.

```json
{
  "action": "respond",
  "content": "Differential geometry studies smooth manifolds {{ev:REPLACE_WITH_EVIDENCE_ID}}. It converts questions about curved objects into local calculus and algebraic data {{ev:REPLACE_WITH_EVIDENCE_ID}}. It also appears in physics, analysis, topology, optimization, vision, robotics, and shape analysis {{ev:REPLACE_WITH_EVIDENCE_ID}}.",
  "support_ids": ["REPLACE_WITH_EVIDENCE_ID"]
}
```

Expected behavior:

- Inline markers must use `{{ev:ev_...}}`, not `{{ev_...}}`.
- Rendered inline markers should become numbered evidence links.

Failure signals:

- `wiki_char_span` duplicates the same text as both `content` and `quote`.
- `wiki_quote_search` duplicates the same text as both `content` and `quote`.
- A large `wiki_char_span` block floods the top-level evidence timeline.
- `wiki_quote_search` accepts an array but returns only one quote.
- The final response uses malformed inline markers that remain as raw text.

### Flow W4: Chess Championship Reasoning Stress Test

User prompt:

```text
Who won the world chess championship the most times in the last 30 years and how old are they now?
```

This is intentionally harder than a single quote lookup. It requires the model to:

- define the 30-year window;
- find the championship summary page;
- identify the player with the highest count in that window;
- find or retrieve the player's current age;
- answer with minimal quote evidence.

Manual actions:

1. Optional planning note.

```json
{
  "action": "think",
  "content": "I need championship counts within the last 30 years and then the winning player's current age."
}
```

2. Search like a search engine with short terms.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_search_pages",
  "arguments": {
    "query": "world chess championship most wins last thirty years current age",
    "num_results": 3
  }
}
```

Expected behavior:

- `world_chess_championship` should rank highly.
- Search results should expose candidate span offsets and snippets mentioning the repeated-win count.

3. Fetch or read the championship page.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_fetch_page",
  "arguments": {
    "page_id": "world_chess_championship"
  }
}
```

4. Retrieve minimal quote evidence for both the count and the age.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "arguments": {
    "query": [
      "Counting classical world championship title wins and successful title defences from 22 April 1996 through 22 April 2026, Magnus Carlsen has five",
      "As of 22 April 2026, Magnus Carlsen is 35 years old"
    ]
  }
}
```

Expected behavior:

- The result should return a multi-quote evidence block.
- One quote should support the championship-count claim.
- One quote should support the current-age claim.
- The combined citation should include separate source ranges, and may include both the championship page and the player page.

5. Respond.

```json
{
  "action": "respond",
  "content": "Using 22 April 1996 to 22 April 2026 as the last-30-years window, Magnus Carlsen has the most classical world championship wins or defences in that period. He is 35 years old as of 22 April 2026 {{ev:REPLACE_WITH_EVIDENCE_ID}}.",
  "support_ids": ["REPLACE_WITH_EVIDENCE_ID"]
}
```

Expected answer:

- Magnus Carlsen.
- Five classical world championship title wins or successful defences in the stated window.
- 35 years old as of 22 April 2026.

Failure signals:

- The answer counts Garry Kasparov's 1995 title in the last-30-years window.
- The model answers from memory rather than quote evidence.
- The evidence only supports the count but not the age.
- The model cites a broad page read instead of minimized quote evidence.

## MCP Documentation Explorer

### Flow D1: Search, Read Context, and Quote the Design Spec

User prompt:

```text
Summarise the project goal from design-spec.md with a minimal quote.
```

Manual actions:

1. `docs_search`

```json
{"query": "project goal RAG data pipeline", "num_results": 2}
```

2. `docs_find_relevant_spans`

```json
{"path": "design-spec.md", "question": "What is the project goal?", "max_spans": 3}
```

3. Optional broader context with `docs_read_context`

```json
{"path": "design-spec.md", "start_char": 0, "end_char": 220, "context_chars": 700}
```

4. Final evidence with `docs_quote_span`

```json
{"path": "design-spec.md", "start_char": 0, "end_char": 350, "question": "What is the project goal?"}
```

5. `respond`

```json
{
  "content": "The design document introduces the project scope {{ev:REPLACE_WITH_EVIDENCE_ID}}.",
  "support_ids": ["REPLACE_WITH_EVIDENCE_ID"]
}
```

Expected outcome:

- `docs_search`, `docs_find_relevant_spans`, and `docs_read_context` are exploratory.
- Final answer should be supported by concise `docs_quote_span` or `docs_quote_search` evidence.
- Inline citation should link to the final span evidence.

Failure signals:

- Final response cites `docs_read`, `docs_char_span`, or context evidence when a minimized quote was available.
- The model claims to know document sections it has not read.

### Flow D2: Multi-Quote Documentation Answer

User prompt:

```text
What does the design spec say the pipeline should do, and how will retrieval work?
```

Manual actions:

1. `docs_quote_search`

```json
{
  "query": [
    "pipeline support an MCP-based agent",
    "Searching for relevant passages given a query"
  ],
  "sentence_count": 1
}
```

2. If the quotes are too narrow or ambiguous, use `docs_read_context` around one returned range.

```json
{"path": "design-spec.md", "start_char": 0, "end_char": 200, "context_chars": 900}
```

3. If needed, call `docs_quote_span` with refined offsets from the context.

```json
{"path": "design-spec.md", "start_char": 0, "end_char": 300, "question": "What should the pipeline do?"}
```

4. `respond` with all quote evidence IDs in `support_ids`.

Expected outcome:

- Multiple quote evidence is displayed with `...` between quotes and grouped character citations.
- The response uses its own wording rather than pasting whole source passages.

Failure signals:

- The response says it inspected raw/full document text beyond what tools exposed.
- The answer lacks `support_ids` after evidence was available.

## SQL Database Explorer

### Flow S1: Top Products by Revenue

User prompt:

```text
Show top products by revenue.
```

Manual actions:

1. `db_schema`

```json
{}
```

2. `db_start_query`

```json
{
  "question": "Show top products by revenue.",
  "base_table": "orders",
  "join_template": "sales"
}
```

3. Extract `plan_id` from the model-visible request, then call `db_aggregate`.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["products.product_name"],
  "aggregates": [
    {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}
  ]
}
```

4. `db_sort`

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "column_or_alias": "total_revenue", "direction": "desc"}
```

5. `db_limit`

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "limit": 3}
```

6. `db_run_query`

```json
{"plan_id": "REPLACE_WITH_PLAN_ID"}
```

7. `respond`

```json
{
  "content": "The query produced a top-products result artifact {{ev:REPLACE_WITH_EVIDENCE_ID}}.",
  "support_ids": ["REPLACE_WITH_EVIDENCE_ID"]
}
```

Expected outcome:

- The model sees SQL, query graph, row count, schema, and artifact metadata.
- The model should not claim to inspect raw rows.
- The user-visible evidence pane should show preview rows.

Failure signals:

- The generated SQL contains invalid grouped columns.
- The response states raw row values as if the model saw them directly.
- The model gets stuck repeating evidence flagging.

### Flow S2: Percent of Revenue by Segment

User prompt:

```text
What percentage of total revenue comes from each customer segment?
```

Manual actions:

1. `db_schema`

```json
{}
```

2. `db_start_query`

```json
{
  "question": "What percentage of total revenue comes from each customer segment?",
  "base_table": "orders",
  "join_template": "sales"
}
```

3. `db_aggregate`

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["customer_segments.segment_name"],
  "aggregates": [
    {"function": "sum", "column": "order_items.revenue", "alias": "segment_revenue"}
  ]
}
```

4. `db_derive_column`

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "percent_of_total",
  "arguments": [
    {"type": "derived", "value": "segment_revenue"}
  ],
  "alias": "revenue_percent"
}
```

5. `db_sort`

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "column_or_alias": "revenue_percent", "direction": "desc"}
```

6. `db_run_query`

```json
{"plan_id": "REPLACE_WITH_PLAN_ID"}
```

7. `respond` with the execution evidence.

Expected outcome:

- Derived columns should be able to refer to aggregate aliases.
- The CTE graph should show the aggregate stage followed by the derived percent stage.

Failure signals:

- `db_derive_column` rejects `segment_revenue` as unavailable.
- The SQL does not use the CTE structure.
- The model falls back to only raw segment revenue without percentage.

## Manual Cockpit Checklist

When using provider `Manual` and model `human-manual`:

1. Submit a user prompt in the normal notebook UI.
2. Open `/dev/manual`.
3. Confirm the cockpit shows only:
   - pending request ID;
   - model messages;
   - helpers derived from model-visible context.
4. Choose an action template or tool helper.
5. Submit the JSON action.
6. Return to the main notebook and confirm the next model request or final response appears.

Failure signals:

- The cockpit exposes raw audit data that was not in `ManualRequest.messages`.
- Tool helpers are unavailable despite `available_tool_summaries` being in the model-visible request.
- Evidence helper includes evidence not present in model-visible session context.
- The controller remains stuck after submitting an action.
