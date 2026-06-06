# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Engine v2 -- World-class chess engine.

Features:
  * Time-based iterative deepening with aspiration windows
  * Syzygy 3-4-5 man tablebase integration for perfect endgames
  * Neural evaluation (GPU) with enhanced handcrafted fallback
  * Fixed opening book selection (minimum games + weighted score)
  * Improved search: PVS, LMR, NMP, killers, history, check extensions
  * Better SEE for capture ordering and quiescence pruning
  * Enhanced evaluation: pawn structure, bishop pair, rook files,
    knight outposts, king safety, mobility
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

# Neural eval import
try:
    from jarvis_chess_nn import NeuralEvaluator
    _HAS_NEURAL = True
except ImportError:
    _HAS_NEURAL = False

# -- Constants --------------------------------------------------------
MATE_SCORE = 100000
MATE_THRESHOLD = 90000
MIN_BOOK_GAMES = 200
TB_WIN_SCORE = 25000

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 20000,
}

# Improved Piece-Square Tables (PeSTO-inspired, tuned)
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
     -9, -18,  12,   0,  -6,  -4, -14,  -9,
      4,  -2,   2,  -6,   0,   2,  -2,  -4,
     -8,  -8,  -6,   0,  -4,   2,  -6,  -2,
     -2,  -6,   0,   2,  -2,  -2,  -6,  -2,
     -4,   2,   4,   0,  -4,  -6,   2,  -2,
     -2,   2,   6,   4,   0,   2,   4,  -2,
     -9,  -4,   2,   2,   0,  -4,  -4,  -9,
]

_PST_KING_MG = [
    -65,  23,  16, -15, -56, -34,   2,  13,
     29,  -1, -20,  -7,  -8,  -4, -38, -29,
     -9,  24,   2, -16, -20,   6,  22, -22,
    -17, -20, -12, -27, -30, -25, -14, -36,
    -49,  -1, -27, -39, -46, -44, -33, -51,
    -14, -14, -22, -46, -44, -30, -15, -27,
      1,   7,  -8, -64, -43, -16,   9,   8,
    -15,  36,  12, -54,   8, -28,  24,  14,
]

_PST_KING_EG = [
    -74, -35, -18, -18, -11,  15,   4, -17,
    -12,  17,  14,  17,  17,  38,  23,  11,
     10,  17,  23,  15,  20,  45,  44,  13,
     -8,  22,  24,  27,  26,  33,  26,   3,
    -18,  -4,  21,  24,  27,  23,   9, -11,
    -19,  -3,  11,  21,  23,  16,   7,  -9,
    -27, -11,   4,  13,  14,   4,  -5, -17,
    -53, -34, -21, -11, -28, -14, -24, -43,
]

_PST_MAP = {
    chess.PAWN: _PST_PAWN,
    chess.KNIGHT: _PST_KNIGHT,
    chess.BISHOP: _PST_BISHOP,
    chess.ROOK: _PST_ROOK,
    chess.QUEEN: _PST_QUEEN,
}


# -- Transposition Table ----------------------------------------------
class TTEntry:
    __slots__ = ("key", "depth", "score", "flag", "best_move")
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
    def __init__(self, size_mb: int = 128):
        entry_size = 48
        num_entries = (size_mb * 1024 * 1024) // entry_size
        self.size = 1
        while self.size * 2 <= num_entries:
            self.size *= 2
        self.mask = self.size - 1
        self.table = [None] * self.size

    def _index(self, key: int):
        return key & self.mask

    def probe(self, key: int):
        entry = self.table[self._index(key)]
        if entry is not None and entry.key == key:
            return entry
        return None

    def store(self, key: int, depth: int, score: float, flag: int, best_move):
        idx = self._index(key)
        existing = self.table[idx]
        if existing is None or depth >= existing.depth:
            self.table[idx] = TTEntry(key, depth, score, flag, best_move)

    def clear(self):
        self.table = [None] * self.size


# -- Syzygy Wrapper ---------------------------------------------------
class SyzygyTablebase:
    def __init__(self, path: Path):
        self.path = path
        self.tb = None
        self.is_open = False
        if _HAS_CHESS and path.exists():
            try:
                self.tb = chess.syzygy.open_tablebase(str(path))
                self.is_open = True
            except Exception:
                self.tb = None
                self.is_open = False

    def probe_wdl(self, board: chess.Board):
        if not self.is_open or not self.tb:
            return None
        try:
            return self.tb.probe_wdl(board)
        except Exception:
            return None

    def probe_dtz(self, board: chess.Board):
        if not self.is_open or not self.tb:
            return None
        try:
            return self.tb.probe_dtz(board)
        except Exception:
            return None

    def close(self):
        if self.tb:
            try:
                self.tb.close()
            except Exception:
                pass
            self.tb = None
            self.is_open = False


