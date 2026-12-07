# -*- coding: utf-8 -*-
"""La page Outils, EXÉCUTÉE dans un vrai navigateur.

Jusqu'ici, aucun script de page de `static/js/` n'était exécuté par la suite —
seul l'éditeur OptiqCarto l'était (`test_173`, `test_189`). Les ~870 lignes de
`gestion_outils.js` n'étaient vérifiées que par lecture de source.

Le banc : Chromium charge `/gestion_outils/` et CHAQUE requête qu'il émet
(gabarit, CSS, JS, API) est servie par un client Flask de test dédié — donc les
vrais gabarits, le vrai JS, les vraies routes, la base de test. Rien ne sort :
les CDN (polices, Font Awesome, GSAP) reçoivent une réponse vide.

On éprouve les gestes de la page — chargement, recherche, création (y compris
dans la modale de gestion), renommage, description, usages, remplacement,
détachement partiel, suppression — et on vérifie l'EFFET EN BASE, pas
seulement l'écran.

⚠️ Données jetables marquées `T190`, nettoyées après chaque test. Le catalogue
étant COMMUN, d'autres outils peuvent exister : on vise toujours les cartes par
leur nom.
"""
import json
import uuid

import pytest

from Code.extensions import db

ORIGINE = "http://devoptiq.test"
MARQUE = "T190"

pytestmark = pytest.mark.tools


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
def navigateur():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:  # pragma: no cover
        pytest.skip("playwright absent — ce contrôle exécute du JavaScript")
    pw = sync_playwright().start()
    try:
        nav = pw.chromium.launch(args=["--no-sandbox", "--disable-gpu"])
    except Exception as exc:  # pragma: no cover
        pw.stop()
        pytest.skip("chromium indisponible (%s)" % str(exc)[:90])
    yield nav
    nav.close()
    pw.stop()


def _client_flask(app, uid, entity_id):
    """Un client NEUF : `client`/`auth_client` sont partagés en portée session."""
    from Code.models.models import User
    from Code import mot_de_passe as mdp
    with app.app_context():
        u = db.session.get(User, uid)
        mail, empreinte = u.email, mdp.empreinte_session(u)
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
        s["user_email"] = mail
        s["pwd_at"] = empreinte
        s["active_entity_id"] = entity_id
        s["lang"] = "fr"
    return c


class Banc:
    """Une page Chromium dont chaque requête est servie par Flask."""

    def __init__(self, nav, client):
        self.ctx = nav.new_context(viewport={"width": 1400, "height": 1000})
        self.page = self.ctx.new_page()
        self.client = client
        self.erreurs = []
        self.requetes = []      # (méthode, chemin, corps JSON)
        self.pannes = {}        # chemin exact -> statut forcé
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)))
        self.page.route("**/*", self._servir)

    def _servir(self, route):
        req = route.request
        if not req.url.startswith(ORIGINE):
            return route.fulfill(status=204, body="")
        chemin = req.url[len(ORIGINE):]
        corps = req.post_data_buffer
        if req.method in ("POST", "PUT", "DELETE"):
            try:
                self.requetes.append((req.method, chemin,
                                      json.loads(corps) if corps else None))
            except ValueError:
                self.requetes.append((req.method, chemin, None))
        if chemin in self.pannes:
            return route.fulfill(status=self.pannes[chemin],
                                 content_type="application/json",
                                 body=json.dumps({}))
        entetes = {k: v for k, v in req.headers.items()
                   if k.lower() in ("content-type", "accept")}
        r = self.client.open(chemin, method=req.method, data=corps,
                             headers=entetes)
        route.fulfill(status=r.status_code,
                      headers={k: v for k, v in r.headers.items()
                               if k.lower() not in ("content-length", "set-cookie")},
                      body=r.get_data())

    def ecritures(self, methode):
        """Les écritures vers l'API Outils — `/pulse/beat` n'en est pas une."""
        return [r for r in self.requetes
                if r[0] == methode and r[1].startswith("/gestion_outils/")]

    def ouvrir(self):
        self.page.goto(ORIGINE + "/gestion_outils/")
        # La fenêtre de bienvenue est décidée par le serveur pour le compte de
        # test partagé : on la masque, sans la marquer « vue » en base.
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        self.page.wait_for_selector(".tool-card, .tools-empty, .tools-error")
        return self.page

    def carte(self, nom):
        return self.page.locator(f'.tool-card[data-name="{nom.lower()}"]')

    def toast(self, contient):
        self.page.wait_for_function(
            "t => document.getElementById('toast').textContent.includes(t)",
            arg=contient)
        return self.page.inner_text("#toast")

    def fermer(self):
        self.ctx.close()


