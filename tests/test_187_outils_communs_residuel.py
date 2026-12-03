# -*- coding: utf-8 -*-
"""Les lignes que la suite ne traversait pas encore.

· `outils_communs` (88 %) : l'index par nom, le nom vide, la recherche via un
  index tenu à jour, la description COMPLÉTÉE mais jamais réécrite, l'outil
  absent ou sans id, et le groupe d'un seul outil que la fusion laisse en paix ;
· `charge_travail` : une analyse générique SANS ligne ne compte pas — et ne
  masque pas une plus ancienne qui, elle, pèse le rôle ; le « % » suit la
  langue de la session quand on ne la donne pas ;
· `apercu_competences` : une activité ou une sortie disparue est sautée, et le
  périmètre en bloc distingue « aucun acteur » de « acteur élevé » ;
· `ecriture`, `carto_access`, `time_view` : leurs gardes défensives.
"""
from types import SimpleNamespace

import pytest

from Code.extensions import db

MARQUE = "T187"


def _oublier(app, modeles_ids):
    with app.app_context():
        for modele, oid in modeles_ids:
            obj = db.session.get(modele, oid)
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  1 · OUTILS COMMUNS
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def outils(app, ids):
    """Deux outils dédiés, l'un sans description."""
    from Code.models.models import Tool
    with app.app_context():
        a = Tool(name="Écran Ω " + MARQUE, entity_id=ids["entity_id"])
        b = Tool(name="Tableur " + MARQUE, entity_id=ids["entity_id"],
                 description="Saisie d'origine")
        db.session.add_all([a, b])
        db.session.commit()
        faits = {"a": a.id, "b": b.id}
    yield faits
    from Code.models.models import Tool
    with app.app_context():
        for t in Tool.query.filter(Tool.name.like("%" + MARQUE + "%")).all():
            db.session.delete(t)
        db.session.commit()


