"""Start: python -m textchecker [datei.docx]"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from textchecker.gui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("TextChecker")
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    args = [a for a in sys.argv[1:] if a.lower().endswith(".docx")]
    if args:
        win.open_file(Path(args[0]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
