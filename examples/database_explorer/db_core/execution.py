import time
from pathlib import Path
from typing import Any

import duckdb

from examples.database_explorer.db_core.config import max_cell_chars, preview_rows
from examples.database_explorer.db_core.data_dictionary import relationship_templates
from examples.database_explorer.db_core.generator import ensure_demo_db
from examples.database_explorer.db_core.model_safe import execute_model_safe_sql
from examples.database_explorer.db_core.query_plan import QueryPlan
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
    result_store.add(artifact)
    return {
        "artifact": artifact,
        "sql": sql,
        "params": params,
        "validation": validation,
        "elapsed_ms": elapsed_ms,
        "preview_rows": preview,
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


def _row_count_note(real_count: int, model_safe_count: int) -> str:
    if real_count == model_safe_count:
        return "Real and model-safe executions returned the same row count."
    return "Counts differ because the model-safe query ran against generated fake values."


def _source_tables(plan: QueryPlan) -> list[str]:
    if plan.join_template:
        tables = list(relationship_templates()[plan.join_template]["allowed_tables"])
    else:
        tables = [plan.base_table]
    for join in plan.joins:
        if join.to_table not in tables:
            tables.append(join.to_table)
    return tables


def _source_columns(plan: QueryPlan) -> list[str]:
    return sorted(
        {
            *plan.selected_columns,
            *[
                str(argument.value)
                for derived in [*plan.derived_columns, *plan.post_aggregate_derived_columns]
                for argument in derived.arguments
                if argument.type in {"column", "derived"}
            ],
            *[item.column for item in plan.filters],
            *plan.group_by,
            *[item.column for item in plan.aggregates],
        }
    )
