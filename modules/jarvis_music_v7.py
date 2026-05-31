# modules/jarvis_music_v7.py
# JARVIS Music Composer V7 — Bark Vocals + Numpy Instrumentals
# Vocals: Suno Bark (neural TTS/singing, genuinely human-sounding)
# Instrumentals: V5 numpy synthesis (fast, CPU-based, genre-authentic)
# Mix: Ducking + normalization for polished output
# ═════════════════════════════════════════════════════════════════════════════
from __future__ import annotations

# ── Suppress noisy PyTorch/Bark warnings ──
import os
import warnings
warnings.filterwarnings("ignore", category=FutureWarning)

import re
import random
import math
import sys
import json
import wave
import tempfile
import gc
import time as _time
from pathlib import Path
from typing import Optional

import numpy as np

# scipy for resampling
try:
    import scipy.signal
    HAS_SCIPY = True
except Exception:
    HAS_SCIPY = False

# pydub for mixing
try:
    from pydub import AudioSegment
    HAS_PYDUB = True
except Exception:
    HAS_PYDUB = False

# Bark — only detect availability; actual generation runs in isolated subprocess
# to avoid cuDNN DLL conflicts with faster-whisper/ctranslate2 already loaded
# in the main JARVIS process.
try:
    import bark
    HAS_BARK = True
    BARK_SR = getattr(bark, "SAMPLE_RATE", 24000)
except Exception:
    HAS_BARK = False
    BARK_SR = 24000

# torch for GPU status queries only
try:
    import torch
    HAS_TORCH = True
except Exception:
    HAS_TORCH = False

# Shared V5 music theory, lyrics, instrumental synthesis
try:
    from modules.jarvis_music import (
        SAMPLE_RATE, DEFAULT_DURATION, JARVIS_MUSIC_PREFERENCES,
        extract_duration, extract_artist_or_genre, extract_vocal_request,
        research_style, build_scale, build_chord_progression,
        generate_lyrics,
        synthesize_instrumental, save_wav,
        describe_composition_plan, jarvis_chooses_style,
    )
except ImportError:
    import jarvis_music
    from jarvis_music import (
        SAMPLE_RATE, DEFAULT_DURATION, JARVIS_MUSIC_PREFERENCES,
        extract_duration, extract_artist_or_genre, extract_vocal_request,
        research_style, build_scale, build_chord_progression,
        generate_lyrics,
        synthesize_instrumental, save_wav,
        describe_composition_plan, jarvis_chooses_style,
    )

# ── ═══════════════════════════════════════════════════════════════════════
#  BARK SETUP
# ═══════════════════════════════════════════════════════════════════════

_BARK_MALE_VOICES = ["v2/en_speaker_0", "v2/en_speaker_1", "v2/en_speaker_2",
                      "v2/en_speaker_3", "v2/en_speaker_4", "v2/en_speaker_5"]
_BARK_FEMALE_VOICES = ["v2/en_speaker_6", "v2/en_speaker_7", "v2/en_speaker_8",
                        "v2/en_speaker_9"]
_BARK_ALL_VOICES = _BARK_MALE_VOICES + _BARK_FEMALE_VOICES


def _gpu_status() -> str:
    """Return GPU status string for narration."""
    if HAS_TORCH and torch.cuda.is_available():
        try:
            name = torch.cuda.get_device_name(0)
            mem = torch.cuda.get_device_properties(0).total_memory / 1e9
            return f"{name} ({mem:.1f}GB VRAM)"
        except Exception:
            pass
    return "CPU"


# ── ═══════════════════════════════════════════════════════════════════════
#  RESAMPLING
# ═══════════════════════════════════════════════════════════════════════

