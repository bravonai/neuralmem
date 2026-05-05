"""Tests for MCP action router."""
from __future__ import annotations

import pytest

from neuralmem.workflow.mcp_router import MCPActionRouter


class TestMCPActionRouter:
    def test_register_and_list(self):
        router = MCPActionRouter()
        router.register_tool("summarize", lambda text: text[:10], keywords=["summary", "summarize"])
        assert "summarize" in router.list_tools()

    def test_unregister(self):
        router = MCPActionRouter()
        router.register_tool("t1", lambda: None)
        assert router.unregister_tool("t1") is True
        assert router.unregister_tool("t1") is False

    def test_route_match(self):
        router = MCPActionRouter()
        router.register_tool("summarize", lambda text: text[:10], keywords=["summary"])
        router.register_tool("search", lambda query: [], keywords=["search", "find"])

        result = router.route("Please summary this document")
        assert result is not None
        assert result[0] == "summarize"

    def test_route_no_match(self):
        router = MCPActionRouter()
        router.register_tool("summarize", lambda text: text[:10], keywords=["summary"])
        assert router.route("hello world") is None

    def test_route_with_available_tools(self):
        router = MCPActionRouter()
        router.register_tool("a", lambda: None, keywords=["a"])
        router.register_tool("b", lambda: None, keywords=["b"])
        result = router.route("do a thing", available_tools=["a"])
        assert result is not None
        assert result[0] == "a"

    def test_execute_tool(self):
        router = MCPActionRouter()
        router.register_tool("double", lambda x: x * 2, schema={"properties": {"x": {}}})
        result = router.execute_tool("double", {"x": 5})
        assert result == 10

    def test_execute_tool_missing(self):
        router = MCPActionRouter()
        with pytest.raises(ValueError, match="not registered"):
            router.execute_tool("missing", {})

    def test_extract_params(self):
        router = MCPActionRouter()
        schema = {"properties": {"name": {}, "count": {}}}
        params = router._extract_params('name="foo" count=5', schema)
        assert params.get("name") == "foo"
        assert params.get("count") == "5"
