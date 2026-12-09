# -*- coding: utf-8 -*-
"""LA CARTE : qui la crée, à qui on la confie, qui la soumet, qui la valide.

Demandé le 2026-12-05 :

    « pour le partage de carto il faut reprendre le tout : il faut que les
    entités soient créées uniquement par les coordinateurs et les admins ;
    le coordinateur crée une entité, la partage à un champion ; le champion
    crée la carto, la soumet au coordinateur qui valide ; une fois validé la
    carto devient publique et ouverte au champion en question et au
    coordinateur. Il faut pouvoir attribuer une carto à des champions de
    manière indépendante, et pas à tout un rôle ou tout un statut direct.
    Ajouter dans la page map un bouton pour les champions soumettre la
    carto, cela permettra d'envoyer la carto à valider au coordinateur qui
    lui a créé l'entité. »

⚠️⚠️ Ce n'est PAS le socle (`tests/test_169_socle_saisie.py`). Le socle porte
sur les FICHES (garant, tâche, outil) et ne commence qu'une fois la carte
validée ; celui-ci porte sur le DIAGRAMME, et il s'éteint quand le socle
s'allume. Les deux se suivent et ne se mélangent jamais.
"""
import io
import os
import re

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HTML_MAP = "Code/routes/templates/activities_map.html"
#: ⚠️ La page Partage est partie le 07/12 : son sous-bloc « Confiée à » vit
#: desormais dans la MATRICE d'acces, en section « Par personne ».
HTML_ACCES = "Code/routes/templates/carto_acces_modal.html"
JS_VALID = "static/js/carto_validation.js"
JS_ACCES = "static/js/carto_acces.js"
CSS_MAP = "static/cartography.css"
CSS_ACCES = "static/carto_acces.css"

#: Un diagramme MINIMAL qui produit vraiment une activité.
#: ⚠️ `type: 'process'` : les autres formes ('special', 'start-end') sont des
#: renvois ou des sous-activités visuelles et ne dérivent aucune ligne.
DIAGRAMME = {
    "shapes": [{"id": "s1", "label": "Une activité", "x": 0, "y": 0,
                "w": 120, "h": 60, "type": "process", "band": 1}],
    "connections": [], "groups": [],
    "bands": [{"id": 1, "label": "Client", "height": 300, "color": "#eee"}],
}


def _lire(chemin):
    """⚠️⚠️ AUCUN saut : un fichier absent est une SUPPRESSION, et cela doit
    rougir.

    La garde d'avant annonçait « absent de l'arbre d'image » et sautait. Les
    six fichiers de la page Partage ont été retirés du dépôt le 07/12 — six
    cas de ce fichier ont donc sauté POUR TOUJOURS, en affichant la raison du
    saut NORMAL du bytecode. On lisait « arbre d'image » et on passait.
    Un contrôle qui saute ne garde rien.

    Et il n'y a rien à excepter : les six chemins que ce fichier lit sont des
    gabarits et du statique, que l'arbre d'image GARDE. Une branche « sauf
    les sources .py » n'y serait jamais atteinte — or une branche jamais
    atteinte est précisément ce qu'on vient de fermer."""
    p = os.path.join(RACINE, chemin)
    assert os.path.isfile(p), (
        "%s n'existe pas : ce n'est pas un saut d'arbre d'image (il garde les "
        "gabarits et le statique), c'est une suppression — le cas qui le lit "
        "garde-t-il encore quelque chose ?" % chemin)
    return io.open(p, encoding="utf-8").read()


def _corps(js, i):
    """Le corps de la fonction qui commence en `i`, borné sur SA propre
    accolade fermante.

    ⚠️ Une fenêtre de n signes déborde sur la fonction suivante — on a déjà
    accusé du code sain comme ça."""
    d = js.index("{", i)
    n = 0
    for k in range(d, len(js)):
        if js[k] == "{":
            n += 1
        elif js[k] == "}":
            n -= 1
            if n == 0:
                return js[d:k + 1]
    raise AssertionError("accolade jamais fermee")


def _sans_commentaires_js(js):
    """⚠️ Un cliquet qui cherche une chaîne s'attrape sur le COMMENTAIRE qui
    l'explique. Quinzième occurrence dans ce dépôt."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def _sans_commentaires_css(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _sans_commentaires_html(h):
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    return re.sub(r"\{#.*?#\}", "", h, flags=re.S)


def _declare(css, selecteur, propriete):
    """Cette propriété est-elle déclarée pour ce sélecteur, où que ce soit ?

    ⚠️ Pas « la dernière règle » : la dernière peut vivre dans un `@media`,
    et un cliquet qui ne lit qu'elle accuse une règle qui ne s'applique
    presque jamais."""
    motif = re.compile(r"(?m)^\s*" + re.escape(selecteur) + r"\s*\{([^}]*)\}")
    corps = motif.findall(css)
    assert corps, "règle introuvable : %s" % selecteur
    return any(propriete in c for c in corps)


# ═══════════════════════════════════════════════════════════════════════════
#  Le décor : quatre comptes, une entité neuve
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def scene(app):
    """Un coordinateur propriétaire, un champion, un autre champion, un user.

    ⚠️ Chaque appel se donne SES comptes et SON entité : écrire dans le décor
    commun s'équilibre peut-être à la ligne près, mais l'entité ACTIVE ne
    revient pas toute seule — et le défaut se lit alors trois fichiers plus
    loin. La leçon de `test_141`.
    """
    from Code import security
    from Code.models.models import Entity, User
    marque = "t192-%d" % (abs(hash(os.urandom(8))) % 10 ** 7)
    ids = {}
    with app.app_context():
        for cle, statut in (("coord", "coordinateur"), ("champ", "champion"),
                            ("autre", "champion"), ("user", "user"),
                            ("coord2", "coordinateur"), ("admin", "administrateur")):
            u = User(email="%s-%s@t192.local" % (cle, marque),
                     password=security.hash_password("x"),
                     first_name=cle.title(), last_name="T192", status=statut)
            db.session.add(u)
            db.session.flush()
            ids[cle] = u.id
        e = Entity(name="Carte %s" % marque, owner_id=ids["coord"])
        db.session.add(e)
        db.session.commit()
        ids["entite"] = e.id
        ids["marque"] = marque
    yield ids
    with app.app_context():
        from Code.models.models import (Activities, ActivityChangeRequest,
                                        Data, EntityUserAccess, Link, Role,
                                        Task)
        EntityUserAccess.query.filter_by(entity_id=ids["entite"]).delete()
        ActivityChangeRequest.query.filter_by(entity_id=ids["entite"]).delete()
        Link.query.filter_by(entity_id=ids["entite"]).delete()
        # ⚠️⚠️ Les TÂCHES aussi, et les DONNÉES. Sans cela SQLite réemploie le
        # rowid libéré par l'activité effacée : la tâche orpheline se
        # rattachait à l'activité du fichier SUIVANT, qui comptait alors deux
        # lignes pour une. Mesuré sur `test_169`, qui passait tout seul.
        acts = [a.id for a in
                Activities.query.filter_by(entity_id=ids["entite"]).all()]
        if acts:
            Task.query.filter(Task.activity_id.in_(acts)).delete(
                synchronize_session=False)
            Data.query.filter(Data.producer_activity_id.in_(acts)).update(
                {"producer_activity_id": None}, synchronize_session=False)
        Data.query.filter_by(entity_id=ids["entite"]).delete()
        Activities.query.filter_by(entity_id=ids["entite"]).delete()
        Role.query.filter_by(entity_id=ids["entite"]).delete()
        ent = db.session.get(Entity, ids["entite"])
        if ent is not None:
            db.session.delete(ent)
        for cle in ("coord", "champ", "autre", "user", "coord2", "admin"):
            u = db.session.get(User, ids[cle])
            if u is not None:
                db.session.delete(u)
        db.session.commit()


def _cli(app, uid):
    """Un client PROPRE par compte.

    ⚠️ `client` et `auth_client` sont le MÊME objet en portée session : un
    test qui pose sa propre identité dessus déconnecterait les suivants."""
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
        s["user_email"] = "x"
    return c


def _dessiner(cli, eid):
    """Le champion enregistre un diagramme qui produit une activité."""
    with cli.session_transaction() as s:
        s["active_entity_id"] = eid
    return cli.post("/cartography/api/save",
                    json={"entity_id": eid, "diagram": DIAGRAMME})


def _confier(app, eid, uid):
    from Code.models.models import EntityUserAccess
    with app.app_context():
        db.session.add(EntityUserAccess(entity_id=eid, user_id=uid))
        db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  ① Créer une carto est réservé
# ═══════════════════════════════════════════════════════════════════════════

class TestCreerUneCartoEstReserve:

    def test_un_champion_et_un_user_ne_creent_pas(self, app, scene):
        for cle in ("champ", "user"):
            r = _cli(app, scene[cle]).post("/activities/api/entities",
                                           json={"name": "Carte interdite %s" % cle})
            assert r.status_code == 403, cle
            assert r.get_json().get("code") == "cree_reserve"

    def test_le_coordinateur_cree(self, app, scene):
        from Code.models.models import Entity
        nom = "Carte permise %s" % scene["marque"]
        r = _cli(app, scene["coord"]).post("/activities/api/entities",
                                           json={"name": nom})
        assert r.status_code == 200, r.get_json()
        with app.app_context():
            e = Entity.query.filter_by(name=nom).first()
            assert e is not None
            db.session.delete(e)
            db.session.commit()

    def test_le_droit_est_reglable_et_son_defaut_est_celui_demande(self):
        """⚠️ Le défaut du tableau EST ce que la demande décrit : « créées
        uniquement par les coordinateurs et les admins ». Une entreprise peut
        l'ouvrir au champion, mais rien ne bouge sans décision explicite."""
        from Code.permissions import DROITS_DEFAUT
        ligne = DROITS_DEFAUT["cree_cartos"]
        assert ligne["coordinateur"] is True
        assert ligne["champion"] is False
        assert ligne["user"] is False


