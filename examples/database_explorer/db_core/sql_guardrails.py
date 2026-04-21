import re

import sqlglot
from sqlglot import exp

from examples.database_explorer.db_core.data_dictionary import load_data_dictionary


BLOCKED_KEYWORDS = {
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "attach",
    "detach",
    "pragma",
    "vacuum",
    "replace",
}


def validate_read_only_sql(sql: str) -> dict[str, object]:
    stripped = sql.strip()
    lowered = stripped.lower()
    try:
        parsed = sqlglot.parse(stripped, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise ValueError(f"SQL parse failed: {exc}") from exc
    if len(parsed) != 1:
        raise ValueError("Only a single SQL statement is allowed.")
    expression = parsed[0]
    if not isinstance(expression, (exp.Select, exp.With)):
        raise ValueError("Only SELECT or WITH queries are allowed.")
    if _has_multiple_statements(stripped):
        raise ValueError("Only a single SQL statement is allowed.")
    tokens = set(re.findall(r"[a-z_]+", lowered))
    blocked = sorted(tokens & BLOCKED_KEYWORDS)
    if blocked:
        raise ValueError(f"Blocked SQL keyword(s): {', '.join(blocked)}")
    _validate_known_tables_from_expression(expression)
    return {"read_only": True, "single_statement": True, "blocked_keywords": []}


def _has_multiple_statements(sql: str) -> bool:
    stripped = sql.rstrip()
    if stripped.endswith(";"):
        stripped = stripped[:-1]
    return ";" in stripped


def _validate_known_tables_from_expression(expression: exp.Expression) -> None:
    allowed = set(load_data_dictionary()["tables"])
    cte_names = {cte.alias for cte in expression.find_all(exp.CTE) if cte.alias}
    referenced = {table.name for table in expression.find_all(exp.Table)}
    unknown = sorted(referenced - allowed - cte_names)
    if unknown:
        raise ValueError(f"Unknown or disallowed table(s): {', '.join(unknown)}")
