# -*- coding: utf-8 -*-
"""Glisser une connexion sur une tâche (`task_link_dnd.js`), EXÉCUTÉ.

Le script n'avait jamais tourné : `test_08` et `test_115` n'appellent que les
routes `/task-links/*`. Or c'est lui qui décide quelle case accepte quelle
connexion (une entrante ne se pose pas à droite), dessine la pastille, ouvre
l'infobulle et retire l'affectation — en base ET à l'écran.

Le glisser-déposer est rejoué par de vrais `DragEvent` (avec un `DataTransfer`
partagé) sur les éléments de la page : c'est ce que reçoit le script quand la
souris le fait, sans dépendre du pilotage natif de la souris par Chromium.

⚠️ Données jetables : une carto « T207 » (deux activités, deux tâches, une
donnée, deux liens), supprimée après chaque test.
"""
import uuid

import pytest
from sqlalchemy import text

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T207"
NOM_LONG = "Bon de commande client urgent"   # > 22 caractères : tronqué

pytestmark = pytest.mark.tasks


@pytest.fixture
def decor(app, ids):
    from Code.models.models import Activities, Data, Entity, Link, Task
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"Activité {MARQUE} {tag}")
        b = Activities(entity_id=e.id, name=f"Aval {MARQUE} {tag}")
        db.session.add_all([a, b])
        db.session.flush()
        d = Data(entity_id=e.id, name=NOM_LONG, type="déclenchante")
        db.session.add(d)
        db.session.flush()
        t1 = Task(name="Saisir la commande", activity_id=a.id, order=1)
        t2 = Task(name="Contrôler la commande", activity_id=a.id, order=2)
        entrant = Link(entity_id=e.id, source_data_id=d.id,
                       target_activity_id=a.id, type="déclenchante")
        sortant = Link(entity_id=e.id, source_activity_id=a.id,
                       target_activity_id=b.id, type="nourrissante",
                       description="Rapport")
        db.session.add_all([t1, t2, entrant, sortant])
        db.session.commit()
        r = {"entite": e.id, "aid": a.id, "bid": b.id, "data": d.id,
             "t1": t1.id, "t2": t2.id, "in": entrant.id, "out": sortant.id}
    yield r
    with app.app_context():
        db.session.rollback()
        db.session.execute(text("DELETE FROM task_link_assignments WHERE task_id IN (:a, :b)"),
                           {"a": r["t1"], "b": r["t2"]})
        for modele, cle in ((Link, "in"), (Link, "out"), (Task, "t1"), (Task, "t2"),
                            (Data, "data"), (Activities, "aid"), (Activities, "bid"),
                            (Entity, "entite")):
            obj = db.session.get(modele, r[cle])
            if obj is not None:
                db.session.delete(obj)
            db.session.flush()
        db.session.commit()


@pytest.fixture
def fiche(app, ids, navigateur, decor):
    f = Fiche(navigateur, _client_flask(app, ids["user_id"], decor["entite"]),
              decor["aid"])
    # Le banc ne sert pas les CDN : SortableJS (réordonnancement des tâches,
    # hors sujet ici) est remplacé par un bouchon pour que la page reste propre.
    f.page.route("**/Sortable.min.js", lambda r: r.fulfill(
        status=200, content_type="application/javascript",
        body="window.Sortable = function () {};"))
    yield f
    f.fermer()


def _affectations(app, decor):
    with app.app_context():
        db.session.expire_all()
        rows = db.session.execute(text(
            "SELECT link_id, task_id, direction FROM task_link_assignments"
            " WHERE task_id IN (:a, :b) ORDER BY direction"),
            {"a": decor["t1"], "b": decor["t2"]}).fetchall()
        return [tuple(r) for r in rows]


def _affecter(app, link_id, task_id, direction):
    with app.app_context():
        db.session.execute(text(
            "INSERT INTO task_link_assignments (link_id, task_id, direction)"
            " VALUES (:l, :t, :d)"), {"l": link_id, "t": task_id, "d": direction})
        db.session.commit()


GLISSER = """([ligne, cible, deposer]) => {
    const dt = new DataTransfer();
    const ev = (el, type) => {
        const e = new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: dt});
        el.dispatchEvent(e);
        return e;
    };
    const src = document.querySelector(ligne), dst = document.querySelector(cible);
    ev(src, 'dragstart');
    const etat = {actif: document.body.classList.contains('dnd-active'),
                  saisie: src.classList.contains('conn-dragging'),
                  donnee: dt.getData('text/plain')};
    const survol = ev(dst, 'dragover');
    etat.accepte = survol.defaultPrevented;
    etat.surligne = dst.classList.contains('drag-over');
    if (deposer) ev(dst, 'drop');
    ev(src, 'dragend');
    etat.apres = document.body.classList.contains('dnd-active');
    etat.reste = document.querySelectorAll('.drag-over').length;
    return etat;
}"""


def _ligne(direction, link_id):
    return f"tr[data-link-id='{link_id}'][data-direction='{direction}']"


def _case(direction, task_id):
    return f"#{direction}-slot-{task_id}"


