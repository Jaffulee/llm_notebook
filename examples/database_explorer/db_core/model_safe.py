from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from examples.database_explorer.db_core.config import preview_rows
from examples.database_explorer.db_core.data_dictionary import load_data_dictionary


MODEL_PREVIEW_ROW_LIMIT = 5


def execute_model_safe_sql(sql: str, params: list[Any], db_file: Path) -> dict[str, Any]:
    """Run SQL against generated model-safe tables and return a capped fake preview."""
    dictionary = load_data_dictionary()
    with duckdb.connect(":memory:") as safe:
        escaped_path = str(db_file).replace("'", "''")
        safe.execute(f"ATTACH '{escaped_path}' AS src (READ_ONLY)")
        _create_model_safe_tables(safe, dictionary)
        cursor = safe.execute(sql, params)
        column_names = [item[0] for item in cursor.description or []]
        schema = [{"name": item[0], "type": str(item[1])} for item in cursor.description or []]
        rows = [dict(zip(column_names, row, strict=False)) for row in cursor.fetchmany(_model_preview_limit())]
        row_count = safe.execute(f"SELECT COUNT(*) FROM ({sql}) AS model_safe_count", params).fetchone()[0]
    return {
        "model_safe_preview_rows": [_mask_model_row(row, schema) for row in rows],
        "model_safe_row_count": row_count,
        "model_safe_result_schema": schema,
        "model_preview_row_limit": _model_preview_limit(),
        "model_preview_source": "generated_model_safe_database",
        "model_preview_is_obfuscated": True,
        "model_preview_note": (
            "These rows were produced by running the same SQL against generated model-safe tables. "
            "Values are fake or placeholders and must not be treated as factual. Use this preview "
            "only to validate query shape, schema, ordering logic, and row-count behavior. The user "
            "sees the real query result separately."
        ),
        "column_visibility_policies": [_result_column_policy(item) for item in schema],
    }


def _create_model_safe_tables(
    safe: duckdb.DuckDBPyConnection,
    dictionary: dict[str, Any],
) -> None:
    for table, table_info in dictionary["tables"].items():
        schema_sql = safe.execute(f"DESCRIBE src.{table}").fetchall()
        expressions = []
        for column, column_type, *_ in schema_sql:
            metadata = table_info["columns"].get(
                column,
                {"type": column_type, "semantic_role": "attribute"},
            )
            expressions.append(
                f"{_model_safe_base_expression(column, metadata)} AS {column}"
            )
        safe.execute(
            f"CREATE TABLE {table} AS "
            f"SELECT {', '.join(expressions)} "
            f"FROM (SELECT *, ROW_NUMBER() OVER () AS __model_safe_rownum FROM src.{table})"
        )


def _model_safe_base_expression(
    column: str,
    metadata: dict[str, Any],
) -> str:
    role = metadata.get("semantic_role")
    if role in {"primary_key", "foreign_key"}:
        return column
    column_type = str(metadata.get("type", "")).upper()
    if "INT" in column_type:
        return "CAST((__model_safe_rownum % 17) + 1 AS INTEGER)"
    if any(token in column_type for token in ("REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return "CAST(((__model_safe_rownum * 37) % 1000) / 10.0 AS DOUBLE)"
    if "DATE" in column_type:
        return "CAST(DATE '2024-01-01' + CAST((__model_safe_rownum % 365) AS INTEGER) AS DATE)"
    if "TIME" in column_type:
        return "CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST((__model_safe_rownum % 500) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    safe_prefix = column.replace("_", " ").title().replace(" ", "")
    return f"'Fake{safe_prefix}' || CAST(DENSE_RANK() OVER (ORDER BY {column}) AS VARCHAR)"


def _mask_model_row(row: dict[str, Any], schema: list[dict[str, str]]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for column in schema:
        name = column["name"]
        policy = _result_column_policy(column)
        if policy["model_value_policy"] == "placeholder":
            output[name] = _placeholder_for_type(column["type"])
        else:
            output[name] = row.get(name)
    return output


def _result_column_policy(column: dict[str, str]) -> dict[str, Any]:
    column_type = column["type"]
    name = column["name"]
    is_numeric = any(token in column_type.upper() for token in ("INT", "REAL", "DOUBLE", "FLOAT", "DECIMAL"))
    is_text = any(token in column_type.upper() for token in ("CHAR", "TEXT", "VARCHAR", "STRING"))
    is_temporal = any(token in column_type.upper() for token in ("DATE", "TIME"))
    is_metric = is_numeric and any(
        token in name.lower()
        for token in ("revenue", "amount", "quantity", "count", "avg", "average", "total", "share", "percentage", "rank")
    )
    is_label = is_text and any(token in name.lower() for token in ("name", "category", "segment", "region"))
    should_obfuscate = is_metric or is_label or is_temporal
    return {
        "column": name,
        "type": column_type,
        "visible_to_model": False,
        "model_value_policy": "obfuscate" if should_obfuscate else "placeholder",
        "obfuscated_result": should_obfuscate,
        "safe_for_factual_response": False,
        "obfuscation_strategy": _obfuscation_strategy(column_type, is_label, is_metric, is_temporal) if should_obfuscate else None,
    }


def _obfuscation_strategy(column_type: str, is_label: bool, is_metric: bool, is_temporal: bool) -> str:
    if is_label:
        return "type_fake_distinct_preserving"
    if is_temporal:
        return "type_random_date_range"
    if is_metric:
        return "type_random"
    return "placeholder"


def _placeholder_for_type(column_type: str) -> Any:
    upper_type = column_type.upper()
    if "INT" in upper_type:
        return 0
    if any(token in upper_type for token in ("REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return 0.0
    if "DATE" in upper_type:
        return "2000-01-01"
    return "NA"


def _model_preview_limit() -> int:
    return min(preview_rows(), MODEL_PREVIEW_ROW_LIMIT)
