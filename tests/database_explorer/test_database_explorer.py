import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import duckdb
import pytest

from audited_agent.blocks import EvidenceBlock
from audited_agent.session import SessionStore
from examples.database_explorer.db_core.config import RUNTIME_CONFIG_PATH
from examples.database_explorer.db_core.data_dictionary import load_data_dictionary
from examples.database_explorer.db_core.execution import execute_plan
from examples.database_explorer.db_core.generator import generate_demo_db
from examples.database_explorer.db_core.model_safe import _column_model_policy, _create_model_safe_tables, _result_column_policy
from examples.database_explorer.db_core.query_plan import AggregateStep, QueryPlan, SortStep
from examples.database_explorer.db_core.result_store import ResultStore
from examples.database_explorer.db_core.sql_guardrails import validate_read_only_sql
from examples.database_explorer.db_core.sql_render import render_sql
from examples.database_explorer.tools import build_database_tools

pytestmark = pytest.mark.database


@pytest.fixture
def temp_db(monkeypatch: pytest.MonkeyPatch):
    path = _test_db_path("demo")
    monkeypatch.setenv("DATABASE_EXPLORER_DB_PATH", str(path))
    generate_demo_db(path)
    try:
        yield path
    finally:
        _cleanup_test_db(path)


def _write_runtime_config(
    base_path: Path, monkeypatch: pytest.MonkeyPatch, **updates: int
) -> Path:
    config = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
    config.update(updates)
    path = base_path / f"runtime_config_{uuid.uuid4().hex}.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("DATABASE_EXPLORER_RUNTIME_CONFIG_PATH", str(path))
    return path


def test_generate_demo_db_creates_expected_tables(temp_db: Path) -> None:
    with duckdb.connect(str(temp_db), read_only=True) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
        assert {"customers", "orders", "order_items", "refunds"}.issubset(tables)
        assert connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 600


def test_schema_evidence_uses_compact_projection_in_repeated_context(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    result = tools["db_schema"].run({})
    session = SessionStore()
    session.add_block(
        EvidenceBlock(
            tool_name="db_schema",
            tool_group="database",
            displayed_text=result.displayed_text,
            context={
                "model_visible": result.model_visible,
                "model_visible_compact": result.model_visible_compact,
                "user_visible": result.user_visible,
                "visibility_note": result.model_visible["visibility_note"],
            },
            raw_output=result.raw_output,
            metadata=result.metadata,
        )
    )

    context = session.model_context_blocks()[0]

    assert context["context_projection"] == "compact"
    assert "allowed_operations" not in json.dumps(context["model_visible"])
    assert "customer_segments.segment_name" in json.dumps(context["model_visible"])
    assert "Stable segment identifier" in json.dumps(context["model_visible"])


def test_data_dictionary_covers_generated_columns(temp_db: Path) -> None:
    dictionary = load_data_dictionary()
    with duckdb.connect(str(temp_db), read_only=True) as connection:
        for table, metadata in dictionary["tables"].items():
            rows = connection.execute(f"DESCRIBE {table}").fetchall()
            generated_columns = {row[0] for row in rows}
            documented_columns = set(metadata["columns"])
            assert documented_columns.issubset(generated_columns)


def test_sql_guardrails_reject_unsafe_sql() -> None:
    with pytest.raises(ValueError):
        validate_read_only_sql("DROP TABLE customers")
    with pytest.raises(ValueError):
        validate_read_only_sql("SELECT * FROM customers; SELECT * FROM orders")
    with pytest.raises(ValueError):
        validate_read_only_sql("SELECT * FROM secret_table")


def test_query_plan_renders_expected_sql() -> None:
    plan = _highest_revenue_plan()
    sql, params = render_sql(plan)

    assert "WITH" in sql
    assert "SUM(parent.order_items_revenue) AS total_revenue" in sql
    assert "JOIN customer_segments" in sql
    assert "GROUP BY parent.customer_segments_segment_name" in sql
    assert "SELECT *\nFROM cte_limit" in sql
    assert params == []


def test_start_query_renders_executable_ctes_without_repeating_flat_sql(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which products have the highest total revenue?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    sql = start.model_visible["sql"]

    assert "cte_sql" not in start.model_visible
    assert "source AS (" in sql
    assert "FROM source AS parent" in sql
    assert "FROM template_join_5\n  LIMIT 100" in sql
    assert "FROM orders\n  JOIN customers" not in sql
    assert sql.count("SELECT") == 8


def test_execute_plan_hides_rows_from_model_visible_contract(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which customer segment had the highest revenue?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [
                {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}
            ],
        }
    )
    tools["db_sort"].run(
        {"plan_id": plan_id, "column_or_alias": "total_revenue", "direction": "desc"}
    )
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert result.succeeded
    assert "Rows returned:" in result.displayed_text
    assert "SELECT" not in result.displayed_text
    assert "Open evidence details" in result.displayed_text
    assert result.user_visible["preview_rows"]
    assert "preview_rows" not in result.model_visible
    assert result.model_visible["raw_rows_visible_to_model"] is False
    assert result.model_visible["row_count"] > 0
    assert len(result.artifacts) == 1
    assert result.artifacts[0].artifact_kind == "query_result"
    assert result.artifacts[0].model_visible["raw_rows_visible_to_model"] is False


def test_database_tools_accept_unambiguous_column_aliases(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which segment had the highest average sales?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]

    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["segment_name"],
            "aggregates": [
                {"function": "avg", "column": "revenue", "alias": "average_sales"},
            ],
        }
    )

    plan = aggregate.model_visible["query_plan"]
    assert plan["group_by"] == ["customer_segments.segment_name"]
    assert plan["aggregates"][0]["column"] == "order_items.revenue"


