"""Konfigurationsdialog - aus dem Schema erzeugt, im Stil von QtControlsPyRS.

`app/config/schema.py` ist laut Spezifikation 11 die eine Stelle, an der ein
Parameter definiert wird. Dieser Dialog schreibt deshalb keinen Schluessel,
keine Grenze und keine Beschreibung ein zweites Mal auf: er liest die
Definitionen und baut daraus die Eingabefelder. Eine neue Einstellung im Schema
erscheint hier von selbst. Nicht gezeigt wird, was nichts bewirkt
(`NOT_IN_DIALOG`).

Gespeichert wird in der Windows-Registry, HKEY_CURRENT_USER\\Software\\
PicPromptEditor (siehe app/config/store.py); die Seite "Pfade und Protokoll"
zeigt die genaue Stelle. Dort stehen auch die Bootstrap-Werte - Datenbank,
Vorschaucache, Logordner, Logstufe -, die erst nach einem Neustart wirken.

Drei Dinge, die sonst still schiefgehen:

* **Analyseparameter muessen eine Neuanalyse ausloesen.** Die Analyse laeuft
  nur, wenn sie angestossen wird; ein geaenderter Schwellwert allein bewirkt
  nichts. Der Dialog bietet den Lauf deshalb an.
* **requires_restart muss sichtbar sein.** Wer nicht erfaehrt, dass eine
  Einstellung erst nach dem Neustart wirkt, sucht den Fehler.
* **Ein ungueltiger Wert darf nicht die uebrigen mitreissen.** Jede Einstellung
  wird einzeln geschrieben; was durchfaellt, wird benannt, der Rest bleibt.
"""

from __future__ import annotations

import json
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.config.schema import (
    CHOICE_LABELS,
    NOT_IN_DIALOG,
    SettingDef,
    ValidationError,
    all_defs,
    color_value,
)
from app.gui.colors import OVERRIDABLE, scheme_name
from app.gui.common import controls
from app.gui.common.controls import (
    Button,
    CheckBox,
    Dialog,
    DoubleSpinBox,
    Dropdown,
    FolderList,
    LineEdit,
    SpinBox,
    halo_scrollbars,
)

#: Deutsche Namen der Gruppen. Die Reihenfolge folgt dem Weg der Daten durch
#: das Programm: erst woher sie kommen, dann was damit geschieht, zuletzt
#: Anzeige und Betrieb.
GROUPS: tuple[tuple[str, str], ...] = (
    ("library", "Bibliothek"),
    ("index", "Abgleich"),
    ("parsing", "Auswertung"),
    ("analysis", "Analyse"),
    ("compare", "Vergleich"),
    ("search", "Suche"),
    ("ui", "Anzeige"),
    ("splash", "Splash"),
    # Die Vorschaubilder liegen im Schema in der Gruppe "cache" - sie sind
    # Zwischenspeicher, kein eigener Bereich.
    ("cache", "Vorschau und Zwischenspeicher"),
    ("jobs", "Hintergrundarbeit"),
    ("system", "System"),
)

#: Die Seite fuer die Bootstrap-Werte (kein Schema, sondern Registry-Abschnitt).
BOOTSTRAP_PAGE = "Pfade und Protokoll"

#: Bootstrap-Werte: Name -> (Beschriftung, Ordnerwahl?)
BOOTSTRAP_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("db_path", "Datenbankdatei (library.db)", "file"),
    ("thumbnail_cache_dir", "Ordner fuer den Vorschaucache", "dir"),
    ("log_dir", "Ordner fuer die Logdateien", "dir"),
    ("log_level", "Logstufe", "level"),
)

#: Aenderungen an diesen Gruppen machen die vorhandene Analyse ungueltig.
REANALYSE_GROUPS = frozenset({"analysis", "parsing"})

RESTART_MARK = " *"

#: Breite der Beschriftungsspalte. Fest, damit die Eingabefelder auf JEDER
#: Seite an derselben Stelle beginnen.
LABEL_WIDTH = 300
#: Breite der Zahlen- und Auswahlfelder.
FIELD_WIDTH = 170
#: Breite der Kategorienliste links.
NAV_WIDTH = 220


def _scroll(page: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    halo_scrollbars(area, horizontal=True)
    # Waagerecht nur, wenn der Bildschirm zu schmal fuer Beschriftung und Feld ist.
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    area.setWidget(page)
    return area


class ListEditor(QWidget):
    """Editor fuer Listeneinstellungen.

    Wurzelverzeichnisse werden ausgewaehlt, Dateiendungen getippt - deshalb
    eine Liste mit Knoepfen und, wo es passt, einem Ordnerdialog.
    """

    def __init__(self, definition: SettingDef, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._definition = definition
        self._numeric = definition.key == "thumbnails.sizes"
        self._folders = definition.key == "library.roots"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._list = QListWidget()
        self._list.setMaximumHeight(110)
        halo_scrollbars(self._list)
        layout.addWidget(self._list)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._entry = LineEdit()
        self._entry.setPlaceholderText("Neuer Eintrag, dann Eingabetaste")
        self._entry.returnPressed.connect(self._add_from_entry)
        add = Button("Ordner waehlen..." if self._folders else "Hinzufuegen")
        remove = Button("Entfernen")
        add.clicked.connect(self._add)
        remove.clicked.connect(self._remove)
        if not self._folders:
            row.addWidget(self._entry, 1)
        row.addWidget(add)
        row.addWidget(remove)
        if self._folders:
            row.addStretch(1)
        layout.addLayout(row)

    def set_value(self, values: list[Any]) -> None:
        self._list.clear()
        for value in values:
            self._list.addItem(str(value))

    def value(self) -> list[Any]:
        texts = [self._list.item(row).text() for row in range(self._list.count())]
        if self._numeric:
            numbers = []
            for text in texts:
                try:
                    numbers.append(int(text))
                except ValueError:
                    numbers.append(text)
            return numbers
        return texts

    def _add(self) -> None:
        if self._folders:
            directory = QFileDialog.getExistingDirectory(self, "Verzeichnis waehlen")
            if directory:
                self._list.addItem(directory)
            return
        self._add_from_entry()

    def _add_from_entry(self) -> None:
        text = self._entry.text().strip()
        if text:
            self._list.addItem(text)
            self._entry.clear()

    def _remove(self) -> None:
        for item in self._list.selectedItems():
            self._list.takeItem(self._list.row(item))


class _Swatch(QFrame):
    """Ein Farbfeld. Ueber die Palette gefaerbt, nicht ueber ein Stylesheet."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(46, 24)
        self.setFrameShape(QFrame.Shape.Box)
        self.setAutoFillBackground(True)

    def set_color(self, color: QColor) -> None:
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(color))
        self.setPalette(palette)
        self.setToolTip(QColor(color).name())


class ColorEditor(QWidget):
    """Ein Regler fuer eine Farbe - und zwar die des GERADE aktiven Schemas.

    Gespeichert wird je Schema (hell und dunkel getrennt), sichtbar ist nur
    einer. Wer im Dunkelmodus eine Farbe waehlt, aendert den Dunkelmodus.
    """

    def __init__(self, definition: SettingDef, palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._definition = definition
        self._palette = palette
        self._stored: dict[str, str] = {}

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._swatch = _Swatch()
        layout.addWidget(self._swatch)
        self._name = QLabel()
        self._name.setMinimumWidth(110)
        layout.addWidget(self._name)
        self._button = Button("Waehlen...")
        self._button.clicked.connect(self._choose)
        layout.addWidget(self._button)
        self._reset = Button("Standard")
        self._reset.clicked.connect(self._clear)
        layout.addWidget(self._reset)
        layout.addStretch(1)
        self._refresh()

    @property
    def _scheme(self) -> str:
        return scheme_name(bool(getattr(self._palette, "dark", False)))

    def _default_color(self) -> QColor:
        felder = OVERRIDABLE.get(self._definition.key, ())
        if not felder:
            return QColor("#808080")
        return QColor(getattr(self._palette, felder[0], QColor("#808080")))

    def effective_color(self) -> QColor:
        code = self._stored.get(self._scheme)
        if code:
            color = QColor(code)
            if color.isValid():
                return color
        return self._default_color()

    def set_value(self, raw: str) -> None:
        self._stored = {}
        text = (raw or "").strip()
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    self._stored = {
                        str(k): str(v) for k, v in parsed.items() if k in ("light", "dark")
                    }
            except ValueError:
                self._stored = {}
        self._refresh()

    def value(self) -> str:
        return json.dumps(self._stored, sort_keys=True) if self._stored else ""

    def _choose(self) -> None:
        chosen = QColorDialog.getColor(
            self.effective_color(), self,
            "Farbe fuer das " + ("dunkle" if self._scheme == "dark" else "helle") + " Schema",
        )
        if chosen.isValid():
            self._stored[self._scheme] = chosen.name()
            self._refresh()

    def _clear(self) -> None:
        """Nur das aktive Schema zuruecksetzen, nicht beide."""
        self._stored.pop(self._scheme, None)
        self._refresh()

    def _refresh(self) -> None:
        color = self.effective_color()
        eigen = self._scheme in self._stored
        self._swatch.set_color(color)
        self._name.setText(color.name() + ("" if eigen else "  (Vorgabe)"))
        self._reset.setEnabled(eigen)
        self.setToolTip(
            self._definition.key + " - gilt fuer das "
            + ("dunkle" if self._scheme == "dark" else "helle") + " Schema"
        )


class PlainColorEditor(QWidget):
    """Eine einzelne Farbe ohne Schema, etwa die Schrift des Splash."""

    def __init__(self, definition: SettingDef, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._definition = definition
        self._value = str(definition.default)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._swatch = _Swatch()
        layout.addWidget(self._swatch)
        self._name = QLabel()
        self._name.setMinimumWidth(110)
        layout.addWidget(self._name)
        choose = Button("Waehlen...")
        choose.clicked.connect(self._choose)
        layout.addWidget(choose)
        layout.addStretch(1)
        self.set_value(self._value)

    def set_value(self, value: str) -> None:
        self._value = str(value)
        color = QColor(self._value)
        self._swatch.set_color(color if color.isValid() else QColor("#808080"))
        self._name.setText(self._value)

    def value(self) -> str:
        return self._value

    def _choose(self) -> None:
        current = QColor(self._value)
        chosen = QColorDialog.getColor(current if current.isValid() else QColor("#ffffff"), self)
        if chosen.isValid():
            self.set_value(chosen.name())


class PathEditor(QWidget):
    """Ein Pfad zum Tippen, daneben die Auswahl ueber den Dateidialog."""

    def __init__(self, mode: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode = mode
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.edit = LineEdit()
        layout.addWidget(self.edit, 1)
        choose = Button("...")
        choose.setToolTip("Auswaehlen")
        choose.clicked.connect(self._choose)
        layout.addWidget(choose)

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, text: str) -> None:  # noqa: N802 - wie QLineEdit
        self.edit.setText(str(text))

    def _choose(self) -> None:
        if self._mode == "file":
            path, _filter = QFileDialog.getSaveFileName(
                self, "Datenbankdatei waehlen", self.text(), "SQLite (*.db);;Alle Dateien (*)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
        else:
            path = QFileDialog.getExistingDirectory(self, "Ordner waehlen", self.text())
        if path:
            self.setText(path)


class SettingsDialog(Dialog):
    """Zeigt und schreibt alle nuetzlichen Einstellungen."""

    def __init__(
        self,
        settings,
        analysis_service=None,
        parent: QWidget | None = None,
        *,
        colors=None,
    ) -> None:
        super().__init__("Einstellungen", parent)
        self._settings = settings
        self._analysis = analysis_service
        # Die Farbverwaltung wird fuer die Farbregler gebraucht: sie muessen
        # wissen, welches Schema gerade gilt - und nach einer Aenderung muss
        # die Palette neu aufgeloest werden, damit die Farbe sofort erscheint.
        if colors is None:
            from app.gui.colors import ColorScheme

            colors = ColorScheme(settings.get_str("ui.theme"), settings)
        self._colors = colors
        self._palette = colors.palette
        self._editors: dict[str, tuple[SettingDef, QWidget]] = {}
        self._bootstrap_editors: dict[str, QWidget] = {}
        self._titles: list[str] = []

        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        split = QHBoxLayout()
        split.setSpacing(12)
        self._nav = FolderList()
        self._nav.setFixedWidth(NAV_WIDTH)
        self._nav.SORTED = False
        self._nav.current_changed.connect(self._on_category)
        split.addWidget(self._nav)

        self._pages = QStackedWidget()
        split.addWidget(self._pages, 1)
        layout.addLayout(split, 1)

        self._build_pages()
        if self._titles:
            self._nav.set_current(0)

        hint = QLabel(
            RESTART_MARK.strip()
            + " Diese Einstellung wird erst beim naechsten Programmstart wirksam."
            "   Gespeichert in " + (settings.storage_description() or "der Registry")
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self._defaults_button = Button("Standardwerte")
        self._defaults_button.clicked.connect(self._restore_defaults)
        buttons.addWidget(self._defaults_button)
        buttons.addStretch(1)
        cancel = Button("Abbrechen")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._ok_button = Button("OK")
        self._ok_button.setDefault(True)
        self._ok_button.clicked.connect(self._on_accept)
        buttons.addWidget(self._ok_button)
        layout.addLayout(buttons)

        self.load()
        self._size_to_content()

    def _size_to_content(self) -> None:
        """Waehlt eine Groesse, in die der umfangreichste Bereich passt - begrenzt auf den Bildschirm."""
        needed = max(
            (self._pages.widget(i).widget().sizeHint().height()
             for i in range(self._pages.count())),
            default=480,
        )
        screen = self.screen().availableGeometry() if self.screen() else None
        max_h = int(screen.height() * 0.85) if screen else 900
        max_w = int(screen.width() * 0.75) if screen else 1200
        width = min(max_w, NAV_WIDTH + LABEL_WIDTH + 2 * FIELD_WIDTH + 200)
        self.resize(width, min(max_h, needed + 190))

    # Aufbau -------------------------------------------------------------------

    def _on_category(self, row) -> None:
        if isinstance(row, int) and 0 <= row < self._pages.count():
            self._pages.setCurrentIndex(row)

    def _add_page(self, title: str, page: QWidget) -> None:
        index = len(self._titles)
        self._nav.add_item(index, title, data=index)
        self._pages.addWidget(_scroll(page))
        self._titles.append(title)

    def _build_pages(self) -> None:
        by_group: dict[str, list[SettingDef]] = {}
        for definition in all_defs():
            if definition.key in NOT_IN_DIALOG:
                continue
            by_group.setdefault(definition.group, []).append(definition)

        known = [name for name, _ in GROUPS]
        ordered = list(GROUPS) + [
            (name, name) for name in sorted(by_group) if name not in known
        ]
        for group, title in ordered:
            definitions = by_group.get(group)
            if definitions:
                self._add_page(title, self._build_page(definitions))
        self._add_page(BOOTSTRAP_PAGE, self._build_bootstrap_page())

    def _form(self) -> tuple[QWidget, QFormLayout]:
        """Eine Seite: das Formular oben, darunter freier Platz.

        Ohne den Stretch am Ende verteilte das Formular die Hoehe des Fensters
        auf seine Zeilen, und zwischen Liste und Knoepfen klafften Luecken.
        """
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(8, 8, 18, 8)
        outer.setSpacing(0)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        outer.addLayout(form)
        outer.addStretch(1)
        return page, form

    def _label(self, text: str, tooltip: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setFixedWidth(LABEL_WIDTH)
        label.setToolTip(tooltip)
        return label

    def _build_page(self, definitions: list[SettingDef]) -> QWidget:
        page, form = self._form()
        # Reihenfolge des Schemas: zusammengehoerige Einstellungen bleiben beieinander.
        for definition in definitions:
            editor = self._build_editor(definition)
            self._editors[definition.key] = (definition, editor)
            label = self._label(
                definition.description + (RESTART_MARK if definition.requires_restart else ""),
                definition.key,
            )
            editor.setToolTip(definition.key)
            form.addRow(label, editor)
        return page

    def _build_bootstrap_page(self) -> QWidget:
        page, form = self._form()
        where = QLabel(
            "Alle Einstellungen liegen in " + (self._settings.storage_description() or "der Registry")
            + ". Die Werte hier braucht das Programm, bevor es die Datenbank oeffnet;"
            " sie wirken erst nach einem Neustart."
        )
        where.setWordWrap(True)
        form.addRow(where)
        for name, title, mode in BOOTSTRAP_FIELDS:
            if mode == "level":
                editor: QWidget = Dropdown()
                for level in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
                    editor.addItem(level, level)
                editor.setFixedWidth(FIELD_WIDTH)
            else:
                editor = PathEditor(mode)
            self._bootstrap_editors[name] = editor
            form.addRow(self._label(title + RESTART_MARK, "Bootstrap\\" + name), editor)
        return page

    def _build_editor(self, definition: SettingDef) -> QWidget:
        """Ein Eingabefeld je Typ, mit einheitlicher Breite."""
        editor = self._create_editor(definition)
        if isinstance(editor, (QSpinBox, QDoubleSpinBox, QComboBox)):
            editor.setFixedWidth(FIELD_WIDTH)
        elif isinstance(editor, QLineEdit):
            editor.setMinimumWidth(FIELD_WIDTH)
            editor.setMaximumWidth(2 * FIELD_WIDTH)
        elif isinstance(editor, ListEditor):
            editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        return editor

    def _create_editor(self, definition: SettingDef) -> QWidget:
        if definition.key in OVERRIDABLE:
            return ColorEditor(definition, self._palette)
        if definition.validator is color_value:
            return PlainColorEditor(definition)
        if definition.type == "bool":
            return CheckBox()
        if definition.type == "list":
            return ListEditor(definition)

        allowed = definition.allowed
        if allowed:
            box = Dropdown()
            labels = CHOICE_LABELS.get(definition.key, {})
            for value in allowed:
                box.addItem(labels.get(value, value), value)
            return box

        bounds = definition.bounds
        if definition.type == "int":
            spin = SpinBox()
            low, high = bounds if bounds else (0, 1_000_000)
            spin.setRange(int(low), int(high))
            spin.setGroupSeparatorShown(int(high) >= 10000)
            return spin
        if definition.type == "float":
            spin = DoubleSpinBox()
            low, high = bounds if bounds else (0.0, 1_000_000.0)
            spin.setRange(float(low), float(high))
            spin.setDecimals(2)
            spin.setSingleStep(0.05 if float(high) <= 1.0 else 1.0)
            return spin
        return LineEdit()

    # Werte --------------------------------------------------------------------

    def load(self) -> None:
        """Uebernimmt die gespeicherten Werte in die Felder."""
        for key, (definition, editor) in self._editors.items():
            self._set_editor(editor, definition, self._settings.get(key))
        values = self._settings.bootstrap_values()
        for name, editor in self._bootstrap_editors.items():
            value = str(values.get(name, ""))
            if isinstance(editor, QComboBox):
                index = editor.findData(value.upper())
                editor.setCurrentIndex(index if index >= 0 else editor.findData("INFO"))
            else:
                editor.setText(value)

    def _set_editor(self, editor: QWidget, definition: SettingDef, value: Any) -> None:
        if isinstance(editor, (ColorEditor, PlainColorEditor)):
            editor.set_value(str(value or ""))
        elif isinstance(editor, QCheckBox):
            editor.setChecked(bool(value))
        elif isinstance(editor, ListEditor):
            editor.set_value(list(value or []))
        elif isinstance(editor, QComboBox):
            index = editor.findData(str(value))
            editor.setCurrentIndex(index if index >= 0 else 0)
        elif isinstance(editor, QSpinBox):
            editor.setValue(int(value))
        elif isinstance(editor, QDoubleSpinBox):
            editor.setValue(float(value))
        elif isinstance(editor, QLineEdit):
            editor.setText(str(value))

    def _editor_value(self, editor: QWidget) -> Any:
        if isinstance(editor, (ColorEditor, PlainColorEditor)):
            return editor.value()
        if isinstance(editor, QCheckBox):
            return editor.isChecked()
        if isinstance(editor, ListEditor):
            return editor.value()
        if isinstance(editor, QComboBox):
            data = editor.currentData()
            return data if data is not None else editor.currentText()
        if isinstance(editor, (QSpinBox, QDoubleSpinBox)):
            return editor.value()
        if isinstance(editor, QLineEdit):
            return editor.text()
        return None

    def values(self) -> dict[str, Any]:
        """Der aktuelle Stand der Felder. Fuer Tests und zum Vergleichen."""
        return {
            key: self._editor_value(editor)
            for key, (_definition, editor) in self._editors.items()
        }

    def editor(self, key: str) -> QWidget | None:
        entry = self._editors.get(key)
        return entry[1] if entry else self._bootstrap_editors.get(key)

    # Schreiben ----------------------------------------------------------------

    def apply(self) -> tuple[list[str], list[str], bool]:
        """Schreibt geaenderte Werte. Liefert (geschrieben, abgewiesen, neustart_noetig).

        Jede Einstellung wird einzeln geschrieben, und JEDE Ausnahme wird
        abgefangen: ein Fehlschlag darf die uebrigen nicht mitreissen.
        """
        written: list[str] = []
        rejected: list[str] = []
        restart = False

        for key, (definition, editor) in self._editors.items():
            new_value = self._editor_value(editor)
            if new_value is None:
                continue
            try:
                coerced = definition.coerce(new_value)
            except (ValidationError, ValueError) as exc:
                rejected.append(definition.description + ": " + str(exc))
                continue
            if coerced == self._settings.get(key):
                continue
            try:
                self._settings.set(key, coerced)
            except Exception as exc:  # noqa: BLE001 - siehe Docstring
                rejected.append(definition.description + ": " + str(exc))
                continue
            written.append(key)
            restart = restart or definition.requires_restart

        stored = self._settings.bootstrap_values()
        titles = {name: title for name, title, _mode in BOOTSTRAP_FIELDS}
        for name, editor in self._bootstrap_editors.items():
            value = editor.currentData() if isinstance(editor, QComboBox) else editor.text()
            if str(value) == str(stored.get(name, "")):
                continue
            try:
                self._settings.set_bootstrap_value(name, value)
            except Exception as exc:  # noqa: BLE001 - siehe Docstring
                rejected.append(titles.get(name, name) + ": " + str(exc))
                continue
            written.append("bootstrap." + name)
            restart = True

        return written, rejected, restart

    def _on_accept(self) -> None:
        written, rejected, restart = self.apply()

        if rejected:
            controls.inform(
                self, "Nicht uebernommen",
                "Diese Einstellungen wurden nicht uebernommen:", "\n".join(rejected),
                kind="warning",
            )
            self.load()
            return

        if any(key in OVERRIDABLE for key in written):
            # Sofort sichtbar machen: eine Farbe, die erst nach einem Neustart
            # erscheint, laedt zum Herumprobieren nicht ein.
            self._colors.refresh()

        if self._needs_reanalysis(written):
            self._offer_reanalysis()

        if restart:
            controls.inform(
                self, "Neustart noetig",
                "Eine geaenderte Einstellung wird erst beim naechsten Programmstart wirksam.",
            )
        self.accept()

    @staticmethod
    def _needs_reanalysis(written: list[str]) -> bool:
        return any(key.split(".", 1)[0] in REANALYSE_GROUPS for key in written)

    def _offer_reanalysis(self) -> None:
        """Bietet die Neuanalyse an, statt sie stillschweigend zu unterlassen."""
        if self._analysis is None:
            return
        answer = controls.ask(
            self, "Analyse erneuern",
            "Analyse jetzt erneuern?",
            "Die geaenderten Werte betreffen die Analyse. Ohne einen neuen Lauf"
            " bleiben Familien, Varianten und Baeume unveraendert.",
            buttons=(("yes", "Jetzt erneuern"), ("no", "Spaeter")),
            default="yes",
        )
        if answer == "yes":
            self._analysis.start_analysis()

    def current_page_title(self) -> str:
        index = self._pages.currentIndex()
        return self._titles[index] if 0 <= index < len(self._titles) else ""

    def show_page(self, title: str) -> bool:
        if title not in self._titles:
            return False
        self._nav.set_current(self._titles.index(title))
        self._pages.setCurrentIndex(self._titles.index(title))
        return True

    def _restore_defaults(self) -> None:
        """Setzt die Felder des sichtbaren Bereichs auf die Standardwerte.

        Bewusst nur den sichtbaren: ein Knopf, der unbemerkt auch die
        Wurzelverzeichnisse leert, waere eine Falle. Geschrieben wird erst mit OK.
        """
        page = self._pages.currentWidget()
        if page is None:
            return
        title = self.current_page_title()
        answer = controls.ask(
            self, "Standardwerte",
            'Alle Einstellungen im Bereich "' + title + '" auf die Standardwerte zuruecksetzen?',
            "Geschrieben wird erst mit OK.",
            buttons=(("yes", "Zuruecksetzen"), ("no", "Abbrechen")),
            default="no",
        )
        if answer != "yes":
            return
        for key, (definition, editor) in self._editors.items():
            if self._belongs_to(editor, page):
                self._set_editor(editor, definition, definition.default)

    @staticmethod
    def _belongs_to(editor: QWidget, page: QWidget) -> bool:
        parent = editor.parentWidget()
        while parent is not None:
            if parent is page:
                return True
            parent = parent.parentWidget()
        return False
