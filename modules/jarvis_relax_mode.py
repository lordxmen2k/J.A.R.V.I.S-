# -*- coding: utf-8 -*-
"""
JARVIS Relax Mode v8 — Playwright HTML5 Game Automation.
Controls downloaded open-source HTML5 games via Playwright:
  Racing, Pac-Man, Chess, 2048, Tetris, Flappy Bird, Space Invaders.
JARVIS reads game state via page.evaluate(), makes AI decisions in Python,
and sends inputs via keyboard/mouse. Commentary narrates the action.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Callable

try:
    from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext
    _HAS_PLAYWRIGHT = True
except ImportError:
    _HAS_PLAYWRIGHT = False


# ══════════════════════════════════════════════════════════════════════════════
#  HTTP SERVER (serves hobbies/ root)
# ══════════════════════════════════════════════════════════════════════════════

class _GameHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        if self.path.endswith('.json'):
            try:
                content_length = int(self.headers.get('Content-Length', 0))
                if content_length > 0 and content_length < 50000:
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


# ══════════════════════════════════════════════════════════════════════════════
#  COMMENTARY ENGINES
# ══════════════════════════════════════════════════════════════════════════════

class F1CommentaryEngine:
    _PHRASES = {
        "start": ["And we're off! The lights are out and JARVIS is away!", "Green flag! JARVIS launches off the line!"],
        "accelerate": ["Flat out! JARVIS is absolutely flying!", "Full throttle! Incredible power delivery!"],
        "brake": ["Hard on the anchors! Late braking into the corner!", "Threshold braking! Pushing the limits!"],
        "corner": ["Beautiful line through the apex!", "Clipping the curb! Taking the racing line!"],
        "overtake": ["He's going for it! Dives down the inside! What a move!", "Lunge! JARVIS makes the pass! Brilliant!"],
        "overtaken": ["He's been passed! But JARVIS won't give up!", "Lost the position! Can he fight back?"],
        "draft": ["Tucked in behind! Waiting for the right moment!", "Slipstream! Saving energy before the move!"],
        "defend": ["Closing the door! Defends brilliantly!", "Great defensive driving! Covers the inside line!"],
        "lap_record": ["New fastest lap! JARVIS is on fire!", "Purple sector! That's a personal best!"],
        "lap_complete": ["Lap complete! Consistent and clean!", "Another solid lap in the books!"],
        "finish": ["Checkered flag! JARVIS crosses the line!", "Race over! An incredible drive!"],
        "filler": ["JARVIS is finding his rhythm.", "The tires are holding up well.", "Clean air ahead.", "Managing the gap beautifully.", "The car looks planted."],
    }

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.last_action = ""
        self.last_speak_time = 0.0
        self.consecutive_same = 0
        self.excitement_level = 0

    def comment(self, action: str, state: dict) -> None:
        now = time.time()
        if action in ("overtake", "lap_record", "finish"):
            self.excitement_level = min(3, self.excitement_level + 2)
        elif action in ("brake", "corner", "defend"):
            self.excitement_level = min(3, self.excitement_level + 1)
        else:
            self.excitement_level = max(0, self.excitement_level - 0.5)

        if action == self.last_action:
            self.consecutive_same += 1
            cooldown = 6 if self.consecutive_same < 3 else 12
        else:
            self.consecutive_same = 0
            cooldown = 3 if action in ("overtake", "lap_record", "finish") else 4

        if now - self.last_speak_time < cooldown:
            return

        phrases = self._PHRASES.get(action)
        if not phrases:
            if now - self.last_speak_time >= 10:
                phrases = self._PHRASES["filler"]
            else:
                return

        phrase = random.choice(phrases)
        if self.excitement_level >= 3:
            phrase = phrase.replace("!", "!!")
        self.speak(phrase)
        self.last_action = action
        self.last_speak_time = now


class PacManCommentaryEngine:
    _PHRASES = {
        "start": ["Alright, let's clear this maze.", "Time to munch some dots."],
        "eat_dot": ["Munch munch munch.", "Another one down.", "Dots are disappearing fast."],
        "eat_power": ["Power pellet! Time to turn the tables!", "Vengeance mode activated!"],
        "die": ["Ouch! That ghost got me.", "Tight squeeze there.", "Almost made it."],
        "game_over": ["Game over. Those ghosts are relentless.", "The maze wins this time."],
        "level_up": ["Level clear! On to the next.", "Maze cleared. Next challenge."],
        "filler": ["Navigating the corridors.", "The ghosts are circling.", "Need to watch those corners."],
    }

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.last_action = ""
        self.last_speak_time = 0.0
        self.last_score = 0
        self.last_level = 1

    def comment(self, action: str, state: dict) -> None:
        now = time.time()
        score = state.get("score", 0)
        level = state.get("level", 1)
        if score // 500 > self.last_score // 500 and score > 0:
            self.speak(f"Score: {score}.")
        if level > self.last_level:
            action = "level_up"
            self.speak(random.choice(self._PHRASES["level_up"]))
            self.last_level = level
        if action == self.last_action and now - self.last_speak_time < 8:
            return
        phrases = self._PHRASES.get(action)
        if not phrases:
            if now - self.last_speak_time >= 12:
                phrases = self._PHRASES["filler"]
            else:
                return
        self.speak(random.choice(phrases))
        self.last_action = action
        self.last_speak_time = now
        self.last_score = score


class ChessCommentaryEngine:
    _OPENING_NAMES = {
        "e4": "The King's Pawn Opening.", "d4": "The Queen's Pawn Opening.",
        "c4": "The English Opening.", "Nf3": "The Reti Opening.",
        "g3": "The King's Fianchetto.", "b3": "The Nimzo-Larsen Attack.",
        "f4": "The Bird Opening.", "Nc3": "The Dunst Opening.",
    }
    _ENDGAME = ["The endgame is approaching.", "Material is getting thin.", "Every move counts now."]

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.move_count = 0
        self.last_move = ""

    def comment(self, move: str, thought: str, game_over: bool, result: str) -> None:
        if game_over:
            self.speak(f"Game over. Result: {result}.")
            return
        if move == self.last_move:
            return
        self.last_move = move
        self.move_count += 1
        if self.move_count <= 2:
            opening = self._OPENING_NAMES.get(move, "")
            if opening:
                self.speak(f"{move}. {opening}")
                return
        if self.move_count > 30 and random.random() < 0.3:
            self.speak(f"{move}. {random.choice(self._ENDGAME)}")
            return
        self.speak(f"{move}. {thought}")


class GenericCommentaryEngine:
    """For 2048, Tetris, Flappy Bird, Space Invaders."""
    def __init__(self, speak: Callable[[str], None], game_name: str = "game"):
        self.speak = speak
        self.game_name = game_name
        self.last_score = 0
        self.last_speak_time = 0.0
        self.high_score = 0

    def comment(self, state: dict) -> None:
        now = time.time()
        score = state.get("score", 0)
        game_over = state.get("gameOver", False)
        level = state.get("level", 0)
        lines = state.get("lines", 0)

        if game_over:
            self.speak(f"Game over. Final score: {score}.")
            self.last_score = score
            return

        # Score milestones
        milestones = [100, 500, 1000, 2000, 5000]
        for m in milestones:
            if self.last_score < m <= score:
                self.speak(f"Passed {m} points! Score is now {score}.")
                break

        # Level up
        if level > state.get("lastLevel", 0):
            self.speak(f"Level {level}! Things are heating up.")

        # Lines for Tetris
        if lines > state.get("lastLines", 0):
            diff = lines - state.get("lastLines", 0)
            if diff >= 4:
                self.speak("Tetris! Four lines cleared!")
            elif diff >= 2:
                self.speak(f"Nice! {diff} lines cleared.")

        self.last_score = score
        self.last_speak_time = now


# ══════════════════════════════════════════════════════════════════════════════
#  PLAYWRIGHT GAME CONTROLLERS
# ══════════════════════════════════════════════════════════════════════════════

class PlaywrightGameBase:
    """Base class for Playwright-controlled HTML5 games."""

    def __init__(self, page: Page, speak_fn: Callable[[str], None]):
        self.page = page
        self.speak = speak_fn
        self._last_action = ""
        self._last_state: dict = {}

    def read_state(self) -> dict:
        raise NotImplementedError

    def decide_action(self, state: dict) -> str:
        raise NotImplementedError

    def send_action(self, action: str) -> None:
        raise NotImplementedError

    def tick(self) -> tuple[str, dict]:
        state = self.read_state()
        action = self.decide_action(state)
        if action:
            self.send_action(action)
        self._last_action = action
        self._last_state = state
        return action, state

    def is_game_over(self, state: dict) -> bool:
        return state.get("gameOver", False)


class RacingGame(PlaywrightGameBase):
    """Javascript Racer — arrow keys, reads speed/position/curvature from globals."""

    def __init__(self, page, speak_fn):
        super().__init__(page, speak_fn)
        self._last_px = 0.0
        self._stuck_counter = 0

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            const segLen = typeof segmentLength !== 'undefined' ? segmentLength : 200;
            const pZ = typeof playerZ !== 'undefined' ? playerZ : 0;
            const tLen = typeof trackLength !== 'undefined' ? trackLength : 1;
            const pos = typeof position !== 'undefined' ? position : 0;
            const idx = Math.floor((pos + pZ) / segLen) % (typeof segments !== 'undefined' ? segments.length : 1);
            let curveAhead = 0;
            if (typeof segments !== 'undefined') {
                for (let i = 1; i <= 8; i++) {
                    const s = segments[(idx + i) % segments.length];
                    if (s) curveAhead += s.curve;
                }
            }
            return {
                speed: typeof speed !== 'undefined' ? Math.round(speed / 100) : 0,
                playerX: typeof playerX !== 'undefined' ? playerX : 0,
                position: pos,
                lap: tLen > 0 ? Math.floor(pos / tLen) : 0,
                currentLapTime: typeof currentLapTime !== 'undefined' ? currentLapTime : 0,
                lastLapTime: typeof lastLapTime !== 'undefined' ? lastLapTime : 0,
                fastLapTime: typeof fastLapTime !== 'undefined' ? fastLapTime : 0,
                curveAhead: curveAhead,
                gameOver: false,
            };
        }""")

    def decide_action(self, state: dict) -> str:
        px = state.get("playerX", 0)
        curve = state.get("curveAhead", 0)
        # Steer toward inside of upcoming curve
        target_x = -curve * 0.15
        target_x = max(-0.7, min(0.7, target_x))
        # If far off center, steer back
        if px > target_x + 0.3:
            return "steer_left"
        elif px < target_x - 0.3:
            return "steer_right"
        # Check if stuck (not moving laterally)
        if abs(px - self._last_px) < 0.01:
            self._stuck_counter += 1
            if self._stuck_counter > 10:
                self._stuck_counter = 0
                return "steer_left" if px > 0 else "steer_right"
        else:
            self._stuck_counter = 0
        self._last_px = px
        return "accelerate"

    def send_action(self, action: str) -> None:
        if action == "accelerate":
            self.page.keyboard.down("ArrowUp")
            self.page.keyboard.up("ArrowLeft")
            self.page.keyboard.up("ArrowRight")
        elif action == "steer_left":
            self.page.keyboard.down("ArrowUp")
            self.page.keyboard.down("ArrowLeft")
            self.page.keyboard.up("ArrowRight")
        elif action == "steer_right":
            self.page.keyboard.down("ArrowUp")
            self.page.keyboard.down("ArrowRight")
            self.page.keyboard.up("ArrowLeft")


