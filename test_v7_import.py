import sys, traceback
sys.path.insert(0, 'modules')

try:
    from jarvis_music_v7 import compose_v7, HAS_BARK, HAS_PYDUB
    print(f"v7 import OK — Bark={HAS_BARK}, pydub={HAS_PYDUB}")
except Exception as e:
    print(f"v7 import FAILED: {type(e).__name__}: {e}")
    traceback.print_exc()
