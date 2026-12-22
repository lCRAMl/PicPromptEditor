"""Tests des Konfigurationssystems: Speicher (Registry, Datei), Bootstrap,
Validierung, Migration, Ereignisse und die Uebernahme der alten Konfiguration."""

from __future__ import annotations

import json
import sys
import uuid

import pytest

from app.config.bootstrap import BootstrapConfig, load_bootstrap, save_bootstrap
from app.config.schema import CONFIG_VERSION, NOT_IN_DIALOG, SETTINGS, ValidationError, all_defs
from app.config.settings_service import SettingsService, UnknownSettingError
from app.config.settings_store import StoreSettingsRepository
from app.config.store import (
    SECTION_BOOTSTRAP,
    SECTION_SETTINGS,
    SECTION_WINDOW,
    JsonFileStore,
    MemoryStore,
)


@pytest.fixture
def registry():
    """Ein eigener Registry-Schluessel je Test, danach wieder weg."""
    if sys.platform != "win32":
        pytest.skip("Registry gibt es nur unter Windows")
    from app.config.store import RegistryStore

    store = RegistryStore("Software\\PicPromptEditorTest\\" + uuid.uuid4().hex)
    yield store
    store.delete_all()


class TestSpeicher:
    @pytest.mark.parametrize("kind", ["memory", "file", "registry"])
    def test_werte_kommen_unveraendert_zurueck(self, kind, tmp_path, request) -> None:
        if kind == "memory":
            store = MemoryStore()
        elif kind == "file":
            store = JsonFileStore(tmp_path / "config.json")
        else:
            store = request.getfixturevalue("registry")

        store.write("Settings", "ui.theme", "dark")
        store.write_many("Settings", {"jobs.io_threads": "4", "liste": '["a", "b"]'})
        store.write("Window", "geometry", b"\x01\x02\xff")
        store.write("Meta", "zahl", 7)

        if kind == "file":
            store = JsonFileStore(tmp_path / "config.json")   # frisch von der Platte
        assert store.read("Settings") == {
            "ui.theme": "dark", "jobs.io_threads": "4", "liste": '["a", "b"]'
        }
        assert store.read("Window") == {"geometry": b"\x01\x02\xff"}
        assert store.read("Meta") == {"zahl": 7}

        store.delete("Settings", "liste")
        assert "liste" not in store.read("Settings")
        store.delete_section("Window")
        assert store.read("Window") == {}
        assert store.read("GibtEsNicht") == {}

    def test_registry_schluessel_steht_unter_hkcu(self, registry) -> None:
        assert registry.describe().startswith("HKEY_CURRENT_USER\\Software\\PicPromptEditorTest")
        registry.write("Settings", "a", "1")
        assert "Settings" in registry.sections()

    def test_unlesbare_datei_wird_beiseitegelegt(self, tmp_path) -> None:
        target = tmp_path / "config.json"
        target.write_text("{ kein JSON", encoding="utf-8")
        store = JsonFileStore(target)
        assert store.read("Settings") == {}
        assert any("unlesbar" in note for note in store.notes)
        assert list(tmp_path.glob("config.corrupt-*.json"))

    def test_falscher_typ_wird_abgelehnt(self) -> None:
        with pytest.raises(TypeError):
            MemoryStore().write("Settings", "x", 1.5)  # type: ignore[arg-type]


