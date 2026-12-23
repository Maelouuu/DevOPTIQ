# -*- coding: utf-8 -*-
"""Les personnes, les rôles et l'accès aux cartos (`gestion_rh.js`), EXÉCUTÉS.

Le bandeau, les tuiles et les blocs ① et ② de `/gestion_rh/` — filtres,
calendrier, développeur par rôle, titulaires, cartos ouvertes par un rôle —
n'étaient vérifiés que par lecture de source et par leurs routes.

Deux modes, sur le banc de `test_190` :
  · `banc` — `/gestion_rh/api/tableau` rend un tableau FORGÉ ;
  · `reel` — un décor jetable traverse les vraies routes, effet lu EN BASE.

Ce que l'exécution a révélé, gardé ici :
  · chercher une carto puis en cocher une FERMAIT toutes celles que la
    recherche masquait ;
  · désigner un développeur sur un rôle, depuis la fiche, le retirait des
    autres rôles de la personne ;
  · un refus du serveur laissait la case dans l'état refusé ;
  · supprimer le rôle filtré vidait la liste sous un filtre « tous » ;
  · un développeur qui n'est plus candidat s'affichait « Aucun » ;
  · l'avatar d'une personne sans nom de famille disait « UNDEFINED » ;
  · une entité lente à répondre écrasait celle choisie après elle ;
  · une panne de LECTURE annonçait un échec d'enregistrement, et effaçait
    la page après une action réussie ;
  · Échap fermait le menu ET la fenêtre qui le porte.
"""
import copy
import json

import pytest

from Code.extensions import db
from tests.test_171_charge_travail import _Decor
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, Banc, _client_flask, navigateur)

pytestmark = pytest.mark.gestion_rh

TABLEAU = "/gestion_rh/api/tableau"
LECTURE_KO = "Erreur de chargement."
ECRITURE_KO = "Erreur : le paramètre n'a pas pu être enregistré"


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

class PageRH(Banc):

    def __init__(self, nav, client):
        super().__init__(nav, client)
        self.faux = None        # tableau forgé : dict, ou chemin → dict
        self.force = {}         # (méthode, chemin) → (statut, corps) | "coupe"
        self.lectures = []
        self.retenues = None    # liste → les tableaux attendent dedans

    def _servir(self, route):
        req = route.request
        chemin = req.url[len(ORIGINE):] if req.url.startswith(ORIGINE) else ""
        tableau = chemin.startswith(TABLEAU)
        if tableau:
            self.lectures.append(chemin)
        cle = (req.method, chemin)
        if cle in self.force:
            if req.method == "POST":
                self.requetes.append((req.method, chemin,
                                      json.loads(req.post_data or "null")))
            rep = self.force[cle]
            if rep == "coupe":
                return route.abort()
            return self._json(route, *rep)
        if tableau and self.faux is not None:
            d = self.faux(chemin) if callable(self.faux) else self.faux
            if self.retenues is not None:
                self.retenues.append(lambda: self._json(route, 200, d))
                return None
            return self._json(route, 200, d)
        return super()._servir(route)

    @staticmethod
    def _json(route, statut, corps):
        route.fulfill(status=statut, content_type="application/json",
                      body=json.dumps(corps))

    def ouvrir(self, ancre=""):
        self.page.goto(ORIGINE + "/gestion_rh/" + ancre)
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.page.wait_for_selector(
            "#liste-personnes .grh-people, #liste-personnes .grh-empty")
        return self.page

    def txt(self, sel):
        return " ".join((self.page.locator(sel).first.text_content() or "").split())

    def textes(self, sel):
        return [" ".join(t.split()) for t in
                self.page.locator(sel).all_text_contents()]

    def clic(self, sel):
        self.page.locator(sel).first.dispatch_event("click")

    def cocher(self, sel, valeur=True):
        self.page.locator(sel).evaluate(
            "(e, v) => { e.checked = v;"
            " e.dispatchEvent(new Event('change', {bubbles: true})); }", valeur)

    def cochee(self, sel):
        return self.page.locator(sel).is_checked()

    def attendre_toast(self, texte):
        self.page.wait_for_function(
            "t => [...document.querySelectorAll('.grh-toast')]"
            ".some(e => e.textContent === t)", arg=texte)

    def noms(self):
        return self.textes(".grh-person-id b")

    def posts(self, chemin):
        return [r[2] for r in self.requetes if r[:2] == ("POST", chemin)]

    def relu(self, geste):
        """Fait le geste, puis attend que la page ait RELU le tableau."""
        with self.page.expect_response("**" + TABLEAU + "*"):
            geste()
        self.page.wait_for_timeout(50)


def _p(i, prenom, nom="Test", roles=(), dev=None, est_dev=False, palier="user"):
    return {"id": i, "prenom": prenom, "nom": nom, "email": "%d@ex.com" % i,
            "statut": palier, "palier": palier, "dev_id": dev, "est_dev": est_dev,
            "roles": [{"id": r, "name": n, "dev_id": d} for r, n, d in roles]}


def _r(i, nom, titulaires=(), **maj):
    return {"id": i, "name": nom, "poids": None, "permanent": False,
            "ouvre_carto": False, "titulaires": list(titulaires), **maj}


BASE = {
    "entites": [{"id": 71, "name": "Atelier", "is_shared": True},
                {"id": 72, "name": "Bureau", "is_shared": False}],
    "entite": {"id": 71, "name": "Atelier", "is_shared": True, "open_to_all": False},
    "calendrier": {"work_hours_per_day": 7.5, "work_days_per_week": 5},
    "personnes": [
        _p(1, "Alice", "Arnaud", [(11, "Soudeur", 4), (12, "Monteur", None)]),
        _p(2, "Bruno", "Bel", [(11, "Soudeur", 4), (12, "Monteur", 5)],
           palier="champion"),
        _p(3, "Chloé", "Cyr"),
        _p(4, "Dina", "Dev", [(19, "Développeur", None)], est_dev=True),
        _p(5, "Eloi", "Dev", [(19, "Développeur", None)], est_dev=True),
        _p(6, "Fara", "Fal", [(11, "Soudeur", None), (12, "Monteur", None),
                              (13, "Peintre", None), (14, "Cariste", None)], dev=4),
    ],
    "roles": [
        _r(11, "Soudeur", [1, 2, 6], ouvre_carto=True,
           poids={"heures": 262, "part": 0.16, "part_txt": "16 %"}),
        _r(12, "Monteur", [1, 2, 6], poids={"heures": None, "part": None}),
        _r(13, "Peintre", [6]), _r(14, "Cariste", [6]), _r(15, "Archiviste"),
        _r(19, "Développeur", [4, 5], permanent=True),
    ],
    "moi": {"id": 1, "est_dev": False},
    "droits": {"gere_acces": True, "affecte": True, "admin": True},
}


