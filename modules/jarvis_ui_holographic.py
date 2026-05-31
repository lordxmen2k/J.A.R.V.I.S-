"""
jarvis_ui_holographic.py  (v4 — Neural Quantum Interface)
─────────────────────────────────────────────────────────────────────────────
JARVIS Neural Holographic Interface — 1280×720 PyOpenGL window

Layout:
    ┌──────────────────────────────────────────────────────────────────────┐
    │ [◈]──── JARVIS NEURAL INTERFACE ──── CLUSTER MAP ────[◈]            │
    │                                                                       │
    │  COGNITIVE STATE      ◉ ARC REACTOR ◉       MEMORY RINGS            │
    │  [neural web]        quantum field           [ring glow]             │
    │  CLUSTER MAP         orbital rings           RESONANCE               │
    │                      thought beam                                    │
    ├──[●IDLE][●LISTEN][●THINK][●SPEAK]──────── GHOST STATE ─────────────┤
    │  voice spectrogram │ cluster constellation │ quantum gauges          │
    └──────────────────────────────────────────────────────────────────────┘

New in v4:
  • Neural web background — Ghost cluster nodes with energy-weighted edges
  • Quantum field distortion — ripple rings that warp with audio amplitude
  • Voice spectrogram — frequency bars replace flat waveform
  • Ghost cluster constellation — 16 nodes in sphere projection, edges on resonance
  • Orbital data rings — three counter-rotating rings around reactor
  • Thought beam — compound thoughts radiate from reactor on activation
  • Holographic scanline + depth layers — parallax-shifted ambiance
  • All printer references removed — conversational Ghost panels only

Dependencies:
    pip install PyOpenGL PyOpenGL-accelerate glfw numpy
"""

from __future__ import annotations

import math
import threading
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, Callable, List

import numpy as np

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Lazy GL imports
# ─────────────────────────────────────────────────────────────────────────────

def _require_gl():
    try:
        import glfw
        from OpenGL.GL import (
            glClear, glClearColor, glEnable, glDisable,
            glBlendFunc, glLineWidth, glPointSize,
            glBegin, glEnd, glVertex2f,
            glColor4f, glColor3f, glMatrixMode, glLoadIdentity,
            glOrtho, glPushMatrix, glPopMatrix,
            glRotatef, glTranslatef, glScalef,
            glViewport,
            GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT,
            GL_BLEND, GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,
            GL_LINES, GL_LINE_LOOP, GL_LINE_STRIP,
            GL_POINTS, GL_TRIANGLES, GL_TRIANGLE_FAN, GL_TRIANGLE_STRIP,
            GL_PROJECTION, GL_MODELVIEW, GL_DEPTH_TEST,
            GL_QUADS,
        )
        return glfw, {
            "glClear": glClear, "glClearColor": glClearColor,
            "glEnable": glEnable, "glDisable": glDisable,
            "glBlendFunc": glBlendFunc, "glLineWidth": glLineWidth,
            "glPointSize": glPointSize,
            "glBegin": glBegin, "glEnd": glEnd, "glVertex2f": glVertex2f,
            "glColor4f": glColor4f, "glColor3f": glColor3f,
            "glMatrixMode": glMatrixMode, "glLoadIdentity": glLoadIdentity,
            "glOrtho": glOrtho,
            "glPushMatrix": glPushMatrix, "glPopMatrix": glPopMatrix,
            "glRotatef": glRotatef, "glTranslatef": glTranslatef,
            "glScalef": glScalef, "glViewport": glViewport,
            "GL_COLOR_BUFFER_BIT": GL_COLOR_BUFFER_BIT,
            "GL_DEPTH_BUFFER_BIT": GL_DEPTH_BUFFER_BIT,
            "GL_BLEND": GL_BLEND,
            "GL_SRC_ALPHA": GL_SRC_ALPHA,
            "GL_ONE_MINUS_SRC_ALPHA": GL_ONE_MINUS_SRC_ALPHA,
            "GL_LINES": GL_LINES, "GL_LINE_LOOP": GL_LINE_LOOP,
            "GL_LINE_STRIP": GL_LINE_STRIP,
            "GL_POINTS": GL_POINTS,
            "GL_TRIANGLES": GL_TRIANGLES,
            "GL_TRIANGLE_FAN": GL_TRIANGLE_FAN,
            "GL_TRIANGLE_STRIP": GL_TRIANGLE_STRIP,
            "GL_PROJECTION": GL_PROJECTION, "GL_MODELVIEW": GL_MODELVIEW,
            "GL_DEPTH_TEST": GL_DEPTH_TEST, "GL_QUADS": GL_QUADS,
        }
    except ImportError as e:
        raise RuntimeError(
            f"PyOpenGL / glfw not found: {e}\n"
            "Install: pip install PyOpenGL PyOpenGL-accelerate glfw"
        ) from e


# ─────────────────────────────────────────────────────────────────────────────
# Shared state bus  (no printer data)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SharedUIState:
    jarvis_mode:        str         = "idle"
    waveform:           list        = field(default_factory=lambda: [0.0] * 256)
    waveform_ptr:       int         = 0
    resonance_bars:     list        = field(default_factory=lambda: [0.0] * 16)
    thought_text:       str         = ""
    thought_alpha:      float       = 0.0
    thought_beam_angle: float       = 0.0   # radians — direction thought shoots
    thought_beam_life:  float       = 0.0   # 0→1 beam active
    last_transcript:    str         = ""
    attention_state:    str         = "idle"
    # Ghost cognitive state
    dominant_cluster:   str         = ""
    dominant_bounce:    float       = 0.0
    resonance_pairs:    list        = field(default_factory=list)
    cluster_labels:     list        = field(default_factory=list)
    avg_energy:         float       = 0.0
    # Memory ring glow levels (3 rings)
    ring_glow:          list        = field(default_factory=lambda: [0.0, 0.0, 0.0])
    # Mute state
    muted:              bool        = False
    muted_until:        float       = 0.0
    # Top banner
    top_status_text:    str         = "NEURAL INTERFACE ONLINE"


class UIStateManager:
    def __init__(self) -> None:
        self.lock  = threading.Lock()
        self.state = SharedUIState()

    def update_mode(self, mode: str) -> None:
        with self.lock:
            self.state.jarvis_mode = mode

    def push_waveform_sample(self, amplitude: float) -> None:
        with self.lock:
            s = self.state
            n = len(s.waveform)
            s.waveform[s.waveform_ptr % n] = max(0.0, min(1.0, amplitude))
            s.waveform_ptr += 1
            # Ring glow from audio energy
            s.ring_glow[0] = min(1.0, s.ring_glow[0] * 0.95 + amplitude * 0.8)
            s.ring_glow[1] = min(1.0, s.ring_glow[1] * 0.97 + amplitude * 0.4)
            s.ring_glow[2] = min(1.0, s.ring_glow[2] * 0.99 + amplitude * 0.2)

    def update_resonance(self, bars: list, pairs: list = None,
                         dominant: str = "", bounce: float = 0.0,
                         labels: list = None, avg_energy: float = 0.0) -> None:
        with self.lock:
            self.state.resonance_bars    = bars[:16]
            self.state.resonance_pairs   = pairs or []
            self.state.dominant_cluster  = dominant
            self.state.dominant_bounce   = bounce
            self.state.cluster_labels    = labels or []
            self.state.avg_energy        = avg_energy

    def show_thought(self, text: str, beam_angle: float = None) -> None:
        with self.lock:
            self.state.thought_text      = text
            self.state.thought_alpha     = 1.0
            self.state.thought_beam_life = 1.0
            self.state.thought_beam_angle = (
                beam_angle if beam_angle is not None
                else (time.time() % (2 * math.pi))
            )

    def tick_thought_fade(self, dt: float) -> None:
        with self.lock:
            s = self.state
            if s.thought_alpha > 0.0:
                s.thought_alpha     = max(0.0, s.thought_alpha - dt * 0.07)
                s.thought_beam_life = max(0.0, s.thought_beam_life - dt * 0.4)

    def update_top_status(self, text: str) -> None:
        with self.lock:
            self.state.top_status_text = text

    def set_muted(self, muted: bool, duration: float = 0.0) -> None:
        with self.lock:
            self.state.muted = muted
            self.state.muted_until = time.time() + duration if muted else 0.0

    def snapshot(self):
        import copy
        with self.lock:
            return copy.copy(self.state)


# ─────────────────────────────────────────────────────────────────────────────
# Colour palette
# ─────────────────────────────────────────────────────────────────────────────

