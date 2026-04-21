from typing import Any

from examples.database_explorer.db_core.query_plan import QueryPlan
from examples.database_explorer.db_core.sql_render import render_sql


def query_graph(plan: QueryPlan) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []

    def add_node(node_id: str, label: str, node_type: str, description: str) -> None:
        nodes.append(
            {
                "id": node_id,
                "label": label,
                "type": node_type,
                "description": description,
                "cte_alias": node_id,
            }
        )
        if len(nodes) > 1:
            edges.append({"from": nodes[-2]["id"], "to": node_id})

    add_node(
        "source",
        f"Source: {plan.base_table}",
        "source",
        f"Start from {plan.base_table} for: {plan.question}",
    )
    if plan.join_template:
        add_node(
            "template_join",
            f"Template: {plan.join_template}",
            "join",
            f"Apply approved join template {plan.join_template}.",
        )
    for index, join in enumerate(plan.joins, start=1):
        add_node(
            f"join_{index}",
            f"Join {join.to_table}",
            "join",
            f"{join.from_table} -> {join.to_table}",
        )
    for index, item in enumerate(plan.filters, start=1):
        add_node(
            f"filter_{index}",
            f"Filter {item.column}",
            "filter",
            f"{item.column} {item.operator} {item.value}",
        )
    if plan.aggregates:
        aggregate_labels = ", ".join(f"{item.function}({item.column}) AS {item.alias}" for item in plan.aggregates)
        add_node(
            "aggregate",
            "Aggregate",
            "aggregate",
            f"Group by {', '.join(plan.group_by) or '(none)'}; {aggregate_labels}.",
        )
    elif plan.selected_columns:
        add_node(
            "select",
            "Select columns",
            "select",
            ", ".join(plan.selected_columns),
        )
    if plan.sorts:
        add_node(
            "sort",
            "Sort",
            "sort",
            ", ".join(f"{item.column_or_alias} {item.direction}" for item in plan.sorts),
        )
    add_node("limit", f"Limit {plan.limit}", "limit", f"Return up to {plan.limit} row(s).")

    return {"nodes": nodes, "edges": edges, "final_node": nodes[-1]["id"]}


def render_logical_cte_sql(plan: QueryPlan) -> str:
    sql, _ = render_sql(plan)
    graph = query_graph(plan)
    ctes = []
    for node in graph["nodes"]:
        ctes.append(
            f"{node['cte_alias']} AS (\n"
            f"  -- {node['label']}: {node['description']}\n"
            f"{_indent_sql(sql)}\n"
            f")"
        )
    return "WITH\n" + ",\n".join(ctes) + f"\nSELECT *\nFROM {graph['final_node']}"


def _indent_sql(sql: str) -> str:
    return "\n".join(f"  {line}" for line in sql.splitlines())
