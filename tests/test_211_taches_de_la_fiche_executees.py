# -*- coding: utf-8 -*-
"""La section TÂCHES de la fiche activité (`tasks.js`, `tasks_roles.js`,
`tools.js`), EXÉCUTÉE dans un vrai navigateur.

Les routes `/tasks/*` et `/tools/*` étaient éprouvées une à une, mais les
~700 lignes de `tasks.js` n'avaient jamais tourné : ajout, modification,
suppression d'une tâche, rafraîchissement partiel (`updateTasks`), réordre par
glisser, sélecteur d'outils, fiche d'outil, rôles d'une tâche.

Deux points ne se voient qu'en exécutant :
  · `updateTasks()` remplace le bloc des tâches et RÉARME le glisser-déposer —
    ce réarmement-là doit viser la même route que celui du premier rendu ;
  · `tasks_roles.js` est chargé APRÈS `tasks.js` et redéfinit cinq de ses
    fonctions : c'est sa version qui répond au clic.

SortableJS vient d'un CDN que le banc ne sert pas : on le remplace par un
double qui garde les options passées, et on appelle son `onEnd` après avoir
déplacé les lignes dans le DOM — exactement ce que fait la vraie librairie.

⚠️ Données jetables : une carto « T211 » à UNE activité, trois tâches, un
outil, un rôle ; tout est supprimé après chaque test.
"""
import uuid

import pytest
from sqlalchemy import text

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T211"

pytestmark = pytest.mark.tasks

# ⚠️ Les croix des badges ne portent qu'une icône Font Awesome, que le banc ne
# sert pas : le bouton y est de largeur nulle, donc « invisible » pour
# Playwright. On les déclenche par `dispatch_event("click")`.
SORTABLE_DOUBLE = """
window.__sortables = [];
window.Sortable = function (el, opts) {
  this.el = el; this.options = opts; window.__sortables.push(this);
};
"""


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def decor(app, ids):
    from Code.models.models import Activities, Entity, Role, Task, Tool
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"Activité {MARQUE} {tag}")
        db.session.add(a)
        db.session.flush()
        t1 = Task(name="Préparer", description="Étape 1", activity_id=a.id)
        t2 = Task(name="L'assembler", description="", activity_id=a.id)
        t3 = Task(name="Contrôler", description="Étape 3", activity_id=a.id)
        cle = Tool(name=f"Clé {MARQUE} {tag}", entity_id=e.id)
        pince = Tool(name=f"Pince {MARQUE} {tag}", entity_id=e.id,
                     description="Serrer")
        role = Role(name=f"Soudeur {MARQUE} {tag}", hors_carte=True)
        db.session.add_all([t1, t2, t3, cle, pince, role])
        db.session.flush()
        t1.tools.append(cle)
        db.session.commit()
        d = {"tag": tag, "entite": e.id, "aid": a.id,
             "t1": t1.id, "t2": t2.id, "t3": t3.id,
             "cle": cle.id, "pince": pince.id, "role": role.id,
             "n_cle": cle.name, "n_pince": pince.name, "n_role": role.name}
    yield d
    with app.app_context():
        db.session.rollback()
        tids = [t.id for t in Task.query.filter_by(activity_id=d["aid"]).all()]
        if tids:
            db.session.execute(text(
                "DELETE FROM task_roles WHERE task_id IN (%s)"
                % ",".join(str(i) for i in tids)))
            for t in Task.query.filter(Task.id.in_(tids)).all():
                t.tools = []
                db.session.delete(t)
        for r in Role.query.filter(Role.name.like(f"%{MARQUE}%")).all():
            db.session.execute(text("DELETE FROM task_roles WHERE role_id=:r"),
                               {"r": r.id})
            db.session.delete(r)
        for t in Tool.query.filter(Tool.name.like(f"%{MARQUE}%")).all():
            db.session.delete(t)
        obj = db.session.get(Activities, d["aid"])
        if obj is not None:
            db.session.delete(obj)
        obj = db.session.get(Entity, d["entite"])
        if obj is not None:
            db.session.delete(obj)
        db.session.commit()


@pytest.fixture
def fiche(app, ids, navigateur, decor):
    f = Fiche(navigateur, _client_flask(app, ids["user_id"], decor["entite"]),
              decor["aid"])
    f.ctx.add_init_script(SORTABLE_DOUBLE)
    yield f
    f.fermer()


