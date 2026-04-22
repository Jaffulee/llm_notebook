from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from examples.database_explorer.db_core.config import max_query_limit, strict_aggregation_validation, user_max_rows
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
AggregateFunction = Literal["sum", "avg", "min", "max", "count", "count_distinct"]
SortDirection = Literal["asc", "desc"]
FunctionArgumentType = Literal["column", "derived", "literal", "number"]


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
    from_table: str
    to_table: str
    join_sql: str


class QueryPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"qp_{uuid4().hex[:10]}")
    question: str
    base_table: str
    join_template: str | None = None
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


class QueryPlanStore:
    def __init__(self) -> None:
        self._plans: dict[str, QueryPlan] = {}

    def create(self, question: str, base_table: str, join_template: str | None = None) -> QueryPlan:
        validate_base_table(base_table)
        if join_template and join_template not in relationship_templates():
            raise ValueError(f"Unknown join template: {join_template}")
        plan = QueryPlan(question=question, base_table=base_table, join_template=join_template)
        self._plans[plan.plan_id] = plan.model_copy(deep=True)
        return plan

    def get(self, plan_id: str) -> QueryPlan:
        try:
            return self._plans[plan_id].model_copy(deep=True)
        except KeyError as exc:
            raise ValueError(f"Unknown query plan: {plan_id}") from exc

    def save(self, plan: QueryPlan) -> QueryPlan:
        validate_plan(plan)
        self._plans[plan.plan_id] = plan.model_copy(deep=True)
        return plan


def validate_base_table(table: str) -> None:
    table_metadata(table)


def validate_plan(plan: QueryPlan) -> None:
    dictionary = load_data_dictionary()
    validate_base_table(plan.base_table)
    if plan.join_template:
        template = relationship_templates(dictionary)[plan.join_template]
        allowed_tables = set(template["allowed_tables"])
    else:
        allowed_tables = {plan.base_table}
    valid_edges = {(edge["from_table"], edge["to_table"], edge["join_sql"]) for edge in relationship_edges(dictionary)}
    for join in plan.joins:
        validate_base_table(join.to_table)
        if (join.from_table, join.to_table, join.join_sql) not in valid_edges:
            raise ValueError(f"Join {join.from_table} -> {join.to_table} is not a validated relationship.")
        if join.from_table not in allowed_tables:
            raise ValueError(f"Join source table {join.from_table} is not available in this query plan.")
        allowed_tables.add(join.to_table)

    derived_aliases: set[str] = set()
    for derived in plan.derived_columns:
        if derived.alias in derived_aliases:
            raise ValueError(f"Derived column alias {derived.alias} is already defined.")
        validate_function_call(derived.function, [argument.model_dump(mode="json") for argument in derived.arguments])
        for argument in derived.arguments:
            if argument.type == "column":
                _validate_plan_column_exists(str(argument.value), allowed_tables, dictionary)
            elif argument.type == "derived" and str(argument.value) not in derived_aliases:
                raise ValueError(f"Derived column {argument.value} is not available yet.")
        derived_aliases.add(derived.alias)

    for column in plan.selected_columns:
        _validate_plan_column_or_derived(column, "select", allowed_tables, dictionary, derived_aliases)
    for item in plan.filters:
        operation = "filter"
        _validate_plan_column_or_derived(item.column, operation, allowed_tables, dictionary, derived_aliases)
    projected_refs = set(derived_aliases)
    stages = plan.aggregate_stages or [AggregateStage(group_by=plan.group_by, aggregates=plan.aggregates)]
    for stage in stages:
        for column in stage.group_by:
            _validate_plan_column_or_expression(column, "group_by", allowed_tables, dictionary, projected_refs)
        for aggregate in stage.aggregates:
            _validate_aggregate_column(aggregate, allowed_tables, dictionary, projected_refs)
        if stage.aggregates:
            projected_refs = _stage_output_refs(stage)
    for derived in plan.post_aggregate_derived_columns:
        if derived.alias in projected_refs:
            raise ValueError(f"Derived column alias {derived.alias} is already defined.")
        validate_function_call(derived.function, [argument.model_dump(mode="json") for argument in derived.arguments])
        for argument in derived.arguments:
            if argument.type in {"column", "derived"} and str(argument.value) not in projected_refs:
                raise ValueError(f"Column or alias {argument.value} is not available after aggregation.")
        projected_refs.add(derived.alias)
    for item in plan.post_aggregate_filters:
        if item.column not in projected_refs:
            raise ValueError(f"Column or alias {item.column} is not available after aggregation/window derivation.")


