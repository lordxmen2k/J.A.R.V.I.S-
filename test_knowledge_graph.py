"""
test_knowledge_graph.py — Phase 2.1 + 2.2 tests
"""
import sys, os, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.jarvis_knowledge_graph import KnowledgeGraph
from modules.jarvis_fact_extractor import FactExtractor


class TestKnowledgeGraph(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.kg = KnowledgeGraph(self.tmp.name)

    def tearDown(self):
        self.kg.close()
        os.unlink(self.tmp.name)

    def test_learn_and_recall(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        results = self.kg.recall("Gerald", "likes")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0][0], "Tesla")

    def test_deduplication_boosts_confidence(self):
        self.kg.learn("Gerald", "likes", "Tesla", confidence=0.8)
        self.kg.learn("Gerald", "likes", "Tesla", confidence=0.8)
        results = self.kg.recall("Gerald", "likes")
        self.assertEqual(len(results), 1)
        self.assertGreater(results[0][1], 0.85)

    def test_recall_without_relation(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        self.kg.learn("Gerald", "lives_in", "New York")
        results = self.kg.recall("Gerald")
        self.assertEqual(len(results), 2)

    def test_query_returns_structured(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        facts = self.kg.query("Gerald")
        self.assertEqual(facts[0]["relation"], "likes")
        self.assertEqual(facts[0]["object"], "Tesla")

    def test_facts_about_reverse(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        self.kg.learn("Alice", "likes", "Tesla")
        results = self.kg.facts_about("Tesla")
        self.assertEqual(len(results), 2)
        names = {r[0] for r in results}
        self.assertEqual(names, {"Gerald", "Alice"})

    def test_forget(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        self.kg.forget("Gerald", "likes", "Tesla")
        self.assertEqual(len(self.kg.recall("Gerald", "likes")), 0)

    def test_search(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        results = self.kg.search("Tesla")
        self.assertTrue(len(results) > 0)

    def test_stats(self):
        self.kg.learn("Gerald", "likes", "Tesla")
        stats = self.kg.get_stats()
        self.assertEqual(stats["entities"], 2)
        self.assertEqual(stats["facts"], 1)


class TestFactExtractor(unittest.TestCase):
    def setUp(self):
        self.fe = FactExtractor(default_subject="Gerald")

    def test_extract_like(self):
        facts = self.fe.extract("I like Tesla")
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["relation"], "likes")
        self.assertEqual(facts[0]["object"], "Tesla")

    def test_extract_location(self):
        facts = self.fe.extract("I live in New York")
        self.assertEqual(facts[0]["relation"], "lives_in")
        self.assertEqual(facts[0]["object"], "New York")

    def test_extract_work(self):
        facts = self.fe.extract("I work at Google")
        self.assertEqual(facts[0]["relation"], "works_at")
        self.assertEqual(facts[0]["object"], "Google")

    def test_extract_name(self):
        facts = self.fe.extract("My name is Gerald")
        self.assertEqual(facts[0]["relation"], "name")
        self.assertEqual(facts[0]["object"], "Gerald")

    def test_extract_reminder(self):
        facts = self.fe.extract("Remind me to call Mom at 5pm")
        self.assertEqual(facts[0]["relation"], "reminder")
        self.assertIn("Call Mom", facts[0]["object"])

    def test_extract_ticker_from_stock_intent(self):
        facts = self.fe.extract("What's AAPL at?", intent="stock_price")
        watch_facts = [f for f in facts if f["relation"] == "watches"]
        self.assertEqual(len(watch_facts), 1)
        self.assertEqual(watch_facts[0]["object"], "AAPL")

    def test_extract_genre_from_music_intent(self):
        facts = self.fe.extract("Play some jazz", intent="create_music")
        genre_facts = [f for f in facts if f["relation"] == "prefers_genre"]
        self.assertEqual(len(genre_facts), 1)
        self.assertEqual(genre_facts[0]["object"], "jazz")

    def test_no_facts_from_irrelevant_text(self):
        facts = self.fe.extract("How are you?")
        self.assertEqual(len(facts), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