@pytest.fixture
def decor(app, ids):
    """Trois outils :
       · « Perceuse » — fichier joint, deux usages dans DEUX cartos ;
       · « Marteau »  — une description, aucun usage ;
       · « Scie »     — un usage, sert de remplaçant.
    """
    from Code.models.models import Activities, Entity, Task, Tool, task_tools
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        autre = Entity(name=f"Carto B {MARQUE} {tag}", owner_id=ids["user_id"])
        db.session.add(autre)
        db.session.flush()
        act_b = Activities(entity_id=autre.id, name=f"Activité B {MARQUE}")
        db.session.add(act_b)
        db.session.flush()
        t1 = Task(name=f"Tâche A1 {MARQUE}", activity_id=ids["activity_id"], order=91)
        t2 = Task(name=f"Tâche B1 {MARQUE}", activity_id=act_b.id, order=92)
        t3 = Task(name=f"Tâche A2 {MARQUE}", activity_id=ids["activity_id"], order=93)
        perceuse = Tool(name=f"Perceuse {MARQUE} {tag}", entity_id=ids["entity_id"],
                        file_path="/static/docs/notice_perceuse.pdf")
        marteau = Tool(name=f"Marteau {MARQUE} {tag}", entity_id=ids["entity_id"],
                       description="Frappe les clous")
        scie = Tool(name=f"Scie {MARQUE} {tag}", entity_id=ids["entity_id"])
        db.session.add_all([t1, t2, t3, perceuse, marteau, scie])
        db.session.flush()
        db.session.execute(task_tools.insert(), [
            {"task_id": t1.id, "tool_id": perceuse.id},
            {"task_id": t2.id, "tool_id": perceuse.id},
            {"task_id": t3.id, "tool_id": scie.id},
        ])
        db.session.commit()
        d = {"tag": tag, "entite_b": autre.id, "act_b": act_b.id,
             "t1": t1.id, "t2": t2.id, "t3": t3.id,
             "perceuse": perceuse.id, "marteau": marteau.id, "scie": scie.id,
             "n_perceuse": perceuse.name, "n_marteau": marteau.name,
             "n_scie": scie.name}
    yield d
    with app.app_context():
        db.session.rollback()
        db.session.execute(task_tools.delete().where(
            task_tools.c.task_id.in_([d["t1"], d["t2"], d["t3"]])))
        for t in Tool.query.filter(Tool.name.like(f"%{MARQUE}%")).all():
            db.session.execute(task_tools.delete().where(task_tools.c.tool_id == t.id))
            db.session.delete(t)
        for modele, oid in ((Task, d["t1"]), (Task, d["t2"]), (Task, d["t3"]),
                            (Activities, d["act_b"]), (Entity, d["entite_b"])):
            obj = db.session.get(modele, oid)
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()


@pytest.fixture
def banc(app, ids, navigateur, decor):
    b = Banc(navigateur, _client_flask(app, ids["user_id"], ids["entity_id"]))
    yield b
    b.fermer()


def _outil(app, oid):
    from Code.models.models import Tool
    with app.app_context():
        db.session.expire_all()
        t = db.session.get(Tool, oid)
        return None if t is None else {"name": t.name, "description": t.description,
                                       "file_path": t.file_path}


def _taches_de(app, oid):
    from Code.models.models import task_tools
    with app.app_context():
        return sorted(r[0] for r in db.session.query(task_tools.c.task_id)
                      .filter(task_tools.c.tool_id == oid).all())


