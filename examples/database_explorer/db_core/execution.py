import time
from pathlib import Path
from typing import Any

import duckdb

from examples.database_explorer.db_core.config import max_cell_chars, preview_rows
from examples.database_explorer.db_core.generator import ensure_demo_db
from examples.database_explorer.db_core.model_safe import execute_model_safe_sql
from examples.database_explorer.db_core.query_plan import QueryPlan, lineage_nodes
from examples.database_explorer.db_core.result_store import ResultArtifact, ResultStore
from examples.database_explorer.db_core.sql_guardrails import validate_read_only_sql
from examples.database_explorer.db_core.sql_render import render_sql


def execute_plan(plan: QueryPlan, result_store: ResultStore, db_file: Path | None = None) -> dict[str, Any]:
    target = ensure_demo_db(db_file)
    sql, params = render_sql(plan)
    validation = validate_read_only_sql(sql)
    started = time.perf_counter()
    with duckdb.connect(str(target), read_only=True) as connection:
        cursor = connection.execute(sql, params)
        column_names = [item[0] for item in cursor.description or []]
        rows = [dict(zip(column_names, row, strict=False)) for row in cursor.fetchall()]
        schema = [{"name": item[0], "type": str(item[1])} for item in cursor.description or []]
    model_safe = execute_model_safe_sql(sql, params, target)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    preview = [_truncate_row(row) for row in rows[: preview_rows()]]
    preview_truncated = len(rows) > len(preview)
    artifact = ResultArtifact(
        user_question=plan.question,
        query_plan_id=plan.plan_id,
        generated_sql=sql,
        source_tables=_source_tables(plan),
        source_columns=_source_columns(plan),
        row_count=len(rows),
        result_schema=schema,
        tags=[plan.base_table, *(plan.group_by or [])],
    )
    result_store.add(artifact, rows=rows)
    return {
        "artifact": artifact,
        "sql": sql,
        "params": params,
        "validation": validation,
        "elapsed_ms": elapsed_ms,
        "preview_rows": preview,
        "preview_truncated": preview_truncated,
        "preview_note": _preview_note(len(preview), len(rows), preview_truncated),
        "row_count": len(rows),
        "result_schema": schema,
        "model_safe": model_safe,
        "row_count_note": _row_count_note(len(rows), model_safe["model_safe_row_count"]),
    }


def _truncate_row(row: dict[str, Any]) -> dict[str, Any]:
    output = {}
    limit = max_cell_chars()
    for key, value in row.items():
        text = str(value)
        output[key] = text[:limit] if len(text) > limit else value
    return output


def truncate_row(row: dict[str, Any]) -> dict[str, Any]:
    return _truncate_row(row)


def _preview_note(displayed_rows: int, row_count: int, truncated: bool) -> str:
    if truncated:
        return f"Showing {displayed_rows} of {row_count} returned rows."
    return f"Showing all {row_count} returned row(s)."


def _row_count_note(real_count: int, model_safe_count: int) -> str:
    if real_count == model_safe_count:
        return "Real and model-safe executions returned the same row count."
    return "Counts differ because the model-safe query ran against generated fake values."


def _source_tables(plan: QueryPlan) -> list[str]:
    tables: list[str] = []
    for node in lineage_nodes(plan):
        if node.kind == "source" and node.source_table and node.source_table not in tables:
            tables.append(node.source_table)
        if node.kind == "join" and node.join:
            if node.join.from_table not in tables:
                tables.append(node.join.from_table)
            if node.join.to_table not in tables:
                tables.append(node.join.to_table)
    return tables


def _source_columns(plan: QueryPlan) -> list[str]:
    columns: set[str] = set()
    for node in lineage_nodes(plan):
        if node.kind in {"select", "distinct"}:
            columns.update(node.columns)
        elif node.kind == "derive" and node.derived:
            columns.update(
                str(argument.value)
                for argument in node.derived.arguments
                if argument.type in {"column", "derived"}
            )
        elif node.kind == "filter" and node.filter:
            columns.add(node.filter.column)
        elif node.kind == "aggregate" and node.aggregate_stage:
            columns.update(node.aggregate_stage.group_by)
            columns.update(item.column for item in node.aggregate_stage.aggregates)
        elif node.kind == "sort" and node.sort:
            columns.add(node.sort.column_or_alias)
    return sorted(columns)
