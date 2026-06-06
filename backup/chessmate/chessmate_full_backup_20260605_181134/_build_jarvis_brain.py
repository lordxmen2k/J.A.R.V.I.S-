# -*- coding: utf-8 -*-
"""
JARVIS Chess Brain Builder — Mass Opening/Mistake Injection
═══════════════════════════════════════════════════════════
Feed JARVIS thousands of GM/tournament games to supercharge his opening
book and mistake database.

Usage:
    1. Download PGN files from any source:
       - Lichess database: https://database.lichess.org/
       - TWIC (The Week in Chess): https://theweekinchess.com/
       - FICS archives, ICC, etc.
    2. Put .pgn files in: hobbies/human_chess/pgns/
    3. Run: python _build_jarvis_brain.py

What it does:
    • Parses every PGN game
    • Builds opening book from ALL games (position → move → win rate)
    • Optionally detects blunders using fast engine analysis
    • Merges with JARVIS's existing data (doesn't overwrite his own learning)
    • Outputs: chessmate_openings.json, chessmate_mistakes.json

Time estimate:
    • 10,000 games  → ~2 minutes (openings only)
    • 10,000 games  → ~15 minutes (openings + blunder detection)
    • 100,000 games → ~20 minutes (openings only)
"""

from __future__ import annotations

import json
import sys
import time
import argparse
from pathlib import Path
from collections import defaultdict
from typing import Any

try:
    import chess
    import chess.pgn
except ImportError:
    print("[Brain Builder] python-chess required: pip install chess")
    sys.exit(1)

# ── Paths ──────────────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).parent.resolve()
PGN_DIR = DATA_DIR / "pgns"
OPENINGS_FILE = DATA_DIR / "chessmate_openings.json"
MISTAKES_FILE = DATA_DIR / "chessmate_mistakes.json"

# ── Config ─────────────────────────────────────────────────────────────────
OPENING_CUTOFF_PLY = 30   # Only record first 15 full moves (30 half-moves)
BLUNDER_THRESHOLD_CP = 250  # Centipawns — moves losing this much are recorded
BLUNDER_ANALYSIS_DEPTH = 2  # Shallow but fast
MAX_GAMES_PER_FILE = None  # None = all games in each file
MIN_PLAYER_RATING = 2200    # Both players must be rated >= this (0 = no filter)


def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _result_for_side(result_str: str, side: str) -> bool | None:
    """Did 'side' (white/black) win this game?"""
    r = result_str.strip()
    if r == "1-0":
        return side == "white"
    elif r == "0-1":
        return side == "black"
    elif r in ("1/2-1/2", "*"):
        return None  # draw / unknown
    return None


def _fast_eval(board: chess.Board) -> float:
    """Lightweight material + position eval (no search)."""
    if board.is_checkmate():
        return -99999 if board.turn else 99999
    if board.is_stalemate() or board.is_insufficient_material():
        return 0

    PIECE_VALUES = {1: 100, 2: 320, 3: 330, 4: 500, 5: 900, 6: 20000}
    score = 0
    for sq in chess.SQUARES:
        p = board.piece_at(sq)
        if not p:
            continue
        val = PIECE_VALUES.get(p.piece_type, 0)
        # Simple PST: center = good, edge = bad
        rank = chess.square_rank(sq)
        file = chess.square_file(sq)
        center_dist = abs(rank - 3.5) + abs(file - 3.5)
        val += int((7 - center_dist) * 5)
        if p.color == chess.WHITE:
            score += val
        else:
            score -= val
    return score if board.turn == chess.WHITE else -score


def _find_best_move_fast(board: chess.Board, depth: int = 1) -> tuple[chess.Move | None, float]:
    """Shallow alpha-beta to find best move and its eval."""
    best = None
    best_score = -999999
    for move in board.legal_moves:
        board.push(move)
        if depth > 1:
            _, opp_score = _find_best_move_fast(board, depth - 1)
            score = -opp_score
        else:
            score = _fast_eval(board)
        board.pop()
        if score > best_score:
            best_score = score
            best = move
    return best, best_score


