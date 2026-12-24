"""Farben der Oberflaeche.

Die Bedienelemente kommen aus QtControlsPyRS. Sie zeichnen sich selbst und
holen ihre Farben aus der QPalette der Anwendung - ein Stylesheet wirkt auf sie
nicht. Diese Datei setzt deshalb nur zwei Dinge:

* **Die QPalette** (Stil Fusion, hell oder dunkel). Daraus nehmen die
  Halo-Widgets und alles, was Qt selbst zeichnet - Menues, Teiler,
  Textfelder -, ihre Farben.
* **Die Palette hier** - semantische Farben fuer das, was die Anwendung selbst
  malt: Kacheln, Segmenthervorhebung, Vergleichsansicht, Evolutionsbaum.
  Kein Widget benutzt Literalfarben.

Frueher stand hier ein Stylesheet von tausend Zeilen nach dem Vorbild der
VS-Code-Themes, die samt Iconset mitgeliefert wurden. Beides ist entfallen.

**Zwei Saetze Diff-Farben.** `diff_changed`, `diff_added` und `diff_removed`
gehoeren dem Prompt-Editor und dem Evolutionsbaum: dort bedeutet die Farbe die
Richtung einer Aenderung, und Gruen/Rot ist richtig. Die uebrigen `diff_*`
gehoeren der Vergleichsansicht und folgen WinMerge (Abweichungsregister
Nr. 30): dort bedeutet die Farbe die Art, links und rechts tragen dieselbe
Blockfarbe.

Fusion ist auf Windows 10 der einzige Stil, der ein dunkles Schema beherrscht;
windowsvista, windows11 und Windows liefern dort unveraendert Hellgrau.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True)
class Palette:
    """Semantische Farben. Kein Widget benutzt Literalfarben."""

    dark: bool
    tile_background: QColor
    tile_selected: QColor
    tile_border: QColor
    placeholder: QColor
    text_muted: QColor
    marker_compare: QColor
    segment_common: QColor
    segment_rare: QColor
    segment_negative: QColor
    diff_changed: QColor
    diff_added: QColor
    diff_removed: QColor
    #: Kraeftige Gegenstuecke der drei Diff-Toene fuer Striche und Schrift:
    #: die Ringe und Aenderungsmarken im Evolutionsgraphen. Die `diff_*`-Toene
    #: sind Hintergruende und als Ring zu blass.
    change_added: QColor
    change_changed: QColor
    change_removed: QColor
    warning: QColor
    error: QColor
    #: Die Signalfarbe der Halo-Widgets: Strich unter dem aktiven Tab,
    #: Markierung im Ordnerbaum, Auswahl.
    accent: QColor
    #: Der Akzent im Ruhezustand, etwa der Rahmen einer Kachel.
    accent_dim: QColor
    accent_hover: QColor
    accent_text: QColor
    #: `window` fuer Leisten und Raender, `surface` fuer Inhaltsflaechen.
    window: QColor
    surface: QColor
    border: QColor
    text: QColor
    input_background: QColor
    input_border: QColor
    selection_background: QColor
    selection_text: QColor
    #: Zeilennummern in der Vergleichsansicht.
    line_number: QColor
    # --- Vergleichsansicht, WinMerge-Schema ------------------------------------
    diff_block: QColor
    diff_word: QColor
    diff_word_deleted: QColor
    diff_placeholder: QColor
    diff_ignored: QColor
    diff_moved: QColor
    diff_current: QColor


#: Die Signalfarbe von QtControlsPyRS (HaloTabWidget.ACCENT, HaloDropdown.HIGHLIGHT).
LIB_ACCENT = QColor(0x5A, 0x8C, 0xFF)

# Dunkel wie die Halo-Widgets im Beispiel der Sammlung und im APIImageGenerator:
# Fenster #1e1e1e, Eingabeflaechen #191919, darauf weisse Schrift.
DARK = Palette(
    dark=True,
    tile_background=QColor(0x19, 0x19, 0x19),
    tile_selected=QColor(0x2C, 0x41, 0x70),
    tile_border=QColor(0x3A, 0x3A, 0x3A),
    placeholder=QColor(0x23, 0x23, 0x23),
    text_muted=QColor(0x9A, 0x9A, 0x9A),
    marker_compare=QColor(240, 150, 60),
    segment_common=QColor(52, 52, 56),
    segment_rare=QColor(30, 58, 80),
    segment_negative=QColor(72, 40, 40),
    diff_changed=QColor(90, 78, 30),
    diff_added=QColor(40, 84, 52),
    diff_removed=QColor(96, 42, 46),
    change_added=QColor(0x3E, 0xCF, 0x8E),
    change_changed=QColor(0xF0, 0xB4, 0x29),
    change_removed=QColor(0xFF, 0x6B, 0x6B),
    warning=QColor(0xF0, 0xB4, 0x29),
    error=QColor(0xFF, 0x4D, 0x4D),
    accent=QColor(LIB_ACCENT),
    accent_dim=QColor(0x2F, 0x4A, 0x85),
    accent_hover=QColor(0x7A, 0xA2, 0xFF),
    accent_text=QColor(0xFF, 0xFF, 0xFF),
    window=QColor(0x1E, 0x1E, 0x1E),
    surface=QColor(0x19, 0x19, 0x19),
    border=QColor(0x3C, 0x3C, 0x3C),
    text=QColor(0xE6, 0xE6, 0xE6),
    input_background=QColor(0x19, 0x19, 0x19),
    input_border=QColor(0x3C, 0x3C, 0x3C),
    selection_background=QColor(0x2C, 0x41, 0x70),
    selection_text=QColor(0xFF, 0xFF, 0xFF),
    line_number=QColor(0x6E, 0x76, 0x81),
    diff_block=QColor(90, 78, 30),
    diff_word=QColor(138, 120, 56),
    diff_word_deleted=QColor(138, 74, 50),
    diff_placeholder=QColor(58, 58, 62),
    diff_ignored=QColor(62, 58, 40),
    diff_moved=QColor(122, 90, 46),
    diff_current=QColor(168, 122, 32),
)

LIGHT = Palette(
    dark=False,
    tile_background=QColor(0xFF, 0xFF, 0xFF),
    tile_selected=QColor(0xD6, 0xE2, 0xFB),
    tile_border=QColor(0xC8, 0xC8, 0xC8),
    placeholder=QColor(0xEC, 0xEC, 0xEC),
    text_muted=QColor(0x6B, 0x6B, 0x6B),
    marker_compare=QColor(230, 126, 34),
    segment_common=QColor(238, 238, 238),
    segment_rare=QColor(214, 234, 248),
    segment_negative=QColor(250, 227, 227),
    diff_changed=QColor(255, 244, 179),
    diff_added=QColor(198, 239, 206),
    diff_removed=QColor(255, 199, 206),
    change_added=QColor(0x1A, 0x9E, 0x5F),
    change_changed=QColor(0xC2, 0x88, 0x00),
    change_removed=QColor(0xD9, 0x30, 0x25),
    warning=QColor(176, 122, 0),
    error=QColor(0xD9, 0x30, 0x25),
    accent=QColor(0x3D, 0x6F, 0xE0),
    accent_dim=QColor(0xA9, 0xC1, 0xF5),
    accent_hover=QColor(0x2F, 0x5F, 0xD0),
    accent_text=QColor(0xFF, 0xFF, 0xFF),
    window=QColor(0xF3, 0xF3, 0xF3),
    surface=QColor(0xFF, 0xFF, 0xFF),
    border=QColor(0xC8, 0xC8, 0xC8),
    text=QColor(0x20, 0x20, 0x20),
    input_background=QColor(0xFF, 0xFF, 0xFF),
    input_border=QColor(0xC8, 0xC8, 0xC8),
    selection_background=QColor(0xD6, 0xE2, 0xFB),
    selection_text=QColor(0x00, 0x00, 0x00),
    line_number=QColor(0x6E, 0x76, 0x81),
    diff_block=QColor(239, 203, 5),
    diff_word=QColor(241, 226, 173),
    diff_word_deleted=QColor(255, 170, 130),
    diff_placeholder=QColor(192, 192, 192),
    diff_ignored=QColor(251, 242, 191),
    diff_moved=QColor(255, 204, 128),
    diff_current=QColor(240, 160, 0),
)

#: Der einzige Stil, der auf Windows 10 ein dunkles Schema beherrscht.
STYLE = "Fusion"

#: Einstellung -> Palettenfeld. Einstellbar sind die Farben mit Bedeutung
#: (Segmente) und die Signalfarbe; alles Uebrige folgt dem Farbschema.
OVERRIDABLE: dict[str, tuple[str, ...]] = {
    "ui.color_segment_rare": ("segment_rare",),
    "ui.color_segment_common": ("segment_common",),
    "ui.color_segment_negative": ("segment_negative",),
    "ui.color_accent": ("accent", "selection_background", "tile_selected"),
}


def scheme_name(dark: bool) -> str:
    return "dark" if dark else "light"


def read_override(raw: str, dark: bool) -> QColor | None:
    """Die eingestellte Farbe fuer dieses Schema, oder None.

    Gespeichert wird je Schema ({"light": "#..", "dark": "#.."}). Wer im
    Dunkelmodus eine Farbe waehlt, aendert nur den Dunkelmodus.
    """
    text = (raw or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    code = parsed.get(scheme_name(dark))
    if not code:
        return None
    color = QColor(str(code))
    return color if color.isValid() else None


def with_overrides(palette: Palette, settings) -> Palette:
    """Legt die eingestellten Farben ueber die Palette des Schemas.

    Eine eigene Akzentfarbe faerbt auch Auswahl und gewaehlte Kachel - in
    einer Abstufung, damit die Schrift darauf lesbar bleibt.
    """
    if settings is None:
        return palette

    changes: dict[str, QColor] = {}
    for key, fields in OVERRIDABLE.items():
        try:
            color = read_override(settings.get_str(key), palette.dark)
        except Exception:  # noqa: BLE001 - eine fehlende Einstellung verwirft nicht die Palette
            color = None
        if color is None:
            continue
        for name in fields:
            if key == "ui.color_accent" and name != "accent":
                # Auswahl und gewaehlte Kachel tragen den Akzent abgemischt,
                # sonst waere die Schrift darauf nicht mehr zu lesen.
                changes[name] = _blend(color, palette.surface, 0.35)
            else:
                changes[name] = QColor(color)
    return replace(palette, **changes) if changes else palette


def _blend(color: QColor, base: QColor, amount: float) -> QColor:
    """`amount` Anteile `color` ueber `base`."""
    return QColor(
        round(base.red() + (color.red() - base.red()) * amount),
        round(base.green() + (color.green() - base.green()) * amount),
        round(base.blue() + (color.blue() - base.blue()) * amount),
    )


def _wants_dark(preference: str) -> bool:
    if preference == "dark":
        return True
    if preference == "light":
        return False
    hints = QGuiApplication.styleHints()
    scheme = getattr(hints, "colorScheme", None)
    if scheme is not None:
        try:
            value = scheme()
            if value == Qt.ColorScheme.Dark:
                return True
            if value == Qt.ColorScheme.Light:
                return False
        except (TypeError, AttributeError):
            pass
    return _windows_dark_mode()


def _windows_dark_mode() -> bool:
    """Liest den App-Modus von Windows, wenn Qt ihn nicht kennt (z.B. offscreen)."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except (ImportError, OSError):
        return False


