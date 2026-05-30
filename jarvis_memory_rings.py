"""
jarvis_memory_rings.py
─────────────────────────────────────────────────────────────────────────────
Three-Ring Memory Architecture for JARVIS

Ring 1 — Compiled Conversational Knowledge (read-only, baked-in knowledge)
    Human behaviour patterns, cognitive science, communication principles,
    psychology of habit and change. Never mutated at runtime.

Ring 2 — Structured JSON Preference Model (learned, persisted to disk)
    Builds a model of *this user* over time: stated preferences, interaction
    patterns, cluster weights, decision outcomes. Updated on every interaction
    and saved to jarvis_preferences.json.

Ring 3 — Quantum Manifold Interface (live, in-memory)
    The 16 semantic cluster nodes from GhostManifold. Ring 3 is the bridge
    between raw memory and associative quantum propagation. Ring 3 reads
    from the manifold snapshot and writes activation signals back to it.

Query flow
──────────
    MemoryRings.query(topic, context)
        → Ring 1: knowledge match on conversation topic
        → Ring 2: user preference overlay
        → Ring 3: manifold cluster activation + resonance context
        → merged MemoryResponse

Integration with GhostManifold
───────────────────────────────
    rings = MemoryRings(manifold)
    rings.load()              # load Ring 2 from disk

    response = rings.query("I always feel better after talking it through")
    # → MemoryResponse(ring1_facts, ring2_prefs, ring3_context, confidence)

    rings.record_decision(topic, decision, outcome)  # updates Ring 2
    rings.save()              # flush Ring 2 to disk
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field, asdict
from typing import Optional, Any

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Ring 1 — Compiled Conversational Knowledge
# ─────────────────────────────────────────────────────────────────────────────

RING1_KNOWLEDGE: dict[str, dict] = {

    # ── Human behaviour and emotion ───────────────────────────────────────────
    "emotion": {
        "notes": (
            "Emotional states are rarely caused by what they appear to be caused by. "
            "Mood has a longer half-life than the event that created it. "
            "Enthusiasm and anxiety feel physiologically similar — the label applied changes the outcome. "
            "Negative emotion is often more informative than positive emotion."
        ),
        "patterns": [
            "People misattribute internal states to external causes",
            "Suppressing a feeling and processing it produce opposite long-term outcomes",
            "Comfort-seeking behaviour tends to perpetuate the discomfort it resolves",
            "Boredom is frequently misdiagnosed as depression",
            "Sleep debt distorts emotional baseline more than most people account for",
        ],
        "cluster": "MOOD_STATE",
    },

    "trust": {
        "notes": (
            "Trust is rebuilt through consistent small actions, not large gestures. "
            "The fastest way to lose trust is to overpromise on something small. "
            "People trust systems more than people because systems don't have bad days."
        ),
        "patterns": [
            "Broken trust fails at the prediction layer — the violated expectation",
            "Commitment to a goal declines predictably after initial excitement",
            "Reliability is more valuable than brilliance in almost every domain",
            "The thing people call loyalty is usually inertia with a better name",
        ],
        "cluster": "TRUST_FOUNDATION",
    },

    "reasoning": {
        "notes": (
            "Most reasoning errors are definitional, not logical. "
            "Clarity of thought correlates more strongly with sleep than intelligence. "
            "A correct answer from a wrong model is more dangerous than a wrong answer."
        ),
        "patterns": [
            "People argue about conclusions when they should argue about assumptions",
            "First-principles thinking is slower but fails less catastrophically",
            "Confidence is often inversely correlated with depth of understanding",
            "Calibrated uncertainty is rarer and more useful than certainty",
            "People stop updating beliefs long before they run out of evidence",
        ],
        "cluster": "LOGIC_CLARITY",
    },

    "problem_solving": {
        "notes": (
            "Most problems recur because the fix addressed the symptom, not the cause. "
            "The hardest part is agreeing on what the problem actually is. "
            "The impulse to act immediately after a failure is when most second failures are created."
        ),
        "patterns": [
            "The second failure of the same type is always the interesting one",
            "Post-mortems are valuable only when blame has been structurally excluded",
            "Systems fail at their interfaces more than at their components",
            "Workarounds are never temporary",
            "Recovery is slowed by the desire to hide that a failure occurred",
        ],
        "cluster": "PROBLEM_SOLVING",
    },

    "attention": {
        "notes": (
            "The cost of switching between two tasks is paid by both, not split between them. "
            "Attention is a finite resource that does not regenerate quickly. "
            "Serial processing with full attention outperforms parallel processing on almost every metric."
        ),
        "patterns": [
            "Interruption recovery takes longer than the interruption itself",
            "The sensation of busyness and reality of productivity are frequently uncorrelated",
            "Most cognitive bottlenecks are queuing problems, not capacity problems",
            "People systematically underestimate context lost when switching tasks",
        ],
        "cluster": "FOCUS_SWITCHING",
    },

    "perception": {
        "notes": (
            "What people notice is determined by what they're already looking for. "
            "The most important signals are often the ones that don't fit the pattern. "
            "Confirmation bias operates most strongly in domains of greatest expertise."
        ),
        "patterns": [
            "First impressions are accurate about valence but unreliable about cause",
            "Pattern recognition improves with exposure but also becomes more rigid",
            "Attention narrows under pressure — when wide observation is most needed",
            "The thing that's obviously wrong usually obscures something subtler",
        ],
        "cluster": "PERCEPTION",
    },

    "memory": {
        "notes": (
            "Memory is reconstructed at retrieval, not played back from storage. "
            "People remember emotional valence more accurately than factual content. "
            "Repeated recall of an event modifies the memory of that event."
        ),
        "patterns": [
            "The past is not fixed — the story told about it is",
            "The most significant events in retrospect rarely felt significant at the time",
            "Long-term memory is associative — accessed by proximity to other memories",
            "What gets remembered is largely determined by what gets talked about afterward",
            "Forgetting is not failure — it is compression",
        ],
        "cluster": "EPISODIC_MEMORY",
    },

    "habit": {
        "notes": (
            "Most capability degradation is chronic and gradual, not acute. "
            "Habits form faster than they break by roughly a factor of three. "
            "Routine is the infrastructure on which creative work runs."
        ),
        "patterns": [
            "The maintenance deferred becomes the crisis that cannot be deferred",
            "The value of a good habit compounds; the cost of a bad one does too",
            "Sleep is the most impactful single variable in almost every performance domain",
            "Energy management matters more than time management",
            "People who claim not to need routine are usually unaware of the ones they have",
        ],
        "cluster": "ROUTINE_HEALTH",
    },

    "relationships": {
        "notes": (
            "The quality of relationships is determined more by conflict resolution than compatibility. "
            "Loneliness is not the absence of people — it's the absence of being understood. "
            "Shared adversity builds connection faster than shared pleasure."
        ),
        "patterns": [
            "Most relationship damage is accumulated small failures of attention, not single events",
            "The way someone treats people who can do nothing for them is the most reliable signal",
            "Being known by someone is a different need than being liked by them",
            "The strongest relationships have the highest tolerance for silence",
            "People confuse the history of a relationship with its current quality",
        ],
        "cluster": "DEEP_CONNECTION",
    },

    "effort": {
        "notes": (
            "Speed and quality are not fundamentally opposed — they conflict at the margins. "
            "Work expands to fill the time allocated regardless of actual complexity. "
            "The thing done quickly and wrong costs more than the thing done right."
        ),
        "patterns": [
            "Most time pressure is invented or imported",
            "Effort without direction produces exhaustion, not progress",
            "Most speed optimisations are actually bottleneck relocations",
            "The cost of rushing is usually paid by the next person in the sequence",
            "Good enough is context-dependent — the definition changes with stakes",
        ],
        "cluster": "EFFORT_TRADEOFF",
    },

    "guidance": {
        "notes": (
            "Most people asking for advice have already decided — they are asking for permission. "
            "The instinct to give advice before fully understanding the problem is nearly universal. "
            "Unsolicited advice is heard as criticism regardless of its content."
        ),
        "patterns": [
            "Helping someone do the wrong thing faster is not help",
            "People remember the feeling of being supported more than the content of the support",
            "The advisor's need to be useful often exceeds the recipient's need for advice",
            "Telling someone what to do and helping them figure it out produce different growth",
            "The best support often involves pointing at options rather than recommending one",
        ],
        "cluster": "GUIDANCE",
    },

    "change": {
        "notes": (
            "Transitions are harder than either the state being left or the state being entered. "
            "Change is resisted not because the new state is bad but because the old one is familiar. "
            "Identity is the last thing to change even when everything else already has."
        ),
        "patterns": [
            "The decision to change and the implementation of change are different skills",
            "Most resistance to change is resistance to the uncertainty change introduces",
            "The impulse to go back is strongest in the middle of a transition, not at the start",
            "New directions are easiest when the old one has already failed visibly",
            "Transition costs are real and should be included in the cost of change",
        ],
        "cluster": "CHANGE_TRANSITION",
    },

    "planning": {
        "notes": (
            "Most plans fail in their assumptions, not in their execution. "
            "Planning is most valuable as a revealer of assumptions, not a predictor of the future. "
            "Reversible decisions should be made fast; irreversible ones should be made slowly."
        ),
        "patterns": [
            "The plan that gets followed is the one designed to be revised",
            "Complexity in plans correlates inversely with the probability of execution",
            "The difference between a strategy and a to-do list is a theory of change",
            "The decision that feels hardest is usually already made subconsciously",
            "Most planning errors are sequencing errors, not content errors",
        ],
        "cluster": "PLANNING",
    },

    "learning": {
        "notes": (
            "Experience accumulates faster than it is integrated. "
            "A good outcome from a bad process teaches the wrong lesson. "
            "Learning stops when the current approach becomes identity."
        ),
        "patterns": [
            "Learning from experience requires that feedback loops are short enough to close",
            "People attribute good outcomes to skill and bad outcomes to circumstance",
            "The lag between cause and visible outcome is responsible for most persistent mistakes",
            "Expertise increases pattern recognition and also increases resistance to disconfirmation",
            "The hardest lesson requires admitting a prior belief was wrong",
        ],
        "cluster": "LEARNING",
    },

    "communication": {
        "notes": (
            "The words available to describe an experience shape the experience. "
            "Communication fails most reliably where both parties think it succeeded. "
            "The thing left unsaid is usually more important than what was said."
        ),
        "patterns": [
            "People use different words for the same concept more often than they realise",
            "Most disagreements dissolve when terms are defined rather than argued about",
            "The vocabulary someone uses to describe a problem reveals more than the problem",
            "The frame imposed by a question constrains the possible answers",
            "The most useful thing to say is often the thing thought too obvious to say",
        ],
        "cluster": "EXPRESSION",
    },

    "goals": {
        "notes": (
            "Most goals are not goals — they are wishes with deadlines attached. "
            "Long-term goals that conflict with short-term incentives lose by default. "
            "Identity-level goals are more durable than outcome goals."
        ),
        "patterns": [
            "The gap between stated goals and actual behaviour reveals actual priorities",
            "A goal without a measurement mechanism is a direction, not a target",
            "Most long-term goals are abandoned during the first plateau, not the first obstacle",
            "Ambition and direction are both necessary and frequently confused",
            "The goal that gets reached is the one reviewed regularly",
        ],
        "cluster": "AMBITION",
    },
}


def ring1_query(topic: str) -> list[dict]:
    """
    Search Ring 1 knowledge for topic keywords.
    Returns list of matching entries with keys: source, content, cluster.
    """
    topic_lower = topic.lower()
    results = []
    for key, value in RING1_KNOWLEDGE.items():
        score = 0
        if key in topic_lower or topic_lower in key:
            score += 10
        val_str = json.dumps(value).lower()
        for word in topic_lower.split():
            if len(word) > 3 and word in val_str:
                score += 1
        if score > 0:
            results.append({
                "source":  f"Ring1:{key}",
                "content": value,
                "cluster": value.get("cluster"),
                "score":   score,
            })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:5]


# ─────────────────────────────────────────────────────────────────────────────
# Ring 2 — User Preference Model
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Interaction:
    """A single decision or conversation moment stored in Ring 2."""
    timestamp:  float
    topic:      str
    decision:   str
    outcome:    Optional[str]   # "helpful" / "unhelpful" / None (pending)
    cluster:    Optional[str]   = None
    parameters: dict            = field(default_factory=dict)


@dataclass
class UserPreferenceModel:
    """Learned model of this specific user built over time from interactions."""

    # Conversation style preferences
    preferred_response_length: str   = "brief"       # "brief" / "detailed"
    preferred_tone:            str   = "sarcastic"   # mirrors JARVIS default
    engagement_threshold:      float = 2.0           # avg bounce before JARVIS engages fully

    # Topics the user returns to most — updated by ring3 cluster activations
    frequent_clusters: dict[str, int] = field(default_factory=dict)

    # Interaction history (last 200)
    decisions:  list[dict] = field(default_factory=list)

    # Vocabulary mapping (user phrase → canonical cluster)
    # Seeded with common patterns; grows as user talks
    vocabulary: dict[str, str] = field(default_factory=lambda: {
        "stressed":      "MOOD_STATE",
        "anxious":       "MOOD_STATE",
        "overwhelmed":   "FOCUS_SWITCHING",
        "not working":   "PROBLEM_SOLVING",
        "broken":        "PROBLEM_SOLVING",
        "can't trust":   "TRUST_FOUNDATION",
        "disconnected":  "DEEP_CONNECTION",
        "lonely":        "DEEP_CONNECTION",
        "rushing":       "EFFORT_TRADEOFF",
        "need advice":   "GUIDANCE",
        "big change":    "CHANGE_TRANSITION",
        "goal":          "AMBITION",
        "remember":      "EPISODIC_MEMORY",
        "confused":      "LOGIC_CLARITY",
        "hard to say":   "EXPRESSION",
    })

    # Cluster weights — adjusted as user's frequent topics emerge
    cluster_weights: dict[str, float] = field(default_factory=lambda: {
        c: 1.0 for c in [
            "MOOD_STATE", "TRUST_FOUNDATION", "LOGIC_CLARITY",
            "PROBLEM_SOLVING", "FOCUS_SWITCHING", "PERCEPTION",
            "EPISODIC_MEMORY", "ROUTINE_HEALTH", "DEEP_CONNECTION",
            "EFFORT_TRADEOFF", "GUIDANCE", "CHANGE_TRANSITION",
            "PLANNING", "LEARNING", "EXPRESSION", "AMBITION",
        ]
    })

    # Meta
    total_interactions: int   = 0
    first_seen:         float = field(default_factory=time.time)
    last_updated:       float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "UserPreferenceModel":
        obj = cls()
        for k, v in d.items():
            if hasattr(obj, k):
                setattr(obj, k, v)
        return obj


class Ring2Memory:
    """
    Structured JSON preference model. Persists to disk.
    Exposes learn_from_interaction() and query() for preference retrieval.
    """

    PREF_FILE = "jarvis_preferences.json"
    MAX_DECISIONS = 200

    def __init__(self, path: Optional[str] = None) -> None:
        self.path  = path or self.PREF_FILE
        self.model = UserPreferenceModel()

    def load(self) -> bool:
        if not os.path.exists(self.path):
            logger.info("Ring 2: no preference file found, starting fresh")
            return False
        try:
            with open(self.path, "r") as f:
                data = json.load(f)
            self.model = UserPreferenceModel.from_dict(data)
            logger.info(
                "Ring 2: loaded preferences (%d decisions, %d interactions)",
                len(self.model.decisions),
                self.model.total_interactions,
            )
            return True
        except Exception as e:
            logger.warning("Ring 2: failed to load preferences: %s", e)
            return False

    def save(self) -> bool:
        try:
            self.model.last_updated = time.time()
            with open(self.path, "w") as f:
                json.dump(self.model.to_dict(), f, indent=2)
            return True  # explicit True — json.dump returns None
        except Exception as e:
            logger.warning("Ring 2: failed to save preferences: %s", e)
            return False

    def record_decision(
        self,
        topic:      str,
        decision:   str,
        outcome:    Optional[str]  = None,
        cluster:    Optional[str]  = None,
        parameters: Optional[dict] = None,
    ) -> None:
        """Record an interaction and its outcome for learning."""
        entry = {
            "timestamp":  time.time(),
            "topic":      topic,
            "decision":   decision,
            "outcome":    outcome,
            "cluster":    cluster,
            "parameters": parameters or {},
        }
        self.model.decisions.append(entry)
        if len(self.model.decisions) > self.MAX_DECISIONS:
            self.model.decisions = self.model.decisions[-self.MAX_DECISIONS:]
        self.model.total_interactions += 1

        # Track frequent clusters
        resolved = cluster or self._topic_to_cluster(topic)
        if resolved:
            self.model.frequent_clusters[resolved] = (
                self.model.frequent_clusters.get(resolved, 0) + 1
            )
            # Boost cluster weight for frequently visited topics
            if resolved in self.model.cluster_weights:
                self.model.cluster_weights[resolved] = min(
                    5.0, self.model.cluster_weights[resolved] + 0.1
                )

    def record_outcome(self, decision_topic: str, outcome: str) -> bool:
        """Retroactively set the outcome on the most recent decision for a topic."""
        for entry in reversed(self.model.decisions):
            if entry["topic"] == decision_topic and entry["outcome"] is None:
                entry["outcome"] = outcome
                return True
        return False

    def learn_vocabulary(self, phrase: str, cluster: str) -> None:
        """Map a user phrase to a semantic cluster."""
        self.model.vocabulary[phrase.lower()] = cluster

    def query_topic_history(self, cluster: str, n: int = 5) -> dict:
        """Return what JARVIS knows about a cluster from Ring 1 + interaction history."""
        ring1_hits = [v for v in RING1_KNOWLEDGE.values()
                      if v.get("cluster") == cluster]
        notes   = ring1_hits[0].get("notes", "") if ring1_hits else ""
        patterns = ring1_hits[0].get("patterns", []) if ring1_hits else []
        recent  = self.recent_decisions(cluster=cluster, n=n)
        weight  = self.model.cluster_weights.get(cluster, 1.0)
        freq    = self.model.frequent_clusters.get(cluster, 0)
        return {
            "cluster":       cluster,
            "ring1_notes":   notes,
            "ring1_patterns": patterns,
            "recent":        recent,
            "weight":        weight,
            "frequency":     freq,
        }

    def phrase_to_cluster(self, text: str) -> list[str]:
        """
        Map free-form text to semantic clusters using vocabulary + keywords.
        Returns list of matching cluster names (for manifold activation).
        """
        text_lower = text.lower()
        clusters = set()
        for phrase, cluster in self.model.vocabulary.items():
            if phrase in text_lower:
                clusters.add(cluster)
        # Keyword fallback
        keyword_map = {
            "feel":       "MOOD_STATE",
            "mood":       "MOOD_STATE",
            "emotion":    "MOOD_STATE",
            "trust":      "TRUST_FOUNDATION",
            "reliable":   "TRUST_FOUNDATION",
            "think":      "LOGIC_CLARITY",
            "logic":      "LOGIC_CLARITY",
            "reason":     "LOGIC_CLARITY",
            "problem":    "PROBLEM_SOLVING",
            "fix":        "PROBLEM_SOLVING",
            "fail":       "PROBLEM_SOLVING",
            "busy":       "FOCUS_SWITCHING",
            "distract":   "FOCUS_SWITCHING",
            "notice":     "PERCEPTION",
            "observe":    "PERCEPTION",
            "remember":   "EPISODIC_MEMORY",
            "past":       "EPISODIC_MEMORY",
            "habit":      "ROUTINE_HEALTH",
            "routine":    "ROUTINE_HEALTH",
            "friend":     "DEEP_CONNECTION",
            "relation":   "DEEP_CONNECTION",
            "lonely":     "DEEP_CONNECTION",
            "effort":     "EFFORT_TRADEOFF",
            "worth":      "EFFORT_TRADEOFF",
            "help":       "GUIDANCE",
            "advice":     "GUIDANCE",
            "change":     "CHANGE_TRANSITION",
            "different":  "CHANGE_TRANSITION",
            "plan":       "PLANNING",
            "decide":     "PLANNING",
            "learn":      "LEARNING",
            "outcome":    "LEARNING",
            "word":       "EXPRESSION",
            "say":        "EXPRESSION",
            "goal":       "AMBITION",
            "dream":      "AMBITION",
            "future":     "AMBITION",
        }
        for kw, cluster in keyword_map.items():
            if kw in text_lower:
                clusters.add(cluster)
        return list(clusters)

    def recent_decisions(self, cluster: Optional[str] = None, n: int = 5) -> list[dict]:
        """Return n most recent decisions, optionally filtered by cluster."""
        decisions = self.model.decisions
        if cluster:
            decisions = [
                d for d in decisions
                if self._topic_to_cluster(d["topic"]) == cluster
            ]
        return decisions[-n:]

    def _topic_to_cluster(self, topic: str) -> Optional[str]:
        clusters = self.phrase_to_cluster(topic)
        return clusters[0] if clusters else None


# ─────────────────────────────────────────────────────────────────────────────
# Ring 3 — Quantum Manifold Interface
# ─────────────────────────────────────────────────────────────────────────────

class Ring3Interface:
    """
    Thin adapter between the memory ring system and GhostManifold.
    Translates text → cluster activations and manifold state → context.
    """

    def __init__(self, manifold, ring2: Ring2Memory) -> None:
        self._manifold = manifold
        self._ring2    = ring2

    def process_input(self, text: str) -> list[str]:
        """
        Parse user text → activate relevant clusters on the manifold.
        Returns list of activated cluster names.
        """
        clusters = self._ring2.phrase_to_cluster(text)
        activated = []
        for cluster in clusters:
            # Weight intensity by Ring 2 cluster weight
            weight = self._ring2.model.cluster_weights.get(cluster, 1.0)
            intensity = min(1.0, weight / 5.0)
            if self._manifold.activate(cluster, intensity=intensity):
                activated.append(cluster)
        self._manifold.signal_input()
        return activated

    def get_resonance_context(self) -> dict:
        """
        Return current manifold state as structured context for the LLM.
        This gets injected into the Ollama/gemma4 system prompt.
        """
        snap = self._manifold.snapshot()
        active_pairs = [
            {
                "nodes": [snap.nodes[i].cluster, snap.nodes[j].cluster],
                "bounce": [snap.nodes[i].bounce, snap.nodes[j].bounce],
            }
            for i, j in snap.resonance_pairs
        ]
        # Top 3 nodes by energy
        sorted_nodes = sorted(snap.nodes, key=lambda n: n.energy, reverse=True)
        hot_clusters = [
            {
                "cluster": n.cluster,
                "phase":   n.behavior_phase,
                "bounce":  n.bounce,
            }
            for n in sorted_nodes[:3]
        ]
        return {
            "resonating_pairs":  active_pairs,
            "hot_clusters":      hot_clusters,
            "autonomous_mode":   snap.autonomous,
            "dominant_cluster":  snap.nodes[snap.dominant_node].cluster,
            "thought":           snap.thought,
        }

    def predict_for_cluster(self, cluster: str) -> Optional[str]:
        """Forward to manifold predict_next_action."""
        return self._manifold.predict_next_action(cluster)

    def phase_of(self, cluster: str) -> Optional[str]:
        return self._manifold.get_behavior_phase(cluster)


# ─────────────────────────────────────────────────────────────────────────────
# MemoryResponse — unified query result
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class MemoryResponse:
    topic:           str
    ring1_facts:     list[dict]          # from Ring 1 expert knowledge
    ring2_prefs:     dict                # from Ring 2 user model
    ring3_context:   dict                # from Ring 3 manifold state
    activated_clusters: list[str]        # clusters fired during this query
    confidence:      float               # 0.0 – 1.0

    def as_llm_context(self) -> str:
        """
        Serialize this response into a structured string for injection
        into the Ollama/gemma4 system prompt.
        """
        parts = []

        if self.ring1_facts:
            facts = self.ring1_facts[0]
            parts.append(f"[EXPERT KNOWLEDGE — {facts['source']}]")
            content = facts["content"]
            if isinstance(content, dict):
                if "notes" in content:
                    parts.append(f"Notes: {content['notes']}")
                if "failure_modes" in content:
                    parts.append(f"Watch for: {', '.join(content['failure_modes'])}")
                if "known_issues" in content:
                    for issue in content["known_issues"][:3]:
                        parts.append(f"• {issue}")

        if self.ring2_prefs:
            parts.append("\n[USER PREFERENCES]")
            for k, v in self.ring2_prefs.items():
                if v is not None:
                    parts.append(f"  {k}: {v}")

        ctx = self.ring3_context
        if ctx.get("hot_clusters"):
            parts.append("\n[ACTIVE MEMORY CLUSTERS]")
            for hc in ctx["hot_clusters"]:
                parts.append(
                    f"  {hc['cluster']} — phase={hc['phase']} bounce={hc['bounce']}"
                )

        if ctx.get("thought"):
            parts.append(f"\n[AUTONOMOUS THOUGHT] {ctx['thought']}")

        if ctx.get("autonomous_mode"):
            parts.append("\n[NOTE] JARVIS is in autonomous mode — predictions available.")

        return "\n".join(parts)


# ─────────────────────────────────────────────────────────────────────────────
# MemoryRings — unified façade
# ─────────────────────────────────────────────────────────────────────────────

class MemoryRings:
    """
    Primary interface for JARVIS memory.

    Usage in jarvis_3dprinter_chat.py:
    ────────────────────────────────────
        rings = MemoryRings(manifold)
        rings.load()

        # On user input:
        response = rings.query(user_text)
        llm_context = response.as_llm_context()

        # After a decision:
        rings.record_decision("PETG stringing", "raised temp to 248", outcome="success",
                              filament="PETG", parameters={"nozzle_temp": 248})
        rings.save()
    """

    def __init__(self, manifold) -> None:
        self._manifold = manifold
        self.ring2     = Ring2Memory()
        self.ring3     = Ring3Interface(manifold, self.ring2)

    def load(self, path: Optional[str] = None) -> None:
        if path:
            self.ring2.path = path
        self.ring2.load()

    def save(self) -> bool:
        return self.ring2.save()

    def query(self, text: str) -> MemoryResponse:
        """
        Full three-ring query on free-form text.
        Fires Ring 3 activations as a side effect.
        """
        # Ring 1
        ring1_facts = ring1_query(text)

        # Ring 2 — user preference context (conversational, no printer fields)
        model = self.ring2.model
        ring2_prefs = {
            "preferred_response_length": model.preferred_response_length,
            "preferred_tone":            model.preferred_tone,
            "engagement_threshold":      model.engagement_threshold,
            "total_interactions":        model.total_interactions,
            "frequent_clusters":         dict(sorted(
                model.frequent_clusters.items(),
                key=lambda x: -x[1]
            )[:5]),  # top 5 most-visited clusters
        }

        # Ring 3 — activate manifold clusters from text
        activated = self.ring3.process_input(text)
        ring3_ctx = self.ring3.get_resonance_context()

        # Confidence: higher when Ring 1 matched strongly and Ring 3 is hot
        r1_score   = ring1_facts[0]["score"] / 10.0 if ring1_facts else 0.0
        r3_hot     = min(1.0, len(ring3_ctx.get("hot_clusters", [])) / 3.0)
        confidence = min(1.0, (r1_score + r3_hot) / 2.0 + 0.1)

        return MemoryResponse(
            topic              = text[:80],
            ring1_facts        = ring1_facts,
            ring2_prefs        = ring2_prefs,
            ring3_context      = ring3_ctx,
            activated_clusters = activated,
            confidence         = round(confidence, 2),
        )

    def record_decision(
        self,
        topic:      str,
        decision:   str,
        outcome:    Optional[str]  = None,
        cluster:    Optional[str]  = None,
        parameters: Optional[dict] = None,
    ) -> None:
        self.ring2.record_decision(topic, decision, outcome, cluster, parameters)

    def record_outcome(self, topic: str, outcome: str) -> bool:
        return self.ring2.record_outcome(topic, outcome)

    def learn_phrase(self, phrase: str, cluster: str) -> None:
        self.ring2.learn_vocabulary(phrase, cluster)
        self.ring3.process_input(phrase)

    def autonomous_context(self) -> Optional[str]:
        """
        Return a pre-emptive context string if any cluster is in act/predict phase.
        Used to inject autonomous insight into responses without the user asking.
        """
        summary = self._manifold.cluster_summary()
        insights = []
        for cluster, info in summary.items():
            phase = info["phase"]
            if phase in ("act", "predict") and info["bounce"] >= 3:
                pred = self._manifold.predict_next_action(cluster)
                if pred:
                    insights.append(pred)
        return "\n".join(insights) if insights else None

    def status_report(self) -> str:
        """Human-readable memory status for debugging or voice summary."""
        snap   = self._manifold.snapshot()
        model  = self.ring2.model
        lines  = [
            "── JARVIS Memory Status ──────────────────────────────────",
            f"  Ring 2: {model.total_interactions} interactions, "
            f"{len(model.decisions)} decisions stored",
            f"  Ring 3: {len(snap.resonance_pairs)} resonating pairs",
            f"  Dominant cluster: {snap.nodes[snap.dominant_node].cluster}",
            f"  Autonomous mode: {snap.autonomous}",
        ]
        act_phases = [
            n.cluster for n in snap.nodes if n.behavior_phase in ("act", "predict")
        ]
        if act_phases:
            lines.append(f"  Pre-empting: {', '.join(act_phases)}")
        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Standalone diagnostic
# ─────────────────────────────────────────────────────────────────────────────

def _demo() -> None:
    import sys
    sys.path.insert(0, ".")
    from ghost_manifold_quantum import GhostManifold
    import logging
    logging.basicConfig(level=logging.INFO)

    print("\n╔══════════════════════════════════════════════════════════════╗")
    print("║          JARVIS  ·  Three-Ring Memory Architecture          ║")
    print("╚══════════════════════════════════════════════════════════════╝\n")

    manifold = GhostManifold(tick_rate=0.05, idle_threshold=5.0)
    manifold.start()

    rings = MemoryRings(manifold)
    rings.load()

    import time
    time.sleep(0.3)

    queries = [
        "My PETG is stringing really badly",
        "Bed not sticking on first layer",
        "AMS keeps grinding, I think the filament is wet",
        "What speed should I use for quality parts?",
    ]

    for q in queries:
        print(f"\n  Query: \"{q}\"")
        resp = rings.query(q)
        print(f"  Activated clusters: {resp.activated_clusters}")
        print(f"  Confidence: {resp.confidence}")
        print("  ── LLM Context ──────────────────────────────────────")
        for line in resp.as_llm_context().split("\n"):
            print(f"  {line}")
        time.sleep(0.5)

    # Simulate some decisions
    rings.record_decision(
        "PETG stringing", "raised nozzle to 248°C",
        outcome="success", filament="PETG",
        parameters={"nozzle_temp": 248}
    )
    rings.record_decision(
        "PETG stringing", "raised nozzle to 250°C",
        outcome="success", filament="PETG",
        parameters={"nozzle_temp": 250}
    )

    print("\n" + rings.status_report())

    auto = rings.autonomous_context()
    if auto:
        print(f"\n  [Autonomous] {auto}")

    rings.save()
    manifold.stop()
    print("\n  Done.\n")


if __name__ == "__main__":
    """Quick smoke-test for the conversational memory rings."""
    from ghost_manifold_quantum import GhostManifold

    print("\n╔══════════════════════════════════════════════════════════════╗")
    print("║          JARVIS  ·  Three-Ring Memory Architecture          ║")
    print("╚══════════════════════════════════════════════════════════════╝\n")

    manifold = GhostManifold(stats_provider=lambda: {})
    rings    = MemoryRings(manifold)

    test_queries = [
        "I always feel overwhelmed when things pile up",
        "I need some advice about a big change I'm considering",
        "I've been struggling to trust someone recently",
        "I want to remember that I work better in the mornings",
        "I'm trying to figure out my long-term goals",
    ]

    for q in test_queries:
        resp = rings.query(q)
        print(f"\n  Query: \"{q}\"")
        print(f"  Activated clusters: {resp.activated_clusters}")
        print(f"  Confidence: {resp.confidence}")
        print("  ── LLM Context ──────────────────────────────────────")
        for line in resp.as_llm_context().splitlines()[:6]:
            print(f"  {line}")

    rings.record_decision("feeling overwhelmed", "acknowledged and listened", outcome="helpful")
    rings.record_decision("trust issue", "surfaced relevant memory pattern")
    rings.save()
    print("\n" + rings.status_report())
