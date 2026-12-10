# -*- coding: utf-8 -*-
"""Supprimer une entité, un compte ou un rôle sans laisser une ligne dans le vide.

Rapporté par le client le 2026-12-07, deux captures à l'appui :

    « J'ai fait un test dans Kunz car je voulais remettre tout à zéro. Or je
    n'ai pas pu supprimer l'entité "Production". […] dans l'onglet RH, je ne
    peux pas supprimer 3 rôles (alors que les autres l'ont été) et pourtant je
    n'ai aucun titulaire sur ces rôles. Du coup j'ai aussi essayé de supprimer
    les utilisateurs et là encore j'ai un message d'erreur. »

Les deux captures disent la même table :

    update or delete on table "data" violates foreign key constraint
      "notes_evaluation_data_id_fkey" on table "notes_evaluation"
    update or delete on table "users" violates foreign key constraint
      "notes_evaluation_user_id_fkey" on table "notes_evaluation"

⚠️⚠️ CE FICHIER NE NOMME PRESQUE AUCUNE TABLE, et c'est tout son intérêt.
Quatre fois déjà, une LISTE TENUE À LA MAIN a lâché — et chaque fois on a
ajouté les lignes manquantes, donc chaque fois la suivante est arrivée. Le
contrôle central (`TestAucuneLigneNePointeDansLeVide`) lit les clés étrangères
sur `db.metadata` et vérifie l'INVARIANT : après une suppression, aucune ligne
ne pointe un identifiant qui n'existe plus. Une table ajoutée demain y entre
toute seule, sans que personne ait à y penser.

⚠️ Et il mord sur SQLite, où le défaut est pourtant invisible : PostgreSQL
REFUSE l'écriture (d'où le 500 chez le client), SQLite l'accepte et laisse la
ligne orpheline. C'est elle qu'on compte. Le même invariant se lit donc des
deux côtés — un contrôle qui n'aurait tourné que sur PostgreSQL n'aurait
jamais tourné.
"""
import pytest

from Code.extensions import db


# ──────────────────────────────────────────────────────────────────────────
#  L'invariant : aucune ligne ne pointe dans le vide
# ──────────────────────────────────────────────────────────────────────────

def _fk():
    """Toutes les clés étrangères du schéma : (table, colonne, table_visée)."""
    out = []
    for t in db.metadata.sorted_tables:
        for c in t.columns:
            for k in c.foreign_keys:
                out.append((t, c, k.column.table, k.column))
    return out


def orphelines(app):
    """{ 'table.colonne': n } — les lignes qui pointent un identifiant absent.

    ⚠️ On relève AVANT et APRÈS, et on n'exige que l'absence de NOUVELLE
    orpheline : la base de test est partagée par toute la suite, et un autre
    fichier a pu en laisser. Exiger zéro dans l'absolu ferait dépendre ce
    contrôle de l'ordre des fichiers — c'est le défaut qu'on paie déjà
    ailleurs, pas un à reproduire.
    """
    out = {}
    with app.app_context():
        for (t, c, cible, col_cible) in _fk():
            n = db.session.execute(
                db.select(db.func.count()).select_from(t).where(
                    c.isnot(None),
                    db.not_(c.in_(db.select(col_cible))))).scalar()
            if n:
                out["%s.%s" % (t.name, c.name)] = n
    return out


def nouvelles(avant, apres):
    return {k: v for k, v in apres.items() if v > avant.get(k, 0)}


# ──────────────────────────────────────────────────────────────────────────
#  Un décor qui porte CE QUI A CASSÉ chez le client
# ──────────────────────────────────────────────────────────────────────────

MARQUE = "t195"


