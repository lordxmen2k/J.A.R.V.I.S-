# modules/jarvis_music_v6.py
# JARVIS Music Composer V6 — STFT Vocoder + Edge TTS Vocal Engine
# Instrumental synthesized from code. Vocals: speech spectrum modulates a
# pitched carrier. Think Daft Punk, not chipmunk.
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import random
import math
import wave
import asyncio
import tempfile
import time as _time
from pathlib import Path
from typing import Optional, List

import numpy as np

# scipy for resampling (usually present)
try:
    import scipy.signal
    HAS_SCIPY = True
except Exception:
    HAS_SCIPY = False

# Edge TTS
try:
    import edge_tts
    HAS_EDGE_TTS = True
except Exception:
    HAS_EDGE_TTS = False

# pyworld — kept as optional, not used by default in this approach
try:
    import pyworld as pw
    HAS_PYWORLD = True
except Exception:
    HAS_PYWORLD = False

# Shared V5 music theory, lyrics, instrumental synthesis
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
#  TTS — Generate speech with retry
# ═══════════════════════════════════════════════════════════════════════

TTS_VOICE_DEFAULT = "en-US-GuyNeural"
TTS_VOICE_FEMALE = "en-US-AriaNeural"


def _tts_to_file(phrase: str, output_path: Path, voice: str = TTS_VOICE_DEFAULT,
                 max_retries: int = 3) -> bool:
    """Generate a WAV speech file for a phrase using Edge TTS."""
    if not HAS_EDGE_TTS:
        return False
    mp3_path = output_path.with_suffix(".mp3")
    for attempt in range(max_retries):
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            asyncio.run(edge_tts.Communicate(phrase, voice).save(str(mp3_path)))
            if mp3_path.exists() and mp3_path.stat().st_size > 100:
                # Edge TTS outputs MP3 — convert to WAV so wave.open() can read it
                try:
                    from pydub import AudioSegment
                    seg = AudioSegment.from_mp3(str(mp3_path))
                    seg.export(str(output_path), format="wav")
                    mp3_path.unlink(missing_ok=True)
                    return True
                except Exception as conv_e:
                    print(f"  [TTS MP3→WAV conversion error: {conv_e}]", flush=True)
                    # Fallback: rename and hope something else can read it
                    mp3_path.rename(output_path)
                    return True
        except Exception as e:
            print(f"  [TTS attempt {attempt + 1}/{max_retries} error: {e}]", flush=True)
            if attempt < max_retries - 1:
                _time.sleep(0.5 * (attempt + 1))
    return False


# ── ═══════════════════════════════════════════════════════════════════════
#  RESAMPLING
# ═══════════════════════════════════════════════════════════════════════

