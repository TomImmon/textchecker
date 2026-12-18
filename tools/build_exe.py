"""Baut die Standalone-App als EINE EXE-Datei (läuft ohne Python-Installation).

    .venv\\Scripts\\python tools\\build_exe.py

Ergebnis:
    dist\\TextChecker.exe                     – die App (eine Datei, kann beliebig kopiert werden)
    dist\\TextChecker-<version>-win64.zip     – EXE + Plugin-Vorlage + README zum Weitergeben

Schritte: PyInstaller (tools/textchecker.spec) → Selbsttest der EXE → ZIP → Zwischendateien löschen.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from textchecker import __version__  # noqa: E402

DIST = ROOT / "dist"
BUILD = ROOT / "build"
EXE = DIST / "TextChecker.exe"


def clean() -> None:
    for p in (BUILD, DIST):
        shutil.rmtree(p, ignore_errors=True)


def run_pyinstaller() -> None:
    import PyInstaller.__main__

    PyInstaller.__main__.run([
        "--noconfirm", "--clean",
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        str(ROOT / "tools" / "textchecker.spec"),
    ])


def selftest() -> float:
    """Startet die EXE in einem leeren Ordner ohne Python im PATH; liefert die Startzeit."""
    from tests.make_sample import build

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        exe = tmp / "TextChecker.exe"  # bewusst NUR die EXE kopieren
        shutil.copyfile(EXE, exe)
        doc = build(tmp / "selftest.docx")
        path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                               if "python" not in p.lower() and ".venv" not in p.lower())
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "VIRTUAL_ENV", "QT_"))}
        env.update(PATH=path, QT_QPA_PLATFORM="offscreen")
        t0 = time.perf_counter()
        rc = subprocess.run([str(exe), "--selftest", str(doc)], env=env, timeout=300).returncode
        seconds = time.perf_counter() - t0
        report = doc.with_suffix(".selftest.json")
        print(report.read_text(encoding="utf-8") if report.exists() else "(kein Bericht)")
        if rc != 0:
            raise SystemExit(f"Selbsttest der EXE fehlgeschlagen (Exitcode {rc}).")
        if not (tmp / "config" / "app.yaml").exists():
            raise SystemExit("Selbsttest: Konfiguration wurde nicht neben der EXE angelegt.")
    return seconds


def make_zip() -> Path:
    archive = DIST / f"TextChecker-{__version__}-win64.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(EXE, "TextChecker/TextChecker.exe")
        z.write(ROOT / "README.md", "TextChecker/README.md")
        for f in (ROOT / "plugins").iterdir():
            if f.is_file():
                z.write(f, f"TextChecker/plugins/{f.name}")
    return archive


def main() -> int:
    clean()
    run_pyinstaller()
    seconds = selftest()
    archive = make_zip()
    shutil.rmtree(BUILD, ignore_errors=True)  # keine Zwischen-EXE herumliegen lassen
    print(f"\nEXE: {EXE}  ({EXE.stat().st_size / 2**20:.0f} MB, Selbsttest inkl. Start {seconds:.1f} s)")
    print(f"ZIP: {archive}  ({archive.stat().st_size / 2**20:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
