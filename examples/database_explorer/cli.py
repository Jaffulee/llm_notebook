import argparse
import json
from typing import Any

from examples.database_explorer.db_core.execution import execute_plan
from examples.database_explorer.db_core.generator import generate_demo_db
from examples.database_explorer.db_core.query_plan import AggregateStep, QueryPlan, SortStep
from examples.database_explorer.db_core.result_store import ResultStore, artifact_to_metadata
from examples.database_explorer.db_core.sql_render import render_sql
from examples.database_explorer.tools import build_database_tools


def main() -> None:
    parser = argparse.ArgumentParser(description="Human CLI for the SQL database explorer tools.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("generate-db", help="Regenerate the local demo database.")
    subparsers.add_parser("schema", help="Print model-safe schema metadata.")
    describe = subparsers.add_parser("describe-table", help="Describe one table.")
    describe.add_argument("table")
    subparsers.add_parser("demo-highest-revenue-segment", help="Run a complete reusable-block demo query.")
    args = parser.parse_args()

    if args.command == "generate-db":
        print(generate_demo_db())
    elif args.command == "schema":
        print(json.dumps(_run_tool("db_schema", {}), indent=2))
    elif args.command == "describe-table":
        print(json.dumps(_run_tool("db_describe_table", {"table": args.table}), indent=2))
    elif args.command == "demo-highest-revenue-segment":
        print(json.dumps(_demo_highest_revenue_segment(), indent=2))


def _run_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    result = tools[name].run(arguments)
    return result.user_visible


def _demo_highest_revenue_segment() -> dict[str, Any]:
    result_store = ResultStore()
    plan = QueryPlan(
        question="Which customer segment had the highest revenue last quarter?",
        base_table="orders",
        join_template="sales",
        group_by=["customer_segments.segment_name"],
        aggregates=[
            AggregateStep(function="sum", column="order_items.revenue", alias="total_revenue"),
        ],
        sorts=[SortStep(column_or_alias="total_revenue", direction="desc")],
        limit=5,
    )
    sql, _ = render_sql(plan)
    result = execute_plan(plan, result_store)
    artifact = result["artifact"]
    return {
        "sql": sql,
        "preview_rows": result["preview_rows"],
        "row_count": result["row_count"],
        "result_artifact": artifact_to_metadata(artifact),
    }


if __name__ == "__main__":
    main()
