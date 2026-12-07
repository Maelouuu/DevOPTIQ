# -*- coding: utf-8 -*-
"""« L'import global ne récupère que les tâches, pas ce qu'il y a à l'intérieur. »

Signalé par le pilote, avec son vrai fichier (`PM_Harmonized MAP_Task List`,
186 lignes, 10 colonnes : ID · Department · Activity · Guarantor · Task · Tool ·
Doer · Approver · Skills/ Knowleged · MISC).

⚠️⚠️ MESURÉ AVANT de corriger quoi que ce soit, en rejouant le pipeline du hub
sur ce fichier : les données ARRIVAIENT bien — 185 tâches, 107 outils pour
260 liens, 52 rôles pour **181 liens de tâche**, 251 compétences. Ce n'est donc
pas la lecture qui perdait quelque chose.

Ce qui ne se LISAIT pas, c'était le statut :

    brut (en base)   | libellé FR  | libellé EN  | classe CSS  | CSS déclarée ?
    Réalisateur      | Réalisateur | Doer        | realisateur | oui
    executant        | executant   | executant   | executant   | NON
    approbateur      | Approbateur | Approver    | approbateur | oui
    Approver         | Approbateur | Approver    | approver    | NON
    Doer             | Réalisateur | Doer        | doer        | NON

`injecter_groupes` écrivait `status='executant'` — un TROISIÈME dialecte, que
`_ROLE_STATUTS` ne reconnaissait pas : le badge d'un réalisateur importé
s'affichait brut (« executant ») et sans couleur, dans les deux langues. 137
liens sur ce fichier. C'est le « on ne récupère pas les doer / approver ».

Et la colonne « Skills / Knowledge » allait en bloc dans `Competency`, alors
qu'elle mélange une CONNAISSANCE (un savoir) et une PRATIQUE (un savoir-faire).
L'IA dit lequel des deux ; l'utilisateur garde ou corrige.
"""
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GABARITS = os.path.join(RACINE, "Code", "routes", "templates")
STATIC = os.path.join(RACINE, "static")


def _lire(*bouts):
    chemin = os.path.join(*bouts)
    if not os.path.exists(chemin):
        pytest.skip("fichier absent (arbre d'image) : " + chemin)
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _js_nu(src):
    """Sans les commentaires.

    ⚠️ Un commentaire qui explique une garde la CITE forcément : sans ce
    nettoyage, le contrôle s'attrape sur sa propre explication. C'est la
    treizième fois que ce piège se présente dans ce dépôt.
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


def _py_nu(src):
    """Sans les commentaires ni les docstrings.

    ⚠️ Un commentaire qui explique le dialecte le CITE forcément — celui de
    `_ROLE_STATUTS` le fait — et le contrôle s'attraperait dessus.
    """
    src = re.sub(r'"""[\s\S]*?"""', '""', src)
    src = re.sub(r"'''[\s\S]*?'''", "''", src)
    return re.sub(r"^\s*#.*$", "", src, flags=re.M)


def _sources_py(*dossiers):
    """Les sources Python des dossiers donnés — vides dans l'arbre d'image."""
    out = []
    for d in dossiers:
        for dirpath, _, noms in os.walk(os.path.join(RACINE, d)):
            for n in noms:
                if n.endswith(".py"):
                    out.append(os.path.join(dirpath, n))
    return out


def _jinja_nu(src):
    src = re.sub(r"\{#.*?#\}", "", src, flags=re.S)
    return re.sub(r"<!--.*?-->", "", src, flags=re.S)


def _corps_js(src, nom):
    """Le corps d'une fonction JS, borné sur SA propre accolade."""
    i = src.index("function %s(" % nom)
    j = src.index("{", i)
    p, k = 0, j
    while k < len(src):
        if src[k] == "{":
            p += 1
        elif src[k] == "}":
            p -= 1
            if p == 0:
                return src[j:k + 1]
        k += 1
    raise AssertionError("corps de %s non borné" % nom)


# Un échantillon de la FORME du fichier du pilote : l'activité, le garant et le
# département ne sont écrits que sur la première ligne de leur bloc, le doer et
# l'approbateur ne sont pas toujours là, et les listes sont séparées par des
# virgules.
LIGNES = [
    ["ID", "Department", "Activity", "Guarantor", "Task", "Tool", "Doer",
     "Approver", "Skills/ Knowleged", "MISC"],
    ["1", "Project Management", "Kick Off T193", "OPM", "Finaliser l'équipe",
     "Outlook, Excel", "OPM", "", "Stakeholder Identification, Communication",
     "vu en revue"],
    ["", "", "", "", "Partager le dossier", "Excel", "PDE", "PDE Team Leader",
     "Standards Knowledge", ""],
]


