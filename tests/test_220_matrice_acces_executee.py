# -*- coding: utf-8 -*-
"""« Qui ouvre quelles cartos » — la matrice des accès de la page Carte
(`carto_acces.js`), EXÉCUTÉE dans Chromium par un coordinateur.

Chaque case passe par la VRAIE route, avec effet lu en base ; le banc ne fait
que réduire la matrice aux lignes du décor (elle liste toute la base, et les
gestes en bloc toucheraient les cartos des autres fichiers).

Ce que l'exécution a révélé, gardé ici :
  · « tout cocher » pendant une recherche ouvrait la carto aux personnes et aux
    rôles que la recherche MASQUAIT ;
  · une carto réservée à une personne nommée s'affichait « Ouverte à tous » ;
  · une case cochée pendant un enregistrement n'était pas envoyée ;
  · après une panne, taper dans la recherche levait une TypeError, et le motif
    affiché était « Unexpected token < » ;
  · au clavier, cocher une case perdait le focus ;
  · zéro personne nommée s'annonçait « 1 personne nommée ».
"""
import json
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T220"
API = "/cartography/api/access/matrice"

pytestmark = pytest.mark.cartography


class Matrice(Fiche):

    def __init__(self, nav, client, d):
        super().__init__(nav, client, None)
        self.d = d
        self.retenir = False      # les envois attendent
        self.retenues = []
        self.panne = {}           # méthode → (statut, corps texte) | "coupe"
        self.vide = False

    def _reduire(self, j):
        d = self.d
        cartos = {d["pub"], d["priv"]}
        j["cartos"] = [] if self.vide else [c for c in j["cartos"] if c["id"] in cartos]
        j["roles"] = [r for r in j["roles"] if r["id"] in (d["r1"], d["r2"])]
        j["personnes"] = [p for p in j["personnes"] if p["id"] in (d["lou"], d["max"])]
        return j

    def _servir(self, route):
        req = route.request
        if not req.url.endswith(API):
            return super()._servir(route)

        def rendre():
            panne = self.panne.get(req.method)
            if panne == "coupe":
                return route.abort()
            if panne:
                return route.fulfill(status=panne[0], content_type="text/html",
                                     body=panne[1])
            if req.method == "POST":
                self.requetes.append(("POST", API, req.post_data_json))
                r = self.client.post(API, json=req.post_data_json)
            else:
                r = self.client.get(API)
            j = r.get_json()
            return route.fulfill(status=r.status_code, content_type="application/json",
                                 body=json.dumps(self._reduire(j) if r.status_code == 200 else j))
        if self.retenir and req.method == "POST":
            self.retenues.append(rendre)
            return None
        return rendre()

    def relacher(self):
        self.retenir = False
        gardees, self.retenues = self.retenues, []
        for f in gardees:
            f()

    def ouvrir(self, attendre=".cacc-table"):
        self.page.goto(ORIGINE + "/activities/map")
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.lancer(attendre)
        return self.page

    def lancer(self, attendre=".cacc-table"):
        self.page.locator("#btn-carto-acces").dispatch_event("click")
        self.page.wait_for_selector(attendre)

    def case(self, sec, cle, carto):
        return self.page.locator(f".cacc-case[data-sec='{sec}'][data-cle='{cle}']"
                                 f"[data-carto='{carto}']")

    def colonne(self, sec, carto):
        return self.page.locator(f".cacc-col[data-sec='{sec}'][data-carto='{carto}']")

    def ligne(self, sec, cle):
        return self.page.locator(f".cacc-lig[data-sec='{sec}'][data-cle='{cle}']")

    def envois(self):
        return [r[2] for r in self.requetes if r[1] == API]

    def message(self, contient):
        self.attendre("""t => { const m = document.getElementById('cacc-msg');
                               return m && m.textContent.includes(t); }""", contient)
        self.repos()
        return self.page.text_content("#cacc-msg")

    def repos(self):
        self.attendre("() => !document.querySelector('#cacc-corps.est-occupe')")

    def filtrer(self, texte):
        self.page.fill("#cacc-q", texte)

    def noms(self, groupe):
        return self.page.locator(
            f".cacc-grp--{groupe} .cacc-lig > span").all_text_contents()

    def etiquette(self, nom):
        return self.page.locator(
            f".cacc-table thead th:has(span:text-is('{nom}')) em").all_text_contents()