def base_palette(preference: str) -> Palette:
    return DARK if _wants_dark(preference) else LIGHT


def resolve(preference: str, settings=None) -> Palette:
    """Die Palette fuer diese Wahl (system, light, dark) samt eingestellter Farben."""
    return with_overrides(base_palette(preference), settings)


def qt_palette(palette: Palette) -> QPalette:
    """Die QPalette, aus der Fusion und die Halo-Widgets ihre Farben nehmen."""
    qp = QPalette()
    roles = {
        QPalette.ColorRole.Window: palette.window,
        QPalette.ColorRole.WindowText: palette.text,
        QPalette.ColorRole.Base: palette.surface,
        QPalette.ColorRole.AlternateBase: palette.window,
        QPalette.ColorRole.Text: palette.text,
        QPalette.ColorRole.Button: palette.window.lighter(125) if palette.dark else palette.window,
        QPalette.ColorRole.ButtonText: palette.text,
        QPalette.ColorRole.BrightText: QColor("#ffffff"),
        QPalette.ColorRole.Highlight: palette.accent,
        QPalette.ColorRole.HighlightedText: palette.accent_text,
        QPalette.ColorRole.ToolTipBase: palette.surface,
        QPalette.ColorRole.ToolTipText: palette.text,
        QPalette.ColorRole.PlaceholderText: palette.text_muted,
        QPalette.ColorRole.Link: palette.accent,
        QPalette.ColorRole.Light: palette.border.lighter(130),
        QPalette.ColorRole.Midlight: palette.border,
        QPalette.ColorRole.Mid: palette.border,
        QPalette.ColorRole.Dark: palette.border.darker(150),
        QPalette.ColorRole.Shadow: QColor(0, 0, 0),
    }
    for role, color in roles.items():
        qp.setColor(role, QColor(color))
    # Abgeschaltet soll sichtbar abgeschaltet sein.
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                 QPalette.ColorRole.ButtonText):
        qp.setColor(QPalette.ColorGroup.Disabled, role, QColor(palette.text_muted))
    return qp


