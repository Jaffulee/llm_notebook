from typing import Any

import duckdb

from audited_agent.artifacts import ArtifactRecord
from audited_agent.tools.base import Tool, ToolMetadata
from audited_agent.visibility import ToolResult
from examples.database_explorer.db_core.config import (
    column_stats_enabled,
    db_path,
    join_templates_enabled,
    max_query_limit,
    query_node_ttl_hours,
    user_max_display_rows,
)
from examples.database_explorer.db_core.data_dictionary import (
    schema_summary,
    table_metadata,
)
from examples.database_explorer.db_core.execution import execute_plan, truncate_row
from examples.database_explorer.db_core.function_catalog import describe_function, list_functions
from examples.database_explorer.db_core.generator import ensure_demo_db, generate_demo_db
from examples.database_explorer.db_core.query_plan import (
    AggregateStep,
    AggregateStage,
    DerivedColumnStep,
    FilterStep,
    FunctionArgument,
    JoinStep,
    JoinQueryCondition,
    JoinQueryStep,
    QueryPlan,
    QueryPlanStore,
    QueryTransformNode,
    SortStep,
    WindowOrderStep,
    WindowPartitionRef,
    WindowSpec,
    available_node_columns,
    append_transform_node,
    allowed_tables_for_plan,
    available_join_targets,
    compact_transform_summary,
    resolve_column_ref,
    resolve_existing_ref,
    split_column_ref,
)
from examples.database_explorer.db_core.query_graph import query_graph
from examples.database_explorer.db_core.node_store import QueryNodeStore
from examples.database_explorer.db_core.result_store import ResultStore, artifact_to_metadata
from examples.database_explorer.db_core.sql_render import render_sql


def _tool_result(
    displayed_text: str,
    user_visible: dict[str, Any],
    model_visible: dict[str, Any],
    model_visible_compact: dict[str, Any] | None = None,
    raw_output: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    visibility_note: str | None = None,
) -> ToolResult:
    visibility_note = visibility_note or (
        "The model can see database metadata, query plans, SQL text, row counts, result schema, "
        "and capped model-visible result rows when query execution provides them."
    )
    if model_visible_compact is None and isinstance(model_visible, dict) and "query_plan" in model_visible:
        model_visible_compact = _compact_plan_payload(model_visible)
    return ToolResult(
        displayed_text=displayed_text,
        user_visible=user_visible,
        model_visible={
            **model_visible,
            "visibility_note": visibility_note,
        },
        model_visible_compact={
            **(model_visible_compact or model_visible),
            "visibility_note": visibility_note,
        },
        raw_output=raw_output or user_visible,
        metadata={
            "visibility_model": "query_metadata_to_model_results_to_user",
            "tests_passed": True,
            "side_effects": False,
            "intermediate": False,
            **(metadata or {}),
        },
    )


def _schema_display(payload: dict[str, Any]) -> str:
    return f"Database schema loaded from {db_path().name}: {len(payload['tables'])} tables."


def _table_display(payload: dict[str, Any]) -> str:
    return f"Table {payload['table']}: {payload['description']}"


def _plan_payload(plan: Any) -> dict[str, Any]:
    active_node_id = getattr(plan, "active_node_id", None)
    payload = {
        "query_plan": plan.model_dump(mode="json"),
        "active_node_id": active_node_id,
        "available_columns": available_node_columns(plan, active_node_id),
    }
    try:
        sql, params = render_sql(plan)
    except Exception as exc:
        payload["sql_preview_error"] = str(exc)
    else:
        payload["sql"] = sql
        payload["params"] = params
        payload["query_graph"] = query_graph(plan)
    return payload


def _compact_plan_payload(payload: dict[str, Any]) -> dict[str, Any]:
    query_plan = payload.get("query_plan", {})
    latest_node = None
    if isinstance(query_plan, dict):
        nodes = query_plan.get("nodes")
        if isinstance(nodes, list) and nodes:
            latest_node = compact_transform_summary(QueryTransformNode.model_validate(nodes[-1]))
    compact = {
        "query_plan": {
            "plan_id": query_plan.get("plan_id"),
            "question": query_plan.get("question"),
            "base_table": query_plan.get("base_table"),
            "join_template": query_plan.get("join_template"),
            "active_node_id": query_plan.get("active_node_id"),
            "node_count": len(query_plan.get("nodes", [])) if isinstance(query_plan, dict) else None,
        },
        "active_node_id": payload.get("active_node_id"),
        "available_columns": payload.get("available_columns", []),
    }
    if latest_node:
        compact["latest_transform"] = latest_node
    if "query_node_compact" in payload and isinstance(payload["query_node_compact"], dict):
        compact["query_node"] = payload["query_node_compact"]
    elif "query_node" in payload and isinstance(payload["query_node"], dict):
        compact["query_node"] = {
            key: payload["query_node"].get(key)
            for key in ("node_id", "plan_id", "parent_node_id", "label", "source_tool", "created_at", "persistence")
        }
    if "available_join_targets" in payload:
        compact["available_join_targets"] = payload["available_join_targets"]
    if "join_note" in payload:
        compact["join_note"] = payload["join_note"]
    if "right_transform_node_id" in payload:
        compact["right_transform_node_id"] = payload["right_transform_node_id"]
    if "right_node" in payload and isinstance(payload["right_node"], dict):
        compact["right_node"] = {
            key: payload["right_node"].get(key)
            for key in ("node_id", "plan_id", "parent_node_id", "label", "source_tool", "created_at", "persistence")
        }
    return compact


def _result_visibility_note(model_visible: dict[str, Any]) -> str:
    if model_visible.get("model_visible_result_rows") and not model_visible.get("model_visible_result_is_obfuscated", True):
        return (
            "The model can see database metadata, query plans, SQL text, row counts, result schema, "
            "and capped model-visible result rows. In this run the model-visible rows contain real values "
            "within the configured row and cell budget."
        )
    return (
        "The model can see database metadata, query plans, SQL text, row counts, result schema, "
        "and capped model-visible result rows. In this run the model-visible rows are obfuscated or placeholders "
        "and should be used only to validate query shape, schema, ordering logic, and row-count behavior."
    )


def _normalise_columns(
    columns: list[Any], operation: str, plan: Any, input_node_id: str | None = None
) -> list[str]:
    return [_normalise_column_ref(str(column), operation, plan, input_node_id=input_node_id) for column in columns]


def _derived_aliases(plan: Any) -> set[str]:
    return {
        item.alias
        for item in [
            *getattr(plan, "derived_columns", []),
            *getattr(plan, "post_aggregate_derived_columns", []),
        ]
    }


def _aggregate_output_aliases(plan: Any) -> set[str]:
    aliases: set[str] = set()
    stages = getattr(plan, "aggregate_stages", []) or []
    if not stages and getattr(plan, "aggregates", []):
        stages = [AggregateStage(group_by=plan.group_by, aggregates=plan.aggregates)]
    for stage in stages:
        for column in stage.group_by:
            aliases.add(column)
            aliases.add(column.rsplit(".", maxsplit=1)[-1])
        for aggregate in stage.aggregates:
            aliases.add(aggregate.alias)
    return aliases


def _normalise_column_ref(
    column: str,
    operation: str,
    plan: Any,
    allowed_tables: set[str] | None = None,
    input_node_id: str | None = None,
) -> str:
    if column in _derived_aliases(plan) or column in _aggregate_output_aliases(plan):
        return column
    del allowed_tables
    return resolve_column_ref(column, operation, plan, input_node_id)


def _resolve_existing_column(column: str, allowed_tables: set[str]) -> str:
    del allowed_tables
    raise ValueError("Use resolve_existing_ref with the current query plan state.")


