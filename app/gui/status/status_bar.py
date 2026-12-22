"""Statusleiste.

Spezifikation 08 verlangt ausdruecklich, Warnungen und Fehler NICHT ueber
aufdringliche Dialoge zu zeigen, solange keine Benutzeraktion noetig ist.
Stattdessen: eine dauerhafte Anzeige des Systemzustands, die auf Klick eine
Problemliste oeffnet.

Links steht die Meldungszeile aus QtControlsPyRS (`StatusBar`). Sie haengt
nicht im Layout, sondern schwebt ueber einem Platzhalter: eine lange Meldung
klappt kurz nach oben auf, ohne die Fensteraufteilung zu verschieben, und
Warnungen und Fehler tragen Farbe und einen Balken. Ohne Meldung zeigt sie die
Herkunft der aktuellen Ergebnisse.

Rechts daneben, mit festen Breiten: laufende Hintergrundarbeit,
Fortschritt, Bibliotheksumfang, NAS-Zustand und die Zahl offener Probleme.

**Feste Breiten sind hier keine Kosmetik.** Die Taetigkeitsanzeige nennt
waehrend eines Abgleichs den gerade gelesenen Ordner, und Ordnerpfade sind
unterschiedlich lang. Ohne feste Breite schiebt jeder neue Pfad die Anzeigen
rechts daneben hin und her. Was nicht hineinpasst, wird in der MITTE gekuerzt:
bei einem Pfad sind Anfang und Ende aussagekraeftig, die Mitte selten.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPalette
from PyQt6.QtWidgets import QLabel, QProgressBar, QSizePolicy, QStatusBar, QWidget
from qt_controls_pyrs import StatusBar as MessageLine

from app.gui.colors import Palette
from app.gui.common.controls import StatusButton, tinted
from app.services.system_service import SystemStatus

#: Feste Breite der Taetigkeitsanzeige. Breit genug fuer einen brauchbaren
#: Ausschnitt eines Pfades, schmal genug, dass daneben noch Platz bleibt.
ACTIVITY_WIDTH = 320

#: Hoehe der Meldungszeile im zusammengeklappten Zustand.
LINE_HEIGHT = 20


def elide(label: QLabel, text: str) -> None:
    """Setzt den Text gekuerzt auf die Breite des Labels.

    Der vollstaendige Text bleibt als Tooltip erreichbar - abgeschnitten heisst
    nicht verloren.
    """
    if not text:
        label.setText("")
        label.setToolTip("")
        return
    metrics = QFontMetrics(label.font())
    label.setText(
        metrics.elidedText(text, Qt.TextElideMode.ElideMiddle, label.width() - 8)
    )
    label.setToolTip(text)


class StatusBar(QStatusBar):
    """problems_requested() - der Benutzer moechte die Problemliste sehen."""

    problems_requested = pyqtSignal()

    def __init__(self, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._origin = "Bereit"
        self._message = ""
        self.setSizeGripEnabled(True)

        # Der Platzhalter haelt die Zeile im Layout frei; die Meldungszeile
        # schwebt darueber und darf nach oben ueber den Inhalt aufklappen.
        self._slot = QWidget()
        self._slot.setFixedHeight(LINE_HEIGHT)
        self._slot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.addWidget(self._slot, 1)
        self._line = MessageLine(self._slot, parent if parent is not None else self)
        self._line.setText(self._origin)
        self._line.details_requested.connect(lambda *_: self.problems_requested.emit())

        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self.clearMessage)

        # Reihenfolge: erst die Taetigkeit (mit dem Pfad), dann der Balken.
        self._activity = QLabel("")
        self._activity.setFixedWidth(ACTIVITY_WIDTH)
        self.addPermanentWidget(self._activity)

        self._progress = QProgressBar()
        self._progress.setMaximumWidth(180)
        self._progress.setMaximumHeight(10)
        self._progress.setTextVisible(False)
        self._progress.hide()
        self.addPermanentWidget(self._progress)

        self._library = QLabel("")
        self.addPermanentWidget(self._library)

        self._nas = QLabel("")
        self.addPermanentWidget(self._nas)

        self._problems = StatusButton("Keine Probleme")
        self._problems.setToolTip("Problemliste oeffnen")
        self._problems.clicked.connect(self.problems_requested.emit)
        self.addPermanentWidget(self._problems)

    def set_palette_colors(self, palette: Palette) -> None:
        self._palette = palette

    # Meldungen ---------------------------------------------------------------

    def showMessage(self, text: str, timeout: int = 0, level: str = "info") -> None:  # noqa: N802
        """Wie QStatusBar.showMessage, aber in der Meldungszeile der Sammlung.

        `level` ist "info", "warning" oder "error". Nach `timeout`
        Millisekunden steht wieder die Herkunft da.
        """
        self._message = str(text)
        self._line.show_message(self._message, level)
        if timeout > 0:
            self._message_timer.start(int(timeout))
        else:
            self._message_timer.stop()

    def currentMessage(self) -> str:  # noqa: N802 - Qt-Namensschema
        return self._message

    def clearMessage(self) -> None:  # noqa: N802 - Qt-Namensschema
        self._message = ""
        self._message_timer.stop()
        self._line.setText(self._origin)

    def message_line(self) -> MessageLine:
        return self._line

    # Anzeige ------------------------------------------------------------------

    def set_origin(self, text: str) -> None:
        """Herkunft der aktuellen Ergebnisse im Thumbnail Explorer."""
        self._origin = text
        if not self._message:
            self._line.setText(text)

    def origin(self) -> str:
        return self._origin

    def set_activity(self, active_jobs: int, text: str) -> None:
        if active_jobs <= 0:
            elide(self._activity, "")
            self._progress.hide()
            return
        label = text or "Hintergrundarbeit"
        if active_jobs > 1:
            label += "  (" + str(active_jobs) + ")"
        elide(self._activity, label)

    def set_progress(self, current: int, total: int) -> None:
        if total <= 0 or current >= total:
            self._progress.hide()
            return
        self._progress.setRange(0, total)
        self._progress.setValue(current)
        self._progress.show()

    def set_status(self, status: SystemStatus) -> None:
        self._library.setText(
            str(status.image_count) + " Bilder / " + str(status.prompt_count) + " Prompts"
        )

        unreachable = [root for root, state in status.nas.items() if state == "open"]
        if unreachable:
            self._nas.setText("NAS: " + str(len(unreachable)) + " nicht erreichbar")
            tinted(self._nas, QPalette.ColorRole.WindowText, self._palette.error)
        elif status.nas:
            self._nas.setText("NAS: erreichbar")
            tinted(self._nas, QPalette.ColorRole.WindowText, None)
        else:
            self._nas.setText("")

        total = status.warnings + status.errors
        if total == 0:
            self._problems.setText("Keine Probleme")
            tinted(self._problems, QPalette.ColorRole.ButtonText, None)
            return
        parts = []
        if status.errors:
            parts.append(str(status.errors) + " Fehler")
        if status.warnings:
            parts.append(str(status.warnings) + " Warnungen")
        self._problems.setText(", ".join(parts))
        colour = self._palette.error if status.errors else self._palette.warning
        tinted(self._problems, QPalette.ColorRole.ButtonText, colour)
