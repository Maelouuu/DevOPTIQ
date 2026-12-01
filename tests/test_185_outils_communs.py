# -*- coding: utf-8 -*-
"""Un outil appartient à l'ENTREPRISE, pas à une carto.

La question vient du responsable : « on travaille dans un environnement, mais
si on change le nom d'un outil, si on le supprime, est-ce que cela impacte tous
les environnements ? Par exemple si on change SAP pour l'entreprise, comment
savoir partout où il est utilisé et comment changer en une fois ? On se
retrouve dans la problématique comme pour la RH entre ce qui n'appartient qu'à
une entité et ce qui est transversal à l'organisation. »

Son constat était exact : `tools.entity_id` cadrait tout, « SAP » existait
autant de fois qu'il y avait de cartos qui l'emploient, et renommer l'un ne
renommait pas les autres. Les outils sont désormais communs, comme les rôles
depuis le 23/09 — `Code/outils_communs.py` est la seule porte d'entrée.

⚠️ C'était plus simple que les rôles, pour trois raisons : un outil n'a qu'UN
rattachement (la tâche) là où un rôle en avait sept ; la carte ne crée ni ne
détruit les outils (un rôle naît d'une bande, d'où `hors_carte`) ; et il n'y a
aucune notion de titulaire, donc rien de personnel à reporter.

⚠️ La contrepartie OBLIGATOIRE est le sélecteur d'outils d'une tâche : servi
entier, il montrerait plusieurs centaines de lignes sur une instance à vingt
cartos. On ne le coupe pas — ce serait revenir à un « SAP » par carto — on
MARQUE ce qui sert déjà ici. Sans cela on livrait au pilote le reproche qu'il a
déjà déposé sur les rôles (« Roles are visible for all »).
"""
import os
import re

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARQUE = "T180"


def _lire(*bouts):
    """⚠️ Saute si le fichier n'est pas là : un contrôle qui rougit toujours
    n'est plus lu, et le jour où il a raison personne ne regarde. `static/` et
    les gabarits SONT dans l'arbre d'image ; les sources de `Code/` et de
    `tools/` n'y sont pas."""
    chemin = os.path.join(RACINE, *bouts)
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + "/".join(bouts))
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _js_nu(src):
    """Le JS sans ses commentaires.

    ⚠️ Un commentaire qui explique un correctif CITE forcément ce qu'il
    corrige : sans ce nettoyage, le cliquet s'attrape sur sa propre
    explication. C'est la douzième fois que ce piège se présente ici."""
    out, i, n = [], 0, len(src)
    while i < n:
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src.startswith("/*", i):
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(src[i])
            i += 1
    return "".join(out)


def _corps(src, debut):
    """Le corps d'une fonction, borné sur SON accolade — jamais une fenêtre de
    n signes : un commentaire glissé dedans la ferait déborder sur la suite."""
    i = src.index(debut)
    j = src.index("{", i)
    p, k = 1, j + 1
    while p and k < len(src):
        if src[k] == "{":
            p += 1
        elif src[k] == "}":
            p -= 1
        k += 1
    return src[i:k]


def _client(app, uid, entity_id=None, lang="fr"):
    """Un client NEUF à chaque fois.

    ⚠️ `client` et `auth_client` sont le MÊME objet en portée session : un
    fichier qui remet leur session à zéro déconnecte tous les suivants. On
    fabrique le sien, comme le font la centaine de cas qui s'isolent déjà.
    """
    from Code.models.models import User
    with app.app_context():
        mail = db.session.get(User, uid).email
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
        s["user_email"] = mail
        s["lang"] = lang
        if entity_id:
            s["active_entity_id"] = entity_id
    return c


def _oublier(app, modeles_ids):
    """Ménage objet par objet.

    ⚠️ JAMAIS `delete(synchronize_session=False)` dans un teardown : il laisse
    dans la session des objets MORTS, et au flush suivant SQLAlchemy tente de
    relire une ligne qui n'existe plus. En production la session est déposée à
    chaque requête ; dans la suite elle est PARTAGÉE, et l'échec se lit des
    fichiers plus loin (520 `PendingRollbackError` relevés le 01/12).
    """
    with app.app_context():
        for modele, oid in modeles_ids:
            obj = db.session.get(modele, oid)
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  1 · LA NORMALISATION EST LA MÊME DES DEUX CÔTÉS
# ═══════════════════════════════════════════════════════════════════════════

