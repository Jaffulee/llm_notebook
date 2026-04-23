from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from examples.database_explorer.db_core.config import max_query_limit, user_max_rows
from examples.database_explorer.db_core.data_dictionary import (
    load_data_dictionary,
    relationship_edges,
    relationship_templates,
    table_metadata,
    validate_aggregation,
    validate_column,
)
from examples.database_explorer.db_core.function_catalog import validate_function_call


FilterOperator = Literal["=", "!=", ">", ">=", "<", "<=", "contains"]
JoinOperator = Literal["=", "!=", ">", ">=", "<", "<="]
AggregateFunction = Literal["sum", "avg", "min", "max", "count", "count_distinct"]
SortDirection = Literal["asc", "desc"]
FunctionArgumentType = Literal["column", "derived", "literal", "number"]
TransformKind = Literal["source", "join", "join_query", "derive", "filter", "select", "distinct", "aggregate", "sort", "limit"]


class FilterStep(BaseModel):
    column: str
    operator: FilterOperator
    value: str | int | float


class AggregateStep(BaseModel):
    function: AggregateFunction
    column: str
    alias: str

    @field_validator("alias")
    @classmethod
    def alias_must_be_safe(cls, value: str) -> str:
        if not value.replace("_", "").isalnum() or not value[0].isalpha():
            raise ValueError("Alias must start with a letter and contain only letters, numbers, or underscores.")
        return value


class AggregateStage(BaseModel):
    group_by: list[str] = Field(default_factory=list)
    aggregates: list[AggregateStep] = Field(default_factory=list)


class FunctionArgument(BaseModel):
    type: FunctionArgumentType
    value: str | int | float


class WindowPartitionRef(BaseModel):
    type: FunctionArgumentType = "column"
    value: str | int | float


class WindowOrderStep(BaseModel):
    value: str
    direction: SortDirection = "asc"


class WindowSpec(BaseModel):
    partition_by: list[WindowPartitionRef] = Field(default_factory=list)
    order_by: list[WindowOrderStep] = Field(default_factory=list)
    frame: str | None = None


class DerivedColumnStep(BaseModel):
    function: str
    arguments: list[FunctionArgument]
    alias: str
    window: WindowSpec | None = None

    @field_validator("function")
    @classmethod
    def function_must_be_normalized(cls, value: str) -> str:
        return value.lower()

    @field_validator("alias")
    @classmethod
    def alias_must_be_safe(cls, value: str) -> str:
        if not value.replace("_", "").isalnum() or not value[0].isalpha():
            raise ValueError("Alias must start with a letter and contain only letters, numbers, or underscores.")
        return value


class SortStep(BaseModel):
    column_or_alias: str
    direction: SortDirection = "desc"


class JoinStep(BaseModel):
    from_table: str | None = None
    to_table: str | None = None
    join_sql: str | None = None
    conditions: list["JoinQueryCondition"] = Field(default_factory=list)
    join_type: Literal["inner", "left"] = "inner"
    template_name: str | None = None

    @model_validator(mode="after")
    def validate_join_step(self) -> "JoinStep":
        if not self.to_table:
            raise ValueError("JoinStep requires to_table.")
        if not self.join_sql and not self.conditions:
            raise ValueError("JoinStep requires either join_sql or conditions.")
        if self.join_type not in {"inner", "left"}:
            raise ValueError("join_type must be 'inner' or 'left'.")
        return self


class JoinQueryCondition(BaseModel):
    left_column: str
    operator: JoinOperator = "="
    right_column: str


class JoinQueryStep(BaseModel):
    right_node_id: str
    conditions: list[JoinQueryCondition]
    right_prefix: str = "right_"
    join_type: Literal["inner", "left"] = "inner"

    @field_validator("right_prefix")
    @classmethod
    def prefix_must_be_safe(cls, value: str) -> str:
        if not value:
            raise ValueError("right_prefix must not be empty.")
        if not value.replace("_", "").isalnum() or not value[0].isalpha():
            raise ValueError("right_prefix must start with a letter and contain only letters, numbers, or underscores.")
        return value


