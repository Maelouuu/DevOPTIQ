# -*- coding: utf-8 -*-
"""Onglets de la fiche activité et vue partagée (`activities_tabs.js`), exécutés.

Le script n'avait jamais tourné dans la suite. Il porte : le dépliage d'une
carte, le changement d'onglet, l'ouverture par lien profond
(`#activity-<id>-<onglet>`), « Tout ouvrir / Tout fermer » et surtout la VUE
PARTAGÉE : glisser un onglet sur la zone de dépôt affiche deux onglets côte à
côte ; on peut ensuite remplacer un panneau, en fermer un, ou revenir aux
onglets. On vérifie que les contenus déplacés reviennent bien dans la carte
(sinon un onglet disparaîtrait de la page).

Banc et données jetables : ceux de `test_205`.
"""
import pytest

from tests.test_190_outils_page_executee import ORIGINE, navigateur  # noqa: F401
from tests.test_205_fiche_activite_executee import decor, fiche  # noqa: F401

pytestmark = pytest.mark.activities

ONGLETS = ("overview", "competencies", "skills", "softskills", "time")


def _glisser(p, aid, onglet, cible=None):
    """Glisser-déposer HTML5 synthétique : dragstart → (100 ms) → drop → dragend.

    `cible` : sélecteur du point de dépôt (par défaut la zone de dépôt)."""
    cible = cible or f"#split-drop-zone-{aid}"
    p.evaluate("""([sel]) => {
        const dt = new DataTransfer();
        window.__dt = dt;
        document.querySelector(sel).dispatchEvent(
            new DragEvent('dragstart', {bubbles: true, dataTransfer: dt}));
    }""", [f"#content-{aid} .tab-button[data-tab-id='{onglet}-{aid}']"])
    # La zone de dépôt n'apparaît qu'après 100 ms : on l'attend dans tous les cas.
    p.wait_for_selector(f"#split-drop-zone-{aid}", state="visible", timeout=3000)
    p.evaluate("""([sel, src]) => {
        const dt = window.__dt, z = document.querySelector(sel);
        z.dispatchEvent(new DragEvent('dragover', {bubbles: true, cancelable: true, dataTransfer: dt}));
        z.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt}));
        document.querySelector(src).dispatchEvent(
            new DragEvent('dragend', {bubbles: true, dataTransfer: dt}));
    }""", [cible, f"#content-{aid} .tab-button[data-tab-id='{onglet}-{aid}']"])


def _actifs(p, aid):
    return p.eval_on_selector_all(f"#content-{aid} .tab-button.active",
                                  "l => l.map(b => b.dataset.tabId.split('-')[0])")


def _onglets_dans_la_carte(p, aid):
    """Chaque contenu d'onglet existe une fois et reste DANS la carte."""
    return p.evaluate("""([aid, onglets]) => onglets.map(o => {
        const l = document.querySelectorAll('[id="' + o + '-' + aid + '"]');
        return l.length === 1 && document.getElementById('content-' + aid).contains(l[0]);
    })""", [aid, list(ONGLETS)])


def _partage(fiche, gauche="overview", droite="skills"):
    p = fiche.ouvrir(None if gauche == "overview" else gauche)
    _glisser(p, fiche.aid, droite)
    p.wait_for_selector(f"#content-{fiche.aid} .split-view-container")
    return p


# ═══════════════════════════════════════════════════════════════════════════
#  CARTE ET ONGLETS
# ═══════════════════════════════════════════════════════════════════════════

class TestCarteEtOnglets:

    def test_l_en_tete_deplie_puis_replie_et_change_la_fleche(self, fiche):
        p = fiche.ouvrir(None)
        assert p.inner_text(f"#icon-{fiche.aid}") == "▼"
        p.click(f".activity-container[data-activity-id='{fiche.aid}'] .activity-header")
        assert not p.is_visible(f"#content-{fiche.aid}")
        assert p.inner_text(f"#icon-{fiche.aid}") == "▶"

    def test_vue_d_ensemble_active_a_l_ouverture(self, fiche):
        p = fiche.ouvrir(None)
        assert _actifs(p, fiche.aid) == ["overview"]
        assert p.is_visible(f"#overview-{fiche.aid}")

    @pytest.mark.parametrize("onglet", ONGLETS[1:])
    def test_cliquer_un_onglet_n_affiche_que_lui(self, fiche, onglet):
        p = fiche.ouvrir(onglet)
        assert _actifs(p, fiche.aid) == [onglet]
        visibles = [o for o in ONGLETS if p.is_visible(f"#{o}-{fiche.aid}")]
        assert visibles == [onglet]

    def test_tout_fermer_puis_tout_ouvrir(self, fiche):
        p = fiche.ouvrir(None)
        p.evaluate("toggleAllActivities(false)")
        assert not p.is_visible(f"#content-{fiche.aid}")
        assert p.inner_text(f"#icon-{fiche.aid}") == "▶"
        p.evaluate("toggleAllActivities()")
        assert p.is_visible(f"#content-{fiche.aid}")
        assert p.inner_text(f"#icon-{fiche.aid}") == "▼"

    def test_open_activity_tab_deplie_et_choisit_l_onglet(self, fiche):
        p = fiche.page
        p.goto(ORIGINE + "/activities/view")
        p.evaluate("aid => openActivityTab(aid, 'softskills')", fiche.aid)
        assert p.is_visible(f"#content-{fiche.aid}")
        assert p.inner_text(f"#icon-{fiche.aid}") == "▼"
        assert p.is_visible(f"#softskills-{fiche.aid}")

    def test_open_activity_tab_sur_une_activite_absente_ne_plante_pas(self, fiche):
        p = fiche.ouvrir(None)
        p.evaluate("openActivityTab(987654321, 'skills')")
        assert fiche.erreurs == []


