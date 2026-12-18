"""Konfigurationsdialog: Tabelle für unsichtbare Zeichen + YAML-Editoren für alle anderen Dateien."""
from __future__ import annotations

import re
import unicodedata

import yaml
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from textchecker.core.config import AppConfig, decode_escapes, format_codepoint, parse_codepoint
from textchecker.core.task_base import Task

INVISIBLE = "invisible_chars.yaml"
Qt_Checked = Qt.CheckState.Checked
Qt_Unchecked = Qt.CheckState.Unchecked
INVISIBLE_HEADER = """# Konfiguration "KI-Check simpel": unsichtbare bzw. verdächtige Zeichen
# (gespeichert über den Konfigurationsdialog von TextChecker)
# action: remove | replace | report_only (= melden, nicht vorausgewählt)
# replacement: Ersatztext für 'replace', z.B. "U+0020"

"""
ACTIONS = [("remove", "entfernen"), ("replace", "ersetzen"), ("report_only", "nur melden")]


def _chars_to_text(g: dict) -> str:
    parts = [format_codepoint(parse_codepoint(c)) for c in g.get("codepoints") or []]
    parts += [f"{format_codepoint(parse_codepoint(a))}-{format_codepoint(parse_codepoint(b))}"
              for a, b in g.get("ranges") or []]
    return ", ".join(parts)


def _text_to_chars(text: str) -> tuple[list[str], list[list[str]]]:
    cps, ranges = [], []
    for tok in re.split(r"[,;\s]+", text.strip()):
        if not tok:
            continue
        if re.fullmatch(r"[^-–]+[-–][^-–]+", tok) and len(tok) > 2:
            a, b = re.split(r"[-–]", tok)
            ranges.append([format_codepoint(parse_codepoint(a)), format_codepoint(parse_codepoint(b))])
        else:
            cps.append(format_codepoint(parse_codepoint(tok)))
    return cps, ranges


class InvisibleCharsTab(QWidget):
    COLS = ["Aktiv", "Name", "Zeichen (U+XXXX, Bereiche A-B)", "Aktion", "Ersatz", "Hinweis"]

    def __init__(self, config: AppConfig):
        super().__init__()
        self.config = config
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Welche Zeichen gelten als unsichtbar/verdächtig? „nur melden“ = wird angezeigt, aber nicht "
            "vorausgewählt. Ersatz z.B. <code>U+0020</code> für ein normales Leerzeichen."))
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        lay.addWidget(self.table, 1)
        btns = QHBoxLayout()
        add, rem = QPushButton("+ Gruppe"), QPushButton("− Entfernen")
        add.clicked.connect(lambda: self._add_row({"enabled": True, "action": "remove"}))
        rem.clicked.connect(self._remove_rows)
        self.preview = QLabel()
        btns.addWidget(add)
        btns.addWidget(rem)
        btns.addWidget(self.preview, 1)
        lay.addLayout(btns)
        self.table.currentCellChanged.connect(lambda *_: self._update_preview())

        row = QHBoxLayout()
        hid = QGroupBox("Unsichtbar formatierter Text")
        hf = QFormLayout(hid)
        self.h_enabled, self.h_vanish, self.h_white = QCheckBox("prüfen"), QCheckBox(), QCheckBox()
        self.h_size = QDoubleSpinBox()
        self.h_size.setRange(0, 10)
        self.h_size.setSingleStep(0.5)
        self.h_action = QComboBox()
        self.h_action.addItem("nur melden", "report_only")
        self.h_action.addItem("entfernen (vorausgewählt)", "remove")
        hf.addRow(self.h_enabled)
        hf.addRow("Ausgeblendeter Text", self.h_vanish)
        hf.addRow("Weiße Schrift", self.h_white)
        hf.addRow("Max. Schriftgröße (pt, 0=aus)", self.h_size)
        hf.addRow("Aktion", self.h_action)
        meta = QGroupBox("Dokumenteigenschaften")
        mf = QFormLayout(meta)
        self.m_enabled = QCheckBox("prüfen")
        self.m_action = QComboBox()
        self.m_action.addItem("nur melden", "report_only")
        self.m_action.addItem("Feld leeren (vorausgewählt)", "clear")
        self.m_patterns = QPlainTextEdit()
        self.m_patterns.setFixedHeight(90)
        mf.addRow(self.m_enabled)
        mf.addRow("Aktion", self.m_action)
        mf.addRow("Suchmuster (je Zeile, Regex)", self.m_patterns)
        row.addWidget(hid)
        row.addWidget(meta, 1)
        lay.addLayout(row)
        self.load()

    def load(self) -> None:
        data = self.config.get(INVISIBLE)
        self.table.setRowCount(0)
        for g in data.get("groups") or []:
            self._add_row(g)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, 260)
        self.table.setColumnWidth(1, 220)
        h = data.get("hidden_formatting") or {}
        self.h_enabled.setChecked(bool(h.get("enabled", True)))
        self.h_vanish.setChecked(bool(h.get("check_vanish", True)))
        self.h_white.setChecked(bool(h.get("check_white_font", True)))
        self.h_size.setValue(float(h.get("max_font_size_pt", 2) or 0))
        self.h_action.setCurrentIndex(max(0, self.h_action.findData(h.get("action", "report_only"))))
        m = data.get("metadata") or {}
        self.m_enabled.setChecked(bool(m.get("enabled", True)))
        self.m_action.setCurrentIndex(max(0, self.m_action.findData(m.get("action", "report_only"))))
        self.m_patterns.setPlainText("\n".join(m.get("patterns") or []))
        self._fields = m.get("fields") or []

    def _add_row(self, g: dict) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        chk = QTableWidgetItem()
        chk.setCheckState(Qt_Checked if g.get("enabled", True) else Qt_Unchecked)
        self.table.setItem(r, 0, chk)
        self.table.setItem(r, 1, QTableWidgetItem(str(g.get("name", ""))))
        self.table.setItem(r, 2, QTableWidgetItem(_chars_to_text(g)))
        combo = QComboBox()
        for key, label in ACTIONS:
            combo.addItem(label, key)
        combo.setCurrentIndex(max(0, combo.findData(g.get("action", "remove"))))
        self.table.setCellWidget(r, 3, combo)
        self.table.setItem(r, 4, QTableWidgetItem(str(g.get("replacement", "") or "")))
        self.table.setItem(r, 5, QTableWidgetItem(str(g.get("note", "") or "")))

    def _remove_rows(self) -> None:
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def _update_preview(self) -> None:
        r = self.table.currentRow()
        if r < 0:
            return
        try:
            cps, ranges = _text_to_chars(self.table.item(r, 2).text())
            names = [f"{c} {unicodedata.name(chr(parse_codepoint(c)), '?')}" for c in cps[:3]]
            self.preview.setText("  ·  ".join(names) + (f"  (+{len(ranges)} Bereich(e))" if ranges else ""))
        except Exception as exc:  # noqa: BLE001
            self.preview.setText(f"⚠ {exc}")

    def collect(self) -> dict:
        groups = []
        for r in range(self.table.rowCount()):
            name = self.table.item(r, 1).text().strip() or f"Gruppe {r + 1}"
            try:
                cps, ranges = _text_to_chars(self.table.item(r, 2).text())
            except ValueError as exc:
                raise ValueError(f"Zeile {r + 1} ({name}): ungültige Zeichenangabe – {exc}") from exc
            if not cps and not ranges:
                raise ValueError(f"Zeile {r + 1} ({name}): keine Zeichen angegeben.")
            g = {"name": name}
            if cps:
                g["codepoints"] = cps
            if ranges:
                g["ranges"] = ranges
            g["action"] = self.table.cellWidget(r, 3).currentData()
            repl = self.table.item(r, 4).text()
            if g["action"] == "replace" or repl:
                if g["action"] == "replace" and not decode_escapes(repl):
                    raise ValueError(f"Zeile {r + 1} ({name}): Aktion 'ersetzen' braucht einen Ersatz.")
                g["replacement"] = repl
            g["enabled"] = self.table.item(r, 0).checkState() == Qt_Checked
            note = self.table.item(r, 5).text().strip()
            if note:
                g["note"] = note
            groups.append(g)
        patterns = [p for p in self.m_patterns.toPlainText().splitlines() if p.strip()]
        for p in patterns:
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(f"Metadaten-Muster {p!r}: {exc}") from exc
        return {
            "groups": groups,
            "hidden_formatting": {
                "enabled": self.h_enabled.isChecked(), "check_vanish": self.h_vanish.isChecked(),
                "check_white_font": self.h_white.isChecked(),
                "max_font_size_pt": self.h_size.value(), "action": self.h_action.currentData()},
            "metadata": {"enabled": self.m_enabled.isChecked(), "fields": self._fields,
                         "patterns": patterns, "action": self.m_action.currentData()},
        }