class TestOutilsCommunsResiduel:

    def test_index_par_nom_cle_normalisee(self, app, outils):
        from Code.outils_communs import index_par_nom
        with app.app_context():
            index = index_par_nom()
            assert index["ecran ω " + MARQUE.lower()].id == outils["a"]
            assert index["tableur " + MARQUE.lower()].id == outils["b"]

    def test_index_par_nom_garde_le_plus_ANCIEN_a_cle_egale(self, app, outils, ids):
        from Code.models.models import Tool
        from Code.outils_communs import index_par_nom
        with app.app_context():
            jumeau = Tool(name="  tableur   " + MARQUE, entity_id=ids["entity_id"])
            db.session.add(jumeau)
            db.session.commit()
            assert index_par_nom()["tableur " + MARQUE.lower()].id == outils["b"]

    @pytest.mark.parametrize("nom", [None, "", "   "])
    def test_outil_par_nom_vide_rend_None_sans_creer(self, app, nom):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        with app.app_context():
            avant = Tool.query.count()
            assert outil_par_nom(nom) is None
            assert Tool.query.count() == avant

    def test_outil_par_nom_via_index_trouve_sans_requete_de_nom(self, app, outils):
        from Code.outils_communs import index_par_nom, outil_par_nom
        with app.app_context():
            index = index_par_nom()
            trouve = outil_par_nom("ECRAN  Ω " + MARQUE, index=index)
            assert trouve is not None and trouve.id == outils["a"]

    def test_outil_par_nom_via_index_tient_l_index_a_jour(self, app, ids, outils):
        from Code.outils_communs import index_par_nom, outil_par_nom
        with app.app_context():
            index = index_par_nom()
            neuf = outil_par_nom("Fraiseuse " + MARQUE, entity_id=ids["entity_id"],
                                 index=index)
            assert neuf.id is not None
            assert index["fraiseuse " + MARQUE.lower()] is neuf
            # Le second appel du même import reçoit la MÊME ligne.
            assert outil_par_nom("fraiseuse " + MARQUE, index=index) is neuf
            db.session.commit()

    def test_outil_par_nom_via_index_creer_False_rend_None(self, app, outils):
        from Code.outils_communs import index_par_nom, outil_par_nom
        with app.app_context():
            index = index_par_nom()
            assert outil_par_nom("Inconnu " + MARQUE, creer=False, index=index) is None
            assert "inconnu " + MARQUE.lower() not in index

    def test_description_COMPLETEE_si_absente(self, app, outils):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        with app.app_context():
            o = outil_par_nom("Écran Ω " + MARQUE, description="Afficheur")
            assert o.id == outils["a"]
            db.session.commit()
            assert db.session.get(Tool, outils["a"]).description == "Afficheur"

    def test_description_saisie_JAMAIS_reecrite(self, app, outils):
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        with app.app_context():
            outil_par_nom("Tableur " + MARQUE, description="Écrasement")
            db.session.commit()
            assert db.session.get(Tool, outils["b"]).description == "Saisie d'origine"

    def test_est_utilise_None_ou_sans_id_rend_False(self, app):
        from Code.models.models import Tool
        from Code.outils_communs import est_utilise
        with app.app_context():
            assert est_utilise(None) is False
            assert est_utilise(Tool(name="Volant " + MARQUE)) is False

    def test_est_utilise_outil_sans_tache_rend_False(self, app, outils):
        from Code.models.models import Tool
        from Code.outils_communs import est_utilise
        with app.app_context():
            assert est_utilise(db.session.get(Tool, outils["a"])) is False

    def test_fusion_laisse_en_paix_un_outil_SEUL_de_son_nom(self, app, outils):
        from Code.models.models import AppSetting, Tool
        from Code.outils_communs import CLE_FUSION, fusionner_doublons
        with app.app_context():
            deja = db.session.get(AppSetting, CLE_FUSION) is not None
            fusionner_doublons(force=True)
            assert db.session.get(Tool, outils["a"]) is not None
            assert db.session.get(Tool, outils["b"]) is not None
            assert db.session.get(AppSetting, CLE_FUSION) is not None
            if not deja:
                db.session.delete(db.session.get(AppSetting, CLE_FUSION))
                db.session.commit()

    def test_fusion_sans_force_deja_jouee_ne_touche_a_rien(self, app, outils, ids):
        from Code.models.models import AppSetting, Tool
        from Code.outils_communs import CLE_FUSION, fusionner_doublons
        with app.app_context():
            pose = db.session.get(AppSetting, CLE_FUSION) is None
            if pose:
                db.session.add(AppSetting(key=CLE_FUSION, value="1"))
                db.session.commit()
            jumeau = Tool(name="tableur " + MARQUE, entity_id=ids["entity_id"])
            db.session.add(jumeau)
            db.session.commit()
            jid = jumeau.id
            assert fusionner_doublons() == 0
            assert db.session.get(Tool, jid) is not None
            if pose:
                db.session.delete(db.session.get(AppSetting, CLE_FUSION))
                db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  2 · CHARGE DE TRAVAIL
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def generiques(app, ids):
    """Un rôle : une analyse générique ANCIENNE avec une ligne, puis une plus
    RÉCENTE sans aucune ligne."""
    from Code.models.models import Role, TimeRoleAnalysis, TimeRoleLine
    with app.app_context():
        role = Role(name="Rôle charge " + MARQUE, entity_id=ids["entity_id"])
        db.session.add(role)
        db.session.commit()
        pleine = TimeRoleAnalysis(role_id=role.id, name="Pleine " + MARQUE,
                                  generique=True)
        db.session.add(pleine)
        db.session.commit()
        db.session.add(TimeRoleLine(role_analysis_id=pleine.id,
                                    activity_id=ids["activity_id"],
                                    recurrence="journalier", frequency=1,
                                    duration_minutes=30))
        vide = TimeRoleAnalysis(role_id=role.id, name="Vide " + MARQUE,
                                generique=True)
        db.session.add(vide)
        db.session.commit()
        faits = {"role": role.id, "pleine": pleine.id, "vide": vide.id}
    yield faits
    _oublier(app, [(TimeRoleAnalysis, faits["vide"]),
                   (TimeRoleAnalysis, faits["pleine"]), (Role, faits["role"])])


class TestChargeTravailResiduel:

    def test_poids_des_roles_ignore_l_analyse_VIDE_plus_recente(self, app, generiques):
        from Code.charge_travail import poids_des_roles
        with app.test_request_context():
            poids = poids_des_roles()
        assert poids[generiques["role"]]["analyse_id"] == generiques["pleine"]
        assert poids[generiques["role"]]["n_activites"] == 1

    def test_generiques_ignore_l_analyse_VIDE_plus_recente(self, app, generiques):
        from Code.charge_travail import _generiques
        from Code.routes.time_view import get_calendar_params
        with app.test_request_context():
            out = _generiques({}, get_calendar_params())
        assert out[generiques["role"]]["analyse_id"] == generiques["pleine"]
        assert out[generiques["role"]]["nom"] == "Pleine " + MARQUE
        assert out[generiques["role"]]["annuel_min"] > 0

    def test_role_dont_la_seule_generique_est_vide_est_absent(self, app, generiques):
        from Code.charge_travail import poids_des_roles
        from Code.models.models import TimeRoleAnalysis
        with app.app_context():
            pleine = db.session.get(TimeRoleAnalysis, generiques["pleine"])
            pleine.generique = False
            db.session.commit()
        with app.test_request_context():
            assert generiques["role"] not in poids_des_roles()

    def test_pourcent_lit_la_langue_de_la_session_EN(self, app):
        from flask import session
        from Code.charge_travail import pourcent
        with app.test_request_context():
            session["lang"] = "en"
            assert pourcent(0.2) == "20%"

    def test_pourcent_lit_la_langue_de_la_session_FR(self, app):
        from flask import session
        from Code.charge_travail import pourcent
        with app.test_request_context():
            session["lang"] = "fr"
            assert pourcent(0.2) == "20 %"

    def test_pourcent_langue_explicite_l_emporte_sur_la_session(self, app):
        from flask import session
        from Code.charge_travail import pourcent
        with app.test_request_context():
            session["lang"] = "en"
            assert pourcent(0.2, lang="fr") == "20 %"


