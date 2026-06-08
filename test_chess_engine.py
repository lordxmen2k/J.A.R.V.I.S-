#!/usr/bin/env python3
"""
Quick chess engine test — run this to see the king safety + quiescence fixes in action.
"""
import sys
sys.path.insert(0, 'modules')
from jarvis_chessmate_engine_v13 import ChessmateEngine
from pathlib import Path
import chess, time

engine = ChessmateEngine(Path('hobbies/relax_display/chessmate_data'), search_depth=5)

print("=" * 60)
print("CHESS ENGINE TEST — Depth 5")
print("=" * 60)

# Test 1: Self-play opening
print("\n--- Test 1: Self-play 5 moves ---")
board = chess.Board()
for i in range(5):
    t0 = time.time()
    move, thinking = engine.decide_move(board.fen())
    t1 = time.time()
    print(f"  Move {i+1}: {move:6}  ({t1-t0:.1f}s)  — {thinking[:50]}...")
    board.push_san(move)
    if board.is_game_over():
        break

print(f"\n  Final eval: {engine._handcrafted_eval(board)}")

# Test 2: Exposed king safety (the Qxb7 blunder position)
print("\n--- Test 2: King safety on exposed position ---")
board2 = chess.Board('r2q1rk1/pbp2pbp/2n3p1/4p3/3BP1n1/4P3/PP3PPQ/R4RK1 w - - 0 24')
penalty = engine._king_safety(board2, chess.WHITE)
print(f"  White king safety penalty: {penalty}")
print(f"  (Higher = more exposed. Old engine: ~50. Now: ~150+)")

# Test 3: Tactical position — can engine find safe move?
print("\n--- Test 3: Tactical decision ---")
board3 = chess.Board('r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1')
move, thinking = engine.decide_move(board3.fen())
print(f"  Position: Italian Game opening")
print(f"  Engine plays: {move}")

print("\n" + "=" * 60)
print("Test complete!")
print("=" * 60)
