"""Die vier Meldungen aus der Problemliste (Stand 20.12.2026) - je ein Test.

1. app.shutdown: TimeoutError beim Leeren des Schreibfadens (9 Mal)
2. jobs.PromptAnalysisJob: TypeError: 'code' object is not iterable (1 Mal)
3. jobs.thumbnails: "Vorschaubild nicht erzeugbar ... cannot identify image file" (5 Mal)
4. filesystem.scanner: "Ordner nicht lesbar: Z:/Instagram\\Neuer Ordner" (2 Mal)
"""

from __future__ import annotations

import threading
import time

import pytest
from PIL import Image

from app.analysis.similarity import PromptVector, SimilarityEngine
from app.core.cancellation import CancellationToken
from app.dto.models import ImageItem, ThumbnailState
from app.filesystem.nas_health import BreakerState, NasHealthMonitor
from app.filesystem.scanner import Scanner
from app.filesystem.thumbnail_cache import ThumbnailCache
from app.filesystem.thumbnail_renderer import ThumbnailRenderer
from app.jobs.thumbnail_jobs import ThumbnailJob, is_content_error
from app.repositories.folder_repo import FolderRepository
from app.repositories.image_repo import ImageRepository
from app.repositories.prompt_repo import PromptRepository


# 1 ---------------------------------------------------------------------------


class TestBeendenMitBeschaeftigtemSchreiber:
    """Steckt der Schreibfaden in einem grossen Vorgang, dauert er laenger als
    jede feste Frist. Das Beenden wartet, solange er vorankommt, und meldet
    sonst eine Warnung - keinen Fehler mit Traceback."""

    def test_kurzer_rueckstau_wird_abgewartet(self, application, collected) -> None:
        def langsam(_conn) -> None:
            time.sleep(0.3)

        for _ in range(3):
            application.writer.submit(langsam, label="langsam")
        application.SHUTDOWN_IDLE_S = 5.0
        application.shutdown()
        assert not any(e.source == "app.shutdown" for e in collected)

    def test_haenger_wird_zur_warnung(self, application, reporter, collected) -> None:
        application.reporter.add_sink(type("S", (), {"handle": lambda self, e: collected.append(e)})())
        blockade = threading.Event()
        application.writer.submit(lambda _conn: blockade.wait(timeout=20), label="haenger")
        application.SHUTDOWN_IDLE_S = 0.4
        application.SHUTDOWN_MAX_WAIT_S = 0.8
        # Ein haengender Stapel zaehlt als "arbeitet" - erst die Obergrenze greift.
        began = time.monotonic()
        try:
            application._drain_writer()
        finally:
            blockade.set()
        assert time.monotonic() - began < 10
        meldungen = [e for e in collected if e.source == "app.shutdown"]
        assert meldungen, "Der Abbruch des Wartens muss vermerkt werden"
        assert all(e.message_key == "app:flush_incomplete" for e in meldungen)
        assert all(e.severity.name == "WARNING" for e in meldungen)
        application.shutdown()


# 2 ---------------------------------------------------------------------------


class TestAehnlichkeitOhneGeneratorausdruck:
    def test_gewicht_ist_die_summe_der_idf(self) -> None:
        engine = SimilarityEngine({1: 1.5, 2: 0.5, 3: 2.0}, threshold=0.0, top_k=5)
        assert engine._weight(frozenset({1, 2, 99})) == pytest.approx(2.0)
        assert engine._weight(()) == 0.0

    def test_kein_generatorausdruck_im_heissen_pfad(self) -> None:
        """Der Absturz trat in genau diesem Ausdruck auf; er ist ersetzt."""
        import dis

        befehle = {i.argrepr for i in dis.get_instructions(SimilarityEngine._weight)}
        assert not any("genexpr" in name for name in befehle)

    def test_ergebnis_unveraendert(self) -> None:
        idf = {s: 1.0 + s / 10 for s in range(20)}
        engine = SimilarityEngine(idf, threshold=0.1, top_k=3)
        vectors = [
            PromptVector(1, frozenset({1, 2, 3, 4})),
            PromptVector(2, frozenset({1, 2, 3, 5})),
            PromptVector(3, frozenset({10, 11, 12})),
        ]
        neighbours, _stats = engine.build(vectors, CancellationToken())
        assert [n.key for n in neighbours[1]] == [2]
        assert neighbours[1][0].similarity == pytest.approx(
            engine.similarity_of(vectors[0], vectors[1])
        )


# 3 ---------------------------------------------------------------------------


def _item(path, key="k1", state=ThumbnailState.UNKNOWN, item_id=1) -> ImageItem:
    return ImageItem(
        id=item_id, folder_id=1, filename=path.name, stem=path.stem, full_path=str(path),
        thumbnail_key=key, thumbnail_state=state, prompt_id=None, file_size=1,
        modified_time=1,
    )


