# -*- coding: utf-8 -*-
"""`highlight-extco-map.js` (mise en évidence des activités externes), EXÉCUTÉ.

Le script n'avait jamais tourné. Son contrat est fin : griser TOUT le SVG
sauf les activités listées dans `window.EXTCO_ACTIVITY_IDS`, puis restaurer
EXACTEMENT l'état d'origine — attribut présentationnel ET style en ligne
(les SVG Visio écrivent souvent `style="fill:…"`). Un aller-retour qui perd
un `fill="none"` ou ajoute un `style` vide change le dessin : seul un
navigateur, qui calcule les styles, peut le vérifier.

Le banc est une page minimale (aucune requête) : le script est injecté tel
quel, sur un SVG qui reprend les cas délicats.
"""
import os

import pytest

from tests.test_190_outils_page_executee import navigateur  # noqa: F401

pytestmark = pytest.mark.activities

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RACINE, "static", "js", "highlight-extco-map.js")

SVG = """
<svg id="carte" xmlns="http://www.w3.org/2000/svg" width="400" height="200">
  <defs><marker id="m"><path id="pointe" d="M0,0 L5,5" fill="#000"/></marker>
    <linearGradient id="g"><stop id="arret" offset="0" stop-color="#f00"/></linearGradient>
  </defs>
  <style>.css-rouge { fill: #ff0000; }</style>
  <rect id="bande" x="0" y="0" width="400" height="200" fill="#fde68a" stroke="#000"/>
  <g class="carto-activity" data-activity-id="7" id="ext">
    <rect id="ext-forme" x="10" y="10" width="50" height="30" fill="#22c55e" stroke="#065f46"/>
    <text id="ext-texte" x="12" y="25" fill="#111">Externe</text>
  </g>
  <g class="carto-activity" data-activity-id="8" id="int" style="filter: blur(0px);">
    <rect id="int-forme" x="100" y="10" width="50" height="30" style="fill: rgb(236, 72, 153);"/>
    <text id="int-texte" x="102" y="25">Interne<tspan id="int-tspan" fill="#333">!</tspan></text>
  </g>
  <rect id="classe" class="css-rouge" x="200" y="10" width="20" height="20"/>
  <path id="fleche" d="M60,25 L100,25" fill="none" stroke="#475569"/>
  <rect id="vide" x="300" y="10" width="10" height="10" fill="none" stroke="none"/>
</svg>
"""


@pytest.fixture
def page(navigateur):
    ctx = navigateur.new_context()
    p = ctx.new_page()
    erreurs = []
    p.on("pageerror", lambda e: erreurs.append(str(e)))
    p.set_content("<!doctype html><html><body>%s</body></html>" % SVG)
    p.evaluate("window.EXTCO_ACTIVITY_IDS = [7, '42']")
    with open(SCRIPT, encoding="utf-8") as fh:
        p.add_script_tag(content=fh.read())
    p.erreurs = erreurs
    yield p
    ctx.close()


ETAT = """(id) => { const e = document.getElementById(id);
    return {attrFill: e.getAttribute('fill'), attrStroke: e.getAttribute('stroke'),
            style: e.getAttribute('style'), cls: e.getAttribute('class'),
            fill: getComputedStyle(e).fill, stroke: getComputedStyle(e).stroke,
            data: Object.assign({}, e.dataset)}; }"""

IDS = ["bande", "ext", "ext-forme", "ext-texte", "int", "int-forme", "int-texte",
       "int-tspan", "classe", "fleche", "vide", "pointe", "arret"]

GRIS_FORME = "rgb(203, 213, 225)"     # #cbd5e1
GRIS_TRAIT = "rgb(148, 163, 184)"     # #94a3b8


def _etat(p, i):
    """`style=""` laissé par la restauration ne change rien au dessin : il
    compte comme l'absence d'attribut."""
    e = p.evaluate(ETAT, i)
    e["style"] = e["style"] or None
    return e


def _allumer(p):
    p.evaluate("applyExtcoMapHighlight(document.getElementById('carte'))")


class TestEtatInitial:

    def test_le_script_se_charge_sans_erreur_et_eteint(self, page):
        assert page.erreurs == []
        assert page.evaluate("isExtcoMapHighlightActive()") is False

    def test_le_compte_suit_la_liste_du_serveur(self, page):
        assert page.evaluate("extcoMapCount()") == 2
        page.evaluate("window.EXTCO_ACTIVITY_IDS = undefined")
        assert page.evaluate("extcoMapCount()") == 0


