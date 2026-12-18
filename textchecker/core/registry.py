"""Findet alle Aufgaben automatisch (eingebaute + Plugins-Ordner)."""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import pkgutil
import sys
import traceback
from pathlib import Path

from textchecker import paths

from .task_base import Task


def _tasks_in_module(module) -> list[Task]:
    found = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if issubclass(obj, Task) and obj is not Task and not inspect.isabstract(obj) \
                and obj.__module__ == module.__name__ and obj.id:
            found.append(obj())
    return found


def discover_tasks() -> tuple[list[Task], list[str]]:
    """Liefert (Aufgaben, Fehlermeldungen)."""
    tasks: list[Task] = []
    errors: list[str] = []

    import textchecker.tasks as pkg
    for info in pkgutil.iter_modules(pkg.__path__):
        name = f"{pkg.__name__}.{info.name}"
        try:
            tasks.extend(_tasks_in_module(importlib.import_module(name)))
        except Exception:  # noqa: BLE001
            errors.append(f"{name}: {traceback.format_exc(limit=2)}")

    pdir: Path = paths.plugins_dir()
    if pdir.is_dir():
        for f in sorted(pdir.glob("*.py")):
            modname = f"textchecker_plugin_{f.stem}"
            try:
                spec = importlib.util.spec_from_file_location(modname, f)
                module = importlib.util.module_from_spec(spec)
                sys.modules[modname] = module
                spec.loader.exec_module(module)
                tasks.extend(_tasks_in_module(module))
            except Exception:  # noqa: BLE001
                errors.append(f"{f.name}: {traceback.format_exc(limit=2)}")

    seen, unique = set(), []
    for t in tasks:
        if t.id not in seen:
            seen.add(t.id)
            unique.append(t)
    unique.sort(key=lambda t: getattr(t, "order", 100))
    return unique, errors
