from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from audited_agent.artifacts import ArtifactRecord, ArtifactStore
from audited_agent.blocks import Block, EvidenceBlock, ProgressSummaryBlock, StatusBlock, utc_now


class SessionEvent(BaseModel):
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class SessionStore:
    def __init__(self) -> None:
        self.blocks: list[Block] = []
        self.events: list[SessionEvent] = []
        self.artifacts = ArtifactStore()
        self.stopped: bool = False

    def add_block(self, block: Block) -> Block:
        self.blocks.append(block)
        self.add_event("block_created", {"block_id": block.block_id, "block_type": block.block_type})
        return block

    def add_event(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        self.events.append(SessionEvent(event_type=event_type, payload=payload or {}))

    def evidence_blocks(self) -> list[EvidenceBlock]:
        return [block for block in self.blocks if isinstance(block, EvidenceBlock)]

    def get_evidence(self, block_id: str) -> EvidenceBlock | None:
        for block in self.evidence_blocks():
            if block.block_id == block_id:
                return block
        return None

    def mark_evidence_final(self, evidence_ids: list[str]) -> list[str]:
        marked: list[str] = []
        for evidence_id in evidence_ids:
            evidence = self.get_evidence(evidence_id)
            if evidence is None:
                continue
            if evidence.final_evidence_support:
                continue
            evidence.final_evidence_support = True
            marked.append(evidence_id)
        self.add_event("evidence_flagged", {"evidence_ids": marked})
        return marked

    def unmark_evidence_final(self, evidence_ids: list[str]) -> list[str]:
        unmarked: list[str] = []
        for evidence_id in evidence_ids:
            evidence = self.get_evidence(evidence_id)
            if evidence is None:
                continue
            if not evidence.final_evidence_support:
                continue
            evidence.final_evidence_support = False
            unmarked.append(evidence_id)
        self.add_event("evidence_unflagged", {"evidence_ids": unmarked})
        return unmarked

    def stop(self) -> None:
        self.stopped = True
        self.add_block(StatusBlock(content="The loop was stopped by the user.", level="warning"))

    def reset(self) -> None:
        self.blocks.clear()
        self.events.clear()
        self.artifacts.clear()
        self.stopped = False

    def add_artifact(self, artifact: ArtifactRecord) -> ArtifactRecord:
        stored = self.artifacts.add(artifact)
        self.add_event(
            "artifact_created",
            {
                "artifact_id": stored.artifact_id,
                "artifact_kind": stored.artifact_kind,
                "source_tool": stored.source_tool,
                "evidence_id": stored.evidence_id,
            },
        )
        return stored

    def model_context_blocks(self) -> list[dict[str, Any]]:
        context: list[dict[str, Any]] = []
        for block in self.blocks:
            if isinstance(block, ProgressSummaryBlock):
                context.append(
                    {
                        "block_id": block.block_id,
                        "block_type": block.block_type,
                        "content": block.content,
                    }
                )
                continue
            if isinstance(block, EvidenceBlock):
                compact = block.context.get("model_visible_compact")
                context.append(
                    {
                        "block_id": block.block_id,
                        "block_type": block.block_type,
                        "tool_name": block.tool_name,
                        "model_visible": compact or block.context.get("model_visible", {}),
                        "context_projection": "compact" if compact else "full",
                        "visibility_note": block.context.get("visibility_note"),
                    }
                )
                continue
            context.append(block.model_dump(mode="json", exclude={"raw_output"}))
        return context

    def model_context_artifacts(self) -> list[dict[str, Any]]:
        return [artifact.model_summary() for artifact in self.artifacts.all()]
