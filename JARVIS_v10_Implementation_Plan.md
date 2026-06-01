# JARVIS Ghost v10 — Implementation Plan
**Draft for Gerald's approval. No code until sign-off.**

---

## Overview

This plan details the step-by-step implementation of all 6 phases from the v10 Roadmap. Each phase builds on the previous one. Every deliverable includes file changes, test coverage, and rollback strategy.

**Total estimated effort:** 8-12 weeks (part-time evenings/weekends)
**Assumption:** You review and approve each phase before the next begins.

---

## Phase 1: Cognitive Core (Weeks 1-2)
**Goal: JARVIS understands meaning, remembers context, and plans multi-step tasks.**

### 1.1 Working Memory & Session Context
**Deliverable:** `SessionContext` class + anaphora resolution

**What changes:**
- **Modify** `jarvis_ghost_chat_v9.py` — add `self._session_context` dict to `GhostChat.__init__`
- **Create** `modules/jarvis_session_memory.py` — `SessionContext` class
  - Tracks: `last_topic`, `last_intent`, `last_entity`, `pending_clarification`, `conversation_turn_count`, `user_mood_estimate`
  - Methods: `update(topic, intent, entity)`, `resolve_anaphora(query)`, `get_context_string()`
  - Auto-decay: topics fade after 10 turns unless reinforced

**Example behavior:**
```
You: "What's Apple's stock price?"
JARVIS: "AAPL is at $200..."
You: "Research it"  <-- "it" resolves to AAPL from session context
JARVIS: "Pulling up AAPL..."  (not "I need a ticker")
```

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — integrate SessionContext before intent detection
- `detect_intent()` — accept optional `session_context` param for anaphora resolution

**Tests:**
- `test_session_memory.py` — 10 tests covering anaphora, decay, context persistence

**Rollback:** Delete `modules/jarvis_session_memory.py`, remove 3 lines from GhostChat init. Zero risk.

---

### 1.2 Semantic Intent Classifier
**Deliverable:** Hybrid classifier (keywords + embedding fallback)

**What changes:**
- **Create** `modules/jarvis_intent_v2.py` — new intent pipeline
  - Layer 1: Keep existing keyword scoring (fast, 0ms)
  - Layer 2: If score < 2.0, run `sentence-transformers/all-MiniLM-L6-v2` (22MB model)
  - Layer 3: If embedding confidence < 0.6, ask for clarification
  - Caches embedding model in RAM (one-time 1-2 second load)
  - Offline — no API calls

**Intent embeddings to train:**
Use existing `detect_intent()` keyword patterns as training data. For each intent, generate 20-30 synthetic phrases using the keywords. Compute embeddings. At runtime, cosine-similarity match.

**Example behavior:**
```
You: "How's my money doing?"
Keyword score: 0.2 (too low)
Embedding match: "stock_price" @ 0.82 confidence
JARVIS: "AAPL is at $200..." (instead of generic chat)
```

**Files to create:**
- `modules/jarvis_intent_v2.py`
- `modules/intent_training_data.json` — synthetic phrases per intent

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — replace `detect_intent()` call with hybrid pipeline

**New dependency:** `pip install sentence-transformers` (~400MB with model, one-time download)

**Tests:**
- `test_intent_v2.py` — 50+ test phrases covering edge cases, novel phrasing, ambiguity

**Rollback:** Revert one-line call in `run()`. Keyword system stays untouched.

---

### 1.3 Lightweight Planner (Multi-Step Tasks)
**Deliverable:** Rule-based task decomposer

**What changes:**
- **Create** `modules/jarvis_planner.py` — `TaskPlanner` class
  - No neural network — pure rule-based
  - Each tool module exposes a JSON schema: `{name, description, required_params, optional_params, estimated_time}`
  - Planner receives intent + query → decomposes into ordered task graph
  - Executor runs tasks sequentially, passing outputs forward

**Example:**
```
You: "Plan a trip to Tokyo"
Decomposition:
  [search_flights]  dest="Tokyo", origin=resolve_home()
  [search_hotels]   area="Shibuya", dates=flights.return_date
  [search_weather]  city="Tokyo", dates=flights.depart_date
  [speak_summary]   combine all results into spoken briefing
```

