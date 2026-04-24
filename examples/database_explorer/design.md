# Database Explorer Design

This document contains the database explorer material split out from the root framework design document.

### 20.4 Database Explorer

Purpose:

- demonstrate model-safe restricted visibility
- show SQL or dataframe operations plus results
- serve as the flagship long-term demo

Typical evidence:

- query text
- returned rows shown inline up to the configured display budget
- execution metadata
- optional expanded stored rows in evidence details

Recommended database visibility:

- user sees the real query result and query
- model sees developer-selected projections such as schema, row counts, safe summaries, or obfuscated values
- UI states clearly that the model did not see all row-level data

Current database explorer test case:

- use a local SQL database file stored outside Git tracking
- generate test data using a committed Python script
- commit schema metadata, data dictionary, and generator code
- do not commit generated database files or generated data exports
- run all model-triggered query work in an isolated local SQL environment
- expose the database explorer as its own isolated `ToolSuite`

Current local SQL environment:

- use DuckDB for local analytical SQL and CTE-heavy query plans
- keep generated database files under `examples/database_explorer/data/`
- add generated database files, journals, and exports to `.gitignore`
- provide `python -m examples.database_explorer.cli generate-db` to rebuild the local database

Recommended generated dataset:

- create a synthetic business dataset with no real personal data
- include enough relationships to make multi-step analysis meaningful
- start with tables such as `customers`, `customer_segments`, `orders`, `order_items`, `products`, `regions`, and `refunds`
- include a data dictionary with column descriptions, semantic categories, sensitivity labels, and allowed operations
- include deterministic seeds so test runs can be reproduced

Model interaction policy:

- the database toolbox should be usable by a human operator without relying on hidden model behavior
- each tool should correspond to a clear, bite-sized restructuring operation that a human could choose, inspect, undo by branching, and combine with other blocks
- complex analysis should emerge from chaining transparent blocks, not from a single opaque "answer my question" tool
- the model should primarily interact through packaged reusable query blocks rather than free-form SQL
- examples of reusable blocks include select columns, filter rows, sort, aggregate, group by, pivot, join, limit, and preview query plan
- these blocks should resemble common Alteryx-style workflow steps
- each block should produce or update a query plan object
- the model should be encouraged to compose simpler blocks into a more complex query
- the model may see the generated SQL query text
- the model should not see raw real query result rows unless a future explicit developer mode allows it
- the model may see tool-owned model-visible result rows generated from obfuscated or placeholder data

Recommended database tool set:

- `db_schema`: returns tables, columns, types, row counts, relationship hints, and data dictionary summaries
- `db_describe_table`: returns detailed metadata for one table, including column descriptions and sensitivity labels
- `db_start_query`: creates an empty query plan for a base table or approved join template
- `db_select`: chooses columns for a query plan
- `db_filter`: adds validated filters to a query plan
- `db_join`: adds one validated relationship join to an existing query plan and can be called repeatedly for custom multi-table paths
- `db_distinct`: returns a distinct list of selected columns
- `db_derive_column`: creates a new named column from a documented SQL function or operator
- `db_aggregate`: adds group-by and aggregate expressions to a query plan
- `db_pivot`: creates a pivot-style grouped result from approved dimensions and measures
- `db_sort`: adds ordering to a query plan
- `db_limit`: applies a row cap to a query plan
- `db_preview_sql`: renders the generated SQL without executing it
- `db_run_query`: validates and executes a query plan, returning user-visible real results plus model-visible metadata and capped model-visible result rows
- `db_show_result_rows`: returns more real rows from a stored result artifact to the user while keeping raw rows hidden from the model
- `db_list_query_nodes`: lists or searches reusable query nodes created during the current tool-suite session
- `db_use_query_node`: creates a new branch query plan from a previously saved query node
- `db_search_results`: searches prior result metadata by user question, query purpose, tables, columns, and tags

Query-plan transformation tools should include a deterministic SQL preview in their model-visible output when the plan is renderable. Explicit `db_preview_sql` remains useful for audit and manual inspection, but it should not be required before `db_run_query` if the latest query-plan output already exposed the generated SQL.

Optional future tools:

