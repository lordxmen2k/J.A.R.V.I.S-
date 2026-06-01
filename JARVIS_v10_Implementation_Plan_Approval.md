# JARVIS Ghost v10 — Implementation Plan for Approval
**Prepared by Kimi | Date: 2026-05-31**
**Status: PENDING GERALD'S APPROVAL**
**Rule: NO CODE will be written until Gerald explicitly approves this plan.**

---

## Executive Summary

This document is a binding implementation plan. It specifies exactly what will be built, in what order, which files will be created or modified, what dependencies will be added, and what tests will be written. 

**Your role:** Read each phase. Approve, reject, or request changes. Once approved, I will build exactly what is specified — nothing more, nothing less.

**Estimated total time:** 6-8 weeks (part-time evenings/weekends)
**Estimated new files:** 18-22 modules
**Estimated test files:** 12-15 test suites
**Estimated lines of code:** ~4,000-6,000

---

## Architecture Principle

**Every new feature must be:**
1. **Tested** before merge (pytest, run in `jarvis` conda env)
2. **Sandboxed** (failure in new code cannot crash the voice loop)
3. **Reversible** (delete file + revert 3 lines = back to v9)
4. **Offline-capable** (no cloud LLM required for core features)

---

## PHASE 1: COGNITIVE CORE (Weeks 1-2)
**Goal: JARVIS understands *what you mean*, not just *what keywords you said*.**

---

### 1.1 WORKING MEMORY & SESSION CONTEXT

**What it does:**
- Remembers the last 10 conversation turns
- Resolves pronouns: "Research *it*" → knows you mean the last stock mentioned
- Tracks pending clarifications: "Which stock?" → remembers you were asking about Apple
- Auto-decays old topics (fade after 10 turns unless reinforced)

**New file:** `modules/jarvis_session_memory.py`
```python
class SessionContext:
    def __init__(self, max_turns=10):
        self.turns = []  # [(timestamp, user_text, intent, entity)]
        self.last_topic = None
        self.last_entity = None
        self.pending_question = None
    
    def record(self, user_text, intent, entity=None):
        # Add turn, trim to max_turns
    
    def resolve_anaphora(self, query):
        # "it" / "them" / "that" → resolve to last_entity
        # "How much?" → resolve to last_topic
    
    def get_context_string(self):
        # Returns "(talking about TSLA, last intent was stock_price)"
```

**Modify:** `jarvis_ghost_chat_v9.py`
- Add `self._session = SessionContext()` in `GhostChat.__init__`
- Before `detect_intent(text)`, run: `text = self._session.resolve_anaphora(text)`
- After handler returns, call: `self._session.record(text, intent, entity)`

**Test file:** `test_session_memory.py` (8-10 tests)
- `test_resolve_it_to_last_stock()`
- `test_resolve_how_much_to_last_topic()`
- `test_decay_after_10_turns()`
- `test_no_match_returns_original()`

**Dependency:** None. Pure Python.

**Rollback:** Delete `modules/jarvis_session_memory.py`, remove 2 lines from `GhostChat`.

---

### 1.2 SEMANTIC INTENT CLASSIFIER

**What it does:**
- Keyword scoring (existing) runs first — 0ms, catches 80% of intents
- If keyword score < 2.0, falls back to sentence embeddings
- Embedding model: `sentence-transformers/all-MiniLM-L6-v2` (22MB, runs locally on CPU)
- If embedding confidence < 0.6, asks for clarification instead of guessing

**New file:** `modules/jarvis_intent_v2.py`
```python
class HybridIntentClassifier:
    def __init__(self):
        self.keyword_detector = ExistingDetectIntent  # keep current
        self.embedding_model = None  # lazy-load on first use
        self.intent_embeddings = {}  # pre-computed from keyword patterns
    
    def classify(self, text, session_context=None):
        # Layer 1: keywords
        kw_result = self.keyword_detector(text)
        if kw_result.score >= 2.0:
            return kw_result
        
        # Layer 2: embeddings
        self._load_model_if_needed()
        emb_result = self._embedding_match(text)
        if emb_result.confidence >= 0.6:
            return emb_result
        
        # Layer 3: clarification
        return {"intent": "clarify", "query": text, "suggestion": emb_result.best_guess}
```

