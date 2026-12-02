# -*- coding: utf-8 -*-
"""Outils communs — les branches que `test_185` ne parcourt pas.

`Code/outils_communs.py` est la seule porte d'entrée du catalogue d'outils :
recherche par nom (avec ou sans index), complétion de description, garde
`est_utilise`, reprise `fusionner_doublons` (marqueur, base illisible). Le
script `tools/db/etat_outils.py` dit ce que la reprise VA réunir ; il est
testé ici sur un curseur simulé, sans PostgreSQL.

Chaque cas pose ses propres lignes (marque T186) et les retire.
"""
import importlib.util
import os
import sys
from unittest import mock

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARQUE = "T186"


def _oublier(app, modeles_ids):
    with app.app_context():
        for modele, oid in modeles_ids:
            obj = db.session.get(modele, oid)
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()


@pytest.fixture
def outil_jetable(app):
    """Fabrique d'outils supprimés en fin de test."""
    from Code.models.models import Tool
    crees = []

    def fabriquer(nom, description=None):
        with app.app_context():
            o = Tool(name=nom, description=description)
            db.session.add(o)
            db.session.commit()
            crees.append(o.id)
            return o.id

    yield fabriquer
    _oublier(app, [(Tool, i) for i in crees])


def _supprimer_par_nom(app, nom):
    from Code.models.models import Tool
    with app.app_context():
        for o in Tool.query.filter(Tool.name == nom).all():
            db.session.delete(o)
        db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  1 · outil_par_nom — les chemins rares
# ═══════════════════════════════════════════════════════════════════════════

class TestOutilParNom:

    def test_normalise_None_rend_une_chaine_vide(self):
        from Code.outils_communs import normalise
        assert normalise(None) == ""

    def test_un_nom_vide_ou_blanc_ne_cree_rien(self, app):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        with app.app_context():
            avant = Tool.query.count()
            assert outil_par_nom("") is None
            assert outil_par_nom("   ") is None
            assert outil_par_nom(None) is None
            assert Tool.query.count() == avant

    def test_creer_False_ne_cree_pas_un_nom_inconnu(self, app):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        nom = "Inconnu Absolu " + MARQUE
        with app.app_context():
            assert outil_par_nom(nom, creer=False) is None
            assert Tool.query.filter_by(name=nom).count() == 0

    def test_le_repli_normalise_retrouve_un_nom_ACCENTUE(self, app, outil_jetable):
        """`lower()` ne retire pas les accents : le repli normalisé, si."""
        from Code.outils_communs import outil_par_nom
        oid = outil_jetable("Sàp Écran " + MARQUE)
        with app.app_context():
            trouve = outil_par_nom("sap  ecran " + MARQUE.lower(), creer=False)
            assert trouve is not None and trouve.id == oid

    def test_une_description_MANQUANTE_est_completee(self, app, outil_jetable):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        oid = outil_jetable("Sans Desc " + MARQUE)
        with app.app_context():
            outil = outil_par_nom("Sans Desc " + MARQUE, description="Le tableur")
            assert outil.id == oid
            db.session.commit()
            assert db.session.get(Tool, oid).description == "Le tableur"

    def test_une_description_SAISIE_n_est_jamais_reecrite(self, app, outil_jetable):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        oid = outil_jetable("Avec Desc " + MARQUE, description="Originale")
        with app.app_context():
            outil_par_nom("Avec Desc " + MARQUE, description="Ecrasante")
            db.session.commit()
            assert db.session.get(Tool, oid).description == "Originale"

    def test_avec_index_un_nom_connu_ne_requete_pas(self, app, outil_jetable):
        from Code.outils_communs import index_par_nom, outil_par_nom
        oid = outil_jetable("Indexe " + MARQUE)
        with app.app_context():
            index = index_par_nom()
            with mock.patch("Code.outils_communs.Tool") as tool_mock:
                outil = outil_par_nom("INDEXE " + MARQUE, index=index)
                tool_mock.query.filter.assert_not_called()
            assert outil.id == oid

    def test_avec_index_un_nom_nouveau_est_cree_et_INDEXE(self, app):
        from Code.outils_communs import normalise, outil_par_nom
        nom = "Neuf Indexe " + MARQUE
        try:
            with app.app_context():
                index = {}
                outil = outil_par_nom(nom, index=index, description="d")
                assert outil.id is not None
                assert index[normalise(nom)] is outil
                # le second appel retrouve la MÊME ligne via l'index
                assert outil_par_nom(nom.upper(), index=index) is outil
                db.session.commit()
        finally:
            _supprimer_par_nom(app, nom)

    def test_un_nom_trop_long_est_tronque_a_255(self, app):
        from Code.outils_communs import outil_par_nom
        nom = MARQUE + "x" * 300
        try:
            with app.app_context():
                outil = outil_par_nom(nom)
                assert len(outil.name) == 255
                db.session.commit()
        finally:
            _supprimer_par_nom(app, nom[:255])


