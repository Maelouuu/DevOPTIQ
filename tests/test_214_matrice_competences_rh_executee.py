# -*- coding: utf-8 -*-
"""La matrice des compétences de la page RH (`rh_competences.js`), EXÉCUTÉE.

Le bloc ③ de `/gestion_rh/` — une ligne par personne, une colonne par rôle,
une pastille de couleur par case et la bulle de détail au survol — n'était
vérifié que côté serveur (`tableau_global`, test_86 / test_186) et par lecture
de source. Ses ~390 lignes de JavaScript n'avaient jamais tourné.

Le banc est celui de `test_190` : chaque requête de Chromium est servie par un
client Flask de test dédié. Deux modes :
  · `faux` — l'API `/gestion_rh/api/competences` rend un tableau FORGÉ, pour
    éprouver chaque branche du rendu (filtres, en-têtes par carto, bulle,
    pluriels, note « ce que la matrice tait ») sans dépendre de la base ;
  · réel  — une carto jetable `T214` traverse la vraie route de bout en bout.

Deux défauts ne se voyaient qu'en exécutant :
  · une personne SANS nom de famille portait l'avatar « AUNDEFINED » —
    `('')[0]` vaut `undefined`, concaténé tel quel ;
  · au clavier, la bulle d'une case hors de l'écran se fermait aussitôt
    ouverte : le défilement que provoque le focus arrive APRÈS `focusin`, et
    tout défilement fermait la bulle.
"""
import copy
import json
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, Banc, _client_flask, navigateur)

pytestmark = pytest.mark.gestion_rh

API = "/gestion_rh/api/competences"


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

class PageRH(Banc):
    """`faux` : le JSON que l'API rendra (None → la vraie route).
    `appels` : chaque URL d'API demandée, dans l'ordre."""

    def __init__(self, nav, client):
        super().__init__(nav, client)
        self.faux = None
        self.faux_statut = 200
        self.appels = []
        self.coupe = False

    def _servir(self, route):
        req = route.request
        chemin = req.url[len(ORIGINE):] if req.url.startswith(ORIGINE) else ""
        if chemin.startswith(API):
            self.appels.append(chemin)
            if self.coupe:
                return route.abort()
            if self.faux is not None:
                return route.fulfill(status=self.faux_statut,
                                     content_type="application/json",
                                     body=json.dumps(self.faux))
        return super()._servir(route)

    def ouvrir(self):
        self.page.goto(ORIGINE + "/gestion_rh/")
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.page.wait_for_function(
            "() => { const z = document.getElementById('rhc-corps');"
            " return z && !z.querySelector('.grh-wait') && z.innerHTML.trim(); }")
        return self.page

    def corps(self):
        return self.page.inner_text("#rhc-corps")

    def lignes(self):
        return self.page.evaluate(
            "() => [...document.querySelectorAll('#rhc-corps tbody tr .rhc-nom')]"
            ".map(e => e.textContent.trim())")

    def puces(self):
        return self.page.evaluate(
            """() => Object.fromEntries([...document.querySelectorAll('.rhc-puce')]
                 .map(b => [b.dataset.filtre, {n: +b.querySelector('b').textContent,
                    on: b.classList.contains('is-on'),
                    pressed: b.getAttribute('aria-pressed')}]))""")

    def puce(self, filtre):
        self.page.locator(f'.rhc-puce[data-filtre="{filtre}"]').dispatch_event("click")

    def bulle(self):
        return self.page.evaluate(
            "() => { const b = document.getElementById('rhc-bulle');"
            " return b ? b.innerText : null; }")

    def nb_bulles(self):
        return self.page.evaluate(
            "() => document.querySelectorAll('#rhc-bulle').length")


def _role(color="green", level=3, required=2, counts=None, n=2, couv=80,
          level_label="Maîtrisé", required_label="Confirmé"):
    return {"color": color, "level": level, "required_level": required,
            "level_label": level_label, "required_label": required_label,
            "counts": counts or {"held": n, "gap": 0, "todo": 0, "setup": 0},
            "n_activities": n, "couverture": couv}


def _personne(pid, prenom, nom, email, counts, roles, couv=50, n_eval=1, n_act=2):
    return {"id": pid, "prenom": prenom, "nom": nom, "email": email,
            "counts": counts, "roles": roles, "couverture": couv,
            "n_evaluated": n_eval, "n_activities": n_act}


