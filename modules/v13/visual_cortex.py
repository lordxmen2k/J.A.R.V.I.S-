# -*- coding: utf-8 -*-
"""
JARVIS v13 — Visual Cortex
═══════════════════════════════════════════════════════════════════════════════
Expands screen reading (jarvis_vision.py) to full visual intelligence:
  • Screen analysis — reads what's on screen, answers questions about it
  • UI anomaly detection — flags scam patterns, urgent language, suspicious URLs
  • Chart/graph extraction — reads data points, narrates trends
  • Error dialog parsing — reads error text, suggests fixes

Extends the existing ScreenReader from v12.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

# v12 ScreenReader
try:
    from modules.jarvis_vision import ScreenReader
    _HAS_VISION = True
except ImportError:
    _HAS_VISION = False

# Vision analyzer (webcam + Ollama moondream)
try:
    from modules.v13.vision_analyzer import VisionAnalyzer
    _HAS_VISION_ANALYZER = True
except ImportError:
    _HAS_VISION_ANALYZER = False

# Lazy cv2 import for camera intelligence
try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False

# NumPy is usually pulled in by cv2, but guard just in case
try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


class VisualCortex:
    """
    Understands what the user is looking at on their screen.
    Uses OCR + heuristics (no LLM required).
    """

    # Scam/heuristic patterns
    _SCAM_PATTERNS = [
        r"urgent.*act now",
        r"your account.*suspended",
        r"verify.*immediately",
        r"click here.*claim",
        r"winner.*selected",
        r"\$\d{1,3},\d{3}.*waiting",
        r"limited time.*hours? left",
        r"confirm.*password",
        r"unexpected.*login",
        r"\b[A-Za-z0-9]{30,}\b",  # suspicious long tokens
    ]

    def __init__(self, screenshot_dir: Path | None = None):
        self.screenshot_dir = screenshot_dir or Path("outputs/screenshots")
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._screen_reader = ScreenReader() if _HAS_VISION else None
        self.camera_intel = CameraIntelligence()
        self.vision_analyzer = VisionAnalyzer() if _HAS_VISION_ANALYZER else None

    def available(self) -> bool:
        return self._screen_reader is not None

    def analyze_screen(
        self,
        prompt: str,
        bbox: tuple[int, int, int, int] | None = None,
    ) -> str:
        """
        Capture screen and answer a question about what's visible.

        prompt examples:
          "What's wrong with this code?"
          "Summarize this chart"
          "Is this website sketchy?"
          "What does this error say?"
        """
        if not self.available():
            return "Screen reading requires Pillow + pytesseract. Install them first."

        img = self._screen_reader.capture(bbox=bbox)
        if img is None:
            return "Could not capture the screen."

        text = self._screen_reader.read_text(img)
        if not text:
            return "I can see your screen but couldn't read any text from it."

        # Route to the right analyzer based on prompt
        p = prompt.lower()

        if any(w in p for w in ("wrong", "bug", "fix", "error", "debug")):
            return self._analyze_code(text)
        if any(w in p for w in ("chart", "graph", "data", "trend", "summary", "numbers")):
            return self._analyze_chart(text)
        if any(w in p for w in ("sketchy", "scam", "fake", "safe", "legit", "phish")):
            return self._analyze_safety(text)
        if any(w in p for w in ("error", "dialog", "popup", "message", "say", "read")):
            return self._analyze_dialog(text)
        if any(w in p for w in ("code", "script", "function", "class")):
            return self._analyze_code(text)

        # Default: just narrate what's visible
        return self._narrate_screen(text)

    def look_at_camera(self, query: str) -> str:
        """
        Capture the webcam and answer a question about what JARVIS sees.
        Turns the camera on automatically when a vision query is detected.
        """
        if not self.vision_analyzer:
            return "My vision system isn't available. I need a camera and Ollama with a vision model."

        if not self.vision_analyzer.camera_available():
            return "I can't access the camera, sir. Is it connected and not in use by another application?"

        if not self.vision_analyzer._ollama_alive():
            return "My vision cortex is offline. Ollama doesn't seem to be running."

        if not self.vision_analyzer._model_available():
            return f"The vision model '{self.vision_analyzer.model}' isn't loaded in Ollama. Try: ollama pull moondream"

        # Capture + analyze
        return self.vision_analyzer.look_and_answer(query)

    # ── Analysis methods ────────────────────────────────────────────────────────

    def _analyze_code(self, text: str) -> str:
        """Try to spot obvious code issues."""
        issues = []
        t = text.lower()

        # Common syntax errors / smells
        if "undefined" in t or "nameerror" in t or "is not defined" in t:
            issues.append("I see an undefined variable or function error — likely a missing import or typo.")
        if "indentation" in t or "IndentationError" in text:
            issues.append("Indentation error detected. Check your tabs vs spaces.")
        if "syntax error" in t:
            issues.append("Syntax error. Usually a missing colon, bracket, or quote.")
        if "typeerror" in t:
            issues.append("TypeError — you're using the wrong type somewhere (e.g., string where number expected).")
        if "indexerror" in t or "index out of range" in t:
            issues.append("IndexError — you're accessing a list index that doesn't exist.")
        if "keyerror" in t or "key error" in t:
            issues.append("KeyError — dictionary key not found.")
        if "modulenotfound" in t or "no module named" in t or "importerror" in t:
            issues.append("ModuleNotFoundError — missing import or package not installed.")

        # Check for obvious code smells
        lines = text.split("\n")
        for i, line in enumerate(lines, 1):
            if "print(" in line and "password" in line.lower():
                issues.append(f"Line {i}: Looks like you're printing a password. Don't do that.")
            if "hardcoded" in line.lower() or "api_key" in line.lower():
                if "=" in line and "env" not in line.lower():
                    issues.append(f"Line {i}: Hardcoded credential detected. Use environment variables.")

        if issues:
            return "I spotted a few things:\n" + "\n".join(f"  • {issue}" for issue in issues)
        return "Code looks syntactically clean from what I can see. Want me to run it in the sandbox?"

    def _analyze_chart(self, text: str) -> str:
        """Extract numbers and narrate trends."""
        # Extract all numbers
        numbers = []
        for m in re.finditer(r"\$?([\d,]+(?:\.\d{2})?)\s*(%|percent)?", text):
            val_str = m.group(1).replace(",", "")
            try:
                val = float(val_str)
                suffix = m.group(2) or ""
                numbers.append((val, suffix, m.group(0)))
            except ValueError:
                pass

        if len(numbers) >= 3:
            values = [n[0] for n in numbers]
            first, last = values[0], values[-1]
            delta = last - first
            pct = (delta / first * 100) if first != 0 else 0
            direction = "up" if delta > 0 else "down"
            return (
                f"I see {len(numbers)} data points. "
                f"The trend is {direction} — from {numbers[0][2]} to {numbers[-1][2]}, "
                f"a change of {delta:,.2f} ({abs(pct):.1f}%). "
                f"Highest point I can see: {max(values):,.2f}. "
                f"Lowest: {min(values):,.2f}."
            )
        elif numbers:
            return f"I can see {len(numbers)} number on screen: {', '.join(n[2] for n in numbers)}."
        return "I can see your screen but I don't see any clear numerical data to summarize."

    def _analyze_safety(self, text: str) -> str:
        """Check for scam patterns."""
        text_lower = text.lower()
        hits = []
        for pattern in self._SCAM_PATTERNS:
            if re.search(pattern, text_lower):
                hits.append(pattern)

        # URL checks
        urls = re.findall(r'https?://[^\s<>"\']+', text)
        suspicious_domains = []
        for url in urls:
            domain = re.sub(r'^https?://', '', url).split('/')[0]
            if any(s in domain for s in ("login", "verify", "secure", "account", "update")):
                if not any(trusted in domain for trusted in (".google.", ".microsoft.", ".apple.", ".amazon.")):
                    suspicious_domains.append(domain)

        if hits or suspicious_domains:
            warnings = []
            if hits:
                warnings.append("The page uses urgency language ('act now', 'verify immediately') — common in phishing.")
            if suspicious_domains:
                warnings.append(f"Suspicious domain(s) detected: {', '.join(suspicious_domains)}.")
            return (
                "⚠️ I'd be cautious here. " + " ".join(warnings) +
                " Check the URL carefully and don't enter credentials unless you're certain."
            )

        return "Nothing obviously sketchy jumps out. The page looks normal from what I can see."

    def _analyze_dialog(self, text: str) -> str:
        """Read and explain error dialogs."""
        # Try to extract the core error message
        lines = text.strip().split("\n")
        # Error dialogs often have the error type in the first line
        if lines:
            first = lines[0].strip()
            if any(err in first for err in ("Error", "Exception", "Failed", "Could not", "Unable to")):
                explanation = self._explain_error(first)
                return f"Error: '{first}'. {explanation}"
        return f"Dialog says: '{text[:300]}...' It's cut off, but that's what I can read."

    def _explain_error(self, error_text: str) -> str:
        """Map common errors to plain-English explanations."""
        error_map = {
            "connection refused": "The server rejected the connection. Check if the service is running.",
            "timeout": "The request took too long. Network issue or server is slow.",
            "permission denied": "You don't have access. Check file permissions or run as admin.",
            "file not found": "The file or path doesn't exist where expected.",
            "out of memory": "Your system is low on RAM. Close some programs.",
            "disk full": "No space left on the drive. Clean up some files.",
            "module not found": "A required Python package is missing. Install it with pip.",
            "syntax error": "There's a typo or missing character in the code.",
            "index out of range": "Trying to access something that doesn't exist in a list.",
            "key error": "Dictionary key not found.",
            "type error": "Wrong data type used somewhere.",
        }
        text_lower = error_text.lower()
        for key, explanation in error_map.items():
            if key in text_lower:
                return explanation
        return "That's a generic error. Check the logs for more details."

    def _narrate_screen(self, text: str) -> str:
        """Just describe what's visible."""
        words = text.split()
        if len(words) > 50:
            summary = " ".join(words[:50]) + "..."
        else:
            summary = text
        return f"I can see: '{summary[:300]}'"