**Training data:** Auto-generated from existing `detect_intent()` keyword patterns. For each intent, generate 20-30 synthetic phrases (e.g., "stock_price" → "What's the price?", "How much is it?", "Stock price please", "Current value?"). Compute embeddings once, cache to disk.

**Modify:** `jarvis_ghost_chat_v9.py`
- Replace `detect_intent(text)` call with `self._classifier.classify(text, self._session)`

**Test file:** `test_intent_v2.py` (15-20 tests)
- `test_keyword_fast_path()` — verify keywords still work instantly
- `test_embedding_fallback_novel_phrase()` — "How's my money doing?" → stock_price
- `test_low_confidence_asks_clarification()` — gibberish → clarify intent
- `test_model_loads_only_once()` — lazy-load verified

**New dependency:** `pip install sentence-transformers` (~400MB one-time download, 22MB model)

**Rollback:** Revert one line in `run()` — call old `detect_intent()` instead.

---

### 1.3 LIGHTWEIGHT PLANNER (Multi-Step Tasks)

**What it does:**
- Breaks complex requests into ordered steps
- Pure rule-based — no neural network
- Each tool exposes its parameters; planner matches intent to tool signatures

**Example:**
```
You: "Plan a trip to Tokyo"
→ Planner sees no single tool handles "trip planning"
→ Decomposes:
  Step 1: [search_web] "flights to Tokyo"
  Step 2: [search_web] "hotels near Shibuya Tokyo"
  Step 3: [search_web] "Tokyo weather"
  Step 4: [speak] combine results into briefing
→ Executes sequentially, passes outputs forward
```

**New file:** `modules/jarvis_planner.py`
```python
class TaskPlanner:
    def __init__(self, tool_registry):
        self.tools = tool_registry  # dict of available tools + schemas
    
    def plan(self, intent, query, session_context):
        # Check if single tool handles it
        if intent in self.tools:
            return [self.tools[intent]]
        
        # Check for compound patterns
        if intent == "plan_trip":
            return [
                {"tool": "search_web", "params": {"query": f"flights to {destination}"}},
                {"tool": "search_web", "params": {"query": f"hotels {destination}"}},
                {"tool": "speak_summary", "params": {"sources": ["flights", "hotels"]}},
            ]
    
    def execute(self, plan):
        # Run each step, collect results
```

**New file:** `modules/tool_schemas.json`
```json
{
  "stock_price": {
    "description": "Get current stock price",
    "required_params": ["ticker"],
    "optional_params": [],
    "handler": "handle_stock_price"
  },
  "stock_research": {
    "description": "Full stock research dashboard",
    "required_params": ["ticker"],
    "optional_params": ["include_news", "include_charts"],
    "handler": "handle_stock_research"
  }
}
```

**Modify:** `jarvis_ghost_chat_v9.py`
- Add `plan_intent` handler in `run()` dispatch loop
- Add `@tool_schema` decorators (or dict mapping) to existing handlers

**Test file:** `test_planner.py` (8-10 tests)
- `test_single_tool_no_planning()` — "Stock price AAPL" → direct dispatch
- `test_compound_trip_planning()` — "Plan a trip" → 3-step plan
- `test_step_failure_recovery()` — step 2 fails → report partial results
- `test_output_forwarding()` — step 1 result passed to step 2

**Dependency:** None. Pure Python + JSON.

**Rollback:** Remove `plan_intent` from dispatch loop. Falls back to single-intent.

---

## PHASE 1 APPROVAL CHECKPOINT

**Gerald — before proceeding to Phase 2, please confirm:**

- [ ] **1.1 Session Memory** — Approve / Reject / Modify
- [ ] **1.2 Semantic Intent** — Approve / Reject / Modify  
- [ ] **1.3 Planner** — Approve / Reject / Modify

If all approved, I will build Phase 1 in order (1.1 → 1.2 → 1.3) with tests for each before moving to the next.

---

## PHASE 2: KNOWLEDGE GRAPH (Week 3)
**Goal: JARVIS remembers *Gerald* — what he likes, owns, does, when.**