def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Resample audio from orig_sr to target_sr."""
    if orig_sr == target_sr:
        return audio
    if HAS_SCIPY:
        # Calculate new length
        ratio = target_sr / orig_sr
        new_len = int(len(audio) * ratio)
        return scipy.signal.resample(audio, new_len)
    else:
        # Simple linear interpolation fallback
        ratio = target_sr / orig_sr
        new_len = int(len(audio) * ratio)
        old_x = np.linspace(0, 1, len(audio))
        new_x = np.linspace(0, 1, new_len)
        return np.interp(new_x, old_x, audio)


# ── ═══════════════════════════════════════════════════════════════════════
#  STFT / ISTFT (pure numpy)
# ═══════════════════════════════════════════════════════════════════════

def _stft(x: np.ndarray, n_fft: int = 2048, hop_length: int = 512) -> np.ndarray:
    """Short-Time Fourier Transform. Returns complex spectrogram [freq, time]."""
    pad = n_fft // 2
    x = np.pad(x, (pad, pad), mode='constant')
    n_frames = (len(x) - n_fft) // hop_length + 1
    win = np.hanning(n_fft)
    spec = np.zeros((n_fft // 2 + 1, n_frames), dtype=np.complex128)
    for i in range(n_frames):
        start = i * hop_length
        frame = x[start:start + n_fft] * win
        spec[:, i] = np.fft.rfft(frame)
    return spec


def _istft(spec: np.ndarray, n_fft: int = 2048, hop_length: int = 512) -> np.ndarray:
    """Inverse STFT. Returns time-domain audio."""
    n_frames = spec.shape[1]
    out_len = n_fft + (n_frames - 1) * hop_length
    out = np.zeros(out_len)
    win = np.hanning(n_fft)
    win_sum = np.zeros(out_len)
    for i in range(n_frames):
        frame = np.fft.irfft(spec[:, i], n=n_fft) * win
        start = i * hop_length
        out[start:start + n_fft] += frame
        win_sum[start:start + n_fft] += win
    out = out / (win_sum + 1e-8)
    return out


# ── ═══════════════════════════════════════════════════════════════════════
#  VOCODER CORE
# ═══════════════════════════════════════════════════════════════════════

def _vocoder(speech: np.ndarray, carrier: np.ndarray,
             n_fft: int = 2048, hop_length: int = 512) -> np.ndarray:
    """
    Classic channel vocoder: speech spectral envelope modulates pitched carrier.
    Result is clearly intelligible + clearly musical.
    """
    S = _stft(speech, n_fft, hop_length)
    C = _stft(carrier, n_fft, hop_length)

    min_frames = min(S.shape[1], C.shape[1])
    S = S[:, :min_frames]
    C = C[:, :min_frames]

    # Smooth speech magnitude slightly for cleaner formants
    speech_mag = np.abs(S)
    # Temporal smoothing of envelope (5-frame moving average)
    kernel = np.ones(5) / 5
    for f in range(speech_mag.shape[0]):
        speech_mag[f] = np.convolve(speech_mag[f], kernel, mode='same')

    # Speech magnitude + carrier phase = vocoded
    V = speech_mag * np.exp(1j * np.angle(C))

    y = _istft(V, n_fft, hop_length)

    # Trim to speech length
    target_len = min(len(speech), len(carrier))
    y = y[:target_len]
    return y.astype(np.float32)


def _make_carrier(freq: float, duration: float, sr: int = 44100,
                  vibrato_depth: float = 0.02, vibrato_rate: float = 5.5) -> np.ndarray:
    """
    Rich harmonic carrier for vocoder.
    Sawtooth-like with 15 harmonics + vibrato + subtle breath noise.
    """
    length = int(sr * duration)
    t = np.linspace(0, duration, length, False)

    # Sawtooth via additive synthesis
    sig = np.zeros(length, dtype=np.float64)
    for n in range(1, 16):
        sig += (1.0 / n) * np.sin(2 * np.pi * freq * n * t)
    sig = sig * (2.0 / np.pi)

    # Vibrato
    vibrato = 1.0 + vibrato_depth * np.sin(2 * np.pi * vibrato_rate * t)
    sig = sig * vibrato

    # Breath/aspiration noise (adds "air" to the voice)
    breath = np.random.randn(length) * 0.08
    # Highpass the breath
    breath_hp = np.zeros_like(breath)
    breath_hp[1:] = breath[1:] - breath[:-1]
    sig = sig + breath_hp

    # Normalize
    peak = np.max(np.abs(sig))
    if peak > 0:
        sig = sig / peak * 0.5
    return sig.astype(np.float32)


# ── ═══════════════════════════════════════════════════════════════════════
#  PHRASE GROUPING & MELODY
# ═══════════════════════════════════════════════════════════════════════

def _group_words_into_phrases(words: list[str], max_per_phrase: int = 3) -> list[list[str]]:
    if not words:
        return []
    phrases = []
    i = 0
    while i < len(words):
        size = random.choice([2, 3]) if len(words) - i > 3 else len(words) - i
        size = max(1, min(size, max_per_phrase))
        phrases.append(words[i:i + size])
        i += size
    return phrases


def _build_melody_for_line(scale: list[float], num_notes: int,
                           rng: random.Random) -> list[float]:
    notes = []
    for _ in range(num_notes):
        freq = rng.choice(scale)
        while freq < 220:
            freq *= 2
        while freq > 880:
            freq /= 2
        notes.append(freq)
    return notes


# ── ═══════════════════════════════════════════════════════════════════════
#  1-POLE LOWPASS (gentle)
# ═══════════════════════════════════════════════════════════════════════

def _lowpass(sig: np.ndarray, alpha: float = 0.15) -> np.ndarray:
    out = np.zeros_like(sig)
    out[0] = sig[0]
    for i in range(1, len(sig)):
        out[i] = alpha * sig[i] + (1 - alpha) * out[i - 1]
    return out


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
    Full V6 vocal pipeline: TTS → vocoder (speech spectrum × pitched carrier).
    """
    if not HAS_EDGE_TTS:
        print("  [V6 vocals unavailable: edge_tts missing]", flush=True)
        return None

    rng = random.Random(seed)
    beat_sec = 60.0 / bpm

    # Voice configuration
    if voice_type == "female":
        tts_voice = TTS_VOICE_FEMALE
        vibrato_depth = 0.025
    elif voice_type == "male":
        tts_voice = TTS_VOICE_DEFAULT
        vibrato_depth = 0.018
    else:
        tts_voice = TTS_VOICE_DEFAULT
        vibrato_depth = 0.02

    all_segments: list[tuple[np.ndarray, float]] = []  # (audio, delay_sec)
    current_time = 0.0

    for line in lyrics_lines:
        words = line.split()
        if not words:
            current_time += beat_sec * 2
            continue

        phrases = _group_words_into_phrases(words, max_per_phrase=3)
        melody = _build_melody_for_line(scale, len(phrases), rng)
        phrase_duration = beat_sec * 1.2  # slightly shorter for tighter phrasing

        for phrase_words, target_freq in zip(phrases, melody):
            phrase_text = " ".join(phrase_words)
            tts_file = temp_dir / f"v6_vox_{abs(hash(phrase_text)) % 10000000}_{int(current_time*1000)}.wav"
            ok = _tts_to_file(phrase_text, tts_file, tts_voice)
            if not ok:
                current_time += phrase_duration
                continue

            try:
                # Read TTS audio
                with wave.open(str(tts_file), 'rb') as wf:
                    tts_sr = wf.getframerate()
                    tts_frames = wf.readframes(wf.getnframes())
                    tts_dtype = np.int16
                    tts_audio = np.frombuffer(tts_frames, dtype=tts_dtype).astype(np.float32)
                    if wf.getnchannels() > 1:
                        tts_audio = tts_audio.reshape(-1, wf.getnchannels()).mean(axis=1)

                # Normalize TTS
                if np.max(np.abs(tts_audio)) > 0:
                    tts_audio = tts_audio / np.max(np.abs(tts_audio)) * 0.95

                # Generate carrier at TTS sample rate
                tts_duration = len(tts_audio) / tts_sr
                carrier = _make_carrier(target_freq, tts_duration, sr=tts_sr,
                                        vibrato_depth=vibrato_depth)

                # Pad to same length
                max_len = max(len(tts_audio), len(carrier))
                if len(tts_audio) < max_len:
                    tts_audio = np.pad(tts_audio, (0, max_len - len(tts_audio)))
                if len(carrier) < max_len:
                    carrier = np.pad(carrier, (0, max_len - len(carrier)))

                # VOCODE
                vocoded = _vocoder(tts_audio, carrier, n_fft=2048, hop_length=512)

                # Post-process: gentle lowpass, normalize
                vocoded = _lowpass(vocoded, alpha=0.2)
                peak = np.max(np.abs(vocoded))
                if peak > 0:
                    vocoded = vocoded / peak * 0.45

                # Resample to 44.1kHz
                vocoded_44k = _resample(vocoded, tts_sr, SAMPLE_RATE)

                all_segments.append((vocoded_44k, current_time))

            except Exception as e:
                print(f"  [Vocode error for '{phrase_text}': {e}]", flush=True)
            finally:
                try:
                    tts_file.unlink()
                except Exception:
                    pass

            current_time += phrase_duration

        current_time += beat_sec * 0.4

    if not all_segments:
        return None

    # Mix onto timeline
    total_duration = max(seg_time + len(seg_audio) / SAMPLE_RATE
                         for seg_audio, seg_time in all_segments)
    total_samples = int(total_duration * SAMPLE_RATE) + int(SAMPLE_RATE * 0.5)
    mix = np.zeros(total_samples, dtype=np.float32)

    for seg_audio, seg_time in all_segments:
        pos = int(seg_time * SAMPLE_RATE)
        end_pos = pos + len(seg_audio)
        if end_pos > len(mix):
            end_pos = len(mix)
            seg_audio = seg_audio[:end_pos - pos]
        if pos < len(mix) and len(seg_audio) > 0:
            mix[pos:pos + len(seg_audio)] += seg_audio

    return mix