@pytest.fixture
def decor(app):
    """Un coordinateur, une carto commune, une privée, deux rôles, deux comptes."""
    from Code.models.models import (Entity, EntityRoleAccess, EntityStatusAccess,
                                    EntityUserAccess, Role, User)
    from Code.security import hash_password
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        def compte(prenom, statut):
            u = User(first_name=prenom, last_name=tag, status=statut,
                     email=f"{prenom.lower()}.{tag}@t220.test",
                     password=hash_password("x"))
            db.session.add(u)
            return u
        coord = compte("Coord", "coordinateur")
        lou, maxi = compte("Lou", "champion"), compte("Max", "user")
        db.session.flush()
        pub = Entity(name=f"A commune {tag}", owner_id=coord.id, is_shared=True)
        priv = Entity(name=f"B privée {tag}", owner_id=coord.id, is_shared=False)
        db.session.add_all([pub, priv])
        db.session.flush()
        r1 = Role(name=f"Acheteur <b>{tag}</b>", entity_id=pub.id)
        r2 = Role(name=f"Vendeur {tag}", entity_id=pub.id)
        db.session.add_all([r1, r2])
        db.session.commit()
        d = {"tag": tag, "coord": coord.id, "lou": lou.id, "max": maxi.id,
             "pub": pub.id, "priv": priv.id, "r1": r1.id, "r2": r2.id,
             "n_pub": pub.name, "n_priv": priv.name, "mail_max": maxi.email}
    yield d
    with app.app_context():
        db.session.rollback()
        ents = [d["pub"], d["priv"]]
        for m in (EntityRoleAccess, EntityUserAccess, EntityStatusAccess, Role):
            m.query.filter(m.entity_id.in_(ents)).delete()
        Entity.query.filter(Entity.id.in_(ents)).delete()
        User.query.filter(User.id.in_([d["coord"], d["lou"], d["max"]])).delete()
        db.session.commit()


@pytest.fixture
def banc(app, navigateur, decor):  # noqa: F811
    f = Matrice(navigateur, _client_flask(app, decor["coord"], decor["pub"]), decor)
    yield f
    f.fermer()


@pytest.fixture
def m(banc):
    banc.ouvrir()
    return banc


def _roles(app, eid):
    from Code.carto_access import entity_role_ids
    with app.app_context():
        db.session.expire_all()
        return set(entity_role_ids(eid))


def _personnes(app, eid):
    from Code.carto_access import entity_user_ids
    with app.app_context():
        db.session.expire_all()
        return set(entity_user_ids(eid))


def _statuts(app, eid):
    from Code.carto_access import entity_statuts
    from Code.models.models import Entity
    with app.app_context():
        db.session.expire_all()
        return set(entity_statuts(db.session.get(Entity, eid)))


def _commune(app, eid):
    from Code.models.models import Entity
    with app.app_context():
        db.session.expire_all()
        return bool(db.session.get(Entity, eid).is_shared)


def _peut_lire(app, eid, uid):
    from Code.carto_access import can_read
    from Code.models.models import Entity, User
    with app.app_context():
        db.session.expire_all()
        return can_read(db.session.get(Entity, eid), db.session.get(User, uid))


# ═══════════════════════════════════════════════════════════════════════════

