"""Schreibgeschützte Dokumentansicht mit Mausauswahl und Fund-Markierungen.

Jeder Absatz des Modells ist genau ein Textblock. Unsichtbare Zeichen werden durch ein
sichtbares Ersatzsymbol (gleiche Zeichenanzahl) dargestellt, damit Positionen eindeutig
zwischen Anzeige und Modell umgerechnet werden können (Qt zählt in UTF-16-Einheiten).
"""
from __future__ import annotations

import unicodedata

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QTextEdit

from textchecker.core.document_model import DocumentModel, ParagraphInfo
from textchecker.core.formatting import effective, run_ranges
from textchecker.core.scope import ScopeRange
from textchecker.core.task_base import Finding

INVISIBLE_SYMBOL = "¤"
SPACE_SYMBOL = "·"
SEVERITY_COLOR = {1: QColor("#fff3b0"), 2: QColor("#ffd59e"), 3: QColor("#ffb3b3")}
CURRENT_COLOR = QColor("#7fb2ff")


def _classify(ch: str) -> str | None:
    """'inv' = unsichtbar, 'space' = Sonder-Leerzeichen, None = normal."""
    if ch == "\t":
        return None
    cp = ord(ch)
    cat = unicodedata.category(ch)
    if cat in ("Cf", "Cc", "Zl", "Zp", "Co", "Cs", "Cn") or 0xFE00 <= cp <= 0xFE0F \
            or 0xE0100 <= cp <= 0xE01EF or cp in (0x180E, 0x115F, 0x1160, 0x3164, 0xFFA0):
        return "inv"
    if cat == "Zs" and ch != " ":
        return "space"
    if cp == 0x00AD:
        return "inv"
    return None


def cp_to_utf16(s: str, cp: int) -> int:
    return len(s[:cp].encode("utf-16-le")) // 2


def utf16_to_cp(s: str, u: int) -> int:
    count = 0
    for i, ch in enumerate(s):
        if count >= u:
            return i
        count += 2 if ord(ch) > 0xFFFF else 1
    return len(s)


def _char_styles(info: ParagraphInfo) -> list[tuple[bool, bool, bool]]:
    """(fett, kursiv, unsichtbar formatiert) je Zeichen des Absatzes."""
    styles = [(False, False, False)] * len(info.text)
    white = (0xFF, 0xFF, 0xFF)
    for run_el, s, e in run_ranges(info):
        try:
            color = effective(run_el, info, "color")
            size = effective(run_el, info, "size")
            hidden = bool(effective(run_el, info, "hidden")) or (color is not None and tuple(color) == white) \
                or (size is not None and size.pt <= 2)
            st = (bool(effective(run_el, info, "bold")), bool(effective(run_el, info, "italic")), hidden)
        except Exception:  # noqa: BLE001
            continue
        for i in range(s, min(e, len(styles))):
            styles[i] = st
    return styles


