#!/usr/bin/env python
"""Debug: check wrapper state after longer wait."""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

root = Path(".").resolve()
http_dir = root / "hobbies"
display_dir = root / "hobbies" / "relax_display"

os.chdir(http_dir)
server = HTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
print(f"HTTP server on port {port}")
time.sleep(0.5)

env = os.environ.copy()
env["PYTHONPATH"] = str(root) + ";" + str(root / "modules")

runner = root / "modules" / "jarvis_chessmate_runner.py"
cmd = [sys.executable, str(runner), str(port), str(root)]
proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

# Poll state file for 20 seconds
state_file = display_dir / "chessmate_state.json"
for i in range(20):
    time.sleep(1)
    if state_file.exists():
        state = json.loads(state_file.read_text())
        print(f"t={i+1}s: fen={state.get('fen','')[:30]!r}, turn={state.get('turn')!r}, "
              f"jarvis={state.get('jarvisColor')!r}, moves={len(state.get('legalMoves',[]))}, "
              f"last={state.get('lastMove')!r}")
    else:
        print(f"t={i+1}s: no state")

stop_file = display_dir / "chessmate.stop"
stop_file.write_text("stop")
time.sleep(0.5)
proc.terminate()
try:
    stdout, _ = proc.communicate(timeout=5)
except:
    proc.kill()
    stdout, _ = proc.communicate()

print("\n--- Runner output ---")
print(stdout[-1000:] if len(stdout) > 1000 else stdout)

server.shutdown()
print("Done")
