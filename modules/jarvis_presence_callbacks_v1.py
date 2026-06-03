"""
jarvis_presence_callbacks_v1.py
────────────────────────────────
Callback implementations for PresenceDetector, adapted for JARVIS Ghost v12.

These callbacks are created via create_callbacks() so they receive the live
say() function and availability checker from the main ghost chat loop.
"""

import logging
import threading
import time
from typing import Callable, Optional

log = logging.getLogger("jarvis.presence.callbacks")

# ──────────────────────────────────────────────────────────────────────────────
# Internal state shared across callbacks
# ──────────────────────────────────────────────────────────────────────────────

_lock = threading.Lock()
_last_present_time: Optional[float] = None   # monotonic time of last on_present
_last_greeting_time: float = 0.0             # prevent double-greet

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


def _time_away_phrase(seconds: float) -> Optional[str]:
    """Convert seconds absent into a natural phrase for the greeting."""
    if seconds < 120:
        return None
    elif seconds < 3600:
        mins = int(seconds // 60)
        return f"You were away for about {mins} minute{'s' if mins != 1 else ''}."
    else:
        hours = seconds / 3600
        return f"You were away for {hours:.1f} hours."


# ──────────────────────────────────────────────────────────────────────────────
# Callback factory — wires in say() and availability from ghost_chat_v12
# ──────────────────────────────────────────────────────────────────────────────

def create_callbacks(
    say_func: Callable[[str], None],
    is_available_func: Callable[[], bool],
    on_present_extra: Callable[[], None] | None = None,
    on_absent_extra: Callable[[], None] | None = None,
    on_idle_extra: Callable[[], None] | None = None,
) -> dict:
    """
    Return a dict of {on_present, on_absent, on_motion, on_idle} wired
    into the live JARVIS v12 runtime.

    *_extra callbacks are invoked after the built-in behaviour so the
    main loop can sync its own state (e.g. _presence_absent flag).
    """

    def on_present() -> None:
        """
        Fired once when state transitions to PRESENT.
        — Notify main loop that user is back (on_present_extra)
        — Greet Gerald by name (cycles through greeting pool)
        — Mention how long he was away if it was more than 2 minutes
        — Only speaks if JARVIS is available (not in relax mode, not muted)
        """
        global _last_present_time, _last_greeting_time

        # Notify main loop FIRST so _presence_absent becomes False
        # before we speak, ensuring thoughts will resume afterwards.
        if on_present_extra is not None:
            try:
                on_present_extra()
            except Exception:
                log.exception("on_present_extra failed")

        now = time.monotonic()

        # Prevent double-greet within 30 seconds (e.g. motion jitter)
        if now - _last_greeting_time < 30.0:
            log.info("on_present suppressed — greeted recently.")
            return

        greeting = _next_greeting()

        with _lock:
            away_seconds = (now - _last_present_time) if _last_present_time else None
            _last_present_time = now
            _last_greeting_time = now

        log.info("on_present fired.")

        # Build spoken message
        message = greeting
        if away_seconds:
            phrase = _time_away_phrase(away_seconds)
            if phrase:
                message = f"{greeting} {phrase}"

        # Speak only if available (relax mode still blocks)
        if is_available_func():
            say_func(message)
        else:
            log.info("on_present greeting suppressed — JARVIS not available.")

    def on_absent() -> None:
        """
        Fired once when state transitions to ABSENT.
        — Stay completely silent (no goodbye into empty room)
        — Do NOT stop relax mode; game continues uninterrupted
        — Notify main loop so it can suppress spoken thoughts
        """
        log.info("on_absent fired. Room empty — standing by silently.")
        if on_absent_extra is not None:
            try:
                on_absent_extra()
            except Exception:
                log.exception("on_absent_extra failed")

    def on_motion(variance_dbm: float) -> None:
        """
        Fired every poll cycle where motion is detected.
        Lightweight — no audio, no blocking calls.
        """
        log.debug("on_motion — variance %.1f dBm", variance_dbm)

    def on_idle() -> None:
        """
        Fired once when user has been present but stationary for idle_timeout_s.
        — Stay completely quiet
        — Notify main loop so it can suppress spoken thoughts after
          60 s of no motion (faster than the full absent_timeout)
        """
        log.info("on_idle fired. Gerald is idle — standing by silently.")
        if on_idle_extra is not None:
            try:
                on_idle_extra()
            except Exception:
                log.exception("on_idle_extra failed")

    return {
        "on_present": on_present,
        "on_absent": on_absent,
        "on_motion": on_motion,
        "on_idle": on_idle,
    }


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

    def fake_say(text: str) -> None:
        print(f"  [FAKE SPEAK] {text}")

    cbs = create_callbacks(fake_say, lambda: True)

    print("[1] on_present (available=True)")
    cbs["on_present"]()

    print("\n[2] on_absent")
    cbs["on_absent"]()

    # Simulate 3-minute absence
    with _lock:
        _last_present_time = time.monotonic() - 185

    print("\n[3] on_present (after ~3 min away)")
    cbs["on_present"]()

    print("\n[4] on_motion (variance 5.2 dBm)")
    cbs["on_motion"](5.2)

    print("\n[5] on_idle")
    cbs["on_idle"]()

    print("\n[6] on_present (available=False — should log suppression)")
    cbs2 = create_callbacks(fake_say, lambda: False)
    cbs2["on_present"]()

    print("\nAll callbacks executed without errors.")
