# -*- coding: utf-8 -*-
"""Sauvegarder une carto ne doit DÉTRUIRE aucune donnée.

Signalé par le pilote le 29/11/2026, et c'est le défaut le plus grave de la
journée : « j'ai une activité complétée avec un garant, je bouge un peu
l'activité DANS la bande, je sauvegarde, et le nom du garant a changé ». Puis,
sur l'espace démo, la même sauvegarde de simples déplacements graphiques a
provoqué 24 garants réaffectés — « y compris ceux d'activités que je n'avais
pas déplacées » —, deux rôles disparus du catalogue et quatre rattachements
rôle↔tâche perdus.

⚠️⚠️ UNE SEULE CAUSE pour les trois symptômes : `_do_sync` impose le rôle de
la BANDE comme garant à CHAQUE sauvegarde. Un garant posé à la main depuis la
page Activités (`/roles/garant/activity/…`) est donc écrasé ; le rôle qui le
portait, n'étant alors plus utilisé nulle part, part avec `roles_a_detacher`
et se fait supprimer du catalogue, emportant ses liens aux tâches.

⚠️ La règle que tout le reste de l'application tient : **ce qu'un humain a
posé à la main l'emporte sur une déduction automatique** (c'est déjà écrit
pour la qualification des sorties, pour les durées semées, et pour
l'expertise qui gagne sur le niveau déduit). La carte DONNE un garant à une
activité neuve, et le refait quand l'activité CHANGE DE BANDE — jamais
autrement.
"""
import json

import pytest

MARQUE = "SC176"
B_QUALITE = "Qualité " + MARQUE
B_PRODUCTION = "Production " + MARQUE
ACT = "Activité pilotée " + MARQUE
GARANT_MAIN = "Garant choisi " + MARQUE
GARANT_CATALOGUE = "Garant du catalogue " + MARQUE
AUTRE_STATUT = "Contributeur " + MARQUE
APPROBATEUR = "Approbateur " + MARQUE


def _diagramme(y_activite):
    """Deux bandes de 180 px à partir de -200 : Qualité [-200,-20[,
    Production [-20,160[. L'activité se pose où on le demande."""
    return {
        "shapes": [
            {"id": "sc176-a", "type": "process", "label": ACT,
             "x": 100, "y": y_activite, "w": 120, "h": 60},
        ],
        "bands": [
            {"id": "sc176-b1", "label": B_QUALITE, "height": 180},
            {"id": "sc176-b2", "label": B_PRODUCTION, "height": 180},
        ],
        "connections": [],
    }


DANS_QUALITE = -150        # mid_y = -120
DANS_QUALITE_BOUGEE = -130  # mid_y = -100, toujours dans Qualité
DANS_PRODUCTION = 0         # mid_y =  30, dans Production


@pytest.fixture(scope="module")
def carto(app, ids):
    """Une carto À MOI, détruite en partant. Un fichier de tests neuf ne
    travaille pas dans l'entité du décor commun : l'entité ACTIVE ne revient
    pas toute seule, et l'échec se lit alors trois fichiers plus loin."""
    from Code.extensions import db
    from Code.models.models import Entity

    with app.app_context():
        e = Entity(name="Carto " + MARQUE, owner_id=ids["user_id"])
        db.session.add(e)
        db.session.commit()
        eid = e.id

    yield eid

    with app.app_context():
        from sqlalchemy import text
        from Code.models.models import Activities, Link, Role
        aids = [a.id for a in Activities.query.filter_by(entity_id=eid).all()]
        if aids:
            db.session.execute(
                text("DELETE FROM activity_roles WHERE activity_id IN :a")
                .bindparams(db.bindparam("a", expanding=True)), {"a": aids})
        # ⚠️ Objet par objet, JAMAIS `delete(synchronize_session=False)` :
        # il laisse des objets MORTS dans la session, et au flush suivant
        # SQLAlchemy relit une ligne disparue. La session de test est
        # PARTAGÉE : l'échec tombe alors sur les fichiers d'après, par
        # centaines, et loin d'ici.
        for o in Link.query.filter_by(entity_id=eid).all():
            db.session.delete(o)
        for o in Activities.query.filter_by(entity_id=eid).all():
            db.session.delete(o)
        # Les rôles sont COMMUNS à l'entreprise : ceux que ce fichier a semés
        # portent sa marque, et ils partent avec lui.
        for r in Role.query.filter(Role.name.like("%" + MARQUE)).all():
            db.session.delete(r)
        e = db.session.get(Entity, eid)
        if e:
            db.session.delete(e)
        db.session.commit()


