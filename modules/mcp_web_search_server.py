"""
mcp_web_search_server.py — Web Search MCP server for JARVIS Ghost v10.

Exposes web search tools via the Model Context Protocol (JSON-RPC 2.0 over stdio).
Can be run as a standalone script or imported safely (no side effects).
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Optional search support
try:
    from duckduckgo_search import DDGS

    _HAS_DDGS = True
except Exception:  # noqa: BLE001
    DDGS = None  # type: ignore[misc,assignment]
    _HAS_DDGS = False


# --------------------------------------------------------------------------- #
# Tool implementations
# --------------------------------------------------------------------------- #


def search_web(query: str, max_results: int = 5) -> Dict[str, Any]:
    """Search the web using DuckDuckGo.

    Args:
        query: Search query string.
        max_results: Maximum number of results to return.

    Returns:
        Dict with ``success`` and ``results`` list.
    """
    if not _HAS_DDGS:
        return {
            "success": False,
            "error": "duckduckgo-search is not installed. Install it with: pip install duckduckgo-search",
            "results": [],
        }

    try:
        with DDGS() as ddgs:
            raw = ddgs.text(query, max_results=max_results)

        results: List[Dict[str, str]] = []
        for item in raw:
            results.append(
                {
                    "title": item.get("title", ""),
                    "href": item.get("href", ""),
                    "body": item.get("body", ""),
                }
            )

        return {"success": True, "results": results, "query": query}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Web search failed for query: %s", query)
        return {"success": False, "error": str(exc), "results": []}


def get_news(topic: str, max_results: int = 3) -> Dict[str, Any]:
    """Fetch news articles for a topic using DuckDuckGo News.

    Args:
        topic: News topic or query.
        max_results: Maximum number of articles.

    Returns:
        Dict with ``success`` and ``articles`` list.
    """
    if not _HAS_DDGS:
        return {
            "success": False,
            "error": "duckduckgo-search is not installed. Install it with: pip install duckduckgo-search",
            "articles": [],
        }

    try:
        with DDGS() as ddgs:
            raw = ddgs.news(topic, max_results=max_results)

        articles: List[Dict[str, str]] = []
        for item in raw:
            articles.append(
                {
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "source": item.get("source", ""),
                    "date": item.get("date", ""),
                    "body": item.get("body", ""),
                }
            )

        return {"success": True, "articles": articles, "topic": topic}
    except Exception as exc:  # noqa: BLE001
        logger.exception("News fetch failed for topic: %s", topic)
        return {"success": False, "error": str(exc), "articles": []}


def get_weather(city: str) -> Dict[str, Any]:
    """Fetch weather information for a city via DuckDuckGo.

    Args:
        city: City name.

    Returns:
        Dict with ``success`` and weather details.
    """
    if not _HAS_DDGS:
        return {
            "success": False,
            "error": "duckduckgo-search is not installed. Install it with: pip install duckduckgo-search",
        }

    try:
        with DDGS() as ddgs:
            query = f"weather in {city}"
            raw = ddgs.text(query, max_results=3)

        snippets: List[str] = []
        for item in raw:
            body = item.get("body", "")
            if body:
                snippets.append(body)

        return {
            "success": True,
            "city": city,
            "query": query,
            "snippets": snippets,
        }
    except Exception as exc:  # noqa: BLE001
        logger.exception("Weather fetch failed for city: %s", city)
        return {"success": False, "error": str(exc)}


# --------------------------------------------------------------------------- #
# MCP protocol helpers
# --------------------------------------------------------------------------- #

TOOLS = [
    {
        "name": "search_web",
        "description": "Search the web using DuckDuckGo.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "max_results": {
                    "type": "integer",
                    "description": "Maximum results to return.",
                    "default": 5,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_news",
        "description": "Fetch news articles for a topic.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "News topic or query."},
                "max_results": {
                    "type": "integer",
                    "description": "Maximum articles to return.",
                    "default": 3,
                },
            },
            "required": ["topic"],
        },
    },
    {
        "name": "get_weather",
        "description": "Get weather information for a city.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "City name."},
            },
            "required": ["city"],
        },
    },
]


def _send_response(data: Dict[str, Any]) -> None:
    line = json.dumps(data, ensure_ascii=False)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _handle_request(req: Dict[str, Any]) -> None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params", {})

    if method == "initialize":
        _send_response(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "serverInfo": {
                        "name": "jarvis-web-search-server",
                        "version": "1.0.0",
                    },
                },
            }
        )
        return

    if method == "notifications/initialized":
        return

    if method == "tools/list":
        _send_response({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        return

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        result: Dict[str, Any]

        if tool_name == "search_web":
            result = search_web(
                arguments.get("query", ""),
                arguments.get("max_results", 5),
            )
        elif tool_name == "get_news":
            result = get_news(
                arguments.get("topic", ""),
                arguments.get("max_results", 3),
            )
        elif tool_name == "get_weather":
            result = get_weather(arguments.get("city", ""))
        else:
            result = {"success": False, "error": f"Unknown tool: {tool_name}"}

        _send_response(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(result, ensure_ascii=False),
                        }
                    ]
                },
            }
        )
        return

    _send_response(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    )


def _run_stdio_loop() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logger.info("Web Search MCP server started on stdio.")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("Received invalid JSON: %s", line)
            continue
        _handle_request(req)


if __name__ == "__main__":
    _run_stdio_loop()
