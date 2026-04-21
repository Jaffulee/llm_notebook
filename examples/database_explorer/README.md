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

The user can inspect query previews and execution metadata. The model sees schema, query plans, generated SQL, row counts, and result schema. It does not see raw result rows by default.

## Query Nodes

Each query-plan step records a reusable query node with:

- the node ID and parent node ID
- the tool and arguments that created it
- the current query plan
- generated SQL
- logical CTE SQL
- directed graph metadata

The model can call `db_list_query_nodes` to inspect/search nodes and `db_use_query_node` to branch a new query plan from a previous node. This supports an Alteryx/dbt-style workflow where a query can be built in small audited steps, then revisited from an earlier point.

Query nodes are kept in memory for the current tool-suite instance by default. Set `DB_QUERY_NODE_TTL_HOURS` to attach an expiry timestamp for longer-running sessions. The current implementation persists reusable plan metadata, not physical DuckDB temp tables or views.