class TestAllumer:

    def test_les_activites_externes_gardent_leur_couleur(self, page):
        _allumer(page)
        assert _etat(page, "ext-forme")["fill"] == "rgb(34, 197, 94)"
        assert _etat(page, "ext-texte")["fill"] == "rgb(17, 17, 17)"

    def test_les_ids_sont_compares_en_texte(self, page):
        """Le serveur peut sérialiser 7 ou '7' : les deux désignent la forme."""
        _allumer(page)
        assert "extco-keep" in _etat(page, "ext")["cls"]
        assert "extco-keep" not in (_etat(page, "int")["cls"] or "")

    def test_le_reste_est_grise_forme_et_contour(self, page):
        _allumer(page)
        bande = _etat(page, "bande")
        assert bande["fill"] == GRIS_FORME and bande["stroke"] == GRIS_TRAIT

    def test_un_style_en_ligne_visio_est_grise_aussi(self, page):
        _allumer(page)
        assert _etat(page, "int-forme")["fill"] == GRIS_FORME

    def test_une_couleur_venue_d_une_regle_css_est_grisee(self, page):
        _allumer(page)
        assert _etat(page, "classe")["fill"] == GRIS_FORME

    def test_les_textes_prennent_le_gris_des_libelles(self, page):
        _allumer(page)
        assert _etat(page, "int-texte")["fill"] == GRIS_TRAIT
        assert _etat(page, "int-tspan")["fill"] == GRIS_TRAIT

    def test_un_fill_none_n_est_pas_rempli(self, page):
        _allumer(page)
        fleche = _etat(page, "fleche")
        assert fleche["fill"] == "none" and fleche["stroke"] == GRIS_TRAIT
        assert _etat(page, "vide")["data"] == {}

    def test_les_balises_de_definition_ne_sont_pas_touchees(self, page):
        _allumer(page)
        assert _etat(page, "arret")["data"] == {}
        assert page.evaluate("Object.keys(document.querySelector('marker').dataset)") == []

    def test_la_pointe_des_fleches_est_grisee_avec_les_connecteurs(self, page):
        _allumer(page)
        assert _etat(page, "pointe")["fill"] == GRIS_FORME

    def test_un_halo_rose_entoure_les_activites_gardees(self, page):
        _allumer(page)
        filtre = page.evaluate("document.getElementById('ext').style.filter")
        assert "drop-shadow" in filtre and "236, 72, 153" in filtre

    def test_l_etat_actif_et_la_classe_racine(self, page):
        _allumer(page)
        assert page.evaluate("isExtcoMapHighlightActive()") is True
        assert "extco-highlight-active" in page.get_attribute("#carte", "class")

    def test_allumer_deux_fois_ne_perd_pas_la_couleur_d_origine(self, page):
        avant = _etat(page, "bande")
        _allumer(page)
        _allumer(page)
        page.evaluate("clearExtcoMapHighlight(document.getElementById('carte'))")
        assert _etat(page, "bande") == avant

    def test_sans_racine_rien_ne_se_passe(self, page):
        page.evaluate("applyExtcoMapHighlight(null); clearExtcoMapHighlight(null)")
        assert page.evaluate("isExtcoMapHighlightActive()") is False
        assert page.erreurs == []

    def test_liste_vide_grise_toute_la_carte(self, page):
        page.evaluate("window.EXTCO_ACTIVITY_IDS = []")
        _allumer(page)
        assert _etat(page, "ext-forme")["fill"] == GRIS_FORME
        assert page.locator(".extco-keep").count() == 0


class TestEteindre:

    def test_l_aller_retour_restaure_exactement_chaque_element(self, page):
        avant = {i: _etat(page, i) for i in IDS}
        _allumer(page)
        page.evaluate("clearExtcoMapHighlight(document.getElementById('carte'))")
        apres = {i: _etat(page, i) for i in IDS}
        assert apres == avant

    def test_le_filtre_d_origine_d_une_activite_gardee_est_rendu(self, page):
        page.evaluate("window.EXTCO_ACTIVITY_IDS = [8]")
        _allumer(page)
        page.evaluate("clearExtcoMapHighlight(document.getElementById('carte'))")
        assert page.evaluate("document.getElementById('int').style.filter") == "blur(0px)"

    def test_eteindre_retire_l_etat_actif(self, page):
        _allumer(page)
        page.evaluate("clearExtcoMapHighlight(document.getElementById('carte'))")
        assert page.evaluate("isExtcoMapHighlightActive()") is False
        assert "extco-highlight-active" not in (page.get_attribute("#carte", "class") or "")
        assert page.locator(".extco-keep").count() == 0


class TestBascule:

    def test_la_bascule_alterne_et_renvoie_le_nouvel_etat(self, page):
        assert page.evaluate("toggleExtcoMapHighlight(document.getElementById('carte'))") is True
        assert _etat(page, "bande")["fill"] == GRIS_FORME
        assert page.evaluate("toggleExtcoMapHighlight(document.getElementById('carte'))") is False
        assert _etat(page, "bande")["fill"] == "rgb(253, 230, 138)"

    def test_une_forme_ajoutee_pendant_la_mise_en_evidence_est_rendue_intacte(self, page):
        """Ajoutée après coup, elle n'a rien de sauvegardé : l'éteindre ne
        doit pas lui inventer d'attribut ni de style."""
        _allumer(page)
        page.evaluate("""() => {
            const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
            r.id = 'tardive'; r.setAttribute('fill', '#0000ff');
            document.getElementById('carte').appendChild(r); }""")
        page.evaluate("clearExtcoMapHighlight(document.getElementById('carte'))")
        tardive = _etat(page, "tardive")
        assert tardive["attrFill"] == "#0000ff" and tardive["style"] is None


class TestBrancheSurLaCarte:

    def test_la_page_carte_charge_le_script_avant_activities_map(self):
        with open(os.path.join(RACINE, "Code", "routes", "templates",
                               "activities_map.html"), encoding="utf-8") as fh:
            src = fh.read()
        assert src.index("js/highlight-extco-map.js") < src.index("js/activities_map.js")
        assert "window.EXTCO_ACTIVITY_IDS" in src

    def test_le_survol_de_la_carte_se_tait_pendant_la_mise_en_evidence(self):
        with open(os.path.join(RACINE, "static", "js", "activities_map.js"),
                  encoding="utf-8") as fh:
            src = fh.read()
        assert src.count("isExtcoMapHighlightActive()") >= 2