class TestLaMatrice:

    def test_elle_s_ouvre_sans_erreur(self, m, decor):
        assert m.page.is_visible("#cacc")
        assert m.page.locator(".cacc-table thead th span").all_text_contents() == [
            decor["n_pub"], decor["n_priv"]]
        assert m.erreurs == []

    def test_trois_groupes_du_plus_precis_au_plus_large(self, m):
        assert m.page.locator(".cacc-grp").evaluate_all(
            "es => es.map(e => e.className.split('--')[1])") == [
            "personnes", "statuts", "roles"]

    def test_un_nom_de_role_n_est_pas_du_HTML(self, m, decor):
        assert f"Acheteur <b>{decor['tag']}</b>" in m.noms("roles")
        assert m.page.locator(".cacc-table b").count() == 0

    def test_une_personne_porte_son_adresse(self, m, decor):
        assert m.ligne("personne", decor["max"]).locator("small").text_content() == decor["mail_max"]

    def test_l_administrateur_est_verrouille(self, m):
        cases = m.page.locator("tr.est-verrou .cacc-case")
        assert cases.count() == 2
        assert cases.evaluate_all("es => es.every(e => e.disabled && e.checked)")

    def test_cliquer_la_ligne_verrouillee_n_envoie_rien(self, m):
        m.page.click("span.cacc-lig.est-verrou")
        m.page.wait_for_timeout(100)
        assert m.envois() == []

    def test_le_rappel_des_trois_paliers(self, m):
        assert m.page.locator(".cacc-o").count() == 3
        assert m.page.get_attribute(".cacc-ouvre-a", "href") == "/comptes/#acc-bloc-droits"

    def test_aucune_carto_reglable(self, banc):
        banc.vide = True
        banc.ouvrir(".cacc-vide")
        assert banc.page.text_content(".cacc-vide") == "Aucune carto dont vous réglez l'accès."

    @pytest.mark.parametrize("cible", [".cacc-x", ".cacc-fond"])
    def test_la_croix_et_le_fond_ferment(self, m, cible):
        m.page.locator(cible).dispatch_event("click")
        assert not m.page.is_visible("#cacc")
        assert "cacc-ouvert" not in m.page.get_attribute("body", "class")

    def test_echap_ferme(self, m):
        m.page.keyboard.press("Escape")
        assert not m.page.is_visible("#cacc")


class TestEtiquettes:

    def test_privee_et_ouverte_a_tous(self, app, m, decor):
        assert m.etiquette(decor["n_priv"]) == ["Privée"]
        assert m.etiquette(decor["n_pub"]) == ["Ouverte à tous"]
        assert _peut_lire(app, decor["pub"], decor["max"])

    def test_nommer_quelqu_un_n_est_plus_ouverte_a_tous(self, app, m, decor):
        """L'étiquette suit `can_read` : nommer RESTREINT."""
        m.case("personne", decor["lou"], decor["pub"]).click()
        m.message("Accès mis à jour")
        assert not _peut_lire(app, decor["pub"], decor["max"])
        assert m.etiquette(decor["n_pub"]) == []

    def test_cocher_un_role_non_plus(self, m, decor):
        m.case("role", decor["r1"], decor["pub"]).click()
        m.message("Accès mis à jour")
        assert m.etiquette(decor["n_pub"]) == []

    def test_le_compteur_accorde(self, m, decor):
        bulle = lambda: m.colonne("personne", decor["pub"]).get_attribute("title")  # noqa: E731
        assert bulle().startswith("0 personne nommée ·")
        m.colonne("personne", decor["pub"]).click()
        m.message("Accès mis à jour")
        assert bulle().startswith("2 personnes nommées ·")
        assert m.colonne("personne", decor["pub"]).text_content() == "2"


class TestUneCase:

    def test_un_role(self, app, m, decor):
        m.case("role", decor["r1"], decor["pub"]).click()
        m.message("Accès mis à jour")
        assert _roles(app, decor["pub"]) == {decor["r1"]}
        assert m.envois() == [{"cases": [
            {"role_id": decor["r1"], "entity_id": decor["pub"], "on": True}]}]

    def test_decocher_un_role(self, app, m, decor):
        case = m.case("role", decor["r1"], decor["pub"])
        case.click()
        m.message("Accès mis à jour")
        case.click()
        m.attendre("() => !document.querySelector('.cacc-grp--roles .cacc-case:checked')")
        m.repos()
        assert _roles(app, decor["pub"]) == set()

    def test_une_personne_sur_une_carto_privee_la_laisse_privee(self, app, m, decor):
        m.case("personne", decor["lou"], decor["priv"]).click()
        assert "commune" not in m.message("Accès mis à jour")
        assert _personnes(app, decor["priv"]) == {decor["lou"]}
        assert not _commune(app, decor["priv"])

    def test_un_role_sur_une_carto_privee_la_rend_commune_et_le_dit(self, app, m, decor):
        m.case("role", decor["r1"], decor["priv"]).click()
        assert "1 carto est devenue commune." in m.message("commune")
        assert _commune(app, decor["priv"])

    def test_un_statut(self, app, m, decor):
        assert "champion" not in _statuts(app, decor["pub"])
        m.case("statut", "champion", decor["pub"]).click()
        m.message("Accès mis à jour")
        assert "champion" in _statuts(app, decor["pub"])

    def test_au_clavier_le_focus_reste_sur_la_case(self, m, decor):
        m.case("role", decor["r2"], decor["priv"]).focus()
        m.page.keyboard.press("Space")
        m.message("Accès mis à jour")
        assert m.page.evaluate(
            "() => { const d = document.activeElement.dataset; return [d.sec, d.cle, d.carto]; }"
        ) == ["role", str(decor["r2"]), str(decor["priv"])]

    def test_deux_cases_de_suite_partent_toutes_les_deux(self, app, m, decor):
        m.retenir = True
        m.case("role", decor["r1"], decor["pub"]).dispatch_event("click")
        for _ in range(100):
            if m.retenues:
                break
            m.page.wait_for_timeout(20)
        m.case("role", decor["r2"], decor["pub"]).dispatch_event("click")
        m.page.wait_for_timeout(100)
        assert len(m.retenues) == 1, "l'une après l'autre"
        m.relacher()
        m.repos()
        assert _roles(app, decor["pub"]) == {decor["r1"], decor["r2"]}
        assert m.page.locator(".cacc-grp--roles .cacc-case:checked").count() == 2


