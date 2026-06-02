# -*- coding: utf-8 -*-
"""
modules/jarvis_knowledge_vault.py
═══════════════════════════════════════════════════════════════════════════════
JARVIS Offline Knowledge Vault — Full-Scale Document Search

Storage: ChromaDB persistent (SQLite-backed) with two collections:
  • "vault"     — all documents (~1M+ chunks at full scale)
  • "emergency" — Tier 1 priority (medical, survival, first-aid) for fast lookup

Embeddings: Reuses all-MiniLM-L6-v2 (loaded once by intent_v2, shared here).
Chunking: 512 tokens / 128 overlap, heading-aware boundaries.

Designed for the Full Vault (~73GB raw → ~150GB with embeddings).
Scales to millions of chunks on consumer SSDs.
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json, time, hashlib
from pathlib import Path
from typing import Any


# ── Default paths ──────────────────────────────────────────────────────────
_DEFAULT_VAULT_PATH = Path(__file__).parent.parent / "vault" / "chroma_db"
_DEFAULT_CATALOG_PATH = Path(__file__).parent.parent / "vault" / "catalog.json"

# Chunk size tuned for all-MiniLM-L6-v2 (max 256 word pieces ≈ ~400 tokens)
# We use 512 chars as a proxy; overlap prevents context loss at boundaries.
CHUNK_SIZE = 512
CHUNK_OVERLAP = 128


class KnowledgeVault:
    """
    Persistent vector vault for unstructured offline knowledge.
    """

    def __init__(
        self,
        vault_path: str | Path | None = None,
        embedding_model: Any | None = None,
        catalog_path: str | Path | None = None,
    ):
        self.vault_path = Path(vault_path) if vault_path else _DEFAULT_VAULT_PATH
        self.catalog_path = Path(catalog_path) if catalog_path else _DEFAULT_CATALOG_PATH
        self._client = None
        self._vault_coll = None
        self._emergency_coll = None
        self._model = embedding_model  # SentenceTransformer instance or None
        self._catalog: dict[str, Any] = {}
        self._load_catalog()
        self._init_db()

    # ── Lazy init ───────────────────────────────────────────────────────────

    def _init_db(self) -> None:
        if self._client is not None:
            return
        try:
            import chromadb
            self._client = chromadb.PersistentClient(path=str(self.vault_path))
            self._vault_coll = self._client.get_or_create_collection(
                name="vault",
                metadata={"hnsw:space": "cosine"},
            )
            self._emergency_coll = self._client.get_or_create_collection(
                name="emergency",
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as e:
            print(f"  [Vault] ChromaDB init failed: {e}", flush=True)
            self._client = False  # sentinel: unavailable

    def _ensure_model(self) -> Any:
        """Lazy-load shared embedding model."""
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer("all-MiniLM-L6-v2")
            print("  [Vault] Embedding model loaded.", flush=True)
        except Exception as e:
            print(f"  [Vault] Embedding model failed: {e}", flush=True)
            self._model = False
        return self._model

    # ── Catalog tracking ────────────────────────────────────────────────────

    def _load_catalog(self) -> None:
        if self.catalog_path.exists():
            try:
                self._catalog = json.loads(self.catalog_path.read_text(encoding="utf-8"))
            except Exception:
                self._catalog = {}
        else:
            self._catalog = {}

    def _save_catalog(self) -> None:
        try:
            self.catalog_path.write_text(json.dumps(self._catalog, indent=2), encoding="utf-8")
        except Exception as e:
            print(f"  [Vault] Catalog save failed: {e}", flush=True)

    def is_ingested(self, source_id: str) -> bool:
        """Check if a source file has already been ingested."""
        return source_id in self._catalog.get("sources", {})

    def mark_ingested(self, source_id: str, meta: dict) -> None:
        """Mark a source as ingested in the catalog."""
        self._catalog.setdefault("sources", {})[source_id] = {
            "ingested_at": time.time(),
            **meta,
        }
        self._save_catalog()

    # ── Ingestion ───────────────────────────────────────────────────────────

    def ingest_chunks(
        self,
        chunks: list[str],
        metadata: dict,
        is_emergency: bool = False,
        batch_size: int = 256,
    ) -> int:
        """
        Ingest pre-chunked text into the vault.
        Returns number of chunks stored.
        """
        if self._client is False or not chunks:
            return 0
        self._init_db()
        model = self._ensure_model()
        if model is False:
            return 0

        coll = self._emergency_coll if is_emergency else self._vault_coll
        stored = 0
        source_id = metadata.get("source_id", "unknown")
        category = metadata.get("category", "general")
        title = metadata.get("title", "Untitled")

        for batch_start in range(0, len(chunks), batch_size):
            batch = chunks[batch_start:batch_start + batch_size]
            ids = []
            embeddings = []
            metadatas = []
            documents = []

            for i, text in enumerate(batch):
                chunk_id = hashlib.sha256(
                    f"{source_id}:{batch_start + i}:{text[:80]}".encode()
                ).hexdigest()[:24]
                ids.append(chunk_id)
                documents.append(text)
                metadatas.append({
                    "source_id": source_id,
                    "category": category,
                    "title": title,
                    "chunk_index": batch_start + i,
                    "ingested_at": time.time(),
                })

            try:
                embeddings = model.encode(documents, show_progress_bar=False).tolist()
                coll.add(
                    ids=ids,
                    embeddings=embeddings,
                    metadatas=metadatas,
                    documents=documents,
                )
                stored += len(batch)
            except Exception as e:
                print(f"  [Vault] Batch ingest error: {e}", flush=True)

        if stored > 0:
            self.mark_ingested(source_id, {
                "chunks": stored,
                "category": category,
                "title": title,
            })
        return stored

    # ── Query ───────────────────────────────────────────────────────────────

    def query(
        self,
        text: str,
        n_results: int = 5,
        categories: list[str] | None = None,
        min_distance: float | None = None,
        emergency_only: bool = False,
    ) -> list[dict]:
        """
        Semantic search. Returns ranked chunks with metadata.
        If emergency_only=True, searches only the emergency collection.
        """
        if self._client is False:
            return []
        self._init_db()
        model = self._ensure_model()
        if model is False:
            return []

        coll = self._emergency_coll if emergency_only else self._vault_coll
        embedding = model.encode([text], show_progress_bar=False).tolist()

        where_filter = None
        if categories:
            if len(categories) == 1:
                where_filter = {"category": categories[0]}
            else:
                where_filter = {"category": {"$in": categories}}

        try:
            results = coll.query(
                query_embeddings=embedding,
                n_results=n_results,
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            print(f"  [Vault] Query error: {e}", flush=True)
            return []

        # Flatten results
        out = []
        if results and results.get("documents"):
            docs = results["documents"][0] or []
            metas = results["metadatas"][0] or []
            dists = results["distances"][0] or []
            for doc, meta, dist in zip(docs, metas, dists):
                if min_distance is not None and dist > min_distance:
                    continue
                out.append({
                    "text": doc,
                    "source": meta.get("title", "Unknown"),
                    "category": meta.get("category", "general"),
                    "distance": dist,
                })
        return out

    def query_emergency(self, text: str, n_results: int = 3) -> list[dict]:
        """Fast search across only Tier 1 emergency docs."""
        return self.query(text, n_results=n_results, emergency_only=True)

    # ── Stats ───────────────────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Return vault statistics."""
        if self._client is False:
            return {"status": "unavailable"}
        self._init_db()
        try:
            vault_count = self._vault_coll.count()
            emergency_count = self._emergency_coll.count()
        except Exception:
            vault_count = emergency_count = 0

        sources = self._catalog.get("sources", {})
        categories = {}
        for src in sources.values():
            cat = src.get("category", "unknown")
            categories[cat] = categories.get(cat, 0) + src.get("chunks", 0)

        return {
            "vault_chunks": vault_count,
            "emergency_chunks": emergency_count,
            "total_sources": len(sources),
            "categories": categories,
            "vault_path": str(self.vault_path),
        }

    def list_sources(self, category: str | None = None) -> list[dict]:
        """List ingested sources, optionally filtered by category."""
        sources = self._catalog.get("sources", {})
        out = []
        for sid, meta in sources.items():
            if category and meta.get("category") != category:
                continue
            out.append({"source_id": sid, **meta})
        return out


# ── Singleton helper ────────────────────────────────────────────────────────
_vault_instance: KnowledgeVault | None = None


def get_vault(embedding_model: Any | None = None) -> KnowledgeVault | None:
    """Get or create the singleton vault instance."""
    global _vault_instance
    if _vault_instance is None:
        _vault_instance = KnowledgeVault(embedding_model=embedding_model)
    return _vault_instance
