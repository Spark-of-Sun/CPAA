"""Connection to a tool server (MCP over HTTP)."""
from contextlib import asynccontextmanager
from typing import Dict, Optional

import httpx
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client


@asynccontextmanager
async def connect(url: str, headers: Optional[Dict[str, str]] = None):
    async with create_mcp_http_client(headers=headers or None, timeout=httpx.Timeout(30, read=300)) as client:
        async with streamable_http_client(url, http_client=client) as streams:
            yield streams