def test_database_aggregate_accepts_agg_key_and_generates_alias(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which segment had the highest revenue?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]

    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [{"agg": "sum", "column": "order_items.revenue"}],
        }
    )

    plan = aggregate.model_visible["query_plan"]
    assert plan["aggregates"][0]["function"] == "sum"
    assert plan["aggregates"][0]["alias"] == "sum_revenue"
    assert "SELECT" in aggregate.model_visible["sql"]
    assert "SUM(parent.order_items_revenue)" in aggregate.model_visible["sql"]


def test_grouped_query_ignores_raw_selected_measures_and_accepts_uppercase_sort(
    temp_db: Path,
) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which products have the highest quantity sold? List the top 5.",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_select"].run(
        {
            "plan_id": plan_id,
            "columns": ["products.product_name", "order_items.quantity"],
        }
    )

    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [
                {
                    "function": "sum",
                    "column": "order_items.quantity",
                    "alias": "total_quantity_sold",
                }
            ],
        }
    )
    sort = tools["db_sort"].run(
        {"plan_id": plan_id, "column_or_alias": "total_quantity_sold", "direction": "DESC"}
    )
    tools["db_limit"].run({"plan_id": plan_id, "limit": 5})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert aggregate.model_visible["query_plan"]["selected_columns"] == ["products.product_name"]
    assert "parent.products_product_name AS product_name" in sort.model_visible["sql"]
    assert "SUM(parent.quantity) AS total_quantity_sold" in sort.model_visible["sql"]
    assert "ORDER BY parent.total_quantity_sold DESC" in sort.model_visible["sql"]
    assert result.succeeded
    assert result.user_visible["row_count"] == 5
    assert result.user_visible["preview_rows"]
    assert result.user_visible["result_schema"][1]["name"] == "total_quantity_sold"


def test_model_tool_summaries_include_dependencies_and_examples() -> None:
    summaries = {tool.metadata.name: tool.summary(model_context=True) for tool in build_database_tools()}

    aggregate_summary = summaries["db_aggregate"]

    assert "Follow with db_sort" in aggregate_summary["full_description"]
    assert aggregate_summary["requires_successful_tools"] == ["db_start_query"]
    assert aggregate_summary["examples"][0]["group_by"] == ["products.product_name"]


def test_database_run_query_no_longer_requires_explicit_preview_tool(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which segment had the highest revenue?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue"}],
        }
    )

    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert result.user_visible["preview_rows"]
    assert "SELECT" in result.model_visible["sql"]


