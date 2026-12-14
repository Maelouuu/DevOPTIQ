# -*- coding: utf-8 -*-
"""Glisser une connexion sur une tâche (`task_link_dnd.js`), exécuté dans Chromium.

Dans l'onglet Vue d'ensemble, chaque connexion entrante/sortante est une ligne
glissable ; chaque tâche a deux emplacements (entrée à gauche, sortie à
droite). Déposer une ligne sur l'emplacement du BON sens l'affecte à la tâche
(`POST /task-links/assign`) et pose une pastille ; la croix de la pastille la
retire (`DELETE /task-links/<id>/<sens>`) ; un clic sur l'emplacement ouvre
une bulle avec le nom complet. Le script n'avait jamais tourné.

Données jetables : une carto dédiée « T208 » — l'activité affichée, une
activité aval, une donnée d'entrée, deux liens et deux tâches.
"""
import uuid

import pytest
from sqlalchemy import text

from Code.extensions import db
from tests.test_190_outils_page_executee import _client_flask, navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T208"
LONG = "Rapport de contrôle qualité hebdomadaire"

pytestmark = pytest.mark.tasks


@pytest.fixture
def decor(app, ids):
    from Code.models.models import Activities, Data, Entity, Link, Task
    from Code.routes.task_link_assignments import ensure_table
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        ensure_table()
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"Activité {MARQUE} {tag}")
        b = Activities(entity_id=e.id, name=f"Aval {MARQUE} {tag}")
        db.session.add_all([a, b])
        db.session.flush()
        d = Data(entity_id=e.id, name="Bon de commande", type="déclenchante")
        db.session.add(d)
        db.session.flush()
        entree = Link(entity_id=e.id, source_data_id=d.id, target_activity_id=a.id,
                      type="déclenchante")
        sortie = Link(entity_id=e.id, source_activity_id=a.id, target_activity_id=b.id,
                      type="nourrissante", description=LONG)
        t1 = Task(name="Réceptionner", activity_id=a.id, order=1)
        t2 = Task(name="Contrôler", activity_id=a.id, order=2)
        db.session.add_all([entree, sortie, t1, t2])
        db.session.commit()
        dd = {"entite": e.id, "aid": a.id, "bid": b.id, "data": d.id,
              "entree": entree.id, "sortie": sortie.id, "t1": t1.id, "t2": t2.id}
    yield dd
    with app.app_context():
        db.session.rollback()
        db.session.execute(text("DELETE FROM task_link_assignments WHERE task_id IN (:a, :b)"),
                           {"a": dd["t1"], "b": dd["t2"]})
        for modele, cles in ((Task, ("t1", "t2")), (Link, ("entree", "sortie")),
                             (Data, ("data",)), (Activities, ("aid", "bid")),
                             (Entity, ("entite",))):
            for k in cles:
                obj = db.session.get(modele, dd[k])
                if obj is not None:
                    db.session.delete(obj)
            db.session.flush()
        db.session.commit()


# Sortable.js vient d'un CDN que le banc ne sert pas : tasks.js le réclame dès
# qu'une tâche est affichée. Erreur propre au banc, sans rapport avec ce script.
HORS_BANC = ("Sortable is not defined",)


@pytest.fixture
def fiche(app, ids, navigateur, decor):  # noqa: F811
    f = Fiche(navigateur, _client_flask(app, ids["user_id"], decor["entite"]), decor["aid"])
    yield f
    f.fermer()


def _erreurs(fiche):
    return [e for e in fiche.erreurs if e not in HORS_BANC]


def _affectations(app, decor):
    with app.app_context():
        rows = db.session.execute(text(
            "SELECT link_id, task_id, direction FROM task_link_assignments "
            "WHERE task_id IN (:a, :b) ORDER BY direction, task_id"),
            {"a": decor["t1"], "b": decor["t2"]}).fetchall()
    return [tuple(r) for r in rows]


def _affecter(app, link_id, task_id, direction):
    with app.app_context():
        db.session.execute(text("INSERT INTO task_link_assignments (link_id, task_id, direction) "
                                "VALUES (:l, :t, :d)"), {"l": link_id, "t": task_id, "d": direction})
        db.session.commit()


def _glisser(p, ligne, cible):
    """dragstart sur la ligne → dragover + drop sur la cible → dragend."""
    return p.evaluate("""([src, dst]) => {
        const dt = new DataTransfer();
        const s = document.querySelector(src), d = document.querySelector(dst);
        s.dispatchEvent(new DragEvent('dragstart', {bubbles: true, dataTransfer: dt}));
        const pendant = document.body.classList.contains('dnd-active');
        const over = new DragEvent('dragover', {bubbles: true, cancelable: true, dataTransfer: dt});
        d.dispatchEvent(over);
        const surligne = d.classList.contains('drag-over');
        const drop = new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt});
        d.dispatchEvent(drop);
        s.dispatchEvent(new DragEvent('dragend', {bubbles: true, dataTransfer: dt}));
        return {pendant, accepte: over.defaultPrevented, surligne,
                depose: drop.defaultPrevented};
    }""", [ligne, cible])


