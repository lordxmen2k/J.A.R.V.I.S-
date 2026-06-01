"""
modules/jarvis_knowledge_graph.py
═══════════════════════════════════════════════════════════════════════════════
Knowledge Graph for JARVIS Ghost v10 — Phase 2.1

SQLite-backed entity-relation triple store.
Stores facts about Gerald, stocks, preferences, and the world.

Schema:
  entities(id, name UNIQUE, type, created_at)
  facts(id, subject_id, relation, object_id, object_literal,
        confidence, source, created_at, last_verified)

APIs:
  learn(subject, relation, object)   → upsert fact
  recall(subject, relation)          → list of (object, confidence)
  query(subject)                     → all facts about subject
  search(text)                       → fuzzy search across facts
  get_entity(name, type="")          → get or create entity
  facts_about(obj_name)              → reverse lookup
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import sqlite3, time, re
from pathlib import Path
from typing import Any


class KnowledgeGraph:
    """SQLite-backed knowledge graph for persistent memory."""

    def __init__(self, db_path: str | Path = "jarvis_knowledge.db"):
        self.db_path = Path(db_path)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_tables()

    def _init_tables(self) -> None:
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS entities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                type TEXT DEFAULT '',
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_entities_name ON entities(name);
            CREATE INDEX IF NOT EXISTS idx_entities_type ON entities(type);

            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                relation TEXT NOT NULL,
                object_id INTEGER,
                object_literal TEXT,
                confidence REAL NOT NULL DEFAULT 0.8,
                source TEXT DEFAULT 'conversation',
                created_at REAL NOT NULL,
                last_verified REAL NOT NULL,
                FOREIGN KEY (subject_id) REFERENCES entities(id),
                FOREIGN KEY (object_id) REFERENCES entities(id)
            );
            CREATE INDEX IF NOT EXISTS idx_facts_subject ON facts(subject_id);
            CREATE INDEX IF NOT EXISTS idx_facts_relation ON facts(relation);
            CREATE INDEX IF NOT EXISTS idx_facts_object ON facts(object_id);
            CREATE INDEX IF NOT EXISTS idx_facts_literal ON facts(object_literal);
        """)
        self.conn.commit()

    # ── Entity CRUD ─────────────────────────────────────────────────────

    def get_entity(self, name: str, type: str = "", create: bool = True) -> int | None:
        """Get entity ID by name, optionally create if missing."""
        name = name.strip()
        if not name:
            return None
        cur = self.conn.execute("SELECT id FROM entities WHERE name = ?", (name,))
        row = cur.fetchone()
        if row:
            return row["id"]
        if create:
            cur = self.conn.execute(
                "INSERT INTO entities (name, type, created_at) VALUES (?, ?, ?)",
                (name, type.strip(), time.time())
            )
            self.conn.commit()
            return cur.lastrowid
        return None

    def get_entity_name(self, entity_id: int) -> str | None:
        cur = self.conn.execute("SELECT name FROM entities WHERE id = ?", (entity_id,))
        row = cur.fetchone()
        return row["name"] if row else None

    # ── Fact CRUD ───────────────────────────────────────────────────────

    def learn(self, subject: str, relation: str, obj: str,
              confidence: float = 0.8, source: str = "conversation",
              subject_type: str = "", object_type: str = "") -> None:
        """Upsert a fact triple. Boosts confidence if already known."""
        subject = subject.strip()
        relation = relation.strip().lower()
        obj = obj.strip()
        if not subject or not relation or not obj:
            return

        sid = self.get_entity(subject, type=subject_type)
        oid = self.get_entity(obj, type=object_type)

        # Check for existing fact
        cur = self.conn.execute(
            """SELECT id, confidence FROM facts
               WHERE subject_id = ? AND relation = ?
                 AND (object_id = ? OR (object_id IS NULL AND object_literal = ?))""",
            (sid, relation, oid, obj)
        )
        row = cur.fetchone()
        now = time.time()
        if row:
            # Boost confidence (cap at 0.99)
            new_conf = min(0.99, row["confidence"] + 0.05)
            self.conn.execute(
                "UPDATE facts SET confidence = ?, last_verified = ? WHERE id = ?",
                (new_conf, now, row["id"])
            )
        else:
            self.conn.execute(
                """INSERT INTO facts
                   (subject_id, relation, object_id, object_literal,
                    confidence, source, created_at, last_verified)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (sid, relation, oid, obj if oid is None else None,
                 confidence, source, now, now)
            )
        self.conn.commit()

    def recall(self, subject: str, relation: str | None = None,
               min_confidence: float = 0.0) -> list[tuple[str, float]]:
        """Return facts about a subject, optionally filtered by relation."""
        sid = self.get_entity(subject, create=False)
        if sid is None:
            return []

        sql = """SELECT f.confidence,
                        COALESCE(eo.name, f.object_literal) AS obj
                 FROM facts f
                 LEFT JOIN entities eo ON f.object_id = eo.id
                 WHERE f.subject_id = ? AND f.confidence >= ?"""
        params = [sid, min_confidence]
        if relation:
            sql += " AND f.relation = ?"
            params.append(relation.lower().strip())
        sql += " ORDER BY f.confidence DESC"

        cur = self.conn.execute(sql, params)
        return [(row["obj"], row["confidence"]) for row in cur.fetchall()]

    def query(self, subject: str) -> list[dict]:
        """Return all facts about a subject as structured dicts."""
        sid = self.get_entity(subject, create=False)
        if sid is None:
            return []

        cur = self.conn.execute(
            """SELECT f.relation, f.confidence, f.source,
                      COALESCE(eo.name, f.object_literal) AS obj
               FROM facts f
               LEFT JOIN entities eo ON f.object_id = eo.id
               WHERE f.subject_id = ?
               ORDER BY f.confidence DESC""",
            (sid,)
        )
        return [
            {"relation": row["relation"], "object": row["obj"],
             "confidence": row["confidence"], "source": row["source"]}
            for row in cur.fetchall()
        ]

    def facts_about(self, obj_name: str) -> list[tuple[str, str, float]]:
        """Reverse lookup: who/what has a relation TO obj_name?"""
        oid = self.get_entity(obj_name, create=False)
        if oid is None:
            return []
        cur = self.conn.execute(
            """SELECT es.name, f.relation, f.confidence
               FROM facts f
               JOIN entities es ON f.subject_id = es.id
               WHERE f.object_id = ? OR f.object_literal = ?
               ORDER BY f.confidence DESC""",
            (oid, obj_name)
        )
        return [(row["name"], row["relation"], row["confidence"])
                for row in cur.fetchall()]

    def search(self, text: str) -> list[dict]:
        """Fuzzy search across entities and facts."""
        words = [w.lower() for w in re.split(r"\W+", text) if len(w) > 2]
        if not words:
            return []

        # Search entities
        patterns = [f"%{w}%" for w in words]
        entity_sql = " OR ".join("name LIKE ?" for _ in words)
        cur = self.conn.execute(
            f"SELECT id, name, type FROM entities WHERE {entity_sql}",
            patterns
        )
        entities = {row["id"]: dict(row) for row in cur.fetchall()}

        # Search facts (object_literal AND joined entity names)
        fact_sql = " OR ".join("(f.object_literal LIKE ? OR eo.name LIKE ?)" for _ in words)
        fact_params = []
        for p in patterns:
            fact_params.extend([p, p])
        cur = self.conn.execute(
            f"""SELECT f.subject_id, f.relation, f.confidence,
                      COALESCE(eo.name, f.object_literal) AS obj
               FROM facts f
               LEFT JOIN entities eo ON f.object_id = eo.id
               WHERE {fact_sql}""",
            fact_params
        )
        results = []
        for row in cur.fetchall():
            subj = entities.get(row["subject_id"], {"name": "?", "type": ""})
            results.append({
                "subject": subj["name"],
                "relation": row["relation"],
                "object": row["obj"],
                "confidence": row["confidence"],
            })
        return results

    def forget(self, subject: str, relation: str | None = None,
               obj: str | None = None) -> int:
        """Delete matching facts. Returns count deleted."""
        sid = self.get_entity(subject, create=False)
        if sid is None:
            return 0
        sql = "DELETE FROM facts WHERE subject_id = ?"
        params = [sid]
        if relation:
            sql += " AND relation = ?"
            params.append(relation.lower())
        if obj:
            oid = self.get_entity(obj, create=False)
            if oid:
                sql += " AND (object_id = ? OR object_literal = ?)"
                params.extend([oid, obj])
            else:
                sql += " AND object_literal = ?"
                params.append(obj)
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur.rowcount

    def get_stats(self) -> dict:
        cur = self.conn.execute("SELECT COUNT(*) FROM entities")
        n_entities = cur.fetchone()[0]
        cur = self.conn.execute("SELECT COUNT(*) FROM facts")
        n_facts = cur.fetchone()[0]
        cur = self.conn.execute("SELECT AVG(confidence) FROM facts")
        avg_conf = cur.fetchone()[0] or 0.0
        return {
            "entities": n_entities,
            "facts": n_facts,
            "avg_confidence": round(avg_conf, 3),
        }

    def close(self) -> None:
        self.conn.close()
