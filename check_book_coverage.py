#!/usr/bin/env python3
"""
Check opening book coverage for critical lines.
Report missing positions and suggest moves from known theory.
"""
import json, math, chess
from pathlib import Path

BOOK_PATH = Path("hobbies/relax_display/chessmate_data/chessmate_openings.json")
MIN_GAMES = 200

book = json.load(open(BOOK_PATH))
print(f"Loaded book: {len(book):,} positions")

# Critical test positions — all verified legal
test_lines = [
    # Modern / Pirc against 1.e4
    ("Modern 4.Be2",       ["e4","g6","Nf3","d6","Nc3","Nf6","Be2"]),
    ("Modern 4.h3",        ["e4","g6","Nf3","d6","Nc3","Nf6","h3"]),
    ("Modern 4.Bc4",       ["e4","g6","Nf3","d6","Nc3","Nf6","Bc4"]),
    ("Modern 4.a4",        ["e4","g6","Nf3","d6","Nc3","Nf6","a4"]),
    ("Modern 4.Bb5+ Bd7",  ["e4","g6","Nf3","d6","Nc3","Nf6","Bb5+","Bd7"]),
    ("Modern 4.Bb5+ Nbd7", ["e4","g6","Nf3","d6","Nc3","Nf6","Bb5+","Nbd7"]),
    # King's Indian
    ("KID 4.Be2",          ["e4","g6","d4","Nf6","Nc3","Bg7","Be2"]),
    ("KID 4.f4",           ["e4","g6","d4","Nf6","Nc3","Bg7","f4"]),
    # Najdorf
    ("Najdorf 6.Be2",      ["e4","c5","Nf3","d6","d4","cxd4","Nxd4","Nf6","Nc3","a6","Be2"]),
    ("Najdorf 6.Be3",      ["e4","c5","Nf3","d6","d4","cxd4","Nxd4","Nf6","Nc3","a6","Be3"]),
    ("Najdorf 6.Bg5",      ["e4","c5","Nf3","d6","d4","cxd4","Nxd4","Nf6","Nc3","a6","Bg5"]),
    # French
    ("French Winawer",     ["e4","e6","d4","d5","Nc3","Bb4","e5"]),
    ("French 3.Nd2",       ["e4","e6","d4","d5","Nd2"]),
    # Caro-Kann
    ("Caro 4.Nf3",         ["e4","c6","d4","d5","Nc3","dxe4","Nxe4","Nd7"]),
    # Scandinavian
    ("Scandi 3.Nc3",       ["e4","d5","exd5","Qxd5","Nc3"]),
    # Alekhine
    ("Alekhine 4.Nf3",     ["e4","Nf6","e5","Nd5","d4","d6","Nf3"]),
    # 1.d4 openings
    ("London",             ["d4","Nf6","Nf3","e6","Bf4"]),
    ("QGD 3.Nc3",          ["d4","d5","c4","e6","Nc3"]),
    ("QGD 3.Nf3",          ["d4","d5","c4","e6","Nf3"]),
    ("KID 4.e4",           ["d4","Nf6","c4","g6","Nc3","Bg7","e4"]),
    ("KID 4.Nf3",          ["d4","Nf6","c4","g6","Nc3","Bg7","Nf3"]),
    ("Grunfeld 4.Nf3",     ["d4","Nf6","c4","g6","Nc3","d5","Nf3"]),
    ("Nimzo 4.e3",         ["d4","Nf6","c4","e6","Nc3","Bb4","e3"]),
    ("Nimzo 4.Qc2",        ["d4","Nf6","c4","e6","Nc3","Bb4","Qc2"]),
    ("Benoni",             ["d4","Nf6","c4","c5","d5","e6","Nc3","exd5","cxd5","d6","Nf3"]),
]

missing = []
present = []

for name, moves in test_lines:
    board = chess.Board()
    for m in moves:
        board.push_san(m)
    key = " ".join(board.fen().split()[:2])
    entry = book.get(key)
    if not entry:
        missing.append((name, moves, key))
    else:
        good = [s for s, st in entry.items() if st.get("games", 0) >= MIN_GAMES]
        present.append((name, len(entry), len(good)))

print("\n" + "="*60)
print("MISSING FROM BOOK (ZERO coverage):")
print("="*60)
for name, moves, key in missing:
    print(f"\n  {name}")
    print(f"    Moves: {' '.join(moves)}")
    print(f"    Key:   {key}")

print("\n" + "="*60)
print("PRESENT IN BOOK:")
print("="*60)
for name, total, good in present:
    status = "[OK]" if good >= 2 else "[WARN] only 1 move"
    print(f"  {status} {name:30s}  total={total:3d}  above_threshold={good:3d}")

print("\n" + "="*60)
print("SUMMARY STATS")
print("="*60)
print(f"Total positions:      {len(book):,}")

sparse = [(k, len(v)) for k, v in book.items() if len(v) <= 2]
print(f"Positions with 1-2 moves: {len(sparse):,}")

barren = [k for k, v in book.items() if not any(st.get("games",0) >= MIN_GAMES for st in v.values())]
print(f"Positions with NO moves above {MIN_GAMES} games: {len(barren):,}")
