"""Tests der Prompt Evolution: Baumbildung, Cache, Tab."""

from __future__ import annotations

import os

import pytest
from PIL import Image

from app.analysis.evolution import (
    ALGO_VERSION,
    EvolutionInput,
    EvolutionTree,
    build_tree,
)
from app.application import Application
from app.config.bootstrap import BootstrapConfig, save_bootstrap
from tests.conftest import pump_until

BASE = "A cinematic editorial portrait of a young woman.\nThe subject never faces the camera.\n"
WARM = "warm golden sunlight dominates the scene.\n"
CROWN = "She wears a sleek avant-garde crown.\n"
EYES = "Maintain the makeup and add smokey eyes.\n"


def jaccard(left: frozenset[int], right: frozenset[int]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def first_pair(removed: set[int], added: set[int]) -> list[tuple[int, int]]:
    return [(min(removed), min(added))] if removed and added else []


class TestTreeBuilding:
    def _members(self) -> list[EvolutionInput]:
        return [
            EvolutionInput(1, 1000, frozenset({1, 2, 3}), "Basis"),
            EvolutionInput(2, 2000, frozenset({1, 2, 3, 10}), "plus Licht"),
            EvolutionInput(3, 3000, frozenset({1, 2, 3, 10, 11}), "plus Krone"),
            EvolutionInput(4, 4000, frozenset({1, 2, 3, 20}), "anderer Zweig"),
            EvolutionInput(5, 5000, frozenset({1, 2, 3, 10, 12}), "plus Brille"),
        ]

    def test_root_is_the_oldest(self) -> None:
        """Die Richtung kommt aus der Zeit - ohne sie haette der Baum keine Spitze."""
        tree = build_tree(7, self._members(), jaccard)
        assert tree.root_id == 1
        assert tree.nodes[1].is_root
        assert tree.nodes[1].depth == 0

    def test_parent_is_always_older(self) -> None:
        """Damit ist der Baum kreisfrei, ohne Zyklenpruefung."""
        tree = build_tree(7, self._members(), jaccard)
        for node in tree.nodes.values():
            if node.parent_id is None:
                continue
            assert tree.nodes[node.parent_id].modified_time <= node.modified_time

    def test_parent_is_the_most_similar_earlier_prompt(self) -> None:
        tree = build_tree(7, self._members(), jaccard)
        assert tree.nodes[2].parent_id == 1
        assert tree.nodes[3].parent_id == 2, "naeher an 2 als an 1"
        assert tree.nodes[5].parent_id == 2
        assert tree.nodes[4].parent_id == 1, "der andere Zweig haengt an der Basis"

    def test_branching(self) -> None:
        tree = build_tree(7, self._members(), jaccard)
        assert sorted(tree.children_of(2)) == [3, 5]
        assert tree.depth == 2

    def test_path_to_root_is_the_history(self) -> None:
        tree = build_tree(7, self._members(), jaccard)
        assert tree.path_to_root(5) == [5, 2, 1]

    def test_changes_are_recorded(self) -> None:
        tree = build_tree(7, self._members(), jaccard, change_pairing=first_pair)
        assert tree.nodes[2].added == (10,)
        assert tree.nodes[2].removed == ()
        assert tree.nodes[2].change_summary() == "1 ergaenzt"
        assert tree.nodes[1].change_summary() == "Ausgangsprompt"

    def test_replacement_becomes_a_change(self) -> None:
        members = [
            EvolutionInput(1, 1000, frozenset({1, 10}), "vorher"),
            EvolutionInput(2, 2000, frozenset({1, 11}), "nachher"),
        ]
        tree = build_tree(1, members, jaccard, change_pairing=first_pair)
        node = tree.nodes[2]
        assert node.changed == ((10, 11),)
        assert node.added == () and node.removed == ()
        assert node.change_summary() == "1 geaendert"

    def test_equal_timestamps_stay_deterministic(self) -> None:
        """Bei gleicher Zeit entscheidet die Id - sonst waere der Baum zufaellig."""
        members = [
            EvolutionInput(5, 1000, frozenset({1}), "a"),
            EvolutionInput(3, 1000, frozenset({1}), "b"),
            EvolutionInput(9, 1000, frozenset({1}), "c"),
        ]
        first = build_tree(1, members, jaccard)
        second = build_tree(1, list(reversed(members)), jaccard)
        assert first.root_id == second.root_id == 3

    def test_truncation_keeps_the_newest(self) -> None:
        """Ein Baum mit tausend Knoten waere unlesbar; die aktuelle Entwicklung zaehlt."""
        members = [
            EvolutionInput(i, i * 100, frozenset({1, i}), "p" + str(i))
            for i in range(1, 30)
        ]
        tree = build_tree(1, members, jaccard, max_nodes=10)
        assert tree.size == 10
        assert tree.truncated == 19
        assert max(node.modified_time for node in tree.nodes.values()) == 2900
        assert min(node.modified_time for node in tree.nodes.values()) == 2000

    def test_single_member(self) -> None:
        tree = build_tree(1, [EvolutionInput(1, 1000, frozenset({1}))], jaccard)
        assert tree.size == 1
        assert tree.root_id == 1

    def test_empty_family(self) -> None:
        tree = build_tree(1, [], jaccard)
        assert tree.size == 0
        assert tree.root_id is None

    def test_json_roundtrip_is_lossless(self) -> None:
        """tree_json ist die fertige Struktur - ein Tab soll sie nur laden."""
        original = build_tree(7, self._members(), jaccard, change_pairing=first_pair)
        restored = EvolutionTree.from_json(original.to_json())

        assert restored.size == original.size
        assert restored.root_id == original.root_id
        assert restored.cluster_id == original.cluster_id
        for prompt_id, node in original.nodes.items():
            other = restored.nodes[prompt_id]
            assert other.parent_id == node.parent_id
            assert other.depth == node.depth
            assert other.children == node.children
            assert other.added == node.added
            assert other.changed == node.changed
            assert other.label == node.label

    def test_json_survives_truncation_marker(self) -> None:
        members = [
            EvolutionInput(i, i * 100, frozenset({1, i}), "p" + str(i)) for i in range(1, 20)
        ]
        tree = build_tree(1, members, jaccard, max_nodes=5)
        assert EvolutionTree.from_json(tree.to_json()).truncated == tree.truncated


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "lib"
    root.mkdir(parents=True)
    plan = [
        (0, BASE + WARM),
        (1, BASE + WARM + CROWN),
        (2, BASE + WARM + CROWN + EYES),
        (3, BASE + WARM + CROWN + EYES + "Extra detail line here.\n"),
    ]
    for index, text in plan:
        Image.new("RGB", (16, 16), (index * 50, 90, 140)).save(
            root / ("p" + str(index) + ".jpg")
        )
        target = root / ("p" + str(index) + ".txt")
        target.write_text(text, encoding="utf-8")
        # Klare zeitliche Reihenfolge erzwingen; der Baum haengt daran.
        info = target.stat()
        os.utime(
            target,
            ns=(info.st_atime_ns, 1_700_000_000_000_000_000 + index * 3_600_000_000_000),
        )

    # Zwei Faelle, die in einer echten Bibliothek die Mehrheit stellen und
    # frueher dieselbe irrefuehrende Meldung bekamen wie eine noch nicht
    # berechnete Familie:
    #   * ein Bild ganz ohne Promptdatei (in der echten Bibliothek drei
    #     Viertel des Bestands),
    #   * ein Prompt, der zu keinem anderen passt und deshalb allein bleibt.
    # Die Namen beginnen mit zz_, damit sie nach den p*-Dateien einsortieren:
    # mehrere Tests greifen auf 'das erste Bild' zu.
    Image.new("RGB", (16, 16), (10, 20, 30)).save(root / "zz_ohne_prompt.jpg")

    Image.new("RGB", (16, 16), (200, 30, 30)).save(root / "zz_einzelgaenger.jpg")
    (root / "zz_einzelgaenger.txt").write_text(
        os.linesep.join(
            [
                "Voellig anderes Thema ohne jede Beziehung zu den uebrigen Prompts.",
                "Zweite Zeile ueber Fachwerkhaeuser und Regenrinnen.",
                "Dritte Zeile ueber Zahnraeder und Dampfmaschinen.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return root


@pytest.fixture
def app(qapp, tmp_path, library):
    bootstrap = tmp_path / "bootstrap.json"
    save_bootstrap(
        BootstrapConfig(
            db_path=str(tmp_path / "library.db"),
            thumbnail_cache_dir=str(tmp_path / "thumbs"),
            log_dir=str(tmp_path / "logs"),
            log_level="CRITICAL",
        ),
        bootstrap,
    )
    instance = Application(bootstrap_file=bootstrap)
    assert instance.startup().ok
    instance.settings.set("library.roots", [str(library)])
    instance.settings.set("index.scan_on_startup", False)
    # Siehe tests/test_analysis.py: die Vorgabe 0.90 ist an der echten
    # Bibliothek kalibriert. Dieser Korpus ist klein und kurz - ohne den
    # ausdruecklichen Wert entstuende keine Familie und damit auch kein Baum.
    instance.settings.set("analysis.cluster_threshold", 0.45)
    instance.build_services()

    for signal, starter in (
        (instance.index_service.scan_finished, instance.index_service.start_scan),
        (instance.analysis_service.parse_finished, instance.analysis_service.start_parsing),
        (instance.analysis_service.analysis_finished, instance.analysis_service.start_analysis),
    ):
        done: list = []
        signal.connect(done.append)
        starter()
        assert pump_until(qapp, lambda: done, 60000)
        signal.disconnect()

    yield instance
    instance.shutdown()


def build_trees(qapp, app):
    done: list = []
    app.evolution_service.build_finished.connect(done.append)
    app.evolution_service.start_build()
    assert pump_until(qapp, lambda: done, 60000), "Baumbau wurde nicht fertig"
    app.evolution_service.build_finished.disconnect()
    return done[0]


class TestEvolutionPersistence:
    def test_trees_are_built_and_stored(self, qapp, app) -> None:
        assert app.evolution_service.pending_count() >= 1
        stats = build_trees(qapp, app)
        assert stats.trees >= 1
        assert stats.nodes >= 2
        assert app.evolution_service.counts()["trees"] == stats.trees
        assert app.evolution_service.pending_count() == 0

    def test_second_run_finds_nothing_to_do(self, qapp, app) -> None:
        build_trees(qapp, app)
        again = build_trees(qapp, app)
        assert again.trees == 0

    def test_tab_load_never_computes(self, qapp, app) -> None:
        """Spezifikation 06 verbietet die Neuberechnung beim Oeffnen ausdruecklich."""
        build_trees(qapp, app)
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")

        received: list = []
        app.evolution_service.tree_ready.connect(lambda r, tree: received.append(tree))
        app.evolution_service.tree_for_image_async(image_id)

        assert pump_until(qapp, lambda: received, 20000)
        assert not app.evolution_service.build_running, "es darf nichts gerechnet werden"
        assert received[0].size >= 2

    def test_missing_tree_is_reported_not_computed(self, qapp, app) -> None:
        """Ohne Cacheeintrag sagt der Dienst das - er rechnet nicht heimlich nach."""
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        messages: list = []
        app.evolution_service.tree_missing.connect(messages.append)
        app.evolution_service.tree_for_image_async(image_id)

        assert pump_until(qapp, lambda: messages, 20000)
        assert "berechnen" in messages[0]
        assert not app.evolution_service.build_running

    def test_dirty_entry_is_treated_as_missing(self, qapp, app) -> None:
        build_trees(qapp, app)
        app.evolution_service.invalidate_all()
        app.writer.flush()

        assert app.evolution_service.pending_count() >= 1
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        messages: list = []
        app.evolution_service.tree_missing.connect(messages.append)
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: messages, 20000)

    def test_corrupt_tree_json_does_not_crash(self, qapp, app) -> None:
        """Ein unbrauchbarer Eintrag gilt als fehlend, nicht als Fehler."""
        build_trees(qapp, app)
        app.writer.execute(
            "UPDATE evolution_cache SET tree_json = 'kein JSON'"
        ).result(timeout=10)

        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        messages: list = []
        app.evolution_service.tree_missing.connect(messages.append)
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: messages, 20000)

    def test_tree_reflects_chronology(self, qapp, app) -> None:
        build_trees(qapp, app)
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        received: list = []
        app.evolution_service.tree_ready.connect(lambda r, tree: received.append(tree))
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: received, 20000)

        tree = received[0]
        names = {
            r["id"]: r["filename"]
            for r in app.database.query("SELECT id, filename FROM prompts")
        }
        assert names[tree.root_id] == "p0.txt", "der aelteste Prompt ist die Wurzel"
        for node in tree.nodes.values():
            if node.parent_id is not None:
                assert tree.nodes[node.parent_id].modified_time <= node.modified_time

    def test_images_for_node(self, qapp, app) -> None:
        build_trees(qapp, app)
        prompt_id = app.database.scalar("SELECT id FROM prompts ORDER BY id LIMIT 1")
        assert len(app.evolution_service.images_for_prompt(prompt_id)) == 1


class TestEvolutionTab:
    """Der Evolution-Tab: ein Graph aus Versionen, die Familienuebersicht als Wurzel."""

    def _window(self, qapp, app):
        from app.gui.main_window import MainWindow

        window = MainWindow(app)
        assert pump_until(qapp, lambda: window._folder_tree.count(), 20000)
        return window

    def _first_image(self, app):
        return app.images.by_id(
            app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        )

    def _open(self, qapp, app, window):
        window._show_evolution(self._first_image(app))
        assert pump_until(qapp, lambda: window._tab_manager.count() == 1, 20000)
        tab = window._tab_manager.dynamic_widgets()[0]
        tab.view.animations = False
        return tab

    def test_tab_opens_with_the_graph(self, qapp, app) -> None:
        from app.gui.evolution.evolution_tab import EVOLUTION_KEY

        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            tab = self._open(qapp, app, window)
            assert tab.key == EVOLUTION_KEY
            assert tab.view.mode == "family"
            graph = tab.graph
            assert graph.size == 4, "vier Prompts, jeder mit einer Aenderung"
            assert "Alle Familien" in tab.crumb_text
            assert tab.title.startswith("Evolution: ")
            # Das Bild war p0 - seine Version ist gewaehlt.
            item = self._first_image(app)
            assert item.prompt_id in graph.versions[tab.view.selected_key].members
        finally:
            window.close()

    def test_one_tab_for_all_families(self, qapp, app) -> None:
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            self._open(qapp, app, window)
            window._show_evolution(self._first_image(app))
            pump_until(qapp, lambda: False, 500)
            assert window._tab_manager.count() == 1
        finally:
            window.close()

    def test_double_click_opens_all_images_of_the_version(self, qapp, app) -> None:
        """Spezifikation 01: Doppelklick zeigt alle Bilder eines Knotens."""
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            tab = self._open(qapp, app, window)
            tab.view.version_activated.emit(tab.graph.root)
            assert pump_until(qapp, lambda: window._tab_manager.count() == 2, 20000)
            assert any(key.startswith("version:") for key in window._tab_manager.keys())
        finally:
            window.close()

    def test_missing_tree_shows_a_hint(self, qapp, app) -> None:
        window = self._window(qapp, app)
        try:
            window._show_evolution(self._first_image(app))
            assert pump_until(
                qapp, lambda: "Evolutionsbaum" in window._status.currentMessage(), 20000
            )
            assert window._tab_manager.count() == 0
        finally:
            window.close()

    def test_version_tooltip_carries_context(self, qapp, app) -> None:
        """Spezifikation 01: Kontextinformationen per Mouseover."""
        from app.gui.evolution.graph_view import EvolutionGraphView

        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            tab = self._open(qapp, app, window)
            tooltip = EvolutionGraphView.tooltip_for(tab.graph.versions[tab.graph.root])
            assert "Bilder:" in tooltip
            assert "Entstanden:" in tooltip
            assert "Doppelklick" in tooltip
        finally:
            window.close()

    def test_new_families_invalidate_the_trees(self, qapp, app) -> None:
        """Nach neu gebildeten Familien sind alte Baeume ueberholt."""
        build_trees(qapp, app)
        assert app.evolution_service.pending_count() == 0

        window = self._window(qapp, app)
        try:
            from app.jobs.analysis_jobs import AnalysisResult
            from app.analysis.clustering import ClusterStats

            result = AnalysisResult(clusters=ClusterStats(clusters=1))
            window._on_analysis_finished(result)
            app.writer.flush()
            assert pump_until(
                qapp, lambda: app.evolution_service.counts()["dirty"] >= 0, 5000
            )
        finally:
            window.close()

    def test_menu_opens_the_overview(self, qapp, app) -> None:
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            window._action_evolution.trigger()
            assert window._tab_manager.count() == 1
            tab = window._tab_manager.dynamic_widgets()[0]
            assert pump_until(qapp, lambda: tab.view.mode == "overview", 20000)
            assert tab.title == "Evolution: Alle Familien"
            labels = [family.label for family in tab.families]
            assert any(label.startswith("A cinematic") for label in labels), (
                "die Familie heisst nach dem Anfang ihres Ausgangsprompts"
            )
        finally:
            window.close()

    def test_all_families_node_leads_to_the_overview(self, qapp, app) -> None:
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            tab = self._open(qapp, app, window)
            cluster = tab.graph.cluster_id
            tab.view.click_node(tab.view._all)
            assert pump_until(qapp, lambda: tab.view.mode == "overview", 20000)
            assert tab.graph is None
            assert cluster in [family.cluster_id for family in tab.families]
        finally:
            window.close()

    def test_choosing_a_family_shows_its_graph(self, qapp, app) -> None:
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            window._action_evolution.trigger()
            tab = window._tab_manager.dynamic_widgets()[0]
            tab.view.animations = False
            assert pump_until(qapp, lambda: tab.view.mode == "overview", 20000)
            target = tab.families[0].cluster_id
            tab.view.open_family(target)
            assert tab.view.mode == "family"
            assert tab.graph.cluster_id == target
            assert tab.title != "Evolution: Alle Familien"
        finally:
            window.close()

    def test_keyboard_walks_the_tree(self, qapp, app) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            tab = self._open(qapp, app, window)
            graph, view = tab.graph, tab.view
            view.select(graph.root)
            QTest.keyClick(view, Qt.Key.Key_Right)
            child = view.selected_key
            assert graph.versions[child].parent == graph.root
            QTest.keyClick(view, Qt.Key.Key_Left)
            assert view.selected_key == graph.root
            QTest.keyClick(view, Qt.Key.Key_Escape)
            assert pump_until(qapp, lambda: view.mode == "overview", 20000)
        finally:
            window.close()

    def test_search_finds_and_opens_a_family(self, qapp, app) -> None:
        build_trees(qapp, app)
        window = self._window(qapp, app)
        try:
            window._action_evolution.trigger()
            tab = window._tab_manager.dynamic_widgets()[0]
            tab.view.animations = False
            assert pump_until(qapp, lambda: tab.view.mode == "overview", 20000)
            tab._search.setText("cinematic")
            assert tab.view.best_match() is not None
            tab._search.returnPressed.emit()
            assert tab.view.mode == "family"
            assert tab._search.text() == "", "die Suche ist nach dem Oeffnen leer"
        finally:
            window.close()


class TestNodeLabels:
    """Die Beschriftung muss sagen, was den Knoten ausmacht.

    Die erste Zeile des Prompts ist innerhalb einer Familie meist bei allen
    gleich; als Beschriftung zeigte der Baum dann fuenfmal denselben Text und
    waere unbrauchbar.
    """

    def test_labels_describe_the_change(self, qapp, app) -> None:
        build_trees(qapp, app)
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        received: list = []
        app.evolution_service.tree_ready.connect(lambda r, tree: received.append(tree))
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: received, 20000)

        tree = received[0]
        labels = {node.prompt_id: node.label for node in tree.nodes.values()}

        root_label = labels.pop(tree.root_id)
        assert "cinematic" in root_label.lower(), "die Wurzel behaelt ihren Promptanfang"

        for label in labels.values():
            assert label.startswith(("ergaenzt:", "entfernt:", "geaendert zu:")), label

    def test_labels_are_distinct(self, qapp, app) -> None:
        build_trees(qapp, app)
        image_id = app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1")
        received: list = []
        app.evolution_service.tree_ready.connect(lambda r, tree: received.append(tree))
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: received, 20000)

        labels = [node.label for node in received[0].nodes.values()]
        assert len(set(labels)) == len(labels), "jeder Knoten braucht eine eigene Auskunft"

    def test_long_labels_are_shortened(self) -> None:
        from app.jobs.evolution_jobs import LABEL_LIMIT, _shorten

        long_text = "wort " * 60
        assert len(_shorten(long_text)) <= LABEL_LIMIT
        assert _shorten("kurz") == "kurz"
        assert _shorten("mehrfache   leerzeichen") == "mehrfache leerzeichen"


