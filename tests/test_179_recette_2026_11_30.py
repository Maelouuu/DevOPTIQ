# -*- coding: utf-8 -*-
"""Recette fonctionnelle du 30/11/2026 — les treize réparations sans arbitrage.

Rapport de recette conduit sur l'environnement DEMO avec le profil
Coordinateur. Chaque constat a été confronté au code avant d'être corrigé ;
ce fichier garde les corrections.

⚠️⚠️ LE DÉFAUT CENTRAL, et il explique les deux premiers points du rapport :
`/api/save` enregistre le diagramme, puis dérive les fiches dans un second
temps — et répondait `ok: true` quand cette dérivation tombait. L'écran
annonçait « Enregistré », l'erreur n'arrivait qu'en toast 1,6 s plus tard, et
la divergence entre la carte et les données passait inaperçue. D'où « le
renommage ne prend qu'à la seconde sauvegarde » et « la fiche d'une activité
supprimée reste consultable ».

Ce qui faisait tomber la dérivation : le bloc de suppression nettoyait dix
tables à la main, et HUIT clés étrangères y manquaient — `task_roles` (le
réalisateur, l'approbateur) et toute la chaîne V1.1, ajoutée au modèle APRÈS
l'écriture de ce bloc.

⚠️ Et ce défaut-là est INVISIBLE sur le moteur de la suite : SQLite n'applique
pas les clés étrangères, donc rien ne lève. Le cliquet porte donc sur ce qui se
voit des DEUX côtés — les lignes orphelines SURVIVENT. C'est la leçon déjà
écrite : quand le défaut est invisible sur SQLite, on garde le mécanisme qui le
ferme, pas le symptôme.
"""
import json
import os

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARQUE = "R179"


def _lire(*bouts):
    """⚠️ Saute si le fichier n'est pas là : un contrôle qui rougit toujours
    n'est plus lu. `static/` et les gabarits SONT dans l'arbre d'image ; les
    sources de `Code/` n'y sont pas."""
    chemin = os.path.join(RACINE, *bouts)
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + "/".join(bouts))
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _js_nu(src):
    """Le JS sans ses commentaires. ⚠️ Un commentaire qui explique un
    correctif CITE forcément ce qu'il corrige : sans ce nettoyage, le cliquet
    s'attrape sur sa propre explication."""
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
    """Le corps d'une fonction, borné sur SON accolade."""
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


# ═══════════════════════════════════════════════════════════════════════════
#  1 · LA SUPPRESSION D'UNE ACTIVITÉ NE LAISSE AUCUNE ORPHELINE
# ═══════════════════════════════════════════════════════════════════════════

