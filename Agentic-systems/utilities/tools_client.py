"""MCP client — discovers and connects to local tool servers.

FastMCP 4.x serves the MCP endpoint at /mcp by default; in ECS each tool serves
under its ALB path prefix instead (/sip-char/, /sip-model/, /sip-rag/), which is
what the *_MCP_URL environment variables carry. The tool-specific health-check
routes (/sip/health, /modeling/health, /health) are separate custom routes
registered in each server's mcp_server.py.

Discovery is lazy and re-tried. ECS starts the agent and the tool services
concurrently, so the tool servers are usually still booting when this module is
first imported. Probing once at import time would leave the agent permanently
tool-less while reporting itself healthy, so instead the probe runs on first use
and is retried until it finds something.
"""

import logging
import os
import time

import requests
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)

# Seconds to wait before re-probing after a failed discovery attempt.
_RETRY_INTERVAL_SECONDS = float(os.getenv("MCP_DISCOVERY_RETRY_SECONDS", "30"))

# MCP protocol endpoints (FastMCP 4.x default: /mcp)
_SERVER_CONFIGS = {
    "characterization": {
        "transport": "streamable_http",
        "url": os.getenv("CHARACTERIZATION_MCP_URL", "http://localhost:8100/mcp"),
    },
    "modeling": {
        "transport": "streamable_http",
        "url": os.getenv("MODELING_MCP_URL", "http://localhost:8101/mcp"),
    },
    "rag": {
        "transport": "streamable_http",
        "url": os.getenv("RAG_MCP_URL", "http://localhost:8102/mcp"),
    },
}

# Health-check routes registered by each tool server's mcp_server.py
_HEALTH_URLS = {
    "characterization": os.getenv("CHARACTERIZATION_HEALTH_URL", "http://localhost:8100/sip/health"),
    "modeling":         os.getenv("MODELING_HEALTH_URL",         "http://localhost:8101/modeling/health"),
    "rag":              os.getenv("RAG_HEALTH_URL",              "http://localhost:8102/health"),
}


def _probe_servers() -> dict:
    """Return configs for servers that answer their health-check endpoint."""
    available = {}
    for name, cfg in _SERVER_CONFIGS.items():
        health_url = _HEALTH_URLS[name]
        try:
            resp = requests.get(health_url, timeout=3)
            if resp.status_code < 400:
                available[name] = cfg
                logger.info("MCP server '%s' reachable — health %s OK", name, health_url)
            else:
                logger.warning("MCP server '%s' health returned HTTP %d", name, resp.status_code)
        except Exception as exc:
            logger.warning("MCP server '%s' not reachable (%s)", name, exc)
    return available


def _build_client() -> MultiServerMCPClient | None:
    global _last_available
    available = _probe_servers()
    _last_available = set(available)
    if not available:
        logger.warning("No MCP servers reachable. Agent will run without tools.")
        return None
    return MultiServerMCPClient(available)


_client: MultiServerMCPClient | None = None
_last_attempt: float = 0.0
_last_available: set[str] = set()


def _get_client(force: bool = False) -> MultiServerMCPClient | None:
    """Return the MCP client, (re)discovering servers when we don't have one.

    Once a client exists it is reused. While none exists, discovery is retried
    at most once every _RETRY_INTERVAL_SECONDS so a burst of requests during
    startup doesn't turn into a burst of health probes.

    ``force`` skips that interval for a single deliberate re-probe. Without it,
    a caller retrying inside one turn silently gets None back rather than a
    fresh probe — which is exactly the window that matters, because a rolling
    ECS deploy makes a tool server unreachable for a minute or two.
    """
    global _client, _last_attempt

    if _client is not None:
        return _client

    now = time.monotonic()
    if not force and _last_attempt and (now - _last_attempt) < _RETRY_INTERVAL_SECONDS:
        return None
    _last_attempt = now

    _client = _build_client()
    return _client


def missing_servers() -> list[str]:
    """Configured tool servers that the last probe could not reach.

    Named so a failure can say which service is down rather than "tools".
    Empty when the last probe reached everything, or when none has run yet.
    """
    return sorted(set(_SERVER_CONFIGS) - _last_available)


async def get_tools(force: bool = False) -> list[BaseTool]:
    """Tools from every reachable MCP server; empty when none can be reached.

    ``force`` re-probes even inside the discovery back-off — see _get_client.
    """
    global _client

    client = _get_client(force=force)
    if client is None:
        return []
    try:
        return await client.get_tools()
    except Exception as exc:
        logger.error("Failed to fetch tools from MCP servers: %s", exc, exc_info=True)
        # Drop the client so the next call re-probes; a server may have been
        # replaced by ECS and be reachable again at a new task IP.
        _client = None
        return []


def parse_tool_metadata(tools: list[BaseTool]) -> dict:
    return {
        tool.name: {
            "title": (
                tool.metadata.get("title", "")
                if hasattr(tool, "metadata") and isinstance(tool.metadata, dict)
                else ""
            ),
            "description": getattr(tool, "description", ""),
        }
        for tool in tools
    }