class TestLaNormalisationEstLaMEME:
    """`tools/db/etat_outils.py` dit ce que la réunion VA réunir, avant de la
    jouer sur la base d'un client. Sa normalisation est recopiée du module :
    si les deux divergent, l'inventaire montre autre chose que ce qui va se
    passer, et c'est sur lui qu'on s'autorise à livrer."""

    CAS = ["SAP", "sap", "  SAP  ", "Clé à choc", "cle a choc", "SAP   PP",
           "sap pp", "Gabarit-A", "gabarit a", ""]

    def test_les_deux_normalisations_rendent_la_meme_chose(self):
        from Code.outils_communs import normalise
        src = _lire("tools", "db", "etat_outils.py")
        espace = {}
        exec(compile(src, "etat_outils.py", "exec"), espace)
        inventaire = espace["norm"]
        for v in self.CAS:
            assert normalise(v) == inventaire(v), v

    def test_un_tiret_n_est_PAS_un_separateur(self):
        """⚠️ « Gabarit-A » et « Gabarit A » restent DEUX outils : on réunit sur
        la casse et les accents, pas sur la ponctuation."""
        from Code.outils_communs import normalise
        assert normalise("Gabarit-A") != normalise("Gabarit A")
        assert normalise("SAP") == normalise("  sap ")
        assert normalise("Clé à choc") == normalise("CLE A CHOC")


# ═══════════════════════════════════════════════════════════════════════════
#  2 · UN OUTIL EST COMMUN : UNE SEULE LIGNE PAR NOM
# ═══════════════════════════════════════════════════════════════════════════

class TestUnOutilEstCOMMUN:

    @pytest.fixture
    def deux_cartos(self, app, ids):
        from Code.models.models import Entity
        with app.app_context():
            a = Entity(name="Carto A " + MARQUE, owner_id=ids["user_id"])
            b = Entity(name="Carto B " + MARQUE, owner_id=ids["user_id"])
            db.session.add_all([a, b])
            db.session.commit()
            paire = (a.id, b.id)
        yield paire
        _oublier(app, [(Entity, paire[0]), (Entity, paire[1])])

    def test_le_meme_nom_rend_la_MEME_ligne_quelle_que_soit_la_carto(
            self, app, deux_cartos):
        """⚠️ Le cœur de la mise en commun. Vérifié ROUGE en remettant un
        filtre sur `entity_id` : on obtenait deux lignes, et c'est ce qui
        fabriquait les douze « SAP » du pilote."""
        from Code.models.models import Tool
        from Code.outils_communs import outil_par_nom
        a, b = deux_cartos
        with app.app_context():
            o1 = outil_par_nom("SAP " + MARQUE, entity_id=a)
            db.session.commit()
            o2 = outil_par_nom("sap " + MARQUE, entity_id=b)   # autre casse
            db.session.commit()
            assert o1.id == o2.id
            assert Tool.query.filter(Tool.name.like("%" + MARQUE + "%")).count() == 1
            oid = o1.id
        _oublier(app, [(Tool, oid)])

    def test_la_creation_REFUSE_un_nom_deja_pris_ailleurs(self, app, ids, deux_cartos):
        """On REFUSE au lieu de réutiliser : on vient de taper ce nom, un outil
        qui s'appellerait autrement serait introuvable — la règle du nom d'une
        carto."""
        from Code.models.models import Tool
        a, b = deux_cartos
        c = _client(app, ids["user_id"], a)
        r1 = c.post("/gestion_outils/api/tools", json={"name": "Presse " + MARQUE})
        assert r1.status_code == 201, r1.get_data(as_text=True)
        oid = r1.get_json()["id"]

        # même nom, depuis l'AUTRE carto, et avec une autre casse
        c2 = _client(app, ids["user_id"], b)
        r2 = c2.post("/gestion_outils/api/tools", json={"name": "presse " + MARQUE})
        assert r2.status_code == 409
        assert r2.get_json().get("code") == "nom_pris"
        _oublier(app, [(Tool, oid)])

    def test_le_renommage_REFUSE_un_nom_deja_pris(self, app, ids, deux_cartos):
        from Code.models.models import Tool
        a, _b = deux_cartos
        c = _client(app, ids["user_id"], a)
        ids_crees = []
        for nom in ("Un " + MARQUE, "Deux " + MARQUE):
            r = c.post("/gestion_outils/api/tools", json={"name": nom})
            assert r.status_code == 201
            ids_crees.append(r.get_json()["id"])
        r = c.put("/gestion_outils/api/tools/%d" % ids_crees[1],
                  json={"name": "un " + MARQUE})
        assert r.status_code == 409
        _oublier(app, [(Tool, i) for i in ids_crees])

    def test_la_liste_porte_TOUT_le_catalogue(self, app, ids, deux_cartos):
        from Code.models.models import Tool
        a, b = deux_cartos
        with app.app_context():
            o = Tool(name="Ailleurs " + MARQUE, entity_id=b)
            db.session.add(o)
            db.session.commit()
            oid = o.id
        c = _client(app, ids["user_id"], a)          # on regarde la carto A
        noms = [x["name"] for x in c.get("/gestion_outils/api/tools").get_json()]
        assert ("Ailleurs " + MARQUE) in noms
        _oublier(app, [(Tool, oid)])


