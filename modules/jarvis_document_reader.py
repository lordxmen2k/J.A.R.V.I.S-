"""
jarvis_document_reader.py — Document Understanding

Provides unified text extraction from PDF, DOCX, and TXT files,
plus lightweight summarisation and document diffing.
All heavy dependencies are lazily loaded and gracefully handled.
Part of JARVIS Ghost v10 — Phase 5: Multimodal Perception.
"""

from __future__ import annotations

import difflib
import logging
import re
import string
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Lazy / soft imports ---------------------------------------------------------

try:
    from pypdf import PdfReader

    _HAS_PYPDF = True
except Exception:  # noqa: BLE001
    PdfReader = None  # type: ignore[misc,assignment]
    _HAS_PYPDF = False

try:
    import docx

    _HAS_DOCX = True
except Exception:  # noqa: BLE001
    docx = None  # type: ignore[misc,assignment]
    _HAS_DOCX = False


# --------------------------------------------------------------------------- #
#  Text extraction API (legacy / existing)
# --------------------------------------------------------------------------- #


def read_pdf(path: str, max_pages: Optional[int] = None) -> str:
    """Extract text from a PDF file.

    Args:
        path: Filesystem path to the PDF.
        max_pages: If given, extract at most this many pages.

    Returns:
        Extracted text, or an empty string on failure.
    """
    if not _HAS_PYPDF:
        logger.warning("pypdf is not installed; cannot read PDF %s", path)
        return ""

    target = Path(path)
    if not target.exists():
        logger.warning("PDF not found: %s", path)
        return ""

    try:
        reader = PdfReader(str(target))
        pages = reader.pages
        total = len(pages)
        limit = max_pages if max_pages is not None else total

        chunks: list[str] = []
        for i, page in enumerate(pages[:limit]):
            try:
                text = page.extract_text()
                if text:
                    chunks.append(f"--- Page {i + 1} ---\n{text}")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error extracting page %d from %s: %s", i + 1, path, exc)
                chunks.append(f"--- Page {i + 1} [ERROR] ---")

        return "\n\n".join(chunks)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to read PDF %s: %s", path, exc)
        return ""


def read_docx(path: str) -> str:
    """Extract text from a DOCX file.

    Args:
        path: Filesystem path to the DOCX.

    Returns:
        Extracted text, or an empty string on failure.
    """
    if not _HAS_DOCX:
        logger.warning("python-docx is not installed; cannot read DOCX %s", path)
        return ""

    target = Path(path)
    if not target.exists():
        logger.warning("DOCX not found: %s", path)
        return ""

    try:
        document = docx.Document(str(target))
        paragraphs: list[str] = []
        for para in document.paragraphs:
            text = para.text.strip()
            if text:
                paragraphs.append(text)
        return "\n".join(paragraphs)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to read DOCX %s: %s", path, exc)
        return ""


def read_txt(path: str, encoding: str = "utf-8", max_bytes: int = 10_485_760) -> str:
    """Read a plain-text file.

    Args:
        path: Filesystem path to the text file.
        encoding: Text encoding to use.
        max_bytes: Maximum bytes to read (default 10 MiB).

    Returns:
        File contents, or an empty string on failure.
    """
    target = Path(path)
    if not target.exists():
        logger.warning("TXT file not found: %s", path)
        return ""

    try:
        size = target.stat().st_size
        if size > max_bytes:
            logger.warning(
                "TXT file %s exceeds max_bytes (%d > %d); truncating.",
                path, size, max_bytes,
            )

        with target.open("r", encoding=encoding, errors="replace") as fh:
            return fh.read(max_bytes) if max_bytes else fh.read()
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to read TXT %s: %s", path, exc)
        return ""


def read_any(path: str) -> str:
    """Auto-detect file type and extract text.

    Args:
        path: Filesystem path.

    Returns:
        Extracted text, or an empty string if unsupported or unreadable.
    """
    target = Path(path)
    suffix = target.suffix.lower()

    if suffix == ".pdf":
        return read_pdf(path)
    if suffix in (".docx", ".doc"):
        return read_docx(path)
    if suffix in (".txt", ".md", ".csv", ".json", ".py", ".log", ".xml", ".html", ".htm"):
        return read_txt(path)

    logger.warning("Unsupported file type for auto-read: %s (%s)", path, suffix)
    return ""


# --------------------------------------------------------------------------- #
#  Text pre-processing helpers (for summarisation / diffing)
# --------------------------------------------------------------------------- #