def _schema_compact(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "tables": [
            {
                "name": table["name"],
                "row_count": table["row_count"],
                "columns": [
                    {
                        "ref": f"{table['name']}.{column['name']}",
                        "type": column["type"],
                        "role": column["semantic_role"],
                        "description": column["description"],
                    }
                    for column in table["columns"]
                ],
            }
            for table in payload["tables"]
        ],
        "join_templates": [
            {
                "name": name,
                "description": template["description"],
                "from": template["from"],
                "allowed_tables": template["allowed_tables"],
            }
            for name, template in payload.get("join_templates", {}).items()
        ],
        "context_note": (
            "Compact schema projection. Call db_schema or db_describe_table again if full "
            "column descriptions or operation metadata are needed."
        ),
    }


def _table_compact(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "table": payload["table"],
        "description": payload["description"],
        "columns": [
            {
                "ref": f"{payload['table']}.{column}",
                "type": metadata["type"],
                "role": metadata["semantic_role"],
                "description": metadata["description"],
            }
            for column, metadata in payload["columns"].items()
        ],
    }


def _node_profile_payload(plan: QueryPlan, input_node_id: str | None) -> dict[str, Any]:
    target_plan = plan.model_copy(deep=True)
    target_plan.active_node_id = input_node_id or plan.active_node_id
    sql, params = render_sql(target_plan)
    path = ensure_demo_db()
    with duckdb.connect(str(path), read_only=True) as connection:
        cursor = connection.execute(sql, params)
        column_names = [item[0] for item in cursor.description or []]
        schema = [{"name": item[0], "type": str(item[1])} for item in cursor.description or []]
        rows = [dict(zip(column_names, row, strict=False)) for row in cursor.fetchall()]
    available = available_node_columns(plan, target_plan.active_node_id)
    by_output_name: dict[str, list[dict[str, Any]]] = {}
    for item in available:
        by_output_name.setdefault(str(item["output_name"]), []).append(item)
        by_output_name.setdefault(str(item["ref"]), []).append(item)
    profiles = []
    for column in schema:
        name = column["name"]
        values = [row.get(name) for row in rows]
        non_null = [value for value in values if value is not None]
        distinct = {
            value.isoformat() if hasattr(value, "isoformat") else repr(value)
            for value in values
        }
        minimum = None
        maximum = None
        average = None
        if non_null:
            try:
                minimum = min(non_null)
                maximum = max(non_null)
            except TypeError:
                minimum = None
                maximum = None
            numeric_values = [value for value in non_null if isinstance(value, (int, float)) and not isinstance(value, bool)]
            if len(numeric_values) == len(non_null):
                average = sum(numeric_values) / len(numeric_values)
        logical_matches = by_output_name.get(name, [])
        profiles.append(
            {
                "column": name,
                "type": column["type"],
                "logical_refs": [item["ref"] for item in logical_matches],
                "count": len(values),
                "count_null": len(values) - len(non_null),
                "count_distinct": len(distinct),
                "min": minimum.isoformat() if hasattr(minimum, "isoformat") else minimum,
                "max": maximum.isoformat() if hasattr(maximum, "isoformat") else maximum,
                "avg": average,
            }
        )
    return {
        "plan_id": plan.plan_id,
        "input_node_id": target_plan.active_node_id,
        "sql": sql,
        "row_count": len(rows),
        "result_schema": schema,
        "available_columns": available,
        "column_profiles": profiles,
    }


def _aggregate_alias(function: str, column: str) -> str:
    if column == "*":
        return f"{function}_rows"
    return f"{function}_{column.rsplit('.', maxsplit=1)[-1]}"


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _normalise_aggregate_item(
    item: dict[str, Any], plan: Any, allowed_tables: set[str], input_node_id: str | None = None
) -> AggregateStep:
    function = item.get("function", item.get("agg"))
    if not function:
        raise ValueError(
            "Aggregate item must include 'function' such as sum, avg, min, max, count, or count_distinct."
        )
    normalized_function = str(function).lower()
    raw_column = str(item.get("column", "*"))
    if raw_column == "*":
        if normalized_function != "count":
            raise ValueError("Only count can use column='*'.")
        column = "*"
    elif raw_column in _derived_aliases(plan) or raw_column in _aggregate_output_aliases(plan):
        column = raw_column
    else:
        try:
            column = resolve_existing_ref(raw_column, plan, input_node_id)
        except ValueError:
            if "." not in raw_column and raw_column.replace("_", "").isalnum() and raw_column[0].isalpha():
                column = raw_column
            else:
                raise
    alias = item.get("alias") or _aggregate_alias(str(function), column)
    return AggregateStep(function=normalized_function, column=column, alias=alias)


def _normalise_function_argument(item: dict[str, Any], plan: Any, input_node_id: str | None = None) -> FunctionArgument:
    arg_type = str(item.get("type", "")).lower()
    aggregate_aliases = _aggregate_output_aliases(plan)
    if arg_type == "column":
        raw_value = str(item.get("value", ""))
        if raw_value.startswith("cte_") and "." in raw_value:
            raw_value = raw_value.rsplit(".", maxsplit=1)[-1]
        if raw_value in aggregate_aliases:
            value = raw_value
        else:
            value = resolve_existing_ref(raw_value, plan, input_node_id)
    elif arg_type == "derived":
        value = str(item.get("value", ""))
        if value.startswith("cte_") and "." in value:
            value = value.rsplit(".", maxsplit=1)[-1]
        if value not in _derived_aliases(plan) and value not in aggregate_aliases:
            value = resolve_existing_ref(value, plan, input_node_id)
    elif arg_type == "number":
        raw_value = item.get("value")
        if isinstance(raw_value, str):
            value = float(raw_value) if "." in raw_value else int(raw_value)
        else:
            value = raw_value
        if not isinstance(value, int | float):
            raise ValueError("Function arguments with type number must use a numeric value.")
    elif arg_type == "literal":
        value = str(item.get("value", ""))
    else:
        raise ValueError("Function arguments must use type column, derived, literal, or number.")
    return FunctionArgument(type=arg_type, value=value)


def _normalise_window_ref(item: Any, plan: Any, input_node_id: str | None = None) -> WindowPartitionRef:
    if isinstance(item, dict):
        arg_type = str(item.get("type", "column")).lower()
        raw_value = item.get("value", "")
    else:
        arg_type = "column"
        raw_value = item
    argument = _normalise_function_argument({"type": arg_type, "value": raw_value}, plan, input_node_id)
    return WindowPartitionRef(type=argument.type, value=argument.value)


def _normalise_window_order(item: Any, plan: Any, input_node_id: str | None = None) -> WindowOrderStep:
    if isinstance(item, dict):
        raw_value = str(item.get("value", item.get("column", "")))
        direction = str(item.get("direction", "asc")).lower()
    else:
        raw_value = str(item)
        direction = "asc"
    if direction not in {"asc", "desc"}:
        raise ValueError("Window order direction must be 'asc' or 'desc'.")
    ref = _normalise_function_argument({"type": "column", "value": raw_value}, plan, input_node_id)
    return WindowOrderStep(value=str(ref.value), direction=direction)


def _normalise_window_spec(raw_window: Any, plan: Any, input_node_id: str | None = None) -> WindowSpec | None:
    if not raw_window:
        return None
    if not isinstance(raw_window, dict):
        raise ValueError("window must be an object with partition_by, order_by, and optional frame.")
    return WindowSpec(
        partition_by=[
            _normalise_window_ref(item, plan, input_node_id)
            for item in raw_window.get("partition_by", [])
        ],
        order_by=[
            _normalise_window_order(item, plan, input_node_id)
            for item in raw_window.get("order_by", [])
        ],
        frame=raw_window.get("frame"),
    )