def _ouvrir(fiche):
    return fiche.ouvrir(None)


class TestGlisserUneConnexion:

    def test_la_page_porte_les_lignes_glissables_et_les_cases(self, fiche, decor):
        p = _ouvrir(fiche)
        assert p.get_attribute(_ligne("incoming", decor["in"]), "draggable") == "true"
        assert p.get_attribute(_ligne("outgoing", decor["out"]), "draggable") == "true"
        assert p.locator(f"#incoming-slot-{decor['t1']}").count() == 1
        assert fiche.erreurs == []

    def test_saisir_une_ligne_revele_les_cases_et_la_marque(self, fiche, decor):
        p = _ouvrir(fiche)
        etat = p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                                    _case("incoming", decor["t1"]), False])
        assert etat["actif"] and etat["saisie"]
        assert etat["donnee"] == str(decor["in"])

    def test_relacher_nettoie_les_marques(self, fiche, decor):
        p = _ouvrir(fiche)
        etat = p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                                    _case("incoming", decor["t1"]), False])
        assert etat["apres"] is False and etat["reste"] == 0
        assert p.locator(".conn-dragging").count() == 0

    def test_une_entrante_survole_sa_case_et_la_surligne(self, fiche, decor):
        p = _ouvrir(fiche)
        etat = p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                                    _case("incoming", decor["t1"]), False])
        assert etat["accepte"] and etat["surligne"]

    def test_une_entrante_est_refusee_par_une_case_sortante(self, app, fiche, decor):
        p = _ouvrir(fiche)
        etat = p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                                    _case("outgoing", decor["t1"]), True])
        assert not etat["accepte"] and not etat["surligne"]
        p.wait_for_timeout(150)
        assert fiche.ecritures("/task-links") == []
        assert _affectations(app, decor) == []

    def test_deposer_une_entrante_l_affecte_en_base(self, app, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                             _case("incoming", decor["t1"]), True])
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill")
        assert fiche.ecritures("/task-links/assign")[0][2] == {
            "link_id": decor["in"], "task_id": decor["t1"],
            "direction": "incoming", "activity_id": decor["aid"]}
        assert _affectations(app, decor) == [(decor["in"], decor["t1"], "incoming")]

    def test_la_pastille_tronque_le_nom_et_garde_le_texte_complet(self, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                             _case("incoming", decor["t1"]), True])
        sel = f"#incoming-slot-{decor['t1']} .task-conn-pill span"
        p.wait_for_selector(sel)
        assert p.inner_text(sel) == NOM_LONG[:22] + "…"
        assert p.get_attribute(sel, "title") == NOM_LONG
        assert p.get_attribute(sel, "class") == "declenchante"
        assert "has-conn" in p.get_attribute(_case("incoming", decor["t1"]), "class")

    def test_deposer_une_sortante_sur_la_case_de_droite(self, app, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate(GLISSER, [_ligne("outgoing", decor["out"]),
                             _case("outgoing", decor["t2"]), True])
        sel = f"#outgoing-slot-{decor['t2']} .task-conn-pill span"
        p.wait_for_selector(sel)
        assert p.inner_text(sel) == "Rapport"
        assert p.get_attribute(sel, "class") == "nourrissante"
        assert _affectations(app, decor) == [(decor["out"], decor["t2"], "outgoing")]

    def test_redeposer_sur_une_autre_tache_deplace_l_affectation(self, app, fiche, decor):
        p = _ouvrir(fiche)
        for tache in ("t1", "t2"):
            p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                                 _case("incoming", decor[tache]), True])
            p.wait_for_selector(f"#incoming-slot-{decor[tache]} .task-conn-pill")
        assert _affectations(app, decor) == [(decor["in"], decor["t2"], "incoming")]

    def test_un_refus_du_serveur_ne_dessine_pas_de_pastille(self, app, fiche, decor):
        fiche.pannes[("POST", "/task-links/assign")] = (500, {"error": "panne"})
        p = _ouvrir(fiche)
        p.evaluate(GLISSER, [_ligne("incoming", decor["in"]),
                             _case("incoming", decor["t1"]), True])
        p.wait_for_timeout(250)
        assert p.locator(f"#incoming-slot-{decor['t1']} .task-conn-pill").count() == 0
        assert _affectations(app, decor) == []

    def test_survoler_sans_rien_tenir_n_accepte_rien(self, fiche, decor):
        p = _ouvrir(fiche)
        accepte = p.evaluate("""(sel) => {
            const e = new DragEvent('dragover', {bubbles: true, cancelable: true,
                                                 dataTransfer: new DataTransfer()});
            document.querySelector(sel).dispatchEvent(e);
            return e.defaultPrevented;
        }""", _case("incoming", decor["t1"]))
        assert accepte is False

    def test_quitter_la_case_retire_le_surlignage(self, fiche, decor):
        p = _ouvrir(fiche)
        reste = p.evaluate("""([ligne, cible]) => {
            const dt = new DataTransfer();
            const ev = (el, t, extra) => el.dispatchEvent(new DragEvent(t,
                Object.assign({bubbles: true, cancelable: true, dataTransfer: dt}, extra || {})));
            const dst = document.querySelector(cible);
            ev(document.querySelector(ligne), 'dragstart');
            ev(dst, 'dragover');
            const avant = dst.classList.contains('drag-over');
            ev(dst, 'dragleave', {relatedTarget: document.body});
            return [avant, dst.classList.contains('drag-over')];
        }""", [_ligne("incoming", decor["in"]), _case("incoming", decor["t1"])])
        assert reste == [True, False]