def _ouvrir(fiche):
    return fiche.ouvrir(None)


def _noms_affiches(p, aid):
    return p.evaluate(
        """aid => [...document.querySelectorAll(
              `#tasks-list-${aid} > li[data-task-id] .task-name`)]
              .map(e => e.textContent.trim())""", aid)


def _taches(app, aid):
    """Les noms en base, dans l'ordre de la liste rafraîchie."""
    from Code.models.models import Task
    with app.app_context():
        db.session.expire_all()
        ts = Task.query.filter_by(activity_id=aid).all()
        ts.sort(key=lambda t: (t.order if t.order is not None else 0, t.id))
        return [t.name for t in ts]


def _attendre_noms(fiche, noms):
    fiche.attendre(
        """([aid, noms]) => JSON.stringify([...document.querySelectorAll(
              `#tasks-list-${aid} > li[data-task-id] .task-name`)]
              .map(e => e.textContent.trim())) === JSON.stringify(noms)""",
        [fiche.aid, noms])


def _glisser_derniere_en_tete(p, aid):
    """Ce que SortableJS fait au lâcher : les lignes sont déjà déplacées dans
    le DOM quand `onEnd` est appelé."""
    p.evaluate("""aid => {
        const ul = document.getElementById(`tasks-list-${aid}`);
        const lis = ul.querySelectorAll(':scope > li[data-task-id]');
        ul.insertBefore(lis[lis.length - 1], lis[0]);
        const s = window.__sortables.filter(x => x.el === ul).pop();
        s.options.onEnd({});
    }""", aid)


def _roles_de(app, tid):
    with app.app_context():
        return sorted(
            (r[0], r[1]) for r in db.session.execute(text(
                "SELECT role_id, status FROM task_roles WHERE task_id=:t"),
                {"t": tid}).fetchall())


def _outils_de(app, tid):
    from Code.models.models import Task
    with app.app_context():
        db.session.expire_all()
        return sorted(o.id for o in db.session.get(Task, tid).tools)


# ═══════════════════════════════════════════════════════════════════════════
#  CHARGEMENT
# ═══════════════════════════════════════════════════════════════════════════

class TestChargementDesTaches:

    def test_la_section_se_charge_sans_erreur_javascript(self, fiche):
        _ouvrir(fiche)
        assert fiche.erreurs == []

    def test_les_trois_taches_du_decor_sont_listees_dans_l_ordre(self, fiche):
        p = _ouvrir(fiche)
        assert _noms_affiches(p, fiche.aid) == ["Préparer", "L'assembler", "Contrôler"]

    def test_le_badge_d_outil_lie_est_rendu_sur_la_bonne_tache(self, fiche, decor):
        p = _ouvrir(fiche)
        assert p.locator(f"#tools-badges-{decor['t1']} .tool-badge").count() == 1
        assert p.locator(f"#tools-badges-{decor['t2']} .tool-badge").count() == 0

    def test_le_glisser_deposer_est_arme_sur_la_liste_au_chargement(self, fiche):
        p = _ouvrir(fiche)
        assert p.evaluate("""aid => window.__sortables.some(
            s => s.el.id === `tasks-list-${aid}`
                 && s.options.handle === '.task-drag-handle')""", fiche.aid)

    def test_ce_sont_les_fonctions_de_tasks_roles_js_qui_repondent(self, fiche):
        """`tasks_roles.js` est chargé après `tasks.js` : `showTaskRoleForm`
        appelle SON `loadExistingRoles`, pas `loadRolesForTaskForm`."""
        p = _ouvrir(fiche)
        assert "loadExistingRoles" in p.evaluate("showTaskRoleForm.toString()")


# ═══════════════════════════════════════════════════════════════════════════
#  AJOUT
# ═══════════════════════════════════════════════════════════════════════════

