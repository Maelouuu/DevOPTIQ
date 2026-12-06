# -*- coding: utf-8 -*-
"""CONFIER la carte : le geste qui manquait, et les quatre visages du bandeau.

Demandé le 2026-12-06 :

    « lorsqu'il la nomme et appuie sur créer, il ne doit pas aller dans
    l'outil automatiquement ; à la place on doit afficher une pop up qui
    demande à qui on souhaite partager la carto créée, si l'on souhaite y
    accompagner un message. On valide et cela envoie au(x) champion(s)
    concerné(s) la nouvelle entité ainsi que le message du coordinateur. Le
    champion doit être notifié de cela ; lorsqu'il active l'entité pour la
    première fois le message de celui qui a transféré la carto apparaît, on
    peut le fermer et commencer à créer la carto.
    Et oui car actuellement, lorsqu'un coordinateur crée une entité il doit
    créer une carto avant de pouvoir la transmettre, hors c'est au champion
    de la créer pas au coordinateur, cette restriction n'est pas bonne. »

⚠️⚠️ LE DÉFAUT DE FOND, mesuré avant de le corriger : pour le PROPRIÉTAIRE
d'une entité neuve, `je_valide` est vrai, donc le bandeau affichait
« Valider » ÉTEINT avec « Il faut une carte avant de la soumettre ». Le
bandeau n'avait aucun visage pour « je possède cette carte et j'attends que
quelqu'un la dessine », et rien nulle part ne proposait de la confier. D'où
la seule lecture possible : « je dois créer une carto avant de pouvoir la
transmettre ».

⚠️ Ce n'est NI le socle (`test_169`, les fiches), NI la validation
(`test_192`, le circuit création → soumission → validation). Celui-ci porte
sur le geste d'AVANT : à qui la carte est confiée, et avec quel mot.
"""
import io
import os
import re

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HTML_MAP = "Code/routes/templates/activities_map.html"
HTML_CONFIER = "Code/routes/templates/carto_confier_modal.html"
HTML_CONSIGNE = "Code/routes/templates/carto_consigne_popup.html"
JS_MAP = "static/js/activities_map.js"
JS_VALID = "static/js/carto_validation.js"

DIAGRAMME = {
    "shapes": [{"id": "s1", "label": "Une activité", "x": 0, "y": 0,
                "w": 120, "h": 60, "type": "process", "band": 1}],
    "connections": [], "groups": [],
    "bands": [{"id": 1, "label": "Client", "height": 300, "color": "#eee"}],
}


def _lire(chemin):
    p = os.path.join(RACINE, chemin)
    if not os.path.isfile(p):
        pytest.skip("absent de l'arbre d'image : %s" % chemin)
    return io.open(p, encoding="utf-8").read()


