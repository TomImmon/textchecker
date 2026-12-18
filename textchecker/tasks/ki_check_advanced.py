"""Aufgabe b) KI-Check erweitert: sprachliche/typografische Hinweise auf KI-Erzeugung.

Es wird NICHTS korrigiert – jeder Fund wird als Word-Kommentar an der Textstelle markiert.
Die Regeln stehen in config/rules_de.yaml.
"""
from __future__ import annotations

import re
import statistics

from textchecker.core.formatting import effective, run_ranges
from textchecker.core.scope import Scope
from textchecker.core.task_base import SEVERITY_LABEL, Change, Finding, Option, Task, TaskContext
from textchecker.core.textops import add_comment, comment_texts_in_paragraph

CONFIG = "rules_de.yaml"

_ABBR = re.compile(
    r"\b(z|b|d|h|u|a|v|o|s|bzw|ca|vgl|usw|etc|ggf|evtl|inkl|zzgl|bspw|sog|Nr|Dr|Prof|Abs|Art|Hr|Fr|"
    r"St|Mio|Mrd|Jh|Kap|Abb|Tab|Bd|Hrsg|ff|f)\.", re.IGNORECASE)
_ORDINAL = re.compile(r"(\d)\.")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    masked = _ABBR.sub(lambda m: m.group(0)[:-1] + "\u2024", text)
    masked = _ORDINAL.sub(lambda m: m.group(1) + "\u2024", masked)
    return [s for s in _SENT_SPLIT.split(masked) if s.strip()]


class _Rule:
    def __init__(self, d: dict):
        self.id = str(d.get("id", "?"))
        self.type = str(d.get("type", "pattern"))
        self.enabled = bool(d.get("enabled", True))
        self.category = str(d.get("category", ""))
        self.weight = int(d.get("weight", 1))
        self.message = str(d.get("message", ""))
        self.min_count = int(d.get("min_count", 1))
        self.count_in = str(d.get("count_in", "paragraph"))
        self.raw = d
        flags = re.MULTILINE | (re.IGNORECASE if d.get("ignore_case", True) else 0)
        self.regexes = []
        for p in d.get("patterns") or []:
            try:
                self.regexes.append(re.compile(p, flags))
            except re.error as exc:
                raise ValueError(f"Regel {self.id}: ungültiges Muster {p!r}: {exc}") from exc


