"""Evolution-Tab: die Promptfamilien als Graph.

Spezifikation 01: "Die Darstellung aehnelt einem interaktiven Stammbaum oder
Git-Branch... Jeder Knoten besitzt Thumbnail, repraesentativen Prompt,
Bildanzahl und Haeufigkeitsinformationen. Kontextinformationen werden per
Mouseover angezeigt. Doppelklick zeigt alle Bilder eines Knotens im Thumbnail
Explorer."

Links der Graph (`EvolutionGraphView`), rechts wie in jedem Ergebnistab das Bild
oben und der Prompt darunter. Ein Knoten ist eine **Version**: der veraenderte
Prompt samt allen unveraenderten Laeufen danach - in der echten Bibliothek waren
drei Viertel der alten Baumknoten solche Wiederholungen. Das Bild auf dem
Knoten ist das neueste der Version.

Die Wurzel des Graphen ist die **Uebersicht aller Familien**; sie ersetzt das
fruehere Auswahlfeld. Im Familiengraph fuehrt der Knoten "Alle Familien" links
vor dem Ausgangsprompt dorthin, ausserdem der Link in der Kopfzeile, Escape und
die Suche. Es gibt deshalb nur EINEN Evolution-Tab: wer aus einem Bild die
Evolution oeffnet, landet in diesem Tab bei der Familie des Bildes.

Frueher stand hier ein QTreeWidget mit Familien-Auswahlfeld. Die Liste war
lesbar, aber die Verzweigung - um die es geht - nur ueber die Einrueckung zu
erkennen, und Bilder gab es nur im Fenster beim Ueberfahren.
"""

from __future__ import annotations

import html

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from app.dto.evolution import FamilySummary, VersionGraph
from app.dto.models import ImageItem
from app.gui.colors import Palette
from app.gui.common.controls import Button, SearchField
from app.gui.common.preview import PreviewController
from app.gui.evolution.graph_view import EvolutionGraphView, change_text, family_radius
from app.gui.evolution.layout import pack_circles
from app.jobs.scan_jobs import QueryJob

#: Der eine Evolution-Tab.
EVOLUTION_KEY = "evolution"
#: Wartezeit, bevor die Uebersicht die Familie unter der Maus in der Vorschau
#: zeigt. Ohne sie luede jede Mausbewegung ueber die Blasen ein Bild.
HOVER_PREVIEW_MS = 250
TITLE_LIMIT = 40


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class EvolutionTab(QWidget):
    """context_action(str, ImageItem), version_activated(prompt_ids, label),
    title_changed(str)"""

    context_action = pyqtSignal(str, object)
    version_activated = pyqtSignal(object, str)
    title_changed = pyqtSignal(str)

    def __init__(
        self,
        application,
        palette: Palette,
        *,
        font_size: int = 10,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = application
        self._images = application.image_service
        self._evolution = application.evolution_service
        self._palette = palette

        self.key = EVOLUTION_KEY
        self.title = "Evolution"

        self._graph: VersionGraph | None = None
        self._families: list[FamilySummary] | None = None
        self._positions: list[tuple[float, float]] | None = None
        self._loading = False
        self._focus_after_load: int | None = None
        self._wanted: set[int] = set()
        self._pending: list[tuple[int, bytes]] = []
        self._preview_request = 0
        self._hovered_family = -1

        self._build(font_size)

    # Aufbau -------------------------------------------------------------------

    def _build(self, font_size: int) -> None:
        self._crumb = QLabel("")
        self._crumb.setTextFormat(Qt.TextFormat.RichText)
        self._crumb.setContentsMargins(6, 0, 6, 0)
        self._crumb.linkActivated.connect(lambda _link: self.show_overview())

        self._search = SearchField()
        self._search.setPlaceholderText("Familie suchen")
        self._search.setClearButtonEnabled(True)
        self._search.setMaximumWidth(300)
        self._search.textChanged.connect(self._on_search)
        self._search.returnPressed.connect(self._on_search_enter)

        self._zoom_in = Button("+")
        self._zoom_out = Button("−")
        self._fit = Button("Einpassen")
        for button, tip in ((self._zoom_in, "Vergroessern (+)"), (self._zoom_out, "Verkleinern (−)"),
                            (self._fit, "Alles zeigen (0)")):
            button.setToolTip(tip)

        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 4)
        bar.setSpacing(8)
        bar.addWidget(self._crumb, 1)
        bar.addWidget(self._search)
        bar.addWidget(self._zoom_in)
        bar.addWidget(self._zoom_out)
        bar.addWidget(self._fit)

        self._view = EvolutionGraphView(self._palette)
        self._view.version_selected.connect(self._show_version)
        self._view.version_activated.connect(self._on_version_activated)
        self._view.family_chosen.connect(self._on_family_chosen)
        self._view.overview_requested.connect(self.show_overview)
        self._view.family_hovered.connect(self._on_family_hovered)
        self._zoom_in.clicked.connect(lambda: self._view.zoom_by(1.35))
        self._zoom_out.clicked.connect(lambda: self._view.zoom_by(1 / 1.35))
        self._fit.clicked.connect(lambda: self._view.fit())

        self._preview = PreviewController(self._app, font_size, palette=self._palette, parent=self)
        self._preview.context_action.connect(self.context_action.emit)
        self._preview.open_requested.connect(lambda item: self.context_action.emit("open", item))

        preview_split = QSplitter(Qt.Orientation.Vertical)
        preview_split.addWidget(self._preview.image_view)
        preview_split.addWidget(self._preview.editor_panel())
        preview_split.setStretchFactor(0, 3)
        preview_split.setStretchFactor(1, 2)
        preview_split.setSizes([420, 320])

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self._view)
        split.addWidget(preview_split)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([880, 560])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addLayout(bar)
        layout.addWidget(split, 1)

        # Eintreffende Vorschaubilder werden gesammelt uebernommen; einzeln
        # gesetzt zeichnete der Graph bei jedem Bild neu.
        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(80)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_thumbnails)
        self._images.thumbnails_ready.connect(self._on_thumbnails)

        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(HOVER_PREVIEW_MS)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.timeout.connect(self._preview_hovered_family)

    # Zustand ------------------------------------------------------------------

    @property
    def view(self) -> EvolutionGraphView:
        return self._view

    @property
    def graph(self) -> VersionGraph | None:
        return self._graph

    @property
    def families(self) -> list[FamilySummary] | None:
        return self._families

    @property
    def crumb_text(self) -> str:
        return self._crumb.text()

    # Familie ------------------------------------------------------------------

    def show_tree(self, tree, focus_prompt: int | None = None) -> None:
        """Zeigt die Familie dieses Baums; mit focus_prompt ist dessen Version gewaehlt."""
        graph = self._evolution.versions(tree)
        select = None
        if focus_prompt is not None:
            version = graph.version_of_prompt(focus_prompt)
            select = version.key if version is not None else None
        self._show_graph(graph, select)
        # Die Uebersicht gleich mitladen: sie liefert den Namen der Familie,
        # und "Alle Familien" ist dann sofort da.
        if self._families is None:
            self._load_families()

    def _show_graph(self, graph: VersionGraph, select: int | None = None) -> None:
        self._graph = graph
        self._hover_timer.stop()
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._view.set_filter("")
        self._view.show_graph(graph, select=select, grow=True, root_label=self._known_name(graph))
        self._set_title("Evolution: " + _short(self._family_name(graph), TITLE_LIMIT))
        self._update_crumb()
        self._want([image_id for version in graph.versions.values() for image_id in version.image_ids])
        self._show_version(self._view.selected_key)

    def _known_name(self, graph: VersionGraph) -> str:
        """Der Name aus der Uebersicht, sofern sie schon geladen ist."""
        for family in self._families or ():
            if family.cluster_id == graph.cluster_id:
                return family.label
        return ""

    def _family_name(self, graph: VersionGraph) -> str:
        return self._known_name(graph) or graph.label or ("Familie " + str(graph.cluster_id))

    def _on_family_chosen(self, cluster_id: int) -> None:
        tree = self._evolution.tree_for_cluster(cluster_id)
        if tree is None:
            self._crumb.setText(
                "<b>Alle Familien</b> &nbsp; Zu dieser Familie gibt es keinen fertigen Baum."
            )
            return
        self._show_graph(self._evolution.versions(tree))

    def _show_version(self, key) -> None:
        version = self._graph.versions.get(key) if self._graph is not None and key is not None else None
        if version is None or version.newest_image_id is None:
            self._preview.clear()
            return
        # Was diese Version gegenueber ihrer Elternversion aendert, faerbt der
        # Editor ein.
        self._preview.set_change_tokens(version.added, [new for _old, new in version.changed])
        self._load_preview(version.newest_image_id, parent_prompt=version.parent_prompt)

    def _on_version_activated(self, key: int) -> None:
        version = self._graph.versions.get(key) if self._graph is not None else None
        if version is None:
            return
        name = change_text(version.label) or ("Prompt " + str(version.key))
        self.version_activated.emit(list(version.members), "Version: " + _short(name, 50))

    # Uebersicht ---------------------------------------------------------------

    def show_overview(self) -> None:
        """Alle Familien. Aus einer Familie kommend faehrt die Kamera aus ihr heraus."""
        focus = self._graph.cluster_id if self._graph is not None else None
        self._graph = None
        self._preview.clear()
        self._set_title("Evolution: Alle Familien")
        if self._families is None:
            self._focus_after_load = focus
            self._view.show_message("Familien werden geladen …")
            self._update_crumb()
            self._load_families()
            return
        self._view.show_overview(self._families, self._positions, focus=focus)
        self._update_crumb()

    def _load_families(self) -> None:
        if self._loading:
            return
        self._loading = True

        def load():
            families = self._evolution.family_summaries()
            families.sort(key=lambda family: (-family.image_count, family.cluster_id))
            positions = pack_circles([family_radius(family.image_count) for family in families])
            return families, positions

        job = QueryJob(load, self._app.reporter, title="Familien werden geladen")
        job.signals.result.connect(self._on_families)
        job.signals.finished.connect(self._on_families_finished)
        self._app.jobs.submit(job)

    def _on_families(self, _job_id: int, payload: object) -> None:
        _request_id, (families, positions) = payload  # type: ignore[misc]
        self._families = families
        self._positions = positions
        self._want([family.newest_image_id for family in families])
        if self._graph is None:
            self._view.show_overview(families, positions, focus=self._focus_after_load)
            self._update_crumb()
        else:
            # Eine Familie ist offen: jetzt ist ihr Name bekannt.
            self._view.set_root_label(self._known_name(self._graph))
            self._set_title("Evolution: " + _short(self._family_name(self._graph), TITLE_LIMIT))
            self._update_crumb()

    def _on_families_finished(self, _job_id: int, _state: str) -> None:
        self._loading = False
        if self._families is None and self._graph is None:
            self._view.show_message("Die Familien liessen sich nicht laden. Details in der Problemliste.")

    def _on_family_hovered(self, cluster_id: int) -> None:
        self._hovered_family = cluster_id
        if cluster_id >= 0:
            self._hover_timer.start()
        else:
            self._hover_timer.stop()

    def _preview_hovered_family(self) -> None:
        if self._graph is not None or not self._families:
            return
        family = next((f for f in self._families if f.cluster_id == self._hovered_family), None)
        if family is None or family.newest_image_id is None:
            return
        self._preview.set_change_tokens()
        self._load_preview(family.newest_image_id)

    def _on_search(self, text: str) -> None:
        self._view.set_filter(text)
        if text.strip() and self._graph is not None:
            self.show_overview()

    def _on_search_enter(self) -> None:
        if self._graph is not None:
            return
        best = self._view.best_match()
        if best is not None:
            self._view.open_family(best)

    # Kopfzeile ----------------------------------------------------------------

    def _set_title(self, title: str) -> None:
        self.title = title
        self.title_changed.emit(title)

    def _update_crumb(self) -> None:
        muted = self._palette.text_muted.name()
        if self._graph is not None:
            graph = self._graph
            name = html.escape(_short(self._family_name(graph), 60))
            facts = (
                str(graph.size) + (" Version" if graph.size == 1 else " Versionen")
                + " · " + str(graph.image_count) + " Bilder"
            )
            if graph.truncated:
                facts += " · " + str(graph.truncated) + " aeltere Prompts ausgelassen"
            text = (
                '<a href="alle">Alle Familien</a>&nbsp; › &nbsp;<b>' + name + "</b>"
                '&nbsp;&nbsp;<span style="color:' + muted + '">' + facts + "</span>"
            )
        else:
            text = "<b>Alle Familien</b>"
            if self._families:
                text += (
                    '&nbsp;&nbsp;<span style="color:' + muted + '">'
                    + str(len(self._families)) + " Familien · Klick oeffnet, die Groesse ist die Bildzahl</span>"
                )
        self._crumb.setText(text)

    # Vorschau rechts ----------------------------------------------------------

    def _load_preview(self, image_id: int, parent_prompt: int | None = None) -> None:
        """Laedt das Bild und - fuer die entfernten Zeilen - den Text der Elternversion."""
        self._preview_request += 1
        request_id = self._preview_request

        def load():
            items = self._images.items_for([image_id])
            parent_text = self._evolution.prompt_text(parent_prompt) if parent_prompt is not None else None
            return items, parent_text

        job = QueryJob(load, self._app.reporter, request_id=request_id, title="Version wird geladen")
        job.signals.result.connect(self._on_preview_item)
        self._app.jobs.submit(job)

    def _on_preview_item(self, _job_id: int, payload: object) -> None:
        request_id, (items, parent_text) = payload  # type: ignore[misc]
        if request_id != self._preview_request or not items:
            return
        # Vor show_item: der Prompt, der danach ankommt, wird mit diesem Text
        # verglichen.
        self._preview.set_change_parent(parent_text)
        self._preview.show_item(items[0])

    # Vorschaubilder im Graph --------------------------------------------------

    def _want(self, image_ids) -> None:
        fresh = [i for i in dict.fromkeys(image_ids) if i is not None and i not in self._wanted]
        if not fresh:
            return
        self._wanted.update(fresh)
        job = QueryJob(lambda: self._images.items_for(fresh), self._app.reporter, title="Vorschaubilder des Graphen")
        job.signals.result.connect(self._on_items)
        self._app.jobs.submit(job)

    def _on_items(self, _job_id: int, payload: object) -> None:
        _request_id, items = payload  # type: ignore[misc]
        if items:
            # Liefert vorhandene sofort ueber thumbnails_ready und reiht den
            # Rest ein - beides kommt in _on_thumbnails an.
            self._images.request_thumbnails(list(items))

    def _on_thumbnails(self, batch: list) -> None:
        relevant = [(image_id, data) for image_id, data in batch if image_id in self._wanted]
        if relevant:
            self._pending.extend(relevant)
            self._flush_timer.start()

    def _flush_thumbnails(self) -> None:
        batch, self._pending = self._pending, []
        pixmaps: dict[int, QPixmap] = {}
        for image_id, data in batch:
            pixmap = QPixmap()
            if pixmap.loadFromData(data):
                pixmaps[image_id] = pixmap
        self._view.add_pixmaps(pixmaps)

    # Schnittstelle fuer den TabManager ----------------------------------------

    def current_item(self) -> ImageItem | None:
        return self._preview.current_item

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self._view.set_palette(palette)
        self._preview.set_palette_colors(palette)
        self._update_crumb()

    def set_tile_size(self, size: int) -> None:
        """Kein Kachelraster in diesem Tab."""
