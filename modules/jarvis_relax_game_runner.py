# -*- coding: utf-8 -*-
"""
JARVIS Relax Mode — Playwright Game Runner (subprocess) with in-page JS hooks.
Injects JS agents that hook into game loops at 60fps for real-time control.
Python layer reads _aiState, makes strategic decisions, writes _aiDecision,
and verifies actions.
"""

import json
import os
import sys
import tempfile
import time
from collections import deque
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("Playwright not installed")
    sys.exit(1)


# ══════════════════════════════════════════════════════════════════════════════
#  JS HOOKS — Injected into each game page, run at game speed (60fps)
# ══════════════════════════════════════════════════════════════════════════════




_2048_HOOK = """
(function() {
    if (window.__jarvis_hooked) return;
    window.__jarvis_hooked = true;
    window._aiState = {};
    window._aiDecision = null;
    window._aiDecisionConsumed = false;

    function readGrid() {
        const grid = [[0,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];
        // Read from tile DOM elements — works even during animations
        document.querySelectorAll('.tile').forEach(el => {
            const cls = el.className;
            const posMatch = cls.match(/tile-position-(\\d)-(\\d)/);
            const valMatch = cls.match(/tile-(\\d+)(?!\\d)/);  // exclude tile-new, tile-merged etc.
            if (posMatch && valMatch) {
                const col = parseInt(posMatch[1]) - 1;  // 1-indexed → 0-indexed
                const row = parseInt(posMatch[2]) - 1;
                const val = parseInt(valMatch[1]);
                if (col >= 0 && col < 4 && row >= 0 && row < 4)
                    grid[row][col] = Math.max(grid[row][col], val);
            }
        });
        return grid;
    }

    function aiFrame() {
        const container = document.querySelector('.game-container');
        const scoreEl   = document.querySelector('.score-container');
        const score = scoreEl ? (parseInt(scoreEl.textContent.trim()) || 0) : 0;
        const over  = !!(container && container.classList.contains('game-over'));
        const won   = !!(container && container.classList.contains('game-won'));
        const grid  = readGrid();
        const maxTile = grid.reduce((m, row) => Math.max(m, ...row), 0);

        window._aiState = {
            score, over, won, grid, gameOver: over, maxTile,
        };

        if (window._aiDecision) {
            const d = window._aiDecision;
            window._aiDecision = null;
            window._aiDecisionConsumed = true;
            try {
                // 'restart' — click the retry button if visible, otherwise send 'r'
                if (d === 'restart') {
                    const btn = document.querySelector('.retry-button') || document.querySelector('.restart-button');
                    if (btn) btn.click();
                    else document.dispatchEvent(new KeyboardEvent('keydown', {keyCode: 82, bubbles: true}));
                } else {
                    const map = {up: 38, down: 40, left: 37, right: 39};
                    const code = map[d];
                    if (code) document.dispatchEvent(new KeyboardEvent('keydown', {keyCode: code, which: code, bubbles: true}));
                }
            } catch(e) {}
        } else {
            window._aiDecisionConsumed = false;
        }
        requestAnimationFrame(aiFrame);
    }
    requestAnimationFrame(aiFrame);
})();
"""

