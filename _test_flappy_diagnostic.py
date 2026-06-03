#!/usr/bin/env python
"""Diagnostic test for Flappy Bird with frame counter + death monitor."""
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
proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

# Poll state file every second to track progress
scores = []
positions = []
velocities = []
for i in range(25):
    time.sleep(1)
    if state_file.exists():
        try:
            data = json.loads(state_file.read_text())
            scores.append(data.get('score', 0))
            positions.append(data.get('pos', 0))
            velocities.append(data.get('vel', 0))
            print(f"  t={i+1}s: score={data.get('score',0)}, state={data.get('state',0)}, "
                  f"pos={data.get('pos',0):.1f}, vel={data.get('vel',0):.2f}, "
                  f"pipeDist={data.get('pipeDist',0):.0f}, gapCenter={data.get('gapCenter',0):.1f}, "
                  f"hookJumps={data.get('hookJumps',0)}")
        except Exception as e:
            print(f"  t={i+1}s: read error {e}")

proc.terminate()
try:
    stdout, _ = proc.communicate(timeout=5)
except:
    proc.kill()
    stdout, _ = proc.communicate()

print("\n--- Runner stdout ---")
print(stdout[-2000:] if len(stdout) > 2000 else stdout)

if scores:
    print(f"\nScore progression: {scores}")
    print(f"Final score: {scores[-1]}")
    print(f"Max score: {max(scores)}")
    print(f"Pos range: {min(positions):.1f} - {max(positions):.1f}")
    print(f"Vel range: {min(velocities):.2f} - {max(velocities):.2f}")

server.shutdown()
print("Done")
