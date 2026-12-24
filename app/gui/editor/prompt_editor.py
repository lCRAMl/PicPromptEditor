"""Prompt-Editor.

In M1 schreibgeschuetzt (Einstellung ui.editor_read_only). Der Benutzer liest
und kopiert; ein Rueckschreiben auf das NAS ist bewusst nicht umgesetzt, weil es
atomares Schreiben, Konflikterkennung gegen die Datei-Zeitstempel und eine
anschliessende Neuanalyse erfordert.

Syntaxhervorhebung und Segmentsuche kommen mit der Parsing-Engine in M3. Die
Kontextmenue-Eintraege dafuer sind bereits vorhanden und deaktiviert, damit die
Bedienung sich nicht mehr aendert, wenn die Funktion dazukommt.
"""

from __future__ import annotations

import bisect
from dataclasses import replace

from PyQt6.QtCore import QMimeData, QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QMenu, QPlainTextEdit, QTextEdit, QWidget

from app.dto.models import PromptData
from app.gui.common.offsets import translate
from app.gui.editor.ghosts import document_lines
from app.gui.editor.highlighter import SegmentHighlighter, SegmentSpan
from app.gui.colors import Palette
from app.gui.common.controls import halo_scrollbars


class PromptEditor(QPlainTextEdit):
    """segment_action(str, markierter_text)"""

    segment_action = pyqtSignal(str, str)

    def __init__(
        self,
        font_size: int = 10,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._prompt: PromptData | None = None
        #: Spannen aus der Datenbank, unveraendert - umgerechnet wird bei jeder
        #: Anzeige, weil eingeschobene Zeilen die Positionen verschieben.
        self._raw_spans: list[SegmentSpan] = []
        #: Entfernte Zeilen der Elternversion (siehe set_removed_lines): die
        #: Blocknummern im Dokument und je Promptzeile die Verschiebung, die
        #: die davor eingeschobenen Zeilen verursachen.
        self._ghost_blocks: frozenset[int] = frozenset()
        self._line_starts: list[int] = []
        self._line_shift: list[int] = []

        if palette is None:
            from app.gui.colors import LIGHT

            palette = LIGHT
        self._palette = palette
        self.highlighter = SegmentHighlighter(self.document(), palette)

        halo_scrollbars(self)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self.set_font_size(font_size)
        self.setPlaceholderText("Kein Prompt geladen")

    # Inhalt -------------------------------------------------------------------

    @property
    def prompt(self) -> PromptData | None:
        return self._prompt

    def set_font_size(self, points: int) -> None:
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(points)
        self.setFont(font)

    def show_prompt(self, prompt: PromptData | None) -> None:
        self._prompt = prompt
        self._raw_spans = []
        self._reset_ghosts()
        self.highlighter.clear_spans()
        if prompt is None:
            self.clear()
            self.setPlaceholderText("Zu diesem Bild existiert kein Prompt")
            return
        self.setPlainText(prompt.text)
        self.moveCursor(self.textCursor().MoveOperation.Start)

    def show_aligned(self, prompt: PromptData | None, text: str) -> None:
        """Zeigt den ausgerichteten Text statt des urspruenglichen.

        Fuer die Vergleichsansicht: dort stehen zwischen den Zeilen
        Leerzeilen, damit beide Seiten auf gleicher Hoehe liegen.
        """
        self._prompt = prompt
        self._raw_spans = []
        self._reset_ghosts()
        self.highlighter.clear_spans()
        self.setExtraSelections([])
        self.setPlainText(text)
        self.moveCursor(self.textCursor().MoveOperation.Start)

    def set_segment_spans(self, spans: list[SegmentSpan]) -> None:
        """Uebernimmt die Segmentstatistik des aktuellen Prompts.

        Die Zeichenpositionen stammen aus der Datenbank und zaehlen im
        ROHTEXT der Datei. Qt zaehlt anders: setPlainText() wandelt jedes
        Wagenruecklauf-Zeilenvorschub-Paar in einen einzelnen Umbruch, das
        Wagenrueckluf-Zeichen verschwindet also aus dem Dokument.

        Bei einer Datei mit Windows-Zeilenenden verschiebt sich die
        Hervorhebung dadurch mit jeder vorangehenden Zeile um ein weiteres
        Zeichen nach links. Nach drei Zeilen zerfaellt "stylize" in ein
        farbloses "sty" und ein andersfarbiges "lize" - mitten im Wort.
        Deshalb werden die Positionen hier umgerechnet.
        """
        self._raw_spans = list(spans)
        self.highlighter.set_spans(self._translate(spans))

    def _translate(self, spans: list[SegmentSpan]) -> list[SegmentSpan]:
        """Rechnet Rohtextpositionen in Dokumentpositionen um.

        Zwei Schritte: erst das verworfene Wagenruecklauf-Zeichen (offsets),
        dann die eingeschobenen entfernten Zeilen. Das Ende einer Spanne wird
        ueber ihr letztes Zeichen verschoben - ein Satz, der am Zeilenende
        aufhoert, darf nicht ueber die folgende eingeschobene Zeile reichen.
        """
        raw = self._prompt.text if self._prompt is not None else ""
        translated = translate(spans, raw)
        if not self._ghost_blocks:
            return translated
        return [
            replace(
                span,
                start=self._shift(span.start),
                end=self._shift(span.end - 1) + 1 if span.end > span.start else self._shift(span.end),
            )
            for span in translated
        ]

    # Entfernte Zeilen ---------------------------------------------------------

    def set_removed_lines(self, ghosts) -> None:
        """Schiebt entfernte Zeilen der Elternversion durchgestrichen ein.

        `ghosts` sind Paare (Zeilennummer im Prompt, alte Zeile), wie
        `removed_lines` sie liefert. Die Zeilen stehen im Dokument, gehoeren
        aber nicht zum Prompt: Kopieren, Ziehen, "Gesamten Prompt kopieren"
        und die Segmentsuche lassen sie weg (`createMimeDataFromSelection`,
        `prompt_text`, `selected_text`). Ein neuer Prompt raeumt sie ab.
        """
        if self._prompt is None:
            return
        ghosts = sorted(ghosts or (), key=lambda ghost: ghost[0])
        self._reset_ghosts()
        if not ghosts:
            self.setPlainText(self._prompt.text)
            self.highlighter.set_spans(self._translate(self._raw_spans))
            return

        lines = document_lines(self._prompt.text)
        display: list[str] = []
        blocks: set[int] = set()
        shifts: list[int] = []
        starts: list[int] = []
        extra = 0
        position = 0
        index = 0
        for number, line in enumerate(lines):
            while index < len(ghosts) and ghosts[index][0] <= number:
                blocks.add(len(display))
                display.append(ghosts[index][1])
                extra += len(ghosts[index][1]) + 1
                index += 1
            starts.append(position)
            shifts.append(extra)
            display.append(line)
            position += len(line) + 1
        for _number, text in ghosts[index:]:
            blocks.add(len(display))
            display.append(text)

        self._ghost_blocks = frozenset(blocks)
        self._line_starts = starts
        self._line_shift = shifts
        # Erst die Bloecke bekannt geben, dann den Text setzen: so ist schon
        # der erste Zeichenlauf richtig eingefaerbt.
        self.highlighter.set_ghost_blocks(blocks)
        self.setPlainText("\n".join(display))
        self.highlighter.set_spans(self._translate(self._raw_spans))
        self._mark_ghost_lines()
        self.moveCursor(self.textCursor().MoveOperation.Start)

    @property
    def removed_line_count(self) -> int:
        return len(self._ghost_blocks)

    def prompt_text(self) -> str:
        """Der angezeigte Prompt ohne eingeschobene Zeilen."""
        if not self._ghost_blocks:
            return self.toPlainText()
        parts = []
        block = self.document().firstBlock()
        while block.isValid():
            if block.blockNumber() not in self._ghost_blocks:
                parts.append(block.text())
            block = block.next()
        return "\n".join(parts)

    def createMimeDataFromSelection(self) -> QMimeData:  # noqa: N802 (Qt)
        """Kopieren und Ziehen ohne die eingeschobenen Zeilen."""
        if not self._ghost_blocks:
            return super().createMimeDataFromSelection()
        data = QMimeData()
        data.setText(self._selection_without_ghosts())
        return data

    def _selection_without_ghosts(self) -> str:
        cursor = self.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        if start == end:
            return ""
        parts = []
        block = self.document().findBlock(start)
        while block.isValid() and block.position() <= end:
            if block.blockNumber() not in self._ghost_blocks:
                text = block.text()
                offset = block.position()
                first = max(start, offset) - offset
                last = min(end, offset + len(text)) - offset
                parts.append(text[first:last] if last > first else "")
            block = block.next()
        return "\n".join(parts)

    def _shift(self, position: int) -> int:
        line = bisect.bisect_right(self._line_starts, position) - 1
        line = max(0, min(line, len(self._line_shift) - 1))
        return position + self._line_shift[line] if self._line_shift else position

    def _reset_ghosts(self) -> None:
        if self._ghost_blocks:
            self._ghost_blocks = frozenset()
            self._line_starts = []
            self._line_shift = []
            self.highlighter.set_ghost_blocks(())
            self.setExtraSelections([])

    def _mark_ghost_lines(self) -> None:
        """Hinterlegt die eingeschobenen Zeilen ueber die ganze Breite.

        Durchgestrichen allein las sich wie ein Tippfehler im Prompt; die
        Flaeche zeigt, dass die Zeile nicht dazugehoert.
        """
        selections = []
        for number in sorted(self._ghost_blocks):
            block = self.document().findBlockByNumber(number)
            if not block.isValid():
                continue
            entry = QTextEdit.ExtraSelection()
            entry.format.setBackground(self._palette.diff_removed)
            entry.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            cursor = QTextCursor(block)
            cursor.clearSelection()
            entry.cursor = cursor
            selections.append(entry)
        self.setExtraSelections(selections)

    def set_filler_lines(self, lines, color) -> None:
        """Faerbt eingeschobene Leerzeilen ueber die ganze Zeilenbreite.

        Ueber Extraauswahl statt ueber den Highlighter: eine leere Zeile hat
        kein Zeichen, das sich einfaerben liesse. FullWidthSelection faerbt
        dagegen die Zeile als Ganzes - auch die leere.

        Der Text bleibt dabei unberuehrt. Ihn mit Leerzeichen aufzufuellen
        waere der naheliegende Weg gewesen und haette beim Herauskopieren
        unsichtbaren Unrat hinterlassen.
        """
        auswahl = []
        document = self.document()
        for nummer in lines:
            block = document.findBlockByNumber(int(nummer))
            if not block.isValid():
                continue
            eintrag = QTextEdit.ExtraSelection()
            eintrag.format.setBackground(color)
            eintrag.format.setProperty(
                QTextFormat.Property.FullWidthSelection, True
            )
            cursor = QTextCursor(block)
            cursor.clearSelection()
            eintrag.cursor = cursor
            auswahl.append(eintrag)
        self.setExtraSelections(auswahl)

    def set_change_tokens(self, added, changed) -> None:
        """Hebt hervor, was sich gegenueber dem Elternknoten geaendert hat.

        Wird vom Evolutionsbaum gesetzt: die Spalte "Aenderung" nennt nur die
        Anzahl, der Editor zeigt die Stelle.
        """
        self.highlighter.set_change_tokens(added, changed)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette
        self.highlighter.set_palette_colors(palette)
        if self._ghost_blocks:
            self._mark_ghost_lines()

    def clear_prompt(self) -> None:
        self._prompt = None
        self._raw_spans = []
        self._reset_ghosts()
        self.highlighter.clear_spans()
        self.clear()
        self.setPlaceholderText("Kein Prompt geladen")

    def segment_under_cursor(self) -> str:
        """Text des Segments an der Cursorposition.

        Ohne eigene Auswahl ist damit trotzdem eine Segmentsuche moeglich: ein
        Rechtsklick mitten in einen Satz genuegt.
        """
        span = self.highlighter.span_at(self.textCursor().position())
        if span is None:
            return ""
        return self.toPlainText()[span.start : span.end]

    def selected_text(self) -> str:
        if self._ghost_blocks:
            return self._selection_without_ghosts().strip()
        return self.textCursor().selectedText().strip()

    # Kontextmenue -------------------------------------------------------------

    def _show_menu(self, position: QPoint) -> None:
        menu = QMenu(self)
        selection = self.selected_text() or self.segment_under_cursor()

        copy_action = menu.addAction("Kopieren")
        copy_action.setEnabled(bool(selection))
        copy_all = menu.addAction("Gesamten Prompt kopieren")
        copy_all.setEnabled(bool(self.prompt_text()))
        menu.addSeparator()

        entries = [
            ("search_segment", "Segment suchen", bool(selection)),
            ("similar", "Aehnliche Prompts finden", True),
            ("evolution", "Prompt Evolution oeffnen", True),
        ]
        for action_id, label, available in entries:
            text = label
            if action_id == "search_segment" and selection:
                shortened = selection if len(selection) <= 40 else selection[:39] + "…"
                text = 'Segment suchen: "' + shortened + '"'
            action = menu.addAction(text)
            action.setData(action_id)
            action.setEnabled(bool(available))  # Evolution ab M6

        chosen = menu.exec(self.mapToGlobal(position))
        if chosen is None:
            return
        if chosen is copy_action:
            self.copy()
        elif chosen is copy_all:
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(self.prompt_text())
        elif chosen.data():
            self.segment_action.emit(str(chosen.data()), selection)
