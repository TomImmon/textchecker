from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from textchecker.core.config import AppConfig  # noqa: E402
from textchecker.gui.config_dialog import ConfigDialog  # noqa: E402
from textchecker.gui.main_window import MainWindow  # noqa: E402
from textchecker.paths import default_config_dir  # noqa: E402

from .make_sample import build  # noqa: E402


@pytest.fixture()
def win(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    cfg = tmp_path / "config"
    cfg.mkdir()
    for f in default_config_dir().glob("*.yaml"):
        (cfg / f.name).write_bytes(f.read_bytes())
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    w = MainWindow(AppConfig(cfg))
    w.open_file(build(tmp_path / "beispiel.docx"))
    yield w
    w.dirty = False
    w.close()
    app.processEvents()


def test_selection_mapping_with_surrogates(win):
    m = win.model
    # Absatz 1 enthält am Ende Tag-Zeichen (außerhalb der BMP, 2 UTF-16-Einheiten je Zeichen)
    p = m.paragraphs[1]
    start = p.text.index("deutlich")
    end = len(p.text)
    view = win.view
    c = QTextCursor(view.document())
    c.setPosition(view._pos(1, start))
    c.setPosition(view._pos(1, end), QTextCursor.KeepAnchor)
    view.setTextCursor(c)
    rngs = view.selection_ranges()
    assert len(rngs) == 1 and (rngs[0].para, rngs[0].start, rngs[0].end) == (1, start, end)


def test_full_flow_selection_simple(win):
    view = win.view
    p = win.model.paragraphs[1]
    start = p.text.index("deutlich")
    c = QTextCursor(view.document())
    c.setPosition(view._pos(1, start))
    c.setPosition(view._pos(1, len(p.text)), QTextCursor.KeepAnchor)
    view.setTextCursor(c)
    win.rb_sel.setChecked(True)
    win.task_combo.setCurrentIndex(0)
    win.analyze()
    assert win.findings and all(f.para == 1 and f.start >= start for f in win.findings)
    win.find_tree.setCurrentItem(win.find_tree.topLevelItem(0))
    win.apply()
    assert win.dirty and not win.findings
    assert "\U000E0041" not in win.model.paragraphs[1].text


def test_chapter_scope_advanced(win):
    win.task_combo.setCurrentIndex(1)
    item = win.chapter_tree.topLevelItem(1)  # "Methodik"
    win.chapter_tree.setCurrentItem(item)
    win._on_chapter_clicked(item)
    assert win.rb_chap.isChecked()
    win.analyze()
    ch = win.model.chapters[1]
    assert win.findings
    assert all(ch.para_index <= f.para < ch.end_index for f in win.findings)
    n = sum(f.selected for f in win.findings)
    win.apply()
    assert len(list(win.model.doc.comments)) == n


def test_config_dialog_roundtrip(win):
    dlg = ConfigDialog(win.config, win.tasks, win)
    data = dlg.inv_tab.collect()
    assert any(g["name"] == "Unicode-Tag-Zeichen" and g["ranges"] for g in data["groups"])
    dlg._save()
    win.config.reload()
    assert win.config.get("invisible_chars.yaml")["groups"][0]["codepoints"] == ["U+200B"]