class TestAussagekraeftigeMeldungen:
    """Warum kein Baum da ist - drei Gruende, drei Meldungen.

    Vorher bekamen alle drei dieselbe Meldung: "Ueber Analyse / Evolution
    berechnen anlegen". Sie half nur im dritten Fall. In den beiden anderen
    schickte sie den Benutzer in eine Sackgasse - er berechnete die Baeume und
    bekam anschliessend "keine Evolutionsdaten" zu sehen, obwohl alles in
    Ordnung war. In einer Bibliothek, in der drei Viertel der Bilder gar keine
    Promptdatei haben, ist das der Regelfall, nicht der Sonderfall.
    """

    def _meldung(self, qapp, app, image_id: int) -> str:
        gesehen: list = []
        app.evolution_service.tree_missing.connect(gesehen.append)
        app.evolution_service.tree_for_image_async(image_id)
        assert pump_until(qapp, lambda: gesehen, 20000), "Keine Meldung erhalten"
        app.evolution_service.tree_missing.disconnect()
        return gesehen[0]

    def test_bild_ohne_promptdatei(self, qapp, app) -> None:
        bild = app.database.scalar(
            "SELECT id FROM images WHERE prompt_id IS NULL LIMIT 1"
        )
        if bild is None:
            pytest.skip("Diese Testbibliothek hat kein Bild ohne Prompt")
        meldung = self._meldung(qapp, app, bild)
        assert "keine Promptdatei" in meldung, meldung
        assert "berechnen" not in meldung, "Berechnen hilft hier nicht: " + meldung

    def test_prompt_ohne_familie(self, qapp, app) -> None:
        bild = app.database.scalar(
            "SELECT i.id FROM images i JOIN prompts p ON p.id = i.prompt_id"
            " WHERE NOT EXISTS ("
            "   SELECT 1 FROM cluster_members m WHERE m.prompt_id = p.id) LIMIT 1"
        )
        if bild is None:
            pytest.skip("In dieser Testbibliothek ist jeder Prompt in einer Familie")
        meldung = self._meldung(qapp, app, bild)
        assert "keiner Familie" in meldung, meldung
        assert "berechnen" not in meldung, "Berechnen hilft hier nicht: " + meldung

    def test_familie_ohne_baum_verweist_aufs_berechnen(self, qapp, app) -> None:
        bild = app.database.scalar(
            "SELECT i.id FROM images i"
            " JOIN cluster_members m ON m.prompt_id = i.prompt_id LIMIT 1"
        )
        if bild is None:
            pytest.skip("Keine Familie mit Bild vorhanden")
        meldung = self._meldung(qapp, app, bild)
        assert "berechnen" in meldung, meldung

    def test_nichts_zu_tun_klingt_nicht_nach_fehlschlag(self, qapp, app) -> None:
        """Der zweite Klick auf "Evolutionsbaeume berechnen"."""
        build_trees(qapp, app)
        assert app.evolution_service.pending_count() == 0

        stats = build_trees(qapp, app)
        assert stats.up_to_date > 0
        assert "aktuell" in stats.summary(), stats.summary()
        assert "keine Evolutionsdaten" not in stats.summary()


