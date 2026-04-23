from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from audited_agent.visibility import ToolResult


class ToolMetadata(BaseModel):
    name: str
    short_description: str
    full_description: str
    args_schema: dict[str, Any]
    return_schema: dict[str, Any]
    side_effects: str = "none"
    visibility_model: str
    examples: list[dict[str, Any]] = Field(default_factory=list)
    output_examples: list[dict[str, Any]] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    group: str
    read_only: bool = True
    exposed_to_model: bool = True
    auto_context: bool = True
    exposed_to_ui: bool = True
    exposed_to_cli: bool = False
    requires_successful_tools: list[str] = Field(default_factory=list)
    requires_any_successful_tool: list[str] = Field(default_factory=list)
    requires_artifact_kinds: list[str] = Field(default_factory=list)
    streaming_supported: bool = False
    nested_tools: list[str] = Field(default_factory=list)
    ui_renderer_hint: str | None = None


class Tool(ABC):
    metadata: ToolMetadata

    @abstractmethod
    def run(self, arguments: dict[str, Any]) -> ToolResult:
        raise NotImplementedError

    def summary(self, *, model_context: bool = False) -> dict[str, Any]:
        def compact_schema(schema: dict[str, Any]) -> dict[str, Any]:
            if not isinstance(schema, dict):
                return {}
            properties = schema.get("properties", {})
            compact_properties: dict[str, Any] = {}
            if isinstance(properties, dict):
                for name, prop in properties.items():
                    if not isinstance(prop, dict):
                        compact_properties[name] = {"type": type(prop).__name__}
                        continue
                    entry: dict[str, Any] = {}
                    if "type" in prop:
                        entry["type"] = prop["type"]
                    if "description" in prop:
                        entry["description"] = prop["description"]
                    if "items" in prop and isinstance(prop["items"], dict) and "type" in prop["items"]:
                        entry["items"] = {"type": prop["items"]["type"]}
                    if "enum" in prop:
                        entry["enum"] = prop["enum"]
                    compact_properties[name] = entry
            compact: dict[str, Any] = {
                "type": schema.get("type"),
                "properties": compact_properties,
            }
            required = schema.get("required")
            if required:
                compact["required"] = required
            return compact

        summary: dict[str, Any] = {
            "name": self.metadata.name,
            "group": self.metadata.group,
            "short_description": self.metadata.short_description,
            "args_schema": compact_schema(self.metadata.args_schema),
            "return_schema": compact_schema(self.metadata.return_schema),
        }
        if model_context:
            summary["args_schema"] = self.metadata.args_schema
            summary["return_schema"] = self.metadata.return_schema
            summary["full_description"] = self.metadata.full_description
            summary["visibility_model"] = self.metadata.visibility_model
            if self.metadata.examples:
                summary["examples"] = self.metadata.examples
            if self.metadata.output_examples:
                summary["output_examples"] = self.metadata.output_examples
            if self.metadata.requires_successful_tools:
                summary["requires_successful_tools"] = self.metadata.requires_successful_tools
            if self.metadata.requires_any_successful_tool:
                summary["requires_any_successful_tool"] = self.metadata.requires_any_successful_tool
            if self.metadata.requires_artifact_kinds:
                summary["requires_artifact_kinds"] = self.metadata.requires_artifact_kinds
            return summary
        summary.update(
            {
                "visibility_model": self.metadata.visibility_model,
                "read_only": self.metadata.read_only,
                "ui_renderer_hint": self.metadata.ui_renderer_hint,
                "requires_successful_tools": self.metadata.requires_successful_tools,
                "requires_any_successful_tool": self.metadata.requires_any_successful_tool,
                "requires_artifact_kinds": self.metadata.requires_artifact_kinds,
            }
        )
        return summary