# -- SEE helpers ------------------------------------------------------
def _see_square(board: chess.Board, square: int) -> int:
    b = board.copy(stack=False)
    gain = [0]
    d = 0
    while True:
        side = b.turn
        attackers = b.attackers(side, square)
        if not attackers:
            break
        from_sq = min(
            attackers,
            key=lambda sq: PIECE_VALUES.get(b.piece_at(sq).piece_type, 99999),
        )
        attacker = b.piece_at(from_sq)
        victim = b.piece_at(square)
        victim_val = PIECE_VALUES.get(victim.piece_type, 0) if victim else 0
        d += 1
        gain.append(victim_val - gain[d - 1])
        if max(-gain[d - 1], gain[d]) < 0:
            break
        b.remove_piece_at(from_sq)
        b.remove_piece_at(square)
        b.set_piece_at(square, attacker)
        b.turn = not side
    while d > 0:
        gain[d - 1] = -max(-gain[d - 1], gain[d])
        d -= 1
    return gain[0]


def see_move(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return PIECE_VALUES[chess.PAWN]
    victim = board.piece_at(move.to_square)
    if victim is None:
        return 0
    return _see_square(board, move.to_square)


# -- Engine -----------------------------------------------------------
class ChessmateEngine:
    """JARVIS's world-class chess intelligence."""

    def __init__(self, data_dir: Path, search_depth: int = 4):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._load_json("chessmate_config.json", {"search_depth": search_depth})
        self.search_depth = self.config.get("search_depth", search_depth)

        proj_root = Path(__file__).parent.parent
        book_path = proj_root / "hobbies" / "human_chess" / "chessmate_openings.json"
        if not book_path.exists():
            book_path = self.data_dir / "chessmate_openings.json"
        self.openings = self._load_json_path(book_path, {})

        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.games_played = 0
        self._tt = TranspositionTable(size_mb=128)
        self.killers = [[None, None] for _ in range(128)]
        self.history = [[[0] * 64 for _ in range(64)] for _ in range(2)]

        syzygy_path = proj_root / "syzygy"
        self.syzygy = SyzygyTablebase(syzygy_path)

        self.neural = None
        if _HAS_NEURAL:
            neural_paths = [
                proj_root / "hobbies" / "human_chess" / "jarvis_chess_nn.pt",
                self.data_dir / "jarvis_chess_nn.pt",
                proj_root / "modules" / "jarvis_chess_nn.pt",
            ]
            for np in neural_paths:
                if np.exists():
                    try:
                        self.neural = NeuralEvaluator(model_path=np, device="cuda")
                        break
                    except Exception:
                        continue

        self.nodes_searched = 0
        self._migrate_jsonl()

    # -- Persistence helpers ------------------------------------------
    def _load_json(self, name: str, default):
        p = self.data_dir / name
        return self._load_json_path(p, default)

    @staticmethod
    def _load_json_path(path: Path, default):
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return default

    def _save_json(self, name: str, data):
        p = self.data_dir / name
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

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
                print("  [ChessmateEngine] Migrated game log to include moves list.", flush=True)
        except Exception:
            pass

    # -- Public API ---------------------------------------------------
    def decide_move(self, fen: str, time_limit_ms: int = 5000) -> tuple[str, str]:
        """Returns (san_move, thought_text). Searches up to time_limit_ms."""
        if chess is None:
            return "e4", "python-chess not available. Defaulting to e4."

        try:
            board = chess.Board(fen)
        except Exception:
            return "e4", "Invalid FEN. Defaulting to e4."

        moves = list(board.legal_moves)
        if not moves:
            return "", "No legal moves."
        if board.is_game_over():
            return "", "Game is already over."

        # Syzygy at root
        if len(board.piece_map()) <= 5 and self.syzygy and self.syzygy.is_open:
            tb_move = self._probe_syzygy_root(board)
            if tb_move:
                san = board.san(tb_move)
                return san, f"{san}. Tablebase move -- perfect endgame play."

        # Opening book
        opening_move = self._check_opening_book(board)
        if opening_move:
            san = board.san(opening_move)
            thought = self._opening_thought(san, board)
            return san, thought

        # Mistake database
        forbidden = self._check_mistakes(board)

        # Iterative deepening with time limit
        start_time = time.perf_counter()
        time_limit = time_limit_ms / 1000.0
        soft_limit = time_limit * 0.85
        self.nodes_searched = 0

        best_move = moves[0]
        best_score = 0
        prev_score = 0

        depth = 1
        max_depth = 20

        while depth <= max_depth:
            elapsed = time.perf_counter() - start_time
            if elapsed >= soft_limit:
                break

            if depth == 1:
                alpha, beta = -MATE_SCORE, MATE_SCORE
            else:
                window = 50
                alpha, beta = prev_score - window, prev_score + window

            score, move = self._root_search(
                board, depth, alpha, beta, forbidden, start_time, soft_limit
            )

            if move and (score <= alpha or score >= beta):
                alpha, beta = -MATE_SCORE, MATE_SCORE
                score, move = self._root_search(
                    board, depth, alpha, beta, forbidden, start_time, soft_limit
                )

            if move is None:
                break

            best_move = move
            best_score = score
            prev_score = score

            if best_score > MATE_THRESHOLD:
                break

            depth += 1

        san = board.san(best_move)
        thought = self._generate_thought(san, best_score, board, best_move)
        return san, thought

    def clear_transposition_table(self):
        self._tt.clear()
        self.killers = [[None, None] for _ in range(128)]
        self.history = [[[0] * 64 for _ in range(64)] for _ in range(2)]

    def learn_from_game(self, move_history: list[str], result: str, jarvis_color: str):
        """Record game and update opening book / mistakes / depth / lifetime stats."""
        self.games_played += 1
        self.clear_transposition_table()

        log_file = self.data_dir / "chessmate_games.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {
                        "pgn": " ".join(move_history),
                        "moves": move_history,
                        "result": result,
                        "jarvis_color": jarvis_color,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

        self._track_lifetime_stats(result, jarvis_color)

        if chess is not None and move_history:
            try:
                board = chess.Board()
                for i, san in enumerate(move_history):
                    is_jarvis = (i % 2 == 0 and jarvis_color == "white") or (
                        i % 2 == 1 and jarvis_color == "black"
                    )
                    if is_jarvis:
                        fen_key = " ".join(board.fen().split(" ")[:2])
                        if fen_key not in self.openings:
                            self.openings[fen_key] = {}
                        if san not in self.openings[fen_key]:
                            self.openings[fen_key][san] = {"games": 0, "wins": 0}
                        self.openings[fen_key][san]["games"] += 1
                        if (
                            jarvis_color == "white"
                            and result == "1-0"
                        ) or (
                            jarvis_color == "black"
                            and result == "0-1"
                        ):
                            self.openings[fen_key][san]["wins"] += 1
                    board.push_san(san)
            except Exception:
                pass
            self._save_json("chessmate_openings.json", self.openings)

        self._adjust_depth(jarvis_color)
        self._detect_blunders(move_history, jarvis_color)

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        self.mistakes.append(
            {
                "fen": " ".join(fen.split(" ")[:2]),
                "move_uci": move_uci,
                "better_move": better_move,
                "reason": reason,
            }
        )
        self._save_json("chessmate_mistakes.json", self.mistakes)

    # -- Book / Mistakes / Syzygy -------------------------------------
    def _check_opening_book(self, board: chess.Board):
        """Return a book move using weighted score with minimum game threshold."""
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
            win_rate = wins / games
            score = win_rate * (1.0 - 1.0 / math.sqrt(games + 1))
            if score > best_score:
                best_score = score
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

    def _probe_syzygy_root(self, board: chess.Board):
        """Probe Syzygy at root to find the best tablebase move."""
        if not self.syzygy or not self.syzygy.is_open:
            return None

        best_move = None
        best_wdl = -999

        for move in board.legal_moves:
            board.push(move)
            wdl = self.syzygy.probe_wdl(board)
            board.pop()

            if wdl is None:
                continue

            neg_wdl = -wdl
            if neg_wdl > best_wdl:
                best_wdl = neg_wdl
                best_move = move

        return best_move

    def _probe_syzygy_eval(self, board: chess.Board):
        """Probe Syzygy in search/eval. Returns score or None."""
        if not self.syzygy or not self.syzygy.is_open:
            return None
        if len(board.piece_map()) > 5:
            return None

        wdl = self.syzygy.probe_wdl(board)
        if wdl is None:
            return None

        if wdl == 2:
            return TB_WIN_SCORE
        elif wdl == -2:
            return -TB_WIN_SCORE
        elif wdl == 1:
            return TB_WIN_SCORE // 2
        elif wdl == -1:
            return -TB_WIN_SCORE // 2
        return 0

    # -- Search -------------------------------------------------------
    def _root_search(self, board: chess.Board, depth: int, alpha: float, beta: float,
                     forbidden: set, start_time: float, time_limit: float):
        """Search all root moves and return (best_score, best_move)."""
        moves = list(board.legal_moves)
        if not moves:
            return self._evaluate(board), None

        def _root_score(m):
            tt_entry = self._tt.probe(hash(board._transposition_key()))
            if tt_entry and tt_entry.best_move == m:
                return 10_000_000
            if board.is_capture(m):
                return 5_000_000 + see_move(board, m)
            if m == self.killers[0][0]:
                return 4_000_000
            if m == self.killers[0][1]:
                return 3_000_000
            return self.history[board.turn][m.from_square][m.to_square]

        moves.sort(key=_root_score, reverse=True)

        best_move = None
        best_score = -MATE_SCORE

        for i, move in enumerate(moves):
            if move.uci() in forbidden:
                continue

            if i % 4 == 0 and time.perf_counter() - start_time >= time_limit:
                return best_score, best_move if best_move else None

            gives_check = board.gives_check(move)
            extension = 1 if gives_check else 0

            board.push(move)
            if i == 0:
                score = -self._alpha_beta(
                    board, depth - 1 + extension, -beta, -alpha,
                    1, True, True, start_time, time_limit
                )
            else:
                score = -self._alpha_beta(
                    board, depth - 1 + extension, -(alpha + 1), -alpha,
                    1, False, True, start_time, time_limit
                )
                if score > alpha and score < beta:
                    score = -self._alpha_beta(
                        board, depth - 1 + extension, -beta, -alpha,
                        1, False, True, start_time, time_limit
                    )
            board.pop()

            if score > best_score:
                best_score = score
                best_move = move
                if score > alpha:
                    alpha = score
                    if alpha >= beta:
                        break

        return best_score, best_move

    def _alpha_beta(self, board: chess.Board, depth: int, alpha: float, beta: float,
                    ply: int = 0, is_pv: bool = False, allow_null: bool = True,
                    start_time: float = 0.0, time_limit: float = 1e9) -> float:
        self.nodes_searched += 1

        if self.nodes_searched % 1024 == 0:
            if time.perf_counter() - start_time >= time_limit:
                return beta if board.turn == chess.WHITE else alpha

        # TT probe
        tt_entry = self._tt.probe(hash(board._transposition_key()))
        tt_move = None
        if tt_entry:
            if tt_entry.depth >= depth:
                score = self._adjust_mate_score_for_load(tt_entry.score, ply)
                if tt_entry.flag == TTEntry.EXACT:
                    return score
                elif tt_entry.flag == TTEntry.LOWERBOUND and score >= beta:
                    return score
                elif tt_entry.flag == TTEntry.UPPERBOUND and score <= alpha:
                    return alpha
            if tt_entry.best_move and board.is_legal(tt_entry.best_move):
                tt_move = tt_entry.best_move

        # Terminal
        if board.is_game_over():
            return self._evaluate(board)
        if depth <= 0:
            return self._quiescence(board, alpha, beta, 3, ply, start_time, time_limit)

        # Syzygy probe in search
        tb_score = self._probe_syzygy_eval(board)
        if tb_score is not None:
            return tb_score

        # Null-move pruning
        if (
            allow_null
            and not is_pv
            and depth >= 3
            and not board.is_check()
            and self._has_major_pieces(board, board.turn)
        ):
            R = 2
            if depth > 6:
                R = 3
            board.push(chess.Move.null())
            null_score = -self._alpha_beta(
                board, depth - 1 - R, -beta, -(beta - 1),
                ply + 1, False, False, start_time, time_limit
            )
            board.pop()
            if null_score >= beta:
                return beta

        # Generate and score moves
        moves = list(board.legal_moves)

        def _score_move(m):
            if m == tt_move:
                return 10_000_000
            if board.is_capture(m):
                return 5_000_000 + see_move(board, m)
            if m == self.killers[ply][0]:
                return 4_000_000
            if m == self.killers[ply][1]:
                return 3_000_000
            return self.history[board.turn][m.from_square][m.to_square]

        moves.sort(key=_score_move, reverse=True)

        best_move = None
        move_count = 0

        for move in moves:
            move_count += 1
            is_capture = board.is_capture(move)
            gives_check = board.gives_check(move)

            extension = 1 if gives_check else 0

            reduction = 0
            if (
                depth >= 3
                and move_count > 1
                and not is_pv
                and not board.is_check()
                and not is_capture
                and not gives_check
                and extension == 0
                and move != self.killers[ply][0]
                and move != self.killers[ply][1]
            ):
                reduction = 1
                if move_count > 6:
                    reduction += 1
                if depth > 6:
                    reduction += 1
                reduction = min(reduction, depth - 2)

            board.push(move)

            if move_count == 1:
                score = -self._alpha_beta(
                    board, depth - 1 + extension, -beta, -alpha,
                    ply + 1, is_pv, True, start_time, time_limit
                )
            else:
                score = -self._alpha_beta(
                    board, depth - 1 + extension - reduction, -(alpha + 1), -alpha,
                    ply + 1, False, True, start_time, time_limit
                )
                if score > alpha and reduction > 0:
                    score = -self._alpha_beta(
                        board, depth - 1 + extension, -(alpha + 1), -alpha,
                        ply + 1, False, True, start_time, time_limit
                    )
                if score > alpha and score < beta:
                    score = -self._alpha_beta(
                        board, depth - 1 + extension, -beta, -alpha,
                        ply + 1, False, True, start_time, time_limit
                    )

            board.pop()

            if score >= beta:
                if not is_capture:
                    if move != self.killers[ply][0]:
                        self.killers[ply][1] = self.killers[ply][0]
                        self.killers[ply][0] = move
                    bonus = min(depth * depth, 1200)
                    h = self.history[board.turn][move.from_square][move.to_square]
                    h += bonus - h * abs(bonus) // (1 << 20)
                    self.history[board.turn][move.from_square][move.to_square] = h

                self._tt.store(
                    hash(board._transposition_key()),
                    depth,
                    self._adjust_mate_score_for_store(score, ply),
                    TTEntry.LOWERBOUND,
                    move,
                )
                return beta

            if score > alpha:
                alpha = score
                best_move = move

        flag = TTEntry.EXACT if best_move else TTEntry.UPPERBOUND
        self._tt.store(
            hash(board._transposition_key()),
            depth,
            self._adjust_mate_score_for_store(alpha, ply),
            flag,
            best_move,
        )
        return alpha

    def _quiescence(self, board: chess.Board, alpha: float, beta: float,
                    depth: int, ply: int,
                    start_time: float, time_limit: float) -> float:
        self.nodes_searched += 1

        if self.nodes_searched % 1024 == 0:
            if time.perf_counter() - start_time >= time_limit:
                return beta if board.turn == chess.WHITE else alpha

        tb_score = self._probe_syzygy_eval(board)
        if tb_score is not None:
            return tb_score

        stand_pat = self._evaluate(board)
        if stand_pat >= beta:
            return beta
        if alpha < stand_pat:
            alpha = stand_pat

        if depth <= 0:
            return stand_pat

        # Delta pruning
        delta = PIECE_VALUES[chess.QUEEN]
        if stand_pat + delta < alpha:
            return alpha

        captures = [m for m in board.legal_moves if board.is_capture(m)]
        captures.sort(key=lambda m: see_move(board, m), reverse=True)

        for move in captures:
            if depth <= 1 and see_move(board, move) < 0:
                continue

            board.push(move)
            score = -self._quiescence(
                board, -beta, -alpha, depth - 1, ply + 1, start_time, time_limit
            )
            board.pop()

            if score >= beta:
                return beta
            if score > alpha:
                alpha = score

        return alpha

    def _has_major_pieces(self, board, color):
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.color == color and p.piece_type not in (chess.KING, chess.PAWN):
                return True
        return False

    def _adjust_mate_score_for_store(self, score, ply):
        if score > MATE_THRESHOLD:
            return score - ply
        if score < -MATE_THRESHOLD:
            return score + ply
        return score

    def _adjust_mate_score_for_load(self, score, ply):
        if score > MATE_THRESHOLD:
            return score + ply
        if score < -MATE_THRESHOLD:
            return score - ply
        return score

    # -- Evaluation ---------------------------------------------------
    def _evaluate(self, board: chess.Board) -> float:
        if board.is_checkmate():
            return -MATE_SCORE + 1
        if board.is_stalemate() or board.is_insufficient_material():
            return 0

        tb_score = self._probe_syzygy_eval(board)
        if tb_score is not None:
            return tb_score

        if self.neural and self.neural.is_ready():
            try:
                score = self.neural.evaluate(board)
                return score
            except Exception:
                pass

        return self._evaluate_handcrafted(board)

    def _evaluate_handcrafted(self, board: chess.Board) -> float:
        score = 0
        is_endgame = self._is_endgame(board)

        # Material + PST
        for square in chess.SQUARES:
            piece = board.piece_at(square)
            if not piece:
                continue
            val = PIECE_VALUES.get(piece.piece_type, 0)
            pst = _PST_MAP.get(piece.piece_type)
            if pst:
                sq_idx = self._square_index(square, piece.color)
                val += pst[sq_idx]
            if piece.piece_type == chess.KING:
                sq_idx = self._square_index(square, piece.color)
                val += _PST_KING_EG[sq_idx] if is_endgame else _PST_KING_MG[sq_idx]

            if piece.color == chess.WHITE:
                score += val
            else:
                score -= val

        # Pawn structure
        score += self._evaluate_pawns(board)

        # Bishop pair
        w_bishops = sum(
            1
            for sq in chess.SQUARES
            if board.piece_at(sq)
            and board.piece_at(sq).piece_type == chess.BISHOP
            and board.piece_at(sq).color == chess.WHITE
        )
        b_bishops = sum(
            1
            for sq in chess.SQUARES
            if board.piece_at(sq)
            and board.piece_at(sq).piece_type == chess.BISHOP
            and board.piece_at(sq).color == chess.BLACK
        )
        if w_bishops >= 2:
            score += 30
        if b_bishops >= 2:
            score -= 30

        # Rook files
        score += self._evaluate_rook_files(board)

        # Knight outposts
        score += self._evaluate_knight_outposts(board)

        # King safety
        score -= self._king_safety_penalty(board, chess.WHITE)
        score += self._king_safety_penalty(board, chess.BLACK)

        # King tropism
        score += self._king_tropism(board, chess.WHITE)
        score -= self._king_tropism(board, chess.BLACK)

        # Mobility
        score += self._evaluate_mobility(board)

        return score if board.turn == chess.WHITE else -score

    def _evaluate_pawns(self, board: chess.Board) -> int:
        score = 0
        white_pawns = []
        black_pawns = []
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.piece_type == chess.PAWN:
                if p.color == chess.WHITE:
                    white_pawns.append(sq)
                else:
                    black_pawns.append(sq)

        white_files = {}
        black_files = {}
        for sq in white_pawns:
            f = chess.square_file(sq)
            white_files[f] = white_files.get(f, 0) + 1
        for sq in black_pawns:
            f = chess.square_file(sq)
            black_files[f] = black_files.get(f, 0) + 1

        # White pawns
        for sq in white_pawns:
            f = chess.square_file(sq)
            r = chess.square_rank(sq)

            if white_files.get(f, 0) > 1:
                score -= 10

            if white_files.get(f - 1, 0) == 0 and white_files.get(f + 1, 0) == 0:
                score -= 15

            is_passed = True
            for ef in [f - 1, f, f + 1]:
                if 0 <= ef <= 7:
                    for bs in black_pawns:
                        if chess.square_file(bs) == ef and chess.square_rank(bs) > r:
                            is_passed = False
                            break
                if not is_passed:
                    break
            if is_passed:
                score += 20 + (r * 10)

            backward = True
            for ef in [f - 1, f + 1]:
                if 0 <= ef <= 7:
                    for ws in white_pawns:
                        if chess.square_file(ws) == ef and chess.square_rank(ws) >= r:
                            backward = False
                            break
                if not backward:
                    break
            if backward:
                score -= 10

        # Black pawns
        for sq in black_pawns:
            f = chess.square_file(sq)
            r = 7 - chess.square_rank(sq)

            if black_files.get(f, 0) > 1:
                score += 10

            if black_files.get(f - 1, 0) == 0 and black_files.get(f + 1, 0) == 0:
                score += 15

            is_passed = True
            for ef in [f - 1, f, f + 1]:
                if 0 <= ef <= 7:
                    for ws in white_pawns:
                        if chess.square_file(ws) == ef and chess.square_rank(ws) < chess.square_rank(sq):
                            is_passed = False
                            break
                if not is_passed:
                    break
            if is_passed:
                score -= 20 + (r * 10)

            backward = True
            for ef in [f - 1, f + 1]:
                if 0 <= ef <= 7:
                    for bs in black_pawns:
                        if chess.square_file(bs) == ef and chess.square_rank(bs) <= chess.square_rank(sq):
                            backward = False
                            break
                if not backward:
                    break
            if backward:
                score += 10

        return score

    def _evaluate_rook_files(self, board: chess.Board) -> int:
        score = 0
        for sq in chess.SQUARES:
            piece = board.piece_at(sq)
            if piece and piece.piece_type == chess.ROOK:
                f = chess.square_file(sq)
                has_white_pawn = any(
                    board.piece_at(chess.square(f, r)) == chess.Piece(chess.PAWN, chess.WHITE)
                    for r in range(8)
                )
                has_black_pawn = any(
                    board.piece_at(chess.square(f, r)) == chess.Piece(chess.PAWN, chess.BLACK)
                    for r in range(8)
                )
                if piece.color == chess.WHITE:
                    if not has_white_pawn and not has_black_pawn:
                        score += 20
                    elif not has_white_pawn:
                        score += 10
                else:
                    if not has_white_pawn and not has_black_pawn:
                        score -= 20
                    elif not has_black_pawn:
                        score -= 10
        return score

    def _evaluate_knight_outposts(self, board: chess.Board) -> int:
        score = 0
        outpost_ranks_white = {chess.RANK_4, chess.RANK_5, chess.RANK_6}
        outpost_ranks_black = {chess.RANK_3, chess.RANK_4, chess.RANK_5}

        for sq in chess.SQUARES:
            piece = board.piece_at(sq)
            if piece and piece.piece_type == chess.KNIGHT:
                r = chess.square_rank(sq)
                f = chess.square_file(sq)
                if piece.color == chess.WHITE:
                    if r in outpost_ranks_white:
                        protected = False
                        for df in (-1, 1):
                            pf = f + df
                            pr = r - 1
                            if 0 <= pf <= 7 and 0 <= pr <= 7:
                                psq = chess.square(pf, pr)
                                p = board.piece_at(psq)
                                if p and p.piece_type == chess.PAWN and p.color == chess.WHITE:
                                    protected = True
                                    break
                        if protected:
                            attackable = False
                            for df in (-1, 1):
                                pf = f + df
                                pr = r + 1
                                if 0 <= pf <= 7 and 0 <= pr <= 7:
                                    psq = chess.square(pf, pr)
                                    p = board.piece_at(psq)
                                    if p and p.piece_type == chess.PAWN and p.color == chess.BLACK:
                                        attackable = True
                                        break
                            if not attackable:
                                score += 15
                else:
                    if r in outpost_ranks_black:
                        protected = False
                        for df in (-1, 1):
                            pf = f + df
                            pr = r + 1
                            if 0 <= pf <= 7 and 0 <= pr <= 7:
                                psq = chess.square(pf, pr)
                                p = board.piece_at(psq)
                                if p and p.piece_type == chess.PAWN and p.color == chess.BLACK:
                                    protected = True
                                    break
                        if protected:
                            attackable = False
                            for df in (-1, 1):
                                pf = f + df
                                pr = r - 1
                                if 0 <= pf <= 7 and 0 <= pr <= 7:
                                    psq = chess.square(pf, pr)
                                    p = board.piece_at(psq)
                                    if p and p.piece_type == chess.PAWN and p.color == chess.WHITE:
                                        attackable = True
                                        break
                            if not attackable:
                                score -= 15
        return score

    def _king_safety_penalty(self, board: chess.Board, color) -> int:
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        penalty = 0
        file = chess.square_file(king_sq)
        rank_dir = 1 if color == chess.WHITE else -1
        for df in (-1, 0, 1):
            f = file + df
            if 0 <= f <= 7:
                found_pawn = False
                for dr in (1, 2):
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

    def _king_tropism(self, board: chess.Board, color) -> int:
        king_sq = board.king(color)
        if king_sq is None:
            return 0
        score = 0
        enemy = not color
        for sq in chess.SQUARES:
            piece = board.piece_at(sq)
            if piece and piece.color == enemy and piece.piece_type != chess.KING:
                dist = chess.square_distance(king_sq, sq)
                val = PIECE_VALUES.get(piece.piece_type, 0)
                score -= max(0, (5 - dist)) * (val // 100)
        return score

    def _evaluate_mobility(self, board: chess.Board) -> int:
        score = 0
        for sq in chess.SQUARES:
            piece = board.piece_at(sq)
            if not piece or piece.piece_type == chess.KING:
                continue
            attacks = board.attacks(sq)
            mobility = len(attacks)
            if piece.piece_type == chess.KNIGHT:
                bonus = (mobility - 4) * 4
            elif piece.piece_type == chess.BISHOP:
                bonus = (mobility - 7) * 3
            elif piece.piece_type == chess.ROOK:
                bonus = (mobility - 7) * 2
            elif piece.piece_type == chess.QUEEN:
                bonus = (mobility - 14) * 1
            else:
                bonus = 0
            if piece.color == chess.WHITE:
                score += bonus
            else:
                score -= bonus
        return score

    def _is_endgame(self, board: chess.Board) -> bool:
        queens = sum(
            1
            for sq in chess.SQUARES
            if board.piece_at(sq) and board.piece_at(sq).piece_type == chess.QUEEN
        )
        return queens == 0

    def _square_index(self, square: int, color: bool) -> int:
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if color == chess.WHITE:
            return (7 - rank) * 8 + file
        return rank * 8 + file

    # -- Thoughts -----------------------------------------------------
    def _opening_thought(self, san: str, board: chess.Board) -> str:
        thoughts = [
            f"{san}. I recognize this position from a previous game.",
            f"{san}. I've seen this opening before. It worked well last time.",
            f"{san}. This is a known line in my opening book.",
            f"{san}. Playing from memory -- this move feels familiar.",
        ]
        return random.choice(thoughts)

    def _generate_thought(self, san: str, score: float, board: chess.Board, move: chess.Move) -> str:
        thoughts = []

        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            if victim:
                name = chess.piece_name(victim.piece_type).capitalize()
                thoughts.append(f"{san}. Taking the {name}. Free material.")
            else:
                thoughts.append(f"{san}. En passant -- a sharp tactical shot.")
        elif board.gives_check(move):
            thoughts.append(f"{san}. Check! Forcing Stockfish to respond.")
        elif move.to_square in (chess.D4, chess.E4, chess.D5, chess.E5):
            thoughts.append(f"{san}. Seizing the center. Classic and strong.")
        elif board.fullmove_number <= 5:
            piece_map = {"N": "knight", "B": "bishop", "R": "rook", "Q": "queen", "K": "king"}
            piece = piece_map.get(san[0], "piece") if san else "piece"
            opening_thoughts = [
                f"{san}. Bringing out my {piece} to an active square.",
                f"{san}. Developing my {piece} -- piece activity is key.",
                f"{san}. Getting my {piece} into the game early.",
                f"{san}. Following opening principles with the {piece}.",
                f"{san}. A solid developing move for the {piece}.",
            ]
            thoughts.append(random.choice(opening_thoughts))
        else:
            thoughts.append(f"{san}. This improves my position.")

        if score > 500:
            thoughts.append("I see a clear advantage forming.")
        elif score < -500:
            thoughts.append("Stockfish has pressure. I need to defend carefully.")

        base = random.choice(thoughts)
        if score > 500 and random.random() < 0.3:
            base += " I'm feeling confident about this line."
        elif score < -300 and random.random() < 0.3:
            base += " This is a tough position, but I have a plan."

        if self.nodes_searched > 50000 and random.random() < 0.3:
            base += f" I analyzed {self.nodes_searched:,} positions."

        return base

    # -- Learning -----------------------------------------------------
    def _track_lifetime_stats(self, result: str, jarvis_color: str) -> None:
        import datetime

        stats_path = self.data_dir / "chessmate_stats.json"
        stats = self._load_json(
            "chessmate_stats.json",
            {
                "total_games": 0,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "as_white": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
                "as_black": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
                "last_updated": "",
            },
        )

        stats["total_games"] += 1
        side_key = "as_white" if jarvis_color == "white" else "as_black"
        stats[side_key]["games"] += 1

        won = (jarvis_color == "white" and result == "1-0") or (
            jarvis_color == "black" and result == "0-1"
        )
        lost = (jarvis_color == "white" and result == "0-1") or (
            jarvis_color == "black" and result == "1-0"
        )

        if won:
            stats["wins"] += 1
            stats[side_key]["wins"] += 1
        elif lost:
            stats["losses"] += 1
            stats[side_key]["losses"] += 1
        else:
            stats["draws"] += 1
            stats[side_key]["draws"] += 1

        stats["last_updated"] = datetime.datetime.now().isoformat()
        self._save_json("chessmate_stats.json", stats)

    def _jarvis_won(self, game_record: dict, jarvis_color: str) -> bool:
        result = game_record.get("result", "")
        return (jarvis_color == "white" and result == "1-0") or (
            jarvis_color == "black" and result == "0-1"
        )

    def _adjust_depth(self, jarvis_color: str):
        log_file = self.data_dir / "chessmate_games.jsonl"
        if not log_file.exists():
            return
        try:
            lines = log_file.read_text(encoding="utf-8").strip().split("\n")
            recent = [json.loads(line) for line in lines[-5:] if line.strip()]
            wins = sum(
                1
                for g in recent
                if self._jarvis_won(g, g.get("jarvis_color", jarvis_color))
            )
            losses = sum(
                1
                for g in recent
                if g.get("result") in ("1-0", "0-1")
                and not self._jarvis_won(g, g.get("jarvis_color", jarvis_color))
            )

            old_depth = self.search_depth
            if wins >= 3 and self.search_depth < 6:
                self.search_depth += 1
            elif losses >= 2 and self.search_depth > 2:
                self.search_depth -= 1

            if self.search_depth != old_depth:
                self.config["search_depth"] = self.search_depth
                self._save_json("chessmate_config.json", self.config)
        except Exception as e:
            print(f"  [ChessmateEngine] Depth adjustment error: {e}", flush=True)

    def _detect_blunders(self, move_history: list[str], jarvis_color: str):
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
            except ValueError as e:
                print(
                    f"  [ChessmateEngine] Blunder detection: skipping illegal move '{san}' at ply {i} (FEN: {board.fen()})",
                    flush=True,
                )
                break
            is_jarvis_turn = (i % 2 == 0 and jarvis_color == "white") or (
                i % 2 == 1 and jarvis_color == "black"
            )
            if is_jarvis_turn and i >= OPENING_CUTOFF:
                try:
                    best_move = None
                    best_score = -999999
                    for lm in board.legal_moves:
                        board.push(lm)
                        score = -self._alpha_beta(
                            board, ANALYSIS_DEPTH - 1, -999999, 999999
                        )
                        board.pop()
                        if score > best_score:
                            best_score = score
                            best_move = lm

                    board.push(move)
                    actual_score = -self._alpha_beta(
                        board, ANALYSIS_DEPTH - 1, -999999, 999999
                    )
                    board.pop()

                    if best_move and best_score - actual_score > BLUNDER_THRESHOLD:
                        self.record_mistake(
                            fen=board.fen(),
                            move_uci=move.uci(),
                            better_move=best_move.uci(),
                            reason=f"Blunder: lost {int(best_score - actual_score)} cp vs best",
                        )
                        blunders_found += 1
                except Exception as e:
                    print(
                        f"  [ChessmateEngine] Blunder detection analysis error at ply {i}: {e}",
                        flush=True,
                    )
            board.push(move)
        if blunders_found:
            print(
                f"  [ChessmateEngine] Blunder detection complete: {blunders_found} blunder(s) recorded.",
                flush=True,
            )

    def __del__(self):
        if hasattr(self, "syzygy") and self.syzygy:
            self.syzygy.close()
