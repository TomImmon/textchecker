"""Pfade der Anwendung (funktioniert sowohl aus dem Quellcode als auch als PyInstaller-EXE)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Ordner, in dem die Anwendung liegt (bei der EXE: Ordner der EXE)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def package_dir() -> Path:
    return Path(__file__).resolve().parent


def default_config_dir() -> Path:
    return package_dir() / "default_config"


def config_dir() -> Path:
    """Benutzer-Konfiguration. Fehlende Dateien werden aus den Standardwerten ergänzt."""
    d = app_root() / "config"
    d.mkdir(parents=True, exist_ok=True)
    for f in default_config_dir().glob("*.yaml"):
        target = d / f.name
        if not target.exists():
            shutil.copyfile(f, target)
    return d


def plugins_dir() -> Path:
    """Ordner für nachgerüstete Aufgaben (*.py), die nicht im Paket enthalten sind."""
    return app_root() / "plugins"