_TETRIS_HOOK = """
(function() {
    if (window.__jarvis_hooked) return;
    window.__jarvis_hooked = true;
    window._aiState = {};
    window._aiDecision = null;
    window._aiDecisionConsumed = false;

    // ── Key codes
    const KEY_LEFT  = 37;
    const KEY_RIGHT = 39;
    const KEY_UP    = 38;  // rotate
    const KEY_DOWN  = 40;  // soft drop
    const KEY_SPACE = 32;  // hard drop (if supported)

    function fireKey(code) {
        const e = new KeyboardEvent('keydown', {keyCode: code, which: code, bubbles: true, cancelable: true});
        document.dispatchEvent(e);
        window.dispatchEvent(e);
    }

    // ── Board reading: try multiple Tetris implementations
    // Supports: Tetris by michael-klein, jakesgordon, and common HTML5 variants
    function readBoard() {
        // Method 1: exposed JS game object
        try {
            // jakesgordon / common pattern
            if (typeof board !== 'undefined' && board.rows) return { grid: board.rows, piece: typeof piece !== 'undefined' ? piece : null };
            if (typeof game !== 'undefined') {
                if (game.board) return { grid: game.board, piece: game.current || game.piece || null };
                if (game.grid)  return { grid: game.grid,  piece: game.current || game.piece || null };
            }
        } catch(e) {}

        // Method 2: canvas pixel scan (fallback — always works)
        return { grid: null, piece: null };
    }

    function readScore() {
        // Try several common score element IDs/classes
        const ids = ['score', 'scoreValue', 'score-value', 'points'];
        for (const id of ids) {
            const el = document.getElementById(id) || document.querySelector('.' + id);
            if (el) { const v = parseInt(el.textContent); if (!isNaN(v)) return v; }
        }
        return 0;
    }

    function readLines() {
        const ids = ['lines', 'linesValue', 'lines-value'];
        for (const id of ids) {
            const el = document.getElementById(id) || document.querySelector('.' + id);
            if (el) { const v = parseInt(el.textContent); if (!isNaN(v)) return v; }
        }
        return 0;
    }

    function isGameOver() {
        try {
            if (typeof game !== 'undefined') {
                if (game.over !== undefined) return !!game.over;
                if (game.gameOver !== undefined) return !!game.gameOver;
                if (game.isOver !== undefined) return !!game.isOver;
            }
            // DOM check: game-over overlay visible
            const el = document.querySelector('.game-over, #game-over, .gameover, [class*="game-over"]');
            if (el && el.offsetParent !== null) return true;
        } catch(e) {}
        return false;
    }

    // ── AI: column-height heuristic Tetris AI
    // Fires key sequences to move/rotate the current piece to its best column.
    // Runs on a slower interval (every ~500ms) to not flood the game with keys.
    window._tetrisAITick = 0;
    window._tetrisAIInterval = 18; // frames between AI decisions (~300ms at 60fps)
    window._tetrisMoveQueue  = [];  // queued keystrokes
    window._tetrisKeyInterval = null;

    function drainQueue() {
        if (window._tetrisMoveQueue.length === 0) return;
        const code = window._tetrisMoveQueue.shift();
        fireKey(code);
    }

    function getColumnHeights(grid) {
        if (!grid || !grid.length) return null;
        const rows = grid.length;
        const cols = grid[0].length || 10;
        const heights = new Array(cols).fill(0);
        for (let c = 0; c < cols; c++) {
            for (let r = 0; r < rows; r++) {
                if (grid[r][c]) { heights[c] = rows - r; break; }
            }
        }
        return heights;
    }

    function scoreBoard(heights) {
        if (!heights) return 0;
        const cols = heights.length;
        let score = 0;
        // Penalise height
        for (const h of heights) score -= h * 2;
        // Penalise bumpiness (difference between adjacent columns)
        for (let i = 0; i < cols - 1; i++) score -= Math.abs(heights[i] - heights[i+1]) * 3;
        // Prefer keeping center columns lower
        return score;
    }

    function chooseAction(grid, piece) {
        if (!grid) {
            // No board data — use timer-based heuristic:
            // Rotate occasionally, drift left/right to fill gaps
            const r = Math.random();
            if (r < 0.15) return [KEY_UP];             // rotate
            if (r < 0.35) return [KEY_LEFT];            // left
            if (r < 0.55) return [KEY_RIGHT];           // right
            return [KEY_DOWN, KEY_DOWN];                 // drop faster
        }

        const heights = getColumnHeights(grid);
        if (!heights) return [KEY_DOWN];

        // Find the two lowest columns and move toward them
        let minH = Infinity, minCol = 4;
        for (let i = 1; i < heights.length - 1; i++) {
            if (heights[i] < minH) { minH = heights[i]; minCol = i; }
        }

        // Estimate current piece column (middle of board if unknown)
        const curCol = piece ? (piece.x !== undefined ? piece.x : 4) : 4;
        const cols = heights.length;
        const midCol = Math.floor(cols / 2);

        const keys = [];
        // Occasionally rotate to vary piece orientation
        if (Math.random() < 0.25) keys.push(KEY_UP);

        // Move toward lowest column
        if (curCol > minCol + 1)      keys.push(KEY_LEFT);
        else if (curCol < minCol - 1) keys.push(KEY_RIGHT);
        else {
            // Already near target — soft drop
            keys.push(KEY_DOWN);
            if (Math.random() < 0.3) keys.push(KEY_DOWN);
        }

        return keys.length ? keys : [KEY_DOWN];
    }

    // ── Main frame loop
    function aiFrame() {
        const score    = readScore();
        const lines    = readLines();
        const over     = isGameOver();
        const { grid, piece } = readBoard();

        window._aiState = {
            score:    score,
            lines:    lines,
            gameOver: over,
        };

        // Drain one queued keystroke per frame
        drainQueue();

        // AI decision every N frames
        window._tetrisAITick++;
        if (window._tetrisAITick >= window._tetrisAIInterval) {
            window._tetrisAITick = 0;
            if (!over) {
                const keys = chooseAction(grid, piece);
                window._tetrisMoveQueue.push(...keys);
            }
        }

        // Python override
        if (window._aiDecision) {
            const d = window._aiDecision;
            window._aiDecision = null;
            window._aiDecisionConsumed = true;
            const map = {left: KEY_LEFT, right: KEY_RIGHT, rotate: KEY_UP, drop: KEY_DOWN, harddrop: KEY_SPACE};
            if (map[d]) fireKey(map[d]);
        } else {
            window._aiDecisionConsumed = false;
        }

        requestAnimationFrame(aiFrame);
    }
    requestAnimationFrame(aiFrame);
})();
"""

