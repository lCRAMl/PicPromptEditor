"""Suchleiste mit Entprellung und Bereichsauswahl.

Zwei Dinge, die eine Volltextsuche erst benutzbar machen:

* Entprellung. Ohne sie setzt jeder Tastendruck eine FTS5-Abfrage ab. Bei
  hunderttausend Prompts sind das waehrend eines getippten Wortes acht Abfragen,
  von denen sieben verworfen werden. Die Verzoegerung ist ueber
  search.debounce_ms konfigurierbar.
* Bereich. "Ganze Bibliothek" ist der Normalfall, "Aktueller Ordner" beantwortet
  die haeufige Frage "wo in diesem Shooting kam das vor". Die Einschraenkung
  passiert in der Abfrage, nicht nachtraeglich.

Die Leiste kennt weder Datenbank noch Service; sie meldet nur, was gesucht
werden soll. Sie steht im Bibliothekstab direkt unter der Tableiste, ueber
Kachelraster und Vorschau; gebaut aus den Halo-Widgets von QtControlsPyRS.
"""

from __future__ import annotations

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from app.gui.common.controls import Button, Dropdown, SearchField

SCOPE_LIBRARY = "library"
SCOPE_FOLDER = "folder"


class SearchBar(QWidget):
    """search_requested(text, scope), cleared()"""

    search_requested = pyqtSignal(str, str)
    cleared = pyqtSignal()

    def __init__(
        self,
        debounce_ms: int = 250,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self._input = SearchField()
        self._input.setPlaceholderText("Volltextsuche in den Prompts  (Strg+F)")
        self._input.setClearButtonEnabled(True)

        self._scope = Dropdown()
        self._scope.addItem("Ganze Bibliothek", SCOPE_LIBRARY)
        self._scope.addItem("Aktueller Ordner", SCOPE_FOLDER)
        self._scope.setToolTip("Wo gesucht wird")
        self._folder_scope = True

        self._button = Button("Suchen")
        self._button.setDefault(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(6)
        layout.addWidget(self._input, 1)
        layout.addWidget(self._scope)
        layout.addWidget(self._button)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(0, debounce_ms))
        self._timer.timeout.connect(self._emit_search)

        self._input.textChanged.connect(self._on_text_changed)
        self._input.returnPressed.connect(self._emit_now)
        self._button.clicked.connect(self._emit_now)
        self._scope.currentIndexChanged.connect(self._on_scope_changed)

    # Zustand ------------------------------------------------------------------

    @property
    def text(self) -> str:
        return self._input.text().strip()

    @property
    def scope(self) -> str:
        return str(self._scope.currentData())

    def set_debounce(self, milliseconds: int) -> None:
        self._timer.setInterval(max(0, milliseconds))

    def set_folder_scope_enabled(self, enabled: bool) -> None:
        """Ohne ausgewaehlten Ordner ergibt der Ordnerbereich keinen Sinn.

        Der Eintrag verschwindet dann ganz, statt ausgegraut dazustehen: die
        Liste des HaloDropdown kennt keine gesperrten Eintraege.
        """
        if enabled == self._folder_scope:
            return
        self._folder_scope = enabled
        blocked = self._scope.blockSignals(True)
        if enabled:
            self._scope.addItem("Aktueller Ordner", SCOPE_FOLDER)
        else:
            if self.scope == SCOPE_FOLDER:
                self._scope.setCurrentIndex(0)
            index = self._scope.findData(SCOPE_FOLDER)
            if index >= 0:
                self._scope.removeItem(index)
        self._scope.blockSignals(blocked)

    def folder_scope_enabled(self) -> bool:
        return self._folder_scope

    def clear(self) -> None:
        self._input.clear()

    def focus(self) -> None:
        self._input.setFocus()
        self._input.selectAll()

    # Ereignisse ---------------------------------------------------------------

    def _on_text_changed(self, text: str) -> None:
        if not text.strip():
            self._timer.stop()
            self.cleared.emit()
            return
        self._timer.start()

    def _on_scope_changed(self, _index: int) -> None:
        if self.text:
            self._emit_now()

    def _emit_now(self) -> None:
        self._timer.stop()
        self._emit_search()

    def _emit_search(self) -> None:
        text = self.text
        if text:
            self.search_requested.emit(text, self.scope)
