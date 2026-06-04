# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Engine — JARVIS's own chess brain.
Hand-coded evaluation, alpha-beta search, learns from mistakes.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

try:
    import chess
except ImportError:
    chess = None


class ChessmateEngine:
    """JARVIS's chess intelligence. Starts as a novice, grows over games."""

    # python-chess piece types: PAWN=1, KNIGHT=2, BISHOP=3, ROOK=4, QUEEN=5, KING=6
    PIECE_VALUES = {
        1: 100, 2: 320, 3: 330,
        4: 500, 5: 900, 6: 20000,
    }

    # Piece-square tables (encourages good piece placement)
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

    # ── Aggression tuning ──────────────────────────────────────────────────
    # Bonus for advancing toward enemy king (per rank closer, middlegame)
    KING_HUNT_BONUS      = 15   # per rank we close on their king
    # Bonus for having more legal moves than opponent (pressure / mobility)
    MOBILITY_WEIGHT      = 6    # slightly higher to reward activity
    # Extra bonus when opponent queen is active/centralised — punish it
    QUEEN_PRESSURE_BONUS = 40   # added to our eval when we can attack their queen
    # Threshold for calling a king "exposed" (< N pawn-shield squares)
    EXPOSED_KING_THRESHOLD = 1
    # ── Search / time-control ──────────────────────────────────────────────
    # Default time budget per move in seconds (can be overridden per call)
    DEFAULT_MOVE_TIME    = 5.0   # seconds
    # Minimum / maximum iterative-deepening depths
    ID_MIN_DEPTH         = 2
    ID_MAX_DEPTH         = 8
    # Aspiration window half-width (centipawns)
    ASPIRATION_WINDOW    = 50
    # Null-move reduction (R): skip R plies when doing null-move pruning
    NULL_MOVE_R          = 2
    # Material threshold below which null-move pruning is disabled
    # (avoid zugzwang errors in K+P endgames)
    NULL_MOVE_MIN_MAT    = 1300
    # ── Endgame material threshold ─────────────────────────────────────────
    # Total material (excl. kings) below which we consider it an endgame
    ENDGAME_MAT_THRESHOLD = 1300   # roughly rook + minor piece each side
    # ── Opponent shuffle / draw-avoidance detection ────────────────────────
    # How many times an OPPONENT position must repeat before we enter break mode
    SHUFFLE_DETECT_THRESHOLD = 2   # seen this position twice → they're shuffling
    # How many recent half-moves to scan for opponent repeats
    SHUFFLE_WINDOW           = 12  # ~6 full moves back
    # Evaluation bonus JARVIS adds to moves that CHANGE the pawn structure
    # or advance a passer when shuffle mode is active — forces the position open
    BREAK_PAWN_BONUS         = 220
    # Bonus for any move that invades the opponent's half in break mode
    BREAK_INVASION_BONUS     = 150

    def __init__(self, data_dir: Path, search_depth: int = 4):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._load_json("chessmate_config.json", {"search_depth": search_depth})
        self.search_depth = self.config.get("search_depth", search_depth)
        self.openings = self._load_json("chessmate_openings.json", {})
        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.games_played = 0
        self._transposition = {}
        # Track opponent positions to detect shuffle / draw attempts
        self._position_history: list[str] = []
        self._shuffle_mode: bool = False
        # Iterative-deepening / time control
        self._search_deadline: float = 0.0   # epoch time; 0 = no limit
        self._id_best_score: float = 0.0     # score from previous ID iteration
        self._migrate_jsonl()

    def _load_json(self, name: str, default):
        p = self.data_dir / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        return default

    def _migrate_jsonl(self):
        """One-time migration: add 'moves' list to legacy JSONL entries."""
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
                print("  [ChessmateEngine] Migrated game log to include moves list.", flush=True)
        except Exception:
            pass

    def _save_json(self, name: str, data):
        p = self.data_dir / name
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def record_position(self, fen: str):
        """Call after EVERY half-move (both sides) to keep full game history.
        We track both sides separately so we can detect opponent shuffling."""
        try:
            key = " ".join(fen.split()[:4])   # position + side + castling + ep
            self._position_history.append(key)
        except Exception:
            pass

    def reset_position_history(self):
        """Call at the start of each new game."""
        self._position_history = []
        self._shuffle_mode = False

    def _opponent_repeat_count(self, board: chess.Board) -> int:
        """Count how many times the OPPONENT has been in this exact position
        within the recent shuffle window. The opponent's positions are those
        where it was their turn (opposite of our current turn)."""
        try:
            # After our move it becomes opponent's turn, so opponent positions
            # in history are entries where side-to-move == opponent color
            opponent_color_char = 'b' if board.turn == chess.WHITE else 'w'
            key = " ".join(board.fen().split()[:4])
            count = 0
            window = self._position_history[-self.SHUFFLE_WINDOW:]
            for h in window:
                parts = h.split()
                if len(parts) >= 2 and parts[1] == opponent_color_char and h == key:
                    count += 1
            return count
        except Exception:
            return 0

    def _detect_opponent_shuffle(self) -> bool:
        """Return True if the opponent has visited the same position
        SHUFFLE_DETECT_THRESHOLD times within the recent window — they
        are cycling squares trying to force a draw."""
        try:
            window = self._position_history[-self.SHUFFLE_WINDOW:]
            from collections import Counter
            counts = Counter(window)
            for pos, cnt in counts.items():
                if cnt >= self.SHUFFLE_DETECT_THRESHOLD:
                    # Make sure this is an opponent position (not ours)
                    # Opponent positions alternate — odd or even indices depending on color
                    return True
            return False
        except Exception:
            return False

    def decide_move(self, fen: str, move_time: float | None = None) -> tuple[str, str]:
        """Returns (san_move, thought_text).
        move_time: seconds budget for this move (default: DEFAULT_MOVE_TIME).
        """
        if move_time is not None:
            self._move_time_override = move_time
        elif not hasattr(self, '_move_time_override'):
            self._move_time_override = self.DEFAULT_MOVE_TIME
        if chess is None:
            return "e4", "python-chess not available. Defaulting to e4."

        try:
            board = chess.Board(fen)
        except Exception as e:
            return "e4", f"FEN parse error ({e}). Defaulting to e4."

        moves = list(board.legal_moves)
        if not moves:
            return "", "No legal moves."

        # Record current position (BEFORE our move — this is after opponent moved)
        try:
            self.record_position(fen)
        except Exception:
            pass

        # ── Detect opponent shuffle behaviour ────────────────────────────
        shuffle_detected = False
        try:
            shuffle_detected = self._detect_opponent_shuffle()
            if shuffle_detected and not getattr(self, '_shuffle_mode', False):
                self._shuffle_mode = True
                print("  [ChessmateEngine] Shuffle detected — BREAK MODE activated.", flush=True)
        except Exception:
            pass

        # 1. Opening book — not applicable once shuffle mode is on
        if not getattr(self, '_shuffle_mode', False):
            try:
                opening_move = self._check_opening_book(board)
                if opening_move:
                    san = board.san(opening_move)
                    thought = self._opening_thought(san, board)
                    return san, thought
            except Exception:
                pass

        # 2. Avoid known blunders
        try:
            forbidden = self._check_mistakes(board)
        except Exception:
            forbidden = set()

        # 3. Iterative deepening with aspiration windows + time control
        #    Each completed depth iteration stores its best move; if time runs
        #    out mid-iteration we fall back to the last completed result.
        best_move = None
        best_score = 0
        try:
            move_time = getattr(self, '_move_time_override', self.DEFAULT_MOVE_TIME)
            self._search_deadline = time.monotonic() + move_time
            candidate_moves = [m for m in moves if m.uci() not in forbidden] or moves

            for depth in range(self.ID_MIN_DEPTH, self.ID_MAX_DEPTH + 1):
                if time.monotonic() >= self._search_deadline:
                    break   # out of time — keep best from last completed depth

                # Aspiration window: start narrow around previous score
                alpha = self._id_best_score - self.ASPIRATION_WINDOW if depth > self.ID_MIN_DEPTH else -999999
                beta  = self._id_best_score + self.ASPIRATION_WINDOW if depth > self.ID_MIN_DEPTH else  999999

                iter_best_move  = None
                iter_best_score = -999999
                research_needed = False

                # Sort by previous-iteration score for better move ordering
                candidate_moves.sort(
                    key=lambda m: self._move_priority(board, m), reverse=True
                )

                for move in candidate_moves:
                    if time.monotonic() >= self._search_deadline:
                        research_needed = True
                        break
                    board.push(move)
                    try:
                        score = -self._alpha_beta(board, depth - 1, -beta, -alpha)
                    except Exception:
                        score = 0
                    if getattr(self, '_shuffle_mode', False):
                        try:
                            score += self._break_mode_bonus(board, move)
                        except Exception:
                            pass
                    try:
                        score += self._trap_score(board, move)
                    except Exception:
                        pass
                    board.pop()
                    if score > iter_best_score:
                        iter_best_score = score
                        iter_best_move  = move
                    if score > alpha:
                        alpha = score
                    if score >= beta:
                        # Failed high — widen window and re-search at same depth
                        research_needed = True
                        break

                if research_needed and iter_best_move is not None:
                    # Full-window re-search for this depth
                    alpha2, beta2 = -999999, 999999
                    iter_best_move  = None
                    iter_best_score = -999999
                    for move in candidate_moves:
                        if time.monotonic() >= self._search_deadline:
                            break
                        board.push(move)
                        try:
                            score = -self._alpha_beta(board, depth - 1, -beta2, -alpha2)
                        except Exception:
                            score = 0
                        if getattr(self, '_shuffle_mode', False):
                            try:
                                score += self._break_mode_bonus(board, move)
                            except Exception:
                                pass
                        try:
                            score += self._trap_score(board, move)
                        except Exception:
                            pass
                        board.pop()
                        if score > iter_best_score:
                            iter_best_score = score
                            iter_best_move  = move
                        if score > alpha2:
                            alpha2 = score

                if iter_best_move is not None:
                    best_move  = iter_best_move
                    best_score = iter_best_score
                    self._id_best_score = iter_best_score

        except Exception:
            pass

        if best_move is None and moves:
            best_move = moves[0]

        san = board.san(best_move)

        # Deactivate shuffle mode once we've successfully changed the position
        try:
            if getattr(self, '_shuffle_mode', False):
                board.push(best_move)
                new_repeat = self._opponent_repeat_count(board)
                board.pop()
                if new_repeat == 0:
                    self._shuffle_mode = False
        except Exception:
            pass

        thought = self._generate_thought(san, best_score, board, best_move)

        # Flavour commentary when we break out of a shuffle
        if shuffle_detected:
            try:
                thought += " They were shuffling — I'm breaking the position open."
            except Exception:
                pass

        return san, thought

    def _check_opening_book(self, board: chess.Board):
        """Return a book move if we know this position."""
        fen_key = " ".join(board.fen().split(" ")[:2])  # position + side to move
        entry = self.openings.get(fen_key)
        if not entry:
            return None
        # Pick the move with best win rate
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
        """Return set of UCI moves we've blundered in this position before."""
        fen_key = " ".join(board.fen().split(" ")[:2])
        forbidden = set()
        for m in self.mistakes:
            if m.get("fen") == fen_key:
                forbidden.add(m.get("move_uci", ""))
        return forbidden

    def _effective_depth(self, board: chess.Board) -> int:
        """No longer used for the main search (ID handles depth), but kept
        for backward compatibility with blunder-detection inner calls."""
        return self.search_depth

    def _total_material(self, board: chess.Board) -> int:
        """Sum of all piece values excluding kings."""
        try:
            return sum(
                self.PIECE_VALUES.get(board.piece_at(sq).piece_type, 0)
                for sq in chess.SQUARES
                if board.piece_at(sq) and board.piece_at(sq).piece_type != chess.KING
            )
        except Exception:
            return 9999

    def _alpha_beta(self, board: chess.Board, depth: int, alpha: float, beta: float,
                    allow_null: bool = True) -> float:
        # Time-out guard — return static eval so caller discards this branch
        try:
            if self._search_deadline and time.monotonic() >= self._search_deadline:
                return self._evaluate(board)
        except Exception:
            pass

        if board.is_game_over():
            return self._evaluate(board)
        if depth <= 0:
            return self._quiescence(board, alpha, beta, depth=2)

        # ── Null-move pruning ──────────────────────────────────────────────
        # Skip a move (give opponent two in a row) and do a shallow search.
        # If that is still >= beta we can prune — the position is too good
        # to bother searching further.  Disabled in endgames to avoid
        # zugzwang false positives, and when already in a null-move chain.
        try:
            if (allow_null
                    and depth >= self.NULL_MOVE_R + 1
                    and not board.is_check()
                    and self._total_material(board) >= self.NULL_MOVE_MIN_MAT):
                board.push(chess.Move.null())
                null_score = -self._alpha_beta(
                    board, depth - 1 - self.NULL_MOVE_R, -beta, -beta + 1,
                    allow_null=False
                )
                board.pop()
                if null_score >= beta:
                    return beta
        except Exception:
            pass

        moves = list(board.legal_moves)
        # Move ordering: captures first, then checks, then center moves
        moves.sort(key=lambda m: self._move_priority(board, m), reverse=True)

        for move in moves:
            board.push(move)
            score = -self._alpha_beta(board, depth - 1, -beta, -alpha)
            board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _move_priority(self, board: chess.Board, move: chess.Move) -> int:
        score = 0
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim:
                score += self.PIECE_VALUES.get(victim.piece_type, 0) * 10
                if attacker:
                    score -= self.PIECE_VALUES.get(attacker.piece_type, 0)
        if board.gives_check(move):
            score += 500
        # Center squares bonus
        if move.to_square in [chess.D4, chess.E4, chess.D5, chess.E5]:
            score += 100
        return score

    def _quiescence(self, board: chess.Board, alpha: float, beta: float, depth: int = 2) -> float:
        """Extend search at leaf nodes by evaluating capture sequences only.
        Prevents horizon-effect blunders (e.g. pushing a passed pawn into a rook)."""
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        captures = [m for m in board.legal_moves if board.is_capture(m)]
        captures.sort(key=lambda m: self._move_priority(board, m), reverse=True)
        for move in captures:
            board.push(move)
            score = -self._quiescence(board, -beta, -alpha, depth - 1)
            board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _king_safety_penalty(self, board: chess.Board, color) -> int:
        """Penalize exposed kings (missing pawn shield)."""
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

    def _evaluate(self, board: chess.Board) -> float:
        try:
            if board.is_checkmate():
                return -99999 if board.turn else 99999
            if board.is_stalemate() or board.is_insufficient_material():
                return 0
        except Exception:
            return 0

        score = 0
        is_endgame = self._is_endgame(board)

        try:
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
                if piece.color == chess.WHITE:
                    score += val
                else:
                    score -= val
        except Exception:
            pass

        # King safety
        try:
            score -= self._king_safety_penalty(board, chess.WHITE)
            score += self._king_safety_penalty(board, chess.BLACK)
        except Exception:
            pass

        # Mobility (upgraded weight)
        try:
            white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
            board.push(chess.Move.null())
            black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
            board.pop()
            score += (white_mob - black_mob) * self.MOBILITY_WEIGHT
        except Exception:
            pass

        # ── Surgical aggression bonuses ───────────────────────────────────

        # 1. King-hunt: reward advancing toward enemy king in middlegame
        try:
            if not is_endgame:
                score += self._king_proximity_bonus(board, chess.WHITE)
                score -= self._king_proximity_bonus(board, chess.BLACK)
        except Exception:
            pass

        # 2. Punish aggressive/centralised enemy queen — reward attacking it
        try:
            score += self._enemy_queen_pressure_bonus(board, chess.WHITE)
            score -= self._enemy_queen_pressure_bonus(board, chess.BLACK)
        except Exception:
            pass

        # 3. Bonus when enemy king is exposed + king-walk danger (lure trap)
        try:
            score += self._exposed_king_attack_bonus(board, chess.WHITE)
            score -= self._exposed_king_attack_bonus(board, chess.BLACK)
        except Exception:
            pass
        try:
            score += self._king_walk_danger(board, chess.WHITE)
            score -= self._king_walk_danger(board, chess.BLACK)
        except Exception:
            pass

        # 4. Passed-pawn evaluation — Stockfish respects these deeply
        try:
            score += self._passed_pawn_bonus(board, chess.WHITE)
            score -= self._passed_pawn_bonus(board, chess.BLACK)
        except Exception:
            pass

        return score if board.turn == chess.WHITE else -score


    # ── Aggression helper methods ──────────────────────────────────────────

    def _king_proximity_bonus(self, board: chess.Board, attacker_color: bool) -> int:
        """Reward pieces that are physically close to the enemy king.
        Only counts pieces that are safe to be there (not hanging)."""
        try:
            enemy_king_sq = board.king(not attacker_color)
            if enemy_king_sq is None:
                return 0
            enemy_rank = chess.square_rank(enemy_king_sq)
            enemy_file = chess.square_file(enemy_king_sq)
            bonus = 0
            for sq in chess.SQUARES:
                piece = board.piece_at(sq)
                if not piece or piece.color != attacker_color:
                    continue
                if piece.piece_type in (chess.KING, chess.PAWN):
                    continue  # don't march king/pawns recklessly
                # Chebyshev distance to enemy king
                dist = max(abs(chess.square_rank(sq) - enemy_rank),
                           abs(chess.square_file(sq) - enemy_file))
                # The closer, the bigger the bonus — but only if not attacked
                if not board.is_attacked_by(not attacker_color, sq):
                    bonus += max(0, (7 - dist)) * self.KING_HUNT_BONUS
            return bonus
        except Exception:
            return 0

    def _enemy_queen_pressure_bonus(self, board: chess.Board, our_color: bool) -> int:
        """If the enemy queen is centralised / active, reward squares we attack
        near her — surgical counter-pressure."""
        try:
            bonus = 0
            enemy_color = not our_color
            for sq in chess.SQUARES:
                piece = board.piece_at(sq)
                if not piece or piece.color != enemy_color or piece.piece_type != chess.QUEEN:
                    continue
                # Measure how central / threatening the enemy queen is
                rank = chess.square_rank(sq)
                file = chess.square_file(sq)
                # Central squares: distance from centre (3.5, 3.5)
                centrality = 7 - (abs(rank - 3) + abs(file - 3))
                if centrality >= 4:   # queen is actively centralised
                    # Are we attacking her square?
                    if board.is_attacked_by(our_color, sq):
                        bonus += self.QUEEN_PRESSURE_BONUS
                    # Are we attacking squares adjacent to her?
                    for adj in board.attacks(sq):
                        if board.is_attacked_by(our_color, adj):
                            bonus += self.QUEEN_PRESSURE_BONUS // 3
            return bonus
        except Exception:
            return 0

    def _exposed_king_attack_bonus(self, board: chess.Board, our_color: bool) -> int:
        """When the enemy king has a weak pawn shield, reward the position
        proportionally — relentless safe pressure."""
        try:
            enemy_color = not our_color
            enemy_king_sq = board.king(enemy_color)
            if enemy_king_sq is None:
                return 0
            file = chess.square_file(enemy_king_sq)
            rank = chess.square_rank(enemy_king_sq)
            rank_dir = -1 if enemy_color == chess.WHITE else 1  # pawns ahead of enemy king
            shield_missing = 0
            for df in [-1, 0, 1]:
                f = file + df
                if not (0 <= f <= 7):
                    shield_missing += 1
                    continue
                found = False
                for dr in [1, 2]:
                    r = rank + dr * rank_dir
                    if 0 <= r <= 7:
                        sq = chess.square(f, r)
                        p = board.piece_at(sq)
                        if p and p.piece_type == chess.PAWN and p.color == enemy_color:
                            found = True
                            break
                if not found:
                    shield_missing += 1
            # The more exposed their king, the more we want to attack
            if shield_missing > self.EXPOSED_KING_THRESHOLD:
                return (shield_missing - self.EXPOSED_KING_THRESHOLD) * 30
            return 0
        except Exception:
            return 0


    def _break_mode_bonus(self, board: chess.Board, move: chess.Move) -> int:
        """Called in shuffle/break mode. Gives large bonuses to moves that:
        1. Advance a pawn — changes pawn structure, locks the opponent out of
           their repetition loop (irreversible move).
        2. Invade the opponent's half — brings pieces into their territory.
        3. Give check — forces a response, ends the shuffle immediately.
        All bonuses are additive so the engine strongly prefers forcing moves."""
        try:
            bonus = 0
            piece = board.piece_at(move.to_square)
            # We are evaluating AFTER push, so check what landed on to_square
            moved_piece = board.piece_at(move.to_square)

            # Pawn advance — pawn moves are irreversible, they BREAK the cycle
            from_piece = None
            # Re-derive the moved piece type by checking the board before pop isn't
            # available here; use move promotion flag or infer from destination
            # Check if a pawn moved by seeing if to_square has a pawn of our color
            # (board is already pushed when this is called)
            our_color = board.turn  # after push, it's opponent's turn → our color was NOT turn
            # board.turn flips after push, so our color is NOT board.turn
            our_color = not board.turn
            dest_piece = board.piece_at(move.to_square)
            if dest_piece and dest_piece.piece_type == chess.PAWN and dest_piece.color == our_color:
                # Pawn advance — award rank advancement
                rank = chess.square_rank(move.to_square)
                adv_rank = rank if our_color == chess.WHITE else (7 - rank)
                bonus += self.BREAK_PAWN_BONUS + adv_rank * 20  # further = better

            # Invasion: any piece crossing the midline
            to_rank = chess.square_rank(move.to_square)
            enemy_half = to_rank >= 4 if our_color == chess.WHITE else to_rank <= 3
            if enemy_half and dest_piece and dest_piece.color == our_color:
                if dest_piece.piece_type not in (chess.KING,):
                    bonus += self.BREAK_INVASION_BONUS

            # Check forces a response — instant shuffle-breaker
            if board.is_check():
                bonus += 300

            return bonus
        except Exception:
            return 0


    def _passed_pawn_bonus(self, board: chess.Board, color: bool) -> int:
        """Reward passed pawns — pawns with no enemy pawns blocking or
        controlling the squares directly in front of them.
        Bonus scales with how far advanced the pawn is (closer to promotion
        = much more dangerous = much bigger bonus).
        In endgames the bonus is doubled because passed pawns win games."""
        try:
            bonus = 0
            is_eg = self._is_endgame(board)
            enemy = not color
            forward = 1 if color == chess.WHITE else -1

            for sq in chess.SQUARES:
                piece = board.piece_at(sq)
                if not piece or piece.piece_type != chess.PAWN or piece.color != color:
                    continue

                rank = chess.square_rank(sq)
                file = chess.square_file(sq)

                # Check all squares in front of this pawn on same + adjacent files
                passed = True
                for ahead_rank in range(rank + forward, 8 if forward == 1 else -1, forward):
                    if not (0 <= ahead_rank <= 7):
                        break
                    for df in [-1, 0, 1]:
                        f = file + df
                        if not (0 <= f <= 7):
                            continue
                        blocker_sq = chess.square(f, ahead_rank)
                        blocker = board.piece_at(blocker_sq)
                        if blocker and blocker.piece_type == chess.PAWN and blocker.color == enemy:
                            passed = False
                            break
                    if not passed:
                        break

                if passed:
                    # Advancement rank (0 = starting rank, 6 = one step from promotion)
                    adv = rank if color == chess.WHITE else (7 - rank)
                    # Exponential bonus: 10, 20, 40, 80, 160, 320 per rank 1-6
                    pawn_bonus = 10 * (2 ** max(0, adv - 1))
                    if is_eg:
                        pawn_bonus *= 2   # passed pawns are decisive in endgames
                    bonus += pawn_bonus

            return bonus
        except Exception:
            return 0


    # ── Trapping / baiting helpers ─────────────────────────────────────────

    def _trap_score(self, board: chess.Board, move: chess.Move) -> int:
        """Called AFTER board.push(move) — evaluates poisoned-piece lures.
        Finds the most tempting greedy capture the opponent can make, simulates
        it, and if JARVIS is winning afterwards returns TRAP_SET_BONUS."""
        try:
            greedy_responses = [
                m for m in board.legal_moves if board.is_capture(m)
            ]
            if not greedy_responses:
                return 0

            greedy_responses.sort(
                key=lambda m: self.PIECE_VALUES.get(
                    board.piece_at(m.to_square).piece_type, 0
                ) if board.piece_at(m.to_square) else 0,
                reverse=True
            )

            best_trap_gain = 0
            for greedy in greedy_responses[:3]:
                victim = board.piece_at(greedy.to_square)
                if not victim:
                    continue
                apparent_gain = self.PIECE_VALUES.get(victim.piece_type, 0)
                if apparent_gain < 80:
                    continue
                board.push(greedy)
                try:
                    after_score = self._alpha_beta(
                        board, self.TRAP_EVAL_DEPTH, -999999, 999999,
                        allow_null=False
                    )
                    trap_gain = after_score - apparent_gain
                    if trap_gain > self.TRAP_THRESHOLD:
                        best_trap_gain = max(best_trap_gain, trap_gain)
                except Exception:
                    pass
                board.pop()

            return self.TRAP_SET_BONUS if best_trap_gain > self.TRAP_THRESHOLD else 0
        except Exception:
            return 0

    def _trapped_enemy_pieces_bonus(self, board: chess.Board, our_color: bool) -> int:
        """Reward positions where enemy pieces have severely restricted mobility —
        bishops behind pawn chains, knights on the rim with no safe squares.
        A fully trapped piece is worth half its material value as a bonus."""
        try:
            bonus = 0
            enemy = not our_color
            for sq in chess.SQUARES:
                piece = board.piece_at(sq)
                if not piece or piece.color != enemy:
                    continue
                if piece.piece_type in (chess.KING, chess.PAWN):
                    continue
                safe_moves = 0
                for m in board.legal_moves:
                    if m.from_square != sq:
                        continue
                    board.push(m)
                    recaptured = board.is_attacked_by(our_color, m.to_square)
                    board.pop()
                    if not recaptured:
                        safe_moves += 1
                if safe_moves == 0:
                    bonus += self.PIECE_VALUES.get(piece.piece_type, 0) // 2
                elif safe_moves <= 2:
                    bonus += self.PIECE_TRAP_PENALTY
            return bonus
        except Exception:
            return 0

    def _king_walk_danger(self, board: chess.Board, our_color: bool) -> int:
        """Reward positions where the enemy king has been lured into the open
        and has few safe flight squares — the king-walk trap.
        Focuses on king mobility rather than pawn shield (complements
        _exposed_king_attack_bonus)."""
        try:
            enemy = not our_color
            king_sq = board.king(enemy)
            if king_sq is None:
                return 0
            safe_flights = 0
            for m in board.legal_moves:
                if m.from_square != king_sq:
                    continue
                board.push(m)
                still_attacked = board.is_attacked_by(our_color, m.to_square)
                board.pop()
                if not still_attacked:
                    safe_flights += 1
            restriction = 8 - safe_flights
            return restriction * 18
        except Exception:
            return 0

    def _square_index(self, square: int, color: bool) -> int:
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if color == chess.WHITE:
            return (7 - rank) * 8 + file
        return rank * 8 + file

    def _is_endgame(self, board: chess.Board) -> bool:
        """True when total non-king material drops below threshold.
        Triggers correct king PST and endgame-specific bonuses earlier
        than the old queens-only check."""
        try:
            return self._total_material(board) <= self.ENDGAME_MAT_THRESHOLD
        except Exception:
            return False

    def _opening_thought(self, san: str, board: chess.Board) -> str:
        thoughts = [
            f"{san}. I recognize this position from a previous game.",
            f"{san}. I've seen this opening before. It worked well last time.",
            f"{san}. This is a known line in my opening book.",
            f"{san}. Playing from memory — this move feels familiar.",
        ]
        return random.choice(thoughts)

    def _generate_thought(self, san: str, score: float, board: chess.Board, move: chess.Move) -> str:
        """Generate commentary about why JARVIS chose this move."""
        thoughts = []

        # Context about the position
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            if victim:
                name = chess.piece_name(victim.piece_type).capitalize()
                thoughts.append(f"{san}. Taking the {name}. Free material.")
            else:
                thoughts.append(f"{san}. En passant — a sharp tactical shot.")
        elif board.gives_check(move):
            thoughts.append(f"{san}. Check! Forcing Stockfish to respond.")
        elif move.to_square in [chess.D4, chess.E4, chess.D5, chess.E5]:
            thoughts.append(f"{san}. Seizing the center. Classic and strong.")
        elif board.fullmove_number <= 5:
            # Piece-specific opening commentary for variety
            piece_map = {'N': 'knight', 'B': 'bishop', 'R': 'rook', 'Q': 'queen', 'K': 'king'}
            piece = piece_map.get(san[0], 'piece') if san else 'piece'
            opening_thoughts = [
                f"{san}. Bringing out my {piece} to an active square.",
                f"{san}. Developing my {piece} — piece activity is key.",
                f"{san}. Getting my {piece} into the game early.",
                f"{san}. Following opening principles with the {piece}.",
                f"{san}. A solid developing move for the {piece}.",
            ]
            thoughts.append(random.choice(opening_thoughts))
        else:
            thoughts.append(f"{san}. This improves my position.")

        # Evaluation-based commentary
        if score > 500:
            thoughts.append("I see a clear advantage forming.")
        elif score < -500:
            thoughts.append("Stockfish has pressure. I need to defend carefully.")

        # Combine into one flowing thought
        base = random.choice(thoughts)
        if score > 500 and random.random() < 0.3:
            base += " I'm feeling confident about this line."
        elif score < -300 and random.random() < 0.3:
            base += " This is a tough position, but I have a plan."

        return base

    def learn_from_game(self, move_history: list[str], result: str, jarvis_color: str):
        """Record game and update opening book / mistakes / depth."""
        self.games_played += 1

        # Log game
        log_file = self.data_dir / "chessmate_games.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pgn": " ".join(move_history), "moves": move_history, "result": result, "jarvis_color": jarvis_color}, ensure_ascii=False) + "\n")

        # Phase 1: Update opening book by replaying SAN moves
        if chess is not None and move_history:
            try:
                board = chess.Board()
                for i, san in enumerate(move_history):
                    is_jarvis_move = (i % 2 == 0 and jarvis_color == "white") or (i % 2 == 1 and jarvis_color == "black")
                    if is_jarvis_move:
                        fen_key = " ".join(board.fen().split(" ")[:2])
                        if fen_key not in self.openings:
                            self.openings[fen_key] = {}
                        if san not in self.openings[fen_key]:
                            self.openings[fen_key][san] = {"games": 0, "wins": 0}
                        self.openings[fen_key][san]["games"] += 1
                        if (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1"):
                            self.openings[fen_key][san]["wins"] += 1
                    board.push_san(san)
            except Exception:
                pass
            self._save_json("chessmate_openings.json", self.openings)

        # Phase 2: Adjust search depth based on recent performance
        self._adjust_depth(jarvis_color)

        # Phase 3: Detect blunders from this game
        self._detect_blunders(move_history, jarvis_color)

    def _jarvis_won(self, game_record: dict, jarvis_color: str) -> bool:
        result = game_record.get("result", "")
        return (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1")

    def _adjust_depth(self, jarvis_color: str):
        """Raise depth on win streak, lower on loss streak."""
        log_file = self.data_dir / "chessmate_games.jsonl"
        if not log_file.exists():
            return
        try:
            lines = log_file.read_text(encoding="utf-8").strip().split("\n")
            recent = [json.loads(line) for line in lines[-5:] if line.strip()]
            wins = sum(1 for g in recent if self._jarvis_won(g, g.get("jarvis_color", jarvis_color)))
            losses = sum(1 for g in recent if g.get("result") in ("1-0", "0-1") and not self._jarvis_won(g, g.get("jarvis_color", jarvis_color)))

            old_depth = self.search_depth
            if wins >= 3 and self.search_depth < 4:
                self.search_depth += 1
            elif losses >= 2 and self.search_depth > 2:
                self.search_depth -= 1

            if self.search_depth != old_depth:
                self.config["search_depth"] = self.search_depth
                self._save_json("chessmate_config.json", self.config)
        except Exception as e:
            print(f"  [ChessmateEngine] Depth adjustment error: {e}", flush=True)

    def _detect_blunders(self, move_history: list[str], jarvis_color: str):
        """Replay JARVIS's moves and record positions where a better move existed."""
        if chess is None or not move_history:
            return
        # Skip opening moves — shallow search misidentifies tactical shots as blunders
        OPENING_CUTOFF = 6
        BLUNDER_THRESHOLD = 250  # centipawns (higher = fewer false positives)
        ANALYSIS_DEPTH = 2
        try:
            board = chess.Board()
            for i, san in enumerate(move_history):
                is_jarvis_turn = (i % 2 == 0 and jarvis_color == "white") or (i % 2 == 1 and jarvis_color == "black")
                if is_jarvis_turn and i >= OPENING_CUTOFF:
                    # Find best move at shallow analysis depth
                    best_move = None
                    best_score = -999999
                    for move in board.legal_moves:
                        board.push(move)
                        score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999)
                        board.pop()
                        if score > best_score:
                            best_score = score
                            best_move = move

                    # Evaluate JARVIS's actual move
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
            print(f"  [ChessmateEngine] Blunder detection error: {e}", flush=True)

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        self.mistakes.append({
            "fen": " ".join(fen.split(" ")[:2]),
            "move_uci": move_uci,
            "better_move": better_move,
            "reason": reason,
        })
        self._save_json("chessmate_mistakes.json", self.mistakes)
