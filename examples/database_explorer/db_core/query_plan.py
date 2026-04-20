from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator

from examples.database_explorer.db_core.config import max_query_limit
from examples.database_explorer.db_core.data_dictionary import (
    load_data_dictionary,
    relationship_templates,
    table_metadata,
    validate_aggregation,
    validate_column,
)


FilterOperator = Literal["=", "!=", ">", ">=", "<", "<=", "contains"]
AggregateFunction = Literal["sum", "avg", "min", "max", "count"]
SortDirection = Literal["asc", "desc"]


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


class SortStep(BaseModel):
    column_or_alias: str
    direction: SortDirection = "desc"


class QueryPlan(BaseModel):
    plan_id: str = Field(default_factory=lambda: f"qp_{uuid4().hex[:10]}")
    question: str
    base_table: str
    join_template: str | None = None
    selected_columns: list[str] = Field(default_factory=list)
    filters: list[FilterStep] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    aggregates: list[AggregateStep] = Field(default_factory=list)
    sorts: list[SortStep] = Field(default_factory=list)
    limit: int = 10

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
        self._plans[plan.plan_id] = plan
        return plan

    def get(self, plan_id: str) -> QueryPlan:
        try:
            return self._plans[plan_id]
        except KeyError as exc:
            raise ValueError(f"Unknown query plan: {plan_id}") from exc

    def save(self, plan: QueryPlan) -> QueryPlan:
        validate_plan(plan)
        self._plans[plan.plan_id] = plan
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

    for column in plan.selected_columns:
        _validate_plan_column(column, "select", allowed_tables, dictionary)
    for item in plan.filters:
        operation = "filter"
        _validate_plan_column(item.column, operation, allowed_tables, dictionary)
    for column in plan.group_by:
        _validate_plan_column(column, "group_by", allowed_tables, dictionary)
    for aggregate in plan.aggregates:
        _validate_plan_column(aggregate.column, "aggregate", allowed_tables, dictionary)
        validate_aggregation(aggregate.column, aggregate.function, dictionary)


def _validate_plan_column(
    column: str, operation: str, allowed_tables: set[str], dictionary: dict
) -> None:
    table = column.split(".", maxsplit=1)[0]
    if table not in allowed_tables:
        raise ValueError(f"Column {column} is not available in this query plan.")
    validate_column(column, operation, dictionary)
