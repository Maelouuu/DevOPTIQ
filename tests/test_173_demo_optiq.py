# -*- coding: utf-8 -*-
"""DEMO OPTIQ — la quatrième instance, sur une base NUE.

Trois pièces la font exister, et aucune ne passe par une route de l'app :

  * `.github/workflows/deploy-demo.yml` — le seul chemin vers `devoptiq-demo` ;
  * `tools/db/seed_demo_optiq.sql` — les DEUX comptes administrateurs ;
  * `hub/inventaire.py` (+ `hub/static/hub.css`) — la carte du hub.

Les promesses vérifiées ici sont celles du commit qui l'a créée : le workflow
refuse sans ses deux secrets AVANT le build (un DATABASE_URL vide retombe sur
un SQLite éphémère sans aucun signal), n'expose jamais `/testpanel`, ne pose
pas ADMIN_EMAIL ; le semis refuse une base qui porte déjà des données et ses
empreintes ouvrent bien la porte de l'application avec le mot de passe que le
fichier annonce — une première rédaction s'était trompée de mot de passe, et
la démo en avait payé le prix.
"""
import io
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(RACINE, ".github", "workflows", "deploy-demo.yml")
SEMIS = os.path.join(RACINE, "tools", "db", "seed_demo_optiq.sql")
INVENTAIRE = os.path.join(RACINE, "hub", "inventaire.py")
HUB_CSS = os.path.join(RACINE, "hub", "static", "hub.css")

# Mêmes raisons que test_72 : `.github/`, `tools/` et `hub/` sont exclus de
# l'image applicative. Le contrôle vit là où ces fichiers se rédigent.
sans_source = pytest.mark.skipif(
    not all(os.path.exists(p) for p in (WORKFLOW, SEMIS, INVENTAIRE, HUB_CSS)),
    reason="sources de la démo absentes (image bytecode-only)")

COMPTES = ("mael.pierre.girardin@icloud.com", "h.grandjean@afdec.fr")
MOT_DE_PASSE_ANNONCE = "testtest"


def _lire(chemin):
    with io.open(chemin, encoding="utf-8") as f:
        return f.read()


def _sans_commentaires_yaml(src):
    """Un contrôle qui cherche une chaîne s'attrape sur le commentaire qui
    l'explique — deploy-demo.yml NOMME justement ce qu'il ne fait pas."""
    return "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))


def _sans_commentaires_sql(src):
    return re.sub(r"--[^\n]*", "", src)


def _etapes(src):
    """Les noms des étapes, dans l'ordre du fichier."""
    return re.findall(r"^\s+- name:\s*(.+)$", src, re.M)


def _inventaire():
    espace = {}
    exec(compile(_lire(INVENTAIRE), INVENTAIRE, "exec"), espace)
    return espace


def _empreintes():
    return dict(re.findall(r"(h_\w+)\s+text\s*:=\s*'([^']+)'", _lire(SEMIS)))


