"""Ordnerbaum links im Bibliothekstab.

Gebaut auf `HaloFolderList` aus QtControlsPyRS: dieselbe Flaeche, dieselbe
gleitende Markierung und dasselbe weiche Rollen wie die aufgeklappte Liste
eines HaloDropdown, nur fest im Fenster und mit Unterordnern; daneben die
HaloScrollBar. Er belegt die ganze linke Seite des Tabs, von der Tableiste
bis unten.

Der Baum wird ausschliesslich aus der Tabelle folders aufgebaut. Er fasst kein
Verzeichnis an - Spezifikation 02 verbietet der Oberflaeche jeden Dateizugriff,
und auf einem nicht erreichbaren NAS wuerde jedes Aufklappen blockieren.

Die Ordnerliste kommt flach und nach Tiefe sortiert aus dem Service. Weil Eltern
dadurch immer vor ihren Kindern stehen, genuegt ein einziger Durchlauf zum
Aufbau der Hierarchie. Aufgeklappte Ordner und die Auswahl ueberstehen den
Neuaufbau nach einem Abgleich (HaloFolderList merkt sie sich je Schluessel).
"""

from __future__ import annotations

from PyQt6.QtCore import QPoint, pyqtSignal
from PyQt6.QtWidgets import QMenu, QWidget

from app.dto.models import FolderNode
from app.gui.common.controls import FolderList


class FolderTree(FolderList):
    """folder_selected(FolderNode, mit_unterordnern), context_action(str, FolderNode)"""

    folder_selected = pyqtSignal(object, bool)
    context_action = pyqtSignal(str, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._show_counts = True
        self._folders: list[FolderNode] = []
        self.setPlaceholderText(
            "Noch kein Bibliotheksordner.\nDatei > Bibliotheksordner hinzufuegen"
        )
        self.item_selected.connect(self._on_selected)
        self.context_menu_requested.connect(self._show_menu)

    # Aufbau -------------------------------------------------------------------

    def set_show_counts(self, enabled: bool) -> None:
        if enabled == self._show_counts:
            return
        self._show_counts = enabled
        for node in self._folders:
            if self.has(node.id):
                self.set_text(node.id, node.name, self._detail(node))

    def set_folders(self, folders: list[FolderNode]) -> None:
        """Baut den Baum neu auf; Aufklappzustand und Auswahl bleiben."""
        first_build = self.count() == 0 and not self.expanded_keys()
        self.clear()
        self._folders = list(folders)
        for node in folders:  # nach Tiefe sortiert: Eltern kommen zuerst
            parent = node.parent_id if node.parent_id and self.has(node.parent_id) else None
            self.add_item(
                node.id,
                node.name,
                parent=parent,
                detail=self._detail(node),
                tooltip=self._tooltip(node),
                data=node,
            )
        # Beim allerersten Aufbau die Wurzeln aufklappen, damit der Baum nicht
        # nur aus einer einzigen Zeile besteht.
        if first_build:
            for node in folders:
                if node.parent_id is None or not self.has(node.parent_id):
                    self.set_expanded(node.id, True, animated=False)

    def _detail(self, node: FolderNode) -> str:
        """Die Zahl rechts: Bilder im Unterordner "ai".

        In dieser Bibliothek liegen die Bild-Prompt-Paare fast ausnahmslos in
        einem Unterordner "ai" (99,6 Prozent aller Prompts); die Zahl des
        Elternordners zaehlt dagegen Beiwerk. Hat ein Ordner keinen solchen
        Unterordner, gilt seine eigene Zahl - sonst stuende ausgerechnet bei
        den ai-Ordnern selbst nichts.
        """
        if not self._show_counts:
            return ""
        anzahl = node.ai_image_count or node.image_count
        return str(anzahl) if anzahl else ""

    def _label(self, node: FolderNode) -> str:
        """Name und Zahl so, wie sie zusammen gelesen werden - fuer Tests und Tooltips."""
        detail = self._detail(node)
        return node.name + ("  (" + detail + ")" if detail else "")

    @staticmethod
    def _tooltip(node: FolderNode) -> str:
        lines = [node.path]
        if node.ai_image_count or node.ai_prompt_count:
            lines.append(
                "ai: " + str(node.ai_image_count) + " Bilder, "
                + str(node.ai_prompt_count) + " Prompts"
            )
        lines.append(
            "in diesem Ordner: " + str(node.image_count) + " Bilder, "
            + str(node.prompt_count) + " Prompts"
        )
        return "\n".join(lines)

    # Zustand ------------------------------------------------------------------

    def current_folder(self) -> FolderNode | None:
        return self.current_data()

    def select_folder(self, folder_id: int) -> bool:
        return self.set_current(folder_id)

    # Ereignisse ---------------------------------------------------------------

    def _on_selected(self, node: FolderNode | None) -> None:
        if node is not None:
            self.folder_selected.emit(node, False)

    def _show_menu(self, node: FolderNode | None, position: QPoint) -> None:
        if node is None:
            return
        menu = QMenu(self)
        entries = [
            ("open", "Inhalt anzeigen"),
            ("open_tab", "In neuem Tab oeffnen"),
            (None, None),
            ("rescan", "Bibliothek neu einlesen"),
            ("reveal", "Im Explorer oeffnen"),
        ]
        for action_id, label in entries:
            if action_id is None:
                menu.addSeparator()
                continue
            action = menu.addAction(label)
            action.setData(action_id)

        chosen = menu.exec(position)
        if chosen is None:
            return
        action_id = str(chosen.data())
        if action_id == "open":
            self.set_current(node.id, scroll=False)
            self.folder_selected.emit(node, False)
        else:
            self.context_action.emit(action_id, node)
