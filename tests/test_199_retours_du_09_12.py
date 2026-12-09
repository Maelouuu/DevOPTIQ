# -*- coding: utf-8 -*-
"""Les retours du boss du 2026-12-09, après son test du circuit de la carte.

Huit points, tous confrontés au code avant d'être corrigés :

1. la création plurielle pose une forme sur TOUTES les bandes ;
2. « Valider » fonctionne avant toute demande du champion ;
3. le champion modifie encore la carte après l'avoir soumise ;
4. « Changer » n'enlève personne : il AJOUTE un second champion ;
5. plus aucun rappel au champion une fois la fenêtre de bienvenue lue ;
6. ni l'état ni le champion dans la liste des entités ;
7. l'entité active se perd à la déconnexion ;
8. le coordinateur édite la carte pendant que le champion la dessine.

⚠️⚠️ Trois de ces points sont le MÊME trou vu de trois côtés : la carte n'était
pas tenue pendant qu'un autre la dessinait. Un seul prédicat les ferme —
`carto_validation.confiee_a_autrui` — et c'est volontaire : deux prédicats
finiraient par répondre deux choses de la même carte.

⚠️ Les cas de la création plurielle EXÉCUTENT l'éditeur (harnais de test_173) :
ils sautent là où Chromium n'est pas installé, l'arbre d'image en particulier.
"""
import io
import json
import os
import re

import pytest

from Code.extensions import db

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HTML_MAP = "Code/routes/templates/activities_map.html"
HTML_CONFIER = "Code/routes/templates/carto_confier_modal.html"
HTML_NAV = "Code/routes/templates/header_buttons.html"
JS_MAP = "static/js/activities_map.js"
JS_NAV = "static/js/nav_identite.js"
JS_VALID = "static/js/carto_validation.js"
JS_EDITEUR = "static/optiqcarto/editor.js"
CSS_MAP = "static/cartography.css"
CSS_NAV = "static/cardnav.css"

#: Un diagramme MINIMAL qui produit vraiment une activité (cf. test_192).
DIAGRAMME = {
    "shapes": [{"id": "s1", "label": "Une activité", "x": 0, "y": 0,
                "w": 120, "h": 60, "type": "process", "band": 1}],
    "connections": [], "groups": [],
    "bands": [{"id": 1, "label": "Client", "height": 300, "color": "#eee"}],
}


def _lire(chemin):
    """⚠️⚠️ AUCUN saut : les six chemins lus ici sont des gabarits et du
    statique, que l'arbre d'image GARDE. Un fichier absent est donc une
    SUPPRESSION, et le cas qui le lit ne garde plus rien — cela doit rougir,
    pas sauter en annonçant une raison qui n'est pas la bonne."""
    p = os.path.join(RACINE, chemin)
    assert os.path.isfile(p), (
        "%s n'existe pas : ce n'est pas un saut d'arbre d'image (il garde les "
        "gabarits et le statique), c'est une suppression — le cas qui le lit "
        "garde-t-il encore quelque chose ?" % chemin)
    return io.open(p, encoding="utf-8").read()


def _sans_commentaires_js(js):
    """⚠️ Un commentaire qui explique un correctif CITE forcément ce qu'il
    corrige : un contrôle qui cherche une chaîne doit d'abord les retirer.
    Seizième occurrence de ce piège dans ce dépôt."""
    hors, i, n = [], 0, len(js)
    while i < n:
        if js.startswith("//", i):
            j = js.find("\n", i)
            i = n if j < 0 else j
        elif js.startswith("/*", i):
            j = js.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            hors.append(js[i])
            i += 1
    return "".join(hors)


def _sans_commentaires_html(h):
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    return re.sub(r"\{#.*?#\}", "", h, flags=re.S)