class TestBeschaedigtesBild:
    def _job(self, tmp_path, reporter, items, health):
        return ThumbnailJob(
            items,
            ThumbnailCache(tmp_path / "cache", reporter),
            ThumbnailRenderer(),
            health,
            reporter,
            sizes=(128,),
            display_size=128,
        )

    def test_kein_bild_ist_kein_nas_fehler(self, tmp_path, reporter, collected) -> None:
        """Frueher zaehlte "cannot identify image file" als Zugriffsfehler - drei
        beschaedigte Bilder in Folge sperrten das ganze NAS."""
        health = NasHealthMonitor(reporter, failure_threshold=3)
        health.register_root(str(tmp_path))
        items = []
        for n in range(4):
            path = tmp_path / ("kaputt" + str(n) + ".png")
            path.write_bytes(b"das ist kein PNG")
            items.append(_item(path, key="k" + str(n), item_id=n + 1))

        result = self._job(tmp_path, reporter, items, health).run_job()

        assert result.failed == 4
        assert health.state_of(str(tmp_path)) is BreakerState.CLOSED
        assert sorted(result.broken) == ["k0", "k1", "k2", "k3"]
        assert all(state == int(ThumbnailState.FAILED) for state, _id in result.states)
        meldungen = [e for e in collected if e.source == "jobs.thumbnails"]
        assert len({e.message_key for e in meldungen}) == 4, "je Datei eine eigene Meldung"
        assert all("beschaedigt" in e.message for e in meldungen)
        assert str(items[0].full_path) in meldungen[0].details

    def test_zugriffsfehler_bleibt_ein_zugriffsfehler(self, tmp_path, reporter) -> None:
        health = NasHealthMonitor(reporter, failure_threshold=1)
        health.register_root(str(tmp_path))
        fehlt = tmp_path / "weg.png"

        result = self._job(tmp_path, reporter, [_item(fehlt)], health).run_job()

        assert result.failed == 1
        assert result.broken == []
        # Kein FAILED: nach einem NAS-Aussetzer soll das Bild wiederkommen.
        assert result.states == []
        assert health.state_of(str(tmp_path)) is BreakerState.OPEN

    def test_einordnung(self) -> None:
        from PIL import UnidentifiedImageError

        assert is_content_error(UnidentifiedImageError("cannot identify image file 'x.png'"))
        assert is_content_error(OSError("image file is truncated (3 bytes not processed)"))
        assert is_content_error(ValueError("unsupported"))
        assert not is_content_error(FileNotFoundError(2, "nicht gefunden"))
        assert not is_content_error(PermissionError(13, "verweigert"))
        assert not is_content_error(OSError(64, "Der angegebene Netzwerkname ist nicht mehr verfuegbar"))

    def test_kein_neuer_versuch_bei_jedem_hinsehen(self, qapp, application, tmp_path) -> None:
        """Gemeldet wurde dieselbe Datei fuenfmal - bei jedem Anzeigen ein neuer Versuch."""
        application.build_services()
        service = application.image_service
        submitted = []
        service._jobs.submit = lambda job, **_kw: submitted.append(job)  # type: ignore[method-assign]

        kaputt = tmp_path / "kaputt.png"
        kaputt.write_bytes(b"nichts")
        service.request_thumbnails([_item(kaputt, key="schon-gescheitert",
                                          state=ThumbnailState.FAILED)])
        assert submitted == []

        service._broken.add("in-dieser-sitzung")
        service.request_thumbnails([_item(kaputt, key="in-dieser-sitzung")])
        assert submitted == []

        service.request_thumbnails([_item(kaputt, key="neu")])
        assert len(submitted) == 1


# 4 ---------------------------------------------------------------------------


@pytest.fixture
def scanner(database, writer, reporter):
    folders = FolderRepository(database, writer)
    images = ImageRepository(database, writer)
    prompts = PromptRepository(database, writer)
    health = NasHealthMonitor(reporter, failure_threshold=1)
    return Scanner(folders, images, prompts, reporter, health), folders, images, health


class TestVerschwundenerOrdner:
    """ "Neuer Ordner" wird im Explorer angelegt und gleich umbenannt - zwischen
    dem Einsammeln der Ordner und ihrem Einlesen ist er weg."""

    def test_umbenannt_waehrend_des_abgleichs(
        self, scanner, writer, tmp_path, collected
    ) -> None:
        scan, folders, images, health = scanner
        root = tmp_path / "Instagram"
        neu = root / "Neuer Ordner"
        neu.mkdir(parents=True)
        Image.new("RGB", (8, 8)).save(neu / "a.jpg")
        (neu / "a.txt").write_text("prompt", encoding="utf-8")
        scan.scan_root(str(root), CancellationToken())
        writer.flush()
        assert images.count() == 1

        # Der Ordner verschwindet genau zwischen Einsammeln und Einlesen.
        original = scan._collect_directories

        def einsammeln_dann_umbenennen(*args, **kwargs):
            gefunden = original(*args, **kwargs)
            neu.rename(root / "Dylan Ryder")
            return gefunden

        scan._collect_directories = einsammeln_dann_umbenennen
        stats = scan.scan_root(str(root), CancellationToken())
        writer.flush()

        assert stats.errors == 0
        assert health.state_of(str(root)) is BreakerState.CLOSED
        assert not any(e.message_key == "scanner:folder_unreadable" for e in collected)
        assert any(e.message_key == "scanner:folder_vanished" for e in collected)
        vorhanden = {f.name for f in folders.all_folders()}
        assert "Neuer Ordner" not in vorhanden
        assert images.count() == 0, "die Bilder des verschwundenen Ordners gelten als weg"

    def test_weggefallenes_laufwerk_bleibt_ein_fehler(self, scanner, tmp_path, collected) -> None:
        """Ist auch der Elternordner weg, ist es kein Umbenennen, sondern ein Ausfall."""
        scan, _folders, _images, _health = scanner
        weg = tmp_path / "gibt-es-nicht" / "auch-nicht"
        assert not Scanner._vanished(str(weg), FileNotFoundError(3, "Pfad nicht gefunden"))
        assert Scanner._vanished(str(tmp_path / "weg"), FileNotFoundError(3, "Pfad nicht gefunden"))
        assert not Scanner._vanished(str(tmp_path / "weg"), PermissionError(13, "verweigert"))
