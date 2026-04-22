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

## Visibility Rule

The user can inspect real query previews and execution metadata. The model sees schema, query plans, generated SQL, row counts, result schema, and a capped model-safe preview.

`db_run_query` executes the same generated SQL twice:

- once against the real DuckDB database for the user-visible **Query Result**;
- once against generated model-safe DuckDB tables for the model-visible **Model Saw** preview.

The model-safe preview uses fake or placeholder values and is explicitly marked as obfuscated. It is useful for checking query shape, row counts, and result schema, but the model must not treat those values as factual user data. Raw real result rows remain hidden from the model.

## Query Nodes

Each query-plan step records a reusable query node with:

- the node ID and parent node ID
- the tool and arguments that created it
- the current query plan
- generated SQL
- executable CTE SQL
- directed graph metadata

The model can call `db_list_query_nodes` to inspect/search nodes and `db_use_query_node` to branch a new query plan from a previous node. This supports an Alteryx/dbt-style workflow where a query can be built in small audited steps, then revisited from an earlier point.

Query nodes are kept in memory for the current tool-suite instance by default. Set `DB_QUERY_NODE_TTL_HOURS` to attach an expiry timestamp for longer-running sessions. Query execution uses generated CTE SQL that follows the query-node structure. The current implementation persists reusable plan metadata, not physical DuckDB temp tables or views.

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

## Model-Safe Result Preview

Current model-safe execution preserves enough structure for query debugging:

- primary and foreign key relationships are preserved so joins still work;
- text labels are replaced with fake distinct-preserving labels, such as `FakeCategory2`;
- numeric and date values are generated from type-compatible fake values;
- model-visible preview rows are capped to avoid wasting context;
- evidence includes both real and model-safe row counts, plus a note if they differ.

User-visible query results are always real. These controls only affect the rows exposed to the model in the inspect-evidence preview.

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

- `examples/database_explorer/db_core/model_safe.py::_result_column_policy()` decides whether each result column is placeholder-only or obfuscated in the model-visible preview.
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

Then rerun the same query. The model-visible result should include real values, `model_preview_is_obfuscated` should be `false`, and `factual_result_columns_visible_to_model` should list the visible result columns.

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
- `DB_USER_PREVIEW_ROWS` controls how many real rows are shown inline in evidence. Default: `10`.
- `DB_USER_MAX_ROWS` controls the default total row cap applied to executed SQL when the model has not called `db_limit`. Default: `100`.
- `DB_MODEL_VALUE_POLICY=real|placeholder|obfuscate` temporarily overrides model-visible value policy for all visible columns. This is intended for local testing only.

## Focused Checks

For database-only work, prefer targeted checks:

```powershell
python -m pytest tests\database_explorer\test_database_explorer.py::test_database_ordered_window_filter_and_model_safe_preview -q
python -m pytest tests\database_explorer\test_database_explorer.py::test_execute_plan_hides_rows_from_model_visible_contract -q
python -m ruff check examples\database_explorer tests\database_explorer\test_database_explorer.py
```

The full database test file can take longer on Windows because it generates and queries the local DuckDB fixture.
