#!/usr/bin/env python3
"""
v14 Search Hardening Patch
- SEE wired into quiescence and move ordering
- Futility pruning at frontier
- Razoring at pre-frontier
- Improved eval: mobility, king tropism, outposts
"""
import re
from pathlib import Path

ENGINE = Path("modules/jarvis_chessmate_engine_v13.py")
engine = ENGINE.read_bytes().decode('utf-8', errors='replace')

changes = []

# ═══════════════════════════════════════════════════════════════
# 1. REPLACE _see with a faster iterative version
# ═══════════════════════════════════════════════════════════════

old_see = '''    def _see(self, board, square):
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
        return max(0, value)'''

new_see = '''    def _see(self, board, square):
        """Fast iterative SEE. Returns net material gain/loss for capturing on square."""
        # Get victim value
        victim = board.piece_at(square)
        if not victim:
            return 0
        
        gain = [0] * 32
        gain[0] = 0
        depth = 0
        may_xray = {chess.BISHOP, chess.ROOK, chess.QUEEN}
        
        # Find the least valuable attacker
        attackers = list(board.attackers(board.turn, square))
        if not attackers:
            return 0
        
        # Sort by piece value ascending
        attackers.sort(key=lambda sq: PIECE_VALUES.get(board.piece_at(sq).piece_type, 9999))
        attacker_sq = attackers[0]
        attacker = board.piece_at(attacker_sq)
        if not attacker:
            return 0
            
        gain[1] = PIECE_VALUES.get(victim.piece_type, 0)
        board.push(chess.Move(attacker_sq, square))
        depth = 1
        
        while True:
            # Find least valuable attacker for opponent
            attackers = list(board.attackers(board.turn, square))
            if not attackers:
                break
            attackers.sort(key=lambda sq: PIECE_VALUES.get(board.piece_at(sq).piece_type, 9999))
            attacker_sq = attackers[0]
            attacker = board.piece_at(attacker_sq)
            if not attacker:
                break
                
            depth += 1
            gain[depth] = PIECE_VALUES.get(attacker.piece_type, 0) - gain[depth - 1]
            
            # Prune: if we already lost more than we can gain, stop
            if max(-gain[depth - 1], gain[depth]) < 0:
                break
                
            board.push(chess.Move(attacker_sq, square))
            
        # Unwind
        for _ in range(depth):
            board.pop()
            
        # Minimax the gain sequence
        while depth > 0:
            depth -= 1
            gain[depth] = -max(-gain[depth], gain[depth + 1])
        
        return gain[0]'''

if old_see in engine:
    engine = engine.replace(old_see, new_see)
    changes.append("SEE: iterative minimax (faster, more accurate)")

# ═══════════════════════════════════════════════════════════════
# 2. ADD see_exchange helper for quick capture evaluation
# ═══════════════════════════════════════════════════════════════

see_helper = '''
    def _see_exchange(self, board, move):
        """Quick SEE for a specific move. Returns net gain."""
        if not board.is_capture(move):
            return 0
        victim = board.piece_at(move.to_square)
        attacker = board.piece_at(move.from_square)
        if not victim or not attacker:
            return 0
        board.push(move)
        value = PIECE_VALUES.get(victim.piece_type, 0) - self._see(board, move.to_square)
        board.pop()
        return value

'''

if "def _see_exchange" not in engine:
    # Insert after _see_score
    marker = "    def _see_score(self, board, move):"
    if marker in engine:
        idx = engine.find(marker)
        # Find end of _see_score function
        next_def = engine.find("\n    def ", idx + 100)
        if next_def != -1:
            engine = engine[:next_def] + see_helper + engine[next_def:]
            changes.append("SEE: _see_exchange helper added")

# ═══════════════════════════════════════════════════════════════
# 3. WIRE SEE INTO MOVE ORDERING
# ═══════════════════════════════════════════════════════════════

