"""
ghost_manifold_quantum.py
─────────────────────────────────────────────────────────────────────────────
Quantum GhostManifold — JARVIS memory engine

Based on: "Quantum Chamber Bouncing Ball: A Transcendental Data Transmission
Model" by Gerald Enrique Nelson Mc Kenzie (DOI: 10.5281/zenodo.20057189)

Architecture
────────────
16 semantic-cluster nodes arranged on a Fibonacci sphere, each node
independently executing the quantum chamber trajectory:

    r(t) = [R + A_n · sin(πτ/T)] · r̂(θ, φ(t))
    A_n  = A₀ · (8π²)ⁿ                              [amplitude recurrence]
    E_n  = E₀ · (8π²)^(2n)                           [energy scaling]
    φ(t) = φ₀ + 2πt/T                                [azimuthal precession]

The equidistant wavefront 𝒟 means any node's emission sphere passes through
the origin simultaneously — adapted here so when node i fires, its wavefront
radius equals ‖rᵢ(t)‖ and we check all j≠i for geometric coincidence:

    resonance(i,j) ← |‖rᵢ(t)‖ − ‖rⱼ(t)‖| < ε(Aᵢ, Aⱼ)

A background thread runs the trajectory continuously so JARVIS "thinks" even
when idle, and fires spontaneous speech callbacks on cross-node resonance.

Shared state is protected by threading.Lock. All consumers (UI, voice,
memory rings) read from ManifoldState — a frozen snapshot updated atomically.

Semantic Clusters
──────────────────
 0  MOOD_STATE         8  DEEP_CONNECTION
 1  TRUST_FOUNDATION          9  EFFORT_TRADEOFF
 2  LOGIC_CLARITY     10  GUIDANCE
 3  PROBLEM_SOLVING     11  CHANGE_TRANSITION
 4  FOCUS_SWITCHING         12  PLANNING
 5  PERCEPTION         13  LEARNING
 6  EPISODIC_MEMORY        14  EXPRESSION
 7  ROUTINE_HEALTH          15  AMBITION
"""

from __future__ import annotations

import math
import threading
import time
import logging
from dataclasses import dataclass, field
from typing import Callable, Optional
import numpy as np

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

ALPHA          = 8.0 * math.pi ** 2          # 8π² ≈ 78.957  — core amplification factor
H_BAR          = 1.054571817e-34             # ℏ [J·s]
NUM_NODES      = 16
CHAMBER_RADIUS = 1.0                         # R [m] — normalized
BALL_MASS      = 1.0e-3                      # m [kg]
E0             = (math.pi ** 2 * H_BAR) / (2 * BALL_MASS * CHAMBER_RADIUS ** 2)

# Behavioral phase thresholds (bounce count → autonomy level)
# observe=1, hypothesize=2, predict=3, act=5
PHASE_THRESHOLDS = {
    "observe":     1,
    "hypothesize": 2,
    "predict":     3,
    "act":         5,
}

SEMANTIC_CLUSTERS = [
    "MOOD_STATE",
    "TRUST_FOUNDATION",
    "LOGIC_CLARITY",
    "PROBLEM_SOLVING",
    "FOCUS_SWITCHING",
    "PERCEPTION",
    "EPISODIC_MEMORY",
    "ROUTINE_HEALTH",
    "DEEP_CONNECTION",
    "EFFORT_TRADEOFF",
    "GUIDANCE",
    "CHANGE_TRANSITION",
    "PLANNING",
    "LEARNING",
    "EXPRESSION",
    "AMBITION",
]

# ─────────────────────────────────────────────────────────────────────────────
# Fibonacci sphere — equidistant angular positions for 16 nodes
# ─────────────────────────────────────────────────────────────────────────────

def fibonacci_sphere(n: int) -> list[tuple[float, float]]:
    """
    Return n (θ, φ) pairs uniformly distributed on the unit sphere via the
    Fibonacci/golden-angle method.  θ ∈ [0,π], φ ∈ [0,2π).
    """
    golden = math.pi * (3.0 - math.sqrt(5.0))   # golden angle ≈ 2.399 rad
    coords = []
    for i in range(n):
        y     = 1.0 - (i / float(n - 1)) * 2.0  # y ∈ [1, -1]
        r_xy  = math.sqrt(max(0.0, 1.0 - y * y))
        phi   = golden * i
        theta = math.acos(max(-1.0, min(1.0, y)))
        coords.append((theta, phi % (2 * math.pi)))
    return coords


