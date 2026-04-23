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

### Flow W5: Recent Candidates Winner and Age Stress Test

User prompt:

```text
Which player won the most Candidates tournaments in recent time? How old are they now?
```

This catches two failure modes seen in manual runs:

- a near-miss action shape where tool arguments are placed at the top level instead of under `arguments`;
- generic tournament quotes that do not answer the "most recent wins plus age" question.

Manual actions:

1. Search short terms.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_search_pages",
  "arguments": {
    "query": "Candidates Tournament recent winners age",
    "num_results": 3
  }
}
```

Expected behavior:

- `candidates_tournament` and `ian_nepomniachtchi` should both be discoverable.
- Search result snippets or candidate spans should point to recent winners and age-supporting player facts.

2. Retrieve minimal quotes.

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "arguments": {
    "query": [
      "Among recent Candidates winners listed here Ian Nepomniachtchi is the only player named twice",
      "As of 22 April 2026 Ian Nepomniachtchi is 35 years old"
    ]
  }
}
```

The parser should also recover this near-miss provider output shape:

```json
{
  "action": "call_tool",
  "tool_name": "wiki_quote_search",
  "query": "Candidates Tournament recent winners age",
  "max_quotes": 3
}
```

Expected answer:

- Ian Nepomniachtchi.
- He is the only recent Candidates winner named twice in the local fixture set.
- He is 35 years old as of 22 April 2026.

Failure signals:

- The controller burns correction turns on a flattened `call_tool` shape.
- The answer cites only generic Candidates Tournament purpose text.
- The answer gives an age without player-page evidence.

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

- The user-visible evidence pane shows real preview rows under **Query Result**.
- The model-visible request includes SQL, query graph, row count, schema, artifact metadata, and capped model-visible result rows.
- Obfuscated model-visible rows are marked as fake or placeholder data.
- The model should not claim to inspect raw real rows.

Failure signals:

- The generated SQL contains invalid grouped columns.
- The response states raw row values as if the model saw them directly.
- The model-safe preview contains too many repeated placeholder rows and wastes context.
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

### Flow S3: Multi-Stage Monthly Aggregation

User prompt:

```text
Which segment had the highest average monthly refunds?
```

Manual actions:

1. `db_schema`

```json
{}
```

2. `db_start_query`

```json
{
  "question": "Average monthly refunds by segment",
  "base_table": "refunds",
  "join_template": "refunds"
}
```

3. Derive a month bucket.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "date_trunc",
  "arguments": [
    {"type": "literal", "value": "month"},
    {"type": "column", "value": "refunds.refund_date"}
  ],
  "alias": "refund_month"
}
```

4. First aggregation: monthly refund totals by segment.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["customer_segments.segment_name", "refund_month"],
  "aggregates": [
    {"function": "sum", "column": "refunds.refund_amount", "alias": "monthly_refund_total"}
  ]
}
```

5. Second aggregation: average monthly refund total by segment.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["segment_name"],
  "aggregates": [
    {"function": "avg", "column": "monthly_refund_total", "alias": "avg_monthly_refunds"}
  ]
}
```

6. Sort and execute.

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "column_or_alias": "avg_monthly_refunds", "direction": "desc"}
```

```json
{"plan_id": "REPLACE_WITH_PLAN_ID"}
```

Observed manual-simulation result:

- The query executed successfully.
- The graph showed `Derive refund_month`, `Aggregate`, `Aggregate stage 2`, `Sort`, and `Limit`.
- The user saw the real result preview.
- The model saw row count, result schema, SQL, CTE SQL, graph metadata, and a capped model-safe preview with fake labels/values.

Stress-test critique:

- Multi-stage aggregation works and is understandable from the graph.
- Because raw real rows are hidden from the model, the model must not treat fake model-safe values as factual. It can describe the query result evidence and point the user to the real preview.
- For ordinary analytics questions, consider developer-approved safe summaries when the model should be allowed to state actual result values.

### Flow S4: Month-Over-Month Refund Count Change With Query-Node Self-Join

User prompt:

```text
Show month over month percent change in refund counts using the previous month for comparison.
```

Manual actions:

1. `db_schema`

```json
{}
```

2. `db_start_query`

```json
{
  "question": "Month over month refund count change",
  "base_table": "refunds"
}
```

3. Derive monthly bucket.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "date_trunc",
  "arguments": [
    {"type": "literal", "value": "month"},
    {"type": "column", "value": "refunds.refund_date"}
  ],
  "alias": "refund_month"
}
```

4. Aggregate to month level.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["refund_month"],
  "aggregates": [
    {"function": "count_distinct", "column": "refunds.refund_id", "alias": "refund_count"}
  ]
}
```

5. Capture the saved query-node ID for the monthly aggregate.

6. Derive the previous-month key on the current branch.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "date_add",
  "arguments": [
    {"type": "derived", "value": "refund_month"},
    {"type": "number", "value": -1},
    {"type": "literal", "value": "month"}
  ],
  "alias": "previous_refund_month"
}
```

7. Join the current branch to the earlier aggregate node.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "right_node_id": "REPLACE_WITH_MONTHLY_QUERY_NODE_ID",
  "join_type": "left",
  "right_prefix": "prev_",
  "conditions": [
    {"left_column": "previous_refund_month", "right_column": "refund_month"}
  ]
}
```

8. Derive delta and percent change.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "subtract",
  "arguments": [
    {"type": "derived", "value": "refund_count"},
    {"type": "derived", "value": "prev_refund_count"}
  ],
  "alias": "refund_count_delta"
}
```

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "safe_divide",
  "arguments": [
    {"type": "derived", "value": "refund_count_delta"},
    {"type": "derived", "value": "prev_refund_count"}
  ],
  "alias": "refund_count_pct_change"
}
```

9. Sort by `refund_month` and execute.

Expected outcome:

- The plan graph includes the aggregate node and a later `Join prior node` step.
- The generated SQL uses a left join back to the earlier aggregate CTE with prefixed right-side columns such as `prev_refund_count`.
- The final result can expose `refund_month`, `refund_count`, `prev_refund_count`, and `refund_count_pct_change`.

Failure signals:

- The tool tries to use a query-node ID directly as a transform node ID.
- The join step loses right-side columns because prefixing is not applied.
- The model cannot continue after the join because derived aliases from the joined node are not visible.

### Flow S5: Multi-Column Math Derivation Before Aggregation

User prompt:

```text
Check revenue calculation difference by product category.
```

Manual actions:

1. Start from the sales template.

```json
{
  "question": "Check revenue calculation difference by product category",
  "base_table": "orders",
  "join_template": "sales"
}
```

2. Derive `calculated_revenue`.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "multiply",
  "arguments": [
    {"type": "column", "value": "order_items.quantity"},
    {"type": "column", "value": "order_items.unit_price"}
  ],
  "alias": "calculated_revenue"
}
```

3. Derive `revenue_difference`.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "subtract",
  "arguments": [
    {"type": "column", "value": "order_items.revenue"},
    {"type": "derived", "value": "calculated_revenue"}
  ],
  "alias": "revenue_difference"
}
```

4. Aggregate by category.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["products.category"],
  "aggregates": [
    {"function": "avg", "column": "revenue_difference", "alias": "avg_revenue_difference"},
    {"function": "max", "column": "revenue_difference", "alias": "max_revenue_difference"},
    {"function": "count", "column": "*", "alias": "line_count"}
  ]
}
```

Observed manual-simulation result:

- The query executed successfully.
- The model-visible schema showed `category`, `avg_revenue_difference`, `max_revenue_difference`, and `line_count`.
- The graph made the two derive steps visible before the aggregate stage.

Stress-test critique:

- Multi-column transformations work well when every derived value is row-level and pre-aggregate.
- A future expression builder could make chained math less verbose for humans and LLMs, especially for formulas with more than two operands.

### Flow S5: Window Function Over Aggregate Results

User prompt:

```text
For each product category, what is the top product by revenue?
```

Manual actions:

1. Aggregate revenue by category and product.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["products.category", "products.product_name"],
  "aggregates": [
    {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}
  ]
}
```