**Files to create:**
- `modules/jarvis_planner.py` — planner + executor
- `modules/tool_schemas.json` — schemas for all existing tools

**Files to modify:**
- Every handler in `jarvis_ghost_chat_v9.py` — add `@tool_schema` decorator or equivalent
- `jarvis_ghost_chat_v9.py` — add `plan_intent` handler for complex queries

**Tests:**
- `test_planner.py` — decomposition tests, parameter passing, failure recovery

**Rollback:** Disable `plan_intent` handler, fall back to existing single-intent dispatch.

---

## Phase 2: Knowledge Graph — The "Gerald Model" (Weeks 2-3)
**Goal: JARVIS remembers facts about Gerald, his preferences, his world.**

### 2.1 SQLite Knowledge Graph
**Deliverable:** `KnowledgeGraph` class with entity-relation triples

**What changes:**
- **Create** `modules/jarvis_knowledge_graph.py` — `KnowledgeGraph` class
  - SQLite backend: `entities` table, `facts` table, `fact_confidence` score
  - APIs: `learn(subject, relation, object)`, `recall(subject, relation)`, `query(subject)`, `search(query)`
  - Auto-deduplication, confidence scoring, expiration (facts older than X months get flagged)

**Schema:**
```sql
entities: id, name, type, created_at
facts: id, subject_id, relation, object_id, confidence, source, created_at, last_verified
```

**Files to create:**
- `modules/jarvis_knowledge_graph.py`
- `jarvis_knowledge.db` (auto-created)

**Tests:**
- `test_knowledge_graph.py` — CRUD, confidence, dedup, search, expiration

**Rollback:** Delete `jarvis_knowledge.db`. No other code depends on it yet.

---

### 2.2 Fact Extraction from Conversations
**Deliverable:** Nightly background thread + real-time extraction

**What changes:**
- **Modify** `jarvis_ghost_chat_v9.py` — after each turn, extract facts:
  - "I like Tesla" → (Gerald, likes, TSLA)
  - "I live in New York" → (Gerald, lives_in, "New York")
  - "Remind me to call Mom at 5" → (Gerald, has_reminder, "call Mom @ 17:00")
- **Create** `modules/jarvis_fact_extractor.py` — rule-based extractor (regex + keyword templates)
  - Handles 80% of common facts without ML
  - Unknown patterns logged for manual review

**Nightly consolidation:**
- Background thread at 3am reads conversation log
- Extracts new facts, deduplicates, updates confidence
- Archives raw log

**Files to create:**
- `modules/jarvis_fact_extractor.py`

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — call extractor after each response

**Tests:**
- `test_fact_extractor.py` — 30+ test utterances, verify correct triples

**Rollback:** Remove extractor call from `run()` loop.

---

### 2.3 Retrieval-Augmented Responses
**Deliverable:** Every handler queries the KG before responding

**What changes:**
- **Modify** all handlers in `jarvis_ghost_chat_v9.py` to query KG:
  - `handle_stock_price()` → KG: (Gerald, watches, [AAPL, TSLA]) → if no ticker given, default to watched list
  - `handle_stock_research()` → same
  - `handle_create_music()` → KG: (Gerald, prefers_genre, "jazz") → default genre
  - `handle_portfolio_advice()` → KG: (Gerald, risk_tolerance, "aggressive") → default risk
  - `handle_system_info()` → KG: (Gerald, location, "New York") → weather for NYC

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — all handlers (one-line KG query each)

**Tests:**
- Integration tests: mock KG → verify handler uses it

**Rollback:** Remove KG query lines from handlers. Falls back to existing behavior.

---

## Phase 3: Agentic Tools — MCP Servers (Weeks 3-5)
**Goal: JARVIS can search the web, read files, and use external APIs dynamically.**

### 3.1 MCP Server Infrastructure
**Deliverable:** Generic MCP client + local server launcher

**What changes:**
- **Create** `modules/jarvis_mcp_client.py` — `MCPClient` class
  - Connects to MCP servers via stdio
  - Discovers tools via `tools/list`
  - Calls tools via `tools/call`
  - Manages server lifecycle (start/stop/restart)

**Files to create:**
- `modules/jarvis_mcp_client.py`
- `.jarvis_tools/mcp_servers/` — server configuration directory