def _sans_commentaires_js(js):
    """⚠️ Un cliquet qui cherche une chaîne s'attrape sur le COMMENTAIRE qui
    l'explique : il CITE forcément ce qu'il interdit. Seizième occurrence."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def _sans_commentaires_html(h):
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    return re.sub(r"\{#.*?#\}", "", h, flags=re.S)


# ═══════════════════════════════════════════════════════════════════════════
#  Le décor : un coordinateur propriétaire, deux champions, un user
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def scene(app):
    """⚠️ SES comptes et SON entité à chaque appel : écrire dans le décor
    commun s'équilibre peut-être à la ligne près, mais l'entité ACTIVE ne
    revient pas toute seule — et le défaut se lit trois fichiers plus loin."""
    from Code import security
    from Code.models.models import Entity, User
    marque = "t194-%d" % (abs(hash(os.urandom(8))) % 10 ** 7)
    ids = {"marque": marque}
    with app.app_context():
        for cle, statut in (("coord", "coordinateur"), ("champ", "champion"),
                            ("autre", "champion"), ("user", "user"),
                            ("admin", "administrateur")):
            u = User(email="%s-%s@t194.local" % (cle, marque),
                     password=security.hash_password("x"),
                     first_name=cle.title(), last_name="T194", status=statut)
            db.session.add(u)
            db.session.flush()
            ids[cle] = u.id
        e = Entity(name="Carte %s" % marque, owner_id=ids["coord"])
        db.session.add(e)
        db.session.commit()
        ids["entite"] = e.id
    yield ids
    with app.app_context():
        from Code.models.models import (Activities, Data, EntityUserAccess,
                                        Link, Role, Task, User as U, Entity as E)
        EntityUserAccess.query.filter_by(entity_id=ids["entite"]).delete()
        Link.query.filter_by(entity_id=ids["entite"]).delete()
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
        ent = db.session.get(E, ids["entite"])
        if ent is not None:
            db.session.delete(ent)
        for cle in ("coord", "champ", "autre", "user", "admin"):
            u = db.session.get(U, ids[cle])
            if u is not None:
                db.session.delete(u)
        db.session.commit()


def _cli(app, uid):
    """⚠️ Un client PROPRE par compte : `client` et `auth_client` sont le MÊME
    objet en portée session, et poser son identité dessus déconnecterait les
    fichiers suivants."""
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
        s["user_email"] = "x"
    return c


def _dessine(app, eid):
    """Pose un vrai diagramme : une carte existe, le palier est franchi."""
    import json
    from Code.models.models import Entity
    from Code.routes.cartography_editor import _sync_carto_to_db
    with app.app_context():
        e = db.session.get(Entity, eid)
        e.optiqcarto_data = json.dumps(DIAGRAMME)
        db.session.commit()
        _sync_carto_to_db(e, DIAGRAMME)
        db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  1 · La création n'ouvre PLUS l'éditeur
# ═══════════════════════════════════════════════════════════════════════════

class TestLaCreationDemandeAQui:

    def test_elle_ne_mene_plus_a_l_editeur(self, app, scene):
        """⚠️⚠️ Jeté dans l'éditeur, le coordinateur en déduisait que la carte
        était à lui de dessiner — or c'est au champion de la faire."""
        c = _cli(app, scene["coord"])
        r = c.post("/activities/api/entities",
                   json={"name": "Neuve %s" % scene["marque"]})
        assert r.status_code == 200
        d = r.get_json()
        assert d.get("redirect_url") is None, (
            "la création mène encore à l'éditeur")
        assert d.get("confier") is True, (
            "elle doit demander à qui la carte est confiée")
        with app.app_context():
            from Code.models.models import Entity
            e = db.session.get(Entity, d["entity"]["id"])
            db.session.delete(e)
            db.session.commit()

    def test_qui_ne_peut_PAS_confier_part_dans_l_editeur(self, app, scene):
        """⚠️ Une entreprise peut ouvrir `cree_cartos` au champion sans lui
        ouvrir `manage_acces` : celui-là n'a personne à qui confier la carte,
        on le mène donc à l'éditeur, comme avant."""
        import Code.routes.activities_map as m
        vrai = m.can_create_cartos if hasattr(m, "can_create_cartos") else None
        from Code import carto_access
        garde = carto_access.can_manage_access
        from Code import permissions
        garde2 = permissions.can_create_cartos
        try:
            carto_access.can_manage_access = lambda *a, **k: False
            permissions.can_create_cartos = lambda *a, **k: True
            c = _cli(app, scene["champ"])
            r = c.post("/activities/api/entities",
                       json={"name": "Sans acces %s" % scene["marque"]})
            d = r.get_json()
            assert d.get("confier") is False
            assert d.get("redirect_url") == "/cartography/editor"
        finally:
            carto_access.can_manage_access = garde
            permissions.can_create_cartos = garde2
            _ = vrai
        with app.app_context():
            from Code.models.models import Entity
            e = db.session.get(Entity, d["entity"]["id"])
            if e is not None:
                db.session.delete(e)
                db.session.commit()

    def test_createEntity_n_est_definie_QU_UNE_fois(self):
        """⚠️⚠️ Elle l'était DEUX fois dans le même fichier, identiques au
        caractère près et au même niveau : la seconde gagne, la première est
        morte — et j'ai failli corriger la mauvaise. Même famille que
        `tools.js` qui redéfinissait `showToolForm` de `tasks.js`."""
        js = _lire(JS_MAP)
        n = len(re.findall(r"^async function createEntity", js, re.M))
        assert n == 1, "createEntity est définie %d fois" % n


# ═══════════════════════════════════════════════════════════════════════════
#  2 · À qui la carte peut être confiée
# ═══════════════════════════════════════════════════════════════════════════

