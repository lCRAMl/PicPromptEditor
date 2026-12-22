"""Die alte Tabelle settings - nur noch zum einmaligen Auslesen.

Die Einstellungen liegen inzwischen in der Registry (app/config/store.py).
Eine Datenbank aus einer frueheren Fassung traegt sie aber noch in der Tabelle
settings. Der Start liest sie hier einmal aus, bevor Migration 3 die Tabelle
entfernt, und uebernimmt die Werte in die Registry.
"""

from __future__ import annotations

import sqlite3

from app.database.connection import Database


def read_legacy_settings(database: Database) -> dict[str, str | None]:
    """{key: value} aus der alten Tabelle, leer wenn es sie nicht (mehr) gibt."""
    try:
        exists = database.scalar(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'",
            default=None,
        )
        if not exists:
            return {}
        rows = database.query("SELECT key, value FROM settings")
    except sqlite3.Error:
        return {}
    return {str(row["key"]): row["value"] for row in rows}
