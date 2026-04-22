import re
from typing import Any

from examples.database_explorer.db_core.data_dictionary import (
    load_data_dictionary,
    relationship_templates,
    split_column_ref,
)
from examples.database_explorer.db_core.function_catalog import render_function_expression
from examples.database_explorer.db_core.query_plan import QueryPlan, validate_plan


def render_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    return render_cte_sql(plan)


def render_flat_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    select_parts = _select_parts(plan)
    from_clause = _from_clause(plan)
    where_clause, params = _where_clause(plan)
    group_clause = _group_clause(plan)
    order_clause = _order_clause(plan)
    limit_clause = f"LIMIT {plan.limit}"
    select_keyword = "SELECT DISTINCT" if plan.distinct and not plan.aggregates else "SELECT"
    sql = "\n".join(
        part
        for part in [
            select_keyword + " " + ", ".join(select_parts),
            from_clause,
            where_clause,
            group_clause,
            order_clause,
            limit_clause,
        ]
        if part
    )
    return sql, params


def render_cte_sql(plan: QueryPlan) -> tuple[str, list[Any]]:
    validate_plan(plan)
    dictionary = load_data_dictionary()
    params: list[Any] = []
    ctes: list[str] = []
    available_tables: set[str] = {plan.base_table}
    current_alias = "source"
    projected_output = False

    ctes.append(
        _cte(
            "source",
            f"Source table: {plan.base_table}",
            "SELECT\n"
            + _indent(",\n".join(_table_column_selects(plan.base_table, dictionary)))
            + f"\nFROM {plan.base_table}",
        )
    )

    if plan.join_template:
        template = relationship_templates(dictionary)[plan.join_template]
        for index, join_sql in enumerate(template["joins"], start=1):
            next_alias = "template_join" if len(template["joins"]) == 1 else f"template_join_{index}"
            join_table, left_ref, right_ref = _parse_join(join_sql)
            ctes.append(
                _join_cte(
                    next_alias,
                    f"Template join {plan.join_template}: {join_table}",
                    current_alias,
                    join_table,
                    left_ref,
                    right_ref,
                    available_tables,
                    dictionary,
                )
            )
            available_tables.add(join_table)
            current_alias = next_alias

    for index, join in enumerate(plan.joins, start=1):
        next_alias = f"join_{index}"
        join_table, left_ref, right_ref = _parse_join(join.join_sql)
        ctes.append(
            _join_cte(
                next_alias,
                f"Join {join.to_table}",
                current_alias,
                join_table,
                left_ref,
                right_ref,
                available_tables,
                dictionary,
            )
        )
        available_tables.add(join.to_table)
        current_alias = next_alias

    for index, derived in enumerate(plan.derived_columns, start=1):
        next_alias = f"derive_{index}"
        expression = _derived_expression(derived, current_alias)
        ctes.append(
            _cte(
                next_alias,
                f"Derive {derived.alias}",
                f"SELECT\n  parent.*,\n  {expression} AS {derived.alias}\nFROM {current_alias} AS parent",
            )
        )
        current_alias = next_alias

    for index, item in enumerate(plan.filters, start=1):
        next_alias = f"filter_{index}"
        predicate, filter_params = _filter_predicate(item, current_alias)
        params.extend(filter_params)
        ctes.append(
            _cte(
                next_alias,
                f"Filter {item.column}",
                f"SELECT *\nFROM {current_alias}\nWHERE {predicate}",
            )
        )
        current_alias = next_alias

    aggregate_stages = plan.aggregate_stages or ([{"group_by": plan.group_by, "aggregates": plan.aggregates}] if plan.aggregates else [])
    if aggregate_stages:
        projected_refs: set[str] = set()
        for index, stage in enumerate(aggregate_stages, start=1):
            group_by = stage.group_by if hasattr(stage, "group_by") else stage["group_by"]
            aggregates = stage.aggregates if hasattr(stage, "aggregates") else stage["aggregates"]
            alias = "cte_aggregate" if index == 1 else f"cte_aggregate_{index}"
            select_parts = [
                _stage_column(column, current_alias, projected_refs) + f" AS {_output_alias(column)}"
                for column in group_by
            ]
            for aggregate in aggregates:
                expression = _stage_column(aggregate.column, current_alias, projected_refs)
                if aggregate.function == "count":
                    select_parts.append(f"COUNT({expression}) AS {aggregate.alias}")
                elif aggregate.function == "count_distinct":
                    select_parts.append(f"COUNT(DISTINCT {expression}) AS {aggregate.alias}")
                else:
                    select_parts.append(f"{aggregate.function.upper()}({expression}) AS {aggregate.alias}")
            group_columns = ", ".join(_stage_column(column, current_alias, projected_refs) for column in group_by)
            aggregate_sql = "SELECT\n" + _indent(",\n".join(select_parts)) + f"\nFROM {current_alias}"
            if group_columns:
                aggregate_sql += f"\nGROUP BY {group_columns}"
            ctes.append(_cte(alias, "Aggregate" if index == 1 else f"Aggregate stage {index}", aggregate_sql))
            current_alias = alias
            projected_refs = _stage_output_refs(group_by, aggregates)
        for index, derived in enumerate(plan.post_aggregate_derived_columns, start=1):
            next_alias = f"post_derive_{index}"
            expression = _derived_expression(derived, current_alias)
            ctes.append(
                _cte(
                    next_alias,
                    f"Post-aggregate derive {derived.alias}",
                    f"SELECT\n  parent.*,\n  {expression} AS {derived.alias}\nFROM {current_alias} AS parent",
                )
            )
            current_alias = next_alias
            projected_refs.add(derived.alias)
        for index, item in enumerate(plan.post_aggregate_filters, start=1):
            next_alias = f"post_filter_{index}"
            predicate, filter_params = _filter_predicate(item, current_alias)
            params.extend(filter_params)
            ctes.append(
                _cte(
                    next_alias,
                    f"Post-aggregate filter {item.column}",
                    f"SELECT *\nFROM {current_alias}\nWHERE {predicate}",
                )
            )
            current_alias = next_alias
        projected_output = True
    elif plan.selected_columns:
        select_parts = [
            _cte_column(column, current_alias) + f" AS {_output_alias(column)}"
            for column in plan.selected_columns
        ]
        distinct_keyword = " DISTINCT" if plan.distinct else ""
        ctes.append(
            _cte(
                "cte_select",
                "Select distinct columns" if plan.distinct else "Select columns",
                f"SELECT{distinct_keyword}\n" + _indent(",\n".join(select_parts)) + f"\nFROM {current_alias}",
            )
        )
        current_alias = "cte_select"
        projected_output = True

    if plan.sorts:
        order_parts = ", ".join(
            f"{_sort_ref(sort.column_or_alias, current_alias, projected_output)} {sort.direction.upper()}"
            for sort in plan.sorts
        )
        ctes.append(
            _cte(
                "cte_sort",
                "Sort rows",
                f"SELECT *\nFROM {current_alias}\nORDER BY {order_parts}",
            )
        )
        current_alias = "cte_sort"

    ctes.append(
        _cte(
            "cte_limit",
            f"Limit {plan.limit}",
            f"SELECT *\nFROM {current_alias}\nLIMIT {plan.limit}",
        )
    )
    current_alias = "cte_limit"

    sql = "WITH\n" + ",\n".join(ctes) + f"\nSELECT *\nFROM {current_alias}"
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
        elif aggregate.function == "count_distinct":
            parts.append(f"COUNT(DISTINCT {_qualified(aggregate.column)}) AS {aggregate.alias}")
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
    if column == "*":
        return "*"
    if "." not in column:
        return column
    table, name = split_column_ref(column)
    return f"{table}.{name}"


