# tests/test_178_branches_residuelles.py
"""
Branches résiduelles repérées par coverage.py (suite à 99 %) :

- qualify_outputs : libellés en DOUBLE sur deux flèches, alerte « plus de trois
  résultats » de l'IA, norme refusée (anonyme) ou invalide, sortie disparue
  entre la liste des sorties et l'écriture.
- activities_view : panneau du socle illisible, `ensure_table` qui tombe,
  lecture des affectations tâche↔lien qui tombe — la page reste servie.
- bienvenue : socle SOUMIS compté dans les attentes, rollback qui échoue
  lui-même, modèle de proposition illisible.
- gestion_rh : 401/403 des routes d'attache et de suivi.
- carto_sharing : proposition d'un autre auteur invisible, carto illisible,
  flèche sans extrémités connues ignorée dans la vignette.

Données jetables, nettoyées après chaque test : la base et la session sont
partagées (scope=session).
"""
import json

import pytest

from Code.extensions import db
from Code.models.models import (
    Activities, CartoChangeRequest, Data, Entity, Link, User,
)


# ─────────────────────────────────────────────────────────────────────────────
# Décors
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def carto_q(app):
    """Une activité A avec quatre flèches sortantes : deux portent le MÊME
    libellé (à la casse près), deux autres sont distinctes."""
    with app.app_context():
        ent = Entity(name="Entité 178 qualif")
        db.session.add(ent); db.session.flush()
        a = Activities(entity_id=ent.id, name="Source 178", shape_id="q178_a")
        b = Activities(entity_id=ent.id, name="Cible 178", shape_id="q178_b")
        db.session.add_all([a, b]); db.session.flush()
        for lib in ("Rapport 178", "rapport 178 ", "Plan 178", "Devis 178", "Bilan 178"):
            db.session.add(Link(entity_id=ent.id, source_activity_id=a.id,
                                target_activity_id=b.id, type="flux", description=lib))
        db.session.commit()
        m = {"ent": ent.id, "a": a.id, "b": b.id}
    yield m
    with app.app_context():
        Data.query.filter(Data.producer_activity_id.in_([m["a"], m["b"]])).delete(
            synchronize_session=False)
        Link.query.filter(Link.source_activity_id.in_([m["a"], m["b"]])).delete(
            synchronize_session=False)
        Activities.query.filter(Activities.id.in_([m["a"], m["b"]])).delete(
            synchronize_session=False)
        Entity.query.filter_by(id=m["ent"]).delete()
        db.session.commit()


def _session(client, ent, user_id=None, email=None):
    with client.session_transaction() as s:
        s.clear()
        s["active_entity_id"] = ent
        s["lang"] = "fr"
        if user_id:
            s["user_id"] = user_id
            s["user_email"] = email


def _admin_id(app):
    with app.app_context():
        return User.query.filter_by(email="test@devoptiq.com").first().id


class _Msg:
    def __init__(self, c): self.content = c


class _Choice:
    def __init__(self, c): self.message = _Msg(c)


class _Resp:
    def __init__(self, c): self.choices = [_Choice(c)]


class _FauxClient:
    def __init__(self, contenu):
        outer = self

        class _Comp:
            def create(self_inner, **kw):
                return _Resp(contenu)

        class _Chat:
            completions = _Comp()

        outer.chat = _Chat()


# ─────────────────────────────────────────────────────────────────────────────
# qualify_outputs
# ─────────────────────────────────────────────────────────────────────────────