class QueryTransformNode(BaseModel):
    node_id: str = Field(default_factory=lambda: f"qnstep_{uuid4().hex[:10]}")
    kind: TransformKind
    input_node_id: str | None = None
    source_table: str | None = None
    join: JoinStep | None = None
    join_query: JoinQueryStep | None = None
    derived: DerivedColumnStep | None = None
    filter: FilterStep | None = None
    columns: list[str] = Field(default_factory=list)
    aggregate_stage: AggregateStage | None = None
    sort: SortStep | None = None
    limit: int | None = None


class QueryPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"qp_{uuid4().hex[:10]}")
    question: str
    base_table: str
    join_template: str | None = None
    nodes: list[QueryTransformNode] = Field(default_factory=list)
    active_node_id: str | None = None
    joins: list[JoinStep] = Field(default_factory=list)
    selected_columns: list[str] = Field(default_factory=list)
    distinct: bool = False
    derived_columns: list[DerivedColumnStep] = Field(default_factory=list)
    filters: list[FilterStep] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    aggregates: list[AggregateStep] = Field(default_factory=list)
    aggregate_stages: list[AggregateStage] = Field(default_factory=list)
    post_aggregate_derived_columns: list[DerivedColumnStep] = Field(default_factory=list)
    post_aggregate_filters: list[FilterStep] = Field(default_factory=list)
    sorts: list[SortStep] = Field(default_factory=list)
    limit: int = Field(default_factory=user_max_rows)

    @field_validator("limit")
    @classmethod
    def limit_must_be_safe(cls, value: int) -> int:
        return min(max(1, value), max_query_limit())

    @model_validator(mode="after")
    def initialize_nodes(self) -> QueryPlan:
        if not self.nodes:
            self.nodes = _legacy_nodes(self)
        if self.nodes and self.active_node_id is None:
            self.active_node_id = self.nodes[-1].node_id
        sync_plan_summary(self)
        return self


@dataclass
class PlanState:
    joined_tables: set[str] = field(default_factory=set)
    output_refs: dict[str, str] = field(default_factory=dict)
    lineage: list[QueryTransformNode] = field(default_factory=list)
    aggregate_stage_count: int = 0


@dataclass
class NodeContext:
    states_by_node: dict[str, PlanState] = field(default_factory=dict)


class QueryPlanStore:
    def __init__(self) -> None:
        self._plans: dict[str, QueryPlan] = {}

    def create(self, question: str, base_table: str, join_template: str | None = None) -> QueryPlan:
        validate_base_table(base_table)
        if join_template and join_template not in relationship_templates():
            raise ValueError(f"Unknown join template: {join_template}")
        plan = QueryPlan(question=question, base_table=base_table, join_template=join_template)
        plan = sync_plan_summary(plan)
        validate_plan(plan)
        self._plans[plan.plan_id] = plan.model_copy(deep=True)
        return plan

    def get(self, plan_id: str) -> QueryPlan:
        try:
            return self._plans[plan_id].model_copy(deep=True)
        except KeyError as exc:
            raise ValueError(f"Unknown query plan: {plan_id}") from exc

    def save(self, plan: QueryPlan) -> QueryPlan:
        plan = sync_plan_summary(plan)
        validate_plan(plan)
        self._plans[plan.plan_id] = plan.model_copy(deep=True)
        return plan


def validate_base_table(table: str) -> None:
    table_metadata(table)


def lineage_nodes(plan: QueryPlan, target_node_id: str | None = None) -> list[QueryTransformNode]:
    if not plan.nodes:
        return []
    needed = _needed_node_ids(plan, target_node_id or plan.active_node_id or plan.nodes[-1].node_id)
    return [node for node in plan.nodes if node.node_id in needed]


def current_state(plan: QueryPlan, target_node_id: str | None = None) -> PlanState:
    dictionary = load_data_dictionary()
    state = PlanState()
    context = NodeContext()
    for node in lineage_nodes(plan, target_node_id):
        _apply_state_step(state, node, dictionary, context)
        context.states_by_node[node.node_id] = PlanState(
            joined_tables=set(state.joined_tables),
            output_refs=dict(state.output_refs),
            lineage=list(state.lineage),
            aggregate_stage_count=state.aggregate_stage_count,
        )
    return state


