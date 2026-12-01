# -*- coding: utf-8 -*-
"""Panel de tests — les quatre dernières branches non exercées de test_panel.py.

- flux SSE ouvert AVANT que le thread d'exécution n'ait inscrit le run ;
- un run terminé sans aucun résultat ne doit pas tracer de point (division par 0) ;
- la synchronisation automatique des pages visuelles ne doit jamais faire
  tomber l'écran si elle échoue.

Données dédiées et nettoyées (base partagée, scope=session) ; `time.sleep` est
neutralisé pour ne jamais bloquer la suite.
"""
import time
from datetime import datetime

import pytest

import Code.routes.test_panel as _tp
from Code.extensions import db
from Code.models.test_models import TestRun

pytestmark = pytest.mark.test_panel


class TestFluxAvantInscription:

    def test_flux_attend_puis_relaie_le_run_inscrit_en_retard(self, auth_client, monkeypatch):
        rid = 918273645
        appels = []

        def faux_sleep(_):
            appels.append(1)
            with _tp._runs_lock:
                _tp._runs.setdefault(rid, {"lines": ["tardif\n"], "done": True})

        monkeypatch.setattr(time, "sleep", faux_sleep)
        with _tp._runs_lock:
            _tp._runs.pop(rid, None)
        try:
            corps = auth_client.get(f"/testpanel/stream/{rid}").get_data(as_text=True)
        finally:
            with _tp._runs_lock:
                _tp._runs.pop(rid, None)
        assert len(appels) == 1
        assert corps.index("tardif") < corps.index("[DONE]")

    def test_flux_relaie_les_lignes_arrivees_pendant_l_attente(self, auth_client, monkeypatch):
        rid = 918273646

        def faux_sleep(_):
            with _tp._runs_lock:
                _tp._runs[rid]["lines"].append("deuxieme\n")
                _tp._runs[rid]["done"] = True

        monkeypatch.setattr(time, "sleep", faux_sleep)
        with _tp._runs_lock:
            _tp._runs[rid] = {"lines": ["premiere\n"], "done": False}
        try:
            corps = auth_client.get(f"/testpanel/stream/{rid}").get_data(as_text=True)
        finally:
            with _tp._runs_lock:
                _tp._runs.pop(rid, None)
        assert corps.index("premiere") < corps.index("deuxieme") < corps.index("[DONE]")
        assert corps.count("[DONE]") == 1


@pytest.fixture
def run_vide(app):
    with app.app_context():
        run = TestRun(scope="z181_vide", status="done",
                      started_at=datetime.utcnow(), finished_at=datetime.utcnow())
        db.session.add(run)
        db.session.commit()
        rid = run.id
    yield rid
    with app.app_context():
        TestRun.query.filter_by(id=rid).delete()
        db.session.commit()


class TestStatsRunSansResultat:

    def test_run_termine_sans_resultat_absent_du_graphique(self, auth_client, run_vide):
        r = auth_client.get("/testpanel/global/stats?period=hour")
        assert r.status_code == 200
        assert all(p["run_id"] != run_vide for p in r.get_json()["chart_points"])


class TestSynchroAutomatiqueDefensive:

    def test_echec_de_synchro_n_empeche_pas_l_affichage(self, auth_client, monkeypatch):
        def boum():
            raise RuntimeError("fichiers de tests illisibles")

        monkeypatch.setattr(_tp, "sync_tests_to_db", boum)
        r = auth_client.get("/testpanel/")
        assert r.status_code == 200

    def test_echec_de_synchro_des_patchs_n_empeche_pas_l_affichage(self, auth_client, monkeypatch):
        appels = []

        def boum():
            appels.append(1)
            raise RuntimeError("patches.json corrompu")

        monkeypatch.setattr(_tp, "sync_patches_to_db", boum)
        r = auth_client.get("/testpanel/patches")
        assert r.status_code == 200
        assert appels == [1]


class TestPatchChampsJsonCorrompus:
    """`TestPatch.node_id_list` / `files_list` : un JSON illisible en base
    (saisie manuelle, ancienne version) rend une liste vide au lieu de faire
    tomber le panel."""

    def test_node_ids_illisibles_liste_vide(self):
        from Code.models.test_models import TestPatch
        assert TestPatch(node_ids="{pas du json").node_id_list == []

    def test_fichiers_illisibles_liste_vide(self):
        from Code.models.test_models import TestPatch
        assert TestPatch(files_changed="[non fermé").files_list == []

    def test_json_valide_relu(self):
        from Code.models.test_models import TestPatch
        p = TestPatch(node_ids='["a::b"]', files_changed='["Code/x.py"]')
        assert (p.node_id_list, p.files_list) == (["a::b"], ["Code/x.py"])

    def test_champs_absents_liste_vide(self):
        from Code.models.test_models import TestPatch
        p = TestPatch()
        assert (p.node_id_list, p.files_list) == ([], [])
