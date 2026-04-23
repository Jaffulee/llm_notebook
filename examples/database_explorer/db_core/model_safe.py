from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from examples.database_explorer.db_core.config import (
    model_result_cell_limit,
    model_result_row_limit,
    model_value_policy_override,
)
from examples.database_explorer.db_core.data_dictionary import load_data_dictionary


def execute_model_safe_sql(sql: str, params: list[Any], db_file: Path) -> dict[str, Any]:
    """Run SQL against generated model-safe tables and return capped model-visible rows."""
    if model_value_policy_override() == "real":
        return _execute_real_model_visible_sql(sql, params, db_file)

    dictionary = load_data_dictionary()
    with duckdb.connect(":memory:") as safe:
        escaped_path = str(db_file).replace("'", "''")
        safe.execute(f"ATTACH '{escaped_path}' AS src (READ_ONLY)")
        _create_model_safe_tables(safe, dictionary)
        cursor = safe.execute(sql, params)
        column_names = [item[0] for item in cursor.description or []]
        schema = [{"name": item[0], "type": str(item[1])} for item in cursor.description or []]
        preliminary_policies = [_result_column_policy(column, dictionary) for column in schema]
        row_limit = _model_result_row_limit(preliminary_policies)
        rows = [dict(zip(column_names, row, strict=False)) for row in cursor.fetchmany(row_limit)]
        row_count = safe.execute(f"SELECT COUNT(*) FROM ({sql}) AS model_safe_count", params).fetchone()[0]
    masked_rows = [_mask_model_row(row, schema, dictionary) for row in rows]
    policies = _result_column_policies(schema, masked_rows, dictionary)
    visible_schema = [column for column, policy in zip(schema, policies, strict=False) if policy["visible_to_model"]]
    preview_is_obfuscated = any(policy["model_value_policy"] in {"obfuscate", "placeholder"} for policy in policies)
    if preview_is_obfuscated:
        preview_note = (
            "These rows were produced by running the same SQL against generated model-safe tables. "
            "Values are fake or placeholders and must not be treated as factual. Use this preview "
            "only to validate query shape, schema, ordering logic, and row-count behavior. The user "
            "sees the real query result separately."
        )
    else:
        preview_note = (
            "These capped model-visible rows use real values because every visible result column has "
            "model_value_policy='real'. The model may use these visible values factually, but only "
            "within the configured row and cell budget."
        )
    row_limit = _model_result_row_limit(policies)
    cell_limit = model_result_cell_limit()
    return {
        "model_visible_result_rows": masked_rows,
        "model_safe_row_count": row_count,
        "model_visible_result_schema": visible_schema,
        "model_visible_result_row_limit": row_limit,
        "model_visible_result_cell_limit": cell_limit,
        "model_visible_result_cell_count": len(masked_rows) * len(visible_schema),
        "model_visible_result_is_obfuscated": preview_is_obfuscated,
        "model_visible_result_note": preview_note,
        "model_preview_source": "generated_model_safe_database",
        "model_preview_is_obfuscated": preview_is_obfuscated,
        "model_preview_note": preview_note,
        # Backward-compatible field names. Prefer model_visible_result_*.
        "model_safe_preview_rows": masked_rows,
        "model_safe_result_schema": visible_schema,
        "model_preview_row_limit": row_limit,
        "model_preview_cell_limit": cell_limit,
        "column_visibility_policies": policies,
    }