class KiCheckAdvanced(Task):
    id = "ki_check_advanced"
    name = "KI-Check erweitert (Sprachmuster → Kommentare)"
    description = ("Sucht typische Formulierungen, Satzbauten, Typografie und Formatierung von "
                   "KI-Texten und markiert sie als Word-Kommentare. Keine automatische Korrektur.")
    modifies_text = False
    config_files = [CONFIG]
    apply_label = "Kommentare einfügen"
    order = 20

    def options(self, ctx: TaskContext) -> list[Option]:
        return [
            Option("min_weight", "Mindest-Gewicht", "choice", 2,
                   [(1, "alle (auch schwache Indizien)"), (2, "mittel und hoch"),
                    (3, "nur starke Indizien")]),
            Option("skip_duplicates", "Bereits kommentierte Stellen nicht vorauswählen", "bool", True),
        ]

    def validate_config(self, name: str, data: dict) -> None:
        if name != CONFIG:
            return
        rules = data.get("rules")
        if not isinstance(rules, list):
            raise ValueError("'rules' muss eine Liste sein.")
        ids = set()
        for d in rules:
            r = _Rule(d)  # prüft die regulären Ausdrücke
            if r.id in ids:
                raise ValueError(f"Regel-ID {r.id} ist doppelt vergeben.")
            ids.add(r.id)
            if r.type not in ("pattern", "sentence_uniformity", "bold_lead_in"):
                raise ValueError(f"Regel {r.id}: unbekannter Typ {r.type!r}.")
            if r.type == "pattern" and not r.regexes:
                raise ValueError(f"Regel {r.id}: keine 'patterns' angegeben.")

    # ------------------------------------------------------------------ Analyse
    def analyze(self, ctx: TaskContext, scope: Scope, opts: dict) -> list[Finding]:
        cfg = ctx.config.get(CONFIG)
        prefix = str((cfg.get("settings") or {}).get("comment_prefix", "[KI-Check]"))
        min_weight = int(opts.get("min_weight", 2))
        rules = [_Rule(d) for d in cfg.get("rules") or []]
        rules = [r for r in rules if r.enabled and r.weight >= min_weight]
        model = ctx.model
        paras = [p for p in scope.paragraphs() if model.paragraphs[p].text.strip()]

        findings: list[Finding] = []
        for rule in rules:
            if rule.type == "pattern":
                findings.extend(self._pattern(ctx, scope, paras, rule))
            elif rule.type == "sentence_uniformity":
                findings.extend(self._uniformity(ctx, scope, paras, rule))
            elif rule.type == "bold_lead_in":
                findings.extend(self._bold_lead_in(ctx, scope, paras, rule))

        # Kommentartext + Duplikat-Erkennung
        existing: dict[int, list[str]] = {}
        for f in findings:
            quote = f.text if len(f.text) <= 80 else f.text[:77] + "…"
            f.data["comment"] = (f"{prefix} {f.data['category']} (Gewicht: "
                                 f"{SEVERITY_LABEL.get(f.severity)}) – {f.message}\n"
                                 f"Fundstelle: „{quote}“\nRegel: {f.rule_id}")
            if opts.get("skip_duplicates", True):
                if f.para not in existing:
                    existing[f.para] = comment_texts_in_paragraph(model, model.paragraphs[f.para])
                marker = f"Regel: {f.rule_id}"
                if any(marker in t and f"„{quote}“" in t for t in existing[f.para]):
                    f.selected = False
                    f.title += " (bereits kommentiert)"
        findings.sort(key=lambda f: (f.para, f.start, -f.severity))
        return findings

    def _finding(self, rule: _Rule, para: int, s: int, e: int, text: str, extra: str = "") -> Finding:
        snippet = text if len(text) <= 50 else text[:47] + "…"
        return Finding(
            task_id=self.id, para=para, start=s, end=e, text=text,
            title=f"{rule.category}: „{snippet}“", message=rule.message + extra,
            rule_id=rule.id, severity=rule.weight, action="comment",
            data={"category": rule.category})

    def _pattern(self, ctx, scope: Scope, paras: list[int], rule: _Rule) -> list[Finding]:
        hits: list[tuple[int, int, int, str]] = []
        for p in paras:
            text = ctx.model.paragraphs[p].text
            seen = set()
            for rx in rule.regexes:
                for m in rx.finditer(text):
                    s, e = m.span()
                    # Leerraum am Rand nicht mit markieren
                    while e > s and text[e - 1].isspace():
                        e -= 1
                    while s < e and text[s].isspace():
                        s += 1
                    if e <= s or (s, e) in seen or not scope.contains(p, s, e):
                        continue
                    seen.add((s, e))
            # Treffer, die in einem längeren Treffer derselben Regel liegen, verwerfen
            spans = sorted(seen, key=lambda x: (x[0], -(x[1] - x[0])))
            kept: list[tuple[int, int]] = []
            for s, e in spans:
                if not any(ks <= s and e <= ke for ks, ke in kept):
                    kept.append((s, e))
            hits.extend((p, s, e, text[s:e]) for s, e in sorted(kept))
        if rule.min_count > 1:
            if rule.count_in == "scope":
                if len(hits) < rule.min_count:
                    return []
            else:
                per_para: dict[int, int] = {}
                for h in hits:
                    per_para[h[0]] = per_para.get(h[0], 0) + 1
                hits = [h for h in hits if per_para[h[0]] >= rule.min_count]
        extra = f" ({len(hits)}× im Bereich)" if rule.min_count > 1 and rule.count_in == "scope" else ""
        return [self._finding(rule, p, s, e, t, extra) for p, s, e, t in hits]

    def _uniformity(self, ctx, scope: Scope, paras: list[int], rule: _Rule) -> list[Finding]:
        out = []
        min_n = int(rule.raw.get("min_sentences", 5))
        max_cv = float(rule.raw.get("max_cv", 0.22))
        for p in paras:
            info = ctx.model.paragraphs[p]
            if info.heading_level is not None:
                continue
            lengths = [len(s.split()) for s in split_sentences(info.text)]
            lengths = [n for n in lengths if n >= 2]
            if len(lengths) < min_n:
                continue
            mean = statistics.mean(lengths)
            cv = statistics.pstdev(lengths) / mean if mean else 1
            if cv <= max_cv and scope.overlaps(p, 0, len(info.text)):
                extra = (f" ({len(lengths)} Sätze, Ø {mean:.1f} Wörter, Variationskoeffizient "
                         f"{cv:.2f})")
                f = self._finding(rule, p, 0, len(info.text), info.text, extra)
                f.title = f"{rule.category}: gleichförmige Satzlängen (Abs. {p + 1})"
                out.append(f)
        return out

    def _bold_lead_in(self, ctx, scope: Scope, paras: list[int], rule: _Rule) -> list[Finding]:
        cands = []
        for p in paras:
            info = ctx.model.paragraphs[p]
            if info.heading_level is not None:
                continue
            end = 0
            for run_el, s, e in run_ranges(info):
                if not effective(run_el, info, "bold"):
                    break
                end = e
            lead = info.text[:end]
            if 2 <= len(lead.strip()) <= 80 and (lead.rstrip().endswith(":")
                                                  or info.text[end:end + 1] == ":"):
                if scope.contains(p, 0, end):
                    cands.append((p, 0, end, lead))
        if len(cands) < int(rule.raw.get("min_paragraphs", 3)):
            return []
        return [self._finding(rule, p, s, e, t, f" ({len(cands)} Absätze im Bereich)")
                for p, s, e, t in cands]

    # --------------------------------------------------------------- Anwenden
    def apply(self, ctx: TaskContext, findings: list[Finding], opts: dict) -> list[Change]:
        model = ctx.model
        changes = []
        for f in findings:
            info = model.paragraphs[f.para]
            if info.text[f.start:f.end] != f.text:
                changes.append(Change(f, "fehler", "Text hat sich seit der Analyse geändert"))
                continue
            try:
                c = add_comment(model, info, f.start, f.end, f.data["comment"],
                                ctx.config.author, ctx.config.initials)
                if c is None:
                    changes.append(Change(f, "fehler", "Kein Text zum Verankern gefunden"))
                else:
                    changes.append(Change(f, "angewendet", f"Kommentar #{c.comment_id}"))
            except Exception as exc:  # noqa: BLE001
                changes.append(Change(f, "fehler", str(exc)))
        return changes

    def summary(self, ctx, scope, findings) -> dict:
        """Gewichtete Indizien pro 1000 Wörter je Kapitel – grobe Gesamteinschätzung."""
        model = ctx.model
        per_chapter: dict[str, list[int]] = {}
        for p in scope.paragraphs():
            per_chapter.setdefault(model.chapter_title(p), []).append(p)
        weights: dict[str, int] = {}
        for f in findings:
            key = model.chapter_title(f.para)
            weights[key] = weights.get(key, 0) + f.severity
        score = {}
        for chap, ps in per_chapter.items():
            words = model.word_count(ps)
            if words:
                score[chap] = {"woerter": words, "gewichtete_indizien": weights.get(chap, 0),
                               "pro_1000_woerter": round(weights.get(chap, 0) * 1000 / words, 1)}
        per_rule: dict[str, int] = {}
        for f in findings:
            per_rule[f.rule_id] = per_rule.get(f.rule_id, 0) + 1
        return {"funde_je_regel": per_rule, "einschaetzung_je_kapitel": score}
