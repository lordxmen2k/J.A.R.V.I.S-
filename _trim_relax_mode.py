#!/usr/bin/env python
"""Trim jarvis_relax_mode.py to only 2048, Tetris, Chess, Fan Fiction."""
import re
from pathlib import Path

f = Path("modules/jarvis_relax_mode.py")
text = f.read_text(encoding="utf-8")

# 1. Update ACTIVITIES
text = text.replace(
    'ACTIVITIES = ["racing", "pacman", "chess", "2048", "tetris", "flappybird", "spaceinvaders", "fanfiction"]',
    'ACTIVITIES = ["chess", "2048", "tetris", "fanfiction", "basketball"]')

# 2. Remove F1CommentaryEngine class
pattern = r'class F1CommentaryEngine:.*?class PacManCommentaryEngine:'
text = re.sub(pattern, 'class PacManCommentaryEngine:', text, flags=re.DOTALL)

# 3. Remove PacManCommentaryEngine class
pattern = r'class PacManCommentaryEngine:.*?class ChessCommentaryEngine:'
text = re.sub(pattern, 'class ChessCommentaryEngine:', text, flags=re.DOTALL)

# 4. Remove GenericCommentaryEngine class
pattern = r'class GenericCommentaryEngine:.*?# ══════════════════════════════════════════════════════════════════════════════\n#  PLAYWRIGHT GAME CONTROLLERS'
text = re.sub(pattern, '# ══════════════════════════════════════════════════════════════════════════════\n#  PLAYWRIGHT GAME CONTROLLERS', text, flags=re.DOTALL)

# 5. Remove all old game controller classes (RacingGame through SpaceInvadersGame)
# Keep only the base class, then remove from RacingGame through the class before TwoZeroFourEightGame
pattern = r'class RacingGame\(PlaywrightGameBase\):.*?class TwoZeroFourEightGame\(PlaywrightGameBase\):'
text = re.sub(pattern, 'class TwoZeroFourEightGame(PlaywrightGameBase):', text, flags=re.DOTALL)

# 6. Remove the remaining game controller classes (TwoZeroFourEightGame, TetrisGame, ChessGame)
# Actually we don't need ANY of the PlaywrightGameBase subclasses since we use subprocess runner now.
# But let's be safe and just remove them all including the base class.
pattern = r'class PlaywrightGameBase:.*?class RelaxModeEngine:'
text = re.sub(pattern, 'class RelaxModeEngine:', text, flags=re.DOTALL)

# 7. Rewrite _run_game_subprocess commentary logic
old_logic = '''        # Create commentary engine
        if activity == "racing":
            commentary = F1CommentaryEngine(self._speak_safe)
        elif activity == "pacman":
            commentary = PacManCommentaryEngine(self._speak_safe)
        elif activity == "chess":
            commentary = ChessCommentaryEngine(self._speak_safe)
        else:
            commentary = GenericCommentaryEngine(self._speak_safe, activity)

        opening_lines = {
            "racing": "And we're off! The lights are out and JARVIS is away!",
            "pacman": "Starting Pac-Man. Let's clear this maze.",
            "chess": "Starting a chess game against myself.",
            "2048": "Let's crunch some numbers. Target: 2048.",
            "tetris": "Tetris time. Let's stack some blocks.",
            "flappybird": "Flappy Bird. Simple game, impossible bird.",
            "spaceinvaders": "Space Invaders. Protect the Earth.",
        }
        self._speak_safe(opening_lines.get(activity, "Starting a game."))

        last_commentary_time = 0.0
        last_score = 0
        poll_interval = 0.3

        while not self._stop_event.is_set():
            try:
                if state_file.exists():
                    state = json.loads(state_file.read_text(encoding="utf-8"))
                    self._update_json(activity, state)

                    if state.get("gameOver"):
                        if activity == "chess":
                            commentary.comment("", "", True, state.get("result", "*"))
                        else:
                            self._speak_safe(f"Game over. Final score: {state.get('score', 0)}.")
                        self._stop_event.wait(5.0)
                        break

                    now = time.time()
                    action = state.get("action", "")
                    if activity == "racing":
                        commentary.comment(action, state)
                    elif activity == "pacman":
                        commentary.comment(action, state)
                    elif activity == "chess":
                        commentary.comment(state.get("move", ""), state.get("thought", ""), False, "*")
                    elif now - last_commentary_time >= 8:
                        commentary.comment(state)
                        last_commentary_time = now

                    # Score milestone commentary for generic games
                    score = state.get("score", 0)
                    milestones = [100, 500, 1000, 2000, 5000, 10000]
                    for m in milestones:
                        if last_score < m <= score:
                            self._speak_safe(f"Score: {score}.")
                            break
                    last_score = score

                self._stop_event.wait(poll_interval)
            except Exception as e:
                print(f"  [Relax] Game poll error: {e}", flush=True)
                self._stop_event.wait(1.0)'''

new_logic = '''        # Create commentary engine (only Chess gets narration)
        commentary = None
        if activity == "chess":
            commentary = ChessCommentaryEngine(self._speak_safe)

        opening_lines = {
            "chess": "Starting a chess game against myself.",
        }
        if activity in opening_lines:
            self._speak_safe(opening_lines[activity])

        poll_interval = 0.3

        while not self._stop_event.is_set():
            try:
                if state_file.exists():
                    state = json.loads(state_file.read_text(encoding="utf-8"))
                    self._update_json(activity, state)

                    if state.get("gameOver"):
                        if activity == "chess" and commentary:
                            commentary.comment("", "", True, state.get("result", "*"))
                        self._stop_event.wait(5.0)
                        break

                    # Only Chess gets play-by-play commentary
                    if activity == "chess" and commentary:
                        move = state.get("move", "")
                        thought = state.get("thought", "")
                        if move:
                            commentary.comment(move, thought, False, "*")

                self._stop_event.wait(poll_interval)
            except Exception as e:
                print(f"  [Relax] Game poll error: {e}", flush=True)
                self._stop_event.wait(1.0)'''

text = text.replace(old_logic, new_logic)

f.write_text(text, encoding="utf-8")
print("Trimmed relax_mode file.")

import py_compile
py_compile.compile(str(f), doraise=True)
print("COMPILES OK")
print("Size:", f.stat().st_size, "bytes")