def _sync(app, eid, diagramme, ancien=None):
    from Code.extensions import db
    from Code.models.models import Entity
    from Code.routes.cartography_editor import _sync_carto_to_db

    with app.app_context():
        e = db.session.get(Entity, eid)
        _sync_carto_to_db(e, diagramme, ancien=ancien)
        e.optiqcarto_data = json.dumps(diagramme, ensure_ascii=False)
        db.session.commit()


def _activite(app, eid):
    from Code.models.models import Activities
    with app.app_context():
        return Activities.query.filter_by(entity_id=eid, name=ACT).first()


def _garants(app, aid):
    """Les NOMS des rôles garants de l'activité, lus en SQL brut : c'est la
    table d'association, et c'est elle que la sauvegarde manipule."""
    from Code.extensions import db
    from sqlalchemy import text
    with app.app_context():
        rows = db.session.execute(text(
            "SELECT r.name FROM activity_roles ar JOIN roles r ON r.id = ar.role_id "
            "WHERE ar.activity_id = :a AND LOWER(ar.status) = 'garant'"
        ), {"a": aid}).fetchall()
    return sorted(r[0] for r in rows)


def _statuts(app, aid):
    from Code.extensions import db
    from sqlalchemy import text
    with app.app_context():
        rows = db.session.execute(text(
            "SELECT r.name, ar.status FROM activity_roles ar "
            "JOIN roles r ON r.id = ar.role_id WHERE ar.activity_id = :a"
        ), {"a": aid}).fetchall()
    return sorted((r[0], r[1]) for r in rows)


def _poser_garant_a_la_main(app, aid, nom, hors_carte=True):
    """Exactement ce que fait `/roles/garant/activity/<id>` : l'ancien garant
    saute, le nouveau est posé.

    ⚠️ `hors_carte=False` reproduit le cas du pilote, et c'est LE cas qui
    compte : la route ne pose cette marque que si elle CRÉE le rôle. Un rôle
    qui existait déjà — une bande d'une autre carto, un rôle importé — n'en a
    pas, et c'est pour cela que « Production execution » et « Product
    conformity and release » ont disparu du catalogue."""
    from Code.extensions import db
    from Code.roles_communs import role_par_nom
    from sqlalchemy import text
    with app.app_context():
        r = role_par_nom(nom, creer=False)
        if not r:
            r = role_par_nom(nom, entity_id=None, hors_carte=hors_carte)
            db.session.commit()
        db.session.execute(text(
            "DELETE FROM activity_roles WHERE activity_id=:a AND LOWER(status)='garant'"
        ), {"a": aid})
        db.session.execute(text(
            "INSERT INTO activity_roles (activity_id, role_id, status) "
            "VALUES (:a, :r, 'Garant')"
        ), {"a": aid, "r": r.id})
        db.session.commit()
        return r.id


def _role_existe(app, nom):
    from Code.roles_communs import role_par_nom
    with app.app_context():
        return role_par_nom(nom, creer=False) is not None