class TestAQuiOnPeutLaConfier:

    def test_seuls_ceux_qui_peuvent_la_DESSINER(self, app, scene):
        """⚠️⚠️ `can_edit` n'ouvre le crayon, pendant la création, qu'à un
        compte nommé QUI A `propose_carto`. Offrir un `user` lui donnerait
        l'accès sans le crayon — le coordinateur attendrait une carto que
        l'autre ne peut pas faire."""
        c = _cli(app, scene["coord"])
        r = c.get("/cartography/api/carto/%s/confiables" % scene["entite"])
        assert r.status_code == 200
        ids = {x["id"] for x in r.get_json()["comptes"]}
        assert scene["champ"] in ids
        assert scene["user"] not in ids, (
            "un compte qui ne peut pas dessiner ne doit pas être offert")

    def test_l_acteur_ne_s_offre_pas_a_lui_meme(self, app, scene):
        """Se confier la carte à soi-même, c'est « je la dessine » — et
        l'écran a un bouton pour ça."""
        c = _cli(app, scene["coord"])
        ids = {x["id"] for x in
               c.get("/cartography/api/carto/%s/confiables"
                     % scene["entite"]).get_json()["comptes"]}
        assert scene["coord"] not in ids

    def test_le_cout_ne_grandit_pas_avec_l_effectif(self, app, scene):
        """⚠️ La règle de ce dépôt pour toute liste de comptes. Le tableau des
        compétences de la page RH a déjà coûté deux minutes et demie pour
        l'avoir oubliée.

        ⚠️ Ce qui rend le coût fixe est que `a_le_droit` lit les réglages par
        `db.session.get()` sur une clé primaire : la carte d'identité de
        SQLAlchemy ne fait qu'UN aller en base par session.
        """
        from sqlalchemy import event
        from Code import security
        from Code.carto_validation import confiables
        from Code.models.models import Entity, User

        def compter(fonction):
            vues = []
            with app.app_context():
                moteur = db.engine

                def espion(conn, cur, sql, params, ctx, many):
                    vues.append(sql)

                event.listen(moteur, "before_cursor_execute", espion)
                try:
                    fonction()
                finally:
                    event.remove(moteur, "before_cursor_execute", espion)
            return len(vues)

        def lire():
            e = db.session.get(Entity, scene["entite"])
            u = db.session.get(User, scene["coord"])
            db.session.expire_all()
            confiables(e, u)

        avant = compter(lire)
        neufs = []
        with app.app_context():
            for i in range(8):
                u = User(email="bulk%d-%s@t194.local" % (i, scene["marque"]),
                         password=security.hash_password("x"),
                         first_name="B%d" % i, last_name="T194",
                         status="champion")
                db.session.add(u)
                db.session.flush()
                neufs.append(u.id)
            db.session.commit()
        try:
            apres = compter(lire)
            assert apres == avant, (
                "huit comptes de plus coûtent %d requêtes de plus"
                % (apres - avant))
        finally:
            with app.app_context():
                for uid in neufs:
                    u = db.session.get(User, uid)
                    if u is not None:
                        db.session.delete(u)
                db.session.commit()

    def test_qui_ne_confie_pas_recoit_403(self, app, scene):
        """⚠️ Le champion VOIT la carto une fois confiée : son refus doit dire
        pourquoi (403 `pas_confieur`), pas « entité introuvable »."""
        from Code.carto_validation import confier
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]), [scene["champ"]], "x")
        c = _cli(app, scene["champ"])
        r = c.get("/cartography/api/carto/%s/confiables" % scene["entite"])
        assert r.status_code == 403
        assert r.get_json()["code"] == "pas_confieur"


# ═══════════════════════════════════════════════════════════════════════════
#  3 · Confier : l'accès ET le mot, en une transaction
# ═══════════════════════════════════════════════════════════════════════════

