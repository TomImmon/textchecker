"""Protokoll je Aufgabenlauf: JSON (maschinenlesbar) + HTML (für Menschen)."""
from __future__ import annotations

import getpass
import html
import json
import unicodedata
from datetime import datetime
from pathlib import Path

from textchecker import __version__

from .config import AppConfig
from .document_model import DocumentModel
from .scope import Scope
from .task_base import SEVERITY_LABEL, Change, Finding, Task

CONTEXT_CHARS = 30


def visible(s: str) -> str:
    """Macht unsichtbare/sonderbare Zeichen als ⟦U+XXXX⟧ sichtbar."""
    out = []
    for ch in s:
        cat = unicodedata.category(ch)
        cp = ord(ch)
        if ch == "\t":
            out.append("⟦TAB⟧")
        elif cat in ("Cf", "Cc", "Zl", "Zp", "Co", "Cs", "Cn") or (cat == "Zs" and ch != " ") \
                or 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF:
            out.append(f"⟦U+{cp:04X}⟧")
        else:
            out.append(ch)
    return "".join(out)


def capture_context(model: DocumentModel, findings: list[Finding]) -> None:
    """Kontext und Ort VOR der Änderung festhalten (Positionen ändern sich danach)."""
    for f in findings:
        f.location = f.location or model.location(f.para)
        if f.para is None:
            continue
        text = model.paragraphs[f.para].text
        f.data.setdefault("context_before", text[max(0, f.start - CONTEXT_CHARS):f.start])
        f.data.setdefault("context_after", text[f.end:f.end + CONTEXT_CHARS])


