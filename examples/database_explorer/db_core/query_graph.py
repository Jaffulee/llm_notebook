from typing import Any

from examples.database_explorer.db_core.data_dictionary import relationship_templates
from examples.database_explorer.db_core.query_plan import QueryPlan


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
            "cte_alias": _cte_alias(node_id),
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
        template = relationship_templates()[plan.join_template]
        for index, join_sql in enumerate(template["joins"], start=1):
            join_table = join_sql.split()[1]
            add_node(
                "template_join" if len(template["joins"]) == 1 else f"template_join_{index}",
                f"Template join: {join_table}",
                "join",
                f"Apply {plan.join_template} template join to {join_table}.",
            )
    for index, join in enumerate(plan.joins, start=1):
        add_node(
            f"join_{index}",
            f"Join {join.to_table}",
            "join",
            f"{join.from_table} -> {join.to_table}",
        )
    for index, derived in enumerate(plan.derived_columns, start=1):
        arguments = ", ".join(f"{argument.type}:{argument.value}" for argument in derived.arguments)
        add_node(
            f"derive_{index}",
            f"Derive {derived.alias}",
            "derive",
            f"{derived.function}({arguments}) AS {derived.alias}",
        )
    for index, item in enumerate(plan.filters, start=1):
        add_node(
            f"filter_{index}",
            f"Filter {item.column}",
            "filter",
            f"{item.column} {item.operator} {item.value}",
        )
    aggregate_stages = plan.aggregate_stages or ([{"group_by": plan.group_by, "aggregates": plan.aggregates}] if plan.aggregates else [])
    if aggregate_stages:
        for index, stage in enumerate(aggregate_stages, start=1):
            group_by = stage.group_by if hasattr(stage, "group_by") else stage["group_by"]
            aggregates = stage.aggregates if hasattr(stage, "aggregates") else stage["aggregates"]
            aggregate_labels = ", ".join(f"{item.function}({item.column}) AS {item.alias}" for item in aggregates)
            add_node(
                "aggregate" if index == 1 else f"aggregate_{index}",
                "Aggregate" if index == 1 else f"Aggregate stage {index}",
                "aggregate",
                f"Group by {', '.join(group_by) or '(none)'}; {aggregate_labels}.",
            )
        for index, derived in enumerate(plan.post_aggregate_derived_columns, start=1):
            arguments = ", ".join(f"{argument.type}:{argument.value}" for argument in derived.arguments)
            add_node(
                f"post_derive_{index}",
                f"Post-aggregate derive {derived.alias}",
                "derive",
                f"{derived.function}({arguments}) AS {derived.alias}",
            )
        for index, item in enumerate(plan.post_aggregate_filters, start=1):
            add_node(
                f"post_filter_{index}",
                f"Post-aggregate filter {item.column}",
                "filter",
                f"{item.column} {item.operator} {item.value}",
            )
    elif plan.selected_columns:
        add_node(
            "distinct" if plan.distinct else "select",
            "Distinct columns" if plan.distinct else "Select columns",
            "distinct" if plan.distinct else "select",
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


def _cte_alias(node_id: str) -> str:
    if node_id in {"aggregate", "select", "distinct", "sort", "limit"}:
        if node_id == "distinct":
            return "cte_select"
        return f"cte_{node_id}"
    if node_id.startswith("aggregate_"):
        return f"cte_{node_id}"
    if node_id.startswith("post_filter_"):
        return node_id
    return node_id