def test_database_join_tool_extends_refunds_plan_to_products(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which was the last refunded product I sold?",
            "base_table": "refunds",
            "join_template": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]

    join_items = tools["db_join"].run(
        {"plan_id": plan_id, "table": "order_items", "from_table": "orders"}
    )
    join_products = tools["db_join"].run(
        {"plan_id": plan_id, "table": "products", "from_table": "order_items"}
    )
    tools["db_select"].run(
        {
            "plan_id": plan_id,
            "columns": [
                "refunds.refund_date",
                "products.product_name",
                "products.category",
                "refunds.refund_amount",
            ],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "refunds.refund_date", "direction": "desc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 1})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert join_items.succeeded
    assert join_products.succeeded
    assert join_products.model_visible["query_graph"]["nodes"]
    assert "WITH" in join_products.model_visible["sql"]
    assert "JOIN order_items ON parent.orders_order_id = order_items.order_id" in result.model_visible["sql"]
    assert "JOIN products ON parent.order_items_product_id = products.product_id" in result.model_visible["sql"]
    assert "query_graph" in result.model_visible
    assert result.user_visible["row_count"] == 1
    assert result.user_visible["result_schema"][1]["name"] == "product_name"
    assert result.user_visible["preview_rows"][0]["product_name"]


def test_database_join_tool_can_add_refunds_to_sales_plan(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which sold products were refunded?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]

    join_refunds = tools["db_join"].run(
        {"plan_id": plan_id, "table": "refunds", "from_table": "orders"}
    )
    tools["db_select"].run(
        {
            "plan_id": plan_id,
            "columns": ["refunds.refund_date", "products.product_name", "refunds.refund_amount"],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "refunds.refund_date", "direction": "desc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 1})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert join_refunds.succeeded
    assert "JOIN refunds ON refunds.order_id = parent.orders_order_id" in result.model_visible["sql"]
    assert result.user_visible["row_count"] == 1
    assert result.user_visible["result_schema"][1]["name"] == "product_name"


def test_database_query_nodes_record_parentage_and_tool_arguments(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which products have the highest quantity sold?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [{"function": "sum", "column": "order_items.quantity", "alias": "total_quantity"}],
        }
    )

    start_node = start.model_visible["query_node"]
    aggregate_node = aggregate.model_visible["query_node"]

    assert start_node["node_id"].startswith("qn_")
    assert start_node["parent_node_id"] is None
    assert start_node["source_tool"] == "db_start_query"
    assert aggregate_node["parent_node_id"] == start_node["node_id"]
    assert aggregate_node["source_tool"] == "db_aggregate"
    assert aggregate_node["arguments"]["aggregates"][0]["column"] == "order_items.quantity"
    assert "WITH" in aggregate_node["sql"]
    assert aggregate_node["query_graph"]["nodes"]


def test_database_query_nodes_can_be_listed_and_used_for_branching(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which was the last refunded product I sold?",
            "base_table": "refunds",
            "join_template": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    join_items = tools["db_join"].run(
        {"plan_id": plan_id, "table": "order_items", "from_table": "orders"}
    )
    join_products = tools["db_join"].run(
        {"plan_id": plan_id, "table": "products", "from_table": "order_items"}
    )

    listed = tools["db_list_query_nodes"].run({"query": "products"})
    branch = tools["db_use_query_node"].run(
        {
            "node_id": join_products.model_visible["query_node"]["node_id"],
            "question": "Branch and select refunded products",
        }
    )
    branch_plan_id = branch.user_visible["query_plan"]["plan_id"]
    tools["db_select"].run(
        {
            "plan_id": branch_plan_id,
            "columns": ["refunds.refund_date", "products.product_name", "refunds.refund_amount"],
        }
    )
    tools["db_sort"].run({"plan_id": branch_plan_id, "column_or_alias": "refunds.refund_date", "direction": "desc"})
    tools["db_limit"].run({"plan_id": branch_plan_id, "limit": 1})
    result = tools["db_run_query"].run({"plan_id": branch_plan_id})

    assert join_items.succeeded
    assert listed.model_visible["count"] >= 1
    assert any(node["node_id"] == join_products.model_visible["query_node"]["node_id"] for node in listed.model_visible["query_nodes"])
    assert branch_plan_id != plan_id
    assert branch.model_visible["query_node"]["parent_node_id"] == join_products.model_visible["query_node"]["node_id"]
    assert "JOIN order_items ON parent.orders_order_id = order_items.order_id" in result.model_visible["sql"]
    assert "JOIN products ON parent.order_items_product_id = products.product_id" in result.model_visible["sql"]
    assert result.model_visible["query_node"]["plan_id"] == branch_plan_id
    assert result.model_visible["query_node"]["label"] == "Limit"
    assert result.user_visible["preview_rows"][0]["product_name"]


def test_database_tools_support_human_composable_latest_month_workflow(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "What did I sell in the latest month?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    filtered = tools["db_filter"].run(
        {
            "plan_id": plan_id,
            "column": "orders.order_date",
            "operator": ">=",
            "value": "2026-03-21",
        }
    )
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [
                {"function": "sum", "column": "order_items.quantity", "alias": "quantity_sold"},
                {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"},
            ],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "total_revenue", "direction": "desc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 10})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert filtered.model_visible["query_node"]["source_tool"] == "db_filter"
    assert aggregate.model_visible["query_plan"]["filters"][0]["column"] == "orders.order_date"
    assert "WHERE parent.orders_order_date >= ?" in result.model_visible["sql"]
    assert "GROUP BY parent.products_product_name" in result.model_visible["sql"]
    assert result.user_visible["row_count"] <= 10
    assert result.user_visible["result_schema"] == [
        {"name": "product_name", "type": "VARCHAR"},
        {"name": "quantity_sold", "type": "HUGEINT"},
        {"name": "total_revenue", "type": "DOUBLE"},
    ]
    assert result.user_visible["preview_rows"]


def test_database_tools_can_branch_from_filtered_node_to_new_summary(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Build latest month sales analysis.",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    filtered = tools["db_filter"].run(
        {
            "plan_id": plan_id,
            "column": "orders.order_date",
            "operator": ">=",
            "value": "2026-03-21",
        }
    )
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [{"function": "sum", "column": "order_items.quantity", "alias": "quantity_sold"}],
        }
    )

    branch = tools["db_use_query_node"].run(
        {
            "node_id": filtered.model_visible["query_node"]["node_id"],
            "question": "Summarize latest month sales by category instead.",
        }
    )
    branch_plan_id = branch.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": branch_plan_id,
            "group_by": ["products.category"],
            "aggregates": [
                {"function": "sum", "column": "order_items.quantity", "alias": "quantity_sold"},
                {"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"},
            ],
        }
    )
    tools["db_sort"].run({"plan_id": branch_plan_id, "column_or_alias": "quantity_sold", "direction": "desc"})
    branch_result = tools["db_run_query"].run({"plan_id": branch_plan_id})

    assert branch.model_visible["query_node"]["parent_node_id"] == filtered.model_visible["query_node"]["node_id"]
    assert branch.model_visible["query_plan"]["filters"][0]["value"] == "2026-03-21"
    assert branch.model_visible["query_plan"]["aggregates"] == []
    assert "GROUP BY parent.products_category" in branch_result.model_visible["sql"]
    assert "products_product_name AS product_name" not in branch_result.model_visible["sql"]
    assert branch_result.user_visible["preview_rows"]


def test_database_tools_can_count_returns_by_product_name(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Find the product names with the most returns, top 10",
            "base_table": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_join"].run({"plan_id": plan_id, "table": "orders", "from_table": "refunds"})
    tools["db_join"].run({"plan_id": plan_id, "table": "order_items", "from_table": "orders"})
    tools["db_join"].run({"plan_id": plan_id, "table": "products", "from_table": "order_items"})
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [{"function": "count", "column": "refunds.refund_id", "alias": "return_count"}],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "return_count", "direction": "desc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 10})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert aggregate.succeeded
    assert "COUNT(parent.refunds_refund_id) AS return_count" in aggregate.model_visible["sql"]
    assert result.succeeded
    assert result.user_visible["row_count"] <= 10
    assert result.user_visible["result_schema"] == [
        {"name": "product_name", "type": "VARCHAR"},
        {"name": "return_count", "type": "BIGINT"},
    ]
    assert result.user_visible["preview_rows"][0]["return_count"] >= result.user_visible["preview_rows"][-1]["return_count"]


def test_database_tools_support_count_star_count_distinct_and_min_max_on_any_column(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Summarize returns by product",
            "base_table": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_join"].run({"plan_id": plan_id, "table": "orders", "from_table": "refunds"})
    tools["db_join"].run({"plan_id": plan_id, "table": "order_items", "from_table": "orders"})
    tools["db_join"].run({"plan_id": plan_id, "table": "products", "from_table": "order_items"})
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [
                {"function": "count", "column": "*", "alias": "row_count"},
                {"function": "count_distinct", "column": "orders.order_id", "alias": "returned_order_count"},
                {"function": "min", "column": "refunds.refund_date", "alias": "first_refund_date"},
                {"function": "max", "column": "refunds.refund_date", "alias": "latest_refund_date"},
            ],
        }
    )

    assert aggregate.succeeded
    sql = aggregate.model_visible["sql"]
    assert "COUNT(*) AS row_count" in sql
    assert "COUNT(DISTINCT parent.orders_order_id) AS returned_order_count" in sql
    assert "MIN(parent.refunds_refund_date) AS first_refund_date" in sql
    assert "MAX(parent.refunds_refund_date) AS latest_refund_date" in sql


def test_database_distinct_tool_returns_unique_column_list(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "List distinct product categories",
            "base_table": "products",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    distinct = tools["db_distinct"].run({"plan_id": plan_id, "columns": ["products.category"]})
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "category", "direction": "asc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert distinct.model_visible["query_plan"]["distinct"] is True
    assert "SELECT DISTINCT" in result.model_visible["sql"]
    categories = [row["category"] for row in result.user_visible["preview_rows"]]
    assert len(categories) == len(set(categories))
    assert result.model_visible["query_graph"]["nodes"][1]["type"] == "distinct"


def test_database_function_catalog_documents_derivation_examples(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}

    catalog = tools["db_list_functions"].run({})
    described = tools["db_describe_function"].run({"function": "date_trunc"})

    assert catalog.succeeded
    assert "db_derive_column" in catalog.model_visible["usage_note"]
    function_names = {item["name"] for item in catalog.model_visible["functions"]}
    assert {"date_trunc", "subtract", "safe_divide"}.issubset(function_names)
    assert described.model_visible["function"]["name"] == "date_trunc"
    assert described.model_visible["function"]["examples"][0]["alias"] == "order_month"


def test_database_derive_column_supports_sales_per_month(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Revenue by sales month",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    derived = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "orders.order_date"},
            ],
            "alias": "order_month",
        }
    )
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["order_month"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "order_month", "direction": "asc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert derived.succeeded
    assert "DATE_TRUNC('month', parent.orders_order_date) AS order_month" in derived.model_visible["sql"]
    assert derived.model_visible["query_graph"]["nodes"][-2]["type"] == "derive"
    assert "GROUP BY parent.order_month" in aggregate.model_visible["sql"]
    assert result.succeeded
    assert [item["name"] for item in result.user_visible["result_schema"]] == ["order_month", "total_revenue"]
    assert result.user_visible["preview_rows"]


def test_database_failed_derive_does_not_poison_query_plan(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Monthly count of refunds for each product",
            "base_table": "refunds",
            "join_template": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_join"].run({"plan_id": plan_id, "table": "order_items"})
    tools["db_join"].run({"plan_id": plan_id, "table": "products", "from_table": "order_items"})

    with pytest.raises(ValueError, match="Argument part for date_trunc"):
        tools["db_derive_column"].run(
            {
                "plan_id": plan_id,
                "function": "date_trunc",
                "arguments": [
                    {"type": "column", "value": "refunds.refund_date"},
                    {"type": "literal", "value": "month"},
                ],
                "alias": "bad_refund_month",
            }
        )

    recovered = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        }
    )
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name", "refund_month"],
            "aggregates": [{"function": "count", "column": "*", "alias": "refund_count"}],
        }
    )

    assert recovered.succeeded
    assert "bad_refund_month" not in recovered.model_visible["sql"]
    assert "DATE_TRUNC('month', parent.refunds_refund_date) AS refund_month" in recovered.model_visible["sql"]
    assert aggregate.succeeded
    assert "GROUP BY parent.products_product_name, parent.refund_month" in aggregate.model_visible["sql"]


