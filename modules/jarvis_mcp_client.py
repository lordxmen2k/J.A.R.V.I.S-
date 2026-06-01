"""
jarvis_mcp_client.py — Generic MCP client for JARVIS Ghost v10.

Manages MCP server subprocesses and communicates via JSON-RPC 2.0 over stdio.
Provides safe fallbacks when servers are unavailable.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class MCPClient:
    """Generic MCP client that manages server lifecycles over stdio."""

    def __init__(self) -> None:
        self._servers: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def start_server(
        self,
        name: str,
        command: str,
        args: Optional[List[str]] = None,
        env: Optional[Dict[str, str]] = None,
        timeout: float = 30.0,
    ) -> bool:
        """Start an MCP server subprocess and perform handshake.

        Args:
            name: Logical server name used for later calls.
            command: Executable to run (e.g. ``python``).
            args: Arguments list (e.g. ``["-m", "mcp_filesystem_server"]``).
            env: Optional environment variables dict.
            timeout: Seconds to wait for initialization response.

        Returns:
            True if the server started and initialized successfully.
        """
        with self._lock:
            if name in self._servers:
                logger.warning("MCP server '%s' already running; skipping start.", name)
                return True

        args = args or []
        try:
            proc = subprocess.Popen(
                [command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                bufsize=1,
            )
        except FileNotFoundError:
            logger.error("Command not found: %s", command)
            return False
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to start MCP server '%s': %s", name, exc)
            return False

        # Handshake
        init_request = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "jarvis-mcp-client", "version": "1.0.0"},
            },
        }

        try:
            self._send_raw(proc, init_request)
            response = self._recv_raw(proc, timeout=timeout)
            if response is None or "result" not in response:
                logger.error("MCP server '%s' initialization failed: %s", name, response)
                self._terminate(proc)
                return False

            # Initialized notification
            self._send_raw(
                proc,
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                },
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("MCP handshake with '%s' failed: %s", name, exc)
            self._terminate(proc)
            return False

        with self._lock:
            self._servers[name] = {
                "process": proc,
                "capabilities": response.get("result", {}).get("capabilities", {}),
            }

        logger.info("MCP server '%s' started successfully.", name)
        return True

    def stop_server(self, name: str) -> bool:
        """Gracefully stop a running MCP server."""
        with self._lock:
            entry = self._servers.pop(name, None)
        if entry is None:
            logger.warning("MCP server '%s' not found; cannot stop.", name)
            return False

        self._terminate(entry["process"])
        logger.info("MCP server '%s' stopped.", name)
        return True

    def stop_all(self) -> None:
        """Stop all managed MCP servers."""
        with self._lock:
            names = list(self._servers.keys())
        for name in names:
            self.stop_server(name)

    # ------------------------------------------------------------------ #
    # Tool operations
    # ------------------------------------------------------------------ #
    def list_tools(self, server_name: str, timeout: float = 30.0) -> List[Dict[str, Any]]:
        """List available tools from the named server.

        Returns:
            List of tool descriptor dicts, or empty list on failure.
        """
        proc = self._get_process(server_name)
        if proc is None:
            return []

        request = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/list",
            "params": {},
        }

        try:
            self._send_raw(proc, request)
            response = self._recv_raw(proc, timeout=timeout)
            if response and "result" in response:
                return response["result"].get("tools", [])
            logger.error("list_tools failed for '%s': %s", server_name, response)
        except Exception as exc:  # noqa: BLE001
            logger.error("list_tools exception for '%s': %s", server_name, exc)

        return []

    def call_tool(
        self,
        server_name: str,
        tool_name: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Any:
        """Call a tool on the named server.

        Args:
            server_name: Registered server name.
            tool_name: Tool identifier.
            params: Arguments dict for the tool.
            timeout: Seconds to wait for response.

        Returns:
            Tool result (usually a dict), or None on failure.
        """
        proc = self._get_process(server_name)
        if proc is None:
            logger.error("Server '%s' not available for tool '%s'.", server_name, tool_name)
            return None

        request = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": params or {}},
        }

        try:
            self._send_raw(proc, request)
            response = self._recv_raw(proc, timeout=timeout)
            if response and "result" in response:
                return response["result"]
            logger.error("call_tool failed for '%s.%s': %s", server_name, tool_name, response)
        except Exception as exc:  # noqa: BLE001
            logger.error("call_tool exception for '%s.%s': %s", server_name, tool_name, exc)

        return None

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #
    def _get_process(self, name: str) -> Optional[subprocess.Popen]:
        with self._lock:
            entry = self._servers.get(name)
            if entry is None:
                return None
            proc = entry["process"]
            if proc.poll() is not None:
                logger.warning("MCP server '%s' process has exited (code %s).", name, proc.returncode)
                return None
            return proc

    @staticmethod
    def _send_raw(proc: subprocess.Popen, payload: Dict[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False)
        if proc.stdin is None:
            raise RuntimeError("stdin is closed")
        proc.stdin.write(line + "\n")
        proc.stdin.flush()

    @staticmethod
    def _recv_raw(proc: subprocess.Popen, timeout: float = 30.0) -> Optional[Dict[str, Any]]:
        if proc.stdout is None:
            raise RuntimeError("stdout is closed")

        # Simple blocking read with timeout via select on POSIX; fallback for Windows
        if sys.platform != "win32":
            import select
            ready, _, _ = select.select([proc.stdout], [], [], timeout)
            if not ready:
                raise TimeoutError(f"No response within {timeout}s")
            line = proc.stdout.readline()
        else:
            # Windows fallback: thread-based timeout read
            result: List[Optional[str]] = [None]
            exc: List[Optional[Exception]] = [None]

            def _read() -> None:
                try:
                    result[0] = proc.stdout.readline()
                except Exception as e:  # noqa: BLE001
                    exc[0] = e

            t = threading.Thread(target=_read, daemon=True)
            t.start()
            t.join(timeout=timeout)
            if t.is_alive():
                raise TimeoutError(f"No response within {timeout}s")
            if exc[0] is not None:
                raise exc[0]  # type: ignore[misc]
            line = result[0]

        if not line:
            return None
        try:
            return json.loads(line)  # type: ignore[no-any-return]
        except json.JSONDecodeError:
            logger.warning("Received non-JSON line: %s", line.strip())
            return None

    @staticmethod
    def _terminate(proc: subprocess.Popen) -> None:
        try:
            proc.terminate()
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Error terminating process: %s", exc)

    def __del__(self) -> None:
        self.stop_all()


# Convenience singleton
_DEFAULT_CLIENT: Optional[MCPClient] = None


def get_default_client() -> MCPClient:
    """Return the global default MCP client instance."""
    global _DEFAULT_CLIENT
    if _DEFAULT_CLIENT is None:
        _DEFAULT_CLIENT = MCPClient()
    return _DEFAULT_CLIENT