# ═══════════════════════════════════════════════════════════════════════════
#  2 · index_par_nom / est_utilise
# ═══════════════════════════════════════════════════════════════════════════

class TestIndexEtUsage:

    def test_index_garde_le_PLUS_ANCIEN_de_deux_homonymes(self, app, outil_jetable):
        from Code.outils_communs import index_par_nom, normalise
        premier = outil_jetable("Homonyme " + MARQUE)
        outil_jetable("homonyme  " + MARQUE)
        with app.app_context():
            index = index_par_nom()
            assert index[normalise("Homonyme " + MARQUE)].id == premier

    def test_est_utilise_None_est_faux(self, app):
        from Code.outils_communs import est_utilise
        with app.app_context():
            assert est_utilise(None) is False

    def test_est_utilise_outil_non_enregistre_est_faux(self, app):
        from Code.models.models import Tool
        from Code.outils_communs import est_utilise
        with app.app_context():
            assert est_utilise(Tool(name="Volatil " + MARQUE)) is False

    def test_est_utilise_outil_sans_tache_est_faux(self, app, outil_jetable):
        from Code.models.models import Tool
        from Code.outils_communs import est_utilise
        oid = outil_jetable("Orphelin " + MARQUE)
        with app.app_context():
            assert est_utilise(db.session.get(Tool, oid)) is False


# ═══════════════════════════════════════════════════════════════════════════
#  3 · fusionner_doublons — marqueur et base illisible
# ═══════════════════════════════════════════════════════════════════════════

class TestFusionGardes:

    def test_le_marqueur_pose_bloque_la_reprise(self, app, outil_jetable):
        from Code.models.models import AppSetting, Tool
        from Code.outils_communs import CLE_FUSION, fusionner_doublons
        a = outil_jetable("Bloque " + MARQUE)
        b = outil_jetable("bloque " + MARQUE)
        with app.app_context():
            pose = db.session.get(AppSetting, CLE_FUSION) is None
            if pose:
                db.session.add(AppSetting(key=CLE_FUSION, value="1"))
                db.session.commit()
            try:
                assert fusionner_doublons() == 0
                assert db.session.get(Tool, a) is not None
                assert db.session.get(Tool, b) is not None
            finally:
                if pose:
                    db.session.delete(db.session.get(AppSetting, CLE_FUSION))
                    db.session.commit()

    def test_une_base_illisible_rend_zero_sans_lever(self, app):
        from Code.outils_communs import fusionner_doublons
        with app.app_context():
            with mock.patch.object(db.session, "get",
                                   side_effect=RuntimeError("base KO")), \
                 mock.patch.object(db.session, "rollback") as rb:
                assert fusionner_doublons() == 0
                rb.assert_called_once()

    def test_un_nom_UNIQUE_n_est_pas_touche(self, app, outil_jetable):
        from Code.models.models import Tool
        from Code.outils_communs import fusionner_doublons
        oid = outil_jetable("Unique Seul " + MARQUE, description="garde")
        with app.app_context():
            fusionner_doublons(force=True)
            o = db.session.get(Tool, oid)
            assert o is not None and o.description == "garde"


# ═══════════════════════════════════════════════════════════════════════════
#  4 · /tools/add — un journal qui échoue ne casse pas l'association
# ═══════════════════════════════════════════════════════════════════════════

class TestAjoutJournalEnPanne:

    def test_l_outil_est_lie_meme_si_le_journal_echoue(self, app, auth_client, ids):
        from Code.models.models import Task, Tool
        nom = "Journal KO " + MARQUE
        with app.app_context():
            t = Task(name="Tache JKO " + MARQUE, activity_id=ids["activity_id"])
            db.session.add(t)
            db.session.commit()
            tid = t.id
        try:
            with mock.patch("Code.routes.tools.RecentEvent",
                            side_effect=RuntimeError("journal KO")):
                r = auth_client.post("/tools/add",
                                     json={"task_id": tid, "new_tools": [nom]})
            assert r.status_code == 200
            assert [x["name"] for x in r.get_json()["added_tools"]] == [nom]
            with app.app_context():
                assert [o.name for o in db.session.get(Task, tid).tools] == [nom]
        finally:
            with app.app_context():
                t = db.session.get(Task, tid)
                if t is not None:
                    t.tools = []
                    db.session.delete(t)
                db.session.commit()
            _supprimer_par_nom(app, nom)


