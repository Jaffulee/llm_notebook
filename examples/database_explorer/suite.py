from audited_agent.tool_suite import ToolSuite
from examples.database_explorer.tools import build_database_tools


def build_suite() -> ToolSuite:
    return ToolSuite(
        suite_id="database_explorer",
        name="SQL Database Explorer",
        description=(
            "A local SQL audit example using generated synthetic data. The toolset builds "
            "queries through reusable blocks, shows real query results to the user, and gives "
            "the model only metadata plus capped model-visible result rows."
        ),
        tools=build_database_tools(),
        instructions=(
            "Use database tools only. Use only the database tools listed in available_tool_summaries "
            "for the current turn. Do not call think repeatedly; after one short think, call a tool, "
            "respond, or ask clarification. Start with db_schema, db_describe_table, or db_describe_node "
            "when you need to inspect current node outputs. Use fully qualified "
            "column names exactly as shown in schema metadata, such as customer_segments.segment_name "
            "and order_items.revenue; unqualified names may be accepted only when unambiguous. For "
            "sales questions involving products, order items, quantity, revenue, customers, segments, "
            "or regions, start from orders and add relationships with db_join, or use the sales join_template "
            "as a shortcut. Templates are examples and shortcuts, not capability limits. "
            "For questions that cross template boundaries, use db_join repeatedly to add validated "
            "related tables instead of giving up; for example, refunded product questions can start "
            "from refunds, then db_join orders, then db_join order_items from orders, then db_join "
            "products from order_items. Query-plan tools can branch from an earlier transform node by "
            "passing input_node_id, so aggregate -> join -> aggregate -> join workflows are supported "
            "when the needed columns remain available. For self-joins or comparisons against a prior "
            "aggregate, use db_join with right_node_id to join the current branch to an earlier saved "
            "query node with a prefix such as prev_. Build query plans with db_start_query, then db_join, "
            "db_select, db_distinct, db_filter, db_derive_column, db_aggregate, "
            "db_sort, and db_limit as needed. "
            "Use db_list_functions or db_describe_function when you need date buckets, math, strings, "
            "or reusable calculated fields. For sales by month, derive order_month with date_trunc "
            "before aggregating. For revenue minus cost or ratios, derive a math column before "
            "aggregating. You may call db_aggregate multiple times; each call becomes a new CTE "
            "stage, so monthly totals can be aggregated again into average monthly totals. "
            "For percent-of-total questions, aggregate first, then call db_derive_column with "
            "function='percent_of_total' on the aggregate alias, such as segment_revenue. "
            "Aggregate questions can go directly from db_start_query to db_aggregate "
            "when no derived columns or prior aggregate aliases are needed. For row counts, use db_aggregate with "
            "function='count' and column='*'. For unique counts, use function='count_distinct'. "
            "Query-plan tools include generated SQL previews in their outputs, so use "
            "that SQL context to decide whether to continue or run db_run_query. Explicit db_preview_sql "
            "is optional when the latest query-plan output already contains SQL. db_run_query may include "
            "model_visible_result_rows, but those rows may be obfuscated. Never report fake model-visible "
            "names, dates, or values to the user as factual results. Use obfuscated model-visible rows "
            "only to validate query shape, result schema, row counts, ordering logic, and whether requested "
            "columns are present. Real analysis of actual values is allowed only for result columns whose "
            "column_visibility_policies entry has model_value_policy='real'; otherwise, point the user to "
            "the real evidence table they can inspect. If the user asks to inspect more returned rows, "
            "use db_show_result_rows on the saved result artifact."
        ),
        visibility_note=(
            "The user can inspect query results and execution evidence. The model sees schema, "
            "query plans, generated SQL, row counts, result schema, and capped model-visible result rows, "
            "but not raw real result rows."
        ),
        example_prompts=[
            "Which customer segment had the highest revenue last quarter?",
            "Show the generated SQL for revenue by region.",
            "Which product categories had the most revenue?",
        ],
    )
