"""Splash (qt_splash, Video splash_ChristinaRicci) und AUTOBUILD.

Nach dem Vorbild der Tests im APIImageGenerator: der Bau rechnet genau den
Text ins Video, den die .exe zeigt - sonst lehnt der Splash das Overlay ab und
zeichnet selbst.
"""

from __future__ import annotations

import os
import shutil

import pytest

pytest.importorskip("qt_splash")

import AUTOBUILD  # noqa: E402
from app.gui import splash as splash_module  # noqa: E402
from app.gui.splash import BuildInfo  # noqa: E402

BUILD_INFO = BuildInfo("PicPromptEditor", "v0.2.0-0-g1a2b3c4", "2026-12-22 10:00:00", "1a2b3c4",
                       "https://github.com/lCRAMl/PicPromptEditor/commit/1a2b3c4")


class _Settings:
    """Nur die Splash-Werte, ohne laufende Anwendung."""

    def __init__(self, **werte) -> None:
        from app.config.schema import SETTINGS

        self._werte = {k: d.default for k, d in SETTINGS.items()}
        self._werte.update({"ui." + k: v for k, v in werte.items()})

    def get_int(self, key):
        return int(self._werte[key])

    def get_str(self, key):
        return str(self._werte[key])

    def get_bool(self, key):
        return bool(self._werte[key])


@pytest.fixture
def plate(tmp_path):
    """Kleines Video mit einem goldenen Schild und ein Splash-Projekt mit Text und Look dafuer."""
    np = pytest.importorskip("numpy")
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("cv2")
    from qt_splash import SplashProject, SurfaceTrack, save_project
    from splash_studio.bake import Look, TextSpec
    from splash_studio.bake.settings import with_settings

    size, plate_size, n = (320, 220), (220, 120), 4
    rng = np.random.default_rng(3)
    frames, quads = [], []
    for i in range(n):
        frame = np.full((size[1], size[0], 3), (40, 40, 45), np.float32)
        x0, y0 = 40 + 3 * i, 45 + 2 * i
        (w, h) = plate_size
        frame[y0:y0 + h, x0:x0 + w] = np.float32((205, 165, 80)) + rng.normal(0, 8, (h, w, 1))
        rgba = np.dstack([np.clip(frame, 0, 255), np.full(frame.shape[:2], 255)]).astype(np.uint8)
        frames.append(Image.fromarray(rgba, "RGBA"))
        quads.append(((x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)))
    video = tmp_path / "plate.webp"
    frames[0].save(video, save_all=True, append_images=frames[1:], duration=40, loop=0,
                   lossless=True)
    relative = tuple(tuple((x / size[0], y / size[1]) for x, y in quad) for quad in quads)
    project = SplashProject(media=video.name, source_size=size,
                            surface=SurfaceTrack(frame_count=n, quads=relative))
    project_file = save_project(
        with_settings(project, TextSpec(), Look(technique="print", color="#20140a")),
        tmp_path / "plate.splash.json",
    )
    return video, project_file


# Splash ------------------------------------------------------------------------


