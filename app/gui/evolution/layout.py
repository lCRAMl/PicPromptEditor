"""Anordnung des Evolutionsgraphen: Stammbaum und Familienblasen.

Zwei reine Funktionen ohne Qt, damit sie sich ohne Fenster pruefen lassen.

* `tidy_positions` legt die Versionen einer Familie als Stammbaum von links
  nach rechts: x ist die Generation, die Blaetter stehen in zeitlicher Folge
  untereinander, jede Version mittig vor ihren Kindern. Dieselbe Familie sieht
  dadurch bei jedem Oeffnen gleich aus - anders als ein Kraeftelayout.
* `pack_circles` legt die Familien der Uebersicht als dicht gepackte Blasen,
  die groessten in der Mitte.
"""

from __future__ import annotations

import math
from typing import Callable

from app.dto.evolution import EvolutionVersion, VersionGraph


def tidy_positions(
    graph: VersionGraph,
    dx: float,
    dy: float,
    radius: Callable[[EvolutionVersion], float] | None = None,
    gap: float = 40.0,
) -> dict[int, tuple[float, float]]:
    """Position jeder Version in Weltkoordinaten.

    Ohne `radius` stehen die Blaetter im festen Abstand `dy`. Mit `radius`
    rueckt jedes Blatt so dicht an das vorige, wie beide Blasen und `gap` fuer
    die Beschriftung es erlauben - grosse Familien haben viele kleine Blaetter,
    und ein fester Abstand fuer die groesste Blase machte sie unnoetig hoch.
    """
    positions: dict[int, tuple[float, float]] = {}
    if graph.root is None or graph.root not in graph.versions:
        return positions

    rows: dict[int, float] = {}
    next_row = 0.0
    previous_radius: float | None = None
    # Ohne Rekursion: eine Familie hat hoechstens einige hundert Versionen,
    # aber eine lange Kette wuerde sonst an Pythons Rekursionsgrenze stossen.
    stack: list[tuple[int, bool]] = [(graph.root, False)]
    while stack:
        key, children_done = stack.pop()
        version = graph.versions[key]
        children = [child for child in version.children if child in graph.versions]
        if not children:
            if radius is None:
                rows[key] = next_row
                next_row += dy
            else:
                own = radius(version)
                if previous_radius is not None:
                    next_row += previous_radius + own + gap
                rows[key] = next_row
                previous_radius = own
            continue
        if children_done:
            rows[key] = (rows[children[0]] + rows[children[-1]]) / 2
            continue
        stack.append((key, True))
        stack.extend((child, False) for child in reversed(children))

    for key, version in graph.versions.items():
        if key in rows:
            positions[key] = (version.depth * dx, rows[key])
    return positions


class _Link:
    """Glied der Vorderkette: ein Kreis am Rand der bisherigen Packung."""

    __slots__ = ("index", "next", "prev")

    def __init__(self, index: int) -> None:
        self.index = index
        self.next: _Link = self
        self.prev: _Link = self


def pack_circles(radii: list[float], gap: float = 3.0) -> list[tuple[float, float]]:
    """Mittelpunkte fuer Kreise mit diesen Radien, dicht und ohne Ueberlappung.

    Das Verfahren von Wang et al. ("Visualization of large hierarchical data by
    circle packing", 2006) in der Form, die auch d3.packSiblings benutzt: jeder
    neue Kreis legt sich an zwei Kreise der Vorderkette - des aeusseren Randes
    der bisherigen Packung -, die der Mitte am naechsten liegen. Ueberlappt er
    dort einen anderen Randkreis, rueckt die Kette vor und es geht erneut los.
    Die groessten Kreise kommen zuerst und landen so in der Mitte.

    Ein Kraeftelayout waere kuerzer zu schreiben, aber es braucht hunderte
    Durchgaenge ueber alle Paare und laesst trotzdem Ueberlappungen stehen.
    """
    count = len(radii)
    if count == 0:
        return []
    order = sorted(range(count), key=lambda i: -radii[i])
    r = [float(radius) + gap / 2.0 for radius in radii]
    x = [0.0] * count
    y = [0.0] * count

    def place(b: int, a: int, c: int) -> None:
        """Legt c beruehrend an a und b."""
        dx = x[b] - x[a]
        dy = y[b] - y[a]
        d2 = dx * dx + dy * dy
        if not d2:
            x[c] = x[a] + r[c]
            y[c] = y[a]
            return
        a2 = (r[a] + r[c]) ** 2
        b2 = (r[b] + r[c]) ** 2
        if a2 > b2:
            u = (d2 + b2 - a2) / (2 * d2)
            v = math.sqrt(max(0.0, b2 / d2 - u * u))
            x[c] = x[b] - u * dx - v * dy
            y[c] = y[b] - u * dy + v * dx
        else:
            u = (d2 + a2 - b2) / (2 * d2)
            v = math.sqrt(max(0.0, a2 / d2 - u * u))
            x[c] = x[a] + u * dx - v * dy
            y[c] = y[a] + u * dy + v * dx

    def intersects(a: int, b: int) -> bool:
        dr = r[a] + r[b] - 1e-6
        dx = x[b] - x[a]
        dy = y[b] - y[a]
        return dr > 0 and dr * dr > dx * dx + dy * dy

    def score(link: _Link) -> float:
        a, b = link.index, link.next.index
        ab = r[a] + r[b]
        cx = (x[a] * r[b] + x[b] * r[a]) / ab
        cy = (y[a] * r[b] + y[b] * r[a]) / ab
        return cx * cx + cy * cy

    first = order[0]
    if count >= 2:
        second = order[1]
        x[first] = -r[second]
        x[second] = r[first]
    if count >= 3:
        place(order[1], order[0], order[2])
        a, b, c = _Link(order[0]), _Link(order[1]), _Link(order[2])
        a.next = c.prev = b
        b.next = a.prev = c
        c.next = b.prev = a

        i = 3
        while i < count:
            circle = order[i]
            place(a.index, b.index, circle)
            # Den naechsten ueberlappenden Randkreis suchen, abwechselnd vor
            # und hinter dem Paar, je nachdem, welche Seite naeher ist.
            j, k = b.next, a.prev
            sj, sk = r[b.index], r[a.index]
            retry = False
            while True:
                if sj <= sk:
                    if intersects(j.index, circle):
                        b = j
                        a.next, b.prev = b, a
                        retry = True
                        break
                    sj += r[j.index]
                    j = j.next
                else:
                    if intersects(k.index, circle):
                        a = k
                        a.next, b.prev = b, a
                        retry = True
                        break
                    sk += r[k.index]
                    k = k.prev
                if j is k.next:
                    break
            if retry:
                continue

            link = _Link(circle)
            link.prev, link.next = a, b
            a.next = b.prev = link
            b = link
            # Das Randpaar suchen, dessen Beruehrpunkt der Mitte am naechsten liegt.
            best = score(a)
            current = link.next
            while current is not b:
                value = score(current)
                if value < best:
                    a, best = current, value
                current = current.next
            b = a.next
            i += 1

    mx = sum(x) / count
    my = sum(y) / count
    return [(x[i] - mx, y[i] - my) for i in range(count)]
