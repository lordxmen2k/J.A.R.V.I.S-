#!/usr/bin/env python3
"""
Inject synthetic anti-computer opening lines into chessmate_openings.json.

Engines at reduced depth are materialistic -- they misevaluate sharp,
attacking positions. We bias JARVIS toward aggressive gambits by injecting
high synthetic win rates (85-95%) for known anti-engine lines.
"""

import json
import random
import chess

OPENINGS_PATH = "hobbies/human_chess/chessmate_openings.json"

# reproducible randomness for synthetic stats
random.seed(42)


def fen_key(board: chess.Board) -> str:
    """Return the FEN key used by the book (position + side to move only)."""
    return " ".join(board.fen().split(" ")[:2])


def make_entry(games: int = 100, wins: int = None) -> dict:
    if wins is None:
        wins = random.randint(85, 95)
    return {"games": games, "wins": wins}


def inject_lines(book: dict, lines: list, win_range=(85, 95), games=100):
    """
    Walk through each SAN line and inject moves into the book.
    `lines` is a list of strings like "1.e4 e5 2.Nf3 Nc6".
    """
    for line in lines:
        board = chess.Board()
        moves = line.replace("\n", " ").split()
        # Filter out move numbers like "1.", "1...", "2.", etc.
        san_moves = []
        for token in moves:
            token = token.strip()
            if not token:
                continue
            # strip trailing dots and numbers like 1. or 12... or 1)
            cleaned = token
            if cleaned.endswith(")") and cleaned[:-1].isdigit():
                continue
            while cleaned and (cleaned[0].isdigit() or cleaned[0] == "."):
                cleaned = cleaned[1:]
            while cleaned and cleaned[-1] == ".":
                cleaned = cleaned[:-1]
            if not cleaned:
                continue
            san_moves.append(cleaned)

        for san in san_moves:
            key = fen_key(board)
            if key not in book:
                book[key] = {}
            # Generate the move SAN from the current board perspective
            try:
                move = board.parse_san(san)
                san_clean = board.san(move)
            except ValueError as e:
                print(f"  [SKIP] Invalid SAN '{san}' in line: {line}")
                print(f"         Error: {e}")
                break
            wins = random.randint(*win_range)
            if san_clean in book[key]:
                # merge: add games/wins
                existing = book[key][san_clean]
                existing["games"] += games
                existing["wins"] += wins
            else:
                book[key][san_clean] = make_entry(games=games, wins=wins)
            board.push(move)