class TestEnBloc:

    def test_une_colonne_de_roles_puis_le_meme_clic_decoche(self, app, m, decor):
        m.colonne("role", decor["pub"]).click()
        m.message("Accès mis à jour")
        assert _roles(app, decor["pub"]) == {decor["r1"], decor["r2"]}
        m.colonne("role", decor["pub"]).click()
        m.attendre("() => !document.querySelector('.cacc-grp--roles .cacc-case:checked')")
        m.repos()
        assert _roles(app, decor["pub"]) == set()

    def test_une_colonne_a_moitie_cochee_se_complete(self, app, m, decor):
        m.case("role", decor["r1"], decor["pub"]).click()
        m.message("Accès mis à jour")
        m.colonne("role", decor["pub"]).click()
        m.attendre("() => document.querySelectorAll('.cacc-grp--roles .cacc-case:checked').length === 2")
        m.repos()
        assert _roles(app, decor["pub"]) == {decor["r1"], decor["r2"]}

    def test_une_colonne_de_statuts_epargne_le_verrou(self, app, m, decor):
        m.colonne("statut", decor["pub"]).click()
        m.message("Accès mis à jour")
        assert "admin" not in {c["statut"] for c in m.envois()[0]["cases_statut"]}
        assert {"user", "champion", "coordinateur", "admin"} <= _statuts(app, decor["pub"])

    @pytest.mark.parametrize("sec,cle", [("role", "r1"), ("personne", "lou")])
    def test_une_ligne_couvre_toutes_les_cartos(self, app, m, decor, sec, cle):
        m.ligne(sec, decor[cle]).click()
        m.message("Accès mis à jour")
        lire = _roles if sec == "role" else _personnes
        assert lire(app, decor["pub"]) == lire(app, decor["priv"]) == {decor[cle]}

    def test_une_ligne_de_statut(self, app, m, decor):
        m.ligne("statut", "champion").click()
        m.message("Accès mis à jour")
        assert "champion" in _statuts(app, decor["pub"]) & _statuts(app, decor["priv"])