@pytest.fixture
def scene(app, auth_client, ids):
    """Une activité au nom unique, vide, prête à recevoir l'import.

    ⚠️⚠️ Son PROPRE décor, rendu en partant : la base et la session sont
    partagées par toute la suite, et SQLite RÉEMPLOIE le rowid libéré par une
    activité effacée. Tout ce qui pointe l'activité part donc avec elle — les
    tâches, mais aussi les lignes d'`activity_roles`.

    Première écriture : seules les tâches étaient nettoyées. Le lien `Garant`
    que l'import pose restait orphelin, l'activité de `test_24` héritait du
    rowid et donc du lien, et ce fichier-là tombait sur
    « la carto a posé un garant toute seule » — trois fichiers plus loin, sur
    un sujet qui n'a rien à voir. Le symptôme ne désigne jamais sa cause.

    ⚠️⚠️ Et la SESSION du client partagé est rendue elle aussi. Un cas d'ici
    pose `active_entity_id` sur cette carto ; une fois la carto effacée,
    `test_16` repartait sur une entité qui n'existe plus et son import rendait
    400 — « Aucune entité active », dans un fichier qui ne parle pas du sujet.
    Deuxième façon de polluer, même journée.
    """
    from Code.extensions import db
    from Code.models.models import (Activities, Competency, Entity, Role,
                                    Savoir, SavoirFaire, Task, Tool,
                                    activity_roles, task_roles, task_tools)

    with auth_client.session_transaction() as s:
        entite_avant = s.get("active_entity_id")

    with app.app_context():
        e = Entity(name="Carto T193", owner_id=ids["user_id"])
        db.session.add(e)
        db.session.flush()
        a = Activities(entity_id=e.id, name="Kick Off T193")
        db.session.add(a)
        db.session.commit()
        d = {"entity": e.id, "activite": a.id}

    yield d

    with app.app_context():
        tids = [x.id for x in Task.query.filter_by(activity_id=d["activite"]).all()]
        for tid in tids:
            db.session.execute(task_roles.delete().where(task_roles.c.task_id == tid))
            db.session.execute(task_tools.delete().where(task_tools.c.task_id == tid))
        db.session.execute(activity_roles.delete().where(
            activity_roles.c.activity_id == d["activite"]))
        db.session.flush()
        for modele in (Task, Competency, Savoir, SavoirFaire):
            for obj in modele.query.filter_by(activity_id=d["activite"]).all():
                db.session.delete(obj)
        db.session.flush()
        for obj in Role.query.filter_by(entity_id=d["entity"]).all():
            db.session.delete(obj)
        for obj in Tool.query.filter_by(entity_id=d["entity"]).all():
            db.session.delete(obj)
        act = db.session.get(Activities, d["activite"])
        if act is not None:
            db.session.delete(act)
        db.session.flush()
        ent = db.session.get(Entity, d["entity"])
        if ent is not None:
            db.session.delete(ent)
        db.session.commit()

    with auth_client.session_transaction() as s:
        if entite_avant is None:
            s.pop("active_entity_id", None)
        else:
            s["active_entity_id"] = entite_avant


def _lire_part(app, scene, lignes=None):
    """Ce que la fenêtre d'import lit de ces lignes : la part `taches`."""
    from Code.routes import import_hub as H
    with app.test_request_context("/"):
        from flask import session as S
        S["lang"] = "fr"
        return H._analyser_feuille(
            "0:Sheet1", "f.xlsx", "Sheet1", lignes or LIGNES,
            ["taches", "roles", "outils"], False)


def _importer(app, scene, part, natures=None):
    from Code.extensions import db
    from Code.models.models import Entity
    from Code.routes import import_hub as H
    with app.test_request_context("/"):
        from flask import session as S
        S["lang"] = "fr"
        e = db.session.get(Entity, scene["entity"])
        res = H._importer_taches(part["lignes"], [e], {}, natures or {})
        db.session.commit()
    return res


# ═════════════════════════════════════════════════════════════════════════════
#  A · Le statut d'un rôle de tâche : un seul dialecte
# ═════════════════════════════════════════════════════════════════════════════