def _cte(alias: str, label: str, body: str) -> str:
    return f"{alias} AS (\n  -- {label}\n{_indent(body)}\n)"


def _indent(sql: str) -> str:
    return "\n".join(f"  {line}" for line in sql.splitlines())


def _table_column_selects(table: str, dictionary: dict[str, Any]) -> list[str]:
    return [
        f"{table}.{column} AS {_internal_alias(table, column)}"
        for column in dictionary["tables"][table]["columns"]
    ]


def _internal_alias(table: str, column: str) -> str:
    return f"{table}_{column}"


def _output_alias(column: str) -> str:
    if "." not in column:
        return column
    return split_column_ref(column)[1]


def _cte_column(column: str, cte_alias: str) -> str:
    if column == "*":
        return "*"
    if "." not in column:
        return f"{cte_alias}.{column}"
    table, name = split_column_ref(column)
    return f"{cte_alias}.{_internal_alias(table, name)}"


def _stage_column(column: str, cte_alias: str, projected_refs: set[str]) -> str:
    if column == "*":
        return "*"
    if column in projected_refs:
        return f"{cte_alias}.{_output_alias(column)}"
    if "." in column and _output_alias(column) in projected_refs:
        return f"{cte_alias}.{_output_alias(column)}"
    return _cte_column(column, cte_alias)