class TestRecherche:

    def test_par_nom_sans_casse(self, m, decor):
        m.filtrer("  VENDEUR ")
        assert m.noms("roles") == [f"Vendeur {decor['tag']}"]

    def test_par_adresse(self, m, decor):
        m.filtrer(decor["mail_max"])
        assert m.noms("personnes") == [f"Max {decor['tag']}"]

    def test_les_statuts_restent(self, m):
        avant = m.noms("statuts")
        m.filtrer("zzz")
        assert m.noms("statuts") == avant and len(avant) == 4

    def test_rien_ne_correspond(self, m):
        m.filtrer("zzz")
        assert m.page.locator(".cacc-vide").all_text_contents() == [
            "Aucune ligne ne correspond"] * 2

    def test_tout_cocher_les_personnes_epargne_les_masquees(self, app, m, decor):
        m.filtrer("lou")
        m.colonne("personne", decor["priv"]).click()
        m.message("Accès mis à jour")
        assert _personnes(app, decor["priv"]) == {decor["lou"]}

    def test_tout_cocher_les_roles_epargne_les_masques(self, app, m, decor):
        m.filtrer("vendeur")
        m.colonne("role", decor["pub"]).click()
        m.message("Accès mis à jour")
        assert _roles(app, decor["pub"]) == {decor["r2"]}

    def test_tout_decocher_n_enleve_pas_les_masques(self, app, m, decor):
        m.colonne("role", decor["pub"]).click()
        m.message("Accès mis à jour")
        m.filtrer("vendeur")
        m.colonne("role", decor["pub"]).click()
        m.attendre("() => !document.querySelector('.cacc-grp--roles .cacc-case:checked')")
        m.repos()
        assert _roles(app, decor["pub"]) == {decor["r1"]}

    def test_colonne_sans_aucune_ligne_visible_n_envoie_rien(self, m, decor):
        m.filtrer("zzz")
        for sec in ("role", "personne"):
            m.colonne(sec, decor["pub"]).click()
        m.page.wait_for_timeout(100)
        assert m.envois() == []

    def test_le_filtre_survit_a_un_enregistrement(self, m, decor):
        m.filtrer("vendeur")
        m.case("role", decor["r2"], decor["pub"]).click()
        m.message("Accès mis à jour")
        assert m.noms("roles") == [f"Vendeur {decor['tag']}"]


class TestPannes:

    @pytest.mark.parametrize("panne", [(500, "<html>boum</html>"), "coupe"])
    def test_lecture_impossible(self, banc, panne):
        banc.panne["GET"] = panne
        banc.ouvrir(".cacc-err")
        assert banc.page.text_content(".cacc-err") == "Les accès n'ont pas pu être lus."

    def test_chercher_apres_une_panne_ne_leve_rien(self, banc):
        banc.panne["GET"] = (500, json.dumps({"error": "Motif du serveur"}))
        banc.ouvrir(".cacc-err")
        banc.filtrer("lou")
        assert banc.erreurs == []
        assert banc.page.text_content(".cacc-err") == "Motif du serveur"

    def test_rouvrir_apres_la_panne(self, banc):
        banc.panne["GET"] = "coupe"
        banc.ouvrir(".cacc-err")
        banc.page.keyboard.press("Escape")
        banc.panne.clear()
        banc.lancer()
        assert banc.page.locator(".cacc-err").count() == 0

    @pytest.mark.parametrize("panne,phrase", [
        ((403, json.dumps({"error": "Réservé"})), "Réservé"),
        ((500, "<html>boum</html>"), "Enregistrement impossible."),
        ("coupe", "Enregistrement impossible.")])
    def test_un_refus_est_dit_et_la_case_revient(self, app, m, decor, panne, phrase):
        m.panne["POST"] = panne
        m.case("role", decor["r1"], decor["pub"]).click()
        assert m.message(phrase) == phrase
        assert "est-err" in m.page.get_attribute("#cacc-msg", "class")
        assert not m.case("role", decor["r1"], decor["pub"]).is_checked()
        assert _roles(app, decor["pub"]) == set()

    def test_apres_un_refus_on_peut_recommencer(self, app, m, decor):
        m.panne["POST"] = "coupe"
        m.case("role", decor["r1"], decor["pub"]).click()
        m.message("Enregistrement impossible.")
        m.panne.clear()
        m.case("role", decor["r1"], decor["pub"]).click()
        m.message("Accès mis à jour")
        assert "est-err" not in m.page.get_attribute("#cacc-msg", "class")
        assert _roles(app, decor["pub"]) == {decor["r1"]}


class TestAutresLecteurs:

    def test_un_champion_n_a_pas_le_bouton(self, app, navigateur, decor):  # noqa: F811
        c = _client_flask(app, decor["lou"], decor["pub"])
        assert 'id="btn-carto-acces"' not in c.get("/activities/map").get_data(as_text=True)
        assert c.get(API).status_code == 403
        assert c.post(API, json={"cases": []}).status_code == 403

    def test_en_anglais_zero_est_un_pluriel(self, app, navigateur, decor):  # noqa: F811
        c = _client_flask(app, decor["coord"], decor["pub"])
        with c.session_transaction() as s:
            s["lang"] = "en"
        f = Matrice(navigateur, c, decor)
        try:
            f.ouvrir()
            assert f.colonne("role", decor["pub"]).get_attribute("title").startswith("0 roles")
        finally:
            f.fermer()
