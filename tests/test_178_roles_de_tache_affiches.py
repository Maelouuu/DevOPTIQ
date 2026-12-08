# -*- coding: utf-8 -*-
"""« J'ajoute un rôle approbateur, il est là, je recharge, il a disparu. »

Signalé sur DEMO OPTIQ alors que staging, AU MÊME COMMIT, se comportait bien.
Rien n'était perdu en base : les badges de rôle étaient remplis par un
`<script>` inline posé PAR TÂCHE dans `tasks_partial.html`, sur
`DOMContentLoaded`.

Or la liste des activités arrive par lots de 20, et « charger plus » comme la
recherche injectent leur HTML en TEXTE (`insertAdjacentHTML`, `innerHTML`) :
un `<script>` inséré ainsi n'est JAMAIS exécuté — et l'événement a de toute
façon déjà eu lieu. Toute activité au-delà de la vingtième, ou atteinte par la
recherche, n'affichait donc aucun badge. L'écart entre les deux instances
n'était pas le code : c'était l'ORDRE ALPHABÉTIQUE des activités de chaque
base, qui décidait si l'activité testée tombait dans le premier lot.

Les badges sont désormais rendus par le SERVEUR, comme ceux des outils.
"""
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GABARITS = os.path.join(RACINE, "Code", "routes", "templates")
STATIC = os.path.join(RACINE, "static")


def _lire(*bouts):
    chemin = os.path.join(*bouts)
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + chemin)
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _jinja_nu(src):
    """Sans les commentaires Jinja ni HTML.

    ⚠️ Un commentaire qui explique une garde la CITE forcément : sans ce
    nettoyage, le contrôle s'attrape sur sa propre explication. C'est la
    douzième fois que ce piège se présente dans ce dépôt.
    """
    src = re.sub(r"\{#.*?#\}", "", src, flags=re.S)
    return re.sub(r"<!--.*?-->", "", src, flags=re.S)


