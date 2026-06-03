#!/usr/bin/env python
"""
Comprehensive test of all 7 Relax Mode games.
Runs each game through the subprocess runner, verifies hooks + state files.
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

# Clean up any stale files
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
    """Run one game, collect state snapshots, apply check functions."""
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
                # Print key metrics every 3s
                if i % 3 == 0 or i == duration - 1:
                    print(f"  t={i+1}s: {summarize(activity, data)}")
            except Exception as e:
                print(f"  t={i+1}s: read error {e}")
        else:
            if i % 3 == 0:
                print(f"  t={i+1}s: no state file yet")

    # Graceful stop
    stop_file.write_text("stop")
    time.sleep(0.5)
    proc.terminate()
    try:
        stdout, _ = proc.communicate(timeout=5)
    except:
        proc.kill()
        stdout, _ = proc.communicate()

    # Run checks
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

    # Print any runner stderr/stdout if there were issues
    if errors and stdout.strip():
        print(f"  --- runner output ---")
        print(f"  {stdout.strip()[-500:]}")

    # Cleanup
    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)


def summarize(activity: str, data: dict) -> str:
    if activity == "flappybird":
        return f"state={data.get('state')}, pos={data.get('pos',0):.1f}, vel={data.get('vel',0):.2f}, score={data.get('score',0)}, jumps={data.get('hookJumps',0)}"
    elif activity == "racing":
        return f"speed={data.get('speed',0)}, pos={data.get('position',0):.1f}, curve={data.get('curveAhead',0):.2f}"
    elif activity == "pacman":
        return f"started={data.get('started')}, score={data.get('score',0)}, lives={data.get('lives',0)}, pac=({data.get('pacX',0)},{data.get('pacY',0)})"
    elif activity == "spaceinvaders":
        return f"score={data.get('score',0)}, lives={data.get('lives',0)}, shipX={data.get('shipX',0)}, invaders={data.get('invaderCount',0)}"
    elif activity == "2048":
        max_tile = max(max(r) for r in data.get('grid', [[0]]))
        return f"score={data.get('score',0)}, maxTile={max_tile}, over={data.get('over')}, won={data.get('won')}"
    elif activity == "tetris":
        return f"score={data.get('score',0)}, lines={data.get('lines',0)}"
    elif activity == "chess":
        return f"move={data.get('move','')!r}, gameOver={data.get('gameOver')}"
    return str(data)


# ═══════════════════════════════════════════════════════════════════
#  CHECK FUNCTIONS
# ═══════════════════════════════════════════════════════════════════

def has_state_file(snapshots):
    return len(snapshots) > 0

def state_changes(snapshots):
    if len(snapshots) < 2:
        return False
    first = snapshots[0]
    last = snapshots[-1]
    # Any key value changed?
    for k in first:
        if k.startswith("_"):
            continue
        if first.get(k) != last.get(k):
            return True
    return False


# ── Flappy Bird ──
flappy_checks = [
    ("state file created", has_state_file),
    ("hook injected (hookJumps > 0)", lambda s: any(d.get("hookJumps", 0) > 0 for d in s)),
    ("game started (state=1)", lambda s: any(d.get("state") == 1 for d in s)),
    ("bird moved (pos changed)", lambda s: len(s) > 1 and s[0].get("pos") != s[-1].get("pos")),
]

# ── Racing ──
racing_checks = [
    ("state file created", has_state_file),
    ("car moving (speed > 0)", lambda s: any(d.get("speed", 0) > 0 for d in s)),
    ("position advancing", lambda s: len(s) > 1 and s[-1].get("position", 0) > s[0].get("position", 0)),
]

# ── Pac-Man ──
pacman_checks = [
    ("state file created", has_state_file),
    ("game started", lambda s: any(d.get("started") for d in s)),
    ("pacman moving", lambda s: len(s) > 2 and (s[0].get("pacX"), s[0].get("pacY")) != (s[-1].get("pacX"), s[-1].get("pacY"))),
]

# ── Space Invaders ──
si_checks = [
    ("state file created", has_state_file),
    ("ship moving or firing", lambda s: len(s) > 2 and s[0].get("shipX") != s[-1].get("shipX")),
]

# ── 2048 ──
_2048_checks = [
    ("state file created", has_state_file),
    ("grid populated", lambda s: any(any(v > 0 for v in row) for row in s[0].get("grid", [])) if s else False),
    ("score or grid changed", lambda s: len(s) > 2 and (
        s[0].get("score") != s[-1].get("score") or
        s[0].get("grid") != s[-1].get("grid"))),
]

# ── Tetris ──
tetris_checks = [
    ("state file created", has_state_file),
]

# ── Chess ──
chess_checks = [
    ("state file created", has_state_file),
    ("chess engine loaded", lambda s: any(d.get("move") != "" for d in s) if s else False),
]


# ═══════════════════════════════════════════════════════════════════
#  RUN ALL TESTS
# ═══════════════════════════════════════════════════════════════════

print("\n" + "=" * 60)
print("JARVIS RELAX MODE — FULL GAME TEST SUITE")
print("=" * 60)

test_game("flappybird", 15, flappy_checks)
test_game("racing", 15, racing_checks)
test_game("pacman", 20, pacman_checks)
test_game("spaceinvaders", 20, si_checks)
test_game("2048", 30, _2048_checks)
test_game("tetris", 20, tetris_checks)
test_game("chess", 30, chess_checks)

server.shutdown()

print("\n" + "=" * 60)
print("RESULTS SUMMARY")
print("=" * 60)
for activity, result in RESULTS.items():
    icon = "[OK]" if result == "PASS" else "[XX]"
    print(f"  {icon} {activity:15s} → {result}")
print("=" * 60)

all_pass = all(r == "PASS" for r in RESULTS.values())
sys.exit(0 if all_pass else 1)
