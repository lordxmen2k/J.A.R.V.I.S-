# -*- coding: utf-8 -*-
"""
modules/jarvis_knowledge_domains.py
═══════════════════════════════════════════════════════════════════════════════
Domain Router for the JARVIS Knowledge Vault.

Maps natural-language queries to relevant document categories so JARVIS
searches the right slice of the vault instead of all ~1M chunks.

Covers all 19 domains from the Full Vault catalog:
  medical, survival, engineering, chemistry, physics, computing,
  agriculture, law, history, military, psychology, religion,
  geography, energy, arts, food, language, literature, navigation
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import re
from typing import Any


# ══════════════════════════════════════════════════════════════════════════════
#  DOMAIN KEYWORD MAP
# ══════════════════════════════════════════════════════════════════════════════

DOMAIN_KEYWORDS: dict[str, list[str]] = {
    # ── Tier 1: Critical Survival ──
    "medical": [
        "pain", "bleeding", "wound", "cut", "burn", "break", "fracture", "sprain",
        "fever", "infection", "poison", "venom", "snake", "bite", "sting", "allergy",
        "shock", "cpr", "resuscitate", "choke", "drown", "tourniquet", "bandage",
        "dislocate", "concussion", "unconscious", "seizure", "stroke", "heart attack",
        "symptom", "diagnose", "treatment", "cure", "heal", "medicine", "drug",
        "antibiotic", "vaccine", "virus", "bacteria", "disease", "pandemic",
        "epidemic", "quarantine", "isolation", "surgery", "suture", "amputate",
        "delivery", "birth", "pregnant", "baby", "infant", "child", "elderly",
        "mental health", "depression", "anxiety", "trauma", "ptsd", "psychology",
        "veterinary", "animal health", "livestock disease",
    ],
    "survival": [
        "fire", "shelter", "tent", "cabin", "hide", "camouflage", "trap", "snare",
        "hunt", "hunting", "fishing", "fish", "spear", "bow", "arrow", "gun",
        "compass", "map", "navigate", "lost", "rescue", "evacuate",
        "escape", "defend", "weapon", "knife", "axe", "rope", "knot", "paracord",
        "waterproof", "insulate", "warmth", "cold", "hypothermia", "frostbite",
        "heat stroke", "dehydration", "wilderness", "bushcraft", "camping",
        "backpack", "bug out", "prepper", "disaster", "earthquake", "flood",
        "hurricane", "tornado", "tsunami", "volcano", "nuclear", "radiation",
        "fallout", "shelter in place", "bomb", "explosion", "chemical spill",
    ],
    "water_sanitation": [
        "water", "purify", "filter", "boil", "chlorine", "iodine", "distill",
        "well", "pump", "rainwater", "collection", "storage", "tank", "cistern",
        "sewage", "septic", "toilet", "latrine", "waste", "sewer", "plumbing",
        "drain", "pipe", "hygiene", "sanitize", "disinfect", "soap", "hand wash",
        "contamination", "pathogen", "cholera", "dysentery", "giardia",
    ],
    "food_agriculture": [
        "food", "cook", "recipe", "meal", "nutrition", "calorie", "protein",
        "canning", "preserve", "ferment", "pickle", "dry", "dehydrate", "smoke",
        "salt", "sugar", "spice", "grain", "wheat", "rice", "corn", "oat",
        "bean", "lentil", "pea", "vegetable", "fruit", "root", "potato",
        "farm", "garden", "plant", "seed", "soil", "compost", "fertilizer",
        "pesticide", "herbicide", "crop", "harvest", "rotate", "irrigate",
        "livestock", "cattle", "pig", "chicken", "goat", "sheep", "horse",
        "feed", "pasture", "breed", "dairy", "milk", "egg", "meat", "butcher",
        "forage", "wild food", "edible", "mushroom", "berry", "nut", "herb",
        "bee", "honey", "aquaculture", "fish farm",
    ],

    # ── Tier 2: Science & Technology ──
    "engineering": [
        "build", "construct", "weld", "wiring", "circuit", "concrete", "cement",
        "brick", "mortar", "wood", "timber", "lumber", "frame", "roof", "foundation",
        "plumb", "pipe", "valve", "pump", "motor", "engine", "gear", "bearing",
        "lubricant", "oil", "grease", "hydraulic", "pneumatic", "compressor",
        "generator", "alternator", "transformer", "switch", "breaker", "fuse",
        "battery", "solar panel", "wind turbine", "dam", "turbine", "boiler",
        "refrigeration", "hvac", "insulation", "drywall", "paint", "varnish",
        "measure", "calibrate", "level", "square", "blueprint", "draft",
    ],
    "chemistry": [
        "chemical", "compound", "molecule", "element", "acid", "base", "alkali",
        "salt", "solvent", "solution", "reaction", "catalyst", "oxidize",
        "reduce", "polymer", "plastic", "resin", "adhesive", "glue", "epoxy",
        "explosive", "propellant", "fuel", "gasoline", "diesel", "kerosene",
        "alcohol", "ethanol", "methanol", "acetone", "bleach", "ammonia",
        "soap", "detergent", "fertilizer", "gunpowder", "smokeless powder",
        "laboratory", "distillation", "filtration", "crystallization",
    ],
    "physics": [
        "force", "motion", "velocity", "acceleration", "mass", "weight",
        "gravity", "friction", "momentum", "energy", "power", "watt",
        "electricity", "voltage", "current", "resistance", "ohm", "amp",
        "magnet", "electromagnetic", "radio", "wave", "frequency", "spectrum",
        "light", "laser", "optics", "lens", "mirror", "prism", "thermal",
        "heat", "temperature", "entropy", "pressure", "vacuum", "fluid",
        "aerodynamics", "hydrodynamics", "sound", "acoustics", "vibration",
        "nuclear", "fission", "fusion", "radioactive", "half-life", "particle",
    ],
    "math": [
        "calculate", "formula", "equation", "algebra", "geometry", "trigonometry",
        "calculus", "derivative", "integral", "statistics", "probability",
        "ratio", "proportion", "percentage", "fraction", "decimal", "logarithm",
        "exponential", "matrix", "vector", "graph", "chart", "measure",
        "area", "volume", "perimeter", "circumference", "diameter", "radius",
        "angle", "degree", "radian", "coordinate", "conversion", "unit",
    ],
    "computing": [
        "computer", "software", "hardware", "program", "code", "algorithm",
        "database", "network", "internet", "server", "client", "protocol",
        "encryption", "cryptography", "hash", "password", "security",
        "virus", "malware", "hack", "firewall", "backup", "restore",
        "python", "javascript", "c++", "java", "rust", "go", "bash",
        "linux", "windows", "operating system", "kernel", "driver",
        "robot", "automation", "sensor", "actuator", " microcontroller",
        "arduino", "raspberry pi", "fpga", "pcb", "solder", "oscilloscope",
    ],
    "electronics": [
        "circuit", "resistor", "capacitor", "inductor", "transistor", "diode",
        "led", "ic", "chip", "op-amp", "relay", "switch", "potentiometer",
        "sensor", "thermistor", "photoresistor", "piezo", "motor", "servo",
        "antenna", "transmitter", "receiver", "amplifier", "filter",
        "oscillator", "timer", "555", "logic gate", "flip-flop", "multiplexer",
        "power supply", "regulator", "inverter", "converter", "transformer",
    ],
    "radio_comms": [
        "radio", "ham", "amateur", "transmit", "receive", "frequency", "band",
        "hf", "vhf", "uhf", "antenna", "coax", "swr", "modulation", "am", "fm",
        "ssb", "cw", "morse", "repeater", "satellite", "aprs", "packet",
        "cellular", "satphone", "walkie-talkie", "intercom", "signal",
        "encryption", "cipher", "one-time pad", "steganography",
    ],

    # ── Tier 3: Society & Governance ──
    "law": [
        "law", "legal", "court", "judge", "jury", "trial", "evidence",
        "witness", "testimony", "contract", "agreement", "lease", "deed",
        "constitution", "amendment", "rights", "civil rights", "human rights",
        "criminal", "felony", "misdemeanor", "arrest", "warrant", "subpoena",
        "property", "inheritance", "will", "trust", "estate", "tax",
        "treaty", "convention", "geneva", "hague", "war crime", "tribunal",
    ],
    "history": [
        "history", "ancient", "medieval", "renaissance", "revolution", "war",
        "empire", "dynasty", "civilization", "culture", "archaeology",
        "fossil", "artifact", "monument", "ruin", "excavation", "timeline",
        "president", "king", "queen", "emperor", "pharaoh", "caesar",
        "battle", "siege", "invasion", "treaty", "alliance", "colony",
        "independence", "constitution", "bill of rights", "manifesto",
    ],
    "military": [
        "military", "army", "navy", "air force", "marine", "special forces",
        "tactics", "strategy", "formation", "ambush", "patrol", "recon",
        "fortification", "trench", "bunker", "minefield", "booby trap",
        "artillery", "mortar", "rocket", "missile", "drone", "uav",
        "camouflage", "concealment", "deception", "counterintelligence",
        "logistics", "supply", "convoy", "blockade", "embargo",
    ],
    "psychology": [
        "psychology", "behavior", "emotion", "motivation", "cognition",
        "memory", "learning", "personality", "disorder", "therapy",
        "counseling", "meditation", "mindfulness", "stress", "coping",
        "grief", "loss", "bereavement", "crisis", "intervention",
        "group dynamics", "leadership", "negotiation", "conflict resolution",
        "persuasion", "propaganda", "deception", "body language",
    ],
    "religion_philosophy": [
        "religion", "faith", "belief", "worship", "prayer", "ritual",
        "bible", "quran", "torah", "veda", "sutra", "gospel", "hadith",
        "philosophy", "ethics", "morality", "virtue", "sin", "redemption",
        "existentialism", "stoicism", "epicureanism", "nihilism",
        "metaphysics", "epistemology", "logic", "reason", "argument",
    ],

    # ── Tier 4: Geography & Environment ──
    "geography": [
        "map", "terrain", "topography", "elevation", "coordinate", "latitude",
        "longitude", "compass", "bearing", "heading", "landmark", "waypoint",
        "river", "mountain", "valley", "plain", "desert", "forest", "jungle",
        "swamp", "marsh", "wetland", "tundra", "glacier", "cave", "canyon",
        "coast", "ocean", "sea", "lake", "pond", "spring", "aquifer",
        "climate", "weather", "forecast", "storm", "hurricane", "typhoon",
        "monsoon", "drought", "flood", "tsunami", "earthquake", "volcano",
    ],
    "energy": [
        "energy", "power", "electricity", "generator", "solar", "wind",
        "hydro", "hydroelectric", "dam", "turbine", "geothermal", "biomass",
        "nuclear", "reactor", "fission", "fusion", "fuel cell", "battery",
        "lithium", "lead acid", "inverter", "converter", "grid", "microgrid",
        "oil", "gas", "natural gas", "propane", "butane", "kerosene",
        "wood", "peat", "coal", "charcoal", "biofuel", "ethanol", "biodiesel",
    ],

    # ── Tier 5: Arts & Culture ──
    "arts_music": [
        "music", "song", "melody", "harmony", "rhythm", "chord", "scale",
        "instrument", "guitar", "piano", "violin", "drum", "flute", "trumpet",
        "sing", "choir", "orchestra", "band", "conduct", "compose",
        "art", "draw", "paint", "sketch", "sculpt", "pottery", "ceramic",
        "color", "pigment", "canvas", "brush", "perspective", "proportion",
    ],
    "crafts": [
        "sew", "knit", "crochet", "weave", "spin", "dye", "fabric", "cloth",
        "leather", "tan", "stitch", "embroidery", "quilt", "patch",
        "woodwork", "carve", "joinery", "cabinet", "furniture", "boat",
        "metalwork", "forge", "blacksmith", "anvil", "hammer", "cast",
        "glass", "blow", "mold", "kiln", "enamel", "mosaic",
    ],
    "language": [
        "language", "grammar", "vocabulary", "syntax", "translation",
        "dictionary", "etymology", "pronunciation", "alphabet", "script",
        "sign language", "braille", "morse code", "semaphore", "signal",
        "spanish", "french", "german", "chinese", "japanese", "arabic",
        "russian", "hindi", "portuguese", "italian", "korean", "latin",
    ],
    "literature": [
        "book", "novel", "story", "poem", "poetry", "prose", "fiction",
        "nonfiction", "biography", "autobiography", "essay", "journal",
        "shakespeare", "dickens", "tolstoy", "dostoevsky", "homer",
        "myth", "legend", "folklore", "fable", "epic", "saga",
        "writing", "composition", "rhetoric", "narrative", "dialogue",
    ],
}


# Priority order for domain matching (emergency domains first)
DOMAIN_PRIORITY = [
    "medical", "survival", "water_sanitation", "food_agriculture",
    "engineering", "energy", "chemistry", "physics", "math",
    "computing", "electronics", "radio_comms",
    "finance", "law", "history", "military", "psychology", "religion_philosophy",
    "geography", "arts_music", "crafts", "language", "literature",
]


def classify_domain(query: str) -> list[str]:
    """
    Return an ordered list of likely domains for a query.
    Highest-confidence domains come first.
    """
    query_lower = query.lower()
    words = set(re.findall(r"\b\w+\b", query_lower))
    scores: dict[str, int] = {}

    for domain, keywords in DOMAIN_KEYWORDS.items():
        score = 0
        for kw in keywords:
            kw_lower = kw.lower()
            # Exact phrase match scores higher
            if kw_lower in query_lower:
                score += 3
            # Word match scores lower
            elif kw_lower in words:
                score += 1
        if score > 0:
            scores[domain] = score

    # Sort by score descending, then by priority list for ties
    def sort_key(item: tuple[str, int]) -> tuple[int, int]:
        domain, score = item
        try:
            priority_idx = DOMAIN_PRIORITY.index(domain)
        except ValueError:
            priority_idx = 999
        return (-score, priority_idx)

    sorted_domains = sorted(scores.items(), key=sort_key)
    return [d for d, _ in sorted_domains]


def get_categories_for_query(query: str, top_n: int = 3) -> list[str] | None:
    """
    Return top-N domain categories for vault filtering.
    Returns None if no domain matches (fall back to unfiltered search).
    """
    domains = classify_domain(query)
    if not domains:
        return None
    return domains[:top_n]


# ── Emergency fast-path ─────────────────────────────────────────────────────

EMERGENCY_KEYWORDS = set(
    DOMAIN_KEYWORDS["medical"] +
    DOMAIN_KEYWORDS["survival"] +
    DOMAIN_KEYWORDS["water_sanitation"]
)


def is_emergency_query(query: str) -> bool:
    """
    Quick check if query is a Tier-1 emergency (medical/survival/water).
    Used to route to the smaller, faster emergency collection.
    """
    query_lower = query.lower()
    words = set(re.findall(r"\b\w+\b", query_lower))
    for kw in EMERGENCY_KEYWORDS:
        if kw in query_lower or kw in words:
            return True
    return False
