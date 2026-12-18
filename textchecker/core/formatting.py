"""Wirksame Zeichenformatierung eines Runs (direkt → Zeichenvorlage → Absatzvorlage)."""
from __future__ import annotations

from docx.oxml.ns import qn
from docx.text.run import Run

from .document_model import ParagraphInfo


def _style_chain(style):
    depth = 0
    while style is not None and depth < 15:
        yield style
        style = style.base_style
        depth += 1


def _font_value(font, name: str):
    try:
        if name == "color":
            return font.color.rgb if font.color is not None and font.color.type is not None else None
        return getattr(font, name)
    except Exception:  # noqa: BLE001
        return None


def effective(run_el, info: ParagraphInfo, name: str):
    """name: 'hidden', 'bold', 'size', 'color' – liefert None, wenn nirgends gesetzt."""
    run = Run(run_el, info.paragraph)
    v = _font_value(run.font, name)
    if v is not None:
        return v
    chains = []
    try:
        if run_el.rPr is not None and run_el.rPr.find(qn("w:rStyle")) is not None:
            chains.append(run.style)
    except Exception:  # noqa: BLE001
        pass
    try:
        chains.append(info.paragraph.style)
    except Exception:  # noqa: BLE001
        pass
    for start in chains:
        for st in _style_chain(start):
            v = _font_value(st.font, name)
            if v is not None:
                return v
    return None


def has_background(run_el, info: ParagraphInfo) -> bool:
    """Hat der Text einen (nicht weißen) Hintergrund? Dann ist weiße Schrift legitim."""
    def colored(shd) -> bool:
        if shd is None:
            return False
        fill = (shd.get(qn("w:fill")) or "auto").upper()
        return fill not in ("AUTO", "FFFFFF")

    rpr = run_el.find(qn("w:rPr"))
    if rpr is not None:
        hl = rpr.find(qn("w:highlight"))
        if hl is not None and (hl.get(qn("w:val")) or "none") not in ("none", "white"):
            return True
        if colored(rpr.find(qn("w:shd"))):
            return True
    ppr = info.element.find(qn("w:pPr"))
    if ppr is not None and colored(ppr.find(qn("w:shd"))):
        return True
    parent = info.element.getparent()
    while parent is not None:
        if parent.tag == qn("w:tc"):
            tcpr = parent.find(qn("w:tcPr"))
            if tcpr is not None and colored(tcpr.find(qn("w:shd"))):
                return True
        parent = parent.getparent()
    return False


def run_ranges(info: ParagraphInfo) -> list[tuple[object, int, int]]:
    """(Run-Element, start, end) für alle Runs mit Text, in Dokumentreihenfolge."""
    out: list[tuple[object, int, int]] = []
    for seg in info.segments:
        if seg.end <= seg.start:
            continue
        r = seg.run
        if out and out[-1][0] is r and out[-1][2] == seg.start:
            out[-1] = (r, out[-1][1], seg.end)
        else:
            out.append((r, seg.start, seg.end))
    return out