@pytest.fixture
def scene(app):
    """Une carto, deux comptes, un rôle — et tout ce qui pend à chacun.

    ⚠️ Le décor sème dans les tables NEUVES (le registre des notes, les
    paliers, les séances, les plans, les niveaux de domaine, les diagnostics)
    parce que ce sont elles qui manquaient aux trois cascades. Sans elles, le
    contrôle passerait au vert sans rien éprouver.
    """
    from datetime import date, datetime
    from Code.models.models import (
        Activities, Data, Entity, EntityUserAccess, NoteEvaluation,
        PalierPerformance, PlanFormation, ResultDiagnostic, Role,
        SessionEvaluation, TechnicalDomain, User, UserDomainLevel, UserRole,
    )
    from Code.security import hash_password

    with app.app_context():
        # ⚠️⚠️ `carto_etat` DIT ce que ce décor veut dire : une carto normale,
        # en service. Le défaut de la colonne est 'creation' — « reste à
        # dessiner » — et cette entité porte un `EntityUserAccess` : depuis le
        # 09/12, « en création + un compte nommé » veut dire « confiée à
        # quelqu'un », et `can_edit` retire alors le crayon à tous les autres,
        # la porte d'écriture comprise. Le sujet de ce fichier est la cascade
        # de SUPPRESSION, pas le régime de la carte : son décor doit le dire.
        # Même précédent que `socle_etat="valide"` dans test_112 et test_114.
        ent = Entity(name="%s carto" % MARQUE, carto_etat="valide")
        db.session.add(ent)
        db.session.flush()

        gens = []
        for n in ("un", "deux"):
            u = User(first_name=MARQUE, last_name=n,
                     email="%s.%s@t195.local" % (MARQUE, n),
                     password=hash_password("x"), status="user")
            db.session.add(u)
            gens.append(u)
        role = Role(name="%s role" % MARQUE, entity_id=ent.id)
        dom = TechnicalDomain(name_fr="%s dom" % MARQUE, entity_id=ent.id)
        db.session.add_all([role, dom])
        db.session.flush()

        act = Activities(name="%s act" % MARQUE, entity_id=ent.id)
        db.session.add(act)
        db.session.flush()
        sortie = Data(name="%s sortie" % MARQUE, type="output",
                      entity_id=ent.id, producer_activity_id=act.id)
        db.session.add(sortie)
        db.session.flush()

        u0, u1 = gens
        db.session.add_all([
            UserRole(user_id=u0.id, role_id=role.id, manager_id=u1.id),
            EntityUserAccess(entity_id=ent.id, user_id=u0.id),
            # Le registre des notes : la table des DEUX captures du client.
            NoteEvaluation(user_id=u0.id, activity_id=act.id,
                           data_id=sortie.id, role_id=role.id,
                           eval_number="2", niveau=2,
                           evaluator_user_id=u1.id),
            PalierPerformance(user_id=u0.id, activity_id=act.id,
                              data_id=sortie.id, role_id=role.id,
                              cible_valeur=5.0,
                              evaluateur_user_id=u1.id),
            SessionEvaluation(user_id=u0.id, role_id=role.id,
                              date_prevue=date.today(),
                              developpeur_user_id=u1.id),
            PlanFormation(user_id=u0.id, role_id=role.id, auteur_id=u1.id,
                          parametres="{}"),
            UserDomainLevel(user_id=u0.id, domain_id=dom.id,
                            demonstrated_level=2,
                            evaluator_user_id=u1.id),
            ResultDiagnostic(entity_id=ent.id, activity_id=act.id,
                             data_id=sortie.id, user_id=u0.id,
                             validated_by=u1.id),
        ])
        db.session.commit()
        d = {"entite": ent.id, "act": act.id, "data": sortie.id,
             "role": role.id, "dom": dom.id,
             "u0": u0.id, "u1": u1.id}

    yield d

    # ⚠️ On rend la base telle qu'on l'a trouvée : les lignes écrites ET
    #   celles qui pointent ce qu'on efface. Un décor qui laisse une tâche
    #   orpheline fait échouer un fichier qui ne parle pas du sujet — SQLite
    #   réemploie l'identifiant libéré.
    with app.app_context():
        from Code.suppression import nettoyer_references
        for nom, ids in (("entities", [d["entite"]]),
                         ("users", [d["u0"], d["u1"]]),
                         ("roles", [d["role"]]),
                         ("technical_domains", [d["dom"]]),
                         ("activities", [d["act"]]),
                         ("data", [d["data"]])):
            t = db.metadata.tables[nom]
            nettoyer_references(nom, db.select(t.c.id).where(t.c.id.in_(ids)))
            db.session.execute(t.delete().where(t.c.id.in_(ids)))
        db.session.commit()