_CHESS_HOOK = """
(function() {
    if (window.__jarvis_hooked) return;
    window.__jarvis_hooked = true;
    window._aiState = {};
    window._aiDecision = null;
    window._aiDecisionConsumed = false;
    window._chessLastMove = '';
    window._chessMoveCount = 0;

    // New wrapper exposes state directly on window — no network interception needed.

    function readChessState() {
        // New chess_wrapper.html exposes everything directly on window
        const ch = (typeof chess !== 'undefined') ? chess : null;
        const jarvisColor = (typeof window.jarvisColor !== 'undefined') ? window.jarvisColor : '';
        const sfColor     = (typeof window.sfColor     !== 'undefined') ? window.sfColor     : '';
        const thought     = (typeof window.lastThought !== 'undefined') ? window.lastThought : '';
        const moveHist    = (typeof window.moveHistory !== 'undefined') ? window.moveHistory : [];
        const gameActive  = (typeof window.gameActive  !== 'undefined') ? window.gameActive  : false;

        // Sync lastMove from wrapper
        if (typeof window.lastMove !== 'undefined' && window.lastMove && window.lastMove !== window._chessLastMove) {
            window._chessLastMove = window.lastMove;
            window._chessMoveCount++;
        }

        let fen = '', gameOver = false, turn = 'w', inCheck = false, result = '*';
        try {
            if (ch && ch.fen) {
                fen      = ch.fen();
                gameOver = ch.game_over ? ch.game_over() : false;
                turn     = ch.turn();
                inCheck  = ch.in_check ? ch.in_check() : false;
                if (gameOver) {
                    const mated = ch.in_checkmate ? ch.in_checkmate() : false;
                    result = mated ? (turn === 'w' ? '0-1' : '1-0') : '1/2-1/2';
                }
            }
        } catch(e) {}

        return {
            fen:         fen,
            move:        window._chessLastMove,
            thought:     thought,
            gameOver:    gameOver,
            gameActive:  gameActive,
            turn:        turn,
            inCheck:     inCheck,
            moveCount:   window._chessMoveCount,
            result:      result,
            jarvisColor: jarvisColor,
            sfColor:     sfColor,
            moveHistory: moveHist.slice(-10),
        };
    }

    function aiFrame() {
        const state = readChessState();
        window._aiState = state;
        window._aiDecisionConsumed = false;
        requestAnimationFrame(aiFrame);
    }
    requestAnimationFrame(aiFrame);
})();
"""

