from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class ResultArtifact(BaseModel):
    result_artifact_id: str = Field(default_factory=lambda: f"res_{uuid4().hex[:10]}")
    evidence_id: str | None = None
    user_question: str
    query_plan_id: str
    generated_sql: str
    source_tables: list[str]
    source_columns: list[str]
    row_count: int
    result_schema: list[dict[str, str]]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    visibility_policy: str = "model_cannot_see_raw_rows"
    tags: list[str] = Field(default_factory=list)


class ResultStore:
    def __init__(self) -> None:
        self._results: dict[str, ResultArtifact] = {}
        self._rows: dict[str, list[dict[str, Any]]] = {}

    def add(self, artifact: ResultArtifact, rows: list[dict[str, Any]] | None = None) -> ResultArtifact:
        self._results[artifact.result_artifact_id] = artifact
        if rows is not None:
            self._rows[artifact.result_artifact_id] = [dict(row) for row in rows]
        return artifact

    def get(self, result_artifact_id: str) -> ResultArtifact:
        try:
            return self._results[result_artifact_id]
        except KeyError as exc:
            raise ValueError(f"Unknown result artifact: {result_artifact_id}") from exc

    def rows(self, result_artifact_id: str) -> list[dict[str, Any]]:
        if result_artifact_id not in self._rows:
            raise ValueError(f"No stored rows are available for result artifact: {result_artifact_id}")
        return [dict(row) for row in self._rows[result_artifact_id]]

    def search(self, query: str) -> list[ResultArtifact]:
        normalized = query.lower()
        results = []
        for artifact in self._results.values():
            haystack = " ".join(
                [
                    artifact.user_question,
                    artifact.generated_sql,
                    " ".join(artifact.source_tables),
                    " ".join(artifact.source_columns),
                    " ".join(artifact.tags),
                ]
            ).lower()
            if normalized in haystack:
                results.append(artifact)
        return results

    def all(self) -> list[ResultArtifact]:
        return list(self._results.values())


def artifact_to_metadata(artifact: ResultArtifact) -> dict[str, Any]:
    return artifact.model_dump(mode="json")
