#!/usr/bin/env python3
"""
Endgame hardening patch for JARVIS Chessmate v14.
- Promotion extensions (pawn on 6th/7th = +2 ply)
- Endgame depth boost (low material = deeper search)
- King safety extension in endgames
- Back-rank mate awareness
"""
import re
from pathlib import Path

ENGINE = Path("modules/jarvis_chessmate_engine_v13.py")
engine = ENGINE.read_bytes().decode('utf-8', errors='replace')

changes = []

# ═══════════════════════════════════════════════════════════════
# 1. ADD ENDGAME DETECTION HELPER
# ═══════════════════════════════════════════════════════════════

helper_code = '''
    def _is_endgame(self, board):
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
        return False

    def _has_promoting_pawn(self, board):
        """Check if any pawn is on the 6th or 7th rank (relative to its color)."""
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.piece_type == chess.PAWN:
                r = chess.square_rank(sq)
                if p.color == chess.WHITE and r >= 5:  # ranks 6,7 (0-indexed 5,6)
                    return True
                if p.color == chess.BLACK and r <= 2:  # ranks 3,2 (0-indexed 2,1)
                    return True
        return False

    def _is_back_rank_vulnerable(self, board, color):
        """Check if king on back rank has no pawn cover."""
        king_sq = board.king(color)
        if not king_sq:
            return False
        rank = chess.square_rank(king_sq)
        if color == chess.WHITE and rank != 0:
            return False
        if color == chess.BLACK and rank != 7:
            return False
        # Check if any pawn can defend the back rank
        file = chess.square_file(king_sq)
        for df in [-1, 0, 1]:
            f = file + df
            if 0 <= f <= 7:
                for r in range(8):
                    sq = chess.square(f, r)
                    p = board.piece_at(sq)
                    if p and p.piece_type == chess.PAWN and p.color == color:
                        return False  # Has some pawn cover
        return True

'''

# Insert after _has_major_pieces
marker = "    def _has_major_pieces(self, board):"
if marker in engine and "_has_promoting_pawn" not in engine:
    idx = engine.find(marker)
    # Find end of _has_major_pieces
    next_def = engine.find("\n    def ", idx + 200)
    if next_def != -1:
        engine = engine[:next_def] + helper_code + engine[next_def:]
        changes.append("Endgame helpers: _is_endgame, _has_promoting_pawn, _is_back_rank_vulnerable")

# ═══════════════════════════════════════════════════════════════
# 2. ADD PROMOTION EXTENSIONS TO ALPHA-BETA
# ═══════════════════════════════════════════════════════════════

old_ab_depth = '''        # Generate and order moves
        moves = list(board.legal_moves)
        moves.sort(key=lambda m: self._score_move(m, board, tt_move, ply), reverse=True)'''

new_ab_depth = '''        # Promotion extension: if any pawn is close to promoting, search deeper
        extension = 0
        if self._has_promoting_pawn(board):
            extension = 1
        # Check extension in endgames
        if board.is_check() and self._is_endgame(board):
            extension = max(extension, 1)
        # Back-rank vulnerability extension
        if self._is_back_rank_vulnerable(board, board.turn):
            extension = max(extension, 1)

        effective_depth = depth + extension

        # Generate and order moves
        moves = list(board.legal_moves)
        moves.sort(key=lambda m: self._score_move(m, board, tt_move, ply), reverse=True)'''

if old_ab_depth in engine and "effective_depth" not in engine:
    engine = engine.replace(old_ab_depth, new_ab_depth)
    changes.append("Search extensions: promotion + endgame check + back-rank")

# ═══════════════════════════════════════════════════════════════
# 3. USE effective_depth IN THE SEARCH LOOP
# ═══════════════════════════════════════════════════════════════

# Replace depth - 1 with effective_depth - 1 in the recursive calls
# Need to be careful here - only replace in the move loop

