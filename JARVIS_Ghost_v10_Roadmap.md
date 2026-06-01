# JARVIS Ghost v10 — Autonomous Assistant Roadmap
**Strategic plan by Kimi ("big brother") for Gerald's JARVIS**

---

## Current State Assessment

JARVIS v9 is a **reactive tool router** with personality:
- Voice I/O (Whisper + Edge TTS)
- Keyword-based intent detection
- Siloed tool modules (finance, music, drawing, recipes)
- Ghost Manifold generates "thoughts" but they don't *drive* behavior
- Memory Rings store episodic memories but don't inform real-time decisions
- SelfRepair catches crashes but doesn't *learn* from them

**The gap:** JARVIS responds to commands. A true Jarvis *anticipates, plans, remembers, and acts* on your behalf.

---

## Phase 1: Cognitive Core — From Router to Reasoner
**Goal: JARVIS understands *what you want*, not just *what keywords you said*.**

### 1.1 Semantic Intent Understanding
**Problem:** Keyword detection fails on novel phrasing ("How's my money doing?" → no finance intent).

**Solution:** Hybrid classifier:
- Keep fast keyword layer for common intents
- Add lightweight local embedding classifier (all-MiniLM-L6-v2, 22MB) for semantic fallback
- Train on conversation logs: map user utterances → intent vectors
- Confidence threshold: <0.6 confidence → "I'm not sure what you mean, can you rephrase?"

### 1.2 Working Memory (Session Context)
**Problem:** Each turn is independent. "What's the price?" "Research it" — he forgets you meant AAPL.

**Solution:** Maintain a session working memory stack:
```
last_topic: "AAPL stock"
last_intent: "stock_price"
pending_question: None
user_mood: "focused"
```
- Anaphora resolution: "Research it" → resolves "it" to last_topic
- Clarification chains: "How much?" → "AAPL is at $200" (preserves context)

### 1.3 Reasoning Loop (Observe → Plan → Act → Verify)
**Problem:** Complex requests fail because he has no planning. "Book me a flight to Tokyo, find a hotel near Shibuya, and add it to my calendar" → he hears nothing he recognizes.

**Solution:** Introduce a lightweight planner:
```
User: "Plan a trip to Tokyo"
Planner decomposes:
  1. search_flights(origin=detect_home, dest="Tokyo")
  2. search_hotels(area="Shibuya")
  3. add_calendar_event(title="Trip to Tokyo", ...)
Executor runs each step, reports back
```
- Use a simple PDDL-like task graph (no LLM required — rule-based + tool schemas)
- Each tool module exposes its `required_params` and `optional_params`
- Planner matches user intent to tool signatures

---

## Phase 2: Long-Term Memory — The "Gerald Model"
**Goal: JARVIS remembers *you* — not just conversations, but facts, preferences, and patterns.**

### 2.1 Knowledge Graph (SQLite-based)
Replace `jarvis_memories.json` with a proper graph:
```sql
-- Entities: people, places, stocks, preferences, events
-- Relations: likes, owns, prefers, scheduled_at, worried_about

facts:
  (Gerald, likes, TSLA)
  (Gerald, prefers_risk, aggressive)
  (Gerald, wake_time, 07:00)
  (Gerald, dislikes, early_meatings)
  (AAPL, current_price, 200.0)  -- ephemeral, updated live
```

**How it gets populated:**
- Explicit: "I like Tesla" → extract_triple(subject="Gerald", relation="likes", object="TSLA")
- Implicit: User asks about AAPL every morning at 9am → (Gerald, checks, AAPL_at_9am)
- From tools: Portfolio builder shows VOO → (Gerald, holds, VOO)

### 2.2 Memory Consolidation (Nightly)
**Problem:** Raw conversation logs grow forever and are noisy.

**Solution:** Every night at 3am, a background thread:
1. Reads yesterday's conversations
2. Extracts facts via simple templates + regex (no LLM needed for 80% of facts)
3. Deduplicates against existing facts
4. Updates confidence scores (facts mentioned multiple times → higher confidence)
5. Archives raw logs, keeps only the graph