def available_node_columns(plan: QueryPlan, target_node_id: str | None = None) -> list[dict[str, Any]]:
    dictionary = load_data_dictionary()
    state = current_state(plan, target_node_id)
    logical_refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    qualified_aliases = {
        internal_alias
        for ref, internal_alias in state.output_refs.items()
        if "." in ref
    }
    for ref, internal_alias in state.output_refs.items():
        if ref in seen:
            continue
        if "." not in ref and ref == internal_alias and internal_alias in qualified_aliases:
            continue
        seen.add(ref)
        entry: dict[str, Any] = {
            "ref": ref,
            "internal_alias": internal_alias,
            "output_name": _output_alias(ref),
            "type": None,
            "lineage": "base" if "." in ref else "derived",
        }
        if "." in ref:
            table, column = split_column_ref(ref)
            metadata = dictionary["tables"].get(table, {}).get("columns", {}).get(column, {})
            entry["type"] = metadata.get("type")
            entry["semantic_role"] = metadata.get("semantic_role")
            entry["description"] = metadata.get("description")
        logical_refs.append(entry)
    logical_refs.sort(key=lambda item: item["ref"])
    return logical_refs


def compact_transform_summary(node: QueryTransformNode) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "node_id": node.node_id,
        "kind": "join" if node.kind == "join_query" else node.kind,
        "input_node_id": node.input_node_id,
    }
    if node.kind == "source":
        summary["source_table"] = node.source_table
    elif node.kind == "join" and node.join:
        summary["mode"] = "table"
        summary["join_type"] = node.join.join_type
        summary["to_table"] = node.join.to_table
        if node.join.from_table:
            summary["from_table"] = node.join.from_table
        if node.join.conditions:
            summary["conditions"] = [item.model_dump(mode="json") for item in node.join.conditions]
        elif node.join.join_sql:
            summary["join_sql"] = node.join.join_sql
    elif node.kind == "join_query" and node.join_query:
        summary["mode"] = "node"
        summary["join_type"] = node.join_query.join_type
        summary["right_node_id"] = node.join_query.right_node_id
        summary["right_prefix"] = node.join_query.right_prefix
        summary["conditions"] = [item.model_dump(mode="json") for item in node.join_query.conditions]
    elif node.kind == "derive" and node.derived:
        summary["function"] = node.derived.function
        summary["alias"] = node.derived.alias
        summary["arguments"] = [item.model_dump(mode="json") for item in node.derived.arguments]
        if node.derived.window:
            summary["window"] = node.derived.window.model_dump(mode="json")
    elif node.kind == "filter" and node.filter:
        summary["column"] = node.filter.column
        summary["operator"] = node.filter.operator
        summary["value"] = node.filter.value
    elif node.kind in {"select", "distinct"}:
        summary["columns"] = list(node.columns)
    elif node.kind == "aggregate" and node.aggregate_stage:
        summary["group_by"] = list(node.aggregate_stage.group_by)
        summary["aggregates"] = [item.model_dump(mode="json") for item in node.aggregate_stage.aggregates]
    elif node.kind == "sort" and node.sort:
        summary["column_or_alias"] = node.sort.column_or_alias
        summary["direction"] = node.sort.direction
    elif node.kind == "limit":
        summary["limit"] = node.limit
    return summary


def available_join_targets(
    plan: QueryPlan,
    dictionary: dict | None = None,
    target_node_id: str | None = None,
) -> list[dict[str, str]]:
    data = dictionary or load_data_dictionary()
    joined_tables = current_state(plan, target_node_id).joined_tables
    valid_targets: list[dict[str, str]] = []
    for edge in relationship_edges(data):
        if edge["from_table"] in joined_tables and edge["to_table"] not in joined_tables:
            valid_targets.append(edge)
    return valid_targets


def allowed_tables_for_plan(
    plan: QueryPlan,
    dictionary: dict | None = None,
    target_node_id: str | None = None,
) -> set[str]:
    del dictionary
    return current_state(plan, target_node_id).joined_tables


def resolve_column_ref(column: str, operation: str, plan: QueryPlan, target_node_id: str | None = None) -> str:
    dictionary = load_data_dictionary()
    state = current_state(plan, target_node_id)
    if "." in column:
        _validate_ref_available(column, operation, state, dictionary)
        return column
    if column in state.output_refs:
        return column
    matches: list[str] = []
    for ref in state.output_refs:
        if "." not in ref:
            continue
        table, name = split_column_ref(ref)
        if name != column:
            continue
        try:
            validate_column(ref, operation, dictionary)
        except ValueError:
            continue
        matches.append(ref)
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Column {column} is ambiguous. Use one of: {', '.join(sorted(matches))}.")
    raise ValueError(f"Column {column} is not available in this query plan.")