# ═══════════════════════════════════════════════════════════════════════════
#  1 · CHARGEMENT ET RENDU
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsRendu:

    def test_la_page_se_charge_sans_erreur_javascript(self, banc):
        banc.ouvrir()
        assert banc.erreurs == []

    def test_le_compteur_du_bandeau_dit_le_nombre_d_outils(self, app, banc):
        from Code.models.models import Tool
        page = banc.ouvrir()
        with app.app_context():
            n = Tool.query.count()
        assert page.inner_text("#toolsCount .stat-val") == str(n)
        assert page.locator(".tool-card").count() == n

    def test_une_carte_par_outil_avec_son_nom(self, banc, decor):
        banc.ouvrir()
        for cle in ("n_perceuse", "n_marteau", "n_scie"):
            carte = banc.carte(decor[cle])
            assert carte.count() == 1
            assert carte.locator(".tool-card__name").inner_text() == decor[cle]

    def test_le_fichier_joint_est_un_lien_vers_serve_file(self, banc, decor):
        banc.ouvrir()
        lien = banc.carte(decor["n_perceuse"]).locator("a.tool-card__file-link")
        assert lien.count() == 1
        assert lien.get_attribute("href") == (
            "/utils/serve-file?path=%2Fstatic%2Fdocs%2Fnotice_perceuse.pdf")
        assert lien.locator(".tool-card__file-name").inner_text() == "notice_perceuse.pdf"

    def test_sans_fichier_la_carte_propose_de_joindre(self, banc, decor):
        banc.ouvrir()
        carte = banc.carte(decor["n_marteau"])
        assert carte.locator("a.tool-card__file-link").count() == 0
        assert carte.locator(".tool-add-file-btn").count() == 1

    def test_le_badge_compte_les_USAGES(self, banc, decor):
        """⚠️ RÉÉCRIT : un outil appartient de nouveau à SA carto, donc la
        pastille ne compte plus de cartos — il n'y en a qu'une. Ce qu'elle
        dit, et qui ne bouge pas : combien de tâches l'emploient."""
        banc.ouvrir()
        meta = banc.carte(decor["n_perceuse"]).locator(".tool-card__meta")
        badges = meta.locator(".badge")
        assert badges.count() == 1
        assert badges.nth(0).inner_text().strip().startswith("2 ")
        assert "badge-brown" in badges.nth(0).get_attribute("class")

    def test_sans_usage_badge_gris(self, banc, decor):
        banc.ouvrir()
        meta = banc.carte(decor["n_marteau"]).locator(".tool-card__meta")
        assert meta.locator(".badge").count() == 1
        assert "badge-gray" in meta.locator(".badge").get_attribute("class")
        assert meta.inner_text().strip().startswith("0 ")

    def test_description_absente_affiche_le_texte_d_attente(self, banc, decor):
        banc.ouvrir()
        desc = banc.carte(decor["n_scie"]).locator(".tool-card__desc span")
        assert "placeholder" in desc.get_attribute("class")
        presente = banc.carte(decor["n_marteau"]).locator(".tool-card__desc span")
        assert presente.inner_text() == "Frappe les clous"

    def test_un_nom_html_est_echappe_pas_interprete(self, app, banc, decor):
        from Code.models.models import Tool
        with app.app_context():
            db.session.get(Tool, decor["scie"]).name = f"<b>Scie</b> {MARQUE} {decor['tag']}"
            db.session.commit()
        banc.ouvrir()
        carte = banc.page.locator(".tool-card", has_text=f"<b>Scie</b> {MARQUE}")
        assert carte.locator(".tool-card__name b").count() == 0
        assert carte.locator(".tool-card__name").inner_text().startswith("<b>Scie</b>")

    def test_un_echec_de_chargement_affiche_l_erreur(self, banc):
        banc.pannes["/gestion_outils/api/tools"] = 500
        page = banc.ouvrir()
        assert page.locator(".tools-error").count() == 1
        assert page.locator(".tool-card").count() == 0


class TestGestionOutilsLectureSeule:

    def test_un_outil_d_une_AUTRE_carto_n_apparait_PAS(self, app, banc, decor, ids):
        """⚠️⚠️ RÉÉCRIT : ce cas gardait « un compte sans le droit
        `gere_outils` est en lecture seule ». Ce droit est parti avec la mise
        en commun des outils, et il n'y a rien à réécrire dessus qui ne soit
        inventé. Mais la mise en commun avait une INVERSE, et c'est elle
        qu'on vient de rétablir : **la page est cadrée sur la carto ACTIVE**.
        C'est la garantie exacte de ce changement, et elle vaut d'être tenue
        — sans elle, rien ne dirait que le catalogue a cessé d'être celui de
        l'entreprise entière.
        """
        from Code.models.models import Tool
        tag = uuid.uuid4().hex[:6]
        nom = f"Étau {MARQUE} {tag}"
        with app.app_context():
            ailleurs = Tool(name=nom, entity_id=decor["entite_b"])
            db.session.add(ailleurs)
            db.session.commit()
            oid = ailleurs.id
        try:
            page = banc.ouvrir()
            assert banc.carte(decor["n_marteau"]).count() == 1
            assert page.locator(f'.tool-card[data-name="{nom.lower()}"]').count() == 0
        finally:
            with app.app_context():
                db.session.rollback()
                o = db.session.get(Tool, oid)
                if o is not None:
                    db.session.delete(o)
                db.session.commit()

    def test_les_boutons_de_la_carte_sont_offerts(self, banc, decor):
        banc.ouvrir()
        carte = banc.carte(decor["n_marteau"])
        assert carte.locator('[data-edit="name"]').count() == 1
        assert carte.locator('[data-action="manage"]').count() == 1
        assert carte.locator('[data-edit="description"]').count() == 1