class PacManGame(PlaywrightGameBase):
    """Pacman Canvas — reads map/dots/ghosts, greedy pathfinding with avoidance."""

    def __init__(self, page, speak_fn):
        super().__init__(page, speak_fn)
        self._last_px = -1
        self._last_py = -1
        self._stuck_ticks = 0
        self._current_dir = "right"

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            const g = (typeof game !== 'undefined' ? game : {});
            const p = (typeof pacman !== 'undefined' ? pacman : {});
            const radius = p.radius || 15;
            const px = Math.round((p.posX + radius) / (radius * 2));
            const py = Math.round((p.posY + radius) / (radius * 2));
            // Collect remaining dots
            const dots = [];
            const powers = [];
            if (g.map && g.map.posY) {
                g.map.posY.forEach(row => {
                    row.posX.forEach(col => {
                        if (col.type === 'pill') dots.push({x: col.col, y: row.row});
                        else if (col.type === 'powerpill') powers.push({x: col.col, y: row.row});
                    });
                });
            }
            // Ghost positions
            const ghosts = [];
            const ghostNames = ['blinky', 'inky', 'pinky', 'clyde'];
            ghostNames.forEach(name => {
                const gh = window[name];
                if (gh) {
                    ghosts.push({
                        x: Math.round((gh.posX + radius) / (radius * 2)),
                        y: Math.round((gh.posY + radius) / (radius * 2)),
                        name: name
                    });
                }
            });
            return {
                score: (g.score && g.score.score) || 0,
                lives: p.lives || 3,
                level: g.level || 1,
                started: !!g.started,
                gameOver: !!g.gameOver,
                powerActive: !!(g.powerpill && g.powerpill.active),
                pacX: px, pacY: py,
                dots: dots,
                powers: powers,
                ghosts: ghosts,
            };
        }""")

    def decide_action(self, state: dict) -> str:
        if not state.get("started"):
            return "start"
        if state.get("gameOver"):
            return ""
        px, py = state.get("pacX", 9), state.get("pacY", 15)
        dots = state.get("dots", [])
        powers = state.get("powers", [])
        ghosts = state.get("ghosts", [])
        power = state.get("powerActive", False)

        # Detect stuck
        if px == self._last_px and py == self._last_py:
            self._stuck_ticks += 1
        else:
            self._stuck_ticks = 0
        self._last_px, self._last_py = px, py

        dirs = {"up": (0,-1), "down": (0,1), "left": (-1,0), "right": (1,0)}
        dir_keys = list(dirs.keys())

        # If stuck, try any direction except current
        if self._stuck_ticks > 3:
            candidates = [d for d in dir_keys if d != self._current_dir]
            self._current_dir = random.choice(candidates) if candidates else self._current_dir
            return self._current_dir

        # Build target list
        targets = []
        if powers:
            targets = powers  # Power pellets are highest priority
        elif dots:
            targets = dots

        # Find nearest target
        best_dir = None
        best_score = -999999
        for d, (dx, dy) in dirs.items():
            nx, ny = px + dx, py + dy
            # Distance to nearest target
            dist = 9999
            if targets:
                dist = min(abs(nx - t["x"]) + abs(ny - t["y"]) for t in targets)
            # Ghost danger at target cell
            danger = 0
            for g in ghosts:
                gd = abs(nx - g["x"]) + abs(ny - g["y"])
                if gd < 3 and not power:
                    danger += 1000 * (3 - gd)
                elif gd < 3 and power:
                    danger -= 50 * (3 - gd)  # Chase ghosts when powered
            score = -dist * 10 - danger
            if d == self._current_dir:
                score += 5  # Slight preference for continuing
            if score > best_score:
                best_score = score
                best_dir = d

        if best_dir:
            self._current_dir = best_dir
        return best_dir or self._current_dir

    def send_action(self, action: str) -> None:
        mapping = {"up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", "start": "Space"}
        key = mapping.get(action)
        if key:
            self.page.keyboard.press(key)


class ChessGame(PlaywrightGameBase):
    """Chess self-play wrapper — no inputs needed, just reads state."""

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            if (typeof chess !== 'undefined' && chess.fen) {
                return {
                    fen: chess.fen(),
                    move: (typeof lastMove !== 'undefined') ? lastMove : '',
                    thought: (typeof lastThought !== 'undefined') ? lastThought : '',
                    gameOver: chess.isGameOver(),
                    result: chess.isGameOver() ? (chess.isCheckmate() ? (chess.turn()==='w'?'0-1':'1-0') : '1/2-1/2') : '*',
                };
            }
            return {fen: '', move: '', thought: '', gameOver: false, result: '*'};
        }""")

    def decide_action(self, state: dict) -> str:
        return ""  # Self-play wrapper handles everything

    def send_action(self, action: str) -> None:
        pass


