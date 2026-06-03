"""
jarvis_presence_v1.py
─────────────────────
WiFi RSSI-based room presence detection for J.A.R.V.I.S.
No extra hardware required — reads signal strength from your existing
WiFi adapter via Windows netsh.

Capabilities (no extra hardware):
  - Room occupancy detection  (present / absent)
  - Motion detection          (someone moved)
  - Idle detection            (present but stationary for a while)

NOT available without ESP32-S3 CSI hardware:
  - Through-wall sensing
  - Heart rate / breathing
  - Multi-person counting
  - Precise location

Usage:
  from jarvis_presence_v1 import PresenceDetector

  def greet():      print("Welcome back, Gerald.")
  def goodbye():    print("Going quiet.")
  def on_motion(v): print(f"Motion detected (variance {v:.1f} dBm)")
  def on_idle():    print("Gerald has gone still.")

  detector = PresenceDetector(
      on_present=greet,
      on_absent=goodbye,
      on_motion=on_motion,
      on_idle=on_idle,
  )
  detector.start()   # non-blocking — runs in daemon thread
  ...
  detector.stop()

Drop-in upgrade path:
  Swap _collect_rssi() for an ESP32-S3 CSI reader later.
  Everything above that function stays unchanged.
"""

import re
import subprocess
import threading
import time
import logging
import collections
from dataclasses import dataclass, field
from typing import Callable, Optional

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class PresenceConfig:
    """
    Tunable parameters for the presence detector.

    poll_interval_s     : How often to read RSSI (seconds). 1.0 is fine.
    window_size         : Number of samples in the rolling window (~seconds).
    motion_threshold_dbm: Variance (dBm) that counts as motion. Lower = more
                          sensitive. Start at 4; raise if too many false hits.
    absent_timeout_s    : Flat seconds with no motion before marking absent.
    idle_timeout_s      : Seconds present-but-still before firing on_idle.
    wifi_interface      : Exact name shown by 'netsh wlan show interfaces'.
                          None = use first connected interface found.
    log_level           : logging level for module output.
    """
    poll_interval_s: float      = 1.0
    window_size: int            = 30
    motion_threshold_dbm: float = 4.0
    absent_timeout_s: float     = 300.0
    idle_timeout_s: float       = 60.0
    wifi_interface: Optional[str] = None
    log_level: int              = logging.INFO


# ──────────────────────────────────────────────────────────────────────────────
# State
# ──────────────────────────────────────────────────────────────────────────────

class PresenceState:
    UNKNOWN = "unknown"
    PRESENT = "present"
    IDLE    = "idle"      # present but no recent motion
    ABSENT  = "absent"


# ──────────────────────────────────────────────────────────────────────────────
# Internal RSSI helpers
# ──────────────────────────────────────────────────────────────────────────────

def _run_netsh() -> str:
    """Run netsh and return stdout. Returns empty string on failure."""
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=4,
        )
        return result.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""


def _parse_rssi(netsh_output: str, interface: Optional[str] = None) -> Optional[float]:
    """
    Extract RSSI (dBm) from netsh output.

    Windows reports Signal as a percentage (0–100 %).
    Approximate conversion: dBm ≈ (signal_pct / 2) - 100
    e.g.  94 % → -53 dBm,   50 % → -75 dBm

    If interface is specified, only reads from that adapter block.
    Returns None if parsing fails.
    """
    if not netsh_output:
        return None

    # Narrow to the right interface block if requested
    if interface:
        # Each interface block starts with a line containing its Name
        blocks = re.split(r"(?=\n\s+Name\s*:)", netsh_output)
        target = None
        for block in blocks:
            if re.search(rf"Name\s*:\s*{re.escape(interface)}", block):
                target = block
                break
        if target is None:
            return None
        text = target
    else:
        text = netsh_output

    # Only use blocks that show State : connected
    if not re.search(r"State\s*:\s*connected", text, re.IGNORECASE):
        return None

    m = re.search(r"Signal\s*:\s*(\d+)\s*%", text)
    if not m:
        return None

    pct = int(m.group(1))
    dbm = (pct / 2.0) - 100.0
    return dbm


def collect_rssi_windows(interface: Optional[str] = None) -> Optional[float]:
    """
    Public single-sample RSSI read. Returns dBm or None.
    Call this directly for one-off diagnostics.

    Example:
        dbm = collect_rssi_windows()
        print(f"Current signal: {dbm:.1f} dBm")
    """
    return _parse_rssi(_run_netsh(), interface)


