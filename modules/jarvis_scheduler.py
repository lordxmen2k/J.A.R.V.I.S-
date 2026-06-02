# -*- coding: utf-8 -*-
"""
modules/jarvis_scheduler.py
═══════════════════════════════════════════════════════════════════════════════
Proactive Scheduler for JARVIS Ghost v10 — Time-Driven Background Tasks.

Runs in a daemon thread. Sleeps until the next cron job fires, generates
a message card, and posts it to a thread-safe delivery queue. The main
voice loop dequeues and speaks messages only during safe silence gaps.

Design rules:
  • Never interrupt the user — deliver only during silence (8+ sec after response)
  • Respect mute — queue up to 10 messages, drop oldest when full
  • Rate limit — max 1 proactive message per 3 minutes
  • Thread-safe — all queue ops under lock
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import threading, queue, time, re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable
from pathlib import Path

# dateutil is used for robust cron next-fire-time calculation
try:
    from dateutil import tz
    from dateutil.relativedelta import relativedelta
    _HAS_DATEUTIL = True
except Exception:
    _HAS_DATEUTIL = False


# ══════════════════════════════════════════════════════════════════════════════
#  CRON PARSER
# ══════════════════════════════════════════════════════════════════════════════

class SimpleCron:
    """Minimal cron parser: minute hour day month weekday."""

    def __init__(self, expr: str):
        parts = expr.strip().split()
        if len(parts) != 5:
            raise ValueError(f"Cron expr must have 5 fields, got: {expr}")
        self.minute = self._parse_field(parts[0], 0, 59)
        self.hour   = self._parse_field(parts[1], 0, 23)
        self.day    = self._parse_field(parts[2], 1, 31)
        self.month  = self._parse_field(parts[3], 1, 12)
        self.weekday = self._parse_field(parts[4], 0, 6)  # 0=Mon in our convention

    @staticmethod
    def _parse_field(field: str, min_val: int, max_val: int) -> set[int]:
        """Parse a cron field into a set of valid integers."""
        values: set[int] = set()
        for part in field.split(","):
            part = part.strip()
            if part == "*":
                values.update(range(min_val, max_val + 1))
                continue
            if "/" in part:
                base, step = part.split("/", 1)
                step = int(step)
                if base == "*":
                    start, end = min_val, max_val
                elif "-" in base:
                    start, end = map(int, base.split("-", 1))
                else:
                    start = int(base)
                    end = max_val
                values.update(range(start, end + 1, step))
                continue
            if "-" in part:
                start, end = map(int, part.split("-", 1))
                values.update(range(start, end + 1))
                continue
            values.add(int(part))
        return values

    def next_fire(self, after: datetime | None = None) -> datetime:
        """Return the next datetime this cron expression fires."""
        if after is None:
            after = datetime.now()
        dt = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
        # Safety cap: search up to 366 days ahead
        for _ in range(366 * 24 * 60):
            if (dt.minute in self.minute and
                dt.hour in self.hour and
                dt.day in self.day and
                dt.month in self.month and
                dt.weekday() in self.weekday):
                return dt
            dt += timedelta(minutes=1)
        raise RuntimeError("Could not find next fire time within a year")


# ══════════════════════════════════════════════════════════════════════════════
#  SCHEDULED JOB
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class ScheduledJob:
    name: str
    cron: SimpleCron
    handler: Callable[[], str | None]
    enabled: bool = True
    speak: bool = True
    dashboard: bool = False
    _last_fired: float = field(default=0.0, repr=False)


# ══════════════════════════════════════════════════════════════════════════════
#  PROACTIVE SCHEDULER
# ══════════════════════════════════════════════════════════════════════════════

class ProactiveScheduler:
    """
    Time-driven background scheduler for proactive JARVIS messages.
    """

    def __init__(
        self,
        timezone: str = "America/New_York",
        rate_limit_sec: float = 180.0,
        queue_size: int = 10,
    ):
        self.timezone = timezone
        self.rate_limit_sec = rate_limit_sec
        self.jobs: list[ScheduledJob] = []
        self._queue: queue.Queue[str] = queue.Queue(maxsize=queue_size)
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._last_delivery_time = 0.0

    # ── Job management ──────────────────────────────────────────────────────

    def add_job(
        self,
        name: str,
        cron_str: str,
        handler: Callable[[], str | None],
        enabled: bool = True,
        speak: bool = True,
        dashboard: bool = False,
    ) -> None:
        """Register a scheduled job."""
        self.jobs.append(ScheduledJob(
            name=name,
            cron=SimpleCron(cron_str),
            handler=handler,
            enabled=enabled,
            speak=speak,
            dashboard=dashboard,
        ))

    def enable_job(self, name: str) -> None:
        for job in self.jobs:
            if job.name == name:
                job.enabled = True

    def disable_job(self, name: str) -> None:
        for job in self.jobs:
            if job.name == name:
                job.enabled = False

    # ── Lifecycle ───────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start the daemon scheduler thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._scheduler_loop,
            name="JARVIS-Scheduler",
            daemon=True,
        )
        self._thread.start()
        print("  [Scheduler] Daemon thread started.", flush=True)

    def stop(self) -> None:
        """Signal the scheduler thread to stop."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    # ── Queue interface (called by main thread) ─────────────────────────────

    def pop_message(self) -> str | None:
        """Get next queued message. Thread-safe. Returns None if empty."""
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None

    def is_message_ready(self) -> bool:
        """Quick check if a message is waiting."""
        return not self._queue.empty()

    def queue_size(self) -> int:
        return self._queue.qsize()

    def can_deliver_now(self) -> bool:
        """Check rate limiter. Main thread calls this before speaking."""
        with self._lock:
            return time.time() - self._last_delivery_time >= self.rate_limit_sec

    def mark_delivered(self) -> None:
        """Call after successfully speaking a proactive message."""
        with self._lock:
            self._last_delivery_time = time.time()

    # ── Scheduler loop ──────────────────────────────────────────────────────

    def _scheduler_loop(self) -> None:
        """Main daemon loop: sleep until next job, fire it, repeat."""
        while not self._stop_event.is_set():
            try:
                # Find next job to fire among enabled jobs
                now = datetime.now()
                next_fire: datetime | None = None
                next_job: ScheduledJob | None = None

                for job in self.jobs:
                    if not job.enabled:
                        continue
                    nf = job.cron.next_fire(now)
                    if next_fire is None or nf < next_fire:
                        next_fire = nf
                        next_job = job

                if next_fire is None or next_job is None:
                    time.sleep(60)
                    continue

                # Sleep until fire time (or until stopped)
                wait_sec = (next_fire - now).total_seconds()
                if wait_sec > 0:
                    if self._stop_event.wait(timeout=wait_sec):
                        return  # stopped while sleeping

                # Fire the job
                self._fire_job(next_job)

            except Exception as e:
                print(f"  [Scheduler] Loop error: {e}", flush=True)
                time.sleep(60)

    def _fire_job(self, job: ScheduledJob) -> None:
        """Execute a job handler and queue the result."""
        try:
            job._last_fired = time.time()
            result = job.handler()
            if job.dashboard:
                # Dashboard-only jobs (e.g., rotate layout) execute silently
                print(f"  [Scheduler] Dashboard: {job.name}", flush=True)
            if result and job.speak:
                # Drop oldest if queue is full
                if self._queue.full():
                    try:
                        self._queue.get_nowait()
                    except queue.Empty:
                        pass
                try:
                    self._queue.put_nowait(result)
                    print(f"  [Scheduler] Queued: {job.name}", flush=True)
                except queue.Full:
                    pass
        except Exception as e:
            print(f"  [Scheduler] Job '{job.name}' error: {e}", flush=True)

    # ── Stats ───────────────────────────────────────────────────────────────

    def get_stats(self) -> dict[str, Any]:
        return {
            "jobs": len(self.jobs),
            "enabled": sum(1 for j in self.jobs if j.enabled),
            "queued": self.queue_size(),
            "rate_limit_sec": self.rate_limit_sec,
            "running": self._thread is not None and self._thread.is_alive(),
        }