class TestSplash:
    def test_video_liegt_bei_den_ressourcen(self) -> None:
        from qt_splash import project_path, sidecar_path

        path = splash_module.splash_video_path()
        assert path.name == "splash_ChristinaRicci.webp"
        assert path.parts[-3:-1] == ("assets", "splashvid")
        assert path.exists(), "Splash-Video fehlt in app/gui/assets/splashvid (nicht in git, siehe README)"
        assert project_path(path).name == splash_module.SPLASH_PROJECT_NAME
        assert sidecar_path(path).name == splash_module.SPLASH_TRACKING_NAME

    def test_projekt_ist_bereit_fuer_den_bau(self) -> None:
        from qt_splash import load_project

        project_file = splash_module.splash_video_path().with_name(splash_module.SPLASH_PROJECT_NAME)
        assert project_file.exists()
        project = load_project(project_file)
        assert project.media == splash_module.SPLASH_VIDEO_NAME
        assert {"text", "look"} <= set(project.sections)

    def test_in_der_exe_liegt_das_video_bei_den_assets(self, monkeypatch) -> None:
        from app.gui.resources import asset_path

        monkeypatch.setattr(splash_module, "is_frozen", lambda: True)
        assert splash_module.splash_video_path() == asset_path(
            "splashvid/splash_ChristinaRicci.webp")
        # Dorthin packt AUTOBUILD das Video: app/gui/assets ist der Ressourcenordner.
        assert splash_module.BUNDLED_VIDEO_DIR == "app/gui/assets/splashvid"

    def test_text_aus_der_bauinfo(self) -> None:
        text = splash_module.splash_text(BUILD_INFO)
        assert (text.program_name, text.version, text.lines) == (
            "PicPromptEditor", "v0.2.0-0-g1a2b3c4", ("2026-12-22 10:00:00",))
        assert text.link.text == "Commit 1a2b3c4"
        ohne = splash_module.splash_text(BuildInfo("PicPromptEditor", "0.1.0", "", "", ""))
        assert (ohne.lines, ohne.link) == ((), None)

    def test_einstellungen_werden_zur_splash_konfiguration(self) -> None:
        config = splash_module.build_splash_config(_Settings(
            splash_font_family="Arial", splash_font_size_pt=16,
            splash_text_color="#112233", splash_outline_color="white",
            splash_loop_count=3, splash_close_when_done=True,
        ))
        assert (config.font_family, config.font_size_pt) == ("Arial", 16)
        assert (config.text_color, config.outline_color) == ("#112233", "white")
        assert (config.loop_count, config.close_when_done) == (3, True)

    def test_leere_schrift_heisst_systemschrift_und_endlos_schliesst_nie(self) -> None:
        config = splash_module.build_splash_config(_Settings(
            splash_font_family="  ", splash_loop_count=0, splash_close_when_done=True))
        assert config.font_family is None
        assert config.close_when_done is False

    def test_vorgaben_wie_im_api_image_generator(self) -> None:
        config = splash_module.build_splash_config(_Settings())
        assert (config.font_family, config.font_size_pt) == ("Aptos", 18)
        assert config.text_color == "#dec84a"
        assert config.loop_count == 1

    def test_splash_erscheint_ueber_dem_fenster(self, qtbot) -> None:
        from PyQt6.QtWidgets import QWidget
        from qt_splash import SplashScreen

        parent = QWidget()
        qtbot.addWidget(parent)
        parent.resize(800, 600)
        parent.show()
        shown = splash_module.show_splash(parent, _Settings())
        assert isinstance(shown, SplashScreen)
        assert parent.findChild(SplashScreen) is shown
        shown.close()

    def test_fehlendes_video_meldet_sich(self, qtbot, monkeypatch, tmp_path) -> None:
        from PyQt6.QtWidgets import QWidget

        monkeypatch.setattr(splash_module, "splash_video_path", lambda: tmp_path / "weg.webp")
        parent = QWidget()
        qtbot.addWidget(parent)
        with pytest.raises(FileNotFoundError):
            splash_module.show_splash(parent, _Settings())


# AUTOBUILD ---------------------------------------------------------------------


