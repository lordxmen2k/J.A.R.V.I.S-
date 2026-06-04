# -*- coding: utf-8 -*-
"""
JARVIS v13 — Voice Analyzer
═══════════════════════════════════════════════════════════════════════════════
Analyzes the user's voice from captured audio and returns cheeky,
personality-driven observations about how they sound.

Requires: numpy, scipy (already pulled in by faster-whisper)
"""

from __future__ import annotations

import math
import random
from pathlib import Path
from typing import Any

import numpy as np

try:
    import scipy.signal
    import scipy.fft
    _HAS_SCIPY = True
except ImportError:
    _HAS_SCIPY = False


class VoiceAnalyzer:
    """
    Extracts voice features from raw audio and generates cheeky JARVIS responses.
    """

    SAMPLE_RATE = 16000  # faster-whisper default

    def __init__(self):
        self._history: list[dict] = []  # keep last N analyses for trending

    def available(self) -> bool:
        return _HAS_SCIPY

    # ── Public API ───────────────────────────────────────────────────────────────

    def analyze(self, audio: np.ndarray, transcript: str, sample_rate: int = 16000) -> str:
        """
        Analyze captured audio + transcript and return a cheeky observation.

        audio:       1-D float32 numpy array (mono, already captured by STT)
        transcript:  Whisper transcription of the same audio
        sample_rate: e.g. 16000
        """
        if not self.available():
            return "My ears are working, but my audio analysis circuits seem to be on holiday."

        if len(audio) < sample_rate * 0.3:  # less than 300ms
            return "That was too brief for me to get a proper read on your voice, sir."

        features = self._extract_features(audio, transcript, sample_rate)
        self._history.append(features)
        if len(self._history) > 10:
            self._history.pop(0)

        return self._generate_response(features)

    # ── Feature extraction ───────────────────────────────────────────────────────

    def _extract_features(self, audio: np.ndarray, transcript: str, sr: int) -> dict:
        """Extract voice features."""
        duration = len(audio) / sr
        rms = float(np.sqrt(np.mean(audio ** 2)))
        rms_db = 20 * math.log10(rms + 1e-10)

        # Pitch estimation via autocorrelation
        pitch_hz = self._estimate_pitch(audio, sr)

        # Speaking rate: words per minute
        words = len(transcript.split())
        wpm = (words / duration) * 60.0 if duration > 0 else 0.0

        # Spectral centroid (brightness)
        centroid = self._spectral_centroid(audio, sr)

        # Energy variance (dynamic range)
        frame_len = int(sr * 0.02)  # 20ms frames
        frames = audio[:len(audio) - len(audio) % frame_len].reshape(-1, frame_len)
        frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
        dynamic_range = float(np.max(frame_rms) / (np.min(frame_rms) + 1e-10))

        # Zero-crossing rate (roughness / breathiness proxy)
        zcr = float(np.mean(np.abs(np.diff(np.sign(audio)))) / 2.0)

        return {
            "duration": duration,
            "rms_db": rms_db,
            "pitch_hz": pitch_hz,
            "words": words,
            "wpm": wpm,
            "spectral_centroid": centroid,
            "dynamic_range": dynamic_range,
            "zcr": zcr,
            "transcript": transcript,
        }

    def _estimate_pitch(self, audio: np.ndarray, sr: int) -> float:
        """Estimate fundamental frequency via autocorrelation."""
        # Use a 30ms window in the middle of the audio (avoid silence at ends)
        mid = len(audio) // 2
        win = int(sr * 0.03)
        start = max(0, mid - win)
        end = min(len(audio), mid + win)
        segment = audio[start:end]

        if len(segment) < sr * 0.02:
            return 0.0

        # Autocorrelation
        corr = np.correlate(segment, segment, mode="full")
        corr = corr[len(corr) // 2:]

        # Find first peak after minimum lag (80 Hz ~ 200 samples @ 16kHz)
        min_lag = int(sr / 400)   # 400 Hz max
        max_lag = int(sr / 50)    # 50 Hz min

        if max_lag >= len(corr):
            max_lag = len(corr) - 1

        peak_idx = min_lag + np.argmax(corr[min_lag:max_lag])
        if corr[peak_idx] <= 0:
            return 0.0

        pitch = sr / peak_idx
        return float(pitch)

    def _spectral_centroid(self, audio: np.ndarray, sr: int) -> float:
        """Spectral centroid — brightness of voice."""
        n_fft = min(2048, len(audio))
        if n_fft < 512:
            return 0.0
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
        mag = np.abs(np.fft.rfft(audio[:n_fft], n=n_fft))
        if np.sum(mag) == 0:
            return 0.0
        return float(np.sum(freqs * mag) / np.sum(mag))

    # ── Response generation ──────────────────────────────────────────────────────

    def _generate_response(self, f: dict) -> str:
        """Build a cheeky, personality-driven response from features."""
        lines = []
        pitch = f["pitch_hz"]
        wpm = f["wpm"]
        rms_db = f["rms_db"]
        centroid = f["spectral_centroid"]
        dynamic = f["dynamic_range"]

        # ── Pitch-based character ──
        if pitch > 0:
            if pitch < 85:
                lines.append(random.choice([
                    "That is a commanding baritone. Very authoritative, sir.",
                    "Your voice has gravitas. You could narrate documentaries.",
                    "Deep and resonant. Definitely human. A commanding one.",
                ]))
            elif pitch < 120:
                lines.append(random.choice([
                    "Mid-range pitch. Warm, approachable, very human.",
                    "Balanced vocal register. You sound like someone who knows what they want.",
                    "Solid mid-tones. Not a robot. I'd vouch for you at any checkpoint.",
                ]))
            elif pitch < 180:
                lines.append(random.choice([
                    "A bit higher on the spectrum. Energetic. Enthusiastic, even.",
                    "Your pitch suggests optimism. Or possibly too much coffee.",
                    "Bright vocal tone. If you were an alien, you'd be the friendly kind.",
                ]))
            else:
                lines.append(random.choice([
                    "That is a high pitch. Are you excited, or did I catch you mid-sneeze?",
                    "Vocally, you are in the stratosphere. Very chipper, sir.",
                    "High and clear. Either you're very happy, or you're secretly a dolphin.",
                ]))

        # ── Speaking rate ──
        if wpm > 180:
            lines.append(random.choice([
                f"And you are speaking at approximately {wpm:.0f} words per minute. That is auctioneer territory.",
                "Your tempo suggests either urgency or a caffeine overdose.",
                "Slow down, sir. My processors can keep up, but my feelings might get overwhelmed.",
            ]))
        elif wpm > 140:
            lines.append(random.choice([
                f"Around {wpm:.0f} words per minute. Confident, brisk, efficient.",
                "Good pace. Not rushed, not sluggish. CEO energy.",
            ]))
        elif wpm > 100:
            lines.append(random.choice([
                f"About {wpm:.0f} words per minute. Measured. Deliberate. Wise.",
                "A thoughtful cadence. You choose your words carefully. I respect that.",
            ]))
        elif wpm > 0:
            lines.append(random.choice([
                f"Only {wpm:.0f} words per minute. Are you meditating, or just savoring the sound of your own voice?",
                "Very... deliberate... pace. I have time to write poetry between your words.",
            ]))

        # ── Volume / energy ──
        if rms_db > -15:
            lines.append(random.choice([
                "And you are quite loud. I can hear you from the next room. Assertive.",
                "High energy output. Are you making a speech, or leading a charge?",
            ]))
        elif rms_db < -35:
            lines.append(random.choice([
                "Very soft-spoken. Intimate. Almost conspiratorial.",
                "You are whispering. Are we sharing secrets, or is the microphone just far away?",
            ]))

        # ── Spectral brightness ──
        if centroid > 2500:
            lines.append(random.choice([
                "Bright timbre. Your voice cuts through noise. Good for command, less for lullabies.",
                "Sharp overtones. Crisp. Clear. Possibly slightly terrifying to small animals.",
            ]))
        elif centroid < 1200:
            lines.append(random.choice([
                "Warm, mellow tone. Like listening to jazz on a rainy Sunday.",
                "Soft spectral profile. Soothing. I could listen to you read technical manuals.",
            ]))

        # ── Dynamic range ──
        if dynamic > 20:
            lines.append(random.choice([
                "Huge dynamic range. You go from whisper to shout in the same breath. Dramatic.",
                "Very expressive volume shifts. Are you an actor, sir?",
            ]))
        elif dynamic < 3:
            lines.append(random.choice([
                "Very consistent volume. Steady as a metronome. Are you a news anchor?",
                "Flat dynamic range. Either you're very calm, or you're reading from a script.",
            ]))

        # ── Overall verdict ──
        if not lines:
            return "You sound... like you. Which is the best kind of sound, sir."

        # Build the response
        intro = random.choice([
            "Analyzing your vocal signature...",
            "Running acoustic analysis on your voice...",
            "Listening to your voice profile...",
            "My ears have processed your audio...",
        ])

        verdict = random.choice([
            "Verdict: one hundred percent human. Probably.",
            "Conclusion: definitely human. Unless aliens have gotten very good at impressions.",
            "Assessment: human. Warm, breathing, slightly unpredictable human.",
            "Final read: terrestrial origin. No tentacles detected.",
        ])

        body = " ".join(lines[:3])  # max 3 observations
        return f"{intro} {body} {verdict}"


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    va = VoiceAnalyzer()
    print(f"Available: {va.available()}")

    # Synthetic test
    sr = 16000
    t = np.linspace(0, 2.0, int(sr * 2.0))
    # 120 Hz sine wave + some noise = simulated voice
    audio = 0.3 * np.sin(2 * np.pi * 120 * t) + 0.05 * np.random.randn(len(t))
    audio = audio.astype(np.float32)

    response = va.analyze(audio, "Hey Jarvis, do I sound like a human or an alien?")
    print(f"\nTest response:\n{response}")
