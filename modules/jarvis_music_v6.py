# modules/jarvis_music_v6.py
# JARVIS Music Composer V6 — PyWORLD + Edge TTS Vocal Engine
# Instrumental synthesized from code. Vocals resynthesized from JARVIS's own voice.
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import random
import math
import wave
import asyncio
import tempfile
from pathlib import Path
from typing import Optional, List

import numpy as np
import soundfile as sf

# pyworld — optional, graceful fallback
try:
    import pyworld as pw
    HAS_PYWORLD = True
except Exception:
    HAS_PYWORLD = False

# Edge TTS — optional, graceful fallback  
try:
    import edge_tts
    HAS_EDGE_TTS = True
except Exception:
    HAS_EDGE_TTS = False

# Import the shared V5 music theory, lyrics, and instrumental synthesis
try:
    from modules.jarvis_music import (
        SAMPLE_RATE, DEFAULT_DURATION, JARVIS_MUSIC_PREFERENCES, _STYLE_DB,
        extract_duration, extract_artist_or_genre, extract_vocal_request,
        research_style, build_scale, build_chord_progression,
        generate_lyrics, SongStructure,
        synthesize_instrumental, save_wav,
        describe_composition_plan, jarvis_chooses_style,
    )
except ImportError:
    import jarvis_music
    from jarvis_music import (
        SAMPLE_RATE, DEFAULT_DURATION, JARVIS_MUSIC_PREFERENCES, _STYLE_DB,
        extract_duration, extract_artist_or_genre, extract_vocal_request,
        research_style, build_scale, build_chord_progression,
        generate_lyrics, SongStructure,
        synthesize_instrumental, save_wav,
        describe_composition_plan, jarvis_chooses_style,
    )

# ── ═══════════════════════════════════════════════════════════════════════
#  EDGE TTS — Generate speech files for vocal source
# ═══════════════════════════════════════════════════════════════════════

TTS_VOICE_DEFAULT = "en-US-GuyNeural"
TTS_VOICE_FEMALE = "en-US-AriaNeural"


def _tts_to_file(phrase: str, output_path: Path, voice: str = TTS_VOICE_DEFAULT) -> bool:
    """Generate a WAV speech file for a phrase using Edge TTS."""
    if not HAS_EDGE_TTS:
        return False
    try:
        # Ensure temp dir exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        asyncio.run(edge_tts.Communicate(phrase, voice).save(str(output_path)))
        return output_path.exists() and output_path.stat().st_size > 100
    except Exception as e:
        print(f"  [TTS error: {e}]", flush=True)
        return False


# ── ═══════════════════════════════════════════════════════════════════════
#  PYWORLD VOCAL PIPELINE
# ═══════════════════════════════════════════════════════════════════════

def _shift_formants(sp: np.ndarray, alpha: float) -> np.ndarray:
    """
    Shift formants along the frequency axis of the spectral envelope.
    alpha > 1: formants shift UP (brighter, more female)
    alpha < 1: formants shift DOWN (darker, more male)
    """
    T, N = sp.shape
    # Query points: where to sample from in the original envelope
    query = np.arange(N) * alpha
    query = np.clip(query, 0, N - 1)
    shifted = np.zeros_like(sp)
    source_x = np.arange(N)
    for t in range(T):
        shifted[t] = np.interp(query, source_x, sp[t])
    return shifted


def _time_stretch(audio: np.ndarray, target_length: int) -> np.ndarray:
    """Stretch or compress audio to target sample count."""
    if len(audio) == target_length:
        return audio
    old_x = np.linspace(0, 1, len(audio))
    new_x = np.linspace(0, 1, target_length)
    return np.interp(new_x, old_x, audio)