class YamlTab(QWidget):
    def __init__(self, config: AppConfig, name: str):
        super().__init__()
        self.config, self.name = config, name
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Datei: {config.path(name)}  –  Erklärungen stehen als Kommentare (#) in der Datei."))
        self.edit = QPlainTextEdit()
        self.edit.setFont(QFont("Consolas", 10))
        self.edit.setLineWrapMode(QPlainTextEdit.NoWrap)
        lay.addWidget(self.edit)
        self.load()

    def load(self) -> None:
        self.edit.setPlainText(self.config.read_text(self.name))

    def parsed(self) -> dict:
        try:
            return yaml.safe_load(self.edit.toPlainText()) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"{self.name}: YAML-Fehler – {exc}") from exc


class ConfigDialog(QDialog):
    def __init__(self, config: AppConfig, tasks: list[Task], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Konfiguration")
        self.resize(1100, 720)
        self.config, self.tasks = config, tasks
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self.inv_tab = InvisibleCharsTab(config)
        self.tabs.addTab(self.inv_tab, "Unsichtbare Zeichen")
        names = []
        for t in tasks:
            names += [n for n in t.config_files if n != INVISIBLE and n not in names]
        names.append("app.yaml")
        self.yaml_tabs = []
        for n in names:
            tab = YamlTab(config, n)
            self.yaml_tabs.append(tab)
            self.tabs.addTab(tab, n)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        reset = bb.addButton("Aktuellen Reiter auf Standard zurücksetzen", QDialogButtonBox.ResetRole)
        reset.clicked.connect(self._reset)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _validate(self, name: str, data: dict) -> None:
        for t in self.tasks:
            if name in t.config_files:
                t.validate_config(name, data)

    def _save(self) -> None:
        try:
            inv = self.inv_tab.collect()
            self._validate(INVISIBLE, inv)
            parsed = []
            for tab in self.yaml_tabs:
                data = tab.parsed()
                self._validate(tab.name, data)
                parsed.append((tab, data))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Konfiguration ungültig", str(exc))
            return
        self.config.save(INVISIBLE, inv, header=INVISIBLE_HEADER)
        for tab, _ in parsed:
            self.config.write_text(tab.name, tab.edit.toPlainText())
        self.accept()

    def _reset(self) -> None:
        w = self.tabs.currentWidget()
        name = INVISIBLE if w is self.inv_tab else w.name
        if QMessageBox.question(self, "Zurücksetzen", f"{name} auf die Standardwerte zurücksetzen?") \
                != QMessageBox.Yes:
            return
        self.config.restore_default(name)
        w.load()