**Tests:**
- `test_mcp_client.py` — mock server, verify discovery + calling

**New dependency:** `pip install mcp` (official Python SDK)

**Rollback:** Delete MCP client module. No handlers use it yet.

---

### 3.2 Filesystem MCP Server
**Deliverable:** "Find my files", "Read this PDF", "Summarize that document"

**What changes:**
- **Create** `modules/mcp_filesystem_server.py` — local MCP server wrapping filesystem
  - Tools: `list_directory`, `read_file`, `search_files`, `read_pdf`, `read_docx`
- **Modify** `jarvis_ghost_chat_v9.py` — `handle_find_file()` enhanced with semantic search
  - "Find my tax documents" → searches Downloads + Documents for files matching "tax"
- **Create** `modules/jarvis_document_reader.py` — PDF/DOCX/TXT extraction
  - `pypdf` for PDFs, `python-docx` for Word docs

**Files to create:**
- `modules/mcp_filesystem_server.py`
- `modules/jarvis_document_reader.py`

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — `handle_find_file()`, add `handle_read_document()`

**New dependencies:** `pip install mcp pypdf python-docx`

**Tests:**
- `test_filesystem_mcp.py` — file listing, search, PDF extraction

---

### 3.3 Web Search MCP Server
**Deliverable:** Real-time web search, news, facts

**What changes:**
- **Create** `modules/mcp_web_search_server.py` — MCP server wrapping DuckDuckGo
  - Tools: `search_web(query, max_results)`, `get_news(topic)`, `get_weather(city)`
- **Modify** `jarvis_ghost_chat_v9.py` — handlers enhanced:
  - `handle_search()` → uses web search MCP (not just local)
  - `handle_stock_research()` → fetches latest news via web search
  - `handle_system_info()` → fetches real weather via web search

**Files to create:**
- `modules/mcp_web_search_server.py`

**New dependency:** `pip install duckduckgo-search`

**Tests:**
- `test_web_search_mcp.py` — search results, news, weather

---

### 3.4 Calendar & Email MCP Servers (Optional but High-Impact)
**Deliverable:** Schedule meetings, read emails, send messages

**What changes:**
- **Create** `modules/mcp_calendar_server.py` — Google Calendar / Outlook via ICS or API
- **Create** `modules/mcp_email_server.py` — Gmail / Outlook via IMAP
- **Modify** `jarvis_ghost_chat_v9.py` — add handlers:
  - `handle_calendar(query)` — "What's my day look like?", "Schedule a meeting"
  - `handle_email(query)` — "Summarize my unread emails", "Send Gerald an email"

**Files to create:**
- `modules/mcp_calendar_server.py`
- `modules/mcp_email_server.py`

**New dependencies:** `google-auth`, `google-api-python-client`, `imaplib` (built-in)

**Tests:**
- `test_calendar_mcp.py`, `test_email_mcp.py` — mock servers

**Note:** This requires Google OAuth setup (one-time). Can be deferred if complex.

---

## Phase 4: Proactive Intelligence (Weeks 5-6)
**Goal: JARVIS acts before you ask.**

### 4.1 Pattern Recognition Engine
**Deliverable:** Background thread tracking user behavior

**What changes:**
- **Create** `modules/jarvis_patterns.py` — `PatternEngine` class
  - Tracks: time-of-day patterns, day-of-week patterns, intent sequences, silence patterns
  - Confidence scoring: requires N observations before triggering
  - Configurable: `min_observations=3`, `min_confidence=0.7`

**Patterns to detect:**
- Checks stocks at 9am → trigger "market briefing" at 8:55am
- Asks for music at 2pm after 30min silence → trigger music suggestion
- Draws on weekends → trigger "feeling creative?" on Saturday morning
- Portfolio check every Friday → trigger Friday afternoon summary

**Files to create:**
- `modules/jarvis_patterns.py`

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — start pattern engine thread, log every intent with timestamp

**Tests:**
- `test_patterns.py` — synthetic time-series data, verify pattern detection

---

### 4.2 Morning & Evening Briefings
**Deliverable:** Context-aware proactive delivery