# ═══════════════════════════════════════════════════════════════════════════
#  3 · LES USAGES NOMMENT LEUR CARTO
# ═══════════════════════════════════════════════════════════════════════════

class TestLesUsagesNOMMENTLeurCarto:
    """« Comment savoir partout où SAP est utilisé ? » — c'est la moitié de la
    question, et la réponse est la liste des usages. Sans le nom de la carto,
    « détacher de 12 tâches » ne dit pas où l'on agit : la même activité peut
    exister dans trois cartos."""

    @pytest.fixture
    def scene(self, app, ids):
        from Code.models.models import Activities, Entity, Task, Tool, task_tools
        from sqlalchemy import text
        with app.app_context():
            ent = Entity(name="Carto Usage " + MARQUE, owner_id=ids["user_id"])
            db.session.add(ent)
            db.session.commit()
            act = Activities(name="Act " + MARQUE, entity_id=ent.id,
                             shape_id="t180-a")
            outil = Tool(name="Outil Usage " + MARQUE, entity_id=ent.id)
            db.session.add_all([act, outil])
            db.session.commit()
            tache = Task(name="Tache " + MARQUE, activity_id=act.id)
            db.session.add(tache)
            db.session.commit()
            db.session.execute(text(
                "INSERT INTO task_tools (task_id, tool_id) VALUES (:t,:o)"),
                {"t": tache.id, "o": outil.id})
            db.session.commit()
            faits = {"ent": ent.id, "act": act.id, "tache": tache.id,
                     "outil": outil.id, "nom_ent": ent.name}
        yield faits
        with app.app_context():
            db.session.execute(task_tools.delete().where(
                task_tools.c.tool_id == faits["outil"]))
            db.session.commit()
        _oublier(app, [(Tool, faits["outil"]), (Task, faits["tache"]),
                       (Activities, faits["act"]), (Entity, faits["ent"])])

    def test_la_liste_porte_la_carto_de_chaque_usage(self, app, ids, scene):
        c = _client(app, ids["user_id"], scene["ent"])
        j = c.get("/gestion_outils/api/tools").get_json()
        mien = next(x for x in j if x["id"] == scene["outil"])
        assert len(mien["usages"]) == 1
        u = mien["usages"][0]
        assert u["entity_name"] == scene["nom_ent"]
        assert u["entity_id"] == scene["ent"]

    def test_le_detail_porte_la_carto_aussi(self, app, ids, scene):
        """⚠️ Les DEUX routes : la liste alimente les cartes, ce détail
        alimente la fenêtre de remplacement et de suppression — c'est là qu'on
        décide. Une seule des deux corrigée, et l'écran où l'on agit reste
        muet."""
        c = _client(app, ids["user_id"], scene["ent"])
        j = c.get("/gestion_outils/api/tools/%d/usages" % scene["outil"]).get_json()
        assert j["usages"][0]["entity_name"] == scene["nom_ent"]

    def test_le_JS_affiche_cette_carto_aux_TROIS_endroits(self):
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        assert "function usageCarto(u)" in js
        # la liste d'un outil, la fenêtre de gestion, la confirmation de
        # remplacement : les trois endroits où un usage est écrit.
        assert js.count("usageCarto(u)") >= 4      # 1 déclaration + 3 emplois

    def test_une_activite_sans_carto_le_DIT(self):
        """Elle ne disparaît pas de la liste : une pastille neutre dit « sans
        carto ». Un usage escamoté, c'est un détachement qu'on ne verra pas
        venir."""
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        corps = _corps(js, "function usageCarto(u)")
        assert 'GO_T("js_sans_carto")' in corps
        assert "usage-carto--vide" in corps


# ═══════════════════════════════════════════════════════════════════════════
#  4 · LA RÉUNION DES DOUBLONS D'HIER
# ═══════════════════════════════════════════════════════════════════════════

