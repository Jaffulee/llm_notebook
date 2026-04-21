from typing import Any

from pydantic import BaseModel, Field

from audited_agent.artifacts import ArtifactRecord


class VisibilityPartition(BaseModel):
    displayed_text: str
    user_visible: dict[str, Any] = Field(default_factory=dict)
    model_visible: dict[str, Any] = Field(default_factory=dict)
    raw_output: dict[str, Any] = Field(default_factory=dict)
    hidden_from_all: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    displayed_text: str
    user_visible: dict[str, Any] = Field(default_factory=dict)
    model_visible: dict[str, Any] = Field(default_factory=dict)
    model_visible_compact: dict[str, Any] = Field(default_factory=dict)
    raw_output: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[ArtifactRecord] = Field(default_factory=list)
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.error is None