# ═══════════════════════════════════════════════════════════════════════════════
#  Camera Intelligence (Section 5.2)
# ═══════════════════════════════════════════════════════════════════════════════

class CameraIntelligence:
    """
    Lightweight camera/gesture/face/object analysis.
    Works with or without OpenCV — degrades gracefully.
    """

    def __init__(self):
        self._cascade = None
        self._prev_gray = None
        self._motion_history: list[tuple[float, float]] = []

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _to_array(self, frame: Any) -> Any:
        """Normalise frame to a numpy ndarray (HWC, BGR/RGB or grey)."""
        if not _HAS_NUMPY:
            raise RuntimeError("Camera intelligence requires NumPy.")

        if isinstance(frame, str | Path):
            if _HAS_CV2:
                arr = cv2.imread(str(frame))
                if arr is None:
                    raise ValueError(f"Could not load image from {frame}")
                return arr
            else:
                raise RuntimeError("Camera intelligence requires OpenCV to load image paths.")

        # PIL Image
        if hasattr(frame, "convert"):
            import numpy as np
            return np.array(frame)

        # Already ndarray
        if hasattr(frame, "shape"):
            return frame

        raise TypeError(f"Unsupported frame type: {type(frame)}")

    def _to_gray(self, arr: Any) -> Any:
        """Convert ndarray to single-channel greyscale."""
        if _HAS_CV2:
            if len(arr.shape) == 3 and arr.shape[2] == 3:
                return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
            if len(arr.shape) == 3 and arr.shape[2] == 4:
                return cv2.cvtColor(arr, cv2.COLOR_BGRA2GRAY)
        # Pure numpy fallback (rough luminance)
        if len(arr.shape) == 3:
            return arr[:, :, :3].dot([0.2989, 0.5870, 0.1140]).astype(arr.dtype)
        return arr

    def _resize(self, arr: Any, width: int, height: int) -> Any:
        if _HAS_CV2:
            return cv2.resize(arr, (width, height))
        # Very naive numpy downsample — enough for heuristics
        from math import floor
        h, w = arr.shape[:2]
        y_steps = [floor(h * i / height) for i in range(height)]
        x_steps = [floor(w * i / width) for i in range(width)]
        return arr[np.ix_(y_steps, x_steps)] if arr.ndim == 2 else arr[np.ix_(y_steps, x_steps, range(arr.shape[2]))]

    # ── Public API ─────────────────────────────────────────────────────────────

    def available(self) -> bool:
        return _HAS_CV2 and _HAS_NUMPY

    def detect_face(self, frame: Any) -> dict:
        """
        Detect faces in *frame*.
        Returns {"faces": [{"x", "y", "w", "h"}], "count": int}
        """
        if not self.available():
            return {"error": "Camera intelligence requires OpenCV", "faces": [], "count": 0}

        try:
            arr = self._to_array(frame)
        except Exception as exc:
            return {"error": str(exc), "faces": [], "count": 0}

        gray = self._to_gray(arr)

        # Lazy-load Haar cascade once
        if self._cascade is None:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            self._cascade = cv2.CascadeClassifier(cascade_path)

        faces = self._cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(48, 48))
        results = []
        for (x, y, w, h) in faces:
            results.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})
        return {"faces": results, "count": len(results)}

    def detect_gesture(self, frame: Any) -> dict:
        """
        Detect simple gestures: wave, thumbs_up, point.
        Returns {"gesture": str|None, "confidence": str}
        """
        if not self.available():
            return {"gesture": None, "confidence": "low", "error": "Camera intelligence requires OpenCV"}

        try:
            arr = self._to_array(frame)
        except Exception as exc:
            return {"gesture": None, "confidence": "low", "error": str(exc)}

        gray = self._to_gray(arr)
        gray = self._resize(gray, 320, 240)

        # --- Frame differencing for motion -----------------------------------
        if self._prev_gray is not None:
            diff = cv2.absdiff(self._prev_gray, gray) if _HAS_CV2 else np.abs(self._prev_gray.astype(np.int16) - gray.astype(np.int16)).astype(np.uint8)
            _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY) if _HAS_CV2 else (None, (diff > 25).astype(np.uint8) * 255)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE) if _HAS_CV2 else ([], None)

            motion_centroids = []
            for cnt in contours:
                area = cv2.contourArea(cnt) if _HAS_CV2 else len(cnt)
                if area > 300:
                    M = cv2.moments(cnt)
                    if M["m00"] != 0:
                        cx = int(M["m10"] / M["m00"])
                        cy = int(M["m01"] / M["m00"])
                        motion_centroids.append((cx, cy, area))

            # Update history
            if motion_centroids:
                avg_cx = sum(c[0] for c in motion_centroids) / len(motion_centroids)
                avg_cy = sum(c[1] for c in motion_centroids) / len(motion_centroids)
                self._motion_history.append((avg_cx, avg_cy))
                if len(self._motion_history) > 10:
                    self._motion_history.pop(0)

                # Gesture heuristics -----------------------------------------
                # WAVE: horizontal oscillation
                if len(self._motion_history) >= 4:
                    xs = [p[0] for p in self._motion_history]
                    dxs = [xs[i] - xs[i - 1] for i in range(1, len(xs))]
                    direction_changes = sum(1 for i in range(1, len(dxs)) if dxs[i] * dxs[i - 1] < 0)
                    if direction_changes >= 2 and max(xs) - min(xs) > 60:
                        self._prev_gray = gray.copy()
                        return {"gesture": "wave", "confidence": "medium", "note": "Horizontal oscillation detected"}

                # POINT / THUMBS_UP via contour shape in the most recent frame
                # Use the largest contour
                largest = max(contours, key=lambda c: cv2.contourArea(c) if _HAS_CV2 else len(c))
                x, y, w, h = cv2.boundingRect(largest) if _HAS_CV2 else (0, 0, 10, 10)
                aspect = h / w if w > 0 else 1.0
                # Simple region-of-interest check: upper half = thumbs, side = point
                if aspect > 1.4 and y < gray.shape[0] * 0.5:
                    self._prev_gray = gray.copy()
                    return {"gesture": "thumbs_up", "confidence": "low", "note": "Vertical shape in upper frame"}
                if aspect > 1.2 and x > gray.shape[1] * 0.6:
                    self._prev_gray = gray.copy()
                    return {"gesture": "point", "confidence": "low", "note": "Extended shape on right side"}

        self._prev_gray = gray.copy()
        return {"gesture": None, "confidence": "low", "note": "No clear gesture detected"}

    def detect_object(self, frame: Any, object_name: str) -> dict:
        """
        Lightweight object detection stub.
        Uses colour/blob heuristics + template-match fallback.
        Returns {"found": bool, "locations": [{"x", "y", "w", "h"}], "method": str}
        """
        if not self.available():
            return {"found": False, "error": "Camera intelligence requires OpenCV", "locations": [], "method": "none"}

        try:
            arr = self._to_array(frame)
        except Exception as exc:
            return {"found": False, "error": str(exc), "locations": [], "method": "none"}

        gray = self._to_gray(arr)
        locations = []
        method = "unknown"

        # Colour heuristic for common items
        lowered = object_name.lower()
        if "key" in lowered or "keys" in lowered:
            method = "blob+colour"
            # Keys are often metallic — look for bright saturated blobs in grey
            _, thresh = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if 200 < area < 3000:
                    x, y, w, h = cv2.boundingRect(cnt)
                    locations.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})

        elif "phone" in lowered or "remote" in lowered:
            method = "rectangle"
            # Dark rectangular blobs
            _, thresh = cv2.threshold(gray, 80, 255, cv2.THRESH_BINARY_INV)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                x, y, w, h = cv2.boundingRect(cnt)
                if 2000 < w * h < 40000 and 1.2 < (h / w) < 3.0:
                    locations.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})

        else:
            # Generic bright-blob fallback
            method = "blob"
            _, thresh = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY)
            contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if 500 < area < 10000:
                    x, y, w, h = cv2.boundingRect(cnt)
                    locations.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})

        return {"found": bool(locations), "locations": locations, "method": method}


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    vc = VisualCortex()
    print(f"VisualCortex available: {vc.available()}")
    print(f"CameraIntelligence available: {vc.camera_intel.available()}")

    # Test text-based analysis (no actual screenshot needed)
    test_scam = "URGENT: Your account has been suspended. Click here to verify immediately."
    print(f"\nSafety check:\n{vc._analyze_safety(test_scam)}")

    test_code = """Traceback (most recent call last):
  File "app.py", line 42
    print(user_password)
NameError: name 'user_password' is not defined"""
    print(f"\nCode analysis:\n{vc._analyze_code(test_code)}")

    test_chart = "Q1: $12,340\nQ2: $15,600\nQ3: $14,200\nQ4: $18,900"
    print(f"\nChart analysis:\n{vc._analyze_chart(test_chart)}")

    # Camera smoke tests
    print("\n--- CameraIntelligence smoke tests ---")
    ci = vc.camera_intel

    # 1. Graceful degradation when cv2 missing
    if not ci.available():
        print("OpenCV not installed — verifying graceful degradation:")
        print(ci.detect_face(None))
        print(ci.detect_gesture(None))
        print(ci.detect_object(None, "keys"))
    else:
        print("OpenCV is available — testing with synthetic frames:")
        import numpy as np
        # Synthetic black frame
        black = np.zeros((240, 320, 3), dtype=np.uint8)
        print("Face on black frame:", ci.detect_face(black))
        print("Gesture on black frame:", ci.detect_gesture(black))
        print("Object on black frame:", ci.detect_object(black, "keys"))

        # Synthetic bright frame (big white blob)
        white = np.ones((240, 320, 3), dtype=np.uint8) * 255
        print("Object on white frame:", ci.detect_object(white, "keys"))

        # Wave gesture simulation via horizontal motion
        ci2 = CameraIntelligence()
        for i in range(12):
            img = np.zeros((240, 320, 3), dtype=np.uint8)
            x = 100 + (i % 4) * 40
            cv2.circle(img, (x, 120), 20, (255, 255, 255), -1)
            result = ci2.detect_gesture(img)
        print("Simulated wave gesture:", result)