_HOOKS = {
    "2048": _2048_HOOK,
    "tetris": _TETRIS_HOOK,
    "chess": _CHESS_HOOK,
}


# ══════════════════════════════════════════════════════════════════════════════
#  GAME MEMORY & DECISION ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class GameMemory:
    def __init__(self, window_size: int = 20):
        self.history = deque(maxlen=window_size)
        self.last_decision_time = 0.0
        self.last_action = ""
        self.flags = {}  # e.g. {"start_sent": True}

    def push(self, state: dict):
        self.history.append({**state, "_t": time.time()})

    def velocity_trend(self) -> float:
        if len(self.history) < 2:
            return 0.0
        return self.history[-1].get("vel", 0) - self.history[-2].get("vel", 0)

    def predict_position(self, frames_ahead: int, gravity: float = 0.25) -> float:
        if not self.history:
            return 0.0
        vel = self.history[-1].get("vel", 0)
        pos = self.history[-1].get("pos", 0)
        for _ in range(frames_ahead):
            vel += gravity
            pos += vel
        return pos

    def time_since_last_decision(self) -> float:
        return time.time() - self.last_decision_time

    def cooldown_ok(self, cooldown_s: float) -> bool:
        return self.time_since_last_decision() >= cooldown_s


def _evaluate_2048(grid: list, move: str) -> float:
    """Heuristic evaluation after simulating `move`. Returns -99999 for invalid moves."""
    size = 4
    new_grid = [row[:] for row in grid]
    moved = False
    score = 0.0

    def slide_left(row):
        nonlocal score, moved
        orig = row[:]
        filtered = [x for x in row if x != 0]
        merged, skip = [], False
        for i in range(len(filtered)):
            if skip:
                skip = False
                continue
            if i + 1 < len(filtered) and filtered[i] == filtered[i + 1]:
                v = filtered[i] * 2
                merged.append(v)
                score += v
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
            col = slide_left([new_grid[r][c] for r in range(size)])
            for r in range(size):
                new_grid[r][c] = col[r]
    elif move == "down":
        for c in range(size):
            col = slide_left([new_grid[r][c] for r in range(size)][::-1])[::-1]
            for r in range(size):
                new_grid[r][c] = col[r]

    if not moved:
        return -99999.0

    h = 0.0

    # 1. MONOTONICITY — strongly reward tiles decreasing toward bottom-left corner
    #    (bottom-left is more stable than top-left since new tiles spawn top)
    mono_weights = [
        [16,  8,  4,  2],
        [32, 16,  8,  4],
        [64, 32, 16,  8],
        [128, 64, 32, 16],
    ]
    for r in range(size):
        for c in range(size):
            h += new_grid[r][c] * mono_weights[r][c]

    # 2. SMOOTHNESS — penalise large differences between adjacent tiles
    smooth = 0.0
    for r in range(size):
        for c in range(size):
            v = new_grid[r][c]
            if v == 0:
                continue
            if c + 1 < size and new_grid[r][c + 1]:
                smooth -= abs(v - new_grid[r][c + 1])
            if r + 1 < size and new_grid[r + 1][c]:
                smooth -= abs(v - new_grid[r + 1][c])
    h += smooth * 0.3

    # 3. EMPTY CELLS — more room = more options
    empty = sum(1 for r in new_grid for v in r if v == 0)
    h += empty * 100

    # 4. MAX TILE in bottom-left corner
    max_tile = max(max(r) for r in new_grid)
    if new_grid[3][0] == max_tile:
        h += max_tile * 10
    elif new_grid[3][1] == max_tile or new_grid[2][0] == max_tile:
        h += max_tile * 3

    # 5. MERGE POTENTIAL — adjacent matching tiles
    for r in range(size):
        for c in range(size - 1):
            if new_grid[r][c] and new_grid[r][c] == new_grid[r][c + 1]:
                h += new_grid[r][c] * 2
    for c in range(size):
        for r in range(size - 1):
            if new_grid[r][c] and new_grid[r][c] == new_grid[r + 1][c]:
                h += new_grid[r][c] * 2

    return h + score