TABLEAU = {
    "entity_id": None,
    "tait": {"n_roles": 0, "n_personnes": 0, "roles": []},
    "cartos": [{"id": 71, "name": "Atelier"}, {"id": 72, "name": "Bureau"}],
    "colonnes": [{"carto_id": None, "carto": "", "roles": [
        {"id": 11, "name": "Soudeur"}, {"id": 12, "name": "Monteur"}]}],
    "personnes": [
        _personne(1, "Alice", "Arnaud", "alice@ex.com",
                  {"held": 0, "gap": 1, "todo": 0, "setup": 0},
                  {"11": _role("red", 1, 3, {"held": 0, "gap": 1, "todo": 0, "setup": 0}, 1, 0,
                               "Débutant", "Expert")}),
        _personne(2, "Bruno", "Bel", "bruno@ex.com",
                  {"held": 0, "gap": 0, "todo": 2, "setup": 0},
                  {"12": _role("grey", None, 2, {"held": 0, "gap": 0, "todo": 2, "setup": 0}, 2, None,
                               "Non évalué", "Confirmé")}, couv=None, n_eval=0),
        _personne(3, "Chloé", "Cyr", "chloe@ateliers.fr",
                  {"held": 3, "gap": 0, "todo": 0, "setup": 0},
                  {"11": _role("green", 4, 2, None, 1, 100),
                   "12": _role("green", 3, None, None, 2, 150)}, couv=150, n_eval=3, n_act=3),
    ],
    "totaux": {},
}


def tableau(**maj):
    t = copy.deepcopy(TABLEAU)
    t.update(maj)
    return t