def test_database_supports_weekly_refund_counts_by_product(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Weekly count of refunds for each product",
            "base_table": "refunds",
            "join_template": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_join"].run({"plan_id": plan_id, "table": "order_items"})
    tools["db_join"].run({"plan_id": plan_id, "table": "products", "from_table": "order_items"})
    derived = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "week"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_week",
        }
    )
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name", "refund_week"],
            "aggregates": [{"function": "count", "column": "*", "alias": "refund_count"}],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "refund_week", "direction": "asc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert derived.succeeded
    assert "DATE_TRUNC('week', parent.refunds_refund_date) AS refund_week" in derived.model_visible["sql"]
    assert aggregate.succeeded
    assert result.succeeded
    assert result.user_visible["result_schema"] == [
        {"name": "product_name", "type": "VARCHAR"},
        {"name": "refund_week", "type": "TIMESTAMP"},
        {"name": "refund_count", "type": "BIGINT"},
    ]
    assert result.user_visible["preview_rows"]


def test_database_derive_column_supports_math_and_downstream_aggregation(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Summarize revenue minus unit price by product",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    derived = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "subtract",
            "arguments": [
                {"type": "column", "value": "order_items.revenue"},
                {"type": "column", "value": "order_items.unit_price"},
            ],
            "alias": "revenue_minus_unit_price",
        }
    )
    aggregate = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.product_name"],
            "aggregates": [
                {"function": "sum", "column": "revenue_minus_unit_price", "alias": "total_adjusted_revenue"}
            ],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "total_adjusted_revenue", "direction": "desc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert derived.succeeded
    assert "(parent.order_items_revenue - parent.order_items_unit_price) AS revenue_minus_unit_price" in derived.model_visible["sql"]
    assert "SUM(parent.revenue_minus_unit_price) AS total_adjusted_revenue" in aggregate.model_visible["sql"]
    assert result.succeeded
    assert result.user_visible["preview_rows"]