def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Resample audio from orig_sr to target_sr."""
    if orig_sr == target_sr:
        return audio
    if HAS_SCIPY:
        ratio = target_sr / orig_sr
        new_len = int(len(audio) * ratio)
        return scipy.signal.resample(audio, new_len)
    else:
        ratio = target_sr / orig_sr
        new_len = int(len(audio) * ratio)
        old_x = np.linspace(0, 1, len(audio))
        new_x = np.linspace(0, 1, new_len)
        return np.interp(new_x, old_x, audio)


# ── ═══════════════════════════════════════════════════════════════════════
#  VOCAL GENERATION — Bark (isolated subprocess)
# ═══════════════════════════════════════════════════════════════════════

def _format_lyrics_for_bark(lyrics_lines: list[str]) -> list[str]:
    """
    Format lyrics for Bark singing.
    Wraps lines in ♪ for musical delivery.
    Groups into manageable chunks (~40 tokens each).
    """
    chunks = []
    current_chunk = []
    current_len = 0

    for line in lyrics_lines:
        line_len = len(line.split())
        if current_len + line_len > 40 and current_chunk:
            chunk_text = " ".join(current_chunk)
            chunks.append(f"♪ {chunk_text} ♪")
            current_chunk = [line]
            current_len = line_len
        else:
            current_chunk.append(line)
            current_len += line_len

    if current_chunk:
        chunk_text = " ".join(current_chunk)
        chunks.append(f"♪ {chunk_text} ♪")

    return chunks


# Self-contained subprocess script for Bark generation.
# Runs in a fresh Python interpreter with no faster-whisper/ctranslate2 loaded.
_BARK_SUBPROCESS_TEMPLATE = '''
import sys, json, warnings, gc
warnings.filterwarnings("ignore")

CONFIG_PATH = r"__CONFIG_PATH__"
OUTPUT_PATH = r"__OUTPUT_PATH__"
BARK_SR = __BARK_SR__

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

chunks = config["chunks"]
voice_preset = config["voice_preset"]

from bark import generate_audio, preload_models
import numpy as np

print("  [Bark subprocess] Loading models...", flush=True)
preload_models()
print("  [Bark subprocess] Models loaded. Generating vocals...", flush=True)

all_audio = []
for i, chunk in enumerate(chunks):
    try:
        print(f"  [Bark subprocess] Chunk {i + 1}/{len(chunks)}...", flush=True)
        audio = generate_audio(chunk, history_prompt=voice_preset)
        audio = np.array(audio, dtype=np.float32)
        if np.max(np.abs(audio)) > 0:
            audio = audio / np.max(np.abs(audio))
        all_audio.append(audio)
    except Exception as e:
        print(f"  [Bark subprocess chunk error: {{e}}]", flush=True)

if not all_audio:
    print("  [Bark subprocess] No audio generated.", flush=True)
    sys.exit(1)

full_vocal = np.concatenate(all_audio)

# Resample to 44.1kHz
target_sr = 44100
if BARK_SR != target_sr:
    try:
        import scipy.signal
        ratio = target_sr / BARK_SR
        new_len = int(len(full_vocal) * ratio)
        full_vocal = scipy.signal.resample(full_vocal, new_len)
    except Exception:
        pass

# Save as WAV
import wave
full_vocal = (full_vocal * 32767).astype(np.int16)
with wave.open(OUTPUT_PATH, "wb") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(target_sr)
    wf.writeframes(full_vocal.tobytes())

print("  [Bark subprocess] Vocals saved to " + OUTPUT_PATH, flush=True)
'''


def generate_bark_vocals(
    lyrics_lines: list[str],
    voice_preset: str,
    output_path: Path,
    temp_dir: Path,
) -> bool:
    """
    Generate vocals using Bark (Suno) in an isolated subprocess.
    Avoids cuDNN conflicts when faster-whisper/ctranslate2 is already
    loaded in the main process.
    """
    if not HAS_BARK:
        return False

    chunks = _format_lyrics_for_bark(lyrics_lines)
    if not chunks:
        return False

    # Write config JSON for the subprocess
    config_path = temp_dir / "bark_config.json"
    config = {
        "chunks": chunks,
        "voice_preset": voice_preset,
    }
    config_path.write_text(json.dumps(config), encoding="utf-8")

    # Build subprocess script
    script = (_BARK_SUBPROCESS_TEMPLATE
              .replace("__CONFIG_PATH__", str(config_path))
              .replace("__OUTPUT_PATH__", str(output_path))
              .replace("__BARK_SR__", str(BARK_SR)))

    print(f"  [Bark] Spawning isolated vocal generation subprocess...", flush=True)

    import subprocess
    try:
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=300,
        )
        # Stream subprocess stdout for progress visibility
        if result.stdout:
            for line in result.stdout.strip().split("\n"):
                if line.strip():
                    print(line, flush=True)
        if result.returncode == 0:
            return output_path.exists() and output_path.stat().st_size > 100
        else:
            err = result.stderr.strip().split("\n")[0][:200] if result.stderr else "unknown"
            print(f"  [Bark subprocess failed: {err}]", flush=True)
            return False
    except Exception as e:
        print(f"  [Bark subprocess error: {e}]", flush=True)
        return False


# ── ═══════════════════════════════════════════════════════════════════════
#  MIXING
# ═══════════════════════════════════════════════════════════════════════

def mix_tracks(
    instrumental_path: Path,
    vocal_path: Path,
    output_path: Path,
    music_db: int = -8,
    vocal_db: int = -3,
) -> bool:
    """
    Mix instrumental and vocal tracks using pydub.
    Applies ducking: music drops when vocals are present.
    """
    if not HAS_PYDUB:
        # Fallback: numpy-based mixing
        return _mix_tracks_numpy(instrumental_path, vocal_path, output_path)

    try:
        music = AudioSegment.from_wav(str(instrumental_path))
        vox = AudioSegment.from_wav(str(vocal_path))

        # Match lengths
        if len(vox) < len(music):
            # Pad vocal with silence
            silence = AudioSegment.silent(duration=len(music) - len(vox))
            vox = vox + silence
        elif len(vox) > len(music):
            vox = vox[:len(music)]

        # Adjust levels
        music = music + music_db
        vox = vox + vocal_db

        # Overlay
        combined = music.overlay(vox)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        combined.export(str(output_path), format="wav")
        return True

    except Exception as e:
        print(f"  [pydub mix error: {e}]", flush=True)
        return _mix_tracks_numpy(instrumental_path, vocal_path, output_path)


def _mix_tracks_numpy(
    instrumental_path: Path,
    vocal_path: Path,
    output_path: Path,
) -> bool:
    """Fallback numpy-based mixing with ducking."""
    try:
        def read_wav(path: Path) -> np.ndarray:
            with wave.open(str(path), 'rb') as wf:
                frames = wf.readframes(wf.getnframes())
                return np.frombuffer(frames, dtype=np.int16).astype(np.float32)

        music = read_wav(instrumental_path)
        vox = read_wav(vocal_path)

        # Match lengths
        if len(vox) < len(music):
            vox = np.pad(vox, (0, len(music) - len(vox)))
        elif len(vox) > len(music):
            vox = vox[:len(music)]

        # Normalize
        if np.max(np.abs(music)) > 0:
            music = music / np.max(np.abs(music)) * 0.5
        if np.max(np.abs(vox)) > 0:
            vox = vox / np.max(np.abs(vox)) * 0.6

        # Ducking: detect vocal presence, reduce music
        vox_env = np.abs(vox)
        # Simple smoothing
        for i in range(1, len(vox_env)):
            vox_env[i] = 0.98 * vox_env[i] + 0.02 * vox_env[i - 1]

        vocal_mask = vox_env > 0.02
        duck = np.ones_like(music)
        duck[vocal_mask] = 0.72

        # Smooth duck envelope
        for i in range(1, len(duck)):
            duck[i] = 0.95 * duck[i] + 0.05 * duck[i - 1]

        music_ducked = music * duck
        combined = music_ducked + vox

        # Final normalize
        peak = np.max(np.abs(combined))
        if peak > 0:
            combined = combined / peak * 0.98

        save_wav(combined.astype(np.float32), output_path)
        return True

    except Exception as e:
        print(f"  [numpy mix error: {e}]", flush=True)
        return False


# ── ═══════════════════════════════════════════════════════════════════════
#  V7 MAIN ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════════

def compose_v7(query: str, output_path: Path, seed: Optional[int] = None,
               let_jarvis_choose: bool = False) -> dict:
    """
    V7 composition: numpy instrumentals + Bark neural vocals.
    Returns metadata dict.
    """
    duration = extract_duration(query)
    artist, genre = extract_artist_or_genre(query)
    vocal_request = extract_vocal_request(query)

    if let_jarvis_choose or (not artist and not genre and "whatever" in query.lower()):
        let_jarvis_choose = True
        artist, genre = jarvis_chooses_style()
        JARVIS_MUSIC_PREFERENCES["compositions_created"] += 1
        JARVIS_MUSIC_PREFERENCES["last_composition_genre"] = genre

    params = research_style(artist, genre)
    params["genre"] = genre
    params["artist"] = artist

    # Generate lyrics if vocals requested
    lyrics = None
    lyrics_text_lines = []
    if vocal_request.get("requested") or vocal_request.get("lyrics"):
        num_verses = max(1, min(int(duration / 15), 3))
        lyrics = generate_lyrics(params, artist, genre, num_verses=num_verses)
        for v in lyrics.verses:
            lyrics_text_lines.extend(v)
            if lyrics.choruses:
                lyrics_text_lines.extend(lyrics.choruses[0])
        if lyrics and lyrics.bridge:
            lyrics_text_lines.extend(lyrics.bridge)

    # Build V7-specific narration (correct order: no premature "Done")
    bpm = params.get("bpm", 100)
    key = params.get("key", "C")
    scale = params.get("scale", "major")
    desc = params.get("description", "something original")
    rhythm = params.get("rhythm", "straight")
    instruments = params.get("instruments", ["synthesizer"])

    narration = []

    if artist and genre:
        narration.append(f"I'm feeling a {genre} vibe in the style of {artist}. Let me pull up the characteristics.")
    elif genre:
        narration.append(f"I'm feeling a {genre} vibe. Let me pull up the characteristics.")
    else:
        narration.append("I'm going to create something original. Let me decide on the feel.")

    if artist:
        narration.append(f"So {artist} works in {key} {scale}, around {bpm} BPM. {desc}.")
    else:
        narration.append(f"{key} {scale}, {bpm} BPM, {rhythm} feel. {desc}.")

    if lyrics and vocal_request.get("requested"):
        narration.append(f"I'm writing lyrics for this one. I'm calling it '{lyrics.title}'.")
        narration.append(f"It's got {lyrics.total_lines} lines across {len(lyrics.verses)} verses.")

    inst_str = ", ".join(instruments[:3])
    narration.append(f"Building the {inst_str} layers now. Starting with the foundation.")

    if rhythm in ("offbeat skank",):
        narration.append("That signature offbeat chop on the guitar -- got it.")
    elif rhythm in ("swing", "shuffle"):
        narration.append("Swinging the rhythm, pushing the beat back just a hair.")
    elif rhythm in ("driving", "gallop"):
        narration.append("Driving rhythm, keeping it tight and aggressive.")
    elif rhythm in ("floating",):
        narration.append("No drums for this one. Just letting it breathe and drift.")
    elif rhythm in ("boom bap", "trap"):
        narration.append("Laying down the drums first -- heavy kick, crisp hi-hats.")

    with tempfile.TemporaryDirectory() as td:
        temp_dir = Path(td)

        # ── Step 1: Instrumental ──
        narration.append("Synthesizing the instrumental backing track...")
        inst_path = temp_dir / "instrumental.wav"
        instrumental = synthesize_instrumental(params, duration, seed=seed)
        save_wav(instrumental, inst_path)

        # ── Step 2: Vocals (Bark) ──
        vocal_path = temp_dir / "vocals.wav"
        vocals_ok = False

        if (vocal_request.get("requested") or vocal_request.get("lyrics")) and lyrics_text_lines and HAS_BARK:
            narration.append(f"Loading Bark neural vocal models on {_gpu_status()}...")

            # Pick voice preset
            if vocal_request.get("female"):
                voice_preset = random.choice(_BARK_FEMALE_VOICES)
            elif vocal_request.get("male"):
                voice_preset = random.choice(_BARK_MALE_VOICES)
            else:
                voice_preset = random.choice(_BARK_ALL_VOICES)

            narration.append(f"Generating vocals with Bark — voice preset {voice_preset}...")

            vocals_ok = generate_bark_vocals(
                lyrics_text_lines,
                voice_preset,
                vocal_path,
                temp_dir,
            )

            if vocals_ok:
                narration.append("Vocals generated. Mixing with the instrumental...")
            else:
                narration.append("Vocal generation had issues — instrumental only.")
        elif not HAS_BARK:
            narration.append("Bark not available — instrumental only.")

        # ── Step 3: Mix ──
        if vocals_ok and vocal_path.exists():
            mix_ok = mix_tracks(inst_path, vocal_path, output_path)
            if mix_ok:
                narration.append("Track mixed. Here's the final song.")
            else:
                narration.append("Mix had issues -- playing instrumental.")
                import shutil
                shutil.copy(inst_path, output_path)
        else:
            import shutil
            shutil.copy(inst_path, output_path)
            narration.append("Instrumental track ready.")

        dur_str = f"{int(duration)} seconds" if duration < 60 else f"{duration/60:.1f} minutes"
        narration.append(f"Done. {dur_str} of {genre or 'original'} sound. Here's what I came up with.")

    return {
        "duration": duration,
        "artist": artist,
        "genre": genre,
        "bpm": params["bpm"],
        "key": params["key"],
        "scale": params["scale"],
        "rhythm": params["rhythm"],
        "instruments": params["instruments"],
        "description": params["description"],
        "vocal_request": vocal_request,
        "narration_lines": narration,
        "wav_path": output_path,
        "lyrics": lyrics,
        "lyrics_text": "\n".join(lyrics_text_lines) if lyrics_text_lines else None,
        "engine": "v7_bark",
        "vocals_generated": vocals_ok,
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("JARVIS Music Composer V7 -- Bark Vocals self-test")
    print("=" * 50)
    print(f"bark: {'OK' if HAS_BARK else 'MISSING'}")
    print(f"pydub: {'OK' if HAS_PYDUB else 'MISSING'}")
    print(f"scipy: {'OK' if HAS_SCIPY else 'MISSING'}")
    print()

    if HAS_BARK:
        q = "Write me a 10 second blues song with female vocals"
        print(f"Query: {q}")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test_v7.wav"
            result = compose_v7(q, path, seed=42)
            print(f"\nGenerated: {path}")
            print(f"  Title: {result['lyrics'].title if result['lyrics'] else 'N/A'}")
            print(f"  Duration: {result['duration']}s")
            print(f"  BPM: {result['bpm']}, Key: {result['key']}")
            print(f"  Engine: {result['engine']}")
            print(f"  Vocals OK: {result['vocals_generated']}")
            print(f"  Lyrics:")
            if result['lyrics_text']:
                for line in result['lyrics_text'].split('\n')[:6]:
                    print(f"    | {line}")
            print(f"\nFile size: {path.stat().st_size} bytes")
    else:
        print("Skipping V7 test -- Bark not available.")