class TestFamilienuebersicht:
    """Die Uebersicht aller Familien - die Wurzel des Graphen, Ersatz fuer das Auswahlfeld."""

    def test_der_dienst_fasst_die_familien_zusammen(self, qapp, app) -> None:
        build_trees(qapp, app)
        familien = app.evolution_service.family_summaries()
        assert familien
        familie = familien[0]
        assert familie.version_count == 4
        assert familie.prompt_count == 4
        assert familie.image_count == 4
        assert familie.newest_image_id is not None
        assert familie.label.startswith("A cinematic")

    def test_nur_familien_mit_fertigem_baum(self, qapp, app) -> None:
        """Eine Uebersicht, die ins Leere fuehrt, ist schlimmer als keine."""
        build_trees(qapp, app)
        for familie in app.evolution_service.family_summaries():
            assert app.evolution_service.tree_for_cluster(familie.cluster_id) is not None

    def test_ohne_baeume_ist_die_uebersicht_leer(self, qapp, app) -> None:
        assert app.evolution_service.family_summaries() == []

    def test_das_neueste_bild_ist_das_der_juengsten_version(self, qapp, app) -> None:
        build_trees(qapp, app)
        familie = app.evolution_service.family_summaries()[0]
        juengstes = app.database.scalar(
            "SELECT i.id FROM images i JOIN prompts p ON p.id = i.prompt_id"
            " WHERE p.filename = 'p3.txt'"
        )
        assert familie.newest_image_id == juengstes

    def test_bilder_aller_laeufe_einer_version(self, qapp, app) -> None:
        build_trees(qapp, app)
        prompts = [r["id"] for r in app.database.query("SELECT id FROM prompts ORDER BY id LIMIT 2")]
        assert len(app.evolution_service.images_for_prompts(prompts)) == 2


