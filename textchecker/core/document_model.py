"""Abstraktionsschicht über einer .docx-Datei.

Jeder Absatz des Haupttextes (inkl. Absätze in Tabellen) bekommt eine fortlaufende
Nummer und einen Klartext. Für jeden Absatz wird festgehalten, welche Zeichenposition
zu welchem XML-Element (w:t / w:tab) gehört. Darüber können Aufgaben Textstellen
exakt adressieren, ohne sich um Runs, Hyperlinks usw. kümmern zu müssen.

Kopf-/Fußzeilen, Fuß-/Endnoten und Textfelder sind bewusst nicht enthalten.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

W_P = qn("w:p")
W_R = qn("w:r")
W_T = qn("w:t")
W_TAB = qn("w:tab")
W_TBL = qn("w:tbl")
W_TR = qn("w:tr")
W_TC = qn("w:tc")
W_SDT = qn("w:sdt")
W_SDT_CONTENT = qn("w:sdtContent")
W_RPR = qn("w:rPr")
W_ID = qn("w:id")

_HEADING_NAME = re.compile(r"^(heading|überschrift|ueberschrift)\s*(\d)$", re.IGNORECASE)


@dataclass
class Segment:
    """Ein Textstück eines Absatzes: [start, end) im Absatztext."""

    start: int
    end: int
    elem: object  # lxml-Element w:t oder w:tab

    @property
    def is_text(self) -> bool:
        return self.elem.tag == W_T

    @property
    def run(self):
        return self.elem.getparent()


@dataclass
class ParagraphInfo:
    index: int
    element: object
    paragraph: Paragraph
    in_table: bool
    text: str = ""
    segments: list[Segment] = field(default_factory=list)
    heading_level: int | None = None
    chapter_index: int | None = None  # Kapitel, zu dem der Absatz gehört


@dataclass
class Chapter:
    index: int
    level: int
    title: str
    para_index: int  # Absatz der Überschrift
    end_index: int  # exklusiv: erster Absatz nach dem Kapitel (inkl. Unterkapitel)
    parent: int | None = None

    @property
    def path_title(self) -> str:
        return self.title


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _nearest_paragraph(el):
    parent = el.getparent()
    while parent is not None and parent.tag != W_P:
        parent = parent.getparent()
    return parent


def build_segments(p_elem) -> tuple[str, list[Segment]]:
    parts: list[str] = []
    segs: list[Segment] = []
    pos = 0
    for el in p_elem.iter(W_T, W_TAB):
        parent = el.getparent()
        if parent is None or parent.tag != W_R:
            continue  # z.B. Tabstopp-Definitionen in w:pPr/w:tabs
        if _nearest_paragraph(el) is not p_elem:
            continue  # Textfelder o.ä. innerhalb des Absatzes
        s = (el.text or "") if el.tag == W_T else "\t"
        segs.append(Segment(pos, pos + len(s), el))
        parts.append(s)
        pos += len(s)
    return "".join(parts), segs


class DocumentModel:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.doc = Document(str(self.path))
        self.source_hash = sha256_file(self.path)
        self.paragraphs: list[ParagraphInfo] = []
        self.chapters: list[Chapter] = []
        self._next_id: int | None = None
        self.refresh()

    # ------------------------------------------------------------------ Aufbau
    def _walk(self, container, in_table: bool):
        for child in container.iterchildren():
            tag = child.tag
            if tag == W_P:
                yield child, in_table
            elif tag == W_TBL:
                for tr in child.iterchildren(W_TR):
                    for tc in tr.iterchildren(W_TC):
                        yield from self._walk(tc, True)
            elif tag == W_SDT:
                content = child.find(W_SDT_CONTENT)
                if content is not None:
                    yield from self._walk(content, in_table)

    def refresh(self) -> None:
        """Absatzliste, Texte und Kapitel neu aufbauen (nach Änderungen aufrufen)."""
        body_el = self.doc.element.body
        body = self.doc._body  # noqa: SLF001 – Elternobjekt für Paragraph()
        self.paragraphs = []
        for i, (p_el, in_table) in enumerate(self._walk(body_el, False)):
            info = ParagraphInfo(i, p_el, Paragraph(p_el, body), in_table)
            info.text, info.segments = build_segments(p_el)
            info.heading_level = None if in_table else self._heading_level(info.paragraph)
            self.paragraphs.append(info)
        self._build_chapters()

    def rebuild_paragraph(self, info: ParagraphInfo) -> None:
        info.text, info.segments = build_segments(info.element)

    def _heading_level(self, paragraph: Paragraph) -> int | None:
        # 1) Gliederungsebene direkt am Absatz
        ppr = paragraph._p.pPr  # noqa: SLF001
        if ppr is not None:
            ol = ppr.find(qn("w:outlineLvl"))
            if ol is not None:
                try:
                    lvl = int(ol.get(qn("w:val")))
                    return lvl + 1 if lvl < 9 else None
                except (TypeError, ValueError):
                    pass
        # 2) Formatvorlage (inkl. Basisvorlagen)
        try:
            style = paragraph.style
        except Exception:  # noqa: BLE001
            style = None
        depth = 0
        while style is not None and depth < 10:
            m = _HEADING_NAME.match((style.name or "").strip())
            if m:
                return int(m.group(2))
            sppr = style.element.pPr
            if sppr is not None:
                ol = sppr.find(qn("w:outlineLvl"))
                if ol is not None:
                    try:
                        lvl = int(ol.get(qn("w:val")))
                        return lvl + 1 if lvl < 9 else None
                    except (TypeError, ValueError):
                        pass
            style = style.base_style
            depth += 1
        return None

    def _build_chapters(self) -> None:
        self.chapters = []
        stack: list[Chapter] = []
        n = len(self.paragraphs)
        for p in self.paragraphs:
            if p.heading_level is None or not p.text.strip():
                continue
            ch = Chapter(len(self.chapters), p.heading_level, p.text.strip(), p.index, n)
            while stack and stack[-1].level >= ch.level:
                stack.pop().end_index = p.index
            ch.parent = stack[-1].index if stack else None
            stack.append(ch)
            self.chapters.append(ch)
        # Zuordnung Absatz -> innerstes Kapitel
        current: list[Chapter] = []
        chapter_at = {c.para_index: c for c in self.chapters}
        for p in self.paragraphs:
            while current and p.index >= current[-1].end_index:
                current.pop()
            if p.index in chapter_at:
                current.append(chapter_at[p.index])
            p.chapter_index = current[-1].index if current else None

    # --------------------------------------------------------------- Abfragen
    def location(self, para_index: int | None) -> str:
        if para_index is None:
            return "Dokumenteigenschaften"
        p = self.paragraphs[para_index]
        parts = []
        ci = p.chapter_index
        while ci is not None:
            parts.append(self.chapters[ci].title)
            ci = self.chapters[ci].parent
        chap = " › ".join(reversed(parts)) if parts else "(vor erster Überschrift)"
        where = f"Abs. {para_index + 1}" + (" (Tabelle)" if p.in_table else "")
        return f"{chap} · {where}"

    def chapter_title(self, para_index: int | None) -> str:
        if para_index is None:
            return ""
        ci = self.paragraphs[para_index].chapter_index
        return self.chapters[ci].title if ci is not None else "(vor erster Überschrift)"

    def word_count(self, para_indices) -> int:
        return sum(len(self.paragraphs[i].text.split()) for i in para_indices)

    def next_revision_id(self) -> int:
        """Freie w:id für Änderungsverfolgung."""
        if self._next_id is None:
            mx = 0
            for el in self.doc.element.body.iter():
                v = el.get(W_ID)
                if v is not None and v.lstrip("-").isdigit():
                    mx = max(mx, int(v))
            self._next_id = mx + 1000
        self._next_id += 1
        return self._next_id

    # ---------------------------------------------------------------- Speichern
    def save(self, path: str | Path) -> str:
        path = Path(path)
        self.doc.save(str(path))
        return sha256_file(path)