class TestAjoutDeTache:

    def _form(self, p, aid):
        p.click(f"#tasks-section-{aid} .add-item-section > .btn-action-secondary")
        return p

    def test_le_bouton_ajouter_ouvre_le_formulaire(self, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        assert p.is_visible(f"#task-form-{fiche.aid}")

    def test_un_nom_vide_alerte_et_n_envoie_rien(self, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "   ")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Le nom de la tâche est requis."
        assert fiche.ecritures("/tasks/") == []

    def test_l_ajout_ecrit_en_base_et_rafraichit_la_liste(self, app, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "  Emballer  ")
        p.fill(f"#task-desc-{fiche.aid}", "Film étirable")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        _attendre_noms(fiche, ["Préparer", "L'assembler", "Contrôler", "Emballer"])
        corps = fiche.ecritures("/tasks/add")[0][2]
        assert corps["name"] == "Emballer"
        assert corps["description"] == "Film étirable"
        assert str(corps["activity_id"]) == str(fiche.aid)
        assert "Emballer" in _taches(app, fiche.aid)

    def test_apres_l_ajout_le_formulaire_est_cache_et_vide(self, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "Emballer")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        _attendre_noms(fiche, ["Préparer", "L'assembler", "Contrôler", "Emballer"])
        assert not p.is_visible(f"#task-form-{fiche.aid}")
        assert p.input_value(f"#task-name-{fiche.aid}") == ""

    def test_le_refus_du_serveur_est_affiche(self, fiche):
        fiche.pannes[("POST", "/tasks/add")] = (400, {"error": "Refusé"})
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "Emballer")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        assert fiche.alerte() == "Erreur : Refusé"
        assert p.is_visible(f"#task-form-{fiche.aid}")

    def test_la_croix_ferme_le_formulaire_sans_rien_ecrire(self, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "Brouillon")
        p.click(f"#task-form-{fiche.aid} .icon-btn:not(.icon-btn-success)")
        assert not p.is_visible(f"#task-form-{fiche.aid}")
        assert p.input_value(f"#task-name-{fiche.aid}") == ""
        assert fiche.ecritures("/tasks/") == []

    def test_le_rafraichissement_rearme_le_glisser_deposer(self, fiche):
        p = self._form(_ouvrir(fiche), fiche.aid)
        p.fill(f"#task-name-{fiche.aid}", "Emballer")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        _attendre_noms(fiche, ["Préparer", "L'assembler", "Contrôler", "Emballer"])
        assert p.evaluate("""aid => {
            const ul = document.getElementById(`tasks-list-${aid}`);
            return window.__sortables.some(s => s.el === ul);
        }""", fiche.aid)

    def test_le_refus_du_rendu_partiel_est_annonce(self, fiche):
        fiche.pannes[("GET", f"/tasks/{fiche.aid}/render")] = (500, {})
        p = _ouvrir(fiche)
        p.evaluate("aid => updateTasks(aid)", fiche.aid)
        assert fiche.alerte() == "Impossible de rafraîchir la liste des tâches."


# ═══════════════════════════════════════════════════════════════════════════
#  MODIFICATION
# ═══════════════════════════════════════════════════════════════════════════

class TestModificationDeTache:

    def _crayon(self, p, tid):
        p.click(f"#task-{tid} .task-actions .icon-btn:not(.icon-btn-danger)")

    def test_le_crayon_preremplit_le_formulaire_meme_avec_une_apostrophe(self, fiche, decor):
        p = _ouvrir(fiche)
        self._crayon(p, decor["t2"])
        assert p.is_visible(f"#edit-task-form-{decor['t2']}")
        assert p.input_value(f"#edit-task-name-{decor['t2']}") == "L'assembler"
        assert fiche.erreurs == []

    def test_enregistrer_modifie_la_base_et_l_affichage(self, app, fiche, decor):
        p = _ouvrir(fiche)
        self._crayon(p, decor["t1"])
        p.fill(f"#edit-task-name-{decor['t1']}", "Préparer le poste")
        p.fill(f"#edit-task-desc-{decor['t1']}", "Nettoyer")
        p.click(f"#edit-task-form-{decor['t1']} .btn-action-primary")
        _attendre_noms(fiche, ["Préparer le poste", "L'assembler", "Contrôler"])
        from Code.models.models import Task
        with app.app_context():
            t = db.session.get(Task, decor["t1"])
            assert (t.name, t.description) == ("Préparer le poste", "Nettoyer")

    def test_un_nom_efface_alerte_et_n_envoie_rien(self, fiche, decor):
        p = _ouvrir(fiche)
        self._crayon(p, decor["t1"])
        p.fill(f"#edit-task-name-{decor['t1']}", "")
        p.click(f"#edit-task-form-{decor['t1']} .btn-action-primary")
        assert fiche.alerte() == "Le nom de la tâche est requis."
        assert fiche.ecritures(f"/tasks/{decor['t1']}") == []

    def test_annuler_cache_le_formulaire(self, fiche, decor):
        p = _ouvrir(fiche)
        self._crayon(p, decor["t1"])
        p.click(f"#edit-task-form-{decor['t1']} .btn-action-secondary")
        assert not p.is_visible(f"#edit-task-form-{decor['t1']}")

    def test_une_tache_disparue_entre_temps_est_signalee(self, fiche, decor):
        fiche.pannes[("PUT", f"/tasks/{decor['t1']}")] = (404, {"error": "Task not found"})
        p = _ouvrir(fiche)
        self._crayon(p, decor["t1"])
        p.fill(f"#edit-task-name-{decor['t1']}", "X")
        p.click(f"#edit-task-form-{decor['t1']} .btn-action-primary")
        assert fiche.alerte() == "Erreur : Task not found"