class TestUnSeulDialecteDeStatut:

    def test_l_import_ecrit_le_statut_CANONIQUE(self, app, scene):
        """⚠️⚠️ Le défaut rapporté. `'executant'` n'était reconnu par personne."""
        from Code.extensions import db
        from Code.models.models import Task, task_roles
        part = _lire_part(app, scene)
        _importer(app, scene, part)
        with app.app_context():
            tids = [x.id for x in Task.query.filter_by(
                activity_id=scene["activite"]).all()]
            statuts = {r.status for r in db.session.execute(
                task_roles.select().where(task_roles.c.task_id.in_(tids))).fetchall()}
        assert statuts, "aucun rôle de tâche écrit : le doer n'arrive pas"
        assert "executant" not in statuts, (
            "l'import écrit encore son propre dialecte : le badge s'affichera "
            "brut et sans couleur")
        assert statuts <= {"Réalisateur", "Approbateur"}, statuts
        assert "Réalisateur" in statuts and "Approbateur" in statuts, statuts

    def test_le_statut_ecrit_est_celui_de_l_ECRAN(self):
        """⚠️ La valeur canonique vit à UN endroit. Le `<select>` de la fiche
        d'activité et `STATUTS_TACHE` doivent porter les mêmes chaînes : deux
        jeux finiraient par diverger, et la casse COMPTE (c'est le défaut que
        `activity_roles.status` avait déjà payé avec « garant »)."""
        from Code.translations import STATUTS_TACHE
        src = _jinja_nu(_lire(GABARITS, "tasks_partial.html"))
        bloc = src.split('id="role-status-')[1].split("</select>")[0]
        du_gabarit = set(re.findall(r'<option value="([^"]+)"', bloc))
        assert len(du_gabarit) == 4, du_gabarit
        assert du_gabarit == set(STATUTS_TACHE.values()), (
            "gabarit %r / STATUTS_TACHE %r"
            % (sorted(du_gabarit), sorted(STATUTS_TACHE.values())))

    def test_le_badge_d_un_realisateur_importe_se_lit(self, app, scene):
        """Bout en bout : importer, puis lire ce que le serveur rend."""
        from Code.translations import role_status_class, role_status_label
        from Code.extensions import db
        from Code.models.models import Task, task_roles
        part = _lire_part(app, scene)
        _importer(app, scene, part)
        with app.app_context():
            tids = [x.id for x in Task.query.filter_by(
                activity_id=scene["activite"]).all()]
            lignes = db.session.execute(task_roles.select().where(
                task_roles.c.task_id.in_(tids))).fetchall()
        css = _lire(STATIC, "activities_list.css")
        for r in lignes:
            assert role_status_label(r.status, "fr") in (
                "Réalisateur", "Approbateur"), r.status
            assert role_status_label(r.status, "en") in ("Doer", "Approver"), r.status
            assert ".role-status-badge.%s" % role_status_class(r.status) in css, (
                "le badge du statut %r n'a aucune couleur" % r.status)

    def test_le_JS_ne_recalcule_PLUS_la_classe_a_la_main(self):
        """⚠️⚠️ `role.status.toLowerCase().replace('é', 'e')` était une
        TROISIÈME implémentation : elle laissait `executant`, `Doer` et
        `Approver` sans couleur, et `.replace` avec une CHAÎNE ne remplace que
        la PREMIÈRE occurrence."""
        js = _js_nu(_lire(STATIC, "js", "tasks_roles.js"))
        assert "classeStatutRole" in js, "la classe n'a pas de source unique"
        assert ".toLowerCase().replace('é', 'e')" not in js, (
            "la classe est encore calculée à la main")
        corps = _corps_js(js, "classeStatutRole")
        assert "familleStatutRole" in corps, (
            "la classe ne passe pas par la famille")

    def test_AUCUN_code_n_ecrit_son_propre_dialecte(self):
        """⚠️⚠️ Le cliquet qui aurait attrapé les QUATRE sites d'un coup.

        `injecter_groupes` écrivait `'executant'`, et
        `tools/provisioning/provision.py` en portait sa PROPRE copie —
        trouvée en cherchant le mot dans TOUT le dépôt, pas en lisant
        l'import. Un cas par site en aurait raté un ; celui-ci porte sur
        l'invariant.

        ⚠️ Il porte sur l'ÉCRITURE, pas sur le mot : « executor » est aussi un
        synonyme de colonne parfaitement légitime (`'doer': […, 'executor', …]`,
        à cinq cents lignes de là), et chercher le mot partout accuserait deux
        lectures saines. Trois formes sont donc regardées — c'est une
        heuristique, et elle est écrite comme telle.
        """
        sources = _sources_py("Code", "tools")
        if len(sources) < 40:
            pytest.skip("sources absentes (arbre d'image) : %d" % len(sources))
        vus, fautifs = 0, []
        for chemin in sources:
            rel = os.path.relpath(chemin, RACINE).replace(os.sep, "/")
            with open(chemin, encoding="utf-8") as fh:
                corps = _py_nu(fh.read())
            # a) le dernier argument de `_link_role_to_task(…)`
            for m in re.finditer(r"_link_role_to_task\(([^)]*)\)", corps):
                args = m.group(1)
                if not args.strip() or ":" in args.split(",")[0]:
                    continue          # la définition, pas un appel
                vus += 1
                dernier = args.rsplit(",", 1)[-1].strip()
                if re.match(r"""^['"]""", dernier):
                    fautifs.append("%s : _link_role_to_task(… %s)" % (rel, dernier))
            # b) un `status=` posé directement dans `task_roles`
            for m in re.finditer(
                    r"""task_roles[\s\S]{0,400}?status\s*=\s*(['"][^'"]*['"])""", corps):
                vus += 1
                fautifs.append("%s : task_roles status=%s" % (rel, m.group(1)))
            # c) ⚠️ Le dialecte posé UNE LIGNE PLUS HAUT, dans un couple que la
            # boucle dépaquette — la forme exacte de `provision.py`. On le
            # cherche au VOISINAGE d'une écriture : loin d'elle, « executor »
            # n'est qu'un nom de colonne.
            if rel == "Code/translations.py":
                continue
            for m in re.finditer(r"""['"](executant|executor)['"]""", corps):
                fenetre = corps[max(0, m.start() - 300):m.end() + 300]
                if "_link_role_to_task" in fenetre or "task_roles" in fenetre:
                    vus += 1
                    fautifs.append("%s : %r près d'une écriture" % (rel, m.group(1)))
        assert vus >= 2, "aucune écriture relue — contrôle aveugle (%d)" % vus
        assert not fautifs, (
            "un statut de lien rôle ↔ tâche est écrit en dur : %s" % fautifs)

    def test_les_deux_FAMILLES_disent_la_meme_chose(self):
        """Le serveur rend les badges de la liste, le JS les refait après un
        ajout : deux tables qui divergent feraient changer un badge selon le
        chemin pris."""
        from Code.translations import _ROLE_STATUTS
        js = _js_nu(_lire(STATIC, "js", "tasks_roles.js"))
        corps = _corps_js(js, "familleStatutRole")
        cles = set(re.findall(r"'([a-z]+)'\s*:", corps))
        assert len(cles) >= 8, "table du JS non relue — contrôle aveugle"
        assert cles == set(_ROLE_STATUTS), (
            "JS %r / Python %r" % (sorted(cles), sorted(_ROLE_STATUTS)))


