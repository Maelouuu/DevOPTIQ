# Code/app.py

import os
import sys
from dotenv import load_dotenv

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)

# Chemin explicite : load_dotenv() sans argument remonte la pile d'appels pour
# localiser .env — fragile (casse notamment dans une image bytecode-only).
load_dotenv(os.path.join(parent_dir, ".env"))

# Fichier de configuration écrit par l'assistant d'installation (/setup) sur le
# volume client. Les vraies variables d'environnement gardent la priorité
# (load_dotenv n'écrase jamais une variable déjà définie).
CONFIG_DIR = os.getenv("CONFIG_DIR", "/app/config")
CONFIG_ENV_PATH = os.path.join(CONFIG_DIR, "optiqfluent.env")
load_dotenv(CONFIG_ENV_PATH)


def _setup_done():
    try:
        with open(CONFIG_ENV_PATH) as f:
            return "SETUP_DONE=1" in f.read()
    except OSError:
        return False


def _scrub_admin_password():
    """Une fois le compte admin créé, son mot de passe initial ne doit pas
    rester en clair dans le fichier écrit par l'assistant d'installation."""
    try:
        with open(CONFIG_ENV_PATH) as f:
            lines = f.readlines()
        kept = [l for l in lines if not l.startswith("ADMIN_PASSWORD=")]
        if len(kept) != len(lines):
            with open(CONFIG_ENV_PATH, "w") as f:
                f.writelines(kept)
            print("[BOOTSTRAP] ADMIN_PASSWORD retiré du fichier de configuration")
    except OSError:
        pass
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

from flask import Flask, redirect, request, url_for
from flask_migrate import Migrate
from Code.extensions import db, mail

import smtplib
from flask_mail import Mail


class CustomMail(Mail):
    def connect(self):
        connection = super().connect()
        if isinstance(connection, smtplib.SMTP):
            connection.local_hostname = "localhost"
        return connection


def config_mail(env):
    """Les réglages d'envoi, lus depuis un environnement.

    ⚠️ `or`, et JAMAIS le second argument de `getenv` : `--set-env-vars` CRÉE la
    variable sur Cloud Run même quand le secret GitHub n'existe pas — elle est
    alors PRÉSENTE et VIDE, et `getenv` rend "" sans jamais regarder son défaut.
    Mesuré, et les deux conséquences sont graves : un expéditeur vide fait
    échouer TOUT envoi (flask_mail : « The message does not specify a sender »),
    donc on configure le mail et rien ne part ; et un port vide fait tomber
    `int("")` au DÉMARRAGE, c'est-à-dire un conteneur qui ne démarre plus.
    """
    user = env.get("MAIL_USERNAME") or None
    pwd = env.get("MAIL_PASSWORD") or None
    return {
        "MAIL_SERVER": env.get("MAIL_SERVER") or "smtp.gmail.com",
        "MAIL_PORT": int(env.get("MAIL_PORT") or 587),
        "MAIL_USE_TLS": True,
        "MAIL_USERNAME": user,
        "MAIL_PASSWORD": pwd,
        # L'expéditeur par défaut est le compte d'envoi : sans lui, Gmail
        # refuserait de toute façon une adresse qu'il n'authentifie pas.
        "MAIL_DEFAULT_SENDER": env.get("MAIL_DEFAULT_SENDER") or user,
        "MAIL_CONFIGURED": bool(user and pwd),
    }