class TestAutobuild:
    def test_pyside6_wird_ausgeschlossen(self) -> None:
        assert "PySide6" in AUTOBUILD.EXCLUDED and "shiboken6" in AUTOBUILD.EXCLUDED

    def test_nachgeladene_module_der_sammlung(self) -> None:
        """qt_controls_pyrs laedt manche Module erst bei Bedarf. Benutzt das
        Programm eines davon, muss es in HIDDEN_IMPORTS stehen."""
        import pathlib

        import qt_controls_pyrs

        quelltext = "\n".join(
            p.read_text(encoding="utf-8")
            for p in (pathlib.Path(__file__).resolve().parent.parent / "app").rglob("*.py")
        )
        benutzt = {
            "qt_controls_pyrs." + modul
            for name, modul in qt_controls_pyrs._LAZY.items()
            if name in quelltext
        }
        assert benutzt <= set(AUTOBUILD.HIDDEN_IMPORTS), sorted(benutzt)

    def test_overlay_wird_vom_splash_der_exe_angenommen(self, qtbot, monkeypatch, plate, tmp_path):
        """Der Bau rechnet genau den Text ein, den die .exe zeigt."""
        from PyQt6.QtWidgets import QWidget
        from qt_splash import SplashScreen, load_overlay

        video, project_file = plate
        bundle = tmp_path / "bundle"                 # wie app/gui/assets/splashvid in der .exe
        bundle.mkdir()
        files = AUTOBUILD.bake_splash_overlay(BUILD_INFO, bundle, video=video, project=project_file)
        assert [f.name for f in files] == ["plate.overlay.webp", "plate.overlay.json"]
        assert load_overlay(files[1]).text.program_name == "PicPromptEditor"

        shutil.copy2(video, bundle / video.name)
        monkeypatch.setattr(splash_module, "splash_video_path", lambda: bundle / video.name)
        monkeypatch.setattr(splash_module, "build_info", lambda: BUILD_INFO)
        parent = QWidget()
        qtbot.addWidget(parent)
        shown = splash_module.show_splash(parent, _Settings())
        assert parent.findChild(SplashScreen) is shown
        assert shown._overlay is not None            # eingebrannter Text == gezeigter Text
        shown.close()

    def test_fehlendes_projekt_bricht_ab(self, plate, tmp_path) -> None:
        video, _ = plate
        with pytest.raises(AUTOBUILD.BuildAborted, match="Projekt fehlt"):
            AUTOBUILD.bake_splash_overlay(BUILD_INFO, tmp_path / "out", video=video,
                                          project=tmp_path / "fehlt.splash.json")

    def test_ohne_overlay_auf_wunsch(self, plate, tmp_path, capsys) -> None:
        video, _ = plate
        files = AUTOBUILD.bake_splash_overlay(BUILD_INFO, tmp_path / "out", allow_no_overlay=True,
                                              video=video, project=tmp_path / "fehlt.splash.json")
        assert files == []
        assert "--allow-no-overlay" in capsys.readouterr().out

    def test_abbruch_bevor_etwas_geschrieben_ist(self, monkeypatch, capsys) -> None:
        calls = []
        monkeypatch.setattr(AUTOBUILD, "get_version", lambda: ("v1", "abc", "https://x"))

        def abort(*args, **kwargs):
            raise AUTOBUILD.BuildAborted("Splash-Overlay: Projekt fehlt")

        monkeypatch.setattr(AUTOBUILD, "bake_splash_overlay", abort)
        for name in ("write_version_file", "build", "create_shortcut"):
            monkeypatch.setattr(AUTOBUILD, name, lambda *a, n=name, **k: calls.append(n))

        assert AUTOBUILD.main([]) == 1
        assert calls == []
        out = capsys.readouterr().out
        assert "Bau abgebrochen: Splash-Overlay: Projekt fehlt" in out
        assert "--allow-no-overlay" in out

    def test_schalter_wird_durchgereicht(self, monkeypatch, tmp_path) -> None:
        seen = {}
        monkeypatch.setattr(AUTOBUILD, "get_version", lambda: ("v1", "abc", "https://x"))
        monkeypatch.setattr(AUTOBUILD, "OUTPUT_DIR", tmp_path)

        def fake_bake(info, out, allow_no_overlay):
            seen["allow"] = allow_no_overlay
            seen["name"] = info.app_name
            return []

        def fake_build(exe_name, overlay):
            seen["overlay"] = overlay
            (tmp_path / (exe_name + ".exe")).write_bytes(b"x")

        monkeypatch.setattr(AUTOBUILD, "bake_splash_overlay", fake_bake)
        monkeypatch.setattr(AUTOBUILD, "build", fake_build)
        for name in ("write_version_file", "create_shortcut", "clean"):
            monkeypatch.setattr(AUTOBUILD, name, lambda *a, **k: None)
        assert AUTOBUILD.main(["--allow-no-overlay"]) == 0
        assert seen == {"allow": True, "name": "PicPromptEditor", "overlay": []}

    def test_nur_version_braucht_keinen_splash(self, monkeypatch) -> None:
        written = []
        monkeypatch.setattr(AUTOBUILD, "get_version", lambda: ("v1", "abc", "https://x"))
        monkeypatch.setattr(AUTOBUILD, "write_version_file", lambda *a: written.append(a))
        monkeypatch.setattr(AUTOBUILD, "bake_splash_overlay",
                            lambda *a, **k: pytest.fail("kein Overlay bei --version-only"))
        assert AUTOBUILD.main(["--version-only"]) == 0
        assert written and written[0][0] == "v1"

    def test_splash_dateien_landen_neben_dem_video(self, monkeypatch, tmp_path) -> None:
        overlay = [tmp_path / "v.overlay.webp", tmp_path / "v.overlay.json"]
        for file in overlay:
            file.write_bytes(b"x")
        commands = []
        monkeypatch.setattr(AUTOBUILD.subprocess, "run", lambda cmd, check, cwd: commands.append(cmd))
        AUTOBUILD.build("Test", overlay)
        target = splash_module.BUNDLED_VIDEO_DIR
        for file in overlay:
            assert "--add-data=" + str(file) + os.pathsep + target in commands[0]
        # Video und Projekt kommen mit app/gui/assets, nicht noch einmal einzeln
        assert AUTOBUILD.ASSET_PATHS["app/gui/assets"] == "app/gui/assets"
        assert not any(splash_module.SPLASH_VIDEO_NAME in part for part in commands[0])
        assert "--exclude-module=PySide6" in commands[0]
        assert "--exclude-module=splash_studio" in commands[0]

    def test_fehlende_splash_dateien_werden_gemeldet(self, monkeypatch, tmp_path, capsys) -> None:
        monkeypatch.setattr(splash_module, "SPLASH_VIDEO_DIR", tmp_path)
        AUTOBUILD.check_splash_files()
        out = capsys.readouterr().out
        assert splash_module.SPLASH_VIDEO_NAME in out and splash_module.SPLASH_PROJECT_NAME in out
