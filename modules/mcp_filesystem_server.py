"""
mcp_filesystem_server.py — Filesystem MCP server for JARVIS Ghost v10.

Exposes filesystem tools via the Model Context Protocol (JSON-RPC 2.0 over stdio).
Can be run as a standalone script or imported safely (no side effects).
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Optional PDF support
try:
    from pypdf import PdfReader

    _HAS_PYPDF = True
except Exception:  # noqa: BLE001
    PdfReader = None  # type: ignore[misc,assignment]
    _HAS_PYPDF = False

# --------------------------------------------------------------------------- #
# Tool implementations
# --------------------------------------------------------------------------- #

def list_directory(path: str) -> Dict[str, Any]:
    """List entries in a directory.

    Args:
        path: Directory path to list.

    Returns:
        Dict with ``success`` bool and ``entries`` list, or ``error`` message.
    """
    try:
        target = Path(path).resolve()
        if not target.exists():
            return {"success": False, "error": f"Path does not exist: {path}"}
        if not target.is_dir():
            return {"success": False, "error": f"Not a directory: {path}"}

        entries: List[Dict[str, Any]] = []
        for item in target.iterdir():
            try:
                stat = item.stat()
                entries.append(
                    {
                        "name": item.name,
                        "path": str(item),
                        "is_file": item.is_file(),
                        "is_dir": item.is_dir(),
                        "size": stat.st_size,
                        "modified": stat.st_mtime,
                    }
                )
            except OSError as exc:
                entries.append(
                    {
                        "name": item.name,
                        "path": str(item),
                        "is_file": False,
                        "is_dir": False,
                        "size": 0,
                        "modified": 0,
                        "error": str(exc),
                    }
                )

        return {"success": True, "entries": entries}
    except PermissionError as exc:
        logger.warning("Permission denied listing %s: %s", path, exc)
        return {"success": False, "error": f"Permission denied: {exc}"}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error listing %s", path)
        return {"success": False, "error": str(exc)}


def search_files(query: str, paths: List[str]) -> Dict[str, Any]:
    """Search for files matching a glob pattern across given paths.

    Args:
        query: Glob pattern (e.g. ``*.py``).
        paths: List of directory or file paths to search.

    Returns:
        Dict with ``success`` bool and ``matches`` list.
    """
    matches: List[Dict[str, Any]] = []
    try:
        for raw in paths:
            base = Path(raw).resolve()
            if not base.exists():
                continue
            if base.is_file():
                if fnmatch.fnmatch(base.name, query):
                    matches.append({"path": str(base), "name": base.name})
                continue
            for root, _dirs, files in os.walk(base):
                for filename in files:
                    if fnmatch.fnmatch(filename, query):
                        fp = Path(root) / filename
                        matches.append({"path": str(fp), "name": filename})
        return {"success": True, "matches": matches}
    except PermissionError as exc:
        logger.warning("Permission denied during search: %s", exc)
        return {"success": False, "error": f"Permission denied: {exc}", "matches": matches}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Search error")
        return {"success": False, "error": str(exc), "matches": matches}


def read_file(path: str, max_bytes: int = 1_048_576) -> Dict[str, Any]:
    """Read a text file and return its contents.

    Args:
        path: File path.
        max_bytes: Maximum bytes to read (default 1 MiB).

    Returns:
        Dict with ``success``, ``content``, and optionally ``truncated``.
    """
    try:
        target = Path(path).resolve()
        if not target.exists():
            return {"success": False, "error": f"File not found: {path}"}
        if target.is_dir():
            return {"success": False, "error": f"Path is a directory: {path}"}

        size = target.stat().st_size
        truncated = False
        if size > max_bytes:
            truncated = True

        with target.open("r", encoding="utf-8", errors="replace") as fh:
            content = fh.read(max_bytes) if max_bytes else fh.read()

        return {
            "success": True,
            "content": content,
            "truncated": truncated,
            "size": size,
        }
    except PermissionError as exc:
        logger.warning("Permission denied reading %s: %s", path, exc)
        return {"success": False, "error": f"Permission denied: {exc}"}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error reading %s", path)
        return {"success": False, "error": str(exc)}


def read_pdf(path: str, max_pages: Optional[int] = None) -> Dict[str, Any]:
    """Extract text from a PDF file.

    Args:
        path: Path to the PDF.
        max_pages: Maximum pages to extract (None = all).

    Returns:
        Dict with ``success`` and ``content``.
    """
    if not _HAS_PYPDF:
        return {
            "success": False,
            "error": "pypdf is not installed. Install it with: pip install pypdf",
        }

    try:
        target = Path(path).resolve()
        if not target.exists():
            return {"success": False, "error": f"File not found: {path}"}

        reader = PdfReader(str(target))
        pages = reader.pages
        total = len(pages)
        limit = max_pages if max_pages is not None else total
        texts: List[str] = []

        for i, page in enumerate(pages[:limit]):
            try:
                text = page.extract_text()
                if text:
                    texts.append(f"--- Page {i + 1} ---\n{text}")
            except Exception as exc:  # noqa: BLE001
                texts.append(f"--- Page {i + 1} [ERROR: {exc}] ---")

        return {
            "success": True,
            "content": "\n\n".join(texts),
            "pages_extracted": min(limit, total),
            "total_pages": total,
        }
    except PermissionError as exc:
        logger.warning("Permission denied reading PDF %s: %s", path, exc)
        return {"success": False, "error": f"Permission denied: {exc}"}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error reading PDF %s", path)
        return {"success": False, "error": str(exc)}


# --------------------------------------------------------------------------- #
# MCP protocol helpers
# --------------------------------------------------------------------------- #

TOOLS = [
    {
        "name": "list_directory",
        "description": "List files and directories inside a given path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path to list."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "search_files",
        "description": "Search for files matching a glob pattern across paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Glob pattern, e.g. *.py"},
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of directory or file paths to search.",
                },
            },
            "required": ["query", "paths"],
        },
    },
    {
        "name": "read_file",
        "description": "Read contents of a text file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path to read."},
                "max_bytes": {"type": "integer", "description": "Max bytes to read."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "read_pdf",
        "description": "Extract text from a PDF file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the PDF file."},
                "max_pages": {
                    "type": ["integer", "null"],
                    "description": "Maximum pages to extract (null = all).",
                },
            },
            "required": ["path"],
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
                        "name": "jarvis-filesystem-server",
                        "version": "1.0.0",
                    },
                },
            }
        )
        return

    if method == "notifications/initialized":
        # No response required for notifications
        return

    if method == "tools/list":
        _send_response({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        return

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})
        result: Dict[str, Any]

        if tool_name == "list_directory":
            result = list_directory(arguments.get("path", ""))
        elif tool_name == "search_files":
            result = search_files(
                arguments.get("query", "*"),
                arguments.get("paths", []),
            )
        elif tool_name == "read_file":
            result = read_file(
                arguments.get("path", ""),
                arguments.get("max_bytes", 1_048_576),
            )
        elif tool_name == "read_pdf":
            result = read_pdf(
                arguments.get("path", ""),
                arguments.get("max_pages"),
            )
        else:
            result = {"success": False, "error": f"Unknown tool: {tool_name}"}

        _send_response({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}})
        return

    # Unknown method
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
    logger.info("Filesystem MCP server started on stdio.")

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