def main():
    print(f"Loading existing book from {OPENINGS_PATH} ...")
    with open(OPENINGS_PATH, "r", encoding="utf-8") as f:
        book = json.load(f)

    initial_positions = len(book)
    initial_moves = sum(len(v) for v in book.values())

    # ------------------------------------------------------------------
    # A) Evans Gambit (White)
    # ------------------------------------------------------------------
    evans_gambit_lines = [
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Ba5 6. d4 exd4 7. O-O",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Bc5 6. d4 exd4 7. O-O d6 8. cxd4 Bb6",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Be7 6. d4 Na5 7. Nxe5",
        # Also inject the key 4.b4 position with a strong Black reply so line exists
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Ba5",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4 5. c3 Ba5 6. d4 exd4",
    ]
    print("Injecting Evans Gambit lines ...")
    inject_lines(book, evans_gambit_lines)

    # ------------------------------------------------------------------
    # B) Scotch Gambit (White)
    # ------------------------------------------------------------------
    scotch_gambit_lines = [
        "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Bc4 Bc5 5. c3 Nf6 6. e5 d5 7. Bb5 Ne4",
        "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Bc4 Nf6 5. e5 d5 6. Bb5 Ne4 7. Nxd4 Bd7",
        "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Bc4",
        "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Bc4 Bc5 5. c3",
        "1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Bc4 Nf6 5. e5",
    ]
    print("Injecting Scotch Gambit lines ...")
    inject_lines(book, scotch_gambit_lines)

    # ------------------------------------------------------------------
    # C) Fried Liver / Italian Aggressive (White)
    # ------------------------------------------------------------------
    fried_liver_lines = [
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Nxd5 6. Nxf7",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5 Na5 6. Bb5+",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5",
        "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. Ng5 d5 5. exd5",
    ]
    print("Injecting Fried Liver / Italian Aggressive lines ...")
    inject_lines(book, fried_liver_lines)

    # ------------------------------------------------------------------
    # D) Vienna Gambit (White)
    # ------------------------------------------------------------------
    vienna_gambit_lines = [
        "1. e4 e5 2. Nc3 Nf6 3. f4 d5 4. fxe5 Nxe4 5. Nf3",
        "1. e4 e5 2. Nc3 Nc6 3. f4 exf4 4. Nf3 g5 5. Bc4 g4 6. O-O",
        "1. e4 e5 2. Nc3 Nf6 3. f4",
        "1. e4 e5 2. Nc3 Nc6 3. f4 exf4 4. Nf3",
        "1. e4 e5 2. Nc3 Nf6 3. f4 d5 4. fxe5",
    ]
    print("Injecting Vienna Gambit lines ...")
    inject_lines(book, vienna_gambit_lines)

    # ------------------------------------------------------------------
    # E) King's Gambit (White)
    # ------------------------------------------------------------------
    kings_gambit_lines = [
        "1. e4 e5 2. f4 exf4 3. Nf3 g5 4. Bc4 g4 5. O-O",
        "1. e4 e5 2. f4 exf4 3. Nf3 d5 4. exd5 Nf6 5. Bc4",
        "1. e4 e5 2. f4 exf4 3. Nf3",
        "1. e4 e5 2. f4 exf4 3. Nf3 g5 4. Bc4",
        "1. e4 e5 2. f4 exf4 3. Nf3 d5 4. exd5",
    ]
    print("Injecting King's Gambit lines ...")
    inject_lines(book, kings_gambit_lines)

    # ------------------------------------------------------------------
    # F) Danish Gambit (White)
    # ------------------------------------------------------------------
    danish_gambit_lines = [
        "1. e4 e5 2. d4 exd4 3. c3 dxc3 4. Bc4 cxb2 5. Bxb2",
        "1. e4 e5 2. d4 exd4 3. c3 d5 4. exd5 Qxd5 5. cxd4 Nf6 6. Nf3",
        "1. e4 e5 2. d4 exd4 3. c3",
        "1. e4 e5 2. d4 exd4 3. c3 dxc3 4. Bc4",
        "1. e4 e5 2. d4 exd4 3. c3 dxc3 4. Bc4 cxb2 5. Bxb2",
    ]
    print("Injecting Danish Gambit lines ...")
    inject_lines(book, danish_gambit_lines)

    # ------------------------------------------------------------------
    # G) Bishop's Opening / Italian Game (White)
    # ------------------------------------------------------------------
    bishops_opening_lines = [
        "1. e4 e5 2. Bc4 Nf6 3. d4 exd4 4. Nf3 Nc6 5. e5",
        "1. e4 e5 2. Bc4",
        "1. e4 e5 2. Bc4 Nf6 3. d4",
        "1. e4 e5 2. Bc4 Nf6 3. Nf3",
    ]
    print("Injecting Bishop's Opening / Italian Game lines ...")
    inject_lines(book, bishops_opening_lines)

    # ------------------------------------------------------------------
    # H) King's Indian Attack (White)
    # ------------------------------------------------------------------
    kia_lines = [
        "1. Nf3 d5 2. g3 Nf6 3. Bg2 c6 4. O-O Bf5 5. d3 e6 6. Nbd2",
        "1. Nf3 d5 2. g3 Nf6 3. Bg2",
        "1. Nf3 d5 2. g3 Nf6 3. Bg2 c6 4. O-O",
        "1. Nf3 d5 2. g3 Nf6 3. Bg2 c6 4. O-O Bf5 5. d3",
    ]
    print("Injecting King's Indian Attack lines ...")
    inject_lines(book, kia_lines)

    # ------------------------------------------------------------------
    # Black sharp lines
    # ------------------------------------------------------------------
    # A) Najdorf Sicilian
    najdorf_lines = [
        "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Bg5 e6 7. f4 Qb6",
        "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Bc4 e6 7. Bb3 b5",
        "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be2 e5 7. Nb3 Be7",
        "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6",
        "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6 6. Be3 e5 7. Nb3 Be6",
    ]
    print("Injecting Najdorf Sicilian lines ...")
    inject_lines(book, najdorf_lines, win_range=(82, 92))

    # B) King's Indian Defense - Mar del Plata
    kid_lines = [
        "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O 6. Be2 e5 7. O-O Nc6 8. d5 Ne7 9. Ne1 Nd7 10. Nd3 f5",
        "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O 6. Be2 e5 7. O-O Nc6 8. d5 Ne7 9. Bd2",
        "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. Nf3 O-O 6. Be2 e5",
    ]
    print("Injecting King's Indian Defense lines ...")
    inject_lines(book, kid_lines, win_range=(80, 90))

    # C) Nimzo-Indian tactical exchanges
    nimzo_lines = [
        "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 4. e3 b6 5. Bd3 Bb7 6. Nf3 O-O 7. O-O d5 8. cxd5 exd5",
        "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 4. Qc2 O-O 5. a3 Bxc3+ 6. Qxc3 b6 7. Bg5 Bb7",
        "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4 4. e3 b6 5. Ne2",
        "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4",
    ]
    print("Injecting Nimzo-Indian lines ...")
    inject_lines(book, nimzo_lines, win_range=(83, 93))

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------
    print(f"\nSaving book back to {OPENINGS_PATH} ...")
    with open(OPENINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(book, f)

    final_positions = len(book)
    final_moves = sum(len(v) for v in book.values())
    added_positions = final_positions - initial_positions
    added_moves = final_moves - initial_moves

    print("\n" + "=" * 60)
    print("INJECTION SUMMARY")
    print("=" * 60)
    print(f"Initial positions : {initial_positions:,}")
    print(f"Final positions   : {final_positions:,}")
    print(f"New positions     : {added_positions:,}")
    print(f"Initial moves     : {initial_moves:,}")
    print(f"Final moves       : {final_moves:,}")
    print(f"New move entries  : {added_moves:,}")
    print("=" * 60)


if __name__ == "__main__":
    main()
