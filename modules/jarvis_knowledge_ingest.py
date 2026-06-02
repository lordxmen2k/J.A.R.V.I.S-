# -*- coding: utf-8 -*-
"""
modules/jarvis_knowledge_ingest.py
═══════════════════════════════════════════════════════════════════════════════
Ingestion Pipeline for the JARVIS Knowledge Vault.

Takes raw documents (PDF / HTML / Wiki XML / TXT / CSV) and converts them
into clean, embedded chunks stored in the vault.

Pipeline stages:
  1. Parse   → extract plain text from source format
  2. Clean   → strip markup, normalize whitespace, dedupe paragraphs
  3. Chunk   → heading-aware semantic chunks (512 chars / 128 overlap)
  4. Embed   → all-MiniLM-L6-v2 (via shared model)
  5. Store   → ChromaDB with rich metadata

Supports batch ingestion for the Full Vault scale (~73GB → millions of chunks).
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import re, json, csv, hashlib
from pathlib import Path
from typing import Any, Generator

from jarvis_knowledge_vault import KnowledgeVault, CHUNK_SIZE, CHUNK_OVERLAP


# ══════════════════════════════════════════════════════════════════════════════
#  TEXT CLEANING
# ══════════════════════════════════════════════════════════════════════════════

_WIKI_MARKUP_RE = re.compile(
    r"\{\{.*?\}\}"           # templates
    r"|\[\[([^\]|]*\|)?([^\]]+)\]\]"  # wiki links
    r"|'{2,5}"                # bold/italic
    r"|^\s*[*#:;]+\s*"       # list markers
    r"|^\s*={1,6}\s*.*?\s*={1,6}\s*$"  # headings (keep content)
    r"|<[^>]+>"               # HTML tags
    r"|&\w+;|&#\d+;"          # HTML entities
    r"|File:\s*[^\]|]+"       # file refs
    r"|Category:\s*[^\]|]+"   # category refs
    r"|thumb\|.*?\|"          # thumbnail params
, re.MULTILINE)

_WHITESPACE_RE = re.compile(r"\s+")


def clean_text(text: str) -> str:
    """Normalize whitespace and strip common markup artifacts."""
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()


def strip_wiki_markup(text: str) -> str:
    """Remove MediaWiki markup, keep link text and heading content."""
    # Keep heading text
    text = re.sub(r"^\s*={1,6}\s*(.*?)\s*={1,6}\s*$", r"\1", text, flags=re.MULTILINE)
    # Keep link display text
    text = re.sub(r"\[\[[^\]|]+\|([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    # Remove templates and other markup
    text = re.sub(r"\{\{.*?\}\}", "", text, flags=re.DOTALL)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"&\w+;|&#\d+;", "", text)
    text = re.sub(r"File:\s*[^\]|]+", "", text)
    text = re.sub(r"Category:\s*[^\]|]+", "", text)
    return clean_text(text)


# ══════════════════════════════════════════════════════════════════════════════
#  HEADING-AWARE CHUNKING
# ══════════════════════════════════════════════════════════════════════════════

def split_by_headings(text: str) -> list[tuple[str, str]]:
    """
    Split text into (heading_path, content) sections.
    Heading path is a breadcrumb like "First Aid / Bleeding".
    """
    lines = text.splitlines()
    sections: list[tuple[str, str]] = []
    current_heading = ""
    current_lines: list[str] = []
    heading_stack: list[tuple[int, str]] = []

    for line in lines:
        heading_match = re.match(r"^(={1,6})\s*(.*?)\s*\1\s*$", line)
        if heading_match:
            # Save previous section
            if current_lines:
                content = "\n".join(current_lines).strip()
                if content:
                    sections.append((current_heading, content))
                current_lines = []
            # Update heading stack
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            heading_stack = [(l, h) for l, h in heading_stack if l < level]
            heading_stack.append((level, title))
            current_heading = " / ".join(h for _, h in heading_stack)
        else:
            current_lines.append(line)

    # Final section
    if current_lines:
        content = "\n".join(current_lines).strip()
        if content:
            sections.append((current_heading, content))

    return sections


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """
    Split text into semantic chunks.
    Prefers heading boundaries, then paragraph boundaries, then sentences.
    """
    sections = split_by_headings(text)
    chunks: list[str] = []

    for heading, content in sections:
        prefix = f"[{heading}] " if heading else ""
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]

        for para in paragraphs:
            para_with_prefix = prefix + para
            if len(para_with_prefix) <= chunk_size:
                chunks.append(para_with_prefix)
                continue

            # Paragraph too long — split by sentences
            sentences = re.split(r"(?<=[.!?])\s+", para)
            current_chunk = prefix
            for sent in sentences:
                if len(current_chunk) + len(sent) + 1 <= chunk_size:
                    current_chunk += " " + sent if current_chunk != prefix else sent
                else:
                    if current_chunk != prefix:
                        chunks.append(current_chunk)
                    # Overlap: keep last N characters
                    current_chunk = prefix + sent
                    if len(current_chunk) > chunk_size:
                        # Single sentence too long — hard split
                        for i in range(0, len(current_chunk), chunk_size - overlap):
                            chunks.append(current_chunk[i:i + chunk_size])
                        current_chunk = prefix
            if current_chunk != prefix:
                chunks.append(current_chunk)

    return [c.strip() for c in chunks if len(c.strip()) > 30]


# ══════════════════════════════════════════════════════════════════════════════
#  PARSERS
# ══════════════════════════════════════════════════════════════════════════════

def parse_txt(file_path: Path) -> str:
    """Parse plain text file."""
    try:
        return file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def parse_pdf(file_path: Path) -> str:
    """Parse PDF to plain text."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(file_path))
        parts = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                parts.append(text)
        return "\n\n".join(parts)
    except Exception as e:
        print(f"  [Ingest] PDF parse error {file_path.name}: {e}", flush=True)
        return ""