def test_database_tools_support_multi_stage_aggregation_from_prior_alias(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Which segment had the highest average monthly refunds?",
            "base_table": "refunds",
            "join_template": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        }
    )
    monthly = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name", "refund_month"],
            "aggregates": [{"function": "sum", "column": "refunds.refund_amount", "alias": "monthly_refund_total"}],
        }
    )
    average = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [{"function": "avg", "column": "monthly_refund_total", "alias": "avg_monthly_refunds"}],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "avg_monthly_refunds", "direction": "desc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert monthly.succeeded
    assert average.succeeded
    sql = result.model_visible["sql"]
    assert "cte_aggregate AS" in sql
    assert "cte_aggregate_2 AS" in sql
    assert "AVG(parent.monthly_refund_total) AS avg_monthly_refunds" in sql
    assert result.user_visible["result_schema"] == [
        {"name": "segment_name", "type": "VARCHAR"},
        {"name": "avg_monthly_refunds", "type": "DOUBLE"},
    ]
    assert result.user_visible["preview_rows"]


def test_database_tools_support_joining_a_prior_query_node_for_month_over_month_returns(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Month over month change in refund counts",
            "base_table": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        }
    )
    monthly = tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["refund_month"],
            "aggregates": [{"function": "count_distinct", "column": "refunds.refund_id", "alias": "refund_count"}],
        }
    )
    monthly_node_id = monthly.model_visible["query_node"]["node_id"]
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_add",
            "arguments": [
                {"type": "derived", "value": "refund_month"},
                {"type": "number", "value": -1},
                {"type": "literal", "value": "month"},
            ],
            "alias": "previous_refund_month",
        }
    )
    joined = tools["db_join"].run(
        {
            "plan_id": plan_id,
            "right_node_id": monthly_node_id,
            "join_type": "left",
            "right_prefix": "prev_",
            "conditions": [{"left_column": "previous_refund_month", "operator": "=", "right_column": "refund_month"}],
        }
    )
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "subtract",
            "arguments": [
                {"type": "derived", "value": "refund_count"},
                {"type": "derived", "value": "prev_refund_count"},
            ],
            "alias": "refund_count_delta",
        }
    )
    percent = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "safe_divide",
            "arguments": [
                {"type": "derived", "value": "refund_count_delta"},
                {"type": "derived", "value": "prev_refund_count"},
            ],
            "alias": "refund_count_pct_change",
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "refund_month", "direction": "asc"})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert joined.succeeded
    assert "LEFT JOIN cte_aggregate AS right_parent ON parent.previous_refund_month = right_parent.refund_month" in joined.model_visible["sql"]
    assert "right_parent.refund_count AS prev_refund_count" in joined.model_visible["sql"]
    assert percent.succeeded
    assert "(parent.refund_count_delta / NULLIF(parent.prev_refund_count, 0)) AS refund_count_pct_change" in percent.model_visible["sql"]
    assert result.succeeded
    assert result.user_visible["preview_rows"]


