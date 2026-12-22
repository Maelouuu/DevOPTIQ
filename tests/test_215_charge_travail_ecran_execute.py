# -*- coding: utf-8 -*-
"""La charge de travail de la page RH (`rh_charge.js`), EXÉCUTÉE.

Le bloc ④ de `/gestion_rh/` — le damier rôle × cartographie, la zone « sans
mesure », la jauge posée dans la liste des personnes, la fenêtre de détail et
l'avertissement du plafond — n'était vérifié que côté serveur (test_171 /
test_172) et par lecture de source. Ses ~740 lignes n'avaient jamais tourné.

Deux modes, sur le banc de `test_190` :
  · `faux` — l'API `/gestion_rh/api/charge` rend un relevé FORGÉ, pour chaque
    branche du rendu ;
  · réel  — le décor jetable de `test_171` traverse les vraies routes, et on
    vérifie l'effet EN BASE.

Six défauts ne se voyaient qu'en exécutant, chacun gardé ici :
  · « 1 rôle » affiché pour ZÉRO, et « 1 temps plein » pour 0,3 ;
  · l'avertissement du plafond suivait encore la règle abandonnée le 28/11 ;
  · un déplacement REFUSÉ laissait à l'écran la carto refusée ;
  · un second avertissement laissait la première case cochée, sans rien
    d'enregistré ;
  · une réponse lente écrasait le mois choisi après elle ;
  · une panne de la charge annonçait une panne des compétences.
"""
import copy
import json

import pytest

from Code.extensions import db
from tests.test_171_charge_travail import _Decor
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, Banc, _client_flask, navigateur)

pytestmark = pytest.mark.gestion_rh

API = "/gestion_rh/api/charge"
H = 60          # le relevé est en minutes


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

class PageCharge(Banc):
    """`faux` : le relevé rendu — un dict, ou une fonction chemin → dict."""

    def __init__(self, nav, client):
        super().__init__(nav, client)
        self.faux = None
        self.statut = 200
        self.appels = []
        self.coupe = False
        self.role_carto = None      # (statut, corps) forcés, ou "coupe"
        self.retenues = None        # liste → les réponses attendent dedans

    def _servir(self, route):
        req = route.request
        chemin = req.url[len(ORIGINE):] if req.url.startswith(ORIGINE) else ""
        if chemin.startswith(API):
            self.appels.append(chemin)
            if self.coupe:
                return route.abort()
            if self.faux is not None:
                d = self.faux(chemin) if callable(self.faux) else self.faux
                rendre = lambda: route.fulfill(  # noqa: E731
                    status=self.statut, content_type="application/json",
                    body=json.dumps(d))
                if self.retenues is not None:
                    self.retenues.append(rendre)
                    return None
                return rendre()
        if chemin == "/gestion_rh/role_carto" and self.role_carto is not None:
            self.requetes.append((req.method, chemin, json.loads(req.post_data)))
            if self.role_carto == "coupe":
                return route.abort()
            return route.fulfill(status=self.role_carto[0],
                                 content_type="application/json",
                                 body=json.dumps(self.role_carto[1]))
        return super()._servir(route)

    def ouvrir(self):
        self.page.goto(ORIGINE + "/gestion_rh/")
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.page.wait_for_function(
            "t => { const z = document.getElementById('ch-corps');"
            " return z && z.children.length && !z.textContent.includes(t); }",
            arg="Chargement...")
        return self.page

    def txt(self, sel):
        return " ".join((self.page.text_content(sel) or "").split())

    def textes(self, sel):
        return [" ".join(t.split()) for t in
                self.page.locator(sel).all_text_contents()]

    def cache(self, sel):
        return self.page.locator(sel).evaluate(
            "e => e.classList.contains('hidden')")

    def clic(self, sel):
        self.page.locator(sel).first.dispatch_event("click")

    def cellule(self, pid):
        """Pose une cellule `[data-ch]` comme le fait `gestion_rh.js`, et
        prévient par le même événement."""
        self.page.evaluate(
            """id => { let b = document.getElementById('t215-cel');
                 if (!b) { b = document.createElement('div'); b.id = 't215-cel';
                           document.body.appendChild(b); }
                 b.dataset.ch = id;
                 document.dispatchEvent(new CustomEvent('grh:personnes')); }""", pid)
        return self.page.locator("#t215-cel")

    def detail(self, pid):
        self.cellule(pid)
        self.clic("#t215-cel [data-ch-ouvre]")

    def choisir_et_retenir(self, mois):
        """Choisit un mois et attend que sa requête soit RETENUE."""
        n = len(self.retenues)
        self.page.select_option("#ch-periode", mois)
        for _ in range(100):
            if len(self.retenues) > n:
                return
            self.page.wait_for_timeout(20)
        raise AssertionError("aucune lecture partie pour " + mois)

    def titres(self):
        return self.textes(".ch-dm thead th")


def _mesure(ent, nom, h, n=2):
    return {"analyse_id": 1, "nom": "", "entite_id": ent, "entite": nom,
            "periode": "2026-11", "n_activites": n, "annuel_min": h * H}


def _titulaire(i, nom):
    return {"id": i, "nom": nom}


def _role(i, nom, mesures=(), **maj):
    tot = sum(m["annuel_min"] for m in mesures)
    r = {"id": i, "nom": nom, "mesure": bool(mesures),
         "annuel_min": tot if mesures else None,
         "part": tot / (1000 * H) if mesures else None,
         "mesures": list(mesures), "generique_min": None,
         "mesure_min": tot if mesures else None, "derniere_periode": None,
         "cartos_possibles": [], "titulaires": [], "titulaires_carto": {},
         "sans_carto": []}
    r.update(maj)
    return r


