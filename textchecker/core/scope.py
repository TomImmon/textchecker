"""Bearbeitungsbereich: ganzes Dokument, ein Kapitel oder eine Mausauswahl.

Alle drei Varianten werden auf eine Liste von (Absatz, Start, Ende)-Abschnitten
abgebildet, Aufgaben müssen die Art der Auswahl also nicht kennen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .document_model import Chapter, DocumentModel


@dataclass
class ScopeRange:
    para: int
    start: int
    end: int


@dataclass
class Scope:
    kind: str  # "document" | "chapter" | "selection"
    label: str
    ranges: list[ScopeRange] = field(default_factory=list)

    # ------------------------------------------------------------ Fabriken
    @classmethod
    def document(cls, model: DocumentModel) -> "Scope":
        return cls("document", "Ganzes Dokument",
                   [ScopeRange(p.index, 0, len(p.text)) for p in model.paragraphs])

    @classmethod
    def chapter(cls, model: DocumentModel, chapter: Chapter) -> "Scope":
        ranges = [ScopeRange(i, 0, len(model.paragraphs[i].text))
                  for i in range(chapter.para_index, chapter.end_index)]
        return cls("chapter", f"Kapitel „{chapter.title}“", ranges)

    @classmethod
    def selection(cls, model: DocumentModel, ranges: list[ScopeRange]) -> "Scope":
        ranges = [r for r in ranges if r.end > r.start]
        if ranges:
            a, b = ranges[0], ranges[-1]
            label = f"Auswahl (Abs. {a.para + 1}–{b.para + 1})"
        else:
            label = "Auswahl (leer)"
        return cls("selection", label, ranges)

    # ------------------------------------------------------------ Abfragen
    @property
    def is_empty(self) -> bool:
        return not any(r.end > r.start for r in self.ranges)

    def paragraphs(self) -> list[int]:
        return sorted({r.para for r in self.ranges})

    def ranges_for(self, para: int) -> list[ScopeRange]:
        return [r for r in self.ranges if r.para == para]

    def contains(self, para: int | None, start: int, end: int) -> bool:
        """Liegt [start, end) vollständig im Bereich?"""
        if para is None:
            return self.kind == "document"
        return any(r.para == para and r.start <= start and end <= r.end for r in self.ranges)

    def overlaps(self, para: int | None, start: int, end: int) -> bool:
        if para is None:
            return self.kind == "document"
        return any(r.para == para and start < r.end and r.start < end for r in self.ranges)

    def to_dict(self) -> dict:
        paras = self.paragraphs()
        return {
            "art": self.kind,
            "beschreibung": self.label,
            "absaetze": f"{paras[0] + 1}–{paras[-1] + 1}" if paras else "",
            "abschnitte": [{"absatz": r.para + 1, "start": r.start, "ende": r.end} for r in self.ranges]
            if self.kind == "selection" else None,
        }