old_ordering = '''    def _score_move(self, move, board, tt_move, ply):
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

new_ordering = '''    def _score_move(self, move, board, tt_move, ply):
        if move == tt_move:
            return 10_000_000
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            score = 5_000_000
            if victim and attacker:
                # MVV-LVA base
                mvv_lva = PIECE_VALUES.get(victim.piece_type, 0) * 10 - PIECE_VALUES.get(attacker.piece_type, 0)
                score += mvv_lva
                # SEE bonus/penalty: winning captures go first, losing captures go last
                try:
                    see_val = self._see_exchange(board, move)
                    if see_val >= 0:
                        score += 1_000_000 + see_val  # winning/equal capture
                    else:
                        score -= 2_000_000 + abs(see_val)  # losing capture (sorts to bottom)
                except Exception:
                    pass
            return score
        if move == self.killers[ply][0]:
            return 4_000_000
        if move == self.killers[ply][1]:
            return 3_000_000
        return self.history[board.turn][move.from_square][move.to_square]'''

if old_ordering in engine:
    engine = engine.replace(old_ordering, new_ordering)
    changes.append("Move ordering: SEE bonus/penalty for captures")

# ═══════════════════════════════════════════════════════════════
# 4. WIRE SEE INTO QUIESCENCE - skip losing captures
# ═══════════════════════════════════════════════════════════════

old_q = '''    def _quiescence(self, board, alpha, beta, depth):
        self.nodes_searched += 1
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        # Search captures AND check evasions
        moves = []
        for m in board.legal_moves:
            if board.is_capture(m) or board.gives_check(m):
                moves.append(m)
        moves.sort(key=lambda m: self._score_move(m, board, None, 0), reverse=True)

        for move in moves:
            # Delta pruning: tighter margin (150 instead of 200)
            victim = board.piece_at(move.to_square)
            max_gain = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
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

new_q = '''    def _quiescence(self, board, alpha, beta, depth):
        self.nodes_searched += 1
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        # Search captures AND check evasions
        moves = []
        for m in board.legal_moves:
            if board.is_capture(m) or board.gives_check(m):
                moves.append(m)
        moves.sort(key=lambda m: self._score_move(m, board, None, 0), reverse=True)

        for move in moves:
            # Skip losing captures (SEE < 0) at low depths unless they give check
            if board.is_capture(move) and depth <= 2 and not board.gives_check(move):
                try:
                    see_val = self._see_exchange(board, move)
                    if see_val < -50:  # clearly losing capture
                        continue
                except Exception:
                    pass

            # Delta pruning
            victim = board.piece_at(move.to_square)
            max_gain = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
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

if old_q in engine:
    engine = engine.replace(old_q, new_q)
    changes.append("Quiescence: SEE-based losing capture pruning")

# ═══════════════════════════════════════════════════════════════
# 5. ADD FUTILITY PRUNING + RAZORING to alpha-beta
# ═══════════════════════════════════════════════════════════════

old_ab_start = '''    def _alpha_beta(self, board, depth, alpha, beta, ply, is_pv):
        self.nodes_searched += 1

        # TT probe'''

new_ab_start = '''    def _alpha_beta(self, board, depth, alpha, beta, ply, is_pv):
        self.nodes_searched += 1

        # Futility pruning: at frontier (depth=1), if static eval + margin < alpha,
        # don't search quiet moves (only captures/checks)
        FUTILITY_MARGIN = 150
        can_futility = (depth == 1 and not is_pv and not board.is_check()
                        and abs(alpha) < MATE_THRESHOLD)
        futility_eval = None
        if can_futility:
            futility_eval = self._evaluate(board)

        # Razoring: at depth=2, if static eval + big margin < alpha, drop to qsearch
        RAZOR_MARGIN = 300
        if depth == 2 and not is_pv and not board.is_check():
            razor_eval = self._evaluate(board)
            if razor_eval + RAZOR_MARGIN < alpha:
                return self._quiescence(board, alpha, beta, 4)

        # TT probe'''

if old_ab_start in engine and "can_futility" not in engine:
    engine = engine.replace(old_ab_start, new_ab_start)
    changes.append("Futility + razoring pruning added")

