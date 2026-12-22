"""Bootstrap-Konfiguration - was gebraucht wird, bevor die Datenbank offen ist.

Datenbankpfad, Thumbnail-Cache, Logordner und Logstufe. Sie liegen im
Abschnitt `Bootstrap` des Konfigurationsspeichers, im Betrieb also unter
HKEY_CURRENT_USER\\Software\\PicPromptEditor\\Bootstrap (siehe store.py).

Frueher stand das in einer `bootstrap.json` im Anwendungsdatenverzeichnis.
Findet der Start dort noch eine und in der Registry nichts, wird sie einmal
uebernommen und in `bootstrap.json.migrated` umbenannt - die Werte gehen nicht
verloren, und ein zweiter Start liest nicht wieder die alte Datei.

Unbrauchbare Werte werden auf den Standardwert gesetzt und gemeldet, nicht
mit einem Abbruch beantwortet: ohne Bootstrap-Konfiguration koennte die
Anwendung nicht einmal starten, um den Fehler anzuzeigen.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from app.config.store import (
    SECTION_BOOTSTRAP,
    ConfigStore,
    JsonFileStore,
    RegistryStore,
    open_store,
)
from app.core.paths import (
    app_data_dir,
    default_cache_dir,
    default_db_path,
    default_log_dir,
)

#: Name der frueheren Datei; nur noch fuer die einmalige Uebernahme.
BOOTSTRAP_FILENAME = "bootstrap.json"
BOOTSTRAP_VERSION = 2

VALID_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

#: Die Felder, die im Speicher stehen. first_run ist Laufzeitwissen.
STORED_FIELDS = ("db_path", "thumbnail_cache_dir", "log_dir", "log_level", "version")


@dataclass
class BootstrapConfig:
    db_path: str = field(default_factory=lambda: str(default_db_path()))
    thumbnail_cache_dir: str = field(default_factory=lambda: str(default_cache_dir()))
    log_dir: str = field(default_factory=lambda: str(default_log_dir()))
    log_level: str = "INFO"
    version: int = BOOTSTRAP_VERSION
    first_run: bool = True

    def validated(self) -> tuple["BootstrapConfig", list[str]]:
        """Setzt unbrauchbare Werte auf Standardwerte zurueck und meldet, was korrigiert wurde."""
        notes: list[str] = []
        if not str(self.db_path).strip():
            self.db_path = str(default_db_path())
            notes.append("db_path war leer, Standardwert eingesetzt")
        if not str(self.thumbnail_cache_dir).strip():
            self.thumbnail_cache_dir = str(default_cache_dir())
            notes.append("thumbnail_cache_dir war leer, Standardwert eingesetzt")
        if not str(self.log_dir).strip():
            self.log_dir = str(default_log_dir())
            notes.append("log_dir war leer, Standardwert eingesetzt")
        level = str(self.log_level).upper()
        if level not in VALID_LEVELS:
            notes.append("log_level '" + str(self.log_level) + "' ungueltig, INFO eingesetzt")
            level = "INFO"
        self.log_level = level
        try:
            self.version = int(self.version)
        except (TypeError, ValueError):
            self.version = 0
        return self, notes

    def stored_values(self) -> dict[str, str | int]:
        values = asdict(self)
        return {name: values[name] for name in STORED_FIELDS}


def legacy_bootstrap_path() -> Path:
    return app_data_dir() / BOOTSTRAP_FILENAME


def _import_legacy_file(store: ConfigStore, notes: list[str]) -> dict:
    """Liest die alte bootstrap.json einmal ein und benennt sie danach um."""
    legacy = legacy_bootstrap_path()
    if not legacy.is_file():
        return {}
    try:
        data = json.loads(legacy.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        notes.append("Alte bootstrap.json unlesbar, nicht uebernommen: " + str(exc))
        return {}
    if not isinstance(data, dict):
        return {}
    try:
        legacy.replace(legacy.with_name(BOOTSTRAP_FILENAME + ".migrated"))
    except OSError:
        pass
    notes.append(
        "bootstrap.json in die Registry uebernommen (" + store.describe() + ")"
    )
    return data


def load_bootstrap(
    source: ConfigStore | str | Path | None = None,
) -> tuple[BootstrapConfig, list[str]]:
    """Laedt die Bootstrap-Konfiguration. Liefert (config, hinweise).

    `source` ist ein Konfigurationsspeicher, ein Pfad zu einer JSON-Datei oder
    None fuer die Registry.
    """
    store = open_store(source)
    notes: list[str] = list(getattr(store, "notes", ()))
    data: dict = dict(store.read(SECTION_BOOTSTRAP))

    if not data and isinstance(store, RegistryStore):
        data = _import_legacy_file(store, notes)

    if not data:
        config, fixes = BootstrapConfig().validated()
        config.first_run = True
        notes.extend(fixes)
        notes.append("Keine Bootstrap-Konfiguration gefunden, Standardwerte angelegt")
        save_bootstrap(config, store)
        return config, notes

    known = {f for f in BootstrapConfig.__dataclass_fields__} - {"first_run"}
    unknown = set(data) - known
    if unknown:
        notes.append("Unbekannte Bootstrap-Schluessel ignoriert: " + ", ".join(sorted(unknown)))
    config = BootstrapConfig(**{k: v for k, v in data.items() if k in known})
    config.first_run = False
    config, fixes = config.validated()
    notes.extend(fixes)

    if config.version != BOOTSTRAP_VERSION or fixes or set(STORED_FIELDS) - set(data):
        if config.version != BOOTSTRAP_VERSION:
            notes.append(
                "Bootstrap-Version " + str(config.version) + " auf " + str(BOOTSTRAP_VERSION)
                + " gehoben"
            )
        config.version = BOOTSTRAP_VERSION
        save_bootstrap(config, store)
    return config, notes


def save_bootstrap(
    config: BootstrapConfig, target: ConfigStore | str | Path | None = None
) -> ConfigStore:
    """Schreibt die Konfiguration in den Speicher (bzw. die JSON-Datei)."""
    store = open_store(target)
    store.write_many(SECTION_BOOTSTRAP, config.stored_values())
    return store


__all__ = [
    "BOOTSTRAP_FILENAME",
    "BootstrapConfig",
    "JsonFileStore",
    "VALID_LEVELS",
    "legacy_bootstrap_path",
    "load_bootstrap",
    "save_bootstrap",
]