class TestLeGarantPoseALaMainSurvit:
    """Le cœur du signalement."""

    def test_la_carte_ne_DESIGNE_PLUS_de_garant(self, app, carto):
        """Q02, tranché le 30/11/2026 : désigner le garant fait partie du
        travail des champions quand ils remplissent l'entité en phase 1.

        ⚠️ Ce cas affirmait l'inverse la veille — la bande donnait son rôle
        comme garant. Il est RÉÉCRIT, pas supprimé : c'est lui qui dira si
        la désignation automatique revient par mégarde."""
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        assert a is not None, "l'activité du diagramme n'a pas été créée"
        assert _garants(app, a.id) == [], (
            "la carte a désigné un garant toute seule")

    def test_bouger_DANS_la_meme_bande_ne_touche_pas_au_garant(self, app, carto):
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_MAIN)
        assert _garants(app, a.id) == [GARANT_MAIN]

        # Le geste exact du signalement : on déplace un peu, dans la MÊME bande.
        _sync(app, carto, _diagramme(DANS_QUALITE_BOUGEE),
              ancien=_diagramme(DANS_QUALITE))

        assert _garants(app, a.id) == [GARANT_MAIN], (
            "le garant posé à la main a été remplacé par le rôle de la bande")

    def test_une_sauvegarde_qui_ne_bouge_RIEN_ne_touche_pas_au_garant(self, app, carto):
        """« y compris ceux d'activités que je n'avais pas déplacées »."""
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_MAIN)

        d = _diagramme(DANS_QUALITE)
        _sync(app, carto, d, ancien=d)

        assert _garants(app, a.id) == [GARANT_MAIN]

    def test_changer_de_bande_ne_touche_PLUS_au_garant(self, app, carto):
        """⚠️ Renversé avec Q02. La veille, changer de bande REDONNAIT le
        garant à la bande d'arrivée — c'était « l'autre moitié de la règle ».
        Maintenant qu'une bande ne désigne plus personne, déplacer une
        activité d'une bande à l'autre est un geste de MISE EN PAGE : il ne
        décide de rien, et surtout pas de qui répond de l'activité."""
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_MAIN)

        _sync(app, carto, _diagramme(DANS_PRODUCTION),
              ancien=_diagramme(DANS_QUALITE))

        assert _garants(app, a.id) == [GARANT_MAIN], (
            "déplacer une activité a réécrit son garant")

    def test_sans_ancien_diagramme_la_carte_ne_pose_RIEN_non_plus(self, app, carto):
        """Un import, un dépôt de copie ou un provisionnement n'ont pas d'état
        précédent. La veille, les bandes y faisaient foi ; depuis Q02, il n'y
        a plus de cas où la carte désigne — donc même sans passé, elle laisse
        le garant tel qu'il est.

        ⚠️ C'est ce qui garantit qu'une carto IMPORTÉE n'arrive pas avec des
        garants devinés : elle arrive sans, et ce sont les champions qui les
        posent."""
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_MAIN)

        _sync(app, carto, _diagramme(DANS_QUALITE))  # ancien=None

        assert _garants(app, a.id) == [GARANT_MAIN]