class TestConfier:

    def test_l_acces_et_le_mot_partent_ENSEMBLE(self, app, scene):
        c = _cli(app, scene["coord"])
        r = c.post("/cartography/api/carto/%s/confier" % scene["entite"],
                   json={"user_ids": [scene["champ"]],
                         "consigne": "Couvre les achats de bout en bout."})
        assert r.status_code == 200
        with app.app_context():
            from Code.carto_access import entity_user_ids
            from Code.models.models import Entity
            e = db.session.get(Entity, scene["entite"])
            assert scene["champ"] in entity_user_ids(e.id)
            assert e.carto_consigne == "Couvre les achats de bout en bout."
            assert e.carto_consigne_par_id == scene["coord"]
            assert e.carto_consigne_le is not None

    def test_un_compte_qui_ne_dessine_pas_est_REFUSE(self, app, scene):
        """⚠️ On refuse au lieu d'accorder un accès sans le crayon."""
        c = _cli(app, scene["coord"])
        r = c.post("/cartography/api/carto/%s/confier" % scene["entite"],
                   json={"user_ids": [scene["user"]]})
        assert r.status_code == 409
        assert r.get_json()["code"] == "pas_dessinateur"
        with app.app_context():
            from Code.carto_access import entity_user_ids
            assert not entity_user_ids(scene["entite"]), (
                "rien ne doit avoir été écrit")

    def test_personne_est_REFUSE(self, app, scene):
        c = _cli(app, scene["coord"])
        r = c.post("/cartography/api/carto/%s/confier" % scene["entite"],
                   json={"user_ids": []})
        assert r.status_code == 409
        assert r.get_json()["code"] == "sans_personne"

    def test_hors_creation_c_est_la_page_Partage(self, app, scene):
        """⚠️ Une carto soumise est figée ; une carto validée se règle depuis
        la page Partage, où l'accent est sur qui l'OUVRE, pas qui la dessine."""
        from Code.carto_validation import ETAT_VALIDE
        from Code.models.models import Entity
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.carto_etat = ETAT_VALIDE
            db.session.commit()
        c = _cli(app, scene["coord"])
        r = c.post("/cartography/api/carto/%s/confier" % scene["entite"],
                   json={"user_ids": [scene["champ"]]})
        assert r.status_code == 403
        assert r.get_json()["code"] == "pas_confieur"

    def test_le_mot_qui_CHANGE_se_remontre_a_tout_le_monde(self, app, scene):
        """⚠️⚠️ Y compris à qui avait déjà lu : le mot a changé, et c'est le
        NOUVEAU qu'il doit voir. Un « vue » gardé ferait disparaître la
        consigne pour celui qui en a le plus besoin — celui qui a commencé."""
        from Code.carto_validation import (confier, consigne_pour,
                                           marquer_consigne_vue)
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            coord = db.session.get(User, scene["coord"])
            champ = db.session.get(User, scene["champ"])
            confier(e, coord, [scene["champ"]], "premier mot")
            marquer_consigne_vue(e, champ)
            assert consigne_pour(e, champ) is None
            confier(e, coord, [scene["champ"]], "SECOND mot")
            lu = consigne_pour(e, champ)
            assert lu and lu["texte"] == "SECOND mot", (
                "le nouveau mot doit se remontrer")


# ═══════════════════════════════════════════════════════════════════════════
#  4 · La consigne : lue une fois, gardée toujours
# ═══════════════════════════════════════════════════════════════════════════

