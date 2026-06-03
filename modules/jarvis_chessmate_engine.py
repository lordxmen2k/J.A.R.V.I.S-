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

    def __init__(self, data_dir: Path, search_depth: int = 3):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.search_depth = search_depth
        self.openings = self._load_json("chessmate_openings.json", {})
        self.mistakes = self._load_json("chessmate_mistakes.json", [])
        self.games_played = 0
        self._transposition = {}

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

    def decide_move(self, fen: str) -> tuple[str, str]:
        """Returns (san_move, thought_text)."""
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

        # 3. Alpha-beta search
        best_move = None
        best_score = -999999
        for move in moves:
            if move.uci() in forbidden:
                continue
            board.push(move)
            score = -self._alpha_beta(board, self.search_depth - 1, -999999, 999999)
            board.pop()
            if score > best_score:
                best_score = score
                best_move = move

        if best_move is None and moves:
            best_move = moves[0]

        san = board.san(best_move)
        thought = self._generate_thought(san, best_score, board, best_move)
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

    def _alpha_beta(self, board: chess.Board, depth: int, alpha: float, beta: float) -> float:
        if depth == 0 or board.is_game_over():
            return self._evaluate(board)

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
            thoughts.append(f"{san}. Developing my pieces in the opening.")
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

    def learn_from_game(self, pgn: str, result: str, jarvis_color: str):
        """Record game and update opening book / mistakes."""
        self.games_played += 1

        # Log game
        log_file = self.data_dir / "chessmate_games.jsonl"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pgn": pgn, "result": result, "jarvis_color": jarvis_color}, ensure_ascii=False) + "\n")

        # Update opening book from PGN
        try:
            game = chess.pgn.read_game(pgn)
            if game:
                board = game.board()
                for move in game.mainline_moves():
                    fen_key = " ".join(board.fen().split(" ")[:2])
                    san = board.san(move)
                    if fen_key not in self.openings:
                        self.openings[fen_key] = {}
                    if san not in self.openings[fen_key]:
                        self.openings[fen_key][san] = {"games": 0, "wins": 0}
                    self.openings[fen_key][san]["games"] += 1
                    if (jarvis_color == "white" and result == "1-0") or (jarvis_color == "black" and result == "0-1"):
                        self.openings[fen_key][san]["wins"] += 1
                    board.push(move)
        except Exception:
            pass

        self._save_json("chessmate_openings.json", self.openings)

    def record_mistake(self, fen: str, move_uci: str, better_move: str, reason: str):
        self.mistakes.append({
            "fen": " ".join(fen.split(" ")[:2]),
            "move_uci": move_uci,
            "better_move": better_move,
            "reason": reason,
        })
        self._save_json("chessmate_mistakes.json", self.mistakes)
