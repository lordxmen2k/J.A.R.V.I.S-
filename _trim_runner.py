#!/usr/bin/env python
"""Trim jarvis_relax_game_runner.py to only 2048, Tetris, Chess."""
from pathlib import Path

f = Path("modules/jarvis_relax_game_runner.py")
lines = f.read_text(encoding="utf-8").splitlines(keepends=True)

HOOKS_TO_REMOVE = ["_FLAPPY_HOOK", "_RACING_HOOK", "_PACMAN_HOOK", "_SPACE_INVADERS_HOOK"]
DECIDERS_TO_REMOVE = ["_decide_flappy", "_decide_racing", "_decide_pacman", "_decide_space_invaders"]

def find_block_start(name):
    for i, line in enumerate(lines):
        if line.startswith(f"{name} =") or line.startswith(f"def {name}("):
            return i
    return None

def find_block_end(start_idx):
    """Find end of a multiline string block starting with VAR = \"\"\"."""
    # The closing """ will be on a line by itself (possibly with trailing content)
    for i in range(start_idx + 1, len(lines)):
        if lines[i].strip() == '"""':
            return i + 1
    return len(lines)

def find_func_end(start_idx):
    """Find end of a Python function."""
    start_indent = len(lines[start_idx]) - len(lines[start_idx].lstrip())
    for i in range(start_idx + 1, len(lines)):
        line = lines[i]
        if line.strip() == '':
            continue
        indent = len(line) - len(line.lstrip())
        if line.startswith('def ') or line.startswith('class '):
            if indent <= start_indent:
                return i
    return len(lines)

remove_set = set()

for name in HOOKS_TO_REMOVE:
    start = find_block_start(name)
    if start is not None:
        end = find_block_end(start)
        for i in range(start, end):
            remove_set.add(i)
        print(f"Removing {name}: lines {start+1}-{end}")

for name in DECIDERS_TO_REMOVE:
    start = find_block_start(name)
    if start is not None:
        end = find_func_end(start)
        for i in range(start, end):
            remove_set.add(i)
        print(f"Removing {name}: lines {start+1}-{end}")

# Remove dict entries and urls
for i, line in enumerate(lines):
    if i in remove_set:
        continue
    if '"flappybird": _FLAPPY_HOOK,' in line:
        remove_set.add(i)
    if '"racing": _RACING_HOOK,' in line:
        remove_set.add(i)
    if '"pacman": _PACMAN_HOOK,' in line:
        remove_set.add(i)
    if '"spaceinvaders": _SPACE_INVADERS_HOOK,' in line:
        remove_set.add(i)
    if '"flappybird": _decide_flappy,' in line:
        remove_set.add(i)
    if '"racing": _decide_racing,' in line:
        remove_set.add(i)
    if '"pacman": _decide_pacman,' in line:
        remove_set.add(i)
    if '"spaceinvaders": _decide_space_invaders,' in line:
        remove_set.add(i)
    if '"racing": f"http://127.0.0.1:{port}/games/racing/v4.final.html"' in line:
        remove_set.add(i)
    if '"pacman": f"http://127.0.0.1:{port}/games/pacman/index.htm"' in line:
        remove_set.add(i)
    if '"flappybird": f"http://127.0.0.1:{port}/games/flappybird/index.html"' in line:
        remove_set.add(i)
    if '"spaceinvaders": f"http://127.0.0.1:{port}/games/spaceinvaders2/index.html"' in line:
        remove_set.add(i)

new_lines = [line for i, line in enumerate(lines) if i not in remove_set]
f.write_text(''.join(new_lines), encoding="utf-8")
print("Trimmed runner file.")

import py_compile
py_compile.compile(str(f), doraise=True)
print("COMPILES OK")
print("Size:", f.stat().st_size, "bytes")