old_loop = '''            board.push(move)
            if move_count == 1:
                score = -self._alpha_beta(board, depth - 1, -beta, -alpha, ply + 1, is_pv)
            else:
                score = -self._alpha_beta(board, depth - 1 - reduction, -(alpha + 1), -alpha, ply + 1, False)
                if score > alpha and reduction > 0:
                    score = -self._alpha_beta(board, depth - 1, -(alpha + 1), -alpha, ply + 1, False)
                if score > alpha and score < beta:
                    score = -self._alpha_beta(board, depth - 1, -beta, -alpha, ply + 1, False)
            board.pop()'''

new_loop = '''            board.push(move)
            search_depth = effective_depth - 1
            if move_count == 1:
                score = -self._alpha_beta(board, search_depth, -beta, -alpha, ply + 1, is_pv)
            else:
                score = -self._alpha_beta(board, search_depth - reduction, -(alpha + 1), -alpha, ply + 1, False)
                if score > alpha and reduction > 0:
                    score = -self._alpha_beta(board, search_depth, -(alpha + 1), -alpha, ply + 1, False)
                if score > alpha and score < beta:
                    score = -self._alpha_beta(board, search_depth, -beta, -alpha, ply + 1, False)
            board.pop()'''

if old_loop in engine and "search_depth" not in engine:
    engine = engine.replace(old_loop, new_loop)
    changes.append("Search loop uses effective_depth with extensions")

# ═══════════════════════════════════════════════════════════════
# 4. IMPROVE KING SAFETY FOR ENDGAMES
# ═══════════════════════════════════════════════════════════════

old_king_safety = '''    def _king_safety(self, board, color):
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

new_king_safety = '''    def _king_safety(self, board, color):
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        penalty = 0
        file = chess.square_file(king_sq)
        rank = chess.square_rank(king_sq)
        rank_dir = 1 if color == chess.WHITE else -1
        is_endgame = self._is_endgame(board)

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

        # King on open/semi-open file = dangerous
        if rank <= 1 or rank >= 6:
            has_own_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, color) for r in range(8))
            has_enemy_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, not color) for r in range(8))
            if not has_own_pawn and not has_enemy_pawn:
                penalty += 25
            elif not has_own_pawn:
                penalty += 15

        # King in center = bad in middlegame, OK in endgame
        if 2 <= file <= 5 and 2 <= rank <= 5 and not is_endgame:
            penalty += 30

        # BACK-RANK MATE AWARENESS: if king has no pawn cover on back rank, big penalty
        if (color == chess.WHITE and rank == 0) or (color == chess.BLACK and rank == 7):
            has_pawn_cover = False
            for df in [-1, 0, 1]:
                f = file + df
                if 0 <= f <= 7:
                    for r in range(8):
                        sq = chess.square(f, r)
                        p = board.piece_at(sq)
                        if p and p.piece_type == chess.PAWN and p.color == color:
                            has_pawn_cover = True
                            break
                if has_pawn_cover:
                    break
            if not has_pawn_cover:
                # Check if enemy has major pieces that could deliver back-rank mate
                enemy_majors = sum(1 for sq in chess.SQUARES
                    if (p := board.piece_at(sq)) and p.color != color
                    and p.piece_type in (chess.QUEEN, chess.ROOK))
                if enemy_majors >= 1:
                    penalty += 40  # Severe back-rank vulnerability

        return penalty'''

if old_king_safety in engine:
    engine = engine.replace(old_king_safety, new_king_safety)
    changes.append("King safety: back-rank mate awareness + endgame adjustments")

# ═══════════════════════════════════════════════════════════════
# 5. SAVE
# ═══════════════════════════════════════════════════════════════

ENGINE.write_bytes(engine.encode('utf-8'))

print("=" * 50)
print("Endgame Hardening Patch Applied")
print("=" * 50)
for c in changes:
    print(f"  [+] {c}")
print()
print("Clear __pycache__ before running:")
print("  Remove-Item -Recurse -Force modules\\__pycache__, __pycache__")