def _tokenise(text: str) -> List[str]:
    """Lower-case, strip punctuation, return alphabetic tokens."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    return [t for t in text.split() if t.isalpha()]


def _sentence_split(text: str) -> List[str]:
    """Naive sentence splitter. Handles ``.!?`` delimiters."""
    raw = re.split(r'(?<=[.!?])\s+', text.strip())
    sentences = [s.strip() for s in raw if s.strip()]
    return sentences


def _sentence_score(sentence: str, word_freq: Counter, total_tokens: int) -> float:
    """Score a sentence by its keyword density."""
    tokens = _tokenise(sentence)
    if not tokens or not total_tokens:
        return 0.0

    score = 0.0
    seen = set()
    for token in tokens:
        if len(token) <= 3:
            continue
        if token in seen:
            continue
        seen.add(token)
        score += word_freq.get(token, 0) / total_tokens

    if re.search(r'\d', sentence):
        score *= 1.1

    if len(tokens) < 5:
        score *= 0.7

    return score


# --------------------------------------------------------------------------- #
#  Summarisation & diffing API (Phase 5 enhancements)
# --------------------------------------------------------------------------- #


def summarize(text: str, max_sentences: int = 3) -> str:
    """
    Extract the most salient sentences from *text* as a summary.

    Uses keyword-density heuristics (no ML).  Sentences are ranked by
    the cumulative normalised frequency of their significant words.

    Args:
        text: Source document text.
        max_sentences: Maximum number of sentences to return (default 3).

    Returns:
        A paragraph containing the top-ranked sentences in their original
        order.
    """
    if not text or not text.strip():
        return ""

    sentences = _sentence_split(text)
    if not sentences:
        return text.strip()

    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    tokens = _tokenise(text)
    if not tokens:
        return " ".join(sentences[:max_sentences])

    total_tokens = len(tokens)
    word_freq = Counter(tokens)

    scored: List[Tuple[int, float, str]] = []
    for idx, sent in enumerate(sentences):
        scored.append((idx, _sentence_score(sent, word_freq, total_tokens), sent))

    scored.sort(key=lambda x: x[1], reverse=True)
    top_n = scored[:max_sentences]
    top_n.sort(key=lambda x: x[0])

    return " ".join(sent for _, _, sent in top_n)


def compare_docs(text1: str, text2: str) -> Dict[str, Any]:
    """
    Compare two documents and report differences.

    Uses Python's built-in ``difflib`` for line/word level diffing and
    adds a simple keyword-overlap metric.

    Args:
        text1: First document text.
        text2: Second document text.

    Returns:
        A dictionary with keys:
        - ``added_lines``: lines present only in *text2*.
        - ``removed_lines``: lines present only in *text1*.
        - ``common_lines``: lines shared by both.
        - ``word_overlap_ratio``: Jaccard-like overlap of significant words.
        - ``similarity_ratio``: ``difflib.SequenceMatcher`` quick ratio.
        - ``diff_text``: unified diff string (first 50 lines).
    """
    if text1 is None:
        text1 = ""
    if text2 is None:
        text2 = ""

    lines1 = text1.splitlines()
    lines2 = text2.splitlines()

    set1 = set(lines1)
    set2 = set(lines2)

    added_lines = sorted(set2 - set1)
    removed_lines = sorted(set1 - set2)
    common_lines = sorted(set1 & set2)

    tokens1 = set(_tokenise(text1))
    tokens2 = set(_tokenise(text2))
    union = tokens1 | tokens2
    intersection = tokens1 & tokens2
    word_overlap_ratio = len(intersection) / len(union) if union else 0.0

    sm = difflib.SequenceMatcher(None, text1, text2)
    similarity_ratio = sm.quick_ratio()

    diff_gen = difflib.unified_diff(
        lines1, lines2,
        fromfile="document_a", tofile="document_b",
        lineterm="",
    )
    diff_text = "\n".join(list(diff_gen)[:50])

    return {
        "added_lines": added_lines,
        "removed_lines": removed_lines,
        "common_lines": common_lines,
        "word_overlap_ratio": round(word_overlap_ratio, 4),
        "similarity_ratio": round(similarity_ratio, 4),
        "diff_text": diff_text,
    }


# --------------------------------------------------------------------------- #
#  OO wrapper
# --------------------------------------------------------------------------- #

class DocumentReader:
    """
    Unified document reader exposing extraction, summarisation, and diffing.

    Useful when JARVIS prefers an instance-based API.
    """

    def read_pdf(self, path: str, max_pages: Optional[int] = None) -> str:
        """See :func:`read_pdf`."""
        return read_pdf(path, max_pages=max_pages)

    def read_docx(self, path: str) -> str:
        """See :func:`read_docx`."""
        return read_docx(path)

    def read_txt(self, path: str, encoding: str = "utf-8", max_bytes: int = 10_485_760) -> str:
        """See :func:`read_txt`."""
        return read_txt(path, encoding=encoding, max_bytes=max_bytes)

    def read_any(self, path: str) -> str:
        """See :func:`read_any`."""
        return read_any(path)

    def summarize(self, text: str, max_sentences: int = 3) -> str:
        """See :func:`summarize`."""
        return summarize(text, max_sentences=max_sentences)

    def compare_docs(self, text1: str, text2: str) -> Dict[str, Any]:
        """See :func:`compare_docs`."""
        return compare_docs(text1, text2)
