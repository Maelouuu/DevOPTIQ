# -*- coding: utf-8 -*-
"""app.py — dernières branches du démarrage et de la porte des sessions périmées.

1. Au démarrage, deux reprises ponctuelles (`reprendre_cartos_existantes`,
   `reprendre_periodes`) annoncent dans le journal le nombre d'éléments
   repris. La suite ne voyait jamais que le cas « rien à reprendre » : on force
   un résultat positif, sur une base JETABLE (`tmp_path`).
2. Une session périmée qui demande une ressource `.json` (hors `/api`) doit
   recevoir un 401 JSON — un client JS ne sait pas suivre une redirection
   vers la page de connexion.
"""
import pytest

from Code.extensions import db

COMPTE_JETABLE = "t182.perime@devoptiq.com"


@pytest.fixture()
def demarrer(tmp_path, monkeypatch):
    import Code.app as app_module
    import Code.logstream as logstream

    monkeypatch.setattr(logstream, "init_logstream", lambda: None)
    cfg = tmp_path / "config"
    cfg.mkdir()
    monkeypatch.setattr(app_module, "CONFIG_DIR", str(cfg))
    monkeypatch.setattr(app_module, "CONFIG_ENV_PATH", str(cfg / "optiqfluent.env"))
    for var in ("SETUP_WIZARD", "REQUIRE_LICENSE", "ADMIN_EMAIL", "ADMIN_PASSWORD",
                "ADMIN_FIRST_NAME", "ADMIN_LAST_NAME", "DEMO_SEED", "SECRET_KEY",
                "DB_POOL_SIZE", "DB_MAX_OVERFLOW"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'reprises.db'}")
    apps = []

    def _go():
        a = app_module.create_app()
        a.config["TESTING"] = True
        apps.append(a)
        return a

    yield _go
    for a in apps:
        with a.app_context():
            db.session.remove()
            db.engine.dispose()


class TestReprisesAuDemarrage:

    def test_reprise_du_socle_annonce_le_nombre_de_cartos(self, demarrer, monkeypatch, capsys):
        import Code.socle_activites as socle
        monkeypatch.setattr(socle, "reprendre_cartos_existantes", lambda: 2)
        demarrer()
        assert "[DB] 2 carto(s) existante(s) : socle validé" in capsys.readouterr().out

    def test_reprise_des_periodes_annonce_le_nombre_d_analyses(self, demarrer, monkeypatch, capsys):
        import Code.periode as periode
        monkeypatch.setattr(periode, "reprendre_periodes", lambda: 4)
        demarrer()
        assert "[DB] 4 analyse(s) de temps : période reprise" in capsys.readouterr().out

    def test_aucune_reprise_aucun_message(self, demarrer, monkeypatch, capsys):
        import Code.periode as periode
        import Code.socle_activites as socle
        monkeypatch.setattr(socle, "reprendre_cartos_existantes", lambda: 0)
        monkeypatch.setattr(periode, "reprendre_periodes", lambda: 0)
        demarrer()
        out = capsys.readouterr().out
        assert "socle validé" not in out
        assert "période reprise" not in out


@pytest.fixture
def session_perimee(app):
    """Client dont la session porte une empreinte de mot de passe périmée,
    porte des sessions armée (désarmée par défaut dans la suite)."""
    from datetime import datetime

    from Code.models.models import User
    from Code.security import hash_password

    avant = app.config.get("PWD_SESSION_STRICTE")
    app.config["PWD_SESSION_STRICTE"] = True
    with app.app_context():
        u = User(first_name="T182", last_name="Perime", email=COMPTE_JETABLE,
                 password=hash_password("Motdepasse182!"), status="user",
                 password_changed_at=datetime.utcnow())
        db.session.add(u)
        db.session.commit()
        uid = u.id
    c = app.test_client()
    with c.session_transaction() as sess:
        sess["user_id"] = uid
        sess["user_email"] = COMPTE_JETABLE
        sess["pwd_at"] = "empreinte-perimee-182"
    yield c
    app.config["PWD_SESSION_STRICTE"] = avant
    with app.app_context():
        User.query.filter_by(id=uid).delete()
        db.session.commit()


class TestSessionPerimeeRessourceJson:

    def test_ressource_json_recoit_401_json(self, session_perimee):
        r = session_perimee.get("/ressource_inexistante_182.json")
        assert r.status_code == 401
        assert r.get_json() == {"error": "session_perimee"}

    def test_ressource_json_vide_la_session(self, session_perimee):
        session_perimee.get("/ressource_inexistante_182.json")
        with session_perimee.session_transaction() as sess:
            assert "user_id" not in sess

    def test_page_html_redirigee_vers_login(self, session_perimee):
        r = session_perimee.get("/page_quelconque_182", follow_redirects=False)
        assert r.status_code == 302
        assert "/login" in r.headers["Location"]
