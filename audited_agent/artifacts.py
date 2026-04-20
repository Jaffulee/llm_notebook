from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from audited_agent.blocks import new_block_id, utc_now


class ArtifactRecord(BaseModel):
    artifact_id: str = Field(default_factory=lambda: new_block_id("art"))
    artifact_kind: str
    title: str
    summary: str
    source_tool: str | None = None
    evidence_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)
    model_visible: dict[str, Any] = Field(default_factory=dict)
    user_visible: dict[str, Any] = Field(default_factory=dict)
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

    def model_summary(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "artifact_kind": self.artifact_kind,
            "title": self.title,
            "summary": self.summary,
            "source_tool": self.source_tool,
            "evidence_id": self.evidence_id,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
            "model_visible": self.model_visible,
            "tags": self.tags,
        }


class ArtifactStore:
    def __init__(self) -> None:
        self._artifacts: list[ArtifactRecord] = []

    def add(self, artifact: ArtifactRecord) -> ArtifactRecord:
        self._artifacts.append(artifact)
        return artifact

    def all(self) -> list[ArtifactRecord]:
        return list(self._artifacts)

    def kinds(self) -> set[str]:
        return {artifact.artifact_kind for artifact in self._artifacts}

    def search(self, query: str) -> list[ArtifactRecord]:
        needle = query.lower().strip()
        if not needle:
            return self.all()
        matches: list[ArtifactRecord] = []
        for artifact in self._artifacts:
            haystack = " ".join(
                [
                    artifact.title,
                    artifact.summary,
                    artifact.artifact_kind,
                    " ".join(artifact.tags),
                    str(artifact.metadata),
                    str(artifact.model_visible),
                ]
            ).lower()
            if needle in haystack:
                matches.append(artifact)
        return matches

    def clear(self) -> None:
        self._artifacts.clear()
