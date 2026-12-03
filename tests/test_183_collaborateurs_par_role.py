# -*- coding: utf-8 -*-
"""Compétences — collaborateurs rattachés PAR RÔLE (`user_roles.manager_id`).

`GET /competences/collaborators/<manager_id>` réunit deux rattachements :
`users.manager_id` (global) et `user_roles.manager_id` (par rôle). La suite ne
couvrait que le premier : un collaborateur rattaché uniquement via un de ses
rôles n'était jamais éprouvé, pas plus que le dédoublonnage ni la ligne
orpheline (rattachement vers un compte disparu).

Données dédiées (comptes + rôle jetables), nettoyées après chaque test.
"""
import uuid

import pytest

from Code.extensions import db

pytestmark = pytest.mark.competences


@pytest.fixture()
def scene(app, ids):
    from Code.models.models import Role, User, UserRole
    from werkzeug.security import generate_password_hash

    m = uuid.uuid4().hex[:8]
    with app.app_context():
        role = Role(name="Role183_" + m, entity_id=ids["entity_id"])
        role2 = Role(name="Role183b_" + m, entity_id=ids["entity_id"])
        dev = User(first_name="Dev", last_name="Z183", email=f"dev183_{m}@test.local",
                   password=generate_password_hash("Pass183!"), status="user")
        par_role = User(first_name="Alice", last_name="B183", email=f"a183_{m}@test.local",
                        password=generate_password_hash("Pass183!"), status="user")
        db.session.add_all([role, role2, dev, par_role])
        db.session.flush()
        direct = User(first_name="Bruno", last_name="C183", email=f"b183_{m}@test.local",
                      password=generate_password_hash("Pass183!"), status="user",
                      manager_id=dev.id)
        db.session.add(direct)
        db.session.flush()
        db.session.add(UserRole(user_id=par_role.id, role_id=role.id, manager_id=dev.id))
        db.session.commit()
        d = {"role": role.id, "role2": role2.id, "dev": dev.id,
             "par_role": par_role.id, "direct": direct.id}
    yield d
    with app.app_context():
        UserRole.query.filter(UserRole.role_id.in_([d["role"], d["role2"]])).delete(
            synchronize_session=False)
        for uid in (d["direct"], d["par_role"], d["dev"]):
            User.query.filter_by(id=uid).delete()
        Role.query.filter(Role.id.in_([d["role"], d["role2"]])).delete(
            synchronize_session=False)
        db.session.commit()


def _ids(r):
    assert r.status_code == 200
    return [c["id"] for c in r.get_json()]


class TestCollaborateursParRole:

    def test_collaborateur_rattache_par_role_seulement_est_liste(self, auth_client, scene):
        assert scene["par_role"] in _ids(auth_client.get(f"/competences/collaborators/{scene['dev']}"))

    def test_rattachements_global_et_par_role_reunis_et_tries(self, auth_client, scene):
        corps = auth_client.get(f"/competences/collaborators/{scene['dev']}").get_json()
        assert [c["last_name"] for c in corps] == ["B183", "C183"]

    def test_double_rattachement_liste_une_seule_fois(self, app, auth_client, scene):
        from Code.models.models import UserRole
        with app.app_context():
            db.session.add(UserRole(user_id=scene["direct"], role_id=scene["role2"],
                                    manager_id=scene["dev"]))
            db.session.commit()
        ids = _ids(auth_client.get(f"/competences/collaborators/{scene['dev']}"))
        assert ids.count(scene["direct"]) == 1
        assert len(ids) == 2

    def test_rattachement_vers_compte_disparu_ignore(self, app, auth_client, scene):
        from Code.models.models import UserRole
        fantome = 987650000 + scene["dev"]
        with app.app_context():
            db.session.add(UserRole(user_id=fantome, role_id=scene["role2"],
                                    manager_id=scene["dev"]))
            db.session.commit()
        ids = _ids(auth_client.get(f"/competences/collaborators/{scene['dev']}"))
        assert fantome not in ids
        assert sorted(ids) == sorted([scene["par_role"], scene["direct"]])

    def test_autre_manager_ne_voit_pas_ces_collaborateurs(self, auth_client, scene):
        assert _ids(auth_client.get(f"/competences/collaborators/{scene['par_role']}")) == []