def _cli(app, uid):
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
    return c


def _admin(app):
    from Code.models.models import User
    with app.app_context():
        u = User.query.filter_by(status="admin").first()
        if u is None:
            u = User.query.first()
            u.status = "admin"
            db.session.commit()
        return u.id


# ──────────────────────────────────────────────────────────────────────────
#  LE contrôle : il ne nomme aucune table
# ──────────────────────────────────────────────────────────────────────────

class TestAucuneLigneNePointeDansLeVide:
    """L'invariant, relevé sur le schéma — et non sur une liste écrite à la main."""

    def test_supprimer_un_COMPTE_ne_laisse_rien(self, app, scene):
        from Code.models.models import User
        avant = orphelines(app)
        with app.app_context():
            from Code.suppression import supprimer_compte
            supprimer_compte(db.session.get(User, scene["u0"]))
            db.session.commit()
        assert nouvelles(avant, orphelines(app)) == {}

    def test_supprimer_un_ROLE_ne_laisse_rien(self, app, scene):
        from Code.models.models import Role
        avant = orphelines(app)
        with app.app_context():
            from Code.suppression import supprimer_role
            supprimer_role(db.session.get(Role, scene["role"]))
            db.session.commit()
        assert nouvelles(avant, orphelines(app)) == {}

    def test_supprimer_une_ENTITE_ne_laisse_rien(self, app, scene):
        avant = orphelines(app)
        c = _cli(app, _admin(app))
        r = c.delete("/activities/api/entities/%d" % scene["entite"])
        assert r.status_code == 200, r.get_data(as_text=True)
        assert nouvelles(avant, orphelines(app)) == {}

    def test_le_DECOR_porte_vraiment_de_quoi_casser(self, app, scene):
        """⚠️ Garde-fou de VOLUME : sans lignes à casser, les trois cas
        ci-dessus passeraient au vert sans rien éprouver."""
        from Code.models.models import (NoteEvaluation, PalierPerformance,
                                        PlanFormation, SessionEvaluation)
        with app.app_context():
            for m in (NoteEvaluation, PalierPerformance, SessionEvaluation,
                      PlanFormation):
                assert m.query.filter_by(user_id=scene["u0"]).count() >= 1, m


# ──────────────────────────────────────────────────────────────────────────
#  Le plan suit le schéma, pas une liste
# ──────────────────────────────────────────────────────────────────────────

class TestLePlanSuitLeSCHEMA:

    def test_chaque_cle_etrangere_est_TRAITEE(self, app):
        """Aucune colonne pointant `users` ou `roles` n'est laissée de côté."""
        from Code.suppression import plan_de_suppression, references_vers
        with app.app_context():
            for cible in ("users", "roles"):
                traitees = {(t, c) for (t, c, _) in plan_de_suppression(cible)}
                for (t, c, _n) in references_vers(cible):
                    assert (t, c) in traitees, "%s.%s oubliée" % (t, c)

    def test_NOT_NULL_efface_et_NULLABLE_detache(self, app):
        """La règle EST le schéma : c'est ce qui la rend impossible à oublier."""
        from Code.suppression import plan_de_suppression, references_vers
        with app.app_context():
            for cible in ("users", "roles"):
                nul = {(t, c): n for (t, c, n) in references_vers(cible)}
                for (t, c, quoi) in plan_de_suppression(cible):
                    if (t, c) in nul:
                        attendu = "detacher" if nul[(t, c)] else "effacer"
                        assert quoi == attendu, "%s.%s" % (t, c)

    def test_les_enfants_partent_AVANT_leurs_parents(self, app):
        """⚠️ Effacer une analyse de rôle viole la clé de ses LIGNES, qui ne
        connaissent pas le rôle. Sans la récursion, la suppression échoue sur
        une table que le plan ne mentionne même pas."""
        from Code.suppression import plan_de_suppression
        with app.app_context():
            p = [(t, c) for (t, c, q) in plan_de_suppression("roles")
                 if q == "effacer"]
            noms = [t for (t, _c) in p]
            assert "time_role_line" in noms and "time_role_analysis" in noms
            assert noms.index("time_role_line") < noms.index("time_role_analysis")

    def test_le_plan_est_CONSEQUENT(self, app):
        """⚠️ Garde-fou de volume : un plan vide passerait tout le reste."""
        from Code.suppression import plan_de_suppression
        with app.app_context():
            assert len(plan_de_suppression("users")) >= 20
            assert len(plan_de_suppression("roles")) >= 10