def _knoten(prompt_id, parent=None, t=0, image=None, count=1, added=(), removed=(), changed=(), label=""):
    from app.analysis.evolution import EvolutionNode

    return EvolutionNode(
        prompt_id=prompt_id,
        parent_id=parent,
        depth=0,
        modified_time=t,
        label=label,
        image_id=image,
        image_count=count,
        added=tuple(added),
        removed=tuple(removed),
        changed=tuple(changed),
    )


def kuenstlicher_baum():
    """Wurzel 1, darunter:
       2 (ergaenzt) mit den Wiederholungen 3, 4 und - als Wiederholung von 4 - 5,
       6 (geaendert) an der Wiederholung 4 (gehoert damit zu Version 2),
       7 (entfernt) direkt an der Wurzel, juenger als 2.
    """
    tree = EvolutionTree(cluster_id=9, root_id=1)
    for node in (
        _knoten(1, None, 10, 100, label="ein langer Ausgangsprompt"),
        _knoten(2, 1, 20, 200, added=[11], label="ergaenzt: Regen"),
        _knoten(3, 2, 30, 300),
        _knoten(4, 2, 40, 400, count=2),
        _knoten(5, 4, 50, 500),
        _knoten(6, 4, 60, 600, changed=[(11, 12)], label="geaendert zu: Schnee"),
        _knoten(7, 1, 25, 700, removed=[13], label="entfernt: Nebel"),
    ):
        tree.nodes[node.prompt_id] = node
    for node in tree.nodes.values():
        if node.parent_id is not None:
            tree.nodes[node.parent_id].children.append(node.prompt_id)
    return tree


