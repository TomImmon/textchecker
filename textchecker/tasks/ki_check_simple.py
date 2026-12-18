"""Aufgabe a) KI-Check simpel: unsichtbare Zeichen, unsichtbar formatierter Text, Metadaten.

Funde werden erst nach Bestätigung entfernt – wahlweise direkt oder als Word-Änderungsverfolgung.
"""
from __future__ import annotations

import re

from docx.shared import Pt, RGBColor

from textchecker.core.config import decode_escapes, format_codepoint, parse_codepoint
from textchecker.core.formatting import effective, has_background, run_ranges
from textchecker.core.scope import Scope
from textchecker.core.task_base import Change, Finding, Option, Task, TaskContext
from textchecker.core.textops import remove_range

CONFIG = "invisible_chars.yaml"


class _Group:
    def __init__(self, idx: int, d: dict):
        self.idx = idx
        self.name = str(d.get("name", f"Gruppe {idx + 1}"))
        self.codepoints = {parse_codepoint(c) for c in d.get("codepoints", []) or []}
        self.ranges = [(parse_codepoint(a), parse_codepoint(b)) for a, b in (d.get("ranges") or [])]
        self.action = str(d.get("action", "remove"))
        self.replacement = decode_escapes(d.get("replacement", "") or "")
        self.note = str(d.get("note", "") or "")
        self.enabled = bool(d.get("enabled", True))


class _Matcher:
    def __init__(self, groups: list[_Group]):
        self.groups = [g for g in groups if g.enabled]
        self.single: dict[int, _Group] = {}
        for g in self.groups:
            for cp in g.codepoints:
                self.single.setdefault(cp, g)
        self.ranged = [(a, b, g) for g in self.groups for a, b in g.ranges]

    def __call__(self, ch: str) -> _Group | None:
        cp = ord(ch)
        g = self.single.get(cp)
        if g is not None:
            return g
        for a, b, g in self.ranged:
            if a <= cp <= b:
                return g
        return None


def _decode_tags(s: str) -> str:
    """Unicode-Tag-Zeichen (U+E0020–U+E007E) kodieren ASCII – versteckte Botschaft sichtbar machen."""
    return "".join(chr(ord(c) - 0xE0000) for c in s if 0xE0020 <= ord(c) <= 0xE007E)


