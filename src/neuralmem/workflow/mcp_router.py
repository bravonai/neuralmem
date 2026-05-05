"""MCP Action Router — route memory content to MCP tool calls."""
from __future__ import annotations

import logging
from typing import Any, Callable

_logger = logging.getLogger(__name__)


class MCPActionRouter:
    """Routes memory content to registered MCP tools based on keyword matching."""

    def __init__(self, mcp_server: Any | None = None) -> None:
        self._tools: dict[str, dict[str, Any]] = {}
        self._mcp_server = mcp_server

    # ------------------------------------------------------------------ #
    # Registration
    # ------------------------------------------------------------------ #
    def register_tool(
        self,
        tool_name: str,
        handler: Callable,
        schema: dict[str, Any] | None = None,
        keywords: list[str] | None = None,
    ) -> None:
        """Register an MCP tool with optional keyword triggers."""
        self._tools[tool_name] = {
            "handler": handler,
            "schema": schema or {},
            "keywords": [k.lower() for k in (keywords or [])],
        }
        _logger.info("Registered MCP tool %s with keywords %s", tool_name, keywords)

    def unregister_tool(self, tool_name: str) -> bool:
        return self._tools.pop(tool_name, None) is not None

    def list_tools(self) -> list[str]:
        return list(self._tools.keys())

    # ------------------------------------------------------------------ #
    # Routing
    # ------------------------------------------------------------------ #
    def route(
        self,
        memory_content: str,
        available_tools: list[str] | None = None,
    ) -> tuple[str, dict[str, Any]] | None:
        """Select the best tool for the given memory content.

        Returns (tool_name, params) or None if no match.
        """
        candidates = available_tools or list(self._tools.keys())
        content_lower = memory_content.lower()

        best_tool: str | None = None
        best_score = 0

        for tool_name in candidates:
            info = self._tools.get(tool_name)
            if not info:
                continue
            score = sum(1 for kw in info["keywords"] if kw in content_lower)
            if score > best_score:
                best_score = score
                best_tool = tool_name

        if best_tool is None:
            return None

        params = self._extract_params(memory_content, self._tools[best_tool]["schema"])
        return best_tool, params

    def execute_tool(self, tool_name: str, params: dict[str, Any]) -> Any:
        """Execute a registered tool with the given parameters."""
        info = self._tools.get(tool_name)
        if not info:
            raise ValueError(f"Tool {tool_name} not registered")
        handler = info["handler"]
        return handler(**params)

    # ------------------------------------------------------------------ #
    # Parameter extraction
    # ------------------------------------------------------------------ #
    @staticmethod
    def _extract_params(content: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Naive parameter extraction from content based on schema keys.

        Looks for key=value patterns or just returns empty dict.
        """
        params: dict[str, Any] = {}
        for key in schema.get("properties", {}).keys():
            # Try key="value" or key=value patterns
            import re

            pattern = rf'{key}[\s]*=[\s]*["\']?([^"\'\s,]+)'
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                params[key] = match.group(1)
        return params