def apply_application_style(preference: str = "system", settings=None,
                            palette: Palette | None = None) -> Palette:
    """Setzt Stil und Palette der ganzen Anwendung und liefert die Palette.

    Vor dem Bau des Hauptfensters aufrufen, damit die Widgets gleich in der
    richtigen Farbe entstehen.
    """
    from PyQt6.QtWidgets import QApplication, QStyleFactory

    app = QApplication.instance()
    tokens = palette if palette is not None else resolve(preference, settings)
    if app is None:
        return tokens
    if (app.style() is None or app.style().name().lower() != STYLE.lower()):
        created = QStyleFactory.create(STYLE)
        if created is not None:
            app.setStyle(created)
    hints = QGuiApplication.styleHints()
    if hints is not None and hasattr(hints, "setColorScheme"):
        # Unknown heisst bei Qt "keine Vorgabe", also dem System folgen - nur
        # dann meldet colorSchemeChanged einen Wechsel in Windows.
        hints.setColorScheme(
            {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(
                preference, Qt.ColorScheme.Unknown
            )
        )
    app.setPalette(qt_palette(tokens))
    return tokens


class ColorScheme(QObject):
    """Haelt die aktuelle Palette und meldet Wechsel.

    Folgt bei der Wahl "system" dem Hell-/Dunkelmodus von Windows.

    palette_changed(Palette)
    """

    palette_changed = pyqtSignal(object)

    def __init__(self, preference: str = "system", settings=None) -> None:
        super().__init__()
        self._preference = preference
        self._settings = settings
        self._palette = resolve(preference, settings)
        hints = QGuiApplication.styleHints()
        if hints is not None and hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self._on_scheme_changed)

    @property
    def palette(self) -> Palette:
        return self._palette

    @property
    def is_dark(self) -> bool:
        return self._palette.dark

    @property
    def preference(self) -> str:
        return self._preference

    def set_preference(self, preference: str) -> None:
        self._preference = preference
        self.refresh()

    def _on_scheme_changed(self, _scheme: object) -> None:
        if self._preference == "system":
            self.refresh()

    def refresh(self) -> None:
        """Neu aufloesen, auf die Anwendung legen und melden."""
        palette = resolve(self._preference, self._settings)
        changed = palette != self._palette
        self._palette = palette
        apply_application_style(self._preference, palette=palette)
        if changed:
            self.palette_changed.emit(palette)