class DocumentView(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.model: DocumentModel | None = None
        self._display: list[str] = []
        self._findings: list[Finding] = []
        self._current: int | None = None
        self.setPlaceholderText("Word-Dokument öffnen (Datei → Öffnen oder per Drag & Drop) …")

    # ---------------------------------------------------------------- Rendern
    def set_model(self, model: DocumentModel | None) -> None:
        self.model = model
        self.render()

    def render(self) -> None:
        bar = self.verticalScrollBar().value()
        doc = QTextDocument(self)
        base_font = QFont("Calibri", 11)
        doc.setDefaultFont(base_font)
        self._display = []
        if self.model is None:
            self.setDocument(doc)
            return
        cursor = QTextCursor(doc)
        normal = QTextCharFormat()
        inv_fmt = QTextCharFormat()
        inv_fmt.setForeground(QColor("#c00000"))
        inv_fmt.setFontWeight(QFont.Bold)
        space_fmt = QTextCharFormat()
        space_fmt.setForeground(QColor("#0060c0"))
        for i, p in enumerate(self.model.paragraphs):
            bf = QTextBlockFormat()
            cf = QTextCharFormat(normal)
            if p.heading_level:
                cf.setFontWeight(QFont.Bold)
                cf.setFontPointSize(max(11, 18 - 2 * p.heading_level))
                bf.setTopMargin(10)
                bf.setBottomMargin(4)
            else:
                bf.setBottomMargin(6)
            if p.in_table:
                bf.setLeftMargin(24)
                bf.setBackground(QColor("#eef3f8"))
            if i == 0:
                cursor.setBlockFormat(bf)
            else:
                cursor.insertBlock(bf, cf)
            disp = []
            chunk, chunk_key = [], None
            styles = _char_styles(p)

            def flush():
                if chunk:
                    kind, (bold, italic, hidden) = chunk_key
                    fmt = QTextCharFormat(cf)
                    if bold:
                        fmt.setFontWeight(QFont.Bold)
                    if italic or hidden:
                        fmt.setFontItalic(True)
                    if hidden:
                        fmt.setForeground(QColor("#9a9a9a"))
                        fmt.setFontStrikeOut(True)
                    if kind == "inv":
                        fmt.merge(inv_fmt)
                    elif kind == "space":
                        fmt.merge(space_fmt)
                    cursor.insertText("".join(chunk), fmt)

            for idx, ch in enumerate(p.text):
                kind = _classify(ch)
                shown = INVISIBLE_SYMBOL if kind == "inv" else SPACE_SYMBOL if kind == "space" else ch
                key = (kind, styles[idx])
                if key != chunk_key:
                    flush()
                    chunk, chunk_key = [], key
                chunk.append(shown)
                disp.append(shown)
            flush()
            self._display.append("".join(disp))
        self.setDocument(doc)
        self._apply_highlights()
        self.verticalScrollBar().setValue(bar)

    # ------------------------------------------------------------ Positionen
    def _pos(self, para: int, cp: int) -> int:
        block = self.document().findBlockByNumber(para)
        return block.position() + cp_to_utf16(self._display[para], cp)

    def selection_ranges(self) -> list[ScopeRange]:
        c = self.textCursor()
        if not c.hasSelection() or self.model is None:
            return []
        doc = self.document()
        s, e = c.selectionStart(), c.selectionEnd()
        b1, b2 = doc.findBlock(s), doc.findBlock(e)
        out = []
        for n in range(b1.blockNumber(), b2.blockNumber() + 1):
            block = doc.findBlockByNumber(n)
            disp = self._display[n]
            us = s - block.position() if n == b1.blockNumber() else 0
            ue = e - block.position() if n == b2.blockNumber() else block.length()
            cs, ce = utf16_to_cp(disp, max(0, us)), utf16_to_cp(disp, max(0, ue))
            if ce > cs:
                out.append(ScopeRange(n, cs, ce))
        return out

    # -------------------------------------------------------------- Markieren
    def set_findings(self, findings: list[Finding]) -> None:
        self._findings = [f for f in findings if f.para is not None]
        self._current = None
        self._apply_highlights()

    def _apply_highlights(self) -> None:
        if self.model is None or not self._display:
            self.setExtraSelections([])
            return
        sels = []
        for f in self._findings:
            if f.para >= len(self._display):
                continue
            sel = QTextEdit.ExtraSelection()
            cur = QTextCursor(self.document())
            cur.setPosition(self._pos(f.para, f.start))
            cur.setPosition(self._pos(f.para, max(f.end, f.start + 1)), QTextCursor.KeepAnchor)
            sel.cursor = cur
            fmt = QTextCharFormat()
            fmt.setBackground(CURRENT_COLOR if f.id == self._current
                              else SEVERITY_COLOR.get(f.severity, SEVERITY_COLOR[2]))
            if not f.selected and f.id != self._current:
                fmt.setBackground(QColor("#e6e6e6"))
            sel.format = fmt
            sels.append(sel)
        self.setExtraSelections(sels)

    def show_finding(self, f: Finding) -> None:
        if f.para is None or self.model is None:
            return
        self._current = f.id
        self._apply_highlights()
        cur = QTextCursor(self.document())
        cur.setPosition(self._pos(f.para, f.start))
        self.setTextCursor(cur)
        self.ensureCursorVisible()

    def scroll_to_paragraph(self, para: int) -> None:
        if self.model is None:
            return
        block = self.document().findBlockByNumber(para)
        cur = QTextCursor(block)
        self.setTextCursor(cur)
        # Überschrift nach oben scrollen
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
        self.ensureCursorVisible()
