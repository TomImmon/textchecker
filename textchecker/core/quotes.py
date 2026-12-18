"""Erkennung von Anführungszeichen: Ebene (doppelt/einfach), Rolle (öffnend/schließend), Paare.

Die Rolle wird zuerst aus dem Kontext bestimmt (Leerraum davor → öffnend, Leerraum/Satzzeichen
danach → schließend). Ist der Kontext unklar, gilt die übliche deutsche Bedeutung des Zeichens
(„ öffnend, “ schließend, » öffnend, « schließend …), bei geraden Zeichen die Reihenfolge.
"""
from __future__ import annotations

from dataclasses import dataclass, field

DOUBLE = "double"
SINGLE = "single"
OPEN = "open"
CLOSE = "close"

# Zielzeichen je Stil
STYLES = {
    "german": {(DOUBLE, OPEN): "„", (DOUBLE, CLOSE): "“", (SINGLE, OPEN): "‚", (SINGLE, CLOSE): "‘"},
    "guillemets": {(DOUBLE, OPEN): "»", (DOUBLE, CLOSE): "«", (SINGLE, OPEN): "›", (SINGLE, CLOSE): "‹"},
}
STYLE_LABEL = {"german": "deutsche Anführungszeichen „…“", "guillemets": "Guillemets »…«"}

DOUBLE_CHARS = set('"„“”«»‟〝〞＂')
SINGLE_CHARS = set("‚‘›‹‛")
APOSTROPHE_CHARS = set("'’")
ALL_QUOTES = DOUBLE_CHARS | SINGLE_CHARS | APOSTROPHE_CHARS

ALWAYS_OPEN = set("„‚")
DEFAULT_ROLE = {"“": CLOSE, "‘": CLOSE, "”": CLOSE, "»": OPEN, "«": CLOSE, "›": OPEN, "‹": CLOSE,
                "‟": OPEN, "‛": OPEN, "〝": OPEN, "〞": CLOSE}

_OPEN_CONTEXT = set("([{/—–-") | {"\u00a0", "\u202f"}
_CLOSE_CONTEXT = set(".,;:!?)]}…—–-/")


@dataclass
class QuoteMark:
    pos: int
    char: str
    level: str
    role: str | None = None
    certain: bool = True  # Rolle eindeutig aus dem Kontext bzw. Zeichen
    pair: int | None = None  # Index des Partners in der Liste
    nested: bool = False  # doppelte Anführung innerhalb einer doppelten Anführung

    def style(self) -> str | None:
        for name, chars in STYLES.items():
            if chars.get((self.level, self.role)) == self.char:
                return name
        return None


@dataclass
class QuoteAnalysis:
    text: str
    marks: list[QuoteMark] = field(default_factory=list)

    def pairs(self) -> list[tuple[QuoteMark, QuoteMark]]:
        return [(m, self.marks[m.pair]) for m in self.marks if m.role == OPEN and m.pair is not None]

    def unpaired(self) -> list[QuoteMark]:
        return [m for m in self.marks if m.pair is None]


def _is_open_ctx(prev: str, prev_mark: QuoteMark | None) -> bool:
    if prev == "" or prev.isspace() or prev in _OPEN_CONTEXT:
        return True
    return prev_mark is not None and prev_mark.role == OPEN


def _is_close_ctx(nxt: str) -> bool:
    return nxt == "" or nxt.isspace() or nxt in _CLOSE_CONTEXT or nxt in ALL_QUOTES


def analyze_quotes(text: str) -> QuoteAnalysis:
    qa = QuoteAnalysis(text)
    stacks: dict[str, list[int]] = {DOUBLE: [], SINGLE: []}
    by_pos: dict[int, QuoteMark] = {}
    for i, ch in enumerate(text):
        if ch not in ALL_QUOTES:
            continue
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        level = DOUBLE if ch in DOUBLE_CHARS else SINGLE
        prev_mark = by_pos.get(i - 1)
        o, c = _is_open_ctx(prev, prev_mark), _is_close_ctx(nxt)
        if ch in APOSTROPHE_CHARS:
            # Apostroph (geht's, Hans' Auto) – nur als Anführung, wenn es passt
            if prev.isalnum() and nxt.isalnum():
                continue
            if c and not o and not stacks[SINGLE]:
                continue
            if not o and not c:
                continue
        if ch == '"' and prev.isdigit() and not stacks[DOUBLE]:
            continue  # Zoll-Zeichen (27")
        if ch in ALWAYS_OPEN:
            role, certain = OPEN, True
        elif o and not c:
            role, certain = OPEN, True
        elif c and not o:
            role, certain = CLOSE, True
        else:
            certain = False
            if ch in DEFAULT_ROLE:
                role = DEFAULT_ROLE[ch]
            else:
                role = CLOSE if stacks[level] else OPEN
        m = QuoteMark(i, ch, level, role, certain)
        idx = len(qa.marks)
        qa.marks.append(m)
        by_pos[i] = m
        if role == OPEN:
            if level == DOUBLE and stacks[DOUBLE]:
                m.nested = True
            stacks[level].append(idx)
        elif stacks[level]:
            j = stacks[level].pop()
            m.pair, qa.marks[j].pair = j, idx
            m.nested = qa.marks[j].nested
    # Unbestätigte einfache Anführungen aus Apostroph-Zeichen verwerfen
    qa.marks = _drop_unpaired_apostrophes(qa.marks)
    return qa


def _drop_unpaired_apostrophes(marks: list[QuoteMark]) -> list[QuoteMark]:
    keep = [m for m in marks if not (m.char in APOSTROPHE_CHARS and m.pair is None)]
    if len(keep) == len(marks):
        return marks
    # Partner-Indizes neu zuordnen
    old_to_new = {id(m): i for i, m in enumerate(keep)}
    old = marks
    for m in keep:
        if m.pair is not None:
            m.pair = old_to_new[id(old[m.pair])]
    return keep


def dominant_style(analyses: list[QuoteAnalysis]) -> str:
    counts = {"german": 0, "guillemets": 0}
    for qa in analyses:
        for m in qa.marks:
            s = m.style()
            if s:
                counts[s] += 1
    return "guillemets" if counts["guillemets"] > counts["german"] else "german"
