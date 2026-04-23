# SQL Database Explorer

This example is a local SQL tool suite for the audited-agent framework.

It uses generated synthetic data stored in a local DuckDB file. The generator and metadata are committed, but the generated database file is ignored by Git.

## Generate the Database

```powershell
python -m examples.database_explorer.cli generate-db
```

The default generated file is:

```text
examples/database_explorer/data/local_demo.duckdb
```

## Human CLI Examples

Inspect schema metadata:

```powershell
python -m examples.database_explorer.cli schema
```

Describe one table:

```powershell
python -m examples.database_explorer.cli describe-table orders
```

Run a complete demo query without an LLM:

```powershell
python -m examples.database_explorer.cli demo-highest-revenue-segment
```

## Run the UI

```powershell
uvicorn app.database_explorer:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

## Result Surfaces

The explorer now treats query output as three separate surfaces:

- **Query Result**: real returned rows for the user
- **Model-visible result rows**: capped rows shown to the model for reasoning, either real or obfuscated depending on column policy
- **Stored result artifact rows**: real rows retained server-side so the user can request more rows later with `db_show_result_rows`

`db_run_query` executes the generated SQL against the real DuckDB database for the user-visible result and against generated model-safe tables for the model-visible rows when obfuscation is active.

The model-visible rows are for query validation and limited analysis only. If a column is obfuscated, the model must not report those values as factual user data. Raw real result rows remain hidden from the model unless the result column policy is explicitly set to `model_value_policy="real"` for local testing.

## Query Nodes

Each query-plan step records a reusable query node with:

- the node ID and parent node ID
- the tool and arguments that created it
- the current query plan
- generated SQL
- executable CTE SQL
- directed graph metadata

The model can call `db_list_query_nodes` to inspect/search nodes and `db_use_query_node` to branch a new query plan from a previous node. This supports an Alteryx/dbt-style workflow where a query can be built in small audited steps, then revisited from an earlier point.

Query nodes are kept in memory for the current tool-suite instance by default. Set `DB_QUERY_NODE_TTL_HOURS` to attach an expiry timestamp for longer-running sessions. Query execution uses generated CTE SQL that follows the node graph. Every transform tool also accepts an optional `input_node_id`, so a plan can branch from an earlier transform node instead of always extending the latest node.

For multi-branch comparisons, `db_join` accepts `right_node_id` so the current branch can join a saved query-node output. This is the node-native path for self-joins such as month-over-month change, current-versus-prior-period comparisons, or comparing one aggregate stage to another. Right-side columns are exposed with a configurable prefix such as `prev_`.

## Deriving Columns

The toolbox includes a separate function catalogue:

- `db_list_functions` lists supported date, math, and string functions.
- `db_describe_function` returns argument order, allowed literal values, and examples for one function.
- `db_derive_column` applies a documented function to source columns, literals, numbers, or earlier derived columns.

Derived columns are added as their own CTE node and can be used by later tools. For example:

```json
{
  "plan_id": "qp_example",
  "function": "date_trunc",
  "arguments": [
    {"type": "literal", "value": "month"},
    {"type": "column", "value": "orders.order_date"}
  ],
  "alias": "order_month"
}
```

After that, `order_month` can be used in `db_aggregate.group_by` to answer questions like sales per month. Math follows the same pattern, for example `subtract(revenue, cost)` when both columns are available, or `safe_divide(order_items.revenue, order_items.quantity)` for revenue per unit.

For expressions that combine several inputs, use a variadic catalogue function such as `add_many`, or chain derived columns by referencing an earlier alias with `{"type": "derived", "value": "previous_alias"}`.

`db_aggregate` can also be called repeatedly. Each aggregate call becomes another CTE stage, so analyses such as "sum refunds by segment and month, then average those monthly totals by segment" can be represented as two aggregation blocks.

`db_derive_column` also accepts a `window` object for SQL window functions:

```json
{
  "plan_id": "qp_example",
  "function": "sum",
  "arguments": [{"type": "derived", "value": "segment_revenue"}],
  "window": {"partition_by": [], "order_by": []},
  "alias": "total_revenue"
}
```

Window specs support `partition_by`, `order_by`, and an optional SQL frame string. This allows percent-of-total patterns without hard-coded columns: aggregate to `segment_revenue`, derive `total_revenue` with `SUM(segment_revenue) OVER ()`, then derive `safe_divide(segment_revenue, total_revenue)`.

Late analytical transforms are rendered as later CTEs when needed. For example, `aggregate -> row_number() over (...) -> filter rank = 1` becomes an aggregate CTE, then a window-derive CTE, then a filter CTE. This gives practical HAVING/QUALIFY-style behavior without asking the model to choose a filter phase.

## Model-Visible Rows

Current model-visible execution preserves enough structure for query debugging:

- primary and foreign key relationships are preserved so joins still work;
- text labels are replaced with fake distinct-preserving labels, such as `FakeCategory2`;
- numeric and date values are generated from type-compatible fake values;
- model-visible rows are capped by row and cell budget to avoid wasting context;
- evidence includes both real and model-safe row counts, plus a note if they differ.

User-visible query results are always real. These controls only affect the rows exposed to the model in inspect evidence.

This is not a privacy guarantee for arbitrary future data sources. It is a tool-owned projection for the generated local demo database. Database suites can define explicit column visibility policy fields under each data-dictionary column:

```json
{
  "model_visibility": {
    "visible_to_model": true,
    "model_value_policy": "obfuscate",
    "obfuscation_strategy": "distribution_preserving"
  }
}
```

Current edit points:

- `examples/database_explorer/db_core/model_safe.py::_result_column_policy()` decides whether each result column is real, placeholder-only, or obfuscated in the model-visible rows.
- `examples/database_explorer/db_core/model_safe.py::_model_safe_base_expression()` controls how fake base-table values are generated by type.
- `examples/database_explorer/db_core/model_safe.py::_default_obfuscation_strategy()` names the default strategy shown in evidence metadata.

Current semantics:

- `visible_to_model=false` removes that column from the model-safe table/schema. The generated SQL can still run as long as it does not reference the removed column.
- `visible_to_model=true` keeps the column in the model-safe table/schema. This is the default in this example.
- `model_value_policy=real` exposes the real value and allows factual use by the model.
- `model_value_policy=placeholder` exposes only a type-compatible placeholder.
- `model_value_policy=obfuscate` exposes fake values from `obfuscation_strategy`.

Implemented obfuscation strategies include `type_random`, `type_random_date_range`, `distinct_preserving`, `range_random`, and `distribution_preserving`. In this project, columns default to visible model-safe values. Primary and foreign keys default to obfuscated `distinct_preserving` values so joins still work without exposing real keys; text labels are distinct-preserving, dates are range-random, and measures are distribution-preserving.

To temporarily trial un-obfuscated model-visible values for every visible column, set:

```powershell
$env:DB_MODEL_VALUE_POLICY = "real"
```

Then rerun the same query. The model-visible result should include real values, `model_visible_result_is_obfuscated` should be `false`, and `factual_result_columns_visible_to_model` should list the visible result columns.

For a narrower trial, add `model_visibility` to the target column in `examples/database_explorer/metadata/data_dictionary.json`:

```json
"product_name": {
  "type": "TEXT",
  "description": "Synthetic product name.",
  "semantic_role": "category",
  "sensitivity": "low",
  "allowed_operations": ["select", "filter", "group_by", "sort"],
  "model_visibility": {
    "visible_to_model": true,
    "model_value_policy": "real"
  }
}
```

After that, rerun the same query. The model-visible result should include real `product_name` values, `column_visibility_policies` should show `model_value_policy: "real"`, and `factual_result_columns_visible_to_model` should include `product_name`.

## Developer Tuning

- `DB_STRICT_AGGREGATIONS=true` enforces data-dictionary aggregation permissions exactly.
- With strict aggregation disabled, `count`, `count_distinct`, `min`, and `max` are broadly available because they are core restructuring and deduplication operations.
- `DB_ENABLE_JOIN_TEMPLATES=false` disables join templates as executable shortcuts. The model can still use relationship documentation and build joins explicitly with `db_join`.
- Row and cell limits live in [`runtime_config.json`](/C:/Users/jeffr/Documents/GitHub/llm_notebook/examples/database_explorer/metadata/runtime_config.json), not `.env`.
- `user_preview_rows` controls how many real rows are shown inline in the default evidence table.
- `user_max_rows` controls the default total row cap applied to executed SQL when the model has not called `db_limit`.
- `user_max_display_rows` caps how many stored rows `db_show_result_rows` can reveal in one call.
- `model_result_row_limit` and `model_result_cell_limit` jointly cap the model-visible rows. The effective model-visible row limit is `min(model_result_row_limit, floor(model_result_cell_limit / visible_column_count))`.
- `DB_MODEL_VALUE_POLICY=real|placeholder|obfuscate` temporarily overrides model-visible value policy for all visible columns. This is intended for local testing only.

## Result Provenance

Result visibility policy is still driven mainly by base-column metadata plus result-column heuristics. The next step is lineage-aware result provenance so derived, aggregated, joined, and shared columns inherit model visibility policy from their source lineage automatically. Shared columns in the base silver-layer tables should inherit the same lineage-aware policy rather than relying on one-off result-name heuristics.

## Focused Checks

For database-only work, prefer targeted checks:

```powershell
python -m pytest tests\database_explorer\test_database_explorer.py::test_database_ordered_window_filter_and_model_safe_preview -q
python -m pytest tests\database_explorer\test_database_explorer.py::test_execute_plan_hides_rows_from_model_visible_contract -q
python -m ruff check examples\database_explorer tests\database_explorer\test_database_explorer.py
```

The full database test file can take longer on Windows because it generates and queries the local DuckDB fixture.
