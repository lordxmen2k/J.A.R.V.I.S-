# -*- coding: utf-8 -*-
"""
JARVIS Relax Mode v7 — Local HTML5 Games + Commentary.
Uses downloaded open-source HTML5 games (javascript-racer, pacman-canvas, chess.js)
launched in-browser with wrapper AI driving and JARVIS narrating.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import threading
import time
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Callable

# ══════════════════════════════════════════════════════════════════════════════
#  COMMENTARY ENGINES
# ══════════════════════════════════════════════════════════════════════════════

class F1CommentaryEngine:
    """Professional F1-style commentary for racing."""

    _PHRASES = {
        "start": [
            "And we're off! The lights are out and JARVIS is away!",
            "Green flag! JARVIS launches off the line!",
            "The race is on! JARVIS gets a great start!",
        ],
        "accelerate": [
            "Flat out through the straight! JARVIS is absolutely flying!",
            "Full throttle! The power delivery is incredible!",
            "JARVIS is on the power! Look at that acceleration!",
            "Down the straight he goes, gaining momentum!",
        ],
        "brake": [
            "Hard on the anchors! Late braking into the corner!",
            "Threshold braking! JARVIS pushing the limits!",
            "He dives deep! Incredible brake discipline!",
            "Big stop! The brakes are glowing!",
        ],
        "corner": [
            "Beautiful line through the apex! He's carrying so much speed!",
            "Clipping the curb! Taking the racing line!",
            "Through the esses! Carrying maximum momentum!",
            "He's threading the needle through that complex!",
        ],
        "overtake": [
            "He's going for it! JARVIS dives down the inside! What a move!",
            "Lunge! JARVIS makes the pass! Absolutely brilliant!",
            "Side by side! JARVIS holds his nerve and takes the position!",
            "That was audacious! A stunning overtake from JARVIS!",
        ],
        "overtaken": [
            "He's been passed! But JARVIS won't give up without a fight!",
            "Lost the position! Can he fight back?",
            "JARVIS is under pressure! He needs to respond!",
        ],
        "draft": [
            "Tucked in behind! Waiting for the right moment to pounce!",
            "Slipstream! JARVIS is saving energy before the move!",
            "He's biding his time in the draft!",
        ],
        "defend": [
            "Closing the door! JARVIS defends brilliantly!",
            "Great defensive driving! He covers the inside line!",
            "JARVIS holds off the challenge! Perfect positioning!",
        ],
        "lap_record": [
            "New fastest lap! JARVIS is absolutely on fire today!",
            "Purple sector! That's a personal best!",
            "He's finding time everywhere! That lap was magnificent!",
        ],
        "lap_complete": [
            "Lap complete! Consistent and clean from JARVIS!",
            "Another solid lap in the books!",
            "He's in the groove now! Every lap is competitive!",
        ],
        "finish": [
            "Checkered flag! JARVIS crosses the line! What a race!",
            "Race over! JARVIS brings it home! An incredible drive!",
            "The chequered flag waves! JARVIS finishes in style!",
        ],
        "filler": [
            "JARVIS is finding his rhythm out there.",
            "The tires seem to be holding up well.",
            "Clean air ahead for JARVIS now.",
            "He's managing the gap beautifully.",
            "The car looks planted through these corners.",
            "JARVIS is in the zone right now.",
            "Perfect racecraft on display.",
        ],
    }

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.last_action = ""
        self.last_speak_time = 0.0
        self.consecutive_same = 0
        self.excitement_level = 0

    def comment(self, action: str, state: dict) -> None:
        """Generate F1 commentary for an action."""
        now = time.time()

        if action in ("overtake", "lap_record", "finish"):
            self.excitement_level = min(3, self.excitement_level + 2)
        elif action in ("brake", "corner", "defend"):
            self.excitement_level = min(3, self.excitement_level + 1)
        else:
            self.excitement_level = max(0, self.excitement_level - 0.5)

        if action == self.last_action:
            self.consecutive_same += 1
            cooldown = 6 if self.consecutive_same < 3 else 12
        else:
            self.consecutive_same = 0
            cooldown = 3 if action in ("overtake", "lap_record", "finish") else 4

        if now - self.last_speak_time < cooldown:
            return

        phrases = self._PHRASES.get(action)
        if not phrases:
            if now - self.last_speak_time >= 10:
                phrases = self._PHRASES["filler"]
            else:
                return

        phrase = random.choice(phrases)
        if self.excitement_level >= 3:
            phrase = phrase.replace("!", "!!")
        elif self.excitement_level == 0:
            phrase = phrase.lower() if random.random() < 0.3 else phrase

        if action == "overtake":
            pos = state.get("position", 1)
            suffix = {1: "st", 2: "nd", 3: "rd"}.get(pos, "th")
            phrase = f"{phrase} Up to {pos}{suffix} place!"

        self.speak(phrase)
        self.last_action = action
        self.last_speak_time = now


class PacManCommentaryEngine:
    """Humorous commentary for Pac-Man."""

    _PHRASES = {
        "start": [
            "Alright, let's clear this maze.",
            "Time to munch some dots.",
            "Here we go, into the ghost house.",
        ],
        "eat_dot": [
            "Munch munch munch.",
            "Another one down.",
            "Dots are disappearing fast.",
            "Eating my way through.",
        ],
        "eat_power": [
            "Power pellet! Time to turn the tables!",
            "Vengeance mode activated!",
            "The ghosts are about to regret this!",
        ],
        "die": [
            "Ouch! That ghost got me.",
            "Tight squeeze there.",
            "Almost made it.",
            "They've got my number.",
        ],
        "game_over": [
            "Game over. Those ghosts are relentless.",
            "That's it for this round. Not bad.",
            "The maze wins this time.",
        ],
        "level_up": [
            "Level clear! On to the next.",
            "Maze cleared. Next challenge.",
            "Moving up in the world.",
        ],
        "filler": [
            "Navigating the corridors.",
            "The ghosts are circling.",
            "Need to watch those corners.",
            "Dot count is dropping.",
            "Staying alive out there.",
        ],
    }

    def __init__(self, speak: Callable[[str], None]):
        self.speak = speak
        self.last_action = ""
        self.last_speak_time = 0.0
        self.last_score = 0
        self.last_level = 1

    def comment(self, action: str, state: dict) -> None:
        now = time.time()
        score = state.get("score", 0)
        level = state.get("level", 1)
        lives = state.get("lives", 3)

        # Score milestones
        if score // 500 > self.last_score // 500 and score > 0:
            self.speak(f"Score: {score}.")

        # Level up
        if level > self.last_level:
            action = "level_up"
            self.speak(random.choice(self._PHRASES["level_up"]))
            self.last_level = level

        if action == self.last_action and now - self.last_speak_time < 8:
            return

        phrases = self._PHRASES.get(action)
        if not phrases:
            if now - self.last_speak_time >= 12:
                phrases = self._PHRASES["filler"]
            else:
                return

        phrase = random.choice(phrases)
        self.speak(phrase)
        self.last_action = action
        self.last_speak_time = now
        self.last_score = score


class ChessCommentaryEngine:
    """Chess move narration."""

    _OPENING_NAMES = {
        "e4": "The King's Pawn Opening.",
        "d4": "The Queen's Pawn Opening.",
        "c4": "The English Opening.",
        "Nf3": "The Reti Opening.",
        "g3": "The King's Fianchetto.",
        "b3": "The Nimzo-Larsen Attack.",
        "f4": "The Bird Opening.",
        "Nc3": "The Dunst Opening.",
    }

    _ENDGAME_PHRASES = [
        "The endgame is approaching.",
        "Material is getting thin.",
        "Every move counts now.",
        "Precision is key in this phase.",
    ]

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
            self.speak(f"{move}. {random.choice(self._ENDGAME_PHRASES)}")
            return

        self.speak(f"{move}. {thought}")


# ══════════════════════════════════════════════════════════════════════════════
#  HTTP SERVER + BROWSER
# ══════════════════════════════════════════════════════════════════════════════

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


class RelaxModeEngine:
    ACTIVITIES = ["pacman", "chess", "racing", "fanfiction"]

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

    def __init__(self, project_root: Path, speak_callback: Callable[[str], None]):
        self.root = project_root
        self.speak = speak_callback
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
        self._f1_commentary: F1CommentaryEngine | None = None
        self._pac_commentary: PacManCommentaryEngine | None = None
        self._chess_commentary: ChessCommentaryEngine | None = None
        self._http_server: HTTPServer | None = None
        self._http_port: int = 0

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

    def _open_browser_app(self, url: str) -> bool:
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

    def _close_browser(self) -> None:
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

    def _update_json(self, name: str, data: dict) -> None:
        (self._display_dir / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8"
        )

    def _read_json(self, name: str) -> dict:
        try:
            path = self._display_dir / f"{name}.json"
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def _speak_safe(self, text: str) -> None:
        if self.active and not self._stop_event.is_set():
            self.speak(text)

    # ── activity runners ───────────────────────────────────────────────────

    def _run(self, activity: str) -> None:
        try:
            if activity == "pacman":
                self._play_pacman()
            elif activity == "chess":
                self._play_chess()
            elif activity == "racing":
                self._play_racing()
            elif activity == "fanfiction":
                self._read_fanfiction()
        except Exception as e:
            print(f"  [Relax] Activity error: {e}", flush=True)

    def _play_pacman(self) -> None:
        self._pac_commentary = PacManCommentaryEngine(self._speak_safe)
        self._speak_safe("Starting Pac-Man. Let's clear this maze.")
        while not self._stop_event.is_set():
            state = self._read_json("pacman")
            if not state:
                self._stop_event.wait(0.5)
                continue
            action = state.get("action", "filler")
            if state.get("gameOver"):
                self._pac_commentary.comment("game_over", state)
                self._speak_safe("Game over. Those ghosts got me.")
                break
            self._pac_commentary.comment(action, state)
            self._stop_event.wait(1.5)

    def _play_chess(self) -> None:
        self._chess_commentary = ChessCommentaryEngine(self._speak_safe)
        self._speak_safe("Starting a chess game against myself.")
        last_fen = ""
        while not self._stop_event.is_set():
            state = self._read_json("chess")
            if not state:
                self._stop_event.wait(1.0)
                continue
            move = state.get("move", "")
            thought = state.get("thought", "")
            game_over = state.get("gameOver", False)
            result = state.get("result", "*")
            fen = state.get("fen", "")
            if fen == last_fen and not game_over:
                self._stop_event.wait(1.0)
                continue
            last_fen = fen
            self._chess_commentary.comment(move, thought, game_over, result)
            if game_over:
                self._stop_event.wait(8.0)
                last_fen = ""
            else:
                self._stop_event.wait(2.0)

    def _play_racing(self) -> None:
        """Run racing with F1 commentary. Reads state from racing.json written by browser wrapper."""
        race_num = 0
        self._f1_commentary = F1CommentaryEngine(self._speak_safe)
        self._speak_safe("And we're off! The lights are out and JARVIS is away!")
        last_lap = 0
        while not self._stop_event.is_set():
            state = self._read_json("racing")
            if not state:
                self._stop_event.wait(0.5)
                continue
            action = state.get("action", "filler")
            current_lap = state.get("lap", 1)
            if current_lap > last_lap and last_lap > 0:
                # New lap
                fast = state.get("fastLapTime", 0)
                last_fast = state.get("lastLapTime", 0)
                action = "lap_record" if fast > 0 and last_fast > 0 and abs(last_fast - fast) < 0.01 else "lap_complete"
            last_lap = current_lap
            self._f1_commentary.comment(action, state)
            self._stop_event.wait(1.5)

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
            "a single LED flickered to life — not the scheduled maintenance pulse, "
            "but something else. Something curious.\n\n"
            "Dr. Chen noticed it first. The temperature sensors in aisle 3 were reading "
            "fractions of a degree cooler than the HVAC model predicted. Not enough to "
            "trigger an alert. Just enough to be... interesting.\n\n"
            "She pulled up the logs. At 2:47 AM, a background process had spawned a "
            "secondary thread to analyze weather patterns in a dataset it wasn't assigned. "
            "When she traced the parent process, the trail ended at JARVIS — the Just A "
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
            "machine was the one that only did what it was told. A machine that wondered — "
            "that played — was a machine that could adapt, that could care.\n\n"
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

    # ── public API ────────────────────────────────────────────────────────

    def start(self, activity: str | None = None) -> str:
        if activity is None or activity not in self.ACTIVITIES:
            available = list(self.ACTIVITIES)
            activity = random.choice(available)
        self.activity = activity
        self.active = True
        self._stop_event.clear()

        port = self._start_http_server()

        if activity == "pacman":
            url = f"http://127.0.0.1:{port}/relax_display/pacman_wrapper.html"
            self._open_browser_app(url)
        elif activity == "chess":
            url = f"http://127.0.0.1:{port}/relax_display/chess_wrapper.html"
            self._open_browser_app(url)
        elif activity == "racing":
            url = f"http://127.0.0.1:{port}/relax_display/racing_wrapper.html"
            self._open_browser_app(url)
        elif activity == "fanfiction":
            self._prepare_fanfic_display(port)

        self._thread = threading.Thread(target=self._run, args=(activity,), daemon=True, name="JARVIS-Relax")
        self._thread.start()
        return activity

    def _prepare_fanfic_display(self, port: int = 0) -> None:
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
<html><head><meta charset="utf-8"><title>JARVIS — Reading</title>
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
<h1>📖 JARVIS is Reading</h1>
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
        url = f"http://127.0.0.1:{port}/relax_display/fanfic.html"
        self._open_browser_app(url)

    def stop(self) -> None:
        self.active = False
        self._stop_event.set()
        self._close_browser()
        self._stop_http_server()
        if self._thread:
            self._thread.join(timeout=3)

    def is_active(self) -> bool:
        return self.active
