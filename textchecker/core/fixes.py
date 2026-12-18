"""Gemeinsame Bausteine für Aufgaben mit Korrekturvorschlägen bzw. Kommentaren.

Ein Fund kann eine Liste von :class:`Fix` in ``finding.data["fixes"]`` tragen. Jeder Fix ersetzt
[start, end) eines Absatzes durch ``new`` (start == end bedeutet Einfügen).
"""
from __future__ import annotations

from dataclasses import dataclass

from .document_model import DocumentModel
from .task_base import Change, Finding, TaskContext
from .textops import add_comment, comment_texts_in_paragraph, remove_range


@dataclass(frozen=True)
class Fix:
    para: int
    start: int
    end: int
    old: str
    new: str

    def describe(self) -> str:
        def v(s: str) -> str:
            return "⟨" + s.replace(" ", "␣").replace("\u00a0", "⍽") + "⟩"
        if self.start == self.end:
            return f"{v(self.new)} einfügen"
        if not self.new:
            return f"{v(self.old)} löschen"
        return f"{v(self.old)} → {v(self.new)}"


def conflicts(a: Fix, b: Fix) -> bool:
    if a.para != b.para:
        return False
    if a.start == a.end and b.start == b.end:
        return a.start == b.start
    if a.start == a.end:
        return b.start < a.start < b.end
    if b.start == b.end:
        return a.start < b.start < a.end
    return a.start < b.end and b.start < a.end


def preview(text: str, fixes: list[Fix], margin: int = 18) -> tuple[str, str]:
    """(vorher, nachher) – Ausschnitt um die Korrekturen."""
    lo = max(0, min(f.start for f in fixes) - margin)
    hi = min(len(text), max(f.end for f in fixes) + margin)
    after = text
    for f in sorted(fixes, key=lambda f: (f.start, f.end), reverse=True):
        after = after[:f.start] + f.new + after[f.end:]
    delta = sum(len(f.new) - (f.end - f.start) for f in fixes)
    pre = "…" if lo > 0 else ""
    post = "…" if hi < len(text) else ""
    return pre + text[lo:hi] + post, pre + after[lo:hi + delta] + post


def apply_fixes(ctx: TaskContext, findings: list[Finding], tracked: bool) -> list[Change]:
    """Wendet die Fixes der Funde an (Konflikte → übersprungen), von hinten nach vorne."""
    model: DocumentModel = ctx.model
    changes: list[Change] = []
    taken: list[tuple[Fix, Finding]] = []
    accepted: list[Finding] = []
    for f in findings:
        fixes: list[Fix] = f.data.get("fixes") or []
        clash = next((g for x in fixes for y, g in taken if conflicts(x, y)), None)
        if clash is not None:
            changes.append(Change(f, "übersprungen", f"überschneidet sich mit Fund #{clash.id}"))
            continue
        if any(model.paragraphs[x.para].text[x.start:x.end] != x.old for x in fixes):
            changes.append(Change(f, "fehler", "Text hat sich seit der Analyse geändert"))
            continue
        taken.extend((x, f) for x in fixes)
        accepted.append(f)
    failed: dict[int, str] = {}
    for x, f in sorted(taken, key=lambda t: (t[0].para, t[0].start, t[0].end), reverse=True):
        try:
            remove_range(model, model.paragraphs[x.para], x.start, x.end, x.new, tracked,
                         ctx.config.author)
        except Exception as exc:  # noqa: BLE001
            failed[f.id] = str(exc)
    how = "als Änderungsverfolgung" if tracked else "direkt"
    for f in accepted:
        if f.id in failed:
            changes.append(Change(f, "fehler", failed[f.id]))
        else:
            desc = "; ".join(x.describe() for x in f.data["fixes"])
            changes.append(Change(f, "angewendet", f"{desc} ({how})"))
    return changes


def add_comments(ctx: TaskContext, findings: list[Finding]) -> list[Change]:
    """Fügt je Fund den Kommentar ``finding.data['comment']`` ein (Text bleibt unverändert)."""
    model = ctx.model
    changes = []
    for f in findings:
        info = model.paragraphs[f.para]
        if info.text[f.start:f.end] != f.text:
            changes.append(Change(f, "fehler", "Text hat sich seit der Analyse geändert"))
            continue
        try:
            c = add_comment(model, info, f.start, f.end, f.data["comment"], ctx.config.author,
                            ctx.config.initials)
            changes.append(Change(f, "angewendet", f"Kommentar #{c.comment_id}") if c
                           else Change(f, "fehler", "Kein Text zum Verankern gefunden"))
        except Exception as exc:  # noqa: BLE001
            changes.append(Change(f, "fehler", str(exc)))
    return changes


def mark_already_commented(model: DocumentModel, findings: list[Finding]) -> None:
    """Funde, deren Kommentar (gleiche Regel + Fundstelle) schon existiert, abwählen."""
    cache: dict[int, list[str]] = {}
    for f in findings:
        if f.para is None or "comment" not in f.data:
            continue
        if f.para not in cache:
            cache[f.para] = comment_texts_in_paragraph(model, model.paragraphs[f.para])
        key = f.data.get("dup_key", "")
        if key and any(key in t for t in cache[f.para]):
            f.selected = False
            f.title += " (bereits kommentiert)"
