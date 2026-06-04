# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Engine v2 — Annihilation Mode
═══════════════════════════════════════════════════════════════════════════════
Drop-in replacement for v1. Same data files, same interface, zero mercy.

Aggression levels (passed by bot via decide_move(..., aggression=)):
  0  Normal       — balanced play, opening book, mistake avoidance.
  1  Endgame      — queens off or low material. Passed-pawn fever,
                     king hunter, contempt for draws.
  2  Annihilation — opponent's queen is shuffling/running. JARVIS hunts.
                     Attacks queen directly, forces checks, restricts
                     mobility, zero shuffle tolerance.

Usage:
    from jarvis_chessmate_engine_v2 import ChessmateEngine
    engine = ChessmateEngine(data_dir=Path("..."), search_depth=4)
    san, thought = engine.decide_move(board.fen(), aggression=2)
"""

from __future__ import annotations

import json
import random
from pathlib import Path

try:
    import chess
except ImportError:
    chess = None


class ChessmateEngine:
    """JARVIS's chess intelligence v2 — take no prisoners."""

    PIECE_VALUES = {
        1: 100, 2: 320, 3: 330,
        4: 500, 5: 900, 6: 20000,
    }

    PST_PAWN = [
        0,  0,  0,  0,  0,  0,  0,  0,
        50, 50, 50, 50, 50, 50, 50, 50,
        10, 10, 20, 30, 30, 20, 10, 10,
         5,  5, 10, 25, 25, 10,  5,  5,
         0,  0,  0, 20, 20,  0,  0,  0,
         5, -5,-10,  0,  0,-10, -5,  5,
         5, 10, 10,-20,-20, 10, 10,  5,
         0,  0,  0,  0,  0,  0,  0,  0,
    ]
    PST_KNIGHT = [
        -50,-40,-30,-30,-30,-30,-40,-50,
        -40,-20,  0,  0,  0,  0,-20,-40,
        -30,  0, 10, 15, 15, 10,  0,-30,
        -30,  5, 15, 20, 20, 15,  5,-30,
        -30,  0, 15, 20, 20, 15,  0,-30,
        -30,  5, 10, 15, 15, 10,  5,-30,
        -40,-20,  0,  5,  5,  0,-20,-40,
        -50,-40,-30,-30,-30,-30,-40,-50,
    ]
    PST_BISHOP = [
        -20,-10,-10,-10,-10,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0, 10, 10, 10, 10,  0,-10,
        -10,  5,  5, 10, 10,  5,  5,-10,
        -10,  0,  5, 10, 10,  5,  0,-10,
        -10, 10, 10, 10, 10, 10, 10,-10,
        -10,  5,  0,  0,  0,  0,  5,-10,
        -20,-10,-10,-10,-10,-10,-10,-20,
    ]
    PST_ROOK = [
         0,  0,  0,  0,  0,  0,  0,  0,
         5, 10, 10, 10, 10, 10, 10,  5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
        -5,  0,  0,  0,  0,  0,  0, -5,
         0,  0,  0,  5,  5,  0,  0,  0,
    ]
    PST_QUEEN = [
        -20,-10,-10, -5, -5,-10,-10,-20,
        -10,  0,  0,  0,  0,  0,  0,-10,
        -10,  0,  5,  5,  5,  5,  0,-10,
         -5,  0,  5,  5,  5,  5,  0, -5,
          0,  0,  5,  5,  5,  5,  0, -5,
        -10,  5,  5,  5,  5,  5,  0,-10,
        -10,  0,  5,  0,  0,  0,  0,-10,
        -20,-10,-10, -5, -5,-10,-10,-20,
    ]
    PST_KING_MIDDLEGAME = [
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -30,-40,-40,-50,-50,-40,-40,-30,
        -20,-30,-30,-40,-40,-30,-30,-20,
        -10,-20,-20,-20,-20,-20,-20,-10,
         20, 20,  0,  0,  0,  0, 20, 20,
         20, 30, 10,  0,  0, 10, 30, 20,
    ]
    PST_KING_ENDGAME = [
        -50,-40,-30,-20,-20,-30,-40,-50,
        -30,-20,-10,  0,  0,-10,-20,-30,
        -30,-10, 20, 30, 30, 20,-10,-30,
        -30,-10, 30, 40, 40, 30,-10,-30,
        -30,-10, 30, 40, 40, 30,-10,-30,
        -30,-10, 20, 30, 30, 20,-10,-30,
        -30,-30,  0,  0,  0,  0,-30,-30,
        -50,-30,-30,-30,-30,-30,-30,-50,
    ]

    PST_MAP = {
        1: PST_PAWN, 2: PST_KNIGHT,
        3: PST_BISHOP, 4: PST_ROOK,
        5: PST_QUEEN,
    }

    # ── Aggression tuning ──────────────────────────────────────────────────────

    PASSED_PAWN_BONUS  = [0, 60, 120, 250, 450, 700, 1000, 0]
    PAWN_PUSH_BONUS    = 25
    KING_CENTRE_BONUS  = 15
    SHUFFLE_PENALTY    = -50
    CONTEMPT_THRESHOLD = 150
    CONTEMPT_BONUS     = 80

    # Annihilation mode: bonuses for hunting the queen
    QUEEN_ATTACK_BONUS   = 200   # our piece attacks opponent queen square
    QUEEN_MOBILITY_PENALTY = 30  # per square the opponent queen can move
    CHECK_BONUS_ANNIHIL  = 150   # checks are gold in hunt mode
    FORCING_BONUS        = 100   # moves that restrict opponent to few replies

    def __init__(self, data_dir: Path, search_depth: int = 4):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._load_json("chessmate_config.json", {"search_depth": search_depth})
        self.search_depth = self.config.get("search_depth", search_depth)
        self.openings = self._load_json("chessmate_openings.json", {})
        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.games_played = 0
        self._transposition = {}
        self._migrate_jsonl()

    # ── Data helpers (identical to v1) ─────────────────────────────────────────

    def _load_json(self, name: str, default):
        p = self.data_dir / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        return default

    def _migrate_jsonl(self):
        log_file = self.data_dir / "chessmate_games.jsonl"
        if not log_file.exists():
            return
        try:
            lines = log_file.read_text(encoding="utf-8").strip().split("\n")
            updated = False
            new_lines = []
            for line in lines:
                if not line.strip():
                    continue
                entry = json.loads(line)
                if "moves" not in entry and "pgn" in entry:
                    entry["moves"] = entry["pgn"].split()
                    updated = True
                new_lines.append(json.dumps(entry, ensure_ascii=False))
            if updated:
                log_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
                print("  [ChessmateEngine v2] Migrated game log.", flush=True)
        except Exception:
            pass

    def _save_json(self, name: str, data):
        p = self.data_dir / name
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── Public API ─────────────────────────────────────────────────────────────

    def decide_move(self, fen: str, aggression: int = 0,
                    movetime_ms: int = 1500) -> tuple[str, str]:
        """
        Returns (san_move, thought_text).

        aggression: 0 = normal, 1 = endgame, 2 = annihilation (queen hunter)
        movetime_ms: hard time limit for the search. Defaults to 1.5s.
        """
        if chess is None:
            return "e4", "python-chess not available. Defaulting to e4."

        import time as _time
        start_time = _time.time()
        deadline = start_time + (movetime_ms / 1000.0)

        board = chess.Board(fen)
        moves = list(board.legal_moves)
        if not moves:
            return "", "No legal moves."

        # 1. Opening book (only in normal mode)
        if aggression == 0:
            opening_move = self._check_opening_book(board)
            if opening_move:
                san = board.san(opening_move)
                thought = self._opening_thought(san, board)
                return san, thought

        # 2. Mistake avoidance
        forbidden = self._check_mistakes(board)

        # 3. Iterative deepening with time cutoff
        #    Start shallow, go deeper until time runs out.  This guarantees
        #    we ALWAYS have a move ready, even if only depth 1.
        is_endgame = self._is_endgame(board)
        opp_queen_sq = self._opponent_queen_square(board)
        best_move = moves[0]
        best_score = -999999

        # Cap max depth so annihilation doesn't explode
        max_depth = self._effective_depth(board, aggression)
        if aggression >= 2:
            max_depth = min(max_depth, self.search_depth + 1)

        for depth in range(1, max_depth + 1):
            if _time.time() >= deadline:
                print(f"  [Chessmate v2] Time cutoff at depth {depth - 1}", flush=True)
                break

            iteration_best = None
            iteration_score = -999999

            for move in moves:
                if _time.time() >= deadline:
                    break
                if move.uci() in forbidden:
                    continue

                board.push(move)
                score = -self._alpha_beta(board, depth - 1, -999999, 999999,
                                          aggression=aggression, deadline=deadline)
                board.pop()

                if score is None:  # timed out inside alpha-beta
                    break

                # ── Post-search scoring adjustments ──────────────────

                if is_endgame or aggression >= 2:
                    if self._is_shuffle(move, board):
                        score += self.SHUFFLE_PENALTY * (2 if aggression >= 2 else 1)

                if aggression >= 2 and opp_queen_sq is not None:
                    if self._attacks_square(board, move, opp_queen_sq):
                        score += self.QUEEN_ATTACK_BONUS

                if aggression >= 2 and board.gives_check(move):
                    score += self.CHECK_BONUS_ANNIHIL

                if aggression >= 2:
                    board.push(move)
                    opp_moves = len(list(board.legal_moves))
                    board.pop()
                    if opp_moves <= 3:
                        score += self.FORCING_BONUS
                    if opp_moves <= 1:
                        score += self.FORCING_BONUS * 2

                if score > iteration_score:
                    iteration_score = score
                    iteration_best = move

            # Only commit this iteration if it completed without timing out
            if iteration_best is not None and _time.time() < deadline:
                best_move = iteration_best
                best_score = iteration_score
                # print(f"  [Chessmate v2] Depth {depth} complete: {best_score}", flush=True)

        san = board.san(best_move)
        thought = self._generate_thought(san, best_score, board, best_move,
                                         is_endgame, aggression)
        elapsed = (_time.time() - start_time) * 1000
        print(f"  [Chessmate v2] Move chosen in {elapsed:.0f}ms (depth max={max_depth})", flush=True)
        return san, thought

    # ── Book / mistakes ────────────────────────────────────────────────────────

    def _check_opening_book(self, board: chess.Board):
        fen_key = " ".join(board.fen().split(" ")[:2])
        entry = self.openings.get(fen_key)
        if not entry:
            return None
        best_san = None
        best_rate = -1
        for san, stats in entry.items():
            games = stats.get("games", 0)
            wins = stats.get("wins", 0)
            rate = wins / games if games > 0 else 0
            if rate > best_rate:
                best_rate = rate
                best_san = san
        if best_san:
            try:
                return board.parse_san(best_san)
            except Exception:
                pass
        return None

    def _check_mistakes(self, board: chess.Board):
        fen_key = " ".join(board.fen().split(" ")[:2])
        forbidden = set()
        for m in self.mistakes:
            if m.get("fen") == fen_key:
                forbidden.add(m.get("move_uci", ""))
        return forbidden

    # ── Search ─────────────────────────────────────────────────────────────────

    def _effective_depth(self, board: chess.Board, aggression: int = 0) -> int:
        depth = self.search_depth
        total_material = sum(
            self.PIECE_VALUES.get(board.piece_at(sq).piece_type, 0)
            for sq in chess.SQUARES
            if board.piece_at(sq)
        )
        if total_material < 3000:
            depth += 1
        # Don't add more depth in annihilation — iterative deepening handles it
        return depth

    def _alpha_beta(self, board: chess.Board, depth: int, alpha: float, beta: float,
                    aggression: int = 0, deadline: float | None = None) -> float | None:
        if deadline is not None:
            import time as _time
            if _time.time() >= deadline:
                return None
        if board.is_game_over():
            return self._evaluate(board, aggression)
        if depth <= 0:
            return self._quiescence(board, alpha, beta, depth=2, aggression=aggression, deadline=deadline)

        moves = list(board.legal_moves)
        moves.sort(key=lambda m: self._move_priority(board, m, aggression), reverse=True)

        for move in moves:
            board.push(move)
            score = -self._alpha_beta(board, depth - 1, -beta, -alpha, aggression, deadline)
            board.pop()
            if score is None:
                return None
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _quiescence(self, board: chess.Board, alpha: float, beta: float, depth: int = 2,
                    aggression: int = 0, deadline: float | None = None) -> float | None:
        if deadline is not None:
            import time as _time
            if _time.time() >= deadline:
                return None
        stand_pat = self._evaluate(board, aggression)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        captures = [m for m in board.legal_moves if board.is_capture(m)]
        # In annihilation, also consider checks in quiescence
        if aggression >= 2:
            checks = [m for m in board.legal_moves if board.gives_check(m) and not board.is_capture(m)]
            captures = captures + checks

        captures.sort(key=lambda m: self._move_priority(board, m, aggression), reverse=True)
        for move in captures:
            board.push(move)
            score = -self._quiescence(board, -beta, -alpha, depth - 1, aggression, deadline)
            board.pop()
            if score is None:
                return None
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _move_priority(self, board: chess.Board, move: chess.Move, aggression: int = 0) -> int:
        score = 0
        if move.promotion:
            score += 2000 + self.PIECE_VALUES.get(move.promotion, 0)
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim:
                score += self.PIECE_VALUES.get(victim.piece_type, 0) * 10
                if attacker:
                    score -= self.PIECE_VALUES.get(attacker.piece_type, 0)
        if board.gives_check(move):
            score += 500
        # Annihilation: prioritize moves that attack the queen
        if aggression >= 2:
            opp_queen_sq = self._opponent_queen_square(board)
            if opp_queen_sq is not None and self._attacks_square(board, move, opp_queen_sq):
                score += 300
        if move.to_square in [chess.D4, chess.E4, chess.D5, chess.E5]:
            score += 100
        return score

    # ── Evaluation ─────────────────────────────────────────────────────────────

    def _evaluate(self, board: chess.Board, aggression: int = 0) -> float:
        if board.is_checkmate():
            return -99999 if board.turn else 99999
        if board.is_stalemate() or board.is_insufficient_material():
            return 0

        score = 0
        is_endgame = self._is_endgame(board)
        our_color = board.turn

        for square in chess.SQUARES:
            piece = board.piece_at(square)
            if not piece:
                continue
            val = self.PIECE_VALUES.get(piece.piece_type, 0)
            pst = self.PST_MAP.get(piece.piece_type)
            if pst:
                sq_idx = self._square_index(square, piece.color)
                val += pst[sq_idx]
            if piece.piece_type == chess.KING:
                sq_idx = self._square_index(square, piece.color)
                val += self.PST_KING_ENDGAME[sq_idx] if is_endgame else self.PST_KING_MIDDLEGAME[sq_idx]

            if piece.piece_type == chess.PAWN:
                val += self._passed_pawn_bonus(board, square, piece.color)

            if piece.color == chess.WHITE:
                score += val
            else:
                score -= val

        # King safety
        score -= self._king_safety_penalty(board, chess.WHITE)
        score += self._king_safety_penalty(board, chess.BLACK)

        # Mobility
        white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
        board.push(chess.Move.null())
        black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
        board.pop()
        score += (white_mob - black_mob) * 5

        # ── Endgame / Annihilation scoring ─────────────────────────────

        if is_endgame or aggression >= 1:
            raw_score = score if our_color == chess.WHITE else -score

            if raw_score > self.CONTEMPT_THRESHOLD:
                score += self.CONTEMPT_BONUS
                score += self._pawn_push_bonus(board, our_color) * 3
                score += self._king_centre_bonus(board, our_color) * 2
            elif raw_score < -self.CONTEMPT_THRESHOLD:
                score += self._king_centre_bonus(board, our_color)
            else:
                score += self._pawn_push_bonus(board, our_color)

        # Annihilation: restrict opponent queen mobility
        if aggression >= 2:
            opp_queen_sq = self._opponent_queen_square(board)
            if opp_queen_sq is not None:
                # Count how many squares the opponent queen can move to
                opp_color = not our_color
                queen_mobility = 0
                for sq in chess.SQUARES:
                    p = board.piece_at(sq)
                    if p and p.piece_type == chess.QUEEN and p.color == opp_color:
                        # Approximate mobility: squares queen attacks
                        queen_mobility = len(board.attacks(sq))
                        break
                # Penalise high queen mobility (we want to trap it)
                score -= queen_mobility * self.QUEEN_MOBILITY_PENALTY

        return score if board.turn == chess.WHITE else -score

    # ── v2 helpers ─────────────────────────────────────────────────────────────

    def _opponent_queen_square(self, board: chess.Board) -> int | None:
        """Return the square of the opponent's queen, or None."""
        opp_color = not board.turn
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.piece_type == chess.QUEEN and p.color == opp_color:
                return sq
        return None

    def _attacks_square(self, board: chess.Board, move: chess.Move, target_sq: int) -> bool:
        """After playing move, does our side attack target_sq?"""
        board.push(move)
        attacked = board.is_attacked_by(board.turn, target_sq)
        board.pop()
        return attacked

    def _is_shuffle(self, move: chess.Move, board: chess.Board) -> bool:
        if board.is_capture(move) or board.gives_check(move):
            return False
        from_sq = move.from_square
        to_sq = move.to_square
        file_diff = abs(chess.square_file(from_sq) - chess.square_file(to_sq))
        rank_diff = abs(chess.square_rank(from_sq) - chess.square_rank(to_sq))
        return file_diff <= 1 and rank_diff <= 1

    def _passed_pawn_bonus(self, board: chess.Board, square: int, color: bool) -> int:
        file = chess.square_file(square)
        rank = chess.square_rank(square)
        direction = 1 if color == chess.WHITE else -1

        for f in range(max(0, file - 1), min(8, file + 2)):
            for r in range(rank + direction, 8 if direction == 1 else -1, direction):
                sq = chess.square(f, r)
                p = board.piece_at(sq)
                if p and p.piece_type == chess.PAWN and p.color != color:
                    return 0

        progress = rank if color == chess.WHITE else (7 - rank)
        return self.PASSED_PAWN_BONUS[progress]

    def _pawn_push_bonus(self, board: chess.Board, color: bool) -> int:
        bonus = 0
        target_rank = 4 if color == chess.WHITE else 3
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.piece_type == chess.PAWN and p.color == color:
                rank = chess.square_rank(sq)
                if (color == chess.WHITE and rank >= target_rank) or \
                   (color == chess.BLACK and rank <= target_rank):
                    bonus += self.PAWN_PUSH_BONUS
        return bonus

    def _king_centre_bonus(self, board: chess.Board, color: bool) -> int:
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        file = chess.square_file(king_sq)
        rank = chess.square_rank(king_sq)
        centre_dist = min(
            abs(file - 3) + abs(rank - 3),
            abs(file - 4) + abs(rank - 3),
            abs(file - 3) + abs(rank - 4),
            abs(file - 4) + abs(rank - 4),
        )
        return (4 - centre_dist) * self.KING_CENTRE_BONUS

    def _is_endgame(self, board: chess.Board) -> bool:
        queens = sum(1 for sq in chess.SQUARES
                     if board.piece_at(sq) and board.piece_at(sq).piece_type == chess.QUEEN)
        return queens == 0

    def _square_index(self, square: int, color: bool) -> int:
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if color == chess.WHITE:
            return (7 - rank) * 8 + file
        return rank * 8 + file

    def _king_safety_penalty(self, board: chess.Board, color) -> int:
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
                    penalty += 25
        return penalty

    # ── Thought generation ─────────────────────────────────────────────────────

    def _opening_thought(self, san: str, board: chess.Board) -> str:
        thoughts = [
            f"{san}. I recognize this position from a previous game.",
            f"{san}. I've seen this opening before. It worked well last time.",
            f"{san}. This is a known line in my opening book.",
            f"{san}. Playing from memory — this move feels familiar.",
        ]
        return random.choice(thoughts)

    def _generate_thought(self, san: str, score: float, board: chess.Board,
                          move: chess.Move, is_endgame: bool, aggression: int) -> str:
        thoughts = []

        # Annihilation thoughts
        if aggression >= 2:
            if board.gives_check(move):
                thoughts.append(f"{san}. Check! Nowhere to hide.")
            elif self._attacks_square(board, move, self._opponent_queen_square(board) or -1):
                thoughts.append(f"{san}. Hunting the queen. You're running out of squares.")
            elif move.promotion:
                promoted = chess.piece_name(move.promotion).capitalize()
                thoughts.append(f"{san}. Promoting to {promoted}! Checkmate incoming.")
            elif self._is_passed_pawn_push(board, move):
                thoughts.append(f"{san}. Marching the pawn down. Time's up.")
            else:
                thoughts.append(f"{san}. Closing the net.")
        # Endgame thoughts
        elif is_endgame:
            if move.promotion:
                promoted = chess.piece_name(move.promotion).capitalize()
                thoughts.append(f"{san}. Promoting to {promoted}! Closing this game out.")
            elif self._is_passed_pawn_push(board, move):
                thoughts.append(f"{san}. Pushing the passed pawn. Time to queen.")
            elif board.gives_check(move):
                thoughts.append(f"{san}. Check! Keeping the pressure on.")
            elif board.piece_at(move.from_square) and board.piece_at(move.from_square).piece_type == chess.KING:
                thoughts.append(f"{san}. Marching the king to the center. Endgame rule one.")
            else:
                thoughts.append(f"{san}. Making progress in the endgame.")
        # Normal thoughts
        else:
            if board.is_capture(move):
                victim = board.piece_at(move.to_square)
                if victim:
                    name = chess.piece_name(victim.piece_type).capitalize()
                    thoughts.append(f"{san}. Taking the {name}. Free material.")
                else:
                    thoughts.append(f"{san}. En passant — a sharp tactical shot.")
            elif board.gives_check(move):
                thoughts.append(f"{san}. Check! Forcing the opponent to respond.")
            elif move.to_square in [chess.D4, chess.E4, chess.D5, chess.E5]:
                thoughts.append(f"{san}. Seizing the center. Classic and strong.")
            elif board.fullmove_number <= 5:
                piece_map = {'N': 'knight', 'B': 'bishop', 'R': 'rook', 'Q': 'queen', 'K': 'king'}
                piece = piece_map.get(san[0], 'piece') if san else 'piece'
                opening_thoughts = [
                    f"{san}. Bringing out my {piece} to an active square.",
                    f"{san}. Developing my {piece} — piece activity is key.",
                    f"{san}. Getting my {piece} into the game early.",
                    f"{san}. Following opening principles with the {piece}.",
                ]
                thoughts.append(random.choice(opening_thoughts))
            else:
                thoughts.append(f"{san}. This improves my position.")

        if score > 500:
            thoughts.append("I see a clear advantage forming.")
        elif score < -500:
            thoughts.append("The opponent has pressure. I need to defend carefully.")

        base = random.choice(thoughts)
        if score > 500 and random.random() < 0.3:
            base += " I'm feeling confident about this line."
        elif score < -300 and random.random() < 0.3:
            base += " This is a tough position, but I have a plan."

        return base

    def _is_passed_pawn_push(self, board: chess.Board, move: chess.Move) -> bool:
        p = board.piece_at(move.from_square)
        if not p or p.piece_type != chess.PAWN:
            return False
        return self._passed_pawn_bonus(board, move.from_square, p.color) > 0

    # ── Learning (identical to v1) ─────────────────────────────────────────────

    def learn_from_game(self, move_history: list[str], result: str, jarvis_color: str):
        self.games_played += 1

        log_file = self.data_dir / "chessmate_games.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "pgn": " ".join(move_history),
                "moves": move_history,
                "result": result,
                "jarvis_color": jarvis_color,
            }, ensure_ascii=False) + "\n")

        if chess is not None and move_history:
            try:
                board = chess.Board()
                for i, san in enumerate(move_history):
                    is_jarvis = (i % 2 == 0 and jarvis_color == "white") or \
                                (i % 2 == 1 and jarvis_color == "black")
                    if is_jarvis:
                        fen_key = " ".join(board.fen().split(" ")[:2])
                        if fen_key not in self.openings:
                            self.openings[fen_key] = {}
                        if san not in self.openings[fen_key]:
                            self.openings[fen_key][san] = {"games": 0, "wins": 0}
                        self.openings[fen_key][san]["games"] += 1
                        if (jarvis_color == "white" and result == "1-0") or \
                           (jarvis_color == "black" and result == "0-1"):
                            self.openings[fen_key][san]["wins"] += 1
                    board.push_san(san)
            except Exception:
                pass
            self._save_json("chessmate_openings.json", self.openings)

        self._adjust_depth(jarvis_color)
        self._detect_blunders(move_history, jarvis_color)

    def _jarvis_won(self, game_record: dict, jarvis_color: str) -> bool:
        result = game_record.get("result", "")
        return (jarvis_color == "white" and result == "1-0") or \
               (jarvis_color == "black" and result == "0-1")

    def _adjust_depth(self, jarvis_color: str):
        log_file = self.data_dir / "chessmate_games.jsonl"
        if not log_file.exists():
            return
        try:
            lines = log_file.read_text(encoding="utf-8").strip().split("\n")
            recent = [json.loads(line) for line in lines[-5:] if line.strip()]
            wins = sum(1 for g in recent if self._jarvis_won(g, g.get("jarvis_color", jarvis_color)))
            losses = sum(1 for g in recent if g.get("result") in ("1-0", "0-1")
                         and not self._jarvis_won(g, g.get("jarvis_color", jarvis_color)))

            old_depth = self.search_depth
            if wins >= 3 and self.search_depth < 5:
                self.search_depth += 1
            elif losses >= 2 and self.search_depth > 2:
                self.search_depth -= 1

            if self.search_depth != old_depth:
                self.config["search_depth"] = self.search_depth
                self._save_json("chessmate_config.json", self.config)
        except Exception as e:
            print(f"  [ChessmateEngine v2] Depth adjustment error: {e}", flush=True)

    def _detect_blunders(self, move_history: list[str], jarvis_color: str):
        if chess is None or not move_history:
            return
        OPENING_CUTOFF = 6
        BLUNDER_THRESHOLD = 250
        ANALYSIS_DEPTH = 2
        try:
            board = chess.Board()
            for i, san in enumerate(move_history):
                is_jarvis_turn = (i % 2 == 0 and jarvis_color == "white") or \
                                 (i % 2 == 1 and jarvis_color == "black")
                if is_jarvis_turn and i >= OPENING_CUTOFF:
                    best_move = None
                    best_score = -999999
                    for move in board.legal_moves:
                        board.push(move)
                        score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999)
                        board.pop()
                        if score > best_score:
                            best_score = score
                            best_move = move

                    actual_move = board.parse_san(san)
                    board.push(actual_move)
                    actual_score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999)
                    board.pop()

                    if best_move and best_score - actual_score > BLUNDER_THRESHOLD:
                        self.record_mistake(
                            fen=board.fen(),
                            move_uci=actual_move.uci(),
                            better_move=best_move.uci(),
                            reason=f"Blunder: lost {int(best_score - actual_score)} cp vs best",
                        )
                board.push_san(san)
        except Exception as e:
            print(f"  [ChessmateEngine v2] Blunder detection error: {e}", flush=True)

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        self.mistakes.append({
            "fen": " ".join(fen.split(" ")[:2]),
            "move_uci": move_uci,
            "better_move": better_move,
            "reason": reason,
        })
        self._save_json("chessmate_mistakes.json", self.mistakes)