class TestLaConsigne:

    def test_elle_ne_va_QU_a_qui_ne_l_a_pas_lue(self, app, scene):
        from Code.carto_validation import confier
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]),
                    [scene["champ"]], "mes instructions")
        c = _cli(app, scene["champ"])
        d = c.get("/cartography/api/carto/%s/consigne"
                  % scene["entite"]).get_json()
        assert d["consigne"]["texte"] == "mes instructions"
        assert c.post("/cartography/api/carto/%s/consigne/vue"
                      % scene["entite"]).status_code == 200
        d = c.get("/cartography/api/carto/%s/consigne"
                  % scene["entite"]).get_json()
        assert d["consigne"] is None, "elle ne doit plus se rouvrir"

    def test_le_BANDEAU_la_garde_apres_Compris(self, app, scene):
        """⚠️ Sinon le mot du coordinateur — ses instructions — est perdu au
        premier clic. La fenêtre se ferme, elle n'efface rien."""
        from Code.carto_validation import confier, etat
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            champ = db.session.get(User, scene["champ"])
            confier(e, db.session.get(User, scene["coord"]),
                    [scene["champ"]], "le mot")
            from Code.carto_validation import marquer_consigne_vue
            marquer_consigne_vue(e, champ)
            x = etat(e, champ)
            assert x["consigne"] and x["consigne"]["texte"] == "le mot"

    def test_rien_a_lire_rend_200_pas_404(self, app, scene):
        """« Il n'y a rien à lire » est une réponse, pas une erreur : la page
        Carte l'appelle à chaque ouverture."""
        c = _cli(app, scene["coord"])
        r = c.get("/cartography/api/carto/%s/consigne" % scene["entite"])
        assert r.status_code == 200
        assert r.get_json()["consigne"] is None

    def test_TROIS_mots_qui_ne_se_melangent_pas(self):
        """⚠️⚠️ La consigne au DÉPART, le message à la SOUMISSION, le retour au
        REFUS. Les réunir ferait lire une note de soumission comme une
        consigne de départ."""
        from Code.models.models import Entity
        cols = {c.name for c in Entity.__table__.columns}
        for nom in ("carto_consigne", "carto_message", "carto_retour"):
            assert nom in cols, "%s manque" % nom

    def test_aucune_reprise_a_jouer(self):
        """⚠️ Les quatre colonnes valent NULL, et NULL veut dire « pas de
        consigne » / « pas encore lue » : une instance qui prend ce code ne
        bouge pas tant qu'on n'a rien confié. C'est l'inverse de
        `carto_etat`, dont le défaut est un ÉTAT et qui a EXIGÉ une reprise."""
        from Code.models.models import Entity, EntityUserAccess
        for modele, nom in ((Entity, "carto_consigne"),
                            (Entity, "carto_consigne_par_id"),
                            (Entity, "carto_consigne_le"),
                            (EntityUserAccess, "consigne_vue_le")):
            col = modele.__table__.columns[nom]
            assert col.nullable, "%s doit accepter NULL" % nom
            assert col.default is None and col.server_default is None, (
                "%s ne doit porter AUCUN défaut : un défaut non nul "
                "exigerait une reprise" % nom)


# ═══════════════════════════════════════════════════════════════════════════
#  5 · Les quatre visages du bandeau — le défaut de fond
# ═══════════════════════════════════════════════════════════════════════════

class TestLesQuatreVisages:

    def test_sans_personne_le_visage_est_CONFIER(self, app, scene):
        from Code.carto_validation import etat
        from Code.models.models import Entity, User
        with app.app_context():
            x = etat(db.session.get(Entity, scene["entite"]),
                     db.session.get(User, scene["coord"]))
            assert x["visage"] == "confier"
            assert x["je_confie"] is True

    def test_une_fois_confiee_le_proprietaire_ATTEND(self, app, scene):
        """⚠️⚠️ LE VISAGE QUI MANQUAIT. Sans lui, le propriétaire lisait
        « Valider » éteint plus « il faut une carte » : autrement dit
        « dessine-la toi-même », l'inverse de ce que le produit dit."""
        from Code.carto_validation import confier, etat
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            confier(e, db.session.get(User, scene["coord"]),
                    [scene["champ"]], "")
            x = etat(e, db.session.get(User, scene["coord"]))
            assert x["visage"] == "attente"
            assert [d["id"] for d in x["confiee_a"]] == [scene["champ"]]

    def test_celui_a_qui_elle_est_confiee_DESSINE(self, app, scene):
        from Code.carto_validation import confier, etat
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            confier(e, db.session.get(User, scene["coord"]),
                    [scene["champ"]], "")
            x = etat(e, db.session.get(User, scene["champ"]))
            assert x["visage"] == "dessine"
            assert x["je_dessine"] is True

    def test_le_visage_est_decide_au_SERVEUR(self):
        """⚠️ Un switch au gabarit, un verdict au serveur : deux jeux de
        conditions finiraient par ne plus dire la même chose du même état."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        # ⚠️ On vise le `set`, pas la présence du nom : `etat_carte.visage`
        # figure aussi dans le panneau vide (`j_attends`), et un cliquet qui
        # cherche le nom resterait VERT sur le défaut.
        assert re.search(r"\{%\s*set\s+vis\s*=\s*etat_carte\.visage\s*%\}", h), (
            "le gabarit ne prend pas son visage du serveur")

    def test_ATTENTE_ne_dit_PAS_il_manque_une_carte(self):
        """⚠️⚠️ C'est le reproche, mot pour mot. « Il manque encore une
        carte » ne s'adresse qu'à CELUI QUI LA DESSINE ; dit au coordinateur
        qui attend, c'est une consigne de travail qui n'est pas la sienne."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index("cva-manque")
        # la garde la plus proche AVANT le paragraphe
        avant = h[max(0, i - 400):i]
        assert "vis == 'dessine'" in avant, (
            "« il manque une carte » n'est pas réservé à celui qui dessine")

    def test_ATTENTE_n_offre_PAS_un_Valider_eteint(self):
        """⚠️ Un bouton éteint qui dit « il faut une carte » à celui qui ne la
        dessine pas est exactement ce qu'on vient de corriger : « Valider » ne
        paraît que si la carte EXISTE."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        bloc = h[h.index("vis in ('confier', 'attente')"):
                 h.index("elif vis == 'dessine' and etat_carte.je_valide")]
        assert "palier.complet" in bloc, (
            "« Valider » devrait être conditionné au palier")
        assert "disabled" not in bloc, (
            "« Valider » ne doit pas paraître ÉTEINT dans ces deux visages")


# ═══════════════════════════════════════════════════════════════════════════
#  6 · Les deux écrans ne se contredisent plus
# ═══════════════════════════════════════════════════════════════════════════

class TestLesDeuxEcransSAccordent:

    def test_le_panneau_vide_n_invite_plus_a_dessiner(self):
        """⚠️⚠️ Vu sur CAPTURE : le bandeau disait « Vous attendez la carte —
        confiée à Lou Vasseur » et dix centimètres plus bas ce panneau
        invitait le MÊME compte à la créer lui-même."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        bloc = h[h.index("carto-no-carto-card"):
                 h.index("carto-no-carto-card") + 1400]
        # ⚠️ On vise ce dont `j_attends` est TIRÉ, pas sa présence :
        # `{% set j_attends = False %}` passerait un contrôle de forme.
        h2 = _sans_commentaires_html(_lire(HTML_MAP))
        assert re.search(
            r"\{%\s*set\s+j_attends\s*=\s*etat_carte\s+and\s+"
            r"etat_carte\.visage\s*==\s*'attente'\s*%\}", h2), (
            "le panneau vide ne tire pas son état du visage du serveur")
        assert "{% if not j_attends %}" in bloc, (
            "le bouton « Créer la cartographie » reste offert à qui attend")