# ──────────────────────────────────────────────────────────────────────────
#  Les deux portes du rôle
# ──────────────────────────────────────────────────────────────────────────

class TestLesDeuxPortesDuRole:
    """⚠️ Deux routes supprimaient un rôle, et elles ne faisaient pas la même
    chose : l'une exigeait l'administrateur et nettoyait deux tables, l'autre
    n'exigeait RIEN et ne nettoyait RIEN."""

    def test_la_page_RH_exige_l_administrateur(self, app, scene):
        """⚠⚠ Un COORDINATEUR, pas un `user`.

        Le `before_request` du blueprint ferme déjà toute écriture à qui n'a
        pas `can_access_rh` : avec un simple `user`, ce cas passe au vert
        même la garde retirée — vérifié. Un cliquet qui passe parce qu'une
        AUTRE garde répond n'éprouve rien. Le coordinateur, lui, franchit la
        porte du blueprint et c'est bien cette garde-ci qui l'arrête.
        """
        from Code.models.models import Role, User
        with app.app_context():
            u = db.session.get(User, scene["u1"])
            u.status = "coordinateur"
            db.session.commit()
        c = _cli(app, scene["u1"])
        r = c.post("/gestion_rh/delete_role/%d" % scene["role"])
        assert r.status_code == 403, r.get_data(as_text=True)
        with app.app_context():
            assert db.session.get(Role, scene["role"]) is not None

    def test_la_page_RH_supprime_SANS_orpheline(self, app, scene):
        from Code.models.models import Role
        avant = orphelines(app)
        c = _cli(app, _admin(app))
        r = c.post("/gestion_rh/delete_role/%d" % scene["role"])
        assert r.status_code == 200, r.get_data(as_text=True)
        with app.app_context():
            assert db.session.get(Role, scene["role"]) is None
        assert nouvelles(avant, orphelines(app)) == {}

    def test_la_page_ROLES_supprime_SANS_orpheline(self, app, scene):
        from Code.models.models import Role
        avant = orphelines(app)
        c = _cli(app, _admin(app))
        r = c.delete("/roles/%d" % scene["role"])
        assert r.status_code == 200, r.get_data(as_text=True)
        with app.app_context():
            assert db.session.get(Role, scene["role"]) is None
        assert nouvelles(avant, orphelines(app)) == {}

    def test_le_bouton_de_la_page_RH_suit_la_meme_regle(self):
        """Le masquage n'est pas une sécurité, mais un bouton qui échoue
        toujours est pire que pas de bouton."""
        import io
        import os
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = io.open(os.path.join(racine, "static/js/gestion_rh.js"),
                     encoding="utf-8").read()
        i = js.index("async function supprimerRole")
        assert "(D.droits || {}).admin" in js[i:i + 400]
        j = js.index("data-suppr=")
        assert "(D.droits || {}).admin" in js[max(0, j - 300):j]


# ──────────────────────────────────────────────────────────────────────────
#  Le site le plus grave : à CHAQUE sauvegarde de carto
# ──────────────────────────────────────────────────────────────────────────

