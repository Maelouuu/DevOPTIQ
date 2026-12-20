# -*- coding: utf-8 -*-
"""La page Comptes (`gestion_compte_new.js`), EXÉCUTÉE dans un vrai navigateur.

Les routes `/comptes/*` étaient éprouvées une à une (test_18, test_116,
test_133…), mais les ~700 lignes du script de la page n'avaient jamais tourné :
filtres de la liste, fiche unique création/modification (en-tête vivant,
échelle des paliers, mot de passe à la demande, rôles par paire, compteur de
modifications, erreurs sous le champ fautif), suppression, et la matrice
« ce que chaque palier ouvre ».

Le banc est celui de `test_190` : chaque requête de Chromium est servie par un
client Flask de test dédié — vrais gabarits, vrai JS, vraies routes.

Un défaut ne se voyait qu'en exécutant : la ligne « Créer une cartographie »
de la matrice devait porter sa phrase d'avertissement (`AVERTIT`), que le
rendu ne lisait jamais — seule la ligne des Paramètres l'affichait.

⚠️ Données jetables marquées `T212` (comptes, rôles), nettoyées après chaque
test ; le tableau des droits est remis à son état d'origine.
"""
import json
import re
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, Banc, _client_flask, navigateur)

MARQUE = "t212"

pytestmark = pytest.mark.gestion_compte


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

class PageComptes(Banc):
    """⚠️ Les routes de la page répondent par REDIRECTION (suppression,
    ancienne route `update` en GET). Une redirection rendue par `fulfill`, Chromium
    la suit HORS du routage du banc et part résoudre « devoptiq.test » sur le
    réseau : on la rejoue côté page par `location.replace`."""

    def _servir(self, route):
        req = route.request
        if not req.url.startswith(ORIGINE):
            return route.fulfill(status=204, body="")
        chemin = req.url[len(ORIGINE):]
        if req.method == "POST":
            self.requetes.append((req.method, chemin, None))
        if chemin in self.pannes:
            return route.fulfill(status=self.pannes[chemin],
                                 content_type="application/json", body="{}")
        entetes = {k: v for k, v in req.headers.items()
                   if k.lower() in ("content-type", "accept")}
        r = self.client.open(chemin, method=req.method,
                             data=req.post_data_buffer, headers=entetes)
        h = {k: v for k, v in r.headers.items()
             if k.lower() not in ("content-length", "set-cookie")}
        if 300 <= r.status_code < 400 and req.is_navigation_request():
            cible = h.get("Location", "")
            if cible.startswith("/"):
                cible = ORIGINE + cible
            return route.fulfill(
                status=200, content_type="text/html",
                body="<script>location.replace(%s)</script>" % json.dumps(cible))
        route.fulfill(status=r.status_code, headers=h, body=r.get_data())

    def ouvrir(self, requete=""):
        self.page.goto(ORIGINE + "/comptes/" + requete)
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.page.wait_for_selector(".acc-liste")
        return self.page

    def ecritures(self, methode="POST"):
        return [r for r in self.requetes
                if r[0] == methode and r[1].startswith("/comptes/")]

    def ligne(self, uid):
        return self.page.locator(f'.acc-ligne[data-id="{uid}"]')

    def visible(self, sel):
        return self.page.evaluate(
            "s => { const e = document.querySelector(s); return !!e && !e.hidden; }", sel)

    def texte(self, sel):
        return self.page.evaluate(
            "s => (document.querySelector(s) || {}).textContent || ''", sel).strip()

    # ⚠️ La page DIFFÈRE la mise au point (setTimeout 20–40 ms) après avoir
    # ouvert la fiche, le sélecteur de rôles ou le mot de passe. Sur une
    # machine chargée, `fill` commençait avant : le focus différé tombait au
    # milieu de la frappe et le texte partait dans le mauvais champ
    # (« léalea@ex.com » dans le prénom). On attend donc ce focus.
    FOCUS_DIFFERE = {
        '[data-action="roles-ouvrir"]': "acc-ajout-q",
        '[data-action="mdp-ouvrir"]': "acc-mdp",
    }

    def _attendre_focus(self, ident):
        self.page.wait_for_function(
            "i => document.activeElement && document.activeElement.id === i",
            arg=ident)

    def clic(self, sel):
        # Les boutons à icône seule (Font Awesome non servi) ont une largeur
        # nulle : on déclenche le clic sans exiger qu'ils soient « visibles ».
        self.page.locator(sel).first.dispatch_event("click")
        if sel in self.FOCUS_DIFFERE:
            self._attendre_focus(self.FOCUS_DIFFERE[sel])

    def _fiche_ouverte(self):
        self.page.wait_for_function(
            "() => !document.getElementById('acc-fiche').hidden")
        self._attendre_focus("acc-prenom")

    def editer(self, uid):
        self.ligne(uid).locator('[data-action="modifier"]').dispatch_event("click")
        self._fiche_ouverte()

    def nouveau(self):
        self.page.locator('[data-action="nouveau"]').first.dispatch_event("click")
        self._fiche_ouverte()

    def toast(self, contient):
        self.page.wait_for_function(
            "t => document.getElementById('acc-toast').textContent.includes(t)",
            arg=contient)
        return self.page.evaluate(
            "() => { const t = document.getElementById('acc-toast');"
            " return {txt: t.textContent, err: t.classList.contains('is-err')}; }")

    def erreur_de(self, champ):
        return self.page.evaluate(
            """c => { const z = document.querySelector(`#acc-fiche [data-champ="${c}"]`);
                      return {err: z.classList.contains('is-err'),
                              txt: z.querySelector('.acc-champ-err').textContent}; }""",
            champ)

    def droits_charges(self):
        self.page.wait_for_selector("#acc-droits table.acc-droits", state="attached")


