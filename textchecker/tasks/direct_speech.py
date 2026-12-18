"""Aufgabe: Wörtliche Rede – Zeichensetzung und Leerzeichen rund um Anführungszeichen prüfen.

Modus "Prüfen": jeder Fund wird als Word-Kommentar (mit Korrekturvorschlag) markiert, der Text
bleibt unverändert. Modus "Korrigieren": Funde mit eindeutigem Vorschlag werden nach Bestätigung
korrigiert (direkt oder als Änderungsverfolgung); Funde ohne Vorschlag werden kommentiert.

Grundregeln (Duden):
  Er sagte: „Ich komme.“            „Ich komme“, sagte er.          „Kommst du?“, fragte er.
  „Ich komme“, sagte er, „aber später.“                         Er fragte: „Kommst du?“
"""
from __future__ import annotations

import re

from textchecker.core.fixes import Fix, add_comments, apply_fixes, mark_already_commented, preview
from textchecker.core.quotes import (
    CLOSE, DOUBLE, OPEN, STYLE_LABEL, STYLES, QuoteAnalysis, analyze_quotes, dominant_style,
)
from textchecker.core.scope import Scope
from textchecker.core.task_base import Change, Finding, Option, Task, TaskContext

CONFIG = "direct_speech.yaml"

TITLES = {
    "WR-01": "Leerzeichen nach öffnendem Anführungszeichen",
    "WR-02": "Leerzeichen vor schließendem Anführungszeichen",
    "WR-03": "Leerzeichen vor öffnendem Anführungszeichen fehlt",
    "WR-04": "Leerzeichen nach schließendem Anführungszeichen fehlt",
    "WR-05": "Doppelpunkt nach Redeeinleitung fehlt?",
    "WR-06": "Komma gehört hinter das Anführungszeichen",
    "WR-07": "Schlusspunkt entfällt vor Begleitsatz",
    "WR-08": "Komma vor Begleitsatz fehlt",
    "WR-09": "Frage-/Ausrufezeichen gehört in die Rede",
    "WR-10": "Doppelter Satzschluss",
    "WR-11": "Schlusspunkt gehört in die Rede",
    "WR-12": "Leerzeichen vor Satzzeichen",
    "WR-13": "Leerzeichen nach Satzzeichen fehlt",
    "WR-14": "Komma vor fortgesetzter Rede fehlt",
    "WR-15": "Rede beginnt mit Kleinbuchstaben",
    "WR-16": "Anführungszeichen ohne Gegenstück",
    "WR-17": "Uneinheitliche / nicht-deutsche Anführungszeichen",
    "WR-18": "Verschachtelte Rede: halbe Anführungszeichen verwenden",
    "WR-19": "Doppelpunkt statt Komma vor der Rede?",
}
MESSAGES = {
    "WR-01": "Nach dem öffnenden Anführungszeichen folgt die Rede ohne Leerzeichen.",
    "WR-02": "Vor dem schließenden Anführungszeichen steht kein Leerzeichen.",
    "WR-03": "Vor dem öffnenden Anführungszeichen steht ein Leerzeichen (nach Doppelpunkt: „Er sagte: „…“).",
    "WR-04": "Nach dem schließenden Anführungszeichen folgt ein Leerzeichen (außer Satzzeichen oder Bindestrich).",
    "WR-05": "Wird die wörtliche Rede durch einen vorangestellten Begleitsatz eingeleitet, steht ein "
             "Doppelpunkt: Er sagte: „…“. (Kein Fehler, wenn das Zitat nur Satzteil ist, z.B. „Ja“ sagen.)",
    "WR-06": "Das Komma zwischen Rede und Begleitsatz steht nach dem schließenden Anführungszeichen: „Ich komme“, sagte er.",
    "WR-07": "Folgt der Begleitsatz, entfällt der Schlusspunkt der Rede: „Ich komme“, sagte er.",
    "WR-08": "Rede und nachgestellter Begleitsatz werden durch Komma getrennt – auch nach ? und !: "
             "„Kommst du?“, fragte er.",
    "WR-09": "Frage- und Ausrufezeichen der Rede stehen innerhalb der Anführungszeichen: „Kommst du?“, fragte er.",
    "WR-10": "Endet die Rede mit Punkt, Frage- oder Ausrufezeichen, steht danach kein weiterer Schlusspunkt: "
             "Er fragte: „Kommst du?“",
    "WR-11": "Bei wörtlicher Rede nach Doppelpunkt steht der Schlusspunkt innerhalb der Anführungszeichen: "
             "Er sagte: „Ich komme.“",
    "WR-12": "Vor Satzzeichen steht kein Leerzeichen.",
    "WR-13": "Nach einem Satzzeichen folgt ein Leerzeichen.",
    "WR-14": "Wird die Rede nach einem eingeschobenen Begleitsatz fortgesetzt, steht davor ein Komma: "
             "„Ich komme“, sagte er, „aber später.“",
    "WR-15": "Wörtliche Rede nach Doppelpunkt beginnt in der Regel mit einem Großbuchstaben.",
    "WR-16": "Zu diesem Anführungszeichen wurde im Absatz kein passendes Gegenstück gefunden.",
    "WR-17": "Im Deutschen werden „…“ oder »…« verwendet – einheitlich im ganzen Text.",
    "WR-18": "Eine Anführung innerhalb einer Anführung steht in halben Anführungszeichen: „Er rief ‚Hilfe‘.“",
    "WR-19": "Eine durch Begleitsatz eingeleitete Rede wird mit Doppelpunkt angekündigt, nicht mit Komma.",
}

