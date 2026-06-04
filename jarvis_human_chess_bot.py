# -*- coding: utf-8 -*-
"""
jarvis_human_chess_bot.py  —  JARVIS Human Chess Bot (Lichess Bridge)
============================================
Connects JARVIS to Lichess so he can play humans online while the
chessmate_wrapper.html screen mirrors every move live.

How it works:
  1. Authenticates with a Lichess Bot account via API token
  2. Streams incoming challenges and game events (Lichess SSE)
  3. For each opponent move  → writes  "opponent:<uci>"  to chessmate_next.txt
                              so the runner mirrors it on the screen
  4. For each JARVIS turn    → calls jarvis_chessmate_engine.py to pick a move
                              → POSTs it to Lichess
                              → writes  "move:<san>"  to chessmate_next.txt
                              so the screen shows JARVIS playing it
  5. On game start           → writes  "setname:<username>"  and  "setcolor:<color>"
                              so the player card and board orientation update

Setup:
  1. Create a Lichess account and upgrade it to a Bot account:
       https://lichess.org/api#tag/Bot/operation/botAccountUpgrade
  2. Generate an API token with "Play games with the bot API" scope:
       https://lichess.org/account/oauth/token
  3. Paste the token into chessmate_config.json → "lichess_token"
  4. Set "lichess_mode": true in chessmate_config.json
  5. Run the full stack:
       python jarvis_chessmate_runner.py <port> <root>   (in one terminal)
       python jarvis_lichess.py <root>                   (in another terminal)

Dependencies:
  pip install requests python-chess
"""

import json
import sys
import time
import threading
from pathlib import Path

try:
    import requests
except ImportError:
    print("[Human Chess] 'requests' not installed — run: pip install requests")
    sys.exit(1)

try:
    import chess
except ImportError:
    print("[Human Chess] 'python-chess' not installed — run: pip install python-chess")
    sys.exit(1)

# Import JARVIS's own brain
sys.path.insert(0, str(Path(__file__).parent / "modules"))
try:
    from jarvis_chessmate_engine_v2 import ChessmateEngine
except ImportError:
    print("[Human Chess] Could not import jarvis_chessmate_engine_v2.py — falling back to v1.")
    try:
        from jarvis_chessmate_engine import ChessmateEngine
    except ImportError:
        print("[Human Chess] Could not import jarvis_chessmate_engine.py — make sure it's in modules/.")
        sys.exit(1)


LICHESS_BASE = "https://lichess.org"


# ── Helpers ────────────────────────────────────────────────────────────────

def _send_cmd(next_file: Path, cmd: str):
    """Write a command to chessmate_next.txt for the runner to consume."""
    try:
        next_file.write_text(cmd, encoding="utf-8")
        time.sleep(0.15)  # give runner one tick to consume it
    except Exception as e:
        print(f"[Human Chess] Command write error ({cmd!r}): {e}", flush=True)