def normaliser_url_db(url):
    """L'URL de la base, avec son PILOTE NOMMÉ.

        ⚠️⚠️ `postgresql://` seul désignait **psycopg2** en SQLAlchemy 2.0 ;
    depuis la **2.1** il désigne **psycopg (v3)**, qui n'est pas installé — et
    chaque lecture meurt sur « No module named 'psycopg' ». C'est l'incident du
    29/10 qui a mis tout le hub à terre, sans qu'un seul commit ne change : la
    fourchette avait pris la dernière version du jour. Le correctif n'avait été
    porté que dans `hub/` et `pulse/`.
        L'épinglage (`SQLAlchemy==2.0.52`) nous protège aujourd'hui, mais une
    URL qui dit son pilote ne dépend plus du tout de ce que pip a installé — et
    `distribution/docker-compose.yml` passe au client un `postgresql://` NU,
    qu'une reconstruction d'image ferait exploser chez lui.
        ⚠️ Une URL qui nomme DÉJÀ un pilote (`+psycopg`, `+asyncpg`…) n'est pas
    réécrite : ce serait décider à la place de celui qui l'a posée.
        ⚠️ Fonction de MODULE, pas un bloc dans `create_app` : elle s'importe,
    donc son cliquet tourne aussi dans l'arbre d'image, où `Code/app.py` n'est
    plus lisible en source. Même raison que `config_mail`.
    """
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def create_app(test_config=None):
    static_folder = os.path.join(parent_dir, "static")
    app = Flask(__name__, static_folder=static_folder)

    # Jamais de debug par défaut : stack traces interdites chez un client.
    _debug = os.getenv("FLASK_DEBUG", "0").lower() in ("1", "true", "yes")
    app.config["DEBUG"] = _debug
    app.config["PROPAGATE_EXCEPTIONS"] = _debug

    # Console serveur (Paramètres → section admin) : duplique stdout/stderr et
    # le logging vers un fichier tampon lisible depuis l'app.
    if test_config is None:
        from Code.logstream import init_logstream
        init_logstream()

    # ── Assistant d'installation (premier démarrage de l'image client) ──
    # SETUP_WIZARD=1 (docker-compose client) + aucune configuration écrite →
    # l'app démarre en mode installation : uniquement /setup, qui guide le
    # client (licence, base, clé IA, mail, admin), écrit CONFIG_ENV_PATH puis
    # redémarre le conteneur. Le boot suivant est un démarrage normal.
    if (test_config is None and os.getenv("SETUP_WIZARD", "0") == "1"
            and not _setup_done()):
        from Code.routes.setup_wizard import setup_bp
        app.register_blueprint(setup_bp)
        app.secret_key = os.urandom(24).hex()

        @app.route("/healthz")
        def healthz():
            return "ok", 200

        @app.before_request
        def _setup_gate():
            if request.path.startswith(("/setup", "/static", "/healthz")):
                return None
            return redirect("/setup")

        print("[SETUP] Mode installation actif — ouvrir l'application dans un "
              "navigateur pour lancer l'assistant (/setup)")
        return app

    # -----------------------------
    # 1) Base de données
    # -----------------------------
    db_url = os.getenv("DATABASE_URL")

    if db_url:
        app.config["SQLALCHEMY_DATABASE_URI"] = normaliser_url_db(db_url)
        # Défauts calibrés Neon free tier (max ~20 connexions) ; un Postgres
        # local/dédié peut monter via DB_POOL_SIZE / DB_MAX_OVERFLOW.
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "pool_pre_ping": True,
            "pool_recycle": 300,
            "pool_size": int(os.getenv("DB_POOL_SIZE", "2")),
            "max_overflow": int(os.getenv("DB_MAX_OVERFLOW", "3")),
        }
    else:
        instance_path = os.path.join(os.path.dirname(__file__), "instance")
        os.makedirs(instance_path, exist_ok=True)
        db_path = os.path.join(instance_path, "optiq.db")
        # IMPORTANT: Timeout augmenté pour SQLite
        app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}?timeout=30"

    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    
    # Configuration SQLite pour éviter "database is locked"
    if not db_url:  # Seulement pour SQLite
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "pool_pre_ping": True,
            "pool_recycle": 300,
            "connect_args": {
                "timeout": 30,
                "check_same_thread": False,
            }
        }

    # -----------------------------
    # 2) Mail
    # -----------------------------
    # Aucun identifiant par défaut : chaque instance (client compris) fournit son
    # propre compte d'envoi via l'environnement (compte Google + mot de passe
    # d'application, cf. distribution/.env.example). Sans config → envoi désactivé.
    app.config.update(config_mail(os.environ))
    if not app.config["MAIL_CONFIGURED"]:
        print("[MAIL] MAIL_USERNAME/MAIL_PASSWORD absents — envoi d'emails désactivé "
              "(reset de mot de passe indisponible)")

    # Appliquer la config de test APRÈS les defaults (override complet)
    if test_config:
        app.config.update(test_config)

    mail.init_app(app)
    db.init_app(app)

    # Importer les modèles test panel ici pour que db.create_all() les connaisse
    from Code.models import test_models  # noqa: F401

    migrate = Migrate(app, db)

    # --------- filtres jinja ----------
    import re

    def extract_numeric_level(value):
        match = re.search(r"\d", value or "")
        return match.group(0) if match else "1"

    app.jinja_env.filters["extract_numeric_level"] = extract_numeric_level

    def escapejs_filter(value):
        if not value:
            return ""
        out = value.replace("\\", "\\\\")
        out = out.replace("'", "\\'")
        out = out.replace('"', '\\"')
        return out

    app.jinja_env.filters["escapejs"] = escapejs_filter

    # ── Contexte de traduction (injecte t() et lang dans tous les templates) ──
    from Code.translations import (t as _t, hsc_level_label as _hsc_label,
                                   role_status_label as _role_st_label,
                                   role_status_class as _role_st_class)

    # L'anglais est la langue par défaut : on renseigne session['lang'] dès la
    # première requête pour que les dizaines de session.get('lang', 'fr')
    # disséminées dans les vues ne retombent jamais sur le français.
    @app.before_request
    def _default_language():
        from flask import session as _sess
        from Code.models.models import DEFAULT_LANG
        if not _sess.get('lang'):
            _sess['lang'] = DEFAULT_LANG

    @app.before_request
    def _session_perimee():
        """Ferme une session ouverte AVANT le dernier changement de mot de passe.

        ⚠️ Sans cela, une réinitialisation change la clé du compte sans en
        reprendre le CONTRÔLE : qui était déjà connecté — l'intrus qu'on
        voulait précisément mettre dehors — y reste jusqu'à ce qu'il se
        déconnecte lui-même.

        ⚠️ Une session sans empreinte est acceptée tant que le compte n'a
        jamais changé de mot de passe (`session_perimee` le dit) : sinon la
        mise en service déconnecterait tout le monde d'un coup.
        """
        from flask import session as _sess, jsonify as _jsonify
        if request.path.startswith(('/static', '/health', '/pulse')):
            return None
        uid = _sess.get('user_id')
        if not uid:
            return None
        try:
            from Code.models.models import User as _U
            from Code import mot_de_passe as _mdp
            _user = db.session.get(_U, uid)
            if _user is None or not _mdp.session_perimee(_user, _sess.get('pwd_at')):
                return None
        except Exception:
            return None     # un incident de lecture ne déconnecte personne
        _sess.clear()
        # ⚠️ On vide la session, mais on NE DÉTOURNE PAS les chemins du
        # parcours de connexion. Renvoyer vers /login depuis
        # /reset_password/<jeton> enverrait dans le mur la personne qui vient
        # justement de cliquer son lien : sa session est périmée parce que son
        # mot de passe a changé, et c'est exactement ce qu'elle est en train
        # de faire. Trouvé en écrivant le test, pas à l'usage.
        if request.path.startswith(('/login', '/logout', '/forgot_password',
                                    '/reset_password')):
            return None
        if request.path.startswith('/api') or request.path.endswith('.json'):
            return _jsonify({'error': 'session_perimee'}), 401
        return redirect(url_for('auth.login'))

    # ⚠️ La porte d'ÉCRITURE — 39 fichiers de routes écrivaient sans aucun
    # contrôle d'accès (relevé le 11/10/2026). Elle est posée ICI, une fois,
    # et refuse toute méthode d'écriture à qui n'a pas le droit : une garde
    # par route laisserait la prochaine route écrite ouverte.
    from Code.ecriture import installer_porte_ecriture
    installer_porte_ecriture(app)

    @app.context_processor
    def inject_translation():
        from flask import session as _sess
        from Code.models.models import DEFAULT_LANG
        lang = _sess.get('lang', DEFAULT_LANG) if _sess else DEFAULT_LANG
        return {'t': _t, 'lang': lang, 'hsc_level_label': _hsc_label,
                'role_status_label': _role_st_label,
                'role_status_class': _role_st_class,
                'propose_activites': _propose_activites(),
                'compte': _identite(),
                'bienvenue': _etat_bienvenue(lang)}

    def _etat_bienvenue(lang):
        """L'état de la fenêtre de bienvenue, tranché par le SERVEUR.

        ⚠️ C'est ici que le défaut du nouvel onglet se corrige : la décision ne
        dépend plus d'un `fetch` ni du stockage du navigateur (voir
        `Code/bienvenue.py`). Un échec ne doit jamais empêcher la page de
        s'afficher — d'où le repli silencieux sur « ne rien montrer ».
        """
        try:
            from Code.bienvenue import etat
            return etat(lang=lang)
        except Exception:
            return {'montrer': False, 'signature': '', 'portes': [],
                    'attentes': [], 'nouveautes': [], 'palier': None,
                    'phrase_palier': '', 'prenom': ''}

    def _identite():
        """Qui est connecté, et dans quelle carto il travaille — pour la nav.

        ⚠️⚠️ Rendu sur CHAQUE page de l'application : on ne charge donc AUCUNE
        liste ici. Le nom et la carto active coûtent deux lectures par clé
        primaire — déjà dans la carte d'identité de la session pour toute page
        qui lit l'entité active. La LISTE des cartos, elle, passe par
        `readable_entities`, qui appelle `can_read` entité par entité : elle
        n'arrive qu'au CLIC, par `/activities/api/entities`.

        ⚠️ Un échec ne doit jamais empêcher la page de s'afficher : la nav est
        partout, et une cellule d'identité absente vaut mieux qu'un 500.
        """
        try:
            from flask import session as _sess
            from Code.models.models import Entity, User
            from Code.permissions import famille_statut
            from Code.translations import t
            uid = _sess.get('user_id')
            if not uid:
                return None
            u = db.session.get(User, uid)
            if u is None:
                return None
            nom = ("%s %s" % (u.first_name or "", u.last_name or "")).strip()
            nom = nom or (u.email or "")
            # Les initiales se prennent sur le NOM. ⚠️ Une adresse commence
            # souvent par un prénom entier : sans découper sur le point,
            # « jean.dupont@… » rendrait « J » seul.
            morceaux = [m for m in nom.replace('@', ' ').replace('.', ' ').split() if m]
            ini = "".join(m[0] for m in morceaux[:2]).upper() or "?"
            entite = Entity.get_active(uid)
            # ⚠️️ Un COUNT indexé sur `user_roles.user_id`, jamais la liste :
            # cette cellule est rendue à CHAQUE page, et charger les rôles
            # pour en compter trois coûterait un aller par page.
            from Code.models.models import UserRole
            n_roles = (db.session.query(db.func.count(UserRole.role_id))
                       .filter(UserRole.user_id == uid).scalar()) or 0
            pal = famille_statut(u.status)
            return {
                'nom': nom,
                'initiales': ini,
                'palier': pal,
                # ⚠️ Les quatre clés sont ÉCRITES : une clé assemblée
                # (`'account.status_' + pal`) échappe au contrôle de couverture,
                # et le jour où un palier s'ajoute sa phrase s'afficherait en
                # clair. Même règle que `bienvenue.PHRASE_PALIER`.
                'palier_nom': t({
                    'user': 'account.status_user',
                    'champion': 'account.status_champion',
                    'coordinateur': 'account.status_coordinator',
                    'admin': 'account.status_admin',
                }.get(pal, 'account.status_user')),
                'n_roles': int(n_roles),
                'entite': ({'id': entite.id, 'nom': entite.name}
                           if entite is not None else None),
            }
        except Exception:
            return None

    def _propose_activites():
        """Ce compte doit-il PROPOSER ses modifications d'activité ?

        ⚠️ C'est le même verdict que celui de la porte d'écriture, pas une
        seconde règle : le bandeau ne doit jamais promettre un examen que la
        porte refuserait, ni se taire alors qu'elle détourne.

        ⚠️ Donc `not can_fill` : pendant le PREMIER REMPLISSAGE d'une carto
        commune, le champion écrit directement — il n'y a ni détour ni
        brouillon, et un bandeau « 0 modification en attente » l'enverrait
        chercher une file qui n'existe pas. C'est le panneau du socle qui
        parle alors (voir `Code/socle_activites.py`). Les deux ne cohabitent
        jamais, et c'est ICI que cela se décide.
        """
        try:
            from Code.carto_access import can_fill, can_propose
            from Code.models.models import Entity
            from Code.socle_activites import en_examen
            entite = Entity.get_active()
            if entite is None or can_fill(entite):
                return False
            # ⚠️ Ni pendant l'EXAMEN du socle : la porte refuse alors les
            # écritures (`socle_en_examen`), donc rien ne s'accumule — un
            # bandeau « vos modifications partent à l'examen » posé à côté du
            # panneau du socle annoncerait une SECONDE file là où il n'y en a
            # qu'une. Vu au banc, en basculant l'état à la main.
            if en_examen(entite):
                return False
            return bool(can_propose(entite))
        except Exception:
            return False

    # -----------------------------
    # Blueprints
    # -----------------------------
    from Code.routes.activities import activities_bp
    app.register_blueprint(activities_bp)

    from Code.routes.tools import tools_bp
    app.register_blueprint(tools_bp)

    from Code.routes.skills import skills_bp
    app.register_blueprint(skills_bp)

    from Code.routes.roles import roles_bp
    app.register_blueprint(roles_bp)

    from Code.routes.roles_view import roles_view_bp
    app.register_blueprint(roles_view_bp)

    from Code.routes.onboarding import onboarding_bp
    app.register_blueprint(onboarding_bp)

    from Code.routes.tasks import tasks_bp
    app.register_blueprint(tasks_bp)

    from Code.routes.performance import performance_bp
    app.register_blueprint(performance_bp)

    from Code.routes.constraints import constraints_bp
    app.register_blueprint(constraints_bp)

    from Code.routes.propose_softskills import bp_propose_softskills
    app.register_blueprint(bp_propose_softskills)

    from Code.routes.translate_softskills import translate_softskills_bp
    app.register_blueprint(translate_softskills_bp)

    from Code.routes.softskills import softskills_crud_bp
    app.register_blueprint(softskills_crud_bp)

    from Code.routes.savoirs import savoirs_bp
    app.register_blueprint(savoirs_bp)

    from Code.routes.savoir_faires import savoir_faires_bp
    app.register_blueprint(savoir_faires_bp)

    from Code.routes.aptitudes import aptitudes_bp
    app.register_blueprint(aptitudes_bp)

    from Code.routes.connexion_routes import auth_bp
    app.register_blueprint(auth_bp)

    from Code.routes.competences import competences_bp
    app.register_blueprint(competences_bp)

    from Code.routes.propose_savoirs import bp_propose_savoirs
    app.register_blueprint(bp_propose_savoirs)

    from Code.routes.propose_savoir_faires import bp_propose_sf
    app.register_blueprint(bp_propose_sf)

    from Code.routes.propose_aptitudes import bp_propose_aptitudes
    app.register_blueprint(bp_propose_aptitudes)

    from Code.routes.propose_from_file import propose_from_file_bp
    app.register_blueprint(propose_from_file_bp)

    from Code.routes.time_view import time_bp
    app.register_blueprint(time_bp)

    from Code.routes.gestion_compte import gestion_compte_bp
    app.register_blueprint(gestion_compte_bp)

    from Code.routes.routes_password import auth_password_bp
    app.register_blueprint(auth_password_bp)

    from Code.routes.gestion_rh import gestion_rh_bp
    app.register_blueprint(gestion_rh_bp)

    from Code.routes.gestion_outils import bp_tools
    app.register_blueprint(bp_tools)

    from Code.routes.activity_items_api import activity_items_api_bp
    app.register_blueprint(activity_items_api_bp)

    from Code.routes.activities_map import activities_map_bp
    app.register_blueprint(activities_map_bp)

    from Code.routes.task_link_assignments import task_links_bp
    app.register_blueprint(task_links_bp)

    from Code.routes.chatbot import chatbot_bp
    app.register_blueprint(chatbot_bp)


    from Code.routes.import_full import import_full_bp
    app.register_blueprint(import_full_bp)
    from Code.routes.import_hub import import_hub_bp
    app.register_blueprint(import_hub_bp)

    from Code.routes.changelog import changelog_bp
    app.register_blueprint(changelog_bp)

    from Code.routes.export import export_bp
    app.register_blueprint(export_bp)

    from Code.routes.cartography_editor import cartography_editor_bp
    app.register_blueprint(cartography_editor_bp)

    from Code.routes.carto_sharing import carto_sharing_bp
    app.register_blueprint(carto_sharing_bp)

    from Code.routes.activite_propositions import acp_bp
    app.register_blueprint(acp_bp)

    from Code.routes.settings import settings_bp
    app.register_blueprint(settings_bp)

    # Télémétrie OptiqPulse : journalisation passive (pages vues, actions,
    # présence) lue par le service externe pulse/. Désactivable par env.
    from Code.routes.pulse_track import pulse_bp, init_tracking
    app.register_blueprint(pulse_bp)
    init_tracking(app)

    # Panel de tests : outillage interne AFDEC — désactivé dans l'image client
    # (TESTPANEL_ENABLED=0 dans le Dockerfile → routes non enregistrées, 404).
    if os.getenv("TESTPANEL_ENABLED", "1") == "1":
        from Code.routes.test_panel import test_panel_bp
        app.register_blueprint(test_panel_bp)

    from Code.routes.projection_metier import projection_metier_bp
    app.register_blueprint(projection_metier_bp)

    from Code.routes.qualify_outputs import qualify_bp
    app.register_blueprint(qualify_bp)

    from Code.routes.result_capabilities import result_cap_bp
    app.register_blueprint(result_cap_bp)

    from Code.routes.mastery import mastery_bp
    app.register_blueprint(mastery_bp)

    from Code.routes.paliers_routes import paliers_bp
    app.register_blueprint(paliers_bp)

    from Code.routes.diagnostic import diagnostic_bp
    app.register_blueprint(diagnostic_bp)

    from Code.routes.plan_formation import plan_bp
    app.register_blueprint(plan_bp)

    from Code.routes.technical_domains import domains_bp
    app.register_blueprint(domains_bp)

    from Code.routes.cadence import cadence_bp
    app.register_blueprint(cadence_bp)

    from Code.routes.hsc_positioning import hsc_bp
    app.register_blueprint(hsc_bp)

    from Code.routes.ui_routes import ui_bp
    app.register_blueprint(ui_bp)

    # En mode test, on saute l'init DB — le conftest gère create_all/seed.
    if test_config is not None:
        app.config.update(test_config)
        app.secret_key = test_config.get("SECRET_KEY", "test-secret")

        @app.route("/healthz")
        def healthz():
            return "ok", 200

        @app.route("/")
        def home():
            return redirect(url_for("auth.login"))

        @app.teardown_appcontext
        def shutdown_session(exception=None):
            db.session.remove()

        return app

    with app.app_context():
        from sqlalchemy import text as _text

        _is_pg = db.engine.dialect.name == "postgresql"

        def _init_conn():
            """Connexion d'init qui ne peut JAMAIS bloquer le démarrage : un
            ALTER en attente d'un verrou tenu par une autre instance (base
            partagée) suspendrait le boot avant même l'ouverture du port —
            Cloud Run tuerait la révision. Timeout court → on passe son tour,
            la migration réussira à un prochain démarrage."""
            conn = db.engine.connect()
            if _is_pg:
                conn.execute(_text("SET lock_timeout = '5s'"))
                conn.execute(_text("SET statement_timeout = '60s'"))
            return conn

        def _safe_add_column(table, col, col_type):
            try:
                with _init_conn() as _conn:
                    _conn.execute(_text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                    _conn.commit()
                    print(f"[DB] Colonne {table}.{col} ajoutée")
            except Exception:
                pass  # colonne déjà présente — normal

        def _verifier_colonnes(attendues):
            """Crie si une colonne que les modèles interrogent manque encore.

            `_safe_add_column` est muet par construction : il ne peut pas
            distinguer « la colonne existait déjà » (le cas normal) d'un DDL
            invalide sur ce dialecte. Une colonne manquante ne se voit alors
            qu'en production, en 500 sur toutes les pages qui lisent la table.
            """
            try:
                from sqlalchemy import inspect as _sa_inspect
                inspecteur = _sa_inspect(db.engine)
                for table, colonnes in attendues.items():
                    if not inspecteur.has_table(table):
                        continue
                    presentes = {c["name"] for c in inspecteur.get_columns(table)}
                    for col in colonnes:
                        if col not in presentes:
                            print(f"[DB] ⚠️ COLONNE MANQUANTE {table}.{col} — "
                                  f"la migration a échoué, les pages qui lisent "
                                  f"{table} vont tomber en erreur.")
            except Exception as exc:
                print(f"[DB] Vérification des colonnes impossible : {exc}")

        # 1. Créer les tables manquantes (idempotent, pas de verrou DDL)
        try:
            db.create_all()
            print("[DB] Tables vérifiées/créées via create_all")
        except Exception as e:
            print(f"[DB] create_all warning: {e}")

        # 2. Colonnes manquantes — ALTER TABLE instantané, ignore si déjà présente
        _safe_add_column("tools", "file_path", "VARCHAR(512)")
        _safe_add_column("constraints", "file_path", "VARCHAR(512)")
        _safe_add_column("tasks", "file_path", "VARCHAR(512)")
        _safe_add_column("entities", "svg_content", "TEXT")
        _safe_add_column("entities", "vsdx_filename", "VARCHAR(255)")
        _safe_add_column("entities", "optiqcarto_data", "TEXT")
        _safe_add_column("users", "lang", "VARCHAR(5)")
        # Révocation des sessions au changement de mot de passe. La table
        # `password_resets`, elle, vient de create_all (c'est un modèle).
        _safe_add_column("users", "password_changed_at", "TIMESTAMP")
        # Table creee par create_all, mais une colonne ajoutee apres coup
        # ne l est pas : les instances deja deployees ont besoin de l ALTER.
        _safe_add_column("entity_share_offers", "deposit_kind", "VARCHAR(20)")
        # Partage par rôle : entities.is_shared + entity_role_access +
        # carto_change_requests (ces deux tables viennent de create_all).
        # ⚠️ DEFAULT **FALSE**, pas 0 : PostgreSQL refuse un entier comme défaut
        # de booléen (« column is of type boolean but default expression is of
        # type integer »). _safe_add_column avale l'erreur, la colonne n'était
        # donc jamais créée et TOUTE requête sur `entities` tombait en 500.
        _safe_add_column("entities", "is_shared", "BOOLEAN DEFAULT FALSE")
        # ⚠️ AVANT `_verifier_colonnes` : la vérification annonçait la colonne
        # manquante à chaque premier démarrage, puis l'ALTER l'ajoutait dix
        # lignes plus bas. Un avertissement qui crie toujours ne se lit plus.
        _safe_add_column("entities", "statuts_regles", "BOOLEAN DEFAULT FALSE")
        try:
            with _init_conn() as _conn:
                _conn.execute(_text(
                    "UPDATE entities SET is_shared = FALSE WHERE is_shared IS NULL"))
                _conn.commit()
        except Exception:
            pass
        # La décision sur une proposition doit parvenir à son auteur : on
        # retient quand il l'a lue (NULL = à lui annoncer).
        _safe_add_column("carto_change_requests", "author_seen_at", "TIMESTAMP")
        # LE SOCLE : où en est le premier remplissage d'une carto commune.
        # ⚠️ `DEFAULT 'saisie'` — une chaîne, donc sans le piège du booléen
        # ci-dessus ; mais la REPRISE qui suit (plus bas, après les modèles)
        # est indispensable : sans elle, les cartos déjà en service
        # repartiraient en « saisie », c'est-à-dire en écriture directe.
        _safe_add_column("entities", "socle_etat", "VARCHAR(10) DEFAULT 'saisie'")
        _safe_add_column("entities", "socle_par_id", "INTEGER")
        _safe_add_column("entities", "socle_le", "TIMESTAMP")
        _safe_add_column("entities", "socle_message", "TEXT")
        _safe_add_column("entities", "socle_retour", "TEXT")
        try:
            with _init_conn() as _conn:
                _conn.execute(_text(
                    "UPDATE entities SET socle_etat = 'saisie' "
                    "WHERE socle_etat IS NULL"))
                _conn.commit()
        except Exception:
            pass
        # LA CARTE : où en est sa création. Même forme que le socle, et même
        # exigence — la REPRISE qui suit (plus bas) est indispensable : sans
        # elle, les cartos en service repartiraient en « création », avec le
        # bouton « Soumettre la carto » affiché partout.
        _safe_add_column("entities", "carto_etat", "VARCHAR(10) DEFAULT 'creation'")
        _safe_add_column("entities", "carto_par_id", "INTEGER")
        _safe_add_column("entities", "carto_le", "TIMESTAMP")
        _safe_add_column("entities", "carto_message", "TEXT")
        _safe_add_column("entities", "carto_retour", "TEXT")
        # La CONSIGNE du coordinateur, écrite en confiant la carte.
        # ⚠️ Aucune reprise à jouer : NULL veut dire « pas de consigne », donc
        # une instance qui prend ce code ne bouge pas tant qu'on n'a rien
        # confié. C'est l'inverse de `carto_etat`, dont le défaut est un ÉTAT.
        _safe_add_column("entities", "carto_consigne", "TEXT")
        _safe_add_column("entities", "carto_consigne_par_id", "INTEGER")
        _safe_add_column("entities", "carto_consigne_le", "TIMESTAMP")
        _safe_add_column("entity_user_access", "consigne_vue_le", "TIMESTAMP")
        _safe_add_column("entity_user_access", "validation_vue_le", "TIMESTAMP")
        try:
            with _init_conn() as _conn:
                _conn.execute(_text(
                    "UPDATE entities SET carto_etat = 'creation' "
                    "WHERE carto_etat IS NULL"))
                _conn.commit()
        except Exception:
            pass
        # Une colonne que le modèle interroge et qui manque casse toute la page.
        # _safe_add_column est muet par construction (il ignore « déjà là ») :
        # on vérifie donc, et on le dit fort.
        _verifier_colonnes({"entities": ["is_shared", "statuts_regles",
                                         "socle_etat", "socle_par_id",
                                         "socle_le", "socle_message",
                                         "socle_retour", "carto_etat",
                                         "carto_par_id", "carto_le",
                                         "carto_message", "carto_retour",
                                         "carto_consigne",
                                         "carto_consigne_par_id",
                                         "carto_consigne_le"],
                            "entity_user_access": ["consigne_vue_le",
                                                   "validation_vue_le"],
                            "carto_change_requests": ["author_seen_at"]})
        # Statut Garant : l'import carto l'écrivait en minuscule, la page Rôles
        # cherchait 'Garant' — un rôle garant d'après la carte n'apparaissait
        # donc nulle part dans sa fiche. On aligne les lignes existantes.
        try:
            with _init_conn() as _conn:
                _conn.execute(_text(
                    "UPDATE activity_roles SET status = 'Garant' "
                    "WHERE status IS NOT NULL AND status <> 'Garant' AND lower(status) = 'garant'"))
                _conn.commit()
        except Exception as _e:
            print(f"[DB] normalisation statut Garant ignorée: {_e}")
        # Comptes créés avant la colonne : anglais par défaut, sauf ceux qui
        # doivent rester en français (DEFAULT_FRENCH_ACCOUNTS).
        try:
            from Code.models.models import DEFAULT_LANG, DEFAULT_FRENCH_ACCOUNTS
            with _init_conn() as _conn:
                _conn.execute(_text("UPDATE users SET lang = :d WHERE lang IS NULL OR lang = ''"),
                              {"d": DEFAULT_LANG})
                for _mail in DEFAULT_FRENCH_ACCOUNTS:
                    _conn.execute(_text("UPDATE users SET lang = 'fr' WHERE lower(email) = :m"),
                                  {"m": _mail})
                _conn.commit()
        except Exception as _e:
            print(f"[DB] backfill users.lang ignoré: {_e}")
        _safe_add_column("recent_events", "detail", "TEXT")
        _safe_add_column("recent_events", "user_id", "INTEGER")
        _safe_add_column("activities", "shape_subtype", "VARCHAR(50)")
        _safe_add_column("links", "cross_carto_liaison_id", "INTEGER")
        _safe_add_column("links", "cross_carto_label", "VARCHAR(200)")
        _safe_add_column("cross_carto_liaisons", "display_label", "VARCHAR(200)")
        _safe_add_column("links", "choice_label", "VARCHAR(10)")
        # V1.1 — CDC 1 : qualification sémantique des données de sortie
        _safe_add_column("data", "semantic_nature", "VARCHAR(20)")
        _safe_add_column("data", "minimum_performance_text", "TEXT")
        _safe_add_column("data", "qualification_source", "VARCHAR(10)")
        _safe_add_column("data", "qualification_updated_at", "TIMESTAMP")
        # V1.1 — CDC 1/§8 : ancrage d'une sortie matérialisée à son activité productrice
        _safe_add_column("data", "producer_activity_id", "INTEGER")
        # V1.1 — CDC 3 : niveaux de maîtrise (requis rôle × activité, démontré individu)
        _safe_add_column("activity_roles", "required_mastery_level", "INTEGER")
        _safe_add_column("competency_evaluation", "mastery_level", "INTEGER")
        _safe_add_column("competency_evaluation", "evidence", "TEXT")
        _safe_add_column("competency_evaluation", "evaluated_at", "TIMESTAMP")
        _safe_add_column("competency_evaluation", "evaluator_user_id", "INTEGER")
        # V1.1 — CDC 5 : cadences activité + fraîcheur données
        _safe_add_column("activities", "cadence_code", "VARCHAR(20)")
        _safe_add_column("activities", "cadence_details", "TEXT")
        _safe_add_column("data", "update_cadence_code", "VARCHAR(20)")
        _safe_add_column("data", "max_age_hours", "INTEGER")
        # Traduction des noms de rôles (caches FR/EN, affichage selon la langue)
        _safe_add_column("roles", "name_fr", "VARCHAR(200)")
        _safe_add_column("roles", "name_en", "VARCHAR(200)")
        # Un rôle créé hors de la carte survit à son enregistrement
        _safe_add_column("roles", "hors_carte", "BOOLEAN DEFAULT FALSE")
        # La compétence principale dans les deux langues (l'IA rédige les deux)
        _safe_add_column("competencies", "description_fr", "TEXT")
        _safe_add_column("competencies", "description_en", "TEXT")
        # Paramètres entreprise : les tables historiques n'avaient pas entity_id
        _safe_add_column("entreprise_settings", "entity_id", "INTEGER")
        # La probabilité d'une faiblesse, en pourcentage (« 1 sur N » restait
        # écrit dans prob_denom pour les lectures anciennes)
        _safe_add_column("time_weakness", "prob_percent", "FLOAT")
        # Le MOIS que chaque analyse de temps décrit (Code/periode.py) : une
        # charge fluctue, et sans lui un poids de rôle ne se situe nulle part.
        # ⚠️⚠️ La variable de boucle ne doit porter AUCUN des noms que le
        # processeur de contexte ferme (voir plus haut) : ce sont des CELLULES
        # de `create_app`, partagées avec la fonction imbriquée. Une boucle
        # nommée `_t` a réécrit la cellule de la fonction de traduction, et
        # `{{ t('…') }}` a rendu « 'str' object is not callable » sur CHAQUE
        # page — invisible pour la suite, qui n'atteint jamais ce bloc
        # (`if test_config is not None: … return app`, bien plus haut).
        for _table in ("time_project", "time_analysis", "time_role_analysis",
                       "time_weakness"):
            _safe_add_column(_table, "periode", "VARCHAR(7)")
        # Le poids PAR DÉFAUT d'un rôle : une analyse qui ne décrit ni un mois
        # ni une carto, et qui vaut pour toutes.
        # ⚠️ `DEFAULT FALSE`, jamais `DEFAULT 0` : PostgreSQL refuse un entier
        # comme défaut de booléen (« column is of type boolean but default
        # expression is of type integer »), SQLite l'accepte — donc aucun test
        # de la suite ne pourrait le voir, et `_safe_add_column` avale l'erreur.
        # C'est exactement ce qui a mis staging à terre avec `is_shared`.
        _safe_add_column("time_role_analysis", "generique", "BOOLEAN DEFAULT FALSE")
        try:
            with _init_conn() as _conn:
                _conn.execute(_text("UPDATE time_role_analysis SET generique "
                                    "= FALSE WHERE generique IS NULL"))
                _conn.commit()
        except Exception:
            pass
        # OÙ une personne tient son rôle : sans cette attache, le poids d'un
        # titulaire somme TOUTES les cartos, donc il est le même pour tous les
        # titulaires du rôle — deux personnes ne se comparent pas.
        # ⚠️ NULL = « pas rattaché » = le comportement d'avant, à l'identique.
        _safe_add_column("user_roles", "entity_id", "INTEGER")

        # users.password : les hashes modernes (~162 car. en scrypt) dépassaient
        # une colonne créée étroite avant l'élargissement du modèle → l'UPDATE
        # échouait en PostgreSQL et l'ancien mot de passe restait actif.
        try:
            with _init_conn() as _conn:
                _conn.execute(_text("ALTER TABLE users ALTER COLUMN password TYPE VARCHAR(255)"))
                _conn.commit()
                print("[DB] Colonne users.password élargie à VARCHAR(255)")
        except Exception:
            pass  # SQLite (longueur non contraignante), déjà au bon type, ou verrou occupé

        # softskills.niveau : la valeur STOCKÉE est le libellé HSC entier
        # (« 2 (Acquisition) », 15 caractères) — jamais le chiffre seul, c'est
        # ce qui permet de traduire l'affichage sans réécrire la base. Le modèle
        # la déclarait en VARCHAR(10) : sur toute base NEUVE, enregistrer une
        # HSC tombait en 500. Invisible pour la suite, qui tourne sur SQLite —
        # lequel n'applique PAS les longueurs de VARCHAR.
        try:
            with _init_conn() as _conn:
                _conn.execute(_text("ALTER TABLE softskills ALTER COLUMN niveau TYPE VARCHAR(50)"))
                _conn.commit()
                print("[DB] Colonne softskills.niveau élargie à VARCHAR(50)")
        except Exception:
            pass  # SQLite, déjà au bon type, ou verrou occupé

        # 3. Tables supplémentaires
        try:
            from Code.models.models import FileBlob
            FileBlob.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table file_blobs prête")
        except Exception as e:
            print(f"[DB] file_blobs check: {e}")

        try:
            from Code.models.models import AppSetting
            AppSetting.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table app_settings prête")
        except Exception as e:
            print(f"[DB] app_settings check: {e}")

        try:
            from Code.models.test_models import TestPage, TestCase, TestRun, TestResult
            for model in (TestPage, TestCase, TestRun, TestResult):
                model.__table__.create(db.engine, checkfirst=True)
            print("[DB] Tables test panel prêtes")
        except Exception as e:
            print(f"[DB] test panel tables: {e}")

        # ⚠️ « champion » a changé de sens : il désignait l'arbitre, c'est
        # désormais le coordinateur. Sans cette reprise, les comptes en service
        # PERDRAIENT leur droit de valider au premier démarrage du nouveau code.
        # Idempotente, et jouée avant de servir la moindre requête.
        try:
            from Code.permissions import migrer_anciens_champions
            repris = migrer_anciens_champions()
            if repris:
                print(f"[DB] {repris} compte(s) champion → coordinateur")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise des statuts: {e}")

        # ⚠️ Les rôles créés HORS de la carte (page RH, garants, imports) étaient
        # effacés au prochain enregistrement de leur carte. Ceux qui existent
        # déjà reçoivent la marque qui les protège — une seule fois.
        try:
            from Code.roles_permanents import reprendre_roles_hors_carte
            marques = reprendre_roles_hors_carte()
            if marques:
                print(f"[DB] {marques} rôle(s) hors carte protégé(s)")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise des rôles hors carte: {e}")

        # ⚠️ Un rôle appartenait à une CARTO : « Purchasing » existait autant de
        # fois qu'il y avait de cartos, avec ses propres titulaires. Il est
        # commun à l'entreprise — les doublons sont réunis, une seule fois.
        try:
            from Code.roles_communs import fusionner_doublons
            reunis = fusionner_doublons()
            if reunis:
                print(f"[DB] {reunis} rôle(s) en double réuni(s)")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] réunion des rôles: {e}")

        # ⚠️ Un outil appartenait lui aussi à une CARTO : « SAP » existait
        # autant de fois qu'il y avait de cartos qui l'emploient, et rien ne
        # disait où il servait. Il est commun à l'entreprise — les doublons
        # sont réunis, une seule fois. `tools/db/etat_outils.py` dit d'avance
        # ce que cette reprise va réunir, en lecture seule.
        try:
            from Code.outils_communs import fusionner_doublons as _fusion_outils
            outils_reunis = _fusion_outils()
            if outils_reunis:
                print(f"[DB] {outils_reunis} outil(s) en double réuni(s)")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] réunion des outils: {e}")

        try:
            from Code.entites_uniques import numeroter_doublons
            renommees = numeroter_doublons()
            for _id, _avant, _apres in renommees:
                print(f"[DB] entité #{_id} : « {_avant} » -> « {_apres} »")
            if renommees:
                print(f"[DB] {len(renommees)} carto(s) homonyme(s) numérotée(s)")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] numérotation des cartos homonymes: {e}")

        # ⚠️⚠️ LE SOCLE des cartos DÉJÀ en base. Elles sont en service : leurs
        # données sont officielles, et le défaut de la colonne ('saisie')
        # ouvrirait l'écriture directe dessus à tout champion. Une seule fois
        # — rejouée, elle validerait le socle de chaque carto qu'on est en
        # train de remplir (le défaut de `migrer_anciens_champions`, qui
        # promouvait tout champion créé APRÈS la reprise).
        try:
            from Code.socle_activites import reprendre_cartos_existantes
            reprises = reprendre_cartos_existantes()
            if reprises:
                print(f"[DB] {reprises} carto(s) existante(s) : socle validé")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise du socle des cartos: {e}")

        # ⚠️⚠️ L'ÉTAT DE LA CARTE des cartos DÉJÀ en base. Le défaut de la
        # colonne est 'creation' : sans cette reprise, des cartes validées
        # depuis des mois repasseraient en création, le bouton « Soumettre »
        # s'afficherait partout et le régime des propositions sauterait.
        # Une seule fois, marqueur en base — rejouée, elle remettrait en
        # création la carte qu'un champion est en train de dessiner.
        try:
            from Code.carto_validation import reprendre_cartos
            reprises = reprendre_cartos()
            if reprises:
                print(f"[DB] {reprises} carto(s) existante(s) : carte validée")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise de l'état des cartes: {e}")

        # L'accès NOMMÉ à une carto : une table neuve, créée comme les
        # autres au démarrage (`create_all` la couvre déjà sur une base
        # vierge ; ceci la rattrape sur une base en service).
        try:
            from Code.models.models import EntityUserAccess
            EntityUserAccess.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table entity_user_access prête")
        except Exception as e:
            print(f"[DB] entity_user_access check: {e}")

        try:
            from Code.models.models import RecentEvent
            RecentEvent.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table recent_events prête")
        except Exception as e:
            print(f"[DB] recent_events check: {e}")

        # La fenêtre de bienvenue mémorise par COMPTE ce qui a été lu : le
        # navigateur ne suffisait pas (voir Code/bienvenue.py).
        try:
            from Code.models.models import WelcomeSeen
            WelcomeSeen.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table welcome_seen prête")
        except Exception as e:
            print(f"[DB] welcome_seen check: {e}")

        # ── Paliers de performance (CDC — progression d'un collaborateur).
        # ⚠️ Les colonnes d'ABORD, les tables ensuite : `_safe_add_column` avale
        # ses erreurs (il ne sait pas distinguer « colonne déjà là » d'un DDL
        # invalide), et `_verifier_colonnes` doit pouvoir crier APRÈS.
        _safe_add_column("data", "norme_valeur", "DOUBLE PRECISION")
        _safe_add_column("data", "norme_unite", "VARCHAR(20)")
        _safe_add_column("data", "norme_sens", "VARCHAR(10)")
        # Le VERDICT du jour, figé sur le palier. Il se déduisait de la mesure
        # à chaque lecture, avec les seuils d'aujourd'hui : poser plus tard une
        # marche au-delà de la norme relisait tout le passé avec la nouvelle
        # frontière, et l'historique changeait rétroactivement.
        _safe_add_column("paliers_performance", "niveau_atteint", "INTEGER")
        try:
            from Code.models.models import PalierPerformance, SessionEvaluation
            for model in (SessionEvaluation, PalierPerformance):
                model.__table__.create(db.engine, checkfirst=True)
            print("[DB] Tables paliers de performance prêtes")
        except Exception as e:
            print(f"[DB] paliers check: {e}")

        # ── Le REGISTRE des notes posées à la main, en ajout seul.
        # `CompetencyEvaluation` porte l'état COURANT et s'écrase à chaque
        # enregistrement : sans ce registre, une sortie jugée à la main n'a
        # aucun historique, et sa courbe se réduit à un point.
        try:
            from Code.models.models import NoteEvaluation
            NoteEvaluation.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table notes_evaluation prête")
        except Exception as e:
            print(f"[DB] notes_evaluation check: {e}")

        # ⚠️ Les analyses d'AVANT la colonne : sans cette reprise, chacune
        # sortirait de tous les tableaux par période, et le nouvel écran
        # paraîtrait vide sur une instance en service — ce qui se lit comme
        # une perte de données. `created_at` n'est pas une devinette : c'est
        # le mois où l'analyse a été enregistrée.
        try:
            from Code.periode import reprendre_periodes
            reprises = reprendre_periodes()
            if reprises:
                print(f"[DB] {reprises} analyse(s) de temps : période reprise")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise des périodes: {e}")

        try:
            from Code.historique_notes import reprendre_notes_existantes
            reprises = reprendre_notes_existantes()
            if reprises:
                print(f"[DB] {reprises} note(s) reprise(s) dans le registre")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] reprise des notes: {e}")

        try:
            from Code.models.models import EntrepriseSettings
            EntrepriseSettings.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table entreprise_settings prête")
        except Exception as e:
            print(f"[DB] entreprise_settings check: {e}")

        try:
            from Code.models.models import CrossCartoLiaison
            CrossCartoLiaison.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table cross_carto_liaisons prête")
        except Exception as e:
            print(f"[DB] cross_carto_liaisons check: {e}")

        try:
            from Code.models.models import ResultCapabilityLink
            ResultCapabilityLink.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table result_capability_links prête")
        except Exception as e:
            print(f"[DB] result_capability_links check: {e}")

        try:
            from Code.models.models import ResultDiagnostic
            ResultDiagnostic.__table__.create(db.engine, checkfirst=True)
            print("[DB] Table result_diagnostics prête")
        except Exception as e:
            print(f"[DB] result_diagnostics check: {e}")

        try:
            from Code.models.models import (TechnicalDomain, ActivityTechnicalDomain,
                RoleActivityDomainRequirement, UserDomainLevel, HscLevelDescriptor)
            for _m in (TechnicalDomain, ActivityTechnicalDomain, RoleActivityDomainRequirement,
                       UserDomainLevel, HscLevelDescriptor):
                _m.__table__.create(db.engine, checkfirst=True)
            print("[DB] Tables V1.1 itér.2 (domaines + HSC) prêtes")
        except Exception as e:
            print(f"[DB] V1.1 itér.2 tables: {e}")

        # 4. Marquer les migrations Alembic comme appliquées (sans les exécuter)
        # db_upgrade() est intentionnellement absent : il attend un verrou PostgreSQL
        # pendant 10+ minutes si la colonne existe déjà → worker timeout → crash infini.
        try:
            with _init_conn() as _conn:
                _conn.execute(_text("DELETE FROM alembic_version"))
                _conn.execute(_text(
                    "INSERT INTO alembic_version (version_num) VALUES ('b2c3d4e5f6a7')"
                ))
                _conn.commit()
                print("[DB] alembic_version → b2c3d4e5f6a7")
        except Exception as e:
            print(f"[DB] alembic_version: {e}")

        # 5. Seed données de démonstration recent_events (opt-in : DEMO_SEED=1 —
        # une instance client démarre sur une base réellement vierge)
        try:
            import json as _json_seed
            from datetime import datetime as _datetime, timedelta
            from Code.models.models import RecentEvent as _RE
            if os.getenv("DEMO_SEED", "0") == "1" and _RE.query.count() == 0:
                _now = _datetime.utcnow()
                _seeds = [
                    _RE(event_type='activity_created',
                        icon='fa-solid fa-diagram-project',
                        label='Activité créée : Gestion des commandes',
                        created_at=_now - timedelta(days=3, hours=2),
                        detail=_json_seed.dumps({"name": "Gestion des commandes",
                                                  "description": "Traitement et suivi des commandes clients"}, ensure_ascii=False)),
                    _RE(event_type='activity_updated',
                        icon='fa-solid fa-pen-to-square',
                        label='Activité modifiée : Facturation',
                        created_at=_now - timedelta(days=2, hours=5),
                        detail=_json_seed.dumps({"changes": [
                            {"field": "Nom", "before": "Factures clients", "after": "Facturation"},
                            {"field": "Description", "before": "Émission des factures", "after": "Création, validation et envoi des factures clients"}
                        ]}, ensure_ascii=False)),
                    _RE(event_type='role_updated',
                        icon='fa-solid fa-pen-to-square',
                        label='Rôle modifié : Responsable Qualité',
                        created_at=_now - timedelta(hours=18),
                        detail=_json_seed.dumps({"changes": [
                            {"field": "Mission", "before": "Contrôle qualité", "after": "Assurer la conformité des processus aux standards ISO"}
                        ]}, ensure_ascii=False)),
                    _RE(event_type='tool_created',
                        icon='fa-solid fa-toolbox',
                        label='Outil créé : CRM Salesforce',
                        created_at=_now - timedelta(hours=6),
                        detail=_json_seed.dumps({"name": "CRM Salesforce",
                                                  "description": "Gestion de la relation client"}, ensure_ascii=False)),
                    _RE(event_type='tool_linked',
                        icon='fa-solid fa-link',
                        label='Outil associé : ERP SAP',
                        created_at=_now - timedelta(minutes=45),
                        detail=_json_seed.dumps({"tool": "ERP SAP", "task": "Saisie des commandes"}, ensure_ascii=False)),
                ]
                for _s in _seeds:
                    db.session.add(_s)
                db.session.commit()
                print("[DB] Données de démonstration recent_events insérées")
        except Exception as e:
            db.session.rollback()
            print(f"[DB] Seed recent_events: {e}")
        finally:
            db.session.remove()

        # 6. Bootstrap du premier compte : base sans aucun utilisateur (installation
        # neuve chez un client) + ADMIN_EMAIL/ADMIN_PASSWORD fournis → création
        # d'un administrateur. Ne fait rien dès qu'un utilisateur existe.
        try:
            from Code.models.models import User as _User
            from Code.security import hash_password as _hash_password
            _admin_email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
            _admin_pwd = os.getenv("ADMIN_PASSWORD")
            if _User.query.count() == 0:
                if _admin_email and _admin_pwd:
                    db.session.add(_User(
                        first_name=os.getenv("ADMIN_FIRST_NAME", "Admin"),
                        last_name=os.getenv("ADMIN_LAST_NAME", "OptiqFluent"),
                        email=_admin_email,
                        password=_hash_password(_admin_pwd),
                        status="administrateur",
                    ))
                    db.session.commit()
                    print(f"[BOOTSTRAP] Compte administrateur créé : {_admin_email}")
                    _scrub_admin_password()
                else:
                    print("[BOOTSTRAP] Aucun utilisateur en base et ADMIN_EMAIL/"
                          "ADMIN_PASSWORD absents — personne ne pourra se connecter. "
                          "Définir ces variables pour créer le premier compte.")
        except Exception as e:
            db.session.rollback()
            print(f"[BOOTSTRAP] Création admin: {e}")

        # 6ter. Rétention télémétrie OptiqPulse : les battements (1/min/user)
        # sont volumineux et n'ont d'intérêt que récents ; les événements
        # restent plus longtemps pour les tendances.
        try:
            from datetime import datetime as _dt, timedelta as _td
            from Code.models.models import UsageBeat as _UB, UsageEvent as _UE
            _UB.query.filter(_UB.ts < _dt.utcnow() - _td(days=90)).delete()
            _UE.query.filter(_UE.ts < _dt.utcnow() - _td(days=400)).delete()
            # Les demandes de réinitialisation anciennes ne servent plus ni au
            # débit ni à l'audit. Même traitement que les battements ci-dessus.
            from Code.models.models import PasswordReset as _PR
            _PR.query.filter(_PR.cree_le < _dt.utcnow() - _td(days=90)).delete()
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"[BOOTSTRAP] Purge télémétrie: {e}")

        # 7. Réinitialiser le pool — toutes les connexions du startup sont fermées
        # avant que le worker commence à traiter les requêtes HTTP
        db.engine.dispose()
        print("[DB] Pool connexions réinitialisé")

    # Secret key : jamais de valeur par défaut publique (cookies forgeables).
    # Sans SECRET_KEY, on génère un secret aléatoire éphémère : l'app démarre,
    # mais les sessions sautent à chaque redémarrage → la définir en production.
    _secret = os.getenv("SECRET_KEY")
    if not _secret:
        import secrets as _secrets
        _secret = _secrets.token_hex(32)
        print("[SECURITY] SECRET_KEY non définie — secret aléatoire éphémère généré "
              "(sessions invalidées à chaque redémarrage). Définir SECRET_KEY en production.")
    app.secret_key = _secret

    # Licence signée à expiration (active uniquement si REQUIRE_LICENSE=1 —
    # baké dans l'image distribuée aux clients, inactif en dev/tests)
    from Code.licensing import init_license_enforcement
    init_license_enforcement(app)

    # ⚠️ `/healthz` N'EST PAS JOIGNABLE de l'extérieur sur un `*.run.app` : le
    # frontend Google l'intercepte et sert sa PROPRE 404, la requête n'atteint
    # jamais l'application. Mesuré sur le pilote : cette 404 n'a ni cookie de
    # session Flask ni `x-cloud-trace-context`, alors qu'une route réellement
    # inconnue de l'app en porte. Le hub et pulse ont déjà basculé sur
    # `/health` pour cette raison ; le test de fumée du déploiement pilote,
    # lui, sondait encore `/healthz` — et échouait donc à CHAQUE livraison,
    # après un déploiement pourtant réussi. Un contrôle qui rougit toujours
    # n'est plus un contrôle : on finit par ne plus le lire.
    # `/healthz` est conservé : la sonde interne de Docker Compose et
    # `tools/test_install.sh` l'appellent en local, où rien ne s'interpose.
    @app.route("/healthz")
    @app.route("/health")
    def healthz():
        return "ok", 200

    @app.route("/")
    def home():
        return redirect(url_for("auth.login"))

    # Fermer proprement les connexions après chaque requête
    @app.teardown_appcontext
    def shutdown_session(exception=None):
        db.session.remove()

    return app


app = create_app()

if __name__ == "__main__":
    # IMPORTANT: use_reloader=False pour éviter "database is locked" avec SQLite
    # Le reloader crée 2 processus qui accèdent à la DB simultanément
    app.run(debug=app.config["DEBUG"], host="0.0.0.0",
            port=int(os.getenv("PORT", 8080)), use_reloader=False)