---

### 2.1 SQLITE KNOWLEDGE GRAPH

**What it does:**
- Stores facts as (subject, relation, object) triples with confidence scores
- Queryable: "What stocks does Gerald watch?" → [AAPL, TSLA]
- Auto-deduplicates, expires old facts

**New file:** `modules/jarvis_knowledge_graph.py`
```python
class KnowledgeGraph:
    def __init__(self, db_path="jarvis_knowledge.db"):
        self.conn = sqlite3.connect(db_path)
        self._init_tables()
    
    def learn(self, subject, relation, obj, source="conversation", confidence=0.8):
        # Insert or update fact
    
    def recall(self, subject, relation):
        # Return list of (object, confidence)
    
    def query(self, subject):
        # Return all facts about subject
    
    def search(self, text):
        # Fuzzy search across all facts
```

**Schema:**
```sql
entities(id INTEGER PRIMARY KEY, name TEXT UNIQUE, type TEXT, created_at TIMESTAMP)
facts(id INTEGER PRIMARY KEY, subject_id INTEGER, relation TEXT, 
      object_id INTEGER, confidence REAL, source TEXT, created_at TIMESTAMP, 
      last_verified TIMESTAMP, FOREIGN KEY(subject_id) REFERENCES entities(id))
```

**Test file:** `test_knowledge_graph.py` (10 tests)
- `test_learn_and_recall()`
- `test_deduplication()`
- `test_confidence_update()`
- `test_search_fuzzy()`

**Dependency:** `sqlite3` (built-in)

**Rollback:** Delete `jarvis_knowledge.db`.

---

### 2.2 FACT EXTRACTION

**What it does:**
- After every conversation turn, extracts facts and stores them in KG
- Rule-based (regex + templates) — no ML required for common patterns

**New file:** `modules/jarvis_fact_extractor.py`
```python
class FactExtractor:
    def extract(self, user_text, intent, response):
        facts = []
        # Pattern: "I like/love/hate/prefer X"
        # Pattern: "I live in/am from X"
        # Pattern: "I work at/for X"
        # Pattern: "Remind me to X at Y"
        return facts
```

**Modify:** `jarvis_ghost_chat_v9.py`
- After handler returns, call `self._kg.learn_batch(extractor.extract(text, intent, resp))`

**Test file:** `test_fact_extractor.py` (12 tests)
- `test_extract_like()` — "I like Tesla" → (Gerald, likes, TSLA)
- `test_extract_location()` — "I live in NYC" → (Gerald, lives_in, "New York")
- `test_extract_reminder()` — "Remind me to call Mom" → (Gerald, reminder, "call Mom")

**Dependency:** None.

---

### 2.3 RETRIEVAL-AUGMENTED RESPONSES

**What it does:**
- Every handler queries KG before responding
- No ticker specified? Check KG for watched stocks
- No genre specified? Check KG for preferred genre

**Modify:** Existing handlers in `jarvis_ghost_chat_v9.py`
- `handle_stock_price()` → if no ticker: `watched = kg.recall("Gerald", "watches")`, prompt for which one
- `handle_create_music()` → if no genre: `preferred = kg.recall("Gerald", "prefers_genre")`
- `handle_stock_research()` → same pattern

**Test file:** `test_kg_integration.py` (6 tests)
- `test_stock_price_uses_watched_list()`
- `test_music_uses_preferred_genre()`

**Rollback:** Remove KG query lines from handlers.

---

## PHASE 2 APPROVAL CHECKPOINT

- [ ] **2.1 Knowledge Graph** — Approve / Reject / Modify
- [ ] **2.2 Fact Extraction** — Approve / Reject / Modify
- [ ] **2.3 RAG Responses** — Approve / Reject / Modify

---

## PHASE 3: MCP TOOL SERVERS (Weeks 4-5)
**Goal: JARVIS can search the web, read files, and use external APIs.**

---

### 3.1 MCP CLIENT INFRASTRUCTURE

**What it does:**
- Generic MCP client that discovers and calls tools from any MCP server
- Manages server lifecycle (start/stop/auto-restart)

