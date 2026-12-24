"""Official MCP Python SDK client bridge (Streamable HTTP + Bearer auth).

The Genie AI agent ALWAYS communicates with the Twiggy MCP server through this
client over `/mcp` — never by directly calling internal commerce services.
"""

import json
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

logger = logging.getLogger(__name__)


class TwiggyMCPClient:
    """Per-user authenticated MCP session wrapper using Streamable HTTP."""

    def __init__(self, mcp_url: str, bearer_token: str, timeout_seconds: float = 30.0) -> None:
        self.mcp_url = mcp_url
        self.bearer_token = bearer_token
        self.timeout_seconds = timeout_seconds

    @asynccontextmanager
    async def connect(self) -> AsyncIterator["ConnectedMCPSession"]:
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        async with streamablehttp_client(
            url=self.mcp_url,
            headers=headers,
            timeout=float(self.timeout_seconds),
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield ConnectedMCPSession(session)


class ConnectedMCPSession:
    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def list_tools(self) -> List[Dict[str, Any]]:
        result = await self._session.list_tools()
        tools: List[Dict[str, Any]] = []
        for tool in result.tools:
            tools.append(
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "inputSchema": getattr(tool, "inputSchema", None)
                    or getattr(tool, "input_schema", None)
                    or {"type": "object", "properties": {}},
                }
            )
        return tools

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        result = await self._session.call_tool(name, arguments=arguments)

        structured = getattr(result, "structuredContent", None)
        is_error = bool(getattr(result, "isError", False))
        if structured is not None:
            return {"is_error": is_error, "result": structured}

        # Fallback: parse text content JSON returned by MCP tool
        texts: List[str] = []
        for block in getattr(result, "content", None) or []:
            text = getattr(block, "text", None)
            if text is not None:
                texts.append(text)
        joined = "\n".join(texts).strip()
        try:
            parsed = json.loads(joined) if joined else {}
        except json.JSONDecodeError:
            parsed = {"raw_text": joined}
        return {"is_error": is_error, "result": parsed}
