from typing import Any

from examples.database_explorer.db_core.data_dictionary import load_data_dictionary
from examples.database_explorer.db_core.function_catalog import render_function_expression
from examples.database_explorer.db_core.query_plan import (
    PlanState,
    QueryPlan,
    current_state,
    lineage_nodes,
    resolve_present_ref,
    split_column_ref,
    validate_plan,
)


def render_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    return render_cte_sql(plan)


def render_flat_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    return render_cte_sql(plan)


def render_cte_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    dictionary = load_data_dictionary()
    params: list[Any] = []
    ctes: list[str] = []
    alias_counts: dict[str, int] = {}
    states: dict[str, PlanState] = {}
    node_aliases: dict[str, str] = {}
    current_alias = "source"

    for node in lineage_nodes(plan):
        alias_counts[node.kind] = alias_counts.get(node.kind, 0) + 1
        cte_alias = _cte_alias(node.kind, alias_counts[node.kind], node)
        parent_state = states.get(node.input_node_id, PlanState())
        parent_alias = node_aliases.get(node.input_node_id, current_alias)
        if node.kind == "source":
            body = (
                "SELECT\n"
                + _indent(",\n".join(_table_column_selects(node.source_table, dictionary)))
                + f"\nFROM {node.source_table}"
            )
            current_alias = cte_alias
        elif node.kind == "join":
            body = _join_body(parent_alias, parent_state, node.join, dictionary)
            current_alias = cte_alias
        elif node.kind == "join_query":
            right_state = states[node.join_query.right_node_id]
            right_alias = node_aliases[node.join_query.right_node_id]
            body = _join_query_body(parent_alias, parent_state, right_alias, right_state, node.join_query)
            current_alias = cte_alias
        elif node.kind == "derive":
            expression = _derived_expression(node.derived, parent_state)
            body = f"SELECT\n  parent.*,\n  {expression} AS {node.derived.alias}\nFROM {parent_alias} AS parent"
            current_alias = cte_alias
        elif node.kind == "filter":
            predicate, filter_params = _filter_predicate(node.filter, parent_state)
            params.extend(filter_params)
            body = f"SELECT *\nFROM {parent_alias} AS parent\nWHERE {predicate}"
            current_alias = cte_alias
        elif node.kind in {"select", "distinct"}:
            distinct_keyword = " DISTINCT" if node.kind == "distinct" else ""
            select_parts = [
                f"{_render_ref(column, parent_state)} AS {_output_alias(column)}"
                for column in node.columns
            ]
            body = f"SELECT{distinct_keyword}\n" + _indent(",\n".join(select_parts)) + f"\nFROM {parent_alias} AS parent"
            current_alias = cte_alias
        elif node.kind == "aggregate":
            select_parts = [
                f"{_render_ref(column, parent_state)} AS {_output_alias(column)}"
                for column in node.aggregate_stage.group_by
            ]
            for aggregate in node.aggregate_stage.aggregates:
                expression = "*" if aggregate.column == "*" else _render_ref(aggregate.column, parent_state)
                if aggregate.function == "count":
                    select_parts.append(f"COUNT({expression}) AS {aggregate.alias}")
                elif aggregate.function == "count_distinct":
                    select_parts.append(f"COUNT(DISTINCT {expression}) AS {aggregate.alias}")
                else:
                    select_parts.append(f"{aggregate.function.upper()}({expression}) AS {aggregate.alias}")
            group_clause = ""
            if node.aggregate_stage.group_by:
                group_clause = "\nGROUP BY " + ", ".join(_render_ref(column, parent_state) for column in node.aggregate_stage.group_by)
            body = "SELECT\n" + _indent(",\n".join(select_parts)) + f"\nFROM {parent_alias} AS parent" + group_clause
            current_alias = cte_alias
        elif node.kind == "sort":
            body = f"SELECT *\nFROM {parent_alias} AS parent\nORDER BY {_render_sort_ref(node.sort.column_or_alias, parent_state)} {node.sort.direction.upper()}"
            current_alias = cte_alias
        elif node.kind == "limit":
            body = f"SELECT *\nFROM {parent_alias}\nLIMIT {node.limit}"
            current_alias = cte_alias
        else:
            raise ValueError(f"Unsupported node kind: {node.kind}")
        ctes.append(_cte(cte_alias, _label(node, alias_counts[node.kind]), body))
        states[node.node_id] = current_state(plan, node.node_id)
        node_aliases[node.node_id] = cte_alias

    if not lineage_nodes(plan) or lineage_nodes(plan)[-1].kind != "limit":
        ctes.append(_cte("cte_limit", f"Limit {plan.limit}", f"SELECT *\nFROM {current_alias}\nLIMIT {plan.limit}"))
        current_alias = "cte_limit"

    sql = "WITH\n" + ",\n".join(ctes) + f"\nSELECT *\nFROM {current_alias}"
    return sql, params