# ═══════════════════════════════════════════════════════════════════════════
#  2 · RECHERCHE
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsRecherche:

    def test_filtre_par_nom(self, banc, decor):
        page = banc.ouvrir()
        page.fill("#toolSearch", f"perceuse {MARQUE} {decor['tag']}")
        assert banc.carte(decor["n_perceuse"]).is_visible()
        assert not banc.carte(decor["n_marteau"]).is_visible()
        assert page.locator(".tool-card:visible").count() == 1

    def test_filtre_par_description(self, banc, decor):
        page = banc.ouvrir()
        page.fill("#toolSearch", "FRAPPE LES")
        assert banc.carte(decor["n_marteau"]).is_visible()
        assert not banc.carte(decor["n_perceuse"]).is_visible()

    def test_le_compteur_de_recherche_dit_visibles_sur_total(self, banc, decor):
        page = banc.ouvrir()
        total = page.locator(".tool-card").count()
        page.fill("#toolSearch", f"{MARQUE} {decor['tag']}")
        assert page.is_visible("#searchCount")
        assert page.inner_text("#searchCount").startswith(f"3 / {total} ")

    def test_effacer_la_recherche_reaffiche_tout(self, banc, decor):
        page = banc.ouvrir()
        page.fill("#toolSearch", "zzz-introuvable")
        assert page.locator(".tool-card:visible").count() == 0
        assert page.is_visible("#searchClear")
        page.click("#searchClear")
        assert page.input_value("#toolSearch") == ""
        assert page.locator(".tool-card:visible").count() == page.locator(".tool-card").count()
        assert not page.is_visible("#searchClear")
        assert not page.is_visible("#searchCount")


# ═══════════════════════════════════════════════════════════════════════════
#  3 · CRÉATION
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsCreation:

    def test_le_bouton_deplie_et_le_chevron_replie_le_formulaire(self, banc):
        page = banc.ouvrir()
        page.click("#create-toggle-btn")
        assert "expanded" in page.get_attribute("#createSection", "class")
        page.click("#create-collapse-btn")
        assert "expanded" not in page.get_attribute("#createSection", "class")

    def test_nom_vide_avertit_sans_rien_envoyer(self, banc):
        page = banc.ouvrir()
        page.click("#create-toggle-btn")
        page.fill("#newToolName", "   ")
        page.click("#createToolBtn")
        banc.toast("")
        page.wait_for_function("document.getElementById('toast').className.includes('warn')")
        assert not banc.ecritures("POST")

    def test_creer_ajoute_l_outil_en_base_et_a_l_ecran(self, app, banc, decor):
        from Code.models.models import Tool
        nom = f"Niveau {MARQUE} {decor['tag']}"
        page = banc.ouvrir()
        page.click("#create-toggle-btn")
        page.fill("#newToolName", nom)
        page.fill("#newToolDesc", "Bulle à air")
        page.click("#createToolBtn")
        banc.carte(nom).wait_for()
        with app.app_context():
            t = Tool.query.filter_by(name=nom).one()
            assert t.description == "Bulle à air"
            assert t.file_path is None
        assert page.input_value("#newToolName") == ""
        assert page.input_value("#newToolDesc") == ""
        assert "expanded" not in page.get_attribute("#createSection", "class")
        assert page.is_enabled("#createToolBtn")

    def test_entree_dans_le_nom_cree_aussi(self, app, banc, decor):
        nom = f"Pince {MARQUE} {decor['tag']}"
        page = banc.ouvrir()
        page.click("#create-toggle-btn")
        page.fill("#newToolName", nom)
        page.press("#newToolName", "Enter")
        banc.carte(nom).wait_for()
        assert ("POST", "/gestion_outils/api/tools",
                {"name": nom, "description": "", "file_path": None}) in banc.requetes

    def test_un_nom_deja_pris_affiche_le_refus_du_serveur(self, app, banc, decor):
        from Code.models.models import Tool
        from Code.translations import t
        page = banc.ouvrir()
        avant = page.locator(".tool-card").count()
        page.click("#create-toggle-btn")
        page.fill("#newToolName", decor["n_marteau"].upper())
        page.click("#createToolBtn")
        with app.app_context():
            attendu = t("tools.err_nom_pris", "fr")
        banc.toast(attendu)
        assert "error" in page.get_attribute("#toast", "class")
        assert page.locator(".tool-card").count() == avant
        # Le formulaire garde la saisie : on corrige au lieu de retaper.
        assert page.input_value("#newToolName") == decor["n_marteau"].upper()
        with app.app_context():
            assert Tool.query.filter(Tool.name.ilike(decor["n_marteau"])).count() == 1


