#!/usr/bin/env python3
"""Diagnostic: Can OpenCV actually read YouTube HLS streams?"""
import sys, time
sys.path.insert(0, r"G:\Python Projects\J.A.R.V.I.S")

from modules.jarvis_camera_dashboard import _extract_youtube_stream

# Test a known working public livestream
VIDEOS = [
    ("DjdUEyjx8GM", "Tokyo Shinjuku"),
    ("g5BS95j2rmM", "Miami South Beach"),
    ("mV8zVsX_o_0", "Pompano Pier"),
]

print("=" * 60)
print("DIAGNOSTIC: OpenCV VideoCapture + YouTube HLS")
print("=" * 60)

import cv2
print(f"OpenCV version: {cv2.__version__}")
print(f"Has FFMPEG: {cv2.getBuildInformation().find('FFMPEG') > 0}")
print()

for vid, name in VIDEOS:
    print(f"Testing: {name} ({vid})")
    url = _extract_youtube_stream(vid)
    if not url:
        print(f"  FAIL: Could not extract stream URL")
        continue
    print(f"  URL: {url[:80]}...")

    cap = cv2.VideoCapture(url)
    opened = cap.isOpened()
    print(f"  isOpened: {opened}")

    if opened:
        # Try reading frames for up to 15 seconds
        for attempt in range(150):
            ret, frame = cap.read()
            if ret and frame is not None and frame.size > 0:
                h, w = frame.shape[:2]
                print(f"  SUCCESS: Got frame {w}x{h} on attempt {attempt+1}")
                break
            time.sleep(0.1)
        else:
            print(f"  FAIL: No frames after 15 seconds")
    cap.release()
    print()

print("=" * 60)
print("If all say FAIL, OpenCV cannot play YouTube HLS on this system.")
print("=" * 60)
