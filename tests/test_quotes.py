from __future__ import annotations

import zipfile

import pytest
from docx import Document

from textchecker.core.config import AppConfig
from textchecker.core.document_model import DocumentModel
from textchecker.core.scope import Scope
from textchecker.core.task_base import TaskContext
from textchecker.paths import default_config_dir
from textchecker.tasks.direct_speech import DirectSpeech
from textchecker.tasks.quote_convert import QuoteConvert


def _ctx(tmp_path, paragraphs: list[str]) -> TaskContext:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    path = tmp_path / "t.docx"
    doc.save(str(path))
    return TaskContext(DocumentModel(path), AppConfig(default_config_dir()))


def _fix_all(tmp_path, text: str, tracked=False):
    ctx = _ctx(tmp_path, [text])
    task = DirectSpeech()
    opts = {"mode": "fix", "tracked": tracked, "hints": True}
    f = task.analyze(ctx, Scope.document(ctx.model), opts)
    fixes = [x for x in f if x.action == "replace"]
    for x in fixes:
        x.selected = True
    task.apply(ctx, fixes, opts)
    ctx.model.refresh()
    return {x.rule_id for x in f}, ctx.model.paragraphs[0].text


CORRECT = [
    "Er sagte: „Ich komme.“",
    "„Ich komme“, sagte er.",
    "„Kommst du?“, fragte er.",
    "„Ich komme“, sagte er, „aber später.“",
    "Er fragte: „Kommst du?“",
    "Das Wort „Haus“ sagt viel.",
    "Er sagte: »Ich komme.«",
    "„Er rief ‚Hilfe‘ ganz laut.“",
    "Sie las „Faust“-Ausgaben und ging.",
    "„Ich weiß nicht …“, sagte sie.",
    # Zitat als Satzteil (Objekt) – keine Fehler (gemeldete Fehlalarme)
    "„Magda“, sagt sie und fügt „Ich bin Magda“ hinzu, als ich nicht gleich reagiere.",
    "Ich sah auf. Lamperts Blick war freundlich, aber er schien auch hinter meine Stirn schauen zu "
    "wollen. „Ja“, sagte ich, korrigierte dann zu einem „Äh, nein. Ich habe viel geübt.“ ",
    "Sie hatte mich nur schief angelächelt und „Denk mal drüber nach“ gesagt. ",
    "Aber ich hätte mich auch weigern und einfach „Fick dich!“ sagen können.",
    "Sie fügt „Ich bin Magda“ hinzu.",
    "Er sagte „Ja“ zu dem Vorschlag.",
]


@pytest.mark.parametrize("text", CORRECT)
def test_correct_speech_has_no_errors(tmp_path, text):
    ctx = _ctx(tmp_path, [text])
    # auch unsichere Hinweise (Gewicht 1) dürfen hier nicht anschlagen
    f = DirectSpeech().analyze(ctx, Scope.document(ctx.model), {"mode": "check", "hints": True})
    # WR-17 (Stil uneinheitlich) ist bei »…« in einem sonst deutschen Dokument kein Fehler hier
    assert [x.rule_id for x in f if x.rule_id != "WR-17"] == []


@pytest.mark.parametrize("text,rule,fixed", [
    ("Er sagte: „ Ich komme.“", "WR-01", "Er sagte: „Ich komme.“"),
    ("Er sagte: „Ich komme. “", "WR-02", "Er sagte: „Ich komme.“"),
    ("Er sagte:„Ich komme.“", "WR-03", "Er sagte: „Ich komme.“"),
    ("„Hallo“und weg.", "WR-04", "„Hallo“ und weg."),
    ("„Ich komme,“ sagte er.", "WR-06", "„Ich komme“, sagte er."),
    ("„Ich komme.“, sagte er.", "WR-07", "„Ich komme“, sagte er."),
    ("„Ich komme“ sagte er.", "WR-08", "„Ich komme“, sagte er."),
    ("Ich sah auf. „Ja“ sagte ich.", "WR-08", "Ich sah auf. „Ja“, sagte ich."),
    ("„Kommst du?“ fragte er.", "WR-08", "„Kommst du?“, fragte er."),
    ("„Kommst du“?, fragte er.", "WR-09", "„Kommst du?“, fragte er."),
    ("Er fragte: „Kommst du?“.", "WR-10", "Er fragte: „Kommst du?“"),
    ("Er sagte: „Ich komme“.", "WR-11", "Er sagte: „Ich komme.“"),
    ("Er sagte: „Ich komme !“", "WR-12", "Er sagte: „Ich komme!“"),
    ("„Ich komme“,sagte er.", "WR-13", "„Ich komme“, sagte er."),
    ("„Ich komme“, sagte er „aber später.“", "WR-14", "„Ich komme“, sagte er, „aber später.“"),
    ("Er sagte: \"Ich komme.\"", "WR-17", "Er sagte: „Ich komme.“"),
    ("„Er rief „Hilfe“ ganz laut.“", "WR-18", "„Er rief ‚Hilfe‘ ganz laut.“"),
    ("Er sagte „Ich komme.“", "WR-05", "Er sagte: „Ich komme.“"),
])
def test_errors_found_and_fixed(tmp_path, text, rule, fixed):
    rules, result = _fix_all(tmp_path, text)
    assert rule in rules
    assert result == fixed