- `db_write_sql`: accepts full SQL from the model behind stricter validation and disabled-by-default configuration
- `db_save_result`: persists a result artifact with question, query, metadata, and visibility policy
- `db_profile_column`: returns safe column summaries without exposing raw values
- `db_compare_results`: compares saved result artifacts
- `db_summarize_columns`: computes configured aggregate summaries across many columns, such as count, count null, count distinct, min, max, and average
- `db_union`: combines compatible query nodes or plans
- `db_materialize_node`: materializes a query node as a temporary table or view with an explicit expiry policy
- `db_save_view`: saves a vetted reusable query/view definition for later sessions

Query guardrails:

- allow only read-only SQL in v1
- require single-statement execution
- block `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `ATTACH`, `DETACH`, and unsafe pragmas
- apply default row and time limits
- allow only approved tables and columns from the data dictionary
- validate generated SQL with a parser where practical, falling back to conservative string checks only as a secondary defense
- store the generated SQL and validation outcome in evidence metadata
- block duplicate identical query executions when an existing result artifact can be reused

Result visibility:

- user-visible evidence should show query text, real returned rows, row count, column names, and execution metadata
- expanded user-visible details may include more stored real rows up to configured caps
- model-visible evidence should include the query text, table and column metadata, row count, result schema, model-visible result rows, safe aggregates if configured, and result artifact ID
- model-visible evidence should not include raw real result rows by default
- every database evidence block should state which result parts the model did and did not see

Result artifact persistence:

- v1 may store result artifacts in session memory first
- the next step should persist result metadata locally, not necessarily full result rows
- each saved result should include the user question it was intended to answer, generated SQL, source tables, selected columns, row count, timestamp, evidence ID, and visibility policy
- saved metadata should be searchable by the model through a dedicated tool
- long-term persistence should be local-first and move to database-backed session storage later

Current implementation learning:

- packaged query blocks are easier to audit than full free-form SQL
- models need fully qualified column names or deterministic alias resolution
- model-visible tool errors must include safe recovery hints
- staged tool discovery reduces invalid tool calls
- generated database maintenance tools should be CLI/developer tools, not LLM tools
- database evidence benefits strongly from table renderers at the top level
- strict join templates are useful as safe starting points but become a capability trap when the answer requires crossing template boundaries
- model-facing query tools should expose the currently available tables and possible next joins after each planning step
- aggregate tools should avoid carrying stale raw selected columns into grouped SQL
- raw real rows hidden from the model protect visibility boundaries; model-visible rows reduce vagueness by showing shape and selected values, but factual answer values still require user-visible evidence or explicit safe summaries unless the result column policy is `real`
- repeated evidence-flagging should be treated as a controller issue and converted or blocked instead of spending more model turns
- node IDs are useful but not self-explanatory; query nodes need labels, parent IDs, source tool names, and enough graph context for the model to choose the right branch point
- manual investigation exposed a separate class of failures: the system may be technically node-native while still presenting stale linear-plan wording, duplicated SQL payloads, or unclear available-column information to the model
- manual investigation should treat token-heavy repeated context as a correctness issue for the product surface, not only as a performance concern

The database explorer now creates framework-level `query_result` artifacts from executed query plans. These artifacts can later be searched, embedded for RAG, or represented in a graph with nodes for questions, tables, columns, query plans, evidence blocks, and result artifacts.

Current database toolbox state:

- The current implementation supports schema inspection, table description, optional gated column statistics, query-plan creation, column selection, distinct lists, filters, repeated validated joins, grouped aggregation, pivot-as-aggregation, sorting, limiting, SQL preview, query execution, result metadata search, query-node listing, query-node branching, and stored-row expansion for the user.
- Count, count-distinct, min, and max are available broadly by default. `sum` and `avg` remain metadata-guided. Developers can enable strict aggregation validation for tighter suites.
- Join templates can be treated as executable shortcuts or disabled as execution shortcuts while remaining useful documentation/examples.
- Query-plan tools emit executable node-native CTE SQL and directed query graph metadata for audit and model reasoning.
- Query nodes persist in memory for the current tool-suite instance and record the tool plus arguments that created each node.
- `db_use_query_node` lets the model go back to a previous node and create a new query-plan branch with a fresh plan ID.
- `db_join` should support joining the current branch to a previous query node, which enables self-join patterns such as month-over-month comparisons without leaving the block model.
- Query execution now uses the CTE renderer, so the SQL shown in evidence is the same block-structured SQL that is executed.
- Query execution runs the generated SQL against both the real database and a model-safe in-memory database, exposing real rows to the user and model-visible result rows to the model.
- Query node persistence is session-memory metadata by default. An expiry timestamp can be attached through configuration, but physical temporary views/tables and cross-process persistence are future work.
- Each transform tool can target an earlier transform with `input_node_id`, so aggregate -> join -> aggregate style workflows are first-class rather than special-cased.

Manual-investigation findings that should drive the next cleanup pass:

- The product should expose one join tool, not separate table-join and query-node-join tools. `db_join` should accept the needed join mode, target, and conditions rather than splitting the mental model across `db_join` and `db_join_query_node`.
- Join conditions should be structured and extensible enough to support non-equi joins, not only validated equality joins.
- The visible graph should represent reusable node structure clearly, including multiple incoming edges and reused upstream nodes, rather than looking like a mostly linear sequence.
- The graph renderer should support an interactive map view with pan and zoom so larger reusable DAGs remain inspectable without forcing the user to read raw SQL first.
- Node summaries shown to the model should be compact transform summaries, not null-heavy generic objects with every unused field serialized.
- Evidence payloads should avoid duplicate fields when `sql` and `cte_sql` are identical.
- Model-visible context should avoid replaying the same plan, SQL, schema, and observation payloads across both `session_blocks` and `recent_observations` unless each copy adds distinct value.
- The visibility note shown in evidence must depend on the active visibility mode. Real-mode model visibility and obfuscated-mode model visibility require different explanations.
- In developer real-mode, the model-visible result rows should be identical to the user-visible rows within the configured row/cell budget.
- Model-visible docs should consistently use one argument vocabulary. Function docs, tool schemas, and examples should all use the same field names such as `type`, not a mixture of `kind` and `type`.
- Tool docs should describe node-native column references in terms of columns available from the selected node, not only in terms of base `table.column` examples.
- The product should expose the currently available columns, types, and lineage for a node after each transform so models and humans do not need to infer them from generated SQL aliases.
- Exact-name tool or function searches should rank the exact match first; fuzzy search alone is not enough for manual operation.
- The explorer should add a node-level describe/statistics tool that can summarize the current node output with one row per column and useful profile metrics such as count, count null, count distinct, min, max, and average where valid.
- Manual-mode verification should explicitly inspect whether model-visible context stays compact enough to complete multi-step workflows without avoidable token blow-ups.
- The always-on context should contain compact tool cards and compact artifact summaries. Full docs, full examples, and full SQL should be fetched on demand rather than replayed every turn.
- After a malformed tool submission, the controller should surface targeted documentation for the attempted tool in the next model-visible request, including the expected `call_tool` wrapper shape and one or more valid examples.
- The manual cockpit should be treated as a separate human-facing surface from the evidence viewer. Improvements to evidence details do not by themselves make manual testing usable.
- In manual mode, database tools with higher cognitive load, especially `db_derive_column`, `db_join`, and `db_aggregate`, should present human-readable guidance beyond raw JSON:
  - exact `tool_name`
  - required and optional arguments
  - valid example payloads
  - common patterns such as monthly bucketing, grouped counts, and node-to-node joins
- The cockpit should make function help easy to reach when using `db_derive_column`, including exact-name lookups for `db_describe_function` and `db_list_functions`.
- The cockpit should display malformed-action recovery help prominently when the controller has injected targeted tool guidance into the next request.

Human-composability principle:

- Every model-facing data tool should also make sense as a human-facing block in a workflow builder.
- Tool outputs should explain what changed, what tables/columns are now available, what SQL would be generated, what node was created, and where the user/model can branch next.
- Tests should include realistic multi-step workflows rather than only unit-style single-tool checks. Example workflows should cover top-N product analysis, latest-period filtering, refund-to-product joins, branching from an earlier node, and reusing prior nodes.
- A human should be able to reproduce the LLM's work by reading the evidence blocks and replaying the same tool calls with the same arguments.
- A human should not have to reverse-engineer renderer-generated SQL aliases such as `refunds_refund_id` in order to continue building the workflow. Public node outputs should stay in the logical workflow language.
- If a human makes a plausible mistake because the docs or evidence were ambiguous, the product surface should be treated as wrong even if the backend validation behaved correctly.
- A human testing through the manual cockpit should not need outside repo knowledge to complete a normal database workflow. If the operator must inspect source code to understand a tool, the cockpit/help surface is insufficient.

Manual cockpit requirements for the database explorer:

- The pending manual request page should show the currently available database tools in the same order and shape the model sees them.
- Selecting a database tool should render:
  - a concise explanation of when to use it
  - the exact wrapper shape for `call_tool`
  - tool-specific examples
  - argument-specific notes for nested structures
- For `db_derive_column`, the cockpit should show the `arguments` array shape explicitly and include examples for:
  - `date_trunc`
  - `date_add`
  - arithmetic functions such as `subtract`
  - post-aggregate functions such as `percent_of_total`
- For `db_join`, the cockpit should distinguish:
  - validated table joins
  - custom condition joins
  - node-to-node joins using `right_node_id`
- For `db_aggregate`, the cockpit should show that multiple aggregates are supplied as multiple items in the `aggregates` array and that top-N analysis is usually `db_aggregate -> db_sort -> db_limit`.
- When node output columns are available, the cockpit and evidence UI should both prefer logical refs and output names over renderer-internal aliases.
- Manual database testing should use the cockpit and exposed request content only; passing tests that rely on repo knowledge should not count as sufficient proof of usability.

Known database toolbox pitfalls:

- **Template anchoring**: models may over-trust an initial join template and conclude a task is impossible when `db_join` could extend the plan. Tool documentation should emphasize "templates are starting points, not the full capability boundary."
- **Wrong branch point**: models may branch from the latest node even when they need to go back before a filter, aggregation, sort, or limit. Query-node lists should make parentage and transform labels obvious.
- **Late-node carryover**: branching from a node after sort/limit can accidentally preserve those constraints. The model needs clear guidance that `db_use_query_node` copies the whole plan state at that node.
- **Opaque node IDs**: IDs alone are not enough. The model needs labels, source tools, arguments, graph nodes, SQL, and parent links in the node summary.
- **Model-safe values are not facts**: because the model cannot see raw real rows, it must not treat obfuscated model-visible values as factual results. If the final answer needs actual values, the response should point to user-visible evidence or use a developer-approved safe summary.
- **Aggregation expressiveness**: common questions require `count distinct`, date buckets, multi-stage aggregation, window functions, and aggregation over every numeric column. The current block set is useful but still below an Alteryx/dbt-style analytical toolbox.
- **Filter expressiveness**: users will ask for null checks, date ranges, latest periods, "contains", "starts with", and multi-condition logic. Filters should support these through structured operators rather than model-authored SQL strings.
- **Duplicate column names**: broad joins and `SELECT *` produce duplicate column labels. Selection, aliasing, and result display should avoid ambiguous output whenever possible.
- **Evidence/tool loops**: evidence flagging, duplicated tool calls, and repeated "continue" thoughts should be controller-guarded so weak models cannot spend the run budget on no-op state changes.
- **CTE verbosity**: executable CTE SQL is more faithful to the workflow graph but can be verbose. The UI should make graph nodes easy to scan and keep raw SQL in evidence details.
- **Documentation drift**: tool summaries, full tool docs, function catalogs, examples, and evidence payloads can diverge over time. This creates avoidable model errors and should be caught with consistency tests.
- **Duplicate context serialization**: if the controller replays overlapping schema, plan, SQL, and observation payloads in multiple context sections, token usage rises quickly and the model becomes less effective on longer tasks.
- **Public/private column-reference drift**: showing internal SQL aliases without also showing the logical available columns at each node can push users and models toward invalid references.

Recommended database toolbox roadmap:

1. Collapse all join behavior into a single `db_join` contract with node-targeting and structured join conditions, replacing separate join-tool variants.
2. Expose compact node summaries with the available logical columns, types, and lineage after each transform.
3. Remove redundant model-visible payload duplication, especially identical `sql`/`cte_sql` pairs and overlapping context replay across multiple controller sections.
4. Make visibility notes and result-surface metadata conditional on the active visibility mode, including true real-mode behavior for developer trials.
5. Add a node-level describe/profile tool for fast inspection of current outputs without forcing the model or user to infer structure from SQL.
6. Continue hardening the node-native planner and keep every transform branchable through `input_node_id`.
7. Keep the per-turn model context compact by replaying only recent compact evidence blocks and compact artifact metadata, while leaving full docs and full SQL available on demand.
8. Separate logical graph rendering from execution rendering only if a future backend needs it; today both are intentionally aligned.
9. Add branch-safe transform tools: clone, rename, drop columns, summarize, union, and reset sort/limit/filter from a branch.
10. Continue hardening multi-stage aggregation and late analytical transforms; aggregate outputs can already feed later aggregate, derive, filter, and join stages when the required keys remain available.
11. Add materialization controls: session temp view/table by default, configurable expiry, optional persisted view definition, and explicit developer policy for storing row-level results.
12. Extend deterministic model-visible result summaries and column-level visibility policy so the model can reason about allowed values without seeing arbitrary raw real rows.
13. Upgrade the manual cockpit for database suites so it renders tool-specific guidance, nested argument examples, and function-help shortcuts rather than relying mainly on raw schema JSON.

Lineage-aware result provenance:

- Result visibility policy should ultimately be computed from column lineage instead of mostly from result names.
- Derived columns should inherit policy from their source arguments.
- Aggregate aliases should inherit the strongest relevant source policy from grouped and aggregated inputs.
- Columns brought in through node-targeted `db_join` should preserve provenance from the right-side node under their configured prefix, such as `prev_refund_count`.
- Shared columns in the base silver-layer tables should inherit the same lineage-aware policy automatically rather than duplicating policy by hand.
7. Add graph retrieval: list relevant nodes by question, table, column, source tool, branch ancestry, result artifact, or SQL fragment.
8. Add a SQL AST layer for more complex expressions and validation. `sqlglot` is a strong candidate if the project grows beyond simple renderers.

Developer configuration principles:

- `DB_STRICT_AGGREGATIONS=true` should enforce data-dictionary aggregation permissions exactly.
- With strict aggregation disabled, `count`, `count_distinct`, `min`, and `max` should be broadly available because they are core restructuring and deduplication tools.
- `DB_ENABLE_JOIN_TEMPLATES=false` should let templates act as documentation/examples while requiring the workflow to add joins explicitly with `db_join`.
- Future database suites with rich schemas should be able to choose between shortcut-heavy guided mode and freer Alteryx-style block composition.

Derived-column and function-tool design:

- Add a function catalog that is separate from the data dictionary. The catalog should list allowed SQL functions/operators, their descriptions, supported dialects, argument schemas, return type rules, examples, and safety notes.
- The model should not write arbitrary function SQL. It should call a structured tool such as `db_derive_column` with a function ID, typed arguments, and an output alias.
- Function arguments should support typed references:
  - `{"type": "column", "value": "orders.order_date"}`
  - `{"type": "literal", "value": "month"}`
  - `{"type": "number", "value": 7}`
  - `{"type": "expression_ref", "value": "derived_alias"}` for later multi-step expressions.
- Example function catalog entries:
  - `date_trunc(part, date_column)`: returns a bucketed date/time value.
  - `date_add(part, amount, date_column)`: returns a shifted date/time value.
  - `concat(values...)`: returns a string.
  - `lower(text_column)`, `upper(text_column)`, `trim(text_column)`: string cleanup.
  - `safe_divide(numerator, denominator)`: numeric ratio with null-on-zero behavior.
  - arithmetic operators such as `add`, `subtract`, `multiply`, and `divide`.
  - conditional `case_when` for controlled branching logic.
- `db_derive_column` should create a new query node and make the output alias available to later `db_select`, `db_filter`, `db_aggregate`, `db_sort`, and additional derive calls.
- Function docs should be available through model tools:
  - `db_list_functions`: compact list by category and input/output types.
  - `db_describe_function`: full documentation, argument schema, examples, and dialect rendering.
- Function rendering should be deterministic and dialect-aware. For DuckDB, `date_trunc('month', orders_order_date)` is valid; another backend may require different syntax.
- Function validation should check source column availability, argument types, literal enums, alias safety, and whether the function is allowed in the current suite.
- The graph should render derive nodes explicitly with the function name and output alias, and hover details should include the function arguments.
- Function documentation, tool schemas, and examples should use the same argument-field language. If the tool accepts `{"type": "literal", "value": "month"}`, the docs should not describe the executable payload using a different field such as `kind`.
- Tests should include realistic derived workflows:
  - derive `order_month = date_trunc('month', orders.order_date)`, aggregate revenue by `order_month`
  - derive margin or ratio columns from existing numeric measures
  - derive normalized strings with `lower`/`trim`, then distinct or group by the result
  - derive a shifted date with `date_add`, then filter against it

Manual investigation methodology for the database explorer:

- Run realistic controller-level tasks through manual mode and inspect the exact model-visible request, not only the final SQL or final answer.
- Attempt the task using only the shown tool docs, examples, node summaries, and evidence payloads.
- Record where a reasonable operator is pushed toward the wrong reference, wrong tool, or wrong mental model by the presented metadata.
- Treat the following as design failures even when the backend technically works:
  - duplicate or bloated model context
  - stale documentation or conflicting field names
  - node outputs that are hard to discover
  - graph renderings that hide reusable structure
  - visibility notes that do not match the actual visibility mode
  - a manual cockpit that remains hard to use even after the model-visible request has been improved
- Include at least one operator-style pass that intentionally uses `search_tools` and function-doc lookup rather than hidden repo knowledge, so the exposed docs are tested as they are meant to be used.
  - evidence details that expose internal renderer aliases more clearly than public logical columns
- Convert those findings into:
  - controller/context compaction changes
  - tool-surface cleanup
  - doc/schema/example consistency fixes
  - focused regression tests
  - reusable manual stress scripts

### 23.3 Future Database Explorer Features

The database explorer should move from a mutable query-plan object toward an immutable directed graph of query nodes.

Near-term:

- persist query-node metadata beyond a single tool-suite instance
- store node lineage, source tool, tool arguments, generated executable CTE SQL, graph metadata, expiry, and visibility policy
- let the model list, search, reuse, and branch from previous query nodes
- make query-node summaries compact enough for model context but detailed enough to avoid wrong-branch selection
- avoid showing duplicate SQL blocks when executable CTE SQL is already the SQL used

Medium-term:

- continue tightening parity between executable CTE SQL and the displayed directed graph
- optionally materialize selected nodes as DuckDB temporary views or temporary tables
- expire materialized nodes at session end by default
- support developer-configured longer expiry for selected views or metadata
- add view-definition persistence without automatically persisting row-level results
- add node-level cache invalidation when source data, schema metadata, or visibility policy changes

Longer-term:

- support joining two existing query graphs by selected nodes
- support reusable query/view libraries similar to dbt models
- support graph-level optimization, such as pruning unused nodes and merging compatible transforms
- allow controlled promotion from temporary node to named reusable view
- expose lineage from final answer claims to response support, evidence, result artifact, query node, source columns, and source tables

The default safety posture should remain local-first and read-only. Physical materialization should be an explicit tool behavior with visible metadata, not a silent side effect of every planning step.

### 25.2 Database Example

User asks:

```text
Which customer segment had the highest revenue last quarter?
```

Possible loop:

1. User input block is created.
2. Progress summary updates.
3. `search_tools` inspects the database tool group.
4. `call_tool` runs `db_schema` or `db_describe_table` to inspect model-safe metadata.
5. `call_tool` composes a query plan using reusable blocks such as `db_start_query`, `db_filter`, `db_aggregate`, and `db_sort`.
6. Each query-plan tool output includes a reusable query node with parentage, source tool, arguments, generated executable CTE SQL, and graph metadata.
7. If the model needs to revise the workflow, it can call `db_list_query_nodes` and `db_use_query_node` to branch from a previous node.
8. The latest query-plan tool output includes generated SQL; optionally `call_tool` runs `db_preview_sql` for an explicit audit step.
9. `call_tool` runs `db_run_query`, which validates the generated SQL and executes it in the isolated local database.
10. The same SQL is also executed against model-safe generated tables for capped model-visible result rows.
11. Evidence block stores query text, execution metadata, user-visible real result rows, and model-visible result metadata plus fake/placeholder rows.
12. Tool exposes only a model-safe projection to the model; raw real result rows remain hidden from the model.
13. Optional result metadata is saved for later search.
14. Model flags evidence and responds.

Rendered result:

- visible evidence with query text and returned-row table
- expanded evidence with full details and intermediate steps
- response with natural-language answer
- visibility note that the model saw a restricted data projection

Expected model-visible result after query execution:

- generated SQL text
- query plan ID and result artifact ID
- source tables and columns used
- result row count
- model-safe row count
- result schema
- capped model-visible result rows marked as fake or placeholder values
- validation status
- optional deterministic safe summaries
- explicit note that raw real row-level values were not visible to the model

Expected user-visible result after query execution:

- generated SQL text
- query validation details
- returned-row table
- row count and execution metadata
- expanded result table up to configured caps
- result artifact metadata and intended user question
- reusable query-node ID and parent node ID

### Phase 4: Database Test Case

- add a generated local SQL fixture database
- commit the generator script, schema metadata, and data dictionary
- keep generated database files and query exports out of Git
- add schema-aware database tools
- add Alteryx-style reusable query-building blocks
- add query-plan objects and SQL rendering
- add directed query-node metadata and branch-from-node tooling
- add read-only SQL validation and execution guardrails
- add restricted model visibility projections that hide raw result rows
- add capped model-visible result rows generated from fake/placeholder tables
- add user-visible returned rows and expanded stored-row evidence
- add duplicate/equivalent query detection where practical
- add session-memory result artifact metadata with a search tool
- test query transparency, visibility partitioning, and evidence drill-down
- defer full free-form SQL writing until packaged query blocks are stable


## Current Iteration: Ordered CTE Steps and Model-Safe Obfuscated Execution

The database explorer now treats late analytical transforms as ordered CTE steps where it matters most: aggregate outputs can feed window-derived columns, and filters over aggregate/window outputs render as a later CTE. This gives practical HAVING/QUALIFY-style behavior without a separate filter phase parameter. Some legacy plan fields still exist internally, so a fuller node-native step list remains a future simplification.

The desired model is simpler and closer to a workflow builder:

- every query-building tool appends one ordered CTE step;
- every CTE step reads from the previous step's alias;
- `db_filter` is not a special WHERE/HAVING/QUALIFY tool with a phase parameter;
- a filter is just the next CTE in the chain, so it naturally runs after whatever came before it;
- if the previous step is row-level, the filter behaves like WHERE;
- if the previous step is aggregate-level, the filter behaves like HAVING over a grouped CTE;
- if the previous step derives a window function, the filter behaves like QUALIFY by filtering the windowed CTE output.

Example target rendering:

```sql
WITH
source AS (...),
join_1 AS (...),
aggregate_1 AS (
  SELECT
    products_category AS category,
    products_product_name AS product_name,
    SUM(order_items_revenue) AS total_revenue
  FROM join_1
  GROUP BY products_category, products_product_name
),
derive_1 AS (
  SELECT
    parent.*,
    ROW_NUMBER() OVER (
      PARTITION BY parent.category
      ORDER BY parent.total_revenue DESC
    ) AS category_revenue_rank
  FROM aggregate_1 AS parent
),
filter_1 AS (
  SELECT *
  FROM derive_1
  WHERE category_revenue_rank = 1
)
SELECT *
FROM filter_1
```

Recommended internal shape:

```python
steps = [
    SourceStep(...),
    JoinStep(...),
    DeriveStep(...),
    FilterStep(...),
    AggregateStep(...),
    DeriveStep(...),
    FilterStep(...),
    SortStep(...),
    LimitStep(...),
]
```

Each step should expose:

- stable step ID;
- CTE alias;
- parent step ID or parent CTE alias;
- source tool name;
- tool arguments;
- input columns available at that point;
- output columns produced by that step;
- generated SQL fragment;
- graph metadata.

This ordered representation should replace phase-specific rendering logic over time. Query-node branching becomes easier because branching from any node means copying all steps through that node and then appending new steps.

### Model-Safe Obfuscated Database Execution

The model can see what it saw, separately from the actual user-visible query result. Query execution creates a model-safe in-memory DuckDB database with the same table names and generated fake values, then runs the same generated SQL against both databases.

Execution path:

```text
real DuckDB database
  -> execute generated CTE SQL
  -> user-visible real returned rows and audit details