def _ligne(decor, sens):
    lid = decor["entree"] if sens == "incoming" else decor["sortie"]
    return f"tr[data-link-id='{lid}'][data-direction='{sens}']"


def _ouvrir(fiche):
    p = fiche.ouvrir(None)
    p.wait_for_selector(".task-conn-slot")
    return p


class TestGlisserUneConnexion:

    def test_les_lignes_et_les_emplacements_sont_rendus(self, fiche, decor):
        p = _ouvrir(fiche)
        assert p.get_attribute(_ligne(decor, "incoming"), "data-data-name") == "Bon de commande"
        assert p.get_attribute(_ligne(decor, "outgoing"), "data-data-name") == LONG
        for t in ("t1", "t2"):
            assert p.query_selector(f"#incoming-slot-{decor[t]}") is not None
            assert p.query_selector(f"#outgoing-slot-{decor[t]}") is not None
        assert _erreurs(fiche) == []

    def test_deposer_une_entree_l_affecte_et_pose_la_pastille(self, app, fiche, decor):
        p = _ouvrir(fiche)
        r = _glisser(p, _ligne(decor, "incoming"), f"#incoming-slot-{decor['t1']}")
        assert r == {"pendant": True, "accepte": True, "surligne": True, "depose": True}
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill")
        assert _affectations(app, decor) == [(decor["entree"], decor["t1"], "incoming")]
        assert fiche.ecritures("/task-links/assign")[0][2] == {
            "link_id": decor["entree"], "task_id": decor["t1"],
            "direction": "incoming", "activity_id": fiche.aid}

    def test_la_pastille_porte_le_type_et_le_nom(self, fiche, decor):
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "incoming"), f"#incoming-slot-{decor['t1']}")
        span = f"#incoming-slot-{decor['t1']} .task-conn-pill span"
        p.wait_for_selector(span)
        assert p.inner_text(span) == "Bon de commande"
        assert p.get_attribute(span, "class") == "declenchante"
        assert "has-conn" in p.get_attribute(f"#incoming-slot-{decor['t1']}", "class")

    def test_un_nom_long_est_tronque_mais_garde_en_entier(self, fiche, decor):
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "outgoing"), f"#outgoing-slot-{decor['t2']}")
        span = f"#outgoing-slot-{decor['t2']} .task-conn-pill span"
        p.wait_for_selector(span)
        assert p.inner_text(span) == LONG[:22] + "…"
        assert p.get_attribute(span, "title") == LONG

    def test_mauvais_sens_refuse_sans_requete(self, app, fiche, decor):
        p = _ouvrir(fiche)
        r = _glisser(p, _ligne(decor, "incoming"), f"#outgoing-slot-{decor['t1']}")
        assert r["accepte"] is False and r["depose"] is False and r["surligne"] is False
        p.wait_for_timeout(100)
        assert fiche.ecritures("/task-links") == []
        assert _affectations(app, decor) == []

    def test_deposer_hors_emplacement_ne_fait_rien(self, app, fiche, decor):
        p = _ouvrir(fiche)
        r = _glisser(p, _ligne(decor, "incoming"), f"#task-{decor['t1']} .task-content")
        assert r["depose"] is False
        assert fiche.ecritures("/task-links") == []

    def test_la_fin_du_glisser_nettoie_les_marques(self, fiche, decor):
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "incoming"), f"#outgoing-slot-{decor['t1']}")
        assert p.evaluate("document.body.classList.contains('dnd-active')") is False
        assert p.query_selector(".task-conn-slot.drag-over") is None
        assert p.query_selector("tr.conn-dragging") is None

    def test_refus_du_serveur_ne_pose_pas_de_pastille(self, app, fiche, decor):
        fiche.pannes[("POST", "/task-links/assign")] = (500, {"error": "boom"})
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "incoming"), f"#incoming-slot-{decor['t1']}")
        p.wait_for_timeout(200)
        assert p.query_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill") is None
        assert _erreurs(fiche) == []

    def test_deplacer_une_connexion_vers_une_autre_tache_la_retire_de_la_premiere(
            self, app, fiche, decor):
        """Une connexion n'est affectée qu'à UNE tâche par sens (le serveur
        efface l'ancienne affectation) : l'écran doit suivre."""
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "incoming"), f"#incoming-slot-{decor['t1']}")
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill")
        _glisser(p, _ligne(decor, "incoming"), f"#incoming-slot-{decor['t2']}")
        p.wait_for_selector(f"#incoming-slot-{decor['t2']} .task-conn-pill")
        assert _affectations(app, decor) == [(decor["entree"], decor["t2"], "incoming")]
        assert p.query_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill") is None
        assert "has-conn" not in p.get_attribute(f"#incoming-slot-{decor['t1']}", "class")

    def test_un_emplacement_ne_garde_qu_une_connexion_en_base(self, app, fiche, decor):
        """Déposer une 2e connexion sur un emplacement déjà occupé remplace la
        pastille à l'écran : la base doit aussi ne garder que la nouvelle,
        sinon le rechargement peut ré-afficher l'ancienne."""
        from Code.models.models import Link
        with app.app_context():
            autre = Link(entity_id=decor["entite"], source_activity_id=decor["aid"],
                         target_activity_id=decor["bid"], type="nourrissante",
                         description="Bilan")
            db.session.add(autre)
            db.session.commit()
            autre_id = autre.id
        try:
            p = _ouvrir(fiche)
            _glisser(p, _ligne(decor, "outgoing"), f"#outgoing-slot-{decor['t1']}")
            p.wait_for_selector(f"#outgoing-slot-{decor['t1']} .task-conn-pill")
            _glisser(p, f"tr[data-link-id='{autre_id}'][data-direction='outgoing']",
                     f"#outgoing-slot-{decor['t1']}")
            fiche.attendre("s => document.querySelector(s).textContent.includes('Bilan')",
                           f"#outgoing-slot-{decor['t1']} .task-conn-pill")
            assert _affectations(app, decor) == [(autre_id, decor["t1"], "outgoing")]
            assert len(p.query_selector_all(f"#outgoing-slot-{decor['t1']} .task-conn-pill")) == 1
        finally:
            with app.app_context():
                db.session.execute(text("DELETE FROM task_link_assignments WHERE link_id = :l"),
                                   {"l": autre_id})
                db.session.delete(db.session.get(Link, autre_id))
                db.session.commit()