def list_wifi_interfaces() -> list[str]:
    """
    Return the names of all WiFi interfaces visible to netsh.
    Useful for finding the right interface name for PresenceConfig.

    Example:
        for iface in list_wifi_interfaces():
            print(iface)
    """
    output = _run_netsh()
    return re.findall(r"Name\s*:\s*(.+)", output)


# ──────────────────────────────────────────────────────────────────────────────
# Variance analyser
# ──────────────────────────────────────────────────────────────────────────────

def compute_variance(window: collections.deque) -> float:
    """
    Peak-to-peak variance across the rolling RSSI window (dBm).
    Simple and fast — good enough for motion detection at 1 Hz.
    Returns 0.0 if window is empty.
    """
    if not window:
        return 0.0
    return float(max(window) - min(window))


# ──────────────────────────────────────────────────────────────────────────────
# Main detector class
# ──────────────────────────────────────────────────────────────────────────────

class PresenceDetector:
    """
    Polls WiFi RSSI in a background thread and fires callbacks on state changes.

    Callbacks (all optional, all called from the polling thread):
        on_present()          → someone entered / returned
        on_absent()           → nobody detected for absent_timeout_s seconds
        on_motion(variance)   → motion detected; variance is the dBm spike size
        on_idle()             → present but stationary for idle_timeout_s seconds

    Thread safety:
        Callbacks are invoked from the daemon polling thread.
        If your callbacks touch JARVIS audio/Tkinter, use thread-safe queues
        or threading.Event as you already do elsewhere in the project.
    """

    def __init__(
        self,
        on_present: Optional[Callable[[], None]]        = None,
        on_absent:  Optional[Callable[[], None]]        = None,
        on_motion:  Optional[Callable[[float], None]]   = None,
        on_idle:    Optional[Callable[[], None]]        = None,
        config:     Optional[PresenceConfig]            = None,
    ):
        self.on_present = on_present or (lambda: None)
        self.on_absent  = on_absent  or (lambda: None)
        self.on_motion  = on_motion  or (lambda v: None)
        self.on_idle    = on_idle    or (lambda: None)
        self.config     = config or PresenceConfig()

        self._window: collections.deque = collections.deque(
            maxlen=self.config.window_size
        )
        self._state: str       = PresenceState.UNKNOWN
        self._last_motion: float = time.monotonic()
        self._last_idle_fire: float = 0.0
        self._stop_event       = threading.Event()
        self._thread: Optional[threading.Thread] = None

        logging.basicConfig(level=self.config.log_level)
        self._log = logging.getLogger("jarvis.presence")

    # ── public API ────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start the background polling thread (non-blocking, daemon)."""
        if self._thread and self._thread.is_alive():
            self._log.warning("PresenceDetector already running.")
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            name="jarvis-presence",
            daemon=True,
        )
        self._thread.start()
        self._log.info("PresenceDetector started.")

    def stop(self) -> None:
        """Signal the polling thread to stop and wait for it to exit."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._log.info("PresenceDetector stopped.")

    def get_state(self) -> str:
        """
        Return the current presence state as a string.
        One of: 'unknown', 'present', 'idle', 'absent'
        Thread-safe read (str assignment is atomic in CPython).
        """
        return self._state

    def get_last_rssi(self) -> Optional[float]:
        """Return the most recent RSSI sample (dBm), or None if no data yet."""
        return self._window[-1] if self._window else None

    def get_variance(self) -> float:
        """Return the current peak-to-peak RSSI variance across the window."""
        return compute_variance(self._window)

    def reset(self) -> None:
        """
        Clear the rolling window and reset state to unknown.
        Useful if you move rooms or switch WiFi networks.
        """
        self._window.clear()
        self._state = PresenceState.UNKNOWN
        self._last_motion = time.monotonic()
        self._log.info("PresenceDetector reset.")

    # ── internal loop ─────────────────────────────────────────────────────────

    def _collect_rssi(self) -> Optional[float]:
        """
        Single RSSI sample. This is the only function that touches hardware.

        ── UPGRADE PATH ────────────────────────────────────────────────────────
        To switch to ESP32-S3 CSI: replace this method only.
        Return a float (dBm or equivalent signal amplitude) each call.
        Everything above stays unchanged.
        ────────────────────────────────────────────────────────────────────────
        """
        return collect_rssi_windows(self.config.wifi_interface)

    def _poll_loop(self) -> None:
        cfg = self.config
        while not self._stop_event.is_set():
            rssi = self._collect_rssi()

            if rssi is None:
                self._log.debug("No RSSI sample (adapter busy or disconnected).")
                time.sleep(cfg.poll_interval_s)
                continue

            self._window.append(rssi)
            self._log.debug("RSSI %.1f dBm | window %d/%d", rssi, len(self._window), cfg.window_size)

            # Need a full window before making decisions
            if len(self._window) < cfg.window_size:
                time.sleep(cfg.poll_interval_s)
                continue

            variance = compute_variance(self._window)
            now      = time.monotonic()

            # ── Motion detected ───────────────────────────────────────────────
            if variance >= cfg.motion_threshold_dbm:
                self._last_motion = now
                self._fire_motion(variance)

            # ── Absent check ──────────────────────────────────────────────────
            time_since_motion = now - self._last_motion
            if time_since_motion >= cfg.absent_timeout_s:
                self._set_state(PresenceState.ABSENT)

            # ── Idle check (present but still) ────────────────────────────────
            elif time_since_motion >= cfg.idle_timeout_s:
                if self._state == PresenceState.PRESENT:
                    self._set_state(PresenceState.IDLE)
                    self._fire_idle()

            # ── Present ───────────────────────────────────────────────────────
            else:
                self._set_state(PresenceState.PRESENT)

            time.sleep(cfg.poll_interval_s)

    # ── state transitions ─────────────────────────────────────────────────────

    def _set_state(self, new_state: str) -> None:
        if new_state == self._state:
            return
        old = self._state
        self._state = new_state
        self._log.info("State: %s → %s", old, new_state)

        if new_state == PresenceState.PRESENT:
            self._safe_call(self.on_present)
        elif new_state == PresenceState.ABSENT:
            self._safe_call(self.on_absent)
        # IDLE fires separately via _fire_idle to avoid double-fire on re-entry

    def _fire_motion(self, variance: float) -> None:
        self._log.debug("Motion — variance %.1f dBm", variance)
        self._safe_call(self.on_motion, variance)

    def _fire_idle(self) -> None:
        self._log.info("Idle fired.")
        self._safe_call(self.on_idle)

    def _safe_call(self, fn: Callable, *args) -> None:
        """Call a callback without letting exceptions crash the poll loop."""
        try:
            fn(*args)
        except Exception as exc:
            self._log.error("Callback %s raised: %s", getattr(fn, "__name__", fn), exc)


# ──────────────────────────────────────────────────────────────────────────────
# Standalone diagnostics — run this file directly to test
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s  %(levelname)-7s  %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )
    log = logging.getLogger("jarvis.presence.diag")

    # Print detected interfaces
    ifaces = list_wifi_interfaces()
    log.info("WiFi interfaces found: %s", ifaces or ["(none — check adapter)"])

    # One-shot RSSI
    dbm = collect_rssi_windows()
    if dbm is None:
        log.error("Could not read RSSI. Make sure WiFi is connected.")
        sys.exit(1)
    log.info("Current RSSI: %.1f dBm", dbm)

    # Live monitor for 120 seconds
    print("\n── Live presence monitor (120 s) ──  Ctrl-C to quit\n")

    detector = PresenceDetector(
        on_present = lambda:   print("  >>> PRESENT — welcome back"),
        on_absent  = lambda:   print("  >>> ABSENT  — going quiet"),
        on_motion  = lambda v: print(f"  >>> MOTION  — variance {v:.1f} dBm"),
        on_idle    = lambda:   print("  >>> IDLE    — all quiet"),
        config     = PresenceConfig(
            absent_timeout_s = 30.0,   # shorter for testing
            idle_timeout_s   = 15.0,
            log_level        = logging.DEBUG,
        ),
    )

    detector.start()
    try:
        for _ in range(120):
            time.sleep(1)
            print(
                f"  state={detector.get_state():<8}  "
                f"rssi={detector.get_last_rssi() or 'n/a':>6}  "
                f"variance={detector.get_variance():.1f} dBm",
                end="\r",
            )
    except KeyboardInterrupt:
        pass
    finally:
        detector.stop()
        print()
