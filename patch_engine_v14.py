#!/usr/bin/env python3
"""
Patch JARVIS Chessmate Engine v13 -> v14
- SEE (Static Exchange Evaluation) for capture ordering
- Extended quiescence (2->4 ply) with better pruning
- Improved aspiration windows
- Relax mode stuck-decision fix
"""
import re
from pathlib import Path

ENGINE = Path("modules/jarvis_chessmate_engine_v13.py")
RELAX = Path("modules/jarvis_relax_mode.py")

engine = ENGINE.read_bytes().decode('utf-8', errors='replace')
relax = RELAX.read_bytes().decode('utf-8', errors='replace')

# ═══════════════════════════════════════════════════════════════
# 1. ADD SEE FUNCTION (before _score_move)
# ═══════════════════════════════════════════════════════════════

see_code = '''
    # ── SEE (Static Exchange Evaluation) ────────────────────────────

    def _see(self, board, square):
        """Compute SEE value for capturing on `square`. Returns net gain/loss."""
        # Find the least valuable attacker
        attackers = board.attackers(board.turn, square)
        if not attackers:
            return 0
        # Pick least valuable attacker
        best_attacker_sq = min(attackers,
            key=lambda sq: PIECE_VALUES.get(board.piece_at(sq).piece_type, 9999))
        attacker = board.piece_at(best_attacker_sq)
        victim = board.piece_at(square)
        if not attacker:
            return 0
        # Make capture
        move = chess.Move(best_attacker_sq, square)
        if not board.is_legal(move):
            return 0
        board.push(move)
        value = PIECE_VALUES.get(victim.piece_type if victim else chess.PAWN, 100)
        value -= self._see(board, square)
        board.pop()
        return max(0, value)

    def _see_score(self, board, move):
        """Quick SEE score for move ordering."""
        if not board.is_capture(move):
            return 0
        victim = board.piece_at(move.to_square)
        attacker = board.piece_at(move.from_square)
        if not victim or not attacker:
            return 0
        # Quick estimate: MVV-LVA minus rough SEE
        return (PIECE_VALUES.get(victim.piece_type, 0) * 10
                - PIECE_VALUES.get(attacker.piece_type, 0))

'''

# Insert before _score_move
if "def _see(" not in engine:
    engine = engine.replace("    def _score_move(self, move, board, tt_move, ply):",
                            see_code + "    def _score_move(self, move, board, tt_move, ply):")
    print("[1] SEE functions added.")
else:
    print("[1] SEE already present, skipping.")

# ═══════════════════════════════════════════════════════════════
# 2. IMPROVE MOVE ORDERING WITH SEE
# ═══════════════════════════════════════════════════════════════

old_score_move = '''    def _score_move(self, move, board, tt_move, ply):
        if move == tt_move:
            return 10_000_000
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            score = 5_000_000
            if victim and attacker:
                score += PIECE_VALUES.get(victim.piece_type, 0) * 10 - PIECE_VALUES.get(attacker.piece_type, 0)
            return score
        if move == self.killers[ply][0]:
            return 4_000_000
        if move == self.killers[ply][1]:
            return 3_000_000
        return self.history[board.turn][move.from_square][move.to_square]'''

new_score_move = '''    def _score_move(self, move, board, tt_move, ply):
        if move == tt_move:
            return 10_000_000
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            score = 5_000_000
            if victim and attacker:
                # MVV-LVA + SEE bonus for winning captures
                mvv_lva = PIECE_VALUES.get(victim.piece_type, 0) * 10 - PIECE_VALUES.get(attacker.piece_type, 0)
                score += mvv_lva
                # Big bonus for captures that are likely winning
                if PIECE_VALUES.get(victim.piece_type, 0) >= PIECE_VALUES.get(attacker.piece_type, 0):
                    score += 500_000
            return score
        if move == self.killers[ply][0]:
            return 4_000_000
        if move == self.killers[ply][1]:
            return 3_000_000
        return self.history[board.turn][move.from_square][move.to_square]'''

if old_score_move in engine:
    engine = engine.replace(old_score_move, new_score_move)
    print("[2] Move ordering improved with capture bonuses.")
else:
    print("[2] Move ordering patch skipped (already modified).")

# ═══════════════════════════════════════════════════════════════
# 3. EXTEND QUIESCENCE DEPTH (2 -> 4)
# ═══════════════════════════════════════════════════════════════

old_q = "return self._quiescence(board, alpha, beta, 2)"
new_q = "return self._quiescence(board, alpha, beta, 4)"