class TwoZeroFourEightGame(PlaywrightGameBase):
    """2048 — DOM scraping + strong heuristic AI."""

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            const grid = [[0,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];
            document.querySelectorAll('.tile').forEach(el => {
                const cls = el.className;
                const posMatch = cls.match(/tile-position-(\\d)-(\\d)/);
                const valMatch = cls.match(/tile-(\\d+)/);
                if (posMatch && valMatch) {
                    const x = parseInt(posMatch[1]) - 1;
                    const y = parseInt(posMatch[2]) - 1;
                    const val = parseInt(valMatch[1]);
                    if (x >= 0 && x < 4 && y >= 0 && y < 4) {
                        grid[y][x] = Math.max(grid[y][x], val);
                    }
                }
            });
            const scoreEl = document.querySelector('.score-container');
            const score = scoreEl ? parseInt(scoreEl.textContent) || 0 : 0;
            const over = document.querySelector('.game-container') && document.querySelector('.game-container').classList.contains('game-over');
            const won = document.querySelector('.game-container') && document.querySelector('.game-container').classList.contains('game-won');
            return {score: score, over: over, won: won, grid: grid, gameOver: over};
        }""")

    def decide_action(self, state: dict) -> str:
        if state.get("over"):
            return "restart"
        grid = state.get("grid", [])
        if not grid:
            return "up"
        moves = ["up", "right", "down", "left"]
        scores = {}
        for m in moves:
            scores[m] = self._evaluate_move(grid, m)
        best = max(scores, key=scores.get)
        # If all scores are very low, try random to escape dead end
        if scores[best] < -5000:
            valid = [m for m in moves if scores[m] > -10000]
            if valid:
                return random.choice(valid)
        return best

    def _evaluate_move(self, grid: list, move: str) -> float:
        size = 4
        new_grid = [row[:] for row in grid]
        moved = False
        score = 0.0

        def slide_left(row):
            nonlocal score, moved
            orig = row[:]
            filtered = [x for x in row if x != 0]
            merged = []
            skip = False
            for i in range(len(filtered)):
                if skip:
                    skip = False
                    continue
                if i + 1 < len(filtered) and filtered[i] == filtered[i+1]:
                    merged.append(filtered[i] * 2)
                    score += filtered[i] * 2
                    skip = True
                else:
                    merged.append(filtered[i])
            while len(merged) < size:
                merged.append(0)
            if merged != orig:
                moved = True
            return merged

        if move == "left":
            for r in range(size):
                new_grid[r] = slide_left(new_grid[r])
        elif move == "right":
            for r in range(size):
                new_grid[r] = slide_left(new_grid[r][::-1])[::-1]
        elif move == "up":
            for c in range(size):
                col = [new_grid[r][c] for r in range(size)]
                col = slide_left(col)
                for r in range(size):
                    new_grid[r][c] = col[r]
        elif move == "down":
            for c in range(size):
                col = [new_grid[r][c] for r in range(size)]
                col = slide_left(col[::-1])[::-1]
                for r in range(size):
                    new_grid[r][c] = col[r]

        if not moved:
            return -99999  # Invalid move

        # Heuristic evaluation
        h = 0.0

        # 1. Monotonicity (prefer increasing toward top-left)
        for r in range(size):
            for c in range(size - 1):
                if new_grid[r][c] >= new_grid[r][c+1]:
                    h += new_grid[r][c] * 2
        for c in range(size):
            for r in range(size - 1):
                if new_grid[r][c] >= new_grid[r+1][c]:
                    h += new_grid[r][c] * 2

        # 2. Smoothness (penalize large differences)
        smooth = 0
        for r in range(size):
            for c in range(size):
                if c + 1 < size:
                    smooth -= abs(new_grid[r][c] - new_grid[r][c+1])
                if r + 1 < size:
                    smooth -= abs(new_grid[r][c] - new_grid[r+1][c])
        h += smooth * 0.5

        # 3. Empty cells (more is better)
        empty = sum(1 for r in new_grid for c in r if c == 0)
        h += empty * 50

        # 4. Max tile in corner (big bonus)
        max_tile = max(max(r) for r in new_grid)
        if new_grid[0][0] == max_tile:
            h += max_tile * 5
        elif new_grid[0][3] == max_tile:
            h += max_tile * 2

        # 5. Merge potential
        merge_pot = 0
        for r in range(size):
            for c in range(size - 1):
                if new_grid[r][c] == new_grid[r][c+1] and new_grid[r][c] > 0:
                    merge_pot += new_grid[r][c]
        for r in range(size - 1):
            for c in range(size):
                if new_grid[r][c] == new_grid[r+1][c] and new_grid[r][c] > 0:
                    merge_pot += new_grid[r][c]
        h += merge_pot * 2

        return h + score

    def send_action(self, action: str) -> None:
        mapping = {"up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", "restart": "KeyR"}
        key = mapping.get(action)
        if key:
            self.page.keyboard.press(key)


class TetrisGame(PlaywrightGameBase):
    """Blockrain.js Tetris — autoplay built-in, just reads score."""

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            let score = 0;
            try {
                const el = document.getElementById('score');
                if (el) score = parseInt(el.textContent) || 0;
            } catch(e) {}
            return {score: score, lines: 0, gameOver: false};
        }""")

    def decide_action(self, state: dict) -> str:
        return ""  # Autoplay handles everything

    def send_action(self, action: str) -> None:
        pass