# ═══════════════════════════════════════════════════════════════════════════
#  SUPPRESSION
# ═══════════════════════════════════════════════════════════════════════════

class TestSuppressionDeTache:

    def _corbeille(self, p, tid):
        p.click(f"#task-{tid} .task-actions .icon-btn-danger")

    def test_refuser_la_confirmation_ne_supprime_rien(self, app, fiche, decor):
        fiche.reponse_confirm = False
        p = _ouvrir(fiche)
        self._corbeille(p, decor["t2"])
        p.wait_for_timeout(200)
        assert fiche.dialogues == ["Confirmez-vous la suppression de cette tâche ?"]
        assert fiche.ecritures("/tasks/") == []
        assert len(_taches(app, fiche.aid)) == 3

    def test_confirmer_supprime_en_base_et_a_l_ecran(self, app, fiche, decor):
        p = _ouvrir(fiche)
        self._corbeille(p, decor["t2"])
        _attendre_noms(fiche, ["Préparer", "Contrôler"])
        assert _taches(app, fiche.aid) == ["Préparer", "Contrôler"]

    def test_supprimer_une_tache_portant_un_role_retire_aussi_le_lien(self, app, fiche, decor):
        with app.app_context():
            db.session.execute(text(
                "INSERT INTO task_roles (task_id, role_id, status) "
                "VALUES (:t, :r, 'Réalisateur')"), {"t": decor["t3"], "r": decor["role"]})
            db.session.commit()
        p = _ouvrir(fiche)
        self._corbeille(p, decor["t3"])
        _attendre_noms(fiche, ["Préparer", "L'assembler"])
        assert _roles_de(app, decor["t3"]) == []

    def test_la_derniere_tache_supprimee_laisse_le_message_vide(self, app, fiche, decor):
        from Code.models.models import Task
        with app.app_context():
            Task.query.filter(Task.id.in_([decor["t2"], decor["t3"]])).delete(
                synchronize_session=False)
            db.session.commit()
        p = _ouvrir(fiche)
        self._corbeille(p, decor["t1"])
        p.wait_for_selector(f"#tasks-section-{fiche.aid} .empty-text")
        assert p.locator(f"#tasks-list-{fiche.aid}").count() == 0


# ═══════════════════════════════════════════════════════════════════════════
#  RÉORDRE
# ═══════════════════════════════════════════════════════════════════════════

