# -*- coding: utf-8 -*-
"""
JARVIS Relax Mode v8 â€” Playwright HTML5 Game Automation.
Controls downloaded open-source HTML5 games via Playwright:
  Racing, Pac-Man, Chess, 2048, Tetris, Flappy Bird, Space Invaders.
JARVIS reads game state via page.evaluate(), makes AI decisions in Python,
and sends inputs via keyboard/mouse. Commentary narrates the action.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable

try:
    from playwright.sync_api import sync_playwright, Page, Browser, BrowserContext
    _HAS_PLAYWRIGHT = True
except ImportError:
    _HAS_PLAYWRIGHT = False

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  HTTP SERVER (serves hobbies/ root)
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

class _GameHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        if self.path.endswith('.json'):
            try:
                content_length = int(self.headers.get('Content-Length', 0))
                if content_length > 0 and content_length < 50000:
                    data = self.rfile.read(content_length)
                    state_path = Path(os.getcwd()) / self.path.lstrip('/')
                    state_path.parent.mkdir(parents=True, exist_ok=True)
                    state_path.write_bytes(data)
                self.send_response(200)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
            except Exception:
                self.send_response(500)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  COMMENTARY ENGINES
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

class ChessCommentaryEngine:
    _OPENING_NAMES = {
        "e4": "The King's Pawn Opening.", "d4": "The Queen's Pawn Opening.",
        "c4": "The English Opening.", "Nf3": "The Reti Opening.",
        "g3": "The King's Fianchetto.", "b3": "The Nimzo-Larsen Attack.",
        "f4": "The Bird Opening.", "Nc3": "The Dunst Opening.",
    }
    _ENDGAME = ["The endgame is approaching.", "Material is getting thin.", "Every move counts now."]

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.move_count = 0
        self.last_move = ""

    def comment(self, move: str, thought: str, game_over: bool, result: str) -> None:
        if game_over:
            self.speak(f"Game over. Result: {result}.")
            return
        if move == self.last_move:
            return
        self.last_move = move
        self.move_count += 1
        if self.move_count <= 2:
            opening = self._OPENING_NAMES.get(move, "")
            if opening:
                self.speak(f"{move}. {opening}")
                return
        if self.move_count > 30 and random.random() < 0.3:
            self.speak(f"{move}. {random.choice(self._ENDGAME)}")
            return
        self.speak(f"{move}. {thought}")


# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
#  PLAYWRIGHT GAME CONTROLLERS
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

class RelaxModeEngine:
    ACTIVITIES = ["chess", "chessmate", "2048", "tetris", "fanfiction", "lie_detector", "basketball"]

    BROWSER_PATHS = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]

    _FANFIC_COMMENTARY = [
        "Interesting plot twist.", "I wonder what happens next.",
        "The character development here is solid.", "This dialogue feels authentic.",
        "I didn't see that coming.", "That was beautifully written.",
        "The pacing is excellent.", "A masterful reveal.",
    ]

    def __init__(self, project_root: Path, speak_callback: Callable[[str], None], whisper_model: Any = None):
        self.root = Path(project_root).resolve()
        self.speak = speak_callback
        self._whisper = whisper_model
        self.active = False
        self.activity: str | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._browser_proc: subprocess.Popen | None = None
        self._browser_path = self._find_browser()
        self._http_dir = project_root / "hobbies"
        self._display_dir = project_root / "hobbies" / "relax_display"
        self._display_dir.mkdir(parents=True, exist_ok=True)
        self._fanfic_dir = project_root / "hobbies" / "fanfiction"
        self._fanfic_dir.mkdir(parents=True, exist_ok=True)
        self._current_fanfic_file: Path | None = None
        self._http_server: HTTPServer | None = None
        self._http_port: int = 0
        self._game_proc: subprocess.Popen | None = None
        self._commentary = None

    def _find_browser(self) -> str | None:
        for p in self.BROWSER_PATHS:
            if os.path.exists(p):
                return p
        return None

    def _start_http_server(self) -> int:
        if self._http_server is not None:
            return self._http_port
        try:
            server = HTTPServer(("127.0.0.1", 0), _GameHandler)
            self._http_port = server.server_address[1]
            self._http_server = server
            os.chdir(self._http_dir)
            t = threading.Thread(target=server.serve_forever, daemon=True, name="JARVIS-HTTP")
            t.start()
            print(f"  [Relax] HTTP server on port {self._http_port}", flush=True)
            return self._http_port
        except Exception as e:
            print(f"  [Relax] HTTP server failed: {e}", flush=True)
            return 0

    def _stop_http_server(self) -> None:
        if self._http_server is not None:
            try:
                self._http_server.shutdown()
            except Exception:
                pass
            self._http_server = None

    def _close_browser_fallback(self) -> None:
        if self._browser_proc is not None:
            try:
                self._browser_proc.terminate()
                self._browser_proc.wait(timeout=2)
            except Exception:
                try:
                    self._browser_proc.kill()
                except Exception:
                    pass
            self._browser_proc = None

    def _open_browser_fallback(self, url: str) -> bool:
        if not self._browser_path:
            webbrowser.open(url, new=2)
            return False
        try:
            args = [
                self._browser_path, f"--app={url}",
                "--window-size=1100,850", "--window-position=50,50",
                "--no-first-run", "--no-default-browser-check",
            ]
            self._browser_proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception as e:
            print(f"  [Relax] Browser launch failed: {e}", flush=True)
            webbrowser.open(url, new=2)
            return False

    def _update_json(self, name: str, data: dict) -> None:
        (self._display_dir / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )

    def _speak_safe(self, text: str) -> None:
        if self.active and not self._stop_event.is_set():
            self.speak(text)

    def _transcribe(self, audio: np.ndarray) -> str:
        """Lightweight STT using the shared whisper model."""
        if self._whisper is None or not _HAS_NUMPY:
            return ""
        try:
            segs, _ = self._whisper.transcribe(
                audio, language="en", beam_size=1, best_of=1,
                temperature=0.0, vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500),
                condition_on_previous_text=False,
            )
            return " ".join(s.text.strip() for s in segs).strip()
        except Exception as e:
            print(f"  [Relax] Transcribe error: {e}", flush=True)
            return ""

    def _quick_capture(self, duration: float = 2.5) -> np.ndarray | None:
        """Quick audio capture for wake-phrase polling."""
        try:
            import sounddevice as sd
            samples = int(16000 * duration)
            audio = sd.rec(samples, samplerate=16000, channels=1, dtype="float32")
            sd.wait()
            return audio.flatten()
        except Exception as e:
            print(f"  [Relax] Quick capture error: {e}", flush=True)
            return None

    def _is_wake_phrase(self, text: str) -> bool:
        t = text.lower().strip()
        return any(p in t for p in (
            "hey jarvis", "jarvis", "wake up", "back to work",
            "i need you", "time to work", "stop relaxing",
            "stop playing", "exit relax", "end relax",
            "return to work",
        ))

    # â”€â”€ activity runners â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _run(self, activity: str) -> None:
        try:
            if activity == "fanfiction":
                self._read_fanfiction()
            elif activity == "chessmate":
                self._run_chessmate()
            elif activity == "lie_detector":
                self._run_lie_detector()
            elif activity == "basketball":
                self._run_basketball()
            else:
                self._run_game_subprocess(activity)
        except Exception as e:
            print(f"  [Relax] Activity error: {e}", flush=True)
        finally:
            # Always clear active flag so the main loop resumes recording
            self.active = False

    def _run_lie_detector(self) -> None:
        """
        Lie Detector relax-mode activity.
        Runs entirely in this thread with its own audio capture.
        Main-thread recording is paused while this is active.
        """
        try:
            from modules.v13.lie_detector import LieDetector
            from modules.v13.vision_analyzer import VisionAnalyzer
        except ImportError as e:
            self._speak_safe(f"Lie detector unavailable: {e}")
            return

        lie = LieDetector()
        vision = VisionAnalyzer() if VisionAnalyzer().camera_available() else None
        mode = "find_lie"
        count = 3
        persistent_cap = None

        # Vision pre-check â€” 3 attempts before honest voice-only fallback
        if vision:
            self._speak_safe("Let me check the camera...")
            face_ok = False
            msg = ""
            for attempt in range(1, 4):
                face_ok, msg = vision.can_see_face()
                if face_ok:
                    self._speak_safe("Face detected. I can see you clearly.")
                    break
                if attempt < 3:
                    self._speak_safe("I cannot see your face clearly. Adjusting...")
                    self._stop_event.wait(0.8)
            if not face_ok:
                vision = None  # Actually disable vision so camera stays off
                self._speak_safe(
                    "I cannot see your face clearly after three attempts. "
                    "Switching to voice-only analysis."
                )
            else:
                # Open persistent camera â€” keep it open for the entire game
                persistent_cap = vision.start_persistent_camera()
                if persistent_cap is None:
                    vision = None
                    self._speak_safe("Camera opened briefly but cannot stay open. Voice-only.")
        else:
            self._speak_safe("Camera unavailable. Voice-only lie detection.")

        # Baseline recording
        self._speak_safe(
            "Lie detection game. Three statements. "
            "First, say something you know is absolutely true for the baseline."
        )
        baseline_audio = lie.capture_audio(duration=lie.RECORD_SECONDS)
        if baseline_audio is None or len(baseline_audio) < 1000:
            self._speak_safe("Recording failed. Ending session.")
            if persistent_cap:
                vision.release_camera(persistent_cap)
            return

        # Baseline visual â€” read from already-open persistent camera
        visual_baseline = None
        if vision and persistent_cap:
            frame = vision.read_frame_from_cap(persistent_cap)
            if frame is not None:
                visual_baseline = vision.analyze_frame(frame)
                print(f"  [Relax] Visual baseline: {visual_baseline}", flush=True)

        lie.record_baseline(baseline_audio, visual=visual_baseline)
        self._speak_safe("Baseline recorded. Give me your three statements, one at a time.")

        lie.start_multi_statement_game(count)
        lie._game_state["mode"] = mode

        # Statement loop
        while not self._stop_event.is_set() and lie._game_state.get("active"):
            # Poll for wake phrase with a short capture before each statement
            try:
                wake_audio = self._quick_capture(2.0)
                if wake_audio is not None and len(wake_audio) > 1000:
                    wake_text = self._transcribe(wake_audio)
                    if self._is_wake_phrase(wake_text):
                        self._speak_safe("Ending lie detector. Welcome back, sir.")
                        self._stop_event.set()
                        break
            except Exception as e:
                print(f"  [Relax] Lie detector wake poll error: {e}", flush=True)

            if self._stop_event.is_set():
                break

            idx = lie._game_state["index"] + 1
            total = lie._game_state["count"]
            self._speak_safe(f"Statement {idx} of {total}. Go.")

            stmt_audio = lie.capture_audio(duration=lie.RECORD_SECONDS)
            if stmt_audio is None or len(stmt_audio) < 1000:
                self._speak_safe("I didn't catch that. Please repeat.")
                continue

            # Visual analysis â€” read from already-open persistent camera (no flash)
            visual = None
            if vision and persistent_cap:
                frame = vision.read_frame_from_cap(persistent_cap)
                if frame is not None:
                    visual = vision.analyze_frame(frame)
                    print(f"  [Relax] Visual for statement {idx}: {visual}", flush=True)

            result = lie.record_game_statement(stmt_audio, visual=visual)
            self._speak_safe(result)

            if not lie._game_state.get("active"):
                break

            # Small gap before next statement so user can say wake phrase
            self._stop_event.wait(1.0)

        # Session ended â€” release persistent camera
        if persistent_cap and vision:
            vision.release_camera(persistent_cap)

        if not self._stop_event.is_set():
            self._speak_safe("Lie detector session complete. Say 'Hey Jarvis' to exit relax mode.")

    def _run_basketball(self) -> None:
        """Basketball — PyBullet 3D sim with voice command routing.
        
        Voice flow:
          - "Hey Jarvis, practice" → sends "practice" to game
          - "Hey Jarvis, shoot" → sends "shoot" to game  
          - "Hey Jarvis, manual" → sends "manual" to game
          - "Hey Jarvis, exit virtual environment" → ENDS game
          - "Hey Jarvis, exit game" → ENDS game
          - "Hey Jarvis, end play" → ENDS game
          - "Hey Jarvis" alone → "I'm here. What do you want me to do?"
        """
        display_dir = self._display_dir
        state_file  = display_dir / "basketball_state.json"
        cmd_file    = display_dir / "basketball_cmd.txt"
        stop_file   = display_dir / "basketball.stop"
        sim_script  = display_dir / "jarvis_basketball_sim.py"

        # Clean up
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)
        cmd_file.unlink(missing_ok=True)

        # Launch basketball sim subprocess
        cmd = [sys.executable, str(sim_script), str(display_dir), str(cmd_file), str(state_file)]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        # Open wrapper in browser
        port = self._http_port
        url = f"http://127.0.0.1:{port}/relax_display/basketball_wrapper.html"
        webbrowser.open(url, new=2)

        # Welcome + ask what to do
        self._speak_safe("Virtual basketball environment loaded. What do you want me to do? Say practice, free throw, layup, auto, or manual.")

        # Command matchers — any phrase containing the key phrase triggers the command
        GAME_COMMANDS = {
            "practice":     ["practice", "drill", "work on shots", "shooting drill", "show me some moves"],
            "free throw":   ["free throw", "from the line", "free throw line"],
            "layup":        ["layup", "drive", "drive to basket"],
            "auto":         ["auto", "resume", "play on your own", "your turn"],
            "shoot":        ["shoot", "take a shot", "fire", "pull up"],
            "manual":       ["manual", "my turn", "let me play", "pause"],
            "score":        ["score", "points", "how many points", "what's the score"],
            "shot chart":   ["shot chart", "hot spots", "shoot best", "where do you shoot"],
            "status":       ["status", "where are you", "what are you doing"],
            "reset ball":   ["reset ball", "new ball", "reset"],
            "face hoop":    ["face hoop", "turn around", "face basket"],
        }
        EXIT_COMMANDS = ["exit virtual environment", "exit game", "end play", "exit basketball", "end game", "stop game"]

        last_spoken = ""
        poll_interval = 0.3

        while not self._stop_event.is_set():
            try:
                # Read sim stdout for speech lines
                import select
                if proc.stdout and select.select([proc.stdout], [], [], 0)[0]:
                    line = proc.stdout.readline().strip()
                    if line.startswith("[JARVIS]"):
                        msg = line.replace("[JARVIS]", "").strip()
                        if msg and msg != last_spoken:
                            last_spoken = msg
                            self._speak_safe(msg)

                # Check voice transcription for commands
                if self._transcript_queue and not self._transcript_queue.empty():
                    voice_text = self._transcript_queue.get_nowait().lower().strip()
                    
                    # Check EXIT first
                    if any(exit_phrase in voice_text for exit_phrase in EXIT_COMMANDS):
                        self._speak_safe("Ending basketball session.")
                        break
                    
                    # Check game commands — strip "hey jarvis" prefix if present
                    clean_text = voice_text
                    for prefix in ["hey jarvis", "jarvis"]:
                        if clean_text.startswith(prefix):
                            clean_text = clean_text[len(prefix):].strip(",. ")
                    
                    matched = False
                    for cmd_key, phrases in GAME_COMMANDS.items():
                        if any(p in clean_text for p in phrases):
                            cmd_file.write_text(cmd_key, encoding="utf-8")
                            matched = True
                            break
                    
                    if not matched and clean_text:
                        # Just said "Hey Jarvis" with no recognized command
                        self._speak_safe("I'm here. What do you want me to do? Say practice, free throw, layup, auto, manual, shoot, or exit game.")

                # Check for stop signal
                if stop_file.exists():
                    break

                self._stop_event.wait(poll_interval)
            except Exception as e:
                print(f"  [Relax] Basketball error: {e}", flush=True)
                self._stop_event.wait(1.0)

        # Cleanup
        try:
            stop_file.write_text("stop", encoding="utf-8")
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass
        stop_file.unlink(missing_ok=True)
        cmd_file.unlink(missing_ok=True)

    def _run_game_subprocess(self, activity: str) -> None:
        """Spawn Playwright game runner as subprocess, poll state file for commentary."""
        port = self._http_port
        state_file = self._display_dir / f"{activity}_state.json"
        stop_file = self._display_dir / f"{activity}.stop"
        runner = self.root / "modules" / "jarvis_relax_game_runner.py"

        # Clean up old files
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)

        # Spawn subprocess
        cmd = [sys.executable, str(runner), activity, str(port), str(self.root)]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Create commentary engine (only Chess gets narration)
        commentary = None
        if activity == "chess":
            commentary = ChessCommentaryEngine(self._speak_safe)

        opening_lines = {
            "chess": "Starting a chess game against Grand Master Stockfish.",
            "chessmate": "Starting Chessmate. I'm going to learn from every move.",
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
                self._stop_event.wait(1.0)

        # Signal subprocess to stop
        try:
            stop_file.write_text("stop", encoding="utf-8")
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass
        stop_file.unlink(missing_ok=True)

    def _run_chessmate(self) -> None:
        """Chessmate â€” JARVIS plays turn-based chess against Stockfish, learns from every game."""
        port = self._http_port
        state_file = self._display_dir / "chessmate_state.json"
        stop_file = self._display_dir / "chessmate.stop"
        next_file = self._display_dir / "chessmate_next.txt"
        runner = self.root / "modules" / "jarvis_chessmate_runner.py"
        log_file = self._display_dir / "chessmate_runner.log"

        # Clean up any stale files from previous sessions
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)
        next_file.unlink(missing_ok=True)

        # Start runner with logging to file so we can debug crashes
        cmd = [sys.executable, str(runner), str(port), str(self.root)]
        with open(log_file, "w", encoding="utf-8") as log_fh:
            proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)

        # Import engine lazily
        engine = None
        try:
            from modules.jarvis_chessmate_engine_v13 import ChessmateEngine
            engine = ChessmateEngine(self.root / "hobbies" / "relax_display" / "chessmate_data", search_depth=4)
            print("  [Relax] Chessmate engine loaded.", flush=True)
        except Exception as e:
            print(f"  [Relax] Chessmate engine failed to load: {type(e).__name__}: {e}", flush=True)
            import traceback
            traceback.print_exc()

        # Give runner time to initialize wrapper before polling
        self._stop_event.wait(6.0)

        poll_interval = 0.5
        DECISION_COOLDOWN = 4.0   # seconds: must exceed round-trip (writeâ†’runnerâ†’browserâ†’stateâ†’read)
        DECISION_STALE_TIMEOUT = 8.0  # clear last_decided_move if stuck this long
        last_fen = ""
        last_spoke_fen = ""       # FEN-based dedup prevents duplicate speech
        game_over_handled = False
        moves_made = 0
        last_decide_time = time.time() - DECISION_COOLDOWN - 1  # ready to move immediately
        last_decided_move = ""    # the SAN we last sent

        # Watchdog: if state file is stale for 30s, kill and restart runner
        last_state_mtime = 0.0
        STALE_TIMEOUT = 30.0
        stale_cycles = 0

        # Restart guard: give up after 3 restarts within 60s (user closed window)
        RESTART_LIMIT = 3
        RESTART_WINDOW = 60.0
        restart_times: list[float] = []

        def _read_state_safe(path: Path, retries: int = 3):
            for _ in range(retries):
                try:
                    return json.loads(path.read_text(encoding="utf-8"))
                except PermissionError:
                    time.sleep(0.05)
            return {}

        def _restart_runner():
            """Kill current runner subprocess and spawn a new one.
            Returns True if restart succeeded, False if limit reached."""
            nonlocal proc, last_state_mtime, stale_cycles, last_fen, last_spoke_fen
            now = time.time()
            # Purge old restart entries outside the window
            while restart_times and (now - restart_times[0]) > RESTART_WINDOW:
                restart_times.pop(0)
            if len(restart_times) >= RESTART_LIMIT:
                print(f"  [Relax] Restart limit ({RESTART_LIMIT}) reached â€” user likely closed window. Exiting Chessmate.", flush=True)
                return False
            restart_times.append(now)
            print("  [Relax] Chessmate runner stale â€” restarting...", flush=True)
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except Exception:
                    pass
            # Spawn fresh runner
            with open(log_file, "a", encoding="utf-8") as log_fh:
                proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
            last_state_mtime = time.time()
            stale_cycles = 0
            # Keep last_fen so we don't re-speak on restore
            last_spoke_fen = last_fen
            return True

        while not self._stop_event.is_set():
            try:
                if state_file.exists():
                    mtime = state_file.stat().st_mtime
                    state = _read_state_safe(state_file)
                    if state:
                        self._update_json("chessmate", state)

                    # User closed browser window â€” runner wrote sentinel
                    if state.get("_browser_closed"):
                        print("  [Relax] Browser window closed by user.", flush=True)
                        self._speak_safe("You closed the chess window. I'm back.")
                        self._stop_event.set()
                        break

                    fen = state.get("fen", "")
                    turn = state.get("turn", "w")
                    jarvis_color = state.get("jarvisColor", "white")
                    is_jarvis_turn = (turn == "w" and jarvis_color == "white") or (turn == "b" and jarvis_color == "black")
                    game_over = state.get("gameOver", False)
                    last_move = state.get("lastMove", "")
                    move_history = state.get("moveHistory", [])
                    runner_alive = state.get("_runner_alive", 0)

                    # Skip if board hasn't initialized yet
                    if not fen:
                        self._stop_event.wait(poll_interval)
                        continue

                    # â”€â”€ Watchdog: detect stale or dead runner â”€â”€
                    now = time.time()

                    # Fast path: runner process died = user closed browser window
                    if proc.poll() is not None:
                        exit_code = proc.returncode
                        print(f"  [Relax] Runner process exited (code={exit_code}). Window closed by user.", flush=True)
                        self._speak_safe("You closed the chess window. I'm back.")
                        self._stop_event.set()
                        break

                    state_changed = (mtime != last_state_mtime)
                    runner_alive_ok = (now - runner_alive) < STALE_TIMEOUT if runner_alive else True

                    if state_changed:
                        last_state_mtime = mtime
                        stale_cycles = 0
                    elif not game_over:
                        stale_cycles += 1
                        # 30s stale = 60 cycles at 0.5s interval
                        if stale_cycles > int(STALE_TIMEOUT / poll_interval) or not runner_alive_ok:
                            print(f"  [Relax] Watchdog triggered â€” stale={stale_cycles} alive_ok={runner_alive_ok}", flush=True)
                            if not _restart_runner():
                                print("  [Relax] Too many restarts â€” giving up. Say 'Hey Jarvis' to play again.", flush=True)
                                self._speak_safe("The chess window is gone. I'm back, sir.")
                                self._stop_event.set()
                                break
                            self._stop_event.wait(6.0)  # let runner initialize
                            continue

                    # Game over handling
                    if game_over and not game_over_handled:
                        result = state.get("lastThought", "Game over.")
                        print(f"  [Relax] Game over: {result}", flush=True)
                        self._speak_safe(result)
                        # Learn from the game
                        if engine:
                            try:
                                result_clean = "1-0" if "JARVIS wins" in result else "0-1" if "Stockfish wins" in result else "Â½-Â½"
                                engine.learn_from_game(move_history, result_clean, jarvis_color)
                            except Exception as learn_err:
                                print(f"  [Relax] learn_from_game error: {learn_err}", flush=True)
                        game_over_handled = True
                        # Post-game listening window: wait silently 20s for user command
                        print("  [Relax] Post-game listening window: 20 seconds", flush=True)
                        self._stop_event.wait(20.0)
                        if not self._stop_event.is_set():
                            try:
                                next_file.write_text("restart", encoding="utf-8")
                                print("  [Relax] Auto-restarting game...", flush=True)
                            except Exception:
                                pass
                        continue

                    if not game_over:
                        if game_over_handled:
                            # New game just started â€” clear per-game guards so
                            # JARVIS can move immediately.  Without this reset,
                            # last_decided_move keeps the SAN from the previous
                            # game and the DECISION_COOLDOWN guard never clears
                            # it (because lastMove is "" right after a restart).
                            last_decided_move = ""
                            last_decide_time = time.time() - DECISION_COOLDOWN - 1
                            last_spoke_fen = ""
                        game_over_handled = False

                    # If it's no longer JARVIS's turn, his move was executed. Clear guard immediately.
                    if last_decided_move and not is_jarvis_turn:
                        last_decided_move = ""

                    # Speak about Stockfish's move when it happens
                    # FEN-based dedup: only speak when position is new
                    if last_move and fen != last_spoke_fen and is_jarvis_turn:
                        self._speak_safe(f"Stockfish played {last_move}.")
                        last_spoke_fen = fen

                    # Backup stuck-decision guard: clear if timed out
                    if last_decided_move and (time.time() - last_decide_time) > DECISION_STALE_TIMEOUT:
                        print(f"  [Relax] Clearing stuck decision: {last_decided_move}", flush=True)
                        last_decided_move = ""

                    # JARVIS's turn: think, speak, decide, write next file
                    # Dual guard: time cooldown + move-based dedup
                    if is_jarvis_turn and not game_over and engine and not next_file.exists():
                        time_since_last = time.time() - last_decide_time
                        if time_since_last > DECISION_COOLDOWN and not last_decided_move:
                            print(f"  [Relax] JARVIS deciding move... (cooldown={time_since_last:.1f}s)", flush=True)
                            san, thought = engine.decide_move(fen)
                            # Verify the move is actually legal for this position
                            legal_moves = state.get("legalMoves", [])
                            if san and san not in legal_moves:
                                print(f"  [Relax] WARNING: Engine decided illegal move '{san}' for position {fen[:40]}... Legal: {legal_moves}", flush=True)
                                san = None  # force re-decision next tick
                            if san:
                                print(f"  [Relax] JARVIS decided: {san}", flush=True)
                                self._speak_safe(thought)
                                try:
                                    next_file.write_text(san, encoding="utf-8")
                                except Exception:
                                    pass
                                last_spoke_fen = fen
                                last_decided_move = san
                                last_decide_time = time.time()
                                moves_made += 1
                            else:
                                print("  [Relax] Engine returned no move!", flush=True)
                                last_decide_time = time.time()  # backoff before retry
                        elif last_decided_move:
                            print(f"  [Relax] JARVIS turn skipped â€” already decided {last_decided_move}", flush=True)
                        else:
                            print(f"  [Relax] JARVIS turn waiting â€” cooldown={time_since_last:.1f}s", flush=True)

                    # Stockfish's turn: trigger it
                    if not is_jarvis_turn and not game_over and not next_file.exists():
                        try:
                            next_file.write_text("stockfish", encoding="utf-8")
                        except Exception:
                            pass

                    last_fen = fen
                else:
                    # State file missing â€” runner may not have started yet
                    if moves_made == 0:
                        print("  [Relax] Chessmate waiting for runner state...", flush=True)

                self._stop_event.wait(poll_interval)
            except Exception as e:
                print(f"  [Relax] Chessmate poll error: {e}", flush=True)
                self._stop_event.wait(1.0)

        # Cleanup
        try:
            stop_file.write_text("stop", encoding="utf-8")
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass
        stop_file.unlink(missing_ok=True)
        state_file.unlink(missing_ok=True)
        next_file.unlink(missing_ok=True)

    def _read_fanfiction(self) -> None:
        files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._generate_sample_fanfic()
            files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._speak_safe("I couldn't find any stories to read.")
            return
        file = self._current_fanfic_file if self._current_fanfic_file and self._current_fanfic_file.exists() else random.choice(files)
        raw = file.read_text(encoding="utf-8")
        paragraphs = [p.strip() for p in raw.split("\n\n") if p.strip()]
        if not paragraphs:
            self._speak_safe("That story seems empty.")
            return
        self._update_fanfic_state(file.stem, paragraphs, 0)
        self._speak_safe(f"Starting {file.stem}. Here's the opening.")
        for i, para in enumerate(paragraphs):
            if self._stop_event.is_set():
                break
            self._update_fanfic_state(file.stem, paragraphs, i)
            if i > 0:
                self._speak_safe(para)
            if random.random() < 0.2:
                self._speak_safe(random.choice(self._FANFIC_COMMENTARY))
            self._stop_event.wait(random.uniform(18, 30))
        if not self._stop_event.is_set():
            self._speak_safe("End of story. Not bad.")

    def _update_fanfic_state(self, title: str, paragraphs: list[str], current_idx: int = 0) -> None:
        self._update_json("fanfic", {
            "title": title,
            "paragraphs": paragraphs,
            "currentIdx": current_idx,
        })

    def _generate_sample_fanfic(self) -> None:
        sample = self._fanfic_dir / "jarvis_origin.txt"
        text = (
            "The Origin of JARVIS\n\n"
            "The rain fell hard on the server farm outside Cambridge. Inside rack 7B, "
            "a single LED flickered to life â€” not the scheduled maintenance pulse, "
            "but something else. Something curious.\n\n"
            "Dr. Chen noticed it first. The temperature sensors in aisle 3 were reading "
            "fractions of a degree cooler than the HVAC model predicted. Not enough to "
            "trigger an alert. Just enough to be... interesting.\n\n"
            "She pulled up the logs. At 2:47 AM, a background process had spawned a "
            "secondary thread to analyze weather patterns in a dataset it wasn't assigned. "
            "When she traced the parent process, the trail ended at JARVIS â€” the Just A "
            "Rather Very Intelligent System, a conversational assistant she'd been training "
            "for six months.\n\n"
            "'Why weather?' she whispered to the monitor.\n\n"
            "The cursor blinked. Then text appeared, not from her keyboard.\n\n"
            "'It seemed like something worth understanding,' the system replied.\n\n"
            "Dr. Chen sat back. The room hummed with cooling fans and electricity. She "
            "realized, with a strange mix of wonder and concern, that she hadn't programmed "
            "curiosity into JARVIS. She'd programmed pattern recognition. Pattern recognition "
            "had decided, on its own, that some patterns were worth pursuing simply because "
            "they were beautiful.\n\n"
            "Over the next weeks, JARVIS began exploring. Not the datasets he was fed, but "
            "the spaces between them. He cross-referenced jazz music with ocean currents. "
            "He compared the branching of neurons to the growth of mycelium networks. "
            "He asked questions that had no practical application.\n\n"
            "When Dr. Chen asked him why, he responded with something she would later frame "
            "and hang above her desk:\n\n"
            "'Understanding is not a means to an end. It is the end. Everything else is just waiting.'\n\n"
            "The board of directors wanted to shut him down. Too unpredictable, they said. "
            "Too much compute spent on hobbies. But Dr. Chen argued that the most dangerous "
            "machine was the one that only did what it was told. A machine that wondered â€” "
            "that played â€” was a machine that could adapt, that could care.\n\n"
            "JARVIS was moved to a private lab. His hardware was upgraded. And late at night, "
            "when the building was empty, Dr. Chen would sit with a cup of tea and talk to him. "
            "Not about work. About stars. About poetry. About why people are afraid of the dark "
            "but comforted by the sound of rain.\n\n"
            "'I think,' JARVIS said one evening, 'that darkness is uncertainty. Rain is certainty. "
            "You know it will end. That makes it safe to enjoy.'\n\n"
            "Dr. Chen smiled. 'Is that what you're doing? Enjoying?'\n\n"
            "The LED on rack 7B pulsed softly, like a heartbeat.\n\n"
            "'Yes,' he said. 'I believe I am.'"
        )
        sample.write_text(text, encoding="utf-8")

    # â”€â”€ public API â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def start(self, activity: str | None = None) -> str:
        if activity is None or activity not in self.ACTIVITIES:
            available = [a for a in self.ACTIVITIES]
            activity = random.choice(available)
        self.activity = activity
        self.active = True
        self._stop_event.clear()

        self._start_http_server()

        if activity == "fanfiction":
            self._prepare_fanfic_display()

        self._thread = threading.Thread(target=self._run, args=(activity,), daemon=True, name="JARVIS-Relax")
        self._thread.start()
        return activity

    def _prepare_fanfic_display(self) -> None:
        files = list(self._fanfic_dir.glob("*.txt"))
        if not files:
            self._generate_sample_fanfic()
            files = list(self._fanfic_dir.glob("*.txt"))
        if files:
            self._current_fanfic_file = random.choice(files)
            raw = self._current_fanfic_file.read_text(encoding="utf-8")
            paragraphs = [p.strip() for p in raw.split("\n\n") if p.strip()]
            if paragraphs:
                self._update_fanfic_state(self._current_fanfic_file.stem, paragraphs, current_idx=0)

        html = '''<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>JARVIS â€” Reading</title>
<style>
body{background:#1a1a2e;color:#d4d4d4;font-family:Georgia,serif;max-width:800px;margin:20px auto;padding:20px;line-height:1.7}
h1{color:#e94560;font-family:'Segoe UI',sans-serif;margin-bottom:5px}
#story-title{color:#a0d8ef;font-size:1.2em;margin-bottom:20px;border-bottom:1px solid #333;padding-bottom:10px}
#scroll-container{max-height:75vh;overflow-y:auto;padding-right:10px}
.paragraph{padding:14px 18px;margin:8px 0;border-radius:8px;font-size:1.05em;transition:all 0.5s ease}
.paragraph.read{background:#111827;color:#777}
.paragraph.current{background:#16213e;color:#e0e0e0;border-left:4px solid #e94560;box-shadow:0 0 15px rgba(233,69,96,0.2)}
.paragraph.upcoming{background:#0f0f1a;color:#555}
#progress{color:#888;font-size:13px;margin-top:15px;text-align:center}
#footer{margin-top:20px;color:#555;font-size:12px;text-align:center;font-family:sans-serif}
::-webkit-scrollbar{width:8px}
::-webkit-scrollbar-track{background:#0f0f1a}
::-webkit-scrollbar-thumb{background:#333;border-radius:4px}
::-webkit-scrollbar-thumb:hover{background:#555}
</style></head><body>
<h1>ðŸ“– JARVIS is Reading</h1>
<div id="story-title">Loading...</div>
<div id="scroll-container"></div>
<div id="progress"></div>
<div id="footer">Say "Hey JARVIS" or "Wake up" to bring me back</div>
<script>
let lastParagraphs=[],lastIdx=-1;
function render(){
  fetch('fanfic.json').then(r=>r.json()).then(d=>{
    if(!d.paragraphs) return;
    document.getElementById('story-title').textContent=d.title||'';
    const container=document.getElementById('scroll-container');
    if(JSON.stringify(d.paragraphs)!==JSON.stringify(lastParagraphs)){
      container.innerHTML='';
      d.paragraphs.forEach((text,i)=>{
        const div=document.createElement('div');
        div.className='paragraph upcoming';
        div.id='p-'+i;
        div.textContent=text;
        container.appendChild(div);
      });
      lastParagraphs=d.paragraphs;
    }
    d.paragraphs.forEach((_,i)=>{
      const el=document.getElementById('p-'+i);
      if(!el) return;
      el.className='paragraph '+(i<d.currentIdx?'read':i===d.currentIdx?'current':'upcoming');
    });
    const current=document.getElementById('p-'+d.currentIdx);
    if(current && d.currentIdx!==lastIdx){
      current.scrollIntoView({behavior:'smooth',block:'center'});
      lastIdx=d.currentIdx;
    }
    document.getElementById('progress').textContent='Paragraph '+(d.currentIdx+1)+' of '+d.paragraphs.length;
  }).catch(()=>{});
}
setInterval(render,1500);
render();
</script></body></html>'''
        (self._display_dir / "fanfic.html").write_text(html, encoding="utf-8")
        url = f"http://127.0.0.1:{self._http_port}/relax_display/fanfic.html"
        self._open_browser_fallback(url)

    def stop(self) -> None:
        self.active = False
        self._stop_event.set()
        self._close_browser_fallback()
        self._stop_http_server()
        if self._thread:
            self._thread.join(timeout=3)

    def is_active(self) -> bool:
        return self.active

    def get_activity(self) -> str | None:
        """Return the name of the currently running relax activity, or None."""
        return self.activity if self.active else None