# ═════════════════════════════════════════════════════════════════════════════
#  B · Ce qui est À L'INTÉRIEUR d'une tâche arrive
# ═════════════════════════════════════════════════════════════════════════════

class TestLInterieurDUneTacheArrive:

    def test_les_colonnes_du_fichier_du_pilote_sont_RECONNUES(self, app, scene):
        """Les dix colonnes du vrai fichier, dont « Skills/ Knowleged » (avec
        sa faute de frappe) et « MISC »."""
        part = _lire_part(app, scene)
        cor = part["correspondance"]
        for champ in ("activite", "tache", "outils", "garant", "realisateur",
                      "approbateur", "competences", "description"):
            assert champ in cor, (
                "la colonne du champ %r n'est pas reconnue : %r" % (champ, cor))

    def test_la_colonne_MISC_devient_la_DESCRIPTION(self, app, scene):
        """⚠️ « MISC » est la dernière colonne des tableaux du pilote : elle
        n'était reconnue par rien, donc son commentaire ne rejoignait pas la
        tâche."""
        from Code.models.models import Task
        part = _lire_part(app, scene)
        _importer(app, scene, part)
        with app.app_context():
            desc = {x.name: x.description for x in Task.query.filter_by(
                activity_id=scene["activite"]).all()}
        assert desc.get("Finaliser l'équipe") == "vu en revue", desc

    def test_outils_roles_et_competences_arrivent_TOUS(self, app, scene):
        from Code.extensions import db
        from Code.models.models import (Competency, Task, activity_roles,
                                        task_roles, task_tools)
        part = _lire_part(app, scene)
        res = _importer(app, scene, part)
        assert res["tasks_created"] == 2, res
        with app.app_context():
            tids = [x.id for x in Task.query.filter_by(
                activity_id=scene["activite"]).all()]
            outils = db.session.execute(task_tools.select().where(
                task_tools.c.task_id.in_(tids))).fetchall()
            roles = db.session.execute(task_roles.select().where(
                task_roles.c.task_id.in_(tids))).fetchall()
            garants = db.session.execute(activity_roles.select().where(
                activity_roles.c.activity_id == scene["activite"])).fetchall()
            comp = Competency.query.filter_by(activity_id=scene["activite"]).count()
        assert len(outils) == 3, "les outils de la tâche ne suivent pas"
        assert len(roles) == 3, "doer/approver : %r" % [r.status for r in roles]
        assert [r.status for r in garants] == ["Garant"], garants
        assert comp == 3, "les compétences ne suivent pas"


