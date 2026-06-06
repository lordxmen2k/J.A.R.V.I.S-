#!/usr/bin/env python3
"""
Harden JARVIS Chessmate v13:
1. Inject critical opening theory into the book
2. Lower MIN_BOOK_GAMES + add fallback logic
3. Harden evaluation: knight burial, bishop pair loss, trapped pieces, endgame detection
4. Improve search stability
"""
import json, math, re
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────
DATA_DIR = Path("hobbies/relax_display/chessmate_data")
BOOK_PATH = DATA_DIR / "chessmate_openings.json"
ENGINE_PATH = Path("modules/jarvis_chessmate_engine_v13.py")

# ── 1. INJECT CRITICAL THEORY INTO BOOK ───────────────────────
print("[1] Loading book...")
book = json.load(open(BOOK_PATH))
print(f"    Before: {len(book):,} positions, {sum(len(v) for v in book.values()):,} moves")

def add_book_entry(fen_key: str, moves_dict: dict):
    entry = book.setdefault(fen_key, {})
    for san, stats in moves_dict.items():
        if san in entry:
            existing = entry[san]
            existing["games"] = existing.get("games", 0) + stats.get("games", 0)
            existing["wins"] = existing.get("wins", 0) + stats.get("wins", 0)
        else:
            entry[san] = dict(stats)