def test_hints_without_fix(tmp_path):
    ctx = _ctx(tmp_path, ["Er sagte: „ich komme.“", "Er rief: „Halt!"])
    f = DirectSpeech().analyze(ctx, Scope.document(ctx.model), {"mode": "check", "hints": True})
    assert {"WR-15", "WR-16"} <= {x.rule_id for x in f}


def test_multi_paragraph_speech_not_unpaired(tmp_path):
    ctx = _ctx(tmp_path, ["„Erster Teil der Rede.", "„Und der Schluss.“"])
    f = DirectSpeech().analyze(ctx, Scope.document(ctx.model), {"mode": "check", "hints": True})
    assert "WR-16" not in {x.rule_id for x in f}


def test_check_mode_adds_comments_without_text_change(tmp_path):
    ctx = _ctx(tmp_path, ["„Ich komme“ sagte er. Er sagte:„Hallo.“"])
    task = DirectSpeech()
    opts = {"mode": "check", "hints": True}
    f = task.analyze(ctx, Scope.document(ctx.model), opts)
    before = ctx.model.paragraphs[0].text
    ch = task.apply(ctx, [x for x in f if x.selected], opts)
    ctx.model.refresh()
    assert ctx.model.paragraphs[0].text == before
    assert len(list(ctx.model.doc.comments)) == sum(c.status == "angewendet" for c in ch) >= 2
    # Wiederholung: bereits kommentiert
    again = task.analyze(ctx, Scope.document(ctx.model), opts)
    assert not any(x.selected for x in again)


def test_tracked_fix_insert_and_delete(tmp_path):
    rules, result = _fix_all(tmp_path, "„Ich komme.“ sagte er.", tracked=True)
    assert {"WR-07", "WR-08"} <= rules
    assert result == "„Ich komme“, sagte er."


@pytest.mark.parametrize("target,src,expected", [
    ("german", 'Er sagte "Hallo" und "Tschüss".', "Er sagte „Hallo“ und „Tschüss“."),
    ("german", "English “quote” and ‘single’.", "English „quote“ and ‚single‘."),
    ("german", "»Hallo«, sagte sie.", "„Hallo“, sagte sie."),
    ("german", "«Swiss» style", "„Swiss“ style"),
    ("guillemets", "„Hallo“, sagte sie, „wie ‚geht‘ es?“", "»Hallo«, sagte sie, »wie ›geht‹ es?«"),
    ("german", '„Er rief "Hilfe" laut.“', "„Er rief ‚Hilfe‘ laut.“"),
    ("german", "Geht's? Ein 27\" Monitor.", "Geht's? Ein 27\" Monitor."),
])
def test_quote_convert(tmp_path, target, src, expected):
    ctx = _ctx(tmp_path, [src])
    task = QuoteConvert()
    opts = {"target": target, "single": True, "nested": True, "apostrophe": False, "tracked": False}
    f = task.analyze(ctx, Scope.document(ctx.model), opts)
    task.apply(ctx, [x for x in f if x.selected], opts)
    ctx.model.refresh()
    assert ctx.model.paragraphs[0].text == expected


def test_quote_convert_tracked_opens_cleanly(tmp_path):
    ctx = _ctx(tmp_path, ['Er sagte "Hallo".'])
    task = QuoteConvert()
    opts = {"target": "german", "tracked": True}
    f = task.analyze(ctx, Scope.document(ctx.model), opts)
    task.apply(ctx, f, opts)
    out = tmp_path / "o.docx"
    ctx.model.save(out)
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert xml.count("<w:del ") == 2 and xml.count("<w:ins ") == 2
    assert DocumentModel(out).paragraphs[0].text == "Er sagte „Hallo“."