# ═══════════════════════════════════════════════════════════════════════════
#  7 · Le champion est NOTIFIÉ
# ═══════════════════════════════════════════════════════════════════════════

class TestLaNotification:

    def test_elle_parait_dans_ce_qui_vous_attend(self, app, scene):
        """« le champion doit être notifié de cela ». C'est le canal de
        notification de cette application : un quatrième mécanisme pour la
        même chose finirait par en avoir un qui ne s'allume pas."""
        from Code.bienvenue import attentes
        from Code.carto_validation import confier
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]),
                    [scene["champ"]], "")
            champ = db.session.get(User, scene["champ"])
            cles = {a["cle"] for a in attentes(champ)}
            assert "dessiner" in cles, (
                "la carte confiée ne s'annonce nulle part")

    def test_elle_ne_CHARGE_pas_la_table(self):
        """⚠️ Tout ce qui est dans `attentes()` se paie à CHAQUE page : un
        COUNT indexé, jamais `a_dessiner()`, qui charge les entités."""
        import Code.bienvenue as b
        src = getattr(b.attentes, "__doc__", "") or ""
        _ = src
        import dis
        noms = set()
        for ins in dis.get_instructions(b.attentes):
            if ins.opname in ("LOAD_GLOBAL", "LOAD_ATTR", "IMPORT_FROM",
                              "LOAD_METHOD"):
                noms.add(str(ins.argval))
        assert "a_dessiner" not in noms, (
            "attentes() charge les entités au lieu de les compter")
        assert "count" in noms


# ═══════════════════════════════════════════════════════════════════════════
#  8 · Les deux langues, et les deux portes
# ═══════════════════════════════════════════════════════════════════════════

