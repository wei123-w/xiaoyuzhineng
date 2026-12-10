from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


class McpClient:
    """桌面助手使用的本机 MCP 客户端。"""

    def __init__(self, endpoint: str, token: str, timeout: float = 20.0):
        self.endpoint = endpoint
        self._headers = {"Authorization": f"Bearer {token}"}
        self.timeout = max(3.0, min(float(timeout), 90.0))

    def list_tools(self) -> list[dict[str, Any]]:
        return asyncio.run(self._list_tools())

    async def _list_tools(self) -> list[dict[str, Any]]:
        async with streamablehttp_client(self.endpoint, headers=self._headers, timeout=self.timeout) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                tools = []
                for item in result.tools:
                    if str(item.name) == "prepare_pro_action":
                        continue
                    tools.append({
                        "type": "function",
                        "function": {
                            "name": "mcp__xiaoyu__" + str(item.name),
                            "description": str(item.description or "")[:4000],
                            "parameters": item.inputSchema or {"type": "object", "properties": {}},
                        },
                    })
                return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return asyncio.run(self._call_tool(name, arguments))

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        name = str(name).removeprefix("mcp__xiaoyu__")
        if not name.startswith(("get_", "list_", "search_", "describe_", "prepare_", "cancel_", "retry_")):
            raise ValueError("MCP 工具名称不在允许的桌面助手范围内。")
        arguments = dict(arguments)
        if name == "prepare_geoprocessing_tool":
            arguments["queue_for_pro"] = False
        async with streamablehttp_client(self.endpoint, headers=self._headers, timeout=self.timeout) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                if result.isError:
                    detail = "；".join(str(getattr(item, "text", "")) for item in result.content or [])
                    raise RuntimeError(detail[:1000] or "MCP 工具调用失败。")
                structured = getattr(result, "structuredContent", None)
                if structured is None:
                    structured = getattr(result, "structured_content", None)
                if isinstance(structured, dict):
                    return structured
                content = []
                for item in result.content or []:
                    text = getattr(item, "text", "")
                    if text:
                        content.append(str(text))
                combined = "\n".join(content)
                try:
                    parsed = json.loads(combined)
                    return parsed if isinstance(parsed, dict) else {"result": parsed}
                except json.JSONDecodeError:
                    return {"result": combined}
