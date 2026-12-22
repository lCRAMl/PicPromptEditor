"""Wo die Konfiguration liegt: in der Windows-Registry.

    HKEY_CURRENT_USER\\Software\\PicPromptEditor
        Bootstrap   Datenbankpfad, Thumbnail-Cache, Logordner, Logstufe
        Settings    alle Einstellungen aus app/config/schema.py, je eine Zeichenkette
        Window      Fenstergeometrie und Teilerstellungen (binaer)
        Meta        Buchfuehrung, etwa ob die alte Konfiguration uebernommen ist

Frueher lagen die Einstellungen in der Tabelle `settings` der Datenbank und
die drei Pfade in einer `bootstrap.json`. Die Registry hat zwei Vorteile, die
hier zaehlen: sie ist da, bevor irgendeine Datei geoeffnet ist - damit
entfaellt der Zirkel "wo liegt die Datenbank, deren Pfad in der Datenbank
steht" -, und ein Schreibvorgang wartet nicht hinter einer langen Analyse im
Datenbank-Schreibfaden.

Drei Speicher mit derselben Schnittstelle:

* `RegistryStore`  - der Betrieb unter Windows.
* `JsonFileStore`  - eine einzelne JSON-Datei. Fuer Tests, eine Zweitinstanz
  (`python -m app --config PFAD`) und Systeme ohne Registry. Liest auch das
  alte flache Format der `bootstrap.json`.
* `MemoryStore`    - nur im Speicher, fuer Tests.

Werte sind `str`, `int` oder `bytes`. Die Typpruefung der Einstellungen bleibt
im SettingsService; hier wird nur abgelegt und gelesen.
"""

from __future__ import annotations

import json
import sys
import time
from base64 import b64decode, b64encode
from pathlib import Path
from typing import Any, Mapping, Protocol

from app import APP_NAME

#: Der Schluessel unter HKEY_CURRENT_USER.
REGISTRY_KEY = "Software\\" + APP_NAME

SECTION_BOOTSTRAP = "Bootstrap"
SECTION_SETTINGS = "Settings"
SECTION_WINDOW = "Window"
SECTION_META = "Meta"

Value = str | int | bytes


class ConfigStore(Protocol):
    """Abschnitte mit benannten Werten."""

    def read(self, section: str) -> dict[str, Value]: ...

    def write(self, section: str, name: str, value: Value) -> None: ...

    def write_many(self, section: str, values: Mapping[str, Value]) -> None: ...

    def delete(self, section: str, name: str) -> None: ...

    def delete_section(self, section: str) -> None: ...

    def describe(self) -> str: ...


def _checked(value: Any) -> Value:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (str, int, bytes)):
        return value
    if isinstance(value, (bytearray, memoryview)):
        return bytes(value)
    raise TypeError("Konfigurationswert muss str, int oder bytes sein, nicht " + type(value).__name__)


# Speicher --------------------------------------------------------------------


class MemoryStore:
    """Nur im Speicher. Was hier steht, ist mit dem Prozess weg."""

    def __init__(self, sections: Mapping[str, Mapping[str, Value]] | None = None) -> None:
        self._data: dict[str, dict[str, Value]] = {
            name: dict(values) for name, values in (sections or {}).items()
        }

    def read(self, section: str) -> dict[str, Value]:
        return dict(self._data.get(section, {}))

    def write(self, section: str, name: str, value: Value) -> None:
        self._data.setdefault(section, {})[name] = _checked(value)

    def write_many(self, section: str, values: Mapping[str, Value]) -> None:
        target = self._data.setdefault(section, {})
        for name, value in values.items():
            target[name] = _checked(value)

    def delete(self, section: str, name: str) -> None:
        self._data.get(section, {}).pop(name, None)

    def delete_section(self, section: str) -> None:
        self._data.pop(section, None)

    def describe(self) -> str:
        return "Speicher (nur fuer Tests)"