class TestRienDAutreNEstEmporte:

    def test_le_role_du_garant_reste_au_catalogue(self, app, carto):
        """« La disparition de deux rôles du catalogue. » Le rôle n'était
        utilisé que là : son lien détaché, il n'est plus utilisé nulle part,
        et il est supprimé.

        ⚠️ Le rôle est posé SANS la marque `hors_carte` — sinon la garde qui
        existait déjà l'épargnerait, et ce cas ne garderait rien."""
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_CATALOGUE, hors_carte=False)

        d = _diagramme(DANS_QUALITE)
        _sync(app, carto, d, ancien=d)

        assert _role_existe(app, GARANT_CATALOGUE), (
            "le rôle du garant a été supprimé du catalogue")
        assert _garants(app, a.id) == [GARANT_CATALOGUE]

    def test_une_ligne_qui_n_est_PAS_un_garant_survit(self, app, carto):
        """⚠️ Le DELETE de `_do_sync` ne portait AUCUN filtre de statut : il
        emportait toutes les lignes de l'activité, garant ou non."""
        from Code.extensions import db
        from Code.roles_communs import role_par_nom
        from sqlalchemy import text

        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        with app.app_context():
            r = role_par_nom(AUTRE_STATUT, creer=False)
            if not r:
                r = role_par_nom(AUTRE_STATUT, entity_id=None, hors_carte=True)
                db.session.commit()
            db.session.execute(text(
                "DELETE FROM activity_roles WHERE activity_id=:a AND role_id=:r"
            ), {"a": a.id, "r": r.id})
            db.session.execute(text(
                "INSERT INTO activity_roles (activity_id, role_id, status) "
                "VALUES (:a, :r, 'Contributeur')"
            ), {"a": a.id, "r": r.id})
            db.session.commit()

        _sync(app, carto, _diagramme(DANS_PRODUCTION),
              ancien=_diagramme(DANS_QUALITE))

        assert (AUTRE_STATUT, "Contributeur") in _statuts(app, a.id), (
            "une association non-garant a été emportée par la sauvegarde")

    def test_un_role_de_TACHE_survit_a_la_sauvegarde(self, app, carto):
        """A12 — « un Approbateur apparaît après enregistrement, mais
        disparaît après rechargement. Reproduit deux fois. »

        ⚠️ Même cause racine que les garants, sur l'autre table : le bloc qui
        détache les « bandes disparues » fait un `task_roles.delete()` SANS
        condition. Un rôle posé à la main sur une tâche — Approbateur,
        Réalisateur — n'est ni une bande ni `hors_carte` : il tombait dedans,
        et le lien sautait à la sauvegarde suivante de la carto (ou à son
        auto-sauvegarde)."""
        from Code.extensions import db
        from Code.models.models import Task
        from Code.roles_communs import role_par_nom
        from sqlalchemy import text

        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        with app.app_context():
            t = Task(activity_id=a.id, name="Tâche " + MARQUE)
            db.session.add(t)
            r = role_par_nom(APPROBATEUR, creer=False)
            if not r:
                # Sans la marque : c'est le cas réel, la route ne la pose que
                # si elle CRÉE le rôle.
                r = role_par_nom(APPROBATEUR, entity_id=None, hors_carte=False)
            db.session.commit()
            tid, rid = t.id, r.id
            db.session.execute(text(
                "INSERT INTO task_roles (task_id, role_id, status) "
                "VALUES (:t, :r, 'Approbateur')"), {"t": tid, "r": rid})
            db.session.commit()

        d = _diagramme(DANS_QUALITE)
        _sync(app, carto, d, ancien=d)

        with app.app_context():
            reste = db.session.execute(text(
                "SELECT COUNT(*) FROM task_roles WHERE task_id=:t AND role_id=:r"
            ), {"t": tid, "r": rid}).scalar()
        assert reste == 1, (
            "le rôle posé sur la tâche a été détaché par la sauvegarde")

    def test_un_contributeur_ne_passe_PAS_pour_un_garant(self, app, carto):
        """⚠️ `cur_ar` ne doit lire que les lignes « Garant ».

        Sinon une ligne d'un autre statut fait croire qu'un garant est déjà
        posé ; et quand elle porte justement le rôle de la bande, le diff
        conclut « rien à faire » et l'activité reste SANS garant — en silence,
        ce qui est le pire des deux."""
        from Code.extensions import db
        from Code.roles_communs import role_par_nom
        from sqlalchemy import text

        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        with app.app_context():
            rq = role_par_nom(B_QUALITE, creer=False)
            assert rq is not None, "la bande n'a pas créé son rôle"
            db.session.execute(text(
                "DELETE FROM activity_roles WHERE activity_id=:a"), {"a": a.id})
            db.session.execute(text(
                "INSERT INTO activity_roles (activity_id, role_id, status) "
                "VALUES (:a, :r, 'Contributeur')"), {"a": a.id, "r": rq.id})
            db.session.commit()
        assert _garants(app, a.id) == []

        d = _diagramme(DANS_QUALITE)
        _sync(app, carto, d, ancien=d)

        assert _garants(app, a.id) == [], (
            "la carte a désigné un garant alors qu'elle ne désigne plus")
        assert (B_QUALITE, "Contributeur") in _statuts(app, a.id), (
            "la ligne d'un autre statut a été emportée")


GROUPE_DIAG = {
    "shapes": [
        {"id": "g-amont", "type": "process", "label": "Amont " + MARQUE,
         "x": 0, "y": -150, "w": 120, "h": 60},
        {"id": "g-m1", "type": "process", "label": "Membre 1 " + MARQUE,
         "x": 200, "y": -150, "w": 120, "h": 60},
        {"id": "g-m2", "type": "process", "label": "Membre 2 " + MARQUE,
         "x": 360, "y": -150, "w": 120, "h": 60},
        {"id": "g-aval", "type": "process", "label": "Aval " + MARQUE,
         "x": 540, "y": -150, "w": 120, "h": 60},
    ],
    "bands": [{"id": "gb1", "label": B_QUALITE, "height": 180}],
    "groups": [{"id": 777, "label": "Le groupe " + MARQUE,
                "shapeIds": ["g-m1", "g-m2"], "color": "#b3a0ff"}],
    "connections": [
        # Le cadre du GROUPE est le bout de la flèche, pas une de ses formes.
        {"fromId": "g-amont", "toId": "777", "label": "Entrant " + MARQUE},
        {"fromId": "777", "toId": "g-aval", "label": "Sortant " + MARQUE},
    ],
}