def _should_derive_after_aggregate(arguments: list[FunctionArgument], plan: Any) -> bool:
    aggregate_aliases = _aggregate_output_aliases(plan)
    if not aggregate_aliases:
        return False
    return any(argument.type in {"column", "derived"} and str(argument.value) in aggregate_aliases for argument in arguments)


def _window_depends_on_aggregate(window: WindowSpec | None, plan: Any) -> bool:
    if window is None:
        return False
    aggregate_aliases = _aggregate_output_aliases(plan)
    if not aggregate_aliases:
        return False
    refs = [str(item.value) for item in window.partition_by]
    refs.extend(item.value for item in window.order_by)
    return any(ref in aggregate_aliases for ref in refs)


def _should_filter_after_aggregate(column: str, plan: Any) -> bool:
    return column in _aggregate_output_aliases(plan) or column in {
        item.alias for item in getattr(plan, "post_aggregate_derived_columns", [])
    }


class DatabaseTool(Tool):
    def __init__(
        self,
        plan_store: QueryPlanStore,
        result_store: ResultStore,
        node_store: QueryNodeStore,
    ) -> None:
        self.plan_store = plan_store
        self.result_store = result_store
        self.node_store = node_store

    def _plan_payload_with_node(
        self,
        plan: Any,
        label: str,
        arguments: dict[str, Any],
        *,
        parent_node_id: str | None = None,
    ) -> dict[str, Any]:
        payload = _plan_payload(plan)
        if not {"sql", "query_graph"}.issubset(payload):
            return payload
        parent = self.node_store.latest_for_plan(plan.plan_id) if parent_node_id is None else None
        node = self.node_store.add(
            label=label,
            source_tool=self.metadata.name,
            arguments=arguments,
            query_plan=payload["query_plan"],
            sql=payload["sql"],
            cte_sql=payload["sql"],
            query_graph=payload["query_graph"],
            parent_node_id=parent_node_id or (parent.node_id if parent else None),
        )
        payload["query_node"] = node.model_summary()
        payload["query_node_compact"] = node.compact_summary()
        return payload


class DbGenerateTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_generate",
        group="database",
        short_description="Regenerates the local synthetic DuckDB database.",
        full_description="Creates the local generated database file from committed generator metadata.",
        args_schema={"type": "object", "properties": {}, "required": []},
        return_schema={"type": "object", "properties": {"db_path": {"type": "string"}}},
        visibility_model="metadata_to_model",
        read_only=False,
        exposed_to_model=False,
        exposed_to_ui=False,
        exposed_to_cli=True,
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        del arguments
        path = generate_demo_db()
        payload = {"db_path": str(path), "message": "Generated local demo database."}
        return _tool_result(f"Generated database: {path}", payload, payload, metadata={"side_effects": True})


class DbSchemaTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_schema",
        group="database",
        short_description="Returns model-safe schema, row counts, and data dictionary summaries.",
        full_description="Returns table names, columns, descriptions, row counts, and join templates without raw rows.",
        args_schema={"type": "object", "properties": {}, "required": []},
        return_schema={"type": "object", "properties": {"tables": {"type": "array"}}},
        visibility_model="schema_only_to_model",
        ui_renderer_hint="schema_table",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        del arguments
        path = ensure_demo_db()
        payload = schema_summary(path)
        return _tool_result(
            _schema_display(payload),
            payload,
            payload,
            model_visible_compact=_schema_compact(payload),
            metadata={"args": {}},
        )


class DbDescribeTableTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_describe_table",
        group="database",
        short_description="Returns detailed data dictionary metadata for one table.",
        full_description="Describes columns, sensitivity labels, semantic roles, and allowed operations for a table.",
        args_schema={
            "type": "object",
            "properties": {"table": {"type": "string", "description": "Table name to describe."}},
            "required": ["table"],
        },
        return_schema={"type": "object", "properties": {"table": {"type": "string"}}},
        visibility_model="schema_only_to_model",
        ui_renderer_hint="schema_table",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        table = str(arguments.get("table", "")).strip()
        metadata = table_metadata(table)
        payload = {"table": table, **metadata}
        return _tool_result(
            _table_display(payload),
            payload,
            payload,
            model_visible_compact=_table_compact(payload),
            metadata={"args": arguments},
        )


class DbDescribeNodeTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_describe_node",
        group="database",
        short_description="Describes the columns available from a query node and profiles the current node output.",
        full_description=(
            "Use this after db_start_query or any transform when you need to know which logical columns "
            "are available from the selected node. The result includes one row per output column with type, "
            "logical refs, count, null count, distinct count, min, max, and average where valid."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to inspect instead of the latest active node.",
                },
            },
            "required": ["plan_id"],
        },
        return_schema={"type": "object", "properties": {"column_profiles": {"type": "array"}}},
        visibility_model="node_profile_to_model",
        requires_successful_tools=["db_start_query"],
        examples=[{"plan_id": "qp_example"}, {"plan_id": "qp_example", "input_node_id": "qnstep_example"}],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")).strip())
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        payload = _node_profile_payload(plan, input_node_id)
        compact = {
            "plan_id": payload["plan_id"],
            "input_node_id": payload["input_node_id"],
            "row_count": payload["row_count"],
            "available_columns": payload["available_columns"],
            "column_profiles": payload["column_profiles"],
        }
        return _tool_result(
            f"Described node {payload['input_node_id']} for {plan.plan_id}.",
            payload,
            payload,
            model_visible_compact=compact,
            metadata={"args": arguments},
        )


class DbColumnStatsTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_column_stats",
        group="database",
        short_description="Optional sensitive tool: profiles columns with min, max, avg, counts, distincts, and nulls.",
        full_description=(
            "Returns aggregate column distribution summaries. This can reveal actual data values "
            "and is only registered when DB_ENABLE_COLUMN_STATS is enabled by the developer."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "table": {"type": "string", "description": "Table to profile."},
                "columns": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional column names or table.column refs. If omitted, all documented columns are profiled.",
                },
            },
            "required": ["table"],
        },
        return_schema={"type": "object", "properties": {"columns": {"type": "array"}}},
        visibility_model="aggregate_column_statistics_to_model",
        examples=[{"table": "order_items", "columns": ["quantity", "revenue"]}],
        requires_any_successful_tool=["db_schema", "db_describe_table"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        table = str(arguments.get("table", "")).strip()
        metadata = table_metadata(table)
        requested_columns = arguments.get("columns") or list(metadata["columns"])
        columns = [
            self._column_name(str(column), table)
            for column in requested_columns
        ]
        unknown = [column for column in columns if column not in metadata["columns"]]
        if unknown:
            raise ValueError(f"Unknown column(s) for {table}: {', '.join(unknown)}")

        path = ensure_demo_db()
        stats: list[dict[str, Any]] = []
        with duckdb.connect(str(path), read_only=True) as connection:
            for column in columns:
                column_info = metadata["columns"][column]
                stats.append(
                    {
                        "table": table,
                        "column": column,
                        "type": column_info["type"],
                        "description": column_info["description"],
                        "semantic_role": column_info["semantic_role"],
                        **self._stats_for_column(connection, table, column, column_info["type"]),
                    }
                )

        payload = {
            "table": table,
            "warning": "Column statistics reveal aggregate data distribution values.",
            "columns": stats,
        }
        return _tool_result(
            f"Profiled {len(stats)} column(s) from {table}.",
            payload,
            payload,
            metadata={"args": arguments, "sensitive_summary": True},
        )

    def _column_name(self, column: str, table: str) -> str:
        if "." not in column:
            return column
        column_table, column_name = split_column_ref(column)
        if column_table != table:
            raise ValueError(f"Column {column} is not in table {table}.")
        return column_name

    def _stats_for_column(
        self, connection: duckdb.DuckDBPyConnection, table: str, column: str, column_type: str
    ) -> dict[str, Any]:
        quoted_table = _quote_identifier(table)
        quoted_column = _quote_identifier(column)
        avg_expression = (
            f"AVG({quoted_column}) AS avg_value,"
            if column_type.upper() in {"INTEGER", "REAL", "DOUBLE", "FLOAT", "DECIMAL", "BIGINT"}
            else "NULL AS avg_value,"
        )
        sql = f"""
            SELECT
              COUNT(*) AS row_count,
              COUNT({quoted_column}) AS count_non_null,
              COUNT(*) - COUNT({quoted_column}) AS count_null,
              COUNT(DISTINCT {quoted_column}) AS count_distinct,
              MIN({quoted_column}) AS min_value,
              MAX({quoted_column}) AS max_value,
              {avg_expression}
              NULL AS _unused
            FROM {quoted_table}
        """
        row = connection.execute(sql).fetchone()
        names = [
            "row_count",
            "count_non_null",
            "count_null",
            "count_distinct",
            "min_value",
            "max_value",
            "avg_value",
            "_unused",
        ]
        payload = dict(zip(names, row, strict=False))
        payload.pop("_unused", None)
        payload["count"] = payload["count_non_null"]
        return payload


class DbListFunctionsTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_list_functions",
        group="database",
        short_description="Lists SQL functions available for deriving new columns.",
        full_description=(
            "Use this before db_derive_column when you need to transform, calculate, or bucket "
            "columns. The catalogue includes date, math, and string functions with argument "
            "shapes and examples. Derived columns become normal plan columns for later select, "
            "filter, aggregate, sort, and execution steps."
        ),
        args_schema={"type": "object", "properties": {}, "required": []},
        return_schema={"type": "object", "properties": {"functions": {"type": "array"}}},
        visibility_model="function_catalog_to_model",
        examples=[{}],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        del arguments
        functions = list_functions()
        payload = {
            "functions": functions,
            "usage_note": (
                "Call db_derive_column with function, structured arguments, and alias. "
                "Example: date_trunc literal month + orders.order_date AS order_month, "
                "then group by order_month."
            ),
        }
        return _tool_result(
            f"Loaded {len(functions)} derivation function(s).",
            payload,
            payload,
            metadata={"args": {}},
        )


class DbDescribeFunctionTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_describe_function",
        group="database",
        short_description="Describes one derivation function and its arguments.",
        full_description=(
            "Use this when a function's required argument order or allowed literal values are unclear."
        ),
        args_schema={
            "type": "object",
            "properties": {"function": {"type": "string", "description": "Function name to describe."}},
            "required": ["function"],
        },
        return_schema={"type": "object", "properties": {"function": {"type": "object"}}},
        visibility_model="function_catalog_to_model",
        examples=[{"function": "date_trunc"}, {"function": "subtract"}],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        function_name = str(arguments.get("function", "")).strip()
        payload = {"function": describe_function(function_name)}
        return _tool_result(
            f"Loaded function documentation for {payload['function']['name']}.",
            payload,
            payload,
            metadata={"args": arguments},
        )


class DbStartQueryTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_start_query",
        group="database",
        short_description="Step 1: creates a query plan for a base table or approved join template.",
        full_description=(
            "Start every new database analysis with this tool after schema context is available. "
            "Use base_table='orders' and join_template='sales' for sales, revenue, quantity, "
            "product, customer segment, or region questions. The returned plan_id is required "
            "by downstream tools such as db_aggregate, db_sort, db_limit, and db_run_query."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "base_table": {
                    "type": "string",
                    "enum": [
                        "orders",
                        "order_items",
                        "products",
                        "customers",
                        "customer_segments",
                        "regions",
                        "refunds",
                    ],
                    "description": (
                        "Base table. For sales questions that need products, order items, "
                        "quantity, revenue, customers, segments, or regions, use orders "
                        "with join_template sales."
                    ),
                },
                "join_template": {
                    "type": "string",
                    "enum": ["sales", "refunds"],
                    "description": (
                        "Optional shortcut/example join template. You can also omit this and add "
                        "tables with db_join one relationship at a time."
                    ),
                },
            },
            "required": ["question", "base_table"],
        },
        return_schema={"type": "object", "properties": {"plan_id": {"type": "string"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {
                "question": "Which products have the highest quantity sold?",
                "base_table": "orders",
                "join_template": "sales",
            },
            {
                "question": "Which segments had the highest revenue?",
                "base_table": "orders",
                "join_template": "sales",
            },
        ],
        requires_any_successful_tool=["db_schema", "db_describe_table"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        join_template = arguments.get("join_template")
        if join_template and not join_templates_enabled():
            join_template = None
        plan = self.plan_store.create(
            question=str(arguments.get("question", "")).strip(),
            base_table=str(arguments.get("base_table", "")).strip(),
            join_template=join_template,
        )
        payload = self._plan_payload_with_node(plan, "Start query", arguments)
        return _tool_result(f"Started query plan {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbDeriveColumnTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_derive_column",
        group="database",
        short_description="Derives a new column by applying a documented SQL function.",
        full_description=(
            "Use after db_start_query and any required db_join steps to create reusable calculated "
            "columns. The call shape is always: plan_id, function, arguments array, alias. "
            "Each item in arguments must be an object with type and value. For monthly bucketing, "
            "use date_trunc with arguments [{type:'literal', value:'month'}, {type:'column', value:'refunds.refund_date'}]. "
            "The new alias can be used by db_select, db_filter, db_aggregate group_by, "
            "db_aggregate aggregate columns, db_sort, and db_run_query. For sales per month, derive "
            "order_month with date_trunc('month', orders.order_date), then aggregate revenue grouped "
            "by order_month. For revenue minus cost, use subtract(revenue, cost) when both columns "
            "are available. After db_aggregate, this tool can also derive from aggregate aliases; "
            "for percent-of-total, use percent_of_total on the aggregate alias. If the function order "
            "is unclear, call db_describe_function with the exact function name."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "function": {
                    "type": "string",
                    "description": "Function from db_list_functions, e.g. date_trunc, subtract, safe_divide.",
                },
                "arguments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {
                                "type": "string",
                                "description": "column, derived, literal, or number.",
                            },
                            "value": {
                                "description": "Column ref, previous derived alias, string literal, or number.",
                            },
                        },
                        "required": ["type", "value"],
                    },
                },
                "alias": {
                    "type": "string",
                    "description": "Safe output column name, e.g. order_month or revenue_minus_cost.",
                },
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
                "window": {
                    "type": "object",
                    "description": "Optional SQL window specification for aggregate/window functions.",
                    "properties": {
                        "partition_by": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"type": {"type": "string"}, "value": {}},
                            },
                        },
                        "order_by": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "value": {"type": "string"},
                                    "direction": {"type": "string"},
                                },
                            },
                        },
                        "frame": {"type": "string"},
                    },
                },
            },
            "required": ["plan_id", "function", "arguments", "alias"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {
                "plan_id": "qp_example",
                "function": "date_trunc",
                "arguments": [
                    {"type": "literal", "value": "month"},
                    {"type": "column", "value": "orders.order_date"},
                ],
                "alias": "order_month",
            },
            {
                "plan_id": "qp_example",
                "function": "subtract",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.unit_price"},
                ],
                "alias": "revenue_minus_unit_price",
            },
            {
                "plan_id": "qp_example",
                "function": "safe_divide",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.quantity"},
                ],
                "alias": "revenue_per_unit",
            },
            {
                "plan_id": "qp_example",
                "function": "percent_of_total",
                "arguments": [{"type": "derived", "value": "segment_revenue"}],
                "alias": "revenue_percentage",
            },
            {
                "plan_id": "qp_example",
                "function": "date_add",
                "arguments": [
                    {"type": "derived", "value": "refund_month"},
                    {"type": "number", "value": -1},
                    {"type": "literal", "value": "month"},
                ],
                "alias": "previous_refund_month",
            },
            {
                "plan_id": "qp_example",
                "function": "sum",
                "arguments": [{"type": "derived", "value": "segment_revenue"}],
                "window": {"partition_by": [], "order_by": []},
                "alias": "total_revenue",
            },
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        derived = DerivedColumnStep(
            function=str(arguments.get("function", "")).strip(),
            arguments=[
                _normalise_function_argument(item, plan, input_node_id)
                for item in arguments.get("arguments", [])
            ],
            alias=str(arguments.get("alias", "")).strip(),
            window=_normalise_window_spec(arguments.get("window"), plan, input_node_id),
        )
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="derive",
                input_node_id=input_node_id,
                derived=derived,
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, f"Derive {derived.alias}", arguments)
        return _tool_result(
            f"Derived column {derived.alias} for {plan.plan_id}.",
            payload,
            payload,
            metadata={"args": arguments},
        )


class DbSelectTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_select",
        group="database",
        short_description="Optional step: sets non-aggregated selected columns on a query plan.",
        full_description=(
            "Use this for simple row previews. For grouped questions, prefer db_aggregate directly; "
            "aggregate SQL will keep only group_by columns and aggregate outputs."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "columns": {"type": "array", "items": {"type": "string"}},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id", "columns"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {"plan_id": "qp_example", "columns": ["products.product_name", "order_items.revenue"]}
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        columns = _normalise_columns(list(arguments.get("columns", [])), "select", plan, input_node_id)
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="select",
                input_node_id=input_node_id,
                columns=columns,
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Select columns", arguments)
        return _tool_result(f"Updated selected columns for {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbFilterTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_filter",
        group="database",
        short_description="Optional step: adds one validated filter to a query plan.",
        full_description=(
            "Use after db_start_query to restrict rows before aggregation or execution. "
            "Column names can be fully qualified table.column references."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "column": {"type": "string"},
                "operator": {"type": "string"},
                "value": {},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id", "column", "operator", "value"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {
                "plan_id": "qp_example",
                "column": "products.category",
                "operator": "=",
                "value": "Electronics",
            }
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        column = _normalise_column_ref(str(arguments["column"]), "filter", plan, input_node_id=input_node_id)
        filter_step = FilterStep(
            column=column,
            operator=arguments["operator"],
            value=arguments["value"],
        )
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="filter",
                input_node_id=input_node_id,
                filter=filter_step,
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Filter rows", arguments)
        return _tool_result(f"Added filter to {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbDistinctTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_distinct",
        group="database",
        short_description="Selects a distinct list of one or more columns.",
        full_description=(
            "Use this when the user asks for unique values, deduplication, or a distinct list. "
            "It sets selected columns and applies SELECT DISTINCT. Follow with db_sort, db_limit, "
            "or db_run_query as needed."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "columns": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Columns to return as a unique combination.",
                },
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id", "columns"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[{"plan_id": "qp_example", "columns": ["products.product_name"]}],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        columns = _normalise_columns(list(arguments.get("columns", [])), "select", plan, input_node_id)
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="distinct",
                input_node_id=input_node_id,
                columns=columns,
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Distinct", arguments)
        return _tool_result(f"Selected distinct columns for {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbJoinTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_join",
        group="database",
        short_description="Adds one join transform to an existing query plan or branch.",
        full_description=(
            "Use repeatedly to build custom multi-table queries and self-join style workflows. "
            "This single join tool supports validated relationship joins, structured custom table joins, "
            "and joins against an earlier query node. Use table joins for schema relationships and "
            "right_node_id for joining the current branch to a prior node output."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "table": {
                    "type": "string",
                    "description": "Table to add to the current query plan.",
                },
                "from_table": {
                    "type": "string",
                    "description": "Optional currently available table to join from. Omit when unambiguous.",
                },
                "right_node_id": {
                    "type": "string",
                    "description": "Optional query node to join against instead of joining a table.",
                },
                "conditions": {
                    "type": "array",
                    "description": "Structured join conditions. Required for right_node_id joins and optional for custom table joins.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "left_column": {"type": "string"},
                            "operator": {
                                "type": "string",
                                "description": "Join operator such as =, !=, >, >=, <, or <=.",
                            },
                            "right_column": {"type": "string"},
                        },
                        "required": ["left_column", "right_column"],
                    },
                },
                "right_prefix": {
                    "type": "string",
                    "description": "Prefix for columns imported from right_node_id joins.",
                },
                "join_type": {
                    "type": "string",
                    "description": "Join type: inner or left.",
                },
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {"plan_id": "qp_example", "table": "order_items", "from_table": "orders"},
            {"plan_id": "qp_example", "table": "products", "from_table": "order_items"},
            {
                "plan_id": "qp_example",
                "right_node_id": "qn_example",
                "conditions": [
                    {"left_column": "previous_month", "operator": "=", "right_column": "refund_month"}
                ],
                "right_prefix": "prev_",
            },
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        right_node_id = str(arguments.get("right_node_id", "")).strip()
        conditions = [
            JoinQueryCondition(
                left_column=_normalise_column_ref(str(item["left_column"]), "select", plan, input_node_id=input_node_id),
                operator=str(item.get("operator", "=")).strip() or "=",
                right_column=str(item["right_column"]),
            )
            for item in arguments.get("conditions", [])
        ]
        join_type = str(arguments.get("join_type", "inner")).strip().lower() or "inner"
        if right_node_id:
            if not conditions:
                raise ValueError("Joining a prior query node requires structured conditions.")
            right_node = self.node_store.get(right_node_id)
            right_transform_node_id = str(right_node.query_plan.get("active_node_id", "")).strip()
            if not right_transform_node_id:
                raise ValueError(f"Query node {right_node.node_id} does not contain an active transform node.")
            left_target = input_node_id or plan.active_node_id
            if left_target == right_transform_node_id:
                raise ValueError("db_join requires two different nodes when right_node_id is used.")
            append_transform_node(
                plan,
                QueryTransformNode(
                    kind="join_query",
                    input_node_id=input_node_id,
                    join_query=JoinQueryStep(
                        right_node_id=right_transform_node_id,
                        right_prefix=str(arguments.get("right_prefix", "right_")).strip() or "right_",
                        join_type=join_type,
                        conditions=conditions,
                    ),
                ),
            )
            self.plan_store.save(plan)
            payload = self._plan_payload_with_node(plan, f"Join node {right_node.node_id}", arguments)
            payload["right_node"] = right_node.compact_summary()
            payload["right_transform_node_id"] = right_transform_node_id
            return _tool_result(
                f"Joined node {right_node.node_id} into {plan.plan_id}.",
                payload,
                payload,
                metadata={"args": arguments},
            )

        table = str(arguments.get("table", "")).strip()
        if not table:
            raise ValueError("db_join requires either table or right_node_id.")
        table_metadata(table)
        current_tables = allowed_tables_for_plan(plan, target_node_id=input_node_id)
        if table in current_tables:
            payload = _plan_payload(plan)
            payload["available_join_targets"] = available_join_targets(plan, target_node_id=input_node_id)
            payload["join_note"] = f"{table} is already available in this query plan."
            return _tool_result(
                f"Table {table} is already available for {plan.plan_id}.",
                payload,
                payload,
                metadata={"args": arguments},
            )

        from_table = str(arguments.get("from_table", "")).strip() or None
        if conditions:
            append_transform_node(
                plan,
                QueryTransformNode(
                    kind="join",
                    input_node_id=input_node_id,
                    join=JoinStep(
                        from_table=from_table,
                        to_table=table,
                        conditions=conditions,
                        join_type=join_type,
                    ),
                ),
            )
            self.plan_store.save(plan)
            payload = self._plan_payload_with_node(plan, f"Join {table}", arguments)
            payload["available_join_targets"] = available_join_targets(plan)
            return _tool_result(f"Joined {table} to {plan.plan_id}.", payload, payload, metadata={"args": arguments})

        candidates = [
            edge
            for edge in available_join_targets(plan, target_node_id=input_node_id)
            if edge["to_table"] == table and (not from_table or edge["from_table"] == from_table)
        ]
        if not candidates:
            available = ", ".join(
                f"{edge['from_table']} -> {edge['to_table']}"
                for edge in available_join_targets(plan, target_node_id=input_node_id)
            )
            raise ValueError(
                f"Cannot join {table} from the current plan. Available next joins: {available or '(none)'}."
            )
        if len(candidates) > 1:
            choices = ", ".join(f"{edge['from_table']} -> {edge['to_table']}" for edge in candidates)
            raise ValueError(f"Join target {table} is ambiguous. Specify from_table. Choices: {choices}.")

        edge = candidates[0]
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="join",
                input_node_id=input_node_id,
                join=JoinStep(
                    from_table=edge["from_table"],
                    to_table=edge["to_table"],
                    join_sql=edge["join_sql"],
                    join_type=join_type,
                ),
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, f"Join {table}", arguments)
        payload["available_join_targets"] = available_join_targets(plan)
        return _tool_result(f"Joined {table} to {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbAggregateTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_aggregate",
        group="database",
        short_description="Grouped analysis step: adds group-by columns and aggregate measures.",
        full_description=(
            "Use this to group rows and produce one or more aggregate outputs such as sums, averages, counts, "
            "distinct counts, minima, and maxima. Top-N workflows usually mean db_aggregate followed by "
            "db_sort and db_limit. "
            "count, count_distinct, min, and max are broadly available unless strict aggregation "
            "validation is enabled. Use column='*' with function='count' for row counts. "
            "Columns may be logical refs available from the selected node, including derived aliases and "
            "aggregate aliases from prior stages when still available. For grouped SQL, the generated SELECT "
            "contains only group_by columns and aggregate outputs; raw selected measures are removed to keep SQL valid. Follow with db_sort, "
            "db_limit, then db_run_query."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "group_by": {"type": "array", "items": {"type": "string"}},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
                "aggregates": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "function": {
                                "type": "string",
                                "description": "Aggregation function: sum, avg, min, max, count, or count_distinct. 'agg' is also accepted as an alias.",
                            },
                            "column": {
                                "type": "string",
                                "description": "Logical column ref or alias available from the selected node. Use * only for count.",
                            },
                            "alias": {
                                "type": "string",
                                "description": "Optional output name. If omitted, one is generated.",
                            },
                        },
                        "required": ["function", "column"],
                    },
                },
            },
            "required": ["plan_id", "group_by", "aggregates"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {
                "plan_id": "qp_example",
                "group_by": ["products.product_name"],
                "aggregates": [
                    {
                        "function": "sum",
                        "column": "order_items.quantity",
                        "alias": "total_quantity_sold",
                    }
                ],
            },
            {
                "plan_id": "qp_example",
                "group_by": ["customer_segments.segment_name"],
                "aggregates": [
                    {
                        "function": "sum",
                        "column": "order_items.revenue",
                        "alias": "total_revenue",
                    }
                ],
            },
            {
                "plan_id": "qp_example",
                "group_by": ["products.product_name"],
                "aggregates": [{"function": "count", "column": "*", "alias": "row_count"}],
            },
            {
                "plan_id": "qp_example",
                "group_by": ["products.product_name"],
                "aggregates": [{"function": "count_distinct", "column": "orders.order_id", "alias": "orders_count"}],
            },
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        allowed_tables = allowed_tables_for_plan(plan, target_node_id=input_node_id)
        group_by = [
            _normalise_column_ref(str(column), "group_by", plan, allowed_tables, input_node_id)
            for column in arguments.get("group_by", [])
        ]
        aggregates = [
            _normalise_aggregate_item(item, plan, allowed_tables, input_node_id)
            for item in arguments.get("aggregates", [])
        ]
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="aggregate",
                input_node_id=input_node_id,
                aggregate_stage=AggregateStage(group_by=group_by, aggregates=aggregates),
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Aggregate", arguments)
        return _tool_result(f"Updated aggregation for {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbPivotTool(DbAggregateTool):
    metadata = ToolMetadata(
        name="db_pivot",
        group="database",
        short_description="Creates a pivot-style grouped aggregation query plan.",
        full_description="For v1, pivot is represented as grouped aggregation metadata and SQL.",
        args_schema=DbAggregateTool.metadata.args_schema,
        return_schema=DbAggregateTool.metadata.return_schema,
        visibility_model="query_plan_to_model",
        requires_successful_tools=["db_start_query"],
    )


class DbSortTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_sort",
        group="database",
        short_description="Ordering step: sorts by a selected column or aggregate alias.",
        full_description=(
            "Use after db_aggregate when ranking results. Sort direction accepts asc or desc "
            "case-insensitively. For top-N questions, sort the aggregate alias descending."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "column_or_alias": {"type": "string"},
                "direction": {"type": "string"},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id", "column_or_alias"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[
            {"plan_id": "qp_example", "column_or_alias": "total_quantity_sold", "direction": "desc"}
        ],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        direction = str(arguments.get("direction", "desc")).lower()
        if direction not in {"asc", "desc"}:
            raise ValueError("Sort direction must be 'asc' or 'desc'.")
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="sort",
                input_node_id=input_node_id,
                sort=SortStep(
                    column_or_alias=str(arguments["column_or_alias"]),
                    direction=direction,
                ),
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Sort", arguments)
        return _tool_result(f"Updated sort for {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbLimitTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_limit",
        group="database",
        short_description="Top-N step: applies a row limit to a query plan.",
        full_description="Use after sorting for top-N questions. Limits are clamped to the configured safe maximum.",
        args_schema={
            "type": "object",
            "properties": {
                "plan_id": {"type": "string"},
                "limit": {"type": "integer"},
                "input_node_id": {
                    "type": "string",
                    "description": "Optional transform node to branch from instead of the latest node.",
                },
            },
            "required": ["plan_id", "limit"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[{"plan_id": "qp_example", "limit": 5}],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        input_node_id = str(arguments.get("input_node_id", "")).strip() or None
        requested_limit = int(arguments.get("limit", plan.limit))
        append_transform_node(
            plan,
            QueryTransformNode(
                kind="limit",
                input_node_id=input_node_id,
                limit=min(max(1, requested_limit), max_query_limit()),
            ),
        )
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(plan, "Limit", arguments)
        return _tool_result(f"Updated limit for {plan.plan_id}.", payload, payload, metadata={"args": arguments})


class DbPreviewSqlTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_preview_sql",
        group="database",
        short_description="Optional audit step: renders SQL without executing it.",
        full_description=(
            "Use when you need to inspect SQL explicitly. Most query-plan update tools already "
            "return an SQL preview, a logical CTE script, and a directed query graph, so this is "
            "optional before db_run_query."
        ),
        args_schema={
            "type": "object",
            "properties": {"plan_id": {"type": "string"}},
            "required": ["plan_id"],
        },
        return_schema={"type": "object", "properties": {"sql": {"type": "string"}}},
        visibility_model="sql_text_to_model",
        examples=[{"plan_id": "qp_example"}],
        requires_successful_tools=["db_start_query"],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        sql, params = render_sql(plan)
        latest_node = self.node_store.latest_for_plan(plan.plan_id)
        payload = {
            "plan_id": plan.plan_id,
            "sql": sql,
            "params": params,
            "query_graph": query_graph(plan),
            "active_node_id": plan.active_node_id,
            "available_columns": available_node_columns(plan, plan.active_node_id),
        }
        if latest_node:
            payload["query_node"] = latest_node.compact_summary()
        return _tool_result(sql, payload, payload, metadata={"args": arguments})


class DbRunQueryTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_run_query",
        group="database",
        short_description="Final step: executes a validated query plan and hides raw rows from the model.",
        full_description=(
            "Use after the plan is complete. For top-N grouped queries, the usual sequence is "
            "db_start_query -> db_aggregate -> db_sort -> db_limit -> db_run_query. "
            "The user sees returned rows, SQL, logical CTE script, and directed graph details; "
            "the model sees SQL, CTE SQL, graph metadata, schema, row count, and model-visible result rows."
        ),
        args_schema={
            "type": "object",
            "properties": {"plan_id": {"type": "string"}},
            "required": ["plan_id"],
        },
        return_schema={"type": "object", "properties": {"result_artifact_id": {"type": "string"}}},
        visibility_model="result_metadata_to_model_rows_to_user",
        examples=[{"plan_id": "qp_example"}],
        requires_successful_tools=["db_start_query"],
        ui_renderer_hint="result_preview_table",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        plan = self.plan_store.get(str(arguments.get("plan_id", "")))
        result = execute_plan(plan, self.result_store)
        artifact = result["artifact"]
        latest_node = self.node_store.latest_for_plan(plan.plan_id)
        query_node = latest_node.model_summary() if latest_node else None
        user_visible = {
            "result_artifact": artifact_to_metadata(artifact),
            "sql": result["sql"],
            "params": result["params"],
            "query_graph": query_graph(plan),
            "validation": result["validation"],
            "row_count": result["row_count"],
            "result_schema": result["result_schema"],
            "preview_rows": result["preview_rows"],
            "preview_row_count": len(result["preview_rows"]),
            "preview_truncated": result["preview_truncated"],
            "preview_note": result["preview_note"],
            "model_visible_result_rows": result["model_safe"]["model_visible_result_rows"],
            "model_visible_result_schema": result["model_safe"]["model_visible_result_schema"],
            "model_visible_result_row_limit": result["model_safe"]["model_visible_result_row_limit"],
            "model_visible_result_cell_limit": result["model_safe"]["model_visible_result_cell_limit"],
            "model_visible_result_cell_count": result["model_safe"]["model_visible_result_cell_count"],
            "model_visible_result_is_obfuscated": result["model_safe"]["model_visible_result_is_obfuscated"],
            "model_visible_result_note": result["model_safe"]["model_visible_result_note"],
            "model_safe_row_count": result["model_safe"]["model_safe_row_count"],
            "model_preview_note": result["model_safe"]["model_preview_note"],
            "column_visibility_policies": result["model_safe"]["column_visibility_policies"],
            "row_count_note": result["row_count_note"],
            "elapsed_ms": result["elapsed_ms"],
        }
        if query_node:
            user_visible["query_node"] = query_node
        model_visible = {
            "result_artifact_id": artifact.result_artifact_id,
            "query_plan_id": artifact.query_plan_id,
            "sql": result["sql"],
            "query_graph": query_graph(plan),
            "validation": result["validation"],
            "real_row_count": result["row_count"],
            "row_count": result["row_count"],
            "model_safe_row_count": result["model_safe"]["model_safe_row_count"],
            "row_count_note": result["row_count_note"],
            "result_schema": result["model_safe"]["model_safe_result_schema"],
            "real_result_schema_visible_to_model": False,
            "model_visible_result_schema": result["model_safe"]["model_visible_result_schema"],
            "model_visible_result_rows": result["model_safe"]["model_visible_result_rows"],
            "model_visible_result_row_limit": result["model_safe"]["model_visible_result_row_limit"],
            "model_visible_result_cell_limit": result["model_safe"]["model_visible_result_cell_limit"],
            "model_visible_result_cell_count": result["model_safe"]["model_visible_result_cell_count"],
            "model_visible_result_is_obfuscated": result["model_safe"]["model_visible_result_is_obfuscated"],
            "model_visible_result_note": result["model_safe"]["model_visible_result_note"],
            "model_preview_row_limit": result["model_safe"]["model_preview_row_limit"],
            "model_preview_cell_limit": result["model_safe"]["model_preview_cell_limit"],
            "model_preview_source": result["model_safe"]["model_preview_source"],
            "model_preview_is_obfuscated": result["model_safe"]["model_preview_is_obfuscated"],
            "model_preview_note": result["model_safe"]["model_preview_note"],
            "model_safe_preview_usage": (
                "Use model_visible_result_rows only to validate query shape, schema, row count, and "
                "logic. Do not report fake names, dates, or values to the user as query results."
                if result["model_safe"]["model_preview_is_obfuscated"]
                else "The capped model_visible_result_rows contain real values for columns with "
                "model_value_policy='real' and may be used factually within the preview row limit."
            ),
            "factual_result_columns_visible_to_model": [
                policy["column"]
                for policy in result["model_safe"]["column_visibility_policies"]
                if policy.get("model_value_policy") == "real"
            ],
            "column_visibility_policies": result["model_safe"]["column_visibility_policies"],
            "elapsed_ms": result["elapsed_ms"],
            "raw_rows_visible_to_model": False,
            "raw_real_rows_visible_to_model": False,
        }
        if query_node:
            model_visible["query_node"] = query_node
        model_visible_compact = {
            "result_artifact_id": artifact.result_artifact_id,
            "query_plan_id": artifact.query_plan_id,
            "sql": result["sql"],
            "row_count": result["row_count"],
            "row_count_note": result["row_count_note"],
            "result_schema": result["model_safe"]["model_visible_result_schema"],
            "model_visible_result_rows": result["model_safe"]["model_visible_result_rows"],
            "model_visible_result_row_limit": result["model_safe"]["model_visible_result_row_limit"],
            "model_visible_result_cell_limit": result["model_safe"]["model_visible_result_cell_limit"],
            "model_visible_result_cell_count": result["model_safe"]["model_visible_result_cell_count"],
            "model_visible_result_is_obfuscated": result["model_safe"]["model_visible_result_is_obfuscated"],
            "model_visible_result_note": result["model_safe"]["model_visible_result_note"],
            "column_visibility_policies": result["model_safe"]["column_visibility_policies"],
        }
        if query_node:
            model_visible_compact["query_node"] = {
                key: query_node.get(key)
                for key in ("node_id", "plan_id", "parent_node_id", "label", "source_tool", "created_at", "persistence")
            }
        displayed = (
            f"Executed query plan {plan.plan_id}. Rows returned: {result['row_count']}.\n"
            "Open evidence details to inspect the SQL, schema, and returned rows."
        )
        artifact_record = ArtifactRecord(
            artifact_kind="query_result",
            title=artifact.user_question,
            summary=(
                f"Query result from {', '.join(artifact.source_tables)} with "
                f"{artifact.row_count} row(s)."
            ),
            source_tool=self.metadata.name,
            metadata=artifact_to_metadata(artifact),
            model_visible=model_visible,
            user_visible={
                "result_artifact": artifact_to_metadata(artifact),
                "row_count": result["row_count"],
                "result_schema": result["result_schema"],
                "model_safe_row_count": result["model_safe"]["model_safe_row_count"],
            },
            raw_payload={
                "generated_sql": artifact.generated_sql,
                "source_tables": artifact.source_tables,
                "source_columns": artifact.source_columns,
            },
            tags=artifact.tags,
        )
        return _tool_result(
            displayed,
            user_visible,
            model_visible,
            model_visible_compact=model_visible_compact,
            metadata={"args": arguments},
            raw_output=user_visible,
            visibility_note=_result_visibility_note(model_visible),
        ).model_copy(update={"artifacts": [artifact_record]})


class DbListQueryNodesTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_list_query_nodes",
        group="database",
        short_description="Lists reusable query nodes from this database analysis session.",
        full_description=(
            "Use this to inspect the current query graph history. Each query node records the "
            "tool and arguments that created it, its parent node, generated SQL, logical CTE "
            "script, and graph metadata. Use db_use_query_node to branch from a prior node."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional search text matched against labels, tool names, arguments, SQL, and CTE SQL.",
                }
            },
            "required": [],
        },
        return_schema={"type": "object", "properties": {"query_nodes": {"type": "array"}}},
        visibility_model="query_node_metadata_to_model",
        examples=[{}, {"query": "products"}],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments.get("query", "")).strip()
        nodes = self.node_store.search(query) if query else self.node_store.all()
        payload = {
            "query": query,
            "query_nodes": [node.model_summary() for node in nodes],
            "count": len(nodes),
            "usage_note": "Call db_use_query_node with a node_id to create a new branch from that point.",
        }
        compact = {
            "query": query,
            "query_nodes": [node.compact_summary() for node in nodes],
            "count": len(nodes),
            "usage_note": payload["usage_note"],
        }
        return _tool_result(
            f"Found {len(nodes)} reusable query node(s).",
            payload,
            payload,
            model_visible_compact=compact,
            metadata={"args": arguments},
        )


class DbUseQueryNodeTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_use_query_node",
        group="database",
        short_description="Branches a new query plan from a previously saved query node.",
        full_description=(
            "Use this when you want to go back to an earlier query graph node and try a different "
            "next step. The tool copies the prior node's query plan into a new plan_id and records "
            "a child query node whose parent_node_id is the node you reused. Continue with normal "
            "tools such as db_join, db_select, db_filter, db_aggregate, db_sort, and db_run_query."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "description": "Query node to branch from."},
                "question": {
                    "type": "string",
                    "description": "Optional revised question for the new branch.",
                },
            },
            "required": ["node_id"],
        },
        return_schema={"type": "object", "properties": {"query_plan": {"type": "object"}}},
        visibility_model="query_plan_to_model",
        examples=[{"node_id": "qn_example", "question": "Try this again by product category"}],
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        node = self.node_store.get(str(arguments.get("node_id", "")))
        plan_data = dict(node.query_plan)
        plan_data.pop("plan_id", None)
        question = str(arguments.get("question", "")).strip()
        if question:
            plan_data["question"] = question
        plan = QueryPlan.model_validate(plan_data)
        self.plan_store.save(plan)
        payload = self._plan_payload_with_node(
            plan,
            f"Branch from {node.node_id}",
            arguments,
            parent_node_id=node.node_id,
        )
        return _tool_result(
            f"Branched query plan {plan.plan_id} from query node {node.node_id}.",
            payload,
            payload,
            metadata={"args": arguments},
        )


class DbSearchResultsTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_search_results",
        group="database",
        short_description="Searches saved result artifact metadata.",
        full_description="Searches query/result metadata only. Raw rows are not searched or returned to the model.",
        args_schema={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        return_schema={"type": "object", "properties": {"results": {"type": "array"}}},
        visibility_model="result_metadata_to_model",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments.get("query", "")).strip()
        results = [artifact_to_metadata(item) for item in self.result_store.search(query)]
        payload = {"query": query, "results": results}
        return _tool_result(f"Found {len(results)} result artifact(s).", payload, payload, metadata={"args": arguments})


class DbShowResultRowsTool(DatabaseTool):
    metadata = ToolMetadata(
        name="db_show_result_rows",
        group="database",
        short_description="Shows additional user-visible rows from a stored query result artifact.",
        full_description=(
            "Use when the user asks to inspect more rows from an executed query result. "
            "Rows are shown to the user; the model receives only row-count, offset, limit, and schema metadata."
        ),
        args_schema={
            "type": "object",
            "properties": {
                "result_artifact_id": {"type": "string"},
                "offset": {"type": "integer", "description": "Zero-based row offset."},
                "limit": {"type": "integer", "description": "Requested number of rows to display."},
            },
            "required": ["result_artifact_id"],
        },
        return_schema={"type": "object", "properties": {"result_artifact_id": {"type": "string"}}},
        visibility_model="result_rows_to_user_metadata_to_model",
    )

    def run(self, arguments: dict[str, Any]) -> ToolResult:
        result_artifact_id = str(arguments.get("result_artifact_id", "")).strip()
        offset = max(0, int(arguments.get("offset", 0)))
        requested_limit = int(arguments.get("limit", user_max_display_rows()))
        limit = min(max(1, requested_limit), user_max_display_rows())
        rows = self.result_store.rows(result_artifact_id)
        artifact = self.result_store.get(result_artifact_id)
        page = [truncate_row(row) for row in rows[offset : offset + limit]]
        end = offset + len(page)
        capped = requested_limit > limit
        truncated = end < len(rows) or capped
        note = f"Showing rows {offset + 1}-{end} of {len(rows)} returned rows." if page else f"No rows at offset {offset}."
        if capped:
            note += f" Requested limit capped at user_max_display_rows={user_max_display_rows()}."
        payload = {
            "result_artifact": artifact_to_metadata(artifact),
            "result_artifact_id": result_artifact_id,
            "offset": offset,
            "requested_limit": requested_limit,
            "limit": limit,
            "row_count": len(rows),
            "displayed_row_count": len(page),
            "rows": page,
            "result_schema": artifact.result_schema,
            "truncated": truncated,
            "display_note": note,
        }
        model_visible = {
            "result_artifact_id": result_artifact_id,
            "offset": offset,
            "requested_limit": requested_limit,
            "limit": limit,
            "row_count": len(rows),
            "displayed_row_count": len(page),
            "result_schema": artifact.result_schema,
            "truncated": truncated,
            "display_note": note,
            "raw_rows_visible_to_model": False,
        }
        return _tool_result(
            f"Displayed {len(page)} stored result row(s) from {result_artifact_id}.",
            payload,
            model_visible,
            metadata={"args": arguments},
        )


