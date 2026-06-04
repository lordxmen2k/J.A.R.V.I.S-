# -*- coding: utf-8 -*-
"""
JARVIS v13 — Vision Analyzer
═══════════════════════════════════════════════════════════════════════════════
Gives JARVIS eyes. Captures webcam frames and queries a vision model
(Ollama moondream) to answer questions about what he sees.

Usage:
    va = VisionAnalyzer()
    answer = va.look_and_answer("How many fingers am I holding up?")
"""

from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path
from typing import Any

import requests

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


class VisionAnalyzer:
    """
    Webcam capture + vision model query via Ollama.
    """

    DEFAULT_MODEL = "moondream:latest"
    OLLAMA_URL = "http://localhost:11434/api/generate"
    CAPTURE_DIR = Path("outputs/vision")

    # Prompt templates for common vision queries
    _PROMPT_TEMPLATES = {
        "fingers": (
            "Look at the person's hand in this image. "
            "Count exactly how many fingers they are holding up. "
            "Answer with just a number and a brief polite sentence."
        ),
        "shirt": (
            "Look at the clothing the person is wearing in this image. "
            "What color is their shirt or top? Be specific about the color."
        ),
        "eyes": (
            "Look closely at the person's face in this image. "
            "What color are their eyes? Be specific."
        ),
        "default": (
            "Describe what you see in this image in one concise sentence."
        ),
    }

    def __init__(self, model: str | None = None, ollama_url: str | None = None):
        self.model = model or self.DEFAULT_MODEL
        self.ollama_url = ollama_url or self.OLLAMA_URL
        self.CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        self._cap: Any | None = None  # cv2.VideoCapture instance
        self._last_frame_path: Path | None = None

    # ── Availability checks ──────────────────────────────────────────────────────

    def available(self) -> bool:
        """True if both camera and Ollama are reachable."""
        return _HAS_CV2 and _HAS_NUMPY and self._ollama_alive()

    def camera_available(self) -> bool:
        """True if a webcam can be opened."""
        if not _HAS_CV2:
            return False
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)  # DirectShow on Windows
        ok = cap.isOpened()
        cap.release()
        return ok

    def _ollama_alive(self) -> bool:
        try:
            r = requests.get("http://localhost:11434", timeout=2)
            return r.status_code == 200
        except Exception:
            return False

    def _model_available(self) -> bool:
        try:
            r = requests.get("http://localhost:11434/api/tags", timeout=5)
            models = r.json().get("models", [])
            return any(self.model in m.get("name", "") for m in models)
        except Exception:
            return False

    # ── Camera capture ───────────────────────────────────────────────────────────

    def capture(self, warmup_frames: int = 5) -> Path | None:
        """
        Open webcam, grab a frame, save to disk, return path.
        Performs warmup to let auto-exposure settle.
        """
        if not _HAS_CV2:
            return None

        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(0)  # fallback
            if not cap.isOpened():
                return None

        # Warmup: let auto-exposure / white-balance settle
        for _ in range(warmup_frames):
            cap.read()

        ok, frame = cap.read()
        cap.release()

        if not ok or frame is None:
            return None

        ts = int(time.time())
        path = self.CAPTURE_DIR / f"vision_capture_{ts}.png"
        cv2.imwrite(str(path), frame)
        self._last_frame_path = path
        return path

    def capture_to_base64(self, warmup_frames: int = 5) -> str | None:
        """Capture and return a base64-encoded PNG data URI."""
        if not _HAS_CV2:
            return None

        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return None

        for _ in range(warmup_frames):
            cap.read()

        ok, frame = cap.read()
        cap.release()

        if not ok or frame is None:
            return None

        # Save to disk for reference
        ts = int(time.time())
        path = self.CAPTURE_DIR / f"vision_capture_{ts}.png"
        cv2.imwrite(str(path), frame)
        self._last_frame_path = path

        # Encode to base64
        ok2, buf = cv2.imencode(".png", frame)
        if not ok2:
            return None
        b64 = base64.b64encode(buf).decode("utf-8")
        return b64

    # ── Vision query ─────────────────────────────────────────────────────────────

    def look_and_answer(self, user_query: str) -> str:
        """
        Capture a webcam frame and ask the vision model to answer the query.
        Returns a natural-language response.
        """
        # 1. Capture
        b64 = self.capture_to_base64()
        if b64 is None:
            return "I'm sorry, sir. I couldn't access the camera. Is it connected and not in use by another application?"

        # 2. Build prompt
        prompt = self._build_prompt(user_query)

        # 3. Query Ollama
        answer = self._query_ollama(prompt, b64)
        if answer is None:
            return "My vision system seems to be offline. I'll need to check the Ollama connection."

        return answer

    def _build_prompt(self, user_query: str) -> str:
        """Map common vision queries to better prompts."""
        q = user_query.lower()

        if any(w in q for w in ("finger", "fingers", "holding up", "how many")):
            return self._PROMPT_TEMPLATES["fingers"]
        if any(w in q for w in ("shirt", "wearing", "clothes", "clothing", "top", "dress", "jacket")):
            return self._PROMPT_TEMPLATES["shirt"]
        if any(w in q for w in ("eye", "eyes", "eye color", "iris")):
            return self._PROMPT_TEMPLATES["eyes"]

        return f"Look at this image and answer: {user_query}"

    def _query_ollama(self, prompt: str, image_b64: str) -> str | None:
        """Send image + prompt to Ollama vision model."""
        payload = {
            "model": self.model,
            "prompt": prompt,
            "images": [image_b64],
            "stream": False,
        }
        try:
            r = requests.post(self.ollama_url, json=payload, timeout=60)
            r.raise_for_status()
            data = r.json()
            return data.get("response", "").strip()
        except requests.exceptions.ConnectionError:
            return None
        except requests.exceptions.Timeout:
            return None
        except Exception as e:
            print(f"  [VisionAnalyzer] Ollama error: {e}", flush=True)
            return None

    # ── Face detection / pre-check ───────────────────────────────────────────────

    def can_see_face(self) -> tuple[bool, str]:
        """
        Capture a frame and ask if a person's face is visible.
        Returns (face_visible, description).
        """
        b64 = self.capture_to_base64()
        if b64 is None:
            return False, "Camera not accessible."

        prompt = (
            "Look at this image carefully. Is there a person's face clearly visible? "
            "Answer with EXACTLY ONE of these phrases and nothing else:\n"
            '"YES - I can see a face clearly."\n'
            '"NO - I cannot see a face."\n'
            '"PARTIAL - I can see part of a face but not clearly."'
        )
        answer = self._query_ollama(prompt, b64)
        if answer is None:
            return False, "Vision model offline."

        a = answer.lower()
        if "yes" in a:
            return True, answer
        if "partial" in a:
            return False, "I can see part of you, but not clearly enough. Please center yourself in the frame."
        return False, "I cannot see your face. Please adjust the camera so I can see you."

    def analyze_face_stress(self) -> dict:
        """
        Capture a frame and analyze facial stress indicators.
        Returns dict with scores and raw descriptions.
        """
        b64 = self.capture_to_base64()
        if b64 is None:
            return {"error": "Camera not accessible", "visual_score": 0}

        # Ask moondream multiple targeted questions about the face
        prompts = {
            "eye_contact": (
                "Look at this person's face. Are they looking directly at the camera, or are they looking away? "
                "Answer in one short sentence."
            ),
            "expression": (
                "Describe this person's facial expression. Do they look relaxed, tense, nervous, or neutral? "
                "Answer in one short sentence."
            ),
            "gestures": (
                "Do you see any hand gestures like touching face, neck, or hair? "
                "Answer YES or NO and describe briefly."
            ),
            "mouth": (
                "Look at their mouth. Is it natural, or does it look like a forced or tight smile? "
                "Answer in one short sentence."
            ),
        }

        results = {}
        visual_score = 0
        for key, prompt in prompts.items():
            answer = self._query_ollama(prompt, b64)
            results[key] = answer or "unknown"
            a = (answer or "").lower()

            if key == "eye_contact":
                if any(w in a for w in ("away", "down", "averted", "looking down", "not looking")):
                    visual_score += 15
                elif any(w in a for w in ("directly", "looking at", "eye contact")):
                    visual_score += 0
                else:
                    visual_score += 5

            elif key == "expression":
                if any(w in a for w in ("tense", "nervous", "stressed", "anxious", "worried", "strained")):
                    visual_score += 20
                elif any(w in a for w in ("relaxed", "calm", "neutral", "comfortable")):
                    visual_score += 0
                else:
                    visual_score += 5

            elif key == "gestures":
                if "yes" in a and any(w in a for w in ("touching", "face", "neck", "hair", "hand")):
                    visual_score += 15
                else:
                    visual_score += 0

            elif key == "mouth":
                if any(w in a for w in ("forced", "tight", "tense", "grimace", "uncomfortable")):
                    visual_score += 10
                else:
                    visual_score += 0

        results["visual_score"] = min(visual_score, 100)
        return results

    def capture_and_check(self) -> tuple[bool, str]:
        """Convenience: capture + can_see_face in one call."""
        return self.can_see_face()

    # ── Analysis without re-capture (use last frame) ─────────────────────────────

    def analyze_last_frame(self, user_query: str) -> str:
        """Re-analyze the most recently captured frame without taking a new photo."""
        if self._last_frame_path is None or not self._last_frame_path.exists():
            return "I don't have a recent image to analyze. Say 'look at me' first."

        # Load and encode
        if not _HAS_CV2:
            return "Camera libraries are not available."

        frame = cv2.imread(str(self._last_frame_path))
        if frame is None:
            return "I couldn't reload the last captured image."

        ok, buf = cv2.imencode(".png", frame)
        if not ok:
            return "Image encoding failed."

        b64 = base64.b64encode(buf).decode("utf-8")
        prompt = self._build_prompt(user_query)
        answer = self._query_ollama(prompt, b64)
        return answer or "I couldn't get a clear read on that."


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    va = VisionAnalyzer()
    print(f"VisionAnalyzer available: {va.available()}")
    print(f"Camera available: {va.camera_available()}")
    print(f"Ollama alive: {va._ollama_alive()}")
    print(f"Model '{va.model}' available: {va._model_available()}")

    if va.camera_available():
        print("\nCapturing test frame...")
        path = va.capture()
        print(f"  Saved to: {path}")
