"""Start: python -m textchecker [datei.docx]

Diagnose: TextChecker.exe --selftest datei.docx
    Lädt alle Aufgaben, analysiert das Dokument mit jeder Aufgabe und schreibt das Ergebnis nach
    <datei>.selftest.json (für die Prüfung der EXE ohne Konsole).
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path


def selftest(doc: Path) -> int:
    result: dict = {"python": sys.version, "frozen": bool(getattr(sys, "frozen", False))}
    try:
        from PySide6.QtWidgets import QApplication

        from textchecker import paths
        from textchecker.core.config import AppConfig
        from textchecker.core.document_model import DocumentModel
        from textchecker.core.registry import discover_tasks
        from textchecker.core.scope import Scope
        from textchecker.core.task_base import TaskContext
        from textchecker.gui.main_window import MainWindow

        app = QApplication.instance() or QApplication(sys.argv[:1])
        result["german_qt_translation"] = setup_app(app)
        result["icon"] = (paths.package_dir() / "assets" / "textchecker.ico").exists()
        tasks, errors = discover_tasks()
        result.update(app_root=str(paths.app_root()), config_dir=str(paths.config_dir()),
                      tasks=[t.id for t in tasks], task_errors=errors, findings={})
        model = DocumentModel(doc)
        ctx = TaskContext(model, AppConfig())
        for t in tasks:
            opts = {o.key: o.default for o in t.options(ctx)}
            result["findings"][t.id] = len(t.analyze(ctx, Scope.document(model), opts))
        win = MainWindow()
        win.open_file(doc)
        app.processEvents()
        result["gui"] = "ok"
        win.close()
        result["ok"] = not errors
    except Exception:  # noqa: BLE001
        result["ok"] = False
        result["error"] = traceback.format_exc()
    out = doc.with_suffix(".selftest.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result.get("ok") else 1


def setup_app(app) -> bool:
    """Symbol, Stil und deutsche Qt-Übersetzung (Ja/Nein/Abbrechen …). Liefert: Übersetzung geladen?"""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    from PySide6.QtGui import QIcon

    from textchecker import paths

    app.setApplicationName("TextChecker")
    app.setStyle("Fusion")
    icon = paths.package_dir() / "assets" / "textchecker.ico"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    tr = QTranslator(app)
    ok = tr.load(QLocale(QLocale.German, QLocale.Germany), "qtbase", "_",
                 QLibraryInfo.path(QLibraryInfo.TranslationsPath))
    if ok:
        app.installTranslator(tr)
    return ok


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["--selftest"] and len(args) > 1:
        return selftest(Path(args[1]).resolve())

    from PySide6.QtWidgets import QApplication

    from textchecker.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    setup_app(app)
    win = MainWindow()
    win.show()
    docs = [a for a in args if a.lower().endswith(".docx")]
    if docs:
        win.open_file(Path(docs[0]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