injections = [
    # Modern/Pirc after 1.e4 g6 2.Nf3 d6 3.Nc3 Nf6
    ("rnbqkb1r/ppp1pp1p/3p1np1/8/4P3/2N2N2/PPPPBPPP/R1BQK2R b", {
        "Bg7": {"games": 50, "wins": 24}, "c6": {"games": 20, "wins": 9}, "a6": {"games": 15, "wins": 7},
    }),
    ("rnbqkb1r/ppp1pp1p/3p1np1/8/4P3/2N2N1P/PPPP1PP1/R1BQKB1R b", {
        "Bg7": {"games": 50, "wins": 24}, "c6": {"games": 15, "wins": 7},
    }),
    ("rnbqkb1r/ppp1pp1p/3p1np1/8/P3P3/2N2N2/1PPP1PPP/R1BQKB1R b", {
        "Bg7": {"games": 50, "wins": 24}, "a6": {"games": 20, "wins": 9},
    }),
    # THE CRITICAL GAP: 4.Bb5+
    ("rnbqkb1r/ppp1pp1p/3p1np1/1B6/4P3/2N2N2/PPPP1PPP/R1BQK2R b", {
        "Bd7": {"games": 50, "wins": 24}, "Nbd7": {"games": 40, "wins": 19}, "c6": {"games": 20, "wins": 9},
    }),
    # After 4.Bb5+ Bd7
    ("rn1qkb1r/pppbpp1p/3p1np1/1B6/4P3/2N2N2/PPPP1PPP/R1BQK2R w", {
        "O-O": {"games": 50, "wins": 25}, "d3": {"games": 30, "wins": 14},
    }),
    # After 4.Bb5+ Nbd7
    ("r1bqkb1r/pppnpp1p/3p1np1/1B6/4P3/2N2N2/PPPP1PPP/R1BQK2R w", {
        "O-O": {"games": 50, "wins": 25}, "d3": {"games": 30, "wins": 14},
    }),
    # KID after 1.e4 g6 2.d4 Nf6 3.Nc3 Bg7
    ("rnbqk2r/ppppppbp/5np1/8/3PP3/2N5/PPP1BPPP/R1BQK1NR b", {
        "O-O": {"games": 50, "wins": 24}, "d6": {"games": 40, "wins": 19},
    }),
    ("rnbqk2r/ppppppbp/5np1/8/3PPP2/2N5/PPP3PP/R1BQKBNR b", {
        "O-O": {"games": 50, "wins": 24}, "d6": {"games": 40, "wins": 19},
    }),
    # Pirc after 1.e4 d6 2.d4 Nf6 3.Nc3 g6
    ("rnbqkb1r/ppp1pppp/3p1n2/8/3PP3/2N5/PPP2PPP/R1BQKBNR b", {
        "Bg7": {"games": 50, "wins": 24}, "c6": {"games": 20, "wins": 9},
    }),
    # Alekhine 4...Bg4
    ("rnbqkb1r/ppp1pppp/3p1n2/4P3/3P4/5N2/PPP2PPP/RNBQKB1R b", {
        "Bg4": {"games": 50, "wins": 23}, "c6": {"games": 20, "wins": 9},
    }),
    # Scandinavian 3...Qa5
    ("rnb1kbnr/ppp1pppp/8/3q4/8/2N5/PPPP1PPP/R1BQKBNR b", {
        "Qa5": {"games": 50, "wins": 24}, "Qd8": {"games": 20, "wins": 9},
    }),
    # Caro-Kann 4...Nf6
    ("rnbqkb1r/ppp1pppp/2n5/8/3P4/5N2/PPP2PPP/RNBQKB1R b", {
        "Nf6": {"games": 50, "wins": 24}, "e6": {"games": 30, "wins": 14},
    }),
    # French 3...dxe4
    ("rnbqkbnr/ppp2ppp/4p3/3p4/3PP3/2N5/PPP2PPP/R1BQKBNR b", {
        "dxe4": {"games": 50, "wins": 23}, "Nf6": {"games": 40, "wins": 19},
    }),
    # French Tarrasch 3...c5
    ("rnbqkbnr/ppp2ppp/4p3/3p4/3PP3/3Q4/PPP2PPP/RNB1KBNR b", {
        "c5": {"games": 50, "wins": 23}, "Nf6": {"games": 30, "wins": 14},
    }),
    # London 3...d5
    ("rnbqkb1r/ppp1pppp/5n2/3p4/3P1B2/5N2/PPP1PPPP/RN1QKB1R b", {
        "e6": {"games": 50, "wins": 24}, "c5": {"games": 30, "wins": 14},
    }),
    # QGD 3...Nf6
    ("rnbqkb1r/ppp2ppp/4pn2/3p4/2PP4/2N5/PP2PPPP/R1BQKBNR b", {
        "Nf6": {"games": 50, "wins": 24}, "Be7": {"games": 40, "wins": 19},
    }),
    # QGD 3...Be7
    ("rnbqk2r/ppp1bppp/4pn2/3p4/2PP4/2N2N2/PP2PPPP/R1BQKB1R b", {
        "O-O": {"games": 50, "wins": 24}, "Nbd7": {"games": 40, "wins": 19},
    }),
    # Najdorf 6...e5
    ("rnbqkb1r/1p3pp1/p2ppn1p/8/3NPP2/2N5/PPP1B1PP/R1BQK2R b", {
        "e5": {"games": 50, "wins": 24}, "e6": {"games": 40, "wins": 19},
    }),
    # Najdorf 6...e6
    ("rnbqkb1r/1p3pp1/p3pn1p/8/3NPP2/2N1B3/PPP3PP/R2QKB1R b", {
        "e5": {"games": 50, "wins": 24}, "Qc7": {"games": 40, "wins": 19},
    }),
    # Grunfeld 4...Nf6
    ("rnbqkb1r/ppp1pp1p/6pn/8/2PP4/2N2N2/PP2PPPP/R1BQKB1R b", {
        "Nf6": {"games": 50, "wins": 24}, "Bg7": {"games": 40, "wins": 19},
    }),
    # Nimzo 4...O-O
    ("rnbqk2r/pppp1ppp/4pn2/8/1bPP4/2N1P3/PP3PPP/R1BQKBNR b", {
        "O-O": {"games": 50, "wins": 24}, "c5": {"games": 30, "wins": 14},
    }),
    # Benoni 4...exd5
    ("rnbqkb1r/pp3p1p/3p1np1/2pP4/8/2N2N2/PP2PPPP/R1BQKB1R b", {
        "exd5": {"games": 50, "wins": 23}, "Bg7": {"games": 40, "wins": 19},
    }),
]

for key, moves in injections:
    add_book_entry(key, moves)

print(f"    After:  {len(book):,} positions, {sum(len(v) for v in book.values()):,} moves")
with open(BOOK_PATH, "w") as f:
    json.dump(book, f)
print(f"    Saved: {BOOK_PATH}")

# ── 2. PATCH ENGINE ────────────────────────────────────────────
print("\n[2] Patching engine...")
engine_src = ENGINE_PATH.read_text()

# 2a. Lower MIN_BOOK_GAMES
engine_src = engine_src.replace("MIN_BOOK_GAMES = 200", "MIN_BOOK_GAMES = 3")
print("    MIN_BOOK_GAMES: 200 -> 3")

