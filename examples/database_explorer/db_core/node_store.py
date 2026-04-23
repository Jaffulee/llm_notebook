from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from examples.database_explorer.db_core.query_plan import QueryTransformNode, compact_transform_summary


class QueryNodeRecord(BaseModel):
    node_id: str = Field(default_factory=lambda: f"qn_{uuid4().hex[:10]}")
    plan_id: str
    parent_node_id: str | None = None
    label: str
    source_tool: str
    arguments: dict[str, Any]
    query_plan: dict[str, Any]
    sql: str
    cte_sql: str
    query_graph: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    persistence: str = "session"

    def model_summary(self) -> dict[str, Any]:
        summary = {
            "node_id": self.node_id,
            "plan_id": self.plan_id,
            "parent_node_id": self.parent_node_id,
            "label": self.label,
            "source_tool": self.source_tool,
            "arguments": self.arguments,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "persistence": self.persistence,
            "query_plan": self.query_plan,
            "sql": self.sql,
            "query_graph": self.query_graph,
        }
        if self.cte_sql != self.sql:
            summary["cte_sql"] = self.cte_sql
        return summary

    def compact_summary(self) -> dict[str, Any]:
        query_plan = self.query_plan if isinstance(self.query_plan, dict) else {}
        latest_node = None
        nodes = query_plan.get("nodes") if isinstance(query_plan, dict) else None
        if isinstance(nodes, list) and nodes:
            latest_node = compact_transform_summary(QueryTransformNode.model_validate(nodes[-1]))
        return {
            "node_id": self.node_id,
            "plan_id": self.plan_id,
            "parent_node_id": self.parent_node_id,
            "label": self.label,
            "source_tool": self.source_tool,
            "arguments": self.arguments,
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "persistence": self.persistence,
            "active_node_id": query_plan.get("active_node_id"),
            "latest_transform": latest_node,
        }


class QueryNodeStore:
    def __init__(self, default_ttl_hours: int | None = None) -> None:
        self._nodes: dict[str, QueryNodeRecord] = {}
        self.default_ttl_hours = default_ttl_hours

    def add(
        self,
        *,
        label: str,
        source_tool: str,
        arguments: dict[str, Any],
        query_plan: dict[str, Any],
        sql: str,
        cte_sql: str,
        query_graph: dict[str, Any],
        parent_node_id: str | None = None,
        ttl_hours: int | None = None,
    ) -> QueryNodeRecord:
        expires_at = self._expiry(ttl_hours)
        record = QueryNodeRecord(
            plan_id=str(query_plan["plan_id"]),
            parent_node_id=parent_node_id,
            label=label,
            source_tool=source_tool,
            arguments=arguments,
            query_plan=query_plan,
            sql=sql,
            cte_sql=cte_sql,
            query_graph=query_graph,
            expires_at=expires_at,
            persistence="ttl" if expires_at else "session",
        )
        self._nodes[record.node_id] = record
        return record

    def get(self, node_id: str) -> QueryNodeRecord:
        self.prune_expired()
        try:
            return self._nodes[node_id]
        except KeyError as exc:
            raise ValueError(f"Unknown query node: {node_id}") from exc

    def all(self) -> list[QueryNodeRecord]:
        self.prune_expired()
        return list(self._nodes.values())

    def latest_for_plan(self, plan_id: str) -> QueryNodeRecord | None:
        self.prune_expired()
        matches = [node for node in self._nodes.values() if node.plan_id == plan_id]
        if not matches:
            return None
        return max(matches, key=lambda node: node.created_at)

    def search(self, query: str) -> list[QueryNodeRecord]:
        self.prune_expired()
        normalized = query.lower()
        results = []
        for node in self._nodes.values():
            haystack = " ".join(
                [
                    node.label,
                    node.source_tool,
                    node.sql,
                    node.cte_sql,
                    str(node.arguments),
                ]
            ).lower()
            if normalized in haystack:
                results.append(node)
        return results

    def prune_expired(self) -> None:
        now = datetime.now(UTC)
        expired = [
            node_id
            for node_id, node in self._nodes.items()
            if node.expires_at is not None and node.expires_at <= now
        ]
        for node_id in expired:
            del self._nodes[node_id]

    def _expiry(self, ttl_hours: int | None) -> datetime | None:
        ttl = ttl_hours if ttl_hours is not None else self.default_ttl_hours
        if ttl is None:
            return None
        return datetime.now(UTC) + timedelta(hours=max(1, ttl))