model-safe DuckDB database
  -> execute the same generated CTE SQL
  -> model-visible fake or placeholder result rows
```

The UI should show both:

- **Query Result**: real rows visible to the user;
- **Rows provided to the model**: real or obfuscated rows visible to the model.

The model-visible payload must make the boundary explicit:

```json
{
  "real_row_count": 5,
  "model_safe_row_count": 5,
  "result_schema": [...],
  "model_visible_result_rows": [...],
  "model_preview_source": "obfuscated_database",
  "model_visible_result_is_obfuscated": true,
  "model_visible_result_note": "These rows were produced by running the same SQL against generated model-safe tables. Values are fake or placeholders and must not be treated as factual.",
  "raw_real_rows_visible_to_model": false
}
```

The user-visible evidence should include:

- generated SQL;
- real returned rows;
- model-visible result rows;
- real row count;
- model-safe row count;
- result schema;
- column visibility policies;
- obfuscation strategy metadata;
- clear notes explaining which values the model saw and which are real.

### Column Visibility and Obfuscation Policies

Each documented column should support model-result visibility policy fields:

```json
{
  "model_visibility": {
    "visible_to_model": true,
    "model_value_policy": "obfuscate",
    "obfuscation_strategy": "distribution_preserving"
  }
}
```

Recommended meanings:

- `visible_to_model`: whether the column exists in the model-safe table/schema at all. Default `true` in this example.
- `model_value_policy`: `real`, `placeholder`, or `obfuscate`. `real` is the only policy that permits factual value use by the model.
- `obfuscation_strategy`: strategy used when policy is `obfuscate`.

Current implementation note: base-column policies are read from data-dictionary column metadata, with defaults supplied in `examples/database_explorer/db_core/model_safe.py`. `_column_model_policy()` resolves column-level configuration, `_model_safe_base_expression()` generates fake base-table values, and `_default_obfuscation_strategy()` names fallback strategies. Result columns use `_result_column_policy()` because derived and aggregate aliases do not yet carry complete source-column lineage.

User-visible query results are always real. Visibility policy controls only the model-visible rows in inspect evidence. For local analysis-capability tests, developers can set `DB_MODEL_VALUE_POLICY=real` to make every visible model-safe column use real values temporarily. This should not be treated as a production privacy setting.

Default policy:

- `visible_to_model=true`;
- all columns default to `model_value_policy=obfuscate`;
- primary and foreign keys default to `distinct_preserving` obfuscation so joins remain valid without exposing real keys;
- placeholder values must be type-compatible when placeholder policy is configured.

Examples:

- `TEXT` placeholder: `"NA"`
- `INTEGER` placeholder: `0`
- `REAL` placeholder: `0.0`
- `DATE` placeholder: `DATE '2000-01-01'`

The model-safe base tables should preserve schema and relationship integrity. Primary and foreign keys should either remain structurally aligned or be remapped deterministically across all related tables. Randomizing foreign keys independently would break joins and make the model-safe query useless for testing query logic.

Initial implemented obfuscation strategies:

- `type_random`: generate fake values from data type only, without exposing real values.
- `type_random_date_range`: generate deterministic fake dates in a configured test range, without exposing real dates.
- `distinct_preserving`: generate fake labels or ranks while preserving equality groups, so grouping and count-distinct behavior remains useful without revealing real labels.
- `range_random`: generate numeric/date values from real min/max ranges. This preserves broad filters but leaks bounds.
- `distribution_preserving`: generate numeric/date values ordered by the original values to preserve rough shape/trends without exposing exact values.

Future strategies:

- `distinct_sample`: sample from real distinct values. This preserves category-like behavior and count-distinct patterns but leaks possible values.

Each strategy should carry a risk label and require explicit developer configuration.

### Row Counts and Filter Semantics With Obfuscated Data

Running the same SQL on obfuscated tables can produce different row counts when filters depend on obfuscated values, for example date or numeric filters. The evidence should surface both counts rather than hiding the discrepancy:

```json
{
  "real_row_count": 27,
  "model_safe_row_count": 19,
  "row_count_note": "Counts differ because the model-safe query ran against obfuscated values."
}
```

For better logic preservation, developers can mark filter-critical columns as visible, placeholder, range-random, or distribution-preserving depending on the data sensitivity and intended test behavior.

### Display Rows Versus Total Rows

Runtime row and cell budgets live in `examples/database_explorer/metadata/runtime_config.json`.

- `user_preview_rows` controls how many real rows are shown inline in the default evidence table.
- `user_max_rows` controls the default total row cap used by generated SQL when the model has not explicitly called `db_limit`.
- `user_max_display_rows` caps how many stored rows `db_show_result_rows` may reveal in a single call.
- `model_result_row_limit` and `model_result_cell_limit` together cap the model-visible rows with `min(model_result_row_limit, floor(model_result_cell_limit / visible_column_count))`.

### Implemented Acceptance Coverage and Remaining Gaps

Covered acceptance tests:

- `aggregate -> derive row_number -> filter rank = 1` renders as ordered CTE steps and executes successfully.
- `db_filter` over aggregate/window output filters the immediately preceding CTE output.
- The same SQL executes against both the real database and the model-safe database.
- User-visible returned rows come from the real database.
- Model-visible result rows come from the model-safe database.
- Hidden model columns use type-compatible placeholders by default when they are not configured for obfuscation.
- Obfuscated columns are explicitly marked fake in model-visible output.
- Relationship-preserving keys keep joins executable in model-safe data.
- Real and model-safe row count differences are explicitly surfaced.
- The UI can display both "Query Result" and "Rows provided to the model" panels for the same evidence block.