_ABBR = re.compile(r"\b(z\.\s?B|d\.\s?h|u\.\s?a|bzw|ca|vgl|usw|etc|ggf|evtl|inkl|bspw|Nr|Dr|Prof|Mio|Mrd|"
                   r"Jh|Hr|Fr|St|Abs|Art|S|f|ff)\.$")
_END = ".!?…"

# Wörter, nach denen ein Zitat Satzteil (Objekt) ist und keine eingeleitete/fortgesetzte Rede:
# „zu einem „Äh, nein““, „mit den Worten „…““
_GOVERNING = {
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines",
    "kein", "keine", "keinen", "keinem", "keiner", "mein", "meine", "meinem", "meinen", "dein", "deine",
    "sein", "seine", "seinem", "seinen", "ihr", "ihre", "ihrem", "ihren", "unser", "unsere", "euer",
    "dieser", "diese", "dieses", "diesem", "diesen", "jener", "jene", "jenes", "jenem", "jenen",
    "zu", "zum", "zur", "mit", "von", "vom", "für", "als", "wie", "an", "am", "auf", "aus", "bei",
    "beim", "durch", "gegen", "nach", "über", "um", "unter", "vor", "ohne", "statt", "anstatt",
}
# Konjunktionen/Adverbien, die zeigen, dass nach dem Begleitsatz ein neuer Satzteil beginnt:
# „Magda“, sagt sie und fügt „…“ hinzu
_CLAUSE_LINKS = {
    "und", "oder", "aber", "als", "dann", "bevor", "nachdem", "während", "weil", "doch", "sondern",
    "denn", "obwohl", "wenn", "sobald", "danach", "darauf", "anschließend", "schließlich",
}
_SENTENCE_START_CHARS = ".!?…:“”«»\"–—"


def _at_sentence_start(before: str) -> bool:
    """Steht ein öffnendes Anführungszeichen am Satzanfang (nicht mitten im Satz)?"""
    s = before.rstrip()
    return not s or s[-1] in _SENTENCE_START_CHARS


def _clause_continues(after: str) -> bool:
    """Ist das Zitat Satz-/Wortteil? (Satz geht klein weiter oder Bindestrich-Zusammensetzung)"""
    if after[:1] and after[:1] in "-‐‑":  # Zusammensetzung: „Faust“-Ausgabe
        return True
    m = re.match(r"[ \u00a0]+(\w)", after)
    return bool(m) and m.group(1).islower()


