# -*- coding: utf-8 -*-
"""Gestion RH — les écritures refusées à qui n'a pas le droit `acces_rh`.

`/gestion_rh` est EXEMPTÉ de la porte d'écriture générale (`Code/ecriture.py`) ;
c'est le `before_request` du blueprint (`_ecriture_reservee_rh`) qui exige
`can_access_rh` pour toute écriture. Ces cas tiennent la règle sur les quatre
routes d'affectation (`role_carto`, `role_cartos`, `role_dev`, `dev_scope`) :
403 pour un simple `user`, 401 sans compte.

⚠️ Constat (01/12/2026) : les contrôles PROPRES à ces routes (gestion_rh.py
l. 704, 706, 840, 914, 960) sont désormais masqués par cette garde de
blueprint — défense en profondeur, inatteignable. Ces tests ne les couvrent
donc pas ; ils éprouvent le comportement, quelle que soit la garde qui répond.

On vérifie le code ET l'absence d'effet (aucune ligne `user_roles` modifiée).
Comptes et rôles jetables, nettoyés après chaque test.
"""
import uuid

import pytest

from Code.extensions import db

pytestmark = pytest.mark.gestion_rh


@pytest.fixture()
def decor(app, ids):
    from Code.models.models import Role, User, UserRole
    from Code.security import hash_password

    tag = uuid.uuid4().hex[:8]
    with app.app_context():
        role = Role(entity_id=ids["entity_id"], name=f"T184 Rôle {tag}")
        simple = User(first_name="T184", last_name=f"Simple{tag}",
                      email=f"t184.simple.{tag}@devoptiq.com",
                      password=hash_password("Motdepasse184!"), status="user")
        db.session.add_all([role, simple])
        db.session.flush()
        db.session.add(UserRole(user_id=simple.id, role_id=role.id))
        db.session.commit()
        d = {"role": role.id, "simple": simple.id, "email": simple.email,
             "entity": ids["entity_id"]}
    yield d
    with app.app_context():
        db.session.rollback()
        UserRole.query.filter_by(user_id=d["simple"]).delete()
        User.query.filter_by(id=d["simple"]).delete()
        Role.query.filter_by(id=d["role"]).delete()
        db.session.commit()


@pytest.fixture()
def client_simple(app, decor):
    c = app.test_client()
    with c.session_transaction() as sess:
        sess["user_id"] = decor["simple"]
        sess["user_email"] = decor["email"]
        sess["active_entity_id"] = decor["entity"]
    return c


def _ligne(app, decor):
    from Code.models.models import UserRole
    with app.app_context():
        ur = UserRole.query.filter_by(user_id=decor["simple"], role_id=decor["role"]).one()
        return {"manager_id": ur.manager_id,
                "entity_id": getattr(ur, "entity_id", None)}


class TestRoleCartoRefuse:

    def test_sans_compte_401(self, app, decor):
        c = app.test_client()
        r = c.post("/gestion_rh/role_carto",
                   json={"user_id": decor["simple"], "role_id": decor["role"],
                         "entity_id": decor["entity"]})
        # Arrêté en amont par la porte d'écriture (compte absent), avant même
        # le contrôle propre à la route : 401 dans les deux cas.
        assert r.status_code == 401

    def test_simple_utilisateur_403_lecture_seule(self, app, decor, client_simple):
        avant = _ligne(app, decor)
        r = client_simple.post("/gestion_rh/role_carto",
                               json={"user_id": decor["simple"], "role_id": decor["role"],
                                     "entity_id": decor["entity"]})
        assert r.status_code == 403
        assert r.get_json()["code"] == "lecture_seule"
        assert _ligne(app, decor) == avant


class TestAutresEcrituresRefusees:

    def test_role_cartos_403(self, decor, client_simple):
        r = client_simple.post("/gestion_rh/role_cartos",
                               json={"role_id": decor["role"], "entity_ids": [decor["entity"]]})
        assert r.status_code == 403
        assert r.get_json()["error"] == "Accès refusé"

    def test_role_dev_403_sans_effet(self, app, decor, client_simple):
        avant = _ligne(app, decor)
        r = client_simple.post("/gestion_rh/role_dev",
                               json={"user_id": decor["simple"], "role_id": decor["role"],
                                     "dev_id": decor["simple"]})
        assert r.status_code == 403
        assert _ligne(app, decor) == avant

    def test_dev_scope_403(self, decor, client_simple):
        r = client_simple.post("/gestion_rh/dev_scope",
                               json={"dev_id": decor["simple"], "role_ids": [decor["role"]]})
        assert r.status_code == 403
        assert r.get_json()["error"] == "Accès refusé"

    def test_sans_compte_dev_scope_refuse(self, app, decor):
        r = app.test_client().post("/gestion_rh/dev_scope",
                                   json={"dev_id": decor["simple"], "role_ids": []})
        assert r.status_code == 401
