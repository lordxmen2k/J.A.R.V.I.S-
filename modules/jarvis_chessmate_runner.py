# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Runner — subprocess Playwright controller.
Turn-based: waits for chessmate_next.txt from main engine before advancing.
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


def main():
    if len(sys.argv) < 3:
        print("Usage: jarvis_chessmate_runner.py <port> <project_root>")
        sys.exit(1)

    port = int(sys.argv[1])
    root = Path(sys.argv[2])
    state_file = root / "hobbies" / "relax_display" / "chessmate_state.json"
    stop_file = root / "hobbies" / "relax_display" / "chessmate.stop"
    next_file = root / "hobbies" / "relax_display" / "chessmate_next.txt"

    stop_file.unlink(missing_ok=True)
    state_file.unlink(missing_ok=True)
    next_file.unlink(missing_ok=True)

    url = f"http://127.0.0.1:{port}/relax_display/chessmate_wrapper.html"

    pw = sync_playwright().start()
    args = [
        "--window-size=1100,900",
        "--window-position=50,50",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-infobars",
    ]
    browser = pw.chromium.launch(headless=False, args=args)
    context = browser.new_context(viewport={"width": 1100, "height": 900})
    page = context.new_page()
    page.goto(url)
    time.sleep(3.0)

    # Inject hook
    try:
        page.evaluate(_CHESSMATE_HOOK)
    except Exception as e:
        print(f"Hook injection failed: {e}", flush=True)

    time.sleep(1.0)

    try:
        while not stop_file.exists():
            try:
                # Read state from wrapper
                raw_state = page.evaluate("() => window._aiState || {}")
                _write_state_safe(state_file, raw_state)

                # Process any pending command from next_file
                if next_file.exists():
                    try:
                        cmd = next_file.read_text(encoding="utf-8").strip()
                        next_file.unlink(missing_ok=True)
                        if cmd == "restart":
                            page.evaluate("() => { window._aiDecision = 'restart'; }")
                        elif cmd == "stockfish":
                            page.evaluate("() => { window._aiDecision = 'stockfish'; }")
                        elif cmd:
                            # Assume it's a move SAN
                            page.evaluate(f"() => {{ window._aiDecision = 'move:{cmd}'; }}")
                    except Exception:
                        pass

            except Exception as e:
                print(f"  [Chessmate Runner] Tick error: {e}", flush=True)

            time.sleep(0.3)

    except KeyboardInterrupt:
        pass
    finally:
        context.close()
        browser.close()
        pw.stop()
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)
        next_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
