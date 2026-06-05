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
import urllib.request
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
        # Lazy-load YOLOv8-face detector
        self._face_yolo: Any | None = None
        # Camera index that has a face (discovered by _find_face_camera)
        self._camera_index: int = 0

    def _get_face_detector(self):
        """Lazy-load YOLOv8-face on GPU (or CPU fallback).
        Downloads model from GitHub if not present."""
        if self._face_yolo is not None:
            return self._face_yolo
        try:
            from ultralytics import YOLO
            model_path = Path("yolov8n-face-lindevs.pt")
            
            # Download if missing
            if not model_path.exists():
                url = "https://github.com/lindevs/yolov8-face/releases/download/1.0.1/yolov8n-face-lindevs.pt"
                print(f"  [VisionAnalyzer] Downloading YOLOv8-face from {url} ...", flush=True)
                try:
                    urllib.request.urlretrieve(url, str(model_path))
                    print(f"  [VisionAnalyzer] Downloaded: {model_path} ({model_path.stat().st_size} bytes)", flush=True)
                except Exception as dl_err:
                    print(f"  [VisionAnalyzer] Download failed: {dl_err}", flush=True)
                    return None
            
            yolo = YOLO(str(model_path))
            print(f"  [VisionAnalyzer] YOLOv8-face loaded: {model_path}", flush=True)
            self._face_yolo = yolo
            return yolo
        except Exception as e:
            print(f"  [VisionAnalyzer] YOLOv8-face load failed: {e}", flush=True)
            import traceback
            traceback.print_exc()
            return None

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

    def _find_face_camera(self) -> tuple[int, np.ndarray | None]:
        """Scan camera indices 0-3 and return the first one that shows a face.
        Keeps each camera open for up to 8 seconds so the LED stays steady
        and auto-exposure settles. Polls for faces every 0.5s.
        Returns (camera_index, frame_with_face) or (-1, None)."""
        if not _HAS_CV2:
            return -1, None

        yolo = self._get_face_detector()
        import time

        for idx in range(4):
            print(f"  [VisionAnalyzer] Trying camera index {idx}...", flush=True)
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(idx)
            if not cap.isOpened():
                print(f"  [VisionAnalyzer]   Camera {idx} not available.", flush=True)
                continue

            # Warmup: let auto-exposure / white-balance settle
            print(f"  [VisionAnalyzer]   Camera {idx} warming up (LED steady)...", flush=True)
            for _ in range(10):
                cap.read()

            # Poll for faces over 8 seconds while LED stays on
            start = time.time()
            found_frame = None
            last_frame = None
            while time.time() - start < 8.0:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                last_frame = frame
                h, w = frame.shape[:2]

                # YOLO face check every 0.5s
                if yolo is not None:
                    try:
                        results = yolo.predict(frame, verbose=False, device=0)
                        face_count = sum(len(r.boxes) for r in results)
                        if face_count > 0:
                            print(f"  [VisionAnalyzer]   Camera {idx} YOLO faces: {face_count} ({w}x{h})", flush=True)
                            found_frame = frame
                            break
                    except Exception as e:
                        print(f"  [VisionAnalyzer]   Camera {idx} YOLO error: {e}", flush=True)

                time.sleep(0.5)

            cap.release()

            if found_frame is not None:
                # Save winning frame
                ts = int(time.time())
                path = self.CAPTURE_DIR / f"vision_camera_{idx}_{ts}.png"
                cv2.imwrite(str(path), found_frame)
                self._last_frame_path = path
                print(f"  [VisionAnalyzer]   Camera {idx} has a face! Using it.", flush=True)
                self._camera_index = idx
                return idx, found_frame

            # No face after 8s of YOLO — fallback to moondream on last frame
            print(f"  [VisionAnalyzer]   Camera {idx} YOLO found nothing after 8s. Asking moondream...", flush=True)
            if last_frame is None:
                print(f"  [VisionAnalyzer]   Camera {idx} no frames captured.", flush=True)
                continue
            ok2, buf = cv2.imencode(".png", last_frame)
            if ok2 and self._ollama_alive():
                b64 = base64.b64encode(buf).decode("utf-8")
                answer = self._query_ollama(
                    "Describe what you see in this image in one short sentence.",
                    b64,
                )
                desc = (answer or "").lower().strip()
                print(f"  [VisionAnalyzer]   Camera {idx} moondream: '{desc}'", flush=True)
                face_words = {"face", "person", "man", "woman", "human", "people", "head", "selfie"}
                if any(w in desc for w in face_words):
                    print(f"  [VisionAnalyzer]   Camera {idx} moondream says face! Using it.", flush=True)
                    self._camera_index = idx
                    return idx, last_frame

            # No face after 8s + moondream — try next camera
            print(f"  [VisionAnalyzer]   Camera {idx} no face found after 8s.", flush=True)

        print(f"  [VisionAnalyzer] No face found on any camera index 0-3.", flush=True)
        return -1, None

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
        Uses self._camera_index (discovered by _find_face_camera).
        """
        if not _HAS_CV2:
            return None

        idx = getattr(self, '_camera_index', 0)
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)  # fallback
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
        """Capture and return a base64-encoded PNG data URI.
        Uses self._camera_index (discovered by _find_face_camera)."""
        if not _HAS_CV2:
            return None

        idx = getattr(self, '_camera_index', 0)
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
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
            print(f"  [VisionAnalyzer] Ollama request: model={self.model}, prompt='{prompt[:60]}...', image={len(image_b64)} b64 chars", flush=True)
            r = requests.post(self.ollama_url, json=payload, timeout=60)
            r.raise_for_status()
            data = r.json()
            print(f"  [VisionAnalyzer] Ollama raw response keys: {list(data.keys())}", flush=True)
            raw_resp = data.get("response", "")
            print(f"  [VisionAnalyzer] Ollama raw response: '{raw_resp}'", flush=True)
            return raw_resp.strip() if raw_resp else ""
        except requests.exceptions.ConnectionError as e:
            print(f"  [VisionAnalyzer] Ollama connection error: {e}", flush=True)
            return None
        except requests.exceptions.Timeout:
            print(f"  [VisionAnalyzer] Ollama timeout.", flush=True)
            return None
        except Exception as e:
            print(f"  [VisionAnalyzer] Ollama error: {e}", flush=True)
            import traceback
            traceback.print_exc()
            return None

    # ── Face detection / pre-check ───────────────────────────────────────────────

    def can_see_face(self) -> tuple[bool, str]:
        """
        Find the first camera that shows a human face using YOLOv8-face.
        Scans camera indices 0-3 automatically.
        Returns (face_visible, description).
        """
        print("  [VisionAnalyzer] === can_see_face() START ===", flush=True)

        camera_idx, frame = self._find_face_camera()
        if camera_idx >= 0 and frame is not None:
            print(f"  [VisionAnalyzer] Face found on camera {camera_idx}. SUCCESS.", flush=True)
            return True, f"Face detected on camera {camera_idx}."

        print("  [VisionAnalyzer] No face found on any camera.", flush=True)
        return False, "I cannot see your face on any camera. Please check your webcam."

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

    # ── Persistent camera for lie detector game ──────────────────────────────────

    def start_persistent_camera(self) -> Any | None:
        """Open the camera once and keep it open. Returns the cap object."""
        if not _HAS_CV2:
            return None
        idx = getattr(self, '_camera_index', 0)
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
        if not cap.isOpened():
            print(f"  [VisionAnalyzer] Persistent camera {idx} failed to open.", flush=True)
            return None
        # Warmup
        for _ in range(10):
            cap.read()
        print(f"  [VisionAnalyzer] Persistent camera {idx} open.", flush=True)
        return cap

    def read_frame_from_cap(self, cap: Any) -> np.ndarray | None:
        """Read a single frame from an already-open camera."""
        if cap is None:
            return None
        ok, frame = cap.read()
        if not ok or frame is None:
            return None
        # Save for reference
        ts = int(time.time())
        path = self.CAPTURE_DIR / f"vision_capture_{ts}.png"
        cv2.imwrite(str(path), frame)
        self._last_frame_path = path
        return frame

    def release_camera(self, cap: Any) -> None:
        """Release a persistent camera."""
        if cap is not None:
            cap.release()
            print("  [VisionAnalyzer] Persistent camera released.", flush=True)

    def analyze_frame(self, frame: np.ndarray) -> dict:
        """Analyze facial stress from an already-captured frame (no camera open/close)."""
        if frame is None:
            return {"error": "No frame provided", "visual_score": 0}

        ok, buf = cv2.imencode(".png", frame)
        if not ok:
            return {"error": "Image encoding failed", "visual_score": 0}
        b64 = base64.b64encode(buf).decode("utf-8")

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