def _L(page, cle):
    return page.evaluate("k => window.ACC_L[k]", cle)


@pytest.fixture
def decor(app, ids):
    from Code.models.models import Role, User, UserRole
    from Code.security import hash_password
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        r1 = Role(name=f"Soudeur T212 {tag}", hors_carte=True)
        r2 = Role(name=f"Monteur T212 {tag}", hors_carte=True)
        r3 = Role(name=f"Peintre T212 {tag}", hors_carte=True)
        db.session.add_all([r1, r2, r3])
        db.session.flush()
        alice = User(first_name="Alice", last_name=f"Zed{tag}",
                     email=f"alice.{MARQUE}.{tag}@ex.com", age=33,
                     password=hash_password("Secret123"), status="user")
        bruno = User(first_name="Bruno", last_name=f"Yak{tag}",
                     email=f"bruno.{MARQUE}.{tag}@ex.com",
                     password=hash_password("Secret123"), status="coordinateur")
        chef = User(first_name="Chloé", last_name=f"Xen{tag}",
                    email=f"chloe.{MARQUE}.{tag}@ex.com",
                    password=hash_password("Secret123"), status="admin")
        db.session.add_all([alice, bruno, chef])
        db.session.flush()
        db.session.add_all([UserRole(user_id=alice.id, role_id=r1.id),
                            UserRole(user_id=alice.id, role_id=r2.id)])
        db.session.commit()
        d = {"tag": tag, "alice": alice.id, "bruno": bruno.id, "chef": chef.id,
             "r1": r1.id, "r2": r2.id, "r3": r3.id,
             "n_r1": r1.name, "n_r2": r2.name, "n_r3": r3.name,
             "mail_alice": alice.email, "mail_bruno": bruno.email}
    yield d
    from Code.models.models import AppSetting
    from Code.permissions import CLE_DROITS
    from Code.suppression import supprimer_compte
    with app.app_context():
        db.session.rollback()
        for u in User.query.filter(User.email.like(f"%{MARQUE}%")).all():
            supprimer_compte(u)
        db.session.commit()
        for r in Role.query.filter(Role.name.like("%T212%")).all():
            UserRole.query.filter_by(role_id=r.id).delete()
            db.session.delete(r)
        row = db.session.get(AppSetting, CLE_DROITS)
        if row is not None:
            db.session.delete(row)
        db.session.commit()


