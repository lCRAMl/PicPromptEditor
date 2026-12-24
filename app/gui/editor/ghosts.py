"""Entfernte Zeilen: was die Elternversion hatte und dieser Prompt nicht mehr.

Der Evolutionsgraph sagt am Ring, DASS eine Version etwas entfernt hat. Der
Editor zeigt, WAS: die fehlenden Zeilen der Elternversion stehen durchgestrichen
an ihrer alten Stelle, und bei einer geaenderten Zeile steht die alte
durchgestrichen ueber der neuen. Diese Zeilen gehoeren nicht zum Prompt - der
Editor laesst sie beim Kopieren und Suchen weg (siehe PromptEditor).

Verglichen wird zeilenweise zwischen den beiden Prompttexten, nicht ueber die
Segment-Ids des Baums. Nur so steht eine entfernte Zeile wieder dort, wo sie
war; die Ids sagen, was fehlt, aber nicht, wo es stand.
"""

from __future__ import annotations

from difflib import SequenceMatcher


def document_lines(text: str) -> list[str]:
    """Die Zeilen so, wie QPlainTextEdit sie als Bloecke anlegt.

    setPlainText() macht aus CRLF, CR und LF gleichermassen einen Umbruch.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def removed_lines(parent_text: str, text: str) -> list[tuple[int, str]]:
    """(Zeilennummer im Prompt, alte Zeile) fuer jede weggefallene Zeile.

    Die Zeilennummer sagt, VOR welcher Zeile des Prompts die alte Zeile
    einzuschieben ist; sie darf gleich der Zeilenzahl sein (ans Ende).
    Verglichen wird ohne fuehrende und folgende Leerzeichen, damit eine
    verschobene Einrueckung nicht als Aenderung zaehlt. Leerzeilen werden nie
    als entfernt gezeigt.
    """
    old = document_lines(parent_text or "")
    new = document_lines(text or "")
    matcher = SequenceMatcher(None, [line.strip() for line in old], [line.strip() for line in new], autojunk=False)
    found: list[tuple[int, str]] = []
    for tag, i1, i2, j1, _j2 in matcher.get_opcodes():
        if tag not in ("delete", "replace"):
            continue
        for line in old[i1:i2]:
            if line.strip():
                found.append((j1, line.strip()))
    return found