def _tenu(i, nom, h, ent=None, ent_nom="", cartos=()):
    return {"id": i, "nom": nom, "annuel_min": None if h is None else h * H,
            "entite_id": ent, "entite": ent_nom, "cartos": list(cartos)}


def _personne(i, nom, h, roles, sans=0):
    return {"id": i, "nom": nom, "email": "x@ex.com", "n_roles": len(roles),
            "annuel_min": None if h is None else h * H,
            "part_plafond": None if h is None else h / 800,
            "sans_mesure": sans, "roles": roles}


#: Un temps plein de 1 000 h, un plafond de 800 h : les parts se lisent de tête.
RELEVE = {
    "ok": True, "portee": "mois", "a_generiques": False,
    "periode": "2026-11", "periodes": ["2026-11", "2026-10"],
    "calendrier": {"weeks_per_year": 40, "days_per_week": 5, "hours_per_day": 5},
    "plein_temps_min": 1000 * H, "plafond_min": 800 * H, "part_plafond": 0.8,
    "roles": [
        _role(11, "Soudeur", [_mesure(71, "Atelier", 200, 1),
                              _mesure(72, "Bureau", 1000, 3)],
              titulaires_carto={"71": [_titulaire(1, "Alice Arnaud")]}),
        _role(12, "Monteur", [_mesure(71, "Atelier", 100)],
              titulaires_carto={"72": [_titulaire(2, "Bruno Bel")]}),
        _role(13, "Électricien", derniere_periode="2026-09",
              cartos_possibles=[{"id": 71, "nom": "Atelier"},
                                {"id": 72, "nom": "Bureau"}]),
        _role(14, "Peintre", cartos_possibles=[{"id": 72, "nom": "Bureau"}]),
        _role(15, "Archiviste"),
    ],
    "personnes": [
        _personne(1, "Alice Arnaud", 1200, [
            _tenu(11, "Soudeur", 1200, 71, "Atelier",
                  [{"id": 71, "nom": "Atelier", "annuel_min": 200 * H},
                   {"id": 72, "nom": "Bureau", "annuel_min": 1000 * H}]),
            _tenu(13, "Électricien", None, 99, "Lointaine")], sans=1),
        _personne(2, "Bruno Bel", 640, [_tenu(12, "Monteur", 640)]),
        _personne(3, "Chloé Cyr", 80, [_tenu(12, "Monteur", 80)]),
        _personne(4, "Denis", None, [_tenu(15, "Archiviste", None)], sans=1),
        _personne(5, "Eve", None, []),
    ],
}


def releve(**maj):
    d = copy.deepcopy(RELEVE)
    d.update(maj)
    return d