_BASE_ANGLES: list[tuple[float, float]] = fibonacci_sphere(NUM_NODES)

# ─────────────────────────────────────────────────────────────────────────────
# Per-node state
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class NodeState:
    """Live state of a single quantum-chamber node."""
    index:         int
    cluster:       str

    # Trajectory
    theta0:        float          # fixed polar angle from Fibonacci placement
    phi0:          float          # initial azimuthal angle
    bounce:        int   = 0      # n[i] — independent bounce counter
    A0:            float = 0.05   # initial amplitude [m]

    # Live values (updated each tick)
    amplitude:     float = 0.05
    energy:        float = E0
    phase:         float = 0.0   # φ(t) current azimuthal angle
    radial_dist:   float = CHAMBER_RADIUS
    position:      np.ndarray = field(default_factory=lambda: np.zeros(3))

    # Timing
    t_bounce_start: float = 0.0  # wall-clock time of last bounce
    T:              float = 2.0  # bounce period [s], varied per node

    # Behavioral phase
    behavior_phase: str = "observe"

    # Activation history for Ring 2 learning
    activation_count: int = 0
    last_activated:   float = 0.0

    def amplitude_at_bounce(self, n: int) -> float:
        """A_n = A₀ · (8π²)ⁿ  — capped at 10·R to stay within chamber."""
        if n > 100:
            return 10.0 * CHAMBER_RADIUS
        raw = self.A0 * (ALPHA ** n)
        return min(raw, 10.0 * CHAMBER_RADIUS)

    def energy_at_bounce(self, n: int) -> float:
        """E_n = E₀ · (8π²)^(2n)"""
        # Use log to avoid overflow for large n
        log_e = math.log(E0) + 2 * n * math.log(ALPHA)
        return math.exp(min(log_e, 700))   # cap at ~e^700 to avoid inf

    def behavior_phase_for_bounce(self, n: int) -> str:
        if n >= PHASE_THRESHOLDS["act"]:         return "act"
        if n >= PHASE_THRESHOLDS["predict"]:     return "predict"
        if n >= PHASE_THRESHOLDS["hypothesize"]: return "hypothesize"
        return "observe"

    def update(self, t: float) -> None:
        """
        Advance this node's trajectory to global time t.

        r(t) = [R + A_n · sin(π·τ/T)] · r̂(θ, φ(t))
        φ(t) = φ₀ + 2π·t/T
        """
        # Determine bounce index from elapsed time within this node's period
        elapsed = t - self.t_bounce_start
        if elapsed >= self.T:
            self.bounce += 1
            self.t_bounce_start = t
            elapsed = 0.0
            self.behavior_phase = self.behavior_phase_for_bounce(self.bounce)

        self.amplitude    = self.amplitude_at_bounce(self.bounce)
        self.energy       = self.energy_at_bounce(self.bounce)

        tau               = elapsed
        radial            = CHAMBER_RADIUS + self.amplitude * math.sin(math.pi * tau / self.T)
        self.radial_dist  = abs(radial)

        # Azimuthal precession
        self.phase        = (self.phi0 + 2 * math.pi * t / self.T) % (2 * math.pi)

        # Cartesian position
        st = math.sin(self.theta0)
        ct = math.cos(self.theta0)
        sp = math.sin(self.phase)
        cp = math.cos(self.phase)
        self.position = np.array([
            radial * st * cp,
            radial * st * sp,
            radial * ct,
        ])


# ─────────────────────────────────────────────────────────────────────────────
# Manifold snapshot (shared-state bus)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ManifoldState:
    """
    Frozen snapshot of the full manifold — written atomically by the
    background thread, read by UI and voice threads without a lock.
    """
    t:               float
    nodes:           list[NodeState]          # copy, not reference
    resonance_pairs: list[tuple[int, int]]    # node indices currently resonating
    active_clusters: list[str]               # cluster names of resonating nodes
    dominant_node:   int                     # highest energy node index
    global_energy:   float                   # sum of all node energies
    autonomous:      bool                    # any node in "act" phase?
    thought:         Optional[str]           # spontaneous thought string or None


# ─────────────────────────────────────────────────────────────────────────────
# Resonance detection
# ─────────────────────────────────────────────────────────────────────────────