C_BG         = (0.010, 0.035, 0.055, 1.0)
C_CYAN       = (0.000, 0.898, 1.000)
C_CYAN_DIM   = (0.000, 0.376, 0.439)
C_CYAN_GLOW  = (0.000, 1.000, 0.941)
C_VIOLET     = (0.533, 0.267, 1.000)
C_VIOLET_DIM = (0.220, 0.110, 0.440)
C_GREEN      = (0.000, 1.000, 0.502)
C_GREEN_DIM  = (0.000, 0.400, 0.200)
C_ORANGE     = (1.000, 0.533, 0.000)
C_RED        = (1.000, 0.200, 0.200)
C_YELLOW     = (1.000, 0.867, 0.000)
C_GOLD       = (1.000, 0.780, 0.200)
C_PINK       = (1.000, 0.200, 0.600)
C_TEAL       = (0.000, 0.800, 0.600)

MODE_COLOR = {
    "idle":      C_CYAN_DIM,
    "listening": C_GREEN,
    "thinking":  C_VIOLET,
    "speaking":  C_CYAN_GLOW,
    "muted":     C_RED,
}

# Cluster index → unique colour for constellation
_CLUSTER_COLS = [
    C_CYAN, C_TEAL, C_GREEN, C_VIOLET, C_GOLD, C_PINK,
    C_ORANGE, C_CYAN_GLOW, C_GREEN_DIM, C_VIOLET_DIM,
    C_YELLOW, C_RED, C_CYAN_DIM, C_GREEN, C_TEAL, C_VIOLET,
]


def _pulse(t: float, freq: float = 1.0, phase: float = 0.0) -> float:
    return (math.sin(2 * math.pi * freq * t + phase) + 1.0) * 0.5


def _lerp(a, b, t):
    return a + (b - a) * t


def _energy_col(v: float):
    """Map 0→1 energy value to a colour (cyan→green→yellow→orange→red)."""
    stops = [
        (0.00, 0.75, 0.95),
        (0.00, 1.00, 0.50),
        (0.90, 1.00, 0.10),
        (1.00, 0.50, 0.00),
    ]
    idx = min(int(v * (len(stops) - 1)), len(stops) - 2)
    f   = v * (len(stops) - 1) - idx
    a, b = stops[idx], stops[idx + 1]
    return tuple(a[i] + (b[i] - a[i]) * f for i in range(3))


# ─────────────────────────────────────────────────────────────────────────────
# Low-level draw primitives
# ─────────────────────────────────────────────────────────────────────────────

def _rect(gl, x, y, w, h, col, alpha):
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_QUADS"])
    gl["glVertex2f"](x,     y)
    gl["glVertex2f"](x + w, y)
    gl["glVertex2f"](x + w, y + h)
    gl["glVertex2f"](x,     y + h)
    gl["glEnd"]()


def _rect_outline(gl, x, y, w, h, col, alpha, lw=0.5):
    gl["glLineWidth"](lw)
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_LINE_LOOP"])
    gl["glVertex2f"](x,     y)
    gl["glVertex2f"](x + w, y)
    gl["glVertex2f"](x + w, y + h)
    gl["glVertex2f"](x,     y + h)
    gl["glEnd"]()


def _circle(gl, cx, cy, r, segs, col, alpha, lw=1.0):
    gl["glLineWidth"](lw)
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_LINE_LOOP"])
    for k in range(segs):
        a = 2 * math.pi * k / segs
        gl["glVertex2f"](cx + r * math.cos(a), cy + r * math.sin(a))
    gl["glEnd"]()


def _circle_fill(gl, cx, cy, r, segs, col, alpha):
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_TRIANGLE_FAN"])
    gl["glVertex2f"](cx, cy)
    for k in range(segs + 1):
        a = 2 * math.pi * k / segs
        gl["glVertex2f"](cx + r * math.cos(a), cy + r * math.sin(a))
    gl["glEnd"]()


def _arc(gl, cx, cy, r, a_start, a_end, segs, col, alpha, lw=1.0):
    gl["glLineWidth"](lw)
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_LINE_STRIP"])
    for i in range(segs + 1):
        a = a_start + (a_end - a_start) * i / segs
        gl["glVertex2f"](cx + r * math.cos(a), cy + r * math.sin(a))
    gl["glEnd"]()


def _line(gl, x0, y0, x1, y1, col, alpha, lw=1.0):
    gl["glLineWidth"](lw)
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_LINES"])
    gl["glVertex2f"](x0, y0)
    gl["glVertex2f"](x1, y1)
    gl["glEnd"]()


def _hline(gl, x, y, w, col, alpha, lw=0.5):
    _line(gl, x, y, x + w, y, col, alpha, lw)


def _corner_bracket(gl, x, y, size, flip_x, flip_y, col, alpha, lw=1.5):
    sx = -1 if flip_x else 1
    sy = -1 if flip_y else 1
    gl["glLineWidth"](lw)
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_LINE_STRIP"])
    gl["glVertex2f"](x + sx * size, y)
    gl["glVertex2f"](x,             y)
    gl["glVertex2f"](x,             y + sy * size)
    gl["glEnd"]()


def _panel_bg(gl, x, y, w, h, col=None, alpha_bg=0.40):
    col = col or (0.000, 0.055, 0.090)
    _rect(gl, x, y, w, h, col, alpha_bg)
    _rect_outline(gl, x, y, w, h, C_CYAN, 0.30, lw=0.5)


def _bar_graph(gl, x, y, w, h, frac, col_bg, col_fill,
               alpha_bg=0.20, alpha_fill=0.85):
    _rect(gl, x, y, w, h, col_bg,  alpha_bg)
    _rect(gl, x, y, max(0, min(w, w * frac)), h, col_fill, alpha_fill)


# ─────────────────────────────────────────────────────────────────────────────
# Dot-matrix pixel font  (3×5)
# ─────────────────────────────────────────────────────────────────────────────

_FONT3x5 = {
    ' ': [0b000,0b000,0b000,0b000,0b000],
    '0': [0b111,0b101,0b101,0b101,0b111],
    '1': [0b010,0b110,0b010,0b010,0b111],
    '2': [0b111,0b001,0b111,0b100,0b111],
    '3': [0b111,0b001,0b111,0b001,0b111],
    '4': [0b101,0b101,0b111,0b001,0b001],
    '5': [0b111,0b100,0b111,0b001,0b111],
    '6': [0b111,0b100,0b111,0b101,0b111],
    '7': [0b111,0b001,0b011,0b010,0b010],
    '8': [0b111,0b101,0b111,0b101,0b111],
    '9': [0b111,0b101,0b111,0b001,0b111],
    'A': [0b111,0b101,0b111,0b101,0b101],
    'B': [0b110,0b101,0b110,0b101,0b110],
    'C': [0b111,0b100,0b100,0b100,0b111],
    'D': [0b110,0b101,0b101,0b101,0b110],
    'E': [0b111,0b100,0b111,0b100,0b111],
    'F': [0b111,0b100,0b111,0b100,0b100],
    'G': [0b111,0b100,0b101,0b101,0b111],
    'H': [0b101,0b101,0b111,0b101,0b101],
    'I': [0b111,0b010,0b010,0b010,0b111],
    'J': [0b001,0b001,0b001,0b101,0b111],
    'K': [0b101,0b101,0b110,0b101,0b101],
    'L': [0b100,0b100,0b100,0b100,0b111],
    'M': [0b101,0b111,0b101,0b101,0b101],
    'N': [0b101,0b111,0b111,0b111,0b101],
    'O': [0b111,0b101,0b101,0b101,0b111],
    'P': [0b111,0b101,0b111,0b100,0b100],
    'Q': [0b111,0b101,0b101,0b111,0b011],
    'R': [0b110,0b101,0b110,0b101,0b101],
    'S': [0b111,0b100,0b111,0b001,0b111],
    'T': [0b111,0b010,0b010,0b010,0b010],
    'U': [0b101,0b101,0b101,0b101,0b111],
    'V': [0b101,0b101,0b101,0b010,0b010],
    'W': [0b101,0b101,0b111,0b111,0b101],
    'X': [0b101,0b101,0b010,0b101,0b101],
    'Y': [0b101,0b101,0b010,0b010,0b010],
    'Z': [0b111,0b001,0b010,0b100,0b111],
    '/': [0b001,0b001,0b010,0b100,0b100],
    '%': [0b101,0b001,0b010,0b100,0b101],
    '.': [0b000,0b000,0b000,0b000,0b010],
    ':': [0b000,0b010,0b000,0b010,0b000],
    '-': [0b000,0b000,0b111,0b000,0b000],
    '+': [0b000,0b010,0b111,0b010,0b000],
    '°': [0b110,0b110,0b000,0b000,0b000],
    '!': [0b010,0b010,0b010,0b000,0b010],
    '?': [0b111,0b001,0b011,0b000,0b010],
    '#': [0b101,0b111,0b101,0b111,0b101],
    '_': [0b000,0b000,0b000,0b000,0b111],
    '(': [0b011,0b010,0b010,0b010,0b011],
    ')': [0b110,0b010,0b010,0b010,0b110],
    '>': [0b100,0b010,0b001,0b010,0b100],
    '<': [0b001,0b010,0b100,0b010,0b001],
    '|': [0b010,0b010,0b010,0b010,0b010],
    '*': [0b101,0b010,0b111,0b010,0b101],
    '~': [0b000,0b000,0b010,0b101,0b010],
    '◈': [0b010,0b111,0b101,0b111,0b010],
}


