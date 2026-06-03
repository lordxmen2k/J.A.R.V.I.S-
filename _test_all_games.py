#!/usr/bin/env python
"""
Comprehensive test of remaining Relax Mode games: 2048, Tetris, Chess.
"""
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

for f in display_dir.glob("*.stop"):
    f.unlink(missing_ok=True)
for f in display_dir.glob("*_state.json"):
    f.unlink(missing_ok=True)

os.chdir(http_dir)
server = HTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
print(f"HTTP server on port {port}")
time.sleep(0.5)

env = os.environ.copy()
env["PYTHONPATH"] = str(root) + ";" + str(root / "modules")

RESULTS = {}

def test_game(activity: str, duration: int, checks: list):
    print(f"\n{'='*60}")
    print(f"TESTING: {activity.upper()}")
    print(f"{'='*60}")

    stop_file = display_dir / f"{activity}.stop"
    state_file = display_dir / f"{activity}_state.json"
    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)

    cmd = [
        sys.executable, "-u",
        str(root / "modules" / "jarvis_relax_game_runner.py"),
        activity, str(port), str(root)
    ]
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    snapshots = []
    for i in range(duration):
        time.sleep(1)
        if state_file.exists():
            try:
                data = json.loads(state_file.read_text())
                snapshots.append(data)
                if i % 3 == 0 or i == duration - 1:
                    print(f"  t={i+1}s: {summarize(activity, data)}")
            except Exception as e:
                print(f"  t={i+1}s: read error {e}")
        else:
            if i % 3 == 0:
                print(f"  t={i+1}s: no state file yet")

    stop_file.write_text("stop")
    time.sleep(0.5)
    proc.terminate()
    try:
        stdout, _ = proc.communicate(timeout=5)
    except:
        proc.kill()
        stdout, _ = proc.communicate()

    errors = []
    for name, check_fn in checks:
        try:
            ok = check_fn(snapshots)
            status = "PASS" if ok else "FAIL"
        except Exception as e:
            status = f"ERROR: {e}"
            ok = False
        print(f"  [{status}] {name}")
        if not ok:
            errors.append(name)

    if errors:
        RESULTS[activity] = f"FAIL ({', '.join(errors)})"
    else:
        RESULTS[activity] = "PASS"

    if errors and stdout.strip():
        print(f"  --- runner output ---")
        print(f"  {stdout.strip()[-500:]}")

    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)


def summarize(activity: str, data: dict) -> str:
    if activity == "2048":
        max_tile = max(max(r) for r in data.get('grid', [[0]]))
        return f"score={data.get('score',0)}, maxTile={max_tile}, over={data.get('over')}"
    elif activity == "tetris":
        return f"score={data.get('score',0)}, lines={data.get('lines',0)}"
    elif activity == "chess":
        return f"move={data.get('move','')!r}, gameOver={data.get('gameOver')}"
    return str(data)


_2048_checks = [
    ("state file created", lambda s: len(s) > 0),
    ("grid populated", lambda s: any(any(v > 0 for v in row) for row in s[0].get("grid", [])) if s else False),
    ("score or grid changed", lambda s: len(s) > 2 and (s[0].get("score") != s[-1].get("score") or s[0].get("grid") != s[-1].get("grid"))),
]

tetris_checks = [
    ("state file created", lambda s: len(s) > 0),
]

chess_checks = [
    ("state file created", lambda s: len(s) > 0),
    ("chess engine loaded", lambda s: any(d.get("move") != "" for d in s) if s else False),
]


print("\n" + "=" * 60)
print("JARVIS RELAX MODE -- TEST SUITE (2048, Tetris, Chess)")
print("=" * 60)

test_game("2048", 25, _2048_checks)
test_game("tetris", 15, tetris_checks)
test_game("chess", 25, chess_checks)

server.shutdown()

print("\n" + "=" * 60)
print("RESULTS SUMMARY")
print("=" * 60)
for activity, result in RESULTS.items():
    icon = "[OK]" if result == "PASS" else "[XX]"
    print(f"  {icon} {activity:15s} -> {result}")
print("=" * 60)

all_pass = all(r == "PASS" for r in RESULTS.values())
sys.exit(0 if all_pass else 1)
