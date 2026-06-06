# -*- coding: utf-8 -*-
"""
JARVIS Chessmate Engine — JARVIS's own chess brain.
Hand-coded evaluation, alpha-beta search, learns from mistakes.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

try:
    import chess
except ImportError:
    chess = None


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
    def __init__(self, size_mb=64):
        entry_size = 48  # approximate bytes per entry in Python
        num_entries = (size_mb * 1024 * 1024) // entry_size
        # Round down to power of 2
        self.size = 1
        while self.size * 2 <= num_entries:
            self.size *= 2
        self.mask = self.size - 1
        self.table = [None] * self.size

    def _index(self, key):
        return key & self.mask

    def probe(self, key):
        entry = self.table[self._index(key)]
        if entry is not None and entry.key == key:
            return entry
        return None

    def store(self, key, depth, score, flag, best_move):
        idx = self._index(key)
        existing = self.table[idx]
        # Depth-preferred replacement
        if existing is None or depth >= existing.depth:
            self.table[idx] = TTEntry(key, depth, score, flag, best_move)

    def clear(self):
        self.table = [None] * self.size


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

    def __init__(self, data_dir: Path, search_depth: int = 4):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config = self._load_json("chessmate_config.json", {"search_depth": search_depth})
        self.search_depth = self.config.get("search_depth", search_depth)
        self.openings = self._load_json("chessmate_openings.json", {})
        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.games_played = 0
        self._tt = TranspositionTable()
        self.killers = [[None, None] for _ in range(64)]
        self.history = [[[0]*64 for _ in range(64)] for _ in range(2)]
        # Neural evaluation
        self._neural = None
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).parent))
            from jarvis_chess_nn import NeuralEvaluator
            # Try multiple paths for the model
            model_paths = [
                self.data_dir / "jarvis_chess_nn.pt",
                Path("hobbies/human_chess/jarvis_chess_nn.pt"),
                Path(__file__).parent.parent / "hobbies" / "human_chess" / "jarvis_chess_nn.pt",
            ]
            for mp in model_paths:
                if mp.exists():
                    self._neural = NeuralEvaluator(mp, device="cuda" if self._has_cuda() else "cpu")
                    print(f"  [ChessmateEngine] Neural eval loaded from {mp}", flush=True)
                    break
            if self._neural is None:
                print("  [ChessmateEngine] Neural model not found.", flush=True)
        except Exception as e:
            print(f"  [ChessmateEngine] Neural eval disabled: {e}", flush=True)
        # Syzygy tablebases
        self._syzygy = None
        try:
            syzygy_path = Path(__file__).parent.parent / "syzygy"
            if syzygy_path.exists():
                self._syzygy = chess.syzygy.open_tablebase(str(syzygy_path))
                print(f"  [ChessmateEngine] Syzygy tablebases loaded ({len(list(syzygy_path.glob('*.rtbw')))} files)", flush=True)
        except Exception as e:
            print(f"  [ChessmateEngine] Syzygy disabled: {e}", flush=True)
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

    def _has_cuda(self) -> bool:
        try:
            import torch
            return torch.cuda.is_available()
        except Exception:
            return False

    def _syzygy_eval(self, board: chess.Board) -> tuple[bool, float]:
        """Probe Syzygy tablebases. Returns (found, score)."""
        if self._syzygy is None or chess is None:
            return False, 0.0
        try:
            # Only probe when <= 5 pieces (Syzygy 3-4-5 man)
            piece_count = len(board.piece_map())
            if piece_count > 5:
                return False, 0.0
            dtz = self._syzygy.probe_dtz(board)
            wdl = self._syzygy.probe_wdl(board)
            if wdl is not None:
                # WDL: 2=win, 1=curious win, 0=draw, -1=curious loss, -2=loss
                if wdl > 0:
                    return True, 20000 - abs(dtz) * 10  # Winning, closer = better
                elif wdl < 0:
                    return True, -20000 + abs(dtz) * 10  # Losing, closer = worse
                else:
                    return True, 0.0  # Draw
        except Exception:
            pass
        return False, 0.0

    def decide_move(self, fen: str, time_limit_ms: int = 5000) -> tuple[str, str]:
        """Returns (san_move, thought_text). Uses time-based iterative deepening."""
        if chess is None:
            return "e4", "python-chess not available. Defaulting to e4."

        board = chess.Board(fen)
        moves = list(board.legal_moves)
        if not moves:
            return "", "No legal moves."

        # 1. Check opening book
        opening_move = self._check_opening_book(board)
        if opening_move:
            san = board.san(opening_move)
            thought = self._opening_thought(san, board)
            return san, thought

        # 2. Check mistake database (avoid repeated blunders)
        forbidden = self._check_mistakes(board)

        # 3. Time-based Iterative Deepening
        start_time = time.time()
        time_limit = time_limit_ms / 1000.0
        soft_limit = time_limit * 0.85  # Stop at 85% to guarantee completion
        
        best_move = moves[0] if moves else None
        best_score = 0
        depth = 0
        
        while True:
            depth += 1
            current_best = None
            current_score = -999999
            
            # Check time before starting this depth
            if time.time() - start_time > soft_limit:
                break
            
            for move in moves:
                if move.uci() in forbidden:
                    continue
                board.push(move)
                score = -self._alpha_beta(board, depth - 1, -999999, 999999, 0)
                board.pop()
                if score > current_score:
                    current_score = score
                    current_best = move
            
            if current_best:
                best_move = current_best
                best_score = current_score
            
            # Stop if we've exceeded soft time limit
            if time.time() - start_time > soft_limit:
                break
            
            # Cap at reasonable depth
            if depth >= 8:
                break

        if best_move is None and moves:
            best_move = moves[0]

        if best_move:
            self._tt.store(
                hash(board._transposition_key()), depth,
                self._adjust_mate_score_for_store(best_score, 0),
                TTEntry.EXACT, best_move
            )

        san = board.san(best_move)
        thought = self._generate_thought(san, best_score, board, best_move)
        return san, thought

    def _check_opening_book(self, board: chess.Board):
        """Return a book move if we know this position.
        Uses weighted scoring to prevent niche sidelines from beating main lines.
        """
        MIN_BOOK_GAMES = 200
        fen_key = " ".join(board.fen().split(" ")[:2])
        entry = self.openings.get(fen_key)
        if not entry:
            return None
        best_san = None
        best_score = -1
        for san, stats in entry.items():
            games = stats.get("games", 0)
            wins = stats.get("wins", 0)
            if games < MIN_BOOK_GAMES:
                continue
            rate = wins / games if games > 0 else 0
            # Weighted score: win rate penalized by low sample size
            weight = 1.0 - 1.0 / math.sqrt(games + 1)
            score = rate * weight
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
        """Return set of UCI moves we've blundered in this position before."""
        fen_key = " ".join(board.fen().split(" ")[:2])
        forbidden = set()
        for m in self.mistakes:
            if m.get("fen") == fen_key:
                forbidden.add(m.get("move_uci", ""))
        return forbidden

    def clear_transposition_table(self):
        self._tt.clear()
        self.killers = [[None, None] for _ in range(64)]
        self.history = [[[0]*64 for _ in range(64)] for _ in range(2)]

    def _adjust_mate_score_for_store(self, score, ply):
        if score > 90000:
            return score - ply
        if score < -90000:
            return score + ply
        return score

    def _adjust_mate_score_for_load(self, score, ply):
        if score > 90000:
            return score + ply
        if score < -90000:
            return score - ply
        return score

    def _has_major_pieces(self, board, color):
        """Check if side has any pieces besides king and pawns (zugzwang guard for NMP)."""
        for sq in chess.SQUARES:
            p = board.piece_at(sq)
            if p and p.color == color and p.piece_type not in (chess.KING, chess.PAWN):
                return True
        return False

    def _effective_depth(self, board: chess.Board) -> int:
        """Raise depth in endgames where tactics are sharper."""
        depth = self.search_depth
        total_material = sum(
            self.PIECE_VALUES.get(board.piece_at(sq).piece_type, 0)
            for sq in chess.SQUARES
            if board.piece_at(sq)
        )
        if total_material < 3000:
            depth += 1
        return depth

    def _alpha_beta(self, board: chess.Board, depth: int, alpha: float, beta: float,
                    ply: int = 0, is_pv: bool = False, allow_null: bool = True) -> float:
        # 1. Probe TT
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

        if board.is_game_over():
            return self._evaluate(board)
        if depth <= 0:
            return self._quiescence(board, alpha, beta, depth=2)

        # 2. Null-Move Pruning
        if (allow_null and not is_pv and depth >= 3 and not board.is_check()
            and self._has_major_pieces(board, board.turn)):
            R = 2
            if depth > 6:
                R = 3
            board.push(chess.Move.null())
            null_score = -self._alpha_beta(board, depth - 1 - R, -beta, -(beta - 1),
                                            ply + 1, is_pv=False, allow_null=False)
            board.pop()
            if null_score >= beta:
                return beta

        # 3. Generate and score moves
        moves = list(board.legal_moves)
        
        def _score_move(m):
            if m == tt_move:
                return 10_000_000
            if board.is_capture(m):
                return 5_000_000 + self._move_priority(board, m)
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
            
            # 4. Late Move Reduction
            reduction = 0
            if (depth >= 3 and move_count > 1 and not is_pv
                and not board.is_check() and not is_capture
                and not gives_check
                and move != self.killers[ply][0] and move != self.killers[ply][1]):
                reduction = 1
                if move_count > 6:
                    reduction += 1
                if depth > 6:
                    reduction += 1
                reduction = min(reduction, depth - 2)
            
            board.push(move)
            
            if move_count == 1:
                # First move: full window, full depth (PV search)
                score = -self._alpha_beta(board, depth - 1, -beta, -alpha,
                                          ply + 1, is_pv=True, allow_null=True)
            else:
                # Reduced search with null window
                score = -self._alpha_beta(board, depth - 1 - reduction, -(alpha + 1), -alpha,
                                          ply + 1, is_pv=False, allow_null=True)
                
                # Re-search if reduced search exceeded alpha
                if score > alpha and reduction > 0:
                    score = -self._alpha_beta(board, depth - 1, -(alpha + 1), -alpha,
                                              ply + 1, is_pv=False, allow_null=True)
                
                # Full window re-search if it looks promising
                if score > alpha and score < beta:
                    score = -self._alpha_beta(board, depth - 1, -beta, -alpha,
                                              ply + 1, is_pv=False, allow_null=True)
            
            board.pop()
            
            if score >= beta:
                # Update killers and history for quiet moves
                if not is_capture:
                    if move != self.killers[ply][0]:
                        self.killers[ply][1] = self.killers[ply][0]
                        self.killers[ply][0] = move
                    # History bonus with gravity
                    bonus = min(depth * depth, 1200)
                    entry = self.history[board.turn][move.from_square][move.to_square]
                    entry += bonus - entry * abs(bonus) // (1 << 20)
                    self.history[board.turn][move.from_square][move.to_square] = entry
                
                self._tt.store(
                    hash(board._transposition_key()), depth,
                    self._adjust_mate_score_for_store(score, ply),
                    TTEntry.LOWERBOUND, move
                )
                return beta
            
            if score > alpha:
                alpha = score
                best_move = move

        # Determine flag
        flag = TTEntry.EXACT if best_move else TTEntry.UPPERBOUND
        self._tt.store(
            hash(board._transposition_key()), depth,
            self._adjust_mate_score_for_store(alpha, ply),
            flag, best_move
        )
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
        if board.is_checkmate():
            return -99999 if board.turn else 99999
        if board.is_stalemate() or board.is_insufficient_material():
            return 0

        score = 0
        is_endgame = self._is_endgame(board)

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

        # King safety
        score -= self._king_safety_penalty(board, chess.WHITE)
        score += self._king_safety_penalty(board, chess.BLACK)

        # Mobility bonus
        white_mob = len(list(board.legal_moves)) if board.turn == chess.WHITE else 0
        board.push(chess.Move.null())
        black_mob = len(list(board.legal_moves)) if board.turn == chess.BLACK else 0
        board.pop()
        score += (white_mob - black_mob) * 5

        return score if board.turn == chess.WHITE else -score

    def _square_index(self, square: int, color: bool) -> int:
        rank = chess.square_rank(square)
        file = chess.square_file(square)
        if color == chess.WHITE:
            return (7 - rank) * 8 + file
        return rank * 8 + file

    def _is_endgame(self, board: chess.Board) -> bool:
        queens = sum(1 for sq in chess.SQUARES if board.piece_at(sq) and board.piece_at(sq).piece_type == chess.QUEEN)
        return queens == 0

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
        """Record game and update opening book / mistakes / depth / lifetime stats."""
        self.games_played += 1
        self.clear_transposition_table()

        # Log game
        log_file = self.data_dir / "chessmate_games.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pgn": " ".join(move_history), "moves": move_history, "result": result, "jarvis_color": jarvis_color}, ensure_ascii=False) + "\n")

        # Track lifetime wins/losses/draws
        self._track_lifetime_stats(result, jarvis_color)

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

    def _track_lifetime_stats(self, result: str, jarvis_color: str) -> None:
        """Persistent lifetime record. You can read chessmate_stats.json any time."""
        import datetime
        stats_path = self.data_dir / "chessmate_stats.json"
        stats = self._load_json("chessmate_stats.json", {
            "total_games": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "as_white": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
            "as_black": {"games": 0, "wins": 0, "losses": 0, "draws": 0},
            "last_updated": "",
        })

        stats["total_games"] += 1
        side_key = "as_white" if jarvis_color == "white" else "as_black"
        stats[side_key]["games"] += 1

        won = (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1")
        lost = (jarvis_color == "white" and result == "0-1") or (jarvis_color == "black" and result == "1-0")
        draw = result in ("1/2-1/2", "*")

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
                print(f"  [ChessmateEngine] Blunder detection: skipping illegal move '{san}' at ply {i} (FEN: {board.fen()})", flush=True)
                break
            is_jarvis_turn = (i % 2 == 0 and jarvis_color == "white") or (i % 2 == 1 and jarvis_color == "black")
            if is_jarvis_turn and i >= OPENING_CUTOFF:
                try:
                    best_move = None
                    best_score = -999999
                    for lm in board.legal_moves:
                        board.push(lm)
                        score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999)
                        board.pop()
                        if score > best_score:
                            best_score = score
                            best_move = lm

                    board.push(move)
                    actual_score = -self._alpha_beta(board, ANALYSIS_DEPTH - 1, -999999, 999999)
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
                    print(f"  [ChessmateEngine] Blunder detection analysis error at ply {i}: {e}", flush=True)
            board.push(move)
        if blunders_found:
            print(f"  [ChessmateEngine] Blunder detection complete: {blunders_found} blunder(s) recorded.", flush=True)

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        self.mistakes.append({
            "fen": " ".join(fen.split(" ")[:2]),
            "move_uci": move_uci,
            "better_move": better_move,
            "reason": reason,
        })
        self._save_json("chessmate_mistakes.json", self.mistakes)