class TestLaSuppressionNeLaisseAucuneOrpheline:
    """Le témoin de la recette portait un garant, une tâche, un outil et un
    approbateur ; sa fiche survivait entière. Les contre-essais du rapport
    disaient le facteur sans le nommer : un témoin SANS approbateur se
    supprimait très bien. C'est `task_roles`."""

    @pytest.fixture
    def scene(self, app, ids):
        """Une activité qui porte TOUT ce qui peut pointer vers elle, sur une
        carto à elle. ⚠️ Pas dans l'entité du décor commun : l'entité ACTIVE
        ne revient pas toute seule, et l'échec se lirait ailleurs."""
        from Code.models.models import (Activities, ActivityTechnicalDomain, Data,
                                        Entity, NoteEvaluation, PalierPerformance,
                                        ResultCapabilityLink, ResultDiagnostic,
                                        Role, RoleActivityDomainRequirement,
                                        TechnicalDomain, Task)
        from sqlalchemy import text
        with app.app_context():
            ent = Entity(name="Carto " + MARQUE, owner_id=ids["user_id"])
            db.session.add(ent)
            db.session.commit()

            act = Activities(name="Act " + MARQUE, entity_id=ent.id, shape_id="r179-a")
            role = Role(name="Approbateur " + MARQUE, entity_id=ent.id)
            dom = TechnicalDomain(name_fr="Domaine " + MARQUE, entity_id=ent.id)
            db.session.add_all([act, role, dom])
            db.session.commit()

            tache = Task(name="Tache " + MARQUE, activity_id=act.id)
            db.session.add(tache)
            db.session.commit()

            # La sortie matérialisée : une `Data` sans `shape_id`, ancrée par
            # son producteur — c'est ce que pose le module Compétences.
            sortie = Data(name="Sortie " + MARQUE, type="data", entity_id=ent.id,
                          producer_activity_id=act.id)
            db.session.add(sortie)
            db.session.commit()

            # L'approbateur de la tâche, et son outil : les deux tables
            # d'association que RIEN ne déclarait côté ORM.
            db.session.execute(text(
                "INSERT INTO task_roles (task_id, role_id, status) VALUES (:t,:r,'Approbateur')"),
                {"t": tache.id, "r": role.id})
            db.session.execute(text(
                "INSERT INTO activity_roles (activity_id, role_id, status) VALUES (:a,:r,'Garant')"),
                {"a": act.id, "r": role.id})
            db.session.commit()

            db.session.add_all([
                NoteEvaluation(user_id=ids["user_id"], activity_id=act.id,
                               data_id=sortie.id, eval_number="2", niveau=2),
                PalierPerformance(user_id=ids["user_id"], activity_id=act.id,
                                  data_id=sortie.id, rang=1, cible_valeur=10.0),
                ResultCapabilityLink(activity_id=act.id, data_id=sortie.id,
                                     item_type="SAVOIR", item_id=1),
                ResultDiagnostic(user_id=ids["user_id"], activity_id=act.id,
                                 data_id=sortie.id),
                ActivityTechnicalDomain(activity_id=act.id, domain_id=dom.id),
                RoleActivityDomainRequirement(role_id=role.id, activity_id=act.id,
                                              domain_id=dom.id, required_level=2),
            ])
            db.session.commit()
            d = {"eid": ent.id, "aid": act.id, "tid": tache.id,
                 "rid": role.id, "did": dom.id, "sid": sortie.id}

        yield d

        with app.app_context():
            from Code.models.models import Entity as E
            for modele in (NoteEvaluation, PalierPerformance, ResultCapabilityLink,
                           ResultDiagnostic, ActivityTechnicalDomain,
                           RoleActivityDomainRequirement):
                for o in modele.query.filter_by(activity_id=d["aid"]).all():
                    db.session.delete(o)
            db.session.commit()
            db.session.execute(text("DELETE FROM task_roles WHERE task_id = :t"),
                               {"t": d["tid"]})
            db.session.execute(text("DELETE FROM activity_roles WHERE activity_id = :a"),
                               {"a": d["aid"]})
            db.session.commit()
            for o in Data.query.filter_by(entity_id=d["eid"]).all():
                db.session.delete(o)
            for o in Task.query.filter_by(activity_id=d["aid"]).all():
                db.session.delete(o)
            for o in Activities.query.filter_by(entity_id=d["eid"]).all():
                db.session.delete(o)
            for o in RoleActivityDomainRequirement.query.filter_by(role_id=d["rid"]).all():
                db.session.delete(o)
            for o in Role.query.filter(Role.name.like("%" + MARQUE)).all():
                db.session.delete(o)
            for o in TechnicalDomain.query.filter(TechnicalDomain.name_fr.like("%" + MARQUE)).all():
                db.session.delete(o)
            e = db.session.get(E, d["eid"])
            if e:
                db.session.delete(e)
            db.session.commit()

    def _supprimer(self, app, eid):
        """La carto est enregistrée SANS la forme : c'est le geste du rapport
        (« Supprimer la forme, puis sauvegarder »)."""
        from Code.models.models import Entity
        from Code.routes.cartography_editor import _sync_carto_to_db
        vide = {"shapes": [], "bands": [], "connections": []}
        with app.app_context():
            e = db.session.get(Entity, eid)
            _sync_carto_to_db(e, vide, ancien=e.optiqcarto_data)
            e.optiqcarto_data = json.dumps(vide, ensure_ascii=False)
            db.session.commit()

    def test_aucune_ligne_ne_survit_a_la_suppression(self, app, scene):
        """⚠️ C'est LE cliquet de la journée. Sur SQLite rien ne lève — les
        orphelines SURVIVENT simplement, et c'est ce qu'on mesure. Sur
        PostgreSQL la clé étrangère fait tomber toute la dérivation, et le
        premier contrôle ci-dessous tombe aussi."""
        from sqlalchemy import text
        from Code.models.models import (Activities, ActivityTechnicalDomain,
                                        NoteEvaluation, PalierPerformance,
                                        ResultCapabilityLink, ResultDiagnostic,
                                        RoleActivityDomainRequirement, Task)
        self._supprimer(app, scene["eid"])

        with app.app_context():
            assert db.session.get(Activities, scene["aid"]) is None, (
                "l'activité survit : la dérivation est tombée")
            assert db.session.get(Task, scene["tid"]) is None

            for table, col in (("task_roles", "task_id"), ("task_tools", "task_id")):
                n = db.session.execute(
                    text("SELECT COUNT(*) FROM %s WHERE %s = :i" % (table, col)),
                    {"i": scene["tid"]}).scalar()
                assert n == 0, "%s : %d ligne(s) orpheline(s)" % (table, n)

            n = db.session.execute(
                text("SELECT COUNT(*) FROM activity_roles WHERE activity_id = :a"),
                {"a": scene["aid"]}).scalar()
            assert n == 0, "activity_roles : %d orpheline(s)" % n

            for modele in (NoteEvaluation, PalierPerformance, ResultCapabilityLink,
                           ResultDiagnostic, ActivityTechnicalDomain,
                           RoleActivityDomainRequirement):
                n = modele.query.filter_by(activity_id=scene["aid"]).count()
                assert n == 0, "%s : %d orpheline(s)" % (modele.__tablename__, n)

    def test_la_sortie_materialisee_se_DETACHE(self, app, scene):
        """⚠️ Elle se détache, elle ne s'efface pas : la colonne est nullable,
        et effacer la ligne demanderait de traiter tout ce qui porte un
        `data_id`. Une sortie sans producteur est hors de portée des lectures."""
        from Code.models.models import Data
        self._supprimer(app, scene["eid"])
        with app.app_context():
            sortie = db.session.get(Data, scene["sid"])
            assert sortie is not None, "la sortie a été effacée, pas détachée"
            assert sortie.producer_activity_id is None

    def test_aucune_table_NOUVELLE_ne_pointe_vers_activities_sans_etre_prevue(self):
        """⚠️ Le filet pour la NEUVIÈME table. La liste de nettoyage est tenue
        à la main, et sept tables ont été ajoutées au modèle sans que personne
        ne la complète. Celle qu'on ajoutera demain tombe ici.

        Ce contrôle lit `db.metadata`, jamais une source : il tourne donc aussi
        dans l'arbre d'image."""
        from Code.models.models import Activities  # noqa: F401  (peuple metadata)

        # Ce que la cascade ORM d'`Activities` emporte toute seule.
        par_cascade = {"tasks", "competencies", "softskills", "constraints",
                       "savoirs", "savoir_faires", "aptitudes"}
        # Ce que le bloc de suppression nettoie, ou détache, EXPLICITEMENT.
        explicites = {
            "activity_roles", "task_roles", "task_tools", "competency_evaluation",
            "time_project_line", "time_role_line", "time_weakness",
            "cross_carto_liaisons", "time_analysis", "links", "data",
            "notes_evaluation", "paliers_performance", "result_capability_links",
            "result_diagnostics", "activity_technical_domains",
            "role_activity_domain_requirements",
        }
        # Ce que le SGBD emporte lui-même.
        par_sgbd = {"task_link_assignments"}

        prevues = par_cascade | explicites | par_sgbd
        oubliees = set()
        for table in db.metadata.tables.values():
            for col in table.columns:
                for fk in col.foreign_keys:
                    cible = fk.target_fullname.split(".")[0]
                    if cible in ("activities", "tasks") and table.name not in prevues:
                        oubliees.add("%s.%s" % (table.name, col.name))

        assert not oubliees, (
            "ces tables pointent vers activities/tasks et ne sont nettoyées par "
            "personne quand une sauvegarde carto supprime une activité : "
            + ", ".join(sorted(oubliees))
            + " — complétez le bloc de suppression de `_do_sync`, puis cette liste.")

    def test_le_jeu_de_tables_surveille_est_consequent(self):
        """Garde-fou de VOLUME : si les repères changeaient et que le contrôle
        ci-dessus ne relevait plus rien, il passerait au vert sans rien lire."""
        from Code.models.models import Activities  # noqa: F401
        n = sum(1 for t in db.metadata.tables.values() for c in t.columns
                for fk in c.foreign_keys
                if fk.target_fullname.split(".")[0] in ("activities", "tasks"))
        assert n >= 20, "seulement %d clés étrangères relevées" % n