# ── Le workflow ───────────────────────────────────────────────────────────
@sans_source
class TestLeWorkflowDeLaDemo:

    def test_il_ne_se_declenche_que_sur_demo_optiq(self):
        src = _sans_commentaires_yaml(_lire(WORKFLOW))
        assert re.search(r"push:\s*\n\s+branches:\s*\[demo-optiq\]", src)
        assert not re.search(r"branches:\s*\[[^\]]*\b(staging|main|nouveau-point)\b", src)

    def test_il_vise_le_service_devoptiq_demo(self):
        src = _lire(WORKFLOW)
        assert re.search(r"^\s+SERVICE:\s*devoptiq-demo\s*$", src, re.M)
        assert "gcloud run deploy ${{ env.SERVICE }}" in src

    def test_le_controle_des_secrets_vient_AVANT_le_build(self):
        """Sans quoi l'image est construite et poussée pour rien, ou pire :
        l'instance se déploie sur un SQLite éphémère sans aucun signal."""
        etapes = _etapes(_lire(WORKFLOW))
        controle = next(i for i, n in enumerate(etapes) if "secrets de la démo" in n)
        build = next(i for i, n in enumerate(etapes) if n.startswith("Build Docker"))
        deploy = next(i for i, n in enumerate(etapes) if n.startswith("Deploy to Cloud Run"))
        assert controle < build < deploy

    @pytest.mark.parametrize("secret", ["DEMO_DATABASE_URL", "DEMO_SECRET_KEY"])
    def test_chaque_secret_est_teste_non_vide_et_fait_echouer(self, secret):
        src = _lire(WORKFLOW)
        bloc = src.split("Vérifier les secrets de la démo", 1)[1].split("- name:", 1)[0]
        assert 'test -n "$%s"' % secret in bloc
        assert "secrets.%s" % secret in bloc
        assert "exit 1" in bloc

    def test_le_service_recoit_SA_base_et_SA_cle(self):
        src = _lire(WORKFLOW)
        assert '"DATABASE_URL=${{ secrets.DEMO_DATABASE_URL }}"' in src
        assert '"SECRET_KEY=${{ secrets.DEMO_SECRET_KEY }}"' in src
        # ⚠️ Les trois autres bases vivent sur le même endpoint Neon.
        for autre in ("STAGING_DATABASE_URL", "PROD_DATABASE_URL", "PILOT_DATABASE_URL"):
            assert autre not in src

    def test_le_panel_de_tests_n_est_jamais_expose(self):
        """`/testpanel` n'a aucune authentification."""
        src = _sans_commentaires_yaml(_lire(WORKFLOW))
        assert "WITH_TESTS" not in src
        assert "TESTPANEL_ENABLED" not in src

    def test_aucun_compte_bootstrap_n_est_pose(self):
        """Le bootstrap n'en créerait qu'UN, « Admin OptiqFluent »."""
        src = _sans_commentaires_yaml(_lire(WORKFLOW))
        assert "ADMIN_EMAIL" not in src
        assert "ADMIN_PASSWORD" not in src

    def test_profil_de_l_officielle_et_pas_de_staging(self):
        src = _sans_commentaires_yaml(_lire(WORKFLOW))
        assert "--memory 2Gi" in src
        assert "--timeout 120" in src
        assert "--no-cpu-throttling" not in src

    def test_licence_desactivee_et_prompts_chiffres(self):
        src = _lire(WORKFLOW)
        assert '"REQUIRE_LICENSE=0"' in src
        assert "tools/prompts/encrypt_prompts.py" in src
        assert os.path.exists(os.path.join(RACINE, "tools", "prompts", "encrypt_prompts.py"))

    def test_les_deploiements_ne_se_chevauchent_pas(self):
        src = _lire(WORKFLOW)
        assert re.search(r"concurrency:\s*\n\s+group:\s*deploy-demo\s*\n\s+cancel-in-progress:\s*false", src)


