"""Entfernte Zeilen der Elternversion im Prompt-Editor.

Gemeldet: "wenn sachen aus dem prompt geloescht werden, wird das nicht
angezeigt ... das sollte angezeigt werden, aber keinen einfluss auf prompt
kopieren oder dergleichen haben." Der Editor schiebt die fehlenden Zeilen
durchgestrichen ein; Kopieren, Ziehen und Suchen lassen sie weg.
"""

from __future__ import annotations

import pytest

from app.dto.models import PromptData
from app.gui.editor.ghosts import document_lines, removed_lines
from app.gui.editor.highlighter import SegmentSpan

PARENT = "\r\n".join([
    "portrait of a woman on a rooftop at dusk",
    "warm golden sunlight",
    "soft rim light from the left",
    "cinematic editorial style",
    "shallow depth of field",
    "85mm lens",
])
TEXT = "\r\n".join([
    "portrait of a woman on a rooftop at dusk",
    "cold blue hour light",
    "cinematic editorial style",
    "85mm lens",
    "wind in the hair",
])


class TestZeilenvergleich:
    def test_entfernte_und_ersetzte_zeilen_an_ihrer_stelle(self) -> None:
        assert removed_lines(PARENT, TEXT) == [
            (1, "warm golden sunlight"),
            (1, "soft rim light from the left"),
            (3, "shallow depth of field"),
        ]

    def test_nur_ergaenzt_heisst_nichts_entfernt(self) -> None:
        assert removed_lines("a\nb", "a\nb\nc") == []

    def test_entfernt_am_ende(self) -> None:
        assert removed_lines("a\nb\nc", "a\nb") == [(2, "c")]

    def test_leerzeilen_und_einrueckung_zaehlen_nicht(self) -> None:
        assert removed_lines("a\n\n  b  \nc", "a\nb\nc") == []

    def test_ohne_elterntext(self) -> None:
        assert removed_lines("", "a") == []

    def test_zeilen_wie_qt_sie_anlegt(self) -> None:
        assert document_lines("a\r\nb\rc\nd") == ["a", "b", "c", "d"]


def _prompt(text: str = TEXT) -> PromptData:
    return PromptData(
        id=1, filename="p.txt", full_path="p.txt", text=text, encoding="utf-8",
        token_count=0, word_count=0, is_present=True, file_size=0, modified_time=0,
    )


@pytest.fixture
def editor(qapp):
    from app.gui.colors import DARK
    from app.gui.editor.prompt_editor import PromptEditor

    widget = PromptEditor(10, DARK)
    widget.resize(600, 300)
    widget.show_prompt(_prompt())
    start = TEXT.index("wind in")
    widget.set_segment_spans([
        SegmentSpan(start, start + len("wind in the hair"), 3.0, 1, False, "sentence", 21),
    ])
    yield widget
    widget.deleteLater()


class TestEditor:
    def test_zeilen_stehen_durchgestrichen_im_editor(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        assert editor.removed_line_count == 3
        zeilen = editor.toPlainText().split("\n")
        assert zeilen[1:3] == ["warm golden sunlight", "soft rim light from the left"]
        assert zeilen[5] == "shallow depth of field", "nach cinematic, vor 85mm"
        block = editor.document().findBlockByNumber(1)
        formate = block.layout().formats()
        assert formate and all(f.format.fontStrikeOut() for f in formate)

    def test_der_prompt_selbst_bleibt_unberuehrt(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        assert editor.prompt_text() == TEXT.replace("\r\n", "\n")

    def test_kopieren_laesst_die_zeilen_weg(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        editor.selectAll()
        kopiert = editor.createMimeDataFromSelection().text()
        assert kopiert == TEXT.replace("\r\n", "\n")
        assert "warm golden" not in kopiert

    def test_teilauswahl_ueber_eine_eingeschobene_zeile(self, editor) -> None:
        from PyQt6.QtGui import QTextCursor

        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        text = editor.toPlainText()
        cursor = editor.textCursor()
        cursor.setPosition(text.index("dusk"))
        cursor.setPosition(text.index("cold blue") + 4, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        assert editor.createMimeDataFromSelection().text() == "dusk\ncold"
        assert editor.selected_text() == "dusk\ncold"

    def test_farben_rutschen_um_die_eingeschobenen_zeilen(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        text = editor.toPlainText()
        cursor = editor.textCursor()
        cursor.setPosition(text.index("wind in") + 3)
        editor.setTextCursor(cursor)
        assert editor.segment_under_cursor() == "wind in the hair"

    def test_in_einer_eingeschobenen_zeile_gibt_es_kein_segment(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        cursor = editor.textCursor()
        cursor.setPosition(editor.toPlainText().index("warm golden") + 2)
        editor.setTextCursor(cursor)
        assert editor.segment_under_cursor() == ""

    def test_spaet_eintreffende_spannen_werden_auch_verschoben(self, qapp) -> None:
        """Die Segmentstatistik kommt aus einem Job - oft erst nach den Zeilen."""
        from app.gui.colors import DARK
        from app.gui.editor.prompt_editor import PromptEditor

        widget = PromptEditor(10, DARK)
        try:
            widget.show_prompt(_prompt())
            widget.set_removed_lines(removed_lines(PARENT, TEXT))
            start = TEXT.index("85mm")
            widget.set_segment_spans([SegmentSpan(start, start + 9, 3.0, 1, False, "sentence", 5)])
            cursor = widget.textCursor()
            cursor.setPosition(widget.toPlainText().index("85mm") + 1)
            widget.setTextCursor(cursor)
            assert widget.segment_under_cursor() == "85mm lens"
        finally:
            widget.deleteLater()

    def test_ein_neuer_prompt_raeumt_ab(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        editor.show_prompt(_prompt("ganz\nanders"))
        assert editor.removed_line_count == 0
        assert editor.toPlainText() == "ganz\nanders"
        assert not editor.extraSelections()

    def test_ohne_entferntes_bleibt_alles_beim_alten(self, editor) -> None:
        editor.set_removed_lines([])
        assert editor.removed_line_count == 0
        assert editor.toPlainText() == TEXT.replace("\r\n", "\n")

    def test_eingeschobene_zeilen_sind_hinterlegt(self, editor) -> None:
        editor.set_removed_lines(removed_lines(PARENT, TEXT))
        assert len(editor.extraSelections()) == 3


class TestLegende:
    def test_feld_entfernt_nur_bei_bedarf(self, qapp) -> None:
        from app.gui.colors import DARK
        from app.gui.editor.legend import HighlightLegend

        legende = HighlightLegend(DARK)
        assert legende._removed.isHidden()
        legende.set_removed_visible(True)
        assert not legende._removed.isHidden()
        assert "line-through" in legende._removed.styleSheet()