class TestUnLienDeGROUPEToucheChaqueActivite:
    """A09 — « les données associées à un lien de groupe ne sont pas reportées
    dans les fiches ». Signalé deux fois, par deux testeurs.

    ⚠️ `_do_sync` ne connaissait RIEN des groupes : `conn.fromId` / `toId`
    peuvent pourtant valoir l'id d'un GROUPE — l'éditeur expose quatre
    poignées de connexion sur son cadre. Le lien ne trouvait donc aucune
    activité, et il était purement JETÉ.

    La règle, telle qu'elle a été dictée : un lien qui ARRIVE sur un groupe
    est une donnée entrante pour TOUTES ses activités ; un lien qui en PART
    donne une donnée issue de TOUTES ses activités."""

    def _liens(self, app, eid):
        from Code.models.models import Link, Activities
        with app.app_context():
            noms = {a.id: a.name for a in
                    Activities.query.filter_by(entity_id=eid).all()}
            return sorted(
                (noms.get(lk.source_activity_id), noms.get(lk.target_activity_id))
                for lk in Link.query.filter_by(entity_id=eid).all()
                if lk.source_activity_id and lk.target_activity_id)

    def test_un_lien_ENTRANT_touche_chaque_membre(self, app, carto):
        _sync(app, carto, GROUPE_DIAG)
        liens = self._liens(app, carto)
        assert ("Amont " + MARQUE, "Membre 1 " + MARQUE) in liens
        assert ("Amont " + MARQUE, "Membre 2 " + MARQUE) in liens

    def test_un_lien_SORTANT_part_de_chaque_membre(self, app, carto):
        _sync(app, carto, GROUPE_DIAG)
        liens = self._liens(app, carto)
        assert ("Membre 1 " + MARQUE, "Aval " + MARQUE) in liens
        assert ("Membre 2 " + MARQUE, "Aval " + MARQUE) in liens

    def test_le_libelle_de_la_fleche_suit_sur_chaque_ligne(self, app, carto):
        """C'est la DONNÉE qui doit se retrouver dans les fiches, pas
        seulement le fait qu'un lien existe."""
        from Code.models.models import Link, Activities
        _sync(app, carto, GROUPE_DIAG)
        with app.app_context():
            ids = {a.name: a.id for a in
                   Activities.query.filter_by(entity_id=carto).all()}
            for membre in ("Membre 1 " + MARQUE, "Membre 2 " + MARQUE):
                lk = Link.query.filter_by(
                    entity_id=carto,
                    source_activity_id=ids["Amont " + MARQUE],
                    target_activity_id=ids[membre]).first()
                assert lk is not None and lk.description == "Entrant " + MARQUE

    def test_une_fleche_du_groupe_VERS_LUI_MEME_ne_relie_pas_ses_membres(
            self, app, carto):
        """⚠️ Écrit d'abord sur le diagramme ordinaire, ce cas ne gardait
        RIEN : aucune de ses flèches ne pouvait déclencher la garde. En le
        reprenant pour de bon, le vrai trou est apparu — une flèche qui part
        d'un groupe et y revient aurait relié TOUS ses membres entre eux,
        alors qu'elle ne dit rien du tout.

        Deux membres d'un même groupe ne sont pas reliés parce qu'ils sont
        voisins : ce serait inventer un flux que personne n'a dessiné."""
        import copy
        d = copy.deepcopy(GROUPE_DIAG)
        d["connections"] = [{"fromId": "777", "toId": "777",
                             "label": "Boucle " + MARQUE}]
        _sync(app, carto, d)

        liens = self._liens(app, carto)
        assert ("Membre 1 " + MARQUE, "Membre 2 " + MARQUE) not in liens
        assert ("Membre 2 " + MARQUE, "Membre 1 " + MARQUE) not in liens
        assert liens == [], "une flèche vers soi-même a produit des liens : %r" % (liens,)