# ── Le semis ──────────────────────────────────────────────────────────────
@sans_source
class TestLeSemisDeLaDemo:

    def test_il_porte_exactement_deux_empreintes(self):
        assert set(_empreintes()) == {"h_mael", "h_hubert"}

    def test_les_empreintes_sont_au_standard_de_l_app(self):
        """Celles d'un generate_password_hash nu (scrypt) dépassent les
        anciennes colonnes, et seraient re-hachées au premier login."""
        from Code.security import PASSWORD_HASH_METHOD, needs_rehash
        for nom, h in _empreintes().items():
            assert h.startswith(PASSWORD_HASH_METHOD + "$"), nom
            assert not needs_rehash(h), nom

    def test_chaque_empreinte_a_son_propre_sel(self):
        sels = [h.split("$")[1] for h in _empreintes().values()]
        assert len(set(sels)) == len(sels)

    def test_le_mot_de_passe_annonce_est_le_bon(self):
        """La régression d'origine : un semis juste, une doc fausse."""
        from Code.security import verify_password
        src = _lire(SEMIS)
        assert "`%s` pour les deux" % MOT_DE_PASSE_ANNONCE in src
        for nom, h in _empreintes().items():
            assert verify_password(h, MOT_DE_PASSE_ANNONCE), nom
            assert not verify_password(h, MOT_DE_PASSE_ANNONCE + "!"), nom

    def test_le_garde_fou_refuse_une_base_qui_porte_des_donnees(self):
        src = _sans_commentaires_sql(_lire(SEMIS))
        bloc = src.split("DO $$", 1)[1]
        garde = re.search(
            r"IF\s+n_entites\s*>\s*0\s+OR\s+n_activites\s*>\s*0\s+OR\s+n_roles\s*>\s*0\s+THEN\s+RAISE\s+EXCEPTION",
            bloc)
        assert garde, "le refus sur une base de travail a disparu"
        premier_insert = bloc.index("INSERT INTO users")
        assert garde.start() < premier_insert, "le refus doit précéder toute écriture"

    def test_il_n_ecrit_que_dans_users(self):
        src = _sans_commentaires_sql(_lire(SEMIS))
        cibles = set(re.findall(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(\w+)", src, re.I))
        assert cibles == {"users"}
        assert not re.search(r"\b(DROP|TRUNCATE|ALTER)\b", src, re.I)

    def test_il_est_idempotent_et_ne_reecrit_aucun_mot_de_passe(self):
        src = _sans_commentaires_sql(_lire(SEMIS))
        assert src.count("WHERE NOT EXISTS") == 2
        for email in COMPTES:
            assert "lower(email) = '%s'" % email in src

    def test_les_colonnes_ecrites_existent_dans_le_modele(self, app):
        from Code.models.models import User
        src = _sans_commentaires_sql(_lire(SEMIS))
        colonnes = set()
        for liste in re.findall(r"INSERT INTO users\s*\(([^)]*)\)", src):
            colonnes |= {c.strip() for c in liste.split(",")}
        assert colonnes
        assert colonnes <= set(User.__table__.columns.keys())

    def test_les_tables_relues_existent_dans_le_schema(self, app):
        from Code.extensions import db
        src = _sans_commentaires_sql(_lire(SEMIS))
        lues = set(re.findall(r"\bFROM\s+(\w+)", src, re.I))
        assert {"entities", "activities", "roles", "users"} <= lues
        assert lues <= set(db.metadata.tables)

    def test_les_comptes_sont_administrateurs_au_sens_de_l_app(self):
        from Code.permissions import ADMIN_STATUSES
        src = _sans_commentaires_sql(_lire(SEMIS))
        for email in COMPTES:
            ligne = re.search(r"'%s',\s*h_\w+,\s*'(\w+)',\s*'(\w+)'" % re.escape(email), src)
            assert ligne, email
            assert ligne.group(1) in ADMIN_STATUSES
            assert ligne.group(2) == "fr"


@sans_source
class TestUnCompteSemeOuvreLaPorte:
    """Comportemental : un compte posé EXACTEMENT comme le fait le semis —
    sans entité, empreinte du fichier — se connecte et atterrit sans 500."""

    EMAIL = "demo-semis-173@devoptiq.test"

    @pytest.fixture
    def compte_seme(self, app):
        from Code.extensions import db
        from Code.models.models import User
        with app.app_context():
            u = User(first_name="Demo", last_name="Semis", email=self.EMAIL,
                     password=_empreintes()["h_mael"], status="administrateur",
                     lang="fr", entity_id=None)
            db.session.add(u)
            db.session.commit()
            uid = u.id
        yield uid
        with app.app_context():
            u = db.session.get(User, uid)
            if u is not None:
                db.session.delete(u)
                db.session.commit()

    def test_connexion_avec_le_mot_de_passe_annonce(self, app, compte_seme):
        c = app.test_client()
        r = c.post("/login", data={"email": self.EMAIL, "password": MOT_DE_PASSE_ANNONCE})
        assert r.status_code == 302
        assert "/activities/map" in r.headers["Location"]
        with c.session_transaction() as s:
            assert s["user_id"] == compte_seme
            assert s["lang"] == "fr"

    def test_un_autre_mot_de_passe_est_refuse(self, app, compte_seme):
        c = app.test_client()
        r = c.post("/login", data={"email": self.EMAIL, "password": "TestPass123!"})
        assert r.status_code == 302
        assert "/login" in r.headers["Location"]
        with c.session_transaction() as s:
            assert "user_id" not in s

    def test_l_empreinte_du_semis_n_est_pas_rehachee(self, app, compte_seme):
        from Code.extensions import db
        from Code.models.models import User
        avant = _empreintes()["h_mael"]
        app.test_client().post("/login", data={"email": self.EMAIL,
                                               "password": MOT_DE_PASSE_ANNONCE})
        with app.app_context():
            assert db.session.get(User, compte_seme).password == avant

    def test_la_page_d_atterrissage_repond_sans_entite(self, app, compte_seme):
        c = app.test_client()
        c.post("/login", data={"email": self.EMAIL, "password": MOT_DE_PASSE_ANNONCE})
        r = c.get("/activities/map")
        assert r.status_code == 200


# ── La carte du hub ───────────────────────────────────────────────────────
@sans_source
class TestLaCarteDuHub:

    def test_la_demo_est_la_quatrieme_instance_avant_pulse(self):
        cles = [i["cle"] for i in _inventaire()["INSTANCES"]]
        assert cles.index("demo") == 3
        assert cles.index("demo") < cles.index("pulse")

    def test_l_instance_annonce_le_bon_service_et_la_bonne_branche(self):
        demo = next(i for i in _inventaire()["INSTANCES"] if i["cle"] == "demo")
        assert demo["service"] == "devoptiq-demo"
        assert demo["branche"] == "demo-optiq"
        assert demo["url"].startswith("https://devoptiq-demo-")
        assert "staging:demo-optiq" in demo["resume"]

    def test_l_instance_n_expose_pas_le_panel_de_tests(self):
        demo = next(i for i in _inventaire()["INSTANCES"] if i["cle"] == "demo")
        hrefs = [l["href"] for l in demo.get("liens", [])]
        assert not any(h.startswith("/testpanel") for h in hrefs)

    def test_branche_base_et_secrets_sont_inventories(self):
        inv = _inventaire()
        assert any(b["nom"] == "demo-optiq" and b["deploie"] == "devoptiq-demo"
                   for b in inv["BRANCHES"])
        assert any(b["secret"] == "DEMO_DATABASE_URL" for b in inv["BASES_NEON"])
        noms = " ".join(s[0] for s in inv["SECRETS"])
        assert "DEMO_DATABASE_URL" in noms and "DEMO_SECRET_KEY" in noms

    def test_le_semis_annonce_par_le_hub_existe(self):
        base = next(b for b in _inventaire()["BASES_NEON"] if b["accent"] == "demo")
        chemin = re.search(r"tools/db/\S+\.sql", base["note"]).group(0)
        assert os.path.exists(os.path.join(RACINE, chemin))

    def test_chaque_accent_d_instance_a_sa_teinte(self):
        css = _lire(HUB_CSS)
        for inst in _inventaire()["INSTANCES"]:
            assert re.search(r"\.acc-%s\b[^{]*\{[^}]*--a:" % inst["accent"], css), inst["accent"]

    def test_la_teinte_de_la_demo_est_la_sienne(self):
        """Prune #7b3fa0 — « la seule teinte libre de la rangée »."""
        css = _lire(HUB_CSS)
        teinte = re.search(r"\.acc-demo\s*\{\s*--a:\s*(#[0-9a-fA-F]{6})", css).group(1).lower()
        autres = {m.lower() for sel, m in re.findall(r"(\.acc-[\w,.\- ]+?)\s*\{\s*--a:\s*(#[0-9a-fA-F]{6})", css)
                  if "acc-demo" not in sel}
        assert teinte not in autres