# ═══════════════════════════════════════════════════════════════════════════
#  2 · UNE DÉRIVATION ÉCHOUÉE NE S'ANNONCE PAS « ENREGISTRÉ »
# ═══════════════════════════════════════════════════════════════════════════

class TestLaSauvegardeNAnnoncePasUnSucces:

    def test_la_pastille_de_succes_ne_part_pas_sur_un_echec(self):
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "async function saveJSON()")
        assert "data.sync_warning" in corps
        i = corps.index("data.sync_warning")
        # Ce qui suit immédiatement doit CACHER la pastille, pas l'afficher.
        suite = corps[i:i + 400]
        assert "_hideSavePopup()" in suite, (
            "un échec de dérivation doit retirer la pastille, pas annoncer « Enregistré »")
        assert "_showSavePopup('done')" not in suite.split("return true")[0]

    def test_le_message_est_PERSISTANT(self):
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "async function saveJSON()")
        assert "showToast(_L('editor.sync_echec'), 0)" in corps, (
            "2,2 secondes ne suffisent pas pour « vos fiches n'ont pas suivi »")

    def test_showToast_naccepte_quune_duree_NUMERIQUE(self):
        """⚠️ Un appel historique passait `'warn'` en second argument. Pris
        pour une durée, `setTimeout(…, 'warn')` vaut zéro et le message
        disparaîtrait aussitôt."""
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function showToast(msg, duree)")
        assert "typeof duree === 'number'" in corps

    def test_le_report_dans_les_calques_nest_pas_propose_sur_un_echec(self):
        """Une modale par-dessus l'alerte la masquerait, et il y a d'abord un
        problème à regarder."""
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "async function saveJSON()")
        avant_echec = corps[:corps.index("data.sync_warning")]
        assert "_offerMasterPropagation" not in avant_echec
        entre = corps[corps.index("data.sync_warning"):]
        entre = entre[:entre.index("return true")]
        assert "_offerMasterPropagation" not in entre

    def test_les_deux_langues_portent_le_message(self):
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            assert "editor.sync_echec" in TRANSLATIONS[langue]
        assert (TRANSLATIONS["fr"]["editor.sync_echec"]
                != TRANSLATIONS["en"]["editor.sync_echec"])


# ═══════════════════════════════════════════════════════════════════════════
#  3 · LE DIAGNOSTIC CONNAÎT LES GROUPES (le jumeau d'A09)
# ═══════════════════════════════════════════════════════════════════════════