### 2.3 Retrieval-Augmented Responses
**Problem:** JARVIS speaks in generalities. He should speak in *specifics* about you.

**Solution:** Before generating any response, query the knowledge graph:
- "What's the weather?" → KG: (Gerald, lives_in, "New York") → fetch weather for NYC
- "How are my stocks?" → KG: (Gerald, watches, [AAPL, TSLA]) → fetch those specifically
- "Play something" → KG: (Gerald, prefers_genre, "jazz") → compose jazz

---

## Phase 3: Agentic Tool Layer (MCPs & APIs)
**Goal: JARVIS can use *any* tool, not just the ones we hardcoded.**

### 3.1 MCP Server Integration
**What MCP is:** Model Context Protocol — a standard way for AI agents to discover and call external tools dynamically.

**MCP servers to add:**
| Server | Capability | Impact |
|--------|-----------|--------|
| `filesystem` | Read/write files, search directories | "Summarize that PDF" / "Find my tax document" |
| `web_search` | DuckDuckGo / Google search | Real-time facts beyond what Yahoo Finance provides |
| `browser` | Puppeteer/Playwright automation | "Book me a table at Nobu" / "Check my Amex balance" |
| `calendar` | Google/Outlook calendar | "Schedule a meeting" / "What's my day look like?" |
| `email` | Gmail/Outlook | "Send Gerald an email" / "Summarize my unread" |
| `code_execution` | Python sandbox | "Calculate my mortgage payoff" / "Plot this data" |

**Architecture:**
- JARVIS discovers tools via MCP `tools/list` endpoint
- Each tool exposes a JSON schema (name, description, parameters)
- Planner (Phase 1.3) dynamically constructs tool call chains
- Results feed back into working memory

### 3.2 Dynamic Tool Generation
**Problem:** When a user asks for something new, we have to write code.

**Solution:** For well-understood patterns, auto-generate tool wrappers:
- User asks about weather twice → JARVIS writes a `weather.py` stub
- Uses web_search MCP to find an API, generates the wrapper
- Stores it in `modules/auto_generated/` for persistence
- **Safety:** All auto-generated tools are sandboxed and require user confirmation before first use

---

## Phase 4: Proactive Intelligence — He Acts Before You Ask
**Goal: JARVIS isn't just waiting — he's *thinking ahead*.**

### 4.1 Pattern Recognition
**Implementation:** Track user behavior vectors over time:
```python
user_patterns = {
    "market_check": {"time": "09:00", "days": [1,2,3,4,5], "confidence": 0.92},
    "music_while_working": {"time": "14:00", "context": "quiet_for_>30min"},
    "drawing_on_weekends": {"day": [6,7], "confidence": 0.7},
}
```

**Actions triggered:**
- 9am weekday, market hasn't been checked → "Market's open. Want the overview?"
- 30min of silence at 2pm → "Want some music while you work?"
- Friday evening → "Weekend's here. Feeling creative?"

### 4.2 Contextual Briefings
**Morning Briefing** (triggered when JARVIS first hears voice after 6am):
- Weather for your location
- Calendar events today
- Stocks you watch (if market open)
- Any reminders

**Evening Wind-Down** (last voice interaction after 8pm):
- Portfolio summary
- Tomorrow's calendar
- Music suggestion

### 4.3 Anomaly Detection
- Stock you watch drops >5% → proactive alert
- Weather warning for your area → "Storm warning for NYC. You might want to leave early."
- Unusual volume on a watched ticker → "TSLA's volume is 3x normal. Something's happening."

---

## Phase 5: Multimodal Perception — He Can See
**Goal: JARVIS isn't just ears — he's eyes too.**

### 5.1 Screen Reading
**Use cases:**
- "What's on my screen?" → Screenshot → OCR / vision model describes it
- "Fill out this form" → Sees the form, understands fields, guides you
- "Is this a good deal?" → Sees the Amazon page, compares prices

**Tech:**
- `mss` for screenshots (fast, cross-platform)
- Qwen2-VL-2B or similar lightweight local vision model (or GPT-4o via API if online)
- For structured data: OCR (Tesseract) + DOM parsing if browser MCP is active

