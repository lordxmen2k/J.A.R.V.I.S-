#!/usr/bin/env python
"""
JARVIS Elo Tournament — Headless matches vs Stockfish.
Clean output: only moves played, final stats.
"""

import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import chess
import chess.engine

# Add project root to path
root = Path(__file__).parent.resolve()
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "modules"))

from modules.jarvis_chessmate_engine_v13 import ChessmateEngine

# ═══════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════
GAMES_PER_LEVEL = 6
STOCKFISH_TIME = 0.5
JARVIS_COLOR = "white"
K_FACTOR = 32
STARTING_ELO = {"jarvis": 1500, "stockfish": 1500}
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
    elif board.is_stalemate() or board.is_insufficient_material() or board.is_fivefold_repetition():
        return "1/2-1/2", 0.5
    elif board.can_claim_draw():
        return "1/2-1/2", 0.5
    else:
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

def update_elo(jarvis_elo, stockfish_elo, result):
    expected_j = 1 / (1 + 10 ** ((stockfish_elo - jarvis_elo) / 400))
    expected_s = 1 / (1 + 10 ** ((jarvis_elo - stockfish_elo) / 400))
    jarvis_new = jarvis_elo + K_FACTOR * (result - expected_j)
    stockfish_new = stockfish_elo + K_FACTOR * ((1 - result) - expected_s)
    return round(jarvis_new, 1), round(stockfish_new, 1)

def main():
    num_games = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    stockfish_path = find_stockfish()
    if not stockfish_path:
        print("ERROR: Stockfish not found.")
        sys.exit(1)

    data_dir = root / "hobbies" / "relax_display" / "chessmate_data"
    jarvis = ChessmateEngine(data_dir, search_depth=4)
    stockfish = chess.engine.SimpleEngine.popen_uci(stockfish_path)

    jarvis_elo = STARTING_ELO["jarvis"]
    stockfish_elo = STARTING_ELO["stockfish"]
    total_games = jarvis_wins = draws = stockfish_wins = 0
    current_skill = 5
    games_at_level = wins_at_level = 0

    print("=" * 70)
    print("JARVIS ELO TOURNAMENT")
    print("=" * 70)
    print(f"JARVIS depth={jarvis.search_depth} | Stockfish time={STOCKFISH_TIME}s | Games={num_games}")
    print()

    try:
        while total_games < num_games:
            color = JARVIS_COLOR if total_games % 2 == 0 else ("black" if JARVIS_COLOR == "white" else "white")
            print(f"+ GAME {total_games + 1}/{num_games} | JARVIS={color} | Stockfish skill={current_skill} (~{SKILL_TO_ELO.get(current_skill,'?')} Elo)")
            print()

            start = time.time()
            result, history, result_str, jcolor = play_game(jarvis, stockfish, color, current_skill)
            duration = time.time() - start

            jarvis.learn_from_game(history, result_str, jcolor)
            jarvis_elo, stockfish_elo = update_elo(jarvis_elo, stockfish_elo, result)
            total_games += 1
            games_at_level += 1

            if result == 1:
                jarvis_wins += 1
                wins_at_level += 1
                outcome = "** JARVIS WINS **"
            elif result == 0.5:
                draws += 1
                outcome = "** DRAW **"
            else:
                stockfish_wins += 1
                outcome = "** STOCKFISH WINS **"

            print()
            print(f"  Result: {outcome}")
            print(f"  Moves: {len(history)} | Time: {duration:.0f}s")
            print()

            # Auto-calibrate
            if games_at_level >= GAMES_PER_LEVEL:
                wr = wins_at_level / games_at_level
                if wr >= 0.6 and current_skill < 20:
                    current_skill += 1
                    print(f"  >>> Upping Stockfish to skill {current_skill}")
                elif wr <= 0.3 and current_skill > 0:
                    current_skill -= 1
                    print(f"  <<< Dropping Stockfish to skill {current_skill}")
                else:
                    print(f"  === Sweet spot at skill {current_skill} ===")
                games_at_level = wins_at_level = 0
                print()

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        stockfish.quit()

        print("=" * 70)
        print("FINAL STATS")
        print("=" * 70)
        print(f"Total games: {total_games}")
        print(f"JARVIS:     {jarvis_wins}W / {draws}D / {stockfish_wins}L")
        print(f"Win rate:   {jarvis_wins / total_games:.1%}" if total_games else "N/A")
        print(f"JARVIS Elo: {jarvis_elo}")
        print(f"Stockfish Elo: {stockfish_elo}")
        print(f"Peak SF skill: {current_skill}")
        print(f"Mistakes in DB: {len(jarvis.mistakes)}")
        print("=" * 70)

if __name__ == "__main__":
    main()