def _execute_real_model_visible_sql(sql: str, params: list[Any], db_file: Path) -> dict[str, Any]:
    with duckdb.connect(str(db_file), read_only=True) as connection:
        cursor = connection.execute(sql, params)
        column_names = [item[0] for item in cursor.description or []]
        schema = [{"name": item[0], "type": str(item[1])} for item in cursor.description or []]
        policies = [
            {
                "column": column["name"],
                "type": column["type"],
                "visible_to_model": True,
                "model_value_policy": "real",
                "obfuscated_result": False,
                "obfuscation_strategy": None,
                "allowed_model_use": _allowed_model_use("real", None),
            }
            for column in schema
        ]
        row_limit = _model_result_row_limit(policies)
        rows = [dict(zip(column_names, row, strict=False)) for row in cursor.fetchmany(row_limit)]
        row_count = connection.execute(f"SELECT COUNT(*) FROM ({sql}) AS real_model_count", params).fetchone()[0]
    visible_rows = [{key: _json_safe_value(value) for key, value in row.items()} for row in rows]
    cell_limit = model_result_cell_limit()
    note = (
        "These capped model-visible rows were produced from the real query result because "
        "DB_MODEL_VALUE_POLICY=real. The model-visible rows should match the user-visible rows "
        "within the configured row and cell budget."
    )
    return {
        "model_visible_result_rows": visible_rows,
        "model_safe_row_count": row_count,
        "model_visible_result_schema": schema,
        "model_visible_result_row_limit": row_limit,
        "model_visible_result_cell_limit": cell_limit,
        "model_visible_result_cell_count": len(visible_rows) * len(schema),
        "model_visible_result_is_obfuscated": False,
        "model_visible_result_note": note,
        "model_preview_source": "real_database",
        "model_preview_is_obfuscated": False,
        "model_preview_note": note,
        "model_safe_preview_rows": visible_rows,
        "model_safe_result_schema": schema,
        "model_preview_row_limit": row_limit,
        "model_preview_cell_limit": cell_limit,
        "column_visibility_policies": policies,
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
            expression = _model_safe_base_expression(column, metadata)
            if expression is not None:
                expressions.append(f"{expression} AS {column}")
        if not expressions:
            expressions.append("1 AS __model_safe_placeholder")
        safe.execute(
            f"CREATE TABLE {table} AS "
            f"SELECT {', '.join(expressions)} "
            f"FROM (SELECT *, ROW_NUMBER() OVER () AS __model_safe_rownum FROM src.{table})"
        )


def _model_safe_base_expression(
    column: str,
    metadata: dict[str, Any],
) -> str | None:
    policy = _column_model_policy(column, metadata)
    if not policy["visible_to_model"]:
        return None
    if policy["model_value_policy"] == "real":
        return column
    if policy["model_value_policy"] == "placeholder":
        return _placeholder_sql_for_type(str(metadata.get("type", "")))

    role = metadata.get("semantic_role")
    column_type = str(metadata.get("type", "")).upper()
    strategy = policy.get("obfuscation_strategy") or _default_obfuscation_strategy(column_type, role, column)
    if strategy in {"distinct_preserving", "type_fake_distinct_preserving"}:
        return _distinct_preserving_expression(column, column_type)
    if strategy == "range_random":
        return _range_random_expression(column, column_type)
    if strategy == "distribution_preserving":
        return _distribution_preserving_expression(column, column_type)
    if strategy == "type_random_date_range":
        return _type_random_date_expression(column_type)
    if "INT" in column_type:
        return "CAST((__model_safe_rownum % 17) + 1 AS INTEGER)"
    if any(token in column_type for token in ("REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return "CAST(((__model_safe_rownum * 37) % 1000) / 10.0 AS DOUBLE)"
    if "DATE" in column_type:
        return _type_random_date_expression(column_type)
    if "TIME" in column_type:
        return "CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST((__model_safe_rownum % 500) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    safe_prefix = column.replace("_", " ").title().replace(" ", "")
    return f"'Fake{safe_prefix}' || CAST(DENSE_RANK() OVER (ORDER BY {column}) AS VARCHAR)"


def _mask_model_row(
    row: dict[str, Any],
    schema: list[dict[str, str]],
    dictionary: dict[str, Any],
) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for column in schema:
        name = column["name"]
        policy = _result_column_policy(column, dictionary)
        if not policy["visible_to_model"]:
            continue
        if policy["model_value_policy"] == "placeholder":
            output[name] = _placeholder_for_type(column["type"])
        else:
            output[name] = _json_safe_value(row.get(name))
    return output


def _json_safe_value(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _result_column_policy(column: dict[str, str], dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    column_type = column["type"]
    name = column["name"]
    metadata = _unique_column_metadata(name, dictionary) if dictionary else None
    if metadata:
        return {
            **_column_model_policy(name, metadata),
            "column": name,
            "type": column_type,
        }
    value_policy = model_value_policy_override() or "obfuscate"
    strategy = _default_obfuscation_strategy(column_type, None, name)
    if value_policy != "obfuscate":
        strategy = None
    return {
        "column": name,
        "type": column_type,
        "visible_to_model": True,
        "model_value_policy": value_policy,
        "obfuscated_result": value_policy == "obfuscate",
        "obfuscation_strategy": strategy,
        "allowed_model_use": _allowed_model_use(value_policy, strategy),
    }


def _result_column_policies(
    schema: list[dict[str, str]],
    masked_rows: list[dict[str, Any]],
    dictionary: dict[str, Any],
) -> list[dict[str, Any]]:
    policies = []
    for column in schema:
        policy = _result_column_policy(column, dictionary)
        placeholder = _placeholder_for_type(column["type"])
        visible_values = [row.get(column["name"]) for row in masked_rows if column["name"] in row]
        if policy["model_value_policy"] != "real" and visible_values and all(value == placeholder for value in visible_values):
            policy = {
                **policy,
                "model_value_policy": "placeholder",
                "obfuscated_result": False,
                "obfuscation_strategy": None,
                "allowed_model_use": _allowed_model_use("placeholder", None),
            }
        policies.append(policy)
    return policies


def _unique_column_metadata(name: str, dictionary: dict[str, Any] | None) -> dict[str, Any] | None:
    if not dictionary:
        return None
    matches = [
        metadata
        for table in dictionary.get("tables", {}).values()
        for column_name, metadata in table.get("columns", {}).items()
        if column_name == name
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def _column_model_policy(column: str, metadata: dict[str, Any]) -> dict[str, Any]:
    configured = metadata.get("model_visibility", {})
    visible = bool(configured.get("visible_to_model", metadata.get("visible_to_model", True)))
    column_type = str(metadata.get("type", "")).upper()
    role = metadata.get("semantic_role")
    default_policy = "obfuscate"
    value_policy = str(
        model_value_policy_override()
        or configured.get("model_value_policy", metadata.get("model_value_policy", default_policy))
    )
    if value_policy not in {"real", "placeholder", "obfuscate"}:
        raise ValueError(f"Invalid model_value_policy for {column}: {value_policy}")
    strategy = configured.get("obfuscation_strategy", metadata.get("obfuscation_strategy"))
    if value_policy == "obfuscate":
        strategy = strategy or _default_obfuscation_strategy(column_type, role, column)
    else:
        strategy = None
    return {
        "column": column,
        "type": metadata.get("type", ""),
        "visible_to_model": visible,
        "model_value_policy": value_policy,
        "obfuscated_result": visible and value_policy == "obfuscate",
        "obfuscation_strategy": strategy,
        "allowed_model_use": _allowed_model_use(value_policy, strategy),
    }


def _default_obfuscation_strategy(column_type: str, role: str | None, column: str) -> str:
    upper_type = column_type.upper()
    name = column.lower()
    if role in {"primary_key", "foreign_key"}:
        return "distinct_preserving"
    if any(token in upper_type for token in ("CHAR", "TEXT", "VARCHAR", "STRING")):
        return "distinct_preserving"
    if any(token in upper_type for token in ("DATE", "TIME")):
        return "range_random"
    if role == "measure" or any(
        token in name
        for token in ("revenue", "amount", "quantity", "count", "avg", "average", "total", "share", "percentage")
    ):
        return "distribution_preserving"
    if "INT" in upper_type:
        return "distinct_preserving"
    return "type_random"


def _allowed_model_use(value_policy: str, strategy: str | None) -> str:
    if value_policy == "real":
        return "factual_values"
    if value_policy == "placeholder":
        return "column_presence_and_types_only"
    if strategy in {"distinct_preserving", "type_fake_distinct_preserving"}:
        return "shape_types_and_distinct_counts"
    if strategy == "range_random":
        return "shape_types_ranges_and_rough_trends"
    if strategy == "distribution_preserving":
        return "shape_types_and_rough_measure_distribution"
    return "shape_and_types_only"


def _distinct_preserving_expression(column: str, column_type: str) -> str:
    if any(token in column_type for token in ("CHAR", "TEXT", "VARCHAR", "STRING")):
        safe_prefix = column.replace("_", " ").title().replace(" ", "")
        return f"'Fake{safe_prefix}' || CAST(DENSE_RANK() OVER (ORDER BY {column}) AS VARCHAR)"
    if "DATE" in column_type:
        return f"CAST(DATE '2024-01-01' + CAST(DENSE_RANK() OVER (ORDER BY {column}) AS INTEGER) AS DATE)"
    if "TIME" in column_type:
        return f"CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST(DENSE_RANK() OVER (ORDER BY {column}) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    if any(token in column_type for token in ("INT", "REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return f"CAST(({column} * 7919 + 104729) AS {_duckdb_numeric_type(column_type)})"
    return f"CAST(DENSE_RANK() OVER (ORDER BY {column}) AS {_duckdb_numeric_type(column_type)})"


def _range_random_expression(column: str, column_type: str) -> str:
    fraction = "(((__model_safe_rownum * 37) % 1000) / 1000.0)"
    if "DATE" in column_type:
        span = f"date_diff('day', MIN({column}) OVER (), MAX({column}) OVER ())"
        return f"CAST(MIN({column}) OVER () + CAST(({fraction} * GREATEST({span}, 1)) AS INTEGER) AS DATE)"
    if "TIME" in column_type:
        return "CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST((__model_safe_rownum % 500) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    if any(token in column_type for token in ("INT", "REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return (
            f"CAST(MIN({column}) OVER () + ({fraction} * "
            f"COALESCE(NULLIF(MAX({column}) OVER () - MIN({column}) OVER (), 0), 0)) AS {_duckdb_numeric_type(column_type)})"
        )
    return _distinct_preserving_expression(column, column_type)


def _distribution_preserving_expression(column: str, column_type: str) -> str:
    fraction = f"CUME_DIST() OVER (ORDER BY {column}, __model_safe_rownum)"
    if "DATE" in column_type:
        span = f"date_diff('day', MIN({column}) OVER (), MAX({column}) OVER ())"
        return f"CAST(MIN({column}) OVER () + CAST(({fraction} * GREATEST({span}, 1)) AS INTEGER) AS DATE)"
    if "TIME" in column_type:
        return "CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST((__model_safe_rownum % 500) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    if any(token in column_type for token in ("INT", "REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return (
            f"CAST(MIN({column}) OVER () + ({fraction} * "
            f"COALESCE(NULLIF(MAX({column}) OVER () - MIN({column}) OVER (), 0), 0)) AS {_duckdb_numeric_type(column_type)})"
        )
    return _distinct_preserving_expression(column, column_type)


def _type_random_date_expression(column_type: str) -> str:
    if "TIME" in column_type:
        return "CAST(TIMESTAMP '2024-01-01 12:00:00' + CAST((__model_safe_rownum % 500) AS INTEGER) * INTERVAL 1 HOUR AS TIMESTAMP)"
    return "CAST(DATE '2024-01-01' + CAST((__model_safe_rownum % 365) AS INTEGER) AS DATE)"


def _duckdb_numeric_type(column_type: str) -> str:
    return "INTEGER" if "INT" in column_type.upper() else "DOUBLE"


def _placeholder_sql_for_type(column_type: str) -> str:
    upper_type = column_type.upper()
    if "INT" in upper_type:
        return "CAST(0 AS INTEGER)"
    if any(token in upper_type for token in ("REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return "CAST(0.0 AS DOUBLE)"
    if "DATE" in upper_type:
        return "CAST(DATE '2000-01-01' AS DATE)"
    if "TIME" in upper_type:
        return "CAST(TIMESTAMP '2000-01-01 00:00:00' AS TIMESTAMP)"
    return "'NA'"


def _placeholder_for_type(column_type: str) -> Any:
    upper_type = column_type.upper()
    if "INT" in upper_type:
        return 0
    if any(token in upper_type for token in ("REAL", "DOUBLE", "FLOAT", "DECIMAL")):
        return 0.0
    if "DATE" in upper_type:
        return "2000-01-01"
    return "NA"


def _model_result_row_limit(policies: list[dict[str, Any]]) -> int:
    visible_columns = max(1, sum(1 for policy in policies if policy.get("visible_to_model", True)))
    return min(model_result_row_limit(), max(1, model_result_cell_limit() // visible_columns))
