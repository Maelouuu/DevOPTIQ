# -*- coding: utf-8 -*-
"""Onglets de la fiche (`activities_tabs.js`) et mise en évidence d'une
activité ciblée (`activity_highlight.js`), EXÉCUTÉS dans Chromium.

Les clics « en-tête » et « onglet » passaient déjà (test_205) ; tout le reste
n'avait jamais tourné : le côte-à-côte (glisser un onglet sur la zone de
dépôt, remplacer un panneau, fermer un panneau), les liens profonds
`#activity-<id>-<onglet>`, `toggleAllActivities`, et la mise en évidence par
`?activity_id=`, `?highlight=` ou `?highlight_name=`.

Le côte-à-côte DÉPLACE les contenus d'onglets dans des panneaux : la propriété
qui compte est qu'aucun contenu ne se perde ni ne se duplique, quel que soit
l'enchaînement. Le banc est celui de test_205 (chaque requête servie par un
client Flask dédié) sur une carto jetable « T210 » à deux activités.
"""
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T210"
ONGLETS = ["overview", "competencies", "skills", "softskills", "time"]

pytestmark = pytest.mark.activities


@pytest.fixture
def decor(app, ids):
    from Code.models.models import Activities, Entity
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        e = Entity(name=f"Carto {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name=f"Souder {MARQUE} {tag}")
        b = Activities(entity_id=e.id, name=f"Contrôler {MARQUE} {tag}")
        db.session.add_all([a, b])
        db.session.commit()
        d = {"entite": e.id, "aid": a.id, "bid": b.id,
             "nom_a": a.name, "nom_b": b.name}
    yield d
    with app.app_context():
        db.session.rollback()
        for cle in ("aid", "bid"):
            obj = db.session.get(Activities, d[cle])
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
    yield f
    f.fermer()


def _aller(fiche, suffixe=""):
    p = fiche.page
    p.goto(ORIGINE + "/activities/view" + suffixe)
    p.add_style_tag(content="#welcome-popup-overlay{display:none!important}")
    return p


def _ouvrir(fiche, aid=None):
    aid = aid or fiche.aid
    p = _aller(fiche)
    p.click(f".activity-container[data-activity-id='{aid}'] .activity-header")
    return p


def _glisser(p, aid, onglet, cible="zone"):
    """Un glisser-déposer HTML5 complet, événement par événement.

    `cible` : "zone" (zone de dépôt) ou "left"/"right" (panneau existant)."""
    p.evaluate("""([aid, onglet, cible]) => {
        const btn = document.querySelector(
            `#content-${aid} .tab-button[data-tab-id="${onglet}-${aid}"]`);
        const dt = new DataTransfer();
        const ev = (t, el) => el.dispatchEvent(new DragEvent(t,
            {bubbles: true, cancelable: true, dataTransfer: dt}));
        ev('dragstart', btn);
        window.__t210 = {btn, dt, cible, aid};
    }""", [aid, onglet, cible])
    p.wait_for_timeout(150)  # la zone de dépôt n'apparaît qu'après 100 ms
    p.evaluate("""() => {
        const {btn, dt, cible, aid} = window.__t210;
        const el = cible === 'zone'
            ? document.getElementById(`split-drop-zone-${aid}`)
            : document.querySelector(`#content-${aid} .split-${cible} .split-panel-content`);
        const ev = (t, e) => e.dispatchEvent(new DragEvent(t,
            {bubbles: true, cancelable: true, dataTransfer: dt}));
        ev('dragover', el); ev('drop', el); ev('dragend', btn);
    }""")


def _etat(p, aid):
    """Où vit chaque contenu d'onglet et quels boutons sont actifs."""
    return p.evaluate("""([aid, onglets]) => {
        const zone = document.getElementById(`content-${aid}`);
        const out = {contenus: {}, actifs: [], visibles: [], panneaux: null,
                     split: !!zone.querySelector('.split-view-container')};
        onglets.forEach(o => {
            const n = document.querySelectorAll(`[id="${o}-${aid}"]`);
            const el = n[0];
            out.contenus[o] = {nb: n.length,
                cote: !el ? null
                    : el.closest('.split-left') ? 'left'
                    : el.closest('.split-right') ? 'right' : 'main'};
            if (el && el.offsetParent !== null) out.visibles.push(o);
        });
        zone.querySelectorAll('.tab-button.active').forEach(
            b => out.actifs.push(b.dataset.tabId.replace(`-${aid}`, '')));
        if (out.split) {
            const t = s => zone.querySelector(`.split-${s} .split-panel-header span`).textContent;
            out.panneaux = {left: t('left'), right: t('right')};
        }
        return out;
    }""", [aid, ONGLETS])


def _aucun_contenu_perdu(etat):
    return all(v["nb"] == 1 for v in etat["contenus"].values())


# ═══════════════════════════════════════════════════════════════════════════
#  REPLIER / DÉPLIER
# ═══════════════════════════════════════════════════════════════════════════

class TestRepliage:

    def test_l_en_tete_deplie_puis_replie_la_carte(self, fiche):
        p = _ouvrir(fiche)
        assert p.inner_text(f"#icon-{fiche.aid}") == "▼"
        p.click(f".activity-container[data-activity-id='{fiche.aid}'] .activity-header")
        assert not p.is_visible(f"#content-{fiche.aid}")
        assert p.inner_text(f"#icon-{fiche.aid}") == "▶"

    def test_tout_deplier_ouvre_chaque_carte(self, fiche, decor):
        p = _aller(fiche)
        p.evaluate("toggleAllActivities(true)")
        assert p.is_visible(f"#content-{decor['aid']}")
        assert p.is_visible(f"#content-{decor['bid']}")
        assert p.inner_text(f"#icon-{decor['bid']}") == "▼"

    def test_tout_replier_ferme_chaque_carte(self, fiche, decor):
        p = _aller(fiche)
        p.evaluate("toggleAllActivities(true); toggleAllActivities(false)")
        assert not p.is_visible(f"#content-{decor['aid']}")
        assert p.inner_text(f"#icon-{decor['aid']}") == "▶"

    def test_sans_argument_tout_deplier_est_le_defaut(self, fiche, decor):
        p = _aller(fiche)
        p.evaluate("toggleAllActivities()")
        assert p.is_visible(f"#content-{decor['bid']}")
        assert fiche.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  ONGLETS
# ═══════════════════════════════════════════════════════════════════════════

class TestOnglets:

    def test_un_seul_onglet_est_actif_et_visible(self, fiche):
        p = _ouvrir(fiche)
        p.click(f"button.tab-button[data-tab-id='skills-{fiche.aid}']")
        e = _etat(p, fiche.aid)
        assert e["actifs"] == ["skills"] and e["visibles"] == ["skills"]

    def test_les_onglets_d_une_carte_n_affectent_pas_l_autre(self, fiche, decor):
        p = _aller(fiche)
        p.evaluate("toggleAllActivities(true)")
        p.click(f"button.tab-button[data-tab-id='time-{decor['aid']}']")
        assert _etat(p, decor["bid"])["actifs"] == ["overview"]

    def test_tous_les_onglets_s_ouvrent_tour_a_tour(self, fiche):
        p = _ouvrir(fiche)
        for o in ONGLETS:
            p.click(f"button.tab-button[data-tab-id='{o}-{fiche.aid}']")
            assert _etat(p, fiche.aid)["visibles"] == [o]
        assert fiche.erreurs == []

    def test_les_onglets_sont_glissables(self, fiche):
        p = _ouvrir(fiche)
        n = p.locator(f"#content-{fiche.aid} .tab-button[draggable='true']").count()
        assert n == len(ONGLETS)


# ═══════════════════════════════════════════════════════════════════════════
#  CÔTE-À-CÔTE
# ═══════════════════════════════════════════════════════════════════════════

class TestCoteACote:

    def test_la_zone_de_depot_apparait_pendant_le_glisser(self, fiche):
        p = _ouvrir(fiche)
        p.evaluate(f"""() => document.querySelector(
            '#content-{fiche.aid} .tab-button[data-tab-id="skills-{fiche.aid}"]')
            .dispatchEvent(new DragEvent('dragstart', {{bubbles: true,
                dataTransfer: new DataTransfer()}}))""")
        p.wait_for_timeout(150)
        assert p.is_visible(f"#split-drop-zone-{fiche.aid}")
        assert "dragging" in p.get_attribute(
            f"button.tab-button[data-tab-id='skills-{fiche.aid}']", "class")

    def test_lacher_hors_zone_masque_la_zone_sans_partager(self, fiche):
        p = _ouvrir(fiche)
        p.evaluate(f"""() => {{
            const b = document.querySelector(
                '#content-{fiche.aid} .tab-button[data-tab-id="skills-{fiche.aid}"]');
            const dt = new DataTransfer();
            b.dispatchEvent(new DragEvent('dragstart', {{bubbles: true, dataTransfer: dt}}));
            b.dispatchEvent(new DragEvent('dragend', {{bubbles: true, dataTransfer: dt}}));
        }}""")
        p.wait_for_timeout(150)
        e = _etat(p, fiche.aid)
        assert not e["split"]
        assert "dragging" not in p.get_attribute(
            f"button.tab-button[data-tab-id='skills-{fiche.aid}']", "class")

    def test_deposer_un_onglet_ouvre_le_cote_a_cote(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        e = _etat(p, fiche.aid)
        assert e["split"]
        assert e["contenus"]["overview"]["cote"] == "left"
        assert e["contenus"]["skills"]["cote"] == "right"
        assert sorted(e["actifs"]) == ["overview", "skills"]
        assert sorted(e["visibles"]) == ["overview", "skills"]
        assert not p.is_visible(f"#split-drop-zone-{fiche.aid}")

    def test_les_en_tetes_des_panneaux_portent_le_libelle_des_onglets(self, fiche):
        p = _ouvrir(fiche)
        lib = p.get_attribute(f"button.tab-button[data-tab-id='skills-{fiche.aid}']",
                              "data-tab-label")
        _glisser(p, fiche.aid, "skills")
        assert _etat(p, fiche.aid)["panneaux"]["right"] == lib

    def test_deposer_l_onglet_deja_actif_ne_partage_pas(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "overview")
        assert not _etat(p, fiche.aid)["split"]

    def test_le_vrai_geste_souris_ouvre_aussi_le_cote_a_cote(self, fiche):
        """Glisser natif de Chromium : bouton enfoncé, attente de la zone,
        lâcher dessus."""
        p = _ouvrir(fiche)
        src = p.locator(f"button.tab-button[data-tab-id='competencies-{fiche.aid}']")
        b = src.bounding_box()
        p.mouse.move(b["x"] + 10, b["y"] + 10)
        p.mouse.down()
        p.mouse.move(b["x"] + 30, b["y"] + 30, steps=5)
        p.wait_for_selector(f"#split-drop-zone-{fiche.aid}", state="visible")
        z = p.locator(f"#split-drop-zone-{fiche.aid}").bounding_box()
        p.mouse.move(z["x"] + z["width"] / 2, z["y"] + z["height"] / 2, steps=5)
        p.mouse.up()
        e = _etat(p, fiche.aid)
        assert e["split"] and e["contenus"]["competencies"]["cote"] == "right"

    def test_remplacer_un_panneau_rend_l_ancien_contenu(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "time", cible="left")
        e = _etat(p, fiche.aid)
        assert e["contenus"]["time"]["cote"] == "left"
        assert e["contenus"]["overview"]["cote"] == "main"
        assert sorted(e["actifs"]) == ["skills", "time"]
        assert _aucun_contenu_perdu(e)

    def test_remplacer_met_a_jour_l_en_tete_du_panneau(self, fiche):
        p = _ouvrir(fiche)
        lib = p.get_attribute(f"button.tab-button[data-tab-id='time-{fiche.aid}']",
                              "data-tab-label")
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "time", cible="right")
        assert _etat(p, fiche.aid)["panneaux"]["right"] == lib
        assert p.get_attribute(f"#content-{fiche.aid} .split-right",
                               "data-tab-id") == f"time-{fiche.aid}"

    def test_deposer_sur_un_panneau_l_onglet_de_l_autre_ne_fait_rien(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "overview", cible="right")
        e = _etat(p, fiche.aid)
        assert e["contenus"]["overview"]["cote"] == "left"
        assert e["contenus"]["skills"]["cote"] == "right"

    def test_fermer_le_panneau_droit_garde_le_gauche(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        p.click(f"#content-{fiche.aid} .split-right .split-close-btn")
        e = _etat(p, fiche.aid)
        assert not e["split"]
        assert e["actifs"] == ["overview"] and e["visibles"] == ["overview"]
        assert _aucun_contenu_perdu(e)

    def test_fermer_le_panneau_gauche_garde_le_droit(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        p.click(f"#content-{fiche.aid} .split-left .split-close-btn")
        e = _etat(p, fiche.aid)
        assert e["actifs"] == ["skills"] and e["visibles"] == ["skills"]

    def test_cliquer_un_onglet_quitte_le_cote_a_cote(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        p.click(f"button.tab-button[data-tab-id='time-{fiche.aid}']")
        e = _etat(p, fiche.aid)
        assert not e["split"]
        assert e["visibles"] == ["time"]
        assert _aucun_contenu_perdu(e)

    def test_un_troisieme_onglet_depose_ne_perd_aucun_contenu(self, fiche):
        """Déjà en côte-à-côte (Vue d'ensemble | Savoirs), on dépose « Temps »
        sur la zone : l'ancien conteneur était supprimé AVEC les deux contenus
        qu'il abritait — Vue d'ensemble et Savoirs disparaissaient du DOM
        jusqu'au rechargement."""
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "time")
        e = _etat(p, fiche.aid)
        assert _aucun_contenu_perdu(e), e["contenus"]
        assert e["split"]
        assert e["contenus"]["time"]["cote"] == "right"
        assert e["contenus"]["overview"]["cote"] == "left"
        assert sorted(e["visibles"]) == ["overview", "time"]

    def test_apres_trois_depots_on_revient_aux_onglets_intacts(self, fiche):
        p = _ouvrir(fiche)
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "time")
        p.click(f"button.tab-button[data-tab-id='skills-{fiche.aid}']")
        e = _etat(p, fiche.aid)
        assert e["visibles"] == ["skills"]
        assert _aucun_contenu_perdu(e)

    def test_le_cote_a_cote_d_une_carte_laisse_l_autre_en_paix(self, fiche, decor):
        p = _aller(fiche)
        p.evaluate("toggleAllActivities(true)")
        _glisser(p, decor["aid"], "skills")
        e = _etat(p, decor["bid"])
        assert not e["split"] and e["visibles"] == ["overview"]

    def test_aucun_id_en_double_cree_par_les_manipulations(self, fiche):
        """Les fenêtres partagées des cartes (AptitudeModalOverlay…) sont déjà
        répétées par carte : on vérifie seulement que le côte-à-côte n'en
        ajoute pas."""
        p = _ouvrir(fiche)
        avant = sorted(fiche.ids_en_double())
        _glisser(p, fiche.aid, "skills")
        _glisser(p, fiche.aid, "time", cible="left")
        _glisser(p, fiche.aid, "softskills")
        p.click(f"#content-{fiche.aid} .split-left .split-close-btn")
        assert sorted(fiche.ids_en_double()) == avant
        assert fiche.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  LIENS PROFONDS  #activity-<id>-<onglet>
# ═══════════════════════════════════════════════════════════════════════════

class TestLiensProfonds:

    def test_le_lien_ouvre_la_carte_sur_l_onglet_demande(self, fiche):
        p = _aller(fiche, f"#activity-{fiche.aid}-softskills")
        p.wait_for_selector(f"#softskills-{fiche.aid}", state="visible")
        assert _etat(p, fiche.aid)["actifs"] == ["softskills"]
        assert p.inner_text(f"#icon-{fiche.aid}") == "▼"

    def test_sans_onglet_le_lien_ouvre_la_vue_d_ensemble(self, fiche):
        p = _aller(fiche, f"#activity-{fiche.aid}")
        p.wait_for_selector(f"#overview-{fiche.aid}", state="visible")
        assert _etat(p, fiche.aid)["visibles"] == ["overview"]

    def test_un_onglet_inconnu_ne_vide_pas_la_carte(self, fiche):
        """`#activity-12-inexistant` masquait tous les contenus et désactivait
        tous les boutons : carte ouverte mais blanche."""
        p = _aller(fiche, f"#activity-{fiche.aid}-inexistant")
        p.wait_for_selector(f"#content-{fiche.aid}", state="visible")
        e = _etat(p, fiche.aid)
        assert e["visibles"] == ["overview"] and e["actifs"] == ["overview"]

    def test_un_hash_etranger_ne_touche_a_rien(self, fiche):
        p = _aller(fiche, "#ailleurs")
        p.wait_for_timeout(200)
        assert not p.is_visible(f"#content-{fiche.aid}")
        assert fiche.erreurs == []

    def test_un_lien_vers_une_activite_absente_est_sans_erreur(self, fiche):
        p = _aller(fiche, "#activity-99999999-skills")
        p.wait_for_timeout(200)
        assert fiche.erreurs == []

    def test_open_activity_tab_garde_une_carte_deja_ouverte(self, fiche):
        p = _ouvrir(fiche)
        p.evaluate(f"openActivityTab('{fiche.aid}', 'time')")
        assert p.is_visible(f"#content-{fiche.aid}")
        assert _etat(p, fiche.aid)["visibles"] == ["time"]


# ═══════════════════════════════════════════════════════════════════════════
#  MISE EN ÉVIDENCE  (activity_highlight.js)
# ═══════════════════════════════════════════════════════════════════════════

def _surlignees(p):
    return p.evaluate("""() => Array.from(
        document.querySelectorAll('.activity-container.highlighted-activity'))
        .map(c => c.dataset.activityId)""")


class TestMiseEnEvidence:

    def test_activity_id_surligne_et_ouvre_la_carte(self, fiche, decor):
        p = _aller(fiche, f"?activity_id={decor['bid']}")
        p.wait_for_selector(f"#content-{decor['bid']}", state="visible")
        assert _surlignees(p) == [str(decor["bid"])]

    def test_activity_id_place_la_carte_dans_la_section_speciale(self, fiche, decor):
        p = _aller(fiche, f"?activity_id={decor['bid']}")
        assert p.is_visible("#special-activity-section")
        assert p.locator(f"#special-activity-inner .activity-container"
                         f"[data-activity-id='{decor['bid']}']").count() == 1

    def test_highlight_surligne_aussi(self, fiche, decor):
        p = _aller(fiche, f"?highlight={decor['aid']}")
        p.wait_for_selector(f"#content-{decor['aid']}", state="visible")
        assert _surlignees(p) == [str(decor["aid"])]

    def test_highlight_name_trouve_la_carte_par_son_nom(self, fiche, decor):
        nom = decor["nom_b"].upper()
        p = _aller(fiche, "?highlight_name=" + nom.replace(" ", "%20"))
        p.wait_for_selector(f"#content-{decor['bid']}", state="visible")
        assert _surlignees(p) == [str(decor["bid"])]

    def test_highlight_name_inconnu_ne_surligne_rien(self, fiche):
        p = _aller(fiche, "?highlight_name=Activite%20fantome")
        p.wait_for_timeout(150)
        assert _surlignees(p) == []
        assert fiche.erreurs == []

    def test_un_id_inconnu_ne_surligne_rien(self, fiche):
        p = _aller(fiche, "?highlight=99999999")
        p.wait_for_timeout(150)
        assert _surlignees(p) == []
        assert fiche.erreurs == []

    def test_un_id_malforme_ne_declenche_pas_d_erreur(self, fiche):
        """Un guillemet dans l'URL rendait le sélecteur CSS invalide :
        `querySelector` levait une SyntaxError non rattrapée."""
        p = _aller(fiche, '?highlight=12%22%5D')
        p.wait_for_timeout(150)
        assert fiche.erreurs == []
        assert _surlignees(p) == []

    def test_sans_parametre_rien_n_est_surligne(self, fiche):
        p = _aller(fiche)
        p.wait_for_timeout(150)
        assert _surlignees(p) == []
        assert not p.is_visible(f"#content-{fiche.aid}")