class TestLeDiagnosticConnaitLesGroupes:
    """« Deux activités reliées au travers d'un groupe sont signalées sans
    connexion » — alors que leurs fiches portent bien la donnée entrante. Le
    serveur sait depuis le correctif A09 ; l'éditeur ne savait pas."""

    def test_les_membres_du_groupe_comptent_comme_connectes(self):
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function runCartoCheck()")
        assert "state.groups" in corps, (
            "le diagnostic ignore les groupes : un bout de flèche peut viser "
            "le CADRE d'un groupe, pas une forme")
        assert "shapeIds" in corps
        # Le développement se fait AVANT le test d'isolement.
        assert corps.index("shapeIds") < corps.index("'isolated'")

    def test_la_regle_est_celle_du_serveur(self):
        """`_do_sync` lit `diagram.groups` sans filtrer `isPile` : deux règles
        finiraient par dire deux choses de la même flèche."""
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function runCartoCheck()")
        bloc = corps[:corps.index("'isolated'")]
        assert "isPile" not in bloc


# ═══════════════════════════════════════════════════════════════════════════
#  4 · L'EXPORT PDF
# ═══════════════════════════════════════════════════════════════════════════

class TestLExportPDF:
    """« Deux essais affichent Erreur de rendu SVG. Aucun fichier PDF et aucun
    dialogue d'impression. L'export SVG de la même carte aboutit. » Les deux
    fonctions construisent le MÊME document : le défaut est dans le canal."""

    def test_srcdoc_se_pose_AVANT_l_insertion(self):
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function exportPDF()")
        assert corps.index("frame.srcdoc") < corps.index("document.body.appendChild(frame)"), (
            "insérer l'iframe d'abord charge `about:blank`, dont l'événement "
            "`load` consommait l'écouteur")

    def test_lecouteur_nest_pas_a_usage_unique(self):
        """Un document sans `<img>` est le `about:blank` initial, pas une
        erreur : on l'ignore et on attend le vrai."""
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function exportPDF()")
        charge = corps[corps.index("frame.addEventListener('load'"):]
        charge = charge[:charge.index("frame.srcdoc")]
        assert "{ once: true }" not in charge
        assert "if (!img) return;" in charge

    def test_le_silence_se_DIT(self):
        js = _js_nu(_lire("static", "optiqcarto", "editor.js"))
        corps = _corps(js, "function exportPDF()")
        assert "if (!imprime) showToast(_L('editor.print_error'))" in corps, (
            "sans filet, un export qui ne vient pas laisse un bouton muet")


# ═══════════════════════════════════════════════════════════════════════════
#  5 · TEM-01 — UNE OCCURRENCE NE COMPTE PAS LA FRÉQUENCE
# ═══════════════════════════════════════════════════════════════════════════

class TestLaChargeParOccurrence:
    """« 30 minutes, 2 personnes : la valeur Par occurrence passe de 2 h à 1 h
    puis à 2 h quand on fait varier la fréquence. Une occurrence représente
    toujours 1 h de travail. »"""

    def test_le_kpi_par_occurrence_ignore_la_frequence(self):
        js = _js_nu(_lire("static", "js", "time.js"))
        corps = _corps(js, "function majResultatActivite()")
        decl = corps[corps.index("const parOcc"):corps.index("const parPeriode")]
        assert "act-frequency" not in decl, (
            "« Par occurrence » comptait la fréquence : c'était la charge de la PÉRIODE")
        assert "act-people" in decl
        assert "updateKpi('act-total', fmtH(parOcc))" in corps

    def test_l_annuel_compte_TOUJOURS_la_frequence(self):
        """Le total annuel était juste : il le reste."""
        js = _js_nu(_lire("static", "js", "time.js"))
        corps = _corps(js, "function majResultatActivite()")
        per = corps[corps.index("const parPeriode"):corps.index("const an")]
        assert "act-frequency" in per
        assert "annuelMinutes(parPeriode" in corps


# ═══════════════════════════════════════════════════════════════════════════
#  6 · TEM-02 / TEM-03 — LE PÉRIMÈTRE ET LA SOMME DU TABLEAU DE BORD
# ═══════════════════════════════════════════════════════════════════════════

class _Carto:
    """Une carto à soi, active le temps du cas."""

    def __init__(self, client, ids):
        self.client, self.ids = client, ids
        self.actes, self.analyses = [], []

    def __enter__(self):
        from Code.models.models import Entity
        self.ent = Entity(name="TM-179-%d" % id(self), owner_id=self.ids["user_id"])
        db.session.add(self.ent)
        db.session.commit()
        with self.client.session_transaction() as sess:
            self.avant = sess.get("active_entity_id")
            sess["active_entity_id"] = self.ent.id
        return self

    def activite(self, nom, subtype=None):
        from Code.models.models import Activities
        a = Activities(name=nom, entity_id=self.ent.id, shape_subtype=subtype)
        db.session.add(a)
        db.session.commit()
        self.actes.append(a)
        return a

    def analyse(self, act, minutes, periode, recurrence="annuel"):
        from Code.models.models import TimeAnalysis
        x = TimeAnalysis(type="activity", activity_id=act.id, duration=minutes,
                         frequency=1, nb_people=1, recurrence=recurrence,
                         periode=periode)
        db.session.add(x)
        db.session.commit()
        self.analyses.append(x)
        return x

    def __exit__(self, *_):
        from Code.models.models import Entity
        # ⚠️ On REPOSE une entité : `auth_client` la met avec `setdefault`,
        # donc il ne corrigerait pas une valeur laissée derrière.
        with self.client.session_transaction() as sess:
            sess["active_entity_id"] = (self.avant if self.avant is not None
                                        else self.ids["entity_id"])
        for o in self.analyses:
            db.session.delete(o)
        db.session.commit()
        for o in self.actes:
            db.session.delete(o)
        db.session.commit()
        e = db.session.get(Entity, self.ent.id)
        if e:
            db.session.delete(e)
        db.session.commit()


