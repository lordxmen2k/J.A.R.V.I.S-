"""
modules/jarvis_intent_v2.py
═══════════════════════════════════════════════════════════════════════════════
Hybrid Intent Classifier for JARVIS Ghost v10.

Layer 1: Keyword scoring (fast, 0ms, catches 80% of intents)
Layer 2: Sentence embeddings (semantic fallback for novel phrasing)
Layer 3: Clarification request (if confidence is too low)

Model: sentence-transformers/all-MiniLM-L6-v2 (22MB, CPU, offline)
Embedding cache: computed once, saved to disk for instant reload.
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json, os, pickle, sys, time
from pathlib import Path
from typing import Any

# ── Training phrases per intent ─────────────────────────────────────────
# Generated from keyword patterns + common natural-language variants.

_INTENT_PHRASES: dict[str, list[str]] = {
    "stock_price": [
        "What's the stock price?", "How much is it?", "What is the price?",
        "Stock price please", "Current price?", "What's it trading at?",
        "How much per share?", "What's the ticker at?", "Price check",
        "What are shares worth?", "Market price?", "Today's price?",
        "How's the stock doing?", "What's the value?", "Share value?",
        "What's AAPL at?", "How much is Tesla?", "NVDA price",
    ],
    "stock_research": [
        "Research this stock", "Analyze the company", "Deep dive",
        "Show me the chart", "Technical analysis", "Fundamentals",
        "Company profile", "Stock overview", "Investment thesis",
        "Tell me about Tesla", "What's the story with Apple?",
        "Research AAPL", "Analyze NVDA", "Pull up the stock",
    ],
    "portfolio_advice": [
        "Build me a portfolio", "How should I invest?", "Diversify my holdings",
        "Allocation advice", "Where should I put my money?",
        "Portfolio builder", "Investment strategy", "Long term plan",
        "Retirement portfolio", "Risk assessment", "How to split investments",
        "Best ETFs", "Stock picks", "Investment ideas",
    ],
    "market_overview": [
        "How's the market?", "Market summary", "What's the S&P doing?",
        "Nasdaq today", "Dow Jones", "Market sentiment", "Bullish or bearish?",
        "Market outlook", "Economic overview", "Are we in a recession?",
        "Market conditions", "Trading day summary", "Index performance",
    ],
    "financial_education": [
        "Explain options", "Teach me about dividends", "What are ETFs?",
        "How do futures work?", "Explain implied volatility", "What is DCA?",
        "Options trading basics", "Greeks explained", "Bond basics",
        "How does the stock market work?", "Financial literacy",
        "Explain short selling", "Margin trading", "Risk management",
    ],
    "trading_platform": [
        "Compare brokers", "Best trading platform", "Robinhood vs Fidelity",
        "Which broker?", "Trading app recommendation", "Platform fees",
        "Schwab review", "Etrade vs Webull", "Interactive Brokers",
        "Best for options trading", "Commission comparison",
    ],
    "options_trading": [
        "Options strategy", "Credit spread", "Debit spread", "Iron condor",
        "Bull put spread", "Bear call spread", "SPX options", "SPY options",
        "Sell premium", "Options income", "Theta decay", "Wheel strategy",
        "Cash secured put", "Covered call", "Strangle", "Straddle",
        "VIX trade", "Volatility trade", "Implied volatility crush",
        "Options entry", "When to sell options", "Best options strategy",
        "Fidelity options", "Think or swim", "Tastytrade",
        # Dashboard / workflow phrases
        "Options dashboard", "Open options dashboard", "Show options dashboard",
        "Options window", "Open options window", "Options monitor",
        "Options trading dashboard", "Launch options dashboard",
        "Show me the options dashboard", "Pull up options dashboard",
        "Start zen mode", "Stop zen mode", "End zen mode",
        "Options zen mode", "Activate zen mode", "Deactivate zen mode",
        "Fidelity options workflow", "Active trader pro options",
        "How do I place a credit spread", "Walk me through an iron condor",
    ],
    "draw": [
        "Draw something", "Sketch a picture", "Paint me a scene",
        "Make art", "Create an image", "Visualize this", "Draw a whale",
        "Sketch a cat", "Paint a landscape", "Generate artwork",
        "I want a drawing", "Can you draw?", "Illustrate",
    ],
    "create_music": [
        "Make music", "Compose a song", "Play something", "Generate music",
        "Create a melody", "Make a beat", "Write a song", "Musical piece",
        "Play jazz", "Make lo-fi", "Compose classical", "Create ambient",
        "I want to hear music", "Surprise me with a song",
    ],
    "create_recipe": [
        "What should I cook?", "Recipe idea", "What can I make?",
        "I'm hungry", "Dinner idea", "Lunch suggestion", "Breakfast recipe",
        "Cooking help", "What to eat?", "Meal plan", "Ingredient list",
        "How do I make pasta?", "Recipe for chicken", "Dessert idea",
    ],
    "search": [
        "Search for", "Look up", "Google this", "Find information",
        "What is", "Who is", "Where is", "When did", "Why does",
        "How to", "Definition of", "Meaning of", "Tell me about",
    ],
    "system_info": [
        "System status", "How's the computer?", "CPU usage", "Memory",
        "Disk space", "Network status", "Performance", "Diagnostics",
        "System health", "Computer specs", "Task manager", "Running processes",
    ],
    "maps_search": [
        "Where is", "Directions to", "Map of", "Nearby", "Closest",
        "Find a place", "Restaurant near me", "Gas station", "Pharmacy",
        "Navigate to", "How do I get to", "Location of",
    ],
    "find_file": [
        "Find my file", "Where is the document?", "Search my computer",
        "Locate file", "Open file", "Find the PDF", "Where did I save",
        "Search downloads", "Find spreadsheet", "Document location",
    ],
    "greeting": [
        "Hello", "Hi", "Hey", "Good morning", "Good afternoon",
        "Good evening", "What's up", "How are you", "How's it going",
        "Nice to see you", "Hey there", "Yo",
    ],
    "farewell": [
        "Goodbye", "Bye", "See you", "Later", "I'm done", "That's all",
        "Shut down", "Turn off", "Exit", "Quit", "Good night",
    ],
    "remember": [
        "Remember this", "Don't forget", "Save this", "Note this down",
        "Mark this", "Keep in mind", "Store this information",
    ],
    "recall": [
        "What did I say?", "What was that?", "Remind me", "Tell me again",
        "What was the name?", "I forgot", "Refresh my memory",
    ],
    "close_window": [
        "Close the window", "Close this", "Shut the window", "Dismiss",
        "Close popup", "Close tab", "Get rid of this window",
    ],
    "mute": [
        "Be quiet", "Shut up", "Mute", "Go silent", "Quiet mode",
        "Stop talking", "Silence", "Hold on", "Pause",
    ],
    "unmute": [
        "Unmute", "I'm back", "Talk to me", "Speak", "Resume",
        "You there?", "Jarvis", "Hey Jarvis", "Wake up",
    ],
    "hobby_list": [
        "What are your hobbies?", "What do you like?", "Your interests",
        "Free time activities", "Pastimes", "What do you enjoy?",
    ],
    "book_read": [
        "What are you reading?", "Book recommendation", "Good book?",
        "Reading list", "Literature", "Novel suggestion", "What to read",
    ],
    "security_advice": [
        "Security check", "Am I safe?", "Vulnerability scan",
        "Security audit", "Is my system secure?", "Threat assessment",
    ],
    "security_fix": [
        "Fix security", "Apply patch", "Fix vulnerability", "Secure my system",
        "Run fixes", "Patch now", "Remediate",
    ],
    "yes": [
        "Yes", "Yeah", "Sure", "Go ahead", "Do it", "Confirm",
        "Absolutely", "Correct", "That's right", "Proceed",
    ],
    "no": [
        "No", "Nope", "Cancel", "Abort", "Don't", "Stop",
        "Never mind", "Forget it", "Skip", "Pass",
    ],
    "chat": [
        "How are you?", "What's new?", "Tell me something", "Random thought",
        "Chat with me", "Conversation", "Talk to me", "Bored",
        "What's on your mind?", "Any thoughts?", "What's the vibe?",
    ],

    # v13: Action intents
    "web_search": [
        "Search the web for", "Look up online", "Find on the internet",
        "Google this", "Search for", "What's the price of", "Compare prices",
        "Best deal on", "Where can I buy", "Find me a",
    ],
    "check_status": [
        "Check my flight", "Track my package", "Order status",
        "Is my flight on time", "Where is my delivery", "Package tracking",
        "Check status of", "What's the status",
    ],
    "check_email": [
        "Check my email", "Any new emails", "Unread messages",
        "What's in my inbox", "Email summary", "Do I have mail",
    ],
    "draft_email": [
        "Draft an email", "Write a reply to", "Email response",
        "Compose a message", "Reply to client", "Send a note",
    ],
    "suggest_meeting": [
        "When should we meet", "Suggest a meeting time", "Schedule a call",
        "Find a time slot", "Meeting availability", "Book a meeting",
    ],
    "send_sms": [
        "Send a text", "Text message", "SMS alert",
        "Send notification", "Alert me via text",
    ],
    "find_price": [
        "Find the best price", "Price comparison", "Cheapest option",
        "How much does it cost", "Cost comparison", "Best deal",
    ],
    "book_appointment": [
        "Book a table", "Make a reservation", "Schedule an appointment",
        "Book me", "Reserve a table", "Set up a meeting",
    ],
    "screen_read": [
        "What's on my screen", "Read this page", "Analyze this website",
        "What's this say", "Read the error", "Summarize this chart",
    ],
    "morning_briefing": [
        "Morning briefing", "Daily briefing", "What's happening today",
        "Start my day", "Brief me", "News summary", "Daily update",
    ],
    "check_alerts": [
        "Any alerts", "What's urgent", "Any notifications",
        "Check alerts", "Proactive alerts", "What's happening",
    ],
    # Phase 5 — Project + Reflection
    "create_project": [
        "I want to learn", "Start a project", "Set a goal",
        "I want to get better at", "Help me learn", "Track my progress",
    ],
    "check_in_project": [
        "I finished", "I completed", "Check in", "Update my progress",
        "I did my drill", "I practiced today",
    ],
    "project_status": [
        "How is my project going", "Project status", "Am I on track",
        "What's my progress", "Milestone status",
    ],
    "generate_drills": [
        "Give me drills", "Practice exercises", "Daily drill",
        "What should I practice", "Generate exercises",
    ],
    "reflect": [
        "Double check that", "Is that correct", "Verify what you said",
        "Fact check", "Are you sure",
    ],
}


# ── Classifier implementation ───────────────────────────────────────────

class HybridIntentClassifier:
    """Three-layer intent classifier: keywords → embeddings → clarify."""

    def __init__(self, keyword_detector, cache_dir: str | Path | None = None):
        self.keyword_detector = keyword_detector  # existing detect_intent function
        self._model = None
        self._intent_embeddings: dict[str, Any] = {}  # intent -> list of vectors
        self._cache_path: Path | None = None

        if cache_dir is None:
            cache_dir = Path(__file__).parent.parent / ".jarvis_tools" / "intent_cache"
        self._cache_path = Path(cache_dir)
        self._cache_path.mkdir(parents=True, exist_ok=True)

    # ── Model loading (lazy, one-time) ──────────────────────────────────

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
            print("  [IntentV2] Loading embedding model...", flush=True)
            self._model = SentenceTransformer("all-MiniLM-L6-v2")
            print("  [IntentV2] Model loaded.", flush=True)
        except Exception as e:
            print(f"  [IntentV2] Model load failed: {e}", flush=True)
            self._model = False  # sentinel: unavailable
        return self._model

    # ── Embedding cache ─────────────────────────────────────────────────

    def _build_cache(self) -> None:
        """Pre-compute intent embeddings once, save to disk."""
        model = self._load_model()
        if model is False:
            return

        cache_file = self._cache_path / "intent_embeddings.pkl"
        if cache_file.exists():
            try:
                with open(cache_file, "rb") as f:
                    self._intent_embeddings = pickle.load(f)
                print("  [IntentV2] Loaded embeddings from cache.", flush=True)
                return
            except Exception:
                pass

        print("  [IntentV2] Building intent embeddings...", flush=True)
        for intent, phrases in _INTENT_PHRASES.items():
            vectors = model.encode(phrases, convert_to_numpy=True, show_progress_bar=False)
            self._intent_embeddings[intent] = vectors

        with open(cache_file, "wb") as f:
            pickle.dump(self._intent_embeddings, f)
        print("  [IntentV2] Embeddings cached.", flush=True)

    # ── Embedding match ─────────────────────────────────────────────────

    def _embedding_match(self, text: str) -> dict:
        """Compare text embedding against all intent embeddings."""
        model = self._load_model()
        if model is False or not self._intent_embeddings:
            return {"intent": "chat", "confidence": 0.0, "best_guess": None}

        import numpy as np
        text_vec = model.encode([text], convert_to_numpy=True, show_progress_bar=False)[0]

        best_intent = "chat"
        best_score = -1.0
        scores = {}

        for intent, vectors in self._intent_embeddings.items():
            # Cosine similarity = dot product of normalized vectors
            sims = np.dot(vectors, text_vec) / (
                np.linalg.norm(vectors, axis=1) * np.linalg.norm(text_vec) + 1e-9
            )
            max_sim = float(np.max(sims))
            scores[intent] = max_sim
            if max_sim > best_score:
                best_score = max_sim
                best_intent = intent

        return {
            "intent": best_intent,
            "confidence": best_score,
            "scores": scores,
            "best_guess": best_intent if best_score >= 0.5 else None,
        }

    # ── Public classify ─────────────────────────────────────────────────

    def classify(self, text: str, session_context=None) -> dict:
        """
        Three-layer classification:
          1. Keywords (fast path)
          2. Embeddings (semantic fallback)
          3. Clarification (low confidence)
        Returns dict: {intent, query, confidence, source, suggestion?}
        """
        # ── Layer 1: Keywords ──
        kw_result = self.keyword_detector(text)
        kw_intent = kw_result.get("intent", "chat")
        kw_query = kw_result.get("query", text)

        # Fast-path exact matches bypass embedding
        if kw_intent in ("yes", "no", "mute", "unmute", "close_window", "greeting", "farewell"):
            return {"intent": kw_intent, "query": kw_query, "confidence": 1.0, "source": "keyword"}

        # If keyword score was strong enough (detect_intent already did weighted scoring)
        # we trust it. The threshold in detect_intent is 3.0 for most intents.
        # For finance, we also check if a ticker symbol is present.
        if kw_intent != "chat":
            return {"intent": kw_intent, "query": kw_query, "confidence": 0.85, "source": "keyword"}

        # ── Layer 2: Embeddings ──
        if self._model is None and self._cache_path:
            self._build_cache()

        emb = self._embedding_match(text)
        emb_conf = emb["confidence"]
        emb_intent = emb["intent"]

        # Boost confidence for exact phrase matches in training data
        text_lower = text.lower().strip()
        for intent, phrases in _INTENT_PHRASES.items():
            for p in phrases:
                if p.lower() == text_lower:
                    emb_conf = max(emb_conf, 0.95)
                    emb_intent = intent
                    break

        # Finance-specific boost: if text contains a ticker symbol
        # and embedding says finance → high confidence
        if emb_intent in ("stock_price", "stock_research") and emb_conf >= 0.45:
            # Quick ticker check
            try:
                from jarvis_ghost_chat_v9 import extract_ticker
            except ImportError:
                import sys, os
                sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
                from jarvis_ghost_chat_v9 import extract_ticker
            if extract_ticker(text):
                emb_conf = max(emb_conf, 0.75)

        if emb_conf >= 0.55:
            return {"intent": emb_intent, "query": text, "confidence": emb_conf, "source": "embedding"}

        # ── Layer 3: Clarification ──
        suggestion = emb.get("best_guess")
        if suggestion and suggestion != "chat":
            return {
                "intent": "clarify",
                "query": text,
                "confidence": emb_conf,
                "source": "embedding",
                "suggestion": suggestion,
            }

        # Fallback to chat
        return {"intent": "chat", "query": text, "confidence": emb_conf, "source": "fallback"}


# ── Singleton ───────────────────────────────────────────────────────────

_classifier: HybridIntentClassifier | None = None


def get_classifier(keyword_detector) -> HybridIntentClassifier:
    global _classifier
    if _classifier is None:
        _classifier = HybridIntentClassifier(keyword_detector)
    return _classifier