def _text_width(text: str, px: int = 2) -> int:
    n = len(text)
    return n * (3 * px + px) - px


def _draw_text(gl, text: str, x: float, y: float,
               col, alpha: float = 1.0, px: int = 2) -> float:
    text = text.upper()
    cx   = x
    gl["glPointSize"](float(px))
    gl["glColor4f"](*col, alpha)
    gl["glBegin"](gl["GL_POINTS"])
    for ch in text:
        rows = _FONT3x5.get(ch, _FONT3x5.get('?', [0]*5))
        for row_i, row_bits in enumerate(rows):
            ry = y + (4 - row_i) * px
            for col_i in range(3):
                if row_bits & (1 << (2 - col_i)):
                    gl["glVertex2f"](cx + col_i * px + px * 0.5, ry + px * 0.5)
        cx += 4 * px
    gl["glEnd"]()
    return cx - px


# ─────────────────────────────────────────────────────────────────────────────
# Neural web background
# ─────────────────────────────────────────────────────────────────────────────

def _draw_neural_web(gl, W, H, t, resonance_bars, resonance_pairs, alpha_scale=1.0):
    n = 16
    base_pos = []
    for i in range(n):
        seed_x = (i * 7919 + 1234567) % 100000 / 100000.0
        seed_y = (i * 6271 + 9876543) % 100000 / 100000.0
        cx_frac = 0.12 + seed_x * 0.76
        cy_frac = 0.18 + seed_y * 0.64
        base_pos.append((cx_frac, cy_frac))

    positions = []
    for i, (bx, by) in enumerate(base_pos):
        drift_r = 0.015
        dx = drift_r * math.sin(t * 0.07 + i * 1.1)
        dy = drift_r * math.cos(t * 0.05 + i * 0.9)
        px = max(0.08, min(0.92, bx + dx))
        py = max(0.15, min(0.82, by + dy))
        positions.append((px * W, py * H))

    resonating_idx = {i for pair in resonance_pairs for i in pair}

    gl["glLineWidth"](0.6)
    for i in range(n):
        for j in range(i + 1, n):
            xi, yi = positions[i]
            xj, yj = positions[j]
            dist = math.hypot(xj - xi, yj - yi)
            if dist > W * 0.28:
                continue
            is_res = (i, j) in [(a, b) for a, b in resonance_pairs] or \
                     (j, i) in [(a, b) for a, b in resonance_pairs]
            ei = resonance_bars[i] if i < len(resonance_bars) else 0.0
            ej = resonance_bars[j] if j < len(resonance_bars) else 0.0
            edge_e = (ei + ej) * 0.5
            if is_res:
                p = _pulse(t, 2.5, i * 0.4)
                alpha = (0.35 + p * 0.45) * alpha_scale
                col   = _energy_col(0.85)
                lw    = 1.2
            else:
                alpha = max(0.0, edge_e * 0.18 - dist / (W * 0.5)) * alpha_scale
                if alpha < 0.01:
                    continue
                col = C_CYAN_DIM
                lw  = 0.5
            gl["glLineWidth"](lw)
            gl["glColor4f"](*col, alpha)
            gl["glBegin"](gl["GL_LINES"])
            gl["glVertex2f"](xi, yi)
            gl["glVertex2f"](xj, yj)
            gl["glEnd"]()

    for i, (nx, ny) in enumerate(positions):
        val   = resonance_bars[i] if i < len(resonance_bars) else 0.0
        is_r  = i in resonating_idx
        col   = _CLUSTER_COLS[i % len(_CLUSTER_COLS)]
        if is_r:
            p     = _pulse(t, 3.0, i * 0.5)
            alpha = (0.65 + p * 0.35) * alpha_scale
            r     = 3.5 + p * 2.0
            _circle_fill(gl, nx, ny, r + 4, 12, col, alpha * 0.18)
        else:
            alpha = max(0.12, val * 0.55) * alpha_scale
            r     = 2.0 + val * 2.5
        _circle_fill(gl, nx, ny, r, 10, col, alpha)


# ─────────────────────────────────────────────────────────────────────────────
# Quantum field distortion rings
# ─────────────────────────────────────────────────────────────────────────────

def _draw_quantum_field(gl, cx, cy, t, pulse, mode, ring_glows):
    if mode == "speaking":
        field_col = C_CYAN_GLOW
        n_rings   = 7
    elif mode == "listening":
        field_col = C_GREEN
        n_rings   = 5
    elif mode == "thinking":
        field_col = C_VIOLET
        n_rings   = 6
    else:
        field_col = C_CYAN_DIM
        n_rings   = 4

    for k in range(n_rings):
        phase_offset = k * 0.8
        base_r = 130 + k * 28
        r = base_r + _pulse(t, 0.4 + k * 0.15, phase_offset) * 22 * (1 + pulse * 0.5)
        rx = r * (1.0 + pulse * 0.12 * math.sin(t * 1.7 + k))
        ry = r * (1.0 - pulse * 0.08 * math.cos(t * 1.3 + k))
        alpha = (0.04 + (n_rings - k) * 0.008 + ring_glows[k % 3] * 0.06)
        alpha *= (1.0 + pulse * 0.4)
        lw    = 0.4 + k * 0.08

        gl["glLineWidth"](lw)
        gl["glColor4f"](*field_col, alpha)
        segs = 64
        gl["glBegin"](gl["GL_LINE_LOOP"])
        for s in range(segs):
            a = 2 * math.pi * s / segs
            warp = 1.0 + pulse * 0.06 * math.sin(a * 3 + t * 2)
            gl["glVertex2f"](cx + rx * math.cos(a) * warp,
                             cy + ry * math.sin(a) * warp)
        gl["glEnd"]()


# ─────────────────────────────────────────────────────────────────────────────
# Enhanced arc reactor
# ─────────────────────────────────────────────────────────────────────────────

