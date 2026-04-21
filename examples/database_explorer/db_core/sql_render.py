from typing import Any

from examples.database_explorer.db_core.data_dictionary import relationship_templates, split_column_ref
from examples.database_explorer.db_core.query_plan import QueryPlan, validate_plan


def render_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    select_parts = _select_parts(plan)
    from_clause = _from_clause(plan)
    where_clause, params = _where_clause(plan)
    group_clause = _group_clause(plan)
    order_clause = _order_clause(plan)
    limit_clause = f"LIMIT {plan.limit}"
    sql = "\n".join(
        part
        for part in [
            "SELECT " + ", ".join(select_parts),
            from_clause,
            where_clause,
            group_clause,
            order_clause,
            limit_clause,
        ]
        if part
    )
    return sql, params


def _select_parts(plan: QueryPlan) -> list[str]:
    if plan.aggregates:
        parts = [_qualified(column) for column in plan.group_by]
    else:
        parts = [_qualified(column) for column in plan.selected_columns]
        parts.extend(_qualified(column) for column in plan.group_by if column not in plan.selected_columns)
    for aggregate in plan.aggregates:
        if aggregate.function == "count":
            parts.append(f"COUNT({_qualified(aggregate.column)}) AS {aggregate.alias}")
        else:
            parts.append(f"{aggregate.function.upper()}({_qualified(aggregate.column)}) AS {aggregate.alias}")
    if not parts:
        parts.append("*")
    return parts


def _from_clause(plan: QueryPlan) -> str:
    if plan.join_template:
        template = relationship_templates()[plan.join_template]
        parts = [f"FROM {template['from']}", *template["joins"]]
    else:
        parts = [f"FROM {plan.base_table}"]
    parts.extend(join.join_sql for join in plan.joins)
    return "\n".join(parts)


def _where_clause(plan: QueryPlan) -> tuple[str, list[Any]]:
    if not plan.filters:
        return "", []
    clauses = []
    params: list[Any] = []
    for item in plan.filters:
        column = _qualified(item.column)
        if item.operator == "contains":
            clauses.append(f"{column} LIKE ?")
            params.append(f"%{item.value}%")
        else:
            clauses.append(f"{column} {item.operator} ?")
            params.append(item.value)
    return "WHERE " + " AND ".join(clauses), params


def _group_clause(plan: QueryPlan) -> str:
    if not plan.group_by:
        return ""
    return "GROUP BY " + ", ".join(_qualified(column) for column in plan.group_by)


def _order_clause(plan: QueryPlan) -> str:
    if not plan.sorts:
        return ""
    return "ORDER BY " + ", ".join(f"{sort.column_or_alias} {sort.direction.upper()}" for sort in plan.sorts)


def _qualified(column: str) -> str:
    table, name = split_column_ref(column)
    return f"{table}.{name}"