class TestLePerimetreDuTableauDeBord:
    """TEM-02 : « L'analyse compte 29 activités, dont Commercial costing,
    externe. La liste locale comptait alors 21 fiches. » 3 760 h extrapolées
    en trop."""

    def test_les_activites_HACHUREES_sortent_du_perimetre(self, app, auth_client, ids):
        with app.app_context(), _Carto(auth_client, ids) as c:
            c.activite("TM179 interne")
            c.activite("TM179 externe", subtype="external")
            c.activite("TM179 extco", subtype="extco")
            j = auth_client.get("/temps/api/tableau_de_bord").get_json()
            assert j["couverture"]["total"] == 1, (
                "une forme hachurée appartient à une AUTRE carto : elle n'aura "
                "jamais de charge ici et gonfle l'extrapolation pour toujours")

    def test_le_filtre_est_le_MEME_que_la_page_activites(self):
        """Il n'en existe qu'une implémentation, et elle vit à côté de sa
        constante.

        ⚠️ Avec `literal_binds` : sans lui, `str(query)` laisse la liste `IN`
        sous forme de paramètre, et une seconde liste INCOMPLÈTE rendrait la
        même chaîne — le contrôle passerait au vert sans rien garder."""
        from Code.socle_activites import de_la_carto, HORS_CARTO
        from Code.routes.activities_view import _de_la_carto
        from Code.models.models import Activities

        def sql(q):
            return str(q.statement.compile(compile_kwargs={"literal_binds": True}))

        assert sql(de_la_carto(Activities.query)) == sql(_de_la_carto(Activities.query))
        for sous_type in HORS_CARTO:
            assert "'%s'" % sous_type in sql(de_la_carto(Activities.query))


class TestUneSeuleMesureParActivite:
    """TEM-03, aux chiffres du rapport : 60 min en octobre puis 120 min en
    novembre, une personne, une fois par an. Le tableau cumulait 3 h, comptait
    « 1 sur 6 » et extrapolait 15 h — soit 18 h au total."""

    def test_deux_mois_ne_s_additionnent_pas(self, app, auth_client, ids):
        with app.app_context(), _Carto(auth_client, ids) as c:
            a = c.activite("TM179 mesuree")
            for _ in range(5):
                c.activite("TM179 vide %d" % _)
            c.analyse(a, 60, "2026-10")
            c.analyse(a, 120, "2026-11")
            j = auth_client.get("/temps/api/tableau_de_bord").get_json()
            assert j["charge"]["annuel_min"] == 120, (
                "deux analyses de la même activité sur deux mois sont deux "
                "TENTATIVES, pas deux charges")
            assert j["couverture"]["chiffrees"] == 1
            assert j["couverture"]["total"] == 6
            # La moyenne porte alors sur la bonne charge.
            assert j["couverture"]["moyenne_min"] == 120
            assert j["couverture"]["estime_min"] == 600

    def test_la_PLUS_RECENTE_lemporte(self, app, auth_client, ids):
        """La période d'abord, l'identifiant ensuite — donc l'ordre de saisie
        ne décide pas."""
        with app.app_context(), _Carto(auth_client, ids) as c:
            a = c.activite("TM179 ordre")
            c.analyse(a, 120, "2026-11")   # la plus récente, saisie d'abord
            c.analyse(a, 60, "2026-10")
            j = auth_client.get("/temps/api/tableau_de_bord").get_json()
            assert j["charge"]["annuel_min"] == 120

    def test_une_periode_NULLE_est_la_plus_ancienne(self, app, auth_client, ids):
        """Les lignes d'avant la colonne, que la reprise ne peut pas dater : on
        ne sait pas de quel mois elles parlent."""
        with app.app_context(), _Carto(auth_client, ids) as c:
            a = c.activite("TM179 sans mois")
            c.analyse(a, 999, None)
            c.analyse(a, 60, "2026-10")
            j = auth_client.get("/temps/api/tableau_de_bord").get_json()
            assert j["charge"]["annuel_min"] == 60

    def test_la_liste_les_montre_TOUTES_et_dit_laquelle_compte(self, app, auth_client, ids):
        """Il faut pouvoir rouvrir une analyse ; et deux lignes de 1 h et 2 h
        sous un total de 2 h se lisent comme une erreur de calcul."""
        with app.app_context(), _Carto(auth_client, ids) as c:
            a = c.activite("TM179 deux")
            c.analyse(a, 60, "2026-10")
            c.analyse(a, 120, "2026-11")
            j = auth_client.get("/temps/api/tableau_de_bord").get_json()
            lignes = j["par_activite"]
            assert len(lignes) == 2
            comptees = [x for x in lignes if x.get("comptee")]
            assert len(comptees) == 1
            assert comptees[0]["periode"] == "2026-11"

    def test_l_ecran_porte_la_pastille(self):
        js = _js_nu(_lire("static", "js", "time.js"))
        assert "a.comptee === false" in js
        assert "tm_remplacee" in js
        gab = _lire("Code", "routes", "templates", "time_dashboard.html")
        assert "tm_remplacee:" in gab, "la clé n'est pas injectée"

    def test_l_aide_ne_parle_plus_dun_bouton_RETIRE(self):
        """Le bouton « Calculer » a disparu le 13/10 : l'écran recalcule
        pendant la saisie."""
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            aide = TRANSLATIONS[langue]["time.fw_results_empty"]
            assert "alculer" not in aide and "alculate" not in aide, aide


