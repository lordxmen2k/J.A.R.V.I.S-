"""
jarvis_presence_callbacks_v1.py
────────────────────────────────
Callback implementations for PresenceDetector.
Wire these into your detector instance — do not put logic here,
just the responses JARVIS makes to each presence event.

Usage:
    from jarvis_presence_v1 import PresenceDetector, PresenceConfig
    from jarvis_presence_callbacks_v1 import (
        on_present,
        on_absent,
        on_motion,
        on_idle,
    )

    detector = PresenceDetector(
        on_present = on_present,
        on_absent  = on_absent,
        on_motion  = on_motion,
        on_idle    = on_idle,
    )
    detector.start()

Callbacks run in the detector's daemon thread. Anything that touches
Tkinter or audio should be dispatched via a thread-safe queue — the same
pattern already used in jarvis_music_v8 and jarvis_ghost_chat_v9.
"""

import logging
import threading
import time
from typing import Optional

log = logging.getLogger("jarvis.presence.callbacks")

# ──────────────────────────────────────────────────────────────────────────────
# Optional: import your existing JARVIS modules here.
# Comment out anything you haven't built yet.
# ──────────────────────────────────────────────────────────────────────────────

# from modules.jarvis_ghost_chat_v9 import speak        # Kokoro TTS via am_adam
# from modules.jarvis_music_v8 import pause_music       # pause current track
# from modules.jarvis_music_v8 import resume_music      # resume paused track
# from modules.jarvis_drawing_v9 import wake_display    # bring drawing UI back

# ──────────────────────────────────────────────────────────────────────────────
# Internal state shared across callbacks
# ──────────────────────────────────────────────────────────────────────────────

_lock = threading.Lock()
_last_present_time: Optional[float] = None   # monotonic time of last on_present
_music_was_paused: bool = False               # track whether WE paused music


# ──────────────────────────────────────────────────────────────────────────────
# Greeting pool — cycle through so JARVIS doesn't repeat himself
# ──────────────────────────────────────────────────────────────────────────────

_GREETINGS = [
    "Welcome back, Gerald.",
    "Good to have you back.",
    "Gerald, you're back. Systems ready.",
    "Back already? I've kept everything warm.",
    "Good to see you again, Gerald.",
]
_greeting_index = 0


def _next_greeting() -> str:
    global _greeting_index
    msg = _GREETINGS[_greeting_index % len(_GREETINGS)]
    _greeting_index += 1
    return msg


def _time_away_phrase(seconds: float) -> str:
    """Convert seconds absent into a natural phrase for the greeting."""
    if seconds < 120:
        return None                         # too short to mention
    elif seconds < 3600:
        mins = int(seconds // 60)
        return f"You were away for about {mins} minute{'s' if mins != 1 else ''}."
    else:
        hours = seconds / 3600
        return f"You were away for {hours:.1f} hours."


# ──────────────────────────────────────────────────────────────────────────────
# Callbacks
# ──────────────────────────────────────────────────────────────────────────────

def on_present() -> None:
    """
    Fired once when state transitions to PRESENT.
    — Greet Gerald by name (cycles through greeting pool)
    — Mention how long he was away if it was more than 2 minutes
    — Resume music if we paused it on his departure
    — Wake the drawing display if it was sleeping
    """
    global _last_present_time, _music_was_paused

    now = time.monotonic()
    greeting = _next_greeting()

    with _lock:
        away_seconds = (now - _last_present_time) if _last_present_time else None
        _last_present_time = now
        resume_music = _music_was_paused
        _music_was_paused = False

    log.info("on_present fired.")

    # Build spoken message
    message = greeting
    if away_seconds:
        phrase = _time_away_phrase(away_seconds)
        if phrase:
            message = f"{greeting} {phrase}"

    # ── Speak ──────────────────────────────────────────────────────────────
    # speak(message)                            # uncomment when ghost_chat ready
    log.info("SPEAK: %s", message)

    # ── Resume music ────────────────────────────────────────────────────────
    if resume_music:
        # resume_music()                        # uncomment when music module ready
        log.info("Music resumed.")

    # ── Wake drawing display ────────────────────────────────────────────────
    # wake_display()                            # uncomment when drawing module ready
    log.info("Drawing display woken.")


def on_absent() -> None:
    """
    Fired once when state transitions to ABSENT (no motion for absent_timeout_s).
    — Pause music if it's playing (and remember we did it)
    — Optionally speak a goodbye (commented out — can be annoying to an empty room)
    — Could dim/sleep the drawing display here too
    """
    global _music_was_paused

    log.info("on_absent fired.")

    # ── Pause music ─────────────────────────────────────────────────────────
    # is_playing = ...                          # check music module state
    # if is_playing:
    #     pause_music()
    #     with _lock:
    #         _music_was_paused = True
    #     log.info("Music paused (room empty).")

    # ── Goodbye speech — disabled by default (fires into empty room) ────────
    # speak("Room clear. Going quiet.")
    log.info("Room empty — systems standing by.")


def on_motion(variance_dbm: float) -> None:
    """
    Fired every poll cycle where motion is detected.
    variance_dbm is the peak-to-peak RSSI swing that triggered it.

    Fires frequently — keep this lightweight.
    Suitable for: wake-word pre-warm, activity logging, presence heartbeat.
    NOT suitable for: speaking, heavy I/O, blocking calls.
    """
    log.debug("on_motion — variance %.1f dBm", variance_dbm)

    # ── Example: log activity for a daily summary ───────────────────────────
    # activity_log.record_motion(time.time(), variance_dbm)

    # ── Example: pre-warm Kokoro TTS engine on first motion ─────────────────
    # if not tts_warm:
    #     threading.Thread(target=_prewarm_tts, daemon=True).start()

    # Nothing audible here — motion fires constantly while you move.


def on_idle() -> None:
    """
    Fired once when Gerald has been present but stationary for idle_timeout_s.
    — Could offer ambient music, a status update, or just stay quiet.
    — Good place for a soft "still there?" check if building voice interaction.
    """
    log.info("on_idle fired.")

    # ── Optional ambient response ────────────────────────────────────────────
    # speak("All quiet. Let me know if you need anything.")
    # or start a calm ambient playlist:
    # play_ambient_music()

    log.info("Gerald is idle — standing by silently.")


# ──────────────────────────────────────────────────────────────────────────────
# Quick smoke-test — import this file directly to verify callbacks load cleanly
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )
    print("Smoke-testing callbacks (no hardware needed)...\n")

    print("[1] on_present (first arrival)")
    on_present()

    print("\n[2] on_absent")
    on_absent()

    # Simulate 3-minute absence
    with _lock:
        import time as _t
        _last_present_time = _t.monotonic() - 185

    print("\n[3] on_present (after ~3 min away)")
    on_present()

    print("\n[4] on_motion (variance 5.2 dBm)")
    on_motion(5.2)

    print("\n[5] on_idle")
    on_idle()

    print("\nAll callbacks executed without errors.")
