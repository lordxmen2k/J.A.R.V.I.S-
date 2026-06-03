#!/usr/bin/env python
"""Test the actual Flappy Bird runner subprocess."""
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
stop_file = root / "hobbies" / "relax_display" / "flappybird.stop"
state_file = root / "hobbies" / "relax_display" / "flappybird_state.json"
stop_file.unlink(missing_ok=True)
state_file.unlink(missing_ok=True)

# Start HTTP server
os.chdir(http_dir)
server = HTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
print(f"HTTP server on port {port}")
time.sleep(0.5)

env = os.environ.copy()
env["PYTHONPATH"] = str(root) + ";" + str(root / "modules")
cmd = [
    sys.executable, "-u",
    str(root / "modules" / "jarvis_relax_game_runner.py"),
    "flappybird", str(port), str(root)
]
proc = subprocess.Popen(cmd, env=env)

time.sleep(12)

# Read state file
if state_file.exists():
    data = json.loads(state_file.read_text())
    print(f"Score: {data.get('score', 0)}, State: {data.get('state', 0)}, Pos: {data.get('pos', 0):.1f}")
else:
    print("No state file found")

stop_file.write_text("stop")
time.sleep(1)
proc.terminate()
try:
    proc.wait(timeout=5)
except:
    proc.kill()
server.shutdown()
print("Done")