class TestTousLesCheminsTransmettentLEtatPRECEDENT:
    """⚠️⚠️ Le premier correctif n'avait fermé QUE `/api/save`. **Cinq autres
    chemins** synchronisaient une carto déjà existante sans son passé, et
    réimposaient donc les bandes : appliquer une proposition, importer un
    paquet dans une entité existante, **appliquer un calque**, en désactiver
    un, remplacer sa carto par une carto reçue.

    C'est le signalement A07 — « sauvegarder un calque COMMUN, même sans
    modification, peut remplacer les Garants » : « calque » n'était pas une
    approximation de « carto », ce sont de vraies routes.

    Ce contrôle est GÉNÉRAL, pas une liste de cinq corrections : un septième
    chemin écrit demain retomberait dans le même trou."""

    # Une entité NEUVE n'a pas de passé, et les bandes font alors foi — c'est
    # le comportement voulu à la création. Toute AUTRE synchro passe `ancien`.
    CREATIONS = {"_deposer_copie"}

    def _appels(self):
        import os
        import re
        racine = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Code")
        # ⚠️⚠️ Le dossier EXISTE dans l'arbre d'image — il porte les `.pyc` —
        # mais plus un seul `.py`. La garde posée sur `isdir` passait donc, la
        # recherche ne lisait RIEN, et c'est le garde-fou de volume qui criait :
        # un rouge à chaque exécution sur l'instance, pour une raison qui n'a
        # rien à voir avec ce que ce contrôle vérifie. On compte les SOURCES.
        sources = 0
        if os.path.isdir(racine):
            for _dos, _d, _noms in os.walk(racine):
                sources += sum(1 for n in _noms if n.endswith(".py"))
        if not sources:
            pytest.skip("aucune source Python sous Code/ (arbre d'image)")
        trouves = []
        for dossier, _d, noms in os.walk(racine):
            for nom in noms:
                if not nom.endswith(".py"):
                    continue
                chemin = os.path.join(dossier, nom)
                with open(chemin, encoding="utf-8") as fh:
                    src = fh.read()
                for m in re.finditer(r"(?<!def )_sync_carto_to_db\(", src):
                    # L'appel entier : on équilibre les parenthèses, un
                    # `re` s'arrêterait à la première fermante.
                    i, prof = m.end(), 1
                    while i < len(src) and prof:
                        if src[i] == "(":
                            prof += 1
                        elif src[i] == ")":
                            prof -= 1
                        i += 1
                    enclos = ""
                    for ligne in src[:m.start()].splitlines()[::-1]:
                        if ligne.startswith("def "):
                            enclos = ligne[4:].split("(")[0]
                            break
                    trouves.append((os.path.basename(chemin), enclos,
                                    src[m.start():i]))
        return trouves

    def test_il_y_a_bien_des_appels_a_relire(self):
        """Garde-fou de volume : sans lui, un chemin de recherche cassé
        rendrait ce contrôle vert en ne lisant rien."""
        assert len(self._appels()) >= 7

    def test_aucune_synchro_d_une_carto_existante_n_oublie_son_passe(self):
        fautifs = [(f, fn) for f, fn, appel in self._appels()
                   if "ancien=" not in appel and fn not in self.CREATIONS]
        assert not fautifs, (
            "ces chemins réimposent le rôle de bande comme garant :\n  "
            + "\n  ".join("%s : %s" % (f, fn) for f, fn in fautifs))


class TestLaRouteTransmetLEtatPRECEDENT:
    """⚠️ `/api/save` écrivait `optiqcarto_data` AVANT d'appeler la synchro :
    l'état précédent était déjà perdu quand il fallait le comparer."""

    def test_sauver_par_la_route_preserve_le_garant(self, app, auth_client, carto):
        _sync(app, carto, _diagramme(DANS_QUALITE))
        a = _activite(app, carto)
        _poser_garant_a_la_main(app, a.id, GARANT_MAIN)

        with auth_client.session_transaction() as s:
            s["active_entity_id"] = carto

        r = auth_client.post("/cartography/api/save",
                             json={"diagram": _diagramme(DANS_QUALITE_BOUGEE)})
        assert r.status_code == 200, r.get_data(as_text=True)[:200]

        assert _garants(app, a.id) == [GARANT_MAIN]