def _stage_output_refs(group_by: list[str], aggregates: list[Any]) -> set[str]:
    refs: set[str] = set()
    for column in group_by:
        refs.add(column)
        refs.add(_output_alias(column))
    for aggregate in aggregates:
        refs.add(aggregate.alias)
    return refs


def _sort_ref(column_or_alias: str, cte_alias: str, projected_output: bool = False) -> str:
    if "." in column_or_alias:
        if projected_output:
            return _output_alias(column_or_alias)
        return _cte_column(column_or_alias, cte_alias)
    return column_or_alias


def _parse_join(join_sql: str) -> tuple[str, str, str]:
    match = re.fullmatch(r"JOIN\s+(\w+)\s+ON\s+([\w.]+)\s*=\s*([\w.]+)", join_sql.strip())
    if not match:
        raise ValueError(f"Unsupported join expression: {join_sql}")
    return match.group(1), match.group(2), match.group(3)


def _join_cte(
    alias: str,
    label: str,
    parent_alias: str,
    join_table: str,
    left_ref: str,
    right_ref: str,
    available_tables: set[str],
    dictionary: dict[str, Any],
) -> str:
    join_condition = f"{_join_ref(left_ref, parent_alias, available_tables)} = {_join_ref(right_ref, parent_alias, available_tables)}"
    select_parts = ["parent.*", *_table_column_selects(join_table, dictionary)]
    body = (
        "SELECT\n"
        + _indent(",\n".join(select_parts))
        + f"\nFROM {parent_alias} AS parent\nJOIN {join_table} ON {join_condition}"
    )
    return _cte(alias, label, body)


def _join_ref(column: str, parent_alias: str, available_tables: set[str]) -> str:
    table, name = split_column_ref(column)
    if table in available_tables:
        return f"parent.{_internal_alias(table, name)}"
    return f"{table}.{name}"


def _filter_predicate(item: Any, cte_alias: str) -> tuple[str, list[Any]]:
    column = f"{cte_alias}.{item.column}" if "." not in item.column else _cte_column(item.column, cte_alias)
    if item.operator == "contains":
        return f"{column} LIKE ?", [f"%{item.value}%"]
    return f"{column} {item.operator} ?", [item.value]


def _derived_expression(derived: Any, parent_alias: str) -> str:
    rendered_arguments = [_render_function_argument(argument, parent_alias) for argument in derived.arguments]
    window_clause = _window_clause(derived.window, parent_alias) if derived.window is not None else None
    return render_function_expression(derived.function, rendered_arguments, window_clause)


def _render_function_argument(argument: Any, parent_alias: str) -> str:
    if argument.type == "column":
        return _cte_column(str(argument.value), "parent")
    if argument.type == "derived":
        return f"parent.{argument.value}"
    if argument.type == "number":
        return str(argument.value)
    return _quote_literal(str(argument.value))


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _window_clause(window: Any, parent_alias: str) -> str:
    parts: list[str] = []
    if window.partition_by:
        partitions = ", ".join(_render_function_argument(item, parent_alias) for item in window.partition_by)
        parts.append(f"PARTITION BY {partitions}")
    if window.order_by:
        order = ", ".join(
            f"{_render_window_order_ref(item.value, parent_alias)} {item.direction.upper()}"
            for item in window.order_by
        )
        parts.append(f"ORDER BY {order}")
    if window.frame:
        parts.append(window.frame)
    return " ".join(parts)


def _render_window_order_ref(value: str, parent_alias: str) -> str:
    if "." in value:
        return _cte_column(value, "parent")
    return f"parent.{value}"