def test_database_derive_column_supports_variadic_add_many(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Create a combined numeric value",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    derived = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "add_many",
            "arguments": [
                {"type": "column", "value": "order_items.revenue"},
                {"type": "column", "value": "order_items.unit_price"},
                {"type": "number", "value": 10},
            ],
            "alias": "combined_numeric_value",
        }
    )

    assert derived.succeeded
    assert "(parent.order_items_revenue + parent.order_items_unit_price + 10) AS combined_numeric_value" in derived.model_visible["sql"]


def test_database_derive_column_supports_post_aggregate_percentage_with_window(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "What is the percentage of total revenue by customer segment?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue", "alias": "segment_revenue"}],
        }
    )
    total = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "sum",
            "arguments": [{"type": "derived", "value": "segment_revenue"}],
            "window": {"partition_by": [], "order_by": []},
            "alias": "total_revenue",
        }
    )
    percentage = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "safe_divide",
            "arguments": [
                {"type": "derived", "value": "segment_revenue"},
                {"type": "derived", "value": "total_revenue"},
            ],
            "alias": "revenue_share",
        }
    )
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert total.succeeded
    assert percentage.succeeded
    sql = result.model_visible["sql"]
    assert "SUM(parent.segment_revenue) OVER () AS total_revenue" in sql
    assert "(parent.segment_revenue / NULLIF(parent.total_revenue, 0)) AS revenue_share" in sql
    assert result.user_visible["result_schema"] == [
        {"name": "segment_name", "type": "VARCHAR"},
        {"name": "segment_revenue", "type": "DOUBLE"},
        {"name": "total_revenue", "type": "DOUBLE"},
        {"name": "revenue_share", "type": "DOUBLE"},
    ]
    assert result.user_visible["preview_rows"]


def test_database_derive_column_supports_percent_of_total_shortcut(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "What is the percentage of total revenue by customer segment?",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["customer_segments.segment_name"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue", "alias": "segment_revenue"}],
        }
    )
    percentage = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "percent_of_total",
            "arguments": [{"type": "column", "value": "cte_aggregate.segment_revenue"}],
            "alias": "revenue_percentage",
        }
    )

    assert percentage.succeeded
    assert "SUM(parent.segment_revenue) OVER ()" in percentage.model_visible["sql"]


def test_database_ordered_window_filter_and_model_safe_preview(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Top revenue product in each category with model-safe preview",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["products.category", "products.product_name"],
            "aggregates": [{"function": "sum", "column": "order_items.revenue", "alias": "total_revenue"}],
        }
    )
    ranked = tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "row_number",
            "arguments": [],
            "window": {
                "partition_by": [{"type": "derived", "value": "category"}],
                "order_by": [{"value": "total_revenue", "direction": "desc"}],
            },
            "alias": "category_revenue_rank",
        }
    )
    filtered = tools["db_filter"].run(
        {
            "plan_id": plan_id,
            "column": "category_revenue_rank",
            "operator": "=",
            "value": 1,
        }
    )
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert ranked.succeeded
    assert filtered.model_visible["query_plan"]["post_aggregate_filters"][0]["column"] == "category_revenue_rank"
    assert "ROW_NUMBER() OVER (PARTITION BY parent.category ORDER BY parent.total_revenue DESC)" in result.model_visible["sql"]
    assert "filter_1 AS" in result.model_visible["sql"]
    assert result.user_visible["preview_rows"]
    assert result.user_visible["model_visible_result_rows"]
    assert result.model_visible["model_visible_result_rows"]
    assert result.model_visible["raw_real_rows_visible_to_model"] is False
    assert result.model_visible["model_visible_result_is_obfuscated"] is True
    assert len(result.model_visible["model_visible_result_rows"]) <= result.model_visible["model_visible_result_row_limit"]
    assert any(policy["obfuscated_result"] for policy in result.model_visible["column_visibility_policies"])


