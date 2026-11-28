from __future__ import annotations

from typing import Any, Iterable

from app.schemas import ToolCallResult
from app.tools.base import AgentRuntimeContext, BaseTool


class ToolRegistry:
    """Adding a tool only requires registering another BaseTool instance."""

    def __init__(self, tools: Iterable[BaseTool]) -> None:
        tool_list = list(tools)
        self._tools = {tool.name: tool for tool in tool_list}
        if len(self._tools) != len(tool_list):
            raise ValueError("Tool names must be unique")

    @property
    def specifications(self) -> list[dict[str, Any]]:
        return [tool.specification() for tool in self._tools.values()]

    def execute(
        self,
        name: str,
        context: AgentRuntimeContext,
        arguments: dict[str, Any],
    ) -> ToolCallResult:
        tool = self._tools.get(name)
        if not tool:
            return ToolCallResult(tool=name, success=False, error=f"Unknown tool: {name}")
        try:
            data = tool.execute(context, **arguments)
            return ToolCallResult(tool=name, success=True, data=data)
        except Exception as error:
            return ToolCallResult(tool=name, success=False, error=str(error))