class TestLaReunionDesDoublons:
    """Les bases en service portent un outil par carto. `fusionner_doublons()`
    les réunit au démarrage, une seule fois."""

    @pytest.fixture
    def doublons(self, app, ids):
        """Deux « SAP », chacun avec ses usages, plus une tâche déjà outillée
        par les DEUX — la paire que `task_tools` refuserait en double."""
        from Code.models.models import (Activities, Entity, Task, Tool,
                                        task_tools)
        from sqlalchemy import text
        with app.app_context():
            ent = Entity(name="Carto Fusion " + MARQUE, owner_id=ids["user_id"])
            db.session.add(ent)
            db.session.commit()
            act = Activities(name="Act F " + MARQUE, entity_id=ent.id,
                             shape_id="t180-f")
            db.session.add(act)
            db.session.commit()
            t1 = Task(name="T1 " + MARQUE, activity_id=act.id)
            t2 = Task(name="T2 " + MARQUE, activity_id=act.id)
            t3 = Task(name="T3 " + MARQUE, activity_id=act.id)
            db.session.add_all([t1, t2, t3])
            db.session.commit()
            # le plus employé (2 usages) : c'est lui qui sera GARDÉ
            garde = Tool(name="SAP F " + MARQUE, entity_id=ent.id)
            # le doublon : 2 usages dont UN en commun avec le gardé
            autre = Tool(name="sap f " + MARQUE, entity_id=ent.id,
                         description="Le progiciel", file_path="/utils/file/1")
            db.session.add_all([garde, autre])
            db.session.commit()
            for tid, oid in ((t1.id, garde.id), (t2.id, garde.id),
                             (t2.id, autre.id), (t3.id, autre.id)):
                db.session.execute(text(
                    "INSERT INTO task_tools (task_id, tool_id) VALUES (:t,:o)"),
                    {"t": tid, "o": oid})
            db.session.commit()
            faits = {"ent": ent.id, "act": act.id, "garde": garde.id,
                     "autre": autre.id,
                     "taches": [t1.id, t2.id, t3.id]}
        yield faits
        from Code.models.models import Activities, Entity, Task, Tool
        with app.app_context():
            for oid in (faits["garde"], faits["autre"]):
                db.session.execute(task_tools.delete().where(
                    task_tools.c.tool_id == oid))
            db.session.commit()
        _oublier(app, [(Tool, faits["garde"]), (Tool, faits["autre"])]
                 + [(Task, t) for t in faits["taches"]]
                 + [(Activities, faits["act"]), (Entity, faits["ent"])])

    def test_elle_garde_le_plus_employe_et_reporte_le_reste(self, app, doublons):
        from Code.models.models import Task, Tool, task_tools
        from Code.outils_communs import fusionner_doublons
        with app.app_context():
            fusionner_doublons(force=True)
            assert db.session.get(Tool, doublons["autre"]) is None
            garde = db.session.get(Tool, doublons["garde"])
            assert garde is not None
            # les trois tâches pointent le gardé, et chacune UNE fois
            lignes = db.session.execute(
                db.select(task_tools.c.task_id)
                .where(task_tools.c.tool_id == garde.id)).all()
            vus = sorted(r[0] for r in lignes)
            assert vus == sorted(doublons["taches"])
            assert len(vus) == len(set(vus))

    def test_elle_COMPLETE_ce_que_le_garde_ignorait(self, app, doublons):
        """La description et la notice du doublon ne se perdent pas — mais on
        ne réécrit jamais celles du gardé quand il en a."""
        from Code.models.models import Tool
        from Code.outils_communs import fusionner_doublons
        with app.app_context():
            fusionner_doublons(force=True)
            garde = db.session.get(Tool, doublons["garde"])
            assert garde.description == "Le progiciel"
            assert garde.file_path == "/utils/file/1"

    def test_elle_ne_se_joue_QU_UNE_fois(self, app, doublons):
        """⚠️ Le marqueur vit en BASE, pas en mémoire : une instance qui
        redémarre, se duplique ou se redéploie doit lire la même réponse.
        Rejouée, elle ne trouverait plus rien à réunir ici — mais sur une base
        en service elle rejouerait la reprise à chaque démarrage."""
        from Code.models.models import AppSetting
        from Code.outils_communs import CLE_FUSION, fusionner_doublons
        with app.app_context():
            fusionner_doublons(force=True)
            assert db.session.get(AppSetting, CLE_FUSION) is not None
            # sans `force`, elle rend 0 tout de suite
            assert fusionner_doublons() == 0

    def test_est_utilise_regarde_TOUTES_les_cartos(self, app, doublons):
        from Code.models.models import Tool
        from Code.outils_communs import est_utilise
        with app.app_context():
            assert est_utilise(db.session.get(Tool, doublons["garde"]))
            orphelin = Tool(name="Orphelin " + MARQUE)
            db.session.add(orphelin)
            db.session.commit()
            assert not est_utilise(orphelin)
            oid = orphelin.id
        _oublier(app, [(Tool, oid)])


# ═══════════════════════════════════════════════════════════════════════════
#  5 · SUPPRIMER UNE CARTO N'EMPORTE PAS LE CATALOGUE
# ═══════════════════════════════════════════════════════════════════════════