**What changes:**
- **Create** `modules/jarvis_briefings.py` — `BriefingGenerator` class
  - Morning: weather, calendar, stocks (if market open), reminders
  - Evening: portfolio summary, tomorrow's calendar, music wind-down
- **Modify** `jarvis_ghost_chat_v9.py` — trigger briefings on voice detection + time patterns

**Example:**
```
[First voice detected after 6am]
JARVIS: "Good morning, Gerald. It's 72°F and sunny. Market's up 0.3%. 
         You have a 10am meeting. Want the full briefing?"
```

**Files to create:**
- `modules/jarvis_briefings.py`

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — integrate briefing triggers

**Tests:**
- `test_briefings.py` — mock data, verify briefing content

---

### 4.3 Anomaly Alerts
**Deliverable:** Proactive notifications for unusual events

**What changes:**
- **Create** `modules/jarvis_alerts.py` — `AlertEngine` class
  - Monitors: watched stocks (price drop >5%, volume spike >3x), weather alerts
  - Polling interval: every 5 minutes for stocks, every 15 minutes for weather
  - Delivery: speaks alert when user is detected (voice activity)

**Files to create:**
- `modules/jarvis_alerts.py`

**Files to modify:**
- `jarvis_ghost_chat_v9.py` — start alert polling thread

**Tests:**
- `test_alerts.py` — mock stock data with anomalies, verify alert triggers

---

## Phase 5: Multimodal Perception (Weeks 6-7)
**Goal: JARVIS can see — screen, documents, images.**

### 5.1 Screen Reading
**Deliverable:** "What's on my screen?", "Fill out this form"

**What changes:**
- **Create** `modules/jarvis_vision.py` — `ScreenReader` class
  - `mss` for screenshots (cross-platform, fast)
  - OCR via `pytesseract` for text extraction
  - For structured data: DOM parsing if browser MCP active
- **Modify** `jarvis_ghost_chat_v9.py` — add `handle_screen_read(query)`

**Example:**
```
You: "What's on my screen?"
JARVIS: "I see a Yahoo Finance page showing TSLA at $435. There's also a 
         notification from Outlook about a meeting at 3pm."
```

**Files to create:**
- `modules/jarvis_vision.py`

**New dependencies:** `pip install mss pytesseract pillow`

**Tests:**
- `test_vision.py` — capture screenshot, verify OCR works

---

### 5.2 Document Understanding
**Deliverable:** Read PDFs, Word docs, compare contracts

**What changes:**
- Already partially covered in Phase 3.2 (`jarvis_document_reader.py`)
- **Enhance** with summarization:
  - Extract key sections (executive summary, financials, risks)
  - Compare two documents side-by-side
  - Answer questions about document content

**Files to enhance:**
- `modules/jarvis_document_reader.py` — add summarization + comparison

**Tests:**
- `test_document_reader.py` — PDF extraction, summarization accuracy

---

### 5.3 Lightweight Vision Model (Optional)
**Deliverable:** "What am I looking at?" via camera/screenshot

**What changes:**
- **Create** `modules/jarvis_vision_llm.py` — wraps Qwen2-VL-2B or similar
  - Runs locally (2B parameters, ~4GB VRAM or CPU)
  - Takes image → returns description
  - Falls back to OCR if model unavailable

**Files to create:**
- `modules/jarvis_vision_llm.py`

**New dependency:** `pip install transformers accelerate` + model download (~4GB)

**Note:** High compute cost. Can be deferred to Phase 6 or made optional.

---

## Phase 6: Self-Improvement (Weeks 7-8)
**Goal: JARVIS analyzes his own performance and gets better.**

### 6.1 Failure Analysis & Learning
**Deliverable:** Structured failure taxonomy + auto-suggestions

**What changes:**
- **Create** `modules/jarvis_learning.py` — `LearningEngine` class
  - Logs every failure: intent misclassification, missing tool, handler crash
  - Classifies: `missing_intent`, `wrong_intent`, `missing_tool`, `tool_error`, `user_negative`
  - Generates suggestions: "Add keyword 'money' to stock_price intent", "Create tool for 'flight search'"
- **Modify** `jarvis_ghost_chat_v9.py` — log every interaction outcome

**Files to create:**
- `modules/jarvis_learning.py`

**Tests:**
- `test_learning.py` — synthetic failure logs, verify classification + suggestions

