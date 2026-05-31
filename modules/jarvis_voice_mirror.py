# -*- coding: utf-8 -*-
"""
jarvis_voice_mirror.py
═══════════════════════════════════════════════════════════════════════════════
Voice Mirror — JARVIS learns Gerald's speech DNA.

Without an LLM, JARVIS observes vocabulary, rhythm, formality, and emotional
markers from conversation history, then remixes its own responses to match
the relationship vibe.

Architecture
────────────
  VoiceHarvester   ← parses jarvis_memories.json → VoiceModel
  VoiceRemixer     ← takes any JARVIS text + VoiceModel → remixed text

Integration
───────────
  from jarvis_voice_mirror import VoiceHarvester, VoiceRemixer, VoiceModel
  
  harvester = VoiceHarvester(conversations)
  model     = harvester.harvest()
  remixer   = VoiceRemixer(model)
  
  # In say() before TTS:
  text = remixer.remix(text)
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
import re
import random
from collections import Counter
from typing import Optional
from pathlib import Path


# ─────────────────────────────────────────────────────────────────────────────
# VoiceModel — serializable speech DNA
# ─────────────────────────────────────────────────────────────────────────────

class VoiceModel:
    """Extracted speech fingerprint."""

    def __init__(self):
        # Rhythm
        self.avg_words_per_sentence: float = 6.0
        self.avg_sentences_per_turn: float = 2.0
        self.question_ratio: float = 0.3

        # Formality (0.0 = very casual, 1.0 = formal)
        self.formality_score: float = 0.5

        # Emotional intensity (caps, repeats, punctuation)
        self.emotional_intensity: float = 0.3
        self.repetition_score: float = 0.2

        # Vocabulary fingerprints
        self.sentence_starters: list[tuple[str, float]] = []
        self.sentence_enders: list[tuple[str, float]] = []
        self.fillers: list[tuple[str, float]] = []
        self.favorite_phrases: list[str] = []

        # Punctuation profile
        self.ellipsis_ratio: float = 0.0
        self.exclamation_ratio: float = 0.0

        # Greeting / farewell style
        self.greeting_signature: str = "hey"
        self.closing_signature: str = "alright"

        # Raw frequency data for advanced remixing
        self.word_freq: dict[str, int] = {}

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d: dict) -> "VoiceModel":
        m = cls()
        for k, v in d.items():
            if hasattr(m, k):
                setattr(m, k, v)
        return m


# ─────────────────────────────────────────────────────────────────────────────
# VoiceHarvester — extracts VoiceModel from conversation logs
# ─────────────────────────────────────────────────────────────────────────────

class VoiceHarvester:
    """Reads user utterances and distills a VoiceModel."""

    FORMAL_WORDS = {
        "regarding", "however", "therefore", "furthermore", "noted",
        "acknowledged", "additionally", "consequently", "nevertheless",
        "utilize", "implement", "proceed", "approximately",
    }

    CASUAL_WORDS = {
        "yeah", "yep", "nah", "gonna", "wanna", "kinda", "sorta",
        "cool", "alright", "okay", "ok", "hey", "hi", "yo", "man",
        "dude", "whatever", "stuff", "thing", "things", "guess",
    }

    FILLER_CANDIDATES = [
        "like", "you know", "i mean", "honestly", "basically",
        "actually", "literally", "sort of", "kind of", "man",
        "i guess", "right", "well",
    ]

    def __init__(self, conversations: list[dict]):
        self.conversations = conversations

    def harvest(self) -> VoiceModel:
        model = VoiceModel()

        user_texts = [c.get("user", "") for c in self.conversations if c.get("user")]
        if not user_texts:
            return model

        all_sentences = []
        for text in user_texts:
            all_sentences.extend(self._split_sentences(text))

        if not all_sentences:
            return model

        # ── Rhythm ──
        words_per_sent = [len(s.split()) for s in all_sentences]
        model.avg_words_per_sentence = sum(words_per_sent) / len(words_per_sent)
        model.avg_sentences_per_turn = len(all_sentences) / len(user_texts)

        # ── Questions ──
        questions = [s for s in all_sentences if s.strip().endswith("?")]
        model.question_ratio = len(questions) / len(all_sentences)

        # ── Formality ──
        all_words_raw = " ".join(user_texts).lower().split()
        word_set = set(all_words_raw)
        formal_hits = sum(1 for w in self.FORMAL_WORDS if w in word_set)
        casual_hits = sum(1 for w in self.CASUAL_WORDS if w in word_set)
        total_distinct = len(word_set) or 1
        casual_score = casual_hits / len(self.CASUAL_WORDS)
        formal_score = formal_hits / len(self.FORMAL_WORDS)
        # Formality 0 = very casual, 1 = very formal
        denom = casual_score + formal_score
        if denom < 0.05:
            model.formality_score = 0.5  # neutral default
        else:
            model.formality_score = formal_score / denom

        # ── Emotional intensity ──
        full_text = " ".join(user_texts)
        text_len = max(len(full_text), 1)
        caps_ratio = sum(1 for c in full_text if c.isupper()) / text_len
        excl_count = full_text.count("!")
        q_count = full_text.count("?")
        model.emotional_intensity = min(1.0, caps_ratio * 5 + excl_count * 0.05)
        model.exclamation_ratio = excl_count / max(len(all_sentences), 1)
        model.ellipsis_ratio = full_text.count("...") / max(len(all_sentences), 1)

        # ── Repetition ──
        repeats = 0
        for text in user_texts:
            words = text.lower().split()
            for i in range(len(words) - 1):
                if words[i] == words[i + 1]:
                    repeats += 1
        model.repetition_score = min(1.0, repeats / max(len(all_words_raw), 1))

        # ── Sentence starters ──
        # Only count the FIRST word of each user TURN (not every sentence in a ramble).
        # This prevents a single long utterance from inflating counts via sentence splitting.
        _EXCLUDED_STARTERS = {"jarvis", "gerald", "a", "an", "the", "and", "but",
                              "or", "so", "if", "it", "is", "was", "are", "were",
                              "to", "of", "in", "on", "at", "for", "with", "by",
                              "neil", "garvis", "hrvs", "hrb", "barbies"}  # known STT false names
        starters = []
        for text in user_texts:
            w = text.split()
            if w:
                raw = w[0].lower().rstrip(",.!?;:")
                if raw not in _EXCLUDED_STARTERS and len(raw) > 1:
                    starters.append(raw)
        # Require at least 2 occurrences across DIFFERENT turns
        starter_counts = Counter(starters)
        starters = [s for s in starters if starter_counts[s] >= 2]
        model.sentence_starters = self._top_items(starters, n=8)

        # ── Sentence enders ──
        enders = []
        for s in all_sentences:
            w = s.split()
            if w:
                enders.append(w[-1].lower().rstrip(",.!?;:"))
        model.sentence_enders = self._top_items(enders, n=8)

        # ── Fillers ──
        filler_counts = Counter()
        text_lower = full_text.lower()
        for filler in self.FILLER_CANDIDATES:
            filler_counts[filler] = text_lower.count(filler)
        model.fillers = [(k, v) for k, v in filler_counts.most_common(5) if v > 0]

        # ── Favorite phrases (2–3 grams, appears 2+ times) ──
        phrases = []
        for text in user_texts:
            words = re.findall(r"[a-zA-Z']+", text.lower())
            for n in [2, 3]:
                for i in range(len(words) - n + 1):
                    phrases.append(" ".join(words[i:i + n]))
        phrase_counts = Counter(phrases)
        model.favorite_phrases = [p for p, c in phrase_counts.most_common(10) if c >= 2]

        # ── Word frequency ──
        model.word_freq = dict(Counter(all_words_raw).most_common(100))

        # ── Greeting signature ──
        greetings = [s for s in all_sentences if any(
            w in s.lower() for w in ["hey", "hi", "hello", "yo", "what's up", "how's it going", "hows it going"]
        )]
        if greetings:
            first = greetings[0].split()[:2]
            model.greeting_signature = " ".join(first).lower()

        # ── Closing signature ──
        closings = [s for s in all_sentences if any(
            w in s.lower() for w in ["bye", "later", "alright", "peace", "see ya", "goodnight", "cya"]
        )]
        if closings:
            strip_chars = '.!?' + chr(92) + chr(34)
            model.closing_signature = closings[-1].split()[-1].lower().rstrip(strip_chars)

        return model

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        """Split on sentence boundaries, preserving fragments."""
        # Handle ellipsis gracefully
        text = text.replace("...", "\x00ELLIPSIS\x00")
        sentences = re.split(r'(?<=[.!?])\s+', text)
        sentences = [s.replace("\x00ELLIPSIS\x00", "...") for s in sentences]
        return [s.strip() for s in sentences if s.strip()]

    @staticmethod
    def _top_items(items: list[str], n: int = 5) -> list[tuple[str, float]]:
        counts = Counter(items)
        total = sum(counts.values()) or 1
        return [(k, v / total) for k, v in counts.most_common(n)]


# ─────────────────────────────────────────────────────────────────────────────
# VoiceRemixer — reshapes JARVIS text through the user's voice model
# ─────────────────────────────────────────────────────────────────────────────

class VoiceRemixer:
    """Transforms JARVIS output to match learned user speech patterns."""

    # Targeted casualization: formal phrase → list of casual replacements
    CASUAL_MAP: dict[str, list[str]] = {
        "regarding": ["about", "on"],
        "currently": ["right now", "at the moment"],
        "noted": ["got it", "heard"],
        "acknowledged": ["alright", "got it", "yeah"],
        "emotional state": ["how you're feeling", "what you're going through", "your headspace"],
        "i will not pretend": ["not gonna act like", "won't pretend"],
        "i won't pretend": ["not gonna act like"],
        "systems online": ["i'm here", "i'm awake", "online"],
        "all quiet": ["nothing crazy", "all good", "quiet on my end"],
        "what's on your mind?": ["what's up?", "what's going on?", "what's the deal?"],
        "what's on your mind": ["what's up", "what's going on", "what's the deal"],
        "accessing": ["pulling up", "checking", "looking at"],
        "according to": ["says here", "apparently"],
        "rephrase": ["say it different", "try again", "run that by me again"],
        "that didn't resolve": ["didn't get that", "not sure what you mean"],
        "say it differently": ["say it another way", "try saying it different"],
        "i'm not sure what you want": ["not following you", "didn't catch that"],
        "try again": ["give it another shot", "one more time"],
        "confirmed": ["got it", "alright", "sure thing"],
        "as you wish": ["you got it", "whatever you say"],
        "understood": ["got it", "alright", "makes sense"],
        "standing down": ["backing off", "i'm out", "fine"],
        "cancelled": ["never mind", "scrapped", "forget it"],
        "aborted": ["bailed", "called it off"],
        "proceed": ["go ahead", "do your thing"],
        "awaiting instructions": ["waiting on you", "what's next?"],
        "i encountered a network error": ["connection hiccupped", "net's being weird"],
        "i searched the web": ["i looked around", "checked online"],
        "couldn't retrieve any clear details": ["didn't find much", "came up empty"],
        "at this time": ["right now"],
        "in order to": ["to"],
        "due to the fact that": ["because"],
        "for the purpose of": ["to"],
    }

    def __init__(self, model: VoiceModel):
        self.model = model

    def remix(self, text: str, intensity: float = 0.75) -> str:
        """
        Apply voice-model transformations.
        intensity 0.0 = untouched, 1.0 = fully remixed.
        Skips starter injection for very short canned responses (greetings, etc).
        """
        if not text or intensity <= 0:
            return text

        # Skip starter injection for short canned responses (greetings, confirmations)
        word_count = len(text.split())
        is_canned = word_count <= 6 and any(
            text.lower().startswith(w) for w in
            ["hey", "hi", "hello", "yo", "alright", "okay", "ok", "noted",
             "confirmed", "got it", "i'm here", "i'm awake", "online",
             "going quiet", "see you", "later", "cancelled", "aborted"]
        )

        sentences = self._split_sentences(text)
        if not sentences:
            return text

        # 1. Casualize vocabulary
        sentences = [self._casualize(s, intensity) for s in sentences]

        # 2. Normalize sentence length (break long ones if user is terse)
        if self.model.avg_words_per_sentence < 7:
            sentences = self._shorten_sentences(sentences)

        # 3. Inject learned sentence starters (skip for canned short responses)
        if not is_canned:
            sentences = self._maybe_starter(sentences, intensity)

        # 4. Inject learned fillers (sparingly, 1 per response max)
        sentences = self._maybe_filler(sentences, intensity)

        # 5. Reassemble
        result = " ".join(sentences)

        # 6. Mirror punctuation style
        result = self._mirror_punctuation(result)

        # 7. Very casual users → occasional lowercase softening on first word
        if self.model.formality_score < 0.25 and random.random() < intensity * 0.25:
            result = self._soften_leading_case(result)

        return result

    # ── Internal transformers ──

    def _casualize(self, sent: str, intensity: float) -> str:
        sent_lower = sent.lower()
        for formal, replacements in self.CASUAL_MAP.items():
            if formal in sent_lower and random.random() < intensity * 0.85:
                replacement = random.choice(replacements)
                # Case-preserving substitution
                pattern = re.compile(re.escape(formal), re.IGNORECASE)
                sent = pattern.sub(replacement, sent, count=1)
                sent_lower = sent.lower()
        return sent

    def _shorten_sentences(self, sentences: list[str]) -> list[str]:
        """If user speaks in short bursts, break long sentences at natural joints."""
        result = []
        for sent in sentences:
            words = sent.split()
            if len(words) > 14:
                split_at = None
                for marker in [", and ", ", but ", ". however, ", " — ", " - ", "; "]:
                    if marker in sent:
                        parts = sent.split(marker, 1)
                        if len(parts) == 2:
                            split_at = marker
                            break
                if split_at:
                    parts = sent.split(split_at, 1)
                    result.append(parts[0].strip())
                    # Continue second part with lowercase if it starts capitalized
                    second = parts[1].strip()
                    if second and second[0].isupper():
                        second = second[0].lower() + second[1:]
                    result.append(second)
                else:
                    result.append(sent)
            else:
                result.append(sent)
        return result

    def _maybe_starter(self, sentences: list[str], intensity: float) -> list[str]:
        """Inject learned sentence starter — very conservative."""
        if not self.model.sentence_starters or random.random() > intensity * 0.12:
            return sentences
        if not sentences:
            return sentences

        starter, weight = random.choice(self.model.sentence_starters)
        first = sentences[0]
        total_words = sum(len(s.split()) for s in sentences)

        # Insignificant pattern — skip one-offs / STT noise
        if weight < 0.05:
            return sentences

        # Only inject into longer responses (>10 words)
        if total_words < 10:
            return sentences

        # Avoid doubling
        if first.lower().startswith(starter):
            return sentences

        # Don't clobber a name at the start
        if first.split()[0].lower() in ("gerald", "jarvis") if first.split() else False:
            return sentences

        # Never inject assistant/user name or short noise words
        if starter.lower() in ("jarvis", "gerald", "i", "you", "it", "is", "was", "are", "were",
                               "the", "a", "an", "and", "but", "or", "so", "if", "to", "of",
                               "in", "on", "at", "for", "with", "by", "this", "that", "these",
                               "there", "then", "than", "when", "where", "what", "who", "how",
                               "why", "which", "my", "your", "his", "her", "our", "their"):
            return sentences

        # Skip short starters (<4 chars)
        if len(starter) < 4:
            return sentences

        # Inject starter
        new_first = starter.capitalize()
        if not first.lower().startswith(("hey", "hi", "yo", "alright", "okay", "ok", "so", "yeah")):
            if random.random() < 0.5:
                new_first = f"{new_first}, {first[0].lower()}{first[1:]}"
            else:
                new_first = f"{new_first} — {first[0].lower()}{first[1:]}"
            sentences[0] = new_first
        return sentences

    def _maybe_filler(self, sentences: list[str], intensity: float) -> list[str]:
        if not self.model.fillers or random.random() > intensity * 0.25:
            return sentences
        if not sentences:
            return sentences

        filler = random.choice([f[0] for f in self.model.fillers])
        idx = random.randint(0, len(sentences) - 1)
        target = sentences[idx]

        # Don't inject into questions or very short sentences
        if target.strip().endswith("?") or len(target.split()) < 3:
            return sentences
        if filler.lower() in target.lower():
            return sentences

        # Append filler before the period
        target = target.rstrip(".!?")
        if random.random() < 0.5:
            sentences[idx] = f"{target}, {filler}."
        else:
            sentences[idx] = f"{target}. {filler.capitalize()}."
        return sentences

    def _mirror_punctuation(self, text: str) -> str:
        # Ellipsis mirroring
        if self.model.ellipsis_ratio > 0.05 and random.random() < 0.12:
            text = text.replace(". ", "... ", 1)

        # Exclamation mirroring (emotional intensity)
        if self.model.emotional_intensity > 0.6 and random.random() < 0.12:
            if "!" not in text and "?" not in text:
                text = text.rstrip(".") + "!"

        # Question mirroring (if user asks lots of questions)
        if self.model.question_ratio > 0.5 and random.random() < 0.08:
            if not text.endswith("?") and not text.endswith("!"):
                text = text.rstrip(".") + "?"
        return text

    def _soften_leading_case(self, text: str) -> str:
        """For very casual users, occasionally lowercase the first word."""
        words = text.split()
        if not words:
            return text
        first = words[0]
        # Only soften short casual openers
        if len(first) < 6 and first[0].isupper() and first.lower() not in ("gerald", "jarvis", "i"):
            words[0] = first[0].lower() + first[1:]
            return " ".join(words)
        return text

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        text = text.replace("...", "\x00ELLIPSIS\x00")
        sentences = re.split(r'(?<=[.!?])\s+', text)
        sentences = [s.replace("\x00ELLIPSIS\x00", "...") for s in sentences]
        return [s.strip() for s in sentences if s.strip()]


# ─────────────────────────────────────────────────────────────────────────────
# Convenience loader
# ─────────────────────────────────────────────────────────────────────────────

def load_remixer_from_memories(memory_path: str | Path) -> VoiceRemixer | None:
    """Build a VoiceRemixer from a jarvis_memories.json file."""
    try:
        data = json.loads(Path(memory_path).read_text(encoding="utf-8"))
    except Exception:
        return None

    conversations = data.get("conversations", [])
    if not conversations:
        return None

    harvester = VoiceHarvester(conversations)
    model = harvester.harvest()
    return VoiceRemixer(model)


# ─────────────────────────────────────────────────────────────────────────────
# Standalone diagnostic
# ─────────────────────────────────────────────────────────────────────────────

def _demo():
    sample_conversations = [
        {"user": "Hey jarvis, how's it going?", "jarvis": "Systems online."},
        {"user": "Everything is cool, man. everything is cool. everything is alright", "jarvis": "Noted."},
        {"user": "Yeah, i know. and what have you been doing lately?", "jarvis": "Waiting."},
        {"user": "Hey jarvis, what is the price of apple shares?", "jarvis": "Accessing..."},
        {"user": "Who wrote the theory of relativity?", "jarvis": "Einstein."},
    ]

    harvester = VoiceHarvester(sample_conversations)
    model = harvester.harvest()

    print("\n═══ Voice Model ═══")
    print(f"  Formality:       {model.formality_score:.2f} (0=casual, 1=formal)")
    print(f"  Avg sent len:    {model.avg_words_per_sentence:.1f} words")
    print(f"  Question ratio:  {model.question_ratio:.2f}")
    print(f"  Emotional int:   {model.emotional_intensity:.2f}")
    print(f"  Repetition:      {model.repetition_score:.2f}")
    print(f"  Starters:        {model.sentence_starters}")
    print(f"  Fillers:         {model.fillers}")
    print(f"  Fav phrases:     {model.favorite_phrases[:5]}")
    print(f"  Greeting sig:    {model.greeting_signature}")
    print(f"  Closing sig:     {model.closing_signature}")

    remixer = VoiceRemixer(model)

    test_lines = [
        "Systems online, Gerald. All quiet. What's on your mind?",
        "Emotional state noted, Gerald. I won't pretend I know what to do with it.",
        "That didn't resolve. Rephrase.",
        "Accessing Yahoo Finance... AAPL is currently trading at 198 USD.",
        "I searched the web, Gerald, but couldn't retrieve any clear details right now.",
    ]

    print("\n═══ Remixed Output ═══")
    for line in test_lines:
        remixed = remixer.remix(line, intensity=0.8)
        print(f"\n  ORIG:  {line}")
        print(f"  REMIX: {remixed}")


if __name__ == "__main__":
    _demo()
