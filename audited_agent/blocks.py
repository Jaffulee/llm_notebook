from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_block_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


class NotebookBlock(BaseModel):
    block_id: str
    block_type: str
    created_at: datetime = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UserInputBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("user"))
    block_type: Literal["user_input"] = "user_input"
    content: str


class ProgressSummaryBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("prog"))
    block_type: Literal["progress"] = "progress"
    content: str


class EvidenceBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("ev"))
    block_type: Literal["evidence"] = "evidence"
    tool_name: str
    tool_group: str
    displayed_text: str
    context: dict[str, Any] = Field(default_factory=dict)
    raw_output: dict[str, Any] = Field(default_factory=dict)
    final_evidence_support: bool = False
    intermediate: bool = False
    parent_block_ids: list[str] = Field(default_factory=list)


class ResponseBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("resp"))
    block_type: Literal["response"] = "response"
    content_format: Literal["markdown", "text"] = "markdown"
    content: str
    support_ids: list[str] = Field(default_factory=list)


class ClarificationBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("clar"))
    block_type: Literal["clarification"] = "clarification"
    content: str


class StatusBlock(NotebookBlock):
    block_id: str = Field(default_factory=lambda: new_block_id("status"))
    block_type: Literal["status"] = "status"
    level: Literal["info", "warning", "error"] = "info"
    content: str


Block = (
    UserInputBlock
    | ProgressSummaryBlock
    | EvidenceBlock
    | ResponseBlock
    | ClarificationBlock
    | StatusBlock
)
