"""Hauptfenster: Kapitelbaum · Dokumentansicht · Aufgaben/Funde · Protokoll."""
from __future__ import annotations

import html
import os
import shutil
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QRadioButton, QSpinBox,
    QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from textchecker import __version__
from textchecker.core.changelog import ChangeLogger, capture_context, visible
from textchecker.core.config import AppConfig
from textchecker.core.document_model import DocumentModel
from textchecker.core.registry import discover_tasks
from textchecker.core.scope import Scope
from textchecker.core.task_base import SEVERITY_LABEL, Change, Finding, Option, Task, TaskContext

from .config_dialog import ConfigDialog
from .document_view import DocumentView

ROLE = Qt.UserRole


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig | None = None):
        super().__init__()
        self.config = config or AppConfig()
        self.logger = ChangeLogger(self.config)
        self.tasks, errors = discover_tasks()
        self.model: DocumentModel | None = None
        self.dirty = False
        self.findings: list[Finding] = []
        self.analysis: tuple[Task, Scope, dict] | None = None
        self._option_widgets: dict[str, QWidget] = {}
        self._filling = False

        self.setWindowTitle("TextChecker")
        self.resize(1500, 900)
        self.setAcceptDrops(True)
        self._build_ui()
        self._build_menu()
        self._on_task_changed()
        self._update_state()
        for e in errors:
            self.log(f"⚠ Aufgabe konnte nicht geladen werden: {e}", error=True)
        self.log(f"TextChecker {__version__} – {len(self.tasks)} Aufgabe(n) geladen: "
                 + ", ".join(t.name for t in self.tasks))

    # ================================================================ Aufbau
    def _build_ui(self) -> None:
        # --- links: Kapitel
        self.chapter_tree = QTreeWidget()
        self.chapter_tree.setHeaderLabel("Kapitel")
        self.chapter_tree.itemClicked.connect(self._on_chapter_clicked)

        # --- Mitte: Dokument
        self.view = DocumentView()
        self.view.selectionChanged.connect(self._on_selection_changed)

        # --- rechts: Bereich, Aufgabe, Funde
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 0, 0, 0)

        scope_box = QGroupBox("Bereich")
        sl = QVBoxLayout(scope_box)
        self.rb_doc = QRadioButton("Ganzes Dokument")
        self.rb_chap = QRadioButton("Kapitel (links auswählen)")
        self.rb_sel = QRadioButton("Markierter Abschnitt (mit der Maus im Text markieren)")
        self.rb_doc.setChecked(True)
        self.scope_group = QButtonGroup(self)
        for i, rb in enumerate((self.rb_doc, self.rb_chap, self.rb_sel)):
            self.scope_group.addButton(rb, i)
            sl.addWidget(rb)
        self.scope_label = QLabel()
        self.scope_label.setWordWrap(True)
        self.scope_label.setStyleSheet("color:#555")
        sl.addWidget(self.scope_label)
        self.scope_group.idToggled.connect(lambda *_: self._update_scope_label())
        rl.addWidget(scope_box)

        task_box = QGroupBox("Aufgabe")
        tl = QVBoxLayout(task_box)
        self.task_combo = QComboBox()
        for t in self.tasks:
            self.task_combo.addItem(t.name, t.id)
        self.task_combo.currentIndexChanged.connect(self._on_task_changed)
        tl.addWidget(self.task_combo)
        self.task_desc = QLabel()
        self.task_desc.setWordWrap(True)
        self.task_desc.setStyleSheet("color:#555")
        tl.addWidget(self.task_desc)
        self.options_form = QFormLayout()
        tl.addLayout(self.options_form)
        self.btn_analyze = QPushButton("🔍 Analysieren")
        self.btn_analyze.clicked.connect(self.analyze)
        tl.addWidget(self.btn_analyze)
        rl.addWidget(task_box)

        find_box = QGroupBox("Funde")
        fl = QVBoxLayout(find_box)
        self.find_tree = QTreeWidget()
        self.find_tree.setHeaderLabels(["Fund", "Ort", "Aktion", "Gewicht"])
        self.find_tree.setRootIsDecorated(False)
        self.find_tree.setColumnWidth(0, 240)
        self.find_tree.setColumnWidth(1, 170)
        self.find_tree.setColumnWidth(2, 110)
        self.find_tree.itemChanged.connect(self._on_finding_checked)
        self.find_tree.currentItemChanged.connect(self._on_finding_selected)
        fl.addWidget(self.find_tree, 3)
        row = QHBoxLayout()
        b_all, b_none = QPushButton("Alle"), QPushButton("Keine")
        b_all.clicked.connect(lambda: self._check_all(True))
        b_none.clicked.connect(lambda: self._check_all(False))
        self.find_count = QLabel()
        row.addWidget(b_all)
        row.addWidget(b_none)
        row.addWidget(self.find_count, 1)
        fl.addLayout(row)
        self.detail = QTextBrowser()
        self.detail.setMaximumHeight(200)
        fl.addWidget(self.detail, 1)
        self.btn_apply = QPushButton()
        self.btn_apply.setStyleSheet("font-weight:bold; padding:6px")
        self.btn_apply.clicked.connect(self.apply)
        fl.addWidget(self.btn_apply)
        rl.addWidget(find_box, 1)

        # --- unten: Protokoll
        self.log_view = QTextBrowser()
        self.log_view.setOpenExternalLinks(False)
        self.log_view.anchorClicked.connect(QDesktopServices.openUrl)
        self.log_view.setOpenLinks(False)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(self.chapter_tree)
        top.addWidget(self.view)
        top.addWidget(right)
        top.setSizes([250, 750, 500])
        main = QSplitter(Qt.Vertical)
        main.addWidget(top)
        main.addWidget(self.log_view)
        main.setSizes([720, 160])
        self.setCentralWidget(main)

    def _build_menu(self) -> None:
        m = self.menuBar().addMenu("&Datei")
        self.act_open = QAction("Öffnen …", self, shortcut=QKeySequence.Open, triggered=self.open_dialog)
        self.act_save = QAction("Speichern unter …", self, shortcut=QKeySequence.SaveAs,
                                triggered=self.save_as)
        self.act_word = QAction("Gespeicherte Datei in Word öffnen", self, triggered=self._open_in_word)
        self.act_logs = QAction("Protokollordner öffnen", self, triggered=self._open_logs)
        for a in (self.act_open, self.act_save, self.act_word, self.act_logs):
            m.addAction(a)
        m.addSeparator()
        m.addAction(QAction("Beenden", self, shortcut=QKeySequence.Quit, triggered=self.close))
        c = self.menuBar().addMenu("&Konfiguration")
        c.addAction(QAction("Einstellungen …", self, triggered=self._open_config))
        c.addAction(QAction("Konfigurationsordner öffnen", self,
                            triggered=lambda: self._open_path(self.config.dir)))
        h = self.menuBar().addMenu("&Hilfe")
        h.addAction(QAction("Über", self, triggered=self._about))
        tb = self.addToolBar("Werkzeuge")
        tb.setMovable(False)
        tb.addAction(self.act_open)
        tb.addAction(self.act_save)
        tb.addSeparator()
        tb.addAction(QAction("Konfiguration", self, triggered=self._open_config))
        tb.addAction(self.act_logs)
        self._last_saved: Path | None = None

    # ============================================================= Helfer
    @property
    def task(self) -> Task | None:
        i = self.task_combo.currentIndex()
        return self.tasks[i] if 0 <= i < len(self.tasks) else None

    def ctx(self) -> TaskContext:
        return TaskContext(self.model, self.config)

    def log(self, msg: str, error: bool = False, link: Path | None = None) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        color = "#b00020" if error else "#222"
        extra = ""
        if link:
            extra = (f" – <a href='{QUrl.fromLocalFile(str(link.with_suffix('.html'))).toString()}'>"
                     f"Protokoll öffnen</a>")
        self.log_view.append(f"<span style='color:#888'>{ts}</span> "
                             f"<span style='color:{color}'>{html.escape(msg)}</span>{extra}")

    def _update_state(self) -> None:
        has = self.model is not None
        self.btn_analyze.setEnabled(has and self.task is not None)
        self.act_save.setEnabled(has)
        self.act_word.setEnabled(self._last_saved is not None)
        sel = [f for f in self.findings if f.selected]
        self.btn_apply.setEnabled(has and bool(self.findings))
        t = self.task
        self.btn_apply.setText(f"✔ {t.apply_label if t else 'Anwenden'} ({len(sel)})")
        self.find_count.setText(f"{len(sel)} von {len(self.findings)} ausgewählt"
                                if self.findings else "")
        name = self.model.path.name if has else ""
        self.setWindowTitle(f"TextChecker – {name}{' *' if self.dirty else ''}" if has else "TextChecker")
        self._update_scope_label()

    # =========================================================== Dokument
    def dragEnterEvent(self, e):  # noqa: N802
        if any(u.toLocalFile().lower().endswith(".docx") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):  # noqa: N802
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".docx"):
                self.open_file(Path(u.toLocalFile()))
                break

    def open_dialog(self) -> None:
        start = str(self.model.path.parent) if self.model else ""
        fn, _ = QFileDialog.getOpenFileName(self, "Word-Dokument öffnen", start, "Word-Dokumente (*.docx)")
        if fn:
            self.open_file(Path(fn))

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        r = QMessageBox.question(
            self, "Ungespeicherte Änderungen",
            "Das Dokument wurde geändert, aber noch nicht gespeichert. Jetzt speichern?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_as()
        if r == QMessageBox.Discard:
            self.logger.reset()
            return True
        return False

    def open_file(self, path: Path) -> None:
        if not self._confirm_discard():
            return
        if path.name.startswith("~$"):
            QMessageBox.warning(self, "Öffnen", "Das ist eine Word-Sperrdatei, nicht das Dokument.")
            return
        try:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            model = DocumentModel(path)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Fehler beim Öffnen", f"{path}\n\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        self.model = model
        self.dirty = False
        self._last_saved = None
        self._clear_findings()
        self.view.set_model(model)
        self._fill_chapters()
        self.rb_doc.setChecked(True)
        words = model.word_count(range(len(model.paragraphs)))
        self.log(f"Geöffnet: {path} ({len(model.paragraphs)} Absätze, {len(model.chapters)} Kapitel, "
                 f"{words} Wörter)")
        self._update_state()

    def _fill_chapters(self) -> None:
        self.chapter_tree.clear()
        items: dict[int, QTreeWidgetItem] = {}
        for ch in self.model.chapters:
            parent = items.get(ch.parent) if ch.parent is not None else None
            it = QTreeWidgetItem([ch.title])
            it.setData(0, ROLE, ch.index)
            (parent.addChild(it) if parent else self.chapter_tree.addTopLevelItem(it))
            items[ch.index] = it
        self.chapter_tree.expandAll()

    def save_as(self) -> bool:
        if self.model is None:
            return False
        suffix = str(self.config.app.get("output_suffix", "_checked"))
        stem = self.model.path.stem
        default = self.model.path.with_name(stem if stem.endswith(suffix) else stem + suffix).with_suffix(".docx")
        fn, _ = QFileDialog.getSaveFileName(self, "Speichern unter", str(default), "Word-Dokumente (*.docx)")
        if not fn:
            return False
        out = Path(fn)
        try:
            if out.exists():
                backup = out.with_name(f"{out.stem}_backup_{datetime.now():%Y%m%d_%H%M%S}{out.suffix}")
                shutil.copyfile(out, backup)
                self.log(f"Sicherungskopie der bestehenden Datei: {backup.name}")
            digest = self.model.save(out)
        except PermissionError:
            QMessageBox.critical(self, "Speichern fehlgeschlagen",
                                 f"{out}\n\nDie Datei ist vermutlich in Word geöffnet. Bitte dort schließen.")
            return False
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Speichern fehlgeschlagen", f"{out}\n\n{exc}")
            return False
        n = len(self.logger.session_logs)
        self.logger.mark_saved(out, digest)
        self.model.path, self.model.source_hash = out, digest
        self.dirty = False
        self._last_saved = out
        self.log(f"Gespeichert: {out} (SHA-256 {digest[:12]}…); {n} Protokoll(e) aktualisiert")
        self._update_state()
        return True

    def closeEvent(self, e):  # noqa: N802
        if self._confirm_discard():
            e.accept()
        else:
            e.ignore()

    # ============================================================== Bereich
    def _on_chapter_clicked(self, item: QTreeWidgetItem) -> None:
        ch = self.model.chapters[item.data(0, ROLE)]
        self.rb_chap.setChecked(True)
        self.view.scroll_to_paragraph(ch.para_index)
        self._update_scope_label()

    def _on_selection_changed(self) -> None:
        if self.view.textCursor().hasSelection() and self.view.hasFocus():
            self.rb_sel.setChecked(True)
        self._update_scope_label()

    def current_scope(self) -> Scope | None:
        if self.model is None:
            return None
        if self.rb_chap.isChecked():
            it = self.chapter_tree.currentItem()
            if it is None:
                return None
            return Scope.chapter(self.model, self.model.chapters[it.data(0, ROLE)])
        if self.rb_sel.isChecked():
            return Scope.selection(self.model, self.view.selection_ranges())
        return Scope.document(self.model)

    def _update_scope_label(self) -> None:
        if self.model is None:
            self.scope_label.setText("Kein Dokument geöffnet.")
            return
        sc = self.current_scope()
        if sc is None:
            self.scope_label.setText("⚠ Bitte links ein Kapitel auswählen.")
        elif sc.is_empty:
            self.scope_label.setText("⚠ Bitte im Text einen Abschnitt mit der Maus markieren.")
        else:
            paras = sc.paragraphs()
            words = self.model.word_count(paras) if sc.kind != "selection" else sum(
                len(self.model.paragraphs[r.para].text[r.start:r.end].split()) for r in sc.ranges)
            self.scope_label.setText(f"{sc.label}: Absätze {paras[0] + 1}–{paras[-1] + 1}, ca. {words} Wörter")

    # ============================================================== Aufgabe
    def _on_task_changed(self) -> None:
        self._clear_findings()
        while self.options_form.rowCount():
            self.options_form.removeRow(0)
        self._option_widgets.clear()
        t = self.task
        if t is None:
            return
        self.task_desc.setText(t.description)
        for opt in t.options(TaskContext(self.model, self.config)):
            w = self._make_option_widget(opt)
            self._option_widgets[opt.key] = w
            if opt.type == "bool":
                self.options_form.addRow(w)
            else:
                self.options_form.addRow(opt.label, w)
        self._update_state()

    @staticmethod
    def _make_option_widget(opt: Option) -> QWidget:
        if opt.type == "bool":
            w = QCheckBox(opt.label)
            w.setChecked(bool(opt.default))
        elif opt.type == "choice":
            w = QComboBox()
            for val, label in opt.choices or []:
                w.addItem(label, val)
            w.setCurrentIndex(max(0, w.findData(opt.default)))
        elif opt.type == "int":
            w = QSpinBox()
            w.setRange(-10**6, 10**6)
            w.setValue(int(opt.default or 0))
        else:
            w = QLineEdit(str(opt.default or ""))
        w.setToolTip(opt.help)
        return w

    def options(self) -> dict:
        out = {}
        for key, w in self._option_widgets.items():
            if isinstance(w, QCheckBox):
                out[key] = w.isChecked()
            elif isinstance(w, QComboBox):
                out[key] = w.currentData()
            elif isinstance(w, QSpinBox):
                out[key] = w.value()
            else:
                out[key] = w.text()
        return out

    def analyze(self) -> None:
        t, scope = self.task, self.current_scope()
        if t is None or self.model is None:
            return
        if scope is None or scope.is_empty:
            QMessageBox.information(self, "Bereich", "Bitte zuerst einen gültigen Bereich wählen "
                                    "(Kapitel links anklicken bzw. Text mit der Maus markieren).")
            return
        opts = self.options()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            findings = t.analyze(self.ctx(), scope, opts)
            capture_context(self.model, findings)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self.log(f"Fehler bei der Analyse: {exc}", error=True)
            QMessageBox.critical(self, "Analyse fehlgeschlagen", f"{exc}\n\n{traceback.format_exc(limit=3)}")
            return
        QApplication.restoreOverrideCursor()
        self.findings = findings
        self.analysis = (t, scope, opts)
        self._fill_findings()
        self.view.set_findings(findings)
        pre = sum(f.selected for f in findings)
        self.log(f"{t.name} · {scope.label}: {len(findings)} Fund(e), davon {pre} vorausgewählt")
        if not findings:
            self.detail.setHtml("<p>✅ Keine Funde im gewählten Bereich.</p>")
        self._update_state()

    def _fill_findings(self) -> None:
        self._filling = True
        self.find_tree.clear()
        t = self.task
        for f in self.findings:
            it = QTreeWidgetItem([f.title, f.location, t.action_label(f),
                                  SEVERITY_LABEL.get(f.severity, str(f.severity))])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if f.selected else Qt.Unchecked)
            it.setData(0, ROLE, f.id)
            it.setToolTip(0, f.message)
            it.setToolTip(1, f.location)
            self.find_tree.addTopLevelItem(it)
        self._filling = False

    def _finding(self, item: QTreeWidgetItem | None) -> Finding | None:
        if item is None:
            return None
        fid = item.data(0, ROLE)
        return next((f for f in self.findings if f.id == fid), None)

    def _on_finding_checked(self, item: QTreeWidgetItem, col: int) -> None:
        if self._filling or col != 0:
            return
        f = self._finding(item)
        if f:
            f.selected = item.checkState(0) == Qt.Checked
            self.view.set_findings(self.findings)
            self._update_state()

    def _on_finding_selected(self, item: QTreeWidgetItem | None, _prev=None) -> None:
        f = self._finding(item)
        if f is None:
            return
        self.view.show_finding(f)
        e = html.escape
        ctx_html = ""
        if f.para is not None:
            ctx_html = (f"<p style='font-family:Consolas'>…{e(visible(f.data.get('context_before', '')))}"
                        f"<b style='background:#ffd59e'>{e(visible(f.text))}</b>"
                        f"{e(visible(f.data.get('context_after', '')))}…</p>")
        else:
            ctx_html = f"<p style='font-family:Consolas'>{e(f.text)}</p>"
        self.detail.setHtml(
            f"<b>{e(f.title)}</b> <span style='color:#777'>[{e(f.rule_id)}]</span><br>"
            f"<small>{e(f.location)}</small><p>{e(f.message).replace(chr(10), '<br>')}</p>{ctx_html}")

    def _check_all(self, state: bool) -> None:
        self._filling = True
        for i in range(self.find_tree.topLevelItemCount()):
            self.find_tree.topLevelItem(i).setCheckState(0, Qt.Checked if state else Qt.Unchecked)
        self._filling = False
        for f in self.findings:
            f.selected = state
        self.view.set_findings(self.findings)
        self._update_state()

    def _clear_findings(self) -> None:
        self.findings = []
        self.analysis = None
        self.find_tree.clear()
        self.detail.clear()
        self.view.set_findings([])

    # ============================================================ Anwenden
    def apply(self) -> None:
        if not self.analysis or self.model is None:
            return
        task, scope, opts = self.analysis
        sel = [f for f in self.findings if f.selected]
        modifies = task.modifies(opts)
        verb = "ändern den Text" if modifies else "fügen Kommentare ein (Text bleibt unverändert)"
        if sel:
            msg = (f"{len(sel)} von {len(self.findings)} Fund(en) anwenden?\n\n"
                   f"Die Änderungen {verb}. Nicht ausgewählte Funde werden als „abgelehnt“ protokolliert.")
            if modifies and opts.get("tracked"):
                msg += "\n\nDie Änderungen erfolgen als Word-Änderungsverfolgung."
        else:
            msg = "Kein Fund ausgewählt. Nur das Protokoll (alle Funde abgelehnt) schreiben?"
        if QMessageBox.question(self, task.name, msg) != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            summary = task.summary(self.ctx(), scope, self.findings)
            changes = task.apply(self.ctx(), sel, opts) if sel else []
            changes += [Change(f, "abgelehnt", "vom Benutzer nicht ausgewählt")
                        for f in self.findings if not f.selected]
            order = {f.id: i for i, f in enumerate(self.findings)}
            changes.sort(key=lambda c: order.get(c.finding.id, 0))
            log_path = self.logger.write(self.model, task, scope, opts, self.findings, changes, summary)
            self.model.refresh()
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self.log(f"Fehler beim Anwenden: {exc}", error=True)
            QMessageBox.critical(self, "Fehler", f"{exc}\n\n{traceback.format_exc(limit=4)}")
            return
        QApplication.restoreOverrideCursor()
        counts: dict[str, int] = {}
        for c in changes:
            counts[c.status] = counts.get(c.status, 0) + 1
        if counts.get("angewendet"):
            self.dirty = True
        self._clear_findings()
        self.view.render()
        self._fill_chapters()
        self.log(f"{task.name}: " + ", ".join(f"{v} {k}" for k, v in counts.items())
                 + ("  – Dokument noch nicht gespeichert" if self.dirty else ""),
                 error=bool(counts.get("fehler")), link=log_path)
        self._update_state()

    # ================================================================ Sonstiges
    def _open_config(self) -> None:
        dlg = ConfigDialog(self.config, self.tasks, self)
        if dlg.exec():
            self.config.reload()
            self.log("Konfiguration gespeichert.")
            self._on_task_changed()

    def _open_logs(self) -> None:
        if self.model is None:
            QMessageBox.information(self, "Protokolle", "Protokolle liegen im Ordner „logs“ neben dem Dokument.")
            return
        self._open_path(self.logger.log_dir(self.model))

    def _open_in_word(self) -> None:
        if self._last_saved:
            self._open_path(self._last_saved)

    @staticmethod
    def _open_path(p: Path) -> None:
        if hasattr(os, "startfile"):
            os.startfile(str(p))  # noqa: S606
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _about(self) -> None:
        QMessageBox.about(self, "Über TextChecker",
                          f"<b>TextChecker {__version__}</b><p>Modulare Prüfaufgaben für Word-Dokumente.</p>"
                          f"<p>Aufgaben: {', '.join(html.escape(t.name) for t in self.tasks)}</p>"
                          f"<p>Konfiguration: {html.escape(str(self.config.dir))}</p>")