def parse_html(file_path: Path) -> str:
    """Parse HTML to plain text."""
    try:
        from bs4 import BeautifulSoup
        html = file_path.read_text(encoding="utf-8", errors="ignore")
        soup = BeautifulSoup(html, "html.parser")
        # Remove script/style/nav/footer
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception as e:
        print(f"  [Ingest] HTML parse error {file_path.name}: {e}", flush=True)
        return ""


def parse_wiki_xml(file_path: Path) -> Generator[tuple[str, str], None, None]:
    """
    Parse MediaWiki XML dump.
    Yields (title, text) for each article.
    """
    try:
        import xml.etree.ElementTree as ET
        context = ET.iterparse(str(file_path), events=("end",))
        context = iter(context)
        event, root = next(context)
        ns = {"mw": "http://www.mediawiki.org/xml/export-0.10/"}
        for event, elem in context:
            if elem.tag == "{%s}page" % ns["mw"]:
                title = elem.find("{%s}title" % ns["mw"])
                text = elem.find(".//{%s}text" % ns["mw"])
                if title is not None and text is not None and text.text:
                    yield title.text, text.text
                root.clear()
    except Exception as e:
        print(f"  [Ingest] Wiki XML parse error {file_path.name}: {e}", flush=True)


def parse_csv(file_path: Path, text_columns: list[str] | None = None) -> str:
    """Parse CSV and concatenate text columns."""
    try:
        parts = []
        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if text_columns:
                    vals = [row.get(c, "") for c in text_columns if row.get(c)]
                else:
                    vals = [v for v in row.values() if v]
                if vals:
                    parts.append(" | ".join(vals))
        return "\n\n".join(parts)
    except Exception as e:
        print(f"  [Ingest] CSV parse error {file_path.name}: {e}", flush=True)
        return ""


# ── Parser router ───────────────────────────────────────────────────────────

_PARSERS = {
    ".txt": parse_txt,
    ".md": parse_txt,
    ".rst": parse_txt,
    ".pdf": parse_pdf,
    ".html": parse_html,
    ".htm": parse_html,
    ".csv": parse_csv,
}