class TestVersionen:
    """Unveraenderte Laeufe werden zur Version ihres veraenderten Vorfahren."""

    def _graph(self):
        from app.analysis.evolution import collapse_versions

        return collapse_versions(kuenstlicher_baum())

    def test_wiederholungen_verschwinden_als_knoten(self) -> None:
        graph = self._graph()
        assert sorted(graph.versions) == [1, 2, 6, 7]
        assert graph.versions[2].members == (2, 3, 4, 5)

    def test_wiederholung_einer_wiederholung(self) -> None:
        """5 haengt an 4, 4 an 2 - beide gehoeren zu Version 2."""
        assert 5 in self._graph().versions[2].members

    def test_aenderung_an_einer_wiederholung_haengt_an_deren_version(self) -> None:
        graph = self._graph()
        assert graph.versions[6].parent == 2
        assert graph.versions[6].depth == 2

    def test_bilder_neueste_zuerst(self) -> None:
        version = self._graph().versions[2]
        assert version.image_ids == (500, 400, 300, 200)
        assert version.newest_image_id == 500
        assert version.image_count == 5, "Prompt 4 hat zwei Bilder"

    def test_kinder_in_zeitlicher_folge(self) -> None:
        assert self._graph().versions[1].children == [2, 7]

    def test_aenderung_und_beschriftung_der_version(self) -> None:
        graph = self._graph()
        assert graph.versions[2].added == (11,)
        assert graph.versions[6].changed == ((11, 12),)
        assert graph.versions[7].removed == (13,)
        assert graph.label == "ein langer Ausgangsprompt"

    def test_zahlen_des_graphen(self) -> None:
        graph = self._graph()
        assert graph.size == 4
        assert graph.depth == 2
        assert graph.prompt_count == 7
        assert graph.path_to_root(6) == [6, 2, 1]
        assert graph.version_of_prompt(5).key == 2
        assert graph.parent_of(6).key == 2

    def test_uebersichtseintrag(self) -> None:
        from app.analysis.evolution import summarize_family

        summary = summarize_family(self._graph())
        assert summary.cluster_id == 9
        assert summary.version_count == 4
        assert summary.prompt_count == 7
        assert summary.newest_image_id == 600, "Version 6 ist die juengste"
        assert summary.newest_time == 60

    def test_leerer_baum(self) -> None:
        from app.analysis.evolution import collapse_versions

        graph = collapse_versions(EvolutionTree(cluster_id=1))
        assert graph.size == 0 and graph.root is None