# ═══════════════════════════════════════════════════════════════
# 6. WIRE FUTILITY INTO MOVE LOOP
# ═══════════════════════════════════════════════════════════════

old_move_loop = '''        for move in moves:
            move_count += 1
            is_capture = board.is_capture(move)
            gives_check = board.gives_check(move)

            # Late Move Reduction'''

new_move_loop = '''        for move in moves:
            move_count += 1
            is_capture = board.is_capture(move)
            gives_check = board.gives_check(move)

            # Futility pruning: skip quiet moves that can't raise alpha
            if can_futility and move_count > 1 and not is_capture and not gives_check:
                if futility_eval + FUTILITY_MARGIN < alpha:
                    continue

            # Late Move Reduction'''

if old_move_loop in engine and "FUTILITY_MARGIN" in engine:
    engine = engine.replace(old_move_loop, new_move_loop)
    changes.append("Futility: quiet moves pruned at frontier")

# ═══════════════════════════════════════════════════════════════
# 7. IMPROVE EVAL: Add mobility, king tropism, outposts
# ═══════════════════════════════════════════════════════════════

old_eval_mob = '''        # Mobility
        white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
        board.push(chess.Move.null())
        black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
        board.pop()
        score += (white_mob - black_mob) * 3'''

new_eval_mob = '''        # Mobility (per-piece, more accurate)
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            mob = 0
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.color == color and p.piece_type != chess.KING:
                    # Count safe squares this piece can move to
                    piece_moves = len([m for m in board.legal_moves if m.from_square == sq])
                    mob += piece_moves
            score += mob * 2 * mult

        # King tropism (pieces attacking near enemy king)
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            enemy_king = board.king(not color)
            if enemy_king:
                for sq in chess.SQUARES:
                    p = board.piece_at(sq)
                    if p and p.color == color and p.piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
                        dist = chess.square_distance(sq, enemy_king)
                        if dist <= 3:
                            score += (4 - dist) * 5 * mult

        # Knight outposts (knight on enemy half, protected by pawn, can't be attacked by enemy pawns)
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.piece_type == chess.KNIGHT and p.color == color:
                    r = chess.square_rank(sq)
                    # On enemy half (ranks 4-7 for white, 0-3 for black)
                    on_enemy_half = (color == chess.WHITE and r >= 3) or (color == chess.BLACK and r <= 4)
                    if on_enemy_half:
                        # Protected by own pawn?
                        protected = False
                        for df in [-1, 1]:
                            f = chess.square_file(sq) + df
                            pr = r - 1 if color == chess.WHITE else r + 1
                            if 0 <= f <= 7 and 0 <= pr <= 7:
                                psq = chess.square(f, pr)
                                pp = board.piece_at(psq)
                                if pp and pp.piece_type == chess.PAWN and pp.color == color:
                                    protected = True
                                    break
                        if protected:
                            # Can't be attacked by enemy pawns?
                            enemy_pawn_attacks = False
                            for df in [-1, 1]:
                                f = chess.square_file(sq) + df
                                ar = r + 1 if color == chess.WHITE else r - 1
                                if 0 <= f <= 7 and 0 <= ar <= 7:
                                    asq = chess.square(f, ar)
                                    ap = board.piece_at(asq)
                                    if ap and ap.piece_type == chess.PAWN and ap.color != color:
                                        enemy_pawn_attacks = True
                                        break
                            if not enemy_pawn_attacks:
                                score += 25 * mult  # Strong outpost'''

if old_eval_mob in engine:
    engine = engine.replace(old_eval_mob, new_eval_mob)
    changes.append("Eval: mobility, king tropism, knight outposts")

# ═══════════════════════════════════════════════════════════════
# 8. SAVE
# ═══════════════════════════════════════════════════════════════

ENGINE.write_bytes(engine.encode('utf-8'))

print("=" * 50)
print("v14 Search Hardening Applied")
print("=" * 50)
for c in changes:
    print(f"  [+] {c}")
print()
print("Clear __pycache__ before running:")
print("  Remove-Item -Recurse -Force modules\\__pycache__, __pycache__")