def _stream_ndjson(url: str, headers: dict):
    """Generator that yields parsed JSON lines from an NDJSON SSE stream."""
    with requests.get(url, headers=headers, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        for raw in resp.iter_lines():
            if raw:
                try:
                    yield json.loads(raw)
                except json.JSONDecodeError:
                    pass


# ── Challenge handling ─────────────────────────────────────────────────────

def accept_challenge(token: str, challenge_id: str):
    resp = requests.post(
        f"{LICHESS_BASE}/api/challenge/{challenge_id}/accept",
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.ok:
        print(f"[Human Chess] Challenge {challenge_id} accepted.", flush=True)
    else:
        print(f"[Human Chess] Could not accept {challenge_id}: {resp.text}", flush=True)


def decline_challenge(token: str, challenge_id: str, reason: str = "later"):
    requests.post(
        f"{LICHESS_BASE}/api/challenge/{challenge_id}/decline",
        headers={"Authorization": f"Bearer {token}"},
        json={"reason": reason},
    )


# ── Move posting ───────────────────────────────────────────────────────────

def post_move(token: str, game_id: str, uci: str) -> bool:
    resp = requests.post(
        f"{LICHESS_BASE}/api/bot/game/{game_id}/move/{uci}",
        headers={"Authorization": f"Bearer {token}"},
    )
    if not resp.ok:
        print(f"[Human Chess] Move POST failed ({uci}): {resp.text}", flush=True)
    return resp.ok


def post_chat(token: str, game_id: str, text: str, room: str = "player"):
    """Send a chat message in the game (JARVIS's thoughts)."""
    try:
        requests.post(
            f"{LICHESS_BASE}/api/bot/game/{game_id}/chat",
            headers={"Authorization": f"Bearer {token}"},
            data={"room": room, "text": text},
            timeout=5,
        )
    except Exception:
        pass


# ── Game stream handler ────────────────────────────────────────────────────

def play_game(token: str, game_id: str, jarvis_bot_id: str,
              engine: ChessmateEngine, next_file: Path, cfg: dict):
    """
    Stream a single game and play JARVIS's moves.
    The runner mirrors every move onto the wrapper screen via next_file.
    """
    print(f"[Human Chess] Streaming game {game_id}...", flush=True)
    url = f"{LICHESS_BASE}/api/bot/game/stream/{game_id}"
    headers = {"Authorization": f"Bearer {token}"}

    board = chess.Board()
    jarvis_color = None   # determined from gameFull event
    opponent_name = "Opponent"
    movetime_ms = cfg.get("movetime_ms", 1500)
    opponent_queen_moves: list[tuple[int, int, int]] = []  # (from_sq, to_sq, move_number) history
    last_castle_ply: int = -999  # ply number of last castling move

    try:
        for event in _stream_ndjson(url, headers):
            etype = event.get("type")

            # ── gameFull: initial state ──────────────────────────────
            if etype == "gameFull":
                white_id = event.get("white", {}).get("id", "")
                black_id = event.get("black", {}).get("id", "")
                jarvis_color = "white" if white_id == jarvis_bot_id else "black"
                opp = event.get("black" if jarvis_color == "white" else "white", {})
                opponent_name = opp.get("name") or opp.get("id") or "Opponent"

                print(f"[Human Chess] Game {game_id}: JARVIS={jarvis_color}, opponent={opponent_name}", flush=True)

                # Tell the screen who JARVIS is playing and set up board orientation
                _send_cmd(next_file, f"setname:{opponent_name}")
                time.sleep(0.2)
                _send_cmd(next_file, f"setcolor:{jarvis_color}")
                time.sleep(0.2)
                _send_cmd(next_file, "restart")
                time.sleep(1.5)  # wait for wrapper to reset

                # Replay any moves already made (reconnect mid-game)
                state = event.get("state", {})
                moves_str = state.get("moves", "").strip()
                if moves_str:
                    for uci in moves_str.split():
                        move = chess.Move.from_uci(uci)
                        board.push(move)
                    # Mirror current position to screen move by move
                    replay_board = chess.Board()
                    for uci in moves_str.split():
                        move = chess.Move.from_uci(uci)
                        san = replay_board.san(move)
                        replay_board.push(move)
                        is_jarvis = (replay_board.turn != chess.WHITE) == (jarvis_color == "white")
                        if is_jarvis:
                            _send_cmd(next_file, f"move:{san}")
                        else:
                            _send_cmd(next_file, f"opponent:{uci}")
                        time.sleep(0.3)

                # Check if it's JARVIS's turn right now
                if _is_jarvis_turn(board, jarvis_color):
                    aggression = _detect_aggression(board, jarvis_color, opponent_queen_moves)
                    _jarvis_move(token, game_id, board, engine, next_file, jarvis_color, opponent_name, movetime_ms, aggression)

            # ── gameState: a move was made ───────────────────────────
            elif etype == "gameState":
                status = event.get("status", "started")
                if status not in ("started", "created"):
                    # Game ended
                    result = _parse_result(event, jarvis_color)
                    print(f"[Human Chess] Game {game_id} ended: status={status}, result={result}", flush=True)
                    engine.learn_from_game(
                        list(board.move_stack),  # passed as Move objects; engine handles SAN
                        result,
                        jarvis_color or "white",
                    )
                    # Show result on screen
                    _send_cmd(next_file, "restart")
                    break

                moves_str = event.get("moves", "").strip()
                all_ucis = moves_str.split() if moves_str else []
                new_count = len(all_ucis) - len(board.move_stack)

                # Apply any new moves to local board and mirror to screen
                for uci in all_ucis[len(board.move_stack):]:
                    move = chess.Move.from_uci(uci)
                    is_jarvis = _is_jarvis_turn(board, jarvis_color)
                    san = board.san(move)
                    board.push(move)
                    if is_jarvis:
                        # JARVIS's own move confirmed by Lichess — mirror it
                        _send_cmd(next_file, f"move:{san}")
                    else:
                        # Opponent's move — mirror it on screen
                        _send_cmd(next_file, f"opponent:{uci}")
                        print(f"[Human Chess] {opponent_name} played: {san} ({uci})", flush=True)
                        # Track castling — reset queen shuffle window
                        if board.is_castling(move):
                            last_castle_ply = len(board.move_stack)
                        # Track opponent queen movement (but not right after castling)
                        piece = board.piece_at(move.to_square)
                        if piece and piece.piece_type == chess.QUEEN and piece.color != (jarvis_color == "white"):
                            current_ply = len(board.move_stack)
                            # Ignore queen moves within 4 plies (2 full moves) of castling
                            if current_ply - last_castle_ply >= 4:
                                opponent_queen_moves.append((move.from_square, move.to_square, current_ply))
                                if len(opponent_queen_moves) > 10:
                                    opponent_queen_moves.pop(0)

                if board.is_game_over():
                    break

                # If it's JARVIS's turn, pick and play a move
                if _is_jarvis_turn(board, jarvis_color):
                    aggression = _detect_aggression(board, jarvis_color, opponent_queen_moves)
                    _jarvis_move(token, game_id, board, engine, next_file, jarvis_color, opponent_name, movetime_ms, aggression)

            # ── chatLine: optional ───────────────────────────────────
            elif etype == "chatLine":
                username = event.get("username", "?")
                text = event.get("text", "")
                if username != jarvis_bot_id:
                    print(f"[Human Chess] Chat from {username}: {text}", flush=True)

    except Exception as e:
        print(f"[Human Chess] Game stream error for {game_id}: {e}", flush=True)


def _is_jarvis_turn(board: chess.Board, jarvis_color: str | None) -> bool:
    if jarvis_color is None:
        return False
    return (board.turn == chess.WHITE) == (jarvis_color == "white")


def _detect_aggression(board: chess.Board, jarvis_color: str,
                        queen_history: list[tuple[int, int, int]]) -> int:
    """
    Determine aggression level:
      0 = Normal
      1 = Endgame (queens off OR low material)
      2 = Annihilation (opponent queen is shuffling/running)
    """
    # Endgame: no queens
    queens = sum(1 for sq in chess.SQUARES
                 if board.piece_at(sq) and board.piece_at(sq).piece_type == chess.QUEEN)
    if queens == 0:
        return 1

    # Endgame: low total material
    total_material = sum(
        ChessmateEngine.PIECE_VALUES.get(board.piece_at(sq).piece_type, 0)
        for sq in chess.SQUARES
        if board.piece_at(sq)
    )
    if total_material < 3000:
        return 1

    # Annihilation: opponent queen shuffling (2+ recent queen moves between same squares)
    # Moves right after castling are ignored (filtered during tracking)
    if len(queen_history) >= 2:
        recent = queen_history[-4:]  # last 4 queen moves
        to_squares = [m[1] for m in recent]
        # If queen is bouncing between 2 or fewer squares, it's a runner
        if len(set(to_squares)) <= 2 and len(to_squares) >= 2:
            return 2

    return 0


def _jarvis_move(token: str, game_id: str, board: chess.Board,
                 engine: ChessmateEngine, next_file: Path,
                 jarvis_color: str, opponent_name: str, movetime_ms: int,
                 aggression: int = 0):
    """Pick JARVIS's move, post it to Lichess, and mirror it on screen."""
    try:
        mode_names = {0: "Normal", 1: "Endgame", 2: "Annihilation"}
        print(f"[Human Chess] Mode: {mode_names.get(aggression, 'Normal')}", flush=True)
        san, thought = engine.decide_move(board.fen(), aggression=aggression, movetime_ms=movetime_ms)
        if not san:
            print("[Human Chess] Engine returned empty move — skipping.", flush=True)
            return

        move = board.parse_san(san)
        uci = move.uci()

        print(f"[Human Chess] J.A.R.V.I.S. plays: {san} ({uci}) — {thought}", flush=True)

        # Post to Lichess first
        if post_move(token, game_id, uci):
            # Mirror on screen
            _send_cmd(next_file, f"move:{san}")
            # Send thought as chat so the human opponent sees JARVIS "thinking"
            if thought:
                post_chat(token, game_id, f"[JARVIS] {thought}")
        else:
            print(f"[Human Chess] Move rejected by Lichess: {uci}", flush=True)

    except Exception as e:
        print(f"[Human Chess] Move decision error: {e}", flush=True)


def _parse_result(event: dict, jarvis_color: str | None) -> str:
    """Convert a Lichess gameState end event to a PGN result string."""
    winner = event.get("winner")
    status = event.get("status", "")
    if winner == "white":
        return "1-0"
    elif winner == "black":
        return "0-1"
    elif status in ("draw", "stalemate", "threefoldRepetition", "insufficientMaterial"):
        return "1/2-1/2"
    return "*"


# ── learn_from_game adapter ───────────────────────────────────────────────
# The engine's learn_from_game expects a list of SAN strings.
# We store chess.Move objects in board.move_stack — so patch the call.

_orig_learn = ChessmateEngine.learn_from_game

def _learn_adapter(self, move_stack, result: str, jarvis_color: str):
    """Accept either a list of SAN strings or chess.Move objects."""
    if move_stack and isinstance(move_stack[0], chess.Move):
        # Replay moves to collect SAN
        board = chess.Board()
        san_list = []
        for m in move_stack:
            try:
                san_list.append(board.san(m))
                board.push(m)
            except Exception:
                break
        move_stack = san_list
    _orig_learn(self, move_stack, result, jarvis_color)

ChessmateEngine.learn_from_game = _learn_adapter


# ── Event loop ─────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Usage: python jarvis_lichess.py <project_root>")
        print("       project_root should contain chessmate_config.json")
        sys.exit(1)

    root = Path(sys.argv[1])
    data_dir   = root / "hobbies" / "human_chess"
    next_file  = data_dir / "human_chess_next.txt"
    config_file = data_dir / "human_chess_config.json"

    if not config_file.exists():
        print(f"[Human Chess] Config not found at {config_file}")
        sys.exit(1)

    cfg = json.loads(config_file.read_text(encoding="utf-8"))

    if not cfg.get("lichess_mode", False):
        print("[Human Chess] lichess_mode is false in chessmate_config.json — set it to true to enable.")
        sys.exit(0)

    token = cfg.get("lichess_token", "").strip()
    if not token or token == "YOUR_LICHESS_API_TOKEN_HERE":
        print("[Human Chess] No API token set. Add your token to chessmate_config.json → 'lichess_token'.")
        sys.exit(1)

    # Verify token and get bot ID
    me = requests.get(
        f"{LICHESS_BASE}/api/account",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    jarvis_bot_id = me.get("id", "")
    if not jarvis_bot_id:
        print("[Human Chess] Could not authenticate. Check your token.")
        sys.exit(1)
    if me.get("title") != "BOT":
        print(f"[Human Chess] Account '{jarvis_bot_id}' is not a BOT account.", flush=True)
        print("[Human Chess] Attempting auto-upgrade...", flush=True)
        upgrade = requests.post(
            f"{LICHESS_BASE}/api/bot/account/upgrade",
            headers={"Authorization": f"Bearer {token}"},
        )
        if upgrade.ok:
            print(f"[Human Chess] Upgrade accepted! Account is now a BOT.", flush=True)
            print(f"[Human Chess] WARNING: This account can never play as a human again.", flush=True)
            # Re-fetch to confirm
            time.sleep(1)
            me = requests.get(
                f"{LICHESS_BASE}/api/account",
                headers={"Authorization": f"Bearer {token}"},
            ).json()
        else:
            print(f"[Human Chess] Auto-upgrade failed: {upgrade.status_code} {upgrade.text}", flush=True)
            print(f"[Human Chess] You can upgrade manually via curl:", flush=True)
            print(f"", flush=True)
            print(f'  curl -X POST https://lichess.org/api/bot/account/upgrade \\', flush=True)
            print(f'    -H "Authorization: Bearer {token}"', flush=True)
            print(f"", flush=True)
            print(f"[Human Chess] Or visit: https://lichess.org/api#tag/Bot/operation/botAccountUpgrade", flush=True)
            sys.exit(1)
    if me.get("title") != "BOT":
        print(f"[Human Chess] Account '{jarvis_bot_id}' is still not a BOT account after upgrade attempt.")
        print(f"[Human Chess] Please upgrade manually with the curl command above.")
        sys.exit(1)

    print(f"[Human Chess] Connected as BOT: {jarvis_bot_id}", flush=True)
    print(f"[Human Chess] Watching for challenges...", flush=True)

    engine = ChessmateEngine(data_dir=data_dir, search_depth=cfg.get("search_depth", 4))
    accept_rated   = cfg.get("lichess_accept_rated", True)
    accept_casual  = cfg.get("lichess_accept_casual", True)
    allowed_speeds = set(cfg.get("lichess_time_controls", ["bullet", "blitz", "rapid"]))
    active_games: set[str] = set()
    max_concurrent = cfg.get("lichess_max_concurrent", 1)

    headers = {"Authorization": f"Bearer {token}"}

    # Stream incoming events
    for event in _stream_ndjson(f"{LICHESS_BASE}/api/stream/event", headers):
        etype = event.get("type")

        if etype == "challenge":
            challenge = event.get("challenge", {})
            cid       = challenge.get("id", "")
            speed     = challenge.get("speed", "")
            rated     = challenge.get("rated", False)
            challenger = challenge.get("challenger", {}).get("id", "?")

            print(f"[Human Chess] Challenge from {challenger}: {speed}, rated={rated}", flush=True)

            # Decide whether to accept
            if len(active_games) >= max_concurrent:
                decline_challenge(token, cid, "later")
                print(f"[Human Chess] Declined (already playing {len(active_games)} game(s)).", flush=True)
            elif rated and not accept_rated:
                decline_challenge(token, cid, "casual")
            elif not rated and not accept_casual:
                decline_challenge(token, cid, "rated")
            elif speed not in allowed_speeds:
                decline_challenge(token, cid, "timeControl")
                print(f"[Human Chess] Declined: {speed} not in allowed time controls.", flush=True)
            else:
                accept_challenge(token, cid)

        elif etype == "gameStart":
            game_id = event.get("game", {}).get("id", "")
            if not game_id:
                continue
            if game_id in active_games:
                continue
            active_games.add(game_id)
            print(f"[Human Chess] Game started: {game_id}", flush=True)

            # Each game runs in its own thread so the event loop keeps accepting challenges
            def run_game(gid=game_id):
                try:
                    play_game(token, gid, jarvis_bot_id, engine, next_file, cfg)
                finally:
                    active_games.discard(gid)
                    print(f"[Human Chess] Game {gid} finished.", flush=True)

            t = threading.Thread(target=run_game, daemon=True)
            t.start()

        elif etype == "gameFinish":
            game_id = event.get("game", {}).get("id", "")
            active_games.discard(game_id)


if __name__ == "__main__":
    main()