class TestReordreDesTaches:

    def _attendre_ordre_en_base(self, app, fiche, noms):
        for _ in range(40):
            if _taches(app, fiche.aid) == noms:
                return True
            fiche.page.wait_for_timeout(100)
        return False

    def test_glisser_au_premier_rendu_enregistre_l_ordre(self, app, fiche):
        p = _ouvrir(fiche)
        _glisser_derniere_en_tete(p, fiche.aid)
        assert self._attendre_ordre_en_base(
            app, fiche, ["Contrôler", "Préparer", "L'assembler"])

    def test_glisser_apres_un_rafraichissement_enregistre_aussi_l_ordre(self, app, fiche):
        """Le bloc est REMPLACÉ par `updateTasks` après chaque ajout,
        modification ou suppression ; le glisser réarmé visait
        `/tasks/<id>/tasks/reorder`, une route qui n'existe pas : l'ordre
        n'était jamais enregistré et rien ne le disait."""
        p = _ouvrir(fiche)
        p.evaluate("aid => updateTasks(aid)", fiche.aid)
        p.wait_for_function("""aid => window.__sortables.filter(
            s => s.el.id === `tasks-list-${aid}`).length >= 2""", arg=fiche.aid)
        _glisser_derniere_en_tete(p, fiche.aid)
        assert self._attendre_ordre_en_base(
            app, fiche, ["Contrôler", "Préparer", "L'assembler"])
        chemins = [r[1] for r in fiche.requetes if "reorder" in r[1]]
        assert chemins == [f"/activities/{fiche.aid}/tasks/reorder"]

    def test_reorder_tasks_enregistre_puis_rafraichit(self, app, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate("([aid, ordre]) => reorderTasks(aid, ordre)",
                   [fiche.aid, [decor["t2"], decor["t3"], decor["t1"]]])
        _attendre_noms(fiche, ["L'assembler", "Contrôler", "Préparer"])
        assert _taches(app, fiche.aid) == ["L'assembler", "Contrôler", "Préparer"]

    def test_une_tache_ajoutee_apres_un_reordre_va_en_fin_de_liste(self, app, fiche):
        """Après un réordre, les tâches portent 0, 1, 2. Une tâche ajoutée
        sans `order` (NULL) se rangeait à 0 dans le rendu partiel — juste
        après la première — et en TÊTE au rechargement complet."""
        p = _ouvrir(fiche)
        _glisser_derniere_en_tete(p, fiche.aid)
        assert self._attendre_ordre_en_base(
            app, fiche, ["Contrôler", "Préparer", "L'assembler"])
        p.click(f"#tasks-section-{fiche.aid} .add-item-section > .btn-action-secondary")
        p.fill(f"#task-name-{fiche.aid}", "Emballer")
        p.click(f"#task-form-{fiche.aid} .icon-btn-success")
        _attendre_noms(fiche, ["Contrôler", "Préparer", "L'assembler", "Emballer"])
        p2 = _ouvrir(fiche)
        assert _noms_affiches(p2, fiche.aid) == [
            "Contrôler", "Préparer", "L'assembler", "Emballer"]


# ═══════════════════════════════════════════════════════════════════════════
#  OUTILS D'UNE TÂCHE
# ═══════════════════════════════════════════════════════════════════════════

class TestOutilsDeLaTache:

    def _plus(self, p, tid):
        p.click(f"#tools-badges-{tid} .add-badge-btn")
        p.wait_for_selector(f"#existing-tools-{tid} .tool-pick")

    def test_le_selecteur_liste_les_outils_tries_et_coche_ceux_deja_lies(self, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t1"])
        etat = p.evaluate("""tid => [...document.querySelectorAll(
            `#existing-tools-${tid} .tool-pick`)].map(l => ({
              nom: l.querySelector('.tool-pick-name').textContent,
              coche: l.querySelector('input').checked,
              grise: l.querySelector('input').disabled}))""", decor["t1"])
        assert [e["nom"] for e in etat] == [decor["n_cle"], decor["n_pince"]]
        assert etat[0] == {"nom": decor["n_cle"], "coche": True, "grise": True}
        assert etat[1]["coche"] is False

    def test_valider_sans_rien_choisir_alerte(self, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t1"])
        p.click(f"#tool-form-{decor['t1']} .btn-action-primary")
        assert fiche.alerte() == ("Sélectionnez un outil existant ou saisissez "
                                  "le nom d'un nouvel outil.")
        assert fiche.ecritures("/tools/") == []

    def test_cocher_un_outil_existant_le_lie_a_la_tache(self, app, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t2"])
        p.check(f"#existing-tools-{decor['t2']} input[value='{decor['pince']}']")
        p.click(f"#tool-form-{decor['t2']} .btn-action-primary")
        p.wait_for_selector(
            f"#tools-badges-{decor['t2']} .tool-badge[data-tool-id='{decor['pince']}']")
        assert _outils_de(app, decor["t2"]) == [decor["pince"]]

    def test_creer_un_outil_par_son_nom_le_cree_et_le_lie(self, app, fiche, decor):
        from Code.models.models import Tool
        nom = f"Niveau {MARQUE} {decor['tag']}"
        p = _ouvrir(fiche)
        self._plus(p, decor["t2"])
        p.fill(f"#new-tool-name-{decor['t2']}", nom)
        p.click(f"#tool-form-{decor['t2']} .btn-action-primary")
        p.wait_for_selector(f"#tools-badges-{decor['t2']} .tool-badge")
        with app.app_context():
            outil = Tool.query.filter_by(name=nom).one()
            assert outil.entity_id == decor["entite"]
            oid = outil.id
        assert _outils_de(app, decor["t2"]) == [oid]

    def test_annuler_referme_et_vide_le_nom(self, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t2"])
        p.fill(f"#new-tool-name-{decor['t2']}", "Brouillon")
        p.click(f"#tool-form-{decor['t2']} .btn-action-secondary")
        assert not p.is_visible(f"#tool-form-{decor['t2']}")
        assert p.input_value(f"#new-tool-name-{decor['t2']}") == ""

    def test_la_croix_du_badge_detache_l_outil_apres_confirmation(self, app, fiche, decor):
        p = _ouvrir(fiche)
        p.locator(f"#tools-badges-{decor['t1']} .tool-badge .badge-remove").dispatch_event("click")
        p.wait_for_function("tid => !document.querySelector(`#tools-badges-${tid} .tool-badge`)",
                            arg=decor["t1"])
        assert fiche.dialogues == ["Confirmez-vous la suppression de cet outil ?"]
        assert _outils_de(app, decor["t1"]) == []

    def test_un_clic_sur_le_badge_ouvre_la_fiche_de_l_outil(self, fiche, decor):
        p = _ouvrir(fiche)
        p.click(f"#tools-badges-{decor['t1']} .tool-badge")
        p.wait_for_selector("#tool-card-overlay")
        assert p.input_value("#tool-card-name") == decor["n_cle"]

    def test_la_fiche_d_outil_renomme_l_outil_partage(self, app, fiche, decor):
        from Code.models.models import Tool
        nouveau = f"Clé dynamométrique {MARQUE} {decor['tag']}"
        p = _ouvrir(fiche)
        p.click(f"#tools-badges-{decor['t1']} .tool-badge")
        p.wait_for_selector("#tool-card-overlay")
        p.fill("#tool-card-name", nouveau)
        p.fill("#tool-card-desc", "Couple réglable")
        p.click("#tool-card-save")
        p.wait_for_selector("#tool-card-overlay", state="detached")
        p.wait_for_function(
            "([tid, n]) => document.querySelector(`#tools-badges-${tid}`).textContent.includes(n)",
            arg=[decor["t1"], nouveau])
        with app.app_context():
            o = db.session.get(Tool, decor["cle"])
            assert (o.name, o.description) == (nouveau, "Couple réglable")

    def test_echap_ferme_la_fiche_d_outil_sans_ecrire(self, fiche, decor):
        p = _ouvrir(fiche)
        p.click(f"#tools-badges-{decor['t1']} .tool-badge")
        p.wait_for_selector("#tool-card-overlay")
        p.keyboard.press("Escape")
        p.wait_for_selector("#tool-card-overlay", state="detached")
        assert fiche.ecritures("/gestion_outils/") == []


# ═══════════════════════════════════════════════════════════════════════════
#  RÔLES D'UNE TÂCHE
# ═══════════════════════════════════════════════════════════════════════════

class TestRolesDeLaTache:

    def _plus(self, p, tid, role_id):
        p.click(f"#roles-badges-{tid} .role-badge-btn")
        p.wait_for_selector(f"#existing-roles-{tid} option[value='{role_id}']",
                            state="attached")

    def test_le_formulaire_charge_les_roles_existants(self, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t1"], decor["role"])
        assert p.is_visible(f"#task-role-form-{decor['t1']}")
        assert p.inner_text(
            f"#existing-roles-{decor['t1']} option[value='{decor['role']}']") == decor["n_role"]

    def test_lier_un_role_existant_avec_un_statut(self, app, fiche, decor):
        p = _ouvrir(fiche)
        self._plus(p, decor["t1"], decor["role"])
        p.select_option(f"#existing-roles-{decor['t1']}", str(decor["role"]))
        p.select_option(f"#role-status-{decor['t1']}", "Conseil")
        p.click(f"#task-role-form-{decor['t1']} .btn-action-primary")
        p.wait_for_selector(f"#roles-badges-{decor['t1']} .role-badge")
        assert _roles_de(app, decor["t1"]) == [(decor["role"], "Conseil")]
        badge = p.locator(f"#roles-badges-{decor['t1']} .role-badge .role-status-badge")
        assert "conseil" in badge.get_attribute("class")
        assert not p.is_visible(f"#task-role-form-{decor['t1']}")

    def test_un_nouveau_role_cree_depuis_la_tache_est_hors_carte(self, app, fiche, decor):
        from Code.models.models import Role
        nom = f"Contrôleur {MARQUE} {decor['tag']}"
        p = _ouvrir(fiche)
        self._plus(p, decor["t2"], decor["role"])
        p.fill(f"#new-roles-{decor['t2']}", f" {nom} , ")
        p.click(f"#task-role-form-{decor['t2']} .btn-action-primary")
        p.wait_for_selector(f"#roles-badges-{decor['t2']} .role-badge")
        with app.app_context():
            r = Role.query.filter_by(name=nom).one()
            assert r.hors_carte is True
            rid = r.id
        assert _roles_de(app, decor["t2"]) == [(rid, "Réalisateur")]

    def test_le_nom_d_un_role_ajoute_s_affiche_en_texte_et_non_en_html(self, fiche, decor):
        """Le badge refait après un ajout passait `role.name` tel quel à
        `innerHTML` : un rôle nommé « R&D <Atelier> » perdait la moitié de son
        nom, et une balise saisie dans le nom s'exécutait."""
        nom = f"R&D <b>Atelier</b> {MARQUE} {decor['tag']}"
        p = _ouvrir(fiche)
        self._plus(p, decor["t2"], decor["role"])
        p.fill(f"#new-roles-{decor['t2']}", nom)
        p.click(f"#task-role-form-{decor['t2']} .btn-action-primary")
        p.wait_for_selector(f"#roles-badges-{decor['t2']} .role-badge")
        badge = p.locator(f"#roles-badges-{decor['t2']} .role-badge")
        assert badge.locator("b").count() == 0
        assert nom in badge.inner_text()

    def test_retirer_un_role_apres_confirmation(self, app, fiche, decor):
        with app.app_context():
            db.session.execute(text(
                "INSERT INTO task_roles (task_id, role_id, status) "
                "VALUES (:t, :r, 'Approbateur')"), {"t": decor["t3"], "r": decor["role"]})
            db.session.commit()
        p = _ouvrir(fiche)
        p.locator(f"#roles-badges-{decor['t3']} .role-badge .badge-remove").dispatch_event("click")
        p.wait_for_function(
            "tid => !document.querySelector(`#roles-badges-${tid} .role-badge`)",
            arg=decor["t3"])
        assert fiche.dialogues == ["Confirmez-vous la suppression de ce rôle ?"]
        assert _roles_de(app, decor["t3"]) == []

    def test_refuser_la_confirmation_garde_le_role(self, app, fiche, decor):
        with app.app_context():
            db.session.execute(text(
                "INSERT INTO task_roles (task_id, role_id, status) "
                "VALUES (:t, :r, 'Approbateur')"), {"t": decor["t3"], "r": decor["role"]})
            db.session.commit()
        fiche.reponse_confirm = False
        p = _ouvrir(fiche)
        p.locator(f"#roles-badges-{decor['t3']} .role-badge .badge-remove").dispatch_event("click")
        p.wait_for_timeout(200)
        assert fiche.ecritures("/tasks/") == []
        assert _roles_de(app, decor["t3"]) == [(decor["role"], "Approbateur")]

    def test_un_statut_manquant_est_refuse_et_annonce(self, fiche, decor):
        fiche.pannes[("POST", f"/tasks/{decor['t1']}/roles/add")] = (
            400, {"error": "A 'status' is required"})
        p = _ouvrir(fiche)
        self._plus(p, decor["t1"], decor["role"])
        p.select_option(f"#existing-roles-{decor['t1']}", str(decor["role"]))
        p.click(f"#task-role-form-{decor['t1']} .btn-action-primary")
        assert fiche.alerte() == "A 'status' is required"
