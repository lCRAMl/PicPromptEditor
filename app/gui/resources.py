"""Wo die mitgelieferten Programmressourcen liegen.

Zwei Faelle, und sie unterscheiden sich:

* **Am Quelltext gearbeitet**: die Dateien liegen neben dem Paket, unter
  `app/gui/assets`.
* **Als .exe gepackt**: PyInstaller entpackt sie in ein Verzeichnis, dessen
  Pfad zur Laufzeit in `sys._MEIPASS` steht.

Diese Datei kennt keinen Qt-Typ und braucht keine laufende Anwendung: sie
rechnet nur einen Pfad aus. Dadurch laesst sich schon mit `python -m app
--check` feststellen, ob ein Paket vollstaendig ist - ohne eine Oberflaeche zu
starten.
"""

from __future__ import annotations

import sys
from pathlib import Path

ASSET_DIR = "assets"


def base_dir() -> Path:
    """Das Verzeichnis, unter dem `assets` zu finden ist."""
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        return Path(bundled) / "app" / "gui"
    return Path(__file__).resolve().parent


def asset_path(name: str) -> Path:
    return base_dir() / ASSET_DIR / name


#: Was vorhanden sein muss, damit die Oberflaeche vollstaendig ist: das
#: Programmsymbol fuer Fenster, Taskleiste und .exe. Mehr Bilddateien gibt es
#: nicht mehr - das Theme samt VS-Code-Iconset ist entfallen, die Bedienelemente
#: aus QtControlsPyRS zeichnen sich selbst, und das Promptsymbol der Kacheln
#: zeichnet der Delegate.
APP_ICON = "PPEicon.ico"

REQUIRED = (APP_ICON,)


def missing_assets() -> list[str]:
    """Welche Ressourcen fehlen. Leere Liste heisst: alles da.

    Wird beim Startbericht ausgewertet. Ein Paket, dem die Ressourcen fehlen,
    startet sonst klaglos und zeigt nur an einer Stelle nichts an - ein Fehler,
    der erst beim Hinsehen auffaellt.
    """
    return [name for name in REQUIRED if not asset_path(name).is_file()]