def _decide_2048(state: dict, memory: GameMemory) -> str:
    if state.get("over"):
        return "restart"
    grid = state.get("grid", [])
    if not grid or all(v == 0 for row in grid for v in row):
        return "up"

    moves = ["up", "right", "down", "left"]

    # 1-level lookahead: evaluate each move
    scores: dict = {}
    for m in moves:
        scores[m] = _evaluate_2048(grid, m)

    # 2-level lookahead for the top 2 candidates (depth-2 expectimax approximation)
    top2 = sorted(scores, key=scores.get, reverse=True)[:2]
    for m in top2:
        if scores[m] <= -99999:
            continue
        # Simulate the grid after move m
        sim_grid = _simulate_move_2048(grid, m)
        if sim_grid is None:
            continue
        # Look one more level deep
        child_scores = [_evaluate_2048(sim_grid, m2) for m2 in moves]
        best_child = max(child_scores)
        scores[m] = scores[m] * 0.6 + best_child * 0.4  # weighted blend

    best = max(scores, key=scores.get)
    if scores[best] <= -99999:
        # Fallback: any valid move
        valid = [m for m in moves if scores[m] > -99999]
        return valid[0] if valid else "up"
    return best


def _simulate_move_2048(grid: list, move: str):
    """Return new grid after move, or None if invalid (no change)."""
    size = 4
    new_grid = [row[:] for row in grid]
    moved = False

    def slide(row):
        nonlocal moved
        orig = row[:]
        filtered = [x for x in row if x]
        merged, skip = [], False
        for i in range(len(filtered)):
            if skip:
                skip = False
                continue
            if i + 1 < len(filtered) and filtered[i] == filtered[i + 1]:
                merged.append(filtered[i] * 2)
                skip = True
            else:
                merged.append(filtered[i])
        while len(merged) < size:
            merged.append(0)
        if merged != orig:
            moved = True
        return merged

    if move == "left":
        for r in range(size): new_grid[r] = slide(new_grid[r])
    elif move == "right":
        for r in range(size): new_grid[r] = slide(new_grid[r][::-1])[::-1]
    elif move == "up":
        for c in range(size):
            col = slide([new_grid[r][c] for r in range(size)])
            for r in range(size): new_grid[r][c] = col[r]
    elif move == "down":
        for c in range(size):
            col = slide([new_grid[r][c] for r in range(size)][::-1])[::-1]
            for r in range(size): new_grid[r][c] = col[r]
    return new_grid if moved else None


def _decide_tetris(state: dict, memory: GameMemory) -> str:
    # The JS hook handles all piece movement at 60fps via its own AI.
    # Python layer: restart on game over.
    if state.get("gameOver"):
        if memory.cooldown_ok(2.0):
            memory.last_decision_time = time.time()
            return "harddrop"  # some versions restart on space
    return ""


def _decide_chess(state: dict, memory: GameMemory) -> str:
    # Chess self-play: the wrapper drives its own engine; Python is observer only.
    # If the game is over, signal for display (no action needed from runner).
    if state.get("gameOver"):
        memory.flags["chess_over"] = True
    return ""


_DECIDERS = {
    "2048": _decide_2048,
    "tetris": _decide_tetris,
    "chess": _decide_chess,
}


# ══════════════════════════════════════════════════════════════════════════════
#  ACTION SENDER & STATE WRITER
# ══════════════════════════════════════════════════════════════════════════════

def _send_action(page, action: str, activity: str):
    """Write decision to _aiDecision; JS hook consumes it at 60fps."""
    if not action:
        return
    try:
        page.evaluate(f"() => {{ window._aiDecision = '{action}'; }}")
    except Exception:
        pass