# ═══════════════════════════════════════════════════════════════════════════
#  7 · COM-01 / COM-02
# ═══════════════════════════════════════════════════════════════════════════

class TestLaCouvertureNulleNeSAffichePas:
    """« Le dossier annonce null % » — une seule expression non gardée, quand
    ses trois voisines l'étaient."""

    def test_le_pourcentage_de_la_vue_densemble_est_garde(self):
        js = _js_nu(_lire("static", "js", "competences_v2.js"))
        assert "${ap.couverture}&nbsp;%" not in js, (
            "`couverture` est NULLE tant que rien n'est évalué")
        assert "estNul(ap.couverture)" in js


class TestLeRetraitDeLaDerniereEtapeSeGarde:
    """COM-02 : « Après le retrait, Pas encore de plan apparaît et le bouton
    Enregistrer disparaît. À la réouverture, l'étape est revenue. »"""

    def test_le_pied_reste_quand_il_y_a_un_ecart(self):
        js = _js_nu(_lire("static", "js", "competences_v2.js"))
        corps = _corps(js, "function renderPlan()")
        vide = corps[corps.index("blocVide()"):corps.index("return;")]
        assert "pied()" in vide, (
            "sans le pied, le retrait de la dernière étape ne peut JAMAIS être gardé")
        assert "p.activites.length ?" in vide, (
            "sur un rôle SANS écart il n'y a rien à proposer ni à enregistrer")

    def test_le_bouton_reste_quand_un_plan_est_STOCKE(self):
        js = _js_nu(_lire("static", "js", "competences_v2.js"))
        corps = _corps(js, "function pied()")
        assert "state.plan.stocke" in corps
        assert "plan_vider" in corps, "son libellé doit dire ce qu'il fait"

    def test_enregistrer_un_plan_VIDE_le_supprime(self):
        js = _js_nu(_lire("static", "js", "competences_v2.js"))
        corps = _corps(js, "async function enregistrerPlan()")
        assert "method: 'DELETE'" in corps, (
            "un plan sans étape n'est pas un plan — et l'écran dit déjà "
            "« Pas encore de plan »")
        assert corps.index("DELETE") < corps.index("/plan/enregistrer")

    def test_l_etat_stocke_vient_du_serveur(self):
        js = _js_nu(_lire("static", "js", "competences_v2.js"))
        assert "stocke: !!d.updated_at" in js

    def test_les_deux_cles_sont_dans_les_deux_langues(self):
        js = _lire("static", "js", "competences_v2.js")
        for cle in ("plan_vider", "plan_vide_ok"):
            assert js.count(cle + ":") == 2, (
                "%s doit exister en français ET en anglais" % cle)


# ═══════════════════════════════════════════════════════════════════════════
#  8 · LES LIBELLÉS QUI MENTAIENT
# ═══════════════════════════════════════════════════════════════════════════

class TestLaCartoOuverteDitPourquoi:
    """A02 : « La matrice affiche Ouverte à tous même quand Champion ou
    Utilisateur est décoché. »

    ⚠️ Le drapeau dit VRAI — `can_read` rend la main dès qu'aucun rôle n'est
    coché, quels que soient les paliers. Ce qui manquait, c'est le POURQUOI :
    les paliers n'OUVRENT qu'en plus, ils ne restreignent jamais. On ne touche
    donc pas à la règle, on explique le drapeau."""

    def test_la_regle_na_pas_bouge(self, app, ids):
        """Une carto commune sans aucun rôle autorisé EST ouverte à tous."""
        from Code.carto_access import can_read
        from Code.models.models import Entity, User
        with app.app_context():
            e = Entity(name="A02 " + MARQUE, owner_id=None, is_shared=True)
            db.session.add(e)
            db.session.commit()
            u = db.session.get(User, ids["user_id"])
            assert can_read(e, u) is True
            db.session.delete(e)
            db.session.commit()

    def test_le_drapeau_porte_son_explication(self):
        js = _js_nu(_lire("static", "js", "carto_acces.js"))
        assert "ouverte_pourquoi" in js
        gab = _lire("Code", "routes", "templates", "carto_acces_modal.html")
        assert "ouverte_pourquoi:" in gab, "la clé n'est pas injectée"

    def test_l_explication_dit_les_DEUX_pieges(self):
        from Code.translations import TRANSLATIONS
        for langue, mots in (("fr", ("rôle", "paliers")), ("en", ("role", "Status"))):
            txt = TRANSLATIONS[langue]["map.acces_ouverte_pourquoi"]
            for mot in mots:
                assert mot in txt, (langue, mot, txt)