# ═════════════════════════════════════════════════════════════════════════════
#  C · Savoirs et savoir-faire : l'IA propose, l'import écrit
# ═════════════════════════════════════════════════════════════════════════════

class TestSavoirsEtSavoirFaires:

    def test_SANS_classement_tout_reste_en_competence(self, app, scene):
        """⚠️ Le repli, et c'est EXACTEMENT le comportement d'avant : sans clé
        IA on ne devine pas la nature d'une compétence à partir de son libellé.
        Rien n'est perdu, rien n'est inventé."""
        from Code.models.models import Competency, Savoir, SavoirFaire
        part = _lire_part(app, scene)
        res = _importer(app, scene, part, {})
        with app.app_context():
            a = scene["activite"]
            assert Competency.query.filter_by(activity_id=a).count() == 3
            assert Savoir.query.filter_by(activity_id=a).count() == 0
            assert SavoirFaire.query.filter_by(activity_id=a).count() == 0
        assert res["savoirs_created"] == 0 and res["savoir_faires_created"] == 0

    def test_un_classement_RANGE_en_savoir_et_savoir_faire(self, app, scene):
        from Code.routes.import_full import cle_competence
        from Code.models.models import Competency, Savoir, SavoirFaire
        part = _lire_part(app, scene)
        natures = {cle_competence("Standards Knowledge"): "savoir",
                   cle_competence("Stakeholder Identification"): "savoir_faire"}
        res = _importer(app, scene, part, natures)
        with app.app_context():
            a = scene["activite"]
            assert [x.description for x in Savoir.query.filter_by(
                activity_id=a).all()] == ["Standards Knowledge"]
            assert [x.description for x in SavoirFaire.query.filter_by(
                activity_id=a).all()] == ["Stakeholder Identification"]
            # Ce qui n'a pas été classé reste une compétence : rien ne se perd.
            assert [x.description for x in Competency.query.filter_by(
                activity_id=a).all()] == ["Communication"]
        assert res["savoirs_created"] == 1
        assert res["savoir_faires_created"] == 1
        assert res["competencies_created"] == 1

    def test_RIEN_ne_se_perd(self, app, scene):
        """Les trois compteurs font le total des libellés, quoi qu'on classe."""
        from Code.routes.import_full import cle_competence
        part = _lire_part(app, scene)
        res = _importer(app, scene, part,
                        {cle_competence("Communication"): "savoir_faire"})
        total = (res["competencies_created"] + res["savoirs_created"]
                 + res["savoir_faires_created"])
        assert total == 3, res

    def test_la_cle_est_la_MEME_des_deux_cotes(self):
        """⚠️ Elle relie ce que l'IA a classé à ce que l'import écrit : une
        espace en trop, une majuscule ou un accent ne doivent pas la rompre."""
        from Code.routes.import_full import cle_competence
        assert cle_competence("  Project   Planning ") == "project planning"
        assert cle_competence("Maîtrise") == cle_competence("MAITRISE")
        assert cle_competence(None) == ""

    def test_une_nature_INCONNUE_est_ecartee(self, app, scene):
        """⚠️ Le classement vient du navigateur : on croit l'utilisateur sur
        le CHOIX, jamais sur la FORME. Une nature qu'on ne connaît pas fait
        retomber le libellé en compétence — le comportement sans IA."""
        from Code.routes import import_hub as H
        from Code.routes.import_full import cle_competence
        assert H._natures({"Communication": "aptitude"}) == {}
        assert H._natures({"Communication": "savoir"}) == {
            cle_competence("Communication"): "savoir"}
        assert H._natures("pas un dictionnaire") == {}
        assert H._natures(None) == {}

    def test_le_classement_se_BORNE(self):
        from Code.routes import import_hub as H
        brut = {"libelle %d" % i: "savoir" for i in range(H.MAX_COMPETENCES + 50)}
        assert len(H._natures(brut)) <= H.MAX_COMPETENCES

    def test_la_route_d_import_TRANSMET_le_classement(self, app, auth_client,
                                                      scene, monkeypatch):
        """Bout en bout : ce que l'écran envoie doit arriver jusqu'à
        l'injection. Le maillon qui manquait ne se voit pas en appelant
        `_importer_taches` directement."""
        from Code.routes import import_hub as H
        from Code.routes.import_full import cle_competence
        part = _lire_part(app, scene)
        vus = {}
        vrai = H._importer_taches

        def espion(lignes, cibles, choix, natures=None):
            vus["natures"] = natures
            return vrai(lignes, cibles, choix, natures)

        monkeypatch.setattr(H, "_importer_taches", espion)
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = scene["entity"]
        r = auth_client.post("/api/import/importer", json={
            "cibles": [scene["entity"]],
            "parts": [{"type": "taches", "id": "0:Sheet1",
                       "lignes": part["lignes"],
                       "natures": {"Standards Knowledge": "savoir"}}]})
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        assert vus.get("natures") == {
            cle_competence("Standards Knowledge"): "savoir"}, vus