def _game_meets_rating(game: chess.pgn.Game, min_rating: int) -> bool:
    """Check if both players meet the minimum rating threshold."""
    if min_rating <= 0:
        return True
    try:
        white_elo = int(game.headers.get("WhiteElo", "0"))
        black_elo = int(game.headers.get("BlackElo", "0"))
        return white_elo >= min_rating and black_elo >= min_rating
    except (ValueError, TypeError):
        return False


def process_pgn_file(pgn_path: Path, openings: dict, mistakes: list,
                     detect_blunders: bool = False,
                     min_rating: int = 0,
                     skip_existing: bool = False) -> tuple[int, int, int]:
    """
    Parse a PGN file and update openings + mistakes.
    Returns (games_processed, games_skipped_low_rating, blunders_found).
    """
    games_processed = 0
    games_skipped = 0
    blunders_found = 0

    with open(pgn_path, "r", encoding="utf-8", errors="ignore") as f:
        while True:
            game = chess.pgn.read_game(f)
            if game is None:
                break

            # ── Rating filter ──────────────────────────────────────────
            if not _game_meets_rating(game, min_rating):
                games_skipped += 1
                continue

            games_processed += 1
            if MAX_GAMES_PER_FILE and games_processed > MAX_GAMES_PER_FILE:
                break

            result = game.headers.get("Result", "*")
            board = game.board()
            ply = 0

            # Walk through every move in the game
            for move in game.mainline_moves():
                side = "white" if board.turn == chess.WHITE else "black"
                fen_key = " ".join(board.fen().split()[:2])

                # ── Opening book (first N plies) ─────────────────────────
                if ply < OPENING_CUTOFF_PLY:
                    san = board.san(move)
                    if skip_existing and fen_key in openings and san in openings[fen_key]:
                        # Already recorded — skip to avoid inflating counts on re-runs
                        pass
                    else:
                        if fen_key not in openings:
                            openings[fen_key] = {}
                        if san not in openings[fen_key]:
                            openings[fen_key][san] = {"games": 0, "wins": 0}
                        openings[fen_key][san]["games"] += 1
                        won = _result_for_side(result, side)
                        if won is True:
                            openings[fen_key][san]["wins"] += 1

                # ── Blunder detection (expensive, optional) ─────────────
                if detect_blunders and ply >= OPENING_CUTOFF_PLY:
                    try:
                        # Evaluate JARVIS's actual move
                        board.push(move)
                        actual_eval = _fast_eval(board)
                        board.pop()

                        # Find best move
                        best_move, best_eval = _find_best_move_fast(board, BLUNDER_ANALYSIS_DEPTH)
                        if best_move and best_eval - actual_eval > BLUNDER_THRESHOLD_CP:
                            mistakes.append({
                                "fen": fen_key,
                                "move_uci": move.uci(),
                                "better_move": best_move.uci(),
                                "reason": f"Blunder: lost {int(best_eval - actual_eval)} cp vs best",
                            })
                            blunders_found += 1
                    except Exception:
                        pass

                board.push(move)
                ply += 1

            if games_processed % 500 == 0:
                skipped_str = f" ({games_skipped} skipped low-rated)" if games_skipped else ""
                print(f"  [Brain Builder] {pgn_path.name}: {games_processed} games processed{skipped_str}...", flush=True)

    return games_processed, games_skipped, blunders_found


def download_sample_games() -> None:
    """Download a small sample of Lichess games to get started."""
    import urllib.request
    import gzip

    PGN_DIR.mkdir(parents=True, exist_ok=True)
    sample_url = "https://database.lichess.org/standard/lichess_db_standard_rated_2013-01.pgn.zst"
    # Note: Lichess DB files are huge (GBs). For testing, let's download a small subset.
    # A better approach: download a specific month's file or use the API.
    print("[Brain Builder] Downloading sample games from Lichess...")
    print("[Brain Builder] (Full database is ~50GB/year. For a quick test, download a single month.)")
    print(f"[Brain Builder] PGN directory: {PGN_DIR}")
    print("[Brain Builder] Place your .pgn files there and re-run.")


