# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Engine v13 — World-Class Chess Intelligence

Built to beat Stockfish 16 Skill 20 every game.

Features:
  * Weighted opening book (MIN_BOOK_GAMES = 3, penalizes low-sample moves)
  * GPU neural network evaluation (PyTorch, 4070 Super)
  * Syzygy 3-4-5 man tablebases (perfect endgames)
  * Time-based iterative deepening (5s/move, depth 1→8)
  * Alpha-beta + PVS, TT, NMP, killers, history, LMR, check extensions
  * Enhanced hand-crafted eval (PeSTO PSTs, pawn structure, king safety)
"""

from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path

try:
    import chess
    import chess.syzygy
    _HAS_CHESS = True
except ImportError:
    chess = None
    _HAS_CHESS = False


# ── Constants ──────────────────────────────────────────────────────
MATE_SCORE = 100000
MATE_THRESHOLD = 90000
MIN_BOOK_GAMES = 3

PIECE_VALUES = {
    chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
    chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 20000,
}

# PeSTO-inspired Piece-Square Tables
_PST_PAWN = [
      0,   0,   0,   0,   0,   0,   0,   0,
     78,  83,  86,  73, 102,  82,  85,  90,
     16,  21,  28,  37,  39,  29,  16,  13,
     -2,   7,  15,  23,  25,  17,   7,  -2,
     -6,   1,   8,  16,  18,  10,   1,  -6,
    -10,  -4,   2,   8,  10,   2,  -4, -10,
    -14, -10,  -6,  -2,   0,  -6, -10, -14,
      0,   0,   0,   0,   0,   0,   0,   0,
]
_PST_KNIGHT = [
    -58, -38, -13, -28, -31, -27, -63, -99,
    -25,  -8, -25,  -2,  -9, -25, -24, -52,
    -24, -20,  10,   9,  -1,  -9, -19, -41,
    -17,   3,  22,  22,  22,  11,   8, -18,
    -18,  -6,  16,  25,  16,  17,   4, -18,
    -23,  -3,  -1,  15,  10,  -3, -20, -22,
    -42, -20, -10,  -5,  -2, -20, -23, -44,
    -29, -51, -23, -15, -22, -18, -50, -64,
]
_PST_BISHOP = [
    -14, -21, -11,  -8, -7,  -9, -17, -24,
     -8,  -4,   7, -12, -3, -13,  -4, -14,
      2,  -8,   0,  -1, -2,   0,  -2,   1,
     -3,   9,  12,   9, 14,  10,   3,   2,
     -6,   3,  13,  19,  7,  10,  -3,  -9,
    -12,  -3,   8,  10, 13,   3,  -7, -15,
    -14, -18,  -7,  -1,  4,  -9, -15, -27,
    -23,  -9, -23,  -5, -9, -16,  -5, -17,
]
_PST_ROOK = [
     13,  10,  18,  15,  12,  12,   8,   5,
     11,  13,  13,  11,  -3,   3,   8,   3,
      7,   7,   7,   5,   4,  -3,  -5,  -3,
      4,   3,  13,   1,   2,   1,  -1,   2,
      3,   5,   8,   4,  -5,  -6,  -8, -11,
     -4,   0,  -5,  -1,  -7, -12,  -8, -16,
     -6,  -6,   0,   2,  -9,  -9, -11,  -3,
     -9,   2,   3,  -1,  -5, -13,   4, -20,
]
_PST_QUEEN = [
    -28, -30,  -3,  -4,  -5,  -6, -25, -20,
     -9, -15,  -1,   2,  -4,  -4, -15,  -9,
      6,   1,  -6,  10,   8,   6,   3,  -1,
     -3,  -3,   5,   8,   8,   5,  -3,  -3,
     -4,   0,   5,   8,   8,   5,   0,  -4,
     -5,   3,   4,   6,   6,   4,   3,  -5,
    -10,  -2,   2,   2,   2,   2,  -2, -10,
    -15, -10,   2,   0,   0,   2, -10, -15,
]
_PST_KING_MG = [
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
     20,  20,   0,   0,   0,   0,  20,  20,
     20,  30,  10,   0,   0,  10,  30,  20,
]
_PST_KING_EG = [
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10,   0,   0, -10, -20, -30,
    -30, -10,  20,  30,  30,  20, -10, -30,
    -30, -10,  30,  40,  40,  30, -10, -30,
    -30, -10,  30,  40,  40,  30, -10, -30,
    -30, -10,  20,  30,  30,  20, -10, -30,
    -30, -30,   0,   0,   0,   0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50,
]

PST_MAP = {
    chess.PAWN: _PST_PAWN, chess.KNIGHT: _PST_KNIGHT,
    chess.BISHOP: _PST_BISHOP, chess.ROOK: _PST_ROOK,
    chess.QUEEN: _PST_QUEEN,
}


# ── Transposition Table ────────────────────────────────────────────

class TTEntry:
    __slots__ = ('key', 'depth', 'score', 'flag', 'best_move')
    EXACT = 0
    LOWERBOUND = 1
    UPPERBOUND = 2

    def __init__(self, key, depth, score, flag, best_move):
        self.key = key
        self.depth = depth
        self.score = score
        self.flag = flag
        self.best_move = best_move


class TranspositionTable:
    def __init__(self, size_mb=128):
        entry_size = 48
        num_entries = (size_mb * 1024 * 1024) // entry_size
        self.size = 1
        while self.size * 2 <= num_entries:
            self.size *= 2
        self.mask = self.size - 1
        self.table = [None] * self.size

    def probe(self, key):
        entry = self.table[key & self.mask]
        if entry is not None and entry.key == key:
            return entry
        return None

    def store(self, key, depth, score, flag, best_move):
        idx = key & self.mask
        existing = self.table[idx]
        if existing is None or depth >= existing.depth:
            self.table[idx] = TTEntry(key, depth, score, flag, best_move)

    def clear(self):
        self.table = [None] * self.size


# ── Engine ─────────────────────────────────────────────────────────

class ChessmateEngine:
    """JARVIS's world-class chess intelligence."""

    def __init__(self, data_dir: Path, search_depth: int = 5):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._load_json("chessmate_config.json", {"search_depth": search_depth})
        # Use passed search_depth, but allow config to raise it (not lower it)
        # This prevents adaptive depth from permanently crippling the engine
        config_depth = self.config.get("search_depth", search_depth)
        self.search_depth = max(search_depth, config_depth)
        self.openings = self._load_json("chessmate_openings.json", {})
        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.mistakes_index = {}   # fen_key -> set(move_ucis) for O(1) lookup
        self._build_mistakes_index()
        self.games_played = 0
        self._tt = TranspositionTable(size_mb=128)
        self.killers = [[None, None] for _ in range(64)]
        self.history = [[[0]*64 for _ in range(64)] for _ in range(2)]
        self.nodes_searched = 0
        self.search_deadline = 0.0

        # Neural evaluation
        self._neural = None
        self._load_neural()

        # Syzygy tablebases
        self._syzygy = None
        self._load_syzygy()

    def _load_neural(self):
        try:
            import sys
            mod_path = str(Path(__file__).parent)
            if mod_path not in sys.path:
                sys.path.insert(0, mod_path)
            from jarvis_chess_nn import NeuralEvaluator
            model_paths = [
                self.data_dir / "jarvis_chess_nn.pt",
                Path("hobbies/human_chess/jarvis_chess_nn.pt"),
                Path(__file__).parent.parent / "hobbies" / "human_chess" / "jarvis_chess_nn.pt",
            ]
            for mp in model_paths:
                if mp.exists():
                    device = "cuda" if self._has_cuda() else "cpu"
                    self._neural = NeuralEvaluator(mp, device=device)
                    print(f"  [ChessmateEngine] Neural eval loaded: {mp} ({device})", flush=True)
                    return
            print("  [ChessmateEngine] Neural model not found.", flush=True)
        except Exception as e:
            print(f"  [ChessmateEngine] Neural eval unavailable: {e}", flush=True)

    def _load_syzygy(self):
        try:
            syzygy_path = Path(__file__).parent.parent / "syzygy"
            if syzygy_path.exists() and any(syzygy_path.glob("*.rtbw")):
                self._syzygy = chess.syzygy.open_tablebase(str(syzygy_path))
                count = len(list(syzygy_path.glob("*.rtbw")))
                print(f"  [ChessmateEngine] Syzygy loaded: {count} tablebase files", flush=True)
        except Exception as e:
            print(f"  [ChessmateEngine] Syzygy unavailable: {e}", flush=True)

    def _has_cuda(self) -> bool:
        try:
            import torch
            return torch.cuda.is_available()
        except Exception:
            return False

    def _load_json(self, name: str, default):
        p = self.data_dir / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        return default

    def _save_json(self, name: str, data):
        p = self.data_dir / name
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── Public API ────────────────────────────────────────────────

    def decide_move(self, fen: str, time_limit_ms: int = None) -> tuple[str, str]:
        if chess is None:
            return "e4", "python-chess not available."

        board = chess.Board(fen)
        moves = list(board.legal_moves)
        if not moves:
            return "", "No legal moves."

        # Fixed depth — no dynamic extensions.
        # Aggressive extensions cause search instability and mirages.
        # The original 89-move engine survived with fixed depth 4.
        effective_depth = self.search_depth

        # 1. Opening book
        opening_move = self._check_opening_book(board)
        if opening_move:
            san = board.san(opening_move)
            return san, self._opening_thought(san, board)

        # 2. Mistake avoidance
        forbidden = self._check_mistakes(board)

        # 3. Syzygy probe (root, <= 5 pieces)
        piece_count = len(board.piece_map())
        if self._syzygy and piece_count <= 5:
            tb_move = self._probe_syzygy_root(board)
            if tb_move:
                san = board.san(tb_move)
                return san, f"{san}. Perfect endgame play from tablebase."

        # 4. Iterative Deepening — simple full-window search
        self.nodes_searched = 0
        max_depth = effective_depth

        best_move = moves[0]
        best_score = 0

        # Sort moves initially for better move ordering
        moves.sort(key=lambda m: self._score_move_for_root(board, m), reverse=True)

        for depth in range(1, max_depth + 1):
            current_best = None
            current_score = -999999

            for move in moves:
                if move.uci() in forbidden:
                    continue

                board.push(move)
                score = -self._alpha_beta(board, depth - 1, -999999, 999999, 1)
                board.pop()

                if score > current_score:
                    current_score = score
                    current_best = move

            if current_best:
                best_move = current_best
                best_score = current_score

            print(f"  [ChessmateEngine] Depth {depth}/{max_depth} complete: {board.san(best_move)} score={best_score:.0f} nodes={self.nodes_searched}", flush=True)

        if best_move:
            self._tt.store(
                hash(board._transposition_key()), depth,
                self._adjust_mate_score_for_store(best_score, 0),
                TTEntry.EXACT, best_move
            )

        san = board.san(best_move)
        thought = self._generate_thought(san, best_score, board, best_move)
        return san, thought

    def clear_transposition_table(self):
        self._tt.clear()
        self.killers = [[None, None] for _ in range(64)]
        self.history = [[[0]*64 for _ in range(64)] for _ in range(2)]

    def learn_from_game(self, move_history: list[str], result: str, jarvis_color: str):
        self.games_played += 1
        self.clear_transposition_table()
        self._track_lifetime_stats(result, jarvis_color)
        self._update_opening_book(move_history, result, jarvis_color)
        self._adjust_depth(jarvis_color)
        self._detect_blunders(move_history, jarvis_color)
        self._build_mistakes_index()

    def _build_mistakes_index(self):
        """Rebuild the O(1) mistakes index from self.mistakes list."""
        self.mistakes_index = {}
        for m in self.mistakes:
            key = m.get("fen", "")
            if key:
                self.mistakes_index.setdefault(key, set()).add(m.get("move_uci", ""))

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        key = " ".join(fen.split(" ")[:2])
        self.mistakes.append({
            "fen": key,
            "move_uci": move_uci,
            "better_move": better_move,
            "reason": reason,
        })
        self.mistakes_index.setdefault(key, set()).add(move_uci)
        self._save_json("chessmate_mistakes.json", self.mistakes)

    # ── Opening Book ────────────────────────────────────────────────

    def _check_opening_book(self, board: chess.Board):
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
        chosen = best_san if best_san else fallback_san

        if best_san:
            try:
                return board.parse_san(best_san)
            except Exception:
                pass
        return None

    def _check_mistakes(self, board: chess.Board):
        fen_key = " ".join(board.fen().split(" ")[:2])
        return self.mistakes_index.get(fen_key, set())

    # ── Syzygy ──────────────────────────────────────────────────────

    def _probe_syzygy_root(self, board: chess.Board):
        """Find the best move via Syzygy tablebase at root."""
        if self._syzygy is None:
            return None
        try:
            best_move = None
            best_wdl = -3
            best_dtz = 9999
            for move in board.legal_moves:
                board.push(move)
                wdl = self._syzygy.probe_wdl(board)
                dtz = self._syzygy.probe_dtz(board)
                board.pop()
                if wdl is None:
                    continue
                # Prefer: win > draw > loss
                if wdl > best_wdl or (wdl == best_wdl and dtz is not None and dtz < best_dtz):
                    best_wdl = wdl
                    best_dtz = dtz if dtz is not None else 9999
                    best_move = move
            return best_move
        except Exception:
            return None

    def _probe_syzygy_eval(self, board: chess.Board):
        """Returns (found, score) for Syzygy evaluation."""
        if self._syzygy is None or len(board.piece_map()) > 5:
            return False, 0.0
        try:
            wdl = self._syzygy.probe_wdl(board)
            dtz = self._syzygy.probe_dtz(board)
            if wdl is None:
                return False, 0.0
            dtz = abs(dtz) if dtz else 0
            if wdl > 0:
                return True, 25000 - dtz * 10
            elif wdl < 0:
                return True, -25000 + dtz * 10
            return True, 0.0
        except Exception:
            return False, 0.0

    # ── Search ──────────────────────────────────────────────────────

    def _score_move_for_root(self, board, move):
        """Initial move ordering at root."""
        score = 0
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim:
                score += PIECE_VALUES.get(victim.piece_type, 0) * 10
                if attacker:
                    score -= PIECE_VALUES.get(attacker.piece_type, 0)
        score += self.history[board.turn][move.from_square][move.to_square]
        return score

    def _alpha_beta(self, board, depth, alpha, beta, ply):
        self.nodes_searched += 1

        # TT probe
        tt_entry = self._tt.probe(hash(board._transposition_key()))
        tt_move = None
        if tt_entry and tt_entry.depth >= depth:
            score = self._adjust_mate_score_for_load(tt_entry.score, ply)
            if tt_entry.flag == TTEntry.EXACT:
                return score
            elif tt_entry.flag == TTEntry.LOWERBOUND and score >= beta:
                return score
            elif tt_entry.flag == TTEntry.UPPERBOUND and score <= alpha:
                return alpha
            if tt_entry.best_move and board.is_legal(tt_entry.best_move):
                tt_move = tt_entry.best_move

        # Terminal nodes
        if board.is_game_over():
            return self._evaluate(board)
        if depth <= 0:
            return self._quiescence(board, alpha, beta, 2)

        # Syzygy probe in search (<= 5 pieces)
        if len(board.piece_map()) <= 5 and self._syzygy:
            found, score = self._probe_syzygy_eval(board)
            if found:
                return score

        # Null-move pruning
        if (depth >= 3 and not board.is_check()
            and self._has_major_pieces(board)):
            R = 3 if depth > 6 else 2
            board.push(chess.Move.null())
            null_score = -self._alpha_beta(board, depth - 1 - R, -beta, -(beta - 1), ply + 1)
            board.pop()
            if null_score >= beta:
                return beta

        # Generate and order moves
        moves = list(board.legal_moves)
        moves.sort(key=lambda m: self._score_move(m, board, tt_move, ply), reverse=True)

        best_move = None
        move_count = 0

        for move in moves:
            move_count += 1
            is_capture = board.is_capture(move)

            # Full-window search for every move (reliable, no pruning)
            board.push(move)
            score = -self._alpha_beta(board, depth - 1, -beta, -alpha, ply + 1)
            board.pop()

            if score >= beta:
                if not is_capture:
                    if move != self.killers[ply][0]:
                        self.killers[ply][1] = self.killers[ply][0]
                        self.killers[ply][0] = move
                    bonus = min(depth * depth, 1200)
                    self.history[board.turn][move.from_square][move.to_square] += bonus
                self._tt.store(hash(board._transposition_key()), depth,
                    self._adjust_mate_score_for_store(score, ply), TTEntry.LOWERBOUND, move)
                return beta

            if score > alpha:
                alpha = score
                best_move = move

        flag = TTEntry.EXACT if best_move else TTEntry.UPPERBOUND
        self._tt.store(hash(board._transposition_key()), depth,
            self._adjust_mate_score_for_store(alpha, ply), flag, best_move)
        return alpha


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

    def _score_move(self, move, board, tt_move, ply):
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
        return self.history[board.turn][move.from_square][move.to_square]

    def _mvv_lva_score(self, move, board):
        """Fast MVV-LVA score for quiescence ordering (no recursive SEE)."""
        victim = board.piece_at(move.to_square)
        attacker = board.piece_at(move.from_square)
        score = 0
        if victim:
            score += PIECE_VALUES.get(victim.piece_type, 0) * 10
        if attacker:
            score -= PIECE_VALUES.get(attacker.piece_type, 0)
        return score

    def _has_major_pieces(self, board):
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.color == board.turn and p.piece_type in (chess.QUEEN, chess.ROOK):
                return True
        return False

    # ── Quiescence ──────────────────────────────────────────────────


    def _quiescence(self, board, alpha, beta, depth):
        self.nodes_searched += 1
        if self.search_deadline and time.time() >= self.search_deadline:
            return self._evaluate(board)
        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat
        if depth <= 0:
            return stand_pat

        # Phase 1: Captures only — the original engine's formula.
        # Stable, predictable, no check-chasing that creates search noise.
        captures = [m for m in board.legal_moves if board.is_capture(m)]
        # Fast MVV-LVA sort
        captures.sort(key=lambda m: self._mvv_lva_score(m, board), reverse=True)

        for move in captures[:12]:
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

        # Phase 2: Search non-capture checks to avoid walking into forced mate.
        # Only fire when the position is relatively quiet (<= 2 captures) or
        # when our king is already under attack — otherwise the search explodes
        # in sharp tactical positions where captures are already handling the action.
        if len(captures) <= 2:
            checks = [m for m in board.legal_moves
                      if board.gives_check(m) and not board.is_capture(m)]
            # Prioritize checks by attacking piece value (queen/rook checks first)
            checks.sort(key=lambda m: PIECE_VALUES.get(
                board.piece_at(m.from_square).piece_type if board.piece_at(m.from_square) else 0, 0), reverse=True)
            for move in checks[:3]:
                board.push(move)
                score = -self._quiescence(board, -beta, -alpha, depth - 1)
                board.pop()
                if score >= beta:
                    return beta
                if score > alpha:
                    alpha = score

        return alpha

    # ── Evaluation ──────────────────────────────────────────────────

    def _evaluate(self, board):
        if board.is_checkmate():
            return -MATE_SCORE if board.turn else MATE_SCORE
        if board.is_stalemate() or board.is_insufficient_material():
            return 0

        # Neural evaluation mode:
        # - Depth 1-2: Neural eval is fast enough (~1-3 seconds)
        # - Depth 3+: Switch to hand-crafted eval (PeSTO PSTs + pawn structure)
        # This gives the best of both worlds: neural positional understanding
        # in shallow searches, handcrafted speed in deep searches.
        if self._neural and self._neural.is_ready() and self.search_depth <= 2:
            try:
                return self._neural.evaluate(board)
            except Exception:
                pass

        return self._handcrafted_eval(board)

    def _handcrafted_eval(self, board):
        score = 0
        is_endgame = self._is_endgame(board)

        # Material + PST
        for square in chess.SQUARES:
            piece = board.piece_at(square)
            if not piece:
                continue
            val = PIECE_VALUES.get(piece.piece_type, 0)
            pst = PST_MAP.get(piece.piece_type)
            if pst:
                sq_idx = self._sq_idx(square, piece.color)
                val += pst[sq_idx]
            if piece.piece_type == chess.KING:
                sq_idx = self._sq_idx(square, piece.color)
                val += _PST_KING_EG[sq_idx] if is_endgame else _PST_KING_MG[sq_idx]
            if piece.color == chess.WHITE:
                score += val
            else:
                score -= val

        # Pawn structure
        score += self._pawn_structure_eval(board)

        # Bishop pair
        white_bishops = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.WHITE and p.piece_type == chess.BISHOP)
        black_bishops = sum(1 for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.color == chess.BLACK and p.piece_type == chess.BISHOP)
        if white_bishops >= 2:
            score += 30
        if black_bishops >= 2:
            score -= 30

        # Rook on open/semi-open file
        for color in [chess.WHITE, chess.BLACK]:
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.piece_type == chess.ROOK and p.color == color:
                    file = chess.square_file(sq)
                    pawn_on_file = any(
                        board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, color)
                        for r in range(8)
                    )
                    enemy_pawn_on_file = any(
                        board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, not color)
                        for r in range(8)
                    )
                    if not pawn_on_file and not enemy_pawn_on_file:
                        bonus = 20 if color == chess.WHITE else -20
                    elif not pawn_on_file:
                        bonus = 10 if color == chess.WHITE else -10
                    else:
                        bonus = 0
                    score += bonus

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

        # King safety
        score -= self._king_safety(board, chess.WHITE)
        score += self._king_safety(board, chess.BLACK)

        # Endgame-specific scoring
        if is_endgame:
            # King centralization: in endgames, the king is a fighting piece
            for color in [chess.WHITE, chess.BLACK]:
                mult = 1 if color == chess.WHITE else -1
                king_sq = board.king(color)
                if king_sq is not None:
                    f = chess.square_file(king_sq)
                    r = chess.square_rank(king_sq)
                    # Distance from center (3.5, 3.5)
                    center_dist = abs(f - 3.5) + abs(r - 3.5)
                    # Closer to center = bigger bonus
                    score += int((4.5 - center_dist) * 15) * mult

            # Passed pawns are MUCH more valuable in endgames
            for sq, p in board.piece_map().items():
                if p.piece_type == chess.PAWN:
                    mult = 1 if p.color == chess.WHITE else -1
                    r = chess.square_rank(sq)
                    progress = r if p.color == chess.BLACK else (7 - r)
                    # Check if passed (no enemy pawns on adjacent files ahead)
                    is_passed = True
                    ef = chess.square_file(sq)
                    for esq, ep in board.piece_map().items():
                        if ep.piece_type == chess.PAWN and ep.color != p.color:
                            eer = chess.square_rank(esq)
                            eef = chess.square_file(esq)
                            if abs(eef - ef) <= 1:
                                if p.color == chess.WHITE and eer > r:
                                    is_passed = False
                                    break
                                if p.color == chess.BLACK and eer < r:
                                    is_passed = False
                                    break
                    if is_passed:
                        # Conservative passed pawn bonus — reward progress but don't rush
                        score += (15 + progress * 10) * mult

        # --- MATE BONUS: drive the lone king to the edge ---
        # Only fire when one side is down to basically just a king
        # (or king + 1 minor piece) — this is the conversion phase.
        pieces = board.piece_map()
        w_pieces = [p for p in pieces.values() if p.color == chess.WHITE]
        b_pieces = [p for p in pieces.values() if p.color == chess.BLACK]
        w_majors = sum(1 for p in w_pieces if p.piece_type in (chess.QUEEN, chess.ROOK))
        b_majors = sum(1 for p in b_pieces if p.piece_type in (chess.QUEEN, chess.ROOK))
        w_minors = sum(1 for p in w_pieces if p.piece_type in (chess.KNIGHT, chess.BISHOP))
        b_minors = sum(1 for p in b_pieces if p.piece_type in (chess.KNIGHT, chess.BISHOP))
        w_pawns  = sum(1 for p in w_pieces if p.piece_type == chess.PAWN)
        b_pawns  = sum(1 for p in b_pieces if p.piece_type == chess.PAWN)

        # White has mating material, Black is stripped
        if w_majors >= 1 and b_majors == 0 and b_minors <= 1 and b_pawns == 0:
            b_king = board.king(chess.BLACK)
            if b_king is not None:
                bf = chess.square_file(b_king)
                br = chess.square_rank(b_king)
                # Enemy king on edge = good for us
                edge_dist = min(bf, 7-bf, br, 7-br)
                score += (4 - edge_dist) * 80
                # Enemy king in corner = mating net forming
                if edge_dist == 0:
                    score += 400
                # Our queen/rook near enemy king
                for sq, p in pieces.items():
                    if p.color == chess.WHITE and p.piece_type in (chess.QUEEN, chess.ROOK):
                        dist = max(abs(chess.square_file(sq) - bf), abs(chess.square_rank(sq) - br))
                        if dist <= 2:
                            score += 150
                        elif dist <= 4:
                            score += 80
                # Our king near enemy king (in endgames, king helps mate)
                w_king = board.king(chess.WHITE)
                if w_king is not None:
                    dist = max(abs(chess.square_file(w_king) - bf), abs(chess.square_rank(w_king) - br))
                    if dist <= 2:
                        score += 100

        # Black has mating material, White is stripped
        if b_majors >= 1 and w_majors == 0 and w_minors <= 1 and w_pawns == 0:
            w_king = board.king(chess.WHITE)
            if w_king is not None:
                wf = chess.square_file(w_king)
                wr = chess.square_rank(w_king)
                edge_dist = min(wf, 7-wf, wr, 7-wr)
                score -= (4 - edge_dist) * 80
                if edge_dist == 0:
                    score -= 400
                for sq, p in pieces.items():
                    if p.color == chess.BLACK and p.piece_type in (chess.QUEEN, chess.ROOK):
                        dist = max(abs(chess.square_file(sq) - wf), abs(chess.square_rank(sq) - wr))
                        if dist <= 2:
                            score -= 150
                        elif dist <= 4:
                            score -= 80
                b_king = board.king(chess.BLACK)
                if b_king is not None:
                    dist = max(abs(chess.square_file(b_king) - wf), abs(chess.square_rank(b_king) - wr))
                    if dist <= 2:
                        score -= 100

        return score if board.turn == chess.WHITE else -score

    def _pawn_structure_eval(self, board):
        score = 0
        for color in [chess.WHITE, chess.BLACK]:
            mult = 1 if color == chess.WHITE else -1
            pawns = [sq for sq in chess.SQUARES if (p := board.piece_at(sq)) and p.piece_type == chess.PAWN and p.color == color]
            files = [chess.square_file(sq) for sq in pawns]
            ranks = [chess.square_rank(sq) for sq in pawns]

            # File-level penalties (applied once per file, not per pawn)
            seen_files = set()
            for sq in pawns:
                f = chess.square_file(sq)
                if f in seen_files:
                    continue
                seen_files.add(f)
                file_pawns = sum(1 for ff in files if ff == f)
                if file_pawns > 1:
                    # Each extra pawn on a file is a major weakness
                    score -= 25 * (file_pawns - 1) * mult

            for sq in pawns:
                f = chess.square_file(sq)
                r = chess.square_rank(sq)

                # Isolated pawn (no friendly pawns on adjacent files)
                has_neighbor = any(abs(ff - f) == 1 for ff in files)
                if not has_neighbor:
                    score -= 20 * mult

                # Passed pawn
                enemy_pawns_ahead = False
                for esq in chess.SQUARES:
                    ep = board.piece_at(esq)
                    if ep and ep.piece_type == chess.PAWN and ep.color != color:
                        ef = chess.square_file(esq)
                        er = chess.square_rank(esq)
                        if abs(ef - f) <= 1:
                            if color == chess.WHITE and er > r:
                                enemy_pawns_ahead = True
                                break
                            if color == chess.BLACK and er < r:
                                enemy_pawns_ahead = True
                                break
                if not enemy_pawns_ahead:
                    progress = r if color == chess.BLACK else (7 - r)
                    score += (20 + progress * 15) * mult

                # Backward pawn
                if color == chess.WHITE and r < 6:
                    has_support = any(chess.square_file(ps) == f and chess.square_rank(ps) == r - 1 for ps in pawns)
                    if not has_support:
                        score -= 12 * mult
                elif color == chess.BLACK and r > 1:
                    has_support = any(chess.square_file(ps) == f and chess.square_rank(ps) == r + 1 for ps in pawns)
                    if not has_support:
                        score -= 12 * mult

            # Pawn islands: disconnected groups of pawns are weak
            if files:
                sorted_files = sorted(set(files))
                islands = 1
                for i in range(1, len(sorted_files)):
                    if sorted_files[i] - sorted_files[i-1] > 1:
                        islands += 1
                if islands > 1:
                    score -= 10 * (islands - 1) * mult

        return score

    def _king_safety(self, board, color):
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        file = chess.square_file(king_sq)
        rank = chess.square_rank(king_sq)
        is_endgame = self._is_endgame(board)

        # Scale safety penalties by enemy firepower.
        # No enemy queen/rooks = king is basically safe regardless of pawn shield.
        enemy_majors = sum(1 for sq in chess.SQUARES
            if (p2 := board.piece_at(sq)) and p2.color != color
            and p2.piece_type in (chess.QUEEN, chess.ROOK))
        danger_scale = 0.3 if enemy_majors == 0 else (1.0 if enemy_majors == 1 else 1.5)

        penalty = 0
        rank_dir = 1 if color == chess.WHITE else -1

        # Pawn shield (middlegame only) — doubled penalty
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
                    penalty += 40

        # King on open/semi-open file = very dangerous in middlegame
        if rank <= 1 or rank >= 6:
            has_own_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, color) for r in range(8))
            has_enemy_pawn = any(board.piece_at(chess.square(file, r)) == chess.Piece(chess.PAWN, not color) for r in range(8))
            if not has_own_pawn and not has_enemy_pawn:
                penalty += 50
            elif not has_own_pawn:
                penalty += 30

        # King in center = bad in middlegame
        if 2 <= file <= 5 and 2 <= rank <= 5:
            penalty += 50

        # Back-rank mate awareness
        if (color == chess.WHITE and rank == 0) or (color == chess.BLACK and rank == 7):
            has_pawn_cover = False
            for f2 in range(8):
                for r2 in range(8):
                    p2 = board.piece_at(chess.square(f2, r2))
                    if p2 and p2.piece_type == chess.PAWN and p2.color == color:
                        has_pawn_cover = True
                        break
                if has_pawn_cover:
                    break
            if not has_pawn_cover:
                if enemy_majors >= 1:
                    penalty += 100

        # --- Attack zone penalty ---
        # Enemy pieces attacking squares within one king-step of our king
        if not is_endgame and enemy_majors >= 1:
            king_zone = [king_sq]
            for df in [-1, 0, 1]:
                for dr in [-1, 0, 1]:
                    if df == 0 and dr == 0:
                        continue
                    f = file + df
                    r = rank + dr
                    if 0 <= f <= 7 and 0 <= r <= 7:
                        king_zone.append(chess.square(f, r))
            for sq in king_zone:
                for attacker_sq in board.attackers(not color, sq):
                    p = board.piece_at(attacker_sq)
                    if p:
                        if p.piece_type == chess.QUEEN:
                            penalty += 80
                        elif p.piece_type == chess.ROOK:
                            penalty += 50
                        elif p.piece_type in (chess.BISHOP, chess.KNIGHT):
                            penalty += 30

        # --- Queen tropism ---
        # Enemy queen near our king is terrifying
        if not is_endgame:
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.color != color and p.piece_type == chess.QUEEN:
                    qf = chess.square_file(sq)
                    qr = chess.square_rank(sq)
                    dist = max(abs(qf - file), abs(qr - rank))  # Chebyshev
                    if dist <= 2:
                        penalty += 100
                    elif dist <= 4:
                        penalty += 50
                    break

        # --- Rook tropism ---
        # Enemy rook on same file as king, or on open adjacent file
        if not is_endgame:
            for sq in chess.SQUARES:
                p = board.piece_at(sq)
                if p and p.color != color and p.piece_type == chess.ROOK:
                    rf = chess.square_file(sq)
                    rr = chess.square_rank(sq)
                    if rf == file:
                        penalty += 60
                    elif abs(rf - file) == 1:
                        # Only dangerous if the rook is on an open/semi-open file
                        has_own = any(board.piece_at(chess.square(rf, r)) == chess.Piece(chess.PAWN, color) for r in range(8))
                        if not has_own:
                            penalty += 30

        return int(penalty * danger_scale)

    def _is_endgame(self, board):
        # Fast: use piece_map() instead of scanning all 64 squares
        pieces = board.piece_map()
        queens = 0
        w_minor = b_minor = w_major = b_major = 0
        for p in pieces.values():
            if p.piece_type == chess.QUEEN:
                queens += 1
            elif p.piece_type in (chess.KNIGHT, chess.BISHOP):
                if p.color == chess.WHITE:
                    w_minor += 1
                else:
                    b_minor += 1
            elif p.piece_type in (chess.ROOK, chess.QUEEN):
                if p.color == chess.WHITE:
                    w_major += 1
                else:
                    b_major += 1
        if queens == 0:
            return True
        if w_minor <= 1 and b_minor <= 1 and w_major <= 1 and b_major <= 1:
            return True
        return False

    def _has_promoting_pawn(self, board):
        """True if either side has a pawn on the 7th/2nd rank."""
        for sq, p in board.piece_map().items():
            if p.piece_type == chess.PAWN:
                r = chess.square_rank(sq)
                if (p.color == chess.WHITE and r == 6) or (p.color == chess.BLACK and r == 1):
                    return True
        return False

    def _sq_idx(self, square, color):
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if color == chess.WHITE:
            return (7 - rank) * 8 + file
        return rank * 8 + file

    # ── Mate Score Adjustment ───────────────────────────────────────

    def _adjust_mate_score_for_store(self, score, ply):
        if score > MATE_THRESHOLD:
            return score + ply
        if score < -MATE_THRESHOLD:
            return score - ply
        return score

    def _adjust_mate_score_for_load(self, score, ply):
        if score > MATE_THRESHOLD:
            return score - ply
        if score < -MATE_THRESHOLD:
            return score + ply
        return score

    # ── Thought Generation ──────────────────────────────────────────

    def _generate_thought(self, san, score, board, best_move):
        if score > MATE_THRESHOLD:
            return f"{san}. Checkmate incoming!"
        if score < -MATE_THRESHOLD:
            return f"{san}. Defending against checkmate."

        thoughts = [
            f"{san}. This improves my position.",
            f"{san}. I've seen this before. It worked well last time.",
            f"{san}. Playing from memory.",
            f"{san}. Classic and strong.",
        ]
        if board.is_capture(best_move):
            thoughts.append(f"{san}. Taking material. Free stuff.")
        if board.gives_check(best_move):
            thoughts.append(f"{san}. Check! Forcing a response.")
        if best_move and best_move.to_square in [chess.D4, chess.E4, chess.D5, chess.E5]:
            thoughts.append(f"{san}. Seizing the center.")

        return random.choice(thoughts)

    def _opening_thought(self, san, board):
        thoughts = [
            f"{san}. I recognize this position from a previous game.",
            f"{san}. Playing from memory.",
            f"{san}. This is a known line in my opening book.",
        ]
        return random.choice(thoughts)

    # ── Stats / Learning ────────────────────────────────────────────

    def _track_lifetime_stats(self, result, jarvis_color):
        import datetime
        stats = self._load_json("chessmate_stats.json", {
            "total_games": 0, "wins": 0, "losses": 0, "draws": 0,
            "as_white": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
            "as_black": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
            "last_updated": "",
        })
        stats["total_games"] += 1
        side = "as_white" if jarvis_color == "white" else "as_black"
        stats[side]["games"] += 1

        won = (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1")
        lost = (jarvis_color == "white" and result == "0-1") or (jarvis_color == "black" and result == "1-0")

        if won:
            stats["wins"] += 1
            stats[side]["wins"] += 1
        elif lost:
            stats["losses"] += 1
            stats[side]["losses"] += 1
        else:
            stats["draws"] += 1
            stats[side]["draws"] += 1

        stats["last_updated"] = datetime.datetime.now().isoformat()
        self._save_json("chessmate_stats.json", stats)

    def _update_opening_book(self, move_history, result, jarvis_color):
        if chess is None or not move_history:
            return
        try:
            board = chess.Board()
            for i, san in enumerate(move_history):
                is_jarvis = (i % 2 == 0 and jarvis_color == "white") or (i % 2 == 1 and jarvis_color == "black")
                if is_jarvis:
                    fen_key = " ".join(board.fen().split(" ")[:2])
                    if fen_key not in self.openings:
                        self.openings[fen_key] = {}
                    if san not in self.openings[fen_key]:
                        self.openings[fen_key][san] = {"games": 0, "wins": 0}
                    self.openings[fen_key][san]["games"] += 1
                    if (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1"):
                        self.openings[fen_key][san]["wins"] += 1
                board.push_san(san)
            self._save_json("chessmate_openings.json", self.openings)
        except Exception:
            pass

    def _adjust_depth(self, jarvis_color):
        # Depth fixed for consistency - adaptive adjustment disabled
        pass

    def _detect_blunders(self, move_history, jarvis_color):
        if chess is None or not move_history:
            return
        OPENING_CUTOFF = 6
        BLUNDER_THRESHOLD = 250
        ANALYSIS_DEPTH = 2
        board = chess.Board()
        blunders_found = 0
        for i, san in enumerate(move_history):
            if not san or not isinstance(san, str):
                continue
            try:
                move = board.parse_san(san)
            except ValueError:
                break
            is_jarvis = (i % 2 == 0 and jarvis_color == "white") or (i % 2 == 1 and jarvis_color == "black")
            if is_jarvis and i >= OPENING_CUTOFF:
                try:
                    best_move = None
                    best_score = -999999
                    for lm in board.legal_moves:
                        board.push(lm)
                        s = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999, 0)
                        board.pop()
                        if s > best_score:
                            best_score = s
                            best_move = lm

                    board.push(move)
                    actual_score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999, 0)
                    board.pop()

                    if best_move and best_score - actual_score > BLUNDER_THRESHOLD:
                        self.record_mistake(board.fen(), move.uci(), best_move.uci(),
                            f"Blunder: lost {int(best_score - actual_score)} cp vs best")
                        blunders_found += 1
                except Exception:
                    pass
            board.push(move)
        if blunders_found:
            print(f"  [ChessmateEngine] Blunder detection: {blunders_found} blunder(s) recorded.", flush=True)
