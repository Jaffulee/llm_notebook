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