def _js_nu(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


@pytest.fixture
def scene(app, ids):
    """Une activité au nom unique, sa tâche, et un rôle approbateur dessus.

    ⚠️ Son PROPRE décor, détruit en partant : la base et la session sont
    partagées par toute la suite, et une activité laissée derrière entre dans
    le compteur « sans tâches » et dans les listes des fichiers suivants.
    """
    from Code.extensions import db
    from Code.models.models import Activities, Task, Role, task_roles

    with app.app_context():
        act = Activities(entity_id=ids["entity_id"], name="Zzz Role T178")
        db.session.add(act)
        db.session.flush()
        tache = Task(activity_id=act.id, name="Tache T178", order=1)
        db.session.add(tache)
        role = Role(name="Approbateur T178", hors_carte=True)
        db.session.add(role)
        db.session.flush()
        db.session.execute(task_roles.insert().values(
            task_id=tache.id, role_id=role.id, status="Approbateur"))
        db.session.commit()
        d = {"activite": act.id, "tache": tache.id, "role": role.id,
             "nom": act.name}

    yield d

    with app.app_context():
        db.session.execute(task_roles.delete().where(
            task_roles.c.task_id == d["tache"]))
        for obj in (db.session.get(Task, d["tache"]),
                    db.session.get(Role, d["role"]),
                    db.session.get(Activities, d["activite"])):
            if obj is not None:
                # ⚠️ Objet par objet : `delete(synchronize_session=False)`
                # laisse des objets MORTS dans la session partagée, et le
                # flush suivant tombe en PendingRollbackError — dans un
                # fichier qui ne parle pas du même sujet.
                db.session.delete(obj)
        db.session.commit()


def _html_recherche(auth_client, ids, nom):
    with auth_client.session_transaction() as s:
        s["active_entity_id"] = ids["entity_id"]
    r = auth_client.get("/activities/view/search?q=" + nom.replace(" ", "+"))
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    return r.get_json().get("html") or ""


# ─────────────────────────────────────────────────────────────────────────────
# Le mécanisme : plus aucun badge ne dépend d'un script
# ─────────────────────────────────────────────────────────────────────────────

class TestLesBadgesNeDependentPlusDUnScript:

    def test_le_gabarit_ne_pose_plus_de_script_par_tache(self):
        """Le cœur du défaut. Un `<script>` injecté en texte ne s'exécute pas,
        et `DOMContentLoaded` a déjà eu lieu : deux raisons, même résultat.

        ⚠️ Borné à la BOUCLE des tâches : le fichier porte deux autres
        `<script>`, hors boucle — l'injection de `TASK_I18N` en tête, et le
        câblage du glisser-déposer en pied. Ce dernier souffre du MÊME
        mécanisme (il ne se recâble que par `updateTasks`, donc après un ajout,
        jamais sur une carte venue de « charger plus » ou de la recherche),
        mais c'est une autre fonctionnalité et un autre correctif.
        """
        src = _jinja_nu(_lire(GABARITS, "tasks_partial.html"))
        debut = src.index("{% for task in tasks %}")
        boucle = src[debut:src.index("{% endfor %}", src.index("</li>", debut))]
        assert "<script" not in boucle, (
            "un <script> est posé PAR TÂCHE : injecté par « charger plus » ou "
            "la recherche, il ne tournera jamais")
        assert "loadTaskRolesForDisplay" not in src, (
            "le gabarit appelle encore le chargeur JS pour afficher les badges")

    def test_le_gabarit_rend_les_badges_lui_meme(self):
        src = _jinja_nu(_lire(GABARITS, "tasks_partial.html"))
        bloc = src.split('id="roles-badges-')[1].split("</div>")[0]
        assert "task_roles_map" in bloc, (
            "les badges de rôle ne sont pas rendus par le serveur")
        assert 'class="role-badge"' in bloc

    def test_le_html_de_la_recherche_PORTE_le_badge(self, auth_client, ids, scene):
        """Le contrôle qui compte : la recherche pose son HTML par
        `innerHTML`, donc tout doit être DANS ce HTML."""
        html = _html_recherche(auth_client, ids, scene["nom"])
        assert "Approbateur T178" in html, (
            "le rôle n'est pas dans le HTML de la recherche — c'est exactement "
            "le symptôme rapporté")
        assert 'class="role-badge"' in html

    def test_le_html_du_partial_de_taches_PORTE_le_badge(self, auth_client, scene):
        """Ce partial est renvoyé après chaque ajout ou retrait de tâche, et
        injecté en texte lui aussi : sans les badges dedans, ajouter une tâche
        effaçait tous les rôles de l'activité jusqu'au rechargement."""
        r = auth_client.get("/tasks/%d/render" % scene["activite"])
        assert r.status_code == 200
        html = r.get_data(as_text=True)
        assert "Approbateur T178" in html
        assert 'class="role-badge"' in html

    def test_le_badge_porte_de_quoi_le_retirer(self, auth_client, ids, scene):
        html = _html_recherche(auth_client, ids, scene["nom"])
        assert "deleteRoleFromTask('%d', '%d')" % (
            scene["tache"], scene["role"]) in html


# ─────────────────────────────────────────────────────────────────────────────
# Le coût : une seule requête, et elle ne grandit pas avec les tâches
# ─────────────────────────────────────────────────────────────────────────────

class TestLeCoutNeGranditPas:

    def _compter(self, app, activity_ids):
        from sqlalchemy import event
        from Code.extensions import db
        from Code.routes.activities_view import roles_par_tache

        vues = []

        def _note(conn, cur, stmt, params, ctx, many):
            vues.append((stmt, params))

        with app.app_context():
            event.listen(db.engine, "before_cursor_execute", _note)
            try:
                roles_par_tache(activity_ids)
            finally:
                event.remove(db.engine, "before_cursor_execute", _note)
        return vues

    def test_une_seule_requete(self, app, scene):
        vues = self._compter(app, [scene["activite"]])
        assert len(vues) == 1, (
            "%d requêtes pour lire les rôles de tâche — une par tâche "
            "ramènerait le défaut de coût du tableau global" % len(vues))

    def _params_de_la_lecture(self, app, activity_ids):
        """Les paramètres de la requête qui lit `task_roles`.

        ⚠️ Pas `vues[0]` : un défaut qui calcule d'abord les ids de tâches
        met SA requête en premier, et le cliquet lisait alors celle qui ne
        décide de rien — il restait vert sur le défaut remis.
        """
        vues = [v for v in self._compter(app, activity_ids)
                if "task_roles" in v[0]]
        assert len(vues) == 1, (
            "%d requêtes lisent task_roles" % len(vues))
        return vues[0][1] or ()

    def test_le_nombre_de_PARAMETRES_suit_les_activites_pas_les_taches(
            self, app, ids, scene):
        """⚠️ Le cadrage est un JOIN sur l'ACTIVITÉ : vingt activités portent
        des centaines de tâches, et SQLite borne le nombre de paramètres."""
        from Code.extensions import db
        from Code.models.models import Task

        n_avant = len(self._params_de_la_lecture(app, [scene["activite"]]))
        assert n_avant == 1, (
            "la lecture porte %d paramètres pour UNE activité : elle n'est "
            "pas cadrée par l'activité" % n_avant)

        with app.app_context():
            ajoutees = []
            for i in range(30):
                t = Task(activity_id=scene["activite"], name="T178 extra %d" % i)
                db.session.add(t)
                ajoutees.append(t)
            db.session.commit()
            ids_ajoutes = [t.id for t in ajoutees]

        try:
            n_apres = len(self._params_de_la_lecture(app, [scene["activite"]]))
            assert n_apres == n_avant, (
                "le nombre de paramètres a grandi avec les tâches : "
                "%d → %d" % (n_avant, n_apres))
        finally:
            with app.app_context():
                for tid in ids_ajoutes:
                    obj = db.session.get(Task, tid)
                    if obj is not None:
                        db.session.delete(obj)
                db.session.commit()

    def test_une_liste_vide_ne_demande_RIEN(self, app):
        assert self._compter(app, []) == []


# ─────────────────────────────────────────────────────────────────────────────
# Le libellé suit la LANGUE, la classe CSS suit la DONNÉE
# ─────────────────────────────────────────────────────────────────────────────

class TestLeStatutSAfficheDansLaLangueDeLEcran:

    def test_le_libelle_suit_la_langue(self):
        from Code.translations import role_status_label
        assert role_status_label("Approbateur", "fr") == "Approbateur"
        assert role_status_label("Approbateur", "en") == "Approver"
        assert role_status_label("Réalisateur", "en") == "Doer"

    def test_la_forme_ANGLAISE_deja_en_base_se_lit_aussi(self):
        """La colonne est du texte libre, écrite dans les deux langues au fil
        du temps."""
        from Code.translations import role_status_label
        assert role_status_label("Approver", "fr") == "Approbateur"

    def test_un_statut_inconnu_sAFFICHE_tel_quel(self):
        """Mieux vaut montrer la saisie que la faire disparaître."""
        from Code.translations import role_status_label
        assert role_status_label("Témoin", "en") == "Témoin"
        assert role_status_label("", "en") == ""
        assert role_status_label(None, "en") == ""

    def test_la_classe_CSS_ne_suit_PAS_la_langue(self):
        """⚠️ `activities_list.css` ne déclare que les quatre formes
        françaises normalisées : une classe traduite ne peindrait rien.

        ⚠️⚠️ Ce cas affirmait `role_status_class("Approver") == "approver"` —
        c'est-à-dire le DÉFAUT : aucune feuille ne déclare cette classe, et le
        badge sortait sans couleur. Réécrit sur la vérité neuve : quel que soit
        le dialecte écrit en base, la classe est celle de la FAMILLE.
        """
        from Code.translations import role_status_class
        assert role_status_class("Approbateur") == "approbateur"
        assert role_status_class("Réalisateur") == "realisateur"
        assert role_status_class("Approver") == "approbateur"
        assert role_status_class("Doer") == "realisateur"

    def test_le_dialecte_de_lIMPORT_se_lit(self):
        """⚠️⚠️ `injecter_groupes` écrivait `status='executant'`, qu'aucune
        table ne reconnaissait : le badge d'un réalisateur IMPORTÉ s'affichait
        brut (« executant ») et sans couleur, dans les deux langues. La ligne
        était bien en base — c'est son statut qui ne se lisait pas, et c'est le
        « on ne récupère pas les doer » rapporté par le pilote.

        Mesuré sur le vrai fichier du pilote : 137 liens `executant`.
        """
        from Code.translations import role_status_class, role_status_label
        assert role_status_label("executant", "fr") == "Réalisateur"
        assert role_status_label("executant", "en") == "Doer"
        assert role_status_class("executant") == "realisateur"

    def test_les_quatre_classes_francaises_existent_dans_la_feuille(self):
        """⚠️ L'invariant porte sur TOUS les dialectes écrits en base, pas sur
        les quatre formes canoniques : ce sont les autres qui sortaient sans
        couleur."""
        from Code.translations import _ROLE_STATUTS, role_status_class
        css = _lire(STATIC, "activities_list.css")
        assert len(_ROLE_STATUTS) >= 8, "table trop courte — contrôle aveugle"
        for brut in list(_ROLE_STATUTS) + ["Réalisateur", "Conseil",
                                           "Approbateur", "Ressource"]:
            assert ".role-status-badge.%s" % role_status_class(brut) in css, (
                "le statut %r rend la classe %r, qu'aucune feuille ne déclare"
                % (brut, role_status_class(brut)))

    def test_le_badge_rendu_est_en_ANGLAIS_sur_un_ecran_anglais(
            self, app, auth_client, ids, scene):
        """Bout en bout : c'est le gabarit qui doit appeler le traducteur."""
        with auth_client.session_transaction() as s:
            s["lang"] = "en"
        try:
            html = _html_recherche(auth_client, ids, scene["nom"])
            # ⚠️ On lit le BADGE, pas la page : le formulaire d'ajout porte
            # lui aussi un `<option>Approver</option>`, et un `">Approver<"
            # in html` restait vert alors que le badge affichait le français.
            # La classe, elle, reste la forme FRANÇAISE : c'est la donnée.
            assert 'role-status-badge approbateur">Approver<' in html, (
                "le badge ne porte pas « Approver » avec la classe de la "
                "donnée : statut non traduit, ou classe traduite")
        finally:
            with auth_client.session_transaction() as s:
                s["lang"] = "fr"

    def test_les_deux_TABLES_disent_la_meme_chose(self):
        """⚠️ `roleStatusLabel` (tasks_roles.js) sert après un ajout ou un
        retrait, le Python au rendu de la page : deux tables qui divergent
        feraient changer le libellé d'un badge selon le chemin pris."""
        from Code.translations import _ROLE_STATUTS
        js = _js_nu(_lire(STATIC, "js", "tasks_roles.js"))
        corps = js.split("const table = {")[1].split("}")[0]
        cles_js = set(re.findall(r"'([a-z]+)'\s*:", corps))
        assert cles_js, "la table du JS n'a pas été relue — contrôle aveugle"
        assert cles_js == set(_ROLE_STATUTS), (
            "les deux tables ne couvrent pas les mêmes statuts : "
            "JS %r / Python %r" % (sorted(cles_js), sorted(_ROLE_STATUTS)))
