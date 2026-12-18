"""Laden und Speichern der YAML-Konfiguration."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import yaml

from textchecker import paths


def parse_codepoint(value: Any) -> int:
    """Akzeptiert 'U+200B', '0x200B', '200B', eine Zahl oder ein einzelnes Zeichen."""
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if len(s) == 1:
        return ord(s)
    up = s.upper()
    for prefix in ("U+", "0X", "\\U", "\\X"):
        if up.startswith(prefix):
            up = up[len(prefix):]
            break
    return int(up, 16)


def format_codepoint(cp: int) -> str:
    return f"U+{cp:04X}"


def decode_escapes(s: str) -> str:
    """Ersatztext: 'U+0020' oder '\\u0020' wird in das Zeichen umgewandelt, sonst wörtlich."""
    if s is None:
        return ""
    t = str(s)
    if t.upper().startswith("U+"):
        try:
            return "".join(chr(parse_codepoint(p)) for p in t.split())
        except ValueError:
            return t
    if "\\u" in t:
        try:
            return t.encode("latin-1", "backslashreplace").decode("unicode_escape")
        except Exception:  # noqa: BLE001
            return t
    return t


class AppConfig:
    """Alle *.yaml-Dateien im Konfigurationsordner, nach Dateiname abrufbar."""

    def __init__(self, cfg_dir: Path | None = None):
        self.dir = Path(cfg_dir) if cfg_dir else paths.config_dir()
        self._cache: dict[str, dict] = {}

    def path(self, name: str) -> Path:
        return self.dir / name

    def get(self, name: str) -> dict:
        if name not in self._cache:
            p = self.path(name)
            if not p.exists():
                default = paths.default_config_dir() / name
                if default.exists():
                    shutil.copyfile(default, p)
            data = {}
            if p.exists():
                with open(p, encoding="utf-8") as fh:
                    data = yaml.safe_load(fh) or {}
            self._cache[name] = data
        return self._cache[name]

    def read_text(self, name: str) -> str:
        self.get(name)
        p = self.path(name)
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def write_text(self, name: str, text: str) -> None:
        """Speichert YAML-Text (wird vorher geparst – wirft bei Syntaxfehlern)."""
        data = yaml.safe_load(text) or {}
        self.path(name).write_text(text, encoding="utf-8")
        self._cache[name] = data

    def save(self, name: str, data: dict, header: str = "") -> None:
        text = header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120)
        self.path(name).write_text(text, encoding="utf-8")
        self._cache[name] = data

    def restore_default(self, name: str) -> None:
        shutil.copyfile(paths.default_config_dir() / name, self.path(name))
        self._cache.pop(name, None)

    def reload(self) -> None:
        self._cache.clear()

    # bequeme Zugriffe
    @property
    def app(self) -> dict:
        return self.get("app.yaml")

    @property
    def author(self) -> str:
        return str(self.app.get("author", "KI-Check"))

    @property
    def initials(self) -> str:
        return str(self.app.get("initials", "KI"))