2. Rank products within each category.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "function": "row_number",
  "arguments": [],
  "alias": "category_revenue_rank",
  "window": {
    "partition_by": [{"type": "derived", "value": "category"}],
    "order_by": [{"value": "total_revenue", "direction": "desc"}]
  }
}
```

3. Filter to rank 1.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "column": "category_revenue_rank",
  "operator": "=",
  "value": 1
}
```

Observed manual-simulation result:

- The query executed successfully after the ordered CTE/model-safe iteration.
- The generated SQL computes the aggregate first, then computes `ROW_NUMBER()` in a later CTE, then filters in a later CTE:

```text
ROW_NUMBER() OVER (PARTITION BY parent.category ORDER BY parent.total_revenue DESC)
```

- The user-visible result had one top product per category.
- The model-safe result had the same row count in the manual simulation, with fake category/product labels and fake revenue values.

Stress-test critique:

- This workflow is now the key regression test for ordered late CTE behavior.
- The implementation currently handles the practical case through post-aggregate derive/filter fields. A fuller node-native `steps[]` plan remains the cleaner long-term design.
- The model-safe preview is useful for checking shape, but fake top products are not factual answers.

### Flow S6: Join Explosion Diagnostic

User prompt:

```text
Check whether joining refunds to order_items explodes rows.
```

Manual actions:

1. Start from refunds without a template.

```json
{
  "question": "Check row expansion from refunds to order items",
  "base_table": "refunds"
}
```

2. Join through orders to order items.

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "table": "orders", "from_table": "refunds"}
```

```json
{"plan_id": "REPLACE_WITH_PLAN_ID", "table": "order_items", "from_table": "orders"}
```

3. Aggregate diagnostic counts.

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": [],
  "aggregates": [
    {"function": "count", "column": "*", "alias": "joined_rows"},
    {"function": "count_distinct", "column": "refunds.refund_id", "alias": "distinct_refunds"},
    {"function": "count_distinct", "column": "orders.order_id", "alias": "distinct_orders"}
  ]
}
```

Observed manual-simulation result:

- The query executed successfully.
- User-visible preview showed row expansion: joined rows exceeded distinct refunds/orders.
- The model saw a capped model-safe preview with fake aggregate values, plus the real/model-safe row counts.

Stress-test critique:

- The query can produce the right diagnostic evidence, but fake aggregate values are not a factual substitute for real diagnostic counts.
- Join tools should expose relationship cardinality metadata and warn when a join is likely one-to-many.
- Consider a model-safe diagnostic tool such as `db_compare_counts` or `db_join_diagnostics` that returns safe aggregate comparisons without exposing arbitrary raw rows.

### Flow S7: Branch From a Previous Query Node

User prompt:

```text
Build revenue by product, then branch to revenue by category from an earlier node.
```

Manual actions:

1. Build the first branch with `db_start_query`, `db_aggregate`, and `db_sort`.

```json
{
  "question": "Revenue by product then branch to category",
  "base_table": "orders",
  "join_template": "sales"
}
```

```json
{
  "plan_id": "REPLACE_WITH_PLAN_ID",
  "group_by": ["products.product_name"],
  "aggregates": [
    {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}
  ]
}
```

2. List nodes and branch from the earlier start-query node.

```json
{"query": "Start query"}
```

```json
{
  "node_id": "REPLACE_WITH_QUERY_NODE_ID",
  "question": "Revenue by product category branch"
}
```

3. Aggregate by category on the new plan.

```json
{
  "plan_id": "REPLACE_WITH_BRANCH_PLAN_ID",
  "group_by": ["products.category"],
  "aggregates": [
    {"function": "sum", "column": "order_items.revenue", "alias": "category_revenue"}
  ]
}
```

Observed manual-simulation result:

- Branching from the prior node worked.
- The branch produced a separate executable plan and final evidence.

Stress-test critique:

- Query-node reuse is functional.
- The node list could be more helpful if it highlighted branch suitability, current output columns, and whether the node is before or after aggregation.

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