def _add_chorus_layer(
    main_vocal: np.ndarray,
    lyrics_lines: list[str],
    scale: list[float],
    bpm: int,
    temp_dir: Path,
    seed: Optional[int] = None,
) -> np.ndarray:
    """Add a harmony chorus layer (detuned + delayed)."""
    if not HAS_EDGE_TTS:
        return main_vocal

    rng = random.Random(seed)
    beat_sec = 60.0 / bpm
    tts_voice = TTS_VOICE_FEMALE

    all_segments = []
    current_time = 0.0

    for line in lyrics_lines:
        words = line.split()
        if not words:
            current_time += beat_sec * 2
            continue
        phrases = _group_words_into_phrases(words, max_per_phrase=3)
        melody = _build_melody_for_line(scale, len(phrases), rng)
        phrase_duration = beat_sec * 1.2

        for phrase_words, target_freq in zip(phrases, melody):
            phrase_text = " ".join(phrase_words)
            tts_file = temp_dir / f"v6_chorus_{abs(hash(phrase_text)) % 10000000}_{int(current_time*1000)}.wav"
            ok = _tts_to_file(phrase_text, tts_file, tts_voice)
            if not ok:
                current_time += phrase_duration
                continue

            try:
                with wave.open(str(tts_file), 'rb') as wf:
                    tts_sr = wf.getframerate()
                    tts_frames = wf.readframes(wf.getnframes())
                    tts_audio = np.frombuffer(tts_frames, dtype=np.int16).astype(np.float32)
                    if wf.getnchannels() > 1:
                        tts_audio = tts_audio.reshape(-1, wf.getnchannels()).mean(axis=1)

                if np.max(np.abs(tts_audio)) > 0:
                    tts_audio = tts_audio / np.max(np.abs(tts_audio)) * 0.95

                # Detuned carrier for chorus effect
                detune_freq = target_freq * 1.03
                tts_duration = len(tts_audio) / tts_sr
                carrier = _make_carrier(detune_freq, tts_duration, sr=tts_sr,
                                        vibrato_depth=0.03, vibrato_rate=4.5)

                max_len = max(len(tts_audio), len(carrier))
                if len(tts_audio) < max_len:
                    tts_audio = np.pad(tts_audio, (0, max_len - len(tts_audio)))
                if len(carrier) < max_len:
                    carrier = np.pad(carrier, (0, max_len - len(carrier)))

                vocoded = _vocoder(tts_audio, carrier, n_fft=2048, hop_length=512)
                vocoded = _lowpass(vocoded, alpha=0.15)
                peak = np.max(np.abs(vocoded))
                if peak > 0:
                    vocoded = vocoded / peak * 0.35

                vocoded_44k = _resample(vocoded, tts_sr, SAMPLE_RATE)
                all_segments.append((vocoded_44k, current_time))
            except Exception as e:
                print(f"  [Chorus vocode error: {e}]", flush=True)
            finally:
                try:
                    tts_file.unlink()
                except Exception:
                    pass

            current_time += phrase_duration
        current_time += beat_sec * 0.4

    if not all_segments:
        return main_vocal

    total_duration = max(seg_time + len(seg_audio) / SAMPLE_RATE
                         for seg_audio, seg_time in all_segments)
    total_samples = max(len(main_vocal), int(total_duration * SAMPLE_RATE) + int(SAMPLE_RATE * 0.5))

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
            chorus_mix[pos:pos + len(seg_audio)] += seg_audio

    return main_vocal + chorus_mix