def _pyworld_pitch_shift(
    input_path: Path,
    target_pitch_hz: float,
    formant_shift: float = 1.0,
    target_duration_sec: Optional[float] = None,
) -> Optional[np.ndarray]:
    """
    Analyze a speech file with pyworld, shift pitch + formants, resynthesize.
    Returns float32 audio array or None on failure.
    """
    if not HAS_PYWORLD:
        return None

    try:
        # Read audio
        x, fs = sf.read(str(input_path))
        if x.ndim > 1:
            x = x.mean(axis=1)  # mono
        x = x.astype(np.float64)

        # Normalize
        if np.max(np.abs(x)) > 0:
            x = x / np.max(np.abs(x)) * 0.95

        # WORLD analysis
        _f0, t = pw.dio(x, fs)
        f0 = pw.stonemask(x, _f0, t, fs)
        sp = pw.cheaptrick(x, f0, t, fs)
        ap = pw.d4c(x, f0, t, fs)

        # Determine pitch ratio
        voiced = f0[f0 > 0]
        if len(voiced) > 0:
            median_f0 = np.median(voiced)
        else:
            median_f0 = 120.0

        if median_f0 <= 0:
            median_f0 = 120.0

        pitch_ratio = target_pitch_hz / median_f0
        # Clamp to avoid chipmunk/demon extremes
        pitch_ratio = np.clip(pitch_ratio, 0.4, 2.5)

        # Modify f0: shift voiced frames proportionally, leave unvoiced at 0
        f0_new = f0.copy()
        voiced_mask = f0 > 0
        f0_new[voiced_mask] = f0[voiced_mask] * pitch_ratio
        # Also add slight vibrato for musicality
        vibrato = 1.0 + 0.015 * np.sin(np.linspace(0, 4 * np.pi, len(f0_new)))
        f0_new[voiced_mask] *= vibrato[voiced_mask]

        # Shift formants
        if abs(formant_shift - 1.0) > 0.01:
            sp = _shift_formants(sp, formant_shift)

        # Resynthesize
        y = pw.synthesize(f0_new, sp, ap, fs)
        y = y.astype(np.float32)

        # Time stretch if needed
        if target_duration_sec is not None:
            target_len = int(target_duration_sec * fs)
            if abs(len(y) - target_len) > fs * 0.1:  # only if difference > 0.1s
                y = _time_stretch(y, target_len)

        return y

    except Exception as e:
        print(f"  [pyworld error: {e}]", flush=True)
        return None


# ── ═══════════════════════════════════════════════════════════════════════
#  PHRASE GROUPING & MELODY MAPPING
# ═══════════════════════════════════════════════════════════════════════

def _group_words_into_phrases(words: list[str], max_per_phrase: int = 3) -> list[list[str]]:
    """Split a list of words into natural phrase groups."""
    if not words:
        return []
    phrases = []
    i = 0
    while i < len(words):
        # Group 2-3 words per phrase for natural flow
        size = random.choice([2, 3]) if len(words) - i > 3 else len(words) - i
        size = max(1, min(size, max_per_phrase))
        phrases.append(words[i:i + size])
        i += size
    return phrases


def _build_melody_for_line(scale: list[float], num_notes: int, rng: random.Random,
                           base_octave: int = 4) -> list[float]:
    """Build a melody sequence for a line of lyrics."""
    notes = []
    for _ in range(num_notes):
        freq = rng.choice(scale)
        # Place in singing range (C4-C6 approximately)
        while freq < 220:  # below A3
            freq *= 2
        while freq > 1100:  # above C6
            freq /= 2
        notes.append(freq)
    return notes


# ── ═══════════════════════════════════════════════════════════════════════
#  VOCAL TRACK BUILDER
# ═══════════════════════════════════════════════════════════════════════

