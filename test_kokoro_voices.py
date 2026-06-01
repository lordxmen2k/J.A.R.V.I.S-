"""
test_kokoro_voices.py
═══════════════════════════════════════════════════════════════════════════════
Generate sample audio files with different Kokoro voices + Edge-TTS baseline.
Play them back so you can hear and pick the best one for JARVIS.
═══════════════════════════════════════════════════════════════════════════════
"""

import sys, os, asyncio, tempfile, subprocess
from pathlib import Path

SAMPLE_TEXT = "That reminds me — Two nodes are fully aligned: what you're going throughs are rarely caused by what they appear to be caused by. Which connects to something else — Recovery from failure is slowed by the desire to hide that the failure occurred. That intersection doesn't resolve cleanly. Which usually means it's real. You know."

# Male voices that might suit JARVIS
KOKORO_VOICES = [
    ("am_onyx",   "Kokoro — Onyx (American male, deep)"),
    ("am_echo",   "Kokoro — Echo (American male, clear)"),
    ("am_michael","Kokoro — Michael (American male, natural)"),
    ("am_fenrir", "Kokoro — Fenrir (American male, strong)"),
    ("bm_george", "Kokoro — George (British male, refined)"),
    ("bm_daniel", "Kokoro — Daniel (British male, crisp)"),
]

EDGE_VOICE = "en-US-GuyNeural"

def play_audio(path: str):
    """Play an audio file using ffplay."""
    print(f"  [Playing: {path}] ...")
    subprocess.run(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path],
        check=True,
    )


def generate_kokoro(voice: str, text: str, out_path: str) -> bool:
    """Generate audio with Kokoro."""
    try:
        from kokoro import KPipeline
        import torch
        import soundfile as sf

        # lang_code='a' for American English, 'b' for British
        lang_code = voice[0]  # 'a' or 'b'
        pipeline = KPipeline(lang_code=lang_code)

        generator = pipeline(text, voice=voice, speed=1.0)
        for i, (gs, ps, audio) in enumerate(generator):
            sf.write(out_path, audio, 24000)
            return True
        return False
    except Exception as e:
        print(f"  [Kokoro error for {voice}]: {e}")
        return False


def generate_edge_tts(text: str, out_path: str) -> bool:
    """Generate audio with Edge-TTS (baseline)."""
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, EDGE_VOICE).save(out_path))
        return True
    except Exception as e:
        print(f"  [Edge-TTS error]: {e}")
        return False


def main():
    out_dir = Path("voice_samples")
    out_dir.mkdir(exist_ok=True)

    print("=" * 60)
    print("  JARVIS Voice Comparison: Kokoro vs Edge-TTS")
    print("=" * 60)
    print(f"\nSample text:\n  \"{SAMPLE_TEXT}\"\n")
    print("Generating samples...\n")

    samples = []

    # Edge-TTS baseline
    edge_path = out_dir / "edge_guy_neural.mp3"
    if generate_edge_tts(SAMPLE_TEXT, str(edge_path)):
        samples.append(("Edge-TTS — GuyNeural (current)", str(edge_path)))
        print(f"  ✓ Generated: {edge_path.name}")
    else:
        print(f"  ✗ Failed: Edge-TTS baseline")

    # Kokoro voices
    for voice, label in KOKORO_VOICES:
        out_path = out_dir / f"kokoro_{voice}.wav"
        if generate_kokoro(voice, SAMPLE_TEXT, str(out_path)):
            samples.append((label, str(out_path)))
            print(f"  ✓ Generated: {out_path.name}")
        else:
            print(f"  ✗ Failed: {voice}")

    print(f"\n{'=' * 60}")
    print("  Playing back samples...")
    print(f"{'=' * 60}\n")

    for label, path in samples:
        print(f"  >>> {label}")
        play_audio(path)
        print()

    print("=" * 60)
    print("  All samples saved to:", out_dir.resolve())
    print("  Files:")
    for label, path in samples:
        print(f"    - {Path(path).name:35s}  ({label})")
    print("=" * 60)


if __name__ == "__main__":
    main()