def resolve_existing_ref(column: str, plan: QueryPlan, target_node_id: str | None = None) -> str:
    state = current_state(plan, target_node_id)
    dictionary = load_data_dictionary()
    if "." in column:
        if column not in state.output_refs:
            raise ValueError(f"Column {column} is not available in this query plan.")
        table, name = split_column_ref(column)
        if table in dictionary["tables"] and name in dictionary["tables"][table]["columns"]:
            return column
        raise ValueError(f"Unknown column: {column}")
    if column in state.output_refs:
        return column
    matches = [ref for ref in state.output_refs if ref.endswith(f".{column}")]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Column {column} is ambiguous. Use one of: {', '.join(sorted(matches))}.")
    raise ValueError(f"Column {column} is not available in this query plan.")


def validate_plan(plan: QueryPlan) -> None:
    validate_base_table(plan.base_table)
    if not plan.nodes:
        raise ValueError("Query plan must contain at least one transform node.")
    by_id = {node.node_id: node for node in plan.nodes}
    source_nodes = [node for node in plan.nodes if node.kind == "source"]
    if len(source_nodes) != 1:
        raise ValueError("Query plan must contain exactly one source node.")
    for node in plan.nodes:
        if node.kind != "source" and not node.input_node_id:
            raise ValueError(f"Transform node {node.node_id} must reference an input node.")
        if node.input_node_id and node.input_node_id not in by_id:
            raise ValueError(f"Transform node {node.node_id} references unknown input node {node.input_node_id}.")
        if node.join_query and node.join_query.right_node_id not in by_id:
            raise ValueError(f"Transform node {node.node_id} references unknown right node {node.join_query.right_node_id}.")
    if plan.active_node_id and plan.active_node_id not in by_id:
        raise ValueError(f"Unknown active node for query plan: {plan.active_node_id}")
    current_state(plan)


def sync_plan_summary(plan: QueryPlan) -> QueryPlan:
    nodes = lineage_nodes(plan)
    joins: list[JoinStep] = []
    derived_before_aggregate: list[DerivedColumnStep] = []
    filters_before_aggregate: list[FilterStep] = []
    aggregate_stages: list[AggregateStage] = []
    derived_after_aggregate: list[DerivedColumnStep] = []
    filters_after_aggregate: list[FilterStep] = []
    sorts: list[SortStep] = []
    selected_columns: list[str] = []
    distinct = False
    limit = plan.limit
    aggregate_seen = False
    for node in nodes:
        if node.kind == "join" and node.join:
            joins.append(node.join)
        elif node.kind == "join_query":
            selected_columns = list(selected_columns)
        elif node.kind == "derive" and node.derived:
            if aggregate_seen:
                derived_after_aggregate.append(node.derived)
            else:
                derived_before_aggregate.append(node.derived)
        elif node.kind == "filter" and node.filter:
            if aggregate_seen:
                filters_after_aggregate.append(node.filter)
            else:
                filters_before_aggregate.append(node.filter)
        elif node.kind == "aggregate" and node.aggregate_stage:
            aggregate_seen = True
            aggregate_stages.append(node.aggregate_stage)
            selected_columns = list(node.aggregate_stage.group_by)
            distinct = False
        elif node.kind == "select":
            selected_columns = list(node.columns)
            distinct = False
        elif node.kind == "distinct":
            selected_columns = list(node.columns)
            distinct = True
        elif node.kind == "sort" and node.sort:
            sorts.append(node.sort)
        elif node.kind == "limit" and node.limit is not None:
            limit = node.limit
    plan.joins = joins
    plan.derived_columns = derived_before_aggregate
    plan.filters = filters_before_aggregate
    plan.aggregate_stages = aggregate_stages
    if aggregate_stages:
        latest = aggregate_stages[-1]
        plan.group_by = list(latest.group_by)
        plan.aggregates = list(latest.aggregates)
    else:
        plan.group_by = []
        plan.aggregates = []
    plan.post_aggregate_derived_columns = derived_after_aggregate
    plan.post_aggregate_filters = filters_after_aggregate
    plan.selected_columns = selected_columns
    plan.distinct = distinct
    plan.sorts = sorts
    plan.limit = min(max(1, limit), max_query_limit())
    return plan