def _draw_arc_reactor(gl, cx, cy, t, pulse, mode, ring_angle):
    if mode == "speaking":
        core_col = C_CYAN_GLOW; ring_col = C_CYAN_GLOW; rot_spd = 3.0
    elif mode == "listening":
        core_col = C_GREEN;     ring_col = C_GREEN;     rot_spd = 0.9
    elif mode == "thinking":
        p2 = _pulse(t, 0.7)
        core_col = (_lerp(0.30, 0.55, p2), 0.40, 1.00)
        ring_col = C_VIOLET;    rot_spd = 1.6
    else:
        core_col = C_CYAN;      ring_col = C_CYAN;      rot_spd = 0.25

    ang = math.radians(ring_angle * rot_spd)

    for r_off in range(3):
        r = 105 + pulse * 22 + r_off * 14
        _circle(gl, cx, cy, r, 80, ring_col,
                (0.04 + pulse * 0.06) * (1.0 - r_off * 0.25), lw=0.4)

    outer_r = 82 + pulse * 10
    segs = 72
    for k in range(segs):
        if k % 5 in (3, 4):
            continue
        a0 = 2 * math.pi * k       / segs + ang
        a1 = 2 * math.pi * (k + 1) / segs + ang
        gl["glLineWidth"](1.3)
        gl["glColor4f"](*ring_col, 0.28 + pulse * 0.52)
        gl["glBegin"](gl["GL_LINES"])
        gl["glVertex2f"](cx + outer_r * math.cos(a0), cy + outer_r * math.sin(a0))
        gl["glVertex2f"](cx + outer_r * math.cos(a1), cy + outer_r * math.sin(a1))
        gl["glEnd"]()

    gl["glLineWidth"](1.8)
    gl["glColor4f"](*ring_col, 0.55 + pulse * 0.35)
    for k in range(12):
        a    = 2 * math.pi * k / 12 + ang * 0.5
        tick = 10 if k % 3 == 0 else 6
        gl["glBegin"](gl["GL_LINES"])
        gl["glVertex2f"](cx + (outer_r - tick) * math.cos(a),
                         cy + (outer_r - tick) * math.sin(a))
        gl["glVertex2f"](cx + (outer_r + tick) * math.cos(a),
                         cy + (outer_r + tick) * math.sin(a))
        gl["glEnd"]()

    mid_r = 64 + pulse * 8
    _circle(gl, cx, cy, mid_r, 64, ring_col, 0.50 + pulse * 0.35, lw=1.8)
    _circle(gl, cx, cy, mid_r - 6, 64, ring_col, 0.18 + pulse * 0.20, lw=0.8)

    hex_r = 44 + pulse * 4
    ang_h = -ang * 0.4
    gl["glLineWidth"](1.2)
    gl["glColor4f"](*ring_col, 0.60 + pulse * 0.25)
    gl["glBegin"](gl["GL_LINE_LOOP"])
    for k in range(6):
        a = 2 * math.pi * k / 6 + ang_h
        gl["glVertex2f"](cx + hex_r * math.cos(a), cy + hex_r * math.sin(a))
    gl["glEnd"]()

    tri_r = 32 + pulse * 4
    ang_t = -ang * 0.7
    gl["glLineWidth"](1.0)
    gl["glColor4f"](*ring_col, 0.45 + pulse * 0.35)
    gl["glBegin"](gl["GL_LINE_LOOP"])
    for k in range(3):
        a = 2 * math.pi * k / 3 + ang_t
        gl["glVertex2f"](cx + tri_r * math.cos(a), cy + tri_r * math.sin(a))
    gl["glEnd"]()

    core_r = 18 + pulse * 5
    for layer in range(4):
        r_l   = core_r + layer * 4
        a_l   = (0.50 - layer * 0.12) * (0.5 + pulse * 0.5)
        _circle_fill(gl, cx, cy, r_l, 32, core_col, a_l)
    _circle(gl, cx, cy, core_r, 40, core_col, 1.0, lw=2.5)
    _circle_fill(gl, cx, cy, 5 + pulse * 3, 24, (1.0, 1.0, 1.0), 0.65 + pulse * 0.35)


# ─────────────────────────────────────────────────────────────────────────────
# Three orbital data rings
# ─────────────────────────────────────────────────────────────────────────────

def _draw_orbital_rings(gl, cx, cy, t, pulse, mode, ring_angle):
    if mode == "thinking":
        cols = [C_VIOLET, C_CYAN, C_VIOLET_DIM]
        speeds = [1.0, -0.6, 0.4]
        radii  = [100, 108, 116]
    elif mode == "speaking":
        cols = [C_CYAN_GLOW, C_GREEN, C_CYAN]
        speeds = [2.0, -1.2, 0.8]
        radii  = [98, 106, 114]
    elif mode == "listening":
        cols = [C_GREEN, C_CYAN, C_GREEN_DIM]
        speeds = [0.7, -0.4, 0.3]
        radii  = [99, 107, 115]
    else:
        cols = [C_CYAN_DIM, C_CYAN_DIM, C_CYAN_DIM]
        speeds = [0.2, -0.1, 0.15]
        radii  = [97, 105, 113]

    marker_sizes = [8, 6, 5]
    marker_counts = [3, 4, 6]

    for ring_i in range(3):
        r     = radii[ring_i] + pulse * 5
        col   = cols[ring_i]
        speed = speeds[ring_i]
        ang   = math.radians(ring_angle * speed)
        n_mk  = marker_counts[ring_i]
        mk_sz = marker_sizes[ring_i]

        segs = 60
        for k in range(segs):
            if k % 6 in (4, 5):
                continue
            a0 = 2 * math.pi * k / segs + ang
            a1 = 2 * math.pi * (k+1) / segs + ang
            alpha = 0.12 + pulse * 0.12
            gl["glLineWidth"](0.7)
            gl["glColor4f"](*col, alpha)
            gl["glBegin"](gl["GL_LINES"])
            gl["glVertex2f"](cx + r * math.cos(a0), cy + r * math.sin(a0))
            gl["glVertex2f"](cx + r * math.cos(a1), cy + r * math.sin(a1))
            gl["glEnd"]()

        for m in range(n_mk):
            ma     = ang + 2 * math.pi * m / n_mk
            mx     = cx + r * math.cos(ma)
            my     = cy + r * math.sin(ma)
            p_mk   = _pulse(t, 1.5 + ring_i * 0.4, m * 1.1)
            a_mk   = 0.55 + p_mk * 0.40
            gl["glLineWidth"](1.2)
            gl["glColor4f"](*col, a_mk)
            gl["glBegin"](gl["GL_LINES"])
            gl["glVertex2f"](mx - mk_sz * 0.5, my)
            gl["glVertex2f"](mx + mk_sz * 0.5, my)
            gl["glVertex2f"](mx, my - mk_sz * 0.5)
            gl["glVertex2f"](mx, my + mk_sz * 0.5)
            gl["glEnd"]()
            _circle(gl, mx, my, mk_sz * 0.7, 8, col, a_mk * 0.6, lw=0.6)


# ─────────────────────────────────────────────────────────────────────────────
# Thought beam
# ─────────────────────────────────────────────────────────────────────────────

def _draw_thought_beam(gl, cx, cy, W, H, beam_angle, beam_life, t):
    if beam_life < 0.01:
        return
    dx = math.cos(beam_angle)
    dy = math.sin(beam_angle)
    length = max(W, H) * 1.2
    ex = cx + dx * length
    ey = cy + dy * length

    alpha_core = beam_life * 0.85
    alpha_glow = beam_life * 0.30

    gl["glLineWidth"](6.0)
    gl["glColor4f"](*C_CYAN, alpha_glow * 0.4)
    gl["glBegin"](gl["GL_LINES"])
    gl["glVertex2f"](cx, cy)
    gl["glVertex2f"](ex, ey)
    gl["glEnd"]()

    gl["glLineWidth"](2.0)
    gl["glColor4f"](*C_CYAN_GLOW, alpha_core * 0.8)
    gl["glBegin"](gl["GL_LINES"])
    gl["glVertex2f"](cx, cy)
    gl["glVertex2f"](ex, ey)
    gl["glEnd"]()

    gl["glLineWidth"](0.8)
    gl["glColor4f"](1.0, 1.0, 1.0, alpha_core * 0.6)
    gl["glBegin"](gl["GL_LINES"])
    gl["glVertex2f"](cx, cy)
    gl["glVertex2f"](ex, ey)
    gl["glEnd"]()

    for k in range(4):
        dist = (beam_life * 0.6 + k * 0.18) % 1.0 * length * 0.8
        rx   = cx + dx * dist
        ry   = cy + dy * dist
        r    = 8 + k * 3
        ring_alpha = beam_life * (1.0 - dist / length) * 0.7
        _circle(gl, rx, ry, r, 12, C_CYAN_GLOW, ring_alpha, lw=0.8)


# ─────────────────────────────────────────────────────────────────────────────
# Voice spectrogram
# ─────────────────────────────────────────────────────────────────────────────

