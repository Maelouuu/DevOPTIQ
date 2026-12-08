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
CSS_CARTO = "static/cartography.css"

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


def _sans_commentaires_css(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _regles(css, selecteur):
    """TOUTES les règles qui portent exactement ce sélecteur.

    ⚠️⚠️ Pas « la dernière » : elle peut vivre dans un `@media`, et un cliquet
    qui ne lit qu'elle accuse une règle qui ne s'applique presque jamais.
    Mesuré dans `test_191` sur `.card-nav`, qui finit par un repli étroit."""
    motif = re.compile(r"(?m)^\s*" + re.escape(selecteur) + r"\s*\{([^}]*)\}")
    trouve = motif.findall(css)
    assert trouve, "règle introuvable : %s" % selecteur
    return trouve


def _declare(css, selecteur, propriete):
    return any(propriete in corps for corps in _regles(css, selecteur))


def _corps_js(js, entete):
    """Le corps de la fonction qui commence par `entete`, bornée sur SON
    accolade. ⚠️ Jamais une fenêtre de n caractères : un commentaire glissé
    dedans déplace tout, et le cliquet lit la fonction d'à côté."""
    i = js.index(entete)
    j = js.index("{", i)
    p, k = 0, j
    while k < len(js):
        if js[k] == "{":
            p += 1
        elif js[k] == "}":
            p -= 1
            if p == 0:
                return js[j:k + 1]
        k += 1
    raise AssertionError("accolade jamais refermée : %s" % entete)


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


# ═══════════════════════════════════════════════════════════════════════════
#  9 · La phrase qu'on demande de RETIRER
# ═══════════════════════════════════════════════════════════════════════════

class TestLaPhraseInutileEstPartie:
    """« Il faut y supprimer : Nothing is official yet. When it is ready,
    send it to your coordinator. »

    ⚠️ Elle redisait ce que le titre (« Cette carte est en création ») et le
    bouton (« Soumettre la carte ») disent déjà."""

    def test_la_cle_a_quitte_les_DEUX_langues(self):
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert "carte.b_creation_d" not in TRANSLATIONS[lang], (
                "la phrase est encore au catalogue en %s" % lang)

    def test_et_plus_aucun_gabarit_ne_la_LIT(self):
        """⚠️ Une clé qu'on retire sans retirer son lecteur s'affiche TELLE
        QUELLE à l'écran, sans rien lever."""
        gab = _lire(HTML_MAP)
        assert "b_creation_d" not in gab, (
            "le gabarit lit encore une clé qui n'existe plus")


# ═══════════════════════════════════════════════════════════════════════════
#  10 · « Soumettre » passe au VERT
# ═══════════════════════════════════════════════════════════════════════════

class TestLeBoutonDeSoumissionEstVERT:
    """« Il faut également faire un bouton soumettre qui passe en vert, c'est
    plus visuel. »

    ⚠️ Le SEUL vert de ce bandeau : c'est le geste qu'on vient faire, et
    l'ambre de la gouvernance ne le distinguait pas des réglages voisins."""

    def test_le_bouton_porte_la_classe_verte(self):
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index('id="cva-soumettre"')
        debut = h.rindex("<button", 0, i)
        assert "cva-b--vert" in h[debut:i], (
            "« Soumettre » n'est pas vert")

    def test_et_le_vert_est_DECLARE(self):
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        corps = " ".join(_regles(css, ".cva-b--vert"))
        assert "linear-gradient" in corps and "#" in corps, (
            "la classe verte ne peint rien")

    def test_lui_SEUL_est_vert_dans_ce_bandeau(self):
        """⚠️ Deux verts côte à côte, c'est aucun geste mis en avant."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        assert h.count("cva-b--vert") == 1, (
            "le vert est posé %d fois : il doit désigner UN geste"
            % h.count("cva-b--vert"))


# ═══════════════════════════════════════════════════════════════════════════
#  11 · La section se REPLIE, et devient un bouton
# ═══════════════════════════════════════════════════════════════════════════

class TestLaSectionSeReplie:
    """« L'affichage du message n'est pas très beau et prend pas mal de
    place ; dans notre cas le message est court mais s'il est long cela
    prendrait encore plus d'espace. Il serait donc bon de mettre une flèche
    en bas de section permettant de réduire la section, et de l'agrandir
    uniquement si l'on a besoin de consulter. Dans l'idéal une animation qui
    retire progressivement la section et la transforme en bouton comme le
    bouton expand the settings, même forme mais marron pas vert, qui vient se
    placer entre le bouton vert et la section à sa gauche. »"""

    def test_la_fleche_est_EN_BAS_de_la_section(self):
        """⚠️ En haut, elle inviterait à fermer avant d'avoir regardé.

        ⚠️ On vise les CLASSES des trois paragraphes : `cva-mot` nomme aussi
        l'id du champ de saisie, qui vit APRÈS la flèche — un cliquet qui
        lirait celui-là passerait au vert la flèche remontée en tête."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index('id="cva-replier"')
        for classe in ('class="cva-consigne"', 'class="cva-retour"',
                       'class="cva-mot"'):
            assert h.index(classe) < i, (
                "la flèche de repli précède %s : elle doit suivre tout ce "
                "qu'on vient lire" % classe)

    def test_le_bouton_marron_vit_HORS_du_pliable_des_reglages(self):
        """⚠️⚠️ Dans `cs-actions`, replier les réglages l'emporterait avec
        eux — et la section serait alors irrécupérable."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index('id="cva-rond"')
        j = h.index('id="cs-actions"')
        assert i < j, (
            "le bouton marron est dans le pliable des réglages")

    def test_il_a_la_MEME_geometrie_que_son_voisin_vert(self):
        """⚠️ Deux disques de tailles différentes côte à côte se liraient
        comme un défaut. Le cliquet compare au lieu d'épingler une taille :
        une valeur épinglée tombe au premier réglage, une égalité survit."""
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        for prop in ("width:", "height:"):
            a = [c for c in _regles(css, ".cva-rond") if prop in c]
            b = [c for c in _regles(css, ".cs-plier") if prop in c]
            assert a and b, "%s n'est pas déclaré des deux côtés" % prop
            assert "--cs-rond" in a[0], (
                "le bouton marron ne lit pas la constante de son voisin")

    def test_il_est_MARRON_et_pas_vert(self):
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        corps = " ".join(_regles(css, ".cva-rond"))
        assert "linear-gradient" in corps, "il ne peint rien"
        # ⚠️ Les verts du voisin ne doivent PAS s'y retrouver : c'est à sa
        # couleur qu'on reconnaît ce qu'il rouvre.
        for vert in ("#34d399", "#15803d", "#4ade80"):
            assert vert not in corps, (
                "le bouton de la section reprend un vert du bouton Soumettre")

    def test_il_est_rendu_MASQUE_et_non_absent(self):
        """⚠️ Un bouton créé à la volée n'aurait ni ses libellés traduits ni
        sa place dans la rangée. Le JS l'allume, il ne le fabrique pas."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index('id="cva-rond"')
        fin = h.index(">", i)
        assert "hidden" in h[i:fin], (
            "le bouton n'est pas rendu masqué")

    def test_son_hidden_est_DECLARE_a_la_main(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : la règle pose un
        `display: grid`, qui l'emporte. Douzième occurrence de ce piège."""
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        assert _declare(css, ".cva-rond", "display: grid")
        assert "cva-rond[hidden]" in css, (
            "le bouton masqué resterait affiché")
        assert "cva[hidden]" in css, (
            "la section masquée ne sortirait pas du flux")

    def test_le_chevron_passe_AU_DESSUS_des_pseudo_elements(self):
        """⚠️ Ils sont positionnés : ils peindraient par-dessus un contenu
        qui ne l'est pas."""
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        corps = " ".join(_regles(css, ".cva-rond > i"))
        assert "z-index" in corps and "position: relative" in corps, (
            "le chevron serait masqué par le verre du bouton")

    def test_la_hauteur_est_MESUREE(self):
        """⚠️⚠️ `height: auto` ne s'anime pas. C'est tout le motif — et c'est
        aussi pourquoi on repose `auto` à la fin : figée à la hauteur d'un
        message, la section couperait celui qu'on allonge."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        corps = _corps_js(js, "function replier(")
        assert "scrollHeight" in corps, (
            "le repli n'anime rien : il faut mesurer la hauteur")
        ouvre = _corps_js(js, "function deplier(")
        assert "scrollHeight" in ouvre
        assert "style.height = ''" in ouvre, (
            "`auto` n'est pas rendu : la section resterait figée")

    def test_elle_est_repliee_par_defaut_une_fois_SOUMISE(self):
        """« Une fois la carto soumise, la section doit être par défaut
        réduite lorsque l'on attend le retour du coordinateur. »"""
        js = _sans_commentaires_js(_lire(JS_VALID))
        corps = _corps_js(js, "function etatDeDepart(")
        assert "'soumis'" in corps or '"soumis"' in corps, (
            "l'état de départ ne regarde pas si la carte est soumise")

    def test_la_cle_de_memoire_porte_l_ETAT(self):
        """⚠️ Un changement d'état est une information NEUVE : le choix
        d'hier ne doit pas la cacher."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        corps = _corps_js(js, "function cleMemoire(")
        assert "dataset.etat" in corps, (
            "la mémoire ne distingue pas les états : replier pendant la "
            "création cacherait le retour du coordinateur")

    def test_chaque_acces_au_stockage_est_garde(self):
        """⚠️ Un navigateur peut refuser le stockage (navigation privée) :
        un repli qui lève emporterait tout le script."""
        js = _sans_commentaires_js(_lire(JS_VALID))
        for f in ("function lireMemoire(", "function ecrireMemoire("):
            assert "try" in _corps_js(js, f), (
                "%s n'est pas gardé" % f)

    def test_sous_reduced_motion_le_repli_RESTE(self):
        """⚠️ C'est lui qui rend la page lisible ; seul son MOUVEMENT
        s'arrête."""
        css = _sans_commentaires_css(_lire(CSS_CARTO))
        i = css.index("prefers-reduced-motion", css.index(".cva-rond"))
        bloc = css[i:css.index("}", css.index("}", i) + 1) + 1]
        assert "transition: none" in bloc or "animation: none" in bloc
        assert "display" not in bloc, (
            "le bloc sans mouvement retire la section elle-même")


# ═══════════════════════════════════════════════════════════════════════════
#  12 · « Une carte vous a été transmise »
# ═══════════════════════════════════════════════════════════════════════════

class TestLeBandeauDeTransmission:
    """« Lorsque le coordinateur transfère l'entité à un champion, il n'a
    aucun moyen d'en être informé à part s'il active l'entité. Il faut un
    petit message en mode bandeau qui prévient qu'une entité nous a été
    transmise, avec un raccourci aller consulter. »"""

    def test_il_parait_quand_on_vient_de_nous_en_confier_une(self, app, scene):
        from Code.carto_validation import confiees_non_lues
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            coord = db.session.get(User, scene["coord"])
            champ = db.session.get(User, scene["champ"])
            from Code.carto_validation import confier
            confier(e, coord, [scene["champ"]], "Commence par les achats.")
            vu = confiees_non_lues(champ)
            assert [x["id"] for x in vu] == [scene["entite"]]
            assert vu[0]["nom"] == e.name
            assert vu[0]["par"], "le bandeau ne dit pas de qui elle vient"

    def test_la_carto_ACTIVE_en_est_ECARTEE(self, app, scene):
        """⚠️⚠️ Sur elle, c'est la FENÊTRE de la consigne qui parle. Un
        bandeau qui redirait la même chose dessous ferait deux annonces pour
        un seul fait."""
        from Code.carto_validation import confier, confiees_non_lues
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            confier(e, db.session.get(User, scene["coord"]),
                    [scene["champ"]], "un mot")
            champ = db.session.get(User, scene["champ"])
            assert confiees_non_lues(champ, scene["entite"]) == [], (
                "le bandeau double la fenêtre sur la carto active")

    def test_lue_elle_ne_revient_plus(self, app, scene):
        from Code.carto_validation import (confier, confiees_non_lues,
                                           marquer_consigne_vue)
        from Code.models.models import Entity, User
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            champ = db.session.get(User, scene["champ"])
            confier(e, db.session.get(User, scene["coord"]),
                    [scene["champ"]], "un mot")
            marquer_consigne_vue(e, champ)
            assert confiees_non_lues(champ) == []

    def test_aller_consulter_ACTIVE_la_carto(self, app, scene):
        from Code.carto_validation import confier
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]),
                    [scene["champ"]], "Commence par les achats.")
        c = _cli(app, scene["champ"])
        r = c.post("/cartography/api/carto/%s/consulter" % scene["entite"])
        assert r.status_code == 200
        with c.session_transaction() as s:
            assert s.get("active_entity_id") == scene["entite"], (
                "le raccourci n'active pas la carto")

    def test_avec_un_mot_il_NE_marque_PAS_lu(self, app, scene):
        """⚠️ Sinon le message disparaîtrait avant qu'on l'ait vu : c'est
        « Compris » qui le marque."""
        from Code.carto_validation import confier, consigne_pour
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]),
                    [scene["champ"]], "Un vrai mot.")
        c = _cli(app, scene["champ"])
        c.post("/cartography/api/carto/%s/consulter" % scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            champ = db.session.get(User, scene["champ"])
            assert consigne_pour(e, champ) is not None, (
                "la consigne a été marquée lue avant d'être montrée")

    def test_SANS_mot_il_marque_lu_au_passage(self, app, scene):
        """⚠️⚠️ La fenêtre n'aurait rien à montrer, la ligne resterait « pas
        lue » pour toujours, et le bandeau reviendrait à CHAQUE page."""
        from Code.carto_validation import confier, confiees_non_lues
        from Code.models.models import Entity, User
        with app.app_context():
            confier(db.session.get(Entity, scene["entite"]),
                    db.session.get(User, scene["coord"]),
                    [scene["champ"]], "")
        c = _cli(app, scene["champ"])
        c.post("/cartography/api/carto/%s/consulter" % scene["entite"])
        with app.app_context():
            champ = db.session.get(User, scene["champ"])
            assert confiees_non_lues(champ) == [], (
                "sans mot, le bandeau reviendrait sans fin")

    def test_un_etranger_ne_l_active_PAS(self, app, scene):
        """⚠️ L'identifiant vient du navigateur."""
        c = _cli(app, scene["autre"])
        r = c.post("/cartography/api/carto/%s/consulter" % scene["entite"])
        assert r.status_code == 404
        with c.session_transaction() as s:
            assert s.get("active_entity_id") != scene["entite"]

    def test_le_libelle_s_accorde_dans_les_deux_langues(self):
        """⚠️ Le singulier ne couvre pas les mêmes nombres d'une langue à
        l'autre : chaque forme est écrite."""
        from Code.translations import TRANSLATIONS
        for cle in ("carte.tr_1", "carte.tr_n", "carte.tr_par", "carte.tr_b"):
            for lang in ("fr", "en"):
                assert TRANSLATIONS[lang].get(cle), (
                    "%s manque en %s" % (cle, lang))
            assert TRANSLATIONS["fr"][cle] != TRANSLATIONS["en"][cle], (
                "%s : l'anglais recopie le français" % cle)
        assert "{n}" in TRANSLATIONS["fr"]["carte.tr_n"]
        assert "{n}" in TRANSLATIONS["en"]["carte.tr_n"]


# ═══════════════════════════════════════════════════════════════════════════
#  13 · La carte qu'on REGARDE sort de la file
# ═══════════════════════════════════════════════════════════════════════════

class TestLaCarteActiveSortDeLaFile:
    """« Pour le coordinateur, si on est sur une autre carto c'est top
    d'ajouter cette section 1 carte attend votre validation, mais si on est
    déjà dessus il faut la supprimer — ou même une fois cliqué sur le bouton
    et le switch fait, on ne doit pas continuer d'afficher la section. »"""

    def test_elle_n_est_pas_dans_sa_propre_file(self, app, scene):
        from Code.carto_validation import ETAT_SOUMIS
        from Code.models.models import Entity
        from Code.routes.activities_map import _cartes_a_valider
        _dessine(app, scene["entite"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            e.carto_etat = ETAT_SOUMIS
            db.session.commit()
        c = _cli(app, scene["coord"])
        with c.session_transaction() as s:
            s["active_entity_id"] = scene["entite"]
        with app.test_request_context():
            from flask import session as sess
            sess["user_id"] = scene["coord"]
            sess["active_entity_id"] = scene["entite"]
            e = db.session.get(Entity, scene["entite"])
            ici = _cartes_a_valider(e)
            assert [x["id"] for x in ici] == [], (
                "la carte qu'on regarde est annoncée au-dessus d'elle-même")
            # ⚠️ Et elle EST bien dans la file quand on est ailleurs : sans
            # cette moitié, le cliquet passerait aussi sur une file vide.
            ailleurs = _cartes_a_valider(None)
            assert [x["id"] for x in ailleurs] == [scene["entite"]], (
                "elle doit rester annoncée depuis une autre carto")


# ═══════════════════════════════════════════════════════════════════════════
#  14 · La fenêtre de la consigne : le MOT en héros
# ═══════════════════════════════════════════════════════════════════════════

class TestLaFenetreDeLaConsigne:
    """« Il faut que la pop-up qui affiche le message soit plus esthétique et
    moins de petites phrases explicatives nulles. »

    ⚠️ `cg_d` (« X vous confie la carte Y. À vous de la dessiner. ») disait
    TROIS fois ce que l'écran montre déjà : le bandeau dit qu'une carte vous
    est confiée, le titre dit laquelle, et la fin n'ajoute rien."""

    def test_la_phrase_a_quitte_les_deux_langues(self):
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert "carte.cg_d" not in TRANSLATIONS[lang]

    def test_et_le_JS_ne_compose_plus_rien(self):
        """⚠️ Plus aucune phrase à assembler ici, donc plus rien à insérer en
        HTML : c'est le GABARIT qui rend le nom, et il l'échappe."""
        h = _sans_commentaires_html(_lire(HTML_CONSIGNE))
        assert "innerHTML" not in h, (
            "la fenêtre insère encore du HTML : le nom de l'auteur vient de "
            "la base")
        assert "cgc-qui" in h

    def test_le_nom_de_l_auteur_est_rendu_par_le_GABARIT(self):
        h = _lire(HTML_CONSIGNE)
        assert "{{ consigne_carte.par }}" in h, (
            "le nom n'est pas rendu par Jinja, qui l'échappe")

    def test_sans_nom_la_signature_n_existe_PAS(self):
        """⚠️ `_nom()` rend la chaîne VIDE quand le compte de l'auteur n'existe
        plus : un disque vide à côté d'un libellé vide se lit comme un défaut
        de chargement."""
        h = _sans_commentaires_html(_lire(HTML_CONSIGNE))
        i = h.index('class="cgc-qui"')
        avant = h[:i]
        assert "{% if consigne_carte.par %}" in avant[-220:], (
            "la ligne d'identité n'est pas gardée")

    def test_le_MOT_se_lit_plus_grand_que_la_signature(self):
        """⚠️ C'est pour lui qu'on ouvre cette fenêtre."""
        h = _sans_commentaires_css(_lire(HTML_CONSIGNE))
        mot = _regles(h, ".cgc-mot")[0]
        nom = _regles(h, ".cgc-qui-t b")[0]
        tm = float(re.search(r"font-size:\s*([\d.]+)px", mot).group(1))
        tn = float(re.search(r"font-size:\s*([\d.]+)px", nom).group(1))
        assert tm > tn, (
            "le message (%gpx) ne se lit pas plus grand que la signature "
            "(%gpx)" % (tm, tn))

    def test_le_mot_passe_par_textContent(self):
        """⚠️ Il vient de la base."""
        h = _sans_commentaires_html(_lire(HTML_CONSIGNE))
        assert "el('cgc-mot').textContent" in h