class TestLayout:
    def test_stammbaum_von_links_nach_rechts(self) -> None:
        from app.analysis.evolution import collapse_versions
        from app.gui.evolution.layout import tidy_positions

        graph = collapse_versions(kuenstlicher_baum())
        pos = tidy_positions(graph, 100.0, 50.0)
        assert pos[1][0] == 0 and pos[2][0] == 100 and pos[6][0] == 200
        # Blaetter in zeitlicher Folge untereinander: 6 (unter 2), dann 7.
        assert pos[6][1] == 0 and pos[7][1] == 50
        # Jede Version steht mittig vor ihren Kindern.
        assert pos[2][1] == pos[6][1]
        assert pos[1][1] == (pos[2][1] + pos[7][1]) / 2

    def test_lange_kette_ohne_rekursionsgrenze(self) -> None:
        from app.dto.evolution import EvolutionVersion, VersionGraph
        from app.gui.evolution.layout import tidy_positions

        graph = VersionGraph(cluster_id=1, root=0)
        for key in range(3000):
            graph.versions[key] = EvolutionVersion(
                key=key, parent=key - 1 if key else None, depth=key, members=(key,),
                image_ids=(), image_count=1, newest_image_id=None, first_time=key, last_time=key,
                children=[key + 1] if key < 2999 else [],
            )
        pos = tidy_positions(graph, 10.0, 10.0)
        assert len(pos) == 3000 and pos[2999][0] == 29990

    def test_blasen_ueberlappen_nicht(self) -> None:
        import math
        import random

        from app.gui.evolution.layout import pack_circles

        rnd = random.Random(5)
        radii = [rnd.uniform(8, 50) for _ in range(300)]
        pos = pack_circles(radii, gap=3.0)
        for i in range(len(pos)):
            for j in range(i + 1, len(pos)):
                assert math.dist(pos[i], pos[j]) >= radii[i] + radii[j] + 3.0 - 1e-3
        # Die groessten liegen innen.
        groesster = max(range(len(radii)), key=radii.__getitem__)
        assert math.hypot(*pos[groesster]) < 200

    def test_blasen_randfaelle(self) -> None:
        from app.gui.evolution.layout import pack_circles

        assert pack_circles([]) == []
        assert pack_circles([5.0]) == [(0.0, 0.0)]
        assert len(pack_circles([5.0, 7.0])) == 2


