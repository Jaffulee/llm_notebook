from dataclasses import dataclass, field

from audited_agent.tools.base import Tool


@dataclass(frozen=True)
class ToolSuite:
    suite_id: str
    name: str
    description: str
    tools: list[Tool]
    instructions: str
    visibility_note: str
    example_prompts: list[str] = field(default_factory=list)