def append_transform_node(plan: QueryPlan, node: QueryTransformNode, *, set_active: bool = True) -> QueryPlan:
    if node.kind != "source" and node.input_node_id is None:
        node.input_node_id = plan.active_node_id
    plan.nodes.append(node)
    if set_active:
        plan.active_node_id = node.node_id
    return sync_plan_summary(plan)


def _legacy_nodes(plan: QueryPlan) -> list[QueryTransformNode]:
    nodes: list[QueryTransformNode] = [QueryTransformNode(kind="source", source_table=plan.base_table)]
    current_id = nodes[-1].node_id
    if plan.join_template:
        template = relationship_templates()[plan.join_template]
        for join_sql in template["joins"]:
            join_table, _, _ = _parse_join(join_sql)
            edge = next(
                edge
                for edge in relationship_edges()
                if edge["join_sql"] == join_sql and edge["to_table"] == join_table
            )
            node = QueryTransformNode(
                kind="join",
                input_node_id=current_id,
                join=JoinStep(
                    from_table=edge["from_table"],
                    to_table=edge["to_table"],
                    join_sql=edge["join_sql"],
                    template_name=plan.join_template,
                ),
            )
            nodes.append(node)
            current_id = node.node_id
    for join in plan.joins:
        node = QueryTransformNode(kind="join", input_node_id=current_id, join=join)
        nodes.append(node)
        current_id = node.node_id
    for derived in plan.derived_columns:
        node = QueryTransformNode(kind="derive", input_node_id=current_id, derived=derived)
        nodes.append(node)
        current_id = node.node_id
    for item in plan.filters:
        node = QueryTransformNode(kind="filter", input_node_id=current_id, filter=item)
        nodes.append(node)
        current_id = node.node_id
    stages = plan.aggregate_stages or ([AggregateStage(group_by=plan.group_by, aggregates=plan.aggregates)] if plan.aggregates else [])
    for stage in stages:
        node = QueryTransformNode(kind="aggregate", input_node_id=current_id, aggregate_stage=stage)
        nodes.append(node)
        current_id = node.node_id
    for derived in plan.post_aggregate_derived_columns:
        node = QueryTransformNode(kind="derive", input_node_id=current_id, derived=derived)
        nodes.append(node)
        current_id = node.node_id
    for item in plan.post_aggregate_filters:
        node = QueryTransformNode(kind="filter", input_node_id=current_id, filter=item)
        nodes.append(node)
        current_id = node.node_id
    if plan.selected_columns:
        node = QueryTransformNode(
            kind="distinct" if plan.distinct else "select",
            input_node_id=current_id,
            columns=list(plan.selected_columns),
        )
        nodes.append(node)
        current_id = node.node_id
    for sort in plan.sorts:
        node = QueryTransformNode(kind="sort", input_node_id=current_id, sort=sort)
        nodes.append(node)
        current_id = node.node_id
    return nodes

def _apply_state_step(
    state: PlanState,
    node: QueryTransformNode,
    dictionary: dict[str, Any],
    context: NodeContext,
) -> None:
    if node.kind == "source":
        table = node.source_table
        if not table:
            raise ValueError("Source node is missing source_table.")
        validate_base_table(table)
        state.joined_tables = {table}
        state.output_refs = {f"{table}.{column}": _internal_alias(table, column) for column in dictionary["tables"][table]["columns"]}
        state.lineage.append(node)
        return
    if node.kind == "join":
        if not node.join:
            raise ValueError("Join node is missing join payload.")
        _apply_join_state(state, node.join, dictionary)
    elif node.kind == "join_query":
        if not node.join_query:
            raise ValueError("Join-query node is missing join_query payload.")
        _apply_join_query_state(state, node.join_query, dictionary, context)
    elif node.kind == "derive":
        if not node.derived:
            raise ValueError("Derive node is missing derived payload.")
        _apply_derive_state(state, node.derived, dictionary)
    elif node.kind == "filter":
        if not node.filter:
            raise ValueError("Filter node is missing filter payload.")
        _apply_filter_state(state, node.filter, dictionary)
    elif node.kind in {"select", "distinct"}:
        _apply_project_state(state, node.columns, "select", dictionary)
    elif node.kind == "aggregate":
        if not node.aggregate_stage:
            raise ValueError("Aggregate node is missing aggregate payload.")
        _apply_aggregate_state(state, node.aggregate_stage, dictionary)
    elif node.kind == "sort":
        if not node.sort:
            raise ValueError("Sort node is missing sort payload.")
        _apply_sort_state(state, node.sort, dictionary)
    elif node.kind == "limit":
        if node.limit is None:
            raise ValueError("Limit node is missing limit payload.")
        if node.limit < 1:
            raise ValueError("Limit must be positive.")
    state.lineage.append(node)