def test_database_model_safe_policy_obfuscates_dates() -> None:
    policy = _result_column_policy({"name": "order_date", "type": "DATE"})

    assert policy["visible_to_model"] is True
    assert policy["model_value_policy"] == "obfuscate"
    assert policy["obfuscated_result"] is True
    assert policy["allowed_model_use"] == "shape_types_ranges_and_rough_trends"
    assert policy["obfuscation_strategy"] == "range_random"


def test_database_model_safe_policy_obfuscates_join_keys_by_default() -> None:
    dictionary = load_data_dictionary()
    customer_id = dictionary["tables"]["customers"]["columns"]["customer_id"]
    assert customer_id["semantic_role"] == "primary_key"

    # The policy helper is intentionally metadata driven so key columns can be
    # obfuscated while preserving equality across related tables.
    policy = _column_model_policy("customer_id", customer_id)

    assert policy["visible_to_model"] is True
    assert policy["model_value_policy"] == "obfuscate"
    assert policy["obfuscation_strategy"] == "distinct_preserving"


def test_database_model_safe_tables_can_remove_hidden_columns(temp_db: Path) -> None:
    dictionary = load_data_dictionary()
    dictionary["tables"]["customers"]["columns"]["signup_date"]["model_visibility"] = {
        "visible_to_model": False,
        "model_value_policy": "placeholder",
    }
    with duckdb.connect(":memory:") as connection:
        escaped_path = str(temp_db).replace("'", "''")
        connection.execute(f"ATTACH '{escaped_path}' AS src (READ_ONLY)")
        _create_model_safe_tables(connection, dictionary)

        customer_columns = {row[0] for row in connection.execute("DESCRIBE customers").fetchall()}
        sample = connection.execute("SELECT customer_id FROM customers LIMIT 1").fetchone()

    assert "signup_date" not in customer_columns
    assert sample is not None


def test_database_model_safe_policy_can_expose_real_column_values(temp_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import examples.database_explorer.db_core.model_safe as model_safe

    dictionary = load_data_dictionary()
    dictionary["tables"]["products"]["columns"]["product_name"]["model_visibility"] = {
        "visible_to_model": True,
        "model_value_policy": "real",
    }
    monkeypatch.setattr(model_safe, "load_data_dictionary", lambda: dictionary)
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Show product names.",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_select"].run({"plan_id": plan_id, "columns": ["products.product_name"]})
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "product_name", "direction": "asc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 3})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    policy = result.model_visible["column_visibility_policies"][0]
    model_names = [row["product_name"] for row in result.model_visible["model_visible_result_rows"]]

    assert policy["model_value_policy"] == "real"
    assert policy["allowed_model_use"] == "factual_values"
    assert result.model_visible["factual_result_columns_visible_to_model"] == ["product_name"]
    assert model_names == [row["product_name"] for row in result.user_visible["preview_rows"][: len(model_names)]]


def test_database_default_limit_uses_user_max_rows_not_preview_rows(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_runtime_config(temp_db.parent, monkeypatch, user_preview_rows=5, user_max_rows=25)
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Show order rows for analysis.",
            "base_table": "orders",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert "LIMIT 25" in start.model_visible["sql"]
    assert result.user_visible["row_count"] == 25
    assert len(result.user_visible["preview_rows"]) == 5


def test_database_global_model_value_policy_override_exposes_real_preview(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_MODEL_VALUE_POLICY", "real")
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Show product names.",
            "base_table": "orders",
            "join_template": "sales",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_select"].run({"plan_id": plan_id, "columns": ["products.product_name"]})
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "product_name", "direction": "asc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 3})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    policies = result.model_visible["column_visibility_policies"]
    model_names = [row["product_name"] for row in result.model_visible["model_visible_result_rows"]]

    assert policies == [
        {
            "column": "product_name",
            "type": "VARCHAR",
            "visible_to_model": True,
            "model_value_policy": "real",
            "obfuscated_result": False,
            "obfuscation_strategy": None,
            "allowed_model_use": "factual_values",
        }
    ]
    assert result.model_visible["model_visible_result_is_obfuscated"] is False
    assert result.model_visible["factual_result_columns_visible_to_model"] == ["product_name"]
    assert model_names == [row["product_name"] for row in result.user_visible["preview_rows"][: len(model_names)]]


def test_database_global_model_value_policy_override_uses_real_aggregate_rows(
    temp_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DB_MODEL_VALUE_POLICY", "real")
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Monthly refund counts and amounts.",
            "base_table": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        }
    )
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["refund_month"],
            "aggregates": [
                {"function": "count", "column": "*", "alias": "refund_count"},
                {"function": "sum", "column": "refunds.refund_amount", "alias": "total_refund_amount"},
            ],
        }
    )
    tools["db_sort"].run({"plan_id": plan_id, "column_or_alias": "refund_month", "direction": "asc"})
    tools["db_limit"].run({"plan_id": plan_id, "limit": 5})
    result = tools["db_run_query"].run({"plan_id": plan_id})

    assert result.model_visible["model_visible_result_is_obfuscated"] is False
    assert result.model_visible["model_preview_source"] == "real_database"
    expected_rows = []
    for row in result.user_visible["preview_rows"]:
        expected_rows.append(
            {
                key: value.isoformat() if hasattr(value, "isoformat") else value
                for key, value in row.items()
            }
        )
    assert result.model_visible["model_visible_result_rows"] == expected_rows