class TestPastilleEtBulle:

    def test_l_affectation_en_base_est_rendue_au_chargement(self, app, fiche, decor):
        _affecter(app, decor["sortie"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        span = f"#outgoing-slot-{decor['t2']} .task-conn-pill span"
        assert p.inner_text(span) == LONG[:22] + "…"
        assert p.get_attribute(span, "title") == LONG

    def test_la_croix_retire_l_affectation(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .pill-remove")
        fiche.attendre("s => !document.querySelector(s)",
                       f"#incoming-slot-{decor['t1']} .task-conn-pill")
        assert _affectations(app, decor) == []
        assert "has-conn" not in p.get_attribute(f"#incoming-slot-{decor['t1']}", "class")
        assert fiche.ecritures("/task-links/")[-1][:2] == (
            "DELETE", f"/task-links/{decor['entree']}/incoming")

    def test_la_croix_d_une_pastille_posee_a_l_instant_marche(self, app, fiche, decor):
        p = _ouvrir(fiche)
        _glisser(p, _ligne(decor, "outgoing"), f"#outgoing-slot-{decor['t1']}")
        p.wait_for_selector(f"#outgoing-slot-{decor['t1']} .pill-remove")
        p.click(f"#outgoing-slot-{decor['t1']} .pill-remove")
        fiche.attendre("s => !document.querySelector(s)",
                       f"#outgoing-slot-{decor['t1']} .task-conn-pill")
        assert _affectations(app, decor) == []

    def test_refus_de_suppression_garde_la_pastille(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        fiche.pannes[("DELETE", f"/task-links/{decor['entree']}/incoming")] = (500, {"error": "x"})
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .pill-remove")
        p.wait_for_timeout(200)
        assert p.query_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill") is not None

    def test_clic_sur_l_emplacement_ouvre_la_bulle_detaillee(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.wait_for_selector(".conn-slot-tooltip")
        assert p.inner_text(".conn-slot-tooltip") == "← Entrante · Déclenchante\nBon de commande"

    def test_bulle_d_une_sortie_nourrissante(self, app, fiche, decor):
        _affecter(app, decor["sortie"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        p.click(f"#outgoing-slot-{decor['t2']} .task-conn-pill span")
        assert p.inner_text(".conn-slot-tooltip") == f"Sortante → · Nourrissante\n{LONG}"

    def test_second_clic_ou_clic_ailleurs_ferme_la_bulle(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        pastille = f"#incoming-slot-{decor['t1']} .task-conn-pill span"
        p.click(pastille)
        p.click(pastille)
        assert p.query_selector(".conn-slot-tooltip") is None
        p.click(pastille)
        p.click(f".activity-container[data-activity-id='{fiche.aid}'] h2")
        assert p.query_selector(".conn-slot-tooltip") is None

    def test_une_seule_bulle_a_la_fois(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        _affecter(app, decor["sortie"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.click(f"#outgoing-slot-{decor['t2']} .task-conn-pill span")
        assert len(p.query_selector_all(".conn-slot-tooltip")) == 1
        assert "Sortante" in p.inner_text(".conn-slot-tooltip")

    def test_commencer_a_glisser_ferme_la_bulle(self, app, fiche, decor):
        _affecter(app, decor["entree"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.evaluate("""s => document.querySelector(s).dispatchEvent(
            new DragEvent('dragstart', {bubbles: true, dataTransfer: new DataTransfer()}))""",
                   _ligne(decor, "outgoing"))
        assert p.query_selector(".conn-slot-tooltip") is None

    def test_clic_sur_un_emplacement_vide_n_ouvre_rien(self, fiche, decor):
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t2']}")
        assert p.query_selector(".conn-slot-tooltip") is None
