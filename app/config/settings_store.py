"""Einstellungen im Konfigurationsspeicher - der Ersatz fuer die Tabelle settings.

Dieselbe Schnittstelle wie frueher das Repository auf der Datenbank, damit der
SettingsService unveraendert bleibt: `load_all`, `upsert`, `upsert_many`,
`delete`, `delete_unknown`. Dazu die Ablage fuer den Fensterzustand.

Gespeichert wird je Einstellung eine Zeichenkette, so wie `SettingDef.serialize`
sie liefert; `coerce` liest sie beim Start wieder ein. Ein Schreibvorgang geht
sofort in die Registry und wartet nicht - anders als frueher - hinter einer
langen Analyse im Datenbank-Schreibfaden.
"""

from __future__ import annotations

from typing import Iterable

from app.config.store import (
    SECTION_META,
    SECTION_SETTINGS,
    SECTION_WINDOW,
    ConfigStore,
)


class StoreSettingsRepository:
    def __init__(self, store: ConfigStore) -> None:
        self.store = store

    def load_all(self) -> dict[str, tuple[str | None, str]]:
        """{key: (wert, typ)}. Der Typ steht nicht im Speicher; das Schema kennt ihn."""
        return {
            key: (value if isinstance(value, str) else str(value), "")
            for key, value in self.store.read(SECTION_SETTINGS).items()
            if not isinstance(value, bytes)
        }

    def upsert(self, key: str, value: str, value_type: str) -> None:  # noqa: ARG002
        self.store.write(SECTION_SETTINGS, key, str(value))

    def upsert_many(self, items: Iterable[tuple[str, str, str]]) -> int:
        rows = {key: str(value) for key, value, _type in items}
        self.store.write_many(SECTION_SETTINGS, rows)
        return len(rows)

    def delete(self, key: str) -> None:
        self.store.delete(SECTION_SETTINGS, key)

    def delete_unknown(self, known_keys: Iterable[str]) -> int:
        known = set(known_keys)
        removed = 0
        for key in list(self.store.read(SECTION_SETTINGS)):
            if key not in known:
                self.store.delete(SECTION_SETTINGS, key)
                removed += 1
        return removed

    # Fensterzustand ---------------------------------------------------------

    def load_blob(self, name: str) -> bytes | None:
        value = self.store.read(SECTION_WINDOW).get(name)
        return value if isinstance(value, bytes) else None

    def save_blob(self, name: str, data: bytes) -> None:
        self.store.write(SECTION_WINDOW, name, bytes(data))

    # Buchfuehrung -------------------------------------------------------------

    def meta(self, name: str) -> str | int | None:
        value = self.store.read(SECTION_META).get(name)
        return None if isinstance(value, bytes) else value

    def set_meta(self, name: str, value: str | int) -> None:
        self.store.write(SECTION_META, name, value)