class TestEnregistrerLaCartoNeCasseRien:
    """⚠️⚠️ `_do_sync` efface les rôles que la carte ne porte plus, et il avait
    SA propre liste : quatre clés étrangères sur onze. Il tourne à chaque
    enregistrement de carto — une violation y fait échouer la sauvegarde
    ENTIÈRE, et c'est la cinquième liste à la main qui lâche dans ce dépôt.

    ⚠️ Trouvé en CHERCHANT (`grep` sur tout `Code/`), pas en suivant le
    signalement du client : il n'avait pas rapporté ce symptôme-là.
    """

    def test_un_role_qui_quitte_la_carte_emporte_ce_qui_pend(self, app, scene):
        from Code.models.models import PlanFormation, Role
        from Code.routes.cartography_editor import _do_sync

        with app.app_context():
            # Le rôle ne tient plus rien — `est_utilise` est donc faux — mais
            # il porte un plan de formation, que cette liste ignorait.
            from Code.models.models import UserRole
            UserRole.query.filter_by(role_id=scene["role"]).delete()
            db.session.commit()
            assert PlanFormation.query.filter_by(
                role_id=scene["role"]).count() >= 1, "le décor ne joue pas le cas"

        avant = orphelines(app)
        with app.app_context():
            # Un diagramme VIDE : la carte ne porte plus aucune bande, donc
            # plus aucun rôle. C'est le geste « j'enregistre ma carto ».
            from Code.models.models import Entity
            _do_sync(db.session.get(Entity, scene["entite"]),
                     {"shapes": [], "bands": [], "connections": [],
                      "groups": []})
            db.session.commit()
            assert db.session.get(Role, scene["role"]) is None
        assert nouvelles(avant, orphelines(app)) == {}

    def test_le_CLONE_du_panel_non_plus(self, app, scene):
        """⚠️ Le panel vide la cible avant d'y copier la source, et il
        effaçait ses rôles par un `delete` nu. Il tourne sur l'instance, donc
        sur PostgreSQL : onze clés étrangères y attendaient.

        ⚠️ Le cliquet appelle `/testpanel/admin/clone_entity` pour de vrai :
        la cible est NOTRE carto, dont le rôle porte un plan de formation.
        """
        from Code.models.models import Entity, Role
        with app.app_context():
            src = Entity(name="%s source" % MARQUE)
            db.session.add(src)
            db.session.commit()
            src_id = src.id
        avant = orphelines(app)
        try:
            c = _cli(app, _admin(app))
            r = c.post("/testpanel/admin/clone_entity",
                       json={"source_id": src_id, "target_id": scene["entite"]})
            assert r.status_code == 200, r.get_data(as_text=True)
            with app.app_context():
                assert db.session.get(Role, scene["role"]) is None
            assert nouvelles(avant, orphelines(app)) == {}
        finally:
            with app.app_context():
                from Code.suppression import nettoyer_references
                t = db.metadata.tables["entities"]
                nettoyer_references(
                    "entities", db.select(t.c.id).where(t.c.id == src_id))
                db.session.execute(t.delete().where(t.c.id == src_id))
                db.session.commit()


# ──────────────────────────────────────────────────────────────────────────
#  Ce que le client a vraiment fait
# ──────────────────────────────────────────────────────────────────────────

class TestLeParcoursDuClient:

    def test_supprimer_le_COMPTE_par_la_route(self, app, scene):
        from Code.models.models import User
        avant = orphelines(app)
        c = _cli(app, _admin(app))
        r = c.post("/comptes/delete/%d" % scene["u0"],
                   follow_redirects=False)
        assert r.status_code in (200, 302), r.get_data(as_text=True)
        with app.app_context():
            assert db.session.get(User, scene["u0"]) is None
        assert nouvelles(avant, orphelines(app)) == {}

    def test_un_role_SANS_titulaire_mais_qui_porte_un_plan(self, app, scene):
        """⚠️ Le cas exact du client : « je ne peux pas supprimer 3 rôles et
        pourtant je n'ai aucun titulaire ». `est_utilise` ne regarde que les
        titulaires, les activités et les tâches — un plan de formation, une
        exigence de domaine ou une analyse de temps lui échappent."""
        from Code.models.models import PlanFormation, Role, UserRole
        with app.app_context():
            UserRole.query.filter_by(role_id=scene["role"]).delete()
            db.session.commit()
            from Code.roles_communs import est_utilise
            r = db.session.get(Role, scene["role"])
            assert not est_utilise(r), "le décor ne joue pas le cas du client"
            assert PlanFormation.query.filter_by(
                role_id=scene["role"]).count() >= 1
        avant = orphelines(app)
        c = _cli(app, _admin(app))
        rep = c.delete("/roles/%d" % scene["role"])
        assert rep.status_code == 200, rep.get_data(as_text=True)
        assert nouvelles(avant, orphelines(app)) == {}