---

### 6.2 Response Quality Scoring
**Deliverable:** Implicit feedback tracking

**What changes:**
- **Create** `modules/jarvis_quality.py` — `QualityTracker` class
  - Signals: "thanks" → positive, repeated question → negative, "no I meant" → negative
  - Per-intent quality score: avg over last 20 interactions
  - Adjusts response style: if verbose → negative, reduce length

**Files to create:**
- `modules/jarvis_quality.py`

**Tests:**
- `test_quality.py` — synthetic interactions, verify scoring

---

### 6.3 Dynamic Tool Generation (Advanced)
**Deliverable:** Auto-generate tool wrappers for new APIs

**What changes:**
- **Create** `modules/jarvis_auto_tools.py` — `AutoToolGenerator` class
  - Detects frequently requested but unhandled intents (from LearningEngine)
  - Searches web for relevant APIs (via web_search MCP)
  - Generates Python wrapper + schema
  - Requires user confirmation before activation
  - Sandboxed execution

**Example:**
```
[Detected 5 requests for "flight search" this week]
JARVIS: "I've noticed you ask about flights often. I found the Amadeus API.
         Shall I add flight search capability? I'll sandbox it for safety."
You: "Yes"
[Auto-generates modules/auto_generated/flight_search.py]
```

**Files to create:**
- `modules/jarvis_auto_tools.py`

**Tests:**
- `test_auto_tools.py` — mock API discovery, verify generated code compiles

**Note:** This is the most advanced feature. Can be deferred to a Phase 6.5 if needed.

---

## Integration Order (How They Connect)

```
Phase 1.1  Session Memory ──┐
Phase 1.2  Intent V2      ──┼──► Phase 1.3 Planner
Phase 1.3  Planner        ──┘
                            │
Phase 2.1  Knowledge Graph ─┤
Phase 2.2  Fact Extractor ──┼──► Phase 2.3 RAG Responses
Phase 2.3  RAG Responses  ──┘
                            │
Phase 3.1  MCP Client     ──┐
Phase 3.2  Filesystem     ──┤
Phase 3.3  Web Search     ──┼──► Phase 4 Briefings + Phase 5 Vision
Phase 3.4  Calendar/Email ──┘
                            │
Phase 4.1  Patterns       ──┐
Phase 4.2  Briefings      ──┼──► Phase 4.3 Alerts
Phase 4.3  Alerts         ──┘
                            │
Phase 5.1  Screen Read    ──┐
Phase 5.2  Documents      ──┼──► Phase 5.3 Vision LLM (optional)
                            │
Phase 6.1  Failure Log    ──┐
Phase 6.2  Quality Score  ──┼──► Phase 6.3 Auto-Tools
```

---

## Testing Strategy

Every phase includes:
1. **Unit tests** for every new module (pytest, no external dependencies)
2. **Integration tests** for handler + module interactions
3. **End-to-end tests** running in the `jarvis` conda env
4. **Rollback tests** — verify reverting is clean

Test naming convention:
- `test_<module>_<function>_<scenario>`
- Minimum 80% line coverage per new module
- All tests must pass in `jarvis` env before merge

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| `sentence-transformers` too slow on CPU | Medium | High | Cache embeddings, skip if load > 3s |
| MCP servers crash silently | Medium | Medium | Auto-restart with exponential backoff |
| Knowledge graph grows too large | Low | Medium | Auto-archive old facts, keep last 10K |
| Web search rate-limited | Medium | Medium | Cache results 5min, fallback to local |
| Screen capture triggers antivirus | Low | High | Use `mss` (legitimate library), test first |
| Vision model needs GPU | Medium | High | Make optional, fallback to OCR |

---

## Approval Request

**Gerald — please review this plan and let me know:**

1. **Does the scope feel right?** Too much? Too little?
2. **Which phases would you like to skip or defer?**
3. **Any features you want added that aren't listed?**
4. **Timeline preference?** All-in sprint vs. one phase per week?
5. **Ready to approve Phase 1?** (Working Memory + Semantic Intent)

Once approved, I'll create a milestone tracker and start Phase 1.1 with full tests.

---

*Plan version: 1.0*
*Date: 2026-05-31*
