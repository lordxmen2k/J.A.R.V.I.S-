# -*- coding: utf-8 -*-
"""
Merge JARVIS Chess Brains — Human Chess + ChessMate
════════════════════════════════════════════════════
Combines the opening books and mistake databases from both chess systems
so both benefit from ALL games played (GM data + Stockfish sparring).

Usage:
    python hobbies/human_chess/_merge_chessmate_brains.py

What it does:
    1. Reads chessmate_openings.json from BOTH data directories
    2. Merges: adds game counts + win counts per move per position
    3. Reads chessmate_mistakes.json from BOTH directories
    4. Deduplicates: keeps unique (fen, move_uci) pairs only
    5. Writes merged result back to BOTH directories
    6. Nothing breaks — purely additive
"""

from __future__ import annotations

import json
from pathlib import Path
from collections import defaultdict


def _load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def merge_openings(*sources: dict) -> dict:
    """Merge multiple opening books. Same position+move: add games+wins."""
    merged: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(lambda: {"games": 0, "wins": 0}))
    for source in sources:
        for fen, moves in source.items():
            for san, stats in moves.items():
                merged[fen][san]["games"] += stats.get("games", 0)
                merged[fen][san]["wins"] += stats.get("wins", 0)
    # Convert defaultdicts back to plain dicts for clean JSON
    return {fen: {san: dict(stats) for san, stats in moves.items()} for fen, moves in merged.items()}


def merge_mistakes(*sources: list) -> list:
    """Merge mistake lists. Deduplicate by (fen, move_uci)."""
    seen = set()
    merged = []
    for source in sources:
        for entry in source:
            key = (entry.get("fen", ""), entry.get("move_uci", ""))
            if key not in seen and key[0] and key[1]:
                seen.add(key)
                merged.append(entry)
    return merged


def main():
    hc_dir = Path(__file__).parent.resolve()
    cm_dir = hc_dir.parent / "relax_display"

    print("[Brain Merge] Human Chess data dir:", hc_dir)
    print("[Brain Merge] ChessMate data dir:  ", cm_dir)
    print()

    # ── Load all 4 files ──────────────────────────────────────────────────
    hc_openings = _load_json(hc_dir / "chessmate_openings.json", {})
    cm_openings = _load_json(cm_dir / "chessmate_openings.json", {})
    hc_mistakes = _load_json(hc_dir / "chessmate_mistakes.json", [])
    cm_mistakes = _load_json(cm_dir / "chessmate_mistakes.json", [])

    hc_o = sum(len(v) for v in hc_openings.values())
    cm_o = sum(len(v) for v in cm_openings.values())
    print(f"[Brain Merge] Openings — Human Chess: {hc_o} | ChessMate: {cm_o}")
    print(f"[Brain Merge] Mistakes — Human Chess: {len(hc_mistakes)} | ChessMate: {len(cm_mistakes)}")
    print()

    # ── Merge ─────────────────────────────────────────────────────────────
    merged_openings = merge_openings(hc_openings, cm_openings)
    merged_mistakes = merge_mistakes(hc_mistakes, cm_mistakes)

    merged_o = sum(len(v) for v in merged_openings.values())
    print(f"[Brain Merge] Merged: {merged_o} opening moves, {len(merged_mistakes)} mistakes")
    print()

    # ── Write to BOTH directories ─────────────────────────────────────────
    _save_json(hc_dir / "chessmate_openings.json", merged_openings)
    _save_json(cm_dir / "chessmate_openings.json", merged_openings)
    _save_json(hc_dir / "chessmate_mistakes.json", merged_mistakes)
    _save_json(cm_dir / "chessmate_mistakes.json", merged_mistakes)

    print("[Brain Merge] ✅ Written to BOTH directories.")
    print("[Brain Merge] Human Chess and ChessMate now share the same brain.")
    print()
    print("  Next: start Human Chess or ChessMate — both use the merged data.")


if __name__ == "__main__":
    main()
