"""Schnittstelle für Aufgaben (Plugins).

Eine neue Aufgabe = eine Python-Datei in ``textchecker/tasks/`` oder im Ordner
``plugins/`` neben der Anwendung mit einer Unterklasse von :class:`Task`.

Ablauf:
1. ``analyze`` liefert Funde (ändert das Dokument NICHT).
2. Der Benutzer prüft die Funde und bestätigt eine Auswahl.
3. ``apply`` setzt nur die bestätigten Funde um und liefert je Fund eine :class:`Change`.
"""
from __future__ import annotations

import itertools
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from .config import AppConfig
from .document_model import DocumentModel
from .scope import Scope

_ids = itertools.count(1)

SEVERITY_LABEL = {1: "niedrig", 2: "mittel", 3: "hoch"}


@dataclass
class Option:
    """Einstellung, die in der Oberfläche vor dem Ausführen angezeigt wird."""

    key: str
    label: str
    type: str = "bool"  # bool | choice | int | text
    default: Any = None
    choices: list[tuple[Any, str]] | None = None  # (Wert, Anzeigetext)
    help: str = ""


@dataclass
class Finding:
    task_id: str
    para: int | None  # None = nicht an einen Absatz gebunden (z.B. Metadaten)
    start: int
    end: int
    text: str  # gefundener Originaltext
    title: str  # Kurzbezeichnung für die Liste
    message: str = ""  # ausführliche Erklärung
    rule_id: str = ""
    severity: int = 2
    action: str = "comment"  # remove | replace | comment | clear_meta | report
    replacement: str = ""
    selected: bool = True  # in der Liste vorausgewählt?
    location: str = ""
    data: dict = field(default_factory=dict)
    id: int = field(default_factory=lambda: next(_ids))


@dataclass
class Change:
    finding: Finding
    status: str  # angewendet | abgelehnt | übersprungen | fehler
    detail: str = ""


@dataclass
class TaskContext:
    model: DocumentModel
    config: AppConfig


class Task(ABC):
    id: str = ""
    name: str = ""
    description: str = ""
    modifies_text: bool = False  # True: ändert Text, False: ergänzt nur (z.B. Kommentare)
    config_files: list[str] = []  # YAML-Dateien, die im Konfigurationsdialog erscheinen
    apply_label: str = "Ausgewählte anwenden"

    def options(self, ctx: TaskContext) -> list[Option]:
        return []

    @abstractmethod
    def analyze(self, ctx: TaskContext, scope: Scope, opts: dict) -> list[Finding]:
        ...

    @abstractmethod
    def apply(self, ctx: TaskContext, findings: list[Finding], opts: dict) -> list[Change]:
        ...

    def modifies(self, opts: dict) -> bool:
        """Ändert ein Lauf mit diesen Optionen den Text? (für die Sicherheitsabfrage)"""
        return self.modifies_text

    def validate_config(self, name: str, data: dict) -> None:
        """Wird vor dem Speichern einer Konfigurationsdatei aufgerufen; wirft ValueError."""

    def summary(self, ctx: TaskContext, scope: Scope, findings: list[Finding]) -> dict:
        """Zusätzliche Kennzahlen für das Protokoll (optional)."""
        return {}

    def action_label(self, f: Finding) -> str:
        return {
            "remove": "entfernen",
            "replace": f"ersetzen durch {f.replacement!r}",
            "comment": "Kommentar",
            "clear_meta": "Feld leeren",
            "report": "nur melden",
        }.get(f.action, f.action)
