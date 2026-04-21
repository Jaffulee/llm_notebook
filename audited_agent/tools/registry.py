from audited_agent.tools.base import Tool


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        self._tools[tool.metadata.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def summaries(
        self, group: str | None = None, *, model_context: bool = False
    ) -> list[dict[str, object]]:
        tools = self._tools.values()
        if group:
            tools = [tool for tool in tools if tool.metadata.group == group]
        return [tool.summary(model_context=model_context) for tool in tools]

    def full_metadata(self, name: str) -> dict[str, object] | None:
        tool = self.get(name)
        if tool is None:
            return None
        return tool.metadata.model_dump(mode="json")