class TestEchapNEnregistrePas:
    """RH-01 : « Saisir 7 et appuyer sur Échap. L'écran affiche à nouveau —.
    Après rechargement, 7 réapparaît. »

    `Escape` appelle `finir(false)`, qui reconstruit la barre et DÉTACHE le
    champ — ce qui déclenche un `blur`, donc `finir(true)`, qui enregistre."""

    def test_finir_ne_tourne_quune_fois(self):
        js = _js_nu(_lire("static", "js", "gestion_rh.js"))
        i = js.index("const finir = async (garder) =>")
        corps = js[i:i + 320]
        assert "if (fini) return;" in corps, (
            "l'annulation enregistrait, et Entrée envoyait la requête deux fois")
        assert "fini = true;" in corps

    def test_les_deux_ecouteurs_restent(self):
        """Le correctif ne doit pas retirer la sauvegarde au `blur` : c'est le
        geste normal quand on clique ailleurs."""
        js = _js_nu(_lire("static", "js", "gestion_rh.js"))
        assert "champ.addEventListener('blur', () => finir(true));" in js
        assert "if (ev.key === 'Escape') finir(false);" in js


class TestLaPageOutilsEstTraduite:
    """A06 / A10 : « Dans la gestion des outils en français, le chargement
    affiche Loading tools…. Une entité sans outil affiche No tools yet. »

    La page entière était en anglais — 834 lignes, aucun catalogue."""

    # ⚠️ Quatre restes trouvés le 01/12 en reprenant ce fichier pour la mise en
    # commun des outils : ils n'étaient pas dans cette liste, donc le cliquet
    # ne les voyait pas. Un inventaire ne garde que ce qu'on y écrit.
    ANGLAIS = ("Loading tools", "No tools yet", "Could not load the tool list",
               "No description", "Edit name", "Edit description",
               "Network error.", "Danger zone", "Select all", "Delete tool",
               "Manage / Delete", "This tool is not used in any task",
               "Usages (", "> Loading")

    def test_aucune_chaine_anglaise_ne_reste(self):
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        restes = [m for m in self.ANGLAIS if m in js]
        assert not restes, "encore en dur : " + ", ".join(restes)

    def test_laccesseur_rend_la_CLE_quand_elle_manque(self):
        """⚠️ Jamais un repli en dur : un repli ne se voit pas, et c'est
        exactement ce qui a laissé cette page en anglais."""
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        corps = _corps(js, "function GO_T(cle)")
        assert "(cle in c) ? c[cle] : cle" in corps

    def test_laccesseur_est_declare_avec_function(self):
        """⚠️ `file-picker.js` partage cette portée globale : un `const`
        répété lèverait une SyntaxError qui couperait tout le script."""
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        assert "function GO_T(" in js
        assert "const GO_T" not in js

    def test_toutes_les_cles_lues_sont_INJECTEES(self):
        import re
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        gab = _lire("Code", "routes", "templates", "gestion_outils.html")
        lues = set(re.findall(r'GO_T\("(\w+)"\)', js))
        lues |= {c + s for c in re.findall(r'GO_N\("(\w+)"', js) for s in ("_1", "_n")}
        assert len(lues) >= 30, "seulement %d clés relevées" % len(lues)
        manquantes = sorted(c for c in lues if (c + ":") not in gab)
        assert not manquantes, "non injectées : " + ", ".join(manquantes)

    def test_toutes_les_cles_existent_dans_les_DEUX_langues(self):
        import re
        from Code.translations import TRANSLATIONS
        gab = _lire("Code", "routes", "templates", "gestion_outils.html")
        cles = set(re.findall(r"t\('(tools\.js_\w+)'\)", gab))
        assert len(cles) >= 30
        for langue in ("fr", "en"):
            manquantes = sorted(c for c in cles if c not in TRANSLATIONS[langue])
            assert not manquantes, (langue, manquantes)

    def test_aucune_traduction_anglaise_nest_recopiee_du_francais(self):
        from Code.translations import TRANSLATIONS
        pareilles = [c for c in TRANSLATIONS["fr"]
                     if c.startswith("tools.js_")
                     and TRANSLATIONS["fr"][c] == TRANSLATIONS["en"].get(c)
                     and c not in ("tools.js_lbl_desc",)]
        assert not pareilles, "non traduites : " + ", ".join(sorted(pareilles))

    def test_le_libelle_du_bandeau_nest_plus_ecrase(self):
        """Ce JS écrasait `tools.count_label`, pourtant traduit par le
        gabarit, avec un « tool/tools » en dur."""
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        assert 'tool${toolsCache.length !== 1 ? "s" : ""}' not in js
        assert 'GO_N("js_n", toolsCache.length)' in js