# ═══════════════════════════════════════════════════════════════════════════
#  4 · ÉDITION (nom, description, fichier)
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsEdition:

    def test_la_modale_s_ouvre_preremplie(self, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        assert page.is_visible("#editModal")
        assert page.get_attribute("#editModal", "aria-hidden") == "false"
        assert page.input_value("#editInput") == decor["n_marteau"]

    def test_renommer_ecrit_en_base_et_met_la_carte_a_jour(self, app, banc, decor):
        nouveau = f"Maillet {MARQUE} {decor['tag']}"
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        page.fill("#editInput", nouveau)
        page.click("#saveEditBtn")
        banc.carte(nouveau).wait_for()
        assert not page.is_visible("#editModal")
        assert _outil(app, decor["marteau"])["name"] == nouveau
        assert banc.carte(decor["n_marteau"]).count() == 0

    def test_entree_dans_la_modale_enregistre(self, app, banc, decor):
        nouveau = f"Masse {MARQUE} {decor['tag']}"
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        page.fill("#editInput", nouveau)
        page.press("#editInput", "Enter")
        banc.carte(nouveau).wait_for()
        assert _outil(app, decor["marteau"])["name"] == nouveau

    def test_renommer_a_vide_avertit_et_ne_touche_a_rien(self, app, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        page.fill("#editInput", "  ")
        page.click("#saveEditBtn")
        page.wait_for_function("document.getElementById('toast').className.includes('warn')")
        assert page.is_visible("#editModal")
        assert not banc.ecritures("PUT")
        assert _outil(app, decor["marteau"])["name"] == decor["n_marteau"]

    def test_renommer_vers_un_nom_pris_garde_la_modale_ouverte(self, app, banc, decor):
        from Code.translations import t
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        page.fill("#editInput", decor["n_scie"])
        page.click("#saveEditBtn")
        with app.app_context():
            banc.toast(t("tools.err_nom_pris_autre", "fr"))
        assert page.is_visible("#editModal")
        assert _outil(app, decor["marteau"])["name"] == decor["n_marteau"]

    def test_changer_la_description_CONSERVE_le_fichier_joint(self, app, banc, decor):
        """La modale renvoie toujours `file_path` lu dans le sélecteur : s'il
        était vide à l'ouverture, modifier la description effacerait le
        fichier. On vérifie qu'il est bien pré-rempli et renvoyé tel quel."""
        page = banc.ouvrir()
        banc.carte(decor["n_perceuse"]).locator('[data-edit="description"]').click()
        assert page.input_value("#editFilePathInput") == "/static/docs/notice_perceuse.pdf"
        page.fill("#editInput", "Percussion 18 V")
        page.click("#saveEditBtn")
        page.wait_for_selector("#editModal.hidden", state="attached")
        banc.carte(decor["n_perceuse"]).locator(".tool-card__desc", has_text="Percussion 18 V").wait_for()
        o = _outil(app, decor["perceuse"])
        assert o["description"] == "Percussion 18 V"
        assert o["file_path"] == "/static/docs/notice_perceuse.pdf"

    def test_vider_la_description_l_efface_en_base(self, app, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="description"]').click()
        page.fill("#editInput", "")
        page.click("#saveEditBtn")
        banc.carte(decor["n_marteau"]).locator(".tool-card__desc .placeholder").wait_for()
        assert _outil(app, decor["marteau"])["description"] is None

    def test_le_mode_fichier_masque_le_champ_texte(self, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_perceuse"]).locator('[data-edit="file_path"]').click()
        assert page.is_visible("#editFilePathField")
        assert not page.is_visible("#editInput")
        assert page.inner_text("#editToolPicker .fp-fname") != ""

    def test_retirer_le_fichier_puis_enregistrer_le_detache(self, app, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_perceuse"]).locator('[data-edit="file_path"]').click()
        page.click("#editToolPicker .fp-clear")
        page.click("#saveEditBtn")
        banc.carte(decor["n_perceuse"]).locator(".tool-add-file-btn").wait_for()
        assert _outil(app, decor["perceuse"])["file_path"] is None
        put = banc.ecritures("PUT")
        assert put[-1][2] == {"file_path": None}

    def test_annuler_restaure_le_champ_texte_pour_la_suite(self, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_perceuse"]).locator('[data-edit="file_path"]').click()
        page.click("#cancelEditBtn2")
        assert not page.is_visible("#editModal")
        assert not page.is_visible("#editFilePathField")
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        assert page.is_visible("#editInput")

    def test_echap_ferme_la_modale(self, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-edit="name"]').click()
        page.keyboard.press("Escape")
        assert not page.is_visible("#editModal")
        assert not banc.ecritures("PUT")


# ═══════════════════════════════════════════════════════════════════════════
#  5 · USAGES (vue seule)
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsUsages:

    def test_les_usages_nomment_activite_et_tache(self, banc, decor, ids):
        """⚠️ RÉÉCRIT : la carto ne se nomme plus — un outil n'en a qu'une.
        Ce qui reste, et qui est l'objet de la fenêtre : OÙ l'outil sert,
        activité par activité et tâche par tâche."""
        page = banc.ouvrir()
        banc.carte(decor["n_perceuse"]).locator('[data-action="see-usage"]').click()
        page.wait_for_selector("#usageModalBody .usage-ul li")
        lignes = page.locator("#usageModalBody li")
        assert lignes.count() == 2
        texte = page.inner_text("#usageModalBody")
        assert f"Tâche A1 {MARQUE}" in texte and f"Tâche B1 {MARQUE}" in texte
        assert f"Activité B {MARQUE}" in texte

    def test_sans_usage_la_modale_le_dit(self, banc, decor):
        page = banc.ouvrir()
        banc.carte(decor["n_marteau"]).locator('[data-action="see-usage"]').click()
        page.wait_for_selector("#usageModalBody .empty-soft")
        assert page.locator("#usageModalBody li").count() == 0

    def test_echec_du_chargement_des_usages(self, banc, decor):
        page = banc.ouvrir()
        banc.pannes[f"/gestion_outils/api/tools/{decor['perceuse']}/usages"] = 500
        # Réponse 500 au corps `{}` : la liste est vide, sans planter.
        banc.carte(decor["n_perceuse"]).locator('[data-action="see-usage"]').click()
        page.wait_for_selector("#usageModalBody .empty-soft")
        assert banc.erreurs == []

    def test_les_deux_boutons_ferment(self, banc, decor):
        page = banc.ouvrir()
        for bouton in ("#closeUsageModal", "#closeUsageModal2"):
            banc.carte(decor["n_marteau"]).locator('[data-action="see-usage"]').click()
            assert page.is_visible("#usageModal")
            page.click(bouton)
            assert not page.is_visible("#usageModal")


# ═══════════════════════════════════════════════════════════════════════════
#  6 · GESTION : supprimer, détacher, remplacer
# ═══════════════════════════════════════════════════════════════════════════

def _gerer(banc, nom, ouvrir=True):
    if ouvrir:
        banc.ouvrir()
    banc.carte(nom).locator('[data-action="manage"]').click()
    banc.page.wait_for_selector("#manageModalBody .manage-section")
    return banc.page


class TestGestionOutilsGestion:

    def test_sans_usage_supprimer_est_offert_et_supprime(self, app, banc, decor):
        page = _gerer(banc, decor["n_marteau"])
        assert page.locator("#manageModalBody .chk-no-usage").count() == 1
        assert page.locator("#previewReplaceBtn").count() == 0
        assert page.is_enabled("#deleteSelBtn")
        page.click("#deleteSelBtn")
        banc.carte(decor["n_marteau"]).wait_for(state="detached")
        assert _outil(app, decor["marteau"]) is None
        assert not page.is_visible("#manageModal")
        assert ("DELETE", f"/gestion_outils/api/tools/{decor['marteau']}?force_detach=true",
                None) in banc.requetes

    def test_avec_usages_les_actions_attendent_une_selection(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        assert page.locator(".task-check").count() == 2
        assert page.locator(".task-check:checked").count() == 0
        assert page.is_disabled("#deleteSelBtn")
        assert page.is_disabled("#previewReplaceBtn")

    def test_cocher_une_tache_active_detacher_et_marque_l_element(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.locator(f'.task-check[value="{decor["t1"]}"]').check()
        assert page.is_enabled("#deleteSelBtn")
        assert page.is_disabled("#previewReplaceBtn")   # pas encore de remplaçant
        assert page.inner_text("#usageSelCount").startswith("1 / 2")
        item = page.locator(f'.usage-item[data-task-id="{decor["t1"]}"]')
        assert "usage-item--selected" in item.get_attribute("class")
        assert page.evaluate("document.getElementById('selectAllTasks').indeterminate")

    def test_tout_cocher_coche_et_decoche_tout(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.check("#selectAllTasks")
        assert page.locator(".task-check:checked").count() == 2
        assert page.inner_text("#usageSelCount").startswith("2 / 2")
        page.uncheck("#selectAllTasks")
        assert page.locator(".task-check:checked").count() == 0
        assert page.is_disabled("#deleteSelBtn")

    def test_cocher_chaque_tache_coche_tout_cocher(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        for cb in page.locator(".task-check").all():
            cb.check()
        assert page.is_checked("#selectAllTasks")
        assert not page.evaluate("document.getElementById('selectAllTasks').indeterminate")

    def test_detacher_UNE_tache_garde_l_outil_et_l_autre_usage(self, app, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.locator(f'.task-check[value="{decor["t1"]}"]').check()
        page.click("#deleteSelBtn")
        banc.toast("Detached from 1")
        assert _outil(app, decor["perceuse"]) is not None
        assert _taches_de(app, decor["perceuse"]) == [decor["t2"]]
        assert ("DELETE", f"/gestion_outils/api/tools/{decor['perceuse']}",
                {"task_ids": [decor["t1"]]}) in banc.requetes

    def test_detacher_TOUT_supprime_l_outil(self, app, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.check("#selectAllTasks")
        page.click("#deleteSelBtn")
        banc.carte(decor["n_perceuse"]).wait_for(state="detached")
        assert _outil(app, decor["perceuse"]) is None
        assert _taches_de(app, decor["perceuse"]) == []

    def test_le_remplacant_ne_propose_pas_l_outil_lui_meme(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        valeurs = page.eval_on_selector_all("#replacementSelectNew option",
                                            "os => os.map(o => o.value)")
        assert str(decor["perceuse"]) not in valeurs
        assert str(decor["scie"]) in valeurs

    def test_choisir_un_remplacant_montre_l_apercu(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        assert not page.is_visible("#replace-preview")
        page.select_option("#replacementSelectNew", str(decor["scie"]))
        assert page.is_visible("#replace-preview")
        assert page.inner_text("#replace-preview .preview-src") == decor["n_perceuse"]
        assert page.inner_text("#replace-preview .preview-dst") == decor["n_scie"]
        page.select_option("#replacementSelectNew", "")
        assert not page.is_visible("#replace-preview")

    def test_remplacer_une_seule_tache_en_base(self, app, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.locator(f'.task-check[value="{decor["t2"]}"]').check()
        page.select_option("#replacementSelectNew", str(decor["scie"]))
        assert page.is_enabled("#previewReplaceBtn")
        page.click("#previewReplaceBtn")
        assert page.locator("#manageModalBody .usage-ul li").count() == 1
        assert "1 usage(s) out of 2" in page.inner_text("#manageModalBody .modal-hint")
        page.click("#confirmReplaceBtn")
        banc.toast("Replacement done (1")
        assert _taches_de(app, decor["perceuse"]) == [decor["t1"]]
        assert _taches_de(app, decor["scie"]) == sorted([decor["t2"], decor["t3"]])
        assert not page.is_visible("#manageModal")

    def test_la_confirmation_de_tout_remplacer_le_dit(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.check("#selectAllTasks")
        page.select_option("#replacementSelectNew", str(decor["scie"]))
        page.click("#previewReplaceBtn")
        assert "All usages (2)" in page.inner_text("#manageModalBody .modal-hint")

    def test_retour_depuis_la_confirmation_revient_a_l_etape_1(self, app, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.check("#selectAllTasks")
        page.select_option("#replacementSelectNew", str(decor["scie"]))
        page.click("#previewReplaceBtn")
        page.click("#backStep1Btn")
        assert page.locator(".task-check").count() == 2
        assert page.locator("#replacementSelectNew").count() == 1
        assert _taches_de(app, decor["perceuse"]) == sorted([decor["t1"], decor["t2"]])

    def test_creer_un_outil_depuis_la_modale_l_ajoute_aux_remplacants(
            self, app, banc, decor):
        from Code.models.models import Tool
        nom = f"Visseuse {MARQUE} {decor['tag']}"
        page = _gerer(banc, decor["n_perceuse"])
        page.fill("#modalNewToolName", nom)
        page.fill("#modalNewToolDesc", "Sans fil")
        page.click("#modalCreateToolBtn")
        banc.toast(nom)
        with app.app_context():
            t = Tool.query.filter_by(name=nom).one()
            assert t.description == "Sans fil"
            nid = t.id
        option = page.locator(f'#replacementSelectNew option[value="{nid}"]')
        assert option.inner_text() == nom
        assert page.input_value("#modalNewToolName") == ""

    def test_le_nom_cree_dans_la_modale_n_est_pas_double_echappe(
            self, app, banc, decor):
        """⚠️ `textContent` n'interprète pas le HTML : y passer un texte déjà
        échappé affichait « R&amp;D » dans la liste des remplaçants."""
        nom = f"R&D <{MARQUE}> {decor['tag']}"
        page = _gerer(banc, decor["n_perceuse"])
        page.fill("#modalNewToolName", nom)
        page.click("#modalCreateToolBtn")
        banc.toast("created")
        options = page.eval_on_selector_all(
            "#replacementSelectNew option", "os => os.map(o => o.textContent)")
        assert nom in options

    def test_creer_dans_la_modale_sans_nom_avertit(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.press("#modalNewToolName", "Enter")
        page.wait_for_function("document.getElementById('toast').className.includes('warn')")
        assert not banc.ecritures("POST")

    def test_annuler_et_echap_ferment_la_gestion(self, banc, decor):
        page = _gerer(banc, decor["n_perceuse"])
        page.click("#cancelManageBtn")
        assert not page.is_visible("#manageModal")
        _gerer(banc, decor["n_perceuse"], ouvrir=False)
        page.keyboard.press("Escape")
        assert not page.is_visible("#manageModal")
        assert not banc.ecritures("DELETE")

    def test_un_refus_serveur_a_la_suppression_est_affiche(self, app, banc, decor):
        page = _gerer(banc, decor["n_marteau"])
        banc.pannes[f"/gestion_outils/api/tools/{decor['marteau']}?force_detach=true"] = 403
        page.click("#deleteSelBtn")
        page.wait_for_function("document.getElementById('toast').className.includes('error')")
        assert page.is_visible("#manageModal")
        assert _outil(app, decor["marteau"]) is not None


# ═══════════════════════════════════════════════════════════════════════════
#  7 · LE CONTRAT `file_path` DU PUT (sans navigateur)
# ═══════════════════════════════════════════════════════════════════════════

class TestGestionOutilsContratFichier:
    """La page Outils envoie `file_path: null` pour retirer le fichier ; la
    fiche tâche (`tasks.js`) envoie `""`. Les deux doivent détacher, et une
    clé ABSENTE ne doit rien toucher."""

    @pytest.fixture
    def outil(self, app, ids):
        from Code.models.models import Tool
        with app.app_context():
            t = Tool(name=f"Contrat {MARQUE} {uuid.uuid4().hex[:6]}",
                     entity_id=ids["entity_id"], file_path="/utils/file/1")
            db.session.add(t)
            db.session.commit()
            oid = t.id
        yield oid
        with app.app_context():
            db.session.rollback()
            obj = db.session.get(Tool, oid)
            if obj is not None:
                db.session.delete(obj)
            db.session.commit()

    @pytest.mark.parametrize("valeur", [None, "", "   "])
    def test_null_ou_vide_detache_le_fichier(self, app, ids, outil, valeur):
        c = _client_flask(app, ids["user_id"], ids["entity_id"])
        r = c.put(f"/gestion_outils/api/tools/{outil}", json={"file_path": valeur})
        assert r.status_code == 200
        assert r.get_json()["file_path"] is None
        assert _outil(app, outil)["file_path"] is None

    def test_cle_absente_garde_le_fichier(self, app, ids, outil):
        c = _client_flask(app, ids["user_id"], ids["entity_id"])
        r = c.put(f"/gestion_outils/api/tools/{outil}", json={"description": "x"})
        assert r.status_code == 200
        assert _outil(app, outil)["file_path"] == "/utils/file/1"

    def test_un_chemin_est_nettoye_de_ses_espaces(self, app, ids, outil):
        c = _client_flask(app, ids["user_id"], ids["entity_id"])
        c.put(f"/gestion_outils/api/tools/{outil}", json={"file_path": "  /utils/file/9 "})
        assert _outil(app, outil)["file_path"] == "/utils/file/9"
