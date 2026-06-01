"""
test_response_ranker.py
═══════════════════════════════════════════════════════════════════════════════
Unit tests for Phase 1.3: Response Ranking & Selection.

Tests:
  1. Relevance scoring (keyword fallback + embedding)
  2. Coherence scoring (length, structure, artifacts)
  3. Diversity scoring (history deduplication)
  4. Composite ranking
  5. Validation gate
  6. Chat candidate generation & ranking
═══════════════════════════════════════════════════════════════════════════════
"""

import sys, os, unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.jarvis_response_ranker import ResponseRanker


class TestRelevanceScoring(unittest.TestCase):
    """Test query-response relevance measurement."""

    def setUp(self):
        self.ranker = ResponseRanker(embedding_model=None)

    def test_keyword_overlap_identical(self):
        """Identical texts should have high overlap."""
        score = self.ranker._keyword_overlap("How are you?", "How are you?")
        self.assertGreater(score, 0.8)

    def test_keyword_overlap_unrelated(self):
        """Unrelated texts should have low overlap."""
        score = self.ranker._keyword_overlap("stock price AAPL", "draw a cat")
        self.assertLess(score, 0.3)

    def test_relevance_with_embedding(self):
        """Embedding model should produce relevance scores."""
        mock_model = MagicMock()
        import numpy as np
        # query vector, response vector — identical = perfect similarity
        mock_model.encode = MagicMock(return_value=np.array([[1.0, 0.0], [1.0, 0.0]]))
        ranker = ResponseRanker(embedding_model=mock_model)
        rel = ranker._relevance_score("hello", "hello")
        self.assertAlmostEqual(rel, 1.0, places=2)

    def test_relevance_embedding_orthogonal(self):
        """Orthogonal vectors → 0.5 after mapping from [-1,1] to [0,1]."""
        mock_model = MagicMock()
        import numpy as np
        mock_model.encode = MagicMock(return_value=np.array([[1.0, 0.0], [0.0, 1.0]]))
        ranker = ResponseRanker(embedding_model=mock_model)
        rel = ranker._relevance_score("a", "b")
        self.assertAlmostEqual(rel, 0.5, places=2)


class TestCoherenceScoring(unittest.TestCase):
    """Test text quality heuristics."""

    def setUp(self):
        self.ranker = ResponseRanker()

    def test_good_response_scores_high(self):
        """Normal sentence should score well."""
        score = self.ranker._coherence_score("I'm doing well, thanks for asking.")
        self.assertGreater(score, 0.5)

    def test_empty_scores_zero(self):
        """Empty response scores 0."""
        self.assertEqual(self.ranker._coherence_score(""), 0.0)

    def test_too_short_scores_low(self):
        """Very short response penalized."""
        score = self.ranker._coherence_score("Hi")
        self.assertLess(score, 0.5)

    def test_repeated_word_penalty(self):
        """Repeated words penalized."""
        score = self.ranker._coherence_score("Help help help me")
        self.assertLess(score, 0.5)

    def test_exclamation_penalty(self):
        """Too many exclamations penalized."""
        score = self.ranker._coherence_score("Wow!!! That's amazing!!!")
        self.assertLess(score, 0.61)

    def test_capital_bonus(self):
        """Capitalized start gets a small bonus."""
        cap = self.ranker._coherence_score("Hello there.")
        low = self.ranker._coherence_score("hello there.")
        self.assertGreater(cap, low)


class TestDiversityScoring(unittest.TestCase):
    """Test history-based diversity scoring."""

    def setUp(self):
        self.ranker = ResponseRanker()

    def test_no_history_full_diversity(self):
        """No history → full diversity."""
        self.assertEqual(self.ranker._diversity_score("Hello"), 1.0)

    def test_exact_match_zero_diversity(self):
        """Exact duplicate of recent response → 0 diversity."""
        self.ranker.record_response("Hello world", "query1")
        self.ranker.record_response("Something else", "query2")
        self.ranker.record_response("Another thing", "query3")
        self.ranker.record_response("Yet another", "query4")
        self.ranker.record_response("Final one", "query5")
        score = self.ranker._diversity_score("Hello world")
        self.assertEqual(score, 0.0)

    def test_similar_but_not_identical(self):
        """Similar but not identical response gets partial diversity."""
        self.ranker.record_response("I am doing well today", "q")
        score = self.ranker._diversity_score("I am doing well now")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)


