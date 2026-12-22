"""Die Bedienelemente aus QtControlsPyRS, auf dieses Programm eingestellt.

Was hier von der Sammlung abweicht, steht an EINER Stelle statt an jeder
Fundstelle im Fenster - wie im APIImageGenerator (ui/controls.py). Die
Oberflaeche benutzt nur diese Klassen; wer einen Abstand oder eine Hoehe
aendern will, aendert sie hier.

Die Halo-Widgets zeichnen sich selbst und holen ihre Farben aus der
QPalette der Anwendung (app/gui/colors.py). Ein Stylesheet wirkt auf sie
nicht.
"""

from __future__ import annotations

from typing import Iterable

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QAbstractScrollArea, QWidget
from qt_controls_pyrs import (
    CompactButton,
    CompactCheckBox,
    CompactDoubleSpinBox,
    CompactDropdown,
    CompactGroupBox,
    CompactLineEdit,
    CompactSpinBox,
    HaloDialog,
    HaloFolderList,
    HaloLineEdit,
    HaloMessageBox,
    HaloScrollBar,
    HaloTabWidget,
    StatusBarButton,
)

#: Hoehe der Leisten unter der Tableiste (Suche, Sortierung).
BAR_HEIGHT = 32


class Tabs(HaloTabWidget):
    """Die Tableiste des Hauptfensters: feste Tabs links, schliessbare dahinter."""

    HEIGHT = 34
    PAD = 14
    SLIDE_MS = 380
    BLUR = 6


class SearchField(HaloLineEdit):
    """Das Volltextsuchfeld unter der Tableiste."""

    HEIGHT = BAR_HEIGHT
    ROOM = 2
    ROOM_Y = 2
    PAD = 12
    MIN_CHARS = 18


class Dropdown(CompactDropdown):
    """Auswahlfelder in Leisten und im Konfigurationsdialog."""

    HEIGHT = 28
    SORTED = False


class Button(CompactButton):
    HEIGHT = 28
    # Die Beschriftung bleibt so stehen, wie sie geschrieben ist ("Suchen"),
    # statt in Grossbuchstaben - wie beim Knopf des APIImageGenerator.
    UPPERCASE = False


class CheckBox(CompactCheckBox):
    pass


class SpinBox(CompactSpinBox):
    HEIGHT = 28


class DoubleSpinBox(CompactDoubleSpinBox):
    HEIGHT = 28


class LineEdit(CompactLineEdit):
    HEIGHT = 28


class GroupBox(CompactGroupBox):
    pass


class StatusButton(StatusBarButton):
    """Die anklickbare Zahl der offenen Probleme in der Statusleiste."""

    UPPERCASE = False


class FolderList(HaloFolderList):
    """Der Ordnerbaum links im Bibliothekstab."""

    ITEM_HEIGHT = 28
    INDENT = 14


class Dialog(HaloDialog):
    """Dialoge ohne Windows-Rahmen."""


def set_accent(widget: QWidget, color: QColor) -> None:
    """Die Signalfarbe eines Halo-Widgets, nur fuer dieses Widget.

    HaloTabWidget kennt dafuer setAccentColor; die uebrigen lesen ihre
    Klassenkonstante, die als Attribut am Objekt ueberschrieben wird.
    """
    code = QColor(color).name()
    setter = getattr(widget, "setAccentColor", None)
    if callable(setter):
        setter(code)
    for name in ("HIGHLIGHT", "ACCENT"):
        if hasattr(type(widget), name):
            setattr(widget, name, code)
    widget.update()


def halo_scrollbars(area: QAbstractScrollArea, *, horizontal: bool = False) -> None:
    """Setzt die HaloScrollBar als Bildlaufleiste einer Flaeche ein.

    Vor dem Verbinden mit `valueChanged` aufrufen: die alte Leiste wird
    dabei ersetzt, und was an ihr hing, haengt danach an nichts mehr.
    """
    area.setVerticalScrollBar(HaloScrollBar(area))
    if horizontal:
        area.setHorizontalScrollBar(HaloScrollBar(area))


def ask(
    parent: QWidget | None,
    title: str,
    text: str,
    info: str = "",
    *,
    kind: str = "question",
    buttons: Iterable[tuple[str, str]] = (("yes", "Ja"), ("no", "Nein")),
    default: str | None = "no",
    details: str | None = None,
) -> str | None:
    """Rueckfrage im Halo-Stil. Liefert den Schluessel des Knopfes, None bei Abbruch."""
    return HaloMessageBox.ask(
        parent, title, text, info, kind=kind, buttons=tuple(buttons),
        default=default, details=details or "",
    )


def inform(parent: QWidget | None, title: str, text: str, info: str = "", *,
           kind: str = "info", details: str | None = None) -> None:
    """Meldung mit einem Knopf OK."""
    HaloMessageBox.ask(parent, title, text, info, kind=kind, buttons=(("ok", "OK"),),
                       default="ok", details=details or "")


def tinted(widget: QWidget, role: QPalette.ColorRole, color: QColor | None) -> None:
    """Faerbt eine Rolle der Widget-Palette - die Halo-Widgets lesen sie beim Zeichnen."""
    palette = widget.palette()
    if color is None:
        parent = widget.parentWidget()
        source = parent.palette() if parent is not None else QPalette()
        palette.setColor(role, source.color(role))
    else:
        palette.setColor(role, QColor(color))
    widget.setPalette(palette)