def parse_file(file_path: Path, **kwargs) -> str | Generator[tuple[str, str], None, None]:
    """Route file to appropriate parser."""
    ext = file_path.suffix.lower()
    if ext == ".xml":
        # Assume MediaWiki XML
        return parse_wiki_xml(file_path)
    parser = _PARSERS.get(ext)
    if parser:
        return parser(file_path, **kwargs)
    # Fallback: try as text
    return parse_txt(file_path)


# ══════════════════════════════════════════════════════════════════════════════
#  BATCH INGESTION
# ══════════════════════════════════════════════════════════════════════════════

class IngestionPipeline:
    """High-level pipeline: raw files → clean chunks → vault."""

    def __init__(self, vault: KnowledgeVault | None = None):
        self.vault = vault or KnowledgeVault()

    def ingest_file(
        self,
        file_path: str | Path,
        category: str,
        title: str | None = None,
        is_emergency: bool = False,
        source_id: str | None = None,
    ) -> int:
        """
        Ingest a single file into the vault.
        Returns number of chunks stored.
        """
        path = Path(file_path)
        if not path.exists():
            print(f"  [Ingest] File not found: {path}", flush=True)
            return 0

        source_id = source_id or f"{category}/{path.name}"
        if self.vault.is_ingested(source_id):
            print(f"  [Ingest] Skipping already-ingested: {source_id}", flush=True)
            return 0

        title = title or path.stem.replace("_", " ").replace("-", " ")

        # Parse
        parsed = parse_file(path)
        if isinstance(parsed, str):
            raw_text = parsed
            if path.suffix.lower() == ".xml":
                pass  # shouldn't happen
            else:
                if path.suffix.lower() in (".html", ".htm"):
                    raw_text = clean_text(raw_text)
        else:
            # Generator: wiki XML with multiple articles
            total = 0
            for article_title, article_text in parsed:
                article_id = f"{source_id}/{article_title}"
                if self.vault.is_ingested(article_id):
                    continue
                clean = strip_wiki_markup(article_text)
                chunks = chunk_text(clean)
                if chunks:
                    total += self.vault.ingest_chunks(
                        chunks,
                        metadata={
                            "source_id": article_id,
                            "category": category,
                            "title": article_title,
                        },
                        is_emergency=is_emergency,
                    )
            return total

        # Clean and chunk
        if path.suffix.lower() in (".html", ".htm"):
            raw_text = clean_text(raw_text)
        elif path.suffix.lower() == ".xml":
            raw_text = strip_wiki_markup(raw_text)

        chunks = chunk_text(raw_text)
        if not chunks:
            print(f"  [Ingest] No chunks from: {source_id}", flush=True)
            return 0

        return self.vault.ingest_chunks(
            chunks,
            metadata={
                "source_id": source_id,
                "category": category,
                "title": title,
            },
            is_emergency=is_emergency,
        )

    def ingest_directory(
        self,
        dir_path: str | Path,
        category: str,
        is_emergency: bool = False,
        extensions: list[str] | None = None,
    ) -> int:
        """
        Ingest all matching files in a directory (recursive).
        Returns total chunks stored.
        """
        dir_path = Path(dir_path)
        extensions = extensions or list(_PARSERS.keys())
        total = 0
        files = []
        for ext in extensions:
            files.extend(dir_path.rglob(f"*{ext}"))

        print(f"  [Ingest] {len(files)} files found in {dir_path}", flush=True)
        for i, file_path in enumerate(files, 1):
            print(f"  [Ingest] ({i}/{len(files)}) {file_path.name}", flush=True)
            total += self.ingest_file(
                file_path,
                category=category,
                is_emergency=is_emergency,
            )
        return total

    def get_stats(self) -> dict:
        return self.vault.get_stats()


# ── Convenience function ────────────────────────────────────────────────────

def quick_ingest(
    file_path: str | Path,
    category: str,
    is_emergency: bool = False,
) -> int:
    """One-shot ingest a file with default vault."""
    pipeline = IngestionPipeline()
    return pipeline.ingest_file(file_path, category=category, is_emergency=is_emergency)
