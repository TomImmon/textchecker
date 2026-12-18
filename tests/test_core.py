from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from textchecker.core.changelog import ChangeLogger, capture_context
from textchecker.core.config import AppConfig
from textchecker.core.document_model import DocumentModel
from textchecker.core.registry import discover_tasks
from textchecker.core.scope import Scope, ScopeRange
from textchecker.core.task_base import Change, TaskContext
from textchecker.paths import default_config_dir
from textchecker.tasks.ki_check_advanced import KiCheckAdvanced
from textchecker.tasks.ki_check_simple import KiCheckSimple

from .make_sample import TAGS, ZWSP, build


@pytest.fixture()
def env(tmp_path):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    for f in default_config_dir().glob("*.yaml"):
        (cfg_dir / f.name).write_bytes(f.read_bytes())
    doc = build(tmp_path / "beispiel.docx")
    model = DocumentModel(doc)
    return TaskContext(model, AppConfig(cfg_dir)), tmp_path


def _run(ctx, task, scope, opts, tmp_path):
    findings = task.analyze(ctx, scope, opts)
    capture_context(ctx.model, findings)
    sel = [f for f in findings if f.selected]
    changes = task.apply(ctx, sel, opts)
    changes += [Change(f, "abgelehnt") for f in findings if not f.selected]
    log = ChangeLogger(ctx.config).write(ctx.model, task, scope, opts, findings, changes,
                                         task.summary(ctx, scope, findings))
    ctx.model.refresh()
    return findings, changes, log


def test_registry_finds_tasks():
    tasks, errors = discover_tasks()
    assert not errors
    assert {t.id for t in tasks} >= {"ki_check_simple", "ki_check_advanced"}


def test_model_and_chapters(env):
    ctx, _ = env
    m = ctx.model
    titles = [c.title for c in m.chapters]
    assert titles == ["Einleitung", "Methodik", "Unterkapitel", "Fazit"]
    methodik = m.chapters[1]
    assert m.chapters[2].parent == methodik.index
    assert methodik.end_index == m.chapters[3].para_index
    assert any(p.in_table for p in m.paragraphs)


@pytest.mark.parametrize("tracked", [False, True])
def test_simple_check_removes(env, tracked):
    ctx, tmp = env
    task = KiCheckSimple()
    opts = {"tracked": tracked, "check_hidden": True, "check_metadata": True}
    findings, changes, log = _run(ctx, task, Scope.document(ctx.model), opts, tmp)
    groups = {f.data.get("group") for f in findings}
    assert "Zero Width Space" in groups and "Unicode-Tag-Zeichen" in groups
    assert any(f.data.get("decoded") == "AI-GEN" for f in findings)
    assert any(f.rule_id == "HID-01" for f in findings)
    assert any(f.rule_id == "META-01" for f in findings)
    # nach dem Anwenden ist kein ZWSP/Tag-Zeichen mehr im (sichtbaren) Text
    full = "\n".join(p.text for p in ctx.model.paragraphs)
    assert ZWSP not in full and TAGS[0] not in full
    assert "\u202f" not in full
    out = tmp / "out.docx"
    ctx.model.save(out)
    xml = zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")
    assert ("<w:del " in xml) == tracked
    # Formatierung erhalten: "Unternehmen" weiterhin fett
    m2 = DocumentModel(out)
    p = m2.paragraphs[1]
    assert any(r.bold and "Unternehmen" in r.text for r in p.paragraph.runs)
    rec = json.loads(log.read_text(encoding="utf-8"))
    assert rec["zusammenfassung"]["angewendet"] >= 5
    assert log.with_suffix(".html").exists()


def test_scope_chapter_and_selection(env):
    ctx, _ = env
    m = ctx.model
    task = KiCheckSimple()
    opts = {"tracked": False, "check_hidden": False, "check_metadata": True}
    methodik = Scope.chapter(m, m.chapters[1])
    f = task.analyze(ctx, methodik, opts)
    assert f and all(m.chapters[1].para_index <= x.para < m.chapters[1].end_index for x in f)
    assert not any(x.para is None for x in f)  # Metadaten nur bei ganzem Dokument
    # Auswahl: nur die ersten 10 Zeichen von Absatz 1 -> kein Fund
    sel = Scope.selection(m, [ScopeRange(1, 0, 10)])
    assert task.analyze(ctx, sel, opts) == []


def test_advanced_adds_comments(env):
    ctx, tmp = env
    task = KiCheckAdvanced()
    opts = {"min_weight": 1, "skip_duplicates": True}
    findings, changes, _ = _run(ctx, task, Scope.document(ctx.model), opts, tmp)
    ids = {f.rule_id for f in findings}
    for expected in ("DE-PHR-001", "DE-PHR-002", "DE-PHR-004", "DE-BOT-001", "DE-MD-001",
                     "DE-TYP-001", "DE-STR-001", "DE-STR-003", "DE-STAT-001", "DE-FMT-001",
                     "DE-TYP-004", "DE-PHR-003"):
        assert expected in ids, expected
    applied = [c for c in changes if c.status == "angewendet"]
    assert len(applied) == len([f for f in findings if f.selected])
    out = tmp / "out.docx"
    before = [p.text for p in ctx.model.paragraphs]
    ctx.model.save(out)
    m2 = DocumentModel(out)
    assert [p.text for p in m2.paragraphs] == before  # Text unverändert
    assert len(list(m2.doc.comments)) == len(applied)
    # zweiter Lauf: alles bereits kommentiert -> nichts vorausgewählt
    ctx2 = TaskContext(m2, ctx.config)
    again = task.analyze(ctx2, Scope.document(m2), opts)
    assert again and not any(f.selected for f in again)
