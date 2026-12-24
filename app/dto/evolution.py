"""Datentypen des Evolutionsgraphen: Versionen und Familienuebersicht.

Der gespeicherte Baum (`EvolutionTree`) hat einen Knoten je Prompt. Drei Viertel
davon sind in der echten Bibliothek "unveraendert": weitere Laeufe desselben
Prompts, die als eigene Kinder am ersten Lauf haengen. Fuer die Darstellung
werden sie zu einer **Version** zusammengefasst; der Graph zeigt Versionen,
nicht Prompts. Die Zusammenfassung rechnet `app.analysis.evolution`; diese
Datei haelt nur die Ergebnisse, damit die Oberflaeche sie kennen darf, ohne die
Analyse zu importieren.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvolutionVersion:
    """Eine Version: ein veraenderter Prompt samt seinen unveraenderten Laeufen.

    `key` ist der Prompt, mit dem die Version entstand (der erste Lauf).
    `members` sind alle Prompts der Version in zeitlicher Folge, der erste ist
    `key`. `image_ids` haelt je Prompt ein Bild, das neueste zuerst.
    Die Aenderung (`added`, `removed`, `changed`) ist die des ersten Laufs
    gegenueber der Elternversion.
    """

    key: int
    parent: int | None
    depth: int
    members: tuple[int, ...]
    image_ids: tuple[int, ...]
    image_count: int
    newest_image_id: int | None
    first_time: int
    last_time: int
    similarity: float = 0.0
    label: str = ""
    added: tuple[int, ...] = ()
    removed: tuple[int, ...] = ()
    changed: tuple[tuple[int, int], ...] = ()
    children: list[int] = field(default_factory=list)
    #: Der Prompt, gegen den die Aenderung gerechnet wurde (Elter des ersten
    #: Laufs im Baum). Aus seinem Text zeigt der Editor, was entfernt wurde.
    parent_prompt: int | None = None

    @property
    def is_root(self) -> bool:
        return self.parent is None


@dataclass
class VersionGraph:
    """Die Versionen einer Familie, als Baum mit genau einer Wurzel."""

    cluster_id: int
    root: int | None = None
    versions: dict[int, EvolutionVersion] = field(default_factory=dict)
    #: Prompts, die der Baumbau wegen der Groessengrenze ausgelassen hat.
    truncated: int = 0

    @property
    def size(self) -> int:
        return len(self.versions)

    @property
    def depth(self) -> int:
        return max((v.depth for v in self.versions.values()), default=0)

    @property
    def image_count(self) -> int:
        return sum(v.image_count for v in self.versions.values())

    @property
    def prompt_count(self) -> int:
        return sum(len(v.members) for v in self.versions.values())

    @property
    def label(self) -> str:
        """Der Anfang des Ausgangsprompts - so erkennt man eine Familie wieder."""
        root = self.versions.get(self.root) if self.root is not None else None
        return root.label if root is not None else ""

    def parent_of(self, key: int) -> EvolutionVersion | None:
        version = self.versions.get(key)
        if version is None or version.parent is None:
            return None
        return self.versions.get(version.parent)

    def path_to_root(self, key: int) -> list[int]:
        """Die Entstehungsgeschichte einer Version, von ihr bis zur Wurzel."""
        path: list[int] = []
        current = self.versions.get(key)
        seen: set[int] = set()
        while current is not None and current.key not in seen:
            seen.add(current.key)
            path.append(current.key)
            current = self.versions.get(current.parent) if current.parent is not None else None
        return path

    def version_of_prompt(self, prompt_id: int) -> EvolutionVersion | None:
        for version in self.versions.values():
            if prompt_id in version.members:
                return version
        return None


@dataclass(frozen=True)
class FamilySummary:
    """Eine Familie in der Uebersicht: genug zum Zeichnen und Beschriften."""

    cluster_id: int
    label: str
    version_count: int
    prompt_count: int
    image_count: int
    newest_image_id: int | None
    newest_time: int
