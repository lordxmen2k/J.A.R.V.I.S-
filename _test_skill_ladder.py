#!/usr/bin/env python
"""
JARVIS Skill Ladder — 1 game per level, climb until JARVIS loses.
"""

import math
import os
import subprocess
import sys
import time
from pathlib import Path

import chess
import chess.engine

root = Path(__file__).parent.resolve()
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "modules"))

from modules.jarvis_chessmate_engine_v13 import ChessmateEngine

STOCKFISH_TIME = 0.5
JARVIS_DEPTH = 6
SKILL_TO_ELO = {
    0: 800, 1: 900, 2: 1000, 3: 1100, 4: 1200,
    5: 1300, 6: 1400, 7: 1500, 8: 1600, 9: 1700,
    10: 1800, 11: 1900, 12: 2000, 13: 2100, 14: 2200,
    15: 2300, 16: 2400, 17: 2500, 18: 2600, 19: 2700, 20: 2800,
}

def find_stockfish():
    candidates = [
        str(root / "hobbies" / "relax_display" / "stockfish.exe"),
        "stockfish",
        "C:\\Program Files\\Stockfish\\stockfish.exe",
        "C:\\stockfish\\stockfish.exe",
    ]
    for c in candidates:
        try:
            result = subprocess.run([c, "uci"], capture_output=True, text=True, timeout=2)
            if "stockfish" in result.stdout.lower() or "id name" in result.stdout.lower():
                return c
        except Exception:
            pass
    return None

def determine_result(board, jarvis_color):
    if board.is_checkmate():
        winner = not board.turn
        if (winner == chess.WHITE and jarvis_color == "white") or \
           (winner == chess.BLACK and jarvis_color == "black"):
            return "1-0" if jarvis_color == "white" else "0-1", 1
        else:
            return "0-1" if jarvis_color == "white" else "1-0", 0
    return "1/2-1/2", 0.5

def play_game(jarvis_engine, stockfish_engine, jarvis_color, stockfish_skill):
    board = chess.Board()
    move_history = []
    stockfish_engine.configure({"Skill Level": stockfish_skill})

    while not board.is_game_over():
        is_jarvis_turn = (board.turn == chess.WHITE and jarvis_color == "white") or \
                         (board.turn == chess.BLACK and jarvis_color == "black")

        if is_jarvis_turn:
            jarvis_engine.clear_transposition_table()
            san, thought = jarvis_engine.decide_move(board.fen())
            try:
                move = board.parse_san(san)
            except ValueError:
                return 0, move_history, "0-1", jarvis_color
            board.push(move)
            move_history.append(san)
            print(f"  JARVIS: {san}")
        else:
            result = stockfish_engine.play(board, chess.engine.Limit(time=STOCKFISH_TIME))
            san = board.san(result.move)
            board.push(result.move)
            move_history.append(san)
            print(f"  Stockfish: {san}")

    result_str, result_float = determine_result(board, jarvis_color)
    return result_float, move_history, result_str, jarvis_color

def main():
    stockfish_path = find_stockfish()
    if not stockfish_path:
        print("ERROR: Stockfish not found.")
        sys.exit(1)

    data_dir = root / "hobbies" / "relax_display" / "chessmate_data"
    jarvis = ChessmateEngine(data_dir, search_depth=JARVIS_DEPTH)
    stockfish = chess.engine.SimpleEngine.popen_uci(stockfish_path)

    current_skill = 5
    results_log = []

    print("=" * 70)
    print("JARVIS SKILL LADDER")
    print("=" * 70)
    print(f"JARVIS depth={JARVIS_DEPTH} | Stockfish time={STOCKFISH_TIME}s")
    print("Climbing 1 game per level until JARVIS loses.")
    print("=" * 70)
    print()

    try:
        while current_skill <= 20:
            color = "white" if len(results_log) % 2 == 0 else "black"
            print(f"+ SKILL {current_skill} (~{SKILL_TO_ELO.get(current_skill,'?')} Elo) | JARVIS={color}")
            print()

            start = time.time()
            result, history, result_str, jcolor = play_game(jarvis, stockfish, color, current_skill)
            duration = time.time() - start

            jarvis.learn_from_game(history, result_str, jcolor)

            if result == 1:
                outcome = "** JARVIS WINS **"
            elif result == 0.5:
                outcome = "** DRAW **"
            else:
                outcome = "** STOCKFISH WINS **"

            print()
            print(f"  Result: {outcome}")
            print(f"  Moves: {len(history)} | Time: {duration:.0f}s")
            print()

            results_log.append((current_skill, result, len(history)))

            if result == 0:
                print("=" * 70)
                print("JARVIS LOST! STOPPING LADDER.")
                print("=" * 70)
                break

            current_skill += 1
            print(f"  >>> Upping Stockfish to skill {current_skill}")
            print()

    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        stockfish.quit()

        print()
        print("=" * 70)
        print("LADDER RESULTS")
        print("=" * 70)
        for skill, result, moves in results_log:
            rstr = "W" if result == 1 else "D" if result == 0.5 else "L"
            print(f"  Skill {skill:2d}: {rstr} | {moves} moves")
        print("=" * 70)
        if results_log:
            last_skill, last_result, _ = results_log[-1]
            if last_result == 0:
                tolerance = last_skill - 1
                print(f"JARVIS TOLERANCE: Skill {tolerance} (did not lose at {tolerance}, lost at {last_skill})")
            else:
                print(f"JARVIS cleared all tested levels up to Skill {last_skill}")
        print("=" * 70)

if __name__ == "__main__":
    main()