def _apply_join_state(state: PlanState, join: JoinStep, dictionary: dict[str, Any]) -> None:
    if join.to_table in state.joined_tables:
        raise ValueError(f"Table {join.to_table} is already available in this query plan.")
    if join.join_sql:
        valid_edges = {(edge["from_table"], edge["to_table"], edge["join_sql"]) for edge in relationship_edges(dictionary)}
        if (join.from_table, join.to_table, join.join_sql) not in valid_edges:
            raise ValueError(f"Join {join.from_table} -> {join.to_table} is not a validated relationship.")
        if join.from_table not in state.joined_tables:
            raise ValueError(f"Join source table {join.from_table} is not available in this query plan.")
        _, left_ref, right_ref = _parse_join(join.join_sql)
        if left_ref not in state.output_refs and right_ref not in state.output_refs:
            raise ValueError(
                f"Join {join.from_table} -> {join.to_table} requires a visible key such as {left_ref} or {right_ref}."
            )
    else:
        for condition in join.conditions:
            resolve_available_ref(condition.left_column, "select", state, dictionary)
            right_column = condition.right_column
            if "." not in right_column:
                right_column = f"{join.to_table}.{right_column}"
            table, column = split_column_ref(right_column)
            if table != join.to_table:
                raise ValueError(f"Custom join right_column must reference {join.to_table}, got {right_column}.")
            if column not in dictionary["tables"][join.to_table]["columns"]:
                raise ValueError(f"Unknown join column: {right_column}")
    state.joined_tables.add(join.to_table)
    for column in dictionary["tables"][join.to_table]["columns"]:
        state.output_refs[f"{join.to_table}.{column}"] = _internal_alias(join.to_table, column)


def _apply_join_query_state(
    state: PlanState,
    join_query: JoinQueryStep,
    dictionary: dict[str, Any],
    context: NodeContext,
) -> None:
    try:
        right_state = context.states_by_node[join_query.right_node_id]
    except KeyError as exc:
        raise ValueError(f"Right node {join_query.right_node_id} is not available for join_query.") from exc
    if join_query.join_type not in {"inner", "left"}:
        raise ValueError("join_type must be 'inner' or 'left'.")
    for condition in join_query.conditions:
        resolve_available_ref(condition.left_column, "select", state, dictionary)
        resolve_present_ref(condition.right_column, right_state)
    for key, alias in right_state.output_refs.items():
        prefixed_alias = f"{join_query.right_prefix}{alias}"
        state.output_refs[f"{join_query.right_prefix}{key}"] = prefixed_alias
        if "." not in key:
            state.output_refs[prefixed_alias] = prefixed_alias
    state.joined_tables |= right_state.joined_tables


def _apply_derive_state(state: PlanState, derived: DerivedColumnStep, dictionary: dict[str, Any]) -> None:
    if derived.alias in state.output_refs:
        raise ValueError(f"Derived column alias {derived.alias} is already defined.")
    validate_function_call(derived.function, [argument.model_dump(mode="json") for argument in derived.arguments])
    for argument in derived.arguments:
        _validate_argument_ref(argument, state, dictionary)
    if derived.window:
        for item in derived.window.partition_by:
            _validate_argument_ref(FunctionArgument(type=item.type, value=item.value), state, dictionary)
        for item in derived.window.order_by:
            _validate_ref_available(str(item.value), "sort", state, dictionary)
    state.output_refs[derived.alias] = derived.alias


def _apply_filter_state(state: PlanState, filter_step: FilterStep, dictionary: dict[str, Any]) -> None:
    _validate_ref_available(filter_step.column, "filter", state, dictionary)