def _write_state_safe(state_file: Path, data: dict):
    """Windows-safe atomic write using same-directory temp file."""
    dir_ = state_file.parent
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=dir_, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False))
        os.replace(tmp_path, state_file)
    except Exception:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _verify_action(page, expected_action: str, timeout_ms: int = 100) -> bool:
    """Check if _aiDecision was consumed by the JS hook."""
    if not expected_action:
        return True
    deadline = time.time() + (timeout_ms / 1000)
    while time.time() < deadline:
        try:
            consumed = page.evaluate("() => window._aiDecisionConsumed")
            if consumed:
                return True
        except Exception:
            pass
        time.sleep(0.016)
    return False


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    if len(sys.argv) < 4:
        print("Usage: jarvis_relax_game_runner.py <activity> <port> <project_root>")
        sys.exit(1)

    activity = sys.argv[1]
    port = int(sys.argv[2])
    root = Path(sys.argv[3])
    state_file = root / "hobbies" / "relax_display" / f"{activity}_state.json"
    stop_file = root / "hobbies" / "relax_display" / f"{activity}.stop"

    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)

    urls = {
        "chess": f"http://127.0.0.1:{port}/relax_display/chess_wrapper.html",
        "2048": f"http://127.0.0.1:{port}/games/2048/index.html",
        "tetris": f"http://127.0.0.1:{port}/relax_display/tetris_wrapper.html",
    }
    url = urls.get(activity)
    if not url:
        print(f"Unknown activity: {activity}")
        sys.exit(1)

    pw = sync_playwright().start()
    args = [
        "--window-size=1100,850",
        "--window-position=50,50",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-infobars",
    ]
    browser = pw.chromium.launch(headless=False, args=args)
    context = browser.new_context(viewport={"width": 1100, "height": 850})
    page = context.new_page()
    page.goto(url)
    time.sleep(2.0)

    # Mute audio to prevent sound API errors from blocking game logic
    try:
        page.evaluate("""() => {
            try {
                if (typeof buzz !== 'undefined' && buzz.all) buzz.all().mute();
                if (typeof AudioContext !== 'undefined') {
                    const _orig = AudioContext.prototype.resume;
                    AudioContext.prototype.resume = function() { return Promise.resolve(); };
                }
            } catch(e) {}
        }""")
    except Exception:
        pass

    # Inject JS hook for real-time control (after page loaded)
    hook = _HOOKS.get(activity)
    if hook:
        try:
            page.evaluate(hook)
        except Exception as e:
            print(f"Hook injection failed: {e}", flush=True)

    # Warm-up: let the hook start running
    time.sleep(0.5)

    memory = GameMemory(window_size=20)
    decider = _DECIDERS.get(activity, lambda s, m: "")
    poll_interval = 0.05 if activity in ("flappybird", "racing") else 0.15
    consecutive_verify_fails = 0

    try:
        while not stop_file.exists():
            try:
                # Read state from JS hook
                raw_state = page.evaluate("() => window._aiState || {}")
                memory.push(raw_state)

                # AI decides (strategy layer)
                action = decider(raw_state, memory)

                # Send action to JS hook
                if action:
                    _send_action(page, action, activity)
                    ok = _verify_action(page, action, timeout_ms=80)
                    if not ok:
                        consecutive_verify_fails += 1
                        if consecutive_verify_fails > 3:
                            try:
                                page.evaluate(f"() => {{ try {{ window._aiDecision = '{action}'; }} catch(e) {{}} }}")
                            except Exception:
                                pass
                    else:
                        consecutive_verify_fails = 0

                # Write state file for commentary engine
                output = {
                    "action": action,
                    **raw_state,
                    "_predicted_pos_12f": memory.predict_position(12),
                    "_time": time.time(),
                }
                _write_state_safe(state_file, output)

            except Exception as e:
                print(f"  [Runner] Tick error: {e}", flush=True)

            time.sleep(poll_interval)

    except KeyboardInterrupt:
        pass
    finally:
        context.close()
        browser.close()
        pw.stop()
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