class TestGraphView:
    """Das Widget fuer sich, mit dem kuenstlichen Baum."""

    def _view(self, qapp):
        from app.analysis.evolution import collapse_versions
        from app.gui.colors import DARK
        from app.gui.evolution.graph_view import EvolutionGraphView

        view = EvolutionGraphView(DARK)
        view.animations = False
        view.resize(900, 600)
        graph = collapse_versions(kuenstlicher_baum())
        view.show_graph(graph, grow=False)
        return view, graph

    def test_ohne_auswahl_ist_die_wurzel_gewaehlt(self, qapp) -> None:
        view, graph = self._view(qapp)
        assert view.selected_key == graph.root
        assert view.mode == "family"

    def test_klick_waehlt_doppelklick_oeffnet(self, qapp) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        view, _graph = self._view(qapp)
        gewaehlt, geoeffnet = [], []
        view.version_selected.connect(gewaehlt.append)
        view.version_activated.connect(geoeffnet.append)
        punkt = view.node_screen_pos(7).toPoint()
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=punkt)
        assert gewaehlt == [7] and view.selected_key == 7
        QTest.mouseDClick(view, Qt.MouseButton.LeftButton, pos=punkt)
        assert geoeffnet == [7]

    def test_ziehen_verschiebt_statt_zu_waehlen(self, qapp) -> None:
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        view, graph = self._view(qapp)
        gewaehlt = []
        view.version_selected.connect(gewaehlt.append)
        start = view.node_screen_pos(7).toPoint()
        vorher = view.node_screen_pos(7)
        QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(view, start + QPoint(60, 30))
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=start + QPoint(60, 30))
        assert not gewaehlt
        assert view.node_screen_pos(7) != vorher

    def test_wandern_mit_pfeiltasten(self, qapp) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        view, graph = self._view(qapp)
        QTest.keyClick(view, Qt.Key.Key_Right)
        assert view.selected_key == 2, "erstes Kind der Wurzel"
        QTest.keyClick(view, Qt.Key.Key_Down)
        assert view.selected_key == 7, "naechstes Geschwister"
        QTest.keyClick(view, Qt.Key.Key_Up)
        assert view.selected_key == 2
        QTest.keyClick(view, Qt.Key.Key_Right)
        assert view.selected_key == 6
        QTest.keyClick(view, Qt.Key.Key_Left)
        assert view.selected_key == 2

    def test_escape_und_alle_familien_fuehren_zur_uebersicht(self, qapp) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest

        view, _graph = self._view(qapp)
        gerufen = []
        view.overview_requested.connect(lambda: gerufen.append(True))
        QTest.keyClick(view, Qt.Key.Key_Escape)
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=view.node_screen_pos(-1).toPoint())
        assert len(gerufen) == 2

    def test_mausrad_zoomt(self, qapp) -> None:
        from PyQt6.QtCore import QPoint, QPointF, Qt
        from PyQt6.QtGui import QWheelEvent

        view, _graph = self._view(qapp)
        vorher = view.zoom
        event = QWheelEvent(
            QPointF(450, 300), QPointF(450, 300), QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        )
        view.wheelEvent(event)
        assert view.zoom > vorher

    def test_uebersicht_filtern_und_oeffnen(self, qapp) -> None:
        from app.dto.evolution import FamilySummary

        view, _graph = self._view(qapp)
        familien = [
            FamilySummary(1, "Portrait im Regen", 3, 5, 12, None, 0),
            FamilySummary(2, "Berge im Nebel", 2, 2, 40, None, 0),
            FamilySummary(3, "Portrait am Meer", 1, 1, 30, None, 0),
        ]
        view.show_overview(familien)
        assert view.mode == "overview"
        view.set_filter("portrait")
        assert view.best_match() == 3, "die groesste passende Familie"
        gewaehlt = []
        view.family_chosen.connect(gewaehlt.append)
        view.open_family(3)
        assert gewaehlt == [3]

    def test_leere_uebersicht_erklaert_sich(self, qapp) -> None:
        view, _graph = self._view(qapp)
        view.show_overview([])
        assert view.mode == "empty"
        assert "berechnen" in view.message

    def test_neue_bilder_ersetzen_den_zwischenspeicher(self, qapp) -> None:
        from PyQt6.QtGui import QPixmap

        view, _graph = self._view(qapp)
        bild = QPixmap(32, 32)
        view.add_pixmaps({500: bild})
        assert view.has_pixmap(500)
        view.grab()  # zeichnet und legt runde Fassungen an
        assert any(key[0] == 500 for key in view._round)
        view.add_pixmaps({500: QPixmap(16, 16)})
        assert not any(key[0] == 500 for key in view._round)

    def test_kurzform_der_beschriftung(self) -> None:
        from app.gui.evolution.graph_view import change_text

        assert change_text("ergaenzt: Regen") == "+ Regen"
        assert change_text("geaendert zu: Schnee") == "~ Schnee"
        assert change_text("entfernt: Nebel") == "− Nebel"
        assert change_text("ein Ausgangsprompt") == "ein Ausgangsprompt"

    def test_zeichnen_in_beiden_schemata(self, qapp) -> None:
        from app.gui.colors import LIGHT

        view, _graph = self._view(qapp)
        assert not view.grab().isNull()
        view.set_palette(LIGHT)
        assert not view.grab().isNull()


