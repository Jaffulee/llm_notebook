import json
from pathlib import Path
from typing import Any

import duckdb

from examples.database_explorer.db_core.config import DATA_DICTIONARY_PATH


def load_data_dictionary(path: Path = DATA_DICTIONARY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def table_names(dictionary: dict[str, Any] | None = None) -> list[str]:
    data = dictionary or load_data_dictionary()
    return sorted(data["tables"])


def table_metadata(table: str, dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dictionary or load_data_dictionary()
    try:
        return data["tables"][table]
    except KeyError as exc:
        raise ValueError(f"Unknown table: {table}") from exc


def column_metadata(column_ref: str, dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dictionary or load_data_dictionary()
    table, column = split_column_ref(column_ref)
    try:
        return data["tables"][table]["columns"][column]
    except KeyError as exc:
        raise ValueError(f"Unknown column: {column_ref}") from exc


def split_column_ref(column_ref: str) -> tuple[str, str]:
    if "." not in column_ref:
        raise ValueError(f"Column must be qualified as table.column: {column_ref}")
    table, column = column_ref.split(".", maxsplit=1)
    if not table or not column:
        raise ValueError(f"Column must be qualified as table.column: {column_ref}")
    return table, column


def validate_column(column_ref: str, operation: str, dictionary: dict[str, Any] | None = None) -> None:
    metadata = column_metadata(column_ref, dictionary)
    allowed = metadata.get("allowed_operations", [])
    if operation not in allowed:
        raise ValueError(f"Column {column_ref} does not allow operation {operation}.")


def validate_aggregation(column_ref: str, function: str, dictionary: dict[str, Any] | None = None) -> None:
    metadata = column_metadata(column_ref, dictionary)
    validate_column(column_ref, "aggregate", dictionary)
    allowed = metadata.get("allowed_aggregations", [])
    if function not in allowed:
        raise ValueError(f"Column {column_ref} does not allow aggregation {function}.")


def relationship_templates(dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dictionary or load_data_dictionary()
    return data.get("join_templates", {})


def schema_summary(db_file: Path, dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    data = dictionary or load_data_dictionary()
    with duckdb.connect(str(db_file), read_only=True) as connection:
        row_counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in sorted(data["tables"])
        }
    return {
        "tables": [
            {
                "name": table,
                "description": metadata["description"],
                "row_count": row_counts.get(table, 0),
                "columns": [
                    {
                        "name": column,
                        "type": column_metadata["type"],
                        "description": column_metadata["description"],
                        "semantic_role": column_metadata["semantic_role"],
                        "sensitivity": column_metadata["sensitivity"],
                        "allowed_operations": column_metadata.get("allowed_operations", []),
                    }
                    for column, column_metadata in metadata["columns"].items()
                ],
            }
            for table, metadata in sorted(data["tables"].items())
        ],
        "join_templates": relationship_templates(data),
    }