class TestBootstrap:
    def test_first_run_creates_defaults(self, tmp_path) -> None:
        target = tmp_path / "bootstrap.json"
        config, notes = load_bootstrap(target)
        assert target.exists()
        assert config.first_run is True
        assert config.log_level == "INFO"
        assert any("Standardwerte" in n for n in notes)

    def test_roundtrip_keeps_values(self, tmp_path) -> None:
        target = tmp_path / "bootstrap.json"
        save_bootstrap(BootstrapConfig(db_path="D:/x/library.db", log_level="DEBUG"), target)
        config, _ = load_bootstrap(target)
        assert config.db_path == "D:/x/library.db"
        assert config.log_level == "DEBUG"
        assert config.first_run is False

    def test_altes_flaches_format_wird_gelesen(self, tmp_path) -> None:
        """Eine bootstrap.json aus einer frueheren Fassung hatte keine Abschnitte."""
        target = tmp_path / "bootstrap.json"
        target.write_text(json.dumps({"db_path": "E:/alt.db", "log_level": "WARNING"}),
                          encoding="utf-8")
        config, _ = load_bootstrap(target)
        assert (config.db_path, config.log_level) == ("E:/alt.db", "WARNING")

    def test_invalid_log_level_falls_back(self, tmp_path) -> None:
        target = tmp_path / "bootstrap.json"
        target.write_text(json.dumps({"log_level": "SCHWATZHAFT"}), encoding="utf-8")
        config, notes = load_bootstrap(target)
        assert config.log_level == "INFO"
        assert any("log_level" in n for n in notes)

    def test_corrupt_file_is_quarantined_not_fatal(self, tmp_path) -> None:
        """Ohne lesbare Konfiguration koennte die Anwendung nicht einmal starten,
        um den Fehler anzuzeigen. Sie wird deshalb beiseitegelegt."""
        target = tmp_path / "bootstrap.json"
        target.write_text("{ das ist kein JSON", encoding="utf-8")
        config, notes = load_bootstrap(target)
        assert config.db_path
        assert any("unlesbar" in n for n in notes)
        assert list(tmp_path.glob("bootstrap.corrupt-*.json"))
        assert target.exists(), "eine frische Standarddatei muss wieder da sein"

    def test_unknown_keys_are_ignored(self, tmp_path) -> None:
        target = tmp_path / "bootstrap.json"
        target.write_text(json.dumps({"log_level": "INFO", "zukunft": 1}), encoding="utf-8")
        config, notes = load_bootstrap(target)
        assert config.log_level == "INFO"
        assert any("zukunft" in n for n in notes)

    def test_bootstrap_liegt_in_der_registry(self, registry, tmp_path, monkeypatch) -> None:
        monkeypatch.setattr("app.config.bootstrap.app_data_dir", lambda: tmp_path)
        config, _ = load_bootstrap(registry)
        assert config.first_run
        stored = registry.read(SECTION_BOOTSTRAP)
        assert stored["db_path"] == config.db_path
        assert stored["log_level"] == "INFO"

    def test_alte_bootstrap_json_wird_einmal_uebernommen(
        self, registry, tmp_path, monkeypatch
    ) -> None:
        monkeypatch.setattr("app.config.bootstrap.app_data_dir", lambda: tmp_path)
        legacy = tmp_path / "bootstrap.json"
        legacy.write_text(json.dumps({"db_path": "Q:/lib.db", "log_level": "DEBUG"}),
                          encoding="utf-8")

        config, notes = load_bootstrap(registry)

        assert (config.db_path, config.log_level) == ("Q:/lib.db", "DEBUG")
        assert registry.read(SECTION_BOOTSTRAP)["db_path"] == "Q:/lib.db"
        assert not legacy.exists()
        assert (tmp_path / "bootstrap.json.migrated").exists()
        assert any("Registry" in n for n in notes)


class TestSchema:
    def test_every_default_passes_its_own_validator(self) -> None:
        """Ein Standardwert, der die eigene Validierung nicht besteht, waere eine
        Falle: der erste Start wuerde ihn sofort wieder zuruecksetzen."""
        for definition in all_defs():
            assert definition.coerce(definition.serialize(definition.default)) is not None, definition.key

    def test_bool_coercion_accepts_stored_representation(self) -> None:
        definition = SETTINGS["ui.show_folder_counts"]
        assert definition.coerce("1") is True
        assert definition.coerce("0") is False
        with pytest.raises(ValidationError):
            definition.coerce("vielleicht")

    def test_range_validators_reject_out_of_range(self) -> None:
        with pytest.raises(ValidationError):
            SETTINGS["analysis.similarity_threshold"].coerce(1.5)
        with pytest.raises(ValidationError):
            SETTINGS["jobs.io_threads"].coerce(0)

    def test_choice_validator(self) -> None:
        assert SETTINGS["ui.theme"].coerce("dark") == "dark"
        with pytest.raises(ValidationError):
            SETTINGS["ui.theme"].coerce("neon")

    def test_farbwert(self) -> None:
        assert SETTINGS["ui.splash_text_color"].coerce("#dec84a") == "#dec84a"
        assert SETTINGS["ui.splash_outline_color"].coerce("white") == "white"
        with pytest.raises(ValidationError):
            SETTINGS["ui.splash_text_color"].coerce("#12")

    def test_thumbnail_sizes_are_sorted_and_deduplicated(self) -> None:
        assert SETTINGS["thumbnails.sizes"].coerce("[512, 128, 128, 256]") == [128, 256, 512]

    def test_gestrichene_einstellungen_sind_weg(self) -> None:
        for key in ("ui.color_background", "ui.color_accent_dim", "system.log_level"):
            assert key not in SETTINGS

    def test_ausgeblendete_gibt_es_alle(self) -> None:
        assert NOT_IN_DIALOG <= set(SETTINGS)