def test_database_describe_node_profiles_current_output_columns(temp_db: Path) -> None:
    tools = {tool.metadata.name: tool for tool in build_database_tools()}
    start = tools["db_start_query"].run(
        {
            "question": "Monthly refund counts.",
            "base_table": "refunds",
        }
    )
    plan_id = start.user_visible["query_plan"]["plan_id"]
    tools["db_derive_column"].run(
        {
            "plan_id": plan_id,
            "function": "date_trunc",
            "arguments": [
                {"type": "literal", "value": "month"},
                {"type": "column", "value": "refunds.refund_date"},
            ],
            "alias": "refund_month",
        }
    )
    tools["db_aggregate"].run(
        {
            "plan_id": plan_id,
            "group_by": ["refund_month"],
            "aggregates": [{"function": "count", "column": "*", "alias": "refund_count"}],
        }
    )
    described = tools["db_describe_node"].run({"plan_id": plan_id})

    assert described.succeeded
    assert described.model_visible_compact["available_columns"]
    assert any(item["column"] == "refund_month" for item in described.user_visible["column_profiles"])
    assert any(item["column"] == "refund_count" for item in described.user_visible["column_profiles"])


def test_generate_tool_is_not_exposed_to_llm_tool_suite() -> None:
    tool_names = {tool.metadata.name for tool in build_database_tools()}
    assert "db_generate" not in tool_names


def test_column_stats_tool_is_disabled_by_default(temp_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DB_ENABLE_COLUMN_STATS", raising=False)

    tool_names = {tool.metadata.name for tool in build_database_tools()}

    assert "db_column_stats" not in tool_names


def test_column_stats_tool_can_be_enabled(temp_db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DB_ENABLE_COLUMN_STATS", "true")
    tools = {tool.metadata.name: tool for tool in build_database_tools()}

    result = tools["db_column_stats"].run(
        {"table": "order_items", "columns": ["quantity", "revenue"]}
    )

    assert result.succeeded
    assert result.metadata["sensitive_summary"] is True
    assert result.user_visible["warning"]
    assert result.user_visible["columns"][0]["column"] == "quantity"
    assert result.user_visible["columns"][0]["count"] == result.user_visible["columns"][0]["count_non_null"]
    assert result.user_visible["columns"][0]["count_distinct"] > 0
    assert result.user_visible["columns"][0]["avg_value"] is not None


def test_result_store_searches_metadata(temp_db: Path) -> None:
    result_store = ResultStore()
    execute_plan(_highest_revenue_plan(), result_store, temp_db)

    results = result_store.search("highest revenue")

    assert len(results) == 1
    assert "revenue" in results[0].generated_sql


def test_cli_demo_query_runs_with_temp_database() -> None:
    path = _test_db_path("cli_demo")
    env = os.environ.copy()
    env["DATABASE_EXPLORER_DB_PATH"] = str(path)
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "examples.database_explorer.cli", "demo-highest-revenue-segment"],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(completed.stdout)
        assert payload["preview_rows"]
        assert "SELECT" in payload["sql"]
    finally:
        _cleanup_test_db(path)


def _highest_revenue_plan() -> QueryPlan:
    return QueryPlan(
        question="Which customer segment had the highest revenue?",
        base_table="orders",
        join_template="sales",
        group_by=["customer_segments.segment_name"],
        aggregates=[
            AggregateStep(function="sum", column="order_items.revenue", alias="total_revenue"),
        ],
        sorts=[SortStep(column_or_alias="total_revenue", direction="desc")],
        limit=5,
    )


def _test_db_path(prefix: str) -> Path:
    data_dir = Path(__file__).resolve().parents[2] / "examples" / "database_explorer" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / f"{prefix}_{uuid.uuid4().hex}.duckdb"


def _cleanup_test_db(path: Path) -> None:
    data_dir = (Path(__file__).resolve().parents[2] / "examples" / "database_explorer" / "data").resolve()
    resolved = path.resolve()
    if data_dir not in resolved.parents:
        raise ValueError(f"Refusing to clean up database outside test data directory: {resolved}")
    for candidate in (resolved, Path(f"{resolved}.wal")):
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass
