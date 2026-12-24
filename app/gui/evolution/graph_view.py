"""Der Evolutionsgraph: Bubble-Stammbaum mit der Familienuebersicht als Wurzel.

Zwei Ansichten in einem Widget:

* **Familie.** Die Versionen einer Familie als runde Vorschaubilder, von links
  (alt) nach rechts (neu), jede mittig vor ihren Kindern. Der Ring sagt, was
  sich gegenueber der Elternversion aenderte - gruen ergaenzt, gelb geaendert,
  rot entfernt, blau der Ausgangsprompt. Stapel und Zahl sagen, wie viele
  Bilder die Version hat; ueber der gewaehlten Version steht ein Kranz aus
  ihren Bildern. Links neben dem Ausgangsprompt haengt der Knoten "Alle
  Familien": die Wurzel des Graphen.
* **Uebersicht.** Alle Familien als dicht gepackte Blasen, die Groesse ist die
  Bildzahl, das Bild das neueste der Familie. Ein Klick zoomt hinein.

Bedienung: Klick waehlt, Doppelklick (oder Enter) oeffnet alle Bilder der
Version, Pfeiltasten wandern den Stammbaum entlang (links Elter, rechts Kind,
hoch/runter Geschwister), Mausrad zoomt, Ziehen verschiebt, Escape fuehrt zur
Uebersicht, 0 passt ein.

Selbst gezeichnet mit QPainter statt einer QGraphicsScene. Eine Familie hat
hoechstens einige Dutzend Versionen, die Uebersicht einige hundert Blasen; was
eine Szene mitbraechte - Elementverwaltung, Kollisionsindex, Rollbalken -,
braucht hier nichts, und die Kamerafahrten zwischen Uebersicht und Familie sind
mit einer eigenen Kamera einfacher als mit Szenenkoordinaten. Der Entwurf
entstand als Vorschlagsseite im Browser und ist von dort uebertragen.
"""

from __future__ import annotations

import datetime
import math
import time
from dataclasses import dataclass

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import QToolTip, QWidget

from app.dto.evolution import EvolutionVersion, FamilySummary, VersionGraph
from app.gui.colors import Palette
from app.gui.evolution.layout import pack_circles, tidy_positions

#: Abstand der Generationen (waagerecht) und der Blaetter (senkrecht) in
#: Weltkoordinaten. Bei Zoom 1 entspricht eine Einheit einem Bildpunkt.
GENERATION_DX = 185.0
LEAF_DY = 112.0
#: Luft zwischen zwei Blaettern zusaetzlich zu ihren Radien: Platz fuer eine
#: Beschriftung und die Stapelkante.
LEAF_GAP = 40.0
#: Der Knoten "Alle Familien" links vor dem Ausgangsprompt.
ALL_OFFSET = 165.0
ALL_RADIUS = 25.0
MIN_ZOOM = 0.08
MAX_ZOOM = 5.0
#: Kamerafahrt und Aufwachsen der Knoten beim Oeffnen einer Familie.
ANIM_MS = 450
GROW_MS = 380
GROW_STAGGER_MS = 70
TICK_MS = 16
#: Bilder im Kranz ueber der gewaehlten Version.
FAN_MAX = 7
#: Ab dieser Zoomstufe stehen alle Beschriftungen da; darunter nur die der
#: Entstehungsgeschichte der gewaehlten Version - sonst ueberlagern sie sich.
LABEL_ZOOM = 0.85
#: Unter dieser Zoomstufe entfallen die Aenderungsmarken an den Kanten.
CHIP_ZOOM = 0.42
#: Abstand zum Rand, ab dem die Kamera einer gewaehlten Version folgt.
VISIBLE_MARGIN = 70


def version_radius(image_count: int) -> float:
    """Radius einer Version: waechst mit der Wurzel der Bildzahl."""
    return 18.0 + 4.6 * math.sqrt(max(1, image_count))


def family_radius(image_count: int) -> float:
    return 9.0 + 3.4 * math.sqrt(max(1, image_count))


def change_text(label: str) -> str:
    """Kurzform der Knotenbeschriftung: 'ergaenzt: X' wird '+ X'.

    Der Baumbau beschriftet fuer eine Zeile im alten Baum. Unter einer Blase
    ist der Platz knapp, und Zeichen lesen sich schneller als Woerter.
    """
    for prefix, mark in (("ergaenzt: ", "+ "), ("geaendert zu: ", "~ "), ("entfernt: ", "− ")):
        if label.startswith(prefix):
            return mark + label[len(prefix):]
    return label


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _ease(t: float) -> float:
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class _Node:
    key: int
    x: float
    y: float
    r: float
    version: EvolutionVersion | None = None
    family: FamilySummary | None = None
    pseudo: bool = False
    scale: float = 1.0


class EvolutionGraphView(QWidget):
    """version_selected(key), version_activated(key), family_chosen(cluster_id),
    overview_requested(), family_hovered(cluster_id oder -1)."""

    version_selected = pyqtSignal(int)
    version_activated = pyqtSignal(int)
    family_chosen = pyqtSignal(int)
    overview_requested = pyqtSignal()
    family_hovered = pyqtSignal(int)

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(240, 180)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._palette = palette
        #: Kamerafahrten und Aufwachsen; Tests schalten sie ab.
        self.animations = True

        self._mode = "empty"
        self._message = ""
        self._graph: VersionGraph | None = None
        self._families: list[FamilySummary] = []
        self._nodes: list[_Node] = []
        self._by_key: dict[int, _Node] = {}
        self._all: _Node | None = None
        self._selected: int | None = None
        self._hover: _Node | None = None
        self._filter = ""
        #: Name der Familie am Ausgangsprompt; leer heisst: dessen erste Zeile.
        self._root_label = ""
        self._chips: list[tuple[QPointF, EvolutionVersion]] = []

        self._cx = 0.0
        self._cy = 0.0
        self._k = 1.0
        self._fitted = False
        self._anim: dict | None = None
        self._grow_t0 = 0.0
        self._busy = False
        self._press: dict | None = None
        self._mouse: QPointF | None = None

        self._pixmaps: dict[int, QPixmap] = {}
        self._round: dict[tuple[int, int], QPixmap] = {}

        self._ticker = QTimer(self)
        self._ticker.setInterval(TICK_MS)
        self._ticker.timeout.connect(self._tick)

    # Zustand ------------------------------------------------------------------

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def graph(self) -> VersionGraph | None:
        return self._graph if self._mode == "family" else None

    @property
    def families(self) -> list[FamilySummary]:
        return list(self._families)

    @property
    def selected_key(self) -> int | None:
        return self._selected if self._mode == "family" else None

    @property
    def zoom(self) -> float:
        return self._k

    @property
    def message(self) -> str:
        return self._message if self._mode == "empty" else ""

    def has_pixmap(self, image_id: int) -> bool:
        return image_id in self._pixmaps

    def node_screen_pos(self, key: int) -> QPointF | None:
        """Bildschirmposition einer Version oder Familie (-1: 'Alle Familien')."""
        node = self._all if key == -1 else self._by_key.get(key)
        return self._to_screen(node.x, node.y) if node is not None else None

    def version_label(self, key: int) -> str:
        node = self._by_key.get(key)
        if node is None or node.version is None:
            return ""
        if node.version.is_root and self._root_label:
            return self._root_label
        return change_text(node.version.label) or ("Prompt " + str(key))

    def set_root_label(self, text: str) -> None:
        """Beschriftet den Ausgangsprompt mit dem Namen der Familie."""
        self._root_label = text
        self.update()

    # Inhalt -------------------------------------------------------------------

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def add_pixmaps(self, pixmaps: dict[int, QPixmap]) -> None:
        if not pixmaps:
            return
        self._pixmaps.update(pixmaps)
        for key in [key for key in self._round if key[0] in pixmaps]:
            del self._round[key]
        self.update()

    def show_message(self, text: str) -> None:
        self._stop_animation()
        self._mode = "empty"
        self._message = text
        self._nodes = []
        self._by_key = {}
        self._all = None
        self._hover = None
        self.update()

    def show_graph(
        self, graph: VersionGraph, select: int | None = None, grow: bool = True, root_label: str = ""
    ) -> None:
        self._stop_animation()
        self._root_label = root_label
        if graph.root is None or not graph.versions:
            self.show_message("Kein Baum vorhanden")
            return
        self._mode = "family"
        self._graph = graph
        self._hover = None
        animate = grow and self.animations
        positions = tidy_positions(
            graph, GENERATION_DX, LEAF_DY,
            radius=lambda version: version_radius(version.image_count), gap=LEAF_GAP,
        )
        self._nodes = []
        self._by_key = {}
        for key, version in graph.versions.items():
            if key not in positions:
                continue
            x, y = positions[key]
            node = _Node(key, x, y, version_radius(version.image_count), version=version,
                         scale=0.0 if animate else 1.0)
            self._nodes.append(node)
            self._by_key[key] = node
        root = self._by_key[graph.root]
        self._all = _Node(-1, root.x - ALL_OFFSET, root.y, ALL_RADIUS, pseudo=True,
                          scale=0.0 if animate else 1.0)
        self._nodes.insert(0, self._all)
        self._selected = select if select in self._by_key else graph.root
        self._grow_t0 = time.monotonic() if animate else 0.0
        self._fitted = False
        self.fit(animated=False)
        if animate:
            self._ticker.start()
        self.update()

    def show_overview(
        self,
        families: list[FamilySummary],
        positions: list[tuple[float, float]] | None = None,
        focus: int | None = None,
    ) -> None:
        """Alle Familien. Mit `focus` faehrt die Kamera aus dieser Familie heraus."""
        self._stop_animation()
        if not families:
            self.show_message(
                "Noch keine Evolutionsbaeume. Analyse / Evolutionsbaeume berechnen legt sie an."
            )
            return
        self._mode = "overview"
        self._families = list(families)
        self._hover = None
        self._selected = None
        self._all = None
        self._grow_t0 = 0.0
        radii = [family_radius(f.image_count) for f in self._families]
        if positions is None or len(positions) != len(self._families):
            positions = pack_circles(radii)
        self._nodes = [
            _Node(f.cluster_id, x, y, r, family=f)
            for f, (x, y), r in zip(self._families, positions, radii)
        ]
        self._by_key = {node.key: node for node in self._nodes}
        target = self._by_key.get(focus) if focus is not None else None
        if target is not None and self.animations and self._has_size():
            self._cx, self._cy, self._k = target.x, target.y, self._zoom_into(target)
            self._fitted = True
            self.fit(animated=True)
        else:
            self._fitted = False
            self.fit(animated=False)
        self.update()

    # Uebersicht: Filter -------------------------------------------------------

    def set_filter(self, text: str) -> None:
        self._filter = text.strip().lower()
        self.update()

    def matches(self, family: FamilySummary) -> bool:
        query = self._filter
        return not query or query in family.label.lower() or query == str(family.cluster_id)

    def best_match(self) -> int | None:
        """Die groesste Familie, auf die der Filter passt."""
        hits = [f for f in self._families if self.matches(f)]
        if not hits:
            return None
        return max(hits, key=lambda f: (f.image_count, -f.cluster_id)).cluster_id

    def open_family(self, cluster_id: int) -> None:
        """Zoomt in die Familie hinein und meldet sie dann (family_chosen)."""
        node = self._by_key.get(cluster_id) if self._mode == "overview" else None
        if node is None or node.family is None:
            self.family_chosen.emit(cluster_id)
            return
        if self._busy:
            return
        if not self.animations or not self._has_size():
            self.family_chosen.emit(cluster_id)
            return
        self._busy = True

        def done() -> None:
            self._busy = False
            self.family_chosen.emit(cluster_id)

        self._animate_to(node.x, node.y, self._zoom_into(node), done=done)

    # Familie: Auswahl und Wandern ---------------------------------------------

    def select(self, key: int, *, center: bool = False, emit: bool = True) -> None:
        if self._mode != "family" or key not in self._by_key:
            return
        self._selected = key
        node = self._by_key[key]
        if center:
            self._animate_to(node.x, node.y, self._k)
        else:
            self._ensure_visible(node)
        if emit:
            self.version_selected.emit(key)
        self.update()

    def navigate(self, direction: str) -> None:
        """direction: parent, child, previous, next."""
        graph = self._graph
        if self._mode != "family" or graph is None or self._selected is None:
            return
        version = graph.versions.get(self._selected)
        if version is None:
            return
        target: int | None = None
        if direction == "parent":
            target = version.parent
        elif direction == "child":
            target = version.children[0] if version.children else None
        elif direction in ("previous", "next"):
            parent = graph.parent_of(version.key)
            if parent is not None:
                index = parent.children.index(version.key) + (-1 if direction == "previous" else 1)
                if 0 <= index < len(parent.children):
                    target = parent.children[index]
        if target is not None:
            self.select(target, center=True)

    # Kamera -------------------------------------------------------------------

    def zoom_by(self, factor: float) -> None:
        self._animate_to(self._cx, self._cy, _clamp(self._k * factor, MIN_ZOOM, MAX_ZOOM))

    def fit(self, animated: bool = True) -> None:
        if not self._nodes or not self._has_size():
            return
        x1 = min(n.x - n.r for n in self._nodes)
        x2 = max(n.x + n.r for n in self._nodes)
        y1 = min(n.y - n.r for n in self._nodes)
        y2 = max(n.y + n.r for n in self._nodes)
        if self._mode == "family":
            # Platz fuer den Bilderkranz oben und die Beschriftungen unten.
            x1, x2, y1, y2 = x1 - 20, x2 + 20, y1 - 46, y2 + 36
        pad = 24.0
        k = min((self.width() - 2 * pad) / max(x2 - x1, 1.0), (self.height() - 2 * pad) / max(y2 - y1, 1.0))
        self._animate_to((x1 + x2) / 2, (y1 + y2) / 2, _clamp(k, MIN_ZOOM, 1.5), animated=animated)
        self._fitted = True

    def _has_size(self) -> bool:
        return self.width() > 60 and self.height() > 60

    def _zoom_into(self, node: _Node) -> float:
        return _clamp(min(self.width(), self.height()) * 0.42 / max(node.r, 1.0), 0.5, 6.0)

    def _to_screen(self, x: float, y: float) -> QPointF:
        return QPointF((x - self._cx) * self._k + self.width() / 2, (y - self._cy) * self._k + self.height() / 2)

    def _to_world(self, px: float, py: float) -> tuple[float, float]:
        return (px - self.width() / 2) / self._k + self._cx, (py - self.height() / 2) / self._k + self._cy

    def _ensure_visible(self, node: _Node) -> None:
        point = self._to_screen(node.x, node.y)
        m = VISIBLE_MARGIN
        if not (m <= point.x() <= self.width() - m and m <= point.y() <= self.height() - m):
            self._animate_to(node.x, node.y, self._k)

    def _animate_to(self, cx: float, cy: float, k: float, *, animated: bool = True, done=None) -> None:
        if not animated or not self.animations:
            self._cx, self._cy, self._k = cx, cy, k
            self._anim = None
            self.update()
            if done is not None:
                done()
            return
        self._anim = {
            "from": (self._cx, self._cy, self._k),
            "to": (cx, cy, k),
            "t0": time.monotonic(),
            "done": done,
        }
        self._ticker.start()

    def _stop_animation(self) -> None:
        self._anim = None
        self._busy = False
        self._grow_t0 = 0.0
        for node in self._nodes:
            node.scale = 1.0
        self._ticker.stop()

    def _tick(self) -> None:
        now = time.monotonic()
        if self._anim is not None:
            anim = self._anim
            t = min(1.0, (now - anim["t0"]) * 1000.0 / ANIM_MS)
            e = _ease(t)
            (fx, fy, fk), (tx, ty, tk) = anim["from"], anim["to"]
            self._cx, self._cy, self._k = fx + (tx - fx) * e, fy + (ty - fy) * e, fk + (tk - fk) * e
            if t >= 1.0:
                self._anim = None
                if anim["done"] is not None:
                    anim["done"]()
        if self._grow_t0:
            elapsed = (now - self._grow_t0) * 1000.0
            finished = True
            for node in self._nodes:
                depth = node.version.depth if node.version is not None else 0
                node.scale = _ease(_clamp((elapsed - depth * GROW_STAGGER_MS) / GROW_MS, 0.0, 1.0))
                if node.scale < 1.0:
                    finished = False
            if finished:
                self._grow_t0 = 0.0
        if self._anim is None and not self._grow_t0:
            self._ticker.stop()
        self.update()

    # Ereignisse ---------------------------------------------------------------

    def node_at(self, pos: QPointF) -> _Node | None:
        x, y = self._to_world(pos.x(), pos.y())
        for node in reversed(self._nodes):
            r = node.r * node.scale
            if (x - node.x) ** 2 + (y - node.y) ** 2 <= r * r:
                return node
        return None

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().resizeEvent(event)
        if not self._fitted:
            self.fit(animated=False)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().showEvent(event)
        if not self._fitted:
            self.fit(animated=False)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt)
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._press = {
            "pos": event.position(),
            "cx": self._cx,
            "cy": self._cy,
            "node": self.node_at(event.position()),
            "moved": False,
        }

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt)
        pos = event.position()
        self._mouse = pos
        press = self._press
        if press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            dx, dy = pos.x() - press["pos"].x(), pos.y() - press["pos"].y()
            if not press["moved"] and abs(dx) + abs(dy) > 4:
                press["moved"] = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if press["moved"]:
                self._anim = None
                self._cx = press["cx"] - dx / self._k
                self._cy = press["cy"] - dy / self._k
                self.update()
            return
        node = self.node_at(pos)
        if node is not self._hover:
            self._hover = node
            self.setCursor(Qt.CursorShape.PointingHandCursor if node else Qt.CursorShape.OpenHandCursor)
            if self._mode == "overview":
                self.family_hovered.emit(node.key if node is not None else -1)
            self.update()
        elif self._mode == "overview" and node is not None:
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt)
        press, self._press = self._press, None
        if event.button() != Qt.MouseButton.LeftButton or press is None:
            return
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._hover else Qt.CursorShape.OpenHandCursor)
        if press["moved"] or press["node"] is None:
            return
        self.click_node(press["node"])

    def click_node(self, node: _Node) -> None:
        if node.pseudo:
            self.overview_requested.emit()
        elif node.family is not None:
            self.open_family(node.key)
        elif node.version is not None:
            self.select(node.key)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt)
        node = self.node_at(event.position())
        if node is not None and node.version is not None:
            self.version_activated.emit(node.key)

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt)
        delta = event.angleDelta().y()
        if not delta or not self._nodes:
            return
        pos = event.position()
        wx, wy = self._to_world(pos.x(), pos.y())
        k = _clamp(self._k * math.exp(delta / 120.0 * 0.18), MIN_ZOOM, MAX_ZOOM)
        self._anim = None
        self._k = k
        self._cx = wx - (pos.x() - self.width() / 2) / k
        self._cy = wy - (pos.y() - self.height() / 2) / k
        self.update()
        event.accept()

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt)
        self._mouse = None
        if self._hover is not None:
            self._hover = None
            if self._mode == "overview":
                self.family_hovered.emit(-1)
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt)
        key = event.key()
        if self._mode == "family":
            moves = {
                Qt.Key.Key_Left: "parent",
                Qt.Key.Key_Right: "child",
                Qt.Key.Key_Up: "previous",
                Qt.Key.Key_Down: "next",
            }
            if key in moves:
                self.navigate(moves[key])
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._selected is not None:
                self.version_activated.emit(self._selected)
                return
            if key == Qt.Key.Key_Escape:
                self.overview_requested.emit()
                return
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.35)
        elif key == Qt.Key.Key_Minus:
            self.zoom_by(1 / 1.35)
        elif key == Qt.Key.Key_0:
            self.fit()
        else:
            super().keyPressEvent(event)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            node = self.node_at(QPointF(event.pos())) if self._mode == "family" else None
            if node is not None and node.version is not None:
                QToolTip.showText(event.globalPos(), self.tooltip_for(node.version, self.version_label(node.key)), self)
            elif node is not None and node.pseudo:
                QToolTip.showText(event.globalPos(), "Zur Uebersicht aller Familien", self)
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().event(event)

    @staticmethod
    def tooltip_for(version: EvolutionVersion, label: str = "") -> str:
        lines = [label or change_text(version.label) or ("Prompt " + str(version.key))]
        if version.first_time:
            stamp = datetime.datetime.fromtimestamp(version.first_time / 1_000_000_000)
            lines.append("Entstanden: " + stamp.strftime("%d.%m.%Y %H:%M"))
        lines.append("Bilder: " + str(version.image_count))
        if len(version.members) > 1:
            lines.append("Laeufe des Prompts: " + str(len(version.members)))
        if not version.is_root:
            lines.append("Naehe zur Elternversion: " + format(version.similarity, ".2f").replace(".", ","))
        lines.append("")
        lines.append("Doppelklick oeffnet alle Bilder dieser Version")
        return "\n".join(lines)

    # Zeichnen -----------------------------------------------------------------

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt)
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        pal = self._palette
        painter.fillRect(self.rect(), pal.surface)
        if self._mode == "empty" or not self._nodes:
            painter.setPen(pal.text_muted)
            painter.drawText(
                self.rect().adjusted(24, 24, -24, -24),
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                self._message,
            )
            return
        painter.save()
        painter.translate(self.width() / 2 - self._cx * self._k, self.height() / 2 - self._cy * self._k)
        painter.scale(self._k, self._k)
        if self._mode == "overview":
            self._paint_overview(painter)
        else:
            self._paint_family(painter)
        painter.restore()
        font = QFont(self.font())
        painter.setFont(font)
        metrics = QFontMetricsF(font)
        if self._mode == "overview":
            self._paint_overview_overlay(painter, metrics)
        else:
            self._paint_family_overlay(painter, metrics)

    def _pen(self, color: QColor, width: float, *, cosmetic: bool = True) -> QPen:
        pen = QPen(color, width)
        pen.setCosmetic(cosmetic)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        return pen

    def _round_pixmap(self, image_id: int | None, radius: float) -> QPixmap | None:
        """Das Bild als Kreis, in einer von drei Groessen zwischengespeichert."""
        if image_id is None:
            return None
        source = self._pixmaps.get(image_id)
        if source is None or source.isNull():
            return None
        need = radius * self._k * self.devicePixelRatioF() * 2
        size = 64 if need <= 70 else 128 if need <= 140 else 256
        cached = self._round.get((image_id, size))
        if cached is not None:
            return cached
        result = QPixmap(size, size)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addEllipse(QRectF(0, 0, size, size))
        painter.setClipPath(clip)
        scaled = source.scaled(
            size, size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawPixmap(QPointF((size - scaled.width()) / 2, (size - scaled.height()) / 2), scaled)
        painter.end()
        self._round[(image_id, size)] = result
        return result

    def _paint_image_circle(self, painter: QPainter, x: float, y: float, r: float, image_id: int | None) -> None:
        pixmap = self._round_pixmap(image_id, r)
        if pixmap is not None:
            painter.drawPixmap(QRectF(x - r, y - r, 2 * r, 2 * r), pixmap, QRectF(pixmap.rect()))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._palette.placeholder)
            painter.drawEllipse(QPointF(x, y), r, r)

    def _paint_family(self, painter: QPainter) -> None:
        pal = self._palette
        graph = self._graph
        path = set(graph.path_to_root(self._selected)) if self._selected is not None else set()
        self._chips = []
        muted = QColor(pal.text_muted)
        muted.setAlpha(150)
        for node in self._nodes:
            version = node.version
            if version is None or version.parent is None:
                continue
            parent = self._by_key.get(version.parent)
            if parent is not None:
                on_path = version.key in path and parent.key in path
                self._paint_edge(painter, parent, node, pal.accent if on_path else muted, on_path)
        if self._all is not None:
            self._paint_all(painter)
        for node in self._nodes:
            if node.version is not None:
                self._paint_version(painter, node)
        selected = self._by_key.get(self._selected) if self._selected is not None else None
        if selected is not None and self._k > 0.4:
            self._paint_fan(painter, selected)

    def _paint_edge(self, painter: QPainter, a: _Node, b: _Node, color: QColor, on_path: bool) -> None:
        rb = b.r * b.scale
        if rb < 1:
            return
        x0, y0 = a.x + a.r * a.scale, a.y
        x1, y1 = b.x - rb - 5, b.y
        mx = (x0 + x1) / 2
        curve = QPainterPath(QPointF(x0, y0))
        curve.cubicTo(QPointF(mx, y0), QPointF(mx, y1), QPointF(x1, y1))
        painter.setPen(self._pen(color, 3.2 if on_path else 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(curve)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([QPointF(x1 + 4, y1), QPointF(x1 - 6, y1 - 5), QPointF(x1 - 6, y1 + 5)]))
        self._chips.append((QPointF((x0 + 6 * mx + x1) / 8, (y0 + y1) / 2), b.version))

    def _paint_all(self, painter: QPainter) -> None:
        """Der Knoten 'Alle Familien': die Wurzel ueber allen Familien."""
        pal = self._palette
        node = self._all
        root = self._by_key.get(self._graph.root)
        r = node.r * node.scale
        if r < 1 or root is None:
            return
        dashed = self._pen(pal.text_muted, 1.6)
        dashed.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(dashed)
        painter.drawLine(QPointF(node.x + r, node.y), QPointF(root.x - root.r * root.scale - 6, root.y))
        painter.setPen(self._pen(pal.accent if self._hover is node else pal.border, 2.0))
        painter.setBrush(pal.window)
        painter.drawEllipse(QPointF(node.x, node.y), r, r)
        dots = (pal.accent, pal.change_added, pal.change_changed, pal.accent_hover,
                pal.change_removed, pal.accent_dim, pal.text_muted)
        painter.setPen(Qt.PenStyle.NoPen)
        for index, color in enumerate(dots):
            angle, distance = index * 2.4, (5 + index * 2) * node.scale
            size = (3 + index % 3) * node.scale
            painter.setBrush(color)
            painter.drawEllipse(
                QPointF(node.x + math.cos(angle) * distance, node.y + math.sin(angle) * distance), size, size
            )

    def _paint_version(self, painter: QPainter, node: _Node) -> None:
        pal = self._palette
        version = node.version
        r = node.r * node.scale
        if r < 0.5:
            return
        x, y = node.x, node.y
        for offset in range(min(2, version.image_count - 1), 0, -1):
            painter.setPen(self._pen(pal.tile_border, 1.2))
            painter.setBrush(pal.placeholder)
            painter.drawEllipse(QPointF(x + 5 * offset, y - 5 * offset), r, r)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90 if pal.dark else 40))
        painter.drawEllipse(QPointF(x + 2, y + 4), r, r)
        self._paint_image_circle(painter, x, y, r, version.newest_image_id)
        self._paint_ring(painter, x, y, r, version)
        if node.key == self._selected:
            painter.setPen(self._pen(pal.accent, 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(x, y), r + 8, r + 8)
        elif node is self._hover:
            hover = QColor(pal.text)
            hover.setAlpha(140)
            painter.setPen(self._pen(hover, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(x, y), r + 6, r + 6)

    def _paint_ring(self, painter: QPainter, x: float, y: float, r: float, version: EvolutionVersion) -> None:
        """Der Ring sagt, was sich aenderte; Anteile wie die Zahl der Stellen."""
        pal = self._palette
        rect = QRectF(x - r, y - r, 2 * r, 2 * r)
        width = 4.0
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if version.is_root:
            painter.setPen(self._pen(pal.accent, width, cosmetic=False))
            painter.drawEllipse(rect)
            return
        parts = [
            (len(version.added), pal.change_added),
            (len(version.changed), pal.change_changed),
            (len(version.removed), pal.change_removed),
        ]
        parts = [(count, color) for count, color in parts if count]
        if not parts:
            painter.setPen(self._pen(pal.text_muted, width, cosmetic=False))
            painter.drawEllipse(rect)
            return
        total = sum(count for count, _ in parts)
        gap = 8.0 if len(parts) > 1 else 0.0
        start = 90.0
        for count, color in parts:
            span = 360.0 * count / total
            painter.setPen(self._pen(color, width, cosmetic=False))
            painter.drawArc(rect, int((start - gap / 2) * 16), int(-(span - gap) * 16))
            start -= span

    def _paint_fan(self, painter: QPainter, node: _Node) -> None:
        """Kranz aus den Bildern der gewaehlten Version, das neueste zuerst."""
        ids = node.version.image_ids[:FAN_MAX]
        if len(ids) < 2 or node.scale < 1.0:
            return
        count = len(ids)
        distance = node.r + 21
        radius = 9.0
        for index, image_id in enumerate(ids):
            angle = -math.pi / 2 + (index - (count - 1) / 2) * 0.38
            cx, cy = node.x + math.cos(angle) * distance, node.y + math.sin(angle) * distance
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._palette.surface)
            painter.drawEllipse(QPointF(cx, cy), radius + 1.5, radius + 1.5)
            self._paint_image_circle(painter, cx, cy, radius, image_id)

    def _paint_family_overlay(self, painter: QPainter, metrics: QFontMetricsF) -> None:
        k = self._k
        path = set(self._graph.path_to_root(self._selected)) if self._selected is not None else set()
        if k >= CHIP_ZOOM:
            for point, version in self._chips:
                screen = self._to_screen(point.x(), point.y())
                self._chip(painter, metrics, screen.x(), screen.y(), version)
        for node in self._nodes:
            if node.scale < 0.95:
                continue
            point = self._to_screen(node.x, node.y)
            r = node.r * k
            if node.pseudo:
                # Ueber dem Knoten: darunter steht schon der Name des Ausgangsprompts.
                self._label(painter, metrics, point.x(), point.y() - r - 16, "Alle Familien", node is self._hover)
                continue
            version = node.version
            if version.image_count > 1 and r >= 13:
                self._badge(painter, metrics, point.x() + r * 0.74, point.y() + r * 0.74, "×" + str(version.image_count))
            selected = node.key == self._selected
            hovered = node is self._hover
            if not (selected or hovered or k >= LABEL_ZOOM or node.key in path):
                continue
            below = selected or version.depth % 2 == 0
            if below:
                label_y = point.y() + r + 17
            else:
                label_y = point.y() - r - (24 if version.image_count > 1 else 17)
            text = _short(self.version_label(node.key), 40 if selected or hovered else 24)
            self._label(painter, metrics, point.x(), label_y, text, selected)

    def _paint_overview(self, painter: QPainter) -> None:
        pal = self._palette
        for node in self._nodes:
            family = node.family
            match = self.matches(family)
            painter.setOpacity(1.0 if match else 0.15)
            self._paint_image_circle(painter, node.x, node.y, node.r, family.newest_image_id)
            hot = node is self._hover or (bool(self._filter) and match)
            painter.setPen(self._pen(pal.accent if hot else pal.border, 3.0 if node is self._hover else 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(node.x, node.y), node.r, node.r)
        painter.setOpacity(1.0)

    def _paint_overview_overlay(self, painter: QPainter, metrics: QFontMetricsF) -> None:
        k = self._k
        for node in self._nodes:
            r = node.r * k
            if r < 30 or not self.matches(node.family):
                continue
            point = self._to_screen(node.x, node.y)
            text = _short(node.family.label or ("Familie " + str(node.key)), max(10, int(r / 4.2)))
            self._label(painter, metrics, point.x(), point.y() + r * 0.55, text, False)
        node = self._hover
        if node is None or self._mouse is None or node.family is None:
            return
        family = node.family
        lines = [
            _short(family.label or ("Familie " + str(family.cluster_id)), 60),
            str(family.version_count) + (" Version" if family.version_count == 1 else " Versionen")
            + " · " + str(family.image_count) + (" Bild" if family.image_count == 1 else " Bilder"),
        ]
        pal = self._palette
        width = max(metrics.horizontalAdvance(line) for line in lines) + 20
        height = metrics.height() * 2 + 16
        x = _clamp(self._mouse.x() + 16, 6, self.width() - width - 6)
        y = _clamp(self._mouse.y() + 16, 6, self.height() - height - 6)
        background = QColor(pal.window)
        background.setAlpha(245)
        painter.setPen(self._pen(pal.border, 1.0))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(x, y, width, height), 6, 6)
        painter.setPen(pal.text)
        painter.drawText(QRectF(x + 10, y + 6, width - 20, metrics.height()), int(Qt.AlignmentFlag.AlignLeft), lines[0])
        painter.setPen(pal.text_muted)
        painter.drawText(
            QRectF(x + 10, y + 8 + metrics.height(), width - 20, metrics.height()),
            int(Qt.AlignmentFlag.AlignLeft),
            lines[1],
        )

    def _label(self, painter: QPainter, metrics: QFontMetricsF, x: float, y: float, text: str, strong: bool) -> None:
        pal = self._palette
        font = QFont(painter.font())
        font.setBold(strong)
        painter.setFont(font)
        width = QFontMetricsF(font).horizontalAdvance(text)
        height = metrics.height()
        rect = QRectF(x - width / 2 - 6, y - height / 2 - 2, width + 12, height + 4)
        background = QColor(pal.window)
        background.setAlpha(230)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(pal.text)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
        font.setBold(False)
        painter.setFont(font)

    def _badge(self, painter: QPainter, metrics: QFontMetricsF, x: float, y: float, text: str) -> None:
        pal = self._palette
        width = metrics.horizontalAdvance(text) + 12
        height = metrics.height() + 2
        background = QColor(pal.tile_background)
        background.setAlpha(225)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        rect = QRectF(x - width / 2, y - height / 2, width, height)
        painter.drawRoundedRect(rect, height / 2, height / 2)
        painter.setPen(pal.text)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)

    def _chip(self, painter: QPainter, metrics: QFontMetricsF, x: float, y: float, version: EvolutionVersion) -> None:
        """Marke an der Kante: wie viele Stellen ergaenzt, geaendert, entfernt."""
        pal = self._palette
        parts = [
            ("+" + str(len(version.added)), pal.change_added, len(version.added)),
            ("~" + str(len(version.changed)), pal.change_changed, len(version.changed)),
            ("−" + str(len(version.removed)), pal.change_removed, len(version.removed)),
        ]
        parts = [part for part in parts if part[2]]
        if not parts:
            return
        widths = [metrics.horizontalAdvance(text) for text, _color, _count in parts]
        width = sum(widths) + 8 * (len(parts) - 1) + 14
        height = metrics.height() + 2
        background = QColor(pal.window)
        background.setAlpha(240)
        painter.setPen(self._pen(pal.border, 1.0))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(x - width / 2, y - height / 2, width, height), height / 2, height / 2)
        cursor = x - width / 2 + 7
        for (text, color, _count), text_width in zip(parts, widths):
            painter.setPen(color)
            painter.drawText(QRectF(cursor, y - height / 2, text_width + 1, height), int(Qt.AlignmentFlag.AlignCenter), text)
            cursor += text_width + 8