# ═══════════════════════════════════════════════════════════════════════════
#  3 · APERÇU DES COMPÉTENCES
# ═══════════════════════════════════════════════════════════════════════════

class TestApercuCompetencesResiduel:

    def _ligne(self, act_ids, sorties):
        from Code.apercu_competences import _activites_du
        act = SimpleNamespace(id=1, name="Act " + MARQUE)
        return _activites_du(
            user_id=1, act_ids=act_ids, roles=[7], requis={(1, 7): 2},
            actes={1: act}, sorties_par_act={1: sorties}, datas={},
            refs={}, paliers={})

    def test_activite_DISPARUE_est_sautee(self, app):
        with app.test_request_context():
            lignes = self._ligne([999999, 1], set())
        assert [l["activity_id"] for l in lignes] == [1]

    def test_sortie_DISPARUE_est_sautee(self, app):
        with app.test_request_context():
            lignes = self._ligne([1], {424242})
        assert lignes[0]["n_results"] == 0
        assert lignes[0]["demonstrated_level"] is None
        assert lignes[0]["required_level"] == 2

    def test_suivis_sans_acteur_rend_des_listes_VIDES(self, app):
        from Code.apercu_competences import _suivis_en_bloc
        with app.app_context():
            assert _suivis_en_bloc(None, [3, 4]) == {3: [], 4: []}

    def test_suivis_acteur_eleve_rend_None_aucune_restriction(self, app, ids):
        from Code.apercu_competences import _suivis_en_bloc
        from Code.models.models import User
        with app.app_context():
            admin = db.session.get(User, ids["user_id"])
            assert _suivis_en_bloc(admin, [ids["user_id"], 5]) == {
                ids["user_id"]: None, 5: None}


# ═══════════════════════════════════════════════════════════════════════════
#  4 · GARDES DÉFENSIVES
# ═══════════════════════════════════════════════════════════════════════════

class TestGardesDefensives:

    def test_socle_en_examen_rend_False_si_l_entite_active_leve(self, app, monkeypatch):
        from Code import ecriture
        from Code.models.models import Entity

        def _boom(*a, **k):
            raise RuntimeError("hors contexte")
        monkeypatch.setattr(Entity, "get_active", classmethod(lambda cls, *a, **k: _boom()))
        with app.test_request_context():
            assert ecriture._socle_en_examen() is False

    def test_can_fill_en_saisie_mais_illisible_refuse(self, app, monkeypatch):
        from Code import carto_access, socle_activites
        appels = []
        monkeypatch.setattr(carto_access, "can_edit", lambda e, u=None: False)
        monkeypatch.setattr(socle_activites, "en_saisie", lambda e: True)
        monkeypatch.setattr(carto_access, "can_read",
                            lambda e, u=None: appels.append(e) or False)
        monkeypatch.setattr(carto_access, "can_propose_carto",
                            lambda u: pytest.fail("ne doit pas être consulté"))
        ent = SimpleNamespace(id=1)
        assert carto_access.can_fill(ent, user=SimpleNamespace(id=1)) is False
        assert appels == [ent]

    def test_role_activities_generique_sans_carto_ouverte_rend_liste_vide(
            self, app, ids, monkeypatch):
        from Code.models.models import Entity, User
        with app.app_context():
            mail = db.session.get(User, ids["user_id"]).email
        c = app.test_client()
        with c.session_transaction() as s:
            s["user_id"] = ids["user_id"]
            s["user_email"] = mail
            s["active_entity_id"] = ids["entity_id"]
        monkeypatch.setattr(Entity, "accessible",
                            classmethod(lambda cls, *a, **k: []))
        r = c.get("/temps/api/role_activities/1?generique=1")
        assert r.status_code == 200
        assert r.get_json() == {"ok": True, "activities": []}