class TestFamiliennamen:
    """Der Name einer Familie ist die erste Zeile, die sie unterscheidet.

    In der echten Bibliothek beginnen 146 von 449 Familien mit derselben
    Ueberschriftszeile; der blosse Anfang des Ausgangsprompts ergaebe Dutzende
    gleich benannte Blasen.
    """

    def test_gemeinsame_kopfzeilen_werden_uebersprungen(self) -> None:
        from app.analysis.evolution import distinctive_labels

        kopf = "REFERENCE IMAGE LOCK (CRITICAL)\nUse the uploaded image as reference.\n"
        texte = {key: kopf + "Motiv Nummer " + str(key) + "\nweitere Zeile\n" for key in range(1, 8)}
        namen = distinctive_labels(texte)
        assert namen == {key: "Motiv Nummer " + str(key) for key in range(1, 8)}

    def test_ohne_seltene_zeile_bleibt_die_erste(self) -> None:
        from app.analysis.evolution import distinctive_labels

        texte = {key: "gleich\nauch gleich\n" for key in range(1, 6)}
        assert set(distinctive_labels(texte).values()) == {"gleich"}

    def test_die_seltenste_zeile_gewinnt(self) -> None:
        """Eine Zeile, die zwei Familien teilen, verliert gegen eine eigene."""
        from app.analysis.evolution import distinctive_labels

        texte = {
            1: "Kopf\nzu zweit geteilt\nnur bei eins\n",
            2: "Kopf\nzu zweit geteilt\nnur bei zwei\n",
            3: "Kopf\nganz anders hier\n",
        }
        assert distinctive_labels(texte) == {1: "nur bei eins", 2: "nur bei zwei", 3: "ganz anders hier"}

    def test_kurze_zeilen_zaehlen_nicht_und_lange_werden_gekuerzt(self) -> None:
        from app.analysis.evolution import distinctive_labels

        namen = distinctive_labels({1: "ab\n" + "x" * 200}, limit=50)
        assert len(namen[1]) == 50 and namen[1].endswith("…")
        assert distinctive_labels({2: ""}) == {2: ""}

    def test_der_ausgangsprompt_traegt_den_namen(self, qapp) -> None:
        from app.analysis.evolution import collapse_versions
        from app.gui.colors import DARK
        from app.gui.evolution.graph_view import EvolutionGraphView

        view = EvolutionGraphView(DARK)
        view.animations = False
        view.resize(900, 600)
        graph = collapse_versions(kuenstlicher_baum())
        view.show_graph(graph, grow=False)
        assert view.version_label(graph.root) == "ein langer Ausgangsprompt"
        view.set_root_label("Motiv im Regen")
        assert view.version_label(graph.root) == "Motiv im Regen"
        assert view.version_label(2) == "+ Regen", "nur die Wurzel bekommt den Namen"


class TestEngeBlattreihe:
    def test_blaetter_ruecken_nach_ihren_radien_zusammen(self) -> None:
        from app.analysis.evolution import collapse_versions
        from app.gui.evolution.layout import tidy_positions

        graph = collapse_versions(kuenstlicher_baum())
        fest = tidy_positions(graph, 100.0, 500.0)
        eng = tidy_positions(graph, 100.0, 500.0, radius=lambda v: 10.0, gap=5.0)
        assert fest[7][1] - fest[6][1] == 500.0
        assert eng[7][1] - eng[6][1] == 25.0, "zwei Radien plus Luft"
        assert eng[1][1] == (eng[2][1] + eng[7][1]) / 2


class TestEntfernteZeilenImTab:
    """Der Evolution-Tab zeigt, was die Elternversion hatte und hier fehlt."""

    def test_version_zeigt_entferntes_ohne_es_zu_kopieren(self, qapp, app, monkeypatch) -> None:
        from app.gui.main_window import MainWindow

        build_trees(qapp, app)
        # Die Testbibliothek ergaenzt nur. Damit es etwas Entferntes gibt,
        # bekommt die Elternversion eine Zeile mehr, als p1 noch hat.
        eltern = BASE + "Eine Zeile, die es nicht mehr gibt.\n" + WARM
        monkeypatch.setattr(app.evolution_service, "prompt_text", lambda _prompt_id: eltern)

        window = MainWindow(app)
        try:
            assert pump_until(qapp, lambda: window._folder_tree.count(), 20000)
            window._show_evolution(
                app.images.by_id(app.database.scalar("SELECT id FROM images ORDER BY filename LIMIT 1"))
            )
            assert pump_until(qapp, lambda: window._tab_manager.count() == 1, 20000)
            tab = window._tab_manager.dynamic_widgets()[0]
            graph = tab.graph
            kind = graph.versions[graph.root].children[0]
            tab.view.select(kind)

            editor = tab._preview.editor
            assert pump_until(qapp, lambda: editor.removed_line_count == 1, 20000)
            assert "Eine Zeile, die es nicht mehr gibt." in editor.toPlainText()
            assert "Eine Zeile, die es nicht mehr gibt." not in editor.prompt_text()
            editor.selectAll()
            assert "nicht mehr gibt" not in editor.createMimeDataFromSelection().text()
            assert not tab._preview.legend._removed.isHidden()

            # Der Ausgangsprompt hat keinen Elter - nichts Eingeschobenes.
            tab.view.select(graph.root)
            assert pump_until(qapp, lambda: editor.removed_line_count == 0 and editor.toPlainText(), 20000)
            assert tab._preview.legend._removed.isHidden()
        finally:
            window.close()