def allowed_tables_for_plan(plan: QueryPlan, dictionary: dict | None = None) -> set[str]:
    data = dictionary or load_data_dictionary()
    if plan.join_template:
        template = relationship_templates(data)[plan.join_template]
        allowed = set(template["allowed_tables"])
    else:
        allowed = {plan.base_table}
    for join in plan.joins:
        allowed.add(join.to_table)
    return allowed


def available_join_targets(plan: QueryPlan, dictionary: dict | None = None) -> list[dict[str, str]]:
    data = dictionary or load_data_dictionary()
    allowed = allowed_tables_for_plan(plan, data)
    targets: list[dict[str, str]] = []
    for edge in relationship_edges(data):
        if edge["from_table"] in allowed and edge["to_table"] not in allowed:
            targets.append(edge)
    return targets


def resolve_column_ref(
    column: str, operation: str, allowed_tables: set[str], dictionary: dict | None = None
) -> str:
    data = dictionary or load_data_dictionary()
    if "." in column:
        _validate_plan_column(column, operation, allowed_tables, data)
        return column

    matches: list[str] = []
    for table in sorted(allowed_tables):
        table_info = data["tables"].get(table, {})
        if column not in table_info.get("columns", {}):
            continue
        column_ref = f"{table}.{column}"
        try:
            validate_column(column_ref, operation, data)
        except ValueError:
            continue
        matches.append(column_ref)

    if len(matches) == 1:
        return matches[0]
    if matches:
        choices = ", ".join(matches)
        raise ValueError(f"Column {column} is ambiguous. Use one of: {choices}.")
    available = ", ".join(_available_column_refs(operation, allowed_tables, data))
    raise ValueError(
        f"Column {column} is not available for operation {operation}. "
        f"Use a qualified column name from the current plan, such as: {available}."
    )


def _validate_plan_column(
    column: str, operation: str, allowed_tables: set[str], dictionary: dict
) -> None:
    table = column.split(".", maxsplit=1)[0]
    if table not in allowed_tables:
        raise ValueError(f"Column {column} is not available in this query plan.")
    validate_column(column, operation, dictionary)


def _validate_plan_column_or_derived(
    column: str, operation: str, allowed_tables: set[str], dictionary: dict, derived_aliases: set[str]
) -> None:
    if column in derived_aliases:
        return
    _validate_plan_column(column, operation, allowed_tables, dictionary)


def _validate_plan_column_or_expression(
    column: str, operation: str, allowed_tables: set[str], dictionary: dict, projected_refs: set[str]
) -> None:
    if column in projected_refs:
        return
    try:
        _validate_plan_column(column, operation, allowed_tables, dictionary)
    except ValueError:
        if "." not in column and column.replace("_", "").isalnum() and column[0].isalpha():
            return
        raise


def _validate_aggregate_column(
    aggregate: AggregateStep, allowed_tables: set[str], dictionary: dict, projected_refs: set[str]
) -> None:
    if aggregate.column == "*":
        if aggregate.function != "count":
            raise ValueError("Only count can aggregate '*'.")
        return
    if aggregate.column in projected_refs:
        return
    try:
        if strict_aggregation_validation():
            _validate_plan_column(aggregate.column, "aggregate", allowed_tables, dictionary)
            validate_aggregation(aggregate.column, aggregate.function, dictionary)
        else:
            _validate_plan_column_exists(aggregate.column, allowed_tables, dictionary)
    except ValueError:
        if "." not in aggregate.column and aggregate.column.replace("_", "").isalnum() and aggregate.column[0].isalpha():
            return
        raise


def _stage_output_refs(stage: AggregateStage) -> set[str]:
    refs: set[str] = set()
    for column in stage.group_by:
        refs.add(column)
        refs.add(column.rsplit(".", maxsplit=1)[-1])
    for aggregate in stage.aggregates:
        refs.add(aggregate.alias)
    return refs


def _validate_plan_column_exists(column: str, allowed_tables: set[str], dictionary: dict) -> None:
    table, name = column.split(".", maxsplit=1)
    if table not in allowed_tables:
        raise ValueError(f"Column {column} is not available in this query plan.")
    if name not in dictionary["tables"].get(table, {}).get("columns", {}):
        raise ValueError(f"Unknown column: {column}")


def _available_column_refs(operation: str, allowed_tables: set[str], dictionary: dict) -> list[str]:
    refs: list[str] = []
    for table in sorted(allowed_tables):
        table_info = dictionary["tables"].get(table, {})
        for column, metadata in sorted(table_info.get("columns", {}).items()):
            if operation in metadata.get("allowed_operations", []):
                refs.append(f"{table}.{column}")
    return refs[:12]
