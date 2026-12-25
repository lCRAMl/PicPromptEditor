# PicPromptEditor

Desktop-Werkzeug für Prompt-Engineering und die Verwaltung großer Bild-/Prompt-Bibliotheken
auf einem NAS. Python 3.13, PyQt6, SQLite im WAL-Modus mit FTS5.

Neben jedem Bild liegt eine Textdatei mit dem Prompt, der es erzeugt hat. Ab einigen
tausend Paaren ist diese Ablage nicht mehr überschaubar: man weiß, dass man diese eine
Formulierung schon einmal benutzt hat, findet aber weder die Datei noch die Fassung, die
funktioniert hat. Genau das löst dieses Programm — es liest die Bibliothek ein, zerlegt die
Prompts in Sätze, findet wiederkehrende Bausteine, gruppiert ähnliche Prompts zu Familien
und macht sichtbar, wie eine Familie sich über die Zeit entwickelt hat.

Entwickelt und kalibriert an einer echten Bibliothek mit rund 28.000 Bildern und
7.000 Prompts auf einer SMB-Freigabe.

---

## Was es kann

| | |
|---|---|
| **Einlesen** | Inkrementeller Abgleich über Größe und Zeitstempel statt Volldurchlauf — ein Rescan ohne Änderungen dauert Sekunden, nicht Minuten. Datei-Watcher für lokale Änderungen, periodischer Abgleich als Primärmechanismus, weil SMB Fremdänderungen nicht meldet. |
| **Anzeigen** | Virtualisiertes Kachelraster, das auch bei hunderttausend Einträgen flüssig bleibt. Persistenter WebP-Thumbnailcache in drei Größen; nach dem ersten Durchlauf wird kein Originalbild mehr angefasst. |
| **Suchen** | Volltext über FTS5 sowie Suche nach einzelnen Prompt-Segmenten. Rechtsklick auf einen Satz im Editor findet jeden anderen Prompt, der ihn enthält. |
| **Analysieren** | Prompts werden in Sätze zerlegt (nicht in Komma-Tags — das reale Format ist Langform-Prosa). Der Editor hebt hervor, was diesen Prompt von den anderen unterscheidet, und was bloß Textbaustein ist. |
| **Vergleichen** | Zwei Prompts Zeile für Zeile in WinMerge-Darstellung, mit Wortverfeinerung, synchronem Scrollen und Übersichtsleiste. Einzelne Unterschiede lassen sich übernehmen. |
| **Nachverfolgen** | Ähnliche Prompts werden zu Familien gruppiert; die Prompt Evolution zeigt eine Familie als **Bubble-Stammbaum** aus Versionen mit Vorschaubildern, deren Ring die **Änderung zum Elter** zeigt. Einstieg ist die Übersicht aller Familien. |
| **Aushalten** | Ein NAS-Ausfall legt nichts lahm: Circuit-Breaker, aggregiertes Fehlerprotokoll, Problemliste in der Statusleiste. Kein Dialog, der den Betrieb unterbricht. |