def _table_column_selects(table: str, dictionary: dict[str, Any]) -> list[str]:
    return [
        f"{table}.{column} AS {_internal_alias(table, column)}"
        for column in dictionary["tables"][table]["columns"]
    ]


def _join_body(current_alias: str, parent_state: PlanState, join: Any, dictionary: dict[str, Any]) -> str:
    if join.join_sql:
        join_table, left_ref, right_ref = _parse_join(join.join_sql)
        conditions = [f"{_join_ref(left_ref, parent_state)} = {_join_ref(right_ref, parent_state)}"]
    else:
        join_table = join.to_table
        conditions = []
        for item in join.conditions:
            left = _render_ref(item.left_column, parent_state)
            right_column = item.right_column if "." in item.right_column else f"{join_table}.{item.right_column}"
            _, right_name = split_column_ref(right_column)
            conditions.append(f"{left} {item.operator} {join_table}.{right_name}")
    select_parts = ["parent.*", *_table_column_selects(join_table, dictionary)]
    join_keyword = "LEFT JOIN" if getattr(join, "join_type", "inner") == "left" else "JOIN"
    return (
        "SELECT\n"
        + _indent(",\n".join(select_parts))
        + f"\nFROM {current_alias} AS parent\n{join_keyword} {join_table} ON "
        + " AND ".join(conditions)
    )


def _join_query_body(
    current_alias: str,
    parent_state: PlanState,
    right_alias: str,
    right_state: PlanState,
    join_query: Any,
) -> str:
    select_parts = ["parent.*"]
    seen_aliases: set[str] = set()
    for alias in right_state.output_refs.values():
        if alias in seen_aliases:
            continue
        seen_aliases.add(alias)
        select_parts.append(f"right_parent.{alias} AS {join_query.right_prefix}{alias}")
    conditions = []
    for condition in join_query.conditions:
        left = _render_ref(condition.left_column, parent_state)
        right_ref = resolve_present_ref(str(condition.right_column), right_state)
        conditions.append(f"{left} {condition.operator} right_parent.{right_state.output_refs[right_ref]}")
    join_keyword = "LEFT JOIN" if join_query.join_type == "left" else "JOIN"
    return (
        "SELECT\n"
        + _indent(",\n".join(select_parts))
        + f"\nFROM {current_alias} AS parent\n{join_keyword} {right_alias} AS right_parent ON "
        + " AND ".join(conditions)
    )


def _join_ref(column: str, parent_state: PlanState) -> str:
    if column in parent_state.output_refs:
        return f"parent.{parent_state.output_refs[column]}"
    table, name = split_column_ref(column)
    return f"{table}.{name}"


def _filter_predicate(item: Any, parent_state: PlanState) -> tuple[str, list[Any]]:
    column = _render_ref(item.column, parent_state)
    if item.operator == "contains":
        return f"{column} LIKE ?", [f"%{item.value}%"]
    return f"{column} {item.operator} ?", [item.value]


