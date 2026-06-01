"""
test_v10_all_phases.py
═══════════════════════════════════════════════════════════════════════════════
Consolidated tests for Phases 2-6 of JARVIS Ghost v10.

Tests:
  Phase 2: Knowledge Graph, Fact Extractor
  Phase 3: MCP Client (mock), Document Reader
  Phase 4: Patterns, Briefings, Alerts
  Phase 5: Vision (mock), Document Reader
  Phase 6: Learning, Quality
═══════════════════════════════════════════════════════════════════════════════
"""

import sys, os, tempfile, unittest, json, time
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


# ── Phase 2: Knowledge Graph ──────────────────────────────────────────

from modules.jarvis_knowledge_graph import KnowledgeGraph


class TestKnowledgeGraphPhase2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.kg = KnowledgeGraph(self.tmp.name)

    def tearDown(self):
        self.kg.close()
        os.unlink(self.tmp.name)

    def test_learn_recall(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        r = self.kg.recall("Gerald", "likes")
        self.assertEqual(r[0][0], "Tesla")

    def test_dedup_boosts_confidence(self):
        self.kg.learn("Gerald", "likes", "Tesla", confidence=0.8)
        self.kg.learn("Gerald", "likes", "Tesla", confidence=0.8)
        r = self.kg.recall("Gerald", "likes")
        self.assertEqual(len(r), 1)
        self.assertGreater(r[0][1], 0.85)

    def test_reverse_lookup(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        r = self.kg.facts_about("Tesla")
        self.assertEqual(r[0][0], "Gerald")

    def test_stats(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        s = self.kg.get_stats()
        self.assertEqual(s["facts"], 1)


# ── Phase 2: Fact Extractor ───────────────────────────────────────────

from modules.jarvis_fact_extractor import FactExtractor


class TestFactExtractorPhase2(unittest.TestCase):
    def setUp(self):
        self.fe = FactExtractor()

    def test_like(self):
        f = self.fe.extract("I like Tesla")
        self.assertEqual(f[0]["relation"], "likes")

    def test_location(self):
        f = self.fe.extract("I live in New York")
        self.assertEqual(f[0]["relation"], "lives_in")

    def test_no_facts(self):
        f = self.fe.extract("How are you?")
        self.assertEqual(len(f), 0)


# ── Phase 3: Document Reader ──────────────────────────────────────────

from modules.jarvis_document_reader import DocumentReader


class TestDocumentReaderPhase3(unittest.TestCase):
    def test_summarize(self):
        dr = DocumentReader()
        text = "Apple is great. Tesla is fast. Apple makes phones. Tesla makes cars. Both are companies."
        summary = dr.summarize(text, max_sentences=2)
        self.assertTrue(len(summary) > 0)

    def test_compare_docs(self):
        dr = DocumentReader()
        result = dr.compare_docs("Apple is red. Banana is yellow.",
                                  "Apple is green. Banana is yellow.")
        self.assertIn("added_lines", result)
        self.assertIn("removed_lines", result)


# ── Phase 4: Patterns ─────────────────────────────────────────────────

from modules.jarvis_patterns import PatternEngine


class TestPatternsPhase4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        self.pe = PatternEngine(data_file=self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_record_and_detect(self):
        from datetime import datetime, timedelta
        base = datetime(2026, 1, 5, 9, 0, 0)  # Monday
        for i in range(5):
            self.pe.record_event(base + timedelta(days=i), "stock_price")
        patterns = self.pe.detect_patterns()
        self.assertIsInstance(patterns, list)


# ── Phase 4: Briefings ────────────────────────────────────────────────

from modules.jarvis_briefings import BriefingGenerator


class TestBriefingsPhase4(unittest.TestCase):
    def test_morning_briefing(self):
        bg = BriefingGenerator()
        b = bg.generate_morning_briefing()
        self.assertIsInstance(b, str)
        self.assertTrue(len(b) > 10)

    def test_evening_briefing(self):
        bg = BriefingGenerator()
        b = bg.generate_evening_briefing()
        self.assertIsInstance(b, str)
        self.assertTrue(len(b) > 10)


# ── Phase 4: Alerts ───────────────────────────────────────────────────

from modules.jarvis_alerts import AlertEngine


class TestAlertsPhase4(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        self.ae = AlertEngine(data_file=self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_add_watch(self):
        self.ae.add_watch("AAPL")
        self.assertIn("AAPL", self.ae._watchlist)

    def test_check_no_crash(self):
        alerts = self.ae.check_alerts()
        self.assertIsInstance(alerts, list)


# ── Phase 5: Vision ───────────────────────────────────────────────────

from modules.jarvis_vision import ScreenReader


class TestVisionPhase5(unittest.TestCase):
    def test_screen_reader_init(self):
        sr = ScreenReader()
        self.assertIsNotNone(sr)

    def test_describe_fallback(self):
        sr = ScreenReader()
        desc = sr.describe()
        self.assertIsInstance(desc, str)


# ── Phase 6: Learning ─────────────────────────────────────────────────

from modules.jarvis_learning import LearningEngine


class TestLearningPhase6(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        self.le = LearningEngine(log_path=self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_log_failure(self):
        self.le.log_failure("test", "chat", "error", "test_cause")
        stats = self.le.get_failure_stats()
        self.assertEqual(stats["total_failures"], 1)

    def test_suggestions(self):
        self.le.log_failure("test", "chat", "error", "test_cause")
        suggs = self.le.get_suggestions()
        self.assertIsInstance(suggs, list)


# ── Phase 6: Quality ──────────────────────────────────────────────────

from modules.jarvis_quality import QualityTracker


class TestQualityPhase6(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        self.qt = QualityTracker(log_path=self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_thanks_positive(self):
        self.qt.score_interaction("Hi", "Hello", "thanks", "chat")
        stats = self.qt.get_intent_quality("chat")
        self.assertGreater(stats["average_score"], 0)

    def test_repeat_negative(self):
        self.qt.score_interaction("Hi", "Hello", "no I meant something else", "chat")
        stats = self.qt.get_intent_quality("chat")
        self.assertLess(stats["average_score"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
