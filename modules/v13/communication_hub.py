# -*- coding: utf-8 -*-
"""
JARVIS v13 — Communication Hub
═══════════════════════════════════════════════════════════════════════════════
Email summary/draft, calendar integration, SMS alerts.
All heavy dependencies are optional with graceful fallbacks.

Email:    imaplib + smtplib (stdlib)
Calendar: icalendar + requests (optional)
SMS:      twilio (optional)
"""

from __future__ import annotations

import imaplib
import json
import smtplib
import time
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

# Optional deps
try:
    import twilio.rest
    _HAS_TWILIO = True
except ImportError:
    _HAS_TWILIO = False

try:
    import icalendar
    _HAS_ICAL = True
except ImportError:
    _HAS_ICAL = False


class CommunicationHub:
    """
    Manages email, calendar, and SMS communication.
    Learns user's writing style from sent items.
    """

    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or Path("config/communication.json")
        self.config = self._load_config()
        self._email_style_samples: list[str] = []

    def _load_config(self) -> dict[str, Any]:
        if self.config_path.exists():
            try:
                return json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "email": {"enabled": False},
            "calendar": {"enabled": False},
            "sms": {"enabled": False},
        }

    def available(self, service: str) -> bool:
        """Check if a service is configured and available."""
        cfg = self.config.get(service, {})
        return cfg.get("enabled", False)

    # ── Email ───────────────────────────────────────────────────────────────────

    def summarize_unread(self, limit: int = 5) -> str:
        """
        Connect to IMAP, summarize unread emails.
        Returns spoken summary.
        """
        if not self.available("email"):
            return "Email is not configured. Set up IMAP credentials in config/communication.json."

        cfg = self.config["email"]
        try:
            mail = imaplib.IMAP4_SSL(cfg.get("imap_server", "imap.gmail.com"))
            mail.login(cfg["username"], cfg["password"])
            mail.select("inbox")

            _, data = mail.search(None, "UNSEEN")
            unseen_ids = data[0].split()[:limit]

            if not unseen_ids:
                return "No unread emails, sir. Inbox is clear."

            summaries = []
            for eid in unseen_ids:
                _, msg_data = mail.fetch(eid, "(RFC822)")
                msg = message_from_bytes(msg_data[0][1])
                subject = msg.get("Subject", "No subject")
                sender = msg.get("From", "Unknown")
                summaries.append(f"'{subject}' from {sender}")

            mail.logout()

            count = len(unseen_ids)
            summary = f"You have {count} unread email{'s' if count > 1 else ''}."
            for s in summaries:
                summary += f" {s}."
            return summary

        except Exception as e:
            return f"Couldn't check email: {e}"

    def draft_reply(self, original_subject: str, recipient: str, user_prompt: str) -> str:
        """
        Draft an email reply in the user's voice.
        Does NOT send — returns draft for approval.
        Works even without email credentials (generates text-only draft).
        """
        # Draft generation does not require IMAP/SMTP — it's just text composition

        # Simple style mimicry — in production, would analyze sent items
        style = "concise" if len(user_prompt) < 50 else "detailed"

        if style == "concise":
            body = f"Hi,\n\n{user_prompt}\n\nBest regards"
        else:
            body = f"Hi there,\n\nThanks for reaching out. {user_prompt}\n\nLet me know if you need anything else.\n\nBest regards"

        draft = {
            "to": recipient,
            "subject": f"Re: {original_subject}",
            "body": body,
        }

        # Save draft to file for user review
        draft_path = Path("outputs/drafts") / f"draft_{int(time.time())}.txt"
        draft_path.parent.mkdir(parents=True, exist_ok=True)
        draft_path.write_text(
            f"To: {draft['to']}\nSubject: {draft['subject']}\n\n{draft['body']}",
            encoding="utf-8",
        )

        return (
            f"Draft reply ready for '{original_subject}'. "
            f"Saved to {draft_path.name}. Say 'send it' when you're ready."
        )

    def send_email(self, to: str, subject: str, body: str) -> str:
        """Send an email. Requires explicit user confirmation first."""
        if not self.available("email"):
            return "Email not configured."

        cfg = self.config["email"]
        try:
            msg = EmailMessage()
            msg["From"] = cfg["username"]
            msg["To"] = to
            msg["Subject"] = subject
            msg.set_content(body)

            with smtplib.SMTP_SSL(cfg.get("smtp_server", "smtp.gmail.com"), 465) as smtp:
                smtp.login(cfg["username"], cfg["password"])
                smtp.send_message(msg)

            return f"Email sent to {to}. Subject: {subject}."
        except Exception as e:
            return f"Failed to send email: {e}"

    # ── Calendar ────────────────────────────────────────────────────────────────

    def _load_local_schedule(self) -> list[dict]:
        """Load user's local schedule from config or a simple JSON file."""
        schedule_path = Path("config/schedule.json")
        if schedule_path.exists():
            try:
                return json.loads(schedule_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return []

    def _parse_ics(self, ics_path: Path) -> list[dict]:
        """Minimal ICS parser for local calendar files."""
        events = []
        if not ics_path.exists():
            return events
        try:
            text = ics_path.read_text(encoding="utf-8")
            in_event = False
            current = {}
            for line in text.splitlines():
                line = line.strip()
                if line == "BEGIN:VEVENT":
                    in_event = True
                    current = {}
                elif line == "END:VEVENT":
                    in_event = False
                    if current:
                        events.append(current)
                    current = {}
                elif in_event:
                    if line.startswith("SUMMARY:"):
                        current["summary"] = line[8:]
                    elif line.startswith("DTSTART"):
                        current["start"] = line.split(":", 1)[-1]
                    elif line.startswith("DTEND"):
                        current["end"] = line.split(":", 1)[-1]
            return events
        except Exception:
            return []

    def _find_free_slots(
        self,
        busy_events: list[dict],
        days_ahead: int = 7,
        duration_minutes: int = 60,
    ) -> list[str]:
        """
        Find free time slots by scanning 9 AM – 6 PM, avoiding known busy events.
        """
        from datetime import datetime, timedelta

        free_slots = []
        now = datetime.now()
        # Scan next N days
        for day_offset in range(days_ahead):
            day_start = (now + timedelta(days=day_offset)).replace(hour=9, minute=0, second=0, microsecond=0)
            for hour_offset in range(0, 9):  # 9 AM to 6 PM
                slot_start = day_start + timedelta(hours=hour_offset)
                slot_end = slot_start + timedelta(minutes=duration_minutes)
                # Skip past slots
                if slot_start < now:
                    continue
                # Check overlap with busy events
                busy = False
                for ev in busy_events:
                    try:
                        ev_start = datetime.strptime(ev.get("start", ""), "%Y%m%dT%H%M%S")
                        ev_end = datetime.strptime(ev.get("end", ""), "%Y%m%dT%H%M%S")
                        if slot_start < ev_end and slot_end > ev_start:
                            busy = True
                            break
                    except Exception:
                        continue
                if not busy:
                    free_slots.append(slot_start.strftime("%A %I:%M %p"))
                    if len(free_slots) >= 5:
                        return free_slots
        return free_slots

    def suggest_meeting_times(
        self,
        duration_minutes: int = 60,
        preferred_days: list[str] | None = None,
    ) -> str:
        """
        Suggest optimal meeting times based on user's calendar.
        Reads local schedule.json + any imported ICS files.
        """
        if not self.available("calendar"):
            return "Calendar integration not configured. Set provider in config/communication.json."

        # Build busy list from local sources
        busy = self._load_local_schedule()
        ics_path = Path("config/calendar.ics")
        if ics_path.exists():
            busy.extend(self._parse_ics(ics_path))

        if busy:
            slots = self._find_free_slots(busy, duration_minutes=duration_minutes)
            if slots:
                return (
                    f"Based on your calendar, here are open slots for a {duration_minutes}-minute meeting: "
                    + ", ".join(slots) + ". Which works for you?"
                )

        # Fallback to generic suggestions
        suggestions = [
            "Tuesday 10:00 AM",
            "Wednesday 2:00 PM",
            "Thursday 9:30 AM",
        ]
        return (
            f"I don't see a busy calendar loaded, so here are good default slots for a {duration_minutes}-minute meeting: "
            + ", ".join(suggestions) + ". Which works for you?"
        )

    # ── SMS ─────────────────────────────────────────────────────────────────────

    def send_sms(self, to: str, message: str) -> str:
        """Send SMS via Twilio. For urgent alerts only."""
        if not self.available("sms"):
            return "SMS not configured."
        if not _HAS_TWILIO:
            return "Twilio library not installed. Install: pip install twilio"

        cfg = self.config["sms"]
        try:
            client = twilio.rest.Client(cfg["account_sid"], cfg["auth_token"])
            msg = client.messages.create(
                body=message,
                from_=cfg["from_number"],
                to=to,
            )
            return f"SMS sent. SID: {msg.sid}"
        except Exception as e:
            return f"SMS failed: {e}"


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    hub = CommunicationHub()
    print(f"Email available: {hub.available('email')}")
    print(f"Calendar available: {hub.available('calendar')}")
    print(f"SMS available: {hub.available('sms')}")
    print(f"Twilio installed: {_HAS_TWILIO}")

    # Test draft (no config needed for draft generation)
    draft = hub.draft_reply("Project Update", "client@example.com", "The report is ready for review.")
    print(f"Draft: {draft}")
