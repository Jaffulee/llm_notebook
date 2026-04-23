from typing import Any

from examples.database_explorer.db_core.query_plan import QueryPlan, lineage_nodes


def query_graph(plan: QueryPlan) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    alias_counts: dict[str, int] = {}

    for node in lineage_nodes(plan):
        alias_counts[node.kind] = alias_counts.get(node.kind, 0) + 1
        cte_alias = _cte_alias(node.kind, alias_counts[node.kind], node)
        nodes.append(
            {
                "id": node.node_id,
                "label": _label(node, alias_counts[node.kind]),
                "type": "join" if node.kind == "join_query" else node.kind,
                "description": _description(node),
                "cte_alias": cte_alias,
            }
        )
        if node.input_node_id:
            edges.append({"from": node.input_node_id, "to": node.node_id})
        if node.join_query:
            edges.append({"from": node.join_query.right_node_id, "to": node.node_id})

    if nodes and nodes[-1]["type"] != "limit":
        nodes.append(
            {
                "id": "terminal_limit",
                "label": f"Limit {plan.limit}",
                "type": "limit",
                "description": f"Return up to {plan.limit} row(s).",
                "cte_alias": "cte_limit",
            }
        )
        edges.append({"from": nodes[-2]["id"], "to": "terminal_limit"})

    return {"nodes": nodes, "edges": edges, "final_node": nodes[-1]["id"] if nodes else None}


def _label(node: Any, count: int) -> str:
    if node.kind == "source":
        return f"Source: {node.source_table}"
    if node.kind == "join":
        if node.join and node.join.template_name:
            return f"Template join: {node.join.to_table}"
        return f"Join {node.join.to_table}" if node.join else "Join"
    if node.kind == "join_query":
        return "Join prior node"
    if node.kind == "derive":
        return f"Derive {node.derived.alias}" if node.derived else "Derive"
    if node.kind == "filter":
        return f"Filter {node.filter.column}" if node.filter else "Filter"
    if node.kind == "select":
        return "Select columns"
    if node.kind == "distinct":
        return "Distinct columns"
    if node.kind == "aggregate":
        return "Aggregate" if count == 1 else f"Aggregate stage {count}"
    if node.kind == "sort":
        return "Sort"
    if node.kind == "limit":
        return f"Limit {node.limit}"
    return node.kind.title()


def _description(node: Any) -> str:
    if node.kind == "source":
        return f"Start from {node.source_table}."
    if node.kind == "join" and node.join:
        if node.join.template_name:
            return f"Apply {node.join.template_name} template join to {node.join.to_table}."
        return f"{node.join.from_table} -> {node.join.to_table}"
    if node.kind == "join_query" and node.join_query:
        conditions = ", ".join(f"{item.left_column} {item.operator} {item.right_column}" for item in node.join_query.conditions)
        return f"{node.join_query.join_type} join to node {node.join_query.right_node_id} on {conditions}"
    if node.kind == "derive" and node.derived:
        arguments = ", ".join(f"{argument.type}:{argument.value}" for argument in node.derived.arguments)
        return f"{node.derived.function}({arguments}) AS {node.derived.alias}"
    if node.kind == "filter" and node.filter:
        return f"{node.filter.column} {node.filter.operator} {node.filter.value}"
    if node.kind in {"select", "distinct"}:
        return ", ".join(node.columns)
    if node.kind == "aggregate" and node.aggregate_stage:
        aggregate_labels = ", ".join(
            f"{item.function}({item.column}) AS {item.alias}" for item in node.aggregate_stage.aggregates
        )
        return f"Group by {', '.join(node.aggregate_stage.group_by) or '(none)'}; {aggregate_labels}."
    if node.kind == "sort" and node.sort:
        return f"{node.sort.column_or_alias} {node.sort.direction}"
    if node.kind == "limit":
        return f"Return up to {node.limit} row(s)."
    return node.kind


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