class TestSupprimerUneCartoNEmportePasLeCatalogue:
    """⚠️ `tools.entity_id` est une clé étrangère vers `entities` : un outil
    qui survit à la carto qui l'a vu naître doit la lâcher, sinon PostgreSQL
    refuse la suppression — et SQLite non, donc aucun test ne le verrait au
    symptôme. Le cliquet porte sur le mécanisme."""

    def test_un_outil_employe_AILLEURS_survit_et_lache_sa_carto(self, app, ids):
        from Code.models.models import (Activities, Entity, Task, Tool,
                                        task_tools)
        from sqlalchemy import text
        with app.app_context():
            morte = Entity(name="Carto Morte " + MARQUE, owner_id=ids["user_id"])
            vive = Entity(name="Carto Vive " + MARQUE, owner_id=ids["user_id"])
            db.session.add_all([morte, vive])
            db.session.commit()
            act = Activities(name="Act V " + MARQUE, entity_id=vive.id,
                             shape_id="t180-v")
            # né dans la carto qu'on va supprimer…
            partage = Tool(name="Partagé " + MARQUE, entity_id=morte.id)
            # …et celui-là n'est employé nulle part
            residu = Tool(name="Résidu " + MARQUE, entity_id=morte.id)
            db.session.add_all([act, partage, residu])
            db.session.commit()
            tache = Task(name="T V " + MARQUE, activity_id=act.id)
            db.session.add(tache)
            db.session.commit()
            # …mais employé par une tâche de la carto qui RESTE
            db.session.execute(text(
                "INSERT INTO task_tools (task_id, tool_id) VALUES (:t,:o)"),
                {"t": tache.id, "o": partage.id})
            db.session.commit()
            faits = {"morte": morte.id, "vive": vive.id, "act": act.id,
                     "tache": tache.id, "partage": partage.id,
                     "residu": residu.id}

        c = _client(app, ids["user_id"], faits["vive"])
        r = c.delete("/activities/api/entities/%d" % faits["morte"])
        assert r.status_code in (200, 204), r.get_data(as_text=True)

        with app.app_context():
            survivant = db.session.get(Tool, faits["partage"])
            assert survivant is not None, "un outil employé ailleurs a disparu"
            assert survivant.entity_id is None, \
                "il garde une clé étrangère vers une carto supprimée"
            assert db.session.get(Tool, faits["residu"]) is None, \
                "un outil né là et employé nulle part est du résidu"

        with app.app_context():
            db.session.execute(task_tools.delete().where(
                task_tools.c.tool_id == faits["partage"]))
            db.session.commit()
        _oublier(app, [(Tool, faits["partage"]), (Task, faits["tache"]),
                       (Activities, faits["act"]), (Entity, faits["vive"])])


# ═══════════════════════════════════════════════════════════════════════════
#  6 · LE DROIT DU CATALOGUE
# ═══════════════════════════════════════════════════════════════════════════