class TestLaRouteDeClassement:

    def _appel(self, client, corps=None):
        return client.post("/api/import/classer", json=corps or {})

    def test_SANS_cle_la_route_ne_devine_RIEN(self, auth_client):
        """⚠️ Elle rend 503, elle n'invente pas une nature : l'écran dit alors
        que les libellés seront importés comme compétences."""
        r = self._appel(auth_client, {"competences": ["Communication"]})
        assert r.status_code == 503, r.get_data(as_text=True)[:200]

    def test_aucun_libelle_aucun_appel(self, auth_client):
        r = self._appel(auth_client, {"competences": []})
        assert r.status_code == 200
        assert r.get_json()["propositions"] == {}

    def test_elle_rend_les_libelles_TELS_QUELS(self, app, auth_client, monkeypatch):
        """⚠️ Un libellé que l'IA aurait réécrit ou inventé est ÉCARTÉ : ces
        chaînes sont ENREGISTRÉES (`Savoir.description`), et ce modèle n'a
        aucune colonne par langue pour rattraper une traduction."""
        from Code.routes import import_hub as H
        envoye = {}

        def faux(systeme, contenu):
            envoye["systeme"] = systeme
            envoye["contenu"] = contenu
            return {"classement": [
                {"libelle": "Standards Knowledge", "nature": "savoir",
                 "confiance": "high"},
                # réécrit par l'IA : écarté
                {"libelle": "Standards knowledge (norms)", "nature": "savoir"},
                # nature inconnue : écartée
                {"libelle": "Communication", "nature": "aptitude"},
                # confiance absente : « medium » par défaut
                {"libelle": "Coordination", "nature": "savoir_faire"},
                "pas un objet",
            ]}

        monkeypatch.setattr(H, "_appeler_ia", faux)
        r = self._appel(auth_client, {"competences": [
            "Standards Knowledge", "Communication", "Coordination"]})
        assert r.status_code == 200, r.get_data(as_text=True)[:300]
        props = r.get_json()["propositions"]
        assert set(props) == {"Standards Knowledge", "Coordination"}, props
        assert props["Standards Knowledge"]["nature"] == "savoir"
        assert props["Coordination"]["confiance"] == "medium"
        assert envoye["contenu"]["libelles"] == [
            "Standards Knowledge", "Communication", "Coordination"]

    def test_elle_dedoublonne_et_borne(self, app, auth_client, monkeypatch):
        from Code.routes import import_hub as H
        vus = {}
        monkeypatch.setattr(H, "_appeler_ia",
                            lambda s, c: vus.update(c) or {"classement": []})
        self._appel(auth_client, {"competences":
                                  ["A", "a", "B"] + ["x%d" % i for i in
                                                     range(H.MAX_COMPETENCES + 20)]})
        assert len(vus["libelles"]) <= H.MAX_COMPETENCES
        assert vus["libelles"][:2] == ["A", "B"], vus["libelles"][:4]

    def test_la_justification_part_dans_la_langue_du_LECTEUR(
            self, app, auth_client, monkeypatch):
        from Code.routes import import_hub as H
        vus = {}
        monkeypatch.setattr(H, "_appeler_ia",
                            lambda s, c: vus.update(c) or {"classement": []})
        with auth_client.session_transaction() as s:
            s["lang"] = "en"
        try:
            self._appel(auth_client, {"competences": ["Coordination"]})
            assert vus["langue_des_remarques"] == "English"
        finally:
            with auth_client.session_transaction() as s:
                s["lang"] = "fr"

    def test_un_user_est_REFUSE(self, app, client, ids):
        """La route appelle l'IA : elle coûte de l'argent, et elle sert un
        import. `user` consulte et ne modifie rien."""
        from Code.extensions import db
        from Code.models.models import User
        from Code.security import hash_password
        with app.app_context():
            u = User(first_name="U", last_name="T193", email="u.t193@x.fr",
                     password=hash_password("x" * 12), status="user")
            db.session.add(u)
            db.session.commit()
            uid = u.id
        cli = app.test_client()
        with cli.session_transaction() as s:
            s["user_id"] = uid
        try:
            r = cli.post("/api/import/classer", json={"competences": ["A"]})
            assert r.status_code == 403, r.status_code
        finally:
            with app.app_context():
                obj = db.session.get(User, uid)
                if obj is not None:
                    db.session.delete(obj)
                db.session.commit()


