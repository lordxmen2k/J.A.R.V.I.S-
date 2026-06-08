#!/usr/bin/env python3
"""
JARVIS Chess vs Stockfish Skill 5 — Run this to see the king safety fixes in action.
"""
import sys, subprocess, time, random
sys.path.insert(0, 'modules')
from jarvis_chessmate_engine_v13 import ChessmateEngine
from pathlib import Path
import chess

STOCKFISH = Path("hobbies/relax_display/stockfish.exe")
DEPTH = 5

print("=" * 60)
print("JARVIS vs Stockfish Skill 5 — Depth 5")
print("=" * 60)

engine = ChessmateEngine(Path("hobbies/relax_display/chessmate_data"), search_depth=DEPTH)

# Launch Stockfish
sf = subprocess.Popen(
    [str(STOCKFISH)],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
)

def sf_cmd(cmd):
    sf.stdin.write(cmd + "\n")
    sf.stdin.flush()

def sf_read_until(needle):
    while True:
        line = sf.stdout.readline().strip()
        if needle in line:
            return line

sf_cmd("uci")
sf_read_until("uciok")
sf_cmd("setoption name UCI_LimitStrength value true")
sf_cmd("setoption name UCI_Elo value 1300")
sf_cmd("setoption name Skill Level value 5")
sf_cmd("isready")
sf_read_until("readyok")

board = chess.Board()
jarvis_color = random.choice([chess.WHITE, chess.BLACK])
print(f"\nJARVIS plays: {'White' if jarvis_color == chess.WHITE else 'Black'}")
print(f"Stockfish Skill 5 (~1300 Elo)\n")

move_num = 1
while not board.is_game_over():
    if board.turn == jarvis_color:
        t0 = time.time()
        move_str, thinking = engine.decide_move(board.fen())
        t1 = time.time()
        board.push_san(move_str)
        print(f"  {move_num}. {move_str:6}  JARVIS  ({t1-t0:.1f}s)")
    else:
        sf_cmd(f"position fen {board.fen()}")
        sf_cmd("go movetime 1000")
        line = sf_read_until("bestmove")
        bestmove = line.split()[1]
        board.push_uci(bestmove)
        print(f"  {move_num}. ...{bestmove:4}  Stockfish")
    
    if board.turn == chess.WHITE:
        move_num += 1
    
    if move_num > 100:
        print("\n  Game stopped at 100 moves (draw).")
        break

print(f"\n{'=' * 60}")
print(f"Result: {board.result()}")
print(f"Outcome: ", end="")
if board.is_checkmate():
    winner = "Black" if board.turn == chess.WHITE else "White"
    print(f"Checkmate — {winner} wins!")
elif board.is_stalemate():
    print("Stalemate — Draw")
elif board.is_insufficient_material():
    print("Insufficient material — Draw")
else:
    print("Draw")
print(f"Moves played: {move_num - 1}")
print(f"{'=' * 60}")

sf_cmd("quit")
sf.wait()
