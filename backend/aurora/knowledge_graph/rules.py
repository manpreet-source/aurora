"""Rule-based extraction (no model). Deterministic and documented limits:

* candidate entities = acronyms, Capitalised multi-word phrases and "quoted terms" (single capitalised words only when
  not sentence-initial); a stop list removes common words.
* a relationship is proposed for two entities in the SAME sentence; its type comes from a verb between them
  (cites/supports/contradicts/uses/extends) else `related_to` (weight 0.4). The sentence is the evidence quote.
This is shallow pattern matching, not language understanding; all output is `extracted` (unreviewed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_ENTITIES = 40
_SENT = re.compile(r"(?<=[.!?])\s+|\n+")
_PHRASE = re.compile(r"\b(?:[A-Z][a-zA-Z0-9\-]+(?:\s+(?:of|for|and|the)\s+)?)(?:\s*[A-Z][a-zA-Z0-9\-]+)*\b")
_ACRO = re.compile(r"\b[A-Z][A-Z0-9]{1,9}\b")
_QUOTED = re.compile(r"[\"“]([^\"”]{3,60})[\"”]")
_STOP = frozenset(["The", "This", "That", "These", "Those", "A", "An", "And", "Or", "But", "If", "In", "On", "At", "For", "With", "From", "By", "To", "Of", "It", "We", "They", "He", "She", "Our", "Their", "His", "Her", "Its", "As", "Is", "Are", "Was", "Were", "Be", "Not", "No", "Yes", "However", "Therefore", "Thus", "Also", "When", "Where", "While", "What", "Which", "Who", "How", "Why", "Then", "There", "Here", "Some", "Many", "Most", "Each", "Both", "All", "Any"])
_VERBS = (("contradicts", ("contradict", "contradicts", "refutes", "disagrees with")),
          ("supports", ("supports", "confirms", "validates")),
          ("cites", ("cites", "references")),
          ("extends", ("extends", "builds on", "improves")),
          ("uses", ("uses", "employs", "applies", "leverages")))


@dataclass
class Mention:
    name: str
    quote: str


@dataclass
class Extracted:
    entities: dict[str, str] = field(default_factory=dict)  # key -> display name
    mentions: dict[str, str] = field(default_factory=dict)  # key -> first quote
    relations: list[tuple[str, str, str, float, str]] = field(default_factory=list)  # (a, b, type, weight, quote)


def key(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())[:200]


def _candidates(sentence: str) -> list[str]:
    found: list[str] = []
    for m in _QUOTED.finditer(sentence):
        found.append(m.group(1).strip())
    for m in _ACRO.finditer(sentence):
        found.append(m.group(0))
    for m in _PHRASE.finditer(sentence):
        phrase = m.group(0).strip()
        words = phrase.split()
        while words and words[0] in _STOP:
            words.pop(0)
        while words and (words[-1] in _STOP or words[-1].lower() in ("of", "for", "and", "the")):
            words.pop()
        if not words:
            continue
        if len(words) == 1 and (m.start() == 0 or len(words[0]) < 4):
            continue  # sentence-initial / short single words are usually not entities
        found.append(" ".join(words))
    seen: set[str] = set()
    out: list[str] = []
    for c in found:
        k = key(c)
        if k and k not in seen and len(c) <= 200:
            seen.add(k)
            out.append(c)
    return out


def _rel_type(sentence: str, a: str, b: str) -> tuple[str, float]:
    low = sentence.lower()
    ia, ib = low.find(a.lower()), low.find(b.lower())
    if ia < 0 or ib < 0:
        return "related_to", 0.4
    lo, hi = sorted((ia, ib))
    between = low[lo:hi]
    for rtype, words in _VERBS:
        if any(re.search(rf"\b{re.escape(w)}\b", between) for w in words):
            return rtype, 0.6
    return "related_to", 0.4


def extract(text: str) -> Extracted:
    out = Extracted()
    for sent in _SENT.split(text):
        sent = sent.strip()
        if len(sent) < 8:
            continue
        names = _candidates(sent)
        kept: list[str] = []
        for n in names:
            k = key(n)
            if k not in out.entities:
                if len(out.entities) >= MAX_ENTITIES:
                    continue
                out.entities[k] = n
                out.mentions[k] = sent[:500]
            kept.append(n)
        for i in range(len(kept)):
            for j in range(i + 1, len(kept)):
                a, b = kept[i], kept[j]
                if key(a) == key(b):
                    continue
                rtype, w = _rel_type(sent, a, b)
                out.relations.append((key(a), key(b), rtype, w, sent[:500]))
    return out
