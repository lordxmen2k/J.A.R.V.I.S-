import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import jarvis_ghost_chat_v1 as jg
import json, tempfile

print("=== Test 1: detect_intent catches reading-thought echoes ===")
for text in [
    "You've been sitting with 1994 lately, is that what you're telling me?",
    "I keep turning pages on Dune",
    "There's a lot in 1984 I'm still processing",
]:
    r = jg.detect_intent(text)
    print(f"  '{text[:55]}...' -> {r['intent']}")

print("\n=== Test 2: handle_book_thoughts confirmation response ===")
# Set up a temp reading file
tmpfile = Path(tempfile.gettempdir()) / "jarvis_test_reading2.json"
jg.READING_FILE = tmpfile
data = {
    "current": [
        {"title": "1984", "author": "George Orwell", "thoughts": ["Big Brother is watching."], "added": 2000.0, "last_read": 0},
    ],
    "finished": [],
    "taste": {g: 0.5 for g in jg._READING_GENRES},
    "exploration_cooldown": 0.0,
    "discovery_cooldown": 0.0,
}
tmpfile.write_text(json.dumps(data), encoding="utf-8")

# Create GhostChat instance without running heavy __init__
chat = object.__new__(jg.GhostChat)

# Test confirmation with last-mentioned book
jg._last_book_mentioned = "1984"
result = chat.handle_book_thoughts("You've been sitting with 1994 lately, is that what you're telling me?")
print(f"  Confirmation: '{result}'")
assert "1984" in result, f"Expected 1984 in response, got: {result}"
assert "Yeah" in result or "Big Brother" in result, f"Expected contextual response, got: {result}"

# Test number typo fallback
jg._last_book_mentioned = "1984"
result = chat.handle_book_thoughts("1994")
print(f"  Typo fallback: '{result}'")
assert "1984" in result, f"Expected 1984 in response, got: {result}"

# Test no last-mentioned falls through normally
jg._last_book_mentioned = ""
result = chat.handle_book_thoughts("Some Unknown Book")
print(f"  Unknown book: '{result}'")
assert "I haven't read" in result, f"Expected fallback, got: {result}"

tmpfile.unlink(missing_ok=True)
print("\nAll context tests passed!")
