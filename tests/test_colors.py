"""Farben: Fusion-Palette fuer QtControlsPyRS und die semantischen Farben.

Das Theme samt Stylesheet und VS-Code-Iconset ist entfallen. Geprueft wird,
was davon uebrig ist: die Palette fuer die Halo-Widgets, die eingestellten
Farben und das Umschalten hell/dunkel.
"""

from __future__ import annotations

import dataclasses

import pytest
from PyQt6.QtGui import QColor, QPalette

from app.config.settings_service import SettingsService
from app.config.settings_store import StoreSettingsRepository
from app.config.store import MemoryStore
from app.gui.colors import (
    DARK,
    LIB_ACCENT,
    LIGHT,
    ColorScheme,
    Palette,
    apply_application_style,
    qt_palette,
    resolve,
    with_overrides,
)


@pytest.fixture
def settings(reporter):
    service = SettingsService(StoreSettingsRepository(MemoryStore()), reporter)
    service.load()
    return service


def test_kein_theme_mehr_im_paket() -> None:
    import importlib.util
    import pathlib

    assert importlib.util.find_spec("app.gui.theme") is None
    assert importlib.util.find_spec("app.gui.icons") is None
    assets = pathlib.Path(__file__).resolve().parent.parent / "app" / "gui" / "assets"
    assert not (assets / "themes").exists()
    assert not (assets / "icons").exists()


def test_kein_stylesheet(qapp) -> None:
    apply_application_style("dark")
    assert qapp.styleSheet() == ""
    assert qapp.style().name().lower() == "fusion"


def test_beide_paletten_vollstaendig() -> None:
    for palette in (LIGHT, DARK):
        for field in dataclasses.fields(Palette):
            value = getattr(palette, field.name)
            if field.name != "dark":
                assert isinstance(value, QColor) and value.isValid(), field.name


def test_dunkel_traegt_die_signalfarbe_der_sammlung() -> None:
    assert DARK.accent.name() == LIB_ACCENT.name() == "#5a8cff"
    assert DARK.window.lightness() < 60 and LIGHT.window.lightness() > 200


def test_qt_palette_traegt_die_farben(qapp) -> None:
    qp = qt_palette(DARK)
    assert qp.color(QPalette.ColorRole.Window) == DARK.window
    assert qp.color(QPalette.ColorRole.Base) == DARK.surface
    assert qp.color(QPalette.ColorRole.Highlight) == DARK.accent
    assert qp.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text) == DARK.text_muted


def test_wahl_hell_dunkel(qapp) -> None:
    assert resolve("dark") is DARK or resolve("dark") == DARK
    assert resolve("light") == LIGHT
    apply_application_style("light")
    assert qapp.palette().color(QPalette.ColorRole.Window) == LIGHT.window


def test_eingestellte_segmentfarbe_gilt_nur_fuer_ihr_schema(settings) -> None:
    settings.set("ui.color_segment_rare", '{"dark": "#7f1d1d"}')
    assert with_overrides(DARK, settings).segment_rare.name() == "#7f1d1d"
    assert with_overrides(LIGHT, settings).segment_rare == LIGHT.segment_rare


def test_akzent_faerbt_auch_die_auswahl_abgemischt(settings) -> None:
    settings.set("ui.color_accent", '{"dark": "#ff8800"}')
    palette = with_overrides(DARK, settings)
    assert palette.accent.name() == "#ff8800"
    assert palette.selection_background != DARK.selection_background
    assert palette.selection_background.name() != "#ff8800", "abgemischt, nicht pur"


def test_farbschema_meldet_wechsel(qapp, settings) -> None:
    scheme = ColorScheme("dark", settings)
    seen = []
    scheme.palette_changed.connect(seen.append)
    scheme.set_preference("light")
    assert seen and seen[-1] == LIGHT
    assert not scheme.is_dark
    count = len(seen)
    scheme.refresh()                     # nichts geaendert - keine Meldung
    assert len(seen) == count
    settings.set("ui.color_segment_common", '{"light": "#abcdef"}')
    scheme.refresh()
    assert seen[-1].segment_common.name() == "#abcdef"