# ═══════════════════════════════════════════════════════════════════════════
#  ② Confier la carto à des comptes NOMMÉS
# ═══════════════════════════════════════════════════════════════════════════

class TestConfierNommement:

    def test_avant_le_champion_ne_la_voit_pas(self, app, scene):
        r = _cli(app, scene["champ"]).post(
            "/activities/api/entities/%d/activate" % scene["entite"])
        assert r.status_code == 404

    def test_une_carto_confiee_s_ouvre_meme_NON_commune(self, app, scene):
        """⚠️ C'est tout l'intérêt : pendant la création la carto n'est pas
        commune, et c'est pourtant là qu'un champion doit pouvoir la
        dessiner. Un accès qui dépendrait de `is_shared` ne servirait à
        rien."""
        from Code.models.models import Entity
        with app.app_context():
            assert db.session.get(Entity, scene["entite"]).is_shared is False
        _confier(app, scene["entite"], scene["champ"])
        r = _cli(app, scene["champ"]).post(
            "/activities/api/entities/%d/activate" % scene["entite"])
        assert r.status_code == 200

    def test_elle_entre_dans_la_liste_du_champion(self, app, scene):
        """⚠️ `readable_entities` filtre en SQL sur « à lui, sans
        propriétaire, ou commune » : sans les cartos confiées, celle qu'on
        vient de confier n'apparaîtrait nulle part — ni dans la liste, ni
        dans le sélecteur de la nav."""
        _confier(app, scene["entite"], scene["champ"])
        r = _cli(app, scene["champ"]).get("/activities/api/entities")
        assert r.status_code == 200
        assert any(e["id"] == scene["entite"] for e in r.get_json())

    def test_un_compte_nomme_RESTREINT_la_carto(self, app, scene):
        """⚠️⚠️ Sans cette règle, « commune sans aucun rôle coché » veut dire
        « ouverte à tous » : confier la carte à un champion l'ouvrirait du
        même coup à toute l'entreprise — l'exact contraire de ce qu'on
        demande."""
        from Code.carto_access import can_read
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.is_shared = True
            db.session.commit()
            # Sans personne de nommé : la carto commune est ouverte à tous.
            assert can_read(e, db.session.get(User, scene["autre"])) is True
        _confier(app, scene["entite"], scene["champ"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert can_read(e, db.session.get(User, scene["champ"])) is True
            assert can_read(e, db.session.get(User, scene["autre"])) is False
            assert can_read(e, db.session.get(User, scene["user"])) is False

    def test_on_regle_par_PAIRE_jamais_la_liste_entiere(self, app, scene):
        """⚠️ Deux personnes qui règlent l'accès en même temps s'effaceraient
        l'une l'autre, et un compte oublié dans l'envoi fermerait un accès
        que personne n'a décidé de fermer."""
        from Code.carto_access import entity_user_ids
        c = _cli(app, scene["coord"])
        base = "/cartography/api/access/%d/comptes/" % scene["entite"]
        assert c.post(base + str(scene["champ"]), json={"ouvert": True}).status_code == 200
        assert c.post(base + str(scene["autre"]), json={"ouvert": True}).status_code == 200
        with app.app_context():
            assert entity_user_ids(scene["entite"]) == {scene["champ"], scene["autre"]}
        assert c.post(base + str(scene["autre"]), json={"ouvert": False}).status_code == 200
        with app.app_context():
            assert entity_user_ids(scene["entite"]) == {scene["champ"]}

    def test_seul_qui_regle_l_acces_confie(self, app, scene):
        _confier(app, scene["entite"], scene["champ"])
        r = _cli(app, scene["champ"]).post(
            "/cartography/api/access/%d/comptes/%d"
            % (scene["entite"], scene["autre"]), json={"ouvert": True})
        assert r.status_code == 403

    def test_supprimer_la_carto_efface_les_lignes(self, app, scene):
        """⚠️ C'est une clé étrangère vers `entities` : PostgreSQL refuserait
        la suppression, et SQLite non — le défaut ne se verrait qu'en
        production."""
        from Code.models.models import EntityUserAccess
        _confier(app, scene["entite"], scene["champ"])
        r = _cli(app, scene["coord"]).delete(
            "/activities/api/entities/%d" % scene["entite"])
        assert r.status_code in (200, 204), r.get_json()
        with app.app_context():
            assert EntityUserAccess.query.filter_by(
                entity_id=scene["entite"]).count() == 0


# ═══════════════════════════════════════════════════════════════════════════
#  ③ Le champion dessine, puis soumet
# ═══════════════════════════════════════════════════════════════════════════

class TestLeChampionDessineEtSoumet:

    def test_le_champion_nomme_ECRIT_le_diagramme(self, app, scene):
        """⚠️ C'est la SEULE situation où un champion écrit le diagramme sans
        passer par une proposition : la carte lui est confiée, et c'est tout
        l'objet de ce régime."""
        _confier(app, scene["entite"], scene["champ"])
        assert _dessiner(_cli(app, scene["champ"]), scene["entite"]).status_code == 200

    def test_un_champion_NON_nomme_n_ecrit_pas(self, app, scene):
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["autre"])
        with c.session_transaction() as s:
            s["active_entity_id"] = scene["entite"]
        assert c.post("/cartography/api/save",
                      json={"entity_id": scene["entite"],
                            "diagram": DIAGRAMME}).status_code != 200

    def test_un_user_nomme_n_ecrit_pas(self, app, scene):
        """⚠️ Le droit consulté est `propose_carto` : un `user` consulte et ne
        modifie rien, et ce régime ne change pas la grammaire du produit."""
        _confier(app, scene["entite"], scene["user"])
        c = _cli(app, scene["user"])
        with c.session_transaction() as s:
            s["active_entity_id"] = scene["entite"]
        assert c.post("/cartography/api/save",
                      json={"entity_id": scene["entite"],
                            "diagram": DIAGRAMME}).status_code == 403

    def test_une_carte_VIDE_ne_se_soumet_pas(self, app, scene):
        """⚠️ Le palier est appliqué au SERVEUR, pas seulement par le bouton :
        un bouton éteint n'est pas une sécurité, et une entité vide soumise à
        l'examen ne demande rien à personne."""
        _confier(app, scene["entite"], scene["champ"])
        r = _cli(app, scene["champ"]).post(
            "/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        assert r.status_code == 409
        assert r.get_json()["code"] == "palier"

    def test_le_champion_soumet(self, app, scene):
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        r = c.post("/cartography/api/carto/%d/soumettre" % scene["entite"],
                   json={"message": "Prête."})
        assert r.status_code == 200, r.get_json()
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert e.carto_etat == "soumis"
            assert e.carto_par_id == scene["champ"]
            assert e.carto_message == "Prête."

    def test_pendant_l_examen_PERSONNE_n_ecrit(self, app, scene):
        """⚠️⚠️ Pas même le propriétaire : ce qui est soumis est ce qui est
        examiné. Laisser le dessin bouger sous les yeux de qui le regarde,
        c'est lui faire valider autre chose que ce qu'il a vu."""
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        for cle in ("champ", "coord"):
            cc = _cli(app, scene[cle])
            with cc.session_transaction() as s:
                s["active_entity_id"] = scene["entite"]
            r = cc.post("/cartography/api/save",
                        json={"entity_id": scene["entite"], "diagram": DIAGRAMME})
            assert r.status_code == 403, cle
            # ⚠️ Et le MOTIF compte : « cette carto est commune, proposez la
            # modification » serait faux deux fois — elle n'est pas commune,
            # et il n'y a rien à proposer. On ne corrige pas un refus qu'on
            # ne comprend pas.
            assert r.get_json()["code"] == "carte_en_examen", cle

    def test_pendant_l_examen_on_ne_RENOMME_pas_non_plus(self, app, scene):
        """⚠️ Le gel vit dans `can_edit`, et c'est lui SEUL qui tient les
        gestes qui ne passent ni par `/cartography/api/save` ni par la porte
        d'écriture : renommer la carto, la supprimer, y importer un Visio.

        ⚠️ Les deux autres cliquets de ce bloc ne gardaient PAS cette garde —
        chacun s'arrête à une barrière posée plus tôt. Mesuré : le gel de
        `can_edit` retiré, ils restaient verts tous les deux.

        ⚠️⚠️ Le témoin « il renomme avant » est pris AVANT de confier, et plus
        entre le confiage et la soumission. C'est le correctif du 09/12 : le
        propriétaire ne dessine plus une carte confiée à quelqu'un d'autre, et
        `can_edit` ouvre aussi le renommage — il ne la renomme donc plus sous
        les pieds de celui qui la dessine. Le SUJET du cas ne bouge pas (le
        gel de l'examen tient le renommage), c'est sa prémisse qui a changé de
        règle : la garder affirmerait ce qu'on vient de retirer.
        """
        from Code.models.models import Entity
        co = _cli(app, scene["coord"])
        # Personne ne la dessine encore : le propriétaire renomme.
        assert co.patch("/activities/api/entities/%d" % scene["entite"],
                        json={"name": "Carte renommée %s" % scene["marque"]}
                        ).status_code == 200
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        r = co.patch("/activities/api/entities/%d" % scene["entite"],
                     json={"name": "Pendant %s" % scene["marque"]})
        assert r.status_code != 200, r.data[:200]
        with app.app_context():
            assert "Pendant" not in db.session.get(Entity, scene["entite"]).name

    def test_pendant_l_examen_les_DONNEES_aussi_sont_gelees(self, app, scene):
        """⚠️ Le gel de `can_edit` est une SECONDE ligne, et c'est elle qui
        tient les FICHES : `Code/ecriture.py` consulte `can_edit`/`can_fill`
        pour toute écriture d'activité. Le cliquet d'à côté ne l'éprouvait
        pas — il passait par `/cartography/api/save`, que le motif
        `carte_en_examen` arrête AVANT. Mesuré : il restait vert avec le gel
        retiré.

        Toute la carto est figée pendant l'examen, pas seulement son dessin.
        """
        from Code.models.models import Activities
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        with app.app_context():
            act = Activities.query.filter_by(entity_id=scene["entite"]).first()
            assert act is not None
            aid = act.id
        # Avant la soumission, l'écriture passe.
        assert c.post("/tasks/add", json={"activity_id": aid, "name": "Avant"}).status_code in (200, 201)
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        r = c.post("/tasks/add", json={"activity_id": aid, "name": "Pendant"})
        assert r.status_code == 409, r.data[:200]
        import json as _j
        assert _j.loads(r.data)["code"] == "carte_en_examen"


# ═══════════════════════════════════════════════════════════════════════════
#  ④ Le coordinateur tranche
# ═══════════════════════════════════════════════════════════════════════════

def _soumise(app, scene):
    _confier(app, scene["entite"], scene["champ"])
    c = _cli(app, scene["champ"])
    _dessiner(c, scene["entite"])
    c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
    return c


class TestLeCoordinateurTranche:

    def test_le_champion_ne_valide_pas(self, app, scene):
        c = _soumise(app, scene)
        r = c.post("/cartography/api/carto/%d/valider" % scene["entite"], json={})
        assert r.status_code == 403
        assert r.get_json()["code"] == "pas_valideur"

    def test_posseder_une_entite_ne_fait_pas_un_arbitre(self, app, scene):
        """⚠️ Il faut le droit de VALIDER (`review_carto`, tableau des
        droits) : être propriétaire ne suffit pas.

        ⚠️ Le cliquet d'à côté (« le champion ne valide pas ») ne gardait
        PAS cette garde : le champion n'est ni propriétaire ni
        administrateur, donc il était refusé de toute façon. Mesuré — il
        restait vert avec `can_review_carto` retiré. Ici le propriétaire EST
        un champion : c'est le seul chemin qui éprouve la garde.
        """
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.owner_id = scene["champ"]
            e.optiqcarto_data = "{}"
            from Code.models.models import Activities
            db.session.add(Activities(name="A192b", entity_id=e.id))
            db.session.commit()
        from Code.carto_validation import peut_valider
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert peut_valider(e, db.session.get(User, scene["champ"])) is False

    def test_le_coordinateur_QUI_A_CREE_valide(self, app, scene):
        """« au coordinateur qui lui a créé l'entité » : c'est le
        PROPRIÉTAIRE."""
        _soumise(app, scene)
        r = _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        assert r.status_code == 200, r.get_json()

    def test_un_AUTRE_coordinateur_ne_valide_pas(self, app, scene):
        """⚠️ 404 et non 403, et c'est MIEUX : la carte ne lui est pas
        confiée, elle n'est pas encore commune, et il n'a pas à trancher
        dessus — il ne la voit donc même pas. Un refus qui ne révèle pas
        l'existence de l'objet vaut mieux qu'un refus qui la révèle."""
        _soumise(app, scene)
        r = _cli(app, scene["coord2"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        assert r.status_code in (403, 404), r.get_json()

    def test_l_administrateur_valide_quand_meme(self, app, scene):
        """⚠️ Sans lui, une entité dont le propriétaire a quitté l'entreprise
        resterait soumise pour toujours."""
        _soumise(app, scene)
        r = _cli(app, scene["admin"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        assert r.status_code == 200, r.get_json()

    def test_renvoyer_SANS_un_mot_est_refuse(self, app, scene):
        """⚠️ Le mot est ce qui rend un refus utile : sans lui, le champion ne
        sait pas ce qu'il doit reprendre."""
        _soumise(app, scene)
        r = _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/renvoyer" % scene["entite"], json={})
        assert r.status_code == 409
        assert r.get_json()["code"] == "sans_mot"

    def test_renvoyer_remet_en_creation_avec_le_mot(self, app, scene):
        from Code.models.models import Entity
        c = _soumise(app, scene)
        r = _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/renvoyer" % scene["entite"],
            json={"retour": "Il manque la bande Achats."})
        assert r.status_code == 200
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert e.carto_etat == "creation"
            assert e.carto_retour == "Il manque la bande Achats."
        # Et le champion reprend vraiment la main.
        assert _dessiner(c, scene["entite"]).status_code == 200

    def test_valider_rend_la_carto_COMMUNE(self, app, scene):
        from Code.models.models import Entity
        _soumise(app, scene)
        _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert e.carto_etat == "valide"
            assert e.is_shared is True

    def test_validee_elle_n_est_PAS_ouverte_a_tous(self, app, scene):
        """⚠️⚠️ « ouverte au champion en question et au coordinateur ». Une
        carto commune sans restriction est ouverte à TOUS : c'est le compte
        nommé qui la tient fermée."""
        from Code.carto_access import can_read
        from Code.models.models import Entity, User
        _soumise(app, scene)
        _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert can_read(e, db.session.get(User, scene["champ"])) is True
            assert can_read(e, db.session.get(User, scene["coord"])) is True
            assert can_read(e, db.session.get(User, scene["autre"])) is False
            assert can_read(e, db.session.get(User, scene["user"])) is False

    def test_valider_sans_personne_de_nomme_y_inscrit_le_proprietaire(self, app, scene):
        """⚠️ Sinon elle s'ouvrirait EN GRAND au moment précis où on la
        valide : commune + aucun compte nommé + aucun rôle coché = ouverte à
        tous. On ne laisse pas une validation élargir l'accès."""
        from Code.carto_access import entity_user_ids
        from Code.carto_validation import valider
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.optiqcarto_data = "{}"
            from Code.models.models import Activities
            db.session.add(Activities(name="A192", entity_id=e.id))
            db.session.commit()
            ok, code = valider(e, db.session.get(User, scene["coord"]))
            assert ok, code
            assert entity_user_ids(scene["entite"]) == {scene["coord"]}

    def test_la_file_du_valideur_est_la_source_unique(self, app, scene):
        """Le chiffre annoncé et ce qui s'ouvre ne peuvent pas diverger."""
        _soumise(app, scene)
        r = _cli(app, scene["coord"]).get("/cartography/api/carto/a_valider")
        assert r.status_code == 200
        cartes = r.get_json()["cartes"]
        assert any(c["entity_id"] == scene["entite"] for c in cartes)
        # Le champion, lui, n'a rien à trancher.
        r2 = _cli(app, scene["champ"]).get("/cartography/api/carto/a_valider")
        assert r2.get_json()["cartes"] == []


# ═══════════════════════════════════════════════════════════════════════════
#  ⑤ La reprise : les cartos EN SERVICE ne repartent pas en création
# ═══════════════════════════════════════════════════════════════════════════

class TestLaReprise:

    def test_les_cartos_existantes_passent_a_valide(self, app, scene):
        """⚠️⚠️ Sans elle, cette livraison remettrait EN CRÉATION toutes les
        cartes en service : le défaut de la colonne est 'creation', et les
        lignes existantes l'héritent."""
        from Code.carto_validation import reprendre_cartos
        from Code.models.models import Entity
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.carto_etat = "creation"
            db.session.commit()
            reprendre_cartos(force=True)
            assert db.session.get(Entity, scene["entite"]).carto_etat == "valide"

    def test_elle_ne_se_joue_QU_UNE_fois(self, app, scene):
        """⚠️ Rejouée à chaque démarrage, elle validerait la carte qu'un
        champion est en train de dessiner : on ouvrirait la création le matin
        et le redéploiement du soir la fermerait."""
        from Code.carto_validation import reprendre_cartos
        from Code.models.models import Entity
        with app.app_context():
            reprendre_cartos(force=True)          # pose le marqueur
            e = db.session.get(Entity, scene["entite"])
            e.carto_etat = "creation"
            db.session.commit()
            assert reprendre_cartos() == 0
            assert db.session.get(Entity, scene["entite"]).carto_etat == "creation"

    def test_le_marqueur_vit_en_BASE(self):
        """⚠️ Pas en mémoire : une instance qui redémarre, se duplique ou se
        redéploie doit lire la même réponse."""
        from Code.carto_validation import CLE_REPRISE, reprendre_cartos
        from Code.models.models import AppSetting
        reprendre_cartos(force=True)
        assert db.session.get(AppSetting, CLE_REPRISE) is not None


# ═══════════════════════════════════════════════════════════════════════════
#  ⑥ Les écrans
# ═══════════════════════════════════════════════════════════════════════════

class TestLeBandeauDeLaPageCarte:

    def test_il_est_rendu_par_le_SERVEUR(self, app, scene):
        """⚠️ Un bandeau qui apparaît une image plus tard se lit comme un
        défaut. C'est le gabarit qui le pose, pas un `fetch`."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        assert "{% if etat_carte %}" in h
        assert 'id="cva-bandeau"' in h
        js = _sans_commentaires_js(_lire(JS_VALID))
        assert "/etat" not in js, "le bandeau ne doit pas se recharger tout seul"

    def test_le_bouton_de_soumission_n_existe_que_pour_qui_dessine(self):
        """⚠️ RÉÉCRIT le 2026-12-06 : la garde était `etat_carte.je_dessine`,
        elle est devenue le VISAGE que le serveur tranche. La garantie, elle,
        n'a pas bougé — « Soumettre » n'existe que pour celui qui dessine.
        Un cas qui affirme une structure remplacée ne garde plus rien, et le
        supprimer ne garde rien non plus."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        bloc = h[h.index('id="cva-bandeau"'):]
        bloc = bloc[:bloc.index('id="cva-saisie"')]
        i = bloc.index('id="cva-soumettre"')
        avant = bloc[:i]
        assert "vis == 'dessine'" in avant, (
            "le bouton de soumission n'est pas réservé à celui qui dessine")
        assert "etat_carte.je_valide" in bloc

    def test_le_champ_du_mot_se_deplie_DANS_le_bandeau(self):
        """⚠️ Jamais en fenêtre : une modale par-dessus cacherait justement la
        carte sur laquelle on décide."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        assert 'id="cva-saisie"' in h
        js = _sans_commentaires_js(_lire(JS_VALID))
        assert "saisie.hidden = false" in js
        assert "optiqConfirm" not in js and "prompt(" not in js

    def test_hidden_est_declare_a_la_main(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : une classe d'auteur qui
        pose un `display` l'emporte. Onzième fois que ce piège se présente."""
        css = _sans_commentaires_css(_lire(CSS_MAP))
        assert ".cva-saisie[hidden]" in css
        css2 = _sans_commentaires_css(_lire(CSS_ACCES))
        assert ".cacc[hidden]" in css2

    def test_le_renvoi_exige_un_mot_AVANT_de_partir(self):
        """On le dit tout de suite, plutôt que de laisser le serveur refuser
        après coup."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        assert "enCours === 'renvoyer' && !mot" in js

    def test_le_catalogue_est_injecte_en_tojson(self):
        h = _lire(HTML_MAP)
        bloc = h[h.index("window.CARTE_I18N"):]
        bloc = bloc[:bloc.index("</script>")]
        assert bloc.count("| tojson") >= 8
        assert '"{{ t(' not in bloc


# ═══════════════════════════════════════════════════════════════════════════
#  ⑧ Un bandeau de NOTIFICATION ne reste pas cliquable sous une fenêtre
# ═══════════════════════════════════════════════════════════════════════════

class TestLesBandeauxSeMasquentSousUneFenetre:
    """⚠️⚠️ Signalé par le pilote : « je vois l'affectation mais le bouton
    *go & look* ne fonctionne pas ».

    Mesuré au banc, dans un vrai navigateur, animations coupées :

        voile   #cgc-overlay   rgba(8,12,22,.55) sur [0, 0, 1600, 1000]
        bandeau #cva-transmise visible, opacité 1
        bouton  #cva-transmise-ouvrir  [1110, 514, 143, 34], lisible
        elementFromPoint(centre du bouton) → cgc-overlay
        erreurs JS : AUCUNE

    Le voile est à 55 % : on LIT le bandeau et son bouton à travers, on
    clique, et le clic part dans le voile. Rien ne bouge, et rien ne le dit.

    Le cas arrive dès que DEUX cartes sont confiées : la fenêtre parle de la
    carto active, le bandeau de l'autre. C'est d'ailleurs la règle que
    `confiees_non_lues` tenait déjà à moitié — elle écarte la carto active
    « parce que là, c'est la fenêtre qui parle ».
    """

    def test_la_regle_porte_sur_aria_modal_pas_sur_une_liste_d_ids(self):
        """⚠️ Une LISTE d'ids pourrit : la cinquième fenêtre ne serait pas
        couverte, et personne ne s'en apercevrait."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        i = js.index("function modaleOuverte(")
        corps = _corps(js, i)
        assert 'aria-modal="true"' in corps, corps
        for id_ in ("welcome-popup-overlay", "cgc-overlay", "cdp-overlay"):
            assert id_ not in corps, id_

    def test_le_predicat_porte_sur_la_BOITE_pas_sur_display_seul(self):
        """⚠️⚠️ `#imh-fenetre` (la fenêtre d'import) vaut `display: flex` AU
        REPOS, avec une boîte nulle — le piège déjà payé par la fenêtre de
        bienvenue. Un test sur `display` seul verrait une modale ouverte en
        PERMANENCE, et le bandeau ne reviendrait jamais."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        i = js.index("function modaleOuverte(")
        corps = _corps(js, i)
        assert "getBoundingClientRect" in corps, corps
        assert "r.width" in corps and "r.height" in corps, corps

    def test_les_DEUX_bandeaux_de_notification_sont_masques(self):
        """Ils annoncent une carto AUTRE que celle qu'on regarde, et leur seul
        contenu est une invitation à cliquer."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        i = js.index("NOTIFS")
        liste = js[i:i + 120]
        assert "cva-transmise" in liste and "cva-file" in liste, liste
        j = js.index("function reglerNotifs(")
        assert ".hidden = " in _corps(js, j)

    def test_le_bandeau_de_la_carto_REGARDEE_n_est_pas_touche(self):
        """Il parle d'elle, porte un état replié mémorisé et son bouton rond,
        et il est inerte sous une modale comme le reste de la page — ce qui
        est le comportement normal d'une modale."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        i = js.index("NOTIFS")
        assert "cva-bandeau" not in js[i:i + 120]

    def test_on_SURVEILLE_les_fenetres_au_lieu_de_regarder_une_fois(self):
        """⚠️ `#cgc-overlay` s'ouvre 400 ms après le chargement, et seulement
        une fois la bienvenue refermée. Un seul regard à l'init ne verrait
        jamais rien."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        i = js.index("function surveillerModales(")
        corps = _corps(js, i)
        assert "MutationObserver" in corps, corps
        assert "reglerNotifs" in corps, corps

    def test_le_masquage_est_DECLARE_a_la_main(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR et `.cva` pose un
        `display` : sans `.cva[hidden]`, poser `hidden` ne masquerait RIEN.
        Treizième fois que ce piège se présente."""
        css = _sans_commentaires_css(_lire(CSS_MAP))
        assert ".cva[hidden]" in css

    def test_la_surveillance_est_allumee_dans_les_DEUX_chemins_d_init(self):
        """⚠️ `brancher()` a un retour anticipé quand la page n'a pas de
        bandeau de validation — c'est précisément le cas d'un champion à qui
        l'on vient de confier une carte."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        # le NOM compte aussi la definition : on vise l'APPEL
        assert js.count('surveillerModales();') == 2, js


class TestLaSectionParPersonne:
    """⚠️⚠️ REECRITE : ces quatre cas gardaient le sous-bloc « Confiée à » de
    la page Partage, retirée le 07/12 — ils SAUTAIENT donc pour toujours, en
    annonçant « absent de l'arbre d'image », ce qui se lit comme le saut
    normal du bytecode.

    Le bloc n'a pas disparu : il a DEMENAGE, le même jour, dans la matrice
    d'accès, en section « Par personne ». Trois garanties sur quatre
    transfèrent telles quelles.

    ⚠️ La quatrième ne transfère PAS : la page Partage MASQUAIT sa liste, la
    matrice la RE-REND. On n'affirme donc que ce qui est vrai chez elle —
    l'écoute de `input`, qui est ce qui compte (sur `change` le filtre
    n'agirait qu'à la perte du focus, sans la moindre erreur pour le dire).

    ℹ️ La garantie « l'accès nommé ouvre une carto NON commune » n'est pas
    perdue : `TestConfierNommement` la tient côté SERVEUR, où elle vit.
    """

    def test_la_section_personne_vient_en_PREMIER(self):
        """⚠️ La POSITION dit la priorité : `can_read` rend la main dès qu'un
        compte est nommé, avant le palier et avant les rôles."""
        js = _sans_commentaires_js(_lire(JS_ACCES))
        i = js.index("cacc-grp--personnes")
        for apres in ("cacc-grp--statuts", "cacc-grp--roles"):
            assert js.index(apres) > i, apres

    def test_on_regle_par_CASE_jamais_la_table_entiere(self):
        """⚠️ Deux personnes qui règlent l'accès en même temps s'effaceraient
        l'une l'autre, et une case oubliée dans l'envoi fermerait un accès que
        personne n'a décidé de fermer."""
        js = _sans_commentaires_js(_lire(JS_ACCES))
        i = js.index("cacc-case")
        corps = js[i:]
        j = corps.index("cases_personne: [{ user_id:")
        envoi = corps[j:j + 160]
        assert "entity_id: eid" in envoi, envoi
        assert "on: el.checked" in envoi, envoi

    def test_la_recherche_ecoute_input_et_pas_change(self):
        js = _sans_commentaires_js(_lire(JS_ACCES))
        i = js.index("$('#cacc-q')")
        corps = js[i:i + 240]
        assert "addEventListener('input'" in corps, corps
        assert "addEventListener('change'" not in corps, corps

    def test_l_ecran_dit_que_NOMMER_restreint(self):
        """Le piège de cet écran : nommer quelqu'un RESTREINT la carto — une
        carto commune sans aucune case cochée est ouverte à tous. Il est
        écrit, dans les deux langues."""
        js = _sans_commentaires_js(_lire(JS_ACCES))
        i = js.index('class="cacc-regle"')
        assert "pers_regle" in js[i:i + 240]
        from Code.translations import TRANSLATIONS
        for lang, mot in (("fr", "RESTREINT"), ("en", "RESTRICTS")):
            v = TRANSLATIONS[lang].get("map.acces_pers_regle")
            assert v and mot in v, (lang, v)


class TestLesDeuxLangues:

    CLES = ["map.err_cree_reserve", "carte.err_palier", "carte.err_sans_mot",
            "carte.err_en_examen", "carte.err_pas_valideur",
            "carte.b_creation_t", "carte.b_soumettre", "carte.b_valider",
            "carte.b_renvoyer", "carte.b_attente_1", "carte.b_attente_n",
            "carte.b_manque_d", "carte.b_retour_t", "share.nommes_t",
            "share.nommes_warn", "share.nommes_1", "share.nommes_n",
            "share.roles_t"]

    def test_chaque_cle_existe_dans_les_deux_langues(self):
        """⚠️ On lit les DICTIONNAIRES, pas `t()` : une clé absente de
        l'anglais retombe silencieusement sur le français."""
        from Code.translations import TRANSLATIONS
        for cle in self.CLES:
            for lang in ("fr", "en"):
                assert cle in TRANSLATIONS[lang], "%s absente de %s" % (cle, lang)
            assert TRANSLATIONS["en"][cle] != TRANSLATIONS["fr"][cle], cle

    def test_le_pluriel_a_ses_deux_formes(self):
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert "{n}" not in TRANSLATIONS[lang]["carte.b_attente_1"]
            assert "{n}" in TRANSLATIONS[lang]["carte.b_attente_n"]
            assert "{n}" not in TRANSLATIONS[lang]["share.nommes_1"]
            assert "{n}" in TRANSLATIONS[lang]["share.nommes_n"]

    def test_aucune_cle_n_est_assemblee_dans_les_gabarits(self):
        """⚠️ Une clé construite échappe au contrôle de couverture, et le jour
        où un cas s'ajoute sa phrase s'afficherait en clair."""
        for g in (HTML_MAP, HTML_ACCES):
            s = _sans_commentaires_html(_lire(g))
            assert not re.search(r"t\('carte\.[a-z_]*'\s*[~+]", s), g
            assert not re.search(r"t\('map\.acces_[a-z_]*'\s*[~+]", s), g


# ═══════════════════════════════════════════════════════════════════════════
#  ⑦ Les trois phrases inutiles, retirées le 06/12
# ═══════════════════════════════════════════════════════════════════════════

class TestLesPhrasesInutilesSontParties:
    """« Tu peux encore supprimer toutes ces petites phrases qui sont
    inutiles. » Les trois décrivaient ce que l'écran montre déjà."""

    CLES = ("carte.cf_d", "carte.cf_qui_d", "carte.cf_mot_d")

    def test_les_trois_cles_ont_quitte_le_catalogue(self):
        """⚠️ Une clé qu'on retire SANS son lecteur s'affiche TELLE QUELLE à
        l'écran, sans rien lever : les deux partent ensemble."""
        from Code.translations import TRANSLATIONS
        for cle in self.CLES:
            for lang in ("fr", "en"):
                assert cle not in TRANSLATIONS[lang], "%s survit en %s" % (cle, lang)

    def test_aucun_gabarit_ne_les_lit_plus(self):
        """⚠️ On vise la clé CITÉE, apostrophes comprises : « carte.cf_d » est
        une SOUS-CHAÎNE de « carte.cf_deja », qui vit toujours dans ce gabarit.
        Ce cliquet est tombé dessus avant d'être écrit juste."""
        g = _lire("Code/routes/templates/carto_confier_modal.html")
        for cle in self.CLES:
            assert "'%s'" % cle not in g, cle

    def test_les_deux_classes_mortes_sont_parties_avec_elles(self):
        """⚠️ `.cfc-sub` et `.cfc-hint` n'avaient pas d'autre porteur : une
        règle que plus rien ne vise est une règle qui pourrit."""
        g = _lire("Code/routes/templates/carto_confier_modal.html")
        for classe in ("cfc-sub", "cfc-hint"):
            assert classe not in g, classe


# ═══════════════════════════════════════════════════════════════════════════
#  ⑧ Ce que la carte PORTE : quatre chiffres
# ═══════════════════════════════════════════════════════════════════════════

class TestLesQuatreChiffres:
    """« Pour remplir la section ce serait bien d'avoir des infos sur la carto,
    genre le nombre d'activités, de tâches — un peu de statistiques — car elle
    fait quand même très vide. »"""

    def test_elle_rend_les_quatre_chiffres(self, app, scene):
        from Code.carto_validation import statistiques
        c = _cli(app, scene["coord"])
        _dessiner(c, scene["entite"])
        with app.app_context():
            from Code.models.models import Entity
            st = statistiques(db.session.get(Entity, scene["entite"]))
        assert st["activites"] == 1
        assert st["bandes"] == 1
        assert st["connexions"] == 0
        assert st["taches"] == 0

    def test_les_activites_sont_le_MEME_compte_que_le_tiroir(self, app, scene):
        """⚠️ Deux chiffres pour « les activités » sur le même écran, à vingt
        centimètres l'un de l'autre, se liraient comme un défaut. Le tiroir
        compte `Activities.query.filter_by(entity_id=…)` : la tuile aussi."""
        from Code.carto_validation import statistiques
        from Code.models.models import Activities, Entity
        c = _cli(app, scene["coord"])
        _dessiner(c, scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            tiroir = Activities.query.filter_by(entity_id=e.id).count()
            assert statistiques(e)["activites"] == tiroir

    def test_un_diagramme_ILLISIBLE_rend_None_jamais_zero(self, app, scene):
        """⚠️ « On ne sait pas » et « il n'y en a aucune » ne se corrigent pas
        de la même façon — c'est la règle NULL ≠ 0 de toute l'application."""
        from Code.carto_validation import statistiques
        from Code.models.models import Entity
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.optiqcarto_data = "ceci n'est pas du JSON"
            db.session.commit()
            assert statistiques(e)["bandes"] is None

    def test_une_bande_SANS_libelle_ne_compte_pas(self, app, scene):
        """Elle ne produit aucun rôle (`_sync_carto_to_db` la saute) : elle
        n'est une bande pour rien ni personne."""
        import json
        from Code.carto_validation import statistiques
        from Code.models.models import Entity
        d = dict(DIAGRAMME)
        d["bands"] = [{"id": 1, "label": "Client", "height": 300},
                      {"id": 2, "label": "   ", "height": 300}]
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.optiqcarto_data = json.dumps(d)
            db.session.commit()
            assert statistiques(e)["bandes"] == 1

    def test_le_palier_RECOIT_le_compte_au_lieu_de_le_refaire(self, app, scene):
        """⚠️ Une grandeur, une requête. Deux comptes de la même chose
        finissent par afficher deux chiffres."""
        from Code.carto_validation import palier
        from Code.models.models import Entity
        c = _cli(app, scene["coord"])
        _dessiner(c, scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            # un compte volontairement FAUX : s'il est reçu, il ressort tel quel
            assert palier(e, {"activites": 77})["n_activites"] == 77

    def test_les_taches_sont_cadrees_par_un_JOIN_pas_par_un_IN(self, app, scene):
        """⚠️ Une carto du pilote porte 601 activités, et SQLite borne le
        nombre de paramètres liés. On compte les paramètres, pas le mot."""
        from sqlalchemy import event
        from Code.carto_validation import statistiques
        from Code.models.models import Activities, Entity
        c = _cli(app, scene["coord"])
        _dessiner(c, scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            for i in range(12):
                db.session.add(Activities(name="Act %d" % i, entity_id=e.id))
            db.session.commit()
            vues = []

            def espion(conn, cur, sql, params, ctx, many):
                if "tasks" in (sql or "").lower():
                    vues.append(len(params or ()))

            event.listen(db.engine, "before_cursor_execute", espion)
            try:
                statistiques(e)
            finally:
                event.remove(db.engine, "before_cursor_execute", espion)
            assert vues, "aucune requête sur les tâches"
            assert max(vues) <= 2, (
                "la requête des tâches porte %d paramètres : elle liste des "
                "identifiants d'activités au lieu de joindre l'entité" % max(vues))

    def test_le_gabarit_rend_les_quatre_tuiles(self):
        g = _sans_commentaires_html(_lire(HTML_MAP))
        # ⚠️ L'attribut ENTIER : « cva-stats » est une sous-chaîne de
        # « cva-stats-off », et ce cliquet est resté vert sur un renommage.
        assert 'class="cva-stats"' in g
        for cle in ("carte.st_activite", "carte.st_bande",
                    "carte.st_connexion", "carte.st_tache"):
            assert "t('%s')" % cle in g, cle
            assert "t('%ss')" % cle in g, cle + "s"

    def test_la_tuile_a_son_SINGULIER_et_son_pluriel(self):
        """⚠️ « 1 activités » est une faute, et la règle du singulier n'est
        pas la même d'une langue à l'autre."""
        from Code.translations import TRANSLATIONS
        for base in ("carte.st_activite", "carte.st_bande",
                     "carte.st_connexion", "carte.st_tache"):
            for lang in ("fr", "en"):
                un, plus = TRANSLATIONS[lang][base], TRANSLATIONS[lang][base + "s"]
                assert un and plus and un != plus, (base, lang)

    def test_une_bande_INCONNUE_n_est_pas_rendue(self):
        """NULL n'est pas zéro, à l'écran comme au serveur."""
        g = _sans_commentaires_html(_lire(HTML_MAP))
        assert "is not none" in g.lower(), (
            "la boucle des tuiles doit sauter un chiffre inconnu")


# ═══════════════════════════════════════════════════════════════════════════
#  ⑨ La validation s'ANNONCE, et la pastille la montre
# ═══════════════════════════════════════════════════════════════════════════

def _validee(app, scene):
    """Carte confiée au champion, dessinée, soumise, puis validée."""
    _soumise(app, scene)
    _cli(app, scene["coord"]).post(
        "/cartography/api/carto/%d/valider" % scene["entite"],
        json={"retour": "Bien vu."})


class TestLaValidationSAnnonce:

    def test_le_champion_la_voit_dans_son_bandeau(self, app, scene):
        """⚠️⚠️ Sans cela une validation est INVISIBLE : `etat()` éteint le
        bandeau dès qu'elle est validée, et la section est repliée depuis la
        soumission. Il n'y a nulle part où l'apprendre."""
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        _validee(app, scene)
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            st = etat(e, db.session.get(User, scene["champ"]))
        assert st["actif"] is True
        assert st["visage"] == "valide"
        assert st["nouveau"] is True

    def test_celui_qui_valide_ne_s_annonce_RIEN_a_lui_meme(self, app, scene):
        """⚠️⚠️ On lui a CONFIÉ la carte, puis il la valide : sa ligne d'accès
        est donc ANTÉRIEURE à la décision, et la borne « arrivé après » ne le
        protège pas. Seul le marquage sur place l'empêche de se voir annoncer
        ce qu'il vient lui-même de décider.

        ⚠️ Le décor vérifie cette antériorité : sans elle le cliquet passerait
        au vert en s'arrêtant à l'autre garde, sans rien éprouver de celle-ci.
        """
        from Code.carto_validation import etat
        from Code.models.models import Entity, EntityUserAccess, User
        _confier(app, scene["entite"], scene["coord"])
        c = _cli(app, scene["coord"])
        _dessiner(c, scene["entite"])
        r = c.post("/cartography/api/carto/%d/valider" % scene["entite"],
                   json={})
        assert r.status_code == 200
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            ligne = EntityUserAccess.query.filter_by(
                entity_id=e.id, user_id=scene["coord"]).one()
            assert ligne.created_at <= e.carto_le, (
                "la ligne doit précéder la décision, sinon c'est l'autre "
                "garde qui répond et ce cas n'éprouve rien")
            st = etat(e, db.session.get(User, scene["coord"]))
        assert st["actif"] is False

    def test_on_n_annonce_PAS_a_qui_arrive_APRES_la_decision(self, app, scene):
        """⚠️ Confier une carto DÉJÀ validée (page Partage, matrice d'accès)
        annoncerait sinon une validation qui ne concerne pas la personne."""
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        _validee(app, scene)
        _confier(app, scene["entite"], scene["autre"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            st = etat(e, db.session.get(User, scene["autre"]))
        assert st["actif"] is False

    def test_une_carto_validee_SANS_ligne_d_acces_n_annonce_rien(self, app, scene):
        """C'est le cas de toutes les cartos d'avant : aucune reprise à jouer,
        et une instance qui prend ce code ne bouge pas d'un pixel."""
        from Code.carto_validation import ETAT_VALIDE, etat
        from Code.models.models import Entity, EntityUserAccess, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.carto_etat = ETAT_VALIDE
            EntityUserAccess.query.filter_by(entity_id=e.id).delete()
            db.session.commit()
            st = etat(e, db.session.get(User, scene["champ"]))
        assert st["actif"] is False

    def test_compris_eteint_le_bandeau_pour_de_bon(self, app, scene):
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        _validee(app, scene)
        c = _cli(app, scene["champ"])
        r = c.post("/cartography/api/carto/%d/validation/vue" % scene["entite"])
        assert r.status_code == 200
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert etat(e, db.session.get(User, scene["champ"]))["actif"] is False

    def test_la_route_refuse_une_carto_qu_on_ne_peut_pas_ouvrir(self, app, scene):
        """⚠️ L'identifiant vient du navigateur : il n'est pas un droit."""
        _validee(app, scene)
        r = _cli(app, scene["user"]).post(
            "/cartography/api/carto/%d/validation/vue" % scene["entite"])
        assert r.status_code in (403, 404)


class TestLaPastilleDeNouveaute:
    """« Il serait bon d'avoir une pastille rouge sur le bouton marron pour
    mentionner un changement, car comme par défaut la section est pliée on ne
    verra pas bien. »"""

    def test_une_decision_qui_m_attend_allume_la_pastille(self, app, scene):
        """⚠️ Le cas que la demande a mis au jour : la section est repliée par
        défaut une fois la carte SOUMISE — y compris pour le coordinateur, à
        qui elle cache justement les deux boutons de sa décision."""
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        _soumise(app, scene)
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            st = etat(e, db.session.get(User, scene["coord"]))
        assert st["visage"] == "examen"
        assert st["nouveau"] is True

    def test_une_creation_ordinaire_ne_l_allume_PAS(self, app, scene):
        """Allumée sur tout, elle crierait sur une section déjà dépliée."""
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        _confier(app, scene["entite"], scene["champ"])
        _dessiner(_cli(app, scene["champ"]), scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            st = etat(e, db.session.get(User, scene["champ"]))
        assert st["nouveau"] is False

    def test_le_gabarit_porte_la_pastille_MASQUEE_et_le_drapeau(self):
        g = _sans_commentaires_html(_lire(HTML_MAP))
        assert 'data-neuf="{{ \'1\' if etat_carte.nouveau else \'0\' }}"' in g
        assert 'id="cva-pastille"' in g
        assert 'class="cva-pastille" id="cva-pastille" hidden' in g

    def test_elle_tient_DANS_le_disque(self):
        """⚠️⚠️ `.cva-rond` est en `overflow: hidden` + `border-radius: 50%` —
        ce que le verre liquide exige. Une pastille au coin supérieur droit
        tomberait HORS du disque et serait rognée net. On rejoue la géométrie
        plutôt que d'épingler une valeur."""
        import math
        import re as _re
        css = _sans_commentaires_css(_lire(CSS_MAP))
        assert _declare(css, ".cva-rond", "overflow"), (
            "si le disque cessait de rogner, cette contrainte tomberait")
        corps = _re.search(r"(?m)^\.cva-pastille\s*\{([^}]*)\}", css)
        assert corps, ".cva-pastille introuvable"
        b = corps.group(1)
        assert "left: 50%" in b and "translateX(-50%)" in b, (
            "centrée en haut : c'est ce qui la fait tenir dans le disque")
        haut = float(_re.search(r"top:\s*([\d.]+)px", b).group(1))
        cote = float(_re.search(r"width:\s*([\d.]+)px", b).group(1))
        rayon = 26.0                      # `--cs-rond` vaut 52 px
        pire = math.hypot(cote / 2.0, rayon - haut)
        assert pire <= rayon, (
            "le coin le plus lointain est à %.1f px du centre pour un rayon "
            "de %.1f : la pastille serait rognée" % (pire, rayon))

    def test_le_JS_change_le_LIBELLE_du_bouton(self):
        """⚠️ Un point n'a rien à dire tout seul : sans le libellé, la
        nouveauté n'existe que pour l'œil."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        assert "aria-label" in js and "T('neuf')" in js

    def test_deplier_MARQUE_vu(self):
        """Une fois la section ouverte, la pastille ne revient plus — mais un
        état NEUF rallume, parce que c'est une information qu'on n'a pas vue."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        corps = js.split("function deplier(")[1].split("\n  function ")[0]
        assert "marquerVu()" in corps
        assert "bandeau.dataset.etat" in js.split("function cleNeuf(")[1][:260]

    def test_la_pastille_RESTE_sous_prefers_reduced_motion(self):
        """Elle porte l'information ; seul son battement s'arrête."""
        css = _sans_commentaires_css(_lire(CSS_MAP))
        bloc = [b for b in css.split("@media (prefers-reduced-motion: reduce)")
                if ".cva-rond.est-neuf" in b[:400]]
        assert bloc, "bloc introuvable"
        b = bloc[0][:600]
        assert ".cva-pastille { animation: none; }" in b
        assert "display: none" not in b.split(".cva-pastille")[1][:60]