**New file:** `modules/jarvis_mcp_client.py`
```python
class MCPClient:
    def __init__(self, server_configs):
        self.servers = {}
    
    def start_server(self, name, command, args):
        # Launch MCP server as subprocess
    
    def list_tools(self, server_name):
        # Call tools/list
    
    def call_tool(self, server_name, tool_name, params):
        # Call tools/call
```

**Test file:** `test_mcp_client.py` (6 tests)

**New dependency:** `pip install mcp`

---

### 3.2 FILESYSTEM MCP SERVER

**What it does:**
- "Find my files" → search Downloads, Documents for filename/content
- "Read this PDF" → extract text from PDF
- "Summarize that document" → extract + summarize

**New files:**
- `modules/mcp_filesystem_server.py` — MCP server wrapping filesystem
- `modules/jarvis_document_reader.py` — PDF/DOCX/TXT extraction

**Tools exposed:**
- `list_directory(path)`
- `search_files(query, paths)`
- `read_file(path)`
- `read_pdf(path)`
- `summarize_document(path)`

**New dependencies:** `pip install pypdf python-docx`

**Test file:** `test_filesystem_mcp.py` (8 tests)

---

### 3.3 WEB SEARCH MCP SERVER

**What it does:**
- "What's the latest on the Fed?" → DuckDuckGo search → spoken summary
- "How's the weather?" → weather search for user's location
- Enhances all existing handlers with real-time data

**New file:** `modules/mcp_web_search_server.py`

**Tools exposed:**
- `search_web(query, max_results=5)`
- `get_news(topic, max_results=3)`
- `get_weather(city)`

**New dependency:** `pip install duckduckgo-search`

**Test file:** `test_web_search_mcp.py` (6 tests)

---

### 3.4 CALENDAR & EMAIL MCP SERVERS (OPTIONAL)

**What it does:**
- "What's my day look like?" → read Google/Outlook calendar
- "Send Gerald an email" → compose + send via Gmail

**New files:**
- `modules/mcp_calendar_server.py`
- `modules/mcp_email_server.py`

**Note:** Requires Google OAuth setup (one-time, ~30 minutes). Can be deferred.

---

## PHASE 3 APPROVAL CHECKPOINT

- [ ] **3.1 MCP Client** — Approve / Reject / Modify
- [ ] **3.2 Filesystem** — Approve / Reject / Modify
- [ ] **3.3 Web Search** — Approve / Reject / Modify
- [ ] **3.4 Calendar/Email** — Approve / Reject / Defer

---

## PHASE 4: PROACTIVE INTELLIGENCE (Week 6)
**Goal: JARVIS acts *before* you ask.**

---

### 4.1 PATTERN RECOGNITION ENGINE

**What it does:**
- Tracks when you do things (time, day, intent sequence)
- Detects patterns: "Checks stocks at 9am weekdays" → confidence builds
- Triggers proactive suggestions

**New file:** `modules/jarvis_patterns.py`

**Patterns tracked:**
- Time-of-day: market check at 9am
- Day-of-week: drawing on weekends
- Intent sequences: "stock_price" → "stock_research" (likely to research if price checked)
- Silence → music request (afternoon slump)

**Test file:** `test_patterns.py` (8 tests)

---

### 4.2 MORNING & EVENING BRIEFINGS

