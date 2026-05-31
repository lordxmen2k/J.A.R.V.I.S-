import numpy as np
import wave
import os
import random

SAMPLE_RATE = 44100
TEMPO = 120
BEAT = 60.0 / TEMPO

# C Major pentatonic
SCALE = [261.63, 293.66, 329.63, 392.00, 440.00, 523.25]

def sine_wave(freq, duration, amplitude=0.3):
    t = np.linspace(0, duration, int(SAMPLE_RATE * duration), False)
    wave = amplitude * np.sin(2 * np.pi * freq * t)
    attack = int(SAMPLE_RATE * 0.02)
    release = int(SAMPLE_RATE * 0.1)
    env = np.ones_like(wave)
    env[:attack] = np.linspace(0, 1, attack)
    env[-release:] = np.linspace(1, 0, release)
    return wave * env

def rest(duration):
    return np.zeros(int(SAMPLE_RATE * duration))

random.seed(1780201224)
melody = []
lengths = [0.25, 0.5, 0.5, 0.5, 1.0]

for _ in range(16):
    note = random.choice(SCALE)
    dur = random.choice(lengths) * BEAT
    melody.append(sine_wave(note, dur))
    if random.random() < 0.3:
        melody.append(rest(BEAT * 0.25))

audio = np.concatenate(melody)
peak = np.max(np.abs(audio))
if peak > 0:
    audio = audio / peak
audio = np.int16(audio * 32767)

os.makedirs(r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\melodies", exist_ok=True)
with wave.open(r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\melodies\melody_1780201224.wav", 'w') as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(SAMPLE_RATE)
    wf.writeframes(audio.tobytes())
print("Melody saved to:", r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\melodies\melody_1780201224.wav")