@pytest.fixture
def banc(app, ids, navigateur):
    b = PageRH(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    yield b
    b.fermer()


def _ouvrir_avec(banc, donnees, statut=200):
    banc.faux = donnees
    banc.faux_statut = statut
    return banc.ouvrir()


# ═══════════════════════════════════════════════════════════════════════════
#  1. LA VRAIE ROUTE, DE BOUT EN BOUT
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def carto_reelle(app, ids):
    from Code.models.models import (Activities, Entity, Role, User, UserRole,
                                    activity_roles)
    from Code.security import hash_password
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        ent = Entity(name=f"T214 Carto {tag}", owner_id=ids["user_id"])
        db.session.add(ent)
        db.session.commit()
        act = Activities(name=f"T214 act {tag}", entity_id=ent.id)
        role = Role(name=f"T214 Tourneur {tag}", entity_id=ent.id)
        db.session.add_all([act, role])
        db.session.commit()
        db.session.execute(activity_roles.insert().values(
            activity_id=act.id, role_id=role.id, status="Acteur"))
        u = User(email=f"t214.{tag}@t.local", first_name="Zoé",
                 last_name=f"T214{tag}", password=hash_password("x"), status="user")
        db.session.add(u)
        db.session.commit()
        db.session.add(UserRole(user_id=u.id, role_id=role.id))
        db.session.commit()
        d = {"ent": ent.id, "ent_name": ent.name, "act": act.id, "role": role.id,
             "role_name": role.name, "user": u.id, "nom": f"Zoé T214{tag}"}
    yield d
    with app.app_context():
        db.session.rollback()
        UserRole.query.filter_by(user_id=d["user"]).delete()
        db.session.execute(activity_roles.delete().where(
            activity_roles.c.role_id == d["role"]))
        for model, pk in ((User, d["user"]), (Role, d["role"]),
                          (Activities, d["act"])):
            obj = db.session.get(model, pk)
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()
        obj = db.session.get(Entity, d["ent"])
        if obj is not None:
            db.session.delete(obj)
        db.session.commit()


class TestMatriceRHRouteReelle:

    def test_la_personne_et_son_role_apparaissent(self, banc, carto_reelle):
        banc.ouvrir()
        assert carto_reelle["nom"] in banc.lignes()
        assert carto_reelle["role_name"] in banc.page.inner_text("#rhc-corps thead")
        assert not banc.erreurs, banc.erreurs

    def test_la_case_mene_a_la_page_competences_de_la_personne(self, banc, carto_reelle):
        banc.ouvrir()
        href = f"/competences/view?personne={carto_reelle['user']}&role={carto_reelle['role']}"
        assert banc.page.locator(f'a.rhc-cel[href="{href}"]').count() == 1

    def test_le_filtre_carto_relance_l_api_avec_l_entite(self, banc, carto_reelle):
        banc.ouvrir()
        banc.page.select_option("#rhc-carto", str(carto_reelle["ent"]))
        banc.page.wait_for_function(
            "n => [...document.querySelectorAll('.rhc-carto')].some(t => t.textContent.includes(n))",
            arg=carto_reelle["ent_name"])
        assert banc.appels[-1] == f"{API}?entity_id={carto_reelle['ent']}"
        assert banc.page.input_value("#rhc-carto") == str(carto_reelle["ent"])
        assert banc.lignes() == [carto_reelle["nom"]]


# ═══════════════════════════════════════════════════════════════════════════
#  2. RENDU DE LA MATRICE (tableau forgé)
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHRendu:

    def test_une_ligne_par_personne_dans_l_ordre_du_serveur(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.lignes() == ["Alice Arnaud", "Bruno Bel", "Chloé Cyr"]

    def test_une_colonne_par_role(self, banc):
        _ouvrir_avec(banc, tableau())
        roles = banc.page.eval_on_selector_all(
            ".rhc-role", "els => els.map(e => e.textContent.trim())")
        assert roles == ["Soudeur", "Monteur"]

    def test_sans_carto_une_seule_rangee_d_en_tete(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.page.locator("tr.rhc-t1").count() == 0
        assert banc.page.locator("tr.rhc-t2 .rhc-coin").count() == 1

    def test_avec_carto_deux_rangees_et_colspan(self, banc):
        t = tableau(colonnes=[
            {"carto": "Atelier", "roles": [{"id": 11, "name": "Soudeur"},
                                           {"id": 12, "name": "Monteur"}]},
            {"carto": "Bureau", "roles": [{"id": 13, "name": "Comptable"}]}])
        _ouvrir_avec(banc, t)
        cartos = banc.page.eval_on_selector_all(
            ".rhc-carto", "els => els.map(e => [e.textContent.trim(), e.colSpan])")
        assert cartos == [["Atelier", 2], ["Bureau", 1]]
        assert banc.page.locator("tr.rhc-t1 .rhc-coin[rowspan='2']").count() == 1

    def test_case_non_tenue_est_vide_et_le_dit(self, banc):
        _ouvrir_avec(banc, tableau())
        vide = banc.page.locator("tbody tr").nth(0).locator("td.rhc-c").nth(1)
        assert "rhc-c--vide" in vide.get_attribute("class")
        assert vide.get_attribute("title") == "Ne tient pas ce rôle"

    def test_case_tenue_porte_la_couleur_du_verdict(self, banc):
        _ouvrir_avec(banc, tableau())
        assert "rhc-j--red" in banc.page.locator('a[data-b="1:11"]').get_attribute("class")
        assert "rhc-j--grey" in banc.page.locator('a[data-b="2:12"]').get_attribute("class")
        assert "rhc-j--green" in banc.page.locator('a[data-b="3:12"]').get_attribute("class")

    def test_case_tenue_n_a_pas_d_attribut_title(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.page.locator("a.rhc-cel[title]").count() == 0

    def test_libelle_accessible_resume_la_case(self, banc):
        _ouvrir_avec(banc, tableau())
        aria = banc.page.locator('a[data-b="1:11"]').get_attribute("aria-label")
        lignes = aria.split("\n")
        assert lignes[0] == "Soudeur"
        assert "Niveau : Débutant" in lignes
        assert "Requis : Expert" in lignes
        assert "1 activité — 1 en écart" in lignes
        assert "0 % du requis tenu" in lignes

    def test_libelle_accessible_sans_requis_ni_couverture(self, banc):
        t = tableau()
        t["personnes"][1]["roles"]["12"]["required_level"] = None
        _ouvrir_avec(banc, t)
        aria = banc.page.locator('a[data-b="2:12"]').get_attribute("aria-label")
        assert "Requis" not in aria
        assert "%" not in aria

    def test_colonne_ensemble_couverture_et_evaluees(self, banc):
        _ouvrir_avec(banc, tableau())
        ens = banc.page.locator("tbody tr").nth(0).locator("td.rhc-ens")
        assert ens.locator(".rhc-cov").inner_text().replace("\n", "") == "50%"
        assert ens.locator(".rhc-cov-sur").inner_text() == "1 sur 2 évaluée"

    def test_couverture_inconnue_affiche_un_tiret_et_barre_vide(self, banc):
        _ouvrir_avec(banc, tableau())
        ens = banc.page.locator("tbody tr").nth(1).locator("td.rhc-ens")
        assert ens.locator(".rhc-cov").inner_text() == "—"
        assert ens.locator(".rhc-cov-barre i").get_attribute("style") == "width:0%"
        assert ens.locator(".rhc-cov-sur").inner_text() == "0 sur 2 évaluée"

    def test_barre_de_couverture_plafonnee_a_100(self, banc):
        _ouvrir_avec(banc, tableau())
        ens = banc.page.locator("tbody tr").nth(2).locator("td.rhc-ens")
        assert ens.locator(".rhc-cov-barre i").get_attribute("style") == "width:100%"
        assert ens.locator(".rhc-cov-sur").inner_text() == "3 sur 3 évaluées"

    def test_avatar_initiales_en_majuscules(self, banc):
        t = tableau()
        t["personnes"][0]["prenom"] = "alice"
        t["personnes"][0]["nom"] = "arnaud"
        _ouvrir_avec(banc, t)
        assert banc.page.locator("tbody tr .rhc-av").first.inner_text() == "AA"

    def test_avatar_sans_nom_de_famille(self, banc):
        """`('')[0]` vaut `undefined` : l'avatar affichait « AUNDEFINED »."""
        t = tableau()
        t["personnes"][0]["nom"] = ""
        _ouvrir_avec(banc, t)
        assert banc.page.locator("tbody tr .rhc-av").first.inner_text() == "A"

    def test_avatar_sans_aucun_nom(self, banc):
        t = tableau()
        t["personnes"][0].update(prenom="", nom="")
        _ouvrir_avec(banc, t)
        assert banc.page.locator("tbody tr .rhc-av").first.inner_text() == "?"
        assert banc.lignes()[0] == "alice@ex.com"

    def test_teinte_d_avatar_stable_et_propre_a_chacun(self, banc):
        _ouvrir_avec(banc, tableau())
        teintes = banc.page.eval_on_selector_all(
            "tbody .rhc-av", "els => els.map(e => e.style.getPropertyValue('--h'))")
        assert len(set(teintes)) == 3
        assert all(0 <= int(h) < 360 for h in teintes)
        banc.page.reload()
        banc.page.wait_for_selector("tbody .rhc-av")
        assert teintes == banc.page.eval_on_selector_all(
            "tbody .rhc-av", "els => els.map(e => e.style.getPropertyValue('--h'))")

    def test_noms_echappes(self, banc):
        t = tableau()
        t["personnes"][0]["prenom"] = "<img src=x onerror=window.PIRATE=1>"
        t["colonnes"][0]["roles"][0]["name"] = "<b>Gras</b>"
        _ouvrir_avec(banc, t)
        assert banc.page.evaluate("() => window.PIRATE") is None
        assert banc.page.locator("#rhc-corps img").count() == 0
        assert "<b>Gras</b>" in banc.page.inner_text(".rhc-role")

    def test_legende_cinq_entrees(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.page.locator(".rhc-leg > span").count() == 5

    def test_personne_vide_message_dedie(self, banc):
        _ouvrir_avec(banc, tableau(personnes=[]))
        assert banc.corps() == "Personne ne tient encore de rôle à évaluer."
        assert banc.page.locator(".rhc-puces").count() == 0

    def test_options_de_carto_remplies(self, banc):
        _ouvrir_avec(banc, tableau())
        opts = banc.page.eval_on_selector_all(
            "#rhc-carto option", "els => els.map(o => [o.value, o.textContent])")
        assert opts == [["", "Toutes les cartos"], ["71", "Atelier"], ["72", "Bureau"]]


# ═══════════════════════════════════════════════════════════════════════════
#  3. FILTRES ET RECHERCHE
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHFiltres:

    def test_compteurs_des_puces(self, banc):
        _ouvrir_avec(banc, tableau())
        p = banc.puces()
        assert {k: v["n"] for k, v in p.items()} == {"tous": 3, "gap": 1, "todo": 1, "held": 1}
        assert p["tous"]["on"] and p["tous"]["pressed"] == "true"

    def test_puce_en_ecart(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.puce("gap")
        assert banc.lignes() == ["Alice Arnaud"]
        p = banc.puces()
        assert p["gap"]["on"] and p["gap"]["pressed"] == "true"
        assert not p["tous"]["on"] and p["tous"]["pressed"] == "false"

    def test_puce_a_evaluer(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.puce("todo")
        assert banc.lignes() == ["Bruno Bel"]

    def test_puce_tenu_exclut_qui_a_un_ecart_ou_un_reste(self, banc):
        t = tableau()
        t["personnes"][0]["counts"]["held"] = 4
        _ouvrir_avec(banc, t)
        banc.puce("held")
        assert banc.lignes() == ["Chloé Cyr"]

    def test_retour_a_tous(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.puce("gap")
        banc.puce("tous")
        assert len(banc.lignes()) == 3

    def test_recherche_par_nom_insensible_a_la_casse(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.fill("#rhc-q", "BRUNO")
        assert banc.lignes() == ["Bruno Bel"]

    def test_recherche_par_email(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.fill("#rhc-q", "ateliers.fr")
        assert banc.lignes() == ["Chloé Cyr"]

    def test_recherche_espaces_ignores(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.fill("#rhc-q", "   ")
        assert len(banc.lignes()) == 3

    def test_recherche_sans_resultat_garde_les_puces(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.fill("#rhc-q", "zzz-personne")
        assert banc.page.locator("table.rhc-t").count() == 0
        assert "Personne ne correspond à ces filtres." in banc.corps()
        assert banc.page.locator(".rhc-puce").count() == 4

    def test_recherche_et_puce_se_cumulent(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.puce("gap")
        banc.page.fill("#rhc-q", "chloé")
        assert banc.lignes() == []
        assert "Personne ne correspond" in banc.corps()

    def test_les_compteurs_ignorent_la_recherche(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.fill("#rhc-q", "bruno")
        assert banc.puces()["tous"]["n"] == 3

    def test_evenement_rhc_filtre_applique_le_filtre(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.evaluate(
            "() => document.dispatchEvent(new CustomEvent('rhc:filtre', {detail: 'gap'}))")
        assert banc.lignes() == ["Alice Arnaud"]

    def test_evenement_rhc_filtre_inconnu_revient_a_tous(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.puce("gap")
        banc.page.evaluate(
            "() => document.dispatchEvent(new CustomEvent('rhc:filtre', {detail: 'bidon'}))")
        assert len(banc.lignes()) == 3
        assert banc.puces()["tous"]["on"]

    def test_la_tuile_en_ecart_filtre_la_matrice(self, banc):
        _ouvrir_avec(banc, tableau())
        tuile = banc.page.locator('.grh-tile[data-cible="bloc-competences"]')
        if tuile.count() == 0:
            pytest.skip("tuile absente de la page")
        tuile.first.dispatch_event("click")
        banc.page.wait_for_function(
            "() => document.querySelector('.rhc-puce[data-filtre=\"gap\"]').classList.contains('is-on')")
        assert banc.lignes() == ["Alice Arnaud"]


# ═══════════════════════════════════════════════════════════════════════════
#  4. CHARGEMENT, ERREURS, RÉSUMÉ
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHChargement:

    def test_premier_appel_sans_filtre_carto(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.appels[0] == API

    def test_erreur_http_affiche_le_message(self, banc):
        _ouvrir_avec(banc, {"error": "x"}, statut=500)
        assert banc.corps() == "Impossible de charger les compétences."
        assert not banc.erreurs, banc.erreurs

    def test_reseau_coupe_affiche_le_message(self, banc):
        banc.coupe = True
        banc.ouvrir()
        assert banc.corps() == "Impossible de charger les compétences."

    def test_resume_publie_pour_la_tuile(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.page.evaluate("() => window.RHC_RESUME") == {"n_gap": 1}

    def test_la_tuile_affiche_le_nombre_en_ecart(self, banc):
        t = tableau()
        t["personnes"][1]["counts"]["gap"] = 2
        _ouvrir_avec(banc, t)
        b = banc.page.locator('.grh-tile[data-cible="bloc-competences"] b')
        if b.count() == 0:
            pytest.skip("tuile absente de la page")
        banc.page.wait_for_function(
            "() => document.querySelector('.grh-tile[data-cible=\"bloc-competences\"] b').textContent === '2'")

    def test_grh_charge_recharge_sans_vider_l_ecran(self, banc):
        _ouvrir_avec(banc, tableau())
        n = len(banc.appels)
        banc.faux = tableau(personnes=TABLEAU["personnes"][:1])
        banc.page.evaluate("""() => {
            window.VU_ATTENTE = false;
            new MutationObserver(() => {
              if (document.querySelector('#rhc-corps .grh-wait')) window.VU_ATTENTE = true;
            }).observe(document.getElementById('rhc-corps'), {childList: true, subtree: true});
            document.dispatchEvent(new Event('grh:charge'));
        }""")
        banc.page.wait_for_function(
            "() => document.querySelectorAll('#rhc-corps tbody tr').length === 1")
        assert len(banc.appels) == n + 1
        assert banc.page.evaluate("() => window.VU_ATTENTE") is False

    def test_grh_charge_ignore_avant_premier_chargement_reussi(self, banc):
        _ouvrir_avec(banc, {"error": "x"}, statut=500)
        n = len(banc.appels)
        banc.page.evaluate("() => document.dispatchEvent(new Event('grh:charge'))")
        banc.page.wait_for_timeout(150)
        assert len(banc.appels) == n

    def test_changer_de_carto_affiche_l_attente_puis_le_resultat(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.faux = tableau(personnes=[], cartos=TABLEAU["cartos"])
        banc.page.select_option("#rhc-carto", "72")
        banc.page.wait_for_function(
            "() => document.getElementById('rhc-corps').textContent.includes('Personne ne tient')")
        assert banc.appels[-1] == f"{API}?entity_id=72"
        assert banc.page.input_value("#rhc-carto") == "72"


# ═══════════════════════════════════════════════════════════════════════════
#  5. LA BULLE DE DÉTAIL
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHBulle:

    def _focus(self, banc, cle):
        banc.page.locator(f'a[data-b="{cle}"]').focus()
        banc.page.wait_for_selector("#rhc-bulle")

    def test_au_clavier_la_bulle_s_ouvre_tout_de_suite(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        txt = banc.bulle()
        assert "Soudeur" in txt and "Débutant" in txt and "Requis : Expert" in txt

    def test_bulle_dit_ce_qui_reste(self, banc):
        t = tableau()
        t["personnes"][0]["roles"]["11"]["counts"] = {"held": 0, "gap": 1, "todo": 2, "setup": 0}
        t["personnes"][0]["roles"]["11"]["n_activities"] = 3
        _ouvrir_avec(banc, t)
        self._focus(banc, "1:11")
        assert banc.page.inner_text(".rhc-b-reste") == "1 en écart, 2 à évaluer"

    def test_bulle_niveau_tenu(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "3:11")
        assert banc.page.inner_text(".rhc-b-reste") == "Niveau tenu"

    def test_bulle_a_configurer_quand_tout_l_est(self, banc):
        t = tableau()
        t["personnes"][2]["roles"]["11"]["counts"] = {"held": 0, "gap": 0, "todo": 0, "setup": 1}
        _ouvrir_avec(banc, t)
        self._focus(banc, "3:11")
        assert banc.page.inner_text(".rhc-b-reste") == "À configurer"

    def test_jauge_quatre_pas_et_trait_requis(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "3:11")
        pas = banc.page.eval_on_selector_all("#rhc-bulle .rhc-pas i", "els => els.map(e => e.className)")
        assert pas == ["on", "on cible", "on", "on"]

    def test_jauge_non_evaluee_en_pointilles(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "2:12")
        pas = banc.page.eval_on_selector_all("#rhc-bulle .rhc-pas i", "els => els.map(e => e.className)")
        assert pas == ["vide", "vide cible", "vide", "vide"]

    def test_jauge_niveau_zero_vide_mais_pas_en_pointilles(self, banc):
        t = tableau()
        t["personnes"][0]["roles"]["11"]["level"] = 0
        _ouvrir_avec(banc, t)
        self._focus(banc, "1:11")
        pas = banc.page.eval_on_selector_all("#rhc-bulle .rhc-pas i", "els => els.map(e => e.className)")
        assert pas == ["", "", "cible", ""]

    def test_bulle_couverture_et_entete_avec_carto(self, banc):
        t = tableau(colonnes=[{"carto": "Atelier", "roles": [
            {"id": 11, "name": "Soudeur"}, {"id": 12, "name": "Monteur"}]}])
        _ouvrir_avec(banc, t)
        self._focus(banc, "3:11")
        assert banc.page.inner_text(".rhc-b-tete") == "Soudeur · Atelier"
        assert "100 % du requis tenu" in banc.bulle()

    def test_bulle_sans_requis_ni_couverture(self, banc):
        t = tableau()
        t["personnes"][1]["roles"]["12"]["required_level"] = None
        _ouvrir_avec(banc, t)
        self._focus(banc, "2:12")
        txt = banc.bulle()
        assert "Requis" not in txt and "requis tenu" not in txt

    def test_bulle_compte_des_activites_sans_etats(self, banc):
        t = tableau()
        t["personnes"][0]["roles"]["11"]["counts"] = {"held": 0, "gap": 0, "todo": 0, "setup": 0}
        _ouvrir_avec(banc, t)
        self._focus(banc, "1:11")
        lignes = banc.page.eval_on_selector_all(
            "#rhc-bulle .rhc-b-l", "els => els.map(e => e.textContent.trim())")
        assert "1 activité" in lignes

    def test_bulle_posee_sur_le_body_en_fixe(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        info = banc.page.evaluate("""() => { const b = document.getElementById('rhc-bulle');
            return {parent: b.parentElement.tagName, pos: getComputedStyle(b).position,
                    role: b.getAttribute('role'), left: parseFloat(b.style.left),
                    top: parseFloat(b.style.top)}; }""")
        assert info["parent"] == "BODY"
        assert info["pos"] == "fixed"
        assert info["role"] == "tooltip"
        assert info["left"] >= 0 and info["top"] >= 0

    def test_bulle_reste_dans_l_ecran_horizontalement(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        dedans = banc.page.evaluate("""() => { const r = document.getElementById('rhc-bulle')
            .getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth; }""")
        assert dedans

    def test_bulle_passe_dessous_quand_pas_de_place_au_dessus(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.evaluate("() => document.querySelector('a[data-b=\"1:11\"]').scrollIntoView({block: 'start'})")
        self._focus(banc, "1:11")
        pos = banc.page.evaluate("""() => {
            const c = document.querySelector('a[data-b="1:11"]').getBoundingClientRect();
            const b = document.getElementById('rhc-bulle').getBoundingClientRect();
            return {cTop: c.top, cBottom: c.bottom, bTop: b.top, bBottom: b.bottom}; }""")
        assert pos["bBottom"] <= pos["cTop"] + 1 or pos["bTop"] >= pos["cBottom"] - 1

    def test_focusout_ferme_la_bulle(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.locator("#rhc-q").focus()
        banc.page.wait_for_selector("#rhc-bulle", state="detached")

    def test_une_seule_bulle_a_la_fois(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.locator('a[data-b="3:12"]').focus()
        banc.page.wait_for_function(
            "() => (document.querySelector('#rhc-bulle .rhc-b-tete') || {}).textContent === 'Monteur'")
        assert banc.nb_bulles() == 1

    def test_survol_ouvre_apres_un_retard(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.locator('a[data-b="1:11"]').dispatch_event("mouseover")
        banc.page.wait_for_timeout(300)
        assert banc.bulle() is None
        banc.page.wait_for_selector("#rhc-bulle", timeout=3000)

    def test_quitter_la_case_annule_la_bulle_en_attente(self, banc):
        _ouvrir_avec(banc, tableau())
        cel = banc.page.locator('a[data-b="1:11"]')
        cel.dispatch_event("mouseover")
        cel.dispatch_event("mouseout")
        banc.page.wait_for_timeout(1200)
        assert banc.bulle() is None

    def test_survol_hors_case_ne_fait_rien(self, banc):
        _ouvrir_avec(banc, tableau())
        banc.page.locator(".rhc-pers").first.dispatch_event("mouseover")
        banc.page.wait_for_timeout(1100)
        assert banc.bulle() is None

    def test_clic_ailleurs_ferme_la_bulle(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.evaluate("() => document.body.click()")
        assert banc.bulle() is None

    def _survol(self, banc, cle):
        banc.page.locator(f'a[data-b="{cle}"]').dispatch_event("mouseover")
        banc.page.wait_for_selector("#rhc-bulle", timeout=3000)

    def test_defilement_ferme_la_bulle_du_survol(self, banc):
        _ouvrir_avec(banc, tableau())
        self._survol(banc, "1:11")
        banc.page.evaluate("() => window.dispatchEvent(new Event('scroll'))")
        assert banc.bulle() is None

    def test_redimensionnement_ferme_la_bulle_du_survol(self, banc):
        _ouvrir_avec(banc, tableau())
        self._survol(banc, "1:11")
        banc.page.evaluate("() => window.dispatchEvent(new Event('resize'))")
        assert banc.bulle() is None

    def test_au_clavier_une_case_hors_ecran_garde_sa_bulle(self, banc):
        """Le focus fait défiler la page APRÈS `focusin` : la bulle tout juste
        ouverte était fermée par ce défilement — rien ne s'affichait."""
        _ouvrir_avec(banc, tableau())
        banc.page.evaluate("() => window.scrollTo(0, 0)")
        hors = banc.page.evaluate(
            "() => document.querySelector('a[data-b=\"3:11\"]').getBoundingClientRect().top"
            " > window.innerHeight")
        assert hors, "la case doit être hors de l'écran pour éprouver le défilement"
        banc.page.locator('a[data-b="3:11"]').focus()
        banc.page.wait_for_function("() => window.scrollY > 0")
        banc.page.wait_for_timeout(200)
        assert banc.bulle() is not None
        assert "Soudeur" in banc.page.inner_text(".rhc-b-tete")

    def test_au_clavier_la_bulle_suit_sa_case_au_defilement(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        avant = banc.page.evaluate("() => document.getElementById('rhc-bulle').style.top")
        banc.page.evaluate("() => window.scrollBy(0, 60)")
        banc.page.wait_for_function(
            "t => document.getElementById('rhc-bulle') && document.getElementById('rhc-bulle').style.top !== t",
            arg=avant)
        assert banc.nb_bulles() == 1

    def test_au_clavier_la_bulle_reste_au_redimensionnement(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.evaluate("() => window.dispatchEvent(new Event('resize'))")
        assert banc.bulle() is not None

    def test_defilement_apres_perte_du_focus_ferme(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.evaluate("() => document.activeElement.blur()")
        banc.page.evaluate("() => window.dispatchEvent(new Event('scroll'))")
        assert banc.bulle() is None

    def test_survol_apres_focus_ne_suit_plus_la_case(self, banc):
        """Une bulle rouverte au survol n'est plus « ancrée au clavier » : le
        défilement la ferme, même si une case garde le focus ailleurs."""
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.locator('a[data-b="3:12"]').dispatch_event("mouseover")
        banc.page.wait_for_function(
            "() => (document.querySelector('#rhc-bulle .rhc-b-tete') || {}).textContent === 'Monteur'",
            timeout=3000)
        banc.page.evaluate("() => window.dispatchEvent(new Event('scroll'))")
        assert banc.bulle() is None

    def test_un_filtre_ferme_la_bulle_ouverte(self, banc):
        _ouvrir_avec(banc, tableau())
        self._focus(banc, "1:11")
        banc.page.evaluate("() => document.dispatchEvent(new CustomEvent('rhc:filtre', {detail: 'todo'}))")
        assert banc.bulle() is None

    def test_ecouteurs_branches_une_seule_fois(self, banc):
        _ouvrir_avec(banc, tableau())
        for f in ("gap", "tous", "todo", "tous"):
            banc.puce(f)
        assert banc.page.get_attribute("#rhc-corps", "data-bulle") == "1"
        banc.page.locator('a[data-b="1:11"]').focus()
        banc.page.wait_for_selector("#rhc-bulle")
        assert banc.nb_bulles() == 1


# ═══════════════════════════════════════════════════════════════════════════
#  6. « CE QUE LA MATRICE TAIT »
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHNoteTait:

    def test_aucun_role_tu_pas_de_note(self, banc):
        _ouvrir_avec(banc, tableau())
        assert banc.page.locator(".rhc-tait").count() == 0

    def test_note_nomme_les_roles_et_leurs_titulaires(self, banc):
        t = tableau(tait={"n_roles": 2, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 3}, {"name": "Relais", "n_titulaires": 1}]})
        _ouvrir_avec(banc, t)
        noms = banc.page.eval_on_selector_all(
            ".rhc-tait-r", "els => els.map(e => e.textContent.replace(/\\s+/g, ' ').trim())")
        assert noms == ["Garant· 3", "Relais· 1"]
        assert banc.page.inner_text(".rhc-tait-t") == "2 rôles tenus ne portent aucune activité"

    def test_note_singulier(self, banc):
        t = tableau(tait={"n_roles": 1, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 3}]})
        _ouvrir_avec(banc, t)
        assert banc.page.inner_text(".rhc-tait-t") == "1 rôle tenu ne porte aucune activité"

    def test_note_et_n_autres_quand_la_liste_est_tronquee(self, banc):
        t = tableau(tait={"n_roles": 4, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 3}, {"name": "Relais", "n_titulaires": 1}]})
        _ouvrir_avec(banc, t)
        assert "et 2 autres" in banc.page.inner_text(".rhc-tait")

    def test_note_et_un_autre_au_singulier(self, banc):
        t = tableau(tait={"n_roles": 2, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 3}]})
        _ouvrir_avec(banc, t)
        txt = banc.page.inner_text(".rhc-tait")
        assert "et 1 autre" in txt and "et 1 autres" not in txt

    def test_note_compte_les_personnes_sans_ligne(self, banc):
        t = tableau(tait={"n_roles": 1, "n_personnes": 2, "roles": [
            {"name": "Garant", "n_titulaires": 2}]})
        _ouvrir_avec(banc, t)
        assert banc.page.locator(".rhc-tait-n").count() == 2
        assert banc.page.locator(".rhc-tait-n").first.inner_text().startswith("2 ")

    def test_note_sans_personne_sans_ligne(self, banc):
        t = tableau(tait={"n_roles": 1, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 2}]})
        _ouvrir_avec(banc, t)
        assert banc.page.locator(".rhc-tait-n").count() == 1

    def test_note_affichee_meme_si_personne_ne_correspond(self, banc):
        t = tableau(tait={"n_roles": 1, "n_personnes": 0, "roles": [
            {"name": "Garant", "n_titulaires": 2}]})
        _ouvrir_avec(banc, t)
        banc.page.fill("#rhc-q", "zzz")
        assert banc.page.locator(".rhc-tait").count() == 1

    def test_tait_absent_du_json_tolere(self, banc):
        t = tableau()
        del t["tait"]
        _ouvrir_avec(banc, t)
        assert banc.page.locator(".rhc-tait").count() == 0
        assert not banc.erreurs, banc.erreurs


# ═══════════════════════════════════════════════════════════════════════════
#  7. EN ANGLAIS : la règle du pluriel change
# ═══════════════════════════════════════════════════════════════════════════

class TestMatriceRHAnglais:

    @pytest.fixture
    def banc_en(self, app, ids, navigateur):
        c = _client_flask(app, ids["user_id"], ids["entity_id"])
        with c.session_transaction() as s:
            s["lang"] = "en"
        b = PageRH(navigateur, c)
        yield b
        b.fermer()

    def test_zero_est_pluriel_en_anglais(self, banc_en):
        t = tableau()
        t["personnes"][1]["n_evaluated"] = 0
        _ouvrir_avec(banc_en, t)
        ens = banc_en.page.locator("tbody tr").nth(1).locator(".rhc-cov-sur")
        assert ens.inner_text() == "0 of 2 assessed"
        aria = banc_en.page.locator('a[data-b="2:12"]').get_attribute("aria-label")
        assert "2 activities" in aria

    def test_un_est_singulier_en_anglais(self, banc_en):
        _ouvrir_avec(banc_en, tableau())
        aria = banc_en.page.locator('a[data-b="1:11"]').get_attribute("aria-label")
        assert "1 activity —" in aria

    def test_libelles_anglais(self, banc_en):
        _ouvrir_avec(banc_en, tableau(personnes=[]))
        assert banc_en.corps() == "Nobody holds a role to assess yet."
