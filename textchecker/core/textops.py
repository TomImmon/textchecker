"""Gezielte Änderungen an Absätzen auf XML-Ebene.

* Text löschen/ersetzen – direkt oder als Word-Änderungsverfolgung (w:del / w:ins)
* Runs an Zeichengrenzen teilen (Formatierung bleibt erhalten)
* Word-Kommentare exakt an einer Textstelle verankern
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run

from .document_model import W_R, W_RPR, W_T, W_TAB, DocumentModel, ParagraphInfo

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _preserve(t) -> None:
    t.set(XML_SPACE, "preserve")


def _make_t(text: str):
    t = OxmlElement("w:t")
    t.text = text
    _preserve(t)
    return t


def _split_run_before(child) -> None:
    """Teilt den Run so, dass `child` das erste Inhaltselement eines eigenen Runs ist."""
    r = child.getparent()
    children = list(r)
    content = [c for c in children if c.tag != W_RPR]
    if not content or content[0] is child:
        return
    new_r = copy.deepcopy(r)
    for c in list(new_r):
        new_r.remove(c)
    rpr = r.find(W_RPR)
    if rpr is not None:
        new_r.append(copy.deepcopy(rpr))
    idx = children.index(child)
    for c in children[idx:]:
        new_r.append(c)  # verschiebt das Element
    r.addnext(new_r)


def ensure_boundary(model: DocumentModel, info: ParagraphInfo, offset: int) -> None:
    """Sorgt dafür, dass an Position `offset` eine Run-Grenze liegt."""
    target = None
    for seg in info.segments:
        if seg.start < offset < seg.end and seg.is_text:
            t = seg.elem
            txt = t.text or ""
            k = offset - seg.start
            t.text = txt[:k]
            _preserve(t)
            t2 = _make_t(txt[k:])
            t.addnext(t2)
            target = t2
            break
        if seg.start == offset and seg.end > seg.start:
            target = seg.elem
            break
    if target is not None:
        _split_run_before(target)
    model.rebuild_paragraph(info)


def isolate_runs(model: DocumentModel, info: ParagraphInfo, start: int, end: int) -> list:
    """Teilt Runs so, dass [start, end) genau aus ganzen Runs besteht; liefert diese Runs."""
    ensure_boundary(model, info, start)
    ensure_boundary(model, info, end)
    runs = []
    for seg in info.segments:
        if seg.start >= start and seg.end <= end and seg.end > seg.start:
            r = seg.run
            if not runs or runs[-1] is not r:
                runs.append(r)
    return runs


# --------------------------------------------------------------------- Löschen
def delete_text(model: DocumentModel, info: ParagraphInfo, start: int, end: int,
                replacement: str = "") -> None:
    """Löscht/ersetzt Text direkt (ohne Änderungsverfolgung)."""
    pending = replacement
    for seg in list(info.segments):
        s, e = max(start, seg.start), min(end, seg.end)
        if s >= e:
            continue
        el = seg.elem
        if seg.is_text:
            txt = el.text or ""
            a, b = s - seg.start, e - seg.start
            el.text = txt[:a] + pending + txt[b:]
            _preserve(el)
            pending = ""
        else:  # Tabulator
            if pending:
                el.addprevious(_make_t(pending))
                pending = ""
            el.getparent().remove(el)
    model.rebuild_paragraph(info)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _revision(tag: str, model: DocumentModel, author: str, date: str):
    el = OxmlElement(tag)
    el.set(qn("w:id"), str(model.next_revision_id()))
    el.set(qn("w:author"), author)
    el.set(qn("w:date"), date)
    return el


def tracked_delete(model: DocumentModel, info: ParagraphInfo, start: int, end: int,
                   replacement: str = "", author: str = "KI-Check") -> None:
    """Löscht/ersetzt Text als Word-Änderungsverfolgung (in Word annehm-/ablehnbar)."""
    runs = isolate_runs(model, info, start, end)
    if not runs:
        return
    date = _now_iso()
    # Runs mit gleichem Elternelement (z.B. Hyperlink) gemeinsam in ein w:del packen
    groups: list[list] = []
    for r in runs:
        if groups and groups[-1][-1].getparent() is r.getparent() and groups[-1][-1].getnext() is r:
            groups[-1].append(r)
        else:
            groups.append([r])
    last_del = None
    for group in groups:
        del_el = _revision("w:del", model, author, date)
        group[0].addprevious(del_el)
        for r in group:
            del_el.append(r)
            for t in list(r.iter(W_T)):
                t.tag = qn("w:delText")
            for it in list(r.iter(qn("w:instrText"))):
                it.tag = qn("w:delInstrText")
        last_del = del_el
    if replacement:
        ins = _revision("w:ins", model, author, date)
        new_r = OxmlElement("w:r")
        rpr = runs[0].find(W_RPR)
        if rpr is not None:
            new_r.append(copy.deepcopy(rpr))
        new_r.append(_make_t(replacement))
        ins.append(new_r)
        last_del.addnext(ins)
    model.rebuild_paragraph(info)


def _new_run_like(template_run, text: str):
    r = OxmlElement("w:r")
    if template_run is not None:
        rpr = template_run.find(W_RPR)
        if rpr is not None:
            r.append(copy.deepcopy(rpr))
    r.append(_make_t(text))
    return r


def _outside_revision(el):
    """Elemente nicht in bestehende w:ins/w:del schachteln."""
    while el.getparent() is not None and el.getparent().tag in (qn("w:ins"), qn("w:del")):
        el = el.getparent()
    return el


def insert_text(model: DocumentModel, info: ParagraphInfo, pos: int, text: str,
                tracked: bool = False, author: str = "KI-Check") -> None:
    """Fügt Text an Position `pos` ein (Formatierung des vorangehenden Zeichens)."""
    if not text:
        return
    if not tracked:
        for seg in info.segments:
            if seg.is_text and seg.start < pos <= seg.end:
                t = seg.elem
                k = pos - seg.start
                t.text = (t.text or "")[:k] + text + (t.text or "")[k:]
                _preserve(t)
                model.rebuild_paragraph(info)
                return
        for seg in info.segments:
            if seg.is_text and seg.start == pos:
                seg.elem.text = text + (seg.elem.text or "")
                _preserve(seg.elem)
                model.rebuild_paragraph(info)
                return
    ensure_boundary(model, info, pos)
    before = [s for s in info.segments if s.end == pos and s.end > s.start]
    after = [s for s in info.segments if s.start == pos and s.end > s.start]
    template = before[-1].run if before else (after[0].run if after else None)
    new_r = _new_run_like(template, text)
    node = new_r
    if tracked:
        node = _revision("w:ins", model, author, _now_iso())
        node.append(new_r)
    if before:
        _outside_revision(before[-1].run).addnext(node)
    elif after:
        _outside_revision(after[0].run).addprevious(node)
    else:
        info.element.append(node)
    model.rebuild_paragraph(info)


def remove_range(model: DocumentModel, info: ParagraphInfo, start: int, end: int,
                 replacement: str = "", tracked: bool = False, author: str = "KI-Check") -> None:
    """Löscht/ersetzt [start, end); bei start == end wird `replacement` eingefügt."""
    if start == end:
        insert_text(model, info, start, replacement, tracked, author)
        return
    if tracked:
        tracked_delete(model, info, start, end, replacement, author)
    else:
        delete_text(model, info, start, end, replacement)


# ------------------------------------------------------------------- Kommentare
def add_comment(model: DocumentModel, info: ParagraphInfo, start: int, end: int,
                text: str, author: str = "KI-Check", initials: str = "KI"):
    """Verankert einen Word-Kommentar genau auf [start, end) des Absatzes."""
    if end <= start:
        end = min(start + 1, len(info.text))
    runs = isolate_runs(model, info, start, end)
    if not runs:
        return None
    first = Run(runs[0], info.paragraph)
    last = Run(runs[-1], info.paragraph)
    lines = text.split("\n")
    comment = model.doc.add_comment([first, last], text=lines[0], author=author, initials=initials)
    for line in lines[1:]:
        comment.add_paragraph(line)
    model.rebuild_paragraph(info)
    return comment


def comment_texts_in_paragraph(model: DocumentModel, info: ParagraphInfo) -> list[str]:
    """Texte aller Kommentare, deren Bereich in diesem Absatz beginnt."""
    ids = {el.get(qn("w:id")) for el in info.element.iter(qn("w:commentRangeStart"))}
    if not ids:
        return []
    out = []
    try:
        for c in model.doc.comments:
            if str(c.comment_id) in ids:
                out.append(c.text)
    except Exception:  # noqa: BLE001
        pass
    return out


__all__ = [
    "W_R", "W_TAB", "add_comment", "comment_texts_in_paragraph", "delete_text",
    "ensure_boundary", "isolate_runs", "remove_range", "tracked_delete",
]
