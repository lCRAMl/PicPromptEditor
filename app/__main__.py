"""Einstiegspunkt: python -m app

Startet die vollstaendige Anwendung. Mit --check laeuft nur die Startsequenz und
gibt den Systemzustand aus, ohne Oberflaeche - nuetzlich zur Diagnose und in
Umgebungen ohne Bildschirm.
"""

from __future__ import annotations

import argparse
import json
import sys

from app import APP_NAME, __version__
from app.application import Application


def _print_report(report: dict, duration: float, schema: int, notes: list[str]) -> None:
    print(APP_NAME + " " + __version__)
    print("  Start          : " + format(duration, ".3f") + " s")
    print("  Konfiguration  : " + str(report.get("config_store", "?")))
    print("  Schema         : v" + str(schema))
    print("  Datenbank      : " + str(report.get("db_path", "?")))
    print("  Thumbnail-Cache: " + str(report.get("thumbnail_cache_dir", "?")))
    print("  Logdatei       : " + str(report.get("log_file", "?")))
    print("  Zaehler        : " + str(report.get("counters", {})))
    # Bei einer gepackten Anwendung ist das die einzige Stelle, an der ein
    # unvollstaendiges Paket vor dem ersten Blick in die Oberflaeche auffaellt.
    from app.gui.resources import base_dir, missing_assets

    fehlend = missing_assets()
    print(
        "  Ressourcen     : "
        + ("vollstaendig" if not fehlend else "FEHLEN: " + ", ".join(fehlend))
        + "  (" + str(base_dir()) + ")"
    )
    for note in notes:
        print("  Hinweis        : " + note)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app", description=APP_NAME)
    parser.add_argument("--version", action="version", version=APP_NAME + " " + __version__)
    parser.add_argument(
        "--config", "--bootstrap", dest="config", metavar="PFAD", default=None,
        help="Konfiguration in dieser JSON-Datei statt in der Registry"
             " (fuer Tests oder eine Zweitinstanz)",
    )
    parser.add_argument(
        "--check", action="store_true", help="Nur Startsequenz pruefen, keine Oberflaeche"
    )
    parser.add_argument("--json", action="store_true", help="Statusbericht als JSON")
    args = parser.parse_args(argv)

    application = Application(bootstrap_file=args.config)
    result = application.startup()

    if not result.ok:
        print("Start fehlgeschlagen: " + result.message, file=sys.stderr)
        if result.recovery_required:
            print(
                "Wiederherstellung erforderlich. Ab M7 bietet die Oberflaeche hier"
                " Reparatur oder Neuindizierung an.",
                file=sys.stderr,
            )
        application.shutdown()
        return 2

    if args.check or args.json:
        report = application.status_report()
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
        else:
            _print_report(report, result.duration, result.schema_version, result.notes)
        application.shutdown()
        return 0

    return _run_gui(application)


def _run_gui(application: Application) -> int:
    from PyQt6.QtWidgets import QApplication

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName(APP_NAME)
    qt_app.setApplicationVersion(__version__)
    qt_app.setOrganizationName(APP_NAME)

    # Vor dem Hauptfenster: die Widgets sollen gleich in der richtigen Farbe
    # entstehen. Die Halo-Widgets aus QtControlsPyRS lesen die Palette beim
    # Zeichnen; ein spaeter gesetzter Stil liesse das Fenster kurz hell
    # aufblitzen.
    from app.gui.colors import apply_application_style

    apply_application_style(
        application.settings.get_str("ui.theme"), settings=application.settings
    )

    application.build_services()

    from app.gui.main_window import MainWindow

    window = MainWindow(application)
    window.show()
    # Der Splash kommt, wenn das Fenster steht: das Laden der Bibliothek
    # laeuft im Hintergrund, das Video spielt also fluessig.
    window.start_splash_if_enabled()

    try:
        return qt_app.exec()
    finally:
        application.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