class TestLaPageOutilsNommeSonEntite:
    """A05 : « L'écran affiche seulement Gestion des outils. Le nom de l'entité
    active manque au titre, ce qui empêche de vérifier le périmètre. »

    ⚠️ RENVERSÉ depuis que les outils sont COMMUNS à l'entreprise
    (`Code/outils_communs.py`) : le catalogue n'a plus de périmètre de carto, et
    nommer l'entité active ferait croire à un cadrage qui n'existe plus. Le
    reproche, lui, reste traité — l'écran DIT son périmètre, c'est juste que
    celui-ci a changé. On réécrit le cas sur la vérité neuve plutôt que de le
    supprimer : supprimé, il ne garderait plus rien non plus.
    """

    def test_le_sous_titre_dit_que_le_catalogue_est_celui_de_lentreprise(
            self, app, auth_client, ids):
        """⚠️ On épingle un FRAGMENT sans apostrophe, et dans les DEUX langues.

        Jinja échappe la valeur rendue (« l'entreprise » devient
        « l&#39;entreprise »), et la langue de `auth_client` dépend du fichier
        joué avant — la session est partagée par toute la suite.
        """
        from Code.models.models import Entity
        r = auth_client.get("/gestion_outils/")
        assert r.status_code == 200
        page = r.get_data(as_text=True)
        assert ("un outil vaut pour toutes les cartos" in page
                or "one tool counts for every map" in page), \
            "le sous-titre ne dit pas que le catalogue est commun"
        # et il ne nomme SURTOUT plus une carto : ce serait annoncer un
        # périmètre que la page n'applique plus.
        with app.app_context():
            nom = db.session.get(Entity, ids["entity_id"]).name
        assert ("%s ·" % nom) not in page


class TestLaPieceJointePorteSonNom:
    """« Le lien est dépourvu de libellé et son infobulle affiche
    Ouvrir : /utils/file/1. Le nom du fichier devrait être lisible. »"""

    def test_lapi_rend_le_nom_lisible(self, app, auth_client, ids):
        from Code.models.models import FileBlob, Tool
        with app.app_context():
            blob = FileBlob(filename="mode-operatoire.pdf",
                            mimetype="application/pdf", data=b"%PDF-1.4 ")
            db.session.add(blob)
            db.session.commit()
            outil = Tool(name="Outil " + MARQUE, entity_id=ids["entity_id"],
                         file_path="/utils/file/%d" % blob.id)
            db.session.add(outil)
            db.session.commit()
            bid, oid = blob.id, outil.id

        j = auth_client.get("/gestion_outils/api/tools").get_json()
        ligne = [t for t in j if t["id"] == oid]
        assert ligne, "l'outil n'est pas servi"
        assert ligne[0]["file_name"] == "mode-operatoire.pdf", (
            "la fiche n'affichait que le chemin, qui ne dit rien de ce qu'on ouvre")

        with app.app_context():
            o = db.session.get(Tool, oid)
            if o:
                db.session.delete(o)
            b = db.session.get(FileBlob, bid)
            if b:
                db.session.delete(b)
            db.session.commit()

    def test_lecran_affiche_le_nom(self):
        js = _js_nu(_lire("static", "js", "gestion_outils.js"))
        assert "tool.file_name" in js
        assert "tool-card__file-name" in js

    def test_le_cout_ne_grandit_pas_avec_le_nombre_doutils(self, app, auth_client, ids):
        """⚠️ Résolu en UNE requête pour tous les outils, jamais une par
        fiche."""
        from Code.models.models import FileBlob, Tool
        from sqlalchemy import event

        def compter():
            vues = []
            moteur = db.engine

            def avant(conn, cur, stmt, params, ctx, many):
                if "file_blobs" in stmt.lower():
                    vues.append(stmt)
            event.listen(moteur, "before_cursor_execute", avant)
            try:
                auth_client.get("/gestion_outils/api/tools")
            finally:
                event.remove(moteur, "before_cursor_execute", avant)
            return len(vues)

        # ⚠️ Les IDENTIFIANTS, pas les objets : lire `.id` sur une instance
        # détachée lève (`DetachedInstanceError`).
        with app.app_context():
            poses = []
            for i in range(4):
                b = FileBlob(filename="f%d.txt" % i, mimetype="text/plain", data=b"x")
                db.session.add(b)
                db.session.commit()
                t = Tool(name="Outil %d %s" % (i, MARQUE), entity_id=ids["entity_id"],
                         file_path="/utils/file/%d" % b.id)
                db.session.add(t)
                db.session.commit()
                poses += [(Tool, t.id), (FileBlob, b.id)]

        n = compter()
        assert n <= 1, "%d requêtes sur file_blobs : une par outil" % n

        with app.app_context():
            for modele, oid in poses:
                x = db.session.get(modele, oid)
                if x:
                    db.session.delete(x)
            db.session.commit()


class TestLeRefusDeProposerCompetences:
    """« Proposer Compétences affiche Impossible d'obtenir des propositions
    (voir console) », là où les trois autres assistants disent que la clé IA
    manque. Un utilisateur métier n'a pas de console."""

    def test_le_client_lit_le_corps_meme_sur_un_refus(self):
        js = _js_nu(_lire("static", "js", "competencies.js"))
        corps = _corps(js, "function proposeSkills(activityData)")
        assert "JSON.parse(texte)" in corps, (
            "on jetait avant d'avoir lu le motif, que la route porte déjà")
        # Et le motif passe par la voie commune.
        assert "optiqAiCheck" in corps

    def test_la_route_porte_un_motif_RECONNAISSABLE(self, app, auth_client, ids):
        """Sans clé, elle rend déjà « Clé IA non renseignée. » — reconnu par
        `optiqAiCheck`."""
        r = auth_client.post("/skills/propose", json={
            "id": ids["activity_id"], "name": "x", "tools": [],
            "tasks": [{"name": "t179"}],
        })
        texte = r.get_data(as_text=True)
        assert ("Cl" in texte and "IA" in texte) or "AI key" in texte, texte