Die Oberfläche ist aus den Bedienelementen von
[QtControlsPyRS](https://github.com/lCRAMl/QtControlsPyRS) gebaut — Tableiste, Ordnerbaum,
Suchfeld, Auswahlfelder, Knöpfe, Bildlaufleisten, Dialoge und Statuszeile im Halo-Stil —,
hell und dunkel, dem Windows-Modus folgend oder fest eingestellt. Unter
**Hilfe → Über** erscheint der Splash aus
[SplashScreenPython](https://github.com/lCRAMl/SplashScreenPython) mit Version und Commit.

---

## Ausführen

Es wird bewusst **kein virtuelles Environment** verwendet (Projektvorgabe); die benötigten
Pakete liegen in der genutzten Python-Installation. Wer neu aufsetzt:

```
pip install -r requirements.txt        # PyQt6, Pillow, numpy, qt-controls-pyrs, qt-splash
pip install -r requirements-dev.txt    # zusätzlich pytest, PyInstaller, OpenCV (Bau)
```

Für die Arbeit an den beiden eigenen Bibliotheken werden sie editierbar aus den
Nachbarprojekten installiert; SplashScreenStudio braucht nur der Bau:

```
pip install -e ..\QtControlsPyRS ..\SplashScreenPython
pip install -e ..\SplashScreenStudio --no-deps
```

Das Splash-Video `app\gui\assets\splashvid\splash_ChristinaRicci.webp` samt
Splash-Projekt ist zu groß für git: In einem frischen Checkout dorthin kopieren
(hergestellt mit [SplashScreenStudio](https://github.com/lCRAMl/SplashScreenStudio),
dieselbe Fassung wie im APIImageGenerator).

```
python -m app                   # Anwendung starten
python -m app --check           # nur Startsequenz prüfen, ohne Oberfläche
python -m app --json            # Systemzustand maschinenlesbar
python -m app --config PFAD     # Konfiguration in einer JSON-Datei statt der Registry
                                #   (Zweitinstanz, Tests)
```

Beim ersten Start ist noch kein Bibliotheksordner eingebunden:
**Datei → Bibliotheksordner hinzufügen**. Danach läuft der Abgleich automatisch, bei jedem
weiteren Start inkrementell. Die Analyse (**Analyse → Prompts analysieren**, danach
**Ähnlichkeiten und Familien berechnen**) läuft im Hintergrund und lässt sich jederzeit
abbrechen.

### Bedienung

Der Tab **Bibliothek** zeigt links den Ordnerbaum über die ganze Höhe, rechts oben die
Volltextsuche, darunter das Kachelraster mit seiner Sortierung und daneben Bild und Prompt
untereinander. Daneben stehen fest die Tabs **Neueste Prompt-Paare** und **Neueste
Vorlagen**; sie werden beim Start und nach jedem Abgleich aufgefrischt. Alle weiteren Tabs
tragen ein × zum Schließen.

| Aktion | Wirkung |
|---|---|
| Klick auf Ordner | lädt den Inhalt in das Kachelraster |
| Klick auf den Pfeil, Doppelklick, ←/→ im Ordnerbaum | Unterordner auf- und zuklappen |
| Rechtsklick auf Ordner | in neuem Tab öffnen, neu einlesen, im Explorer öffnen |
| Klick auf Kachel | lädt Bild und Prompt in die Vorschau |
| Doppelklick auf Kachel | öffnet einen Detailtab mit Bild und Prompt |
| Rechtsklick auf Kachel | ähnliche Prompts, Promptfamilie, Evolution, für Vergleich markieren |
| Rechtsklick im Editor | Segment suchen, ähnliche Verwendungen finden |
| `Strg+F` | Suchfeld fokussieren |
| `Strg+Enter` | aktuelles Ergebnis als eigenen Tab festhalten |
| `Strg+D` | Vergleich der beiden markierten Bilder |
| `Strg+N` / `Strg+Umschalt+N` | zum Tab Neueste Prompt-Paare bzw. Neueste Vorlagen, frisch geladen |
| × oder Mittelklick auf einen Tab | Tab schließen (die drei festen bleiben) |
| `Strg+,` | Einstellungen |
| `F1` | Splash mit Version und Commit |
| `F5` | Bibliothek abgleichen |
| `Strg` + Mausrad im Raster | Kachelgröße ändern |
| Mausrad in der Bildansicht | Zoom; Ziehen schwenkt |

Der Tab **Evolution** zeigt links den Graph, rechts Bild und Prompt der gewählten Version.
Ein Knoten ist eine Version: der geänderte Prompt samt allen unveränderten Läufen danach; das
Bild ist das neueste, die Zahl am Stapel die Bildanzahl. Der Ring sagt, was sich gegenüber
der Elternversion änderte: grün ergänzt, gelb geändert, rot entfernt. Im Prompt rechts steht
Entferntes durchgestrichen an seiner alten Stelle, bei einer geänderten Zeile die alte über
der neuen; Kopieren und Suchen lassen diese Zeilen weg. Geöffnet wird er über
den Rechtsklick auf eine Kachel (dann ist deren Version gewählt) oder über **Analyse →
Evolution: alle Familien**.

| Aktion im Evolution-Tab | Wirkung |
|---|---|
| Klick auf eine Version | Bild und Prompt rechts, die Änderung im Prompt eingefärbt |
| Doppelklick oder `Enter` | alle Bilder der Version in einem neuen Tab |
| `←` `→` / `↑` `↓` | zum Elter oder ersten Kind / zu den Geschwistern |
| Klick auf „Alle Familien“, `Esc` oder Suche | Übersicht aller Familien; ein Klick zoomt in eine hinein |
| Mausrad, Ziehen, `+` `−` `0` | zoomen, verschieben, alles zeigen |

---

## Aufbau

Der Datenfluss geht in eine Richtung, und `tests/test_architecture.py` erzwingt das:
Importe entgegen der Richtung, SQL außerhalb der Repository-Schicht und Dateizugriffe
außerhalb von `app/filesystem` lassen den Testlauf scheitern.

```
core · dto · cache          Querschnitt, keine Rückwärtsabhängigkeit
      ↑
database · config           Verbindungen, Writer-Thread, Migrationen, Einstellungen
      ↑
repositories                der einzige Ort mit SQL
      ↑
filesystem · analysis       Scanner, NAS-Breaker, Thumbnails · Parsing, Ähnlichkeit, Diff
      ↑
jobs · services             drei Threadpools · Qt-Signale nach außen
      ↑
gui                         Fenster, Tabs, Editor, Vergleich, Evolution
```

| Baustein | Ort |
|---|---|
| Fehlerobjekte, Abbruchtoken, Pfade, Textdekodierung | `app/core/` |
| Konfigurationsspeicher (Registry), Bootstrap, Einstellungsschema | `app/config/` |
| Verbindungen, serialisierter Schreibthread, Migrationen | `app/database/` |
| Ordner, Bilder, Prompts, Segmente, Familien, Fehler | `app/repositories/` |
| Scanner, NAS-Circuit-Breaker, Dateizugriff, Thumbnail-Cache, atomares Schreiben | `app/filesystem/` |
| Parsing-Engine: Formate, Sektionen, Gewichte | `app/analysis/parsing/` |
| Ähnlichkeit, Familien, Varianten, Evolution | `app/analysis/` |
| Zeilenvergleich: Ausrichtung, Wortverfeinerung, Blöcke, Übernahme | `app/analysis/textdiff/` |
| JobManager mit drei Pools, Scan-, Thumbnail-, Analysejobs | `app/jobs/` |
| Image-, Prompt-, Index-, Analysis-, Compare-, Evolution-, System-, Watch-Service | `app/services/` |
| Hauptfenster, Ordnerbaum, Kachelraster, Bildansicht, Editor, Statusleiste, Splash | `app/gui/` |
| Die Halo-Widgets aus QtControlsPyRS, auf das Programm eingestellt | `app/gui/common/controls.py` |

### Zwei Entscheidungen, die alles andere prägen

**Genau ein Schreibthread, beliebig viele Leser.** SQLite im WAL-Modus erlaubt das.
Mehrere schreibende Threads laufen unter Last sporadisch auf `database is locked` — ein
Fehlerbild, das schwer zu reproduzieren und teuer zu reparieren ist. Die Beschränkung ist
architektonisch, nicht per Wiederholung abgesichert. Daraus folgt die zweite Regel: **der
GUI-Thread wartet nie auf den Schreibpfad.** Er reiht ein und zeichnet sofort; die
Warteschlange ist FIFO und wird beim Beenden geleert.

**Der normalisierte Satz ist die Analyseeinheit, nicht das Komma-Tag.** Die Prompts dieses
Projekts sind Prosa mit CAPS-Sektionen und Bullet-Parametern, kein A1111-Tagformat. Sie
entstehen durch Kopieren und Abwandeln, weshalb ganze Sätze wortgleich wiederkehren — 41 %
aller Prompts der Referenzbibliothek beginnen mit demselben Textbaustein. Segmentsuche,
Vergleich, Familien und Evolution ruhen alle darauf.

Die vollständige Architektur samt Abweichungsregister steht in
[doc/ARCHITECTURE.md](doc/ARCHITECTURE.md), der Projektstand in
[doc/STATUS.md](doc/STATUS.md). Die ursprüngliche Spezifikation liegt unverändert als
`doc/00_` bis `doc/11_` daneben.

---

## Tests

```
python -m pytest
```

Rund 850 Tests. Die GUI-Tests laufen über die Offscreen-Plattform von Qt und brauchen
keinen Bildschirm; zwei Geometrietests überspringen sich dort selbst, weil der virtuelle
Bildschirm zu klein ist. Die Registry-Tests schreiben unter
`HKEY_CURRENT_USER\Software\PicPromptEditorTest\…` und räumen danach auf; alle übrigen
Tests benutzen eine Konfigurationsdatei im Testordner und lassen die echte Konfiguration
unberührt.

Die Tests sind zu einem guten Teil **Regressionstests mit Vorgeschichte**: jeder im Betrieb
gefundene Fehler hat eine eigene Testklasse, deren Docstring das Symptom und die Ursache
festhält. Wer eine davon löscht, sollte den Docstring vorher lesen.

---

## Bauen

```
python AUTOBUILD.py [--allow-no-overlay] [--version-only] [--keep-build]
```

Rechnet den Text des Splash (Name, Version, Bauzeit, Commit) mit SplashScreenStudio ins
Video `splash_ChristinaRicci.webp`, schreibt die Version nach `build_version.py`, baut mit
PyInstaller eine einzelne `.exe` nach `output/` — mit Video, Splash-Projekt und Overlay — und
legt eine Startmenü-Verknüpfung ohne Versionsnummer an, damit eine angeheftete Kachel jeden
neuen Bau startet. Fehlt etwas für das Overlay, bricht der Bau ab, bevor etwas geschrieben
ist; mit `--allow-no-overlay` geht es ohne, und der Splash zeichnet den Text zur Laufzeit.

**Die Falle dieses Projekts:** In der genutzten Python-Installation liegen PyQt6 6.11 und
PySide6 6.9 nebeneinander, beide mit gleichnamigen Qt6-DLLs. Wird PySide6 zuerst geladen,
scheitert der PyQt6-Import mit `DLL load failed while importing QtCore`. `AUTOBUILD.py`
schließt PySide6 deshalb ausdrücklich aus, und `tests/conftest.py` legt die Bindung fest.
Beim Hinzufügen einer Abhängigkeit prüfen, ob sie PySide6 oder `qtpy` nachzieht.

---

## Werkzeuge

```
python tools/gen_testlib.py ZIEL --pairs 2000 --folders 8 --orphans 4
```

Erzeugt Bild-/Prompt-Paare im realen Promptformat des Projekts — Prosa-Absätze,
CAPS-Sektionen, Bullet-Parameter, Negativblock — mit variierenden Sätzen.

```
python tools/bench_analysis.py --prompts 20000 --families 500
```

Erzeugt einen Korpus mit bekannter Wahrheit und misst, wie viele Paarvergleiche die
Kandidatenauswahl einspart und ob die vorgegebenen Familien wiedergefunden werden. Nützlich
zum Kalibrieren von `analysis.cluster_threshold` auf die eigene Bibliothek.

---

## Ablageorte zur Laufzeit

Die Konfiguration liegt in der Registry, alles Übrige unter `%LOCALAPPDATA%\PicPromptEditor\`
(über die Bootstrap-Werte verschiebbar, im Dialog unter **Pfade und Protokoll**). Nichts
davon gehört ins Repository (siehe `.gitignore`):

```
HKEY_CURRENT_USER\Software\PicPromptEditor
    Bootstrap       Datenbankpfad, Cachepfad, Logordner, Logstufe
    Settings        alle Einstellungen, je eine Zeichenkette
    Window          Fenstergeometrie und Teiler (binär)
    Meta            Buchführung der Übernahme

%LOCALAPPDATA%\PicPromptEditor\
    library.db      die einzige Datenbank (WAL-Modus, Schema v3)
    thumbnails/     persistenter WebP-Cache, zweistufig geshardet
    logs/           rotierende Logdateien
```

Eine Installation von vor der Registry-Fassung wird beim ersten Start übernommen: die
`bootstrap.json` einmal eingelesen und in `bootstrap.json.migrated` umbenannt, die Tabelle
`settings` der Datenbank ausgelesen und danach von Migration 3 entfernt (die Sicherung
`library.pre-v3.bak` enthält sie noch).

Die Datenbank hält nur Metadaten, Prompttexte, Analyseergebnisse und Cacheverwaltung —
keine Bilder, keine BLOBs.

---

## Bekannte Lücken

Ehrlicher Stand statt Wunschliste:

* **Dreizehn Einstellungen werden nirgends gelesen.** Der Konfigurationsdialog blendet sie
  aus (`NOT_IN_DIALOG` in `app/config/schema.py`); `tests/test_architecture.py` führt die
  Liste, damit sie nicht wächst. Seit die Einstellungen vor der Datenbank geladen werden,
  wirkt `system.backup_on_migration`; die doppelte Logstufe `system.log_level` ist
  gestrichen.
* **Der Thumbnail-Cache wächst unbegrenzt.** `thumbnails.max_cache_mb` ist eine der
  dreizehn. Die Bausteine sind vorhanden und getestet, es fehlt der Job, der sie ruft.
* **Jenseits von 20.000 Prompts** wird die Kandidatenauswahl der Ähnlichkeit auf MinHash/LSH
  umgestellt werden müssen; die Schnittstelle ist dafür vorgesehen.

Ausführlich in [doc/ARCHITECTURE.md](doc/ARCHITECTURE.md), Abschnitt 14.

---

## Eigene Bibliotheken

* **QtControlsPyRS** (`qt-controls-pyrs`, ab 0.5.0) — die Bedienelemente. Für dieses
  Programm hinzugekommen: `HaloFolderList` (der Ordnerbaum) und schließbare Reiter im
  `HaloTabWidget`. Die Bibliothek steht unter der GNU GPL v3; eine weitergegebene `.exe`
  fällt damit ebenfalls unter die GPL.
* **SplashScreenPython** (`qt-splash`) — der Splash.
* **SplashScreenStudio** (`splash-screen-studio`) — das Einrechnen des Textes ins Video beim Bau.

Das frühere VS-Code-Theme samt Iconset (`app/gui/assets/themes/`) ist entfernt.