def _service(store, reporter) -> SettingsService:
    service = SettingsService(StoreSettingsRepository(store), reporter)
    service.load()
    return service


class TestSettingsService:
    def test_load_seeds_all_defaults(self, reporter) -> None:
        store = MemoryStore()
        service = _service(store, reporter)
        assert set(store.read(SECTION_SETTINGS)) == set(SETTINGS)
        assert service.get("thumbnails.default_size") == 256
        assert service.get("ui.editor_read_only") is True

    def test_missing_setting_is_added_on_next_start(self, reporter) -> None:
        """Neue Programmversionen duerfen Einstellungen hinzufuegen, ohne eine
        bestehende Installation zu beschaedigen (Spezifikation 11)."""
        store = MemoryStore()
        _service(store, reporter)
        store.delete(SECTION_SETTINGS, "ui.theme")
        service = _service(store, reporter)
        assert service.get("ui.theme") == "system"
        assert store.read(SECTION_SETTINGS)["ui.theme"] == "system"

    def test_invalid_stored_value_is_repaired_and_logged(self, reporter, collected) -> None:
        store = MemoryStore()
        _service(store, reporter)
        store.write(SECTION_SETTINGS, "thumbnails.default_size", "siebzehn")

        service = _service(store, reporter)
        assert service.get("thumbnails.default_size") == 256
        assert any("zurueckgesetzt" in e.message for e in collected)

    def test_set_persists_and_survives_reload(self, reporter, tmp_path) -> None:
        service = _service(JsonFileStore(tmp_path / "c.json"), reporter)
        service.set("thumbnails.default_size", 512)
        again = _service(JsonFileStore(tmp_path / "c.json"), reporter)
        assert again.get("thumbnails.default_size") == 512

    def test_set_schreibt_sofort_in_die_registry(self, registry, reporter) -> None:
        service = _service(registry, reporter)
        service.set("ui.editor_font_size", 14)
        service.set("library.roots", ["Z:/Instagram"])
        werte = registry.read(SECTION_SETTINGS)
        assert werte["ui.editor_font_size"] == "14"
        assert json.loads(werte["library.roots"]) == ["Z:/Instagram"]
        assert _service(registry, reporter).get("library.roots") == ["Z:/Instagram"]

    def test_set_rejects_invalid_value(self, reporter, collected) -> None:
        service = _service(MemoryStore(), reporter)
        with pytest.raises(ValidationError):
            service.set("analysis.cluster_threshold", 3.0)
        assert service.get("analysis.cluster_threshold") == SETTINGS[
            "analysis.cluster_threshold"
        ].default
        assert any("abgelehnt" in e.message for e in collected)

    def test_unknown_key_raises(self, reporter) -> None:
        service = _service(MemoryStore(), reporter)
        with pytest.raises(UnknownSettingError):
            service.get("gibt.es.nicht")

    def test_change_notification_fires_once(self, reporter) -> None:
        service = _service(MemoryStore(), reporter)
        seen: list[tuple[str, object]] = []
        service.subscribe("jobs.io_threads", lambda k, v: seen.append((k, v)))

        service.set("jobs.io_threads", 8)
        service.set("jobs.io_threads", 8)  # unveraendert, darf nicht erneut feuern

        assert seen == [("jobs.io_threads", 8)]

    def test_global_listener_sees_every_change(self, reporter) -> None:
        service = _service(MemoryStore(), reporter)
        seen: list[str] = []
        service.subscribe(None, lambda k, v: seen.append(k))
        service.set("ui.theme", "dark")
        service.set("ui.editor_font_size", 12)
        assert seen == ["ui.theme", "ui.editor_font_size"]

    def test_broken_listener_does_not_break_set(self, reporter, collected) -> None:
        service = _service(MemoryStore(), reporter)

        def bad(key: str, value: object) -> None:
            raise RuntimeError("Zuhoerer defekt")

        service.subscribe("ui.theme", bad)
        service.set("ui.theme", "dark")

        assert service.get("ui.theme") == "dark"
        assert any(e.source == "config.listener" for e in collected)

    def test_config_version_is_recorded(self, reporter) -> None:
        service = _service(MemoryStore(), reporter)
        assert service.get("system.config_version") == CONFIG_VERSION


