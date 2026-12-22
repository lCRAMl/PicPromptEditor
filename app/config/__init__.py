"""Konfiguration.

Alles liegt im Konfigurationsspeicher - im Betrieb die Windows-Registry unter
HKEY_CURRENT_USER\\Software\\PicPromptEditor (siehe doc/ARCHITECTURE.md,
Abschnitt "Konfiguration"):
  * store.py            - der Speicher: Registry, JSON-Datei (Tests,
                          Zweitinstanz) oder nur im Speicher.
  * bootstrap.py        - db_path / cache_dir / log_dir / log_level; gebraucht,
                          BEVOR die Datenbank offen ist.
  * schema.py           - typisierte Registry aller uebrigen Einstellungen.
  * settings_store.py   - die Einstellungen im Speicher (frueher Tabelle settings).
  * settings_service.py - der einzige erlaubte Zugriffsweg auf Einstellungen.
"""