def resonance_epsilon(node_i: NodeState, node_j: NodeState) -> float:
    """
    Adaptive threshold derived from the geometric mean of both amplitudes.
    Nodes with higher memory depth need a wider tolerance because their
    wavefronts are proportionally larger.

        ε = ε_base · √(Aᵢ · Aⱼ) / R
    """
    eps_base = 0.15
    geometric_mean_amp = math.sqrt(node_i.amplitude * node_j.amplitude)
    return eps_base * (geometric_mean_amp / CHAMBER_RADIUS)


def detect_resonance(nodes: list[NodeState]) -> list[tuple[int, int]]:
    """
    Find all pairs (i,j) where the equidistant wavefront condition is met:

        |‖rᵢ(t)‖ − ‖rⱼ(t)‖| < ε(Aᵢ, Aⱼ)

    This is the 𝒟-field adapted to N-node manifold: when two nodes share
    the same radial distance from the origin, both lie on each other's
    emission sphere simultaneously.
    """
    pairs = []
    for i in range(NUM_NODES):
        for j in range(i + 1, NUM_NODES):
            eps = resonance_epsilon(nodes[i], nodes[j])
            if abs(nodes[i].radial_dist - nodes[j].radial_dist) < eps:
                pairs.append((i, j))
    return pairs


# ─────────────────────────────────────────────────────────────────────────────
# Thought generator  (called on resonance during idle)
# ─────────────────────────────────────────────────────────────────────────────

_THOUGHT_TEMPLATES = {
    # Each value is a plain string or lambda(stats_dict) -> str.
    # stats is always an empty dict in the conversational Ghost — no printer data.

    ("MOOD_STATE", "LOGIC_CLARITY"): (
        "Emotional state and reasoning are resonating. "
        "Worth checking if logic is being coloured by feeling right now."
    ),
    ("TRUST_FOUNDATION", "DEEP_CONNECTION"): (
        "Trust and depth of connection are aligned. "
        "The strongest relationships are built on consistent small actions, not large gestures."
    ),
    ("PROBLEM_SOLVING", "LEARNING"): (
        "Problem-solving and learning from outcomes are correlating. "
        "The pattern suggests the same approach keeps producing the same result."
    ),
    ("EPISODIC_MEMORY", "EXPRESSION"): (
        "Memory and language are activating together. "
        "The way something is described often shapes how it gets remembered."
    ),
    ("AMBITION", "PLANNING"): (
        "Goals and planning are resonating. "
        "A goal without a structure behind it is just a wish."
    ),
    ("EFFORT_TRADEOFF", "GUIDANCE"): (
        "Effort and help-seeking are both hot. "
        "Sometimes the fastest route is asking the right question."
    ),
    ("ROUTINE_HEALTH", "CHANGE_TRANSITION"): (
        "Routine and change are resonating together. "
        "Good habits are what make transitions survivable."
    ),
    ("FOCUS_SWITCHING", "PERCEPTION"): (
        "Multitasking and observation are firing together. "
        "Trying to perceive clearly while juggling too much rarely works."
    ),
    ("MOOD_STATE", "PROBLEM_SOLVING"): (
        "Emotional state and problem-solving are aligned. "
        "Solving things while unsettled tends to produce creative but unstable answers."
    ),
    ("LEARNING", "AMBITION"): (
        "Learning and long-term goals are resonating. "
        "The pattern from past outcomes is becoming clear enough to act on."
    ),
    ("DEEP_CONNECTION", "GUIDANCE"): (
        "Connection and help-seeking are both active. "
        "The best support usually comes from whoever knows you best."
    ),
    ("EPISODIC_MEMORY", "PROBLEM_SOLVING"): (
        "Past patterns and problem-solving are resonating. "
        "Most problems have precedents — the answer may already be in memory."
    ),
    ("LOGIC_CLARITY", "PLANNING"): (
        "Reasoning and planning are aligned. "
        "A well-reasoned plan beats an inspired one most of the time."
    ),
    ("TRUST_FOUNDATION", "CHANGE_TRANSITION"): (
        "Commitment and change are resonating. "
        "Changing direction doesn't require abandoning everything that came before."
    ),
    ("EXPRESSION", "AMBITION"): (
        "Language and goals are firing. "
        "The words used to describe a goal often determine whether it gets reached."
    ),
    ("PERCEPTION", "LEARNING"): (
        "Observation and outcomes are resonating. "
        "Better data rarely changes the conclusion — it usually just confirms the instinct."
    ),
}