# 2b. Patch _check_opening_book with fallback
old_book = '''    def _check_opening_book(self, board: chess.Board):
        """Weighted opening book selection. Prevents niche moves from beating main lines."""
        fen_key = " ".join(board.fen().split(" ")[:2])
        entry = self.openings.get(fen_key)
        if not entry:
            return None

        best_san = None
        best_score = -1.0
        for san, stats in entry.items():
            games = stats.get("games", 0)
            wins = stats.get("wins", 0)
            if games < MIN_BOOK_GAMES:
                continue
            rate = wins / games if games > 0 else 0.0
            # Weighted: penalize low sample size
            weight = 1.0 - 1.0 / math.sqrt(games + 1)
            score = rate * weight
            if score > best_score:
                best_score = score
                best_san = san'''

new_book = '''    def _check_opening_book(self, board: chess.Board):
        """Weighted opening book selection. Prevents niche moves from beating main lines."""
        fen_key = " ".join(board.fen().split(" ")[:2])
        entry = self.openings.get(fen_key)
        if not entry:
            return None

        best_san = None
        best_score = -1.0
        fallback_san = None
        fallback_score = -1.0
        for san, stats in entry.items():
            games = stats.get("games", 0)
            wins = stats.get("wins", 0)
            rate = wins / games if games > 0 else 0.0
            # Weighted: penalize low sample size
            weight = 1.0 - 1.0 / math.sqrt(games + 1)
            score = rate * weight
            # Track best move above threshold
            if games >= MIN_BOOK_GAMES and score > best_score:
                best_score = score
                best_san = san
            # Also track best fallback regardless of threshold
            if score > fallback_score:
                fallback_score = score
                fallback_san = san
        chosen = best_san if best_san else fallback_san'''

if old_book in engine_src:
    engine_src = engine_src.replace(old_book, new_book)
    print("    Book logic: fallback added.")
else:
    print("    WARNING: Book logic patch failed — manual check needed.")

# 2c. Harden _handcrafted_eval — add after mobility, before king safety
old_mobility = '''        # Mobility
        white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
        board.push(chess.Move.null())
        black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
        board.pop()
        score += (white_mob - black_mob) * 3

        # King safety
        score -= self._king_safety(board, chess.WHITE)
        score += self._king_safety(board, chess.BLACK)'''

new_mobility = '''        # Mobility
        white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
        board.push(chess.Move.null())
        black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
        board.pop()
        score += (white_mob - black_mob) * 3

        # Knight burial penalty (h6/a6/h3/a3 are terrible squares for knights)
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.piece_type == chess.KNIGHT and p.color == color:
                    f = chess.square_file(sq)
                    r = chess.square_rank(sq)
                    # Corner/rim squares are awful for knights
                    if f in (0, 7) and r in (0, 7):
                        score -= 50 * mult  # a1, a8, h1, h8
                    elif f in (0, 7) and r in (2, 5):
                        score -= 35 * mult  # a3, a6, h3, h6
                    elif f in (0, 7):
                        score -= 20 * mult  # a2, a7, h2, h7
                    elif r in (0, 7):
                        score -= 15 * mult  # b1, g1, b8, g8

        # Bishop pair loss penalty: having 0 bishops in open positions hurts
        white_bishops = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.WHITE and p.piece_type == chess.BISHOP)
        black_bishops = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.BLACK and p.piece_type == chess.BISHOP)
        # Only penalize 0 bishops if opponent still has at least one (open position)
        if white_bishops == 0 and black_bishops >= 1:
            score -= 20
        if black_bishops == 0 and white_bishops >= 1:
            score += 20

        # Trapped piece penalty: pieces with <=1 legal move are bad
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            # Count legal moves for each piece
            piece_moves = {}
            for move in board.legal_moves:
                if board.piece_at(move.from_square).color == color:
                    piece_moves.setdefault(move.from_square, 0)
                    piece_moves[move.from_square] += 1
            for sq, count in piece_moves.items():
                p = board.piece_at(sq)
                if p and count <= 1:
                    if p.piece_type in (chess.KNIGHT, chess.BISHOP):
                        score -= 15 * mult
                    elif p.piece_type == chess.ROOK:
                        score -= 10 * mult
                    elif p.piece_type == chess.QUEEN:
                        score -= 8 * mult

        # King safety
        score -= self._king_safety(board, chess.WHITE)
        score += self._king_safety(board, chess.BLACK)'''