def _derived_expression(derived: Any, parent_state: PlanState) -> str:
    rendered_arguments = [_render_function_argument(argument, parent_state) for argument in derived.arguments]
    window_clause = _window_clause(derived.window, parent_state) if derived.window is not None else None
    return render_function_expression(derived.function, rendered_arguments, window_clause)


def _render_function_argument(argument: Any, parent_state: PlanState) -> str:
    if argument.type in {"column", "derived"}:
        return _render_ref(str(argument.value), parent_state)
    if argument.type == "number":
        return str(argument.value)
    return _quote_literal(str(argument.value))


def _window_clause(window: Any, parent_state: PlanState) -> str:
    parts: list[str] = []
    if window.partition_by:
        partitions = ", ".join(_render_function_argument(item, parent_state) for item in window.partition_by)
        parts.append(f"PARTITION BY {partitions}")
    if window.order_by:
        order = ", ".join(f"{_render_ref(item.value, parent_state)} {item.direction.upper()}" for item in window.order_by)
        parts.append(f"ORDER BY {order}")
    if window.frame:
        parts.append(window.frame)
    return " ".join(parts)


def _render_ref(column: str, parent_state: PlanState) -> str:
    try:
        return f"parent.{parent_state.output_refs[column]}"
    except KeyError as exc:
        raise ValueError(f"Column or alias {column} is not available in this query plan.") from exc


def _render_sort_ref(column_or_alias: str, parent_state: PlanState) -> str:
    return _render_ref(column_or_alias, parent_state)


def _cte(alias: str, label: str, body: str) -> str:
    return f"{alias} AS (\n  -- {label}\n{_indent(body)}\n)"


def _indent(sql: str) -> str:
    return "\n".join(f"  {line}" for line in sql.splitlines())


def _parse_join(join_sql: str) -> tuple[str, str, str]:
    import re

    match = re.fullmatch(r"JOIN\s+(\w+)\s+ON\s+([\w.]+)\s*=\s*([\w.]+)", join_sql.strip())
    if not match:
        raise ValueError(f"Unsupported join expression: {join_sql}")
    return match.group(1), match.group(2), match.group(3)


def _internal_alias(table: str, column: str) -> str:
    return f"{table}_{column}"


def _output_alias(column: str) -> str:
    if "." not in column:
        return column
    return split_column_ref(column)[1]


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _cte_alias(kind: str, count: int, node: Any) -> str:
    if kind == "source":
        return "source"
    if kind == "join":
        prefix = "template_join" if node.join and node.join.template_name else "join"
        return f"{prefix}_{count}"
    if kind == "derive":
        return f"derive_{count}"
    if kind == "join_query":
        return f"join_query_{count}"
    if kind == "filter":
        return f"filter_{count}"
    if kind in {"select", "distinct"}:
        return "cte_select"
    if kind == "aggregate":
        return "cte_aggregate" if count == 1 else f"cte_aggregate_{count}"
    if kind == "sort":
        return "cte_sort" if count == 1 else f"cte_sort_{count}"
    if kind == "limit":
        return "cte_limit" if count == 1 else f"cte_limit_{count}"
    return f"cte_{kind}_{count}"


def _label(node: Any, count: int) -> str:
    if node.kind == "source":
        return f"Source table: {node.source_table}"
    if node.kind == "join":
        if node.join and node.join.template_name:
            return f"Template join {node.join.template_name}: {node.join.to_table}"
        return f"Join {node.join.to_table}"
    if node.kind == "derive":
        return f"Derive {node.derived.alias}"
    if node.kind == "filter":
        return f"Filter {node.filter.column}"
    if node.kind == "select":
        return "Select columns"
    if node.kind == "distinct":
        return "Select distinct columns"
    if node.kind == "aggregate":
        return "Aggregate" if count == 1 else f"Aggregate stage {count}"
    if node.kind == "sort":
        return "Sort rows"
    if node.kind == "limit":
        return f"Limit {node.limit}"
    return node.kind.title()
