# -*- coding: utf-8 -*-
"""
JARVIS v13 — Project Forge
═══════════════════════════════════════════════════════════════════════════════
Breaks long-term goals into milestones, tracks progress,
generates reports, adjusts difficulty based on retention.

Example — Learning Spanish:
  1. User: "I want to learn Spanish in 6 months"
  2. ProjectForge breaks into milestones (A1 → A2 → B1)
  3. Schedules daily 15-min practice reminders via Scheduler
  4. Generates drills: vocabulary, conjugation, listening
  5. Tracks progress in MemoryRings
  6. Adjusts: if user misses 3 days, reduces daily load.
             If ahead, increases difficulty.

Works for: Fitness, career skills, reading lists, certifications, habits.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ── Optional integrations ─────────────────────────────────────────────────────
try:
    from modules.jarvis_scheduler import ProactiveScheduler
    _HAS_SCHEDULER = True
except Exception:
    _HAS_SCHEDULER = False

try:
    from modules.jarvis_memory_rings import MemoryRings
    _HAS_MEMORY_RINGS = True
except Exception:
    _HAS_MEMORY_RINGS = False

Project = dict[str, Any]


class ProjectForge:
    """
    Breaks long-term goals into milestones, tracks progress,
    generates reports, adjusts difficulty based on retention.
    """

    # Category → milestone title templates
    _MILESTONE_TEMPLATES: dict[str, list[str]] = {
        "language": [
            "Foundation & Alphabet",
            "Core Vocabulary Build",
            "Grammar & Structure",
            "Listening & Comprehension",
            "Conversation Practice",
            "Mastery & Final Review",
        ],
        "fitness": [
            "Assessment & Baseline",
            "Build Consistency",
            "Strength Foundation",
            "Endurance & Conditioning",
            "Peak Performance",
            "Maintenance & Habits",
        ],
        "career": [
            "Skill Gap Analysis",
            "Fundamentals Deep Dive",
            "Core Competency Build",
            "Advanced Techniques",
            "Portfolio / Capstone",
            "Interview & Negotiation Prep",
        ],
        "reading": [
            "Reading List Curation",
            "First Third Sprint",
            "Midpoint Analysis",
            "Second Third Sprint",
            "Thematic Deep Dive",
            "Synthesis & Reflection",
        ],
        "certification": [
            "Study Plan & Materials",
            "Domain 1 Mastery",
            "Domain 2 Mastery",
            "Practice Exams Round 1",
            "Weak Area Drill",
            "Final Review & Mock Test",
        ],
        "habits": [
            "Baseline & Trigger Mapping",
            "Week 1–2: Establish Cue",
            "Week 3–4: Build Routine",
            "Week 5–6: Increase Load",
            "Week 7–8: Stress Test",
            "Automation & Maintenance",
        ],
    }

    # Category → drill generators
    _DRILL_TEMPLATES: dict[str, list[dict]] = {
        "language": [
            {"type": "vocabulary", "title": "Vocabulary Flashcards", "instructions": "Review 10 new words. Use each in a sentence.", "estimated_minutes": 15},
            {"type": "conjugation", "title": "Verb Conjugation Drill", "instructions": "Conjugate 5 irregular verbs in present/past/future.", "estimated_minutes": 10},
            {"type": "listening", "title": "Listening Comprehension", "instructions": "Listen to a 3-min native clip. Summarize aloud.", "estimated_minutes": 15},
            {"type": "translation", "title": "Translation Challenge", "instructions": "Translate 5 sentences from native language to target.", "estimated_minutes": 10},
        ],
        "fitness": [
            {"type": "cardio", "title": "Cardio Interval Session", "instructions": "20 min intervals: 1 min fast, 1 min recovery.", "estimated_minutes": 20},
            {"type": "strength", "title": "Bodyweight Strength", "instructions": "3 rounds: squats, push-ups, planks. Record reps.", "estimated_minutes": 15},
            {"type": "flexibility", "title": "Mobility Flow", "instructions": "10-min dynamic stretch followed by 5-min static hold.", "estimated_minutes": 15},
            {"type": "recovery", "title": "Active Recovery", "instructions": "Light walk or yoga. Focus on breathing.", "estimated_minutes": 20},
        ],
        "career": [
            {"type": "concept_review", "title": "Concept Deep Dive", "instructions": "Pick one core concept. Explain it as if teaching a junior.", "estimated_minutes": 20},
            {"type": "coding_challenge", "title": "Timed Challenge", "instructions": "Solve one LeetCode / HackerRank problem at current level.", "estimated_minutes": 30},
            {"type": "case_study", "title": "Case Study Analysis", "instructions": "Read a case study. Identify 3 decisions and their trade-offs.", "estimated_minutes": 25},
            {"type": "mock_interview", "title": "Mock Interview Question", "instructions": "Record yourself answering one behavioral + one technical question.", "estimated_minutes": 15},
        ],
        "reading": [
            {"type": "summary", "title": "Chapter Summary", "instructions": "Write a 3-sentence summary of the last chapter read.", "estimated_minutes": 10},
            {"type": "analysis", "title": "Thematic Analysis", "instructions": "Identify one recurring theme. Cite 2 examples.", "estimated_minutes": 15},
            {"type": "reflection", "title": "Personal Reflection", "instructions": "How does the material connect to your own experience?", "estimated_minutes": 10},
            {"type": "recommendation", "title": "Curate Next Read", "instructions": "Find one related article or book to queue next.", "estimated_minutes": 10},
        ],
        "certification": [
            {"type": "flashcards", "title": "Flashcard Blitz", "instructions": "Drill 20 cards. Mark any missed for review.", "estimated_minutes": 15},
            {"type": "practice_questions", "title": "Practice Question Set", "instructions": "Complete 10 MCQs. Review rationales for wrong answers.", "estimated_minutes": 20},
            {"type": "scenario_analysis", "title": "Scenario Drill", "instructions": "Walk through one scenario. Document your decision tree.", "estimated_minutes": 25},
            {"type": "timed_test", "title": "Mini Timed Test", "instructions": "20 questions in 20 minutes. Simulate exam pressure.", "estimated_minutes": 20},
        ],
        "habits": [
            {"type": "tracking", "title": "Habit Tracker Review", "instructions": "Log yesterday's habit completion. Note any friction points.", "estimated_minutes": 5},
            {"type": "environment", "title": "Environment Audit", "instructions": "Identify one cue you can add or remove to make the habit easier.", "estimated_minutes": 10},
            {"type": "stacking", "title": "Habit Stack Design", "instructions": "Attach the new habit to an existing routine. Write the sequence.", "estimated_minutes": 10},
            {"type": "reward", "title": "Reward Calibration", "instructions": "Define a small immediate reward for today's completion.", "estimated_minutes": 5},
        ],
    }

    _GENERIC_MILESTONES = [
        "Kickoff & Planning",
        "Foundation Build",
        "Midpoint Review",
        "Advanced Push",
        "Final Sprint",
        "Goal Review",
    ]

    _GENERIC_DRILLS = [
        {"type": "review", "title": "Material Review", "instructions": "Review notes from last session. Identify 3 key takeaways.", "estimated_minutes": 15},
        {"type": "practice", "title": "Deliberate Practice", "instructions": "Spend 15 minutes on the weakest skill area.", "estimated_minutes": 15},
        {"type": "self_assessment", "title": "Self-Assessment", "instructions": "Rate confidence 1-10 on each sub-skill. Pick the lowest to work on.", "estimated_minutes": 10},
        {"type": "reflection", "title": "Weekly Reflection", "instructions": "What worked? What didn't? Adjust next week's plan.", "estimated_minutes": 10},
    ]

    def __init__(
        self,
        output_dir: Path | None = None,
        scheduler: Any | None = None,
        memory_rings: Any | None = None,
    ):
        self.output_dir = Path(output_dir or "outputs/projects")
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.scheduler = scheduler if scheduler is not None else None
        self.memory_rings = memory_rings if memory_rings is not None else None

    # ── Public API ───────────────────────────────────────────────────────────────

    def create_project(self, goal: str, deadline: str, category: str) -> Project:
        """Parse a goal into milestones and persist the project."""
        project_id = self._make_id(goal)
        milestones = self._parse_goal_to_milestones(goal, deadline, category)

        project: Project = {
            "project_id": project_id,
            "goal": goal,
            "deadline": deadline,
            "category": category.lower().strip(),
            "created_at": time.time(),
            "milestones": milestones,
            "check_ins": [],
            "last_adjusted_at": None,
        }

        self._save_project(project)

        if self.scheduler is not None and _HAS_SCHEDULER:
            self._schedule_reminder(project)

        if self.memory_rings is not None and _HAS_MEMORY_RINGS:
            try:
                self.memory_rings.record_decision(
                    topic=f"project:{project_id}",
                    decision=f"Created project '{goal}' with {len(milestones)} milestones",
                    outcome="pending",
                    cluster="PLANNING",
                    parameters={"category": category, "deadline": deadline},
                )
            except Exception as e:
                print(f"  [ProjectForge] MemoryRings record failed: {e}", flush=True)

        return project

    def check_in(self, project_id: str, milestone_id: str, progress_pct: int) -> str:
        """Log progress on a milestone and rebalance difficulty if needed."""
        project = self._load_project(project_id)
        if not project:
            return f"Project '{project_id}' not found."

        progress_pct = max(0, min(100, progress_pct))

        milestone = None
        for m in project.get("milestones", []):
            if m.get("milestone_id") == milestone_id:
                milestone = m
                break

        if milestone is None:
            return f"Milestone '{milestone_id}' not found in project '{project_id}'."

        # Only advance progress; a 0 check-in is just a missed day
        if progress_pct > 0:
            milestone["completion_pct"] = progress_pct
            if progress_pct >= 100:
                milestone["status"] = "completed"
            elif milestone["status"] == "pending":
                milestone["status"] = "active"
            else:
                milestone["status"] = "active"

        if milestone["status"] == "completed":
            self._activate_next_milestone(project, milestone_id)

        entry = {
            "timestamp": time.time(),
            "milestone_id": milestone_id,
            "progress_pct": progress_pct,
            "status": "completed" if progress_pct > 0 else "missed",
        }
        project.setdefault("check_ins", []).append(entry)

        self._apply_difficulty_adjustment(project)
        self._save_project(project)

        if self.memory_rings is not None and _HAS_MEMORY_RINGS:
            try:
                self.memory_rings.record_decision(
                    topic=f"project:{project_id}",
                    decision=f"Check-in on {milestone_id}: {progress_pct}%",
                    outcome="completed" if progress_pct > 0 else "missed",
                    cluster="ROUTINE_HEALTH",
                    parameters={"progress_pct": progress_pct, "milestone_id": milestone_id},
                )
            except Exception as e:
                print(f"  [ProjectForge] MemoryRings record failed: {e}", flush=True)

        if progress_pct >= 100:
            return f"Milestone '{milestone['title']}' completed!"
        if progress_pct > 0:
            return f"Logged {progress_pct}% on '{milestone['title']}'. Keep it up."
        return f"Noted missed check-in for '{milestone['title']}'. No worries — tomorrow is another day."

    def get_status(self, project_id: str) -> str:
        """Return a human-readable status report for a project."""
        project = self._load_project(project_id)
        if not project:
            return f"Project '{project_id}' not found."

        milestones = project.get("milestones", [])
        total = len(milestones)
        completed = sum(1 for m in milestones if m.get("status") == "completed")
        active = [m for m in milestones if m.get("status") == "active"]
        pending = [m for m in milestones if m.get("status") == "pending"]

        overall_pct = round(sum(m.get("completion_pct", 0) for m in milestones) / max(total, 1))

        lines = [
            f"--- Project Status: {project['goal']} ---",
            f"Overall: {overall_pct}% complete ({completed}/{total} milestones done)",
        ]

        if active:
            am = active[0]
            lines.append(
                f"Current milestone: '{am['title']}' ({am['completion_pct']}%) "
                f"-- difficulty {am['difficulty']}/5"
            )
        elif pending:
            lines.append(f"Next up: '{pending[0]['title']}' — difficulty {pending[0]['difficulty']}/5")

        weak = sorted(
            [m for m in milestones if m["status"] != "completed"],
            key=lambda x: x.get("completion_pct", 0),
        )
        if weak:
            lines.append(f"Weak area: '{weak[0]['title']}'")

        check_ins = project.get("check_ins", [])
        streak = 0
        for entry in reversed(check_ins):
            if entry.get("status") == "completed":
                streak += 1
            else:
                break
        if streak:
            lines.append(f"Current streak: {streak} check-in(s)")

        return "\n".join(lines)

    def generate_drills(self, project_id: str) -> list[dict]:
        """Return lightweight practice drills tailored to the project."""
        project = self._load_project(project_id)
        if not project:
            return []

        category = project.get("category", "default")
        templates = self._DRILL_TEMPLATES.get(category, self._GENERIC_DRILLS)

        difficulty = 3
        for m in project.get("milestones", []):
            if m.get("status") == "active":
                difficulty = m.get("difficulty", 3)
                break
            elif m.get("status") == "pending" and difficulty == 3:
                difficulty = m.get("difficulty", 3)

        drills = []
        for i, tmpl in enumerate(templates):
            drill = {
                "drill_id": f"{project_id}_drill_{i}",
                "type": tmpl["type"],
                "title": tmpl["title"],
                "instructions": tmpl["instructions"],
                "difficulty": max(1, min(5, difficulty)),
                "estimated_minutes": tmpl["estimated_minutes"],
            }
            drills.append(drill)

        return drills

    def adjust_difficulty(self, project_id: str) -> None:
        """Internal difficulty rebalancing based on recent check-ins."""
        project = self._load_project(project_id)
        if not project:
            return

        self._apply_difficulty_adjustment(project)
        self._save_project(project)

    # ── Persistence ──────────────────────────────────────────────────────────────

    def _save_project(self, project: dict) -> None:
        path = self.output_dir / f"{project['project_id']}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(project, f, indent=2, ensure_ascii=False)

    def _load_project(self, project_id: str) -> dict | None:
        path = self.output_dir / f"{project_id}.json"
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"  [ProjectForge] Failed to load {project_id}: {e}", flush=True)
            return None

    # ── Milestone generation ─────────────────────────────────────────────────────

    def _parse_goal_to_milestones(
        self,
        goal: str,
        deadline: str,
        category: str,
    ) -> list[dict]:
        """Simple heuristic milestone generator."""
        cat = category.lower().strip()
        templates = self._MILESTONE_TEMPLATES.get(cat, self._GENERIC_MILESTONES)

        target_dt = self._resolve_deadline(deadline)
        start_dt = datetime.now()

        total_days = max(1, (target_dt - start_dt).days)
        step = max(1, total_days // max(len(templates), 1))

        milestones = []
        for i, title in enumerate(templates):
            target = start_dt + timedelta(days=step * (i + 1))
            if i == len(templates) - 1:
                target = target_dt

            milestones.append({
                "milestone_id": f"ms_{i}",
                "title": title,
                "target_date": target.strftime("%Y-%m-%d"),
                "difficulty": 3,
                "status": "pending",
                "completion_pct": 0,
                "check_ins": [],
            })

        if milestones:
            milestones[0]["status"] = "active"

        return milestones

    # ── Helpers ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _make_id(text: str) -> str:
        """Generate a stable project id from goal text."""
        slug = "".join(c if c.isalnum() else "_" for c in text.lower().strip())[:40]
        uid = uuid.uuid4().hex[:6]
        return f"{slug}_{uid}"

    def _resolve_deadline(self, deadline: str) -> datetime:
        """Parse a deadline string into a datetime."""
        deadline = deadline.strip().lower()
        now = datetime.now()

        try:
            return datetime.strptime(deadline, "%Y-%m-%d")
        except ValueError:
            pass

        m = re.match(r"(\d+)\s*(month|week|day|year)s?", deadline)
        if m:
            num = int(m.group(1))
            unit = m.group(2)
            if unit == "month":
                return now + timedelta(days=num * 30)
            if unit == "week":
                return now + timedelta(weeks=num)
            if unit == "day":
                return now + timedelta(days=num)
            if unit == "year":
                return now + timedelta(days=num * 365)

        print(
            f"  [ProjectForge] Could not parse deadline '{deadline}', defaulting to 30 days.",
            flush=True,
        )
        return now + timedelta(days=30)

    def _activate_next_milestone(self, project: dict, completed_milestone_id: str) -> None:
        """Find the next pending milestone and set it to active."""
        milestones = project.get("milestones", [])
        found = False
        for m in milestones:
            if found and m.get("status") == "pending":
                m["status"] = "active"
                break
            if m.get("milestone_id") == completed_milestone_id:
                found = True

    def _apply_difficulty_adjustment(self, project: dict) -> None:
        """Adjust milestone difficulty based on the last 3 check-ins."""
        check_ins = project.get("check_ins", [])
        if len(check_ins) < 3:
            return

        last_three = check_ins[-3:]
        completed_count = sum(1 for c in last_three if c.get("status") == "completed")
        missed_count = sum(1 for c in last_three if c.get("status") == "missed")

        changed = False
        if completed_count == 3:
            for m in project.get("milestones", []):
                if m.get("status") in ("pending", "active"):
                    m["difficulty"] = min(5, m.get("difficulty", 3) + 1)
            changed = True
        elif missed_count >= 2:
            for m in project.get("milestones", []):
                if m.get("status") in ("pending", "active"):
                    m["difficulty"] = max(1, m.get("difficulty", 3) - 1)
            changed = True

        if changed:
            project["last_adjusted_at"] = time.time()

    def _schedule_reminder(self, project: dict) -> None:
        """Add a daily practice reminder to the scheduler."""
        if not self.scheduler:
            return
        try:
            self.scheduler.add_job(
                name=f"project_reminder_{project['project_id']}",
                cron_str="0 9 * * *",
                handler=lambda: f"Reminder: time to work on '{project['goal']}'.",
                speak=True,
            )
            print(
                f"  [ProjectForge] Scheduled daily reminder for '{project['goal']}'.",
                flush=True,
            )
        except Exception as e:
            print(f"  [ProjectForge] Scheduler add_job failed: {e}", flush=True)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import shutil

    test_dir = Path("outputs/projects/_smoke_test")
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True, exist_ok=True)

    forge = ProjectForge(output_dir=test_dir)

    # 1. Create a language project
    project = forge.create_project(
        goal="Learn Spanish in 6 months",
        deadline="6 months",
        category="language",
    )
    pid = project["project_id"]
    print(f"Created project: {pid}")
    print(f"Milestones: {[m['title'] for m in project['milestones']]}")

    # 2. Check-in (some progress)
    print(f"\nCheck-in 1: {forge.check_in(pid, 'ms_0', 50)}")

    # 3. Check-in (complete milestone)
    print(f"Check-in 2: {forge.check_in(pid, 'ms_0', 100)}")

    # 4. Partial check-in on next milestone
    print(f"Check-in 3: {forge.check_in(pid, 'ms_1', 30)}")

    # 5. Generate drills
    drills = forge.generate_drills(pid)
    print(f"\nDrills ({len(drills)}):")
    for d in drills:
        print(f"  - {d['title']} ({d['type']}, diff {d['difficulty']})")

    # 6. Status
    print(f"\nStatus:\n{forge.get_status(pid)}")

    # 7. Difficulty boost test — three more completed check-ins
    print("\n--- Difficulty boost test ---")
    forge.check_in(pid, "ms_1", 60)
    forge.check_in(pid, "ms_1", 70)
    forge.check_in(pid, "ms_1", 80)
    reloaded = forge._load_project(pid)
    print(f"Active milestone difficulty after 3 completed: {reloaded['milestones'][1]['difficulty']}")

    # 8. Difficulty drop test — 2 missed in last 3
    print("\n--- Difficulty drop test ---")
    reloaded["check_ins"] = [
        {"timestamp": time.time(), "milestone_id": "ms_1", "progress_pct": 0, "status": "missed"},
        {"timestamp": time.time(), "milestone_id": "ms_1", "progress_pct": 0, "status": "missed"},
        {"timestamp": time.time(), "milestone_id": "ms_1", "progress_pct": 80, "status": "completed"},
    ]
    forge._save_project(reloaded)
    forge.adjust_difficulty(pid)
    reloaded = forge._load_project(pid)
    print(f"Active milestone difficulty after 2 missed: {reloaded['milestones'][1]['difficulty']}")

    # Cleanup
    shutil.rmtree(test_dir)
    print("\nSmoke test passed.")