class DirectSpeech(Task):
    id = "direct_speech"
    name = "Wörtliche Rede (Zeichensetzung)"
    description = ("Prüft, ob wörtliche Rede korrekt gesetzt ist: Leerzeichen, Komma, Punkt, Doppelpunkt, "
                   "Frage-/Ausrufezeichen in Kombination mit den Anführungszeichen.")
    modifies_text = False
    config_files = [CONFIG]
    order = 30
    apply_label = "Anwenden"

    def options(self, ctx: TaskContext) -> list[Option]:
        return [
            Option("mode", "Modus", "choice", "check",
                   [("check", "Prüfen – Funde als Kommentare markieren"),
                    ("fix", "Korrigieren – eindeutige Fälle nach Bestätigung korrigieren")]),
            Option("tracked", "Korrekturen als Änderungsverfolgung (nur Modus Korrigieren)", "bool", True),
            Option("hints", "Auch unsichere Hinweise anzeigen (Gewicht 1)", "bool", True),
        ]

    def modifies(self, opts: dict) -> bool:
        return opts.get("mode") == "fix"

    def validate_config(self, name: str, data: dict) -> None:
        if name != CONFIG:
            return
        if not isinstance(data.get("verbs", []), list):
            raise ValueError("'verbs' muss eine Liste sein.")
        unknown = set((data.get("rules") or {})) - set(TITLES)
        if unknown:
            raise ValueError(f"Unbekannte Regel(n): {', '.join(sorted(unknown))}")

    def action_label(self, f: Finding) -> str:
        if f.action == "replace":
            return "; ".join(x.describe() for x in f.data["fixes"])
        return "Kommentar"

    # ------------------------------------------------------------------ Analyse
    def analyze(self, ctx: TaskContext, scope: Scope, opts: dict) -> list[Finding]:
        cfg = ctx.config.get(CONFIG)
        rcfg = cfg.get("rules") or {}
        self._verbs = {str(v) for v in cfg.get("verbs") or []}
        model = ctx.model
        paras = scope.paragraphs()
        analyses = {p: analyze_quotes(model.paragraphs[p].text) for p in paras}
        style = dominant_style([analyze_quotes(p.text) for p in model.paragraphs])

        raw: list[tuple[str, int, int, int, list[Fix], bool]] = []  # rule, para, s, e, fixes, safe
        for p, qa in analyses.items():
            if not qa.marks:
                continue
            nxt_text = model.paragraphs[p + 1].text.lstrip() if p + 1 < len(model.paragraphs) else ""
            raw.extend(self._check_paragraph(p, qa, style, nxt_text))

        mode = opts.get("mode", "check")
        findings = []
        seen = set()
        for rule, p, s, e, fixes, safe in raw:
            rc = rcfg.get(rule) or {}
            if not rc.get("enabled", True):
                continue
            weight = int(rc.get("weight", 2))
            if weight < 2 and not opts.get("hints", True):
                continue
            text = model.paragraphs[p].text
            s, e = max(0, s), min(len(text), max(e, s + 1))
            if (rule, p, s) in seen or not scope.contains(p, s, e):
                continue
            seen.add((rule, p, s))
            msg = MESSAGES[rule]
            sugg = ""
            if fixes:
                before, after = preview(text, fixes)
                sugg = f"Vorschlag: {after}"
                msg += f"\nVorher: {before}\n{sugg}"
            f = Finding(task_id=self.id, para=p, start=s, end=e, text=text[s:e],
                        title=TITLES[rule], message=msg, rule_id=rule, severity=weight,
                        data={"fixes": fixes, "safe": safe})
            if mode == "fix" and fixes:
                f.action = "replace"
                f.selected = safe and weight >= 2
            else:
                f.action = "comment"
                quote = f.text if len(f.text) <= 40 else f.text[:37] + "…"
                key = f"Regel: {rule} · Fundstelle: ⟨{quote}⟩"
                f.data["comment"] = f"[Wörtliche Rede] {TITLES[rule]} – {MESSAGES[rule]}" \
                    + (f"\n{sugg}" if sugg else "") + f"\n{key}"
                f.data["dup_key"] = key
            findings.append(f)
        mark_already_commented(model, findings)
        findings.sort(key=lambda f: (f.para, f.start))
        return findings

    def _is_verb(self, word: str) -> bool:
        return word in self._verbs

    def _check_paragraph(self, p: int, qa: QuoteAnalysis, style: str, next_text: str):
        t = qa.text
        n = len(t)
        out = []

        def add(rule, s, e, fixes=(), safe=True):
            out.append((rule, p, s, e, [Fix(p, a, b, t[a:b], new) for a, b, new in fixes], safe))

        target = STYLES[style]
        pairs = qa.pairs()

        # --- Zeichenwahl / Verschachtelung / fehlende Gegenstücke
        for o, c in pairs:
            if o.level == DOUBLE and o.nested:
                so, sc = target[("single", OPEN)], target[("single", CLOSE)]
                add("WR-18", o.pos, o.pos + 1, [(o.pos, o.pos + 1, so), (c.pos, c.pos + 1, sc)])
                continue
            eo, ec = target[(o.level, OPEN)], target[(o.level, CLOSE)]
            if o.char != eo or c.char != ec:
                fx = [(m.pos, m.pos + 1, ch) for m, ch in ((o, eo), (c, ec)) if m.char != ch]
                add("WR-17", o.pos, o.pos + 1, fx)
        for m in qa.unpaired():
            if m.role == OPEN and next_text[:1] in ("„", "»", '"', "“", "«", "‚", "›"):
                continue  # mehrabsätzige Rede: neuer Absatz beginnt wieder mit Anführungszeichen
            add("WR-16", m.pos, m.pos + 1)

        # --- je Paar
        prev_close = -1
        for o, c in pairs:
            if o.level != DOUBLE:
                continue
            content = t[o.pos + 1:c.pos]
            before = t[:o.pos]
            after = t[c.pos + 1:]
            stripped_before = before.rstrip()
            intro_colon = stripped_before.endswith(":")
            last = content.rstrip()[-1:] if content.strip() else ""

            # Leerzeichen innen
            lead = len(content) - len(content.lstrip(" \u00a0"))
            if lead and content.strip():
                add("WR-01", o.pos, o.pos + 1 + lead, [(o.pos + 1, o.pos + 1 + lead, "")])
            trail = len(content) - len(content.rstrip(" \u00a0"))
            if trail and content.strip():
                add("WR-02", c.pos - trail, c.pos + 1, [(c.pos - trail, c.pos, "")])

            # Leerzeichen außen
            if o.pos > 0:
                pc = t[o.pos - 1]
                if pc.isalnum() or pc in ".,;:!?":
                    add("WR-03", o.pos - 1, o.pos + 1, [(o.pos, o.pos, " ")])
            if after[:1].isalnum():
                add("WR-04", c.pos, c.pos + 2, [(c.pos + 1, c.pos + 1, " ")])

            # Doppelpunkt / Komma vor der Rede (nicht bei fortgesetzter Rede nach Begleitsatz)
            continued = prev_close >= 0 and not re.search(r"[.!?]", t[prev_close + 1:o.pos])
            tail_before = re.search(r"[\w\s]*$", stripped_before).group(0)
            tail_words = re.findall(r"\w+", tail_before)[-3:]
            ends_word = bool(stripped_before) and stripped_before[-1].isalnum()
            word_before = tail_words[-1].lower() if tail_words else ""
            if not continued and ends_word and any(self._is_verb(w) for w in tail_words) \
                    and word_before not in _GOVERNING and not _clause_continues(after):
                end = len(stripped_before)
                add("WR-05", end - 1, o.pos + 1, [(end, end, ":")], safe=False)
            if stripped_before.endswith(",") and not continued:
                words = re.findall(r"[\wäöüßÄÖÜ]+", stripped_before[:-1][-40:])[-3:]
                if any(self._is_verb(w) for w in words):
                    end = len(stripped_before)
                    add("WR-19", end - 1, o.pos + 1, [(end - 1, end, ":")], safe=False)

            # Großschreibung nach Doppelpunkt
            first = content.lstrip()[:1]
            if intro_colon and first.isalpha() and first.islower():
                add("WR-15", o.pos, o.pos + 2)

            # Satzzeichen am Ende
            m_after = re.match(r"\s*([\wäöüßÄÖÜ]+)", after)
            next_word = m_after.group(1) if m_after else ""
            # Nachgestellter Begleitsatz nur, wenn die Rede den Satz beginnt („Ja“ sagte er) –
            # nicht bei Zitaten mitten im Satz (… und „Denk mal drüber nach“ gesagt).
            verb_after = self._is_verb(next_word) and not intro_colon \
                and _at_sentence_start(before)
            if last == "," and content.endswith(","):
                if after.startswith(","):
                    add("WR-06", c.pos - 1, c.pos + 1, [(c.pos - 1, c.pos, "")])
                else:
                    add("WR-06", c.pos - 1, c.pos + 1, [(c.pos - 1, c.pos + 1, t[c.pos] + ",")])
            elif content.endswith(".") and not content.endswith("..") and not _ABBR.search(content) \
                    and (after.startswith(",") or (verb_after and not after[:1] in _END)):
                add("WR-07", c.pos - 1, c.pos + 1, [(c.pos - 1, c.pos, "")])
            if verb_after and not after.startswith(",") and after[:1] in (" ", "\u00a0") \
                    and last != ",":
                add("WR-08", c.pos, c.pos + 1 + len(next_word) + 1, [(c.pos + 1, c.pos + 1, ",")])
            if last not in _END and after[:1] in "?!" and after[1:2] == "," and after[:1]:
                add("WR-09", c.pos, c.pos + 2, [(c.pos, c.pos + 2, after[0] + t[c.pos])])
            if content.endswith((".", "!", "?")) and after.startswith(".") and not after.startswith(".."):
                add("WR-10", c.pos - 1, c.pos + 2, [(c.pos + 1, c.pos + 2, "")])
            if intro_colon and last and last not in _END and after.startswith(".") \
                    and not after.startswith(".."):
                safe = first.isupper()
                add("WR-11", c.pos, c.pos + 2, [(c.pos, c.pos + 2, "." + t[c.pos])], safe=safe)

            # Leerzeichen vor Satzzeichen (innerhalb der Rede und direkt dahinter)
            for m in re.finditer(r"(?<=[\wäöüß])([ \u00a0]+)(?=[,.!?;:](?:[\s“”\"«»‘’‹›]|$))", content):
                a = o.pos + 1 + m.start(1)
                b = o.pos + 1 + m.end(1)
                add("WR-12", a - 1, b + 1, [(a, b, "")])
            m = re.match(r"([ \u00a0]+)(?=[,.!?;:])", after)
            if m:
                add("WR-12", c.pos, c.pos + 1 + m.end(1) + 1, [(c.pos + 1, c.pos + 1 + m.end(1), "")])
            if after[:1] in ",;:" and after[1:2].isalpha():
                add("WR-13", c.pos + 1, c.pos + 3, [(c.pos + 2, c.pos + 2, " ")])

            prev_close = c.pos

        # --- eingeschobener Begleitsatz: „…“, sagte er, „…“
        dpairs = [pc for pc in pairs if pc[0].level == DOUBLE and not pc[0].nested]
        for (o1, c1), (o2, _c2) in zip(dpairs, dpairs[1:]):
            between = t[c1.pos + 1:o2.pos]
            if not between.startswith(",") or re.search(r"[.!?:;]", between):
                continue
            core = between.rstrip()
            words = re.findall(r"[\wäöüßÄÖÜ]+", core)
            lower = [w.lower() for w in words]
            # Ein eingeschobener Begleitsatz ist kurz („sagte er leise“); enthält er eine
            # Konjunktion oder steht vor dem Zitat ein Artikel/eine Präposition, ist das
            # zweite Zitat Satzteil und keine Fortsetzung der Rede.
            if not words or len(words) > 6 or _CLAUSE_LINKS & set(lower) or lower[-1] in _GOVERNING:
                continue
            if not _at_sentence_start(t[:o1.pos]):
                continue
            if not core.endswith(",") and any(self._is_verb(w) for w in words) \
                    and between.endswith((" ", "\u00a0")):
                end = c1.pos + 1 + len(core)
                cont = t[o2.pos + 1:o2.pos + 2]
                add("WR-14", end - 1, o2.pos + 1, [(end, end, ",")], safe=cont.islower())
        return out

    # --------------------------------------------------------------- Anwenden
    def apply(self, ctx: TaskContext, findings: list[Finding], opts: dict) -> list[Change]:
        comments = [f for f in findings if f.action == "comment"]
        fixes = [f for f in findings if f.action == "replace"]
        changes = add_comments(ctx, comments)  # zuerst: Positionen ändern sich dabei nicht
        changes += apply_fixes(ctx, fixes, bool(opts.get("tracked", True)))
        return changes

    def summary(self, ctx, scope, findings) -> dict:
        per_rule: dict[str, int] = {}
        for f in findings:
            per_rule[f"{f.rule_id} {TITLES[f.rule_id]}"] = per_rule.get(f"{f.rule_id} {TITLES[f.rule_id]}", 0) + 1
        return {"funde_je_regel": per_rule, "stil": STYLE_LABEL.get(
            dominant_style([analyze_quotes(p.text) for p in ctx.model.paragraphs]))}