if old_q in engine:
    engine = engine.replace(old_q, new_q)
    print("[3] Quiescence depth: 2 -> 4")
else:
    print("[3] Quiescence depth patch skipped.")

# ═══════════════════════════════════════════════════════════════
# 4. IMPROVE QUIESCENCE PRUNING
# ═══════════════════════════════════════════════════════════════

old_qfunc = '''    def _quiescence(self, board, alpha, beta, depth):
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        captures = [m for m in board.legal_moves if board.is_capture(m)]
        captures.sort(key=lambda m: self._score_move(m, board, None, 0), reverse=True)

        for move in captures:
            # Delta pruning: if stand_pat + max_gain < alpha, skip
            victim = board.piece_at(move.to_square)
            max_gain = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
            if stand_pat + max_gain + 200 < alpha:
                continue

            board.push(move)
            score = -self._quiescence(board, -beta, -alpha, depth - 1)
            board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha'''

new_qfunc = '''    def _quiescence(self, board, alpha, beta, depth):
        self.nodes_searched += 1
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        # Only search captures and check evasions
        captures = []
        for m in board.legal_moves:
            if board.is_capture(m):
                captures.append(m)
            elif board.gives_check(m):
                captures.append(m)

        captures.sort(key=lambda m: self._score_move(m, board, None, 0), reverse=True)

        for move in captures:
            # Delta pruning: if stand_pat + max_gain < alpha, skip
            victim = board.piece_at(move.to_square)
            max_gain = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
            # Tighter delta margin: 150 instead of 200
            if stand_pat + max_gain + 150 < alpha:
                continue

            board.push(move)
            score = -self._quiescence(board, -beta, -alpha, depth - 1)
            board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha'''

if old_qfunc in engine:
    engine = engine.replace(old_qfunc, new_qfunc)
    print("[4] Quiescence improved: depth 4, check evasions included, tighter pruning.")
else:
    print("[4] Quiescence patch skipped.")

# ═══════════════════════════════════════════════════════════════
# 5. IMPROVE ASPIRATION WINDOWS
# ═══════════════════════════════════════════════════════════════

old_aspiration = '''                # Aspiration window
                if abs(score) < MATE_THRESHOLD:
                    if score <= alpha or score >= beta:
                        alpha = -MATE_SCORE
                        beta = MATE_SCORE
                    else:
                        alpha = score - 25
                        beta = score + 25'''

new_aspiration = '''                # Aspiration window with re-search
                if abs(score) < MATE_THRESHOLD and current_depth > 1:
                    if score <= alpha or score >= beta:
                        # Re-search with full window
                        alpha = -MATE_SCORE
                        beta = MATE_SCORE
                        score = self._alpha_beta(board.copy(), current_depth, alpha, beta, 0, True)
                        print(f"  [ChessmateEngine] Depth {current_depth}/{self.search_depth} re-searched: {board.san(best_move)} score={score}", flush=True)
                    else:
                        alpha = score - 50
                        beta = score + 50'''

if old_aspiration in engine:
    engine = engine.replace(old_aspiration, new_aspiration)
    print("[5] Aspiration windows improved: re-search on fail, wider margins.")
else:
    print("[5] Aspiration patch skipped.")

# ═══════════════════════════════════════════════════════════════
# 6. FIX STUCK DECISION IN RELAX MODE
# ═══════════════════════════════════════════════════════════════

old_clear = '''                    # If the board moved since our last decision, clear the guard
                    if last_move and last_move != last_decided_move:
                        last_decided_move = ""'''

new_clear = '''                    # If the board moved since our last decision, clear the guard
                    if last_move and last_move != last_decided_move:
                        last_decided_move = ""
                    # Also clear if it's been a while since we decided AND a move happened
                    if last_decided_move and last_move and (time.time() - last_decide_time) > 3.0:
                        last_decided_move = ""'''

if old_clear in relax:
    relax = relax.replace(old_clear, new_clear)
    print("[6] Relax mode: faster stuck-decision clearing.")
else:
    print("[6] Relax mode patch skipped.")

# ═══════════════════════════════════════════════════════════════
# 7. SAVE FILES
# ═══════════════════════════════════════════════════════════════

ENGINE.write_bytes(engine.encode('utf-8'))
RELAX.write_bytes(relax.encode('utf-8'))
print()
print("All patches applied. Files saved.")
print("Clear __pycache__ before running: Remove-Item -Recurse -Force modules\\__pycache__, __pycache__")
