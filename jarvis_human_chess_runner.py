# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Runner — subprocess Playwright controller.
Turn-based: waits for chessmate_next.txt from main engine before advancing.

v2: Dead-page detection + auto-relaunch + position restore.
"""

import json
import os
import sys
import time
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("Playwright not installed")
    sys.exit(1)


_CHESSMATE_HOOK = """
(function() {
    if (window.__chessmate_hooked) return;
    window.__chessmate_hooked = true;
    window._aiState = {};
    window._aiDecision = null;
    window._aiDecisionConsumed = false;

    function aiFrame() {
        const c = (typeof window.chess !== 'undefined') ? window.chess : null;
        const state = c ? {
            fen: c.fen(),
            turn: c.turn(),
            fullmove: parseInt(c.fen().split(' ')[5]) || 1,
            halfmove: parseInt(c.fen().split(' ')[4]) || 0,
            isCheck: c.in_check(),
            isCheckmate: c.in_checkmate(),
            isDraw: c.in_draw(),
            isGameOver: c.game_over(),
            legalMoves: c.moves(),
            lastMove: (typeof window.lastMove !== 'undefined') ? window.lastMove : '',
            lastThought: (typeof window.lastThought !== 'undefined') ? window.lastThought : '',
            jarvisColor: (typeof window.jarvisColor !== 'undefined') ? window.jarvisColor : 'white',
            moveHistory: (typeof window.moveHistory !== 'undefined') ? window.moveHistory : [],
            gameOver: (typeof window.gameActive !== 'undefined') ? !window.gameActive : false,
        } : {
            fen: '', turn: 'w', fullmove: 1, halfmove: 0,
            isCheck: false, isCheckmate: false, isDraw: false,
            isGameOver: false, legalMoves: [], lastMove: '',
            lastThought: '', jarvisColor: 'white', moveHistory: [], gameOver: false,
        };

        window._aiState = state;

        if (window._aiDecision) {
            const d = window._aiDecision;
            window._aiDecision = null;
            window._aiDecisionConsumed = true;
            try {
                if (d === 'restart') {
                    if (typeof window.startNewGame === 'function') window.startNewGame();
                } else if (d.startsWith && d.startsWith('move:')) {
                    const san = d.substring(5);
                    if (typeof window.makeJarvisMove === 'function') {
                        window.makeJarvisMove(san);
                    }
                } else if (d.startsWith && d.startsWith('opponent:')) {
                    const uci = d.substring(9);
                    if (typeof window.makeOpponentMove === 'function') {
                        window.makeOpponentMove(uci);
                    }
                } else if (d.startsWith && d.startsWith('setname:')) {
                    const name = d.substring(8);
                    if (typeof window.setOpponentName === 'function') {
                        window.setOpponentName(name);
                    }
                } else if (d.startsWith && d.startsWith('setcolor:')) {
                    const color = d.substring(9);
                    window.jarvisColor = color;
                    window.sfColor = color === 'white' ? 'black' : 'white';
                    if (typeof window.setupColorUI === 'function') window.setupColorUI();
                } else if (d === 'stockfish') {
                    if (typeof window.triggerStockfishMove === 'function') {
                        window.triggerStockfishMove();
                    }
                }
            } catch(e) {}
        } else {
            window._aiDecisionConsumed = false;
        }
    }
    setInterval(aiFrame, 100);
})();
"""


def _write_state_safe(state_file: Path, data: dict):
    import tempfile
    dir_ = state_file.parent
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=str(dir_), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False))
        os.replace(tmp_path, state_file)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _launch_page(pw, url):
    """Launch a fresh browser, navigate to wrapper, inject hook."""
    args = [
        "--window-size=1100,900",
        "--window-position=50,50",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-infobars",
        "--disable-gpu",
        "--disable-software-rasterizer",
    ]
    browser = pw.chromium.launch(headless=False, args=args)
    context = browser.new_context(viewport={"width": 1100, "height": 900})
    page = context.new_page()
    page.goto(url)
    time.sleep(3.0)
    try:
        page.evaluate(_CHESSMATE_HOOK)
    except Exception as e:
        print(f"Hook injection failed: {e}", flush=True)
    time.sleep(1.0)
    return browser, context, page


def _restore_game(page, state_file: Path):
    """If a previous state exists, restore the game position in the wrapper."""
    if not state_file.exists():
        return False
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
        fen = state.get("fen", "")
        if not fen or fen == "startpos":
            return False
        history = state.get("moveHistory", [])
        jcolor = state.get("jarvisColor", "white")
        lthought = state.get("lastThought", "")
        page.evaluate(
            "() => { if (typeof window.loadFromFen === 'function') { "
            "window.loadFromFen("
            + json.dumps(fen) + ", "
            + json.dumps(history) + ", "
            + json.dumps(jcolor) + ", "
            + json.dumps(lthought) +
            "); } }"
        )
        print("  [Human Chess Runner] Game restored from state.", flush=True)
        return True
    except Exception as e:
        print(f"  [Human Chess Runner] Restore failed: {e}", flush=True)
        return False


def main():
    if len(sys.argv) < 3:
        print("Usage: jarvis_chessmate_runner.py <port> <project_root>")
        sys.exit(1)

    port = int(sys.argv[1])
    root = Path(sys.argv[2])
    state_file = root / "hobbies" / "human_chess" / "human_chess_state.json"
    stop_file = root / "hobbies" / "human_chess" / "human_chess.stop"
    next_file = root / "hobbies" / "human_chess" / "human_chess_next.txt"

    print(f"  [Human Chess Runner] Starting — port={port}, root={root}", flush=True)
    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)
    next_file.unlink(missing_ok=True)

    url = f"http://127.0.0.1:{port}/human_chess/human_chess_wrapper.html"

    pw = sync_playwright().start()
    browser, context, page = _launch_page(pw, url)
    _restore_game(page, state_file)

    consecutive_failures = 0
    MAX_FAILURES = 5
    TICK_INTERVAL = 0.3
    tick_count = 0
    last_status_print = time.time()

    try:
        while not stop_file.exists():
            tick_count += 1
            tick_ok = False
            try:
                raw_state = page.evaluate("() => window._aiState || {}")
                raw_state["_runner_alive"] = time.time()
                _write_state_safe(state_file, raw_state)
                tick_ok = True
                consecutive_failures = 0
                # Print heartbeat every 30s
                if time.time() - last_status_print > 30:
                    fen = raw_state.get("fen", "")[:30]
                    turn = raw_state.get("turn", "?")
                    last = raw_state.get("lastMove", "?")
                    print(f"  [Human Chess Runner] Alive — turn={turn} last={last} fen={fen}...", flush=True)
                    last_status_print = time.time()
            except Exception as e:
                consecutive_failures += 1
                print(
                    f"  [Human Chess Runner] Tick error ({consecutive_failures}/{MAX_FAILURES}): {e}",
                    flush=True,
                )

            if not tick_ok and consecutive_failures >= MAX_FAILURES:
                # Check if user requested a stop — don't relaunch if shutting down
                if stop_file.exists():
                    print("  [Human Chess Runner] Stop requested — not relaunching.", flush=True)
                    break

                # Check if browser process is actually gone (user closed window)
                # vs. just a page crash.  If process is gone, respect the close.
                try:
                    browser_pid = browser.process.pid if browser and browser.process else None
                    if browser_pid:
                        import psutil
                        if not psutil.pid_exists(browser_pid):
                            print("  [Human Chess Runner] Browser was closed by user — not relaunching.", flush=True)
                            break
                except Exception:
                    pass  # psutil not available, fall through to relaunch

                print("  [Human Chess Runner] Page appears dead — relaunching browser...", flush=True)
                try:
                    context.close()
                    browser.close()
                except Exception as close_err:
                    print(f"  [Human Chess Runner] Close error: {close_err}", flush=True)
                try:
                    browser, context, page = _launch_page(pw, url)
                    _restore_game(page, state_file)
                    consecutive_failures = 0
                    tick_count = 0
                    last_status_print = time.time()
                    print("  [Human Chess Runner] Browser relaunched and game restored.", flush=True)
                except Exception as relaunch_err:
                    print(f"  [Human Chess Runner] Relaunch failed: {relaunch_err}", flush=True)
                    time.sleep(2.0)

            # Process commands even if tick failed (may be recoverable)
            if next_file.exists():
                try:
                    cmd = next_file.read_text(encoding="utf-8").strip()
                    next_file.unlink(missing_ok=True)
                    print(f"  [Human Chess Runner] Command received: {cmd}", flush=True)
                    if cmd == "restart":
                        page.evaluate("() => { window._aiDecision = 'restart'; }")
                    elif cmd == "stockfish":
                        page.evaluate("() => { window._aiDecision = 'stockfish'; }")
                    elif cmd:
                        # Pass raw command — wrapper hook handles move:/opponent:/setname:/setcolor: prefixes
                        import json as _json
                        js_cmd = _json.dumps(cmd)
                        page.evaluate(f"() => {{ window._aiDecision = {js_cmd}; }}")
                except Exception as cmd_err:
                    print(f"  [Human Chess Runner] Command error: {cmd_err}", flush=True)

            time.sleep(TICK_INTERVAL)

    except KeyboardInterrupt:
        print("  [Human Chess Runner] Interrupted — shutting down.", flush=True)
    finally:
        print("  [Human Chess Runner] Cleanup started.", flush=True)
        try:
            context.close()
        except Exception:
            pass
        try:
            browser.close()
        except Exception:
            pass
        try:
            pw.stop()
        except Exception:
            pass
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)
        next_file.unlink(missing_ok=True)
        print("  [Human Chess Runner] Cleanup complete.", flush=True)


if __name__ == "__main__":
    main()