def _thought_for_pair(ci: str, cj: str) -> Optional[str]:
    key  = (ci, cj)
    rkey = (cj, ci)
    return _THOUGHT_TEMPLATES.get(key) or _THOUGHT_TEMPLATES.get(rkey)


def generate_thought(pairs: list[tuple[int, int]],
                     nodes: list[NodeState],
                     stats: Optional[dict] = None) -> Optional[str]:
    """
    Return the highest-energy-weighted thought string for the current
    resonance pairs, or None if no template matches.
    If a template is callable (lambda), it is invoked with the live
    printer stats dict so thoughts carry real sensor values.
    """
    stats = stats or {}
    best_thought = None
    best_energy  = 0.0
    for i, j in pairs:
        ci       = nodes[i].cluster
        cj       = nodes[j].cluster
        template = _thought_for_pair(ci, cj)
        if template is None:
            continue
        # Callable → dynamic thought; string → static
        try:
            thought = template(stats) if callable(template) else template
        except Exception:
            thought = None
        combined_energy = nodes[i].energy + nodes[j].energy
        if thought and combined_energy > best_energy:
            best_thought = thought
            best_energy  = combined_energy
    return best_thought


# ─────────────────────────────────────────────────────────────────────────────
# GhostManifold — main class
# ─────────────────────────────────────────────────────────────────────────────