class TestFensterzustandUndBootstrap:
    def test_fensterzustand_kommt_als_bytes_zurueck(self, reporter, tmp_path) -> None:
        service = _service(JsonFileStore(tmp_path / "c.json"), reporter)
        assert service.window_state("geometry") is None
        service.set_window_state("geometry", b"\x00\x01geo")
        again = _service(JsonFileStore(tmp_path / "c.json"), reporter)
        assert again.window_state("geometry") == b"\x00\x01geo"

    def test_fensterzustand_in_der_registry_ist_binaer(self, registry, reporter) -> None:
        service = _service(registry, reporter)
        service.set_window_state("splitter.library", b"\xff\x00")
        assert registry.read(SECTION_WINDOW) == {"splitter.library": b"\xff\x00"}

    def test_bootstrap_werte_lesen_und_pruefen(self, reporter) -> None:
        store = MemoryStore()
        save_bootstrap(BootstrapConfig(db_path="D:/a.db"), store)
        service = _service(store, reporter)
        assert service.bootstrap_values()["db_path"] == "D:/a.db"
        service.set_bootstrap_value("log_level", "debug")
        assert store.read(SECTION_BOOTSTRAP)["log_level"] == "DEBUG"
        with pytest.raises(ValidationError):
            service.set_bootstrap_value("log_level", "laut")
        with pytest.raises(ValidationError):
            service.set_bootstrap_value("db_path", "  ")
        with pytest.raises(ValidationError):
            service.set_bootstrap_value("version", "9")

    def test_speicherort_wird_genannt(self, reporter, tmp_path) -> None:
        service = _service(JsonFileStore(tmp_path / "c.json"), reporter)
        assert service.storage_description().endswith("c.json")


class TestUebernahmeAusDerDatenbank:
    """Eine Installation von vor der Registry-Fassung: die Einstellungen stehen
    in der Tabelle settings. Sie werden einmal uebernommen."""

    def test_werte_werden_uebernommen_und_ungueltige_uebergangen(self, reporter) -> None:
        store = MemoryStore()
        service = _service(store, reporter)
        imported = service.import_legacy({
            "ui.theme": "dark",
            "library.roots": '["Z:/Instagram"]',
            "thumbnails.default_size": "keine zahl",
            "ui.language": "de",                     # gibt es nicht mehr
            "system.config_version": "1",            # bleibt die des Speichers
        })
        assert sorted(imported) == ["library.roots", "ui.theme"]
        assert service.get("ui.theme") == "dark"
        assert service.get("library.roots") == ["Z:/Instagram"]
        assert service.get("system.config_version") == CONFIG_VERSION
        assert store.read(SECTION_SETTINGS)["ui.theme"] == "dark"

    def test_nur_einmal(self, reporter) -> None:
        store = MemoryStore()
        service = _service(store, reporter)
        service.import_legacy({"ui.theme": "dark"})
        service.set("ui.theme", "light")
        assert service.import_legacy({"ui.theme": "dark"}) == []
        assert service.get("ui.theme") == "light"

    def test_start_uebernimmt_die_tabelle_und_entfernt_sie(self, tmp_path) -> None:
        """Der ganze Weg: alte Datenbank mit Tabelle settings, erster Start der neuen Fassung."""
        from app.application import Application
        from app.core.errors import ErrorReporter
        from app.database.connection import Database
        from app.database.migrations import MIGRATIONS

        db_path = tmp_path / "library.db"
        old = Database(db_path, ErrorReporter())
        conn = old.open_writer_connection()
        for migration in MIGRATIONS:
            if migration.version > 2:
                break
            conn.execute("BEGIN")
            migration.up(conn)
            conn.execute("PRAGMA user_version=" + str(migration.version))
            conn.execute("COMMIT")
        conn.execute("INSERT INTO settings(key, value, value_type) VALUES"
                     " ('ui.theme', 'dark', 'str'), ('ui.editor_font_size', '15', 'int')")
        conn.commit()
        conn.close()
        old.close()

        config = tmp_path / "config.json"
        save_bootstrap(
            BootstrapConfig(
                db_path=str(db_path),
                thumbnail_cache_dir=str(tmp_path / "thumbs"),
                log_dir=str(tmp_path / "logs"),
                log_level="CRITICAL",
            ),
            config,
        )
        app = Application(bootstrap_file=config)
        result = app.startup()
        try:
            assert result.ok, result.message
            assert app.settings.get("ui.theme") == "dark"
            assert app.settings.get("ui.editor_font_size") == 15
            assert any("uebernommen" in n for n in result.notes)
            assert not app.database.scalar(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
            )
        finally:
            app.shutdown()

        stored = JsonFileStore(config).read(SECTION_SETTINGS)
        assert stored["ui.theme"] == "dark"