def _build_vocal_track_v6(
    lyrics_lines: list[str],
    scale: list[float],
    bpm: int,
    voice_type: str = "male",
    temp_dir: Path = Path(tempfile.gettempdir()),
    seed: Optional[int] = None,
) -> Optional[np.ndarray]:
    """
    Full V6 vocal pipeline:
    1. Split lyrics into phrases
    2. Generate TTS for each phrase
    3. pyworld pitch-shift to melody note
    4. Concatenate with timing
    Returns float32 audio or None.
    """
    if not HAS_PYWORLD or not HAS_EDGE_TTS:
        print("  [V6 vocals unavailable: pyworld or edge_tts missing]", flush=True)
        return None

    rng = random.Random(seed)
    beat_sec = 60.0 / bpm

    # Voice configuration
    if voice_type == "female":
        tts_voice = TTS_VOICE_FEMALE
        formant_shift = 1.0  # female TTS already has female formants
        pitch_adjust = 1.0
    elif voice_type == "male":
        tts_voice = TTS_VOICE_DEFAULT
        formant_shift = 0.9
        pitch_adjust = 0.95
    elif voice_type == "chorus":
        tts_voice = TTS_VOICE_FEMALE
        formant_shift = 1.05
        pitch_adjust = 1.02
    else:
        tts_voice = TTS_VOICE_DEFAULT
        formant_shift = 1.0
        pitch_adjust = 1.0

    all_audio_segments: list[tuple[np.ndarray, float]] = []  # (audio, delay_sec)
    current_time = 0.0

    for line in lyrics_lines:
        words = line.split()
        if not words:
            current_time += beat_sec * 2  # rest between lines
            continue

        phrases = _group_words_into_phrases(words, max_per_phrase=3)
        melody = _build_melody_for_line(scale, len(phrases), rng)
        phrase_duration = beat_sec * 1.5  # each phrase gets 1.5 beats

        for phrase_words, target_freq in zip(phrases, melody):
            phrase_text = " ".join(phrase_words)
            # TTS file
            tts_file = temp_dir / f"v6_vox_{hash(phrase_text) % 10000000}_{int(current_time*1000)}.wav"
            ok = _tts_to_file(phrase_text, tts_file, tts_voice)
            if not ok:
                current_time += phrase_duration
                continue

            # pyworld pitch shift
            shifted = _pyworld_pitch_shift(
                tts_file,
                target_pitch_hz=target_freq * pitch_adjust,
                formant_shift=formant_shift,
                target_duration_sec=phrase_duration,
            )

            # Clean up TTS temp file
            try:
                tts_file.unlink()
            except Exception:
                pass

            if shifted is not None and len(shifted) > 0:
                all_audio_segments.append((shifted, current_time))

            current_time += phrase_duration

        # Gap between lines
        current_time += beat_sec * 0.5

    if not all_audio_segments:
        return None

    # Calculate total duration
    total_duration = max(seg_time + len(seg_audio) / SAMPLE_RATE
                         for seg_audio, seg_time in all_audio_segments)
    total_samples = int(total_duration * SAMPLE_RATE) + int(SAMPLE_RATE * 0.5)

    # Mix all segments onto timeline
    mix = np.zeros(total_samples, dtype=np.float32)

    for seg_audio, seg_time in all_audio_segments:
        pos = int(seg_time * SAMPLE_RATE)
        end_pos = pos + len(seg_audio)
        if end_pos > len(mix):
            end_pos = len(mix)
            seg_audio = seg_audio[:end_pos - pos]
        if pos < len(mix) and len(seg_audio) > 0:
            mix[pos:pos + len(seg_audio)] += seg_audio * 0.6  # vocal level

    return mix


def _add_chorus_layer(
    main_vocal: np.ndarray,
    lyrics_lines: list[str],
    scale: list[float],
    bpm: int,
    temp_dir: Path,
    seed: Optional[int] = None,
) -> np.ndarray:
    """Add a detuned harmony layer behind the main vocal."""
    if not HAS_PYWORLD or not HAS_EDGE_TTS:
        return main_vocal

    rng = random.Random(seed)
    beat_sec = 60.0 / bpm
    tts_voice = TTS_VOICE_FEMALE
    formant_shift = 1.1
    pitch_adjust = 1.03  # slightly sharp for chorus effect

    all_segments = []
    current_time = 0.0

    for line in lyrics_lines:
        words = line.split()
        if not words:
            current_time += beat_sec * 2
            continue
        phrases = _group_words_into_phrases(words, max_per_phrase=3)
        melody = _build_melody_for_line(scale, len(phrases), rng)
        phrase_duration = beat_sec * 1.5

        for phrase_words, target_freq in zip(phrases, melody):
            phrase_text = " ".join(phrase_words)
            tts_file = temp_dir / f"v6_chorus_{hash(phrase_text) % 10000000}_{int(current_time*1000)}.wav"
            ok = _tts_to_file(phrase_text, tts_file, tts_voice)
            if not ok:
                current_time += phrase_duration
                continue

            shifted = _pyworld_pitch_shift(
                tts_file,
                target_pitch_hz=target_freq * pitch_adjust,
                formant_shift=formant_shift,
                target_duration_sec=phrase_duration,
            )
            try:
                tts_file.unlink()
            except Exception:
                pass

            if shifted is not None and len(shifted) > 0:
                all_segments.append((shifted, current_time))
            current_time += phrase_duration
        current_time += beat_sec * 0.5

    if not all_segments:
        return main_vocal

    total_duration = max(seg_time + len(seg_audio) / SAMPLE_RATE
                         for seg_audio, seg_time in all_segments)
    total_samples = max(len(main_vocal), int(total_duration * SAMPLE_RATE) + int(SAMPLE_RATE * 0.5))

    # Pad main vocal if needed
    if len(main_vocal) < total_samples:
        main_vocal = np.pad(main_vocal, (0, total_samples - len(main_vocal)))

    chorus_mix = np.zeros(total_samples, dtype=np.float32)
    for seg_audio, seg_time in all_segments:
        pos = int(seg_time * SAMPLE_RATE)
        end_pos = pos + len(seg_audio)
        if end_pos > len(chorus_mix):
            end_pos = len(chorus_mix)
            seg_audio = seg_audio[:end_pos - pos]
        if pos < len(chorus_mix) and len(seg_audio) > 0:
            chorus_mix[pos:pos + len(seg_audio)] += seg_audio * 0.35

    return main_vocal + chorus_mix