def _sans_commentaires_css(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _corps(js, i):
    """Le corps de la fonction qui commence en `i`, borné sur SA propre
    accolade fermante.

    ⚠️ Une fenêtre de n signes déborde sur la fonction suivante — on a déjà
    accusé du code sain comme ça."""
    d = js.index("{", i)
    n = 0
    for k in range(d, len(js)):
        if js[k] == "{":
            n += 1
        elif js[k] == "}":
            n -= 1
            if n == 0:
                return js[d:k + 1]
    raise AssertionError("accolade jamais fermee")


# ═══════════════════════════════════════════════════════════════════════════
#  Le décor : un coordinateur propriétaire, deux champions, un user
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def scene(app):
    """⚠️ Chaque appel se donne SES comptes et SON entité : écrire dans le
    décor commun s'équilibre peut-être à la ligne près, mais l'entité ACTIVE
    ne revient pas toute seule — et le défaut se lit alors trois fichiers plus
    loin. La leçon de `test_141`."""
    from Code import security
    from Code.models.models import Entity, User
    marque = "t199-%d" % (abs(hash(os.urandom(8))) % 10 ** 7)
    ids = {}
    with app.app_context():
        for cle, statut in (("coord", "coordinateur"), ("champ", "champion"),
                            ("autre", "champion"), ("user", "user")):
            u = User(email="%s-%s@t199.local" % (cle, marque),
                     password=security.hash_password("x"),
                     first_name=cle.title(), last_name="T199", status=statut)
            db.session.add(u)
            db.session.flush()
            ids[cle] = u.id
        e = Entity(name="Carte %s" % marque, owner_id=ids["coord"])
        db.session.add(e)
        db.session.commit()
        ids["entite"] = e.id
        ids["marque"] = marque
    yield ids
    with app.app_context():
        from Code.models.models import (Activities, ActivityChangeRequest,
                                        CartoChangeRequest, Data,
                                        EntityUserAccess, Link, Role, Task,
                                        User)
        EntityUserAccess.query.filter_by(entity_id=ids["entite"]).delete()
        ActivityChangeRequest.query.filter_by(entity_id=ids["entite"]).delete()
        CartoChangeRequest.query.filter_by(entity_id=ids["entite"]).delete()
        Link.query.filter_by(entity_id=ids["entite"]).delete()
        # ⚠️⚠️ Les TÂCHES aussi, et les DONNÉES : sans cela SQLite réemploie le
        # rowid libéré par l'activité effacée, et la tâche orpheline se
        # rattache à l'activité du fichier SUIVANT.
        acts = [a.id for a in
                Activities.query.filter_by(entity_id=ids["entite"]).all()]
        if acts:
            Task.query.filter(Task.activity_id.in_(acts)).delete(
                synchronize_session=False)
            Data.query.filter(Data.producer_activity_id.in_(acts)).update(
                {"producer_activity_id": None}, synchronize_session=False)
        Data.query.filter_by(entity_id=ids["entite"]).delete()
        Activities.query.filter_by(entity_id=ids["entite"]).delete()
        Role.query.filter_by(entity_id=ids["entite"]).delete()
        ent = db.session.get(Entity, ids["entite"])
        if ent is not None:
            db.session.delete(ent)
        for cle in ("coord", "champ", "autre", "user"):
            u = db.session.get(User, ids[cle])
            if u is not None:
                db.session.delete(u)
        db.session.commit()


def _cli(app, uid):
    """Un client PROPRE par compte.

    ⚠️ `client` et `auth_client` sont le MÊME objet en portée session : un
    test qui pose sa propre identité dessus déconnecterait les suivants."""
    c = app.test_client()
    with c.session_transaction() as s:
        s["user_id"] = uid
        s["user_email"] = "x"
    return c


def _dessiner(cli, eid):
    with cli.session_transaction() as s:
        s["active_entity_id"] = eid
    return cli.post("/cartography/api/save",
                    json={"entity_id": eid, "diagram": DIAGRAMME})


def _confier(app, eid, uid):
    from Code.models.models import EntityUserAccess
    with app.app_context():
        if EntityUserAccess.query.filter_by(entity_id=eid,
                                            user_id=uid).first() is None:
            db.session.add(EntityUserAccess(entity_id=eid, user_id=uid))
            db.session.commit()


# ═══════════════════════════════════════════════════════════════════════════
#  ① La création plurielle part de ZÉRO
# ═══════════════════════════════════════════════════════════════════════════

DECOR_BANDES = """() => {
  state.bands = [
    { id: 1, label: 'Haut',   color: '#ff0000', height: 200 },
    { id: 2, label: 'Milieu', color: '#00ff00', height: 200 },
    { id: 3, label: 'Bas',    color: '#0000ff', height: 200 },
  ];
  state.shapes = [];
  state.connections = [];
  state.showBands = true;
  state.bandWidth = 2000;
  window.OPTIQCARTO_READONLY = false;
  render();
  _openBulkModal('process', null, 'Projet', '');
}"""

PAR_BANDE = """() => {
  const par = {};
  state.bands.forEach(b => { par[b.label] = 0; });
  state.shapes.forEach(s => {
    const b = getBandForY(s.y + s.h / 2);
    if (b) par[b.label] = (par[b.label] || 0) + 1;
  });
  return par;
}"""


class TestLaCreationPlurielleParsDeZero:
    """« On met 2 pour projet, on a bien 2 nouvelles activités sur la ligne
    mais on a AUSSI une activité nouvelle qui se positionne sur toutes les
    bandes. »

    ⚠️⚠️ La cause tient à un chiffre : chaque bande partait à 1, et le bouton
    « Créer » garde tout ce qui est `> 0`. Pas une fonction à retirer comme le
    boss le proposait — un défaut d'une ligne.
    """

    def test_la_fenetre_s_ouvre_a_zero_partout(self, editeur):
        editeur.evaluate(DECOR_BANDES)
        vus = editeur.evaluate(
            "() => [...document.querySelectorAll('._bulk-val')]"
            ".map(e => e.textContent.trim())")
        assert vus == ["0", "0", "0"], vus

    def test_deux_sur_UNE_bande_ne_posent_RIEN_ailleurs(self, editeur):
        """Le geste exact du signalement, joué dans l'éditeur."""
        editeur.evaluate(DECOR_BANDES)
        editeur.evaluate(
            "() => { const b = document.querySelector("
            "'._bs-inc[data-bi=\"1\"]'); b.click(); b.click(); }")
        editeur.evaluate("() => document.getElementById('_bulk-ok').click()")
        par = editeur.evaluate(PAR_BANDE)
        assert par == {"Haut": 0, "Milieu": 2, "Bas": 0}, par

    def test_sans_rien_toucher_on_ne_cree_RIEN(self, editeur):
        """⚠️ Et le bouton le DIT plutôt que de créer trois formes muettes."""
        editeur.evaluate(DECOR_BANDES)
        editeur.evaluate("() => document.getElementById('_bulk-ok').click()")
        assert editeur.evaluate("() => state.shapes.length") == 0

    def test_le_compteur_part_de_zero_dans_les_DEUX_endroits(self):
        """⚠️ Le chiffre est écrit DEUX fois : dans `vals` (ce qui décide) et
        dans le gabarit du compteur (ce qui s'affiche). Les deux doivent
        partir de zéro, sinon l'écran et la décision divergent."""
        js = _sans_commentaires_js(_lire(JS_EDITEUR))
        assert "vals[state.bands.indexOf(band)] = 0;" in js
        assert 'padding:0 2px">0</span>' in js
        assert "vals[state.bands.indexOf(band)] = 1;" not in js


# ═══════════════════════════════════════════════════════════════════════════
#  ② « Valider » ne tranche pas une carte qu'un AUTRE dessine
# ═══════════════════════════════════════════════════════════════════════════

class TestValiderUneCarteQuUnChampionDessine:
    """« Alors que le champion n'a pas demandé la validation de la map, le
    bouton Approve du coordinateur est fonctionnel, ce qui n'est pas normal. »

    ⚠️ La cause était une décision ÉCRITE : `valider()` accepte depuis
    'creation' pour le coordinateur qui dessine sa propre carte. Elle valait
    aussi pour une carte confiée — et le palier (un diagramme, une activité)
    est atteint bien avant qu'une carte soit finie.
    """

    def test_le_serveur_REFUSE(self, app, scene):
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        co = _cli(app, scene["coord"])
        r = co.post("/cartography/api/carto/%d/valider" % scene["entite"],
                    json={})
        assert r.status_code == 409, r.data[:200]
        assert r.get_json()["code"] == "pas_soumise"
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            assert e.carto_etat == "creation"
            assert not e.is_shared, "elle ne doit pas être devenue commune"

    def test_une_fois_SOUMISE_il_valide(self, app, scene):
        """⚠️ Le contraire du cas précédent : sans lui, un refus posé trop
        large passerait pour un succès."""
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        co = _cli(app, scene["coord"])
        r = co.post("/cartography/api/carto/%d/valider" % scene["entite"],
                    json={})
        assert r.status_code == 200, r.data[:200]
        with app.app_context():
            assert db.session.get(Entity, scene["entite"]).carto_etat == "valide"

    def test_sa_PROPRE_carte_il_la_valide_sans_la_soumettre(self, app, scene):
        """⚠️ C'est le cas que l'acceptation depuis 'creation' justifie : il
        n'a personne à qui l'envoyer. Le retirer le laisserait coincé."""
        from Code.models.models import Entity
        co = _cli(app, scene["coord"])
        _dessiner(co, scene["entite"])
        r = co.post("/cartography/api/carto/%d/valider" % scene["entite"],
                    json={})
        assert r.status_code == 200, r.data[:200]
        with app.app_context():
            assert db.session.get(Entity, scene["entite"]).carto_etat == "valide"

    def test_le_bouton_ne_parait_PAS_dans_le_visage_attente(self):
        """⚠️ Le masquage n'est pas une sécurité — le serveur refuse de son
        côté — mais un bouton qui échoue toujours est pire que pas de bouton."""
        h = _sans_commentaires_html(_lire(HTML_MAP))
        i = h.index('id="cva-valider"')
        avant = h[:i]
        garde = avant[avant.rindex("{% if"):]
        assert "vis == 'confier'" in garde, garde[:200]


# ═══════════════════════════════════════════════════════════════════════════
#  ③ Le propriétaire ne dessine pas une carte confiée — et la REPREND
# ═══════════════════════════════════════════════════════════════════════════

class TestLeProprietaireNeDessinePasUneCarteConfiee:
    """« Le coordinateur peut suivre l'avancement de la map du champion MAIS
    il peut aussi l'éditer. On devrait bloquer l'édition jusqu'à la réception
    de la demande de validation. »
    """

    def test_can_edit_le_REFUSE(self, app, scene):
        from Code.carto_access import can_edit
        from Code.models.models import Entity, User
        _confier(app, scene["entite"], scene["champ"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            coord = db.session.get(User, scene["coord"])
            champ = db.session.get(User, scene["champ"])
            assert not can_edit(e, coord), (
                "le propriétaire ne dessine pas une carte confiée")
            assert can_edit(e, champ), (
                "le champion, lui, la dessine — c'est tout l'objet du régime")

    def test_l_ENREGISTREMENT_du_diagramme_est_refuse(self, app, scene):
        _confier(app, scene["entite"], scene["champ"])
        co = _cli(app, scene["coord"])
        r = _dessiner(co, scene["entite"])
        assert r.status_code != 200, r.data[:200]

    def test_le_RENOMMAGE_aussi(self, app, scene):
        """⚠️ Le prix est écrit : `can_edit` ouvre aussi le renommage. Le
        coordinateur ne renomme donc plus une carte qu'il a confiée — il l'a
        nommée en la créant."""
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        co = _cli(app, scene["coord"])
        r = co.patch("/activities/api/entities/%d" % scene["entite"],
                     json={"name": "Renommee %s" % scene["marque"]})
        assert r.status_code != 200, r.data[:200]
        with app.app_context():
            nom = db.session.get(Entity, scene["entite"]).name
            assert "Renommee" not in nom

    def test_TANT_QUE_personne_ne_la_dessine_il_fait_ce_qu_il_veut(self, app, scene):
        """⚠️ Le contre-témoin : sans lui, un refus posé trop large passerait
        pour le correctif."""
        co = _cli(app, scene["coord"])
        assert _dessiner(co, scene["entite"]).status_code == 200
        assert co.patch("/activities/api/entities/%d" % scene["entite"],
                        json={"name": "Renommee %s" % scene["marque"]}
                        ).status_code == 200

    def test_REPRENDRE_la_carte_lui_rend_tout(self, app, scene):
        """⚠️⚠️ La porte de sortie. Sans elle, une carte confiée à quelqu'un
        qui s'en désintéresse — ou qui quitte l'entreprise — ne reviendrait
        JAMAIS à son propriétaire : il ne la dessine plus et ne la valide plus.
        """
        from Code.carto_access import entity_user_ids
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        co = _cli(app, scene["coord"])
        r = co.post("/cartography/api/carto/%d/reprendre" % scene["entite"],
                    json={})
        assert r.status_code == 200, r.data[:200]
        with app.app_context():
            assert not entity_user_ids(scene["entite"])
            e = db.session.get(Entity, scene["entite"])
            assert e.carto_consigne is None, (
                "la consigne part avec : elle s'adressait à quelqu'un qui n'a "
                "plus la carte")
        assert _dessiner(co, scene["entite"]).status_code == 200

    def test_un_compte_qui_ne_confie_pas_ne_REPREND_pas(self, app, scene):
        from Code.carto_access import entity_user_ids
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["user"])
        r = c.post("/cartography/api/carto/%d/reprendre" % scene["entite"],
                   json={})
        assert r.status_code in (403, 404), r.data[:200]
        with app.app_context():
            assert entity_user_ids(scene["entite"]), "rien ne doit avoir bougé"

    def test_une_carto_qui_arrive_FAITE_nait_VALIDEE(self, app, scene):
        """⚠️⚠️ Le piège que ce gel a ouvert, et qu'il faut fermer à la SOURCE.

        Le défaut de `carto_etat` est 'creation' — « reste à dessiner ». Une
        carto DÉPOSÉE (copie, paquet `.optiqcarto`, clone du panel) arrive
        pourtant finie : son destinataire aurait lu « Cette carte est en
        création · Soumettre la carte », et le jour où quelqu'un y nomme un
        compte depuis la matrice d'accès, `confiee_a_autrui` en retirerait le
        crayon à son propriétaire. Tout chemin qui crée une entité PORTEUSE
        d'un diagramme doit le dire.
        """
        from Code.carto_validation import etat_brut
        from Code.models.models import Entity
        from Code.routes.activities_map import _deposer_copie
        with app.app_context():
            source = db.session.get(Entity, scene["entite"])
            source.optiqcarto_data = '{"shapes": [], "bands": []}'
            db.session.commit()
            copie, _err = _deposer_copie(source, scene["champ"],
                                         "Copie %s" % scene["marque"])
            cid = copie.id
            assert etat_brut(copie) == "valide", (
                "une copie arrive FAITE : elle ne se soumet pas")
            db.session.delete(db.session.get(Entity, cid))
            db.session.commit()

    def test_le_bandeau_porte_la_porte_de_sortie(self):
        h = _sans_commentaires_html(_lire(HTML_MAP))
        assert 'id="cva-reprendre"' in h
        i = h.index('id="cva-reprendre"')
        garde = h[:i][h[:i].rindex("{% if"):]
        assert "vis == 'attente'" in garde, garde[:200]
        js = _sans_commentaires_js(_lire(JS_VALID))
        assert "ouvrirSaisie('reprendre')" in js


# ═══════════════════════════════════════════════════════════════════════════
#  ④ Rien ne se PROPOSE avant la validation
# ═══════════════════════════════════════════════════════════════════════════

class TestRienNeSeProposeAvantLaValidation:
    """« Anomalie : après demande d'approbation, le champion peut continuer à
    modifier la map. »

    ⚠️⚠️ Pire que signalé. `can_edit` et `/api/save` étaient bien fermés
    pendant l'examen — mais `can_propose` restait VRAI : l'éditeur s'ouvrait
    avec tous ses outils, son bouton devenait « Proposer la modification », et
    `create_change` n'avait aucune garde d'examen. Une proposition pouvait se
    déposer sur la carte même qu'on examinait.
    """

    def _soumise(self, app, scene):
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        return c

    def test_le_DEPOT_d_une_proposition_est_refuse(self, app, scene):
        from Code.models.models import CartoChangeRequest
        c = self._soumise(app, scene)
        r = c.post("/cartography/api/changes",
                   json={"entity_id": scene["entite"], "diagram": DIAGRAMME})
        assert r.status_code != 200, r.data[:200]
        with app.app_context():
            assert not CartoChangeRequest.query.filter_by(
                entity_id=scene["entite"]).count(), (
                "aucune proposition ne doit avoir été écrite")

    def test_l_editeur_s_ouvre_SANS_ses_outils(self, app, scene):
        """⚠️ « Refuser seulement au moment d'enregistrer laisserait
        travailler dix minutes avant d'apprendre qu'on n'en avait pas le
        droit » — c'est la règle de `est_lecture_seule`, et elle vaut ici."""
        from Code.carto_access import access_summary
        from Code.models.models import Entity, User
        self._soumise(app, scene)
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            champ = db.session.get(User, scene["champ"])
            resume = access_summary(e, champ)
            assert resume["lecture_seule"] is True, resume
            assert resume["can_edit"] is False
            assert resume["must_propose"] is False

    def test_PENDANT_LA_CREATION_le_coordinateur_ne_propose_pas_non_plus(
            self, app, scene):
        """⚠️ `can_edit` lui refuse désormais une carte confiée : sans cette
        garde il aurait PROPOSÉ par-dessus le travail du champion, et
        l'application de sa proposition aurait écrasé le diagramme."""
        from Code.carto_access import can_propose
        from Code.models.models import Entity, User
        _confier(app, scene["entite"], scene["champ"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            coord = db.session.get(User, scene["coord"])
            assert not can_propose(e, coord)

    def test_une_carte_VALIDEE_reprend_le_regime_des_propositions(
            self, app, scene):
        """⚠️ Le contre-témoin : « une fois validé on est dans le flux des
        modifications standard ». Un refus posé trop large aurait fermé le
        régime normal."""
        from Code.carto_access import can_propose
        from Code.models.models import Entity, User
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            champ = db.session.get(User, scene["champ"])
            assert can_propose(e, champ)


# ═══════════════════════════════════════════════════════════════════════════
#  ⑤ UN SEUL CHAMPION, et « Changer » change vraiment
# ═══════════════════════════════════════════════════════════════════════════

class TestUnSeulChampion:
    """« Le bouton Change permet de donner la main à un autre champion. OK
    mais quelle conséquence en terme de flux de contrôle si j'affecte la carte
    à deux champions ? Je pense qu'on devrait avoir un contrôle et que sauf
    forçage on ne peut avoir qu'un seul champion par entité. »

    ⚠️⚠️ Deux défauts, pas un : `confier()` n'AJOUTAIT qu'à la liste en place
    — décocher quelqu'un ne le retirait pas, donc on ne pouvait pas reprendre
    la carte à un champion — et rien ne bornait le nombre.
    """

    def test_la_liste_envoyee_REMPLACE_celle_en_place(self, app, scene):
        from Code.carto_access import entity_user_ids
        co = _cli(app, scene["coord"])
        assert co.post("/cartography/api/carto/%d/confier" % scene["entite"],
                       json={"user_ids": [scene["champ"]]}).status_code == 200
        assert co.post("/cartography/api/carto/%d/confier" % scene["entite"],
                       json={"user_ids": [scene["autre"]]}).status_code == 200
        with app.app_context():
            assert entity_user_ids(scene["entite"]) == {scene["autre"]}, (
                "« Changer » doit changer, pas ajouter")

    def test_DEUX_champions_sont_refuses_sans_forcage(self, app, scene):
        from Code.carto_access import entity_user_ids
        co = _cli(app, scene["coord"])
        r = co.post("/cartography/api/carto/%d/confier" % scene["entite"],
                    json={"user_ids": [scene["champ"], scene["autre"]]})
        assert r.status_code == 409, r.data[:200]
        assert r.get_json()["code"] == "plusieurs_champions"
        with app.app_context():
            assert not entity_user_ids(scene["entite"]), (
                "rien ne doit avoir été écrit")

    def test_le_FORCAGE_les_accepte(self, app, scene):
        """⚠️ On refuse par défaut, on n'interdit pas : le boss demandait
        « sauf forçage »."""
        from Code.carto_access import entity_user_ids
        co = _cli(app, scene["coord"])
        r = co.post("/cartography/api/carto/%d/confier" % scene["entite"],
                    json={"user_ids": [scene["champ"], scene["autre"]],
                          "plusieurs": True})
        assert r.status_code == 200, r.data[:200]
        with app.app_context():
            assert entity_user_ids(scene["entite"]) == {scene["champ"],
                                                        scene["autre"]}

    def test_les_DEUX_champions_forces_dessinent(self, app, scene):
        """⚠️⚠️ « À quelqu'un d'autre » veut dire **que je n'en suis pas**, pas
        « il y en a un autre que moi » : avec deux champions, compter le
        premier comme un tiers retirerait au second le crayon qu'on vient de
        lui donner."""
        from Code.carto_access import can_edit
        from Code.models.models import Entity, User
        _confier(app, scene["entite"], scene["champ"])
        _confier(app, scene["entite"], scene["autre"])
        with app.app_context():
            e = db.session.get(Entity, scene["entite"])
            for cle in ("champ", "autre"):
                assert can_edit(e, db.session.get(User, scene[cle])), cle

    def test_la_fenetre_porte_la_case_et_le_regime(self):
        h = _sans_commentaires_html(_lire(HTML_CONFIER))
        assert 'id="cfc-plusieurs"' in h
        js = _sans_commentaires_js(h)
        assert "plusieurs: el('cfc-plusieurs').checked" in js
        # ⚠️ La case qu'on vient de cocher décoche les autres, sauf forçage.
        i = js.index("function uneSeule")
        corps = _corps(js, i)
        assert "el('cfc-plusieurs').checked" in corps
        assert "i.checked = false" in corps


# ═══════════════════════════════════════════════════════════════════════════
#  ⑥ Le rappel est PERMANENT
# ═══════════════════════════════════════════════════════════════════════════

class TestLeRappelEstPermanent:
    """« Si je vais sur une autre entité ou que je quitte, quand je me
    reconnecte je n'ai plus aucun message. Donc je peux oublier que j'ai une
    carte en cours et toujours pas validée par le coordinateur. »

    ⚠️⚠️ Le rappel EXISTAIT : la fenêtre de bienvenue porte « n cartes vous
    ont été confiées à dessiner ». Mais elle ne se MONTRE que si le changelog
    a bougé depuis la dernière lecture — lue une fois, elle ne revient plus. Et
    une carte SOUMISE n'avait aucune ligne du tout.
    """

    def test_une_carte_SOUMISE_a_sa_ligne_d_attente(self, app, scene):
        from Code.bienvenue import attentes
        from Code.models.models import User
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        with app.test_request_context("/"):
            champ = db.session.get(User, scene["champ"])
            cles = [a["cle"] for a in attentes(champ, "fr")]
        assert "ma_carte" in cles, cles

    def test_et_elle_disparait_une_fois_tranchee(self, app, scene):
        from Code.bienvenue import attentes
        from Code.models.models import User
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        _dessiner(c, scene["entite"])
        c.post("/cartography/api/carto/%d/soumettre" % scene["entite"], json={})
        _cli(app, scene["coord"]).post(
            "/cartography/api/carto/%d/valider" % scene["entite"], json={})
        with app.test_request_context("/"):
            champ = db.session.get(User, scene["champ"])
            cles = [a["cle"] for a in attentes(champ, "fr")]
        assert "ma_carte" not in cles, cles

    def test_la_ligne_existe_dans_les_DEUX_langues(self):
        from Code.translations import TRANSLATIONS
        for cle in ("carte.att_soumise_1", "carte.att_soumise_n",
                    "welcome.attend_1", "welcome.attend_n"):
            for lang in ("fr", "en"):
                assert TRANSLATIONS[lang].get(cle), (cle, lang)
            assert TRANSLATIONS["fr"][cle] != TRANSLATIONS["en"][cle], cle

    def test_le_bouton_de_la_nav_porte_une_PASTILLE(self, app, scene):
        """⚠️ On ne force PAS la fenêtre à revenir : elle est MODALE, et la
        remontrer à chaque page est le défaut corrigé le 31/10. La pastille est
        permanente et ne bloque rien."""
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        page = c.get("/activities/map").get_data(as_text=True)
        assert 'class="nav-bienvenue a-du-neuf"' in page, (
            "la pastille doit s'allumer quand quelque chose attend")
        assert 'class="nav-bienvenue-n"' in page

    def test_rien_n_attend_rien_ne_s_allume(self, app, scene):
        """⚠️ Le contre-témoin : une pastille permanente ne dirait plus rien."""
        c = _cli(app, scene["user"])
        page = c.get("/parametres/").get_data(as_text=True)
        assert "nav-bienvenue-n" not in page

    def test_la_pastille_n_est_PAS_rognee(self):
        """⚠️ Elle est posée au coin, DEHORS : `.nav-bienvenue` ne doit donc
        pas être en `overflow: hidden` — c'est ce qui aurait rogné net la même
        pastille sur le disque de verre du bandeau de la page Carte."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        i = css.index(".nav-bienvenue {")
        corps = _corps(css, i)
        assert "overflow" not in corps, corps
        assert "position: relative" in css[css.index(".nav-bienvenue {"):]


# ═══════════════════════════════════════════════════════════════════════════
#  ⑦ L'état et le champion dans la LISTE des entités
# ═══════════════════════════════════════════════════════════════════════════

class TestLEtatDansLaListeDesEntites:
    """« Côté coordinateur il n'y a pas de monitoring sur ce qui est en cours.
    Ce serait bien au moins dans le management des entités de pouvoir avoir
    une information claire : le statut, et quel champion s'en occupe. »

    ⚠️ L'information EXISTAIT, dans le bandeau de la carto ACTIVE, et nulle
    part dans la liste — où l'on choisit justement laquelle ouvrir.
    """

    def test_la_reponse_porte_l_etat_et_le_champion(self, app, scene):
        _confier(app, scene["entite"], scene["champ"])
        co = _cli(app, scene["coord"])
        lignes = co.get("/activities/api/entities").get_json()
        mienne = [d for d in lignes if d["id"] == scene["entite"]]
        assert mienne, lignes
        d = mienne[0]
        assert d["carto_etat"] == "creation", d
        assert d["champions"] == ["Champ T199"], d

    def test_le_cout_ne_grandit_PAS_avec_la_liste(self, app, scene):
        """⚠️ UNE requête pour tous les champions, jamais une par entité :
        c'est la forme qui a mis le tableau des compétences à deux minutes et
        demie."""
        from sqlalchemy import event
        from Code.models.models import Entity, EntityUserAccess

        co = _cli(app, scene["coord"])
        _confier(app, scene["entite"], scene["champ"])

        def compter():
            vues = []

            def espion(conn, cur, sql, params, ctx, many):
                vues.append(sql)

            with app.app_context():
                event.listen(db.engine, "before_cursor_execute", espion)
                try:
                    co.get("/activities/api/entities")
                finally:
                    event.remove(db.engine, "before_cursor_execute", espion)
            return len(vues)

        avant = compter()
        neuves = []
        with app.app_context():
            for k in range(4):
                e = Entity(name="Carte %s %d" % (scene["marque"], k),
                           owner_id=scene["coord"])
                db.session.add(e)
                db.session.flush()
                db.session.add(EntityUserAccess(entity_id=e.id,
                                                user_id=scene["autre"]))
                neuves.append(e.id)
            db.session.commit()
        try:
            apres = compter()
            # ⚠️ Chaque entité paie SON compte d'activités (c'était déjà le
            # cas) : on garde le coût des CHAMPIONS, pas celui de la route.
            assert apres - avant <= 4, (
                "quatre entités de plus ne doivent coûter que leurs quatre "
                "comptes d'activités : %d → %d" % (avant, apres))
        finally:
            with app.app_context():
                EntityUserAccess.query.filter(
                    EntityUserAccess.entity_id.in_(neuves)).delete(
                    synchronize_session=False)
                for eid in neuves:
                    e = db.session.get(Entity, eid)
                    if e is not None:
                        db.session.delete(e)
                db.session.commit()

    def test_une_carte_VALIDEE_ne_porte_AUCUNE_pastille(self):
        """⚠️ C'est l'état normal de presque toutes les lignes : une pastille
        sur chacune ne dirait plus rien, et on cesserait de lire celles qui
        comptent."""
        js = _sans_commentaires_js(_lire(JS_MAP))
        i = js.index("function pastilleEtat")
        corps = _corps(js, i)
        assert "'valide'" in corps and "return ''" in corps, corps[:300]

    def test_la_pastille_est_rendue_dans_la_liste(self):
        js = _sans_commentaires_js(_lire(JS_MAP))
        assert "${pastilleEtat(e)}" in js
        css = _sans_commentaires_css(_lire(CSS_MAP))
        for classe in (".entity-etat-badge", ".entity-etat-badge.est-confier",
                       ".entity-etat-badge.est-soumis"):
            assert classe in css, classe

    def test_les_trois_libelles_existent_dans_les_deux_langues(self):
        from Code.translations import TRANSLATIONS
        for cle in ("map.et_confier", "map.et_cours", "map.et_valider"):
            for lang in ("fr", "en"):
                assert TRANSLATIONS[lang].get(cle), (cle, lang)
            assert TRANSLATIONS["fr"][cle] != TRANSLATIONS["en"][cle], cle
        assert "{qui}" in TRANSLATIONS["fr"]["map.et_cours"]
        assert "{qui}" in TRANSLATIONS["en"]["map.et_cours"]


# ═══════════════════════════════════════════════════════════════════════════
#  ⑥ bis — l'état DANS LA CELLULE DE NAV, là où l'on change de carto
# ═══════════════════════════════════════════════════════════════════════════

class TestLEtatDansLaCelluleDeNav:
    """« Fais en sorte que l'état d'une carto apparaisse dans la liste de nos
    entités dans notre cellule en haut à gauche de la nav. »

    ⚠️ Rien à servir : ce panneau appelle DÉJÀ `/activities/api/entities`, la
    même réponse que la liste de la page Carte — avec `carto_etat` et les
    champions depuis le 09/12. C'est l'affichage qui manquait, et il manquait
    au moment précis où l'on se demande dans quelle carto aller travailler.
    """

    def test_le_panneau_lit_bien_la_MEME_reponse(self):
        """⚠️ S'il appelait un autre endpoint, l'état ne suivrait pas celui de
        la page Carte au premier changement de l'un des deux."""
        js = _sans_commentaires_js(_lire(JS_NAV))
        assert "'/activities/api/entities'" in js, js[:200]

    def test_la_pastille_est_rendue_dans_la_ligne(self):
        js = _sans_commentaires_js(_lire(JS_NAV))
        corps = _corps(js, js.index("function ligne"))
        assert "etatCarto(e)" in corps, corps

    def test_une_carte_VALIDEE_ne_porte_rien_dans_la_nav_NON_PLUS(self):
        """⚠️ C'est l'état normal de presque toutes les lignes : une pastille
        sur chacune ne dirait plus rien. Trois états parlent, le quatrième se
        tait — ici comme sur la page Carte."""
        js = _sans_commentaires_js(_lire(JS_NAV))
        corps = _corps(js, js.index("function etatCarto"))
        assert "'valide'" in corps and "return ''" in corps, corps

    def test_les_trois_etats_qui_PARLENT_sont_rendus(self):
        js = _sans_commentaires_js(_lire(JS_NAV))
        corps = _corps(js, js.index("function etatCarto"))
        for cle in ("et_valider", "et_confier", "et_cours"):
            assert "T('%s')" % cle in corps, (cle, corps)
        assert "champions" in corps, corps

    def test_les_libelles_sont_LES_MEMES_que_ceux_de_la_page_Carte(self):
        """⚠️⚠️ Un seul fait, un seul mot. Deux jeux d'étiquettes pour l'état
        d'une carte finiraient par en dire deux choses — et c'est le même
        écran, à deux endroits."""
        nav = _sans_commentaires_html(_lire(HTML_NAV))
        carte = _sans_commentaires_html(_lire(HTML_MAP))
        for cle in ("map.et_confier", "map.et_cours", "map.et_valider"):
            assert "t('%s')" % cle in nav, (
                "la nav doit lire la clé de la page Carte, pas une jumelle : "
                "%s" % cle)
            assert "t('%s')" % cle in carte, cle

    def test_la_page_SERT_vraiment_les_trois_libelles(self, auth_client):
        """Le contrôle qui compte : ce que le navigateur reçoit, pas ce que le
        gabarit écrit."""
        from Code.translations import TRANSLATIONS
        html = auth_client.get("/activities/view").get_data(as_text=True)
        i = html.index("window.NAVID_I18N")
        # ⚠️ On borne sur `};`, jamais sur la première accolade fermante :
        # `act_n` vaut « {n} activités » et refermerait le bloc en son milieu.
        bloc = html[i:html.index("};", i)]
        for cle in ("map.et_confier", "map.et_cours", "map.et_valider"):
            # ⚠️ La langue de la session appartient au fichier qui a tourné
            # avant celui-ci : on vérifie que le serveur a RÉSOLU la clé, dans
            # l'une ou l'autre langue — jamais qu'il a servi le français.
            # ⚠️ `| tojson` échappe hors ASCII : « · » part en `·`, et la
            # chaîne du catalogue ne se retrouve pas telle quelle.
            valeurs = []
            for lang in ("fr", "en"):
                v = TRANSLATIONS[lang][cle]
                valeurs += [v, json.dumps(v)[1:-1]]
            assert any(v in bloc for v in valeurs), (cle, valeurs, bloc)
            assert cle not in bloc, "la clé brute est servie : %s" % cle

    def test_la_pastille_n_est_PAS_GRISEE_par_un_selecteur_de_descendant(self):
        """⚠️⚠️ `.navmoi-c-id span` vaut (0,1,1) et bat `.navmoi-c-et`
        (0,1,0) sur la `color` : la pastille serait sortie grise, quelle que
        soit la sienne — le piège de spécificité que cette feuille a déjà payé
        trois fois. On vise la LIGNE, pas ses descendants."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        assert ".navmoi-c-id span" not in css, (
            "ce sélecteur de descendant reprendrait la couleur de la pastille")
        assert ".navmoi-c-meta" in css

    def test_le_texte_de_la_pastille_a_son_PROPRE_span(self):
        """⚠️ `text-overflow` ne s'applique pas au texte NU d'un conteneur
        flex, qui en devient un élément anonyme : sans ce span, un nom de
        champion long passerait à la ligne au milieu d'une pilule de 320 px."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        i = css.index(".navmoi-c-et > span")
        regle = css[i:css.index("}", i)]
        assert "text-overflow" in regle and "ellipsis" in regle, regle
        js = _sans_commentaires_js(_lire(JS_NAV))
        corps = _corps(js, js.index("function pastille"))
        assert "'<span>' + esc(texte) +" in corps, corps

    def test_les_trois_classes_d_etat_sont_declarees(self):
        css = _sans_commentaires_css(_lire(CSS_NAV))
        for classe in (".navmoi-c-et",
                       ".navmoi-c-et.est-confier",
                       ".navmoi-c-et.est-soumis"):
            assert classe in css, classe


# ═══════════════════════════════════════════════════════════════════════════
#  ⑧ La carto ouverte survit à la déconnexion
# ═══════════════════════════════════════════════════════════════════════════

class TestLaCartoOuverteSurvitALaDeconnexion:
    """« Si je commence à créer ma nouvelle map, que je me déconnecte, quand
    je me reconnecte je reviens sur le dernier affichage de la dernière entité
    validée. »

    ⚠️⚠️ La cause n'est PAS la validation, comme le boss le supposait :
    `get_active` ne rangeait l'entité active que dans la SESSION Flask, qui
    meurt à la déconnexion — et le repli est « sa première entité par ordre
    d'insertion », or un champion ne POSSÈDE pas la carto qu'on lui confie. Le
    défaut valait pour tout le monde.
    """

    def test_elle_est_retenue_sur_le_COMPTE(self, app, scene):
        from Code.models.models import User
        _confier(app, scene["entite"], scene["champ"])
        c = _cli(app, scene["champ"])
        assert c.post("/activities/api/entities/%d/activate" % scene["entite"]
                      ).status_code == 200
        with app.app_context():
            db.session.expire_all()
            u = db.session.get(User, scene["champ"])
            assert u.active_entity_id == scene["entite"], (
                "la carto ouverte doit être retenue sur le compte")

    def test_une_SESSION_NEUVE_y_revient(self, app, scene):
        """Le geste du signalement : on travaille, on part, on revient.

        ⚠️⚠️ Le champion possède ICI sa propre carto, et c'est ce qui rend le
        cas probant : le REPLI de `get_active` est « sa première entité par
        ordre d'insertion », donc sans la colonne il atterrissait dessus. Sans
        cette seconde entité, le repli retombait par chance sur la carto
        confiée — la seule qu'il pouvait ouvrir — et le cliquet restait VERT
        sur le défaut. Mesuré.
        """
        from Code.models.models import Entity
        _confier(app, scene["entite"], scene["champ"])
        with app.app_context():
            sienne = Entity(name="A sa carto %s" % scene["marque"],
                            owner_id=scene["champ"])
            db.session.add(sienne)
            db.session.commit()
            sid = sienne.id
        try:
            # Le repli l'enverrait là : c'est la seule qu'il POSSÈDE.
            with app.test_request_context("/"):
                from flask import session as sess
                sess["user_id"] = scene["champ"]
                assert Entity.get_active(scene["champ"]).id == sid

            c = _cli(app, scene["champ"])
            c.post("/activities/api/entities/%d/activate" % scene["entite"])
            # Une session toute neuve : celle d'avant n'existe plus.
            with app.test_request_context("/"):
                from flask import session as sess
                sess["user_id"] = scene["champ"]
                e = Entity.get_active(scene["champ"])
                assert e is not None and e.id == scene["entite"], (
                    "on doit revenir sur la carto qu'on travaillait, pas sur "
                    "sa première entité")
        finally:
            with app.app_context():
                e = db.session.get(Entity, sid)
                if e is not None:
                    db.session.delete(e)
                db.session.commit()

    def test_un_identifiant_CADUC_retombe_sur_le_repli(self, app, scene):
        """⚠️ Pas de clé étrangère sur cette colonne, délibérément : un
        identifiant devenu caduc est revalidé par `can_read` et remplacé, là
        où une FK aurait fait refuser la suppression d'une carto en PostgreSQL
        — et pas en SQLite, donc invisible aux tests."""
        from Code.models.models import Entity, User
        with app.app_context():
            u = db.session.get(User, scene["coord"])
            u.active_entity_id = 99999999
            db.session.commit()
        with app.test_request_context("/"):
            from flask import session as sess
            sess["user_id"] = scene["coord"]
            e = Entity.get_active(scene["coord"])
            assert e is None or e.id != 99999999

    def test_la_colonne_n_a_AUCUNE_cle_etrangere(self):
        """⚠️ Le cliquet porte sur l'INVARIANT, pas sur la ligne du modèle :
        une FK ajoutée demain obligerait à détacher cette colonne dans la
        cascade de suppression d'une carto, et PostgreSQL refuserait la
        suppression là où SQLite l'accepte."""
        from Code.models.models import User
        col = User.__table__.columns["active_entity_id"]
        assert not list(col.foreign_keys), (
            "aucune clé étrangère sur users.active_entity_id")
        assert col.nullable, "nullable, donc aucune reprise à jouer"

    def test_la_memoire_ne_touche_PAS_la_session_de_l_appelant(self, app, scene):
        """⚠️⚠️ Sur une connexion DÉDIÉE : `get_active` est appelée depuis des
        routes qui ÉCRIVENT, et un `commit()` sur leur session validerait leur
        travail à moitié écrit — un `rollback` le jetterait. C'est le motif de
        `pulse_track` et de la sonde de `get_calendar_params`."""
        from Code.models.models import Entity, User
        with app.app_context():
            u = db.session.get(User, scene["coord"])
            u.last_name = "EN-ATTENTE"
            db.session.flush()
            Entity._memoriser_active(scene["coord"], scene["entite"])
            # Le travail en attente est TOUJOURS là, et annulable.
            assert db.session.get(User, scene["coord"]).last_name == "EN-ATTENTE"
            db.session.rollback()
            db.session.expire_all()
            assert db.session.get(User, scene["coord"]).last_name == "T199"