class TestLienProfond:

    def test_le_lien_ouvre_la_carte_sur_l_onglet_demande(self, fiche):
        p = fiche.page
        p.goto(ORIGINE + f"/activities/view#activity-{fiche.aid}-time")
        p.wait_for_selector(f"#time-{fiche.aid}", state="visible")
        assert p.is_visible(f"#content-{fiche.aid}")
        assert fiche.erreurs == []

    def test_sans_onglet_le_lien_ouvre_la_vue_d_ensemble(self, fiche):
        p = fiche.page
        p.goto(ORIGINE + f"/activities/view#activity-{fiche.aid}")
        p.wait_for_selector(f"#content-{fiche.aid}", state="visible")
        assert p.is_visible(f"#overview-{fiche.aid}")

    def test_un_hash_etranger_ne_deplie_rien(self, fiche):
        p = fiche.page
        p.goto(ORIGINE + "/activities/view#ailleurs")
        p.wait_for_timeout(250)
        assert not p.is_visible(f"#content-{fiche.aid}")
        assert fiche.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  VUE PARTAGÉE (glisser un onglet)
# ═══════════════════════════════════════════════════════════════════════════

class TestVuePartagee:

    def test_la_zone_de_depot_apparait_pendant_le_glisser_et_disparait_apres(self, fiche):
        p = fiche.ouvrir(None)
        zone = f"#split-drop-zone-{fiche.aid}"
        assert not p.is_visible(zone)
        p.evaluate("""s => document.querySelector(s).dispatchEvent(
            new DragEvent('dragstart', {bubbles: true, dataTransfer: new DataTransfer()}))""",
                   f".tab-button[data-tab-id='skills-{fiche.aid}']")
        p.wait_for_selector(zone, state="visible")
        assert "dragging" in p.get_attribute(f".tab-button[data-tab-id='skills-{fiche.aid}']", "class")
        p.evaluate("""s => document.querySelector(s).dispatchEvent(
            new DragEvent('dragend', {bubbles: true}))""",
                   f".tab-button[data-tab-id='skills-{fiche.aid}']")
        assert not p.is_visible(zone)
        assert "dragging" not in p.get_attribute(f".tab-button[data-tab-id='skills-{fiche.aid}']", "class")

    def test_deposer_affiche_l_onglet_actif_a_gauche_et_le_glisse_a_droite(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        assert p.get_attribute(f"#content-{aid} .split-left", "data-tab-id") == f"overview-{aid}"
        assert p.get_attribute(f"#content-{aid} .split-right", "data-tab-id") == f"skills-{aid}"
        assert p.is_visible(f"#split-left-content-{aid} #overview-{aid}")
        assert p.is_visible(f"#split-right-content-{aid} #skills-{aid}")
        assert sorted(_actifs(p, aid)) == ["overview", "skills"]

    def test_les_en_tetes_de_panneau_portent_le_nom_des_onglets(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        g = p.get_attribute(f".tab-button[data-tab-id='overview-{aid}']", "data-tab-label")
        d = p.get_attribute(f".tab-button[data-tab-id='skills-{aid}']", "data-tab-label")
        assert p.inner_text(f"#content-{aid} .split-left .split-panel-header span") == g
        assert p.inner_text(f"#content-{aid} .split-right .split-panel-header span") == d

    def test_deposer_l_onglet_deja_actif_ne_partage_pas(self, fiche):
        p = fiche.ouvrir("skills")
        _glisser(p, fiche.aid, "skills")
        assert p.query_selector(f"#content-{fiche.aid} .split-view-container") is None
        assert _actifs(p, fiche.aid) == ["skills"]

    def test_la_zone_de_depot_est_cachee_une_fois_partage(self, fiche):
        p = _partage(fiche)
        assert not p.is_visible(f"#split-drop-zone-{fiche.aid}")

    def test_glisser_sur_un_panneau_le_remplace(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        _glisser(p, aid, "softskills", cible=f"#content-{aid} .split-left .split-panel-header")
        assert p.get_attribute(f"#content-{aid} .split-left", "data-tab-id") == f"softskills-{aid}"
        assert p.is_visible(f"#split-left-content-{aid} #softskills-{aid}")
        assert sorted(_actifs(p, aid)) == ["skills", "softskills"]
        assert p.inner_text(f"#content-{aid} .split-left .split-panel-header span") == \
            p.get_attribute(f".tab-button[data-tab-id='softskills-{aid}']", "data-tab-label")
        # L'ancien contenu (vue d'ensemble) est revenu dans la carte, masqué.
        assert all(_onglets_dans_la_carte(p, aid))
        assert not p.is_visible(f"#overview-{aid}")

    def test_glisser_sur_un_panneau_l_onglet_de_l_autre_cote_ne_change_rien(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        _glisser(p, aid, "skills", cible=f"#content-{aid} .split-left .split-panel-header")
        assert p.get_attribute(f"#content-{aid} .split-left", "data-tab-id") == f"overview-{aid}"
        assert p.get_attribute(f"#content-{aid} .split-right", "data-tab-id") == f"skills-{aid}"

    def test_fermer_le_panneau_droit_garde_le_gauche_en_plein(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        p.click(f"#content-{aid} .split-right .split-close-btn")
        assert p.query_selector(f"#content-{aid} .split-view-container") is None
        assert _actifs(p, aid) == ["overview"]
        assert p.is_visible(f"#overview-{aid}") and not p.is_visible(f"#skills-{aid}")
        assert all(_onglets_dans_la_carte(p, aid))

    def test_fermer_le_panneau_gauche_garde_le_droit(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        p.click(f"#content-{aid} .split-left .split-close-btn")
        assert _actifs(p, aid) == ["skills"]
        assert p.is_visible(f"#skills-{aid}") and not p.is_visible(f"#overview-{aid}")

    def test_cliquer_un_onglet_quitte_la_vue_partagee(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        p.click(f"button.tab-button[data-tab-id='time-{aid}']")
        assert p.query_selector(f"#content-{aid} .split-view-container") is None
        assert _actifs(p, aid) == ["time"]
        assert [o for o in ONGLETS if p.is_visible(f"#{o}-{aid}")] == ["time"]
        assert all(_onglets_dans_la_carte(p, aid))

    def test_repartager_remplace_l_ancienne_vue_sans_doublon(self, fiche):
        p = _partage(fiche)
        aid = fiche.aid
        p.click(f"button.tab-button[data-tab-id='time-{aid}']")
        _glisser(p, aid, "softskills")
        p.wait_for_selector(f"#content-{aid} .split-view-container")
        assert len(p.query_selector_all(f"#content-{aid} .split-view-container")) == 1
        assert p.get_attribute(f"#content-{aid} .split-left", "data-tab-id") == f"time-{aid}"
        assert all(_onglets_dans_la_carte(p, aid))
        assert fiche.ids_en_double() == []

    def test_les_formulaires_restent_utilisables_dans_un_panneau(self, app, fiche):
        """Le contenu est DÉPLACÉ (pas cloné) : ses boutons marchent toujours."""
        from Code.models.models import Savoir
        from tests.test_205_fiche_activite_executee import _lignes
        p = _partage(fiche)
        aid = fiche.aid
        p.click(f"#split-right-content-{aid} .sf-sv-column:first-child .add-item-section > button")
        p.fill(f"#add-savoir-input-{aid}", "Lire un schéma")
        p.click(f"#add-savoir-form-{aid} .icon-btn-success")
        fiche.attendre("() => [...document.querySelectorAll('.sf-text')]"
                       ".some(e => e.textContent.trim() === 'Lire un schéma')")
        assert _lignes(app, Savoir, aid) == ["Lire un plan", "Lire un schéma"]

    def test_un_vrai_glisser_a_la_souris_partage_aussi(self, fiche):
        p = fiche.ouvrir(None)
        aid = fiche.aid
        src = p.locator(f".tab-button[data-tab-id='competencies-{aid}']")
        box = src.bounding_box()
        p.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        p.mouse.down()
        p.mouse.move(box["x"] + 30, box["y"] + 40, steps=5)
        p.wait_for_selector(f"#split-drop-zone-{aid}", state="visible")
        zb = p.locator(f"#split-drop-zone-{aid}").bounding_box()
        p.mouse.move(zb["x"] + zb["width"] / 2, zb["y"] + zb["height"] / 2, steps=8)
        p.mouse.up()
        p.wait_for_selector(f"#content-{aid} .split-view-container")
        assert p.get_attribute(f"#content-{aid} .split-right", "data-tab-id") == f"competencies-{aid}"
        assert not p.is_visible(f"#split-drop-zone-{aid}")