def _draw_voice_spectrogram(gl, ui, x0, y0, w, h, t):
    buf  = ui.waveform
    n    = len(buf)
    mode = ui.jarvis_mode
    N_BANDS = 48

    if mode == "listening":
        col_hi = C_GREEN;     col_lo = C_GREEN_DIM;    alpha = 0.90
    elif mode == "thinking":
        col_hi = C_VIOLET;    col_lo = C_VIOLET_DIM;   alpha = 0.85
    elif mode == "speaking":
        col_hi = C_CYAN_GLOW; col_lo = C_CYAN;         alpha = 0.95
    else:
        col_hi = C_CYAN_DIM;  col_lo = (0.0, 0.15, 0.20); alpha = 0.40

    band_w  = max(1.5, (w - (N_BANDS - 1) * 1.5) / N_BANDS)
    chunk   = max(1, n // N_BANDS)

    for i in range(N_BANDS):
        start = i * chunk
        end   = min(n, start + chunk)
        band_samples = [buf[(start + k) % n] for k in range(end - start)]
        amp  = sum(band_samples) / max(1, len(band_samples))

        if mode in ("thinking", "idle"):
            amp += _pulse(t, 1.2 + i * 0.08, i * 0.4) * 0.15 * amp

        bh   = max(2.0, amp * (h - 6))
        bx   = x0 + i * (band_w + 1.5)

        frac = amp
        col  = tuple(_lerp(col_lo[k], col_hi[k], frac) for k in range(3))

        _rect(gl, bx - 1, y0, band_w + 2, bh, col, alpha * 0.15)
        _rect(gl, bx, y0, band_w, bh, col, alpha * 0.85)
        if bh > 4:
            _rect(gl, bx, y0 + bh - 2, band_w, 2, (1.0, 1.0, 1.0), alpha * 0.30)

    gl["glLineWidth"](0.5)
    for i in range(N_BANDS):
        start = i * chunk
        end   = min(n, start + chunk)
        band_samples = [buf[(start + k) % n] for k in range(end - start)]
        amp  = sum(band_samples) / max(1, len(band_samples)) * 0.4
        bh   = max(1.0, amp * (h * 0.25))
        bx   = x0 + i * (band_w + 1.5)
        frac = amp
        col  = tuple(_lerp(col_lo[k], col_hi[k], frac) for k in range(3))
        _rect(gl, bx, y0 - bh, band_w, bh, col, alpha * 0.20)


# ─────────────────────────────────────────────────────────────────────────────
# Ghost cluster constellation
# ─────────────────────────────────────────────────────────────────────────────

def _draw_cluster_constellation(gl, ui, snap, x0, y0, w, h, t):
    n      = 16
    cx_off = x0 + w * 0.5
    cy_off = y0 + h * 0.55
    rw     = w * 0.46
    rh     = h * 0.40

    golden = math.pi * (3.0 - math.sqrt(5.0))
    pos2d  = []
    for i in range(n):
        y_s   = 1.0 - (i / float(n - 1)) * 2.0
        r_s   = math.sqrt(max(0.0, 1.0 - y_s * y_s))
        phi   = golden * i
        phi  += t * 0.08
        proj_x = r_s * math.cos(phi)
        proj_y = y_s
        z      = r_s * math.sin(phi)
        depth  = 0.5 + z * 0.5
        px     = cx_off + proj_x * rw
        py     = cy_off + proj_y * rh
        pos2d.append((px, py, depth))

    resonating_idx = {i for pair in snap.resonance_pairs for i in pair}

    gl["glLineWidth"](0.5)
    for pair in snap.resonance_pairs:
        if pair[0] >= n or pair[1] >= n:
            continue
        xi, yi, di = pos2d[pair[0]]
        xj, yj, dj = pos2d[pair[1]]
        p = _pulse(t, 2.5, pair[0] * 0.4)
        alpha = (0.30 + p * 0.50)
        col   = _energy_col(0.8)
        gl["glLineWidth"](0.9)
        gl["glColor4f"](*col, alpha)
        gl["glBegin"](gl["GL_LINES"])
        gl["glVertex2f"](xi, yi)
        gl["glVertex2f"](xj, yj)
        gl["glEnd"]()

    for i in range(n):
        for j in range(i + 1, n):
            xi, yi, di = pos2d[i]
            xj, yj, dj = pos2d[j]
            dist = math.hypot(xj - xi, yj - yi)
            if dist > w * 0.2:
                continue
            ei = ui.resonance_bars[i] if i < n else 0.0
            ej = ui.resonance_bars[j] if j < n else 0.0
            alpha = (ei + ej) * 0.04
            if alpha < 0.005:
                continue
            gl["glLineWidth"](0.3)
            gl["glColor4f"](*C_CYAN_DIM, alpha)
            gl["glBegin"](gl["GL_LINES"])
            gl["glVertex2f"](xi, yi)
            gl["glVertex2f"](xj, yj)
            gl["glEnd"]()

    for i, (px, py, depth) in enumerate(pos2d):
        val  = ui.resonance_bars[i] if i < len(ui.resonance_bars) else 0.0
        is_r = i in resonating_idx
        col  = _CLUSTER_COLS[i % len(_CLUSTER_COLS)]
        sz   = (2.5 + val * 3.0 + depth * 1.5)
        if is_r:
            p     = _pulse(t, 3.0, i * 0.5)
            alpha = 0.70 + p * 0.30
            sz   += p * 2.0
            _circle_fill(gl, px, py, sz + 3, 8, col, alpha * 0.20)
        else:
            alpha = max(0.15, val * 0.65 * depth)
        _circle_fill(gl, px, py, sz, 8, col, alpha)
        if is_r:
            _circle(gl, px, py, sz + 1.5, 8, col, alpha * 0.6, lw=0.7)


# ─────────────────────────────────────────────────────────────────────────────
# Quantum arc gauges
# ─────────────────────────────────────────────────────────────────────────────

def _draw_quantum_gauge(gl, cx, cy, r, value, label, t, col=None):
    col    = col or C_CYAN
    start  = math.pi * 1.15
    span   = math.pi * 1.70
    segs   = 48
    frac   = max(0.0, min(1.0, value))
    ecol   = _energy_col(frac)

    gl["glLineWidth"](2.5)
    gl["glColor4f"](*C_CYAN_DIM, 0.25)
    gl["glBegin"](gl["GL_LINE_STRIP"])
    for i in range(segs + 1):
        a = start + span * (i / segs)
        gl["glVertex2f"](cx + math.cos(a) * r, cy + math.sin(a) * r)
    gl["glEnd"]()

    gl["glLineWidth"](2.8)
    gl["glColor4f"](*ecol, 0.90)
    gl["glBegin"](gl["GL_LINE_STRIP"])
    for i in range(int(segs * frac) + 1):
        a = start + span * (i / segs)
        gl["glVertex2f"](cx + math.cos(a) * r, cy + math.sin(a) * r)
    gl["glEnd"]()

    if frac > 0.01:
        cap_a = start + span * frac
        cap_x = cx + math.cos(cap_a) * r
        cap_y = cy + math.sin(cap_a) * r
        p = _pulse(t, 2.0)
        _circle_fill(gl, cap_x, cap_y, 3 + p * 2, 8, ecol, 0.80 + p * 0.20)

    val_str = f"{int(frac * 100)}"
    vw = _text_width(val_str, px=2)
    _draw_text(gl, val_str, cx - vw // 2, cy - 4, ecol, 0.90, px=2)
    lw = _text_width(label, px=1)
    _draw_text(gl, label, cx - lw // 2, cy - 12, C_CYAN_DIM, 0.60, px=1)


# ─────────────────────────────────────────────────────────────────────────────
# Ambient effects
# ─────────────────────────────────────────────────────────────────────────────

def _draw_hex_grid(gl, W, H, t, alpha=0.022):
    HEX_R = 32
    HEX_H = HEX_R * math.sqrt(3)
    cols  = int(W / (HEX_R * 1.5)) + 3
    rows  = int(H / HEX_H) + 3
    gl["glLineWidth"](0.35)
    gl["glColor4f"](*C_CYAN, alpha)
    gl["glBegin"](gl["GL_LINES"])
    for row in range(-1, rows):
        for col in range(-1, cols):
            cx = col * HEX_R * 3.0 + (HEX_R * 1.5 if row % 2 else 0)
            cy = row * HEX_H
            for k in range(6):
                a0 = math.pi / 6 + math.pi * k / 3
                a1 = math.pi / 6 + math.pi * (k + 1) / 3
                gl["glVertex2f"](cx + HEX_R * math.cos(a0),
                                 cy + HEX_R * math.sin(a0))
                gl["glVertex2f"](cx + HEX_R * math.cos(a1),
                                 cy + HEX_R * math.sin(a1))
    gl["glEnd"]()


def _draw_data_particles(gl, W, H, t, n=32):
    gl["glPointSize"](1.5)
    base = 97531
    rng  = []
    for i in range(n * 4):
        base = (base * 1664525 + 1013904223) & 0xFFFFFFFF
        rng.append(base / 0xFFFFFFFF)
    for i in range(n):
        px    = (rng[i] * W + t * (5 + rng[i+1] * 14)) % W
        py    = rng[i+2] * (H * 0.80) + H * 0.12
        alpha = 0.10 + rng[i+3] * 0.25 * abs(math.sin(t * 0.6 + i))
        frac  = py / H
        col   = _energy_col(frac * 0.6)
        gl["glColor4f"](*col, alpha)
        gl["glBegin"](gl["GL_POINTS"])
        gl["glVertex2f"](px, py)
        gl["glEnd"]()


def _draw_scan_line(gl, W, H, t):
    scan_y = H - (t * 55) % H
    _rect(gl, 0, int(scan_y), W, 1, C_CYAN, 0.035)
    _rect(gl, 0, int(scan_y) - 1, W, 3, C_CYAN, 0.012)


def _draw_depth_layers(gl, W, H, t):
    for layer in range(3):
        speed  = 0.03 + layer * 0.04
        offset = (t * speed * W) % W
        alpha  = 0.018 - layer * 0.005
        y      = H * (0.30 + layer * 0.18)
        _hline(gl, 0, y, W, C_CYAN, alpha, lw=0.3)
        for k in range(24):
            tx = (k * (W / 24) + offset) % W
            _line(gl, tx, y - 4, tx, y + 4, C_CYAN, alpha * 1.8, lw=0.4)


def _draw_corner_ticker(gl, x, y, t, n_lines=5):
    for i in range(n_lines):
        length = 18 + ((int(t * 4 + i * 9) * 13 + 37) % 36)
        ry     = y + i * 8
        alpha  = 0.10 + (i == 0) * 0.06
        col    = C_CYAN if i % 2 == 0 else C_CYAN_DIM
        _rect(gl, x, ry, length, 2, col, alpha)
        _rect(gl, x + length + 3, ry, length // 2, 2, col, alpha * 0.45)


def _draw_resonance_bars(gl, ui, snap, x0, y0, w, h, t):
    n      = 16
    bar_w  = max(2.0, (w - (n - 1) * 2) / n)
    resonating = {i for pair in snap.resonance_pairs for i in pair}

    for i in range(n):
        bx  = x0 + i * (bar_w + 2)
        val = ui.resonance_bars[i] if i < len(ui.resonance_bars) else 0.0
        bh  = max(2.0, val * (h - 6))
        col = _energy_col(val)
        is_r = i in resonating

        if is_r:
            p = _pulse(t, 3.0, i * 0.5)
            gl["glColor4f"](0.4 + p * 0.6, 1.0, 0.6 + p * 0.2, 0.65 + p * 0.35)
            _rect(gl, bx - 1, y0 + 2, bar_w + 2, bh + 2, col, 0.20)
        else:
            gl["glColor4f"](*col, max(0.22, 0.65))

        gl["glBegin"](gl["GL_QUADS"])
        gl["glVertex2f"](bx,         y0 + 4)
        gl["glVertex2f"](bx + bar_w, y0 + 4)
        gl["glVertex2f"](bx + bar_w, y0 + 4 + bh)
        gl["glVertex2f"](bx,         y0 + 4 + bh)
        gl["glEnd"]()


# ─────────────────────────────────────────────────────────────────────────────
# HolographicRenderer  (v4)
# ─────────────────────────────────────────────────────────────────────────────

class HolographicRenderer:
    WIN_W  = 1280
    WIN_H  = 720
    STRIP  = 148
    SBAR   = 22
    TOPBAR = 30

    LP_X   = 16
    LP_W   = 205
    RP_W   = 205
    PNL_H  = 60

    def __init__(self, state_mgr: UIStateManager, manifold) -> None:
        self._state      = state_mgr
        self._manifold   = manifold
        self._t          = 0.0
        self._gl         = None
        self._arc_pulse  = 0.0
        self._ring_angle = 0.0
        self._brain_act  = [0.0] * 16

    def init_gl(self, gl: dict) -> None:
        self._gl = gl
        gl["glClearColor"](*C_BG)
        gl["glEnable"](gl["GL_BLEND"])
        gl["glBlendFunc"](gl["GL_SRC_ALPHA"], gl["GL_ONE_MINUS_SRC_ALPHA"])
        gl["glDisable"](gl["GL_DEPTH_TEST"])

    def _ortho(self):
        gl = self._gl
        gl["glMatrixMode"](gl["GL_PROJECTION"])
        gl["glLoadIdentity"]()
        gl["glOrtho"](0, self.WIN_W, 0, self.WIN_H, -1, 1)
        gl["glMatrixMode"](gl["GL_MODELVIEW"])
        gl["glLoadIdentity"]()

    def render_frame(self, dt: float) -> None:
        gl = self._gl
        self._t          += dt
        self._ring_angle  = (self._ring_angle + dt * 60.0) % 360.0
        t                 = self._t

        snap = self._manifold.snapshot()
        ui   = self._state.snapshot()
        self._state.tick_thought_fade(dt)

        for i, node in enumerate(snap.nodes):
            tgt = min(1.0, node.bounce / 8.0)
            self._brain_act[i] = self._brain_act[i] * 0.93 + tgt * 0.07

        mode = ui.jarvis_mode

        if mode == "speaking":
            rms = math.sqrt(sum(v*v for v in ui.waveform) / max(len(ui.waveform), 1))
            tp  = max(0.40, min(1.0, rms * 6.0 + 0.35))
        elif mode == "listening":
            tp = 0.55 + _pulse(t, 1.2) * 0.25
        elif mode == "thinking":
            tp = 0.30 + _pulse(t, 0.6) * 0.25
        else:
            tp = 0.10 + _pulse(t, 0.35) * 0.08
        self._arc_pulse = self._arc_pulse * 0.88 + tp * 0.12

        gl["glClear"](gl["GL_COLOR_BUFFER_BIT"] | gl["GL_DEPTH_BUFFER_BIT"])
        W, H   = self.WIN_W, self.WIN_H
        STRIP  = self.STRIP
        SBAR   = self.SBAR

        self._ortho()
        gl["glViewport"](0, 0, W, H)

        main_area_y = STRIP + SBAR
        main_area_h = H - STRIP - SBAR - self.TOPBAR
        cy_r        = main_area_y + main_area_h // 2
        cx_r        = W // 2
        reactor_top    = cy_r + 125
        reactor_bottom = cy_r - 125

        # Background
        _rect(gl, 0, 0, W, H, (0.010, 0.035, 0.055), 1.0)
        _draw_hex_grid(gl, W, H, t, alpha=0.020)
        _draw_depth_layers(gl, W, H, t)
        _draw_data_particles(gl, W, H, t)
        _draw_scan_line(gl, W, H, t)

        # Neural web
        _draw_neural_web(gl, W, H, t,
                         ui.resonance_bars, snap.resonance_pairs,
                         alpha_scale=0.55)

        # Corner brackets
        bsz = 44
        p   = 0.55 + _pulse(t, 0.4) * 0.15
        _corner_bracket(gl, 10,     H - 10, bsz, False, False, C_CYAN, p, lw=2.0)
        _corner_bracket(gl, W - 10, H - 10, bsz, True,  False, C_CYAN, p, lw=2.0)
        _corner_bracket(gl, 10,     10,     bsz, False, True,  C_CYAN, p, lw=2.0)
        _corner_bracket(gl, W - 10, 10,     bsz, True,  True,  C_CYAN, p, lw=2.0)
        bsz2 = 18
        p2   = 0.30 + _pulse(t, 0.7, 1.0) * 0.12
        _corner_bracket(gl, 26,     H - 26, bsz2, False, False, C_CYAN_DIM, p2, lw=0.6)
        _corner_bracket(gl, W - 26, H - 26, bsz2, True,  False, C_CYAN_DIM, p2, lw=0.6)
        _corner_bracket(gl, 26,     26,     bsz2, False, True,  C_CYAN_DIM, p2, lw=0.6)
        _corner_bracket(gl, W - 26, 26,     bsz2, True,  True,  C_CYAN_DIM, p2, lw=0.6)

        _draw_corner_ticker(gl, 18,     H - 85,  t)
        _draw_corner_ticker(gl, W - 92, H - 85,  t, n_lines=4)
        _draw_corner_ticker(gl, 18,     STRIP + SBAR + 58, t, n_lines=3)
        _draw_corner_ticker(gl, W - 92, STRIP + SBAR + 58, t, n_lines=3)

        # Bottom strip
        strip_y = 0
        _rect(gl, 0, strip_y, W, STRIP, (0.006, 0.022, 0.038), 0.80)
        _hline(gl, 0, STRIP, W, C_CYAN, 0.28, lw=0.5)

        sec1 = int(W * 0.34)
        sec2 = int(W * 0.65)
        _line(gl, sec1, 0, sec1, STRIP, C_CYAN, 0.12)
        _line(gl, sec2, 0, sec2, STRIP, C_CYAN, 0.12)

        _draw_voice_spectrogram(gl, ui, 10, 6, sec1 - 20, STRIP - 12, t)
        _draw_cluster_constellation(gl, ui, snap,
                                    sec1 + 6, 4,
                                    sec2 - sec1 - 12, STRIP - 8, t)

        gx   = sec2 + 6
        gw   = W - sec2 - 12
        gcx1 = gx + gw * 0.28
        gcx2 = gx + gw * 0.72
        gcy  = STRIP * 0.55
        gr   = STRIP * 0.36
        avg_e = ui.avg_energy / max(1.0, 8.0)
        dom_b = min(1.0, ui.dominant_bounce / 8.0)
        _draw_quantum_gauge(gl, gcx1, gcy, gr, avg_e, "AVG E", t, C_CYAN)
        _draw_quantum_gauge(gl, gcx2, gcy, gr, dom_b, "DOM B", t, C_VIOLET)

        # Mode bar
        sb_y = STRIP
        _hline(gl, 0, sb_y + SBAR, W, C_CYAN, 0.22, lw=0.5)
        _hline(gl, 0, sb_y,        W, C_CYAN, 0.10, lw=0.5)

        modes = ["idle", "listening", "thinking", "speaking"]
        dot_x = 10
        for m in modes:
            col    = MODE_COLOR[m]
            is_act = (m == mode)
            alpha  = (0.92 + _pulse(t, 2.2) * 0.08) if is_act else 0.22
            radius = 5 if is_act else 3
            _circle_fill(gl, dot_x, sb_y + SBAR // 2, radius, 12, col, alpha)
            if is_act:
                _circle(gl, dot_x, sb_y + SBAR // 2, radius + 3, 16, col, 0.45, lw=0.8)
                _circle(gl, dot_x, sb_y + SBAR // 2, radius + 6, 16, col, 0.15, lw=0.5)
            dot_x += 15

        # MUTE indicator
        if ui.muted:
            dot_x += 8
            p = _pulse(t, 2.0)
            _circle_fill(gl, dot_x, sb_y + SBAR // 2, 5 + p * 2, 12, C_RED, 0.75 + p * 0.25)
            _circle(gl, dot_x, sb_y + SBAR // 2, 7 + p * 2, 16, C_RED, 0.5, lw=1.0)
            dot_x += 15
            _draw_text(gl, "MUTED", dot_x, sb_y + 6, C_RED, 0.85, px=2)
            dot_x += 55

        mode_text = mode.upper()
        _draw_text(gl, mode_text, dot_x + 6, sb_y + 6,
                   MODE_COLOR.get(mode, C_CYAN_DIM), 0.85, px=2)

        if ui.dominant_cluster:
            label = ui.dominant_cluster.replace("_", " ")[:16]
            dw    = _text_width(label, px=2)
            _draw_text(gl, label, W - dw - 14, sb_y + 6,
                       C_VIOLET if ui.dominant_bounce > 3 else C_CYAN_DIM,
                       0.75, px=2)

        if mode == "listening":
            flash = 0.08 + _pulse(t, 1.8) * 0.16
            _rect_outline(gl, 3, STRIP + SBAR + 3,
                          W - 6, main_area_h - 6,
                          C_GREEN, flash, lw=1.8)
        elif mode == "thinking":
            flash = 0.06 + _pulse(t, 0.9) * 0.10
            _rect_outline(gl, 3, STRIP + SBAR + 3,
                          W - 6, main_area_h - 6,
                          C_VIOLET, flash, lw=1.5)

        # Quantum field + reactor + orbitals
        _draw_quantum_field(gl, cx_r, cy_r, t, self._arc_pulse, mode,
                            ui.ring_glow)
        _draw_thought_beam(gl, cx_r, cy_r, W, H,
                           ui.thought_beam_angle, ui.thought_beam_life, t)
        _draw_arc_reactor(gl, cx_r, cy_r, t, self._arc_pulse, mode,
                          self._ring_angle)
        _draw_orbital_rings(gl, cx_r, cy_r, t, self._arc_pulse, mode,
                            self._ring_angle)

        # Panels
        GAP = 8
        upper_y = reactor_top - self.PNL_H - GAP
        self._draw_cognitive_state_panel(gl, ui, snap, t, upper_y)
        self._draw_memory_rings_panel(gl, ui, snap, t, upper_y)

        lower_top = reactor_bottom + self.PNL_H + GAP
        self._draw_cluster_map_panel(gl, ui, snap, t, lower_top)
        self._draw_resonance_panel(gl, ui, snap, t, lower_top)

        # Top banner
        ts_y = H - self.TOPBAR + 7
        _hline(gl, 60, ts_y + 8, W - 120, C_CYAN, 0.30, lw=0.5)
        _circle_fill(gl, 14, ts_y + 8, 3, 10, C_CYAN_GLOW,
                     0.60 + _pulse(t, 1.2) * 0.35)
        _circle(gl, 14, ts_y + 8, 6, 10, C_CYAN_GLOW, 0.20, lw=0.5)
        _draw_text(gl, ui.top_status_text[:36], 26, ts_y + 2,
                   C_CYAN, 0.82, px=2)

        e_str = f"E:{int(ui.avg_energy):02d}"
        ew    = _text_width(e_str, px=2)
        ecol  = _energy_col(min(1.0, ui.avg_energy / 8.0))
        _draw_text(gl, e_str, W - ew - 14, ts_y + 2, ecol, 0.80, px=2)

        # Thought overlay
        if ui.thought_alpha > 0.01 and ui.thought_text:
            self._draw_thought_overlay(gl, ui, W, H)

    def _draw_cognitive_state_panel(self, gl, ui, snap, t, y_base):
        x, pw = self.LP_X, self.LP_W
        PNL_H, TITLE_H = self.PNL_H, 14

        _panel_bg(gl, x, y_base, pw, PNL_H)
        _panel_bg(gl, x, y_base + PNL_H - TITLE_H, pw, TITLE_H,
                  col=(0.000, 0.040, 0.065), alpha_bg=0.70)
        _draw_text(gl, "COGNITIVE", x + 5, y_base + PNL_H - TITLE_H + 3,
                   C_CYAN, 0.75, px=2)

        dom   = ui.dominant_cluster.replace("_", " ")[:10] if ui.dominant_cluster else "NONE"
        phase = "ACT" if ui.dominant_bounce > 4 else \
                "PRED" if ui.dominant_bounce > 2 else \
                "OBS"
        rows = [
            ("FOCUS", dom),
            ("PHASE", phase),
            ("ENRGY", f"{int(ui.avg_energy)}"),
        ]
        self._draw_compact_rows(gl, x + 4, y_base + 4, pw - 8, rows)

        e_frac = min(1.0, ui.avg_energy / 8.0)
        _bar_graph(gl, x + 4, y_base + 2, pw - 8, 2,
                   e_frac, C_CYAN_DIM, _energy_col(e_frac), 0.20, 0.80)

    def _draw_memory_rings_panel(self, gl, ui, snap, t, y_base):
        W  = self.WIN_W
        pw = self.RP_W
        x  = W - 16 - pw
        PNL_H, TITLE_H = self.PNL_H, 14

        _panel_bg(gl, x, y_base, pw, PNL_H)
        _panel_bg(gl, x, y_base + PNL_H - TITLE_H, pw, TITLE_H,
                  col=(0.000, 0.040, 0.065), alpha_bg=0.70)
        _draw_text(gl, "MEMORY", x + 5, y_base + PNL_H - TITLE_H + 3,
                   C_CYAN, 0.75, px=2)

        rg = ui.ring_glow
        rows = [
            ("RING1", f"{'|' * int(rg[0] * 8):<8}"),
            ("RING2", f"{'|' * int(rg[1] * 8):<8}"),
            ("RING3", f"{'|' * int(rg[2] * 8):<8}"),
        ]
        self._draw_compact_rows(gl, x + 4, y_base + 4, pw - 8, rows)

        for i in range(3):
            ry  = y_base + 4 + i * 12
            col = [C_CYAN, C_TEAL, C_VIOLET][i]
            _bar_graph(gl, x + pw - 24, ry, 18, 6,
                       rg[i], C_CYAN_DIM, col, 0.15, 0.85)

    def _draw_cluster_map_panel(self, gl, ui, snap, t, y_base):
        x, pw = self.LP_X, self.LP_W
        PNL_H, TITLE_H = self.PNL_H, 14
        py = y_base - PNL_H

        _panel_bg(gl, x, py, pw, PNL_H)
        _panel_bg(gl, x, py + PNL_H - TITLE_H, pw, TITLE_H,
                  col=(0.000, 0.040, 0.065), alpha_bg=0.70)
        _draw_text(gl, "CLUSTERS", x + 5, py + PNL_H - TITLE_H + 3,
                   C_CYAN, 0.75, px=2)

        bw = (pw - 12) / 8
        for row in range(2):
            for col in range(8):
                idx  = row * 8 + col
                val  = ui.resonance_bars[idx] if idx < 16 else 0.0
                bx   = x + 6 + col * bw
                by   = py + 6 + row * 18
                bh   = max(1.0, val * 14)
                ccol = _CLUSTER_COLS[idx % len(_CLUSTER_COLS)]
                resonating = any(idx in pair for pair in snap.resonance_pairs)
                a    = 0.85 if resonating else max(0.18, val * 0.65)
                if resonating:
                    p = _pulse(t, 2.5, idx * 0.3)
                    a = 0.65 + p * 0.35
                _rect(gl, bx, by, bw - 1, bh, ccol, a)

    def _draw_resonance_panel(self, gl, ui, snap, t, y_base):
        W  = self.WIN_W
        pw = self.RP_W
        x  = W - 16 - pw
        PNL_H, TITLE_H = self.PNL_H, 14
        py = y_base - PNL_H

        _panel_bg(gl, x, py, pw, PNL_H)
        _panel_bg(gl, x, py + PNL_H - TITLE_H, pw, TITLE_H,
                  col=(0.000, 0.040, 0.065), alpha_bg=0.70)
        _draw_text(gl, "RESONANCE", x + 5, py + PNL_H - TITLE_H + 3,
                   C_CYAN, 0.75, px=2)

        n_pairs = len(snap.resonance_pairs)
        if snap.resonance_pairs:
            p0   = snap.resonance_pairs[0]
            pair_str = f"{p0[0]:02d}-{p0[1]:02d}"
        else:
            pair_str = "NONE"

        rows = [
            ("PAIRS",  str(n_pairs)),
            ("ACTIVE", pair_str),
            ("ATTN",   ui.attention_state.upper()[:8]),
        ]
        self._draw_compact_rows(gl, x + 4, py + 4, pw - 8, rows)

        if n_pairs > 0:
            arc_cx = x + pw - 18
            arc_cy = py + PNL_H * 0.38
            p = _pulse(t, 2.8)
            for k in range(3):
                r = 8 + k * 4
                _circle(gl, arc_cx, arc_cy, r, 12, C_CYAN_GLOW,
                        (0.60 - k * 0.15) * p, lw=0.8)

    def _draw_compact_rows(self, gl, x, y, w, rows):
        rh = 13
        for i, (label, value) in enumerate(rows):
            ry = y + i * rh
            _draw_text(gl, label, x + 2, ry + 1, C_CYAN_DIM, 0.55, px=2)
            val_str = str(value)[:14]
            vw      = _text_width(val_str, px=2)
            _draw_text(gl, val_str, x + w - vw - 2, ry + 1, C_CYAN, 0.85, px=2)

    def _draw_thought_overlay(self, gl, ui, W, H):
        alpha = ui.thought_alpha
        if alpha < 0.01:
            return
        text = ui.thought_text[:52] if ui.thought_text else ""
        if not text:
            return
        tw = _text_width(text, px=2)
        if tw > W * 0.5:
            mid = len(text) // 2
            sp  = text.rfind(' ', 0, mid + 8)
            if sp > 0:
                line1 = text[:sp]
                line2 = text[sp+1:]
            else:
                line1 = text[:mid]
                line2 = text[mid:]
            lines = [line1, line2]
        else:
            lines = [text]

        base_y = H - self.TOPBAR - 22
        for li, line in enumerate(lines):
            lw  = _text_width(line, px=2)
            tx  = (W - lw) // 2
            ty  = base_y - li * 14
            _rect(gl, tx - 6, ty - 2, lw + 12, 14,
                  (0.0, 0.06, 0.10), alpha * 0.55)
            _rect_outline(gl, tx - 6, ty - 2, lw + 12, 14,
                          C_CYAN, alpha * 0.30, lw=0.4)
            _draw_text(gl, line, tx, ty, C_CYAN_GLOW, alpha * 0.90, px=2)

        p = _pulse(self._t, 2.5)
        _circle_fill(gl, W // 2, base_y - len(lines) * 14 - 8, 3, 8,
                     C_CYAN_GLOW, alpha * (0.5 + p * 0.5))


# ─────────────────────────────────────────────────────────────────────────────
# HolographicUI  — public API
# ─────────────────────────────────────────────────────────────────────────────

class HolographicUI:
    """
    Top-level UI controller. Call run() from the main thread.

    Public API:
        ui.set_mode(mode)           # 'idle'|'listening'|'thinking'|'speaking'
        ui.push_audio(amplitude)    # 0.0–1.0
        ui.show_thought(text)       # fire compound thought beam + overlay
        ui.state                    # UIStateManager
    """

    def __init__(self, manifold, on_close: Optional[Callable] = None) -> None:
        self._manifold = manifold
        self._on_close = on_close
        self.state     = UIStateManager()
        self._renderer = HolographicRenderer(self.state, manifold)

    def run(self) -> None:
        """Blocking render loop. Must be called from the main thread."""
        glfw, gl = _require_gl()
        if not glfw.init():
            raise RuntimeError("GLFW init failed")

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 2)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 1)

        R      = HolographicRenderer
        window = glfw.create_window(
            R.WIN_W, R.WIN_H,
            "JARVIS · Neural Quantum Interface  v4",
            None, None,
        )
        if not window:
            glfw.terminate()
            raise RuntimeError("GLFW window creation failed")

        glfw.make_context_current(window)
        glfw.swap_interval(1)

        self._renderer.init_gl(gl)
        prev = glfw.get_time()
        logger.info("HolographicUI v4: render loop started")

        while not glfw.window_should_close(window):
            now  = glfw.get_time()
            dt   = now - prev
            prev = now

            snap        = self._manifold.snapshot()
            bars        = [min(1.0, n.bounce / 6.0) for n in snap.nodes]
            dom_idx     = snap.dominant_node
            dom_cluster = snap.nodes[dom_idx].cluster if snap.nodes else ""
            dom_bounce  = snap.nodes[dom_idx].bounce  if snap.nodes else 0.0
            labels      = [n.cluster for n in snap.nodes]
            avg_e       = sum(n.bounce for n in snap.nodes) / max(1, len(snap.nodes))

            self.state.update_resonance(
                bars, pairs=snap.resonance_pairs,
                dominant=dom_cluster, bounce=dom_bounce,
                labels=labels, avg_energy=avg_e,
            )

            if snap.thought:
                self.state.show_thought(snap.thought)

            self._renderer.render_frame(dt)
            glfw.swap_buffers(window)
            glfw.poll_events()

        glfw.terminate()
        logger.info("HolographicUI v4: window closed")
        if self._on_close:
            self._on_close()

    def set_mode(self, mode: str) -> None:
        self.state.update_mode(mode)

    def set_muted(self, muted: bool, duration: float = 0.0) -> None:
        self.state.set_muted(muted, duration)

    def push_audio(self, amplitude: float) -> None:
        self.state.push_waveform_sample(amplitude)

    def show_thought(self, text: str) -> None:
        """Explicitly trigger a thought beam + overlay from outside."""
        import time as _t
        beam_angle = (_t.time() * 0.7) % (2 * math.pi)
        self.state.show_thought(text, beam_angle=beam_angle)


# ─────────────────────────────────────────────────────────────────────────────
# Headless demo
# ─────────────────────────────────────────────────────────────────────────────

def _demo_headless() -> None:
    import sys
    sys.path.insert(0, ".")
    from ghost_manifold_quantum import GhostManifold

    manifold = GhostManifold(tick_rate=0.1, idle_threshold=3.0,
                             stats_provider=lambda: {})
    manifold.start()
    ui = HolographicUI(manifold)
    ui.set_mode("listening")
    for i in range(20):
        ui.push_audio(abs(math.sin(i * 0.5)) * 0.8)
    ui.set_mode("thinking")
    time.sleep(0.5)
    snap  = manifold.snapshot()
    state = ui.state.snapshot()
    print(f"\n  UI mode:        {state.jarvis_mode}")
    print(f"  Resonance bars: {[round(b, 2) for b in state.resonance_bars[:4]]}...")
    print(f"  Manifold nodes: {len(snap.nodes)}")
    print(f"  Ring glow:      {[round(g, 2) for g in state.ring_glow]}")
    print("  State bus OK.\n")
    manifold.stop()


if __name__ == "__main__":
    import sys
    if "--headless" in sys.argv or True:
        _demo_headless()
    else:
        logging.basicConfig(level=logging.INFO)
        from ghost_manifold_quantum import GhostManifold
        manifold = GhostManifold(tick_rate=0.05, idle_threshold=8.0,
                                 stats_provider=lambda: {})
        manifold.start()
        ui = HolographicUI(manifold, on_close=manifold.stop)
        ui.run()