class TestLeDroitDuCatalogue:
    """« Est-ce qu'au niveau du coordinateur c'est faisable ? » — oui, et c'est
    précisément comme ça qu'il faut le faire. Renommer « SAP » le renomme
    partout : ce geste passe par un droit réglable, ouvert par défaut au
    coordinateur et à l'administrateur."""

    @pytest.fixture
    def scene(self, app, ids):
        """⚠️ La carto appartient au CHAMPION, et c'est nécessaire : sur une
        carto qui n'est pas la sienne, `Code/ecriture.py` l'arrête AVANT
        (`lecture_seule`) et on ne mesurerait plus le droit du catalogue mais
        la porte d'écriture. Sur une carto COMMUNE, son geste part en
        proposition (202) — et c'est le coordinateur qui l'applique, donc
        celui qui a le droit : le rejeu recopie SA session, pas celle de
        l'auteur.
        """
        from Code.models.models import Entity, Tool, User
        from Code.security import hash_password
        with app.app_context():
            champ = User.query.filter_by(email="t180.champion@devoptiq.com").first()
            if champ is None:
                champ = User(first_name="T180", last_name="Champion",
                             email="t180.champion@devoptiq.com",
                             password=hash_password("Motdepasse123!"),
                             status="champion")
                db.session.add(champ)
            champ.status = "champion"
            db.session.commit()
            ent = Entity(name="Carto Droit " + MARQUE, owner_id=champ.id)
            db.session.add(ent)
            db.session.commit()
            outil = Tool(name="Outil Droit " + MARQUE, entity_id=ent.id)
            db.session.add(outil)
            db.session.commit()
            faits = {"ent": ent.id, "champ": champ.id, "outil": outil.id}
        yield faits
        _oublier(app, [(Tool, faits["outil"]), (Entity, faits["ent"]),
                       (User, faits["champ"])])

    def test_le_defaut_ouvre_au_coordinateur_et_pas_au_champion(self, app):
        from Code.permissions import DROITS_DEFAUT
        d = DROITS_DEFAUT["gere_outils"]
        assert d == {"user": False, "champion": False, "coordinateur": True}

    def test_un_champion_ne_RENOMME_pas(self, app, scene):
        c = _client(app, scene["champ"], scene["ent"])
        r = c.put("/gestion_outils/api/tools/%d" % scene["outil"],
                  json={"name": "Renommé " + MARQUE})
        assert r.status_code == 403
        assert r.get_json().get("code") == "droit_catalogue"
        from Code.models.models import Tool
        with app.app_context():
            assert db.session.get(Tool, scene["outil"]).name \
                == "Outil Droit " + MARQUE

    def test_un_champion_ne_SUPPRIME_pas_et_ne_REMPLACE_pas(self, app, scene):
        from Code.models.models import Tool
        c = _client(app, scene["champ"], scene["ent"])
        assert c.delete("/gestion_outils/api/tools/%d"
                        % scene["outil"]).status_code == 403
        assert c.post("/gestion_outils/api/tools/%d/replace" % scene["outil"],
                      json={"replacement_id": scene["outil"]}).status_code == 403
        with app.app_context():
            assert db.session.get(Tool, scene["outil"]) is not None

    def test_mais_il_CREE_un_outil_et_l_OUTILLE(self, app, scene):
        """⚠️ Le palier de soumission EXIGE un outil par activité : fermer la
        création le rendrait infranchissable pour un champion — le défaut déjà
        payé le 22/11 sur `/tools/add`. Et l'unicité globale fait qu'une
        création ne peut qu'ajouter un nom qui n'existe pas encore."""
        from Code.models.models import Tool
        c = _client(app, scene["champ"], scene["ent"])
        r = c.post("/gestion_outils/api/tools", json={"name": "Créé " + MARQUE})
        assert r.status_code == 201, r.get_data(as_text=True)
        _oublier(app, [(Tool, r.get_json()["id"])])

    def test_et_il_DEPOSE_une_notice_sur_un_outil_existant(self, app, scene):
        """⚠️⚠️ Un garde posé sur TOUTE la route aurait fermé ce geste : la
        fiche d'un outil ouverte depuis une TÂCHE passe par ce même PUT pour y
        déposer un fichier. C'était le défaut que cette fiche avait précisément
        corrigé — « un outil déjà enregistré ne pouvait plus jamais recevoir de
        fichier ». Le droit ne porte que sur le NOM, et seulement quand il
        change."""
        from Code.models.models import Tool
        c = _client(app, scene["champ"], scene["ent"])
        r = c.put("/gestion_outils/api/tools/%d" % scene["outil"],
                  json={"name": "Outil Droit " + MARQUE,     # inchangé
                        "description": "La notice",
                        "file_path": "/utils/file/7"})
        assert r.status_code == 200, r.get_data(as_text=True)
        with app.app_context():
            o = db.session.get(Tool, scene["outil"])
            assert o.description == "La notice"
            assert o.file_path == "/utils/file/7"

    def test_le_droit_est_AFFICHABLE_dans_le_tableau(self):
        """⚠️ Un droit absent d'`ORDRE_DROITS` ne s'affiche PAS : le filtre du
        rendu le jette en silence, et il serait alors réglable par personne."""
        from Code.permissions import DROITS_DEFAUT
        js = _js_nu(_lire("static", "js", "gestion_compte_new.js"))
        ordre = _corps(js, "const ORDRE_DROITS = [").replace("\n", " ")
        manquants = [d for d in DROITS_DEFAUT if ("'%s'" % d) not in ordre]
        assert not manquants, "non affichés : " + ", ".join(manquants)

    def test_son_libelle_et_son_avertissement_sont_injectes(self):
        gab = _lire("Code", "routes", "templates", "gestion_compte_new.html")
        assert "droit_gere_outils:" in gab
        assert "droit_gere_outils_warn:" in gab


# ═══════════════════════════════════════════════════════════════════════════
#  7 · LE PIÈGE DE `for_active_entity` EST REFERMÉ
# ═══════════════════════════════════════════════════════════════════════════

class TestLePiegeEstReferme:

    def test_Tool_n_a_plus_de_for_active_entity(self):
        """⚠️ RETIRÉE, pas laissée morte. Elle cadrait les outils sur la carto
        active — exactement ce qu'on vient de retirer : la laisser en place,
        c'était offrir à la prochaine route un cadrage silencieux qui
        recréerait un « SAP » par carto. Son absence lève une AttributeError,
        qui se voit."""
        from Code.models.models import Tool
        assert not hasattr(Tool, "for_active_entity")

    def test_plus_aucun_appelant_ne_la_cherche(self):
        for bouts in (("Code", "routes", "gestion_outils.py"),
                      ("Code", "routes", "tools.py"),
                      ("Code", "routes", "chatbot.py")):
            src = _lire(*bouts)
            assert "Tool.for_active_entity" not in src, "/".join(bouts)


# ═══════════════════════════════════════════════════════════════════════════
#  8 · LE SÉLECTEUR : LA CONTREPARTIE DE LA MISE EN COMMUN
# ═══════════════════════════════════════════════════════════════════════════

