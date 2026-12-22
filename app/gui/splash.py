"""Der Splash: Programmname, Version und Commit ueber einem Video.

Er kommt aus dem Paket qt_splash (Projekt SplashScreenPython), das wie
qt_controls_pyrs per pip installiert ist - fuer die Entwicklung editierbar:

    pip install -e ..\\SplashScreenPython

Das Video `splash_ChristinaRicci.webp` und sein Splash-Projekt liegen im
SplashScreenPython-Projekt unter assets\\splashvid\\ - dieselbe Fassung wie im
APIImageGenerator. AUTOBUILD.py packt beides in die .exe, dort unter
app/gui/assets/splashvid/.

Gezeigt wird er beim Programmstart (abschaltbar: ui.splash_on_startup) und
ueber Hilfe > Ueber. Ein Klick schliesst ihn.

Text im Splash: Beim Start aus dem Quellcode zeichnet der Splash ihn zur
Laufzeit; er folgt der Flaeche aus dem Splash-Projekt, Schrift und Farben
kommen aus den Einstellungen ui.splash_*. In der .exe ist er von AUTOBUILD ins
Video gerechnet (Overlay). Beide nehmen ihre Werte aus splash_text(); stimmen
sie nicht ueberein, ignoriert der Splash das Overlay und zeichnet den Text
selbst.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import qt_splash
from PyQt6.QtWidgets import QWidget
from qt_splash import SplashConfig, SplashLink, SplashScreen

from app import APP_NAME, BUILD_TIME, COMMIT, COMMIT_URL, __version__
from app.gui.resources import asset_path

SPLASH_VIDEO_NAME = "splash_ChristinaRicci.webp"
#: Neben dem Video liegt das Splash-Projekt: Flaeche im Video (der Laufzeit-Text
#: folgt ihr), Schrift und Look fuer das Overlay. Angelegt im Splash Studio
#: (SplashScreenPython: python tools/splash_studio.py).
SPLASH_PROJECT_NAME = "splash_ChristinaRicci.splash.json"
#: Aeltere Tracking-Datei (ein Punkt statt der Flaeche); gilt nur ohne Projekt.
SPLASH_TRACKING_NAME = "splash_ChristinaRicci.track.json"

#: Projektordner von SplashScreenPython. Das Paket ist aus dessen src-Ordner
#: installiert: SplashScreenPython/src/qt_splash/__init__.py
SPLASH_PROJECT_DIR = Path(qt_splash.__file__).resolve().parents[2]
SPLASH_VIDEO_DIR = SPLASH_PROJECT_DIR / "assets" / "splashvid"

#: Ordner des Videos innerhalb der .exe (neben dem Programmsymbol).
BUNDLED_VIDEO_DIR = "app/gui/assets/splashvid"


@dataclass(frozen=True)
class BuildInfo:
    app_name: str
    version: str      # z.B. "v0.2.0-3-g1a2b3c4"
    build_time: str   # leer ohne Build
    commit: str       # Kurz-Hash; leer ohne Build
    commit_url: str   # Link auf den Commit; leer ohne Build


def build_info() -> BuildInfo:
    """Was build_version.py (von AUTOBUILD) bzw. der Quelltext sagt."""
    return BuildInfo(APP_NAME, __version__, BUILD_TIME, COMMIT, COMMIT_URL)


@dataclass(frozen=True)
class SplashText:
    """Der Text des Splash - fuer die Laufzeit und fuer das Overlay von AUTOBUILD."""

    program_name: str
    version: str
    lines: tuple[str, ...]      # Build-Zeit; leer ohne Build
    link: SplashLink | None     # Commit-Link; None ohne Build oder ohne gueltige URL


def splash_text(info: BuildInfo) -> SplashText:
    lines = (info.build_time,) if info.build_time else ()
    # Ohne Build (Start aus dem Quellcode) gibt es keinen Commit-Link.
    link = None
    if info.commit_url.startswith(("http://", "https://")):
        link = SplashLink("Commit " + info.commit, info.commit_url)
    return SplashText(info.app_name, info.version, lines, link)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def splash_video_path() -> Path:
    if is_frozen():
        return asset_path("splashvid/" + SPLASH_VIDEO_NAME)
    return SPLASH_VIDEO_DIR / SPLASH_VIDEO_NAME


def build_splash_config(settings) -> SplashConfig:
    """Schrift, Farben und Durchlaeufe aus den Einstellungen ui.splash_*.

    Raises:
        ValueError: wenn ein Wert ungueltig ist (z.B. eine unbekannte Farbe).
    """
    loops = settings.get_int("ui.splash_loop_count")
    return SplashConfig(
        font_family=settings.get_str("ui.splash_font_family").strip() or None,
        font_size_pt=settings.get_int("ui.splash_font_size_pt"),
        text_color=settings.get_str("ui.splash_text_color"),
        outline_color=settings.get_str("ui.splash_outline_color"),
        loop_count=loops,
        close_when_done=settings.get_bool("ui.splash_close_when_done") and loops > 0,
    )


def show_splash(parent: QWidget, settings) -> SplashScreen:
    """Zeigt den Splash mittig ueber parent und gibt ihn zurueck; ein Klick schliesst ihn.

    Liegt neben dem Video ein passendes Overlay (in der .exe), steht der Text
    gerechnet auf der Flaeche; sonst zeichnet der Splash ihn zur Laufzeit.

    Raises:
        FileNotFoundError: wenn das Video fehlt.
    """
    video = splash_video_path()
    if not video.is_file():
        raise FileNotFoundError("Splash-Video fehlt: " + str(video))
    try:
        config = build_splash_config(settings)
    except ValueError:
        config = SplashConfig()
    text = splash_text(build_info())
    splash = SplashScreen(
        text.program_name,
        version=text.version,
        lines=text.lines,
        link=text.link,
        animation=video,
        config=config,
        parent=parent,
    )
    splash.show_centered(parent)
    return splash