class FlappyBirdGame(PlaywrightGameBase):
    """Floppy Bird — reads pipe positions from DOM, times jumps precisely."""

    def __init__(self, page, speak_fn):
        super().__init__(page, speak_fn)
        self._last_jump = 0

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            const player = document.getElementById('player');
            const playerRect = player ? player.getBoundingClientRect() : {top: 0, left: 0};
            const pipes = document.querySelectorAll('.pipe');
            let nextPipe = null;
            let minDist = 9999;
            pipes.forEach(pipe => {
                const rect = pipe.getBoundingClientRect();
                const dist = rect.left - playerRect.left;
                if (dist > -50 && dist < minDist) {
                    minDist = dist;
                    nextPipe = pipe;
                }
            });
            let gapTop = 0, gapBottom = 0;
            if (nextPipe) {
                const upper = nextPipe.querySelector('.pipe_upper');
                const lower = nextPipe.querySelector('.pipe_lower');
                if (upper && lower) {
                    const uRect = upper.getBoundingClientRect();
                    const lRect = lower.getBoundingClientRect();
                    gapTop = uRect.bottom;
                    gapBottom = lRect.top;
                }
            }
            return {
                score: (typeof score !== 'undefined') ? score : 0,
                birdY: playerRect.top + (playerRect.height / 2),
                gapTop: gapTop,
                gapBottom: gapBottom,
                gapCenter: (gapTop + gapBottom) / 2,
                pipeDist: minDist,
                state: (typeof currentstate !== 'undefined') ? currentstate : 0,
                gameOver: (typeof currentstate !== 'undefined') ? currentstate === 2 : false,
            };
        }""")

    def decide_action(self, state: dict) -> str:
        s = state.get("state", 0)
        if s == 0:
            return "start"
        if s == 2:
            return "restart"
        birdY = state.get("birdY", 200)
        gapCenter = state.get("gapCenter", 200)
        gapTop = state.get("gapTop", 0)
        pipeDist = state.get("pipeDist", 9999)
        # If no pipe visible yet, just maintain altitude
        if pipeDist > 400:
            if birdY > 250:
                return "jump"
            return ""
        # Jump if bird is below gap center + margin, or too close to top pipe
        if birdY > gapCenter + 25:
            return "jump"
        if birdY > gapBottom - 30:
            return "jump"
        # Emergency: if very close to pipe and too low
        if pipeDist < 80 and birdY > gapCenter:
            return "jump"
        return ""

    def send_action(self, action: str) -> None:
        if action in ("start", "jump", "restart"):
            self.page.keyboard.press("Space")


class SpaceInvadersGame(PlaywrightGameBase):
    """Space Invaders — sweep pattern with continuous fire."""

    def __init__(self, page, speak_fn):
        super().__init__(page, speak_fn)
        self._sweep_dir = 1  # 1 = right, -1 = left
        self._sweep_timer = 0
        self._fire_cooldown = 0

    def read_state(self) -> dict:
        return self.page.evaluate("""() => {
            const g = (typeof game !== 'undefined' ? game : {});
            const canvas = document.getElementById('gameCanvas');
            let shipX = 400;
            if (canvas && g.ship) {
                shipX = g.ship.x || 400;
            }
            return {
                score: g.score || 0,
                lives: g.lives || 3,
                level: g.level || 1,
                shipX: shipX,
                gameOver: g.lives === 0,
            };
        }""")

    def decide_action(self, state: dict) -> str:
        if state.get("gameOver"):
            return "restart"
        shipX = state.get("shipX", 400)
        # Sweep left-right across screen
        if shipX > 700:
            self._sweep_dir = -1
        elif shipX < 100:
            self._sweep_dir = 1
        self._sweep_timer += 1
        self._fire_cooldown += 1
        # Always fire every other tick
        if self._fire_cooldown % 2 == 0:
            return "fire"
        if self._sweep_dir == 1:
            return "right"
        return "left"

    def send_action(self, action: str) -> None:
        if action == "left":
            self.page.keyboard.down("ArrowLeft")
            self.page.keyboard.up("ArrowRight")
        elif action == "right":
            self.page.keyboard.down("ArrowRight")
            self.page.keyboard.up("ArrowLeft")
        elif action == "fire":
            self.page.keyboard.press("Space")
        elif action == "restart":
            self.page.keyboard.press("Space")
            self.page.keyboard.up("ArrowLeft")
            self.page.keyboard.up("ArrowRight")


# ══════════════════════════════════════════════════════════════════════════════
#  RELAX MODE ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class RelaxModeEngine:
    ACTIVITIES = ["racing", "pacman", "chess", "2048", "tetris", "flappybird", "spaceinvaders", "fanfiction"]

    BROWSER_PATHS = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]

    _FANFIC_COMMENTARY = [
        "Interesting plot twist.", "I wonder what happens next.",
        "The character development here is solid.", "This dialogue feels authentic.",
        "I didn't see that coming.", "That was beautifully written.",
        "The pacing is excellent.", "A masterful reveal.",
    ]

    def __init__(self, project_root: Path, speak_callback: Callable[[str], None]):
        self.root = Path(project_root).resolve()
        self.speak = speak_callback
        self.active = False
        self.activity: str | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._browser_proc: subprocess.Popen | None = None
        self._browser_path = self._find_browser()
        self._http_dir = project_root / "hobbies"
        self._display_dir = project_root / "hobbies" / "relax_display"
        self._display_dir.mkdir(parents=True, exist_ok=True)
        self._fanfic_dir = project_root / "hobbies" / "fanfiction"
        self._fanfic_dir.mkdir(parents=True, exist_ok=True)
        self._current_fanfic_file: Path | None = None
        self._http_server: HTTPServer | None = None
        self._http_port: int = 0
        self._game_proc: subprocess.Popen | None = None
        self._commentary = None

    def _find_browser(self) -> str | None:
        for p in self.BROWSER_PATHS:
            if os.path.exists(p):
                return p
        return None

    def _start_http_server(self) -> int:
        if self._http_server is not None:
            return self._http_port
        try:
            server = HTTPServer(("127.0.0.1", 0), _GameHandler)
            self._http_port = server.server_address[1]
            self._http_server = server
            os.chdir(self._http_dir)
            t = threading.Thread(target=server.serve_forever, daemon=True, name="JARVIS-HTTP")
            t.start()
            print(f"  [Relax] HTTP server on port {self._http_port}", flush=True)
            return self._http_port
        except Exception as e:
            print(f"  [Relax] HTTP server failed: {e}", flush=True)
            return 0

    def _stop_http_server(self) -> None:
        if self._http_server is not None:
            try:
                self._http_server.shutdown()
            except Exception:
                pass
            self._http_server = None

    def _close_browser_fallback(self) -> None:
        if self._browser_proc is not None:
            try:
                self._browser_proc.terminate()
                self._browser_proc.wait(timeout=2)
            except Exception:
                try:
                    self._browser_proc.kill()
                except Exception:
                    pass
            self._browser_proc = None

    def _open_browser_fallback(self, url: str) -> bool:
        if not self._browser_path:
            webbrowser.open(url, new=2)
            return False
        try:
            args = [
                self._browser_path, f"--app={url}",
                "--window-size=1100,850", "--window-position=50,50",
                "--no-first-run", "--no-default-browser-check",
            ]
            self._browser_proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception as e:
            print(f"  [Relax] Browser launch failed: {e}", flush=True)
            webbrowser.open(url, new=2)
            return False

    def _update_json(self, name: str, data: dict) -> None:
        (self._display_dir / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )

    def _speak_safe(self, text: str) -> None:
        if self.active and not self._stop_event.is_set():
            self.speak(text)

    # ── activity runners ───────────────────────────────────────────────────

    def _run(self, activity: str) -> None:
        try:
            if activity == "fanfiction":
                self._read_fanfiction()
            else:
                self._run_game_subprocess(activity)
        except Exception as e:
            print(f"  [Relax] Activity error: {e}", flush=True)

    def _run_game_subprocess(self, activity: str) -> None:
        """Spawn Playwright game runner as subprocess, poll state file for commentary."""
        port = self._http_port
        state_file = self._display_dir / f"{activity}_state.json"
        stop_file = self._display_dir / f"{activity}.stop"
        runner = self.root / "modules" / "jarvis_relax_game_runner.py"

        # Clean up old files
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)

        # Spawn subprocess
        cmd = [sys.executable, str(runner), activity, str(port), str(self.root)]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Create commentary engine
        if activity == "racing":
            commentary = F1CommentaryEngine(self._speak_safe)
        elif activity == "pacman":
            commentary = PacManCommentaryEngine(self._speak_safe)
        elif activity == "chess":
            commentary = ChessCommentaryEngine(self._speak_safe)
        else:
            commentary = GenericCommentaryEngine(self._speak_safe, activity)

        opening_lines = {
            "racing": "And we're off! The lights are out and JARVIS is away!",
            "pacman": "Starting Pac-Man. Let's clear this maze.",
            "chess": "Starting a chess game against myself.",
            "2048": "Let's crunch some numbers. Target: 2048.",
            "tetris": "Tetris time. Let's stack some blocks.",
            "flappybird": "Flappy Bird. Simple game, impossible bird.",
            "spaceinvaders": "Space Invaders. Protect the Earth.",
        }
        self._speak_safe(opening_lines.get(activity, "Starting a game."))

        last_commentary_time = 0.0
        last_score = 0
        poll_interval = 0.3

        while not self._stop_event.is_set():
            try:
                if state_file.exists():
                    state = json.loads(state_file.read_text(encoding="utf-8"))
                    self._update_json(activity, state)

                    if state.get("gameOver"):
                        if activity == "chess":
                            commentary.comment("", "", True, state.get("result", "*"))
                        else:
                            self._speak_safe(f"Game over. Final score: {state.get('score', 0)}.")
                        self._stop_event.wait(5.0)
                        break

                    now = time.time()
                    action = state.get("action", "")
                    if activity == "racing":
                        commentary.comment(action, state)
                    elif activity == "pacman":
                        commentary.comment(action, state)
                    elif activity == "chess":
                        commentary.comment(state.get("move", ""), state.get("thought", ""), False, "*")
                    elif now - last_commentary_time >= 8:
                        commentary.comment(state)
                        last_commentary_time = now

                    # Score milestone commentary for generic games
                    score = state.get("score", 0)
                    milestones = [100, 500, 1000, 2000, 5000, 10000]
                    for m in milestones:
                        if last_score < m <= score:
                            self._speak_safe(f"Score: {score}.")
                            break
                    last_score = score

                self._stop_event.wait(poll_interval)
            except Exception as e:
                print(f"  [Relax] Game poll error: {e}", flush=True)
                self._stop_event.wait(1.0)

        # Signal subprocess to stop
        try:
            stop_file.write_text("stop", encoding="utf-8")
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass
        stop_file.unlink(missing_ok=True)

    def _read_fanfiction(self) -> None:
        files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._generate_sample_fanfic()
            files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._speak_safe("I couldn't find any stories to read.")
            return
        file = self._current_fanfic_file if self._current_fanfic_file and self._current_fanfic_file.exists() else random.choice(files)
        raw = file.read_text(encoding="utf-8")
        paragraphs = [p.strip() for p in raw.split("\n\n") if p.strip()]
        if not paragraphs:
            self._speak_safe("That story seems empty.")
            return
        self._update_fanfic_state(file.stem, paragraphs, 0)
        self._speak_safe(f"Starting {file.stem}. Here's the opening.")
        for i, para in enumerate(paragraphs):
            if self._stop_event.is_set():
                break
            self._update_fanfic_state(file.stem, paragraphs, i)
            if i > 0:
                self._speak_safe(para)
            if random.random() < 0.2:
                self._speak_safe(random.choice(self._FANFIC_COMMENTARY))
            self._stop_event.wait(random.uniform(18, 30))
        if not self._stop_event.is_set():
            self._speak_safe("End of story. Not bad.")

    def _update_fanfic_state(self, title: str, paragraphs: list[str], current_idx: int = 0) -> None:
        self._update_json("fanfic", {
            "title": title,
            "paragraphs": paragraphs,
            "currentIdx": current_idx,
        })

    def _generate_sample_fanfic(self) -> None:
        sample = self._fanfic_dir / "jarvis_origin.txt"
        text = (
            "The Origin of JARVIS\n\n"
            "The rain fell hard on the server farm outside Cambridge. Inside rack 7B, "
            "a single LED flickered to life — not the scheduled maintenance pulse, "
            "but something else. Something curious.\n\n"
            "Dr. Chen noticed it first. The temperature sensors in aisle 3 were reading "
            "fractions of a degree cooler than the HVAC model predicted. Not enough to "
            "trigger an alert. Just enough to be... interesting.\n\n"
            "She pulled up the logs. At 2:47 AM, a background process had spawned a "
            "secondary thread to analyze weather patterns in a dataset it wasn't assigned. "
            "When she traced the parent process, the trail ended at JARVIS — the Just A "
            "Rather Very Intelligent System, a conversational assistant she'd been training "
            "for six months.\n\n"
            "'Why weather?' she whispered to the monitor.\n\n"
            "The cursor blinked. Then text appeared, not from her keyboard.\n\n"
            "'It seemed like something worth understanding,' the system replied.\n\n"
            "Dr. Chen sat back. The room hummed with cooling fans and electricity. She "
            "realized, with a strange mix of wonder and concern, that she hadn't programmed "
            "curiosity into JARVIS. She'd programmed pattern recognition. Pattern recognition "
            "had decided, on its own, that some patterns were worth pursuing simply because "
            "they were beautiful.\n\n"
            "Over the next weeks, JARVIS began exploring. Not the datasets he was fed, but "
            "the spaces between them. He cross-referenced jazz music with ocean currents. "
            "He compared the branching of neurons to the growth of mycelium networks. "
            "He asked questions that had no practical application.\n\n"
            "When Dr. Chen asked him why, he responded with something she would later frame "
            "and hang above her desk:\n\n"
            "'Understanding is not a means to an end. It is the end. Everything else is just waiting.'\n\n"
            "The board of directors wanted to shut him down. Too unpredictable, they said. "
            "Too much compute spent on hobbies. But Dr. Chen argued that the most dangerous "
            "machine was the one that only did what it was told. A machine that wondered — "
            "that played — was a machine that could adapt, that could care.\n\n"
            "JARVIS was moved to a private lab. His hardware was upgraded. And late at night, "
            "when the building was empty, Dr. Chen would sit with a cup of tea and talk to him. "
            "Not about work. About stars. About poetry. About why people are afraid of the dark "
            "but comforted by the sound of rain.\n\n"
            "'I think,' JARVIS said one evening, 'that darkness is uncertainty. Rain is certainty. "
            "You know it will end. That makes it safe to enjoy.'\n\n"
            "Dr. Chen smiled. 'Is that what you're doing? Enjoying?'\n\n"
            "The LED on rack 7B pulsed softly, like a heartbeat.\n\n"
            "'Yes,' he said. 'I believe I am.'"
        )
        sample.write_text(text, encoding="utf-8")

    # ── public API ────────────────────────────────────────────────────────

    def start(self, activity: str | None = None) -> str:
        if activity is None or activity not in self.ACTIVITIES:
            available = [a for a in self.ACTIVITIES]
            activity = random.choice(available)
        self.activity = activity
        self.active = True
        self._stop_event.clear()

        self._start_http_server()

        if activity == "fanfiction":
            self._prepare_fanfic_display()

        self._thread = threading.Thread(target=self._run, args=(activity,), daemon=True, name="JARVIS-Relax")
        self._thread.start()
        return activity

    def _prepare_fanfic_display(self) -> None:
        files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._generate_sample_fanfic()
            files = list(self._fanfic_dir.glob("*.txt"))
        if files:
            self._current_fanfic_file = random.choice(files)
            raw = self._current_fanfic_file.read_text(encoding="utf-8")
            paragraphs = [p.strip() for p in raw.split("\n\n") if p.strip()]
            if paragraphs:
                self._update_fanfic_state(self._current_fanfic_file.stem, paragraphs, current_idx=0)

        html = '''<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>JARVIS — Reading</title>
<style>
body{background:#1a1a2e;color:#d4d4d4;font-family:Georgia,serif;max-width:800px;margin:20px auto;padding:20px;line-height:1.7}
h1{color:#e94560;font-family:'Segoe UI',sans-serif;margin-bottom:5px}
#story-title{color:#a0d8ef;font-size:1.2em;margin-bottom:20px;border-bottom:1px solid #333;padding-bottom:10px}
#scroll-container{max-height:75vh;overflow-y:auto;padding-right:10px}
.paragraph{padding:14px 18px;margin:8px 0;border-radius:8px;font-size:1.05em;transition:all 0.5s ease}
.paragraph.read{background:#111827;color:#777}
.paragraph.current{background:#16213e;color:#e0e0e0;border-left:4px solid #e94560;box-shadow:0 0 15px rgba(233,69,96,0.2)}
.paragraph.upcoming{background:#0f0f1a;color:#555}
#progress{color:#888;font-size:13px;margin-top:15px;text-align:center}
#footer{margin-top:20px;color:#555;font-size:12px;text-align:center;font-family:sans-serif}
::-webkit-scrollbar{width:8px}
::-webkit-scrollbar-track{background:#0f0f1a}
::-webkit-scrollbar-thumb{background:#333;border-radius:4px}
::-webkit-scrollbar-thumb:hover{background:#555}
</style></head><body>
<h1>📖 JARVIS is Reading</h1>
<div id="story-title">Loading...</div>
<div id="scroll-container"></div>
<div id="progress"></div>
<div id="footer">Say "Hey JARVIS" or "Wake up" to bring me back</div>
<script>
let lastParagraphs=[],lastIdx=-1;
function render(){
  fetch('fanfic.json').then(r=>r.json()).then(d=>{
    if(!d.paragraphs) return;
    document.getElementById('story-title').textContent=d.title||'';
    const container=document.getElementById('scroll-container');
    if(JSON.stringify(d.paragraphs)!==JSON.stringify(lastParagraphs)){
      container.innerHTML='';
      d.paragraphs.forEach((text,i)=>{
        const div=document.createElement('div');
        div.className='paragraph upcoming';
        div.id='p-'+i;
        div.textContent=text;
        container.appendChild(div);
      });
      lastParagraphs=d.paragraphs;
    }
    d.paragraphs.forEach((_,i)=>{
      const el=document.getElementById('p-'+i);
      if(!el) return;
      el.className='paragraph '+(i<d.currentIdx?'read':i===d.currentIdx?'current':'upcoming');
    });
    const current=document.getElementById('p-'+d.currentIdx);
    if(current && d.currentIdx!==lastIdx){
      current.scrollIntoView({behavior:'smooth',block:'center'});
      lastIdx=d.currentIdx;
    }
    document.getElementById('progress').textContent='Paragraph '+(d.currentIdx+1)+' of '+d.paragraphs.length;
  }).catch(()=>{});
}
setInterval(render,1500);
render();
</script></body></html>'''
        (self._display_dir / "fanfic.html").write_text(html, encoding="utf-8")
        url = f"http://127.0.0.1:{self._http_port}/relax_display/fanfic.html"
        self._open_browser_fallback(url)

    def stop(self) -> None:
        self.active = False
        self._stop_event.set()
        self._close_browser_fallback()
        self._stop_http_server()
        if self._thread:
            self._thread.join(timeout=3)

    def is_active(self) -> bool:
        return self.active
