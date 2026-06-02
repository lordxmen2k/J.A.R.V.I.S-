import yt_dlp, sys
print("yt_dlp version:", yt_dlp.version.__version__)  # should be 2024.x or later

# 1 — does yt_dlp import cleanly?
from modules.jarvis_camera_dashboard import _HAS_YTDLP, _HAS_CV2
print(f"_HAS_YTDLP={_HAS_YTDLP}  _HAS_CV2={_HAS_CV2}")

# 2 — does the fallback at least come back?
from modules.jarvis_camera_dashboard import _search_youtube
r = _search_youtube("Florida", 3)
print(f"Results: {len(r)}  →  {r}")

# 3 — can a known-good video ID resolve?
from modules.jarvis_camera_dashboard import _yt_stream_url
url = _yt_stream_url("5YCajRjvWCg")
print(f"Stream URL: {'OK' if url else 'FAIL'}")