class TestLePromptVitDansLeCatalogue:

    def test_les_deux_variantes_existent(self):
        """⚠️ Jamais en dur dans une route : le catalogue est exclu de l'image
        client et servi chiffré."""
        from Code.prompts import get_prompt
        for lang in ("fr", "en"):
            p = get_prompt("import.classer.%s" % lang)
            assert p and len(p) > 400, lang
            assert "savoir_faire" in p and "classement" in p, lang

    def test_il_interdit_de_REECRIRE_un_libelle(self):
        from Code.prompts import get_prompt
        fr = get_prompt("import.classer.fr")
        en = get_prompt("import.classer.en")
        assert "ne le traduis pas" in fr and "JAMAIS un libellé" in fr
        assert "never translate it" in en and "NEVER rewrite" in en

    def test_la_route_ne_porte_AUCUN_prompt(self):
        """⚠️ Le contrôle porte sur ce que la route DEMANDE au catalogue : un
        prompt réécrit en dur contiendrait peut-être encore le bon vocabulaire,
        mais la clé manquante, elle, se voit."""
        src = _lire(RACINE, "Code", "routes", "import_hub.py")
        assert 'get_prompt("import.classer.%s" % _lang())' in src


# ═════════════════════════════════════════════════════════════════════════════
#  D · L'écran : l'IA propose, l'utilisateur tranche
# ═════════════════════════════════════════════════════════════════════════════

