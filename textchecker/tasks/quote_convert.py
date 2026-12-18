"""Aufgabe: Anführungszeichen vereinheitlichen – deutsch „…“ (99-66) oder Guillemets »…«.

Gerade ("…"), englische (“…”), schweizerische («…») und gemischte Anführungszeichen werden je nach
Rolle (öffnend/schließend) und Ebene (doppelt/einfach) in den Zielstil umgewandelt.
Zeichen, deren Richtung nicht eindeutig ist, werden gemeldet, aber nicht vorausgewählt.
"""
from __future__ import annotations

import re

from textchecker.core.fixes import Fix, apply_fixes
from textchecker.core.quotes import (
    CLOSE, DOUBLE, OPEN, SINGLE, STYLE_LABEL, STYLES, analyze_quotes,
)
from textchecker.core.scope import Scope
from textchecker.core.task_base import Change, Finding, Option, Task, TaskContext

ROLE_LABEL = {(DOUBLE, OPEN): "öffnend", (DOUBLE, CLOSE): "schließend",
              (SINGLE, OPEN): "öffnend (halb)", (SINGLE, CLOSE): "schließend (halb)"}


class QuoteConvert(Task):
    id = "quote_convert"
    name = "Anführungszeichen umwandeln"
    description = ("Wandelt alle Anführungszeichen einheitlich in deutsche Anführungszeichen „…“ ‚…‘ "
                   "oder in Guillemets »…« ›…‹ um. Verschachtelte Zitate erhalten halbe Zeichen.")
    modifies_text = True
    apply_label = "Ausgewählte umwandeln"
    order = 40

    def options(self, ctx: TaskContext) -> list[Option]:
        return [
            Option("target", "Zielstil", "choice", "german",
                   [("german", "Deutsch „…“ ‚…‘  (99-66)"), ("guillemets", "Guillemets »…« ›…‹")]),
            Option("single", "Auch halbe (einfache) Anführungszeichen umwandeln", "bool", True),
            Option("nested", "Verschachtelte doppelte Anführung in halbe umwandeln", "bool", True),
            Option("apostrophe", "Gerade Apostrophe ' in typografische ’ umwandeln", "bool", False),
            Option("tracked", "Als Änderungsverfolgung", "bool",
                   bool(ctx.config.app.get("tracked_changes_default", False))),
        ]

    def action_label(self, f: Finding) -> str:
        return "; ".join(x.describe() for x in f.data["fixes"])

    def analyze(self, ctx: TaskContext, scope: Scope, opts: dict) -> list[Finding]:
        target = STYLES[opts.get("target", "german")]
        findings: list[Finding] = []
        for p in scope.paragraphs():
            text = ctx.model.paragraphs[p].text
            qa = analyze_quotes(text)
            for m in qa.marks:
                level = m.level
                if opts.get("nested", True) and level == DOUBLE and m.nested:
                    level = SINGLE
                if level == SINGLE and m.level == SINGLE and not opts.get("single", True):
                    continue
                want = target[(level, m.role)]
                if m.char == want or not scope.contains(p, m.pos, m.pos + 1):
                    continue
                paired = m.pair is not None
                certain = m.certain and paired
                how = ROLE_LABEL[(level, m.role)]
                notes = []
                if not paired:
                    notes.append("kein Gegenstück im Absatz gefunden")
                if not m.certain:
                    notes.append("Richtung aus dem Kontext nicht eindeutig")
                if level != m.level:
                    notes.append("verschachtelte Anführung → halbe Zeichen")
                msg = f"„{m.char}“ (U+{ord(m.char):04X}) wird als {how} erkannt → „{want}“."
                if notes:
                    msg += " Hinweis: " + "; ".join(notes) + "."
                findings.append(Finding(
                    task_id=self.id, para=p, start=m.pos, end=m.pos + 1, text=m.char,
                    title=f"{m.char} → {want}  ({how})", message=msg,
                    rule_id="QU-01" if certain else "QU-02", severity=2 if certain else 1,
                    action="replace", replacement=want, selected=certain,
                    data={"fixes": [Fix(p, m.pos, m.pos + 1, m.char, want)],
                          "target": opts.get("target", "german")}))
            if opts.get("apostrophe", False):
                for am in re.finditer(r"(?<=\w)'(?=\w)|(?<=s)'(?=\s)", text):
                    i = am.start()
                    if any(m.pos == i for m in qa.marks) or not scope.contains(p, i, i + 1):
                        continue
                    findings.append(Finding(
                        task_id=self.id, para=p, start=i, end=i + 1, text="'",
                        title="' → ’  (Apostroph)", message="Gerader Apostroph → typografischer Apostroph ’.",
                        rule_id="QU-03", severity=1, action="replace", replacement="’",
                        data={"fixes": [Fix(p, i, i + 1, "'", "’")]}))
        findings.sort(key=lambda f: (f.para, f.start))
        return findings

    def apply(self, ctx: TaskContext, findings: list[Finding], opts: dict) -> list[Change]:
        return apply_fixes(ctx, findings, bool(opts.get("tracked", False)))

    def summary(self, ctx, scope, findings) -> dict:
        per: dict[str, int] = {}
        for f in findings:
            per[f.title.split("  ")[0]] = per.get(f.title.split("  ")[0], 0) + 1
        target = next((f.data["target"] for f in findings if "target" in f.data), None)
        return {"zielstil": STYLE_LABEL.get(target, "–"), "umwandlungen": per}
