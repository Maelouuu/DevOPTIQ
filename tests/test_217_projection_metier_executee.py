# -*- coding: utf-8 -*-
"""La projection métiers (`projection_metier.js`), EXÉCUTÉE.

La page `/projection_metier/` n'était vérifiée que par ses routes. Ici elle
tourne dans Chromium, sur le banc de `test_190` :
  · `banc` — `/projection_metier/analyze/<id>` rend une analyse FORGÉE ;
  · `TestVraieRoute` — la vraie route, ROME remplacé par des fiches locales.

Ce que l'exécution a révélé, gardé ici :
  · choisir B pendant l'analyse de A mélangeait les métiers des DEUX ;
  · revenir à « Sélectionner » laissait l'analyse en vol remplir la page ;
  · un libellé ROME contenant « < » était interprété comme du HTML ;
  · ROME injoignable s'affichait « Aucun métier trouvé » ;
  · une erreur d'« Afficher plus » restait affichée après un succès ;
  · l'invitation à choisir quelqu'un restait sous les résultats ;
  · les compteurs disaient « 0/0 » au repos et « 3 » ensuite ;
  · une pagination illisible (`full_limit=abc`) rendait une erreur 500.
"""
import json
import re
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, Banc, _client_flask, navigateur)

MARQUE = "T217"
AUCUN = "Aucun métier trouvé avec les données actuelles."
ERREUR = "Une erreur est survenue lors de l'analyse (connexion ou serveur)."
ERREUR_PLUS = "Impossible de charger plus d'éléments."


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

def metier(code, label, score=50.0, owned=("Lire un plan",), missing=("Souder",), **maj):
    return {"code": code, "label": label, "score": score,
            "owned": list(owned), "missing": list(missing),
            "owned_count": len(owned), "missing_count": len(missing),
            "total": len(owned) + len(missing), **maj}


class PageMetiers(Banc):

    def __init__(self, nav, client):
        super().__init__(nav, client)
        self.full, self.partial, self.info = [], [], {}
        self.par_personne = {}      # id → (full, partial)
        self.panne = None           # statut HTTP | "coupe"
        self.retenues = None        # liste → les analyses attendent dedans
        self.analyses = []          # (id, paramètres)
        self.reelle = False

    def _servir(self, route):
        url = route.request.url
        m = re.match(re.escape(ORIGINE) + r"/projection_metier/analyze/(\d+)", url)
        if not m or self.reelle:
            return super()._servir(route)
        q = {k: int(v[0]) for k, v in parse_qs(urlsplit(url).query).items()}
        uid = int(m.group(1))
        self.analyses.append((uid, q))
        panne = self.panne

        def rendre():
            if panne == "coupe":
                return route.abort()
            if panne:
                return route.fulfill(status=panne, body="{}")
            full, partial = self.par_personne.get(uid, (self.full, self.partial))
            corps = {"info": self.info, "page": {}}
            for nom, tout in (("full", full), ("partial", partial)):
                o, lim = q[nom + "_offset"], q[nom + "_limit"]
                corps[nom] = tout[o:o + lim] if lim else []
                corps["page"][nom] = {"offset": o, "limit": lim, "total": len(tout),
                                      "has_more": o + lim < len(tout)}
            return route.fulfill(status=200, content_type="application/json",
                                 body=json.dumps(corps))
        if self.retenues is not None:
            self.retenues.append(rendre)
            return None
        return rendre()

    def ouvrir(self):
        self.page.goto(ORIGINE + "/projection_metier/")
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        return self.page

    def choisir(self, uid, attendre=True):
        self.page.select_option("#user-select", str(uid))
        if attendre:
            self.fini()

    def fini(self):
        self.page.wait_for_function(
            "() => !document.querySelector('#spinner').classList.contains('show')")

    def attendre_retenues(self, n):
        for _ in range(100):
            if len(self.retenues) >= n:
                return
            self.page.wait_for_timeout(20)
        raise AssertionError("analyses retenues : %d" % len(self.retenues))

    def titres(self, liste):
        return self.page.locator(f"#{liste}-list .job-title").all_text_contents()

    def visibles(self):
        return [t.inner_text() for t in self.page.locator(".job-title").all()
                if t.is_visible()]

    def alerte(self):
        return self.page.text_content("#alert") if self.page.is_visible("#alert") else ""

    def carte(self, i=0):
        return self.page.locator(".job-card").nth(i)

    def detail(self):
        return " ".join(self.page.inner_text("#job-detail-panel").split())


