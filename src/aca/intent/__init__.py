"""Intent Interpreter: free text (English or Spanish) -> CreativeIntent, deterministically.

A lexicon parser, not a language model: the calling model may already pass structured fields,
and this fills what it can from the words, recording each inference so it can be explained
and overridden. Unrecognized words are ignored, never guessed at.

References ("like X", "inspired by X") are kept as descriptive text only. They may steer
attributes such as mood or energy through the words around them, never copied material.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from aca.contracts.music import CreativeIntent, Energy, KeySpec, Output, SectionIntent
from aca.styles import StyleLibrary, library
from aca.theory.core import NOTE_NAMES, SCALE_ALIASES, SCALES

MOODS: Dict[str, List[str]] = {
    "dark": ["dark", "oscuro", "oscura", "sombrio", "ominous", "sinister", "menacing"],
    "melancholic": ["sad", "melancholic", "melancholy", "triste", "nostalgic", "nostalgico", "bittersweet", "emotional", "emotivo"],
    "happy": ["happy", "uplifting", "joyful", "alegre", "feliz", "bright", "sunny", "euphoric", "euforico"],
    "chill": ["chill", "relaxed", "relajado", "mellow", "calm", "tranquilo", "laid back", "laid-back", "smooth"],
    "aggressive": ["aggressive", "agresivo", "hard", "angry", "intense", "intenso", "heavy"],
    "dreamy": ["dreamy", "ethereal", "etereo", "hazy", "floating", "atmospheric", "atmosferico"],
    "epic": ["epic", "epico", "cinematic", "grand", "heroic", "majestic"],
    "romantic": ["romantic", "romantico", "sensual", "sexy", "intimate", "intimo"],
    "hypnotic": ["hypnotic", "hipnotico", "trance", "repetitive", "driving"],
    "mysterious": ["mysterious", "misterioso", "tense", "suspense", "eerie"],
    "groovy": ["groovy", "funky", "bouncy", "danceable", "bailable"],
}
MINOR_MOODS = {"dark", "melancholic", "aggressive", "mysterious"}
MAJOR_MOODS = {"happy", "romantic"}

ENERGY_WORDS: Dict[Energy, List[str]] = {
    "low": ["low energy", "soft", "suave", "slow", "lento", "lenta", "minimal", "sparse", "quiet", "gentle", "ambient"],
    "medium": ["medium energy", "mid tempo", "mid-tempo", "moderate"],
    "high": ["high energy", "energetic", "energico", "energetico", "fast", "rapido", "rapida", "banger", "peak time",
             "peak-time", "festival", "powerful", "potente", "uptempo", "up-tempo"],
}
# words -> role (or "drums" etc.). Order matters only for documentation.
INSTRUMENTS: Dict[str, List[str]] = {
    "drums": ["drums", "beat", "bateria", "drum", "percussion kit"],
    "percussion": ["percussion", "percusion", "congas", "bongos", "shaker", "shakers", "tambourine"],
    "bass": ["bass", "bajo", "bassline", "808", "sub", "sub bass", "upright bass"],
    "chords": ["chords", "acordes", "guitar", "guitarra", "stabs", "skank"],
    "keys": ["keys", "piano", "rhodes", "e-piano", "epiano", "organ", "organo", "clav", "teclado", "teclados"],
    "pad": ["pad", "pads", "strings", "cuerdas", "atmosphere", "texture", "textures", "drone"],
    "lead": ["lead", "melody", "melodia", "hook", "flute", "flauta", "horns", "brass", "sax", "trumpet", "vocal chop",
             "vientos", "metales", "trompeta", "saxofon"],
    "arp": ["arp", "arps", "arpeggio", "arpegio", "arpeggiated", "plucks", "pluck"],
}
RHYTHM_WORDS: Dict[str, List[str]] = {
    "swing": ["swing", "swung", "shuffle", "shuffled", "con swing"],
    "straight": ["straight", "quantized", "cuadrado", "robotic"],
    "half_time": ["half time", "half-time", "halftime", "medio tiempo"],
    "double_time": ["double time", "double-time", "doble tiempo"],
    "syncopated": ["syncopated", "sincopado", "offbeat", "off-beat"],
    "polyrhythmic": ["polyrhythm", "polyrhythmic", "polirritmico", "polyrhythms"],
    "triplet": ["triplet", "triplets", "tresillos", "tresillo"],
}
COMPLEXITY_WORDS: Dict[str, List[str]] = {
    "simple": ["simple", "basic", "basico", "sencillo", "minimal", "minimalist", "easy"],
    "complex": ["complex", "complejo", "intricate", "detailed", "elaborate", "rich", "virtuosic"],
}
LEVEL_WORDS: Dict[str, List[str]] = {
    "beginner": ["beginner", "principiante", "new to", "learning", "aprendiendo", "explain", "explica", "teach me"],
    "advanced": ["advanced", "avanzado", "pro", "experienced", "veteran", "veterano", "fast workflow", "skip explanations"],
}
OUTPUTS: List[Tuple[Output, List[str]]] = [
    ("template", ["template", "plantilla"]),
    ("arrangement", ["arrangement", "arreglo", "song structure", "estructura"]),
    ("song", ["full song", "song", "track", "cancion", "tema"]),
    ("loop", ["loop", "bucle", "riddim", "groove"]),
    ("drums", ["drum pattern", "drums only", "just drums", "solo bateria", "beat only"]),
    ("bass", ["bassline", "bass line", "linea de bajo"]),
    ("chords", ["chord progression", "progression", "progresion", "chords only"]),
    ("melody", ["melody", "melodia", "topline", "hook"]),
    ("arpeggio", ["arpeggio", "arpegio", "arp"]),
    ("pad", ["pad only", "pad texture"]),
    ("section", ["intro", "drop", "chorus", "verse", "breakdown", "bridge", "coro", "estribillo"]),
]
SECTION_WORDS = {"intro": "intro", "verse": "verse", "verso": "verse", "estrofa": "verse", "pre-chorus": "pre_chorus",
                 "prechorus": "pre_chorus", "chorus": "chorus", "coro": "chorus", "estribillo": "chorus",
                 "hook": "hook", "drop": "drop", "build": "build", "buildup": "build", "build-up": "build",
                 "breakdown": "breakdown", "break": "break", "bridge": "bridge", "puente": "bridge", "outro": "outro",
                 "solo": "solo", "head": "head"}
_NOTE = r"([a-g])(#|b|sharp|flat|sostenido|bemol)?"
_SOLFEGE = {"do": "C", "re": "D", "mi": "E", "fa": "F", "sol": "G", "la": "A", "si": "B"}


@dataclass
class Interpretation:
    intent: CreativeIntent
    inferred: Dict[str, str] = field(default_factory=lambda: {})        # field -> the words that set it
    assumptions: List[str] = field(default_factory=lambda: [])
    unrecognized_styles: List[str] = field(default_factory=lambda: [])


def _norm(text: str) -> str:
    table = str.maketrans("áéíóúñü", "aeiounu")
    return " " + re.sub(r"\s+", " ", text.lower().translate(table)) + " "


def _has(text: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


def _first(text: str, lexicon: Dict[str, List[str]]) -> List[Tuple[str, str]]:
    return [(key, word) for key, words in lexicon.items() for word in words if _has(text, word)]


def parse_tempo(text: str) -> Optional[float]:
    m = re.search(r"(\d{2,3}(?:\.\d+)?)\s*(?:bpm|b\.p\.m|beats per minute)", text) or re.search(
        r"(?:tempo|at|a)\s+(\d{2,3})(?![\d/])", text)
    if m:
        value = float(m.group(1))
        return value if 40 <= value <= 250 else None
    return None


def parse_meter(text: str) -> Optional[Tuple[int, int]]:
    m = re.search(r"(?<![\d.])(\d{1,2})\s*/\s*(2|4|8|16)(?!\d)", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    if _has(text, "waltz") or _has(text, "vals") or _has(text, "in 3") or _has(text, "en 3"):
        return 3, 4
    return None


def _note_name(letter: str, accidental: Optional[str]) -> str:
    name = letter.upper()
    if accidental in ("#", "sharp", "sostenido"):
        return NOTE_NAMES[(NOTE_NAMES.index(name) + 1) % 12]
    if accidental in ("b", "flat", "bemol"):
        return NOTE_NAMES[(NOTE_NAMES.index(name) - 1) % 12]
    return name


def parse_key(raw: str) -> Optional[KeySpec]:
    """'in F# minor', 'A dorian', 'key of Eb', 'Cm', 'en la menor', 'in D'."""
    text = _norm(raw)
    for sol, letter in _SOLFEGE.items():
        m = re.search(r"(?:en|in)\s+" + sol + r"(\s?(?:#|b|sostenido|bemol))?\s+(mayor|menor|major|minor)", text)
        if m:
            acc = (m.group(1) or "").strip() or None
            return KeySpec(root=_note_name(letter.lower(), acc), scale="minor" if m.group(2) in ("menor", "minor") else "major")
    scale_words = sorted(list(SCALES) + list(SCALE_ALIASES) + ["min", "maj", "m"], key=len, reverse=True)
    scale_alt = "|".join(re.escape(s.replace("_", " ")) for s in scale_words)
    m = re.search(r"(?:key of|in|en|key)\s+" + _NOTE + r"\s?(" + scale_alt + r")?(?![a-z0-9#])", text)
    if not m:
        m = re.search(r"(?<![a-z0-9])" + _NOTE + r"\s?(" + scale_alt + r")(?![a-z0-9#])", text)
    if not m:
        return None
    letter, accidental, scale = m.group(1), m.group(2), (m.group(3) or "").strip()
    if letter == "a" and not accidental and not scale:
        return None                                        # "in a" is an article, not a key
    if scale in ("m", "min"):
        scale = "minor"
    elif scale in ("maj", ""):
        scale = "major" if scale == "maj" else ""
    scale = SCALE_ALIASES.get(scale.replace(" ", "_"), scale.replace(" ", "_"))
    return KeySpec(root=_note_name(letter, accidental), scale=scale or "major")


def parse_bars(text: str) -> Optional[int]:
    m = re.search(r"(\d{1,3})\s*(?:bars?|compases|compas|measures?)", text)
    if m and 1 <= int(m.group(1)) <= 512:
        return int(m.group(1))
    return None


def parse_references(raw: str) -> List[str]:
    refs = re.findall(r"(?:inspired by|in the style of|like|vibe of|tipo|estilo de|inspirado en|como)\s+([A-Z][\w'&.\- ]{1,40})", raw)
    return [r.strip(" .,") for r in refs if r.strip(" .,")]


def interpret(text: str, styles: Optional[StyleLibrary] = None, seed: Optional[int] = None) -> Interpretation:
    lib = styles or library()
    t = _norm(text)
    result = Interpretation(intent=CreativeIntent(text=text, seed=seed))
    intent = result.intent

    hits = lib.find_all(text)
    if hits:
        intent.genre, intent.subgenre = hits[0]
        rest = hits[1:]
        # "cinematic ... epic trailer": a later subgenre of the same family refines it, not a hybrid
        same = next((h for h in rest if h[0] == intent.genre and h[1]), None)
        if same and intent.subgenre is None:
            intent.subgenre = same[1]
            rest = [h for h in rest if h != same]
        # "lofi hip hop": the family is implied. Two subgenres of one family ("cumbia y vallenato") are a hybrid.
        rest = [h for h in rest if h[0] != intent.genre or (h[1] and intent.subgenre and h[1] != intent.subgenre)]
        result.inferred["genre"] = "/".join(x for x in (intent.genre, intent.subgenre) if x)
        intent.secondary_genres = [("%s/%s" % h) if h[1] else h[0] for h in rest]
    m = re.search(r"(?:genre|genero|style|estilo)\s*[:=]\s*([a-z][a-z \-]+)", t)
    if not hits and m:
        result.unrecognized_styles.append(m.group(1).strip())

    moods = list(dict.fromkeys(k for k, _ in _first(t, MOODS)))
    intent.mood = moods
    levels: List[Energy] = ["high", "low", "medium"]
    for level in levels:
        word = next((w for w in ENERGY_WORDS[level] if _has(t, w)), None)
        if word:
            intent.energy = level
            result.inferred["energy"] = word
            break
    if intent.energy is None and moods:
        intent.energy = "high" if moods[0] in ("aggressive", "epic", "hypnotic") else (
            "low" if moods[0] in ("chill", "dreamy", "melancholic") else None)
        if intent.energy:
            result.inferred["energy"] = "mood:" + moods[0]

    intent.tempo_bpm = parse_tempo(t)
    intent.time_signature = parse_meter(t)
    intent.key = parse_key(text)
    intent.bars = parse_bars(t)

    exclude: List[str] = []
    for role, words in INSTRUMENTS.items():
        for w in words:
            if re.search(r"(?:no|without|sin|minus|except)\s+(?:the\s+|el\s+|la\s+)?" + re.escape(w) + r"(?![a-z])", t):
                exclude.append(role)
    intent.exclude = list(dict.fromkeys(exclude))
    instruments = [w for role, words in INSTRUMENTS.items() for w in words if _has(t, w) and role not in exclude]
    intent.instrumentation = list(dict.fromkeys(instruments))
    intent.rhythm = list(dict.fromkeys(k for k, _ in _first(t, RHYTHM_WORDS)))
    if re.search(r"ninths?|9ths?|extended chords|novenas?|acordes extendidos|neo[- ]?soul", t):
        intent.extensions = "extended"
    elif re.search(r"sevenths?|7ths?|maj7|jazzy|jazzer[oa]s?|s[eé]ptimas?|cuatr[ií]adas?", t):
        intent.extensions = "sevenths"
    elif re.search(r"triads?|simple chords|tr[ií]adas?|acordes simples", t):
        intent.extensions = "triads"
    if intent.extensions:
        result.inferred["extensions"] = intent.extensions
    if re.search(r"bajo(s)? (muy )?(profundo|grave|gordo)|deep bass|sub ?bass|deep low end|low end profundo", t):
        intent.deep_bass = True
        result.inferred["deep_bass"] = "deep bass"
    if re.search(r"bajo(s)? protagonista|linea de bajo (que sea |como )?protagonista|bajo (que sea |como )?(el )?protagonista|"
                 r"bass[- ]led|leading bass|bass (line )?(as|is) the lead|melodic bass|bass (line )?up front|bajo al frente", t):
        intent.emphasis = ["bass"]
        result.inferred["emphasis"] = "bass"
    if re.search(r"(mas|mucha|muchas|harta|bastante) percusion|percusion(es)? (rica|abundante)|(more|lots of|heavy|rich) percussion|"
                 r"percusivo|percussive", t):
        intent.percussion = "rich"
    elif re.search(r"(menos|poca|pocas|sin|minima) percusion|(less|minimal|no) percussion|solo la bateria", t):
        intent.percussion = "minimal"
    if intent.percussion:
        result.inferred["percussion"] = intent.percussion
    comp = _first(t, COMPLEXITY_WORDS)
    if comp:
        intent.complexity = "simple" if comp[0][0] == "simple" else "complex"
    lvl = _first(t, LEVEL_WORDS)
    if lvl:
        intent.level = "beginner" if lvl[0][0] == "beginner" else "advanced"

    only = re.search(r"(?:just|only|solo|solamente)\s+(?:a\s+|an\s+|the\s+|un\s+|una\s+)?([a-z\- ]+?)(?: line| pattern| part)?(?:[ ,.]|$)", t)
    if only:
        word = only.group(1).strip().split(" ")[0]
        role = next((r for r, ws in INSTRUMENTS.items() if word in ws), None)
        mapping: Dict[str, Output] = {"drums": "drums", "bass": "bass", "chords": "chords", "keys": "chords",
                                      "lead": "melody", "arp": "arpeggio", "pad": "pad", "percussion": "drums"}
        if role in mapping:
            intent.output = mapping[role]
            result.inferred["output"] = only.group(0).strip()
    if intent.output is None:
        for output, words in OUTPUTS:
            found = next((w for w in words if _has(t, w)), None)
            if found:
                intent.output = output
                result.inferred["output"] = found
                break

    sections: List[SectionIntent] = []
    for word, kind in SECTION_WORDS.items():
        if word == "hook" and intent.genre not in ("hiphop", "rnb", "reggae", "dancehall", "latin", "afrobeat"):
            continue
        if word == "drop" and re.search(r"one[\s-]+drops?(?![a-z])", t) and not re.search(
                r"(?:the|a|big|first|second|el|un)\s+drops?(?![a-z])|drop section", t):
            continue                                           # "one drop" is a reggae rhythm, not an EDM section
        if word == "solo" and not re.search(r"(?:a|the|guitar|sax|piano|un|with)\s+solos?(?![a-z])|solo section", t):
            continue                                           # Spanish "solo" = "only"
        if _has(t, word) and all(s.name != kind for s in sections):
            sections.append(SectionIntent(name=kind, character=[]))
    order = {k: i for i, k in enumerate(["intro", "verse", "pre_chorus", "chorus", "hook", "build", "drop", "breakdown",
                                          "break", "bridge", "solo", "head", "outro"])}
    intent.sections = sorted(sections, key=lambda s: order.get(s.name, 99))
    intent.references = parse_references(text)

    # assumptions the generator will make, stated up front
    if intent.genre is None:
        result.assumptions.append("No style recognized: a neutral electronic profile will be used")
    if intent.key is None:
        minor = bool(set(moods) & MINOR_MOODS)
        result.assumptions.append("No key given: the style's default %s key will be chosen" %
                                  ("minor" if minor else "major" if set(moods) & MAJOR_MOODS else ""))
    if intent.tempo_bpm is None:
        result.assumptions.append("No tempo given: the style's typical tempo, adjusted for energy")
    if intent.output is None:
        result.assumptions.append("No output type given: an 8-bar loop with the style's essential roles")
    if intent.references:
        result.assumptions.append("References are treated as descriptive attributes only; nothing is copied from them")
    result.assumptions = [re.sub(r"\s+", " ", a) for a in result.assumptions]
    return result