def build_database_tools() -> list[Tool]:
    plan_store = QueryPlanStore()
    result_store = ResultStore()
    node_store = QueryNodeStore(default_ttl_hours=query_node_ttl_hours())
    tools: list[Tool] = [
        DbSchemaTool(plan_store, result_store, node_store),
        DbDescribeTableTool(plan_store, result_store, node_store),
        DbDescribeNodeTool(plan_store, result_store, node_store),
        DbListFunctionsTool(plan_store, result_store, node_store),
        DbDescribeFunctionTool(plan_store, result_store, node_store),
        DbStartQueryTool(plan_store, result_store, node_store),
        DbDeriveColumnTool(plan_store, result_store, node_store),
        DbSelectTool(plan_store, result_store, node_store),
        DbFilterTool(plan_store, result_store, node_store),
        DbDistinctTool(plan_store, result_store, node_store),
        DbJoinTool(plan_store, result_store, node_store),
        DbAggregateTool(plan_store, result_store, node_store),
        DbPivotTool(plan_store, result_store, node_store),
        DbSortTool(plan_store, result_store, node_store),
        DbLimitTool(plan_store, result_store, node_store),
        DbPreviewSqlTool(plan_store, result_store, node_store),
        DbRunQueryTool(plan_store, result_store, node_store),
        DbListQueryNodesTool(plan_store, result_store, node_store),
        DbUseQueryNodeTool(plan_store, result_store, node_store),
        DbSearchResultsTool(plan_store, result_store, node_store),
        DbShowResultRowsTool(plan_store, result_store, node_store),
    ]
    if column_stats_enabled():
        tools.insert(2, DbColumnStatsTool(plan_store, result_store, node_store))
    return tools