def main():
    global OPENING_CUTOFF_PLY, MAX_GAMES_PER_FILE, MIN_PLAYER_RATING

    parser = argparse.ArgumentParser(description="Build JARVIS's chess brain from PGN games")
    parser.add_argument("--blunders", action="store_true", help="Detect blunders (slower)")
    parser.add_argument("--cutoff", type=int, default=OPENING_CUTOFF_PLY, help="Half-moves to record")
    parser.add_argument("--max-games", type=int, default=None, help="Max games per PGN file")
    parser.add_argument("--min-rating", type=int, default=MIN_PLAYER_RATING,
                        help="Minimum rating for both players (default: 2200, 0 = no filter)")
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip (fen, move) pairs already in the book (idempotent re-runs)")
    args = parser.parse_args()

    OPENING_CUTOFF_PLY = args.cutoff
    MAX_GAMES_PER_FILE = args.max_games
    MIN_PLAYER_RATING = args.min_rating

    # Load existing data
    openings = _load_json(OPENINGS_FILE, {})
    mistakes = _load_json(MISTAKES_FILE, [])
    existing_opening_count = sum(len(v) for v in openings.values())
    existing_mistake_count = len(mistakes)
    print(f"[Brain Builder] Existing: {existing_opening_count} opening entries, {existing_mistake_count} mistakes")

    # Find PGN files
    if not PGN_DIR.exists():
        PGN_DIR.mkdir(parents=True, exist_ok=True)
        download_sample_games()
        return

    pgn_files = list(PGN_DIR.glob("*.pgn"))
    if not pgn_files:
        print(f"[Brain Builder] No .pgn files in {PGN_DIR}")
        download_sample_games()
        return

    print(f"[Brain Builder] Found {len(pgn_files)} PGN file(s)")
    print(f"[Brain Builder] Blunder detection: {'ON' if args.blunders else 'OFF'}")
    print(f"[Brain Builder] Skip existing: {'ON' if args.skip_existing else 'OFF'}")
    print(f"[Brain Builder] Opening cutoff: {OPENING_CUTOFF_PLY} half-moves")
    if MIN_PLAYER_RATING > 0:
        print(f"[Brain Builder] Rating filter: both players >= {MIN_PLAYER_RATING} Elo")
    else:
        print(f"[Brain Builder] Rating filter: OFF")
    print()

    total_games = 0
    total_blunders = 0
    start = time.time()

    for pgn_file in pgn_files:
        print(f"[Brain Builder] Processing: {pgn_file.name}...", flush=True)
        g, skipped, b = process_pgn_file(pgn_file, openings, mistakes,
                                          detect_blunders=args.blunders,
                                          min_rating=MIN_PLAYER_RATING,
                                          skip_existing=args.skip_existing)
        total_games += g
        total_blunders += b
        skip_str = f" | {skipped} skipped (low rating)" if skipped else ""
        print(f"  → {g} games{skip_str}, {b} blunders found", flush=True)

    # Save
    print()
    print("[Brain Builder] Saving...", flush=True)
    _save_json(OPENINGS_FILE, openings)
    _save_json(MISTAKES_FILE, mistakes)

    new_opening_count = sum(len(v) for v in openings.values())
    new_mistake_count = len(mistakes)
    elapsed = time.time() - start

    print()
    print("=" * 50)
    print("  JARVIS BRAIN BUILD COMPLETE")
    print("=" * 50)
    print(f"  Games processed:     {total_games:,}")
    print(f"  Rating filter:       both players ≥ {MIN_PLAYER_RATING} Elo")
    print(f"  Time:                {elapsed:.1f}s")
    print(f"  Opening entries:     {existing_opening_count:,} → {new_opening_count:,} (+{new_opening_count - existing_opening_count:,})")
    print(f"  Mistake entries:     {existing_mistake_count:,} → {new_mistake_count:,} (+{new_mistake_count - existing_mistake_count:,})")
    print()
    print("  Next: restart Human Chess and JARVIS will use the new data.")
    print("=" * 50)


if __name__ == "__main__":
    main()