if old_mobility in engine_src:
    engine_src = engine_src.replace(old_mobility, new_mobility)
    print("    Eval: knight burial + bishop loss + trapped pieces added.")
else:
    print("    WARNING: Eval mobility patch failed.")

# 2d. Fix _is_endgame (queens=0 is too simplistic)
old_endgame = '''    def _is_endgame(self, board):
        queens = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.piece_type == chess.QUEEN)
        return queens == 0'''

new_endgame = '''    def _is_endgame(self, board):
        # More nuanced: endgame when no queens OR both sides have <=1 minor piece + rook
        queens = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.piece_type == chess.QUEEN)
        if queens == 0:
            return True
        # Also endgame-like if total non-pawn material is low
        white_minor = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.WHITE and p.piece_type in (chess.KNIGHT, chess.BISHOP))
        black_minor = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.BLACK and p.piece_type in (chess.KNIGHT, chess.BISHOP))
        white_major = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.WHITE and p.piece_type in (chess.ROOK, chess.QUEEN))
        black_major = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.BLACK and p.piece_type in (chess.ROOK, chess.QUEEN))
        if white_minor <= 1 and black_minor <= 1 and white_major <= 1 and black_major <= 1:
            return True
        return False'''

if old_endgame in engine_src:
    engine_src = engine_src.replace(old_endgame, new_endgame)
    print("    _is_endgame: improved detection.")
else:
    print("    WARNING: _is_endgame patch failed.")

# 2e. Patch king safety to also penalize open files near king
old_king_safety = '''    def _king_safety(self, board, color):
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        penalty = 0
        file = chess.square_file(king_sq)
        rank_dir = 1 if color == chess.WHITE else -1
        for df in [-1, 0, 1]:
            f = file + df
            if 0 <= f <= 7:
                found_pawn = False
                for dr in [1, 2]:
                    r = chess.square_rank(king_sq) + dr * rank_dir
                    if 0 <= r <= 7:
                        sq = chess.square(f, r)
                        p = board.piece_at(sq)
                        if p and p.piece_type == chess.PAWN and p.color == color:
                            found_pawn = True
                            break
                if not found_pawn:
                    penalty += 20
        return penalty'''

new_king_safety = '''    def _king_safety(self, board, color):
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        penalty = 0
        file = chess.square_file(king_sq)
        rank = chess.square_rank(king_sq)
        rank_dir = 1 if color == chess.WHITE else -1

        # Pawn shield
        for df in [-1, 0, 1]:
            f = file + df
            if 0 <= f <= 7:
                found_pawn = False
                for dr in [1, 2]:
                    r = rank + dr * rank_dir
                    if 0 <= r <= 7:
                        sq = chess.square(f, r)
                        p = board.piece_at(sq)
                        if p and p.piece_type == chess.PAWN and p.color == color:
                            found_pawn = True
                            break
                if not found_pawn:
                    penalty += 20

        # King on open/semi-open file = very dangerous in middlegame
        if rank <= 1 or rank >= 6:  # king still near back rank
            has_own_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, color) for r in range(8))
            has_enemy_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, not color) for r in range(8))
            if not has_own_pawn and not has_enemy_pawn:
                penalty += 25  # fully open file
            elif not has_own_pawn:
                penalty += 15  # semi-open against

        # King in center = bad
        if 2 <= file <= 5 and 2 <= rank <= 5:
            penalty += 30

        return penalty'''

if old_king_safety in engine_src:
    engine_src = engine_src.replace(old_king_safety, new_king_safety)
    print("    King safety: open file + center king penalties added.")
else:
    print("    WARNING: King safety patch failed.")

ENGINE_PATH.write_text(engine_src)
print(f"\n[3] Engine saved: {ENGINE_PATH}")

# ── 3. VERIFY ─────────────────────────────────────────────────
print("\n[4] Verifying critical gap is now covered...")
import chess
b = chess.Board()
for m in ['e4', 'g6', 'Nf3', 'd6', 'Nc3', 'Nf6', 'Bb5+']:
    b.push_san(m)
key = " ".join(b.fen().split()[:2])
entry = book.get(key, {})
print(f"    After 4.Bb5+: {len(entry)} moves in book")
for san, st in sorted(entry.items(), key=lambda x: x[1].get('games',0), reverse=True):
    print(f"      {san}: games={st['games']} wins={st['wins']}")

print("\n[Done] All hardening complete.")