@pytest.fixture
def banc(app, ids, navigateur):
    b = PageCharge(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    b.faux = releve()
    yield b
    b.fermer()


@pytest.fixture
def banc_en(banc):
    with banc.client.session_transaction() as s:
        s["lang"] = "en"
    return banc


# ═══════════════════════════════════════════════════════════════════════════
#  1. LECTURE : période, portée, pannes
# ═══════════════════════════════════════════════════════════════════════════

class TestChargeLecture:

    def test_la_premiere_lecture_part_sans_parametre(self, banc):
        banc.ouvrir()
        assert banc.appels == [API]
        assert not banc.erreurs, banc.erreurs

    def test_les_mois_s_ecrivent_en_toutes_lettres(self, banc):
        banc.ouvrir()
        assert banc.textes("#ch-periode option") == ["Novembre 2026", "Octobre 2026"]
        assert banc.page.input_value("#ch-periode") == "2026-11"

    def test_un_seul_mois_retire_le_selecteur_et_son_libelle(self, banc):
        banc.faux = releve(periodes=["2026-11"])
        banc.ouvrir()
        assert banc.cache("#ch-periode") and banc.cache(".grh-ch-per")

    def test_changer_de_mois_relance_la_lecture(self, banc):
        banc.faux = lambda c: releve(
            periode="2026-10" if "2026-10" in c else "2026-11")
        banc.ouvrir()
        with banc.page.expect_response("**/api/charge?*"):
            banc.page.select_option("#ch-periode", "2026-10")
        assert banc.appels[-1] == API + "?periode=2026-10"

    def test_un_mois_illisible_ne_casse_pas_la_page(self, banc):
        banc.faux = releve(periode="?", periodes=["?", "2026-10"])
        banc.ouvrir()
        assert banc.textes("#ch-periode option") == ["", "Octobre 2026"]
        assert not banc.erreurs, banc.erreurs

    def test_la_bascule_est_cachee_sans_analyse_generique(self, banc):
        banc.ouvrir()
        assert banc.cache("#ch-portee")

    def test_la_bascule_globale_demande_l_autre_vue_et_retire_le_mois(self, banc):
        banc.faux = releve(a_generiques=True)
        banc.ouvrir()
        assert not banc.cache("#ch-portee")
        with banc.page.expect_response("**/api/charge?*"):
            banc.clic('[data-portee="global"]')
        banc.page.wait_for_selector("#ch-periode.hidden", state="attached")
        assert banc.appels[-1] == API + "?portee=global"
        assert banc.textes("#ch-portee .is-on") == ["Global"]

    def test_on_peut_revenir_du_global_meme_sans_generique(self, banc):
        banc.faux = lambda c: releve(a_generiques="global" not in c)
        banc.ouvrir()
        banc.clic('[data-portee="global"]')
        banc.page.wait_for_selector("#ch-periode.hidden", state="attached")
        assert not banc.cache("#ch-portee")
        banc.clic('[data-portee="mois"]')
        banc.page.wait_for_selector("#ch-periode:not(.hidden)", state="attached")
        assert banc.appels[-1] == API + "?periode=2026-11"

    def test_recliquer_la_vue_active_ne_relance_rien(self, banc):
        banc.faux = releve(a_generiques=True)
        banc.ouvrir()
        banc.clic('[data-portee="mois"]')
        banc.clic("#ch-portee")
        assert banc.appels == [API]

    @pytest.mark.parametrize("panne", ["reseau", "refus"])
    def test_une_panne_nomme_la_CHARGE_pas_les_competences(self, banc, panne):
        if panne == "reseau":
            banc.coupe = True
        else:
            banc.faux, banc.statut = {"error": "Accès refusé"}, 403
        banc.ouvrir()
        assert banc.txt("#ch-corps") == "Impossible d’afficher la charge de travail."

    def test_la_panne_se_dit_aussi_en_anglais(self, banc_en):
        banc_en.coupe = True
        banc_en.ouvrir()
        banc_en.page.wait_for_function(
            "() => document.querySelector('#ch-corps').textContent.includes('Unable')")
        assert banc_en.txt("#ch-corps") == "Unable to load the workload."

    def test_une_reponse_LENTE_n_ecrase_pas_le_mois_choisi_apres(self, banc):
        """Deux changements de mois rapides : la première réponse arrive en
        dernier. L'écran doit garder le DERNIER choix."""
        mois = ["2026-11", "2026-10", "2026-09"]
        banc.faux = lambda c: releve(
            periodes=mois, periode=c.split("periode=")[1] if "periode=" in c else mois[0])
        banc.ouvrir()
        banc.retenues = []
        for m in ("2026-10", "2026-09"):
            banc.choisir_et_retenir(m)
        for rendre, m in ((banc.retenues[1], "2026-09"), (banc.retenues[0], "2026-10")):
            with banc.page.expect_response("**/api/charge?periode=" + m) as r:
                rendre()
            r.value.finished()
        banc.page.wait_for_timeout(100)
        assert banc.page.input_value("#ch-periode") == "2026-09"

    def test_une_PANNE_tardive_n_efface_pas_la_lecture_suivante(self, banc):
        banc.ouvrir()
        banc.retenues = []
        for m in ("2026-10", "2026-11"):
            banc.choisir_et_retenir(m)
        banc.retenues[1]()
        banc.page.wait_for_timeout(100)
        # À partir d'ici, toute réponse est illisible : la première échoue.
        banc.page.evaluate("() => { Response.prototype.json ="
                           " () => Promise.reject(new Error('illisible')); }")
        banc.retenues[0]()
        banc.page.wait_for_timeout(100)
        assert banc.page.locator(".ch-dm").count() == 1


# ═══════════════════════════════════════════════════════════════════════════
#  2. LES TUILES ET LE DAMIER
# ═══════════════════════════════════════════════════════════════════════════

class TestChargeDamier:

    def test_les_colonnes_vont_de_la_carto_la_plus_lourde_a_la_plus_legere(self, banc):
        banc.ouvrir()
        assert banc.titres() == ["Rôle", "Bureau", "Atelier", "Total"]

    def test_une_case_porte_ses_heures_ses_activites_et_sa_chaleur(self, banc):
        banc.ouvrir()
        cases = banc.page.locator(".ch-dm tbody tr").first.locator(".ch-t")
        assert " ".join(cases.nth(0).inner_text().split()) == "1 000 h 3 act."
        # 1000 h = un plein : palier 4 ; 200 h = 20 % : palier 0.
        assert "n4" in cases.nth(0).get_attribute("class").split()
        assert "n0" in cases.nth(1).get_attribute("class").split()

    def test_une_case_vide_dit_qui_y_travaille(self, banc):
        banc.ouvrir()
        vide = banc.page.locator(".ch-dm tbody tr").nth(1).locator(".ch-t.v0")
        assert " ".join(vide.inner_text().split()) == "pas mesuré BB"

    def test_une_case_vide_sans_personne_montre_un_tiret(self, banc):
        d = releve()
        d["roles"][1]["titulaires_carto"] = {}
        banc.faux = d
        banc.ouvrir()
        assert banc.textes(".ch-t.v0") == ["—"]

    @pytest.mark.parametrize("niveau,part", [
        (0, 0.24), (1, 0.25), (2, 0.5), (3, 0.75), (4, 1), (5, 1.5), (5, 9)])
    def test_les_bornes_de_la_chaleur_sont_incluses(self, banc, niveau, part):
        banc.ouvrir()
        assert banc.page.evaluate("p => RHCharge.niveau(p)", part) == niveau

    def test_une_part_inconnue_n_a_pas_de_chaleur(self, banc):
        banc.ouvrir()
        assert banc.page.evaluate("() => RHCharge.niveau(null)") is None

    @pytest.mark.parametrize("h,classe", [(1100, "hi"), (600, "mi"), (400, "lo")])
    def test_la_part_du_total_change_de_couleur(self, banc, h, classe):
        banc.faux = releve(roles=[_role(1, "R", [_mesure(71, "Atelier", h)])])
        banc.ouvrir()
        em = banc.page.locator(".ch-tot em")
        assert em.get_attribute("class") == classe
        assert em.inner_text() == f"{fmt_fr(h // 10)} % d’un plein"

    def test_la_barre_du_total_reste_dans_sa_piste(self, banc):
        banc.faux = releve(roles=[_role(1, "Gros", [_mesure(71, "A", 5000)]),
                                  _role(2, "Rien", [_mesure(71, "A", 0)])])
        banc.ouvrir()
        larg = banc.page.eval_on_selector_all(
            ".ch-piste i", "l => l.map(e => e.style.width)")
        assert larg == ["100%", "2%"]

    def test_au_dela_de_trois_titulaires_la_case_compte_le_reste(self, banc):
        d = releve()
        d["roles"][0]["titulaires_carto"] = {
            "71": [_titulaire(i, "Nom %s" % chr(64 + i)) for i in range(1, 6)]}
        banc.faux = d
        banc.ouvrir()
        cases = banc.page.locator(".ch-dm tbody tr").first.locator(".ch-t")
        assert cases.nth(1).locator(".ch-av").all_text_contents() == ["NA", "NB", "NC", "+2"]

    @pytest.mark.parametrize("pid,classe", [
        (1, "a-hi"), (2, "a-mi"), (3, "a-lo"), (4, "a-no"), (999, "a-no")])
    def test_l_anneau_dit_la_charge_totale_du_titulaire(self, banc, pid, classe):
        d = releve()
        d["roles"][0]["titulaires_carto"] = {"71": [_titulaire(pid, "Zed Zed")]}
        d["roles"][1]["titulaires_carto"] = {}
        banc.faux = d
        banc.ouvrir()
        assert classe in banc.page.locator(".ch-av").get_attribute("class").split()

    def test_l_infobulle_du_titulaire_porte_son_pourcentage(self, banc):
        banc.ouvrir()
        assert banc.page.locator(".ch-av").first.get_attribute("title").replace(
            "\u202f", " ") == "Alice Arnaud · 150 % du plafond"

    def test_un_titulaire_sans_nom_garde_une_pastille(self, banc):
        d = releve()
        d["roles"][0]["titulaires_carto"] = {"71": [_titulaire(4, "")]}
        d["roles"][1]["titulaires_carto"] = {}
        banc.faux = d
        banc.ouvrir()
        assert banc.textes(".ch-av") == ["?"]

    def test_la_colonne_non_situes_n_apparait_que_s_il_y_en_a(self, banc):
        d = releve()
        d["roles"][0]["sans_carto"] = [_titulaire(i, "Q %d" % i) for i in range(1, 7)]
        banc.faux = d
        banc.ouvrir()
        assert banc.titres()[-1] == "Non situés"
        assert banc.textes(".ch-tit") == ["Q1Q2Q3Q4+2", "—"]

    def test_la_vue_globale_nomme_sa_colonne_unique(self, banc):
        glob = _role(11, "Soudeur", [_mesure(None, "*", 300)],
                     titulaires_carto={"_": [_titulaire(1, "Alice Arnaud")]})
        banc.faux = releve(roles=[glob])
        banc.ouvrir()
        assert banc.titres() == ["Rôle", "Global", "Total"]
        assert banc.textes(".ch-t .ch-av") == ["AA"]

    def test_une_carto_sans_nom_montre_un_tiret(self, banc):
        banc.faux = releve(roles=[_role(1, "R", [_mesure(71, "", 10)])])
        banc.ouvrir()
        assert banc.titres()[1] == "—"

    def test_les_noms_sont_echappes(self, banc):
        mal = '<img src=x onerror="window.PIEGE=1">'
        banc.faux = releve(roles=[
            _role(1, mal, [_mesure(71, mal, 10)],
                  titulaires_carto={"71": [_titulaire(1, mal)]}),
            _role(2, mal, cartos_possibles=[{"id": 71, "nom": mal}])])
        banc.ouvrir()
        assert banc.page.locator("#ch-corps img").count() == 0
        assert banc.txt(".ch-dm td, .ch-dm tbody th") == mal

    def test_les_trois_tuiles(self, banc):
        banc.ouvrir()
        assert banc.textes(".ch-chif > *") == [
            "Mesuré ce mois1 300 h sur 2 rôles · 1,3 temps pleins",
            "Au-delà du plafond 1 personne Alice Arnaud",
            "Sans mesure 3 rôles 2 à mesurer · 1 sans activité"]

    def test_ZERO_role_sans_mesure_s_ecrit_zero(self, banc):
        """« 1 rôle » pour aucun : le singulier français couvre 0, et le
        libellé portait son « 1 » en dur."""
        banc.faux = releve(roles=RELEVE["roles"][:2])
        banc.ouvrir()
        assert banc.txt(".ch-k-no b") == "0 rôle"
        assert banc.page.locator(".ch-sans").count() == 0

    def test_une_FRACTION_de_temps_plein_ne_se_lit_pas_un_plein(self, banc):
        banc.faux = releve(roles=[_role(1, "R", [_mesure(71, "Atelier", 300)])])
        banc.ouvrir()
        assert banc.txt(".ch-chif > div i") == "sur 1 rôle · 0,3 temps plein"

    def test_sans_calendrier_la_tuile_ne_finit_pas_sur_un_point(self, banc):
        banc.faux = releve(plein_temps_min=0, calendrier=None)
        banc.ouvrir()
        assert banc.txt(".ch-chif > div i") == "sur 2 rôles"
        assert not banc.erreurs, banc.erreurs

    def test_personne_au_dela_du_plafond(self, banc):
        banc.faux = releve(personnes=RELEVE["personnes"][1:])
        banc.ouvrir()
        assert banc.txt('[data-aller="trop"] b') == "personne"
        assert banc.txt('[data-aller="trop"] i') == ""

    def test_la_tuile_du_plafond_mene_aux_personnes_puis_s_eteint(self, banc):
        banc.ouvrir()
        banc.clic('[data-aller="trop"]')
        assert banc.page.locator("#bloc-personnes.est-pointe").count() == 1
        banc.page.wait_for_selector("#bloc-personnes:not(.est-pointe)")

    def test_la_legende_dit_l_echelle_et_le_calendrier(self, banc):
        banc.ouvrir()
        assert banc.textes(".ch-l-t") == ["0 %", "25 %", "50 %", "75 %", "100 %", "≥ 150 %"]
        assert banc.txt(".ch-lgd-c") == "40 sem. × 5 j × 5 h — soit 1 000 h par an"

    def test_en_anglais_nombres_et_pluriels_suivent(self, banc_en):
        banc_en.faux = releve(roles=RELEVE["roles"][:1])
        banc_en.ouvrir()
        banc_en.page.wait_for_selector(".ch-dm")
        assert banc_en.textes(".ch-chif b") == ["1,200 h", "1 person", "0 roles"]
        assert banc_en.textes(".ch-l-t")[-1] == "≥ 150%"
        assert banc_en.textes("#ch-periode option")[0] == "November 2026"


def fmt_fr(n):
    return f"{n:,}".replace(",", " ")


# ═══════════════════════════════════════════════════════════════════════════
#  3. SANS MESURE
# ═══════════════════════════════════════════════════════════════════════════

class TestChargeSansMesure:

    def test_elle_nait_repliee(self, banc):
        banc.ouvrir()
        assert banc.page.get_attribute(".ch-sans-h", "aria-expanded") == "false"
        assert not banc.page.is_visible(".ch-sans-b")

    def test_le_pli_est_retenu_d_une_visite_a_l_autre(self, banc):
        banc.ouvrir()
        banc.clic(".ch-sans-h")
        assert banc.page.is_visible(".ch-sans-b")
        banc.ouvrir()
        assert banc.page.get_attribute(".ch-sans-h", "aria-expanded") == "true"
        banc.clic(".ch-sans-h")
        assert banc.page.evaluate("() => localStorage.getItem('rh.charge.sans')") == "0"

    def test_un_stockage_refuse_n_empeche_pas_de_deplier(self, banc):
        banc.page.add_init_script(
            "for (const f of ['getItem','setItem'])"
            " Storage.prototype[f] = () => { throw new Error('refusé'); };")
        banc.ouvrir()
        banc.clic(".ch-sans-h")
        assert banc.page.get_attribute(".ch-sans", "data-ouvert") == "1"

    def test_la_tuile_deplie_la_zone_sans_jamais_la_refermer(self, banc):
        banc.ouvrir()
        for _ in range(2):
            banc.clic('[data-aller="sans"]')
            assert banc.page.get_attribute(".ch-sans", "data-ouvert") == "1"
        banc.page.wait_for_selector(".ch-sans:not(.est-pointe)")

    def test_la_tuile_ne_fait_rien_quand_tout_est_mesure(self, banc):
        banc.faux = releve(roles=RELEVE["roles"][:2])
        banc.ouvrir()
        banc.clic('[data-aller="sans"]')
        assert not banc.erreurs, banc.erreurs

    def test_les_deux_familles_ont_leur_compte(self, banc):
        banc.ouvrir()
        assert banc.textes(".ch-sans-g > u") == ["2 rôles à mesurer", "1 rôle sans activité"]
        assert banc.page.locator('[data-g="faire"] > p').count() == 0
        assert banc.txt('[data-g="muet"] > p').startswith("Ces rôles ne tiennent")

    def test_une_porte_mene_a_l_analyse_du_role_sur_sa_carto(self, banc):
        banc.ouvrir()
        a = banc.page.locator("a.ch-sans-p").first
        assert a.get_attribute("href") == "/temps/?analyse=role&role=13&carto=71"
        assert a.get_attribute("title") == "Peser « Électricien » sur « Atelier »"

    def test_la_porte_dit_le_dernier_mois_et_les_autres_cartos(self, banc):
        banc.ouvrir()
        assert banc.textes("a.ch-sans-p em") == ["mesuré en sept. 2026", "jamais mesuré"]
        assert banc.textes("a.ch-sans-p u") == ["Atelier +1", "Bureau"]

    def test_un_role_sans_activite_n_est_pas_un_lien(self, banc):
        banc.ouvrir()
        assert banc.textes(".ch-sans-p.est-muet b") == ["Archiviste"]
        assert banc.page.locator("a.ch-sans-p.est-muet").count() == 0

    def _visibles(self, banc):
        return [n.inner_text() for n in banc.page.locator(".ch-sans-p b").all()
                if n.is_visible()]

    def test_la_recherche_ignore_accents_et_casse(self, banc):
        banc.ouvrir()
        banc.clic(".ch-sans-h")
        banc.page.fill("[data-sans-q]", "  ELECTRI ")
        assert self._visibles(banc) == ["Électricien"]
        assert not banc.page.is_visible('[data-g="muet"]')

    def test_une_recherche_vaine_le_dit_puis_s_efface(self, banc):
        banc.ouvrir()
        banc.clic(".ch-sans-h")
        banc.page.fill("[data-sans-q]", "zzz")
        assert self._visibles(banc) == []
        assert banc.page.is_visible(".ch-sans-rien")
        banc.page.fill("[data-sans-q]", "")
        assert self._visibles(banc) == ["Électricien", "Peintre", "Archiviste"]
        assert not banc.page.is_visible(".ch-sans-rien")

    def test_aucun_role_pese_invite_a_la_page_temps(self, banc):
        banc.faux = releve(roles=RELEVE["roles"][2:], periode=None, periodes=[])
        banc.ouvrir()
        assert banc.page.locator(".ch-dm, .ch-chif").count() == 0
        assert banc.txt(".ch-vide b") == "Aucun rôle n’a encore été pesé."
        assert banc.page.get_attribute(".ch-go", "href") == "/temps/"
        banc.clic(".ch-sans-h")
        assert banc.page.is_visible(".ch-sans-b")

    def test_aucun_role_du_tout(self, banc):
        banc.faux = releve(roles=[], personnes=[], periodes=[])
        banc.ouvrir()
        assert banc.page.locator(".ch-vide").count() == 1
        assert banc.page.locator(".ch-sans").count() == 0


# ═══════════════════════════════════════════════════════════════════════════
#  4. LA JAUGE D'UNE PERSONNE ET SA FENÊTRE
# ═══════════════════════════════════════════════════════════════════════════

class TestChargeJauge:

    @pytest.mark.parametrize("pid,texte", [
        (1, "1 200 h 150 % +1 sans mesure"),
        (2, "640 h 80 %"),
        (4, "aucun de ses rôles n’est mesuré"),
        (5, "aucun rôle"),
        (999, "")])
    def test_ce_que_dit_la_cellule(self, banc, pid, texte):
        banc.ouvrir()
        assert " ".join(banc.cellule(pid).text_content().split()) == texte

    @pytest.mark.parametrize("pid,classe", [(1, "hi"), (2, "mi"), (3, "lo")])
    def test_la_pastille_suit_la_part_du_plafond(self, banc, pid, classe):
        banc.ouvrir()
        assert classe in banc.cellule(pid).locator(".ch-pc").get_attribute("class").split()

    def test_les_segments_sont_a_l_echelle_du_plafond(self, banc):
        """L'échelle va à 2,5 × 800 h = 2 000 h : 640 h en prennent 32 %."""
        banc.ouvrir()
        c = banc.cellule(2)
        assert c.locator(".s").evaluate("e => e.style.width") == "32%"
        assert c.locator(".ch-plaf").evaluate("e => e.style.left") == "40%"

    def test_une_charge_enorme_ne_deborde_pas_de_la_jauge(self, banc):
        banc.faux = releve(personnes=[_personne(1, "A", 4000, [_tenu(11, "S", 4000)])])
        banc.ouvrir()
        assert banc.cellule(1).locator(".s").evaluate("e => e.style.width") == "100%"

    def test_la_fenetre_detaille_chaque_role(self, banc):
        banc.ouvrir()
        banc.detail(1)
        assert banc.page.is_visible("#grh-ch-win")
        assert banc.txt("#grh-ch-titre") == "Alice Arnaud"
        assert banc.txt("#grh-ch-sous") == "Charge de travail · Novembre 2026"
        assert banc.textes("#grh-ch-body .ch-pl") == [
            "Soudeur 1 200 h 150 %", "Électricien — pas mesuré là",
            "Total 1 200 h 150 %"]

    def test_un_role_non_situe_et_non_mesure_le_dit_autrement(self, banc):
        d = releve()
        d["personnes"][0]["roles"][1]["entite_id"] = None
        banc.faux = d
        banc.ouvrir()
        banc.detail(1)
        assert banc.textes("#grh-ch-body .ch-pl")[1] == "Électricien — non mesuré"
        assert banc.txt(".ch-ou-rien") == "ce rôle n’est mesuré sur aucune carto"

    def test_le_nom_d_un_segment_etroit_est_tu(self, banc):
        banc.faux = releve(personnes=[_personne(
            1, "A", 1000, [_tenu(11, "Large", 900), _tenu(12, "Etroit", 100)])])
        banc.ouvrir()
        banc.detail(1)
        assert banc.textes(".ch-jauge--xl .s") == ["Large", ""]

    def test_le_selecteur_montre_l_attache_meme_non_mesuree(self, banc):
        banc.ouvrir()
        banc.detail(1)
        assert banc.textes('[data-ou="1:11"] option') == [
            "— non situé", "Atelier · 200 h", "Bureau · 1 000 h"]
        assert banc.page.input_value('[data-ou="1:11"]') == "71"
        assert banc.textes('[data-ou="1:13"] option') == ["— non situé", "Lointaine"]
        assert banc.page.input_value('[data-ou="1:13"]') == "99"

    @pytest.mark.parametrize("geste", ["croix", "fond", "echap"])
    def test_les_trois_facons_de_fermer(self, banc, geste):
        banc.ouvrir()
        banc.detail(1)
        if geste == "echap":
            banc.page.keyboard.press("Escape")
        else:
            banc.clic("#grh-ch-x" if geste == "croix" else "#grh-ch-fond")
        assert banc.cache("#grh-ch-win")

    def test_deplacer_envoie_la_paire_recharge_et_rouvre(self, banc):
        banc.role_carto = (200, {"ok": True})
        banc.ouvrir()
        banc.detail(1)
        apres = releve()
        apres["personnes"][0]["roles"][0]["entite_id"] = 72
        banc.faux = apres
        with banc.page.expect_response("**/api/charge?*"):
            banc.page.select_option('[data-ou="1:11"]', "72")
        banc.page.wait_for_function(
            "() => { const s = document.querySelector('[data-ou=\"1:11\"]');"
            " return s && !s.disabled && s.value === '72'; }")
        assert ("POST", "/gestion_rh/role_carto",
                {"user_id": 1, "role_id": 11, "entity_id": 72}) in banc.requetes
        assert banc.appels[-1] == API + "?periode=2026-11"

    def test_detacher_envoie_null(self, banc):
        banc.role_carto = (200, {"ok": True})
        banc.ouvrir()
        banc.detail(1)
        with banc.page.expect_response("**/api/charge?*"):
            banc.page.select_option('[data-ou="1:11"]', "")
        assert banc.requetes[-1][2]["entity_id"] is None

    @pytest.mark.parametrize("panne", [(404, {"error": "Carto introuvable"}), "coupe"])
    def test_un_deplacement_REFUSE_remet_la_carto_en_place(self, banc, panne):
        """L'écran gardait la carto refusée : on la croyait enregistrée."""
        banc.role_carto = panne
        banc.ouvrir()
        banc.detail(1)
        banc.page.select_option('[data-ou="1:11"]', "72")
        banc.page.wait_for_selector(".ch-ou-err")
        s = banc.page.locator('[data-ou="1:11"]')
        assert s.input_value() == "71"
        assert s.is_enabled()
        assert banc.txt(".ch-ou-err") == "Déplacement non enregistré."
        assert banc.appels == [API]

    def test_deux_refus_ne_repetent_pas_le_message(self, banc):
        banc.role_carto = (404, {"error": "x"})
        banc.ouvrir()
        banc.detail(1)
        for _ in range(2):
            with banc.page.expect_response("**/role_carto"):
                banc.page.select_option('[data-ou="1:11"]', "72")
            banc.page.wait_for_function(
                "() => document.querySelector('[data-ou=\"1:11\"]').value === '71'")
        assert banc.page.locator(".ch-ou-err").count() == 1


# ═══════════════════════════════════════════════════════════════════════════
#  5. L'AVERTISSEMENT DU PLAFOND
# ═══════════════════════════════════════════════════════════════════════════

LISTE = """() => {
  const d = document.createElement('div'); d.id = 't215-liste';
  d.innerHTML = [11, 12].map(r => `<div class="grh-row">
     <input type="checkbox" id="c${r}" checked></div>`).join('');
  document.body.appendChild(d); window.SUITE = 0; }"""


class TestChargeAvertissement:

    def _avertir(self, banc, uid, rid, ent=None):
        return banc.page.evaluate(
            """([u, r, e]) => RHCharge.avertir(u, r,
                 document.getElementById('c' + r), () => { window.SUITE++; }, e)""",
            [uid, rid, ent])

    def _pret(self, banc):
        banc.ouvrir()
        banc.page.evaluate(LISTE)

    def _verdict(self, banc, *a):
        return banc.page.evaluate("a => RHCharge.verdict(...a)", list(a))

    def test_sous_le_plafond_il_se_tait(self, banc):
        self._pret(banc)
        assert self._avertir(banc, 3, 12) is False
        assert banc.page.locator(".ch-alerte").count() == 0

    def test_au_dela_il_dit_avant_apres_et_plafond(self, banc):
        self._pret(banc)
        assert self._avertir(banc, 3, 11) is True
        assert banc.txt(".ch-alerte b") == (
            "Ajouter « Soudeur » ferait passer Chloé Cyr à 160 % du plafond")
        assert "de 80 h à 1 280 h par an" in banc.txt(".ch-alerte p")
        assert banc.page.locator(".ch-al-deja").count() == 0

    def test_il_signale_qui_depassait_deja(self, banc):
        self._pret(banc)
        self._avertir(banc, 1, 12)
        assert banc.txt(".ch-al-deja") == "Elle dépasse déjà le plafond"

    def test_valider_enregistre_et_laisse_la_case_cochee(self, banc):
        self._pret(banc)
        self._avertir(banc, 3, 11)
        banc.clic(".ch-al-ok")
        assert banc.page.evaluate("() => window.SUITE") == 1
        assert banc.page.is_checked("#c11")
        assert banc.page.locator(".ch-alerte").count() == 0

    def test_annuler_decoche_sans_rien_enregistrer(self, banc):
        self._pret(banc)
        self._avertir(banc, 3, 11)
        banc.clic(".ch-al-no")
        assert banc.page.evaluate("() => window.SUITE") == 0
        assert not banc.page.is_checked("#c11")

    def test_un_SECOND_avertissement_decoche_le_premier(self, banc):
        """Le premier disparaissait en laissant sa case cochée : un rôle
        affiché comme tenu, que personne n'avait enregistré."""
        self._pret(banc)
        self._avertir(banc, 1, 11)
        self._avertir(banc, 1, 12)
        assert banc.page.locator(".ch-alerte").count() == 1
        assert not banc.page.is_checked("#c11")
        assert banc.page.is_checked("#c12")

    def test_le_verdict_ne_se_borne_PAS_a_la_carto_cochee(self, banc):
        """Le renversement du 28/11 : la personne portera le poids ENTIER."""
        self._pret(banc)
        for ent in (None, 71, 72, 12345):
            assert self._verdict(banc, 3, 11, ent)["apres"] == 1280 * H

    def test_le_poids_generique_passe_avant_le_mesure(self, banc):
        d = releve()
        d["roles"][0]["generique_min"] = 50 * H
        banc.faux = d
        self._pret(banc)
        assert self._verdict(banc, 3, 11, 71)["apres"] == 130 * H

    def test_en_vue_globale_un_role_seulement_mesure_previent_encore(self, banc):
        d = releve()
        d["roles"][0].update(annuel_min=None, mesures=[], mesure=False)
        banc.faux = d
        self._pret(banc)
        assert self._verdict(banc, 3, 11)["depasse"] is True

    @pytest.mark.parametrize("uid,rid", [(3, 15), (999, 11), (3, 999)])
    def test_ce_qu_on_ne_sait_pas_calculer_n_avertit_pas(self, banc, uid, rid):
        self._pret(banc)
        assert self._verdict(banc, uid, rid) is None

    def test_sans_plafond_aucun_verdict(self, banc):
        banc.faux = releve(plafond_min=0)
        self._pret(banc)
        assert self._verdict(banc, 3, 11) is None

    def test_le_calcul_du_navigateur_est_celui_du_serveur(self, banc):
        """Deux implémentations d'un même verdict : elles doivent s'accorder."""
        from Code.charge_travail import verdict_ajout
        d = releve()
        d["roles"][1]["generique_min"] = 900 * H
        banc.faux = d
        self._pret(banc)
        for uid in (1, 2, 3, 4):
            for rid in (11, 12, 13):
                for ent in (None, 71, 72):
                    js, py = self._verdict(banc, uid, rid, ent), verdict_ajout(d, uid, rid, ent)
                    assert (js is None) == (py is None), (uid, rid, ent)
                    if js:
                        assert js["apres"] == pytest.approx(py["apres_min"])


# ═══════════════════════════════════════════════════════════════════════════
#  6. LES VRAIES ROUTES, DE BOUT EN BOUT
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def reel(app, auth_client, ids, navigateur):
    """Un rôle Q pesé sur DEUX cartos (le mois 2098-12, hors de portée des
    autres tests), et une personne qui n'en tient aucun."""
    with _Decor(auth_client, ids) as d:
        d.role("Q")
        d.porte("Q")
        d.analyse("Q", "2098-12", n=1, duree=60, carto=d.ent)
        d.analyse("Q", "2098-12", n=8, duree=60, carto=d.ent2)
        d.personne("Una", ())
        d.role("Tenu")
        d.porte("Tenu")
        d.analyse("Tenu", "2098-12", n=1, duree=60, carto=d.ent)
        d.personne("Duo", ("Tenu",))
        b = PageCharge(navigateur, _client_flask(app, ids["user_id"], d.ent.id))
        b.decor = d
        yield b
        b.fermer()


class TestChargeRoutesReelles:

    def _lien(self, d, prenom, role):
        from Code.models.models import UserRole
        db.session.expire_all()
        return UserRole.query.filter_by(user_id=d.gens[prenom].id,
                                        role_id=d.roles[role].id).first()

    def test_le_damier_montre_les_deux_cartos(self, reel):
        d = reel.decor
        reel.ouvrir()
        assert {d.ent.name, d.ent2.name} <= set(reel.titres())
        assert "CH171-Q" in reel.textes(".ch-dm tbody th")
        assert not reel.erreurs, reel.erreurs

    def test_la_jauge_se_pose_dans_la_liste_des_personnes(self, reel):
        # 47 × 5 × 1 h = 235 h, sur un plafond de 1 316 h.
        reel.ouvrir()
        sel = f'.grh-person-ch[data-ch="{reel.decor.gens["Duo"].id}"] .ch-heures'
        reel.page.wait_for_selector(sel)
        assert reel.txt(sel) == "235 h 18 %"

    def test_situer_une_personne_s_ecrit_en_base(self, reel):
        d = reel.decor
        uid, rid = d.gens["Duo"].id, d.roles["Tenu"].id
        reel.ouvrir()
        reel.page.wait_for_selector(f'[data-ch-ouvre="{uid}"]')
        reel.clic(f'[data-ch-ouvre="{uid}"]')
        with reel.page.expect_response("**/api/charge?*"):
            reel.page.select_option(f'[data-ou="{uid}:{rid}"]', str(d.ent.id))
        assert self._lien(d, "Duo", "Tenu").entity_id == d.ent.id

    def _cocher(self, reel):
        d = reel.decor
        uid, rid = d.gens["Una"].id, d.roles["Q"].id
        reel.ouvrir()
        reel.page.wait_for_selector(f'[data-roles="{uid}"]')
        reel.clic(f'[data-roles="{uid}"]')
        reel.page.locator(f'.grh-pick[data-paire="{uid}:{rid}"]').check(force=True)

    def test_cocher_depuis_la_carto_LEGERE_avertit_quand_meme(self, reel):
        """Pesé 235 h ici et 1 880 h là-bas : la personne portera 2 115 h.
        L'ancienne règle ne regardait que la carto cochée, et se taisait."""
        self._cocher(reel)
        reel.page.wait_for_selector(".ch-alerte")
        assert "de 0 h à 2 115 h" in reel.txt(".ch-alerte p")
        assert self._lien(reel.decor, "Una", "Q") is None

    def test_annuler_n_ecrit_rien(self, reel):
        self._cocher(reel)
        reel.clic(".ch-al-no")
        assert self._lien(reel.decor, "Una", "Q") is None

    def test_ajouter_quand_meme_ecrit_le_lien_et_recharge(self, reel):
        self._cocher(reel)
        with reel.page.expect_response("**/api/charge?*"):
            reel.clic(".ch-al-ok")
        assert self._lien(reel.decor, "Una", "Q") is not None
