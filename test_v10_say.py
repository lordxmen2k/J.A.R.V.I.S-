"""Minimal test: simulate v10 say() with Kokoro twice."""
import sys, time, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))

# Load v10 config / voice engine
from jarvis_ghost_chat_v10 import generate_speech_audio, TMP_AUDIO, _get_kokoro_pipeline

print("Test 1: Kokoro greeting...")
ok = generate_speech_audio("There you are, Gerald. I've been tracking your arrival.", TMP_AUDIO)
print(f"  generate_speech_audio returned: {ok}")
print(f"  File exists: {Path(TMP_AUDIO).exists()}, size: {Path(TMP_AUDIO).stat().st_size if Path(TMP_AUDIO).exists() else 0}")

import subprocess
subprocess.run(["ffplay","-nodisp","-autoexit","-loglevel","quiet",TMP_AUDIO], check=True)
print("  Playback OK")

time.sleep(0.5)

print("Test 2: Kokoro second utterance...")
ok = generate_speech_audio("What's on your mind today?", TMP_AUDIO)
print(f"  generate_speech_audio returned: {ok}")
subprocess.run(["ffplay","-nodisp","-autoexit","-loglevel","quiet",TMP_AUDIO], check=True)
print("  Playback OK")

print("\nAll tests passed.")