# ═══════════════════════════════════════════════════════════════════════════
#  5 · tools/db/etat_outils.py — sur un curseur simulé
# ═══════════════════════════════════════════════════════════════════════════

def _charger_etat_outils():
    chemin = os.path.join(RACINE, "tools", "db", "etat_outils.py")
    if not os.path.exists(chemin):
        pytest.skip("tools/db/etat_outils.py absent (arbre d'image)")
    spec = importlib.util.spec_from_file_location("etat_outils_t186", chemin)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Curseur:
    """Rend `regclass` puis `lignes` puis `current_database`, selon la requête."""

    def __init__(self, lignes, table=True):
        self.lignes = lignes
        self.table = table
        self._dernier = None

    def execute(self, sql, params=None):
        self._dernier = sql

    def fetchone(self):
        if "to_regclass" in self._dernier:
            return ("tools" if self.table else None,)
        return ("base_t186",)

    def fetchall(self):
        return list(self.lignes)


class TestEtatOutils:

    @pytest.fixture
    def mod(self):
        return _charger_etat_outils()

    def test_court_vide_rend_un_tiret(self, mod):
        assert mod._court(None) == "—"
        assert mod._court("   ") == "—"

    def test_court_tronque_avec_points_de_suspension(self, mod):
        assert mod._court("abcdefghij", n=5) == "abcd…"
        assert mod._court("a  b", n=5) == "a b"

    def test_sans_table_tools_le_dit(self, mod, capsys):
        mod._outils(_Curseur([], table=False), "")
        assert "n'existe pas" in capsys.readouterr().out

    def test_aucun_doublon(self, mod, capsys):
        lignes = [(1, "SAP", 1, "C1", "", 2), (2, "Excel", None, None, None, 0)]
        mod._outils(_Curseur(lignes), "")
        out = capsys.readouterr().out
        assert "2 ligne(s) pour 2 nom(s)" in out
        assert "1 sans carto" in out
        assert "aucun" in out

    def test_doublons_garde_le_plus_employe(self, mod, capsys):
        lignes = [(1, "SAP", 1, "C1", "Progiciel", 1),
                  (2, "sap", 2, "C2", "progiciel", 3)]
        mod._outils(_Curseur(lignes), "")
        out = capsys.readouterr().out
        assert "1 nom(s) à réunir, dont 0 où" in out
        garde = [l.split()[1] for l in out.splitlines() if l.strip().startswith("GARDÉ")]
        assert garde == ["#2"]
        assert "DIFFÉRENTES" not in out

    def test_descriptions_differentes_sont_signalees(self, mod, capsys):
        lignes = [(1, "Gabarit", 1, "C1", "Moule plastique", 2),
                  (2, "gabarit", 2, None, "Modele Word", 2)]
        mod._outils(_Curseur(lignes), "")
        out = capsys.readouterr().out
        assert "descriptions DIFFÉRENTES" in out
        assert "dont 1 où les descriptions diffèrent" in out
        assert "(sans carto)" in out
        # à égalité d'usages, le plus petit identifiant est gardé
        assert [l.split()[1] for l in out.splitlines()
                if l.strip().startswith("GARDÉ")] == ["#1"]

    def test_le_filtre_normalise(self, mod, capsys):
        lignes = [(1, "Écran SAP", 1, "C1", "", 0), (2, "Excel", 1, "C1", "", 0)]
        mod._outils(_Curseur(lignes), "ecran")
        assert "1 ligne(s) pour 1 nom(s)" in capsys.readouterr().out

    def test_main_sans_url_echoue(self, mod, monkeypatch):
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setattr(sys, "argv", ["etat_outils.py"])
        with pytest.raises(SystemExit) as e:
            mod.main()
        assert e.value.code == 2

    def test_main_ouvre_en_LECTURE_SEULE_et_ne_valide_rien(self, mod, monkeypatch, capsys):
        cur = _Curseur([])
        con = mock.MagicMock()
        con.cursor.return_value = cur
        monkeypatch.setattr(sys, "argv",
                            ["etat_outils.py", "--url", "'postgresql://x'"])
        with mock.patch.object(mod.psycopg2, "connect", return_value=con) as cx:
            mod.main()
        assert cx.call_args[0][0] == "postgresql://x"
        con.set_session.assert_called_once_with(readonly=True)
        con.rollback.assert_called_once()
        con.commit.assert_not_called()
        con.close.assert_called_once()
        assert "Base : base_t186" in capsys.readouterr().out