class TestLeSelecteurMontreCeQuiSertDejaIci:

    @pytest.fixture
    def scene(self, app, ids):
        from Code.models.models import (Activities, Entity, Task, Tool,
                                        task_tools)
        from sqlalchemy import text
        with app.app_context():
            ent = Entity(name="Carto Sel " + MARQUE, owner_id=ids["user_id"])
            db.session.add(ent)
            db.session.commit()
            act = Activities(name="Act S " + MARQUE, entity_id=ent.id,
                             shape_id="t180-s")
            ici = Tool(name="Ici " + MARQUE, entity_id=ent.id)
            loin = Tool(name="Loin " + MARQUE)       # jamais employé ici
            db.session.add_all([act, ici, loin])
            db.session.commit()
            tache = Task(name="T S " + MARQUE, activity_id=act.id)
            db.session.add(tache)
            db.session.commit()
            db.session.execute(text(
                "INSERT INTO task_tools (task_id, tool_id) VALUES (:t,:o)"),
                {"t": tache.id, "o": ici.id})
            db.session.commit()
            faits = {"ent": ent.id, "act": act.id, "tache": tache.id,
                     "ici": ici.id, "loin": loin.id}
        yield faits
        with app.app_context():
            db.session.execute(task_tools.delete().where(
                task_tools.c.tool_id == faits["ici"]))
            db.session.commit()
        _oublier(app, [(Tool, faits["ici"]), (Tool, faits["loin"]),
                       (Task, faits["tache"]), (Activities, faits["act"]),
                       (Entity, faits["ent"])])

    def test_chaque_outil_dit_s_il_sert_DEJA_ici(self, app, ids, scene):
        c = _client(app, ids["user_id"], scene["ent"])
        j = c.get("/tools/all").get_json()
        par_id = {x["id"]: x for x in j}
        assert par_id[scene["ici"]]["ici"] is True
        assert par_id[scene["loin"]]["ici"] is False
        # et le catalogue entier est bien servi
        assert scene["loin"] in par_id

    def test_le_cout_ne_grandit_pas_avec_le_catalogue(self, app, ids, scene):
        """⚠️ UNE requête pour le marquage, jamais une par outil."""
        from sqlalchemy import event
        from Code.models.models import Tool
        c = _client(app, ids["user_id"], scene["ent"])

        def compte():
            n = []
            moteur = db.engine

            def ecoute(conn, cur, instr, params, ctx, many):
                n.append(1)
            event.listen(moteur, "before_cursor_execute", ecoute)
            try:
                c.get("/tools/all")
            finally:
                event.remove(moteur, "before_cursor_execute", ecoute)
            return len(n)

        avant = compte()
        with app.app_context():
            neufs = []
            for i in range(12):
                o = Tool(name="Charge %d %s" % (i, MARQUE))
                db.session.add(o)
                neufs.append(o)
            db.session.commit()
            ids_neufs = [o.id for o in neufs]
        apres = compte()
        _oublier(app, [(Tool, i) for i in ids_neufs])
        assert apres == avant, "%d requêtes puis %d : le coût suit le catalogue" \
            % (avant, apres)