class ChangeLogger:
    def __init__(self, config: AppConfig):
        self.config = config
        self.session_logs: list[Path] = []  # JSON-Logs dieser Sitzung, noch nicht gespeichert

    def log_dir(self, model: DocumentModel) -> Path:
        sub = str(self.config.app.get("log_dir", "logs"))
        d = Path(sub) if Path(sub).is_absolute() else model.path.parent / sub
        d.mkdir(parents=True, exist_ok=True)
        return d

    def write(self, model: DocumentModel, task: Task, scope: Scope, opts: dict,
              all_findings: list[Finding], changes: list[Change], extra_summary: dict) -> Path:
        now = datetime.now()
        counts: dict[str, int] = {}
        for c in changes:
            counts[c.status] = counts.get(c.status, 0) + 1
        record = {
            "app": {"name": "TextChecker", "version": __version__},
            "zeitpunkt": now.isoformat(timespec="seconds"),
            "benutzer": getpass.getuser(),
            "dokument": {
                "pfad": str(model.path),
                "sha256_geladen": model.source_hash,
                "fruehere_laeufe_dieser_sitzung": [p.name for p in self.session_logs],
                "gespeichert_als": None,
                "sha256_gespeichert": None,
            },
            "aufgabe": {"id": task.id, "name": task.name},
            "bereich": scope.to_dict(),
            "optionen": opts,
            "konfiguration": {name: self.config.get(name) for name in task.config_files},
            "zusammenfassung": {"funde": len(all_findings), **counts, **extra_summary},
            "aenderungen": [self._change_dict(i + 1, c, task) for i, c in enumerate(changes)],
        }
        base = f"{now:%Y-%m-%d_%H%M%S}_{task.id}_{model.path.stem}"
        d = self.log_dir(model)
        jpath = d / f"{base}.json"
        jpath.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        (d / f"{base}.html").write_text(self._html(record), encoding="utf-8")
        self.session_logs.append(jpath)
        return jpath

    def mark_saved(self, out_path: Path, out_hash: str) -> None:
        """Nach dem Speichern: Zieldatei + Prüfsumme in alle offenen Logs eintragen."""
        for jpath in self.session_logs:
            try:
                record = json.loads(jpath.read_text(encoding="utf-8"))
                record["dokument"]["gespeichert_als"] = str(out_path)
                record["dokument"]["sha256_gespeichert"] = out_hash
                jpath.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
                jpath.with_suffix(".html").write_text(self._html(record), encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
        self.session_logs.clear()

    def reset(self) -> None:
        self.session_logs.clear()

    # ------------------------------------------------------------------ intern
    @staticmethod
    def _change_dict(nr: int, c: Change, task: Task) -> dict:
        f = c.finding
        return {
            "nr": nr,
            "status": c.status,
            "aktion": task.action_label(f) if c.status == "angewendet" else "",
            "regel": f.rule_id,
            "titel": f.title,
            "gewicht": SEVERITY_LABEL.get(f.severity, f.severity),
            "ort": f.location,
            "absatz": None if f.para is None else f.para + 1,
            "position": None if f.para is None else [f.start, f.end],
            "text": visible(f.text),
            "kontext": visible(f.data.get("context_before", "")) + "【" + visible(f.text) + "】"
            + visible(f.data.get("context_after", "")),
            "ersatz": visible(f.replacement) if f.action == "replace" else None,
            "meldung": f.message,
            "detail": c.detail,
        }

    @staticmethod
    def _html(r: dict) -> str:
        e = html.escape
        rows = []
        colors = {"angewendet": "#e6f4ea", "abgelehnt": "#f1f3f4", "übersprungen": "#fff4e5",
                  "fehler": "#fce8e6"}
        for c in r["aenderungen"]:
            rows.append(
                f"<tr style='background:{colors.get(c['status'], '#fff')}'>"
                f"<td>{c['nr']}</td><td>{e(c['status'])}</td><td>{e(c['aktion'] or '')}</td>"
                f"<td>{e(c['regel'] or '')}<br><small>{e(str(c['gewicht']))}</small></td>"
                f"<td><b>{e(c['titel'])}</b><br><small>{e(c['meldung'] or '')}</small></td>"
                f"<td>{e(c['ort'] or '')}</td>"
                f"<td class='mono'>{e(c['kontext'])}</td>"
                f"<td>{e(c['detail'] or '')}</td></tr>")
        summary = "".join(f"<li><b>{e(str(k))}:</b> {e(json.dumps(v, ensure_ascii=False))}</li>"
                          for k, v in r["zusammenfassung"].items())
        d = r["dokument"]
        cfg = e(json.dumps(r["konfiguration"], ensure_ascii=False, indent=2))
        opts = e(json.dumps(r["optionen"], ensure_ascii=False))
        return f"""<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<title>Protokoll {e(r['aufgabe']['name'])} – {e(r['zeitpunkt'])}</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
td,th{{border:1px solid #ccc;padding:4px 6px;vertical-align:top;text-align:left}}
th{{background:#eee}} .mono{{font-family:Consolas,monospace;white-space:pre-wrap}}
dt{{font-weight:600}} details pre{{background:#f6f6f6;padding:8px;overflow:auto}}</style></head><body>
<h1>{e(r['aufgabe']['name'])}</h1>
<dl>
<dt>Zeitpunkt</dt><dd>{e(r['zeitpunkt'])} · Benutzer: {e(r['benutzer'])} · TextChecker {e(r['app']['version'])}</dd>
<dt>Dokument</dt><dd>{e(d['pfad'])}<br><small>SHA-256 beim Laden: {e(d['sha256_geladen'])}</small></dd>
<dt>Gespeichert als</dt><dd>{e(d['gespeichert_als'] or '– noch nicht gespeichert –')}
<br><small>SHA-256: {e(d['sha256_gespeichert'] or '–')}</small></dd>
<dt>Frühere Läufe dieser Sitzung (vor dem Speichern)</dt><dd>{e(', '.join(d['fruehere_laeufe_dieser_sitzung']) or '–')}</dd>
<dt>Bereich</dt><dd>{e(r['bereich']['beschreibung'])} (Absätze {e(r['bereich']['absaetze'])})</dd>
<dt>Optionen</dt><dd class="mono">{opts}</dd>
</dl>
<h2>Zusammenfassung</h2><ul>{summary}</ul>
<h2>Funde und Entscheidungen</h2>
<table><tr><th>#</th><th>Status</th><th>Aktion</th><th>Regel</th><th>Fund</th><th>Ort</th>
<th>Kontext (【Fund】)</th><th>Detail</th></tr>{''.join(rows)}</table>
<details><summary>Verwendete Konfiguration</summary><pre>{cfg}</pre></details>
</body></html>"""