class TestLesLibelles:

    def test_toutes_les_cles_existent_dans_les_DEUX_langues(self):
        """⚠️ On lit les DICTIONNAIRES, pas `t()` : une clé absente de
        l'anglais retombe silencieusement sur le français, donc un contrôle
        qui passe par `t()` resterait VERT en la retirant."""
        from Code.translations import TRANSLATIONS as T
        lues = set()
        for chemin in (HTML_MAP, HTML_CONFIER, HTML_CONSIGNE):
            lues |= set(re.findall(r"t\('(carte\.[a-z_0-9]+)'\)",
                                   _lire(chemin)))
        assert len(lues) >= 18, "trop peu de clés relevées : %d" % len(lues)
        for cle in sorted(lues):
            assert cle in T["fr"], "%s manque en français" % cle
            assert cle in T["en"], "%s manque en anglais" % cle

    def test_aucune_cle_ASSEMBLEE(self):
        """⚠️ Le contrôle de couverture ne lit pas un `t('carte.' + x)`, et le
        jour où un visage s'ajoute sa phrase s'afficherait en clair."""
        for chemin in (HTML_MAP, HTML_CONFIER, HTML_CONSIGNE):
            h = _sans_commentaires_html(_lire(chemin))
            assert not re.search(r"t\('carte\.[a-z_]*'\s*(~|\+)", h), (
                "%s assemble une clé de traduction" % chemin)

    def test_les_catalogues_passent_par_tojson(self):
        """⚠️ `"{{ t('x') }}"` entre guillemets dans un `<script>` : le
        navigateur ne décode PAS les entités HTML dans un script, et le JS
        reçoit « c&#39;est ». La leçon de `display_list.html`."""
        for chemin in (HTML_CONFIER, HTML_CONSIGNE):
            h = _lire(chemin)
            for m in re.finditer(r"<script\b.*?</script>", h, re.S):
                assert not re.search(r"[\"']\{\{\s*t\(", m.group(0)), (
                    "%s met une traduction entre guillemets dans un script"
                    % chemin)

    def test_les_DEUX_portes_ouvrent_la_MEME_fenetre(self):
        """⚠️ La création d'une entité et le bouton du bandeau. Deux écrans
        pour le même geste finiraient par offrir deux listes de comptes."""
        # ⚠️ L'APPEL, pas le nom : `window.cartoConfier` reste dans le corps
        # du `if` même quand la condition est cassée.
        for chemin in (JS_MAP, JS_VALID):
            js = _sans_commentaires_js(_lire(chemin))
            assert "window.cartoConfier.ouvrir(" in js, (
                "%s n'ouvre pas la fenêtre" % chemin)
            # ⚠️ On COMPTE : le nom paraît deux fois — la garde (la fenêtre
            # n'est rendue que pour qui règle l'accès, un clic muet sinon) et
            # l'appel. Casser la garde en laisse une seule.
            assert js.count("window.cartoConfier") >= 2, (
                "%s appelle la fenêtre sans vérifier qu'elle est là"
                % chemin)
        assert "window.cartoConfier = " in _lire(HTML_CONFIER), (
            "la fenêtre ne s'expose qu'à un seul endroit")

    def test_le_filtre_MASQUE_et_ecoute_input(self):
        """⚠️ Réécrire la liste perdrait les cases déjà cochées ET le curseur
        du champ qu'on tape. ⚠️ Et `change` ne filtrerait rien pendant la
        frappe, sans la moindre erreur pour le dire."""
        js = _sans_commentaires_js(_lire(HTML_CONFIER))
        assert "'input', filtrer" in js, "le filtre n'écoute pas `input`"
        corps = js[js.index("function filtrer("):]
        corps = corps[:corps.index("\n  }")]
        assert "innerHTML" not in corps, "le filtre reconstruit la liste"
        assert "hidden" in corps

    def test_hidden_est_declare_a_la_main(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : une classe d'auteur qui
        pose un `display` l'emporte. Treizième occurrence."""
        h = _lire(HTML_CONFIER)
        assert ".cfc-c[hidden]" in h
        assert ".cfc-vide[hidden]" in h

    def test_la_fenetre_du_champion_ne_s_EMPILE_pas(self):
        """⚠️ La bienvenue, le transfert d'entité et la décision sur une
        proposition passent d'abord."""
        js = _sans_commentaires_js(_lire(HTML_CONSIGNE))
        # ⚠️ On COMPTE : chaque identifiant paraît DEUX fois — la garde
        # `libre()` et la liste que l'observateur surveille. Un `in` trouve la
        # seconde, et le cliquet reste VERT quand la garde perd la première.
        for id_ in ("welcome-popup-overlay", "eso-overlay", "cdp-overlay"):
            assert js.count(id_) == 2, (
                "%s doit être dans la garde ET dans l'observateur (vu %d fois)"
                % (id_, js.count(id_)))