@pytest.fixture
def gens(app, ids):
    """Deux personnes jetables, sans rôle, dans l'entité active."""
    from Code.models.models import User
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        us = [User(entity_id=ids["entity_id"], first_name=p, last_name=MARQUE,
                   email=f"{p}-{tag}@t217.local".lower(), password="x", status="user")
              for p in ("Alice", "Bruno")]
        db.session.add_all(us)
        db.session.commit()
        d = {"alice": us[0].id, "bruno": us[1].id}
    yield d
    with app.app_context():
        db.session.rollback()
        for uid in d.values():
            db.session.delete(db.session.get(User, uid))
        db.session.commit()


@pytest.fixture
def banc(app, ids, navigateur, gens):  # noqa: F811
    b = PageMetiers(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    yield b
    b.fermer()


# ═══════════════════════════════════════════════════════════════════════════
#  1 · AU REPOS
# ═══════════════════════════════════════════════════════════════════════════

class TestAuRepos:

    def test_la_page_se_charge_sans_erreur_javascript(self, banc):
        banc.ouvrir()
        assert banc.erreurs == []

    def test_le_selecteur_porte_les_personnes_de_l_entite(self, banc, gens):
        p = banc.ouvrir()
        opt = p.locator(f"#user-select option[value='{gens['alice']}']")
        assert opt.text_content() == f"Alice {MARQUE}"

    def test_aucune_analyse_ne_part_sans_choix(self, banc):
        banc.ouvrir()
        banc.page.wait_for_timeout(50)
        assert banc.analyses == []

    def test_l_invitation_a_choisir_est_visible(self, banc):
        assert banc.ouvrir().is_visible(".pm-loader-label")


# ═══════════════════════════════════════════════════════════════════════════
#  2 · ANALYSE ET RENDU
# ═══════════════════════════════════════════════════════════════════════════

class TestAnalyse:

    def test_le_choix_demande_les_trente_premiers_de_chaque_liste(self, banc, gens):
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.analyses == [(gens["alice"], {
            "full_limit": 30, "full_offset": 0,
            "partial_limit": 30, "partial_offset": 0})]

    def test_chaque_metier_va_dans_sa_liste(self, banc, gens):
        banc.full = [metier("A1", "Soudeur", 100, missing=())]
        banc.partial = [metier("B1", "Chaudronnier")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert (banc.titres("full"), banc.titres("partial")) == (
            ["Soudeur (A1)"], ["Chaudronnier (B1)"])

    def test_seuls_les_envisageables_portent_la_marque_partielle(self, banc, gens):
        banc.full = [metier("A1", "Soudeur", 100)]
        banc.partial = [metier("B1", "Chaudronnier")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.page.locator(".job-card.is-partial .job-title"
                                 ).all_text_contents() == ["Chaudronnier (B1)"]

    def test_les_compteurs_disent_le_total_pas_la_page(self, banc, gens):
        banc.partial = [metier(f"B{i}", f"Métier {i}") for i in range(42)]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.page.text_content("#partial-count") == "42"
        assert banc.page.text_content("#full-count") == "0"

    @pytest.mark.parametrize("score,classe", [
        (100, "badge-green"), (99.9, "badge-lime"), (60, "badge-lime"),
        (59.9, "badge-amber"), (30, "badge-amber"), (29.9, "badge-orange"),
        (0.1, "badge-orange"), (0, "badge-gray")])
    def test_la_couleur_du_score_suit_la_legende(self, banc, gens, score, classe):
        banc.partial = [metier("B1", "X", score)]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        badge = banc.carte().locator(".job-row .badge")
        assert badge.get_attribute("class") == "badge " + classe
        assert badge.text_content() == f"{score}%"

    def test_les_mesures_de_la_carte(self, banc, gens):
        banc.partial = [metier("B1", "X", owned=("a", "b"), missing=("c",))]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.carte().locator(".metrics b").all_text_contents() == ["2", "1", "3"]

    def test_sans_comptes_du_serveur_la_carte_compte_elle_meme(self, banc, gens):
        m = metier("B1", "X", owned=("a", "b"), missing=("c",))
        for k in ("owned_count", "missing_count", "total"):
            del m[k]
        banc.partial = [m]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.carte().locator(".metrics b").all_text_contents() == ["2", "1", "3"]

    def test_un_metier_sans_nom_ni_code_reste_lisible(self, banc, gens):
        banc.partial = [metier("", "")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.titres("partial") == ["Métier"]

    @pytest.mark.parametrize("cote", ["owned", "missing"])
    def test_au_dela_de_dix_competences_la_carte_resume(self, banc, gens, cote):
        banc.partial = [metier("B1", "X", **{cote: [f"c{i}" for i in range(13)]})]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        liste = banc.carte().locator(f".{cote}-list")
        assert liste.locator("li").count() == 10
        assert liste.locator("em").text_content() == "… et 3 autres"

    def test_dix_competences_tiennent_sans_resume(self, banc, gens):
        banc.partial = [metier("B1", "X", owned=[f"c{i}" for i in range(10)])]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.carte().locator(".owned-list em").count() == 0

    def test_une_liste_vide_n_ouvre_pas_de_volet(self, banc, gens):
        banc.partial = [metier("B1", "X", 0, owned=(), missing=())]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.carte().locator("details").count() == 0

    def test_l_invitation_disparait_une_fois_la_personne_choisie(self, banc, gens):
        banc.partial = [metier("B1", "X")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert not banc.page.is_visible(".pm-loader-label")

    def test_le_sablier_tourne_pendant_l_analyse(self, banc, gens):
        banc.retenues = []
        banc.ouvrir()
        banc.choisir(gens["alice"], attendre=False)
        banc.attendre_retenues(1)
        assert banc.page.is_visible("#spinner")
        banc.retenues[0]()
        banc.fini()
        assert not banc.page.is_visible("#spinner")


class TestMessages:

    def test_aucun_metier_le_dit(self, banc, gens):
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.alerte() == AUCUN

    def test_le_motif_du_serveur_prime(self, banc, gens):
        banc.info = {"message": "Service ROME injoignable."}
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.alerte() == "Service ROME injoignable."

    @pytest.mark.parametrize("panne", [500, 404, "coupe"])
    def test_un_echec_s_annonce_et_libere_la_page(self, banc, gens, panne):
        banc.panne = panne
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert banc.alerte() == ERREUR
        assert not banc.page.is_visible("#spinner")

    def test_apres_un_echec_un_choix_reussi_efface_l_erreur(self, banc, gens):
        banc.panne = 500
        banc.partial = [metier("B1", "X")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.panne = None
        banc.choisir(gens["bruno"])
        assert banc.alerte() == ""
        assert banc.titres("partial") == ["X (B1)"]


# ═══════════════════════════════════════════════════════════════════════════
#  3 · CHANGER DE PERSONNE
# ═══════════════════════════════════════════════════════════════════════════

class TestChangerDePersonne:

    def _deux(self, banc, gens):
        banc.par_personne = {
            gens["alice"]: ([], [metier("A1", "Métier d'Alice")]),
            gens["bruno"]: ([], [metier("B1", "Métier de Bruno")])}
        banc.ouvrir()

    def test_la_seconde_remplace_la_premiere(self, banc, gens):
        self._deux(banc, gens)
        banc.choisir(gens["alice"])
        banc.choisir(gens["bruno"])
        assert banc.titres("partial") == ["Métier de Bruno (B1)"]

    @pytest.mark.parametrize("ordre", [(0, 1), (1, 0)])
    def test_deux_analyses_croisees_ne_se_MELANGENT_pas(self, banc, gens, ordre):
        self._deux(banc, gens)
        banc.retenues = []
        banc.choisir(gens["alice"], attendre=False)
        banc.attendre_retenues(1)
        banc.choisir(gens["bruno"], attendre=False)
        banc.attendre_retenues(2)
        for i in ordre:
            banc.retenues[i]()
            banc.page.wait_for_timeout(80)
        banc.fini()
        assert banc.titres("partial") == ["Métier de Bruno (B1)"]
        assert banc.page.text_content("#partial-count") == "1"

    def test_l_echec_d_une_analyse_abandonnee_ne_s_affiche_pas(self, banc, gens):
        self._deux(banc, gens)
        banc.retenues, banc.panne = [], 500
        banc.choisir(gens["alice"], attendre=False)
        banc.attendre_retenues(1)
        banc.panne = None
        banc.choisir(gens["bruno"], attendre=False)
        banc.attendre_retenues(2)
        banc.retenues[1]()
        banc.fini()
        banc.retenues[0]()
        banc.page.wait_for_timeout(80)
        assert banc.alerte() == ""

    def test_le_sablier_attend_la_DERNIERE_analyse(self, banc, gens):
        self._deux(banc, gens)
        banc.retenues = []
        banc.choisir(gens["alice"], attendre=False)
        banc.attendre_retenues(1)
        banc.choisir(gens["bruno"], attendre=False)
        banc.attendre_retenues(2)
        banc.retenues[0]()
        banc.page.wait_for_timeout(80)
        assert banc.page.is_visible("#spinner")

    def test_revenir_a_selectionner_vide_tout(self, banc, gens):
        self._deux(banc, gens)
        banc.choisir(gens["alice"])
        banc.carte().click()
        banc.choisir(0)
        assert banc.page.locator(".job-card").count() == 0
        assert banc.page.text_content("#partial-count") == "0"
        assert banc.page.locator(".pm-detail-empty").count() == 1
        assert banc.page.is_visible(".pm-loader-label")

    def test_revenir_a_selectionner_ABANDONNE_l_analyse_en_vol(self, banc, gens):
        self._deux(banc, gens)
        banc.retenues = []
        banc.choisir(gens["alice"], attendre=False)
        banc.attendre_retenues(1)
        banc.choisir(0)
        banc.retenues[0]()
        banc.page.wait_for_timeout(80)
        assert banc.page.locator(".job-card").count() == 0
        assert not banc.page.is_visible("#spinner")


# ═══════════════════════════════════════════════════════════════════════════
#  4 · AFFICHER PLUS
# ═══════════════════════════════════════════════════════════════════════════

class TestAfficherPlus:

    @staticmethod
    def _n(n, prefixe="M"):
        return [metier(f"{prefixe}{i}", f"Métier {i}") for i in range(n)]

    def _plus(self, banc, genre):
        avant = banc.page.locator(f"#{genre}-list .job-card").count()
        banc.page.click(f"#{genre}-more")
        banc.page.wait_for_function(
            "([g, n]) => document.querySelectorAll(`#${g}-list .job-card`).length > n",
            arg=[genre, avant])
        banc.page.wait_for_function(
            "g => !document.getElementById(g + '-more').disabled", arg=genre)

    def test_trente_metiers_n_ouvrent_pas_le_bouton(self, banc, gens):
        banc.partial = self._n(30)
        banc.ouvrir()
        banc.choisir(gens["alice"])
        assert not banc.page.is_visible("#partial-more")

    @pytest.mark.parametrize("genre,autre", [("full", "partial"), ("partial", "full")])
    def test_la_suite_arrive_dans_la_bonne_liste_jusqu_au_bout(self, banc, gens, genre, autre):
        setattr(banc, genre, self._n(55))
        banc.ouvrir()
        banc.choisir(gens["alice"])
        self._plus(banc, genre)
        assert banc.page.is_visible(f"#{genre}-more")
        self._plus(banc, genre)
        assert banc.titres(genre) == [f"Métier {i} (M{i})" for i in range(55)]
        assert not banc.page.is_visible(f"#{genre}-more")
        assert banc.titres(autre) == []

    def test_la_suite_ne_redemande_pas_l_autre_liste(self, banc, gens):
        banc.partial = self._n(31)
        banc.ouvrir()
        banc.choisir(gens["alice"])
        self._plus(banc, "partial")
        assert banc.analyses[-1][1] == {"full_limit": 0, "full_offset": 0,
                                        "partial_limit": 20, "partial_offset": 30}

    def test_le_bouton_est_bloque_pendant_la_demande(self, banc, gens):
        banc.partial = self._n(31)
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.retenues = []
        banc.page.click("#partial-more")
        banc.attendre_retenues(1)
        assert banc.page.is_disabled("#partial-more")

    def test_un_echec_garde_la_liste_et_permet_de_reessayer(self, banc, gens):
        banc.partial = self._n(31)
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.panne = 500
        banc.page.click("#partial-more")
        banc.page.wait_for_selector("#alert:visible")
        assert banc.alerte() == ERREUR_PLUS
        assert len(banc.titres("partial")) == 30
        assert banc.page.is_enabled("#partial-more")

    def test_un_nouvel_essai_reussi_EFFACE_l_erreur(self, banc, gens):
        banc.partial = self._n(31)
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.panne = 500
        banc.page.click("#partial-more")
        banc.page.wait_for_selector("#alert:visible")
        banc.panne = None
        self._plus(banc, "partial")
        assert banc.alerte() == ""

    def test_la_suite_d_une_personne_quittee_ne_s_ajoute_pas(self, banc, gens):
        banc.par_personne = {gens["alice"]: ([], self._n(31, "A")),
                             gens["bruno"]: ([], self._n(35, "B"))}
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.retenues = []
        banc.page.click("#partial-more")
        banc.attendre_retenues(1)
        suite_alice, banc.retenues = banc.retenues[0], None
        banc.choisir(gens["bruno"])
        suite_alice()
        banc.page.wait_for_timeout(80)
        assert len(banc.titres("partial")) == 30
        assert banc.page.is_enabled("#partial-more")


# ═══════════════════════════════════════════════════════════════════════════
#  5 · FILTRE
# ═══════════════════════════════════════════════════════════════════════════

class TestFiltre:

    @pytest.fixture
    def page(self, banc, gens):
        banc.full = [metier("H2913", "Soudeur", 100)]
        banc.partial = [metier("M1805", "Développeur"), metier("H2902", "Chaudronnier")]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        return banc.page

    @pytest.mark.parametrize("saisie,attendu", [
        ("SOUD", ["Soudeur (H2913)"]),
        ("  chaud ", ["Chaudronnier (H2902)"]),
        ("h29", ["Soudeur (H2913)", "Chaudronnier (H2902)"]),
        ("zzz", []),
    ])
    def test_le_filtre_porte_sur_le_nom_et_le_code(self, banc, page, saisie, attendu):
        page.fill("#job-filter", saisie)
        assert banc.visibles() == attendu

    def test_vider_le_filtre_rend_tout(self, banc, page):
        page.fill("#job-filter", "soud")
        page.fill("#job-filter", "")
        assert len(banc.visibles()) == 3

    def test_le_filtre_survit_au_changement_de_personne(self, banc, page, gens):
        page.fill("#job-filter", "soud")
        banc.choisir(gens["bruno"])
        assert banc.visibles() == ["Soudeur (H2913)"]

    def test_le_filtre_s_applique_a_la_suite_chargee(self, banc, gens):
        banc.partial = [metier(f"M{i}", "Soudeur" if i == 30 else "Autre")
                        for i in range(32)]
        banc.ouvrir()
        banc.choisir(gens["alice"])
        banc.page.fill("#job-filter", "soud")
        banc.page.click("#partial-more")
        banc.page.wait_for_function(
            "() => document.querySelectorAll('.job-card').length === 32")
        assert banc.visibles() == ["Soudeur (M30)"]


# ═══════════════════════════════════════════════════════════════════════════
#  6 · DÉTAIL
# ═══════════════════════════════════════════════════════════════════════════

class TestDetail:

    def _ouvrir(self, banc, gens, *metiers, genre="partial"):
        setattr(banc, genre, list(metiers))
        banc.ouvrir()
        banc.choisir(gens["alice"])

    def test_le_clic_ouvre_le_detail_du_metier(self, banc, gens):
        self._ouvrir(banc, gens, metier("B1", "Chaudronnier", 66.7,
                                        owned=("a", "b"), missing=("c",)))
        banc.carte().locator(".job-title").click()
        p = banc.page
        assert p.text_content(".pm-detail-title") == "Chaudronnier"
        assert p.text_content(".pm-detail-code") == "Code ROME : B1"
        assert p.text_content(".pm-score-value") == "66.7%"
        assert p.locator(".pm-detail-metrics b").all_text_contents() == ["2", "1", "3"]
        assert p.locator(".pm-detail-list li").all_text_contents() == ["a", "b", "c"]

    @pytest.mark.parametrize("genre,libelle", [
        ("full", "Métiers maîtrisables"), ("partial", "Métiers envisageables")])
    def test_le_detail_nomme_la_categorie(self, banc, gens, genre, libelle):
        self._ouvrir(banc, gens, metier("B1", "X"), genre=genre)
        banc.carte().locator(".job-title").click()
        assert banc.page.text_content(".pm-score-label").strip() == libelle

    def test_le_detail_liste_TOUT_au_dela_de_dix(self, banc, gens):
        self._ouvrir(banc, gens, metier("B1", "X", missing=[f"c{i}" for i in range(13)]))
        banc.carte().locator(".job-title").click()
        assert banc.page.locator(".pm-detail-list").nth(1).locator("li").count() == 13

    def test_listes_vides_dites_en_toutes_lettres(self, banc, gens):
        self._ouvrir(banc, gens, metier("B1", "X", 0, owned=(), missing=()))
        banc.carte().locator(".job-title").click()
        assert "Aucune compétence ROME" in banc.detail()
        assert "Aucune compétence manquante" in banc.detail()

    def test_une_seule_carte_choisie_a_la_fois(self, banc, gens):
        self._ouvrir(banc, gens, metier("B1", "X"), metier("B2", "Y"))
        banc.carte(0).locator(".job-title").click()
        banc.carte(1).locator(".job-title").click()
        assert banc.page.locator(".job-card.selected .job-title"
                                 ).all_text_contents() == ["Y (B2)"]

    def test_deplier_un_volet_ne_change_pas_le_detail(self, banc, gens):
        self._ouvrir(banc, gens, metier("B1", "X"))
        banc.carte().locator("summary").first.click()
        assert banc.page.locator(".job-card.selected").count() == 0
        assert banc.page.locator(".pm-detail-empty").count() == 1

    def test_un_libelle_ROME_n_est_jamais_du_HTML(self, banc, gens):
        piege = '<img src=x onerror="window.__xss=1">'
        self._ouvrir(banc, gens, metier(piege, "Réglage <5 mm " + piege,
                                        owned=(piege,), missing=(piege,)))
        banc.carte().locator(".job-title").click()
        banc.page.wait_for_timeout(50)
        assert banc.page.locator("#job-detail-panel img").count() == 0
        assert banc.page.evaluate("() => window.__xss") is None
        assert banc.page.text_content(".pm-detail-title") == "Réglage <5 mm " + piege


# ═══════════════════════════════════════════════════════════════════════════
#  7 · LA VRAIE ROUTE
# ═══════════════════════════════════════════════════════════════════════════

FICHES = {
    "H1": {"code": "H1", "metier": {"libelle": "Soudeur"}, "groupesCompetencesMobilisees": [
        {"competences": [{"libelle": "Assembler des tuyaux"}]}]},
    "H2": {"code": "H2", "metier": {"libelle": "Tuyauteur"}, "groupesCompetencesMobilisees": [
        {"competences": [{"libelle": "Assembler des tuyaux"},
                         {"libelle": "Piloter une grue"}]}]},
}


class TestVraieRoute:

    @pytest.fixture
    def alice_competente(self, app, ids, gens):
        from Code.models.models import Role, UserRole
        with app.app_context():
            r = Role(name="Assembler des tuyaux", entity_id=ids["entity_id"])
            db.session.add(r)
            db.session.flush()
            db.session.add(UserRole(user_id=gens["alice"], role_id=r.id))
            db.session.commit()
            rid = r.id
        yield gens["alice"]
        with app.app_context():
            UserRole.query.filter_by(role_id=rid).delete()
            Role.query.filter_by(id=rid).delete()
            db.session.commit()

    @pytest.fixture
    def rome(self, monkeypatch):
        from Code.routes import projection_metier as pm
        monkeypatch.setattr(pm, "rome_search_jobs", lambda q: list(FICHES.values()))
        monkeypatch.setattr(pm, "rome_get_job_details", FICHES.get)
        monkeypatch.setattr(pm, "_get_auth_headers", lambda: {"Authorization": "x"})
        return pm

    def test_du_role_au_metier_affiche(self, banc, alice_competente, rome):
        banc.reelle = True
        banc.ouvrir()
        banc.choisir(alice_competente)
        assert banc.titres("full") == ["Soudeur (H1)"]
        assert banc.titres("partial") == ["Tuyauteur (H2)"]
        assert banc.page.locator("#partial-list .badge").first.text_content() == "50%"

    def test_rome_injoignable_n_est_pas_un_resultat_vide(self, banc, alice_competente,
                                                         rome, monkeypatch):
        monkeypatch.setattr(rome, "rome_search_jobs", lambda q: [])
        monkeypatch.setattr(rome, "_get_auth_headers", lambda: None)
        banc.reelle = True
        banc.ouvrir()
        banc.choisir(alice_competente)
        assert banc.alerte().startswith("Le service ROME (France Travail) est injoignable")

    def test_rome_joignable_sans_metier_reste_un_resultat_vide(self, banc, alice_competente,
                                                               rome, monkeypatch):
        monkeypatch.setattr(rome, "rome_search_jobs", lambda q: [])
        banc.reelle = True
        banc.ouvrir()
        banc.choisir(alice_competente)
        assert banc.alerte() == AUCUN

    def test_une_personne_sans_role_apprend_pourquoi(self, banc, gens):
        banc.reelle = True
        banc.ouvrir()
        banc.choisir(gens["bruno"])
        assert banc.alerte().startswith("Aucune compétence trouvée pour cette personne")

    @pytest.mark.parametrize("valeur", ["abc", "-5", ""])
    def test_une_pagination_illisible_vaut_son_defaut(self, banc, alice_competente,
                                                      rome, valeur):
        r = banc.client.get(f"/projection_metier/analyze/{alice_competente}"
                            f"?full_limit={valeur}&partial_offset={valeur}")
        assert r.status_code == 200
        page = r.get_json()["page"]
        assert (page["full"]["limit"], page["partial"]["offset"]) == (30, 0)
