"""Schema Version 3 - die Tabelle settings entfaellt.

Die Einstellungen liegen seit dieser Fassung in der Windows-Registry
(HKEY_CURRENT_USER\\Software\\PicPromptEditor\\Settings, siehe
app/config/store.py). Der Start liest die alte Tabelle einmal aus, BEVOR diese
Migration laeuft, und uebernimmt die Werte - erst danach wird sie entfernt.
Die Sicherung vor der Migration (library.pre-v3.bak) enthaelt sie weiterhin.
"""

from __future__ import annotations

import sqlite3

VERSION = 3
NAME = "settings_to_registry"


def up(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TABLE IF EXISTS settings")