class TestLEcranDuClassement:
    """⚠️⚠️ RÉÉCRIT le 07/12 : le TIROIR de classement a disparu — plus aucun
    écran n'émettait `data-action="classer"`. Le classement se lit et se
    corrige désormais dans SA SECTION de l'écran « Vérifier »
    (`blocSavoirs`), et l'IA le pose au CHARGEMENT, sans qu'on le demande.
    Les garanties, elles, ne bougent pas : la pré-décision se voit, ce dont
    l'IA doute se signale, et rien ne se corrige en perdant sa place.
    """

    def test_toutes_les_cles_LUES_sont_injectees_et_traduites(self):
        """⚠️ L'accesseur rend la CLÉ quand elle manque, jamais un repli
        français : une clé oubliée s'affiche telle quelle à l'écran."""
        from Code.translations import TRANSLATIONS
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        gab = _jinja_nu(_lire(GABARITS, "import_hub_modal.html"))
        # ⚠️ Une clé peut être choisie par un TERNAIRE (`L(n === 'savoir' ?
        # 'cl_savoir' : …)`) ou suivie d'un argument (`P('ve_a_verifier', n)`):
        # un motif ancré sur la forme `L('…')` en raterait la moitié, et le
        # contrôle verdirait en ne lisant presque rien.
        lues = set(re.findall(r"'(cl_[a-z_]+|ve_[a-z_]+|ch_[a-z_]+|"
                              r"res_savoirs|res_savoir_faires)'", js))
        assert len(lues) >= 15, "clés non relues — contrôle aveugle : %r" % lues
        for cle in sorted(lues):
            assert "t('imph.%s')" % cle in gab, (
                "la clé %r est lue par le JS et n'est pas injectée" % cle)
            for lang in ("fr", "en"):
                assert TRANSLATIONS[lang].get("imph.%s" % cle), (
                    "imph.%s manque en %s" % (cle, lang))

    def test_le_classement_vit_dans_SA_section(self):
        """Une section repliée, pas un écran de plus : on n'ouvre que ce
        qu'on vient relire."""
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "sectionsVerifier")
        assert "blocSavoirs" in corps, "le classement n'a plus de section"
        assert "function blocClassement" not in js, (
            "le tiroir survit sans écran pour l'ouvrir")

    def test_la_correction_se_fait_SUR_PLACE(self):
        """⚠️ On ne quitte pas l'écran pour changer une nature : les trois
        boutons écrivent dans `S.natures` et la section se redessine."""
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        assert 'data-action="ve-nature"' in js
        corps = _corps_js(js, "clic")
        i = corps.index("'ve-nature'")
        j = corps.index("return rendre();", i)
        assert "S.natures[p.id]" in corps[i:j], corps[i:j]

    def test_hidden_est_DECLARE_pour_la_ligne(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : une classe d'auteur qui
        pose un `display` l'emporte. Treizième fois que ce piège se
        présente — ici sur la pastille de feuille de l'écran « Vérifier »."""
        css = _lire(STATIC, "import_hub.css")
        assert re.search(r"\.imh-fe\[hidden\]\s*\{[^}]*display:\s*none", css), (
            "le filtre ne masquera rien")

    def test_ce_dont_l_IA_DOUTE_n_est_pas_pre_retenu(self):
        """La règle du rapprochement, reprise ici : un « low » posé tout seul
        se glisserait dans l'import sans que personne ne l'ait vu."""
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "classerAuto")
        assert "confiance !== 'low'" in corps, corps

    def test_SANS_cle_la_section_ne_MENT_pas(self):
        """Un silence laisserait croire que la colonne est perdue.

        ⚠️ RÉÉCRIT le 07/12 : il n'y a plus de barre à afficher — sans clé,
        l'IA ne tourne pas au chargement et `S.natures` reste vide, donc la
        section montre tout en « compétence », l'état d'avant. La garantie
        qui compte est que le chargement ne PRÉTENDE rien.
        """
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "ecranChargement")
        assert "CTX && CTX.ia" in corps, (
            "l'écran annonce une analyse qui n'aura pas lieu")
        corps2 = _corps_js(js, "classerAuto")
        assert "if (!CTX.ia" in corps2

    def test_RIEN_a_classer_aucune_section(self):
        """Une feuille sans colonne de compétences n'a rien à dire : une
        section vide y proposerait un geste qui ne mène nulle part. Vérifié
        au banc sur `taches_blocs.xlsx`, qui n'en porte pas."""
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "sectionsVerifier")
        assert "if (libs) {" in corps, corps

    def test_on_ROUVRE_un_classement_tel_qu_il_est(self):
        """⚠️ Ce qui est RETENU l'emporte sur ce que l'IA propose : rouvrir
        la section sur la proposition brute effacerait les corrections faites
        à la main."""
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "blocSavoirs")
        assert "naturesDe(p)" in corps, corps
        assert "S.examenCl[p.id]" in corps, (
            "les justifications de l'IA ne sont pas relues avec le choix")

    def test_l_import_TRANSMET_les_natures(self):
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "importer")
        assert "natures: S.natures[p.id] || {}" in corps, corps

    def test_le_resultat_COMPTE_les_savoirs(self):
        js = _js_nu(_lire(STATIC, "js", "import_hub.js"))
        corps = _corps_js(js, "blocResultat")
        assert "savoirs_created" in corps and "savoir_faires_created" in corps
