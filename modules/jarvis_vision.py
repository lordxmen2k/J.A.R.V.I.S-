"""
jarvis_vision.py — Multimodal Perception: Screen Reading

Provides screen capture and OCR capabilities with graceful fallbacks.
Part of JARVIS Ghost v10 — Phase 5: Multimodal Perception.
"""

from __future__ import annotations

import io
import os
import warnings
from typing import Optional

try:
    from PIL import ImageGrab, Image
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False
    ImageGrab = None  # type: ignore
    Image = None      # type: ignore

try:
    import pytesseract
    _TESSERACT_AVAILABLE = True
except ImportError:
    _TESSERACT_AVAILABLE = False
    pytesseract = None  # type: ignore


class ScreenReader:
    """
    Capture screenshots and extract text via OCR.

    Falls back gracefully if PIL or Tesseract are not installed.
    """

    def __init__(self) -> None:
        self._last_capture: Optional[object] = None  # PIL Image or None
        self._check_dependencies()

    def _check_dependencies(self) -> None:
        """Log availability of underlying libraries."""
        if not _PIL_AVAILABLE:
            warnings.warn(
                "PIL (Pillow) is not installed. "
                "ScreenReader.capture() will return None.",
                RuntimeWarning,
                stacklevel=2,
            )
        if not _TESSERACT_AVAILABLE:
            warnings.warn(
                "pytesseract is not installed. "
                "ScreenReader.read_text() will return an empty string.",
                RuntimeWarning,
                stacklevel=2,
            )

    # ------------------------------------------------------------------ #
    #  Core API
    # ------------------------------------------------------------------ #

    def capture(self, bbox: Optional[tuple[int, int, int, int]] = None) -> Optional[object]:
        """
        Take a screenshot using PIL.ImageGrab.

        Args:
            bbox: Optional 4-tuple (left, top, right, bottom) to crop the
                  capture region. If ``None``, captures the full screen.

        Returns:
            A ``PIL.Image.Image`` instance, or ``None`` if PIL is unavailable.
        """
        if not _PIL_AVAILABLE or ImageGrab is None:
            return None

        try:
            img = ImageGrab.grab(bbox=bbox)
            self._last_capture = img
            return img
        except Exception as exc:
            warnings.warn(f"Screen capture failed: {exc}", RuntimeWarning, stacklevel=2)
            return None

    def read_text(self, image: Optional[object] = None) -> str:
        """
        Extract text from an image using pytesseract OCR.

        Args:
            image: A ``PIL.Image.Image`` object. If ``None``, the last
                   captured screenshot is used (if any).

        Returns:
            Extracted text as a single string. Returns an empty string if
            Tesseract or PIL is unavailable, or if no image is provided.
        """
        if not _PIL_AVAILABLE or Image is None:
            return ""

        if not _TESSERACT_AVAILABLE or pytesseract is None:
            return ""

        target = image or self._last_capture
        if target is None:
            warnings.warn(
                "No image provided and no previous capture exists.",
                UserWarning,
                stacklevel=2,
            )
            return ""

        try:
            # pytesseract.image_to_string accepts a PIL Image
            text = pytesseract.image_to_string(target)
            return text.strip()
        except Exception as exc:
            warnings.warn(f"OCR failed: {exc}", RuntimeWarning, stacklevel=2)
            return ""

    def describe(self, image: Optional[object] = None) -> str:
        """
        Return a plain-text description of what's on screen.

        This is a lightweight heuristic description based on OCR text length
        and image dimensions. For a true visual description a vision-ML model
        would be required; this implementation keeps JARVIS dependency-free.

        Args:
            image: A ``PIL.Image.Image`` object. If ``None``, the last
                   captured screenshot is used (if any).

        Returns:
            A human-readable description string.
        """
        if not _PIL_AVAILABLE or Image is None:
            return "Vision subsystem offline (PIL not installed)."

        target = image or self._last_capture
        if target is None:
            return "No screen capture available."

        try:
            width, height = target.size
            mode = target.mode
        except Exception:
            width = height = 0
            mode = "unknown"

        ocr_text = self.read_text(target)
        word_count = len(ocr_text.split()) if ocr_text else 0

        # Simple heuristic classification
        description_parts = [
            f"Screen capture: {width}x{height} ({mode} mode).",
        ]

        if word_count == 0:
            description_parts.append("No readable text detected.")
        elif word_count < 20:
            description_parts.append("Sparse text detected (likely icons or UI labels).")
        elif word_count < 100:
            description_parts.append("Moderate text content (form or dialog window).")
        else:
            description_parts.append("Dense text content (document or web page).")

        if ocr_text:
            # Show first 120 chars as a preview
            preview = ocr_text[:120].replace("\n", " ")
            if len(ocr_text) > 120:
                preview += " …"
            description_parts.append(f"OCR preview: '{preview}'")

        return " ".join(description_parts)

    # ------------------------------------------------------------------ #
    #  Convenience helpers
    # ------------------------------------------------------------------ #

    def capture_to_file(self, path: str, bbox: Optional[tuple[int, int, int, int]] = None) -> bool:
        """
        Capture the screen and save it to *path*.

        Args:
            path: Destination file path (extension determines format).
            bbox: Optional bounding-box tuple.

        Returns:
            ``True`` on success, ``False`` otherwise.
        """
        img = self.capture(bbox=bbox)
        if img is None:
            return False
        try:
            img.save(path)
            return True
        except Exception as exc:
            warnings.warn(f"Failed to save screenshot: {exc}", RuntimeWarning, stacklevel=2)
            return False

    def capture_to_bytes(self, bbox: Optional[tuple[int, int, int, int]] = None,
                         format: str = "PNG") -> Optional[bytes]:
        """
        Capture the screen and return it as raw bytes.

        Args:
            bbox: Optional bounding-box tuple.
            format: Image format string (default ``"PNG"``).

        Returns:
            Raw image bytes, or ``None`` if capture fails.
        """
        img = self.capture(bbox=bbox)
        if img is None:
            return None
        try:
            buffer = io.BytesIO()
            img.save(buffer, format=format)
            return buffer.getvalue()
        except Exception as exc:
            warnings.warn(f"Failed to encode screenshot: {exc}", RuntimeWarning, stacklevel=2)
            return None