# ── ═══════════════════════════════════════════════════════════════════════
#  V6 MAIN ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════════

def compose_v6(query: str, output_path: Path, seed: Optional[int] = None,
               let_jarvis_choose: bool = False) -> dict:
    """
    V6 composition: instrumental + vocoder vocals (TTS speech × pitched carrier).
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

    # Step 1: Synthesize instrumental backing
    instrumental = synthesize_instrumental(params, duration, seed=seed)

    # Step 2: Synthesize vocals via vocoder
    vocal_track = np.zeros(len(instrumental), dtype=np.float32)

    if (vocal_request.get("requested") or vocal_request.get("lyrics")) and lyrics_text_lines:
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)

            voice_type = "female" if vocal_request.get("female") else "male"

            narration.append("Generating speech source for the vocal track...")
            narration.append("Running the vocoder: speech spectrum modulating a pitched carrier...")

            main_vocal = _build_vocal_track_v6(
                lyrics_text_lines, scale, params["bpm"],
                voice_type=voice_type, temp_dir=temp_dir, seed=seed,
            )

            if main_vocal is not None and len(main_vocal) > 0:
                narration.append("Vocals synthesized. Applying post-processing...")

                if vocal_request.get("chorus"):
                    narration.append("Layering a harmony chorus with pitch detune...")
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
                narration.append("Mixing vocal track with the instrumental...")
            else:
                narration.append("Vocal synthesis had issues -- instrumental only.")

    # Step 3: Mix with ducking
    vocal_mask = np.abs(vocal_track) > 0.005
    duck_amount = 0.72
    instrumental_ducked = instrumental.copy()
    if np.any(vocal_mask):
        duck_env = np.ones_like(instrumental_ducked)
        duck_env[vocal_mask] = duck_amount
        for i in range(1, len(duck_env)):
            duck_env[i] = 0.96 * duck_env[i] + 0.04 * duck_env[i - 1]
        instrumental_ducked = instrumental_ducked * duck_env

    final_mix = instrumental_ducked * 0.6 + vocal_track * 0.55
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
        "engine": "v6_vocoder",
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("JARVIS Music Composer V6 -- STFT Vocoder self-test")
    print("=" * 50)
    print(f"edge_tts: {'OK' if HAS_EDGE_TTS else 'MISSING'}")
    print(f"scipy: {'OK' if HAS_SCIPY else 'MISSING (fallback to interp)'}")
    print()

    if HAS_EDGE_TTS:
        q = "Write me a 15 second blues song with female vocals"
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
        print("Skipping V6 test -- edge_tts not available.")