class JsonFileStore:
    """Eine JSON-Datei mit einem Objekt je Abschnitt.

    Geschrieben wird atomar: erst eine Temporaerdatei, dann Ersetzen. Eine
    unlesbare Datei wird beiseitegelegt und durch eine leere ersetzt - ohne
    Konfiguration koennte die Anwendung nicht einmal starten, um den Fehler zu
    melden. `notes` sammelt, was dabei geschah.

    Bytes stehen als {"$b64": "..."} in der Datei.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.notes: list[str] = []
        self._data: dict[str, dict[str, Value]] = self._load()

    def _load(self) -> dict[str, dict[str, Value]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Wurzelelement ist kein Objekt")
        except (OSError, ValueError) as exc:
            quarantine = self.path.with_suffix(".corrupt-" + str(int(time.time())) + ".json")
            try:
                self.path.replace(quarantine)
                self.notes.append(
                    "Konfigurationsdatei unlesbar (" + str(exc) + "), verschoben nach "
                    + quarantine.name
                )
            except OSError:
                self.notes.append("Konfigurationsdatei unlesbar (" + str(exc) + ")")
            return {}
        # Altes Format der bootstrap.json: flach, ohne Abschnitte.
        if raw and not any(isinstance(value, dict) for value in raw.values()):
            raw = {SECTION_BOOTSTRAP: raw}
        data: dict[str, dict[str, Value]] = {}
        for section, values in raw.items():
            if not isinstance(values, dict):
                continue
            data[str(section)] = {
                str(name): _from_json(value) for name, value in values.items()
                if _from_json(value) is not None
            }
        return data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            section: {name: _to_json(value) for name, value in values.items()}
            for section, values in self._data.items()
        }
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.path)

    def read(self, section: str) -> dict[str, Value]:
        return dict(self._data.get(section, {}))

    def write(self, section: str, name: str, value: Value) -> None:
        self._data.setdefault(section, {})[name] = _checked(value)
        self._save()

    def write_many(self, section: str, values: Mapping[str, Value]) -> None:
        target = self._data.setdefault(section, {})
        for name, value in values.items():
            target[name] = _checked(value)
        self._save()

    def delete(self, section: str, name: str) -> None:
        if self._data.get(section, {}).pop(name, None) is not None:
            self._save()

    def delete_section(self, section: str) -> None:
        if self._data.pop(section, None) is not None:
            self._save()

    def describe(self) -> str:
        return str(self.path)


def _to_json(value: Value) -> Any:
    if isinstance(value, bytes):
        return {"$b64": b64encode(value).decode("ascii")}
    return value


def _from_json(value: Any) -> Value | None:
    if isinstance(value, dict) and "$b64" in value:
        try:
            return b64decode(str(value["$b64"]))
        except ValueError:
            return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        return str(value)
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    return None


class RegistryStore:
    """Ein Unterschluessel je Abschnitt unter HKEY_CURRENT_USER.

    Zeichenketten als REG_SZ, Zahlen als REG_DWORD bzw. REG_QWORD, Bytes als
    REG_BINARY - so stehen die Werte auch im Registrierungs-Editor lesbar da.
    Jeder Schreibvorgang geht sofort durch; es gibt nichts zu speichern.
    """

    def __init__(self, key: str = REGISTRY_KEY) -> None:
        import winreg  # nur unter Windows vorhanden

        self._winreg = winreg
        self.key = key

    def _path(self, section: str) -> str:
        return self.key + "\\" + section

    def read(self, section: str) -> dict[str, Value]:
        winreg = self._winreg
        try:
            handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, self._path(section))
        except FileNotFoundError:
            return {}
        values: dict[str, Value] = {}
        with handle:
            index = 0
            while True:
                try:
                    name, data, kind = winreg.EnumValue(handle, index)
                except OSError:
                    break
                index += 1
                if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                    values[name] = str(data)
                elif kind in (winreg.REG_DWORD, winreg.REG_QWORD):
                    values[name] = int(data)
                elif kind == winreg.REG_BINARY:
                    values[name] = bytes(data or b"")
                elif kind == winreg.REG_MULTI_SZ:
                    values[name] = json.dumps(list(data), ensure_ascii=False)
        return values

    def _set(self, handle, name: str, value: Value) -> None:
        winreg = self._winreg
        value = _checked(value)
        if isinstance(value, bytes):
            winreg.SetValueEx(handle, name, 0, winreg.REG_BINARY, value)
        elif isinstance(value, int):
            if 0 <= value <= 0xFFFFFFFF:
                winreg.SetValueEx(handle, name, 0, winreg.REG_DWORD, value)
            elif 0 <= value <= 0xFFFFFFFFFFFFFFFF:
                winreg.SetValueEx(handle, name, 0, winreg.REG_QWORD, value)
            else:
                # Negative Zahlen kennt die Registry nicht; als Text bleibt der Wert erhalten.
                winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, str(value))
        else:
            winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)

    def write(self, section: str, name: str, value: Value) -> None:
        self.write_many(section, {name: value})

    def write_many(self, section: str, values: Mapping[str, Value]) -> None:
        if not values:
            return
        winreg = self._winreg
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, self._path(section), 0, winreg.KEY_WRITE
        ) as handle:
            for name, value in values.items():
                self._set(handle, name, value)

    def delete(self, section: str, name: str) -> None:
        winreg = self._winreg
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self._path(section), 0, winreg.KEY_SET_VALUE
            ) as handle:
                winreg.DeleteValue(handle, name)
        except FileNotFoundError:
            pass

    def delete_section(self, section: str) -> None:
        winreg = self._winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self._path(section))
        except FileNotFoundError:
            pass

    def delete_all(self) -> None:
        """Entfernt den ganzen Schluessel samt Abschnitten. Fuer Tests und "Zuruecksetzen"."""
        winreg = self._winreg
        for section in self.sections():
            self.delete_section(section)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.key)
        except FileNotFoundError:
            pass

    def sections(self) -> list[str]:
        winreg = self._winreg
        try:
            handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key)
        except FileNotFoundError:
            return []
        found: list[str] = []
        with handle:
            index = 0
            while True:
                try:
                    found.append(winreg.EnumKey(handle, index))
                except OSError:
                    break
                index += 1
        return found

    def describe(self) -> str:
        return "HKEY_CURRENT_USER\\" + self.key


def default_store() -> ConfigStore:
    """Die Registry unter Windows, sonst eine Datei im Anwendungsdatenverzeichnis."""
    if sys.platform == "win32":
        return RegistryStore()
    from app.core.paths import app_data_dir

    return JsonFileStore(app_data_dir() / "config.json")


def open_store(source: "ConfigStore | str | Path | None") -> ConfigStore:
    """Ein Pfad wird zur JSON-Datei, None zur Registry, ein Speicher bleibt einer."""
    if source is None:
        return default_store()
    if isinstance(source, (str, Path)):
        return JsonFileStore(source)
    return source