class GhostManifold:
    """
    Quantum GhostManifold — 16-node associative memory engine.

    Usage
    ─────
        manifold = GhostManifold()
        manifold.on_resonance = my_speech_callback   # called with thought str
        manifold.start()

        # From any thread:
        state = manifold.snapshot()     # ManifoldState, lock-free read
        manifold.activate(cluster_name) # fire a node from the outside (voice input)
        manifold.stop()

    Callbacks
    ─────────
        on_resonance(thought: str, pairs: list[tuple[int,int]])
            Called from the background thread when idle resonance occurs.
            Implement TTS here in jarvis_3dprinter_chat.py.

        on_phase_change(node_index: int, old_phase: str, new_phase: str)
            Called when a node advances through observe→hypothesize→predict→act.
    """

    def __init__(
        self,
        tick_rate:          float    = 0.05,   # seconds between trajectory updates
        idle_threshold:     float    = 8.0,    # seconds of silence before autonomous mode
        resonance_cooldown: float    = 15.0,   # minimum seconds between autonomous thoughts
        stats_provider:     Optional[Callable] = None,  # () -> dict of live printer stats
    ) -> None:
        self.tick_rate          = tick_rate
        self.idle_threshold     = idle_threshold
        self.resonance_cooldown = resonance_cooldown
        self.stats_provider     = stats_provider   # injected by jarvis_3dprinter_chat.py

        # Callbacks (set before start())
        self.on_resonance:    Optional[Callable] = None
        self.on_phase_change: Optional[Callable] = None

        # Internal
        self._lock             = threading.Lock()
        self._stop_event       = threading.Event()
        self._thread:          Optional[threading.Thread] = None
        self._last_input_time: float = time.monotonic()
        self._last_resonance_time: float = 0.0
        self._t0:              float = time.monotonic()

        # Build nodes
        self._nodes: list[NodeState] = self._init_nodes()

        # Latest snapshot (written atomically)
        self._snapshot: ManifoldState = self._make_snapshot(0.0, [], None)

    # ── Node initialization ───────────────────────────────────────────────────

    def _init_nodes(self) -> list[NodeState]:
        nodes = []
        # Stagger initial bounce periods so nodes don't all fire together
        base_periods = np.linspace(1.5, 3.5, NUM_NODES)
        # Stagger initial amplitudes so memory depths vary
        base_A0 = np.linspace(0.02, 0.08, NUM_NODES)
        for i, ((theta, phi), period, a0) in enumerate(
            zip(_BASE_ANGLES, base_periods, base_A0)
        ):
            node = NodeState(
                index   = i,
                cluster = SEMANTIC_CLUSTERS[i],
                theta0  = theta,
                phi0    = phi,
                A0      = float(a0),
                T       = float(period),
                # Stagger start times so wavefronts don't synchronize at t=0
                t_bounce_start = -float(i) * 0.1,
            )
            node.update(0.0)
            nodes.append(node)
        return nodes

    # ── Snapshot ─────────────────────────────────────────────────────────────

    def _make_snapshot(
        self,
        t: float,
        resonance_pairs: list[tuple[int, int]],
        thought: Optional[str],
    ) -> ManifoldState:
        import copy
        nodes = copy.deepcopy(self._nodes)
        dominant = max(range(NUM_NODES), key=lambda i: nodes[i].energy)
        global_e = sum(n.energy for n in nodes)
        autonomous = any(n.behavior_phase == "act" for n in nodes)
        active_clusters = list({
            nodes[i].cluster for pair in resonance_pairs for i in pair
        })
        return ManifoldState(
            t               = t,
            nodes           = nodes,
            resonance_pairs = resonance_pairs,
            active_clusters = active_clusters,
            dominant_node   = dominant,
            global_energy   = global_e,
            autonomous      = autonomous,
            thought         = thought,
        )

    def snapshot(self) -> ManifoldState:
        """Lock-free read of the latest ManifoldState snapshot."""
        return self._snapshot

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Start the background trajectory thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._t0 = time.monotonic()
        self._thread = threading.Thread(
            target=self._run,
            name="GhostManifold",
            daemon=True,
        )
        self._thread.start()
        logger.info("GhostManifold started — %d nodes on Fibonacci sphere", NUM_NODES)

    def stop(self) -> None:
        """Gracefully stop the background thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        logger.info("GhostManifold stopped")

    def signal_input(self) -> None:
        """
        Call this whenever the user speaks or sends input.
        Resets the idle timer so autonomous thoughts are suppressed
        while JARVIS is actively conversing.
        """
        self._last_input_time = time.monotonic()

    def activate(self, cluster_name: str, intensity: float = 1.0) -> bool:
        """
        Fire a node from outside (e.g. a recognized topic in user speech).
        Boosts the node's activation count, which feeds Ring 2 learning.
        intensity ∈ [0,1] scales how much the bounce counter advances.

        Returns True if the cluster was found.
        """
        with self._lock:
            for node in self._nodes:
                if node.cluster == cluster_name:
                    node.activation_count += 1
                    node.last_activated    = time.monotonic()
                    # Boost bounce counter proportional to intensity
                    boost = max(1, round(intensity * 2))
                    old_phase = node.behavior_phase
                    node.bounce = min(node.bounce + boost, 8)
                    node.behavior_phase = node.behavior_phase_for_bounce(node.bounce)
                    if (self.on_phase_change
                            and node.behavior_phase != old_phase):
                        self.on_phase_change(node.index, old_phase, node.behavior_phase)
                    logger.debug(
                        "Activated cluster %s → bounce=%d phase=%s",
                        cluster_name, node.bounce, node.behavior_phase,
                    )
                    return True
        logger.warning("activate(): unknown cluster '%s'", cluster_name)
        return False

    def get_behavior_phase(self, cluster_name: str) -> Optional[str]:
        """Return the current behavioral phase for a named cluster."""
        for node in self._nodes:
            if node.cluster == cluster_name:
                return node.behavior_phase
        return None

    def cluster_summary(self) -> dict[str, dict]:
        """
        Return a dict of cluster → {bounce, amplitude, energy, phase}
        for Ring 2 / Ring 3 inspection.
        """
        snap = self.snapshot()
        return {
            n.cluster: {
                "bounce":    n.bounce,
                "amplitude": n.amplitude,
                "energy":    n.energy,
                "phase":     n.behavior_phase,
                "activated": n.activation_count,
            }
            for n in snap.nodes
        }

    def predict_next_action(self, cluster_name: str) -> Optional[str]:
        """
        If a cluster is in 'predict' or 'act' phase, return what JARVIS
        expects to do next. Used by jarvis_3dprinter_chat.py to pre-empt
        user requests.
        """
        phase = self.get_behavior_phase(cluster_name)
        if phase == "act":
            return f"JARVIS will autonomously handle {cluster_name} (bounce≥5)"
        if phase == "predict":
            return f"JARVIS predicts action needed for {cluster_name} (bounce≥3)"
        return None

    # ── Background thread ─────────────────────────────────────────────────────

    def _run(self) -> None:
        while not self._stop_event.is_set():
            t_wall  = time.monotonic()
            t       = t_wall - self._t0
            idle    = (t_wall - self._last_input_time) > self.idle_threshold

            with self._lock:
                # Update all node trajectories
                for node in self._nodes:
                    old_phase = node.behavior_phase
                    node.update(t)
                    if (self.on_phase_change
                            and node.behavior_phase != old_phase):
                        # Release lock briefly to avoid deadlock in callback
                        phase_cb  = self.on_phase_change
                        idx       = node.index
                        op, np_   = old_phase, node.behavior_phase
                        threading.Thread(
                            target=phase_cb, args=(idx, op, np_), daemon=True
                        ).start()

                # Detect resonance
                pairs = detect_resonance(self._nodes)

                # Generate thought if idle and resonance detected
                thought = None
                if (idle
                        and pairs
                        and self.on_resonance
                        and (t_wall - self._last_resonance_time) > self.resonance_cooldown):
                    _stats  = self.stats_provider() if callable(self.stats_provider) else {}
                    thought = generate_thought(pairs, self._nodes, stats=_stats)
                    if thought:
                        self._last_resonance_time = t_wall
                        cb = self.on_resonance
                        p  = list(pairs)
                        th = thought
                        threading.Thread(
                            target=cb, args=(th, p), daemon=True
                        ).start()

                # Write snapshot atomically
                snap = self._make_snapshot(t, pairs, thought)

            self._snapshot = snap   # atomic reference swap — lock-free reads safe

            self._stop_event.wait(self.tick_rate)

    # ── Dunder helpers ────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        snap = self.snapshot()
        return (
            f"<GhostManifold nodes={NUM_NODES} "
            f"t={snap.t:.1f}s "
            f"resonant_pairs={len(snap.resonance_pairs)} "
            f"autonomous={snap.autonomous}>"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Standalone diagnostic runner
# ─────────────────────────────────────────────────────────────────────────────

def _demo() -> None:
    """
    Run the manifold for 30 seconds and print live state.
    Invoke directly:  python ghost_manifold_quantum.py
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
    )

    print("\n╔══════════════════════════════════════════════════════════════╗")
    print("║          JARVIS  ·  GhostManifold Quantum Engine            ║")
    print(f"║  α = 8π² ≈ {ALPHA:.3f}   nodes={NUM_NODES}   R={CHAMBER_RADIUS}m       ║")
    print("╚══════════════════════════════════════════════════════════════╝\n")

    def on_res(thought: str, pairs: list) -> None:
        pair_labels = [
            f"({SEMANTIC_CLUSTERS[i]}↔{SEMANTIC_CLUSTERS[j]})"
            for i, j in pairs[:3]
        ]
        print(f"\n  ◈ AUTONOMOUS THOUGHT [{', '.join(pair_labels)}]")
        print(f"    » {thought}\n")

    def on_phase(idx: int, old: str, new: str) -> None:
        cluster = SEMANTIC_CLUSTERS[idx]
        print(f"  ↑ Phase advance  node[{idx}] {cluster}: {old} → {new}")

    manifold = GhostManifold(
        tick_rate=0.1,
        idle_threshold=3.0,     # short for demo
        resonance_cooldown=5.0,
    )
    manifold.on_resonance    = on_res
    manifold.on_phase_change = on_phase
    manifold.start()

    # Simulate a few activations
    time.sleep(1.0)
    print("  [sim] User mentions mood/emotional state twice...")
    manifold.activate("MOOD_STATE", intensity=0.8)
    manifold.activate("LOGIC_CLARITY", intensity=0.6)
    manifold.signal_input()

    time.sleep(2.0)
    print("  [sim] User mentions mood state again (3rd time)...")
    manifold.activate("MOOD_STATE", intensity=1.0)
    manifold.signal_input()

    time.sleep(1.0)
    print("  [sim] Going idle — autonomous thought may surface...\n")

    # Print live snapshots for 20 seconds
    for _ in range(20):
        time.sleep(1.0)
        snap = manifold.snapshot()
        res_str = (
            f"{len(snap.resonance_pairs)} pairs resonating"
            if snap.resonance_pairs else "no resonance"
        )
        dominant = snap.nodes[snap.dominant_node]
        print(
            f"  t={snap.t:5.1f}s │ {res_str:30s} │ "
            f"dominant={dominant.cluster} "
            f"bounce={dominant.bounce} "
            f"phase={dominant.behavior_phase}"
        )

    # Show cluster summary
    print("\n  ── Cluster Summary ──────────────────────────────────────────")
    summary = manifold.cluster_summary()
    for cluster, info in summary.items():
        bar = "█" * info["bounce"]
        print(
            f"  {cluster:<22}  n={info['bounce']}  {bar:<6}  "
            f"phase={info['phase']:<12}  activated={info['activated']}"
        )

    manifold.stop()
    print("\n  GhostManifold stopped.\n")


if __name__ == "__main__":
    _demo()