class KiCheckSimple(Task):
    id = "ki_check_simple"
    name = "KI-Check simpel (unsichtbare Zeichen)"
    description = ("Sucht unsichtbare Unicode-Zeichen, unsichtbar formatierten Text und verdächtige "
                   "Dokumenteigenschaften. Funde werden nach Bestätigung entfernt.")
    modifies_text = True
    config_files = [CONFIG]
    apply_label = "Ausgewählte entfernen"
    order = 10

    def options(self, ctx: TaskContext) -> list[Option]:
        cfg = ctx.config.get(CONFIG)
        return [
            Option("tracked", "Als Änderungsverfolgung entfernen (in Word annehm-/ablehnbar)", "bool",
                   bool(ctx.config.app.get("tracked_changes_default", False))),
            Option("check_hidden", "Unsichtbar formatierten Text prüfen (ausgeblendet, weiß, winzig)",
                   "bool", bool((cfg.get("hidden_formatting") or {}).get("enabled", True))),
            Option("check_metadata", "Dokumenteigenschaften prüfen (nur bei ganzem Dokument)", "bool",
                   bool((cfg.get("metadata") or {}).get("enabled", True))),
        ]

    # ------------------------------------------------------------------ Analyse
    def analyze(self, ctx: TaskContext, scope: Scope, opts: dict) -> list[Finding]:
        cfg = ctx.config.get(CONFIG)
        groups = [_Group(i, g) for i, g in enumerate(cfg.get("groups") or [])]
        match = _Matcher(groups)
        findings: list[Finding] = []
        model = ctx.model

        for para in scope.paragraphs():
            text = model.paragraphs[para].text
            for r in scope.ranges_for(para):
                i = r.start
                while i < r.end:
                    g = match(text[i])
                    if g is None:
                        i += 1
                        continue
                    j = i + 1
                    while j < r.end and match(text[j]) is g:
                        j += 1
                    findings.append(self._char_finding(para, i, j, text[i:j], g))
                    i = j

        if opts.get("check_hidden", True):
            findings.extend(self._hidden_findings(ctx, scope, cfg.get("hidden_formatting") or {}))
        if opts.get("check_metadata", True) and scope.kind == "document":
            findings.extend(self._metadata_findings(ctx, cfg.get("metadata") or {}))

        findings.sort(key=lambda f: (-1 if f.para is None else f.para, f.start))
        return findings

    def _char_finding(self, para: int, s: int, e: int, chunk: str, g: _Group) -> Finding:
        cps = sorted({ord(c) for c in chunk})
        cp_txt = ", ".join(format_codepoint(c) for c in cps[:8]) + (" …" if len(cps) > 8 else "")
        msg = f"{g.note} Zeichen: {cp_txt}.".strip()
        hidden = _decode_tags(chunk)
        if hidden:
            msg += f" Versteckter Text (dekodiert): „{hidden}“"
        if g.action == "report_only":
            action = "replace" if g.replacement else "remove"
            selected = False
        else:
            action = g.action if g.action in ("remove", "replace") else "remove"
            selected = True
        return Finding(
            task_id=self.id, para=para, start=s, end=e, text=chunk,
            title=f"{g.name} ({e - s}×)" if e - s > 1 else g.name,
            message=msg, rule_id=f"INV-{g.idx + 1:02d}", severity=3 if selected else 1,
            action=action, replacement=g.replacement if action == "replace" else "",
            selected=selected, data={"group": g.name, "config_action": g.action, "decoded": hidden},
        )

    def _hidden_findings(self, ctx: TaskContext, scope: Scope, hcfg: dict) -> list[Finding]:
        out: list[Finding] = []
        check_vanish = hcfg.get("check_vanish", True)
        check_white = hcfg.get("check_white_font", True)
        max_pt = float(hcfg.get("max_font_size_pt", 2) or 0)
        selected = str(hcfg.get("action", "report_only")) == "remove"
        white = RGBColor(0xFF, 0xFF, 0xFF)

        for para in scope.paragraphs():
            info = ctx.model.paragraphs[para]
            current = None  # [reason, start, end]
            spans = []
            for run_el, s, e in run_ranges(info):
                reasons = []
                if check_vanish and effective(run_el, info, "hidden"):
                    reasons.append("ausgeblendet")
                if check_white and effective(run_el, info, "color") == white \
                        and not has_background(run_el, info):
                    reasons.append("weiße Schrift")
                if max_pt > 0:
                    size = effective(run_el, info, "size")
                    if size is not None and size <= Pt(max_pt):
                        reasons.append(f"Schriftgröße {size.pt:g} pt")
                reason = ", ".join(reasons)
                if reason and current and current[0] == reason and current[2] == s:
                    current[2] = e
                elif reason:
                    current = [reason, s, e]
                    spans.append(current)
                else:
                    current = None
            for reason, s, e in spans:
                for r in scope.ranges_for(para):
                    cs, ce = max(s, r.start), min(e, r.end)
                    if ce > cs and info.text[cs:ce].strip():
                        out.append(Finding(
                            task_id=self.id, para=para, start=cs, end=ce, text=info.text[cs:ce],
                            title=f"Unsichtbar formatierter Text ({reason})",
                            message=("Text ist durch Formatierung für Leser nicht sichtbar, wird aber "
                                     "von Programmen (und KI-Detektoren) gelesen – z.B. versteckte "
                                     "Anweisungen ('Prompt Injection') oder Wasserzeichen."),
                            rule_id="HID-01", severity=3 if selected else 2, action="remove",
                            selected=selected, data={"reason": reason}))
        return out

    def _metadata_findings(self, ctx: TaskContext, mcfg: dict) -> list[Finding]:
        out: list[Finding] = []
        props = ctx.model.doc.core_properties
        pats = [re.compile(p, re.IGNORECASE) for p in mcfg.get("patterns") or []]
        selected = str(mcfg.get("action", "report_only")) == "clear"
        for field in mcfg.get("fields") or []:
            try:
                value = getattr(props, field)
            except AttributeError:
                continue
            if not isinstance(value, str) or not value:
                continue
            hits = sorted({m.group(0) for p in pats for m in p.finditer(value)})
            if hits:
                out.append(Finding(
                    task_id=self.id, para=None, start=0, end=0, text=value,
                    title=f"Eigenschaft „{field}“ = „{value[:60]}“",
                    message=f"Enthält Hinweis auf KI/Skript-Erzeugung: {', '.join(hits)}. "
                            "Beim Anwenden wird das Feld geleert.",
                    rule_id="META-01", severity=2, action="clear_meta", selected=selected,
                    data={"field": field}))
        return out

    # --------------------------------------------------------------- Anwenden
    def apply(self, ctx: TaskContext, findings: list[Finding], opts: dict) -> list[Change]:
        model = ctx.model
        tracked = bool(opts.get("tracked", False))
        changes: list[Change] = []

        # Überlappungen auflösen: der jeweils umfassendere Fund gewinnt
        text_f = sorted((f for f in findings if f.para is not None),
                        key=lambda f: (f.para, f.start, -(f.end - f.start)))
        kept: list[Finding] = []
        for f in text_f:
            if kept and kept[-1].para == f.para and f.start < kept[-1].end:
                changes.append(Change(f, "übersprungen",
                                      f"liegt in Fund #{kept[-1].id}, der bereits entfernt wird"))
            else:
                kept.append(f)

        for f in reversed(kept):  # von hinten nach vorne -> Positionen bleiben gültig
            info = model.paragraphs[f.para]
            if info.text[f.start:f.end] != f.text:
                changes.append(Change(f, "fehler", "Text hat sich seit der Analyse geändert"))
                continue
            try:
                repl = f.replacement if f.action == "replace" else ""
                remove_range(model, info, f.start, f.end, repl, tracked, ctx.config.author)
                how = "als Änderungsverfolgung" if tracked else "direkt"
                changes.append(Change(f, "angewendet",
                                      f"{'ersetzt' if repl else 'entfernt'} ({how})"))
            except Exception as exc:  # noqa: BLE001
                changes.append(Change(f, "fehler", str(exc)))

        for f in findings:
            if f.para is None and f.action == "clear_meta":
                try:
                    setattr(model.doc.core_properties, f.data["field"], "")
                    changes.append(Change(f, "angewendet", "Feld geleert"))
                except Exception as exc:  # noqa: BLE001
                    changes.append(Change(f, "fehler", str(exc)))
        return changes

    def summary(self, ctx, scope, findings) -> dict:
        per_group: dict[str, int] = {}
        for f in findings:
            key = f.data.get("group") or f.title
            per_group[key] = per_group.get(key, 0) + max(1, f.end - f.start)
        decoded = [f.data["decoded"] for f in findings if f.data.get("decoded")]
        out = {"zeichen_je_gruppe": per_group}
        if decoded:
            out["versteckte_botschaften"] = decoded
        return out