def tableau(**maj):
    d = copy.deepcopy(BASE)
    d.update(maj)
    return d


@pytest.fixture
def banc(app, ids, navigateur):
    b = PageRH(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    b.faux = tableau()
    yield b
    b.fermer()


# ═══════════════════════════════════════════════════════════════════════════
#  1. LECTURE
# ═══════════════════════════════════════════════════════════════════════════

class TestRHLecture:

    def test_un_seul_appel_et_aucune_erreur(self, banc):
        banc.ouvrir()
        assert banc.lectures == [TABLEAU]
        assert not banc.erreurs, banc.erreurs

    def test_une_erreur_du_serveur_se_lit_telle_quelle(self, banc):
        banc.faux = {"error": "Non <b>connecté</b>"}
        banc.ouvrir()
        assert banc.txt("#liste-personnes") == "Non <b>connecté</b>"
        assert banc.page.locator("#liste-roles").inner_html() == ""

    @pytest.mark.parametrize("lang,attendu", [
        ("fr", LECTURE_KO), ("en", "Loading error.")])
    def test_une_panne_de_LECTURE_ne_parle_pas_d_enregistrement(
            self, banc, lang, attendu):
        with banc.client.session_transaction() as s:
            s["lang"] = lang
        banc.force[("GET", TABLEAU)] = "coupe"
        banc.ouvrir()
        assert banc.txt("#liste-personnes") == attendu

    def test_changer_d_entite_la_demande_au_serveur(self, banc):
        banc.ouvrir()
        banc.relu(lambda: banc.page.select_option("#grh-entite", "72"))
        assert banc.lectures[-1] == TABLEAU + "?entity_id=72"

    def test_une_entite_LENTE_n_ecrase_pas_celle_choisie_apres(self, banc):
        def rendre(chemin):
            e = 72 if chemin.endswith("72") else 71
            return tableau(entite={"id": e, "name": "E%d" % e, "is_shared": True,
                                   "open_to_all": False})
        banc.faux = rendre
        banc.ouvrir()
        banc.retenues = []
        for n, e in enumerate(("72", "71"), 1):
            banc.page.select_option("#grh-entite", e)
            for _ in range(100):
                if len(banc.retenues) == n:
                    break
                banc.page.wait_for_timeout(20)
        assert len(banc.retenues) == 2
        banc.relu(banc.retenues[1])
        banc.relu(banc.retenues[0])
        assert banc.txt(".grh-topbar-id h2") == "E71"

    def test_une_relecture_ratee_apres_une_action_garde_la_page(self, banc):
        """L'action a RÉUSSI : effacer la page ferait croire l'inverse."""
        banc.force[("POST", "/cartography/api/access/71")] = (200, {"status": "ok"})
        banc.ouvrir()
        banc.force[("GET", TABLEAU)] = "coupe"
        banc.cocher('.grh-acces[value="12"]')
        banc.attendre_toast(LECTURE_KO)
        assert len(banc.noms()) == 6


# ═══════════════════════════════════════════════════════════════════════════
#  2. BANDEAU, CALENDRIER, TUILES
# ═══════════════════════════════════════════════════════════════════════════

SETTING = "/gestion_rh/update_single_setting"


class TestRHBandeau:

    @pytest.mark.parametrize("commune,texte", [
        (True, "Carto commune"), (False, "Carto privée")])
    def test_la_pastille_dit_si_la_carto_est_commune(self, banc, commune, texte):
        banc.faux["entite"]["is_shared"] = commune
        banc.ouvrir()
        assert banc.txt(".grh-topbar-id .grh-chip") == texte

    def test_sans_entite_le_bandeau_le_dit(self, banc):
        banc.faux = tableau(entite=None, entites=[])
        banc.ouvrir()
        assert banc.txt(".grh-topbar-id h2") == "Aucune entité accessible"
        assert banc.page.locator(".grh-topbar-id .grh-chip").count() == 0

    def test_une_seule_entite_n_offre_pas_de_choix(self, banc):
        banc.faux["entites"] = banc.faux["entites"][:1]
        banc.ouvrir()
        assert banc.page.locator("#grh-entite").count() == 0

    def test_un_nom_d_entite_html_est_echappe(self, banc):
        banc.faux["entite"]["name"] = "<img src=x>"
        banc.ouvrir()
        assert banc.txt(".grh-topbar-id h2") == "<img src=x>"
        assert banc.page.locator(".grh-topbar-id img").count() == 0

    def test_une_valeur_absente_du_calendrier_est_un_tiret(self, banc):
        banc.ouvrir()
        assert banc.textes(".grh-cal-item b") == ["7.5", "5", "—", "—"]

    def test_l_ancre_calendrier_designe_le_bloc(self, banc):
        banc.ouvrir("#calendrier")
        assert banc.page.locator(".grh-cal.est-pointe").count() == 1
        banc.page.wait_for_selector(".grh-cal:not(.est-pointe)")

    def test_les_tuiles_comptent_et_menent_a_leur_bloc(self, banc):
        banc.ouvrir()
        assert banc.textes(".grh-tile b")[:2] == ["6", "6"]
        banc.clic('[data-cible="bloc-roles"]')
        assert "is-pointed" in banc.page.get_attribute("#bloc-roles", "class")
        banc.page.wait_for_selector("#bloc-roles:not(.is-pointed)")

    def test_la_tuile_en_ecart_filtre_le_tableau(self, banc):
        banc.ouvrir()
        banc.page.evaluate("() => document.addEventListener('rhc:filtre',"
                           " e => { window.FILTRE = e.detail; })")
        banc.clic('[data-cible="bloc-competences"]')
        assert banc.page.evaluate("() => window.FILTRE") == "gap"


class TestRHCalendrier:

    def _editer(self, banc, valeur, touche):
        banc.ouvrir()
        banc.page.click('[data-cle="work_days_per_week"]')
        champ = banc.page.locator(".grh-cal-item input")
        assert champ.input_value() == "5"
        champ.fill(valeur)
        champ.press(touche)

    def test_entree_enregistre_UNE_fois(self, banc):
        # Le corps est un formulaire, pas du JSON : on le lit ici.
        envois = []

        def servir(route):
            envois.append(route.request.post_data)
            banc._json(route, 200, {"success": True, "value": 4})
        banc.page.route("**" + SETTING, servir)
        self._editer(banc, "4", "Enter")
        banc.attendre_toast("Enregistré")
        assert envois == ["key=work_days_per_week&value=4"]
        assert banc.textes(".grh-cal-item b")[1] == "4"

    def test_echap_n_enregistre_rien(self, banc):
        self._editer(banc, "4", "Escape")
        banc.page.wait_for_timeout(100)
        assert not [r for r in banc.requetes if r[1] == SETTING]
        assert banc.textes(".grh-cal-item b")[1] == "5"

    def test_une_valeur_inchangee_n_est_pas_envoyee(self, banc):
        self._editer(banc, "5", "Enter")
        banc.page.wait_for_timeout(100)
        assert not [r for r in banc.requetes if r[1] == SETTING]

    def test_un_refus_repose_l_ancienne_valeur(self, banc):
        banc.pannes[SETTING] = 500
        self._editer(banc, "4", "Enter")
        banc.attendre_toast(ECRITURE_KO)
        assert banc.textes(".grh-cal-item b")[1] == "5"

    def test_recliquer_pendant_la_saisie_ne_perd_pas_la_frappe(self, banc):
        banc.ouvrir()
        banc.page.click('[data-cle="work_days_per_week"]')
        banc.page.fill(".grh-cal-item input", "3")
        banc.clic('[data-cle="work_days_per_week"]')
        assert banc.page.input_value(".grh-cal-item input") == "3"


# ═══════════════════════════════════════════════════════════════════════════
#  3. LES PERSONNES
# ═══════════════════════════════════════════════════════════════════════════

def _fiche(i, reste=""):
    return f'.grh-person[data-id="{i}"] {reste}'.strip()


class TestRHPersonnes:

    def test_la_recherche_porte_sur_le_nom_et_le_courriel(self, banc):
        banc.ouvrir()
        banc.page.fill("#grh-q", "  BRUNO b")
        assert banc.noms() == ["Bruno Bel"]
        banc.page.fill("#grh-q", "3@ex")
        assert banc.noms() == ["Chloé Cyr"]

    def test_une_recherche_sans_resultat_le_dit(self, banc):
        banc.ouvrir()
        banc.page.fill("#grh-q", "zzz")
        assert banc.txt("#liste-personnes") == "Aucune personne ne correspond."

    def test_le_filtre_de_role_se_combine_a_la_recherche(self, banc):
        banc.ouvrir()
        banc.page.select_option("#grh-filtre-role", "11")
        assert banc.noms() == ["Alice Arnaud", "Bruno Bel", "Fara Fal"]
        banc.page.fill("#grh-q", "fara")
        assert banc.noms() == ["Fara Fal"]

    def test_supprimer_le_role_FILTRE_rend_toute_la_liste(self, banc):
        """Le filtre retombait à vide à l'écran mais restait posé en mémoire :
        « Aucune personne » sous un filtre qui n'en était plus un."""
        banc.force[("POST", "/gestion_rh/delete_role/13")] = (200, {"success": True})
        banc.page.on("dialog", lambda d: d.accept())
        banc.ouvrir()
        banc.page.select_option("#grh-filtre-role", "13")
        assert banc.noms() == ["Fara Fal"]
        apres = tableau()
        apres["roles"] = [r for r in apres["roles"] if r["id"] != 13]
        apres["personnes"][5]["roles"].pop(2)
        banc.faux = apres
        banc.relu(lambda: banc.clic('[data-suppr="13"]'))
        assert len(banc.noms()) == 6
        assert banc.page.locator("#grh-filtre-role").evaluate(
            "s => s.selectedIndex") == 0

    def test_le_filtre_survit_a_une_relecture(self, banc):
        banc.force[("POST", "/cartography/api/access/71")] = (200, {"status": "ok"})
        banc.ouvrir()
        banc.page.select_option("#grh-filtre-role", "13")
        banc.relu(lambda: banc.cocher('.grh-acces[value="12"]'))
        assert banc.page.input_value("#grh-filtre-role") == "13"
        assert banc.noms() == ["Fara Fal"]

    @pytest.mark.parametrize("prenom,nom,attendu", [
        ("Alice", "Arnaud", "AA"), ("Alice", "", "A"), ("Alice", None, "A"),
        ("", "Arnaud", "?A"), (None, None, "?")])
    def test_les_initiales_de_l_avatar(self, banc, prenom, nom, attendu):
        banc.faux["personnes"] = [_p(1, prenom, nom)]
        banc.ouvrir()
        assert banc.txt(_fiche(1, ".grh-av")) == attendu

    def test_sans_nom_c_est_le_courriel_qui_nomme(self, banc):
        banc.faux["personnes"] = [_p(1, None, None)]
        banc.ouvrir()
        assert banc.noms() == ["1@ex.com"]

    def test_le_statut_affiche_est_le_palier_traduit(self, banc):
        banc.ouvrir()
        puce = banc.page.locator(_fiche(2, ".grh-chip--status"))
        assert puce.get_attribute("data-fam") == "champion"
        assert puce.text_content().strip() == "Champion"

    def test_au_dela_de_trois_roles_on_compte_le_reste(self, banc):
        banc.ouvrir()
        assert banc.textes(_fiche(6, ".grh-person-roles .grh-chip")) == [
            "Soudeur", "Monteur", "Peintre", "+1"]
        assert banc.txt(_fiche(3, ".grh-person-roles")) == "Aucun rôle"

    def test_la_pastille_d_un_role_suivi_nomme_le_developpeur(self, banc):
        banc.ouvrir()
        puces = banc.page.locator(_fiche(1, ".grh-person-roles .grh-chip"))
        assert "Dina Dev" in puces.nth(0).get_attribute("title")
        assert "grh-chip--suivi" not in puces.nth(1).get_attribute("class")

    @pytest.mark.parametrize("uid,attendu,partiel", [
        (1, "Dina Dev 1 rôle sur 2", True),
        (2, "2 développeurs 2 rôles sur 2", True),
        (3, "Aucun", False),
        (6, "Dina Dev tous ses rôles", False)])
    def test_le_bouton_developpeur_dit_sa_PORTEE(self, banc, uid, attendu, partiel):
        banc.ouvrir()
        b = banc.page.locator(_fiche(uid, ".grh-devpick"))
        assert " ".join(b.locator(".grh-devpick-txt").text_content().split()) == attendu
        assert ("is-partial" in b.get_attribute("class")) is partiel

    def test_un_lien_global_sans_role_ici_reste_visible(self, banc):
        banc.faux["personnes"][2]["dev_id"] = 5
        banc.ouvrir()
        assert banc.txt(_fiche(3, ".grh-devpick-txt")) == "Eloi Dev tous ses rôles"

    def test_sans_le_droit_d_affecter_rien_ne_s_ouvre(self, banc):
        banc.faux["droits"]["affecte"] = False
        banc.ouvrir()
        assert banc.page.locator(_fiche(1, ".grh-devpick")).is_disabled()
        banc.clic('[data-roles="1"]')
        banc.clic('[data-holders="11"]')
        assert "hidden" in banc.page.get_attribute("#grh-modal", "class")


# ═══════════════════════════════════════════════════════════════════════════
#  4. LE MENU DU DÉVELOPPEUR
# ═══════════════════════════════════════════════════════════════════════════

ROLE_DEV, SCOPE = "/gestion_rh/role_dev", "/gestion_rh/dev_scope"
MENU = ".grh-devmenu"


class TestRHMenuDeveloppeur:

    def _menu(self, banc, uid=1):
        banc.ouvrir()
        banc.page.click(_fiche(uid, ".grh-devpick"))
        assert banc.page.locator(MENU).count() == 1

    def test_une_ligne_par_role_avec_son_developpeur(self, banc):
        self._menu(banc)
        assert banc.textes(MENU + " .grh-dr-role") == ["Soudeur", "Monteur"]
        assert banc.textes(MENU + " .grh-dr-dev > span:last-of-type") == [
            "Dina Dev", "Aucun"]

    def test_deplier_un_role_coche_son_developpeur(self, banc):
        self._menu(banc)
        banc.page.click('[data-row="11"]')
        assert banc.textes(".grh-dr-ligne.is-open .grh-dr-opt.is-on span:last-child") == [
            "Dina Dev"]
        banc.page.click('[data-row="11"]')
        assert banc.page.locator(".grh-dr-ligne.is-open").count() == 0

    def test_regler_un_role_n_envoie_que_lui_et_laisse_le_menu_ouvert(self, banc):
        banc.force[("POST", ROLE_DEV)] = (200, {"ok": True})
        self._menu(banc)
        banc.page.click('[data-row="12"]')
        banc.relu(lambda: banc.page.click('[data-pick-dev="5"]'))
        assert banc.posts(ROLE_DEV) == [{"user_id": 1, "role_id": 12, "dev_id": 5}]
        assert "is-recent" in banc.page.locator(".grh-dr-ligne").nth(1).get_attribute("class")
        assert "is-open" in banc.page.get_attribute(_fiche(1, ".grh-devpick"), "class")
        banc.page.wait_for_selector(".grh-dr-ligne.is-recent", state="detached")

    def test_retirer_le_developpeur_d_un_role_envoie_null(self, banc):
        banc.force[("POST", ROLE_DEV)] = (200, {"ok": True})
        self._menu(banc)
        banc.page.click('[data-row="11"]')
        banc.relu(lambda: banc.page.click('[data-pick-dev=""]'))
        assert banc.posts(ROLE_DEV)[0]["dev_id"] is None

    def test_le_meme_pour_tous_passe_par_la_portee_globale(self, banc):
        banc.force[("POST", SCOPE)] = (200, {"ok": True})
        self._menu(banc)
        banc.relu(lambda: banc.page.click('[data-pick-all="4"]'))
        assert banc.posts(SCOPE) == [{"user_id": 1, "dev_id": 4, "role_ids": None}]

    def test_un_refus_se_dit(self, banc):
        banc.force[("POST", ROLE_DEV)] = (404, {"error": "x"})
        self._menu(banc)
        banc.page.click('[data-row="12"]')
        banc.page.click('[data-pick-dev="5"]')
        banc.attendre_toast(ECRITURE_KO)
        assert banc.lectures == [TABLEAU]

    def test_le_choix_global_n_est_coche_que_s_il_couvre_TOUT(self, banc):
        # `clic` et non `page.click`, qui ferait défiler — donc fermer.
        banc.ouvrir()
        banc.clic(_fiche(6, ".grh-devpick"))
        assert banc.txt(".grh-dr-tous .is-on").endswith("Dina Dev")
        banc.clic(_fiche(1, ".grh-devpick"))
        assert banc.txt(".grh-dr-tous .is-on") == "Aucun"

    def test_personne_ne_se_suit_soi_meme(self, banc):
        self._menu(banc, 4)
        assert banc.page.locator('[data-pick-all="4"]').count() == 0
        assert banc.page.locator('[data-pick-all="5"]').count() == 1

    def test_sans_candidat_le_menu_le_dit(self, banc):
        for p in banc.faux["personnes"]:
            p["est_dev"] = False
        self._menu(banc)
        assert banc.txt(".grh-devmenu-empty") == (
            "Personne n'est encore développeur de compétences.")

    def test_sans_role_ici_reste_le_choix_global(self, banc):
        self._menu(banc, 3)
        assert banc.page.locator("[data-row]").count() == 0
        assert banc.page.locator(".grh-devmenu-note").count() == 1
        assert banc.page.locator("[data-pick-all]").count() == 3

    @pytest.mark.parametrize("geste", ["bouton", "echap", "ailleurs", "taille", "defile"])
    def test_ce_qui_ferme_le_menu(self, banc, geste):
        self._menu(banc)
        if geste == "bouton":
            banc.page.click(_fiche(1, ".grh-devpick"))
        elif geste == "echap":
            banc.page.keyboard.press("Escape")
        elif geste == "ailleurs":
            banc.clic("#bloc-roles h2")
        elif geste == "taille":
            banc.page.set_viewport_size({"width": 1300, "height": 900})
        else:
            banc.page.evaluate("() => document.dispatchEvent(new Event('scroll'))")
        banc.page.wait_for_selector(MENU, state="detached")
        assert banc.page.locator(".grh-devpick.is-open").count() == 0

    def test_faire_defiler_le_menu_lui_meme_ne_le_ferme_pas(self, banc):
        self._menu(banc)
        banc.page.evaluate("() => document.querySelector('.grh-devmenu')"
                           ".dispatchEvent(new Event('scroll'))")
        assert banc.page.locator(MENU).count() == 1

    def test_le_menu_s_aligne_sur_son_bouton(self, banc):
        """`body.pg` porte un `zoom` : sans conversion, il dérivait."""
        self._menu(banc)
        x = [banc.page.locator(s).bounding_box()["x"]
             for s in (_fiche(1, ".grh-devpick"), MENU)]
        largeur = banc.page.locator(MENU).bounding_box()["width"]
        assert x[1] == pytest.approx(min(x[0], 1400 - largeur - 12), abs=2)


# ═══════════════════════════════════════════════════════════════════════════
#  5. LES RÔLES
# ═══════════════════════════════════════════════════════════════════════════

ACCES = "/cartography/api/access/71"


def _role(i, reste=""):
    return f'.grh-role[data-id="{i}"] {reste}'.strip()


class TestRHRoles:

    def test_le_compte_des_titulaires_s_accorde(self, banc):
        banc.faux["roles"][1]["titulaires"] = [1]
        banc.ouvrir()
        for rid, attendu in ((11, "3 titulaires"), (12, "1 titulaire"),
                             (15, "0 titulaire")):
            assert banc.txt(_role(rid, ".grh-role-count")) == attendu

    def test_en_anglais_zero_prend_le_pluriel(self, banc):
        with banc.client.session_transaction() as s:
            s["lang"] = "en"
        banc.ouvrir()
        assert banc.txt(_role(15, ".grh-role-count")) == "0 holders"

    def test_le_poids_porte_son_unite_et_le_muet_le_dit(self, banc):
        banc.ouvrir()
        assert banc.textes(_role(11, ".grh-poids > *")) == [
            "262 h/an", "16 % d'un temps plein"]
        assert banc.txt(_role(12, ".grh-poids")) == "— h/an"
        assert banc.txt(_role(13, ".grh-poids")) == "Non pesé"
        assert "est-muet" in banc.page.get_attribute(_role(13, ".grh-poids"), "class")

    def test_le_role_permanent_n_a_pas_de_corbeille(self, banc):
        banc.ouvrir()
        assert banc.page.locator('[data-suppr="19"]').count() == 0
        assert banc.txt(_role(19, ".grh-chip--dev")) == "Permanent"

    def test_seul_l_administrateur_voit_la_corbeille(self, banc):
        banc.faux["droits"]["admin"] = False
        banc.ouvrir()
        assert banc.page.locator("[data-suppr]").count() == 0

    def test_une_carto_privee_n_offre_pas_l_interrupteur(self, banc):
        banc.faux["entite"]["is_shared"] = False
        banc.ouvrir()
        assert banc.page.locator(".grh-acces").count() == 0

    def test_sans_droit_d_acces_l_ecran_est_en_lecture(self, banc):
        banc.faux["droits"]["gere_acces"] = False
        banc.ouvrir()
        assert banc.page.locator(".grh-acces:not([disabled])").count() == 0
        assert banc.page.locator("[data-maps]").count() == 0
        assert len(banc.txt("#note-roles").split(" · ")) == 2

    def test_une_carto_ouverte_a_tous_est_annoncee(self, banc):
        banc.faux["entite"]["open_to_all"] = True
        banc.ouvrir()
        assert "ouverte à tous les comptes" in banc.txt("#note-roles")

    def test_aucun_role(self, banc):
        banc.faux = tableau(roles=[])
        banc.ouvrir()
        assert banc.txt("#liste-roles") == "Aucun rôle dans cette entité."

    def test_ouvrir_la_carto_a_un_role_garde_les_autres(self, banc):
        banc.force[("POST", ACCES)] = (200, {"status": "ok"})
        banc.ouvrir()
        banc.relu(lambda: banc.cocher('.grh-acces[value="12"]'))
        d = banc.posts(ACCES)[0]
        assert d["is_shared"] is True and sorted(d["role_ids"]) == [11, 12]

    @pytest.mark.parametrize("rep,dit", [
        ((403, {"error": "Réservé"}), "Réservé"), ("coupe", ECRITURE_KO)])
    def test_un_acces_REFUSE_decoche_la_case(self, banc, rep, dit):
        banc.force[("POST", ACCES)] = rep
        banc.ouvrir()
        banc.cocher('.grh-acces[value="12"]')
        banc.attendre_toast(dit)
        banc.page.wait_for_function(
            "() => !document.querySelector('.grh-acces[value=\"12\"]').checked")

    def test_refuser_la_confirmation_ne_supprime_rien(self, banc):
        dits = []
        banc.page.on("dialog", lambda d: (dits.append(d.message), d.dismiss()))
        banc.ouvrir()
        banc.clic('[data-suppr="13"]')
        assert dits == ["Supprimer le rôle « Peintre » ?"]
        assert banc.lectures == [TABLEAU]

    def test_une_suppression_refusee_se_dit(self, banc):
        banc.force[("POST", "/gestion_rh/delete_role/13")] = (403, {"error": "x"})
        banc.page.on("dialog", lambda d: d.accept())
        banc.ouvrir()
        banc.clic('[data-suppr="13"]')
        banc.attendre_toast(ECRITURE_KO)
        assert banc.page.locator(_role(13)).count() == 1


class TestRHNouveauRole:

    def _formulaire(self, banc):
        banc.ouvrir()
        banc.page.click("#btn-nouveau-role")

    def test_le_formulaire_s_ouvre_sur_le_champ_et_s_annule(self, banc):
        self._formulaire(banc)
        assert banc.page.evaluate("() => document.activeElement.id") == "nom-nouveau-role"
        banc.page.click("#annuler-nouveau-role")
        assert not banc.page.is_visible("#form-nouveau-role")

    def test_un_nom_blanc_n_est_pas_envoye(self, banc):
        self._formulaire(banc)
        banc.page.fill("#nom-nouveau-role", "   ")
        banc.page.click("#valider-nouveau-role")
        banc.page.wait_for_timeout(80)
        assert not [r for r in banc.requetes if r[1] == "/gestion_rh/role"]
        assert banc.page.is_visible("#form-nouveau-role")

    def test_un_refus_garde_la_saisie(self, banc):
        banc.pannes["/gestion_rh/role"] = 500
        self._formulaire(banc)
        banc.page.fill("#nom-nouveau-role", "Fondeur")
        banc.page.click("#valider-nouveau-role")
        banc.attendre_toast(ECRITURE_KO)
        assert banc.page.input_value("#nom-nouveau-role") == "Fondeur"


# ═══════════════════════════════════════════════════════════════════════════
#  6. LA FENÊTRE
# ═══════════════════════════════════════════════════════════════════════════

def _titulaires(r):
    return "/cartography/api/access/71/roles/%d/holders" % r


class TestRHFenetre:

    def _role(self, banc, rid=12):
        banc.ouvrir()
        banc.clic(f'[data-holders="{rid}"]')

    def _personne(self, banc, uid=1):
        banc.ouvrir()
        banc.clic(f'[data-roles="{uid}"]')

    def test_un_role_montre_tout_le_monde_et_coche_ses_titulaires(self, banc):
        self._role(banc)
        assert banc.txt("#grh-modal-titre") == "Monteur"
        assert banc.page.locator(".grh-pick").count() == 6
        assert banc.page.locator(".grh-pick:checked").evaluate_all(
            "l => l.map(e => e.dataset.paire)") == ["1:12", "2:12", "6:12"]

    def test_la_recherche_de_la_fenetre(self, banc):
        self._role(banc)
        banc.page.fill("#grh-modal-q", "CHLO")
        assert banc.textes("#grh-modal-body .grh-row b") == ["Chloé Cyr"]
        banc.page.fill("#grh-modal-q", "zzz")
        assert banc.txt("#grh-modal-body") == "Aucune personne ne correspond."

    @pytest.mark.parametrize("geste", ["#grh-modal-x", "#grh-modal-fond", "echap"])
    def test_ce_qui_ferme_la_fenetre(self, banc, geste):
        self._role(banc)
        if geste == "echap":
            banc.page.keyboard.press("Escape")
        else:
            banc.clic(geste)
        assert not banc.page.is_visible("#grh-modal")

    def test_retirer_un_titulaire_n_envoie_que_sa_paire(self, banc):
        banc.force[("POST", _titulaires(12))] = (200, {"status": "ok"})
        self._role(banc)
        banc.relu(lambda: banc.cocher('[data-paire="1:12"]', False))
        assert banc.posts(_titulaires(12)) == [{"remove": [1]}]

    @pytest.mark.parametrize("rep,dit", [
        ((403, {"error": "Réservé"}), "Réservé"), ("coupe", ECRITURE_KO)])
    @pytest.mark.parametrize("paire,avant", [("1:12", True), ("3:12", False)])
    def test_un_REFUS_remet_la_case_en_place(self, banc, rep, dit, paire, avant):
        """La case gardait l'état refusé : on croyait la personne affectée."""
        banc.force[("POST", _titulaires(12))] = rep
        self._role(banc)
        case = f'[data-paire="{paire}"]'
        banc.cocher(case, not avant)
        banc.attendre_toast(dit)
        assert banc.cochee(case) is avant

    def test_sans_entite_la_case_revient_et_l_ecran_dit_pourquoi(self, banc):
        banc.faux["entite"] = None
        self._role(banc)
        banc.cocher('[data-paire="3:12"]')
        banc.attendre_toast("Aucune entité accessible")
        assert not banc.cochee('[data-paire="3:12"]')

    def test_la_fiche_resume_puis_detaille(self, banc):
        self._personne(banc)
        assert banc.txt("#grh-modal-titre") == "Alice Arnaud"
        assert "is-complet" not in banc.page.get_attribute(".grh-dev-bilan", "class")
        assert banc.page.locator(".grh-row--role").count() == 6
        # Le sélecteur n'existe que sur un rôle TENU.
        assert banc.page.locator(".grh-devpick--row").evaluate_all(
            "l => l.map(e => e.dataset.role)") == ["11", "12"]

    def test_tous_les_roles_suivis_le_bilan_est_complet(self, banc):
        self._personne(banc, 6)
        assert "is-complet" in banc.page.get_attribute(".grh-dev-bilan", "class")

    def test_la_fiche_cherche_parmi_les_roles(self, banc):
        self._personne(banc)
        banc.page.fill("#grh-modal-q", "peint")
        assert banc.textes(".grh-row--role .grh-row-id b") == ["Peintre"]
        banc.page.fill("#grh-modal-q", "zzz")
        assert banc.txt("#grh-modal-body") == "Aucun rôle dans cette entité."

    def test_un_developpeur_qui_n_est_PLUS_candidat_reste_nomme(self, banc):
        """Il suit toujours la personne : « Aucun » contredisait la liste."""
        banc.faux["personnes"][3]["est_dev"] = False
        self._personne(banc)
        b = '.grh-devpick--row[data-role="11"]'
        assert banc.txt(b + " .grh-devpick-name") == "Dina Dev"
        assert banc.page.locator(".grh-row--role.is-suivi").count() == 1

    def test_le_menu_d_un_role_ne_regle_QUE_ce_role(self, banc):
        """`/dev_scope` avec une liste RETIRE ce développeur des autres rôles :
        désigner Dina sur « Monteur » l'enlevait de « Soudeur »."""
        banc.force[("POST", ROLE_DEV)] = (200, {"ok": True})
        self._personne(banc)
        banc.clic('.grh-devpick--row[data-role="12"]')
        assert banc.page.locator(MENU + " .is-current").get_attribute("data-choix") == ""
        banc.relu(lambda: banc.clic(MENU + ' [data-choix="4"]'))
        assert banc.posts(ROLE_DEV) == [{"user_id": 1, "role_id": 12, "dev_id": 4}]
        assert banc.posts(SCOPE) == []
        assert banc.page.locator(MENU).count() == 0

    def test_le_menu_d_un_role_refuse_se_dit(self, banc):
        banc.force[("POST", ROLE_DEV)] = (404, {"error": "x"})
        self._personne(banc)
        banc.clic('.grh-devpick--row[data-role="12"]')
        banc.clic(MENU + ' [data-choix="4"]')
        banc.attendre_toast(ECRITURE_KO)

    def test_echap_ferme_le_menu_PUIS_la_fenetre(self, banc):
        self._personne(banc)
        banc.clic('.grh-devpick--row[data-role="11"]')
        banc.page.keyboard.press("Escape")
        assert banc.page.locator(MENU).count() == 0
        assert banc.page.is_visible("#grh-modal")
        banc.page.keyboard.press("Escape")
        assert not banc.page.is_visible("#grh-modal")

    def test_la_personne_disparue_ferme_sa_fenetre(self, banc):
        banc.force[("POST", _titulaires(12))] = (200, {"status": "ok"})
        self._personne(banc)
        banc.faux = tableau(personnes=BASE["personnes"][1:])
        banc.relu(lambda: banc.cocher('[data-paire="1:12"]', False))
        assert not banc.page.is_visible("#grh-modal")


# ═══════════════════════════════════════════════════════════════════════════
#  7. LES CARTOS QU'UN RÔLE OUVRE
# ═══════════════════════════════════════════════════════════════════════════

CARTOS = "/gestion_rh/role_cartos"


def _c(i, nom, commune=True, ouverte=False, sans_filtre=False, n=0):
    return {"id": i, "name": nom, "commune": commune, "ouverte": ouverte,
            "sans_filtre": sans_filtre, "n_roles": n}


class TestRHCartosDuRole:

    def _ouvrir(self, banc, cartos=None):
        banc.force[("GET", CARTOS + "/11")] = (200, {"cartos": cartos or [
            _c(71, "Atelier", ouverte=True, n=2), _c(72, "Bureau", commune=False),
            _c(73, "Chantier", sans_filtre=True), _c(74, "Dépôt", ouverte=True, n=1)]})
        banc.force[("POST", CARTOS)] = (200, {"ok": True})
        banc.ouvrir()
        banc.clic('[data-maps="11"]')
        banc.page.wait_for_selector(".grh-map-pick")

    def test_chaque_carto_annonce_sa_consequence(self, banc):
        self._ouvrir(banc)
        assert banc.textes("#grh-modal-body .grh-row-id span") == [
            "2 rôle(s) y ont accès", "privée — la cocher la rendra commune",
            "ouverte à tous — la cocher la réservera aux rôles autorisés",
            "1 rôle(s) y ont accès"]
        assert banc.page.locator(".grh-row-warn").count() == 2

    def test_cocher_envoie_toutes_les_cartos_du_role(self, banc):
        self._ouvrir(banc)
        banc.relu(lambda: banc.cocher('.grh-map-pick[value="72"]'))
        assert banc.posts(CARTOS) == [{"role_id": 11, "entity_ids": [71, 72, 74]}]

    def test_cocher_SOUS_UNE_RECHERCHE_ne_ferme_pas_les_cartos_masquees(self, banc):
        """⚠️ La route retire le rôle des cartos absentes de la liste, et
        l'écran n'envoyait que les cases VISIBLES : chercher « Bureau » puis
        le cocher fermait Atelier et Dépôt, sans un mot."""
        self._ouvrir(banc)
        banc.page.fill("#grh-modal-q", "bureau")
        assert banc.page.locator(".grh-map-pick").count() == 1
        banc.relu(lambda: banc.cocher('.grh-map-pick[value="72"]'))
        assert banc.posts(CARTOS)[0]["entity_ids"] == [71, 72, 74]

    def test_decocher_sous_une_recherche_ne_retire_qu_elle(self, banc):
        self._ouvrir(banc)
        banc.page.fill("#grh-modal-q", "atelier")
        banc.relu(lambda: banc.cocher('.grh-map-pick[value="71"]', False))
        assert banc.posts(CARTOS)[0]["entity_ids"] == [74]

    @pytest.mark.parametrize("rep", [(403, {"error": "x"}), "coupe"])
    def test_un_refus_remet_la_case(self, banc, rep):
        self._ouvrir(banc)
        banc.force[("POST", CARTOS)] = rep
        banc.cocher('.grh-map-pick[value="72"]')
        banc.attendre_toast(ECRITURE_KO)
        assert not banc.cochee('.grh-map-pick[value="72"]')

    def test_une_lecture_impossible_ne_parle_pas_d_enregistrement(self, banc):
        banc.force[("GET", CARTOS + "/11")] = (404, {"error": "x"})
        banc.ouvrir()
        banc.clic('[data-maps="11"]')
        banc.attendre_toast(LECTURE_KO)
        assert banc.txt("#grh-modal-body") == "Aucune carto à régler"


# ═══════════════════════════════════════════════════════════════════════════
#  8. LES VRAIES ROUTES, DE BOUT EN BOUT
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def reel(app, auth_client, ids, navigateur):
    """Una (rien), Duo (rôles P et Q), et une développeuse titulaire du rôle
    permanent."""
    from Code.models.models import EntityRoleAccess, Role, UserRole
    from Code.roles_permanents import role_dev_competences
    with _Decor(auth_client, ids) as d:
        d.role("P")
        d.role("Q")
        d.personne("Una", ())
        d.personne("Duo", ("P", "Q"))
        d.personne("Deva", ())
        db.session.add(UserRole(user_id=d.gens["Deva"].id,
                                role_id=role_dev_competences(d.ent.id).id))
        d.ent.is_shared = True
        db.session.commit()
        b = PageRH(navigateur, _client_flask(app, ids["user_id"], d.ent.id))
        b.decor = d
        try:
            yield b
        finally:
            b.fermer()
            db.session.rollback()
            EntityRoleAccess.query.filter(EntityRoleAccess.entity_id.in_(
                [d.ent.id, d.ent2.id])).delete(synchronize_session=False)
            for r in Role.query.filter(Role.name.like("T216%")).all():
                db.session.delete(r)
            # Le rôle permanent survit au décor : il ne doit pas en garder
            # la carto, qui va disparaître.
            for r in Role.query.filter_by(entity_id=d.ent.id).all():
                if not r.name.startswith("CH171-"):
                    r.entity_id = ids["entity_id"]
            db.session.commit()


class TestRHRoutesReelles:

    def _lien(self, d, prenom, role):
        from Code.models.models import UserRole
        db.session.expire_all()
        return UserRole.query.filter_by(user_id=d.gens[prenom].id,
                                        role_id=d.roles[role].id).first()

    def _acces(self, ent, role):
        from Code.models.models import EntityRoleAccess
        db.session.expire_all()
        return EntityRoleAccess.query.filter_by(
            entity_id=ent.id, role_id=role.id).count()

    def test_la_page_reelle_se_charge_sans_erreur(self, reel):
        reel.ouvrir()
        assert reel.txt(".grh-topbar-id h2") == reel.decor.ent.name
        assert {"Una X", "Duo X", "Deva X"} <= set(reel.noms())
        assert not reel.erreurs, reel.erreurs

    def test_affecter_puis_retirer_un_titulaire(self, reel):
        d = reel.decor
        paire = f'[data-paire="{d.gens["Una"].id}:{d.roles["P"].id}"]'
        reel.ouvrir()
        reel.clic(f'[data-holders="{d.roles["P"].id}"]')
        reel.relu(lambda: reel.cocher(paire))
        assert self._lien(d, "Una", "P").entity_id == d.ent.id
        assert reel.cochee(paire)
        reel.relu(lambda: reel.cocher(paire, False))
        assert self._lien(d, "Una", "P") is None
        assert self._lien(d, "Duo", "P") is not None

    def test_le_meme_developpeur_sur_DEUX_roles_depuis_la_fiche(self, reel):
        """Régler le second effaçait le premier."""
        d = reel.decor
        uid, dev = d.gens["Duo"].id, d.gens["Deva"].id
        reel.ouvrir()
        reel.clic(f'[data-roles="{uid}"]')
        for r in ("P", "Q"):
            reel.clic(f'.grh-devpick--row[data-role="{d.roles[r].id}"]')
            reel.relu(lambda: reel.clic(f'{MENU} [data-choix="{dev}"]'))
        assert self._lien(d, "Duo", "Q").manager_id == dev
        assert self._lien(d, "Duo", "P").manager_id == dev

    def test_le_meme_pour_tous_pose_le_lien_global(self, reel):
        from Code.models.models import User
        d = reel.decor
        uid, dev = d.gens["Duo"].id, d.gens["Deva"].id
        reel.ouvrir()
        reel.clic(_fiche(uid, ".grh-devpick"))
        reel.relu(lambda: reel.clic(f'[data-pick-all="{dev}"]'))
        db.session.expire_all()
        assert db.session.get(User, uid).manager_id == dev
        assert reel.txt(_fiche(uid, ".grh-devpick-txt")) == "Deva X tous ses rôles"

    def test_ouvrir_une_seconde_carto_sous_recherche_garde_la_premiere(self, reel):
        from Code.models.models import EntityRoleAccess
        d = reel.decor
        role = d.roles["P"]
        db.session.add(EntityRoleAccess(entity_id=d.ent.id, role_id=role.id))
        db.session.commit()
        reel.ouvrir()
        reel.clic(f'[data-maps="{role.id}"]')
        reel.page.wait_for_selector(".grh-map-pick")
        reel.page.fill("#grh-modal-q", d.ent2.name)
        reel.relu(lambda: reel.cocher(f'.grh-map-pick[value="{d.ent2.id}"]'))
        assert self._acces(d.ent2, role) == 1
        assert self._acces(d.ent, role) == 1
        assert d.ent2.is_shared

    def test_l_interrupteur_d_acces_s_ecrit_en_base(self, reel):
        d = reel.decor
        reel.ouvrir()
        reel.relu(lambda: reel.cocher(f'.grh-acces[value="{d.roles["Q"].id}"]'))
        assert self._acces(d.ent, d.roles["Q"]) == 1

    def test_le_calendrier_s_ecrit_en_base(self, reel):
        d = reel.decor
        reel.ouvrir()
        reel.page.click('[data-cle="work_hours_per_day"]')
        reel.page.fill(".grh-cal-item input", "6.5")
        reel.page.keyboard.press("Enter")
        reel.attendre_toast("Enregistré")
        db.session.expire_all()
        assert d.cal.work_hours_per_day == 6.5

    def test_creer_puis_supprimer_un_role(self, reel):
        from Code.models.models import Role
        reel.page.on("dialog", lambda x: x.accept())
        reel.ouvrir()
        reel.page.click("#btn-nouveau-role")
        reel.page.fill("#nom-nouveau-role", " T216 Fondeur ")
        reel.relu(lambda: reel.page.click("#valider-nouveau-role"))
        r = Role.query.filter_by(name="T216 Fondeur").one()
        rid = r.id
        assert not reel.page.is_visible("#form-nouveau-role")
        assert reel.txt(_role(rid, ".grh-role-name")) == "T216 Fondeur"
        reel.relu(lambda: reel.clic(f'[data-suppr="{rid}"]'))
        db.session.expire_all()
        assert Role.query.filter_by(name="T216 Fondeur").count() == 0
        assert reel.page.locator(_role(rid)).count() == 0