class TestEinstellungenWartenNichtAufDieDatenbank:
    """Gemeldet war: der Einstellungsdialog stuerzte beim Klick auf OK mit
    `TimeoutError` ab, weil das Speichern hinter einer langen Analyse im
    Datenbank-Schreibfaden wartete. Seit die Einstellungen in der Registry
    liegen, beruehren sie den Schreibfaden ueberhaupt nicht mehr."""

    def test_set_mit_blockiertem_schreiber(self, writer, reporter) -> None:
        import threading
        import time

        service = _service(MemoryStore(), reporter)
        blockade = threading.Event()
        writer.submit(lambda conn: blockade.wait(timeout=30.0), label="haenger")
        try:
            began = time.monotonic()
            service.set("ui.color_accent", '{"dark": "#123456"}')
            service.set("thumbnails.default_size", 512)
            gebraucht = time.monotonic() - began
        finally:
            blockade.set()
        assert gebraucht < 2.0
        assert service.get("ui.color_accent") == '{"dark": "#123456"}'

    def test_kein_schreibfaden_im_einstellungsspeicher(self) -> None:
        import pathlib

        quelle = (
            pathlib.Path(__file__).resolve().parent.parent
            / "app" / "config" / "settings_store.py"
        ).read_text(encoding="utf-8")
        assert "writer" not in quelle.lower().replace("schreibfaden", "")
        assert ".result(timeout=" not in quelle


class TestVerwaisteEinstellungenVerschwinden:
    """Gestrichene Einstellungen bleiben nicht ewig stehen - ausser beim Herabstufen."""

    def _mit_leiche(self, store, reporter, version: int) -> None:
        _service(store, reporter)
        store.write(SECTION_SETTINGS, "ui.language", "de")
        store.write(SECTION_SETTINGS, "system.config_version", str(version))

    def test_die_leiche_wird_entfernt(self, reporter) -> None:
        store = MemoryStore()
        self._mit_leiche(store, reporter, CONFIG_VERSION)
        _service(store, reporter)
        keys = set(store.read(SECTION_SETTINGS))
        assert "ui.language" not in keys
        assert keys == set(SETTINGS), "es darf weder etwas fehlen noch uebrig sein"

    def test_beim_herabstufen_bleibt_alles_stehen(self, reporter) -> None:
        """Unbekannt heisst hier "aus einer neueren Fassung", nicht "Leiche"."""
        store = MemoryStore()
        self._mit_leiche(store, reporter, CONFIG_VERSION + 5)
        _service(store, reporter)
        assert "ui.language" in store.read(SECTION_SETTINGS)

    def test_ohne_leiche_wird_nichts_gemeldet(self, reporter, collected) -> None:
        _service(MemoryStore(), reporter)
        assert not any(e.message_key == "config:pruned" for e in collected)