class TestCompositeRanking(unittest.TestCase):
    """Test combined scoring and candidate selection."""

    def setUp(self):
        self.ranker = ResponseRanker()

    def test_composite_in_range(self):
        """Composite score should be between 0 and 1."""
        scores = self.ranker.score("How are you?", "I'm doing great, thanks!")
        self.assertGreaterEqual(scores["composite"], 0.0)
        self.assertLessEqual(scores["composite"], 1.0)

    def test_pick_best(self):
        """Pick best from multiple candidates."""
        candidates = [
            "Bad short.",
            "I'm doing quite well today, thank you for asking! I've been thinking about a few things.",
            "x",
        ]
        best, scores = self.ranker._pick_best("How are you?", candidates, intent="chat")
        # The middle one should win on coherence + relevance
        self.assertEqual(best, candidates[1])
        self.assertGreater(scores["composite"], 0.3)

    def test_rank_chat_candidates(self):
        """Generate and rank chat candidates."""
        counter = [0]
        def generator():
            opts = [
                "Good.",
                "I'm doing well, thanks for asking! How about yourself?",
                "Fine.",
            ]
            c = opts[counter[0] % len(opts)]
            counter[0] += 1
            return c

        best, scores = self.ranker.rank_chat_candidates("How are you?", generator, n=3)
        # Should pick the most coherent one
        self.assertIn("well", best.lower())
        self.assertGreater(scores["composite"], 0.3)

    def test_rank_chat_candidates_empty(self):
        """All empty candidates → safe fallback."""
        best, scores = self.ranker.rank_chat_candidates("?", lambda: "", n=3)
        self.assertEqual(best, "I'm not sure what to say to that.")


class TestValidationGate(unittest.TestCase):
    """Test pre-TTS validation logic."""

    def setUp(self):
        self.ranker = ResponseRanker()

    def test_accept_good_response(self):
        """Normal response passes validation."""
        ok, reason, scores = self.ranker.validate(
            "What's AAPL?", "stock_price",
            "AAPL is trading at $192.34, up 1.2% today."
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "")

    def test_reject_empty(self):
        """Empty response rejected."""
        ok, reason, scores = self.ranker.validate("Hi", "chat", "")
        self.assertFalse(ok)
        self.assertEqual(reason, "empty_response")

    def test_reject_incoherent(self):
        """Gibberish rejected."""
        ok, reason, scores = self.ranker.validate("Hi", "chat", "a a a b")
        self.assertFalse(ok)
        self.assertEqual(reason, "incoherent")

    def test_data_intent_missing_price(self):
        """Stock response missing expected price flagged."""
        ok, reason, scores = self.ranker.validate(
            "What's AAPL?", "stock_price",
            "Here is some generic text without numbers.",
            context={"expected_price": 192.34}
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_expected_data")

    def test_data_intent_with_unavailable_ok(self):
        """Stock response saying data is unavailable is OK."""
        ok, reason, scores = self.ranker.validate(
            "What's AAPL?", "stock_price",
            "Data is currently unavailable.",
            context={"expected_price": 192.34}
        )
        self.assertTrue(ok)


class TestStats(unittest.TestCase):
    """Test aggregate statistics."""

    def test_stats_empty(self):
        ranker = ResponseRanker()
        self.assertEqual(ranker.get_stats(), {})

    def test_stats_after_scoring(self):
        ranker = ResponseRanker()
        ranker.score("Q1", "R1")
        ranker._log_score("Q1", "chat", ranker.score("Q1", "R1"))
        ranker._log_score("Q2", "chat", ranker.score("Q2", "R2"))
        stats = ranker.get_stats()
        self.assertEqual(stats["n_scored"], 2)
        self.assertIn("avg_composite", stats)


if __name__ == "__main__":
    unittest.main(verbosity=2)