@pytest.fixture
def banc(app, ids, navigateur, decor):
    b = PageComptes(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    yield b
    b.fermer()


def _banc_de(app, ids, navigateur, uid):
    return PageComptes(navigateur, _client_flask(app, uid, ids["entity_id"]))


def _user(app, uid):
    from Code.models.models import User
    with app.app_context():
        db.session.expire_all()
        u = db.session.get(User, uid)
        if u is None:
            return None
        return {"first_name": u.first_name, "last_name": u.last_name,
                "email": u.email, "age": u.age, "status": u.status,
                "password": u.password}


def _roles_de(app, uid):
    from Code.models.models import UserRole
    with app.app_context():
        db.session.expire_all()
        return sorted(ur.role_id for ur in UserRole.query.filter_by(user_id=uid).all())


def _ecarts(app):
    from Code.models.models import AppSetting
    from Code.permissions import CLE_DROITS
    with app.app_context():
        db.session.expire_all()
        row = db.session.get(AppSetting, CLE_DROITS)
        return json.loads(row.value) if row and row.value else {}


# ═══════════════════════════════════════════════════════════════════════════
#  LA LISTE
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesListe:

    def test_la_page_se_charge_sans_erreur_javascript(self, banc):
        banc.ouvrir()
        banc.droits_charges()
        assert banc.erreurs == []

    def test_la_recherche_filtre_par_nom(self, banc, decor):
        p = banc.ouvrir()
        p.fill("#acc-q", f"zed{decor['tag']}")
        assert banc.ligne(decor["alice"]).is_visible()
        assert not banc.ligne(decor["bruno"]).is_visible()
        assert not banc.visible("#acc-rien")

    def test_la_recherche_trouve_aussi_par_email(self, banc, decor):
        p = banc.ouvrir()
        p.fill("#acc-q", decor["mail_bruno"])
        assert banc.ligne(decor["bruno"]).is_visible()
        assert not banc.ligne(decor["alice"]).is_visible()

    def test_une_recherche_sans_resultat_affiche_le_message_vide(self, banc):
        p = banc.ouvrir()
        p.fill("#acc-q", "zzz-aucun-compte-de-ce-nom")
        assert banc.visible("#acc-rien")
        assert p.locator(".acc-ligne:visible").count() == 0

    def test_la_tuile_filtre_par_palier(self, banc, decor):
        p = banc.ouvrir()
        p.locator('.acc-tuile[data-filtre="coordinateur"]').click()
        assert banc.ligne(decor["bruno"]).is_visible()
        assert not banc.ligne(decor["alice"]).is_visible()
        assert not banc.ligne(decor["chef"]).is_visible()

    def test_la_tuile_choisie_est_seule_pressee(self, banc):
        p = banc.ouvrir()
        p.locator('.acc-tuile[data-filtre="champion"]').click()
        etat = p.evaluate("""() => [...document.querySelectorAll('.acc-tuile')]
            .map(b => [b.dataset.filtre, b.getAttribute('aria-pressed'), b.classList.contains('on')])""")
        assert ["champion", "true", True] in etat
        assert all(a == "false" and not on for f, a, on in etat if f != "champion")

    def test_revenir_a_tous_reaffiche_tout(self, banc, decor):
        p = banc.ouvrir()
        p.locator('.acc-tuile[data-filtre="admin"]').click()
        p.locator('.acc-tuile[data-filtre="tous"]').click()
        assert banc.ligne(decor["alice"]).is_visible()
        assert banc.ligne(decor["bruno"]).is_visible()

    def test_le_filtre_par_role(self, banc, decor):
        p = banc.ouvrir()
        p.select_option("#acc-role", decor["n_r2"])
        assert banc.ligne(decor["alice"]).is_visible()
        assert not banc.ligne(decor["bruno"]).is_visible()

    def test_filtres_combines_palier_et_recherche(self, banc, decor):
        p = banc.ouvrir()
        p.locator('.acc-tuile[data-filtre="user"]').click()
        p.fill("#acc-q", f"yak{decor['tag']}")   # Bruno, mais il est coordinateur
        assert not banc.ligne(decor["bruno"]).is_visible()
        assert banc.visible("#acc-rien")

    def test_sa_propre_ligne_n_a_pas_de_bouton_supprimer(self, banc, ids):
        banc.ouvrir()
        assert banc.ligne(ids["user_id"]).locator('[data-action="supprimer"]').count() == 0


# ═══════════════════════════════════════════════════════════════════════════
#  LA FICHE — CRÉATION
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesCreation:

    def test_nouveau_ouvre_la_fiche_en_creation(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        assert banc.texte("#acc-fiche-titre") == _L(p, "modal_new")
        assert banc.texte("#acc-valider span") == _L(p, "btn_create")
        assert p.get_attribute("#acc-form", "action") == "/comptes/create"
        assert p.evaluate("() => document.body.classList.contains('acc-modal-ouverte')")

    def test_en_creation_le_mot_de_passe_est_ouvert_et_obligatoire(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        z = p.evaluate("() => ({...document.getElementById('acc-mdp-zone').dataset})")
        assert z == {"ouvert": "1", "creation": "1"}
        assert banc.visible("#acc-mdp-etoile")
        assert not p.is_disabled("#acc-valider")
        assert banc.texte("#acc-pied-etat") == ""

    def test_l_en_tete_suit_la_saisie(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.fill("#acc-prenom", "léa")
        p.fill("#acc-nom", "martin")
        p.fill("#acc-email", "lea@ex.com")
        assert banc.texte("#acc-fiche-av") == "LM"
        assert banc.texte("#acc-fiche-nom") == "léa martin"
        assert banc.texte("#acc-fiche-mail") == "lea@ex.com"

    def test_choisir_un_palier_allume_les_marches_du_dessous(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.locator('#acc-paliers input[value="coordinateur"]').check(force=True)
        cls = p.evaluate("""() => [...document.querySelectorAll('#acc-paliers .acc-marche')]
            .map(m => [m.dataset.niveau, m.classList.contains('is-choisi'), m.classList.contains('is-inclus')])""")
        assert cls == [["0", False, True], ["1", False, True], ["2", True, False], ["3", False, False]]
        assert "s-coordinateur" in p.get_attribute("#acc-fiche-statut", "class")
        assert banc.texte("#acc-fiche-statut") == _L(p, "st_coordinateur_f")

    def test_fiche_vide_ecrit_les_erreurs_sous_chaque_champ_sans_rien_envoyer(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.locator("#acc-valider").click()
        for champ in ("first_name", "last_name", "email", "password"):
            assert banc.erreur_de(champ)["err"], champ
        assert banc.erreur_de("email")["txt"] == _L(p, "err_missing_email")
        assert banc.ecritures() == []
        assert not p.locator("#acc-fiche").is_hidden()

    def test_email_mal_forme_refuse_avant_envoi(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.fill("#acc-prenom", "A")
        p.fill("#acc-nom", "B")
        p.fill("#acc-email", "pas-un-mail")
        p.fill("#acc-mdp", "Secret123")
        p.locator("#acc-valider").click()
        assert banc.erreur_de("email")["txt"] == _L(p, "err_email_format")
        assert banc.ecritures() == []

    def test_mot_de_passe_trop_court_refuse_avant_envoi(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.fill("#acc-prenom", "A")
        p.fill("#acc-nom", "B")
        p.fill("#acc-email", "a@b.fr")
        p.fill("#acc-mdp", "abc")
        p.locator("#acc-valider").click()
        assert banc.erreur_de("password")["txt"] == _L(p, "err_password_short")
        assert banc.ecritures() == []

    def test_retaper_dans_un_champ_fautif_efface_son_erreur(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.locator("#acc-valider").click()
        p.fill("#acc-prenom", "Z")
        assert banc.erreur_de("first_name") == {"err": False, "txt": ""}
        assert banc.erreur_de("last_name")["err"]

    def test_creer_un_compte_l_ecrit_en_base_et_revient_avec_le_message(self, app, banc, decor):
        p = banc.ouvrir()
        banc.nouveau()
        mail = f"nouveau.{MARQUE}.{decor['tag']}@ex.com"
        p.fill("#acc-prenom", "Nina")
        p.fill("#acc-nom", "Ouest")
        p.fill("#acc-email", mail)
        p.fill("#acc-age", "41")
        p.fill("#acc-mdp", "Secret123")
        p.locator('#acc-paliers input[value="champion"]').check(force=True)
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        t = banc.toast(_L(p, "msg_created"))
        assert t["err"] is False
        assert p.evaluate("() => location.search") == ""
        from Code.models.models import User
        with app.app_context():
            u = User.query.filter_by(email=mail).first()
            assert (u.first_name, u.last_name, u.age, u.status) == ("Nina", "Ouest", 41, "champion")

    def test_creer_avec_des_roles_les_attribue(self, app, banc, decor):
        p = banc.ouvrir()
        banc.nouveau()
        mail = f"roles.{MARQUE}.{decor['tag']}@ex.com"
        p.fill("#acc-prenom", "Rui")
        p.fill("#acc-nom", "Sud")
        p.fill("#acc-email", mail)
        p.fill("#acc-mdp", "Secret123")
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", decor["tag"])
        banc.clic(f'[data-action="role-ajouter"][data-id="{decor["r3"]}"]')
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        from Code.models.models import User
        with app.app_context():
            uid = User.query.filter_by(email=mail).first().id
        assert _roles_de(app, uid) == [decor["r3"]]

    def test_un_email_deja_pris_s_ecrit_sous_le_champ_et_garde_la_saisie(self, banc, decor):
        p = banc.ouvrir()
        banc.nouveau()
        p.fill("#acc-prenom", "Double")
        p.fill("#acc-nom", "Mail")
        p.fill("#acc-email", decor["mail_alice"])
        p.fill("#acc-mdp", "Secret123")
        p.locator("#acc-valider").click()
        p.wait_for_function(
            "() => document.querySelector('[data-champ=\"email\"]').classList.contains('is-err')")
        assert banc.erreur_de("email")["txt"] == _L(p, "err_email_exists")
        assert p.input_value("#acc-prenom") == "Double"
        assert not p.locator("#acc-fiche").is_hidden()
        assert banc.texte("#acc-valider span") == _L(p, "btn_create")

    def test_une_panne_reseau_s_affiche_en_alerte_generale(self, banc, decor):
        p = banc.ouvrir()
        banc.pannes["/comptes/create"] = 500
        banc.nouveau()
        p.fill("#acc-prenom", "Pan")
        p.fill("#acc-nom", "Ne")
        p.fill("#acc-email", f"panne.{MARQUE}.{decor['tag']}@ex.com")
        p.fill("#acc-mdp", "Secret123")
        p.locator("#acc-valider").click()
        p.wait_for_function("() => !document.getElementById('acc-fiche-alerte').hidden")
        assert banc.texte("#acc-fiche-alerte") == _L(p, "err_generic")


# ═══════════════════════════════════════════════════════════════════════════
#  LE MOT DE PASSE
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesMotDePasse:

    def test_generer_produit_douze_caracteres_sans_ambigus(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="mdp-generer"]')
        mdp = p.input_value("#acc-mdp")
        assert len(mdp) == 12
        assert not re.search(r"[0O1lI]", mdp)
        assert mdp[5] in "!?#@%+" and mdp[10] in "!?#@%+"
        assert p.get_attribute("#acc-mdp", "type") == "text"
        assert banc.visible("#acc-mdp-genere")

    def test_deux_generations_different(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="mdp-generer"]')
        a = p.input_value("#acc-mdp")
        banc.clic('[data-action="mdp-generer"]')
        assert p.input_value("#acc-mdp") != a

    def test_l_oeil_montre_puis_cache(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="mdp-voir"]')
        assert p.get_attribute("#acc-mdp", "type") == "text"
        assert p.get_attribute('[data-action="mdp-voir"]', "title") == _L(p, "pw_hide")
        banc.clic('[data-action="mdp-voir"]')
        assert p.get_attribute("#acc-mdp", "type") == "password"
        assert p.get_attribute('[data-action="mdp-voir"]', "aria-label") == _L(p, "pw_show")

    def test_en_modification_le_mot_de_passe_est_ferme(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        assert p.get_attribute("#acc-mdp-zone", "data-ouvert") == "0"
        assert p.get_attribute("#acc-mdp-zone", "data-creation") == "0"
        assert not banc.visible("#acc-mdp-etoile")

    def test_ouvrir_le_mot_de_passe_puis_le_garder(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic('[data-action="mdp-ouvrir"]')
        assert p.get_attribute("#acc-mdp-zone", "data-ouvert") == "1"
        p.fill("#acc-mdp", "Nouveau99")
        assert banc.texte("#acc-pied-etat") == "1 modification"
        banc.clic('[data-action="mdp-fermer"]')
        assert p.get_attribute("#acc-mdp-zone", "data-ouvert") == "0"
        assert p.input_value("#acc-mdp") == ""
        assert p.is_disabled("#acc-valider")

    def test_changer_le_mot_de_passe_l_enregistre(self, app, banc, decor):
        avant = _user(app, decor["alice"])["password"]
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic('[data-action="mdp-ouvrir"]')
        p.fill("#acc-mdp", "Nouveau99")
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        from Code.security import verify_password
        apres = _user(app, decor["alice"])["password"]
        assert apres != avant and verify_password(apres, "Nouveau99")

    def test_modifier_sans_ouvrir_le_mot_de_passe_n_en_envoie_pas(self, app, banc, decor):
        avant = _user(app, decor["alice"])["password"]
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.fill("#acc-prenom", "Alicia")
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        assert _user(app, decor["alice"])["password"] == avant


# ═══════════════════════════════════════════════════════════════════════════
#  LA FICHE — MODIFICATION
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesModification:

    def test_modifier_preremplit_la_fiche(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        assert banc.texte("#acc-fiche-titre") == _L(p, "modal_edit")
        assert p.input_value("#acc-prenom") == "Alice"
        assert p.input_value("#acc-email") == decor["mail_alice"]
        assert p.input_value("#acc-age") == "33"
        assert p.is_checked('#acc-paliers input[value="user"]')
        assert p.get_attribute("#acc-form", "action") == f"/comptes/update/{decor['alice']}"

    def test_un_coordinateur_coche_sa_marche(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["bruno"])
        assert p.is_checked('#acc-paliers input[value="coordinateur"]')

    def test_un_admin_est_range_en_administrateur(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["chef"])
        assert p.is_checked('#acc-paliers input[value="administrateur"]')

    def test_sans_modification_enregistrer_est_eteint(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        assert p.is_disabled("#acc-valider")
        assert banc.texte("#acc-pied-etat") == _L(p, "changes_none")

    def test_le_compteur_suit_les_modifications_et_le_retour_arriere(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.fill("#acc-prenom", "Alicia")
        p.fill("#acc-age", "34")
        assert banc.texte("#acc-pied-etat") == "2 modifications"
        assert "is-modifie" in p.get_attribute("#acc-pied-etat", "class")
        assert not p.is_disabled("#acc-valider")
        p.fill("#acc-prenom", "Alice")
        p.fill("#acc-age", "33")
        assert p.is_disabled("#acc-valider")

    def test_changer_le_palier_compte_une_modification(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.locator('#acc-paliers input[value="champion"]').check(force=True)
        assert banc.texte("#acc-pied-etat") == "1 modification"

    def test_enregistrer_ecrit_en_base_et_affiche_le_message(self, app, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.fill("#acc-nom", "Nouvelle")
        p.locator('#acc-paliers input[value="champion"]').check(force=True)
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        banc.toast(_L(p, "msg_updated"))
        u = _user(app, decor["alice"])
        assert (u["last_name"], u["status"]) == ("Nouvelle", "champion")

    def test_vider_l_age_l_efface_en_base(self, app, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.fill("#acc-age", "")
        p.wait_for_function("() => !document.getElementById('acc-valider').disabled")
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        assert _user(app, decor["alice"])["age"] is None

    def test_email_d_un_autre_compte_refuse_par_le_serveur(self, app, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.fill("#acc-email", decor["mail_bruno"])
        p.locator("#acc-valider").click()
        p.wait_for_function(
            "() => document.querySelector('[data-champ=\"email\"]').classList.contains('is-err')")
        assert banc.erreur_de("email")["txt"] == _L(p, "err_email_exists")
        assert _user(app, decor["alice"])["email"] == decor["mail_alice"]
        assert not p.is_disabled("#acc-valider")

    def test_sa_propre_fiche_verrouille_l_echelle(self, banc, ids):
        p = banc.ouvrir()
        banc.editer(ids["user_id"])
        etat = p.evaluate("""() => [...document.querySelectorAll('#acc-paliers input')]
            .map(i => i.disabled)""")
        assert etat == [True, True, True, True]
        assert banc.visible("#acc-statut-note")
        assert banc.texte("#acc-statut-note span") == _L(p, "status_locked_self")

    def test_un_lien_edit_ouvre_la_fiche_et_nettoie_l_adresse(self, banc, decor):
        p = banc.ouvrir(f"?edit={decor['bruno']}")
        p.wait_for_function("() => !document.getElementById('acc-fiche').hidden")
        assert p.input_value("#acc-prenom") == "Bruno"
        assert p.evaluate("() => location.search") == ""

    def test_l_ancienne_route_update_get_redirige_vers_la_fiche(self, banc, decor):
        p = banc.ouvrir()
        p.goto(ORIGINE + f"/comptes/update/{decor['bruno']}")
        p.wait_for_function("() => !document.getElementById('acc-fiche').hidden")
        assert p.input_value("#acc-prenom") == "Bruno"


# ═══════════════════════════════════════════════════════════════════════════
#  LES RÔLES DANS LA FICHE
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesRoles:

    def test_les_roles_tenus_s_affichent_en_puces(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        noms = p.evaluate("""() => [...document.querySelectorAll('#acc-roles-zone .acc-puce-nom')]
            .map(e => e.textContent)""")
        assert sorted(noms) == sorted([decor["n_r1"], decor["n_r2"]])

    def test_sans_role_la_zone_le_dit(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["bruno"])
        assert banc.texte("#acc-roles-zone .acc-roles-vide") == _L(p, "roles_none")

    def test_le_selecteur_ne_propose_pas_les_roles_deja_tenus(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", decor["tag"])
        ids_ = p.evaluate("""() => [...document.querySelectorAll('#acc-ajout-liste [data-id]')]
            .map(b => +b.dataset.id)""")
        assert ids_ == [decor["r3"]]

    def test_recherche_sans_resultat_dans_le_selecteur(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", "zzz-aucun-role")
        assert banc.texte("#acc-ajout-liste") == _L(p, "roles_no_match")

    def test_ajouter_un_role_garde_le_selecteur_ouvert(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", decor["tag"])
        p.locator(f'[data-action="role-ajouter"][data-id="{decor["r3"]}"]').click()
        assert banc.visible("#acc-ajout-panneau")
        assert p.locator('#acc-ajout-liste [data-id]').count() == 0
        assert p.locator("#acc-roles-zone .acc-puce.is-ajoute").count() == 1
        assert banc.texte("#acc-pied-etat") == "1 modification"

    def test_retirer_un_role_le_barre_et_remettre_l_annule(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic(f'[data-action="role-retirer"][data-id="{decor["r1"]}"]')
        assert p.locator("#acc-roles-zone .acc-puce.is-retire").count() == 1
        assert banc.texte("#acc-pied-etat") == "1 modification"
        banc.clic(f'[data-action="role-remettre"][data-id="{decor["r1"]}"]')
        assert p.locator("#acc-roles-zone .acc-puce.is-retire").count() == 0
        assert p.is_disabled("#acc-valider")

    def test_un_ajout_retire_disparait_sans_trace(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", decor["tag"])
        banc.clic(f'[data-action="role-ajouter"][data-id="{decor["r3"]}"]')
        banc.clic(f'[data-action="role-retirer"][data-id="{decor["r3"]}"]')
        assert p.locator("#acc-roles-zone .acc-puce").count() == 2
        assert p.is_disabled("#acc-valider")

    def test_enregistrer_retire_seulement_le_role_nomme(self, app, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        banc.clic(f'[data-action="role-retirer"][data-id="{decor["r1"]}"]')
        banc.clic('[data-action="roles-ouvrir"]')
        p.fill("#acc-ajout-q", decor["tag"])
        banc.clic(f'[data-action="role-ajouter"][data-id="{decor["r3"]}"]')
        with p.expect_navigation():
            p.locator("#acc-valider").click()
        assert _roles_de(app, decor["alice"]) == sorted([decor["r2"], decor["r3"]])

    def test_un_clic_hors_du_selecteur_le_referme(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="roles-ouvrir"]')
        assert banc.visible("#acc-ajout-panneau")
        p.locator("#acc-prenom").click()
        assert not banc.visible("#acc-ajout-panneau")
        assert p.get_attribute('[data-action="roles-ouvrir"]', "aria-expanded") == "false"

    def test_echap_ferme_le_selecteur_avant_la_fiche(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        banc.clic('[data-action="roles-ouvrir"]')
        p.keyboard.press("Escape")
        assert not banc.visible("#acc-ajout-panneau")
        assert banc.visible("#acc-fiche")
        p.keyboard.press("Escape")
        assert not banc.visible("#acc-fiche")
        assert not p.evaluate("() => document.body.classList.contains('acc-modal-ouverte')")

    def test_sans_droit_rh_les_roles_sont_en_lecture_seule(self, app, ids, navigateur, decor):
        from Code.permissions import enregistrer_droits
        with app.app_context():
            enregistrer_droits({"acces_rh": {"coordinateur": False}})
        b = _banc_de(app, ids, navigateur, decor["bruno"])
        try:
            p = b.ouvrir()
            b.editer(decor["alice"])
            assert not b.visible("#acc-ajout")
            assert b.visible("#acc-roles-note")
            assert p.locator('#acc-roles-zone [data-action="role-retirer"]').count() == 0
        finally:
            b.fermer()


# ═══════════════════════════════════════════════════════════════════════════
#  FERMER, SUPPRIMER, MESSAGES
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesSuppressionEtMessages:

    def test_le_fond_ferme_la_fiche(self, banc):
        p = banc.ouvrir()
        banc.nouveau()
        p.locator("#acc-fiche .acc-modal-fond").click(position={"x": 5, "y": 5})
        assert not banc.visible("#acc-fiche")

    def test_rouvrir_en_creation_apres_une_modification_vide_la_fiche(self, banc, decor):
        p = banc.ouvrir()
        banc.editer(decor["alice"])
        p.keyboard.press("Escape")
        banc.nouveau()
        assert p.input_value("#acc-prenom") == ""
        assert p.get_attribute("#acc-form", "action") == "/comptes/create"
        assert p.locator("#acc-roles-zone .acc-puce").count() == 0

    def test_supprimer_ouvre_la_confirmation_nominative(self, banc, decor):
        p = banc.ouvrir()
        banc.ligne(decor["bruno"]).locator('[data-action="supprimer"]').dispatch_event("click")
        assert banc.visible("#acc-suppr")
        assert banc.texte("#acc-suppr-qui") == f"Bruno Yak{decor['tag']}"
        assert p.get_attribute("#acc-suppr-form", "action") == f"/comptes/delete/{decor['bruno']}"

    def test_annuler_la_suppression_ne_touche_a_rien(self, app, banc, decor):
        p = banc.ouvrir()
        banc.ligne(decor["bruno"]).locator('[data-action="supprimer"]').dispatch_event("click")
        banc.clic('#acc-suppr .acc-modal-pied [data-action="fermer-suppr"]')
        assert not banc.visible("#acc-suppr")
        assert _user(app, decor["bruno"]) is not None
        assert banc.ecritures() == []

    def test_confirmer_supprime_le_compte(self, app, banc, decor):
        p = banc.ouvrir()
        banc.ligne(decor["bruno"]).locator('[data-action="supprimer"]').dispatch_event("click")
        with p.expect_navigation():
            p.locator("#acc-suppr-form button[type=submit]").click()
        banc.toast(_L(p, "msg_deleted"))
        assert _user(app, decor["bruno"]) is None
        assert banc.ligne(decor["bruno"]).count() == 0

    def test_un_message_inconnu_s_affiche_en_erreur(self, banc):
        p = banc.ouvrir("?msg=error_forbidden_edit")
        t = banc.toast(_L(p, "msg_error"))
        assert t["err"] is True
        assert p.evaluate("() => location.search") == ""


# ═══════════════════════════════════════════════════════════════════════════
#  CE QUE CHAQUE PALIER OUVRE
# ═══════════════════════════════════════════════════════════════════════════

class TestComptesMatriceDroits:

    def test_l_admin_voit_la_matrice_complete(self, banc):
        p = banc.ouvrir()
        banc.droits_charges()
        assert banc.visible("#acc-bloc-droits")
        assert p.locator("#acc-droits tbody tr").count() == 9
        entetes = p.evaluate("""() => [...document.querySelectorAll('#acc-droits thead th')]
            .map(t => t.textContent.trim())""")
        assert entetes == [_L(p, k) for k in ("st_user", "st_champion", "st_coordinateur", "st_admin")]

    def test_la_colonne_admin_est_cochee_et_verrouillee(self, banc):
        p = banc.ouvrir()
        banc.droits_charges()
        etat = p.evaluate("""() => [...document.querySelectorAll('.acc-droit[data-palier="admin"]')]
            .map(c => [c.checked, c.disabled])""")
        assert len(etat) == 9 and all(e == [True, True] for e in etat)

    def test_les_deux_droits_qui_debordent_portent_leur_avertissement(self, banc):
        p = banc.ouvrir()
        banc.droits_charges()
        avert = p.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#acc-droits tbody tr')]
            .map(tr => [tr.querySelector('.acc-droit').dataset.droit,
                        (tr.querySelector('th em') || {}).textContent || null]))""")
        assert avert["parametres_admin"] == _L(p, "droit_parametres_admin_warn")
        assert avert["cree_cartos"] == _L(p, "droit_cree_cartos_warn")
        assert avert["propose_carto"] is None

    def test_aux_valeurs_d_origine_pas_de_bouton_revenir(self, banc):
        banc.ouvrir()
        banc.droits_charges()
        assert not banc.visible("#acc-droits-reset")

    def test_cocher_une_case_l_enregistre_et_la_marque(self, app, banc):
        p = banc.ouvrir()
        banc.droits_charges()
        p.locator('.acc-droit[data-droit="edit_carto"][data-palier="champion"]').check()
        banc.toast(_L(p, "enregistre"))
        assert _ecarts(app) == {"edit_carto": {"champion": True}}
        assert banc.visible("#acc-droits-reset")
        td = p.locator('.acc-droit[data-droit="edit_carto"][data-palier="champion"]').locator("xpath=../..")
        assert "a-change" in (td.get_attribute("class") or "")

    def test_revenir_aux_valeurs_d_origine(self, app, banc):
        from Code.permissions import enregistrer_droits
        with app.app_context():
            enregistrer_droits({"review_carto": {"user": True}})
        p = banc.ouvrir()
        banc.droits_charges()
        assert banc.visible("#acc-droits-reset")
        p.locator("#acc-droits-reset").click()
        banc.toast(_L(p, "enregistre"))
        assert _ecarts(app) == {}
        assert not banc.visible("#acc-droits-reset")
        assert not p.is_checked('.acc-droit[data-droit="review_carto"][data-palier="user"]')

    def test_un_echec_d_enregistrement_le_dit_et_relit_le_tableau(self, app, banc):
        p = banc.ouvrir()
        banc.droits_charges()
        banc.pannes["/comptes/droits"] = 500
        p.locator('.acc-droit[data-droit="propose_carto"][data-palier="user"]').check()
        t = banc.toast(_L(p, "err_save"))
        assert t["err"] is True
        assert _ecarts(app) == {}

    def test_un_coordinateur_lit_la_matrice_sans_pouvoir_l_ecrire(self, app, ids, navigateur, decor):
        b = _banc_de(app, ids, navigateur, decor["bruno"])
        try:
            p = b.ouvrir()
            b.droits_charges()
            assert p.evaluate("() => [...document.querySelectorAll('.acc-droit')].every(c => c.disabled)")
            assert _L(p, "lecture_seule") in b.texte(".acc-droits-note")
            assert not b.visible("#acc-droits-reset")
        finally:
            b.fermer()

    def test_un_simple_utilisateur_ne_voit_pas_la_matrice(self, app, ids, navigateur, decor):
        b = _banc_de(app, ids, navigateur, decor["alice"])
        try:
            p = b.ouvrir()
            p.wait_for_load_state("networkidle")
            assert not b.visible("#acc-bloc-droits")
            assert p.locator('[data-action="nouveau"]').count() == 0
            assert b.erreurs == []
        finally:
            b.fermer()

    def test_un_simple_utilisateur_modifie_sa_propre_fiche(self, app, ids, navigateur, decor):
        b = _banc_de(app, ids, navigateur, decor["alice"])
        try:
            p = b.ouvrir()
            assert b.ligne(decor["bruno"]).locator('[data-action="modifier"]').count() == 0
            b.editer(decor["alice"])
            p.fill("#acc-prenom", "Alix")
            with p.expect_navigation():
                p.locator("#acc-valider").click()
            assert _user(app, decor["alice"])["first_name"] == "Alix"
        finally:
            b.fermer()