class TestQualifyOutputsResiduel:
    def test_deux_fleches_au_meme_libelle_ne_font_qu_une_sortie(self, app, carto_q):
        from Code.routes.qualify_outputs import _current_output_specs
        with app.app_context():
            a = db.session.get(Activities, carto_q["a"])
            noms = [n for n, _ in _current_output_specs(a)]
        assert noms == ["Rapport 178", "Plan 178", "Devis 178", "Bilan 178"]

    def test_calcul_en_bloc_deduplique_aussi_les_libelles(self, app, client, carto_q):
        from Code.routes.qualify_outputs import output_ids_en_bloc
        _session(client, carto_q["ent"])
        sorties = client.get(f"/qualify/outputs/{carto_q['a']}").get_json()["outputs"]
        assert len(sorties) == 4
        with app.app_context():
            bloc = output_ids_en_bloc([carto_q["a"]])
        assert bloc[carto_q["a"]] == {o["data_id"] for o in sorties}

    def test_analyse_ia_plus_de_trois_resultats_avertit(self, client, carto_q, monkeypatch):
        _session(client, carto_q["ent"])
        sorties = client.get(f"/qualify/outputs/{carto_q['a']}").get_json()["outputs"]
        contenu = json.dumps({"outputs": [
            {"data_id": o["data_id"], "suggested_nature": "RESULT"} for o in sorties]})
        monkeypatch.setattr("Code.routes.qualify_outputs.openai_client_or_none",
                            lambda: (_FauxClient(contenu), None))
        corps = client.post(f"/qualify/analyze/{carto_q['a']}").get_json()
        assert corps["source"] == "AI"
        assert sum(1 for p in corps["outputs"] if p["suggested_nature"] == "RESULT") == 4
        assert corps["warning"].startswith("Plus de trois résultats")

    def test_norme_envoyee_par_un_anonyme_est_refusee(self, app, client, carto_q):
        _session(client, carto_q["ent"])
        sortie = client.get(f"/qualify/outputs/{carto_q['a']}").get_json()["outputs"][0]
        r = client.post(f"/qualify/save/{carto_q['a']}", json={"outputs": [
            {"data_id": sortie["data_id"], "nature": "RESULT", "source": "MANUAL",
             "norme_valeur": 5, "norme_unite": "j", "norme_sens": "moins"}]})
        corps = r.get_json()
        assert r.status_code == 200 and corps["saved"] == 1
        assert {"data_id": sortie["data_id"], "name": sortie["name"],
                "code": "norme_forbidden"} in corps["warnings"]
        with app.app_context():
            assert db.session.get(Data, sortie["data_id"]).norme_valeur is None

    def test_norme_non_numerique_renvoie_invalid_value(self, app, client, carto_q):
        _session(client, carto_q["ent"], _admin_id(app), "test@devoptiq.com")
        sortie = client.get(f"/qualify/outputs/{carto_q['a']}").get_json()["outputs"][0]
        r = client.post(f"/qualify/save/{carto_q['a']}", json={"outputs": [
            {"data_id": sortie["data_id"], "nature": "RESULT", "source": "MANUAL",
             "norme_valeur": "beaucoup", "norme_unite": "j", "norme_sens": "moins"}]})
        codes = [w.get("code") for w in r.get_json()["warnings"]]
        assert "invalid_value" in codes
        with app.app_context():
            assert db.session.get(Data, sortie["data_id"]).norme_valeur is None

    def test_norme_au_sens_inconnu_renvoie_invalid_direction(self, app, client, carto_q):
        _session(client, carto_q["ent"], _admin_id(app), "test@devoptiq.com")
        sortie = client.get(f"/qualify/outputs/{carto_q['a']}").get_json()["outputs"][0]
        r = client.post(f"/qualify/save/{carto_q['a']}", json={"outputs": [
            {"data_id": sortie["data_id"], "nature": "RESULT", "source": "MANUAL",
             "norme_valeur": 3, "norme_sens": "de travers"}]})
        assert "invalid_direction" in [w.get("code") for w in r.get_json()["warnings"]]

    def test_sortie_disparue_entre_liste_et_ecriture_est_ignoree(self, client, carto_q,
                                                                monkeypatch):
        import Code.routes.qualify_outputs as qo

        class _Fantome:
            id = 987654321

        monkeypatch.setattr(qo, "get_activity_outputs", lambda aid: [_Fantome()])
        monkeypatch.setattr(qo, "_serialize_output", lambda d: {"data_id": d.id})
        _session(client, carto_q["ent"])
        r = client.post(f"/qualify/save/{carto_q['a']}", json={"outputs": [
            {"data_id": _Fantome.id, "nature": "RESULT"}]})
        assert r.status_code == 200
        assert r.get_json()["saved"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# activities_view
# ─────────────────────────────────────────────────────────────────────────────

class TestActivitiesViewResiduel:
    def test_socle_illisible_renvoie_none_sans_lever(self, app, monkeypatch, capsys):
        import Code.socle_activites as sa
        from Code.routes.activities_view import _socle

        def boum(*a, **k):
            raise RuntimeError("socle cassé")

        monkeypatch.setattr(sa, "etat", boum)
        with app.test_request_context("/activities/view"):
            assert _socle() is None
        assert "[SOCLE] état illisible : socle cassé" in capsys.readouterr().out

    def test_page_servie_quand_ensure_table_tombe(self, auth_client, ids, monkeypatch):
        import Code.routes.task_link_assignments as tla

        appels = []

        def boum():
            appels.append(1)
            raise RuntimeError("table verrouillée")

        monkeypatch.setattr(tla, "ensure_table", boum)
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = ids["entity_id"]
        r = auth_client.get("/activities/view")
        assert appels == [1]
        assert r.status_code == 200

    def test_affectations_illisibles_rollback_et_donnees_servies(self, app, ids,
                                                                 monkeypatch):
        import sqlalchemy
        import Code.routes.activities_view as av

        monkeypatch.setattr(av, "text",
                            lambda _sql: sqlalchemy.text("SELECT * FROM table_absente_178"))
        with app.test_request_context("/activities/view"):
            a = db.session.get(Activities, ids["activity_id"])
            donnees = av._build_activity_data([a])
            # la session a été rendue utilisable par le rollback
            assert db.session.get(Activities, ids["activity_id"]) is not None
        assert len(donnees) == 1


# ─────────────────────────────────────────────────────────────────────────────
# bienvenue
# ─────────────────────────────────────────────────────────────────────────────

class TestBienvenueResiduel:
    def test_socle_soumis_compte_dans_les_attentes_d_un_valideur(self, app):
        from Code import bienvenue
        with app.app_context():
            ent = Entity(name="Entité 178 socle", is_shared=True, socle_etat="soumis")
            db.session.add(ent); db.session.commit()
            eid = ent.id
            try:
                admin = User.query.filter_by(email="test@devoptiq.com").first()
                with app.test_request_context("/"):
                    liste = bienvenue.attentes(admin, "fr")
                socle = [x for x in liste if x["cle"] == "socle"]
                assert len(socle) == 1
                assert socle[0]["n"] >= 1
                assert socle[0]["href"] == "/activities/view"
            finally:
                Entity.query.filter_by(id=eid).delete()
                db.session.commit()

    def test_modele_de_proposition_illisible_est_ignore(self, monkeypatch):
        from Code import bienvenue

        def getattr_casse(*a, **k):
            raise RuntimeError("module illisible")

        monkeypatch.setattr(bienvenue, "getattr", getattr_casse, raising=False)
        assert bienvenue._modeles_propositions() == []

    def test_signature_vue_quand_le_rollback_tombe_aussi(self, app, monkeypatch):
        from Code import bienvenue

        def boum(*a, **k):
            raise RuntimeError("base partie")

        with app.app_context():
            admin = User.query.filter_by(email="test@devoptiq.com").first()
            # ⚠️ Sur la CLASSE de session, pas sur `db.session` : le proxy
            # `scoped_session` rendrait à l'undo une méthode liée à LA session
            # du moment, et tous les tests suivants parleraient à une session
            # morte (458 échecs constatés).
            classe = type(db.session())
            monkeypatch.setattr(classe, "get", boum)
            monkeypatch.setattr(classe, "rollback", boum)
            assert bienvenue.signature_vue(admin) is None

    def test_marquer_vue_quand_le_rollback_tombe_aussi(self, app, monkeypatch):
        from Code import bienvenue

        def boum(*a, **k):
            raise RuntimeError("base partie")

        with app.app_context():
            admin = User.query.filter_by(email="test@devoptiq.com").first()
            # ⚠️ Sur la CLASSE de session, pas sur `db.session` : le proxy
            # `scoped_session` rendrait à l'undo une méthode liée à LA session
            # du moment, et tous les tests suivants parleraient à une session
            # morte (458 échecs constatés).
            classe = type(db.session())
            monkeypatch.setattr(classe, "get", boum)
            monkeypatch.setattr(classe, "rollback", boum)
            assert bienvenue.marquer_vue(admin, signature="sig-178") is False


# ─────────────────────────────────────────────────────────────────────────────
# gestion_rh : accès
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def simple_compte(app):
    from Code.security import hash_password
    with app.app_context():
        u = User(first_name="T178", last_name="Simple", email="t178.simple@devoptiq.com",
                 password=hash_password("Motdepasse123!"), status="user")
        db.session.add(u); db.session.commit()
        uid = u.id
    yield uid
    with app.app_context():
        CartoChangeRequest.query.filter_by(author_id=uid).delete()
        Entity.query.filter_by(owner_id=uid).delete()
        User.query.filter_by(id=uid).delete()
        db.session.commit()


class TestGestionRhAccesResiduel:
    def test_role_carto_anonyme_401(self, client):
        with client.session_transaction() as s:
            s.clear()
            s["lang"] = "fr"
        r = client.post("/gestion_rh/role_carto", json={"user_id": 1, "role_id": 1})
        assert r.status_code == 401
        assert r.get_json()["error"].lower() == "non connecté"

    @pytest.mark.parametrize("route", ["/gestion_rh/role_cartos",
                                       "/gestion_rh/role_dev",
                                       "/gestion_rh/dev_scope"])
    def test_simple_compte_refuse_403(self, client, simple_compte, route):
        _session(client, None, simple_compte, "t178.simple@devoptiq.com")
        r = client.post(route, json={"user_id": simple_compte, "role_id": 1})
        assert r.status_code == 403
        assert r.get_json()["error"] == "Accès refusé"


# ─────────────────────────────────────────────────────────────────────────────
# carto_sharing
# ─────────────────────────────────────────────────────────────────────────────

class TestCartoSharingResiduel:
    def test_proposition_d_un_autre_invisible_a_qui_ne_valide_pas(self, app, client,
                                                                  simple_compte, ids):
        admin = _admin_id(app)
        with app.app_context():
            cr = CartoChangeRequest(entity_id=ids["entity_id"], author_id=admin,
                                    diagram="{}", status="pending")
            db.session.add(cr); db.session.commit()
            cid = cr.id
        try:
            _session(client, ids["entity_id"], simple_compte, "t178.simple@devoptiq.com")
            r = client.get(f"/cartography/api/changes/{cid}")
            assert r.status_code == 404
            assert r.get_json()["error"] == "Proposition introuvable"
        finally:
            with app.app_context():
                CartoChangeRequest.query.filter_by(id=cid).delete()
                db.session.commit()

    def test_proposer_sur_une_carto_privee_d_autrui_404(self, app, client, simple_compte):
        admin = _admin_id(app)
        with app.app_context():
            ent = Entity(name="Entité 178 privée", owner_id=admin, is_shared=False)
            db.session.add(ent); db.session.commit()
            eid = ent.id
        try:
            _session(client, None, simple_compte, "t178.simple@devoptiq.com")
            r = client.post("/cartography/api/changes",
                            json={"entity_id": eid, "diagram": {"shapes": []}})
            assert r.status_code == 404
            assert r.get_json()["error"] == "Entité introuvable"
            with app.app_context():
                assert CartoChangeRequest.query.filter_by(entity_id=eid).count() == 0
        finally:
            with app.app_context():
                Entity.query.filter_by(id=eid).delete()
                db.session.commit()

    def test_vignette_ignore_une_fleche_aux_extremites_inconnues(self):
        from Code.routes.carto_sharing import _svg_depuis_diagramme
        svg = _svg_depuis_diagramme({
            "shapes": [{"id": "s1", "x": 0, "y": 0, "w": 100, "h": 50},
                       {"id": "s2", "x": 300, "y": 0, "w": 100, "h": 50}],
            "connections": [{"fromId": "s1", "toId": "fantome"},
                            {"fromId": "s1", "toId": "s2"}],
        })
        assert svg.count("<polyline") == 1


# ─────────────────────────────────────────────────────────────────────────────
# cartography_editor
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def carto_e(app, auth_client):
    """Entité dédiée, active dans la session du compte de test."""
    from Code.models.models import Role, activity_roles
    admin = _admin_id(app)
    with app.app_context():
        ent = Entity(name="Entité 178 éditeur", owner_id=admin)
        db.session.add(ent); db.session.commit()
        eid = ent.id
    with auth_client.session_transaction() as s:
        ancienne = s.get("active_entity_id")
        s["active_entity_id"] = eid
    yield eid
    with auth_client.session_transaction() as s:
        if ancienne is None:
            s.pop("active_entity_id", None)
        else:
            s["active_entity_id"] = ancienne
    with app.app_context():
        act_ids = [a.id for a in Activities.query.filter_by(entity_id=eid).all()]
        if act_ids:
            db.session.execute(activity_roles.delete().where(
                activity_roles.c.activity_id.in_(act_ids)))
            Data.query.filter(Data.producer_activity_id.in_(act_ids)).delete(
                synchronize_session=False)
        Link.query.filter_by(entity_id=eid).delete()
        Activities.query.filter_by(entity_id=eid).delete()
        Role.query.filter_by(entity_id=eid).delete()
        Entity.query.filter_by(id=eid).delete()
        db.session.commit()


class TestCartographyEditorResiduel:
    def test_api_vsdx_sert_le_fichier_du_dossier_de_l_entite(self, app, auth_client,
                                                            carto_e):
        import os
        import shutil
        import Code.routes.cartography_editor as ce
        dossier = os.path.join(ce._ENTITIES_DIR, f"entity_{carto_e}")
        os.makedirs(dossier, exist_ok=True)
        contenu = b"PK-faux-vsdx-178"
        with open(os.path.join(dossier, "connections.vsdx"), "wb") as f:
            f.write(contenu)
        with app.app_context():
            db.session.get(Entity, carto_e).vsdx_filename = "connections.vsdx"
            db.session.commit()
        try:
            r = auth_client.get("/cartography/api/vsdx")
            assert r.status_code == 200
            assert r.data == contenu
            assert r.mimetype == "application/octet-stream"
            r.close()
        finally:
            shutil.rmtree(dossier, ignore_errors=True)

    def test_sync_tolere_un_ancien_diagramme_json_illisible(self, app, carto_e):
        from Code.routes.cartography_editor import _do_sync
        diagramme = {
            "bands": [{"id": "b1", "label": "Rôle 178", "height": 200}],
            "shapes": [{"id": "s1", "type": "process", "label": "Activité 178",
                        "x": 10, "y": -150, "w": 100, "h": 50}],
            "connections": [],
        }
        with app.test_request_context("/cartography/api/save"):
            ent = db.session.get(Entity, carto_e)
            _do_sync(ent, diagramme, ancien="{pas du json")
            db.session.commit()
            noms = [a.name for a in Activities.query.filter_by(entity_id=carto_e).all()]
        assert noms == ["Activité 178"]

    @pytest.mark.parametrize("brut", ["texte", ["liste"], None, 42])
    def test_paquet_qui_n_est_pas_un_objet_est_refuse(self, brut):
        from Code.routes.cartography_editor import _read_carto_package
        with pytest.raises(ValueError, match="Fichier illisible"):
            _read_carto_package(brut)

    def test_compare_repond_meme_si_le_temporaire_ne_s_efface_pas(self, app, auth_client,
                                                                 carto_e, monkeypatch):
        import io
        import os
        import zipfile
        import Code.routes.cartography_editor as ce
        with app.app_context():
            db.session.get(Entity, carto_e).optiqcarto_data = json.dumps(
                {"shapes": [], "bands": [], "connections": []})
            db.session.commit()

        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, "w") as zf:
            zf.writestr("visio/pages/page1.xml",
                        '<PageContents xmlns="http://schemas.microsoft.com/office/'
                        'visio/2012/main"><Shapes/></PageContents>')
        tampon.seek(0)

        vrai_unlink, restes = os.unlink, []

        def unlink_refuse(chemin, *a, **k):
            restes.append(chemin)
            raise OSError("fichier verrouillé")

        monkeypatch.setattr(ce.os, "unlink", unlink_refuse)
        try:
            r = auth_client.post("/cartography/api/vsdx-compare",
                                 data={"file": (tampon, "vide.vsdx")},
                                 content_type="multipart/form-data")
        finally:
            monkeypatch.undo()
            for chemin in restes:
                if os.path.exists(chemin):
                    vrai_unlink(chemin)
        assert len(restes) == 1
        assert r.status_code == 200
        assert "compatibility" in r.get_json()
