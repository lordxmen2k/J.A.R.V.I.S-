# -*- coding: utf-8 -*-
"""
JARVIS v13 — Lie Detector (Multimodal)
═══════════════════════════════════════════════════════════════════════════════
Voice-stress + visual-stress lie detection.

Voice indicators:
  • Pitch jitter (micro-tremors increase under cognitive load)
  • Speaking rate shifts
  • Energy consistency (vocal tension changes)
  • Spectral shift (higher frequency = tension)
  • Pause patterns (hesitation, micro-silences)

Visual indicators (via Ollama moondream):
  • Eye contact (looking away = stress)
  • Facial expression (tense vs relaxed)
  • Hand gestures (touching face/neck = nervous)
  • Mouth tension (forced smile = stress)

Requires: numpy, scipy, sounddevice, opencv
"""

from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

try:
    import scipy.signal
    _HAS_SCIPY = True
except ImportError:
    _HAS_SCIPY = False

try:
    import sounddevice as sd
    _HAS_SD = True
except ImportError:
    _HAS_SD = False


class LieDetector:
    """
    Multimodal voice + visual stress analysis with baseline comparison.
    """

    SAMPLE_RATE = 16000
    RECORD_SECONDS = 4.0

    def __init__(self, baseline_dir: Path | None = None, vision_analyzer=None):
        self.baseline_dir = baseline_dir or Path("outputs/lie_detector")
        self.baseline_dir.mkdir(parents=True, exist_ok=True)
        self._baseline: dict | None = None
        self._visual_baseline: dict | None = None
        self._baseline_path = self.baseline_dir / "baseline.json"
        self._visual_baseline_path = self.baseline_dir / "visual_baseline.json"
        self._history: list[dict] = []
        self.vision_analyzer = vision_analyzer
        self._load_baseline()

    def available(self) -> bool:
        return _HAS_SCIPY and _HAS_SD

    # ── Baseline management ──────────────────────────────────────────────────────

    def _load_baseline(self) -> None:
        if self._baseline_path.exists():
            try:
                with open(self._baseline_path, "r", encoding="utf-8") as f:
                    self._baseline = json.load(f)
            except Exception:
                self._baseline = None
        if self._visual_baseline_path.exists():
            try:
                with open(self._visual_baseline_path, "r", encoding="utf-8") as f:
                    self._visual_baseline = json.load(f)
            except Exception:
                self._visual_baseline = None

    def _save_baseline(self) -> None:
        if self._baseline:
            with open(self._baseline_path, "w", encoding="utf-8") as f:
                json.dump(self._baseline, f)
        if self._visual_baseline:
            with open(self._visual_baseline_path, "w", encoding="utf-8") as f:
                json.dump(self._visual_baseline, f)

    def has_baseline(self) -> bool:
        return self._baseline is not None

    def has_visual_baseline(self) -> bool:
        return self._visual_baseline is not None

    def clear_baseline(self) -> None:
        self._baseline = None
        self._visual_baseline = None
        for p in (self._baseline_path, self._visual_baseline_path):
            if p.exists():
                p.unlink()

    # ── Audio capture ────────────────────────────────────────────────────────────

    def capture_audio(self, duration: float = 4.0) -> np.ndarray | None:
        if not _HAS_SD:
            return None
        samples = int(self.SAMPLE_RATE * duration)
        try:
            audio = sd.rec(samples, samplerate=self.SAMPLE_RATE, channels=1, dtype="float32")
            sd.wait()
            return audio.flatten()
        except Exception as e:
            print(f"  [LieDetector] Recording failed: {e}", flush=True)
            return None

    # ── Feature extraction ───────────────────────────────────────────────────────

    def _extract(self, audio: np.ndarray) -> dict:
        sr = self.SAMPLE_RATE
        duration = len(audio) / sr
        rms = float(np.sqrt(np.mean(audio ** 2)))
        rms_db = 20 * math.log10(rms + 1e-10)

        pitch, jitter = self._pitch_and_jitter(audio, sr)
        frame_len = int(sr * 0.02)
        if len(audio) < frame_len:
            frame_len = len(audio)
        frames = audio[:len(audio) - len(audio) % frame_len].reshape(-1, frame_len)
        frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
        energy_mean = float(np.mean(frame_rms))
        energy_std = float(np.std(frame_rms))
        energy_cv = (energy_std / energy_mean) if energy_mean > 0 else 0.0

        silence_threshold = energy_mean * 0.3
        non_silent_ratio = float(np.mean(frame_rms > silence_threshold))

        n_fft = min(2048, len(audio))
        if n_fft >= 512:
            freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
            mag = np.abs(np.fft.rfft(audio[:n_fft], n=n_fft))
            centroid = float(np.sum(freqs * mag) / (np.sum(mag) + 1e-10))
        else:
            centroid = 0.0

        zcr = float(np.mean(np.abs(np.diff(np.sign(audio)))) / 2.0)
        long_pause_frames = np.sum(frame_rms < silence_threshold)
        pause_ratio = float(long_pause_frames / len(frame_rms)) if len(frame_rms) > 0 else 0.0

        return {
            "pitch": pitch, "jitter": jitter,
            "energy_mean": energy_mean, "energy_cv": energy_cv,
            "non_silent_ratio": non_silent_ratio,
            "spectral_centroid": centroid,
            "zcr": zcr, "pause_ratio": pause_ratio,
            "duration": duration, "timestamp": time.time(),
        }

    def _pitch_and_jitter(self, audio: np.ndarray, sr: int) -> tuple[float, float]:
        frame_len = int(sr * 0.03)
        hop = int(sr * 0.01)
        pitches = []
        for start in range(0, len(audio) - frame_len, hop):
            segment = audio[start:start + frame_len]
            if np.max(np.abs(segment)) < 0.001:
                pitches.append(0.0)
                continue
            p = self._frame_pitch(segment, sr)
            pitches.append(p)
        pitches = np.array(pitches)
        valid = pitches[pitches > 0]
        if len(valid) == 0:
            return 0.0, 0.0
        mean_pitch = float(np.mean(valid))
        periods = 1.0 / valid
        jitter = float(np.std(periods) / np.mean(periods)) if np.mean(periods) > 0 else 0.0
        return mean_pitch, jitter

    def _frame_pitch(self, segment: np.ndarray, sr: int) -> float:
        corr = np.correlate(segment, segment, mode="full")
        corr = corr[len(corr) // 2:]
        min_lag = int(sr / 400)
        max_lag = int(sr / 50)
        if max_lag >= len(corr):
            max_lag = len(corr) - 1
        if min_lag >= max_lag:
            return 0.0
        peak_idx = min_lag + np.argmax(corr[min_lag:max_lag])
        if corr[peak_idx] <= 0:
            return 0.0
        return float(sr / peak_idx)

    # ── Baseline recording ─────────────────────────────────────────────────────────

    def record_baseline(self, audio: np.ndarray | None = None, visual: dict | None = None) -> str:
        if audio is None:
            audio = self.capture_audio(duration=self.RECORD_SECONDS)
            if audio is None:
                return "I couldn't access the microphone, sir."

        self._baseline = self._extract(audio)
        self._save_baseline()
        self._history.clear()

        if visual:
            self._visual_baseline = visual
            self._save_baseline()

        pitch = self._baseline["pitch"]
        return random.choice([
            f"Baseline recorded. Your resting pitch is approximately {pitch:.0f} Hertz. I am now calibrated for deception detection.",
            "Truthful baseline established. Your vocal signature is logged. Let the games begin, sir.",
            "Calibrated. I now know what you sound like when you're being honest. This should be interesting.",
        ])

    # ── Single-statement analysis ──────────────────────────────────────────────────

    def analyze_statement(self, audio: np.ndarray | None = None, visual: dict | None = None) -> str:
        if not self.has_baseline():
            return "I don't have a baseline yet. Say 'establish baseline' first."
        if audio is None:
            audio = self.capture_audio(duration=self.RECORD_SECONDS)
            if audio is None:
                return "Microphone access failed. Cannot analyze."

        features = self._extract(audio)
        voice_score, voice_flags = self._compare(features, self._baseline)

        # Combine with visual if available
        visual_score = 0
        visual_flags = []
        if visual and self._visual_baseline:
            visual_score = visual.get("visual_score", 0)
            # Compare visual: higher than baseline = stress
            base_v = self._visual_baseline.get("visual_score", 0)
            if visual_score > base_v + 15:
                visual_flags.append("visual_stress_elevated")
        elif visual:
            visual_score = visual.get("visual_score", 0)

        # Weighted combination: 60% voice, 40% visual
        if visual_score > 0:
            combined = int(voice_score * 0.6 + visual_score * 0.4)
        else:
            combined = int(voice_score)

        all_flags = voice_flags + visual_flags
        return self._verdict(combined, all_flags, voice_score=voice_score, visual_score=visual_score)

    def _compare(self, f: dict, baseline: dict) -> tuple[float, list[str]]:
        """Compare statement features to baseline. Good liars can be calm,
        so we down-weight calmness (jitter/energy) and up-weight
        hesitation, spectral shifts, and vocal roughness.
        Base floor of 8 so perfectly calm speech doesn't hit zero."""
        score = 8.0  # natural floor — even calm speech has some variation
        flags = []

        # Jitter: good liars are calm — require large deviation to score
        if baseline["jitter"] > 0:
            jitter_ratio = f["jitter"] / baseline["jitter"]
            if jitter_ratio > 2.2:
                score += 12
                flags.append("high_jitter")
            elif jitter_ratio > 1.6:
                score += 6
                flags.append("elevated_jitter")

        # Energy CV: calm is normal — only big swings score
        if baseline["energy_cv"] > 0:
            cv_ratio = f["energy_cv"] / baseline["energy_cv"]
            if cv_ratio > 2.0:
                score += 14
                flags.append("energy_inconsistent")
            elif cv_ratio > 1.4:
                score += 7
                flags.append("energy_shift")

        # Spectral centroid: timbre shifts are harder to fake
        if baseline["spectral_centroid"] > 0:
            cent_ratio = f["spectral_centroid"] / baseline["spectral_centroid"]
            if cent_ratio > 1.3:
                score += 18
                flags.append("bright_timbre")
            elif cent_ratio < 0.7:
                score += 14
                flags.append("muffled_timbre")

        # Pause ratio: hesitation is the real cue — weighted heavily
        pause_threshold = baseline["pause_ratio"] * 1.4 + 0.08
        if f["pause_ratio"] > pause_threshold:
            score += 22
            flags.append("hesitation")
        elif f["pause_ratio"] < baseline["pause_ratio"] * 0.5:
            score += 8
            flags.append("rushed_speech")

        # ZCR: vocal roughness when stressed
        if baseline["zcr"] > 0:
            zcr_ratio = f["zcr"] / baseline["zcr"]
            if zcr_ratio > 1.5:
                score += 16
                flags.append("rough_vocal_quality")

        # Non-silent ratio: too sparse = hiding something
        if f["non_silent_ratio"] < baseline["non_silent_ratio"] * 0.5:
            score += 12
            flags.append("sparse_speech")

        return min(score, 100), flags

    def _verdict(self, score: float, flags: list[str], voice_score: float = 0, visual_score: float = 0) -> str:
        if score < 15:
            return random.choice([
                "Clean read. No stress indicators detected. Your vocal signature matches baseline. I'll buy it.",
                "Smooth as silk. That sounded honest to me.",
            ])
        if score < 40:
            return random.choice([
                f"Slightly elevated stress. Score: {score:.0f}/100. Could be a lie, could just be you thinking hard.",
                f"Some vocal tension detected — {score:.0f}/100. Not enough to convict, but enough to raise an eyebrow.",
            ])
        if score < 65:
            return random.choice([
                f"Multiple stress indicators. Score: {score:.0f}/100. Pitch jitter, energy variance, spectral shifts.",
                f"That one scored {score:.0f}. Your voice wobbled and you hesitated. I'd call your bluff.",
            ])
        if score < 85:
            return random.choice([
                f"High stress profile. Score: {score:.0f}/100. Your vocal cords are practically screaming fiction.",
                f"{score:.0f}. Significant instability and irregular pauses. That statement has... fiction energy.",
            ])
        return random.choice([
            f"RED FLAG. Score: {score:.0f}/100. That was not a truthful utterance, sir.",
            f"{score:.0f}. Off the charts. Micro-tremors, spectral shifts, hesitation. Pinocchio would be jealous.",
        ])

    def quick_detect(self, audio: np.ndarray) -> str:
        features = self._extract(audio)
        score = 0.0
        flags = []
        if features["jitter"] > 0.08:
            score += 20
            flags.append("high_jitter")
        if features["energy_cv"] > 0.6:
            score += 18
            flags.append("energy_inconsistent")
        if features["spectral_centroid"] > 2800:
            score += 15
            flags.append("bright_timbre")
        if features["pause_ratio"] > 0.45:
            score += 15
            flags.append("hesitation")
        if features["zcr"] > 0.08:
            score += 12
            flags.append("rough_quality")
        return self._verdict(min(score, 100), flags)

    # ── Multi-statement game mode (multimodal) ─────────────────────────────────────

    def start_multi_statement_game(self, statement_count: int = 3) -> str:
        self._game_state = {
            "active": True,
            "count": statement_count,
            "recorded_voice": [],
            "recorded_visual": [],
            "index": 0,
        }
        return (
            f"Lie detection game — {statement_count} statements. "
            "I'll analyze both your voice and your face for each statement. "
            "One at a time, please."
        )

    def record_game_statement(self, audio: np.ndarray | None = None, visual: dict | None = None) -> str:
        if not hasattr(self, "_game_state") or not self._game_state.get("active"):
            return "No game in progress."

        if audio is None:
            audio = self.capture_audio(duration=self.RECORD_SECONDS)
            if audio is None:
                return "Recording failed. Try again."

        voice_features = self._extract(audio)
        self._game_state["recorded_voice"].append(voice_features)
        if visual:
            self._game_state["recorded_visual"].append(visual)
        self._game_state["index"] += 1

        recorded = self._game_state["index"]
        total = self._game_state["count"]

        if recorded < total:
            return f"Statement {recorded} recorded. {total - recorded} more to go."
        return self._game_verdict()

    def _game_verdict(self) -> str:
        voice_stmts = self._game_state["recorded_voice"]
        visual_stmts = self._game_state.get("recorded_visual", [])
        mode = self._game_state.get("mode", "find_lie")
        if len(voice_stmts) < 2:
            return "Need at least 2 statements."

        scores = []
        for i, vfeat in enumerate(voice_stmts):
            if self._baseline:
                vscore, _ = self._compare(vfeat, self._baseline)
            else:
                vscore = self._quick_score(vfeat)

            # Add visual score if available
            if i < len(visual_stmts) and visual_stmts[i]:
                vis_score = visual_stmts[i].get("visual_score", 0)
                if self._visual_baseline:
                    base_v = self._visual_baseline.get("visual_score", 0)
                    if vis_score > base_v + 10:
                        vscore += 10
                else:
                    vscore += vis_score * 0.3

            scores.append(min(vscore, 100))

        self._game_state["active"] = False
        mode = self._game_state.get("mode", "find_lie")

        # YOUR RULE: 0 = lie (unnaturally flat), > 0 = truth (natural variation)
        lowest_score = min(scores)
        lowest_idx = scores.index(lowest_score)
        highest_score = max(scores)
        highest_idx = scores.index(highest_score)

        lines = ["Game over. Multimodal analysis complete."]

        if mode == "find_truth":
            # Find truth: highest score = most natural = most truthful
            target_idx = highest_idx
            target_score = highest_score
            for i, s in enumerate(scores, 1):
                bar = "█" * int(s / 5) + "░" * (20 - int(s / 5))
                marker = " ← LIKELY TRUTH" if i - 1 == target_idx else ""
                lines.append(f"  Statement {i}: [{bar}] {s:.0f}/100{marker}")
            lines.append("")
            lines.append(f"Statement {target_idx + 1} showed the most natural vocal variation ({target_score:.0f}/100). That's the one that rings true.")

        else:
            # Find lie: ONLY score == 0 is a confirmed lie
            for i, s in enumerate(scores, 1):
                bar = "█" * int(s / 5) + "░" * (20 - int(s / 5))
                marker = ""
                lines.append(f"  Statement {i}: [{bar}] {s:.0f}/100{marker}")

            lines.append("")
            if lowest_score <= 10:
                lines.append(f"Statement {lowest_idx + 1} scored {lowest_score:.0f}/100 — suspiciously flat. No micro-variation, no natural speech texture. That's the rehearsed one.")
            else:
                lines.append("All statements scored above the flatline threshold — they all show natural vocal variation.")
                lines.append(f"Lowest score was Statement {lowest_idx + 1} at {lowest_score:.0f}/100, well within normal truthful range.")
                lines.append("Either all three are true, or the liar is too composed for this mic.")

        return "\n".join(lines)

    def _quick_score(self, f: dict) -> float:
        """Baseline-less quick scoring. Floor of 8 so calm speech
        doesn't hit zero. Weights hesitation and timbre shifts
        over calmness — good liars can be calm."""
        score = 8.0
        if f["jitter"] > 0.12:
            score += 10
        if f["energy_cv"] > 0.8:
            score += 12
        if f["spectral_centroid"] > 3000:
            score += 18
        elif f["spectral_centroid"] < 1500:
            score += 14
        if f["pause_ratio"] > 0.50:
            score += 22
        if f["zcr"] > 0.10:
            score += 14
        if f["non_silent_ratio"] < 0.40:
            score += 10
        return min(score, 100)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    ld = LieDetector()
    print(f"Available: {ld.available()}")
    print(f"Has baseline: {ld.has_baseline()}")