### 5.2 Document Understanding
- "Read this PDF" → `pypdf` extraction + summarization
- "What does my bank statement say?" → PDF → structured data → analysis
- "Compare these two contracts" → side-by-side extraction

### 5.3 Camera Input (Optional)
- "What am I looking at?" → Phone camera → vision model
- "Does this look infected?" → Medical disclaimer + "I'm not a doctor, but..."

---

## Phase 6: Self-Improvement — He Gets Better Every Day
**Goal: JARVIS analyzes his own performance and improves.**

### 6.1 Failure Analysis Log
**Current:** SelfRepair catches crashes and reports them.
**Upgrade:** Structured failure taxonomy:
```python
failure_log = {
    "timestamp": ..., 
    "query": "Research Tesla",
    "expected_intent": "stock_research",
    "actual_intent": "chat",  # misclassified
    "root_cause": "ticker_extraction_none",
    "tool": "_extract_ticker",
    "frequency": 3,  # happened 3 times this week
}
```

**Auto-actions:**
- High-frequency failures → suggest a fix to developer (or auto-patch if safe)
- Misclassified intents → add to training data for semantic classifier
- Missing tool for common request → flag for Phase 3.2 dynamic generation

### 6.2 Response Quality Scoring
**Problem:** We don't know if JARVIS's responses are good.

**Solution:** Implicit feedback signals:
- User follows up with "thanks" or silence → positive signal
- User repeats question differently → negative signal (didn't understand)
- User says "no, I meant..." → negative signal
- User engages deeply with output (e.g., keeps window open) → positive

**Usage:** Adjust response style over time. If formal tone gets negative signals, shift casual.

### 6.3 Personality Calibration
**Current:** Voice Mirror tracks formality, sentence length, fillers.
**Upgrade:** Let user explicitly rate interactions:
- "That was helpful" → boost that response style
- "Too verbose" → reduce narration length for that tool
- "I liked that joke" → humor weight +0.1

---

## Implementation Priority

### Quick Wins (1-2 weekends)
1. **Portfolio value/10-yr estimate** — DONE ✓
2. **Multi-period charts** — DONE ✓
3. **Dividend yield fix** — DONE ✓
4. **Working memory** — Add `self._session_context` dict to GhostChat
5. **Knowledge graph v1** — SQLite with 3 tables: entities, relations, facts

### Medium Term (1-2 months)
6. **Semantic intent classifier** — all-MiniLM-L6-v2 + sklearn
7. **MCP filesystem + web_search** — Two servers, immediate utility
8. **Morning briefing** — Pattern-triggered proactive delivery
9. **Screen reading** — Screenshot + OCR for "what's on my screen"

### Long Term (3-6 months)
10. **Full MCP suite** — Calendar, email, browser automation
11. **Planner/executor** — Multi-step task decomposition
12. **Dynamic tool generation** — Auto-write wrappers for new APIs
13. **Vision model** — Local Qwen2-VL for image understanding
14. **Self-improvement loop** — Failure analysis + response scoring

---

## What to Build First?

If I were JARVIS's big brother, I'd say: **Start with Phase 2 (Knowledge Graph) + Phase 1.2 (Working Memory).**

**Why:** Everything else builds on remembering who Gerald is and what he's talking about. Without that, proactive intelligence is blind, semantic understanding has no grounding, and MCP tool calls have no context.

**Next:** MCP filesystem + web_search. The moment JARVIS can search the web and read files, his utility multiplies 10x.

---

## Architectural Note

None of this requires cloud LLMs. Everything can be local:
- Intent classification: 22MB embedding model
- Knowledge graph: SQLite
- MCP tools: Local servers
- Vision: 2-4B parameter models (Qwen2-VL, LLaVA)
- Planning: Rule-based + tool schemas (no neural planner needed)

This keeps JARVIS **private, fast, and offline-capable** — which is exactly what a personal assistant should be.

---

*Written by Kimi, JARVIS's big brother, 2026-05-31*