**What it does:**
- First voice after 6am → morning briefing (weather, calendar, stocks, reminders)
- Last voice after 8pm → evening wind-down (portfolio summary, tomorrow's calendar)

**New file:** `modules/jarvis_briefings.py`

**Test file:** `test_briefings.py` (6 tests)

---

### 4.3 ANOMALY ALERTS

**What it does:**
- Watched stock drops >5% → speaks alert when you next interact
- Weather warning for your area → proactive warning
- Volume spike on watched ticker → "TSLA volume is 3x normal"

**New file:** `modules/jarvis_alerts.py`

**Test file:** `test_alerts.py` (6 tests)

---

## PHASE 4 APPROVAL CHECKPOINT

- [ ] **4.1 Pattern Recognition** — Approve / Reject / Modify
- [ ] **4.2 Briefings** — Approve / Reject / Modify
- [ ] **4.3 Alerts** — Approve / Reject / Modify

---

## PHASE 5: MULTIMODAL PERCEPTION (Week 7)
**Goal: JARVIS can see — screen, documents, images.**

---

### 5.1 SCREEN READING

**What it does:**
- "What's on my screen?" → screenshot → OCR → describe
- Uses `mss` (fast, cross-platform) + `pytesseract` (OCR)

**New file:** `modules/jarvis_vision.py`

**New dependencies:** `pip install mss pytesseract pillow`

**Test file:** `test_vision.py` (4 tests)

---

### 5.2 DOCUMENT UNDERSTANDING

**What it does:**
- "Summarize that PDF" → extract text + key sections
- "Compare these contracts" → side-by-side extraction

**Already partially built in Phase 3.2**

---

### 5.3 VISION MODEL (OPTIONAL)

**What it does:**
- "What am I looking at?" → local vision model (Qwen2-VL-2B)
- Runs on GPU if available, CPU fallback
- 2B params, ~4GB download

**New file:** `modules/jarvis_vision_llm.py`

**Note:** High compute. Optional. Can be deferred.

---

## PHASE 5 APPROVAL CHECKPOINT

- [ ] **5.1 Screen Reading** — Approve / Reject / Modify
- [ ] **5.2 Documents** — Approve / Reject / Modify
- [ ] **5.3 Vision LLM** — Approve / Reject / Defer

---

## PHASE 6: SELF-IMPROVEMENT (Week 8)
**Goal: JARVIS analyzes his own performance and gets better.**

---

### 6.1 FAILURE ANALYSIS LOG

**What it does:**
- Logs every failure with taxonomy
- Auto-suggests fixes: "Add keyword 'money' to stock_price intent"

**New file:** `modules/jarvis_learning.py`

**Test file:** `test_learning.py` (6 tests)

---

### 6.2 RESPONSE QUALITY SCORING

**What it does:**
- Tracks implicit feedback: "thanks" = positive, repeated question = negative
- Adjusts response style per intent

**New file:** `modules/jarvis_quality.py`

**Test file:** `test_quality.py` (6 tests)

---

### 6.3 DYNAMIC TOOL GENERATION (ADVANCED)

**What it does:**
- Detects frequently requested unhandled intents
- Searches web for relevant APIs
- Auto-generates Python wrapper
- Requires user confirmation + sandboxed execution

**New file:** `modules/jarvis_auto_tools.py`

**Note:** Most advanced feature. Can be deferred to Phase 6.5 if needed.

---

## PHASE 6 APPROVAL CHECKPOINT

- [ ] **6.1 Failure Analysis** — Approve / Reject / Modify
- [ ] **6.2 Quality Scoring** — Approve / Reject / Modify
- [ ] **6.3 Auto-Tools** — Approve / Reject / Defer

---

## MASTER APPROVAL

**Gerald — check the boxes and reply:**

### Full Plan Approval
- [ ] **I approve the full 6-phase plan as written.**
- [ ] **I approve with modifications** (specify below)
- [ ] **I reject the plan** (explain why)

### Phased Approval (build one phase at a time)
- [ ] **Approve Phase 1 only** — I'll review Phase 2 after 1 is done
- [ ] **Approve Phases 1-2** — build 1, then 2, then stop for review
- [ ] **Approve Phases 1-3** — build 1-3, then stop for review

### Priority Order (if you want to reorder)
Default order: 1 → 2 → 3 → 4 → 5 → 6
Your order: _______________

### Optional Features to Defer
- [ ] Defer Phase 3.4 (Calendar/Email)
- [ ] Defer Phase 5.3 (Vision LLM)
- [ ] Defer Phase 6.3 (Auto-Tool Generation)
- [ ] Other: _______________

### Modifications / Additions
Write any changes you want:
```





```

---

**Once you reply with approval, I will:**
1. Create the first module file
2. Write tests first (test-driven)
3. Run tests in `jarvis` conda env
4. Commit only when all tests pass
5. Show you the working feature before moving to the next

**No code until I see your approval.**
