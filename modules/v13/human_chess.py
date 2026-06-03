# -*- coding: utf-8 -*-
"""
JARVIS v13 — Human Chess Manager
═══════════════════════════════════════════════════════════════════════════════
Completely separate from v12's Relax Mode and ChessMate.
Manages the Lichess bot + Playwright runner lifecycle for Human Chess.

Usage:
    mgr = HumanChessManager(project_root=Path("."))
    mgr.start()   # starts HTTP server, runner, and Lichess bot
    mgr.stop()    # shuts everything down gracefully
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Callable


class _GameHandler(SimpleHTTPRequestHandler):
    """Silent HTTP handler for serving game assets."""

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        if self.path.endswith('.json'):
            try:
                content_length = int(self.headers.get('Content-Length', 0))
                if 0 < content_length < 50000:
                    data = self.rfile.read(content_length)
                    state_path = Path(os.getcwd()) / self.path.lstrip('/')
                    state_path.parent.mkdir(parents=True, exist_ok=True)
                    state_path.write_bytes(data)
                self.send_response(200)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
            except Exception:
                self.send_response(500)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()


class HumanChessManager:
    """
    Manages the full Human Chess stack:
      • HTTP server (serves hobbies/ root)
      • Playwright runner (displays the wrapper)
      • Lichess bot (connects to Lichess API)
    """

    def __init__(self, project_root: str | Path):
        self.root = Path(project_root).resolve()
        self.hobbies_dir = self.root / "hobbies"
        self.hc_dir = self.hobbies_dir / "human_chess"
        self.hc_dir.mkdir(parents=True, exist_ok=True)

        self._http_server: HTTPServer | None = None
        self._http_port: int = 0
        self._http_thread: threading.Thread | None = None

        self._runner_proc: subprocess.Popen | None = None
        self._bot_proc: subprocess.Popen | None = None

        self._stop_file = self.hc_dir / "human_chess.stop"
        self._next_file = self.hc_dir / "human_chess_next.txt"
        self._state_file = self.hc_dir / "human_chess_state.json"

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self) -> str:
        """
        Start the full Human Chess stack.
        Returns a spoken status message.
        """
        if self.is_running():
            return "Human Chess is already running, sir."

        # Clean stale files
        self._stop_file.unlink(missing_ok=True)
        self._next_file.unlink(missing_ok=True)
        self._state_file.unlink(missing_ok=True)

        # 1. Start HTTP server
        self._start_http()
        if self._http_port == 0:
            return "Failed to start the Human Chess server."

        # 2. Start Playwright runner
        self._start_runner()

        # 3. Start Lichess bot
        self._start_bot()

        return (
            f"Human Chess is live on port {self._http_port}. "
            "I'm waiting for Lichess challengers."
        )

    def stop(self) -> str:
        """Gracefully shut down the Human Chess stack."""
        if not self.is_running():
            return "Human Chess was not running."

        # Signal runner to stop
        try:
            self._stop_file.write_text("stop", encoding="utf-8")
        except Exception:
            pass

        # Terminate bot
        if self._bot_proc is not None:
            try:
                self._bot_proc.terminate()
                self._bot_proc.wait(timeout=3)
            except Exception:
                try:
                    self._bot_proc.kill()
                except Exception:
                    pass
            self._bot_proc = None

        # Terminate runner
        if self._runner_proc is not None:
            try:
                self._runner_proc.terminate()
                self._runner_proc.wait(timeout=3)
            except Exception:
                try:
                    self._runner_proc.kill()
                except Exception:
                    pass
            self._runner_proc = None

        # Stop HTTP server
        if self._http_server is not None:
            try:
                self._http_server.shutdown()
            except Exception:
                pass
            self._http_server = None

        self._stop_file.unlink(missing_ok=True)
        self._next_file.unlink(missing_ok=True)
        self._state_file.unlink(missing_ok=True)

        return "Human Chess has been shut down."

    def is_running(self) -> bool:
        """True if any component is still alive."""
        if self._bot_proc is not None and self._bot_proc.poll() is None:
            return True
        if self._runner_proc is not None and self._runner_proc.poll() is None:
            return True
        return False

    def status(self) -> str:
        """Human-readable status."""
        if not self.is_running():
            return "Human Chess is offline."
        parts = []
        if self._bot_proc and self._bot_proc.poll() is None:
            parts.append("Lichess bot online")
        if self._runner_proc and self._runner_proc.poll() is None:
            parts.append("display running")
        if self._http_port:
            parts.append(f"server on port {self._http_port}")
        return "Human Chess: " + ", ".join(parts) + "."

    # ── Internal ───────────────────────────────────────────────────────────────

    def _start_http(self) -> None:
        """Start a silent HTTP server serving the hobbies/ directory."""
        try:
            server = HTTPServer(("127.0.0.1", 0), _GameHandler)
            self._http_port = server.server_address[1]
            self._http_server = server
            os.chdir(self.hobbies_dir)
            self._http_thread = threading.Thread(
                target=server.serve_forever, daemon=True, name="HumanChess-HTTP"
            )
            self._http_thread.start()
            print(f"  [Human Chess] HTTP server on port {self._http_port}", flush=True)
        except Exception as e:
            print(f"  [Human Chess] HTTP server failed: {e}", flush=True)
            self._http_port = 0

    def _start_runner(self) -> None:
        """Launch the Playwright runner subprocess."""
        runner = self.root / "jarvis_human_chess_runner.py"
        if not runner.exists():
            print(f"  [Human Chess] Runner not found: {runner}", flush=True)
            return

        cmd = [sys.executable, str(runner), str(self._http_port), str(self.root)]
        self._runner_proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        print(f"  [Human Chess] Runner started (pid {self._runner_proc.pid})", flush=True)

    def _start_bot(self) -> None:
        """Launch the Lichess bot subprocess."""
        bot = self.root / "jarvis_human_chess_bot.py"
        if not bot.exists():
            print(f"  [Human Chess] Bot not found: {bot}", flush=True)
            return

        cmd = [sys.executable, str(bot), str(self.root)]
        self._bot_proc = subprocess.Popen(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        print(f"  [Human Chess] Lichess bot started (pid {self._bot_proc.pid})", flush=True)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    mgr = HumanChessManager(Path("."))
    print(mgr.status())
    # Do NOT auto-start — requires Lichess token in config