class TestPastilleEtInfobulle:

    def test_une_affectation_en_base_s_affiche_au_chargement(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        sel = f"#incoming-slot-{decor['t1']} .task-conn-pill span"
        assert p.get_attribute(sel, "title") == NOM_LONG

    def test_cliquer_la_case_ouvre_l_infobulle_avec_sens_et_type(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        assert p.inner_text(".conn-slot-tooltip") == \
            "← Entrante · Déclenchante\n" + NOM_LONG

    def test_l_infobulle_d_une_sortante_dit_sortante(self, app, fiche, decor):
        _affecter(app, decor["out"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        p.click(f"#outgoing-slot-{decor['t2']} .task-conn-pill span")
        assert p.inner_text(".conn-slot-tooltip") == "Sortante → · Nourrissante\nRapport"

    def test_l_infobulle_reste_dans_la_fenetre(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.wait_for_function("() => document.querySelector('.conn-slot-tooltip').style.left !== ''")
        boite = p.evaluate("""() => { const r = document.querySelector('.conn-slot-tooltip')
            .getBoundingClientRect(); return [r.left, r.right, innerWidth]; }""")
        assert boite[0] >= 8 and boite[1] <= boite[2] - 8 + 0.5

    def test_un_second_clic_sur_la_meme_case_ferme_l_infobulle(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        sel = f"#incoming-slot-{decor['t1']} .task-conn-pill span"
        p.click(sel)
        p.click(sel)
        assert p.locator(".conn-slot-tooltip").count() == 0

    def test_cliquer_ailleurs_ferme_l_infobulle(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.click(f".activity-container[data-activity-id='{decor['aid']}'] .connections-grid h5")
        assert p.locator(".conn-slot-tooltip").count() == 0

    def test_une_seule_infobulle_a_la_fois(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        _affecter(app, decor["out"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .task-conn-pill span")
        p.click(f"#outgoing-slot-{decor['t2']} .task-conn-pill span")
        assert p.locator(".conn-slot-tooltip").count() == 1
        assert "Rapport" in p.inner_text(".conn-slot-tooltip")

    def test_cliquer_une_case_vide_n_ouvre_rien(self, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate(f"document.getElementById('incoming-slot-{decor['t1']}').click()")
        assert p.locator(".conn-slot-tooltip").count() == 0


class TestRetirerUneAffectation:

    def test_la_croix_retire_en_base_et_a_l_ecran(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .pill-remove")
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill", state="detached")
        assert "has-conn" not in p.get_attribute(_case("incoming", decor["t1"]), "class")
        assert _affectations(app, decor) == []
        assert fiche.ecritures(f"/task-links/{decor['in']}/incoming")[0][0] == "DELETE"

    def test_la_croix_n_ouvre_pas_l_infobulle(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .pill-remove")
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill", state="detached")
        assert p.locator(".conn-slot-tooltip").count() == 0

    def test_la_croix_d_une_pastille_deposee_a_l_instant_fonctionne(self, app, fiche, decor):
        p = _ouvrir(fiche)
        p.evaluate(GLISSER, [_ligne("outgoing", decor["out"]),
                             _case("outgoing", decor["t1"]), True])
        p.wait_for_selector(f"#outgoing-slot-{decor['t1']} .pill-remove")
        p.click(f"#outgoing-slot-{decor['t1']} .pill-remove")
        p.wait_for_selector(f"#outgoing-slot-{decor['t1']} .task-conn-pill", state="detached")
        assert _affectations(app, decor) == []

    def test_un_refus_du_serveur_laisse_la_pastille(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        fiche.pannes[("DELETE", f"/task-links/{decor['in']}/incoming")] = (500, {"error": "x"})
        p = _ouvrir(fiche)
        p.click(f"#incoming-slot-{decor['t1']} .pill-remove")
        p.wait_for_timeout(250)
        assert p.locator(f"#incoming-slot-{decor['t1']} .task-conn-pill").count() == 1
        assert _affectations(app, decor) == [(decor["in"], decor["t1"], "incoming")]

    def test_retirer_ferme_une_infobulle_ouverte(self, app, fiche, decor):
        _affecter(app, decor["in"], decor["t1"], "incoming")
        _affecter(app, decor["out"], decor["t2"], "outgoing")
        p = _ouvrir(fiche)
        p.click(f"#outgoing-slot-{decor['t2']} .task-conn-pill span")
        p.evaluate(f"removeTaskLinkAssignment({decor['in']}, 'incoming', {decor['t1']})")
        p.wait_for_selector(f"#incoming-slot-{decor['t1']} .task-conn-pill", state="detached")
        assert p.locator(".conn-slot-tooltip").count() == 0
