# PyInstaller-Spezifikation: TextChecker als EINE EXE-Datei (enthält Python, Qt und alle Bibliotheken).
# Aufruf über tools/build_exe.py (nicht direkt).
# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 (von PyInstaller bereitgestellt)

# Von Qt mitgezogen, von TextChecker aber nicht benötigt (Quick/QML, PDF, Netzwerk,
# OpenGL-Software-Renderer, virtuelle Tastatur, fremdsprachige Übersetzungen).
EXCLUDE_BINARIES = [
    "opengl32sw.dll", "qt6quick.dll", "qt6qml.dll", "qt6qmlmeta.dll", "qt6qmlmodels.dll",
    "qt6qmlworkerscript.dll", "qt6virtualkeyboard.dll", "qt6pdf.dll", "qt6network.dll",
    "plugins/imageformats/qpdf.dll", "plugins/platforminputcontexts/", "plugins/networkinformation/",
    "plugins/tls/", "plugins/generic/",
]
KEEP_TRANSLATIONS = ("qtbase_de.qm", "qt_de.qm")


def wanted(dest: str) -> bool:
    d = dest.replace("\\", "/").lower()
    if any(d.endswith(x) or x in d for x in EXCLUDE_BINARIES):
        return False
    if "pyside6/translations/" in d and not d.endswith(KEEP_TRANSLATIONS):
        return False
    return True


a = Analysis(  # noqa: F821
    [str(ROOT / "textchecker" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=[
        (str(ROOT / "textchecker" / "default_config"), "textchecker/default_config"),
        (str(ROOT / "textchecker" / "assets"), "textchecker/assets"),
    ],
    hiddenimports=collect_submodules("textchecker.tasks"),
    excludes=["tkinter", "pytest", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if wanted(b[0])]
a.datas = [d for d in a.datas if wanted(d[0])]

pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="TextChecker",
    icon=str(ROOT / "textchecker" / "assets" / "textchecker.ico"),
    console=False,
    upx=False,
    runtime_tmpdir=None,
)