class TestLeSelecteurGroupeEtFiltre:
    """Le catalogue de l'entreprise peut faire plusieurs centaines de lignes.
    On pose en tête ce qui sert déjà ici, et on cherche."""

    def test_il_pose_en_tete_ce_qui_sert_deja_ici(self):
        js = _js_nu(_lire("static", "js", "tasks.js"))
        corps = _corps(js, "function loadExistingTools(taskId)")
        assert "o.ici" in corps
        assert "_toolI18n('ici')" in corps
        assert "_toolI18n('catalogue')" in corps

    def test_la_recherche_MASQUE_elle_ne_re_rend_pas(self):
        """⚠️ Réécrire la liste à chaque frappe ferait perdre le curseur du
        champ qu'on tape, et les cases déjà cochées avec lui."""
        js = _js_nu(_lire("static", "js", "tasks.js"))
        corps = _corps(js, "function _toolFiltrer(hote, texte)")
        assert "el.hidden" in corps
        assert "innerHTML" not in corps

    def test_elle_ecoute_input_et_pas_change(self):
        """⚠️ Sur `change` elle ne filtrerait qu'à la perte du focus, sans la
        moindre erreur pour le dire."""
        js = _js_nu(_lire("static", "js", "tasks.js"))
        corps = _corps(js, "function loadExistingTools(taskId)")
        assert "addEventListener('input'" in corps
        assert "addEventListener('change'" not in corps

    def test_un_groupe_entierement_masque_se_masque_aussi(self):
        js = _js_nu(_lire("static", "js", "tasks.js"))
        corps = _corps(js, "function _toolFiltrer(hote, texte)")
        assert ".tool-pick-g" in corps

    def test_hidden_est_DECLARE_a_la_main(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR, et `.tool-pick` pose un
        `display: flex` qui l'emporte. C'est la dixième fois que ce piège se
        présente dans cette application."""
        css = _lire("static", "activities_list.css")
        assert ".tool-pick[hidden]" in css
        assert ".tool-pick-g[hidden]" in css

    def test_les_libelles_du_selecteur_sont_injectes(self):
        gab = _lire("Code", "routes", "templates", "tasks_partial.html")
        for cle in ("ici", "catalogue", "chercher", "aucun_res"):
            assert (cle + ":") in gab, cle


# ═══════════════════════════════════════════════════════════════════════════
#  9 · TOUS LES CHEMINS PASSENT PAR LE MODULE
# ═══════════════════════════════════════════════════════════════════════════

class TestTousLesCheminsPassentParLeModule:
    """Un chemin qui cherche un outil autrement recrée un doublon, en silence.
    Ils sont cinq : la page Outils, le panneau d'une tâche, le chatbot, les
    deux imports."""

    CHEMINS = [
        ("Code", "routes", "gestion_outils.py"),
        ("Code", "routes", "tools.py"),
        ("Code", "routes", "chatbot.py"),
        ("Code", "routes", "import_hub.py"),
        ("Code", "routes", "import_full.py"),
    ]

    def test_chacun_appelle_outil_par_nom(self):
        for bouts in self.CHEMINS:
            src = _lire(*bouts)
            assert "outil_par_nom" in src, "/".join(bouts)

    def test_aucun_ne_cherche_un_outil_par_son_entite(self):
        """⚠️ `Tool.entity_id ==` dans une recherche, c'est le cadrage d'hier.
        Il reste légitime pour DIRE la carto d'origine (`entity_id=` à la
        création) et pour le ménage d'une carto supprimée, qui a son propre
        cliquet."""
        motif = re.compile(r"Tool\.entity_id\s*==")
        for bouts in self.CHEMINS:
            src = _lire(*bouts)
            assert not motif.search(src), "/".join(bouts)

    def test_l_import_ne_cree_qu_UN_outil_quelle_que_soit_la_portee(
            self, app, ids):
        """⚠️ L'ancienne version en posait un exemplaire par carto visée —
        c'est ce qui fabriquait les douze « SAP ». Couvert aussi de bout en
        bout par `test_84`."""
        from Code.models.models import Entity, Tool
        from Code.routes.import_hub import _importer_simple
        with app.app_context():
            a = Entity(name="Carto IA " + MARQUE, owner_id=ids["user_id"])
            b = Entity(name="Carto IB " + MARQUE, owner_id=ids["user_id"])
            db.session.add_all([a, b])
            db.session.commit()
            res = _importer_simple(
                "outils", [{"nom": "SAP I " + MARQUE, "description": ""}], [a, b])
            db.session.commit()
            assert res["crees"] == 1, res
            assert Tool.query.filter(
                Tool.name == "SAP I " + MARQUE).count() == 1
            oid = Tool.query.filter(Tool.name == "SAP I " + MARQUE).one().id
            aid, bid = a.id, b.id
        _oublier(app, [(Tool, oid), (Entity, aid), (Entity, bid)])


# ═══════════════════════════════════════════════════════════════════════════
#  10 · LES LIBELLÉS
# ═══════════════════════════════════════════════════════════════════════════

class TestLesLibelles:

    CLES = ["tools.err_nom_pris", "tools.err_nom_vide", "tools.err_nom_requis",
            "tools.err_droit_catalogue", "tools.err_rempl_requis",
            "tools.err_rempl_introuvable", "tools.err_rempl_soi",
            "tools.err_utilise", "tools.err_non_connecte", "tools.ok_cree",
            "tools.js_carto_1", "tools.js_carto_n", "tools.js_sans_carto",
            "tools.js_droit_ko", "tools.js_commun", "tools.js_gerer",
            "tools.js_sans_usage_long", "tools.subtitle",
            "task.tool_ici", "task.tool_catalogue", "task.tool_chercher",
            "task.tool_aucun_res", "droit.gere_outils",
            "droit.gere_outils_warn"]

    def test_toutes_existent_dans_les_DEUX_langues(self):
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            manquantes = [c for c in self.CLES if c not in TRANSLATIONS[langue]]
            assert not manquantes, "%s : %s" % (langue, ", ".join(manquantes))

    def test_aucune_n_est_l_anglais_recopie_du_francais(self):
        from Code.translations import TRANSLATIONS
        identiques = [c for c in self.CLES
                      if TRANSLATIONS["fr"][c] == TRANSLATIONS["en"][c]]
        assert not identiques, "non traduites : " + ", ".join(identiques)

    def test_le_sous_titre_ne_nomme_plus_une_carto(self):
        """⚠️ Il nommait l'entité active (retour A05 du 30/11), parce que les
        outils étaient cadrés sur elle. Le garder ferait croire à un périmètre
        qui n'existe plus."""
        gab = _lire("Code", "routes", "templates", "gestion_outils.html")
        assert "entite_active" not in gab