def _apply_project_state(state: PlanState, columns: list[str], operation: str, dictionary: dict[str, Any]) -> None:
    output_refs: dict[str, str] = {}
    for column in columns:
        resolved = resolve_available_ref(column, operation, state, dictionary)
        alias = _output_alias(resolved)
        output_refs[resolved] = alias
        output_refs[alias] = alias
    state.output_refs = output_refs


def _apply_aggregate_state(state: PlanState, stage: AggregateStage, dictionary: dict[str, Any]) -> None:
    output_refs: dict[str, str] = {}
    for column in stage.group_by:
        resolved = resolve_available_ref(column, "group_by", state, dictionary)
        alias = _output_alias(resolved)
        output_refs[resolved] = alias
        output_refs[alias] = alias
    for aggregate in stage.aggregates:
        if aggregate.column == "*":
            if aggregate.function != "count":
                raise ValueError("Only count can aggregate '*'.")
        else:
            if aggregate.function in {"sum", "avg"}:
                resolved = resolve_available_ref(aggregate.column, "aggregate", state, dictionary)
            else:
                resolved = resolve_present_ref(aggregate.column, state)
            if "." in resolved:
                validate_aggregation(resolved, aggregate.function, dictionary)
        output_refs[aggregate.alias] = aggregate.alias
    state.output_refs = output_refs
    state.aggregate_stage_count += 1


def _apply_sort_state(state: PlanState, sort: SortStep, dictionary: dict[str, Any]) -> None:
    resolve_available_ref(sort.column_or_alias, "sort", state, dictionary)


def _validate_argument_ref(argument: FunctionArgument, state: PlanState, dictionary: dict[str, Any]) -> None:
    if argument.type == "column":
        _validate_ref_available(str(argument.value), "select", state, dictionary)
    elif argument.type == "derived":
        if str(argument.value) not in state.output_refs:
            raise ValueError(f"Derived column {argument.value} is not available in this query plan.")


def resolve_available_ref(column: str, operation: str, state: PlanState, dictionary: dict[str, Any]) -> str:
    if "." in column:
        _validate_ref_available(column, operation, state, dictionary)
        return column
    if column in state.output_refs:
        return column
    matches: list[str] = []
    for ref in state.output_refs:
        if "." not in ref:
            continue
        table, name = split_column_ref(ref)
        if name != column:
            continue
        try:
            validate_column(ref, operation, dictionary)
        except ValueError:
            continue
        matches.append(ref)
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Column {column} is ambiguous. Use one of: {', '.join(sorted(matches))}.")
    raise ValueError(f"Column {column} is not available in this query plan.")


def resolve_present_ref(column: str, state: PlanState) -> str:
    if "." in column:
        if column not in state.output_refs:
            raise ValueError(f"Column {column} is not available in this query plan.")
        return column
    if column in state.output_refs:
        return column
    matches = [ref for ref in state.output_refs if ref.endswith(f".{column}")]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Column {column} is ambiguous. Use one of: {', '.join(sorted(matches))}.")
    raise ValueError(f"Column {column} is not available in this query plan.")


def _validate_ref_available(column: str, operation: str, state: PlanState, dictionary: dict[str, Any]) -> None:
    if column not in state.output_refs:
        raise ValueError(f"Column {column} is not available in this query plan.")
    if "." in column:
        validate_column(column, operation, dictionary)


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


def split_column_ref(column: str) -> tuple[str, str]:
    parts = column.split(".", maxsplit=1)
    if len(parts) != 2:
        raise ValueError(f"Expected table.column reference, got: {column}")
    return parts[0], parts[1]


def _needed_node_ids(plan: QueryPlan, target_node_id: str) -> set[str]:
    by_id = {node.node_id: node for node in plan.nodes}
    needed: set[str] = set()
    visiting: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in needed:
            return
        if node_id in visiting:
            raise ValueError("Query plan contains a cycle.")
        visiting.add(node_id)
        try:
            node = by_id[node_id]
        except KeyError as exc:
            raise ValueError(f"Unknown transform node in plan: {node_id}") from exc
        if node.input_node_id:
            visit(node.input_node_id)
        if node.join_query:
            visit(node.join_query.right_node_id)
        visiting.remove(node_id)
        needed.add(node_id)

    visit(target_node_id)
    return needed