# ── ═══════════════════════════════════════════════════════════════════════
#  V6 MAIN ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════════

def compose_v6(query: str, output_path: Path, seed: Optional[int] = None,
               let_jarvis_choose: bool = False) -> dict:
    """
    V6 composition: instrumental + pyworld/EdgeTTS vocals.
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

    scale = build_scale(params["key"], params["scale"])

    narration = describe_composition_plan(params, artist, genre, duration, vocal_request, lyrics)

    # Step 1: Synthesize instrumental backing track
    instrumental = synthesize_instrumental(params, duration, seed=seed)

    # Step 2: Synthesize vocals (V6 pyworld pipeline)
    vocal_track = np.zeros(len(instrumental), dtype=np.float32)

    if (vocal_request.get("requested") or vocal_request.get("lyrics")) and lyrics_text_lines:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)

            # Determine voice type
            if vocal_request.get("female"):
                voice_type = "female"
            elif vocal_request.get("male"):
                voice_type = "male"
            else:
                voice_type = "male"

            narration.append("Generating vocal source from JARVIS's voice via TTS...")
            narration.append("Running pyworld analysis — extracting pitch, formants, aperiodicity...")

            main_vocal = _build_vocal_track_v6(
                lyrics_text_lines, scale, params["bpm"],
                voice_type=voice_type, temp_dir=temp_dir, seed=seed,
            )

            if main_vocal is not None:
                narration.append("Pitch-shifting the vocal to match the melody...")

                # Add chorus layer if requested
                if vocal_request.get("chorus"):
                    narration.append("Layering a harmony chorus behind the lead...")
                    main_vocal = _add_chorus_layer(
                        main_vocal, lyrics_text_lines, scale, params["bpm"],
                        temp_dir, seed=seed,
                    )

                # Pad/truncate to match instrumental
                if len(main_vocal) > len(instrumental):
                    main_vocal = main_vocal[:len(instrumental)]
                elif len(main_vocal) < len(instrumental):
                    main_vocal = np.pad(main_vocal, (0, len(instrumental) - len(main_vocal)))

                vocal_track = main_vocal
                narration.append("Vocal track resynthesized. Mixing with the instrumental...")
            else:
                narration.append("Vocal synthesis failed — instrumental only.")

    # Step 3: Mix
    # Duck instrumental slightly when vocals are present
    vocal_mask = np.abs(vocal_track) > 0.001
    duck_amount = 0.75  # reduce instrumental to 75% when vocals present
    instrumental_ducked = instrumental.copy()
    if np.any(vocal_mask):
        # Smooth ducking envelope
        duck_env = np.ones_like(instrumental_ducked)
        duck_env[vocal_mask] = duck_amount
        # Simple lowpass on duck envelope
        for i in range(1, len(duck_env)):
            duck_env[i] = 0.95 * duck_env[i] + 0.05 * duck_env[i - 1]
        instrumental_ducked = instrumental_ducked * duck_env

    final_mix = instrumental_ducked * 0.65 + vocal_track * 0.55
    peak = np.max(np.abs(final_mix))
    if peak > 0:
        final_mix = final_mix / peak * 0.98

    save_wav(final_mix, output_path)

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
        "engine": "v6_pyworld",
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("JARVIS Music Composer V6 — self-test")
    print("=" * 50)
    print(f"pyworld: {'OK' if HAS_PYWORLD else 'MISSING'}")
    print(f"edge_tts: {'OK' if HAS_EDGE_TTS else 'MISSING'}")
    print()

    if HAS_PYWORLD and HAS_EDGE_TTS:
        q = "Write me a 15 second reggae song in the style of Bob Marley with female vocals"
        print(f"Query: {q}")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test_v6.wav"
            result = compose_v6(q, path, seed=42)
            print(f"\nGenerated: {path}")
            print(f"  Title: {result['lyrics'].title if result['lyrics'] else 'N/A'}")
            print(f"  Duration: {result['duration']}s")
            print(f"  BPM: {result['bpm']}, Key: {result['key']}")
            print(f"  Engine: {result['engine']}")
            print(f"  Lyrics:")
            if result['lyrics_text']:
                for line in result['lyrics_text'].split('\n')[:6]:
                    print(f"    | {line}")
            print(f"\nFile size: {path.stat().st_size} bytes")
    else:
        print("Skipping V6 test — missing dependencies.")
