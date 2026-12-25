# -*- coding: utf-8 -*-
"""La fenêtre d'examen de la page Carte (`carto_examen.js`) et sa comparaison
avant / après (`carto_comparaison.js`), EXÉCUTÉES.

Seules leurs routes et leur source étaient vérifiées. Ici un coordinateur ouvre
la vraie page `/activities/map` dans Chromium : listes, détails, décisions et
viewers passent par les VRAIES routes, avec effet lu en base. On ne forge que
les pannes, les retards et les cas que le décor ne peut pas produire.

Ce que l'exécution a révélé, gardé ici :
  · le message tapé disparaissait dès que le serveur refusait la décision, ou
    en allant lire une autre proposition ;
  · une décision revenue tard arrachait la proposition qu'on lisait ;
  · la file des activités illisible passait pour VIDE : « Plus rien à
    examiner », et le bandeau s'éteignait ;
  · fermer pendant l'enregistrement laissait l'ancienne carto à l'écran ;
  · « Ouvrir cette carto » refusé ne disait rien ;
  · au clavier, ouvrir une proposition perdait le focus ;
  · en grand format, l'onglet d'une vue absente ne menait nulle part.
"""
import copy
import json
import uuid

import pytest

from Code.extensions import db
from tests.test_190_outils_page_executee import (  # noqa: F401  (fixture)
    ORIGINE, _client_flask, navigateur)
from tests.test_205_fiche_activite_executee import Fiche

MARQUE = "T219"
FILE_C = "/cartography/api/changes/a_examiner"
FILE_A = "/api/propositions/a_examiner"

pytestmark = pytest.mark.cartography


# ═══════════════════════════════════════════════════════════════════════════
#  BANC
# ═══════════════════════════════════════════════════════════════════════════

def _diag(*labels, liens=1):
    formes = [{"id": f"s{i}", "type": "process", "label": n, "x": 100 + 300 * i,
               "y": 0, "w": 120, "h": 60,
               "color": "#ec4899"} for i, n in enumerate(labels)]
    return {"shapes": formes,
            "bands": [{"id": "b1", "label": "Bande", "color": "#ec4899",
                       "height": 300}],
            "connections": [{"id": "c1", "fromId": "s0", "toId": "s1",
                             "color": "#475569", "label": "flux"}][:liens]}


class Examen(Fiche):

    def __init__(self, nav, client, d):
        super().__init__(nav, client, None)
        self.d = d
        self.retenir = set()     # chemins dont la réponse attend
        self.retenues = []
        self.coupes = set()      # chemins dont la connexion tombe
        self.forge = {}          # chemin → fonction(json) → json
        self.ctx.add_init_script("window.__charge = Math.random();")

    def _servir(self, route):
        chemin = "/" + route.request.url.split("/", 3)[-1]
        suite = super()._servir

        def rendre():
            if chemin in self.coupes:
                return route.abort()
            if chemin in self.forge:
                corps = self.client.get(chemin).get_json()
                return route.fulfill(status=200, content_type="application/json",
                                     body=json.dumps(self.forge[chemin](corps)))
            return suite(route)
        if chemin in self.retenir:
            self.retenues.append(rendre)
            return None
        return rendre()

    def attendre_retenues(self, n=1):
        for _ in range(250):
            if len(self.retenues) >= n:
                return
            self.page.wait_for_timeout(20)
        raise AssertionError("aucune requête retenue")

    def relacher(self):
        self.retenir.clear()
        gardees, self.retenues = self.retenues, []
        for f in gardees:
            f()

    def charger(self):
        self.page.goto(ORIGINE + "/activities/map")
        self.page.add_style_tag(
            content="#welcome-popup-overlay{display:none!important}")
        return self.page

    def ouvrir_fenetre(self, attendre=True):
        self.page.locator("#cex-bandeau").dispatch_event("click")
        if attendre:
            self.page.wait_for_selector("#cex-detail h4, .cex-fini, #cex-detail .cex-err")

    def cliquer(self, cle):
        self.page.locator(f".cex-item[data-id='{cle}']").click()

    def choisir(self, cle):
        self.cliquer(cle)
        self.lu(cle)

    def lu(self, cle):
        """La proposition `cle` est choisie ET son détail affiché."""
        self.attendre("""([c, t]) => {
            const on = document.querySelector('.cex-item.is-on');
            const h = document.querySelector('#cex-detail h4');
            return on && on.dataset.id === c && h && h.textContent === t;
        }""", [cle, self.d["titres"][cle]])

    def trancher(self, action):
        self.page.locator(f"[data-trancher='{action}']").click()

    def toast(self, contient):
        self.attendre("""t => { const e = document.getElementById('cex-toast');
                               return e && e.textContent.includes(t); }""", contient)
        return self.page.text_content("#cex-toast")

    def ton(self):
        return self.page.get_attribute("#cex-toast", "class")

    def cles(self):
        return self.page.eval_on_selector_all(
            ".cex-item", "es => es.map(e => e.dataset.id)")

    def choisie(self):
        return self.page.get_attribute(".cex-item.is-on", "data-id")

    def ouverte(self):
        return self.page.evaluate("() => !document.getElementById('cex').hidden")

    def bandeau(self):
        return (self.page.text_content("#cex-bandeau-titre"),
                self.page.text_content("#cex-bandeau-sous"))

    def bandeau_visible(self):
        return self.page.evaluate(
            "() => !document.getElementById('cex-bandeau').hidden")

    def charge(self):
        return self.page.evaluate("() => window.__charge")

    def rechargee(self, avant):
        self.page.wait_for_function(
            "a => window.__charge !== undefined && window.__charge !== a",
            arg=avant, timeout=5000)

    def comparaison_prete(self, n=2):
        self.page.wait_for_function(
            "n => document.querySelectorAll('.cmp-vue.is-pret').length === n",
            arg=n, timeout=12000)


@pytest.fixture
def decor(app):
    """Deux cartos communes (A active), trois propositions en attente :
    c1 sur A, a1 (fiche d'activité) sur A, c2 sur B — toutes d'un champion."""
    from Code.models.models import (Activities, ActivityChangeRequest,
                                    CartoChangeRequest, Data, Entity, Link,
                                    Role, Task, User, activity_roles)
    from Code.security import hash_password
    tag = uuid.uuid4().hex[:6]
    with app.app_context():
        # La file est celle de TOUTE la base : les restes d'autres fichiers
        # sont mis de côté, et rendus à la fin.
        geles = []
        for m in (CartoChangeRequest, ActivityChangeRequest):
            for x in m.query.filter_by(status="pending").all():
                geles.append((m, x.id))
                x.status = "gele"

        def compte(prenom, statut):
            u = User(first_name=prenom, last_name=tag, status=statut,
                     email=f"{prenom.lower()}.{tag}@t219.test",
                     password=hash_password("x"))
            db.session.add(u)
            return u
        coord, champ = compte("Coord", "coordinateur"), compte("Lou", "champion")
        db.session.flush()

        avant = _diag("Recevoir", "Trier")
        def carto(nom):
            e = Entity(name=nom, owner_id=coord.id, is_shared=True,
                       socle_etat="valide", optiqcarto_data=json.dumps(avant))
            db.session.add(e)
            db.session.flush()
            return e
        ea, eb = carto(f"A <i>{MARQUE}</i> {tag}"), carto(f"B {MARQUE} {tag}")
        act = Activities(name=f"Recevoir {tag}", entity_id=ea.id)
        db.session.add(act)
        db.session.flush()

        def prop(e, titre, apres, message=None):
            cr = CartoChangeRequest(
                entity_id=e.id, author_id=champ.id, status="pending",
                title=titre, message=message, diagram=json.dumps(apres),
                base_diagram=json.dumps(avant))
            db.session.add(cr)
            db.session.flush()
            return cr
        c1 = prop(ea, "Titre <b>un</b>",
                  _diag("Recevoir", "Contrôler", "Expédier"), "Merci <u>!</u>")
        c2 = prop(eb, "Titre deux", _diag("Recevoir", "Trier", liens=0))
        db.session.commit()
        d = {"tag": tag, "coord": coord.id, "champ": champ.id, "ea": ea.id,
             "eb": eb.id, "act": act.id, "p1": c1.id, "p2": c2.id,
             "c1": f"c{c1.id}", "c2": f"c{c2.id}", "auteur": f"Lou {tag}",
             "n_a": ea.name, "n_b": eb.name, "n_act": act.name}

    # La proposition d'activité naît par les vraies routes du champion.
    lou = _client_flask(app, d["champ"], d["ea"])
    for nom in ("Peser", "Étiqueter"):
        assert lou.post("/tasks/add", json={"activity_id": d["act"],
                                            "name": nom}).status_code == 202
    r = lou.post("/api/propositions/envoyer", json={"message": "Deux tâches"})
    assert r.status_code == 201, r.get_json()
    p = r.get_json()["proposition"]
    d["pa"], d["a1"] = p["id"], f"a{p['id']}"
    d["titres"] = {d["c1"]: "Titre <b>un</b>", d["c2"]: "Titre deux",
                   d["a1"]: p["title"] or "Plusieurs activités"}
    yield d
    with app.app_context():
        db.session.rollback()
        ents = [d["ea"], d["eb"]]
        for m in (CartoChangeRequest, ActivityChangeRequest):
            m.query.filter(m.entity_id.in_(ents)).delete()
        Link.query.filter(Link.entity_id.in_(ents)).delete()
        acts = [a.id for a in Activities.query.filter(Activities.entity_id.in_(ents))]
        db.session.execute(activity_roles.delete().where(
            activity_roles.c.activity_id.in_(acts)))
        Task.query.filter(Task.activity_id.in_(acts)).delete()
        for m in (Data, Role, Activities):
            m.query.filter(m.entity_id.in_(ents)).delete()
        Entity.query.filter(Entity.id.in_(ents)).delete()
        User.query.filter(User.id.in_([d["coord"], d["champ"]])).delete()
        for m, i in geles:
            x = db.session.get(m, i)
            if x is not None:
                x.status = "pending"
        db.session.commit()


@pytest.fixture
def ex(app, navigateur, decor):  # noqa: F811
    f = Examen(navigateur, _client_flask(app, decor["coord"], decor["ea"]), decor)
    f.charger()
    yield f
    f.fermer()


def _lire(app, modele, i, *champs):
    with app.app_context():
        db.session.expire_all()
        o = db.session.get(modele, i)
        return tuple(getattr(o, c) for c in champs)


def _carto(app, i, *champs):
    from Code.models.models import CartoChangeRequest
    return _lire(app, CartoChangeRequest, i, *champs)


def _acti(app, i, *champs):
    from Code.models.models import ActivityChangeRequest
    return _lire(app, ActivityChangeRequest, i, *champs)


def _formes(app, eid):
    from Code.models.models import Entity
    brut, = _lire(app, Entity, eid, "optiqcarto_data")
    return [s["label"] for s in json.loads(brut)["shapes"]]


def _taches(app, aid):
    from Code.models.models import Task
    with app.app_context():
        db.session.expire_all()
        return sorted(t.name for t in Task.query.filter_by(activity_id=aid))


def _api_c(d, n=1):
    return f"/cartography/api/changes/{d['p%d' % n]}"


def _api_a(d):
    return f"/api/propositions/{d['pa']}"


# ═══════════════════════════════════════════════════════════════════════════
#  1 · LE BANDEAU ET LA LISTE
# ═══════════════════════════════════════════════════════════════════════════

class TestOuvrir:

    def test_le_bandeau_compte_les_deux_files(self, ex):
        assert ex.bandeau() == ("3 modifications proposées attendent votre décision",
                                "Sur 2 cartos")
        assert not ex.ouverte()

    def test_ouvrir_fige_la_page_et_ne_leve_rien(self, ex):
        ex.ouvrir_fenetre()
        assert ex.ouverte()
        assert "cex-ouverte" in ex.page.get_attribute("body", "class")
        ex.comparaison_prete()
        assert ex.erreurs == []

    def test_la_liste_est_groupee_par_carto_triee_par_nom(self, ex, decor):
        ex.ouvrir_fenetre()
        assert ex.cles() == [decor["c1"], decor["a1"], decor["c2"]]
        assert ex.page.locator(".cex-groupe-nom span").all_text_contents() == [
            decor["n_a"], decor["n_b"]]
        assert ex.page.locator(".cex-groupe-nom b").all_text_contents() == ["2", "1"]

    def test_le_sous_titre_compte(self, ex):
        ex.ouvrir_fenetre()
        assert ex.page.text_content("#cex-sous") == "3 en attente"

    def test_la_premiere_est_choisie_et_annoncee(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        assert ex.page.get_attribute(".cex-item.is-on", "aria-current") == "true"
        assert ex.page.locator(".cex-item[aria-current]").count() == 1

    def test_chaque_genre_a_son_infobulle(self, ex, decor):
        ex.ouvrir_fenetre()
        genre = lambda c: ex.page.get_attribute(  # noqa: E731
            f".cex-item[data-id='{c}'] .cex-genre", "title")
        assert genre(decor["c1"]) == "Modification de la carte"
        assert genre(decor["a1"]) == "Modification des données d'une activité"

    def test_un_nom_n_est_jamais_du_HTML(self, ex):
        ex.ouvrir_fenetre()
        assert ex.page.locator("#cex-liste i:not([class]), #cex-liste b b, "
                               "#cex-detail h4 b, .cex-msg u").count() == 0
        assert ex.page.text_content(".cex-msg") == "Merci <u>!</u>"

    def test_une_seule_proposition_replie_la_liste(self, ex, decor):
        ex.forge[FILE_A] = lambda j: {"requests": []}
        ex.forge[FILE_C] = lambda j: {"requests": j["requests"][:1]}
        ex.ouvrir_fenetre()
        assert "is-seule" in ex.page.get_attribute("#cex-corps", "class")
        assert ex.page.text_content("#cex-sous") == "1 en attente"
        assert ex.bandeau() == ("Une modification proposée attend votre décision",
                                f"Sur la carto « {decor['n_a']} »")

    def test_sans_titre_ni_carto_les_replis(self, ex, decor):
        def nu(j):
            j = copy.deepcopy(j)
            for r in j["requests"]:
                r.update(title="", entity_name=None, entity_id=None)
            return j
        ex.forge[FILE_C] = ex.forge[FILE_A] = nu
        ex.ouvrir_fenetre()
        titres = [t.strip() for t in
                  ex.page.locator(".cex-item-titre").all_text_contents()]
        assert titres == ["Proposition sans titre"] * 2 + ["Plusieurs activités"]
        assert ex.page.text_content(".cex-groupe-nom span") == "—"

    def test_deja_tout_traite_ailleurs(self, ex):
        ex.forge[FILE_A] = ex.forge[FILE_C] = lambda j: {"requests": []}
        ex.ouvrir_fenetre()
        assert ex.page.text_content(".cex-fini b") == "Plus rien à examiner."
        assert "is-fini" in ex.page.get_attribute(".cex-boite", "class")
        assert not ex.bandeau_visible()

    def test_la_date_est_lue_en_UTC(self, ex):
        """Le serveur écrit sans fuseau : prise pour l'heure locale, elle
        serait décalée."""
        def dater(j):
            for r, iso in zip(j["requests"], ("2026-07-14T10:30:00",
                                              "2026-07-14T10:30:00Z")):
                r["created_at"] = iso
            return j
        ex.forge[FILE_C] = dater
        ex.ouvrir_fenetre()
        attendu = ex.page.evaluate(
            "() => new Date(Date.UTC(2026, 6, 14, 10, 30)).toLocaleString('fr-FR',"
            "{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})")
        metas = ex.page.locator(".cex-item-meta").all_text_contents()
        assert metas[0].endswith(attendu) and metas[2].endswith(attendu)


class TestFermer:

    @pytest.mark.parametrize("cible", [".cex-x", ".cex-fond"])
    def test_la_croix_et_le_fond(self, ex, cible):
        ex.ouvrir_fenetre()
        ex.page.locator(cible).dispatch_event("click")
        assert not ex.ouverte()
        assert "cex-ouverte" not in (ex.page.get_attribute("body", "class") or "")

    def test_echap(self, ex):
        ex.ouvrir_fenetre()
        ex.page.keyboard.press("Escape")
        assert not ex.ouverte()

    def test_une_autre_touche_ne_ferme_pas(self, ex):
        ex.ouvrir_fenetre()
        ex.page.keyboard.press("a")
        assert ex.ouverte()

    def test_fermer_demonte_les_viewers(self, ex):
        ex.ouvrir_fenetre()
        ex.page.wait_for_selector("#cex-cmp iframe", state="attached")
        ex.page.keyboard.press("Escape")
        assert ex.page.locator("#cex-cmp iframe").count() == 0

    def test_sans_decision_la_page_n_est_pas_rechargee(self, ex):
        avant = ex.charge()
        ex.ouvrir_fenetre()
        ex.page.keyboard.press("Escape")
        ex.page.wait_for_timeout(200)
        assert ex.charge() == avant

    def test_refermee_avant_la_liste_elle_ne_charge_aucun_detail(self, ex, decor):
        ex.retenir.add(FILE_C)
        ex.ouvrir_fenetre(attendre=False)
        ex.attendre_retenues()
        ex.page.keyboard.press("Escape")
        ex.relacher()
        ex.page.wait_for_timeout(250)
        assert ex.cles() == []

    def test_refermee_avant_le_detail_aucun_viewer_ne_se_monte(self, ex, decor):
        ex.retenir.add(_api_c(decor))
        ex.ouvrir_fenetre(attendre=False)
        ex.attendre_retenues()
        ex.page.keyboard.press("Escape")
        ex.relacher()
        ex.page.wait_for_timeout(250)
        assert ex.page.locator("#cex iframe").count() == 0


class TestPannesDeLecture:

    @pytest.mark.parametrize("panne", ["500", "coupure"])
    def test_la_file_des_cartos_illisible(self, ex, panne):
        if panne == "500":
            ex.pannes[("GET", FILE_C)] = (500, {"error": "x"})
        else:
            ex.coupes.add(FILE_C)
        ex.ouvrir_fenetre()
        assert ex.page.text_content(".cex-err") == "Impossible de charger la proposition."
        assert ex.bandeau_visible()

    @pytest.mark.parametrize("panne", ["500", "coupure"])
    def test_la_file_des_activites_illisible_est_dite(self, ex, decor, panne):
        if panne == "500":
            ex.pannes[("GET", FILE_A)] = (500, {})
        else:
            ex.coupes.add(FILE_A)
        ex.ouvrir_fenetre()
        ex.toast("n'ont pas pu être lues")
        assert ex.cles() == [decor["c1"], decor["c2"]]
        assert ex.bandeau()[0].startswith("3 "), "un compte tronqué mentirait"

    def test_file_illisible_et_rien_d_autre_n_est_pas_FINI(self, ex):
        ex.pannes[("GET", FILE_A)] = (500, {})
        ex.forge[FILE_C] = lambda j: {"requests": []}
        ex.ouvrir_fenetre()
        assert ex.page.locator(".cex-fini").count() == 0
        assert "il en reste peut-être" in ex.page.text_content(".cex-err")
        assert ex.bandeau_visible()

    def test_rouvrir_apres_la_panne_relit_tout(self, ex):
        ex.pannes[("GET", FILE_A)] = (500, {})
        ex.ouvrir_fenetre()
        ex.page.keyboard.press("Escape")
        ex.pannes.clear()
        ex.ouvrir_fenetre(attendre=False)
        ex.attendre("() => document.querySelectorAll('.cex-item').length === 3")

    def test_un_detail_illisible_laisse_la_liste(self, ex, decor):
        ex.pannes[("GET", _api_c(decor))] = (404, {"error": "Proposition introuvable"})
        ex.ouvrir_fenetre()
        assert ex.page.locator("#cex-detail .cex-err").count() == 1
        ex.choisir(decor["c2"])

    def test_recliquer_un_detail_en_erreur_le_relit(self, ex, decor):
        ex.pannes[("GET", _api_c(decor))] = (500, {})
        ex.ouvrir_fenetre()
        ex.pannes.clear()
        ex.choisir(decor["c1"])


# ═══════════════════════════════════════════════════════════════════════════
#  2 · LE DÉTAIL
# ═══════════════════════════════════════════════════════════════════════════

class TestDetailCarto:

    def test_l_entete(self, ex, decor):
        ex.ouvrir_fenetre()
        assert ex.page.text_content(".cex-chip") == decor["n_a"]
        assert decor["auteur"] in ex.page.text_content(".cex-d-meta")

    def test_le_resume_compte_et_accorde(self, ex, decor):
        ex.ouvrir_fenetre()
        lignes = [" ".join(t.split()) for t in
                  ex.page.locator(".cex-sum li").all_text_contents()]
        assert any("Expédier" in x and x.startswith("1") for x in lignes)
        assert any("Trier → Contrôler" in x for x in lignes)

    def test_au_dela_de_quatre_noms_trois_points(self, ex, decor):
        def beaucoup(j):
            j["summary"].update(added=list("ABCDE"), links_added=2)
            return j
        ex.forge[_api_c(decor)] = beaucoup
        ex.ouvrir_fenetre()
        noms = ex.page.locator(".cex-sum-noms").first.text_content()
        assert noms == "A, B, C, D…"
        i18n = ex.page.evaluate("() => [CEX_I18N.added_p, CEX_I18N.links_added_p]")
        corps = ex.page.locator(".cex-sum").first.text_content()
        assert all(t in corps for t in i18n)

    def test_un_resume_vide_le_dit(self, ex, decor):
        def rien(j):
            j["summary"] = dict(added=[], removed=[], renamed=[], moved=[],
                                links_added=0, links_removed=0)
            return j
        ex.forge[_api_c(decor)] = rien
        ex.ouvrir_fenetre()
        assert ex.page.locator(".cex-vide").count() == 1

    def test_sans_changement_depuis_le_depot_aucune_alerte(self, ex):
        ex.ouvrir_fenetre()
        assert ex.page.locator(".cex-depuis").count() == 0

    def test_la_carto_a_bouge_depuis_le_depot(self, app, ex, decor):
        from Code.models.models import Entity
        with app.app_context():
            db.session.get(Entity, decor["ea"]).optiqcarto_data = json.dumps(
                _diag("Recevoir", "Trier", "Peindre"))
            db.session.commit()
        ex.ouvrir_fenetre()
        assert "Peindre" in ex.page.text_content(".cex-depuis[role=alert]")

    def test_sans_droit_de_trancher_aucun_bouton(self, ex, decor):
        ex.forge[_api_c(decor)] = lambda j: {**j, "can_review": False}
        ex.ouvrir_fenetre()
        assert ex.page.locator("[data-trancher], #cex-comment").count() == 0

    def test_un_nom_d_auteur_a_dollar_reste_intact(self, ex, decor):
        """`replace` interprète `$&` dans une chaîne de remplacement."""
        ex.forge[_api_c(decor)] = lambda j: {**j, "author": "A$&B"}
        ex.ouvrir_fenetre()
        assert "A$&B" in ex.page.text_content(".cex-d-meta")


class TestDetailActivite:

    def _ouvrir(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["a1"])

    def test_les_gestes_dans_l_ordre_du_rejeu(self, ex, decor):
        self._ouvrir(ex, decor)
        assert ex.page.locator(".cex-g-objet").all_text_contents() == [
            "Peser", "Étiqueter"]
        assert ex.page.text_content(".cex-acp-n") == "2"

    def test_chaque_geste_dit_son_activite(self, ex, decor):
        self._ouvrir(ex, decor)
        assert ex.page.locator(".cex-g-ou").all_text_contents() == [decor["n_act"]] * 2

    def test_le_message_et_la_carto(self, ex, decor):
        self._ouvrir(ex, decor)
        assert ex.page.text_content(".cex-msg") == "Deux tâches"
        assert ex.page.text_content(".cex-acp-carto") == decor["n_a"]

    def test_pas_de_comparaison_en_image(self, ex, decor):
        self._ouvrir(ex, decor)
        assert ex.page.locator("#cex-cmp, #cex iframe").count() == 0

    def test_un_geste_sans_objet_ni_activite(self, ex, decor):
        ex.forge[_api_a(decor)] = lambda j: {
            **j, "gestes": [{"op": None, "objet": None, "activite": None}]}
        self._ouvrir(ex, decor)
        assert ex.page.text_content(".cex-g-objet") == "—"
        assert ex.page.text_content(".cex-g-ou") == ex.page.evaluate(
            "() => CEX_I18N.hors_activite")

    def test_chaque_geste_a_son_libelle_au_catalogue(self, ex):
        """Un verbe ou une famille sans clé s'afficherait `v_xxx`."""
        cat = ex.page.evaluate("() => window.CEX_I18N")
        assert all(v and not v.startswith(("examen.", "acp.", "change."))
                   for v in cat.values())


class TestChangerDeProposition:

    def test_la_derniere_cliquee_gagne(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.retenir.add(_api_c(decor, 2))
        ex.cliquer(decor["c2"])
        ex.attendre_retenues()
        ex.choisir(decor["a1"])
        ex.relacher()
        ex.page.wait_for_timeout(250)
        ex.lu(decor["a1"])

    def test_un_echec_tardif_n_ecrase_pas_la_suivante(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.retenir.add(_api_c(decor, 2))
        ex.cliquer(decor["c2"])
        ex.attendre_retenues()
        ex.choisir(decor["a1"])
        ex.coupes.add(_api_c(decor, 2))
        ex.relacher()
        ex.page.wait_for_timeout(250)
        assert ex.page.locator("#cex-detail .cex-err").count() == 0

    def test_au_clavier_le_focus_reste_sur_la_proposition(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.page.locator(f".cex-item[data-id='{decor['a1']}']").focus()
        ex.page.keyboard.press("Enter")
        ex.lu(decor["a1"])
        assert ex.page.evaluate("() => document.activeElement.dataset.id") == decor["a1"]

    def test_recliquer_la_meme_ne_recharge_rien(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.page.fill("#cex-comment", "en cours")
        ex.page.evaluate("() => { document.getElementById('cex-cmp').dataset.t = '1'; }")
        ex.cliquer(decor["c1"])
        ex.page.wait_for_timeout(200)
        assert ex.page.get_attribute("#cex-cmp", "data-t") == "1"
        assert ex.page.input_value("#cex-comment") == "en cours"

    def test_le_message_survit_a_un_aller_retour(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.page.fill("#cex-comment", "pour la une")
        ex.choisir(decor["a1"])
        assert ex.page.input_value("#cex-comment") == "", "chacune a le sien"
        ex.choisir(decor["c1"])
        assert ex.page.input_value("#cex-comment") == "pour la une"

    def test_le_message_survit_a_la_fermeture(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        ex.page.fill("#cex-comment", "à finir")
        ex.page.keyboard.press("Escape")
        ex.ouvrir_fenetre(attendre=False)
        ex.attendre("""() => { const c = document.getElementById('cex-comment');
                               return c && c.value === 'à finir'; }""")


class TestOuvrirLaCarto:

    def test_absent_sur_la_carto_deja_active(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.lu(decor["c1"])
        assert ex.page.locator("[data-ouvrir]").count() == 0
        ex.choisir(decor["a1"])
        assert ex.page.locator("[data-ouvrir]").count() == 0

    def test_il_active_la_carto_et_recharge(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["c2"])
        avant = ex.charge()
        ex.page.click("[data-ouvrir]")
        ex.rechargee(avant)
        assert ex.page.evaluate("() => window.ACTIVE_ENTITY.id") == decor["eb"]

    @pytest.mark.parametrize("panne", ["refus", "coupure"])
    def test_un_echec_est_dit_et_le_bouton_revient(self, ex, decor, panne):
        chemin = f"/activities/api/entities/{decor['eb']}/activate"
        if panne == "refus":
            ex.pannes[("POST", chemin)] = (403, {})
        else:
            ex.coupes.add(chemin)
        ex.ouvrir_fenetre()
        ex.choisir(decor["c2"])
        ex.page.click("[data-ouvrir]")
        ex.toast("Cette carto n'a pas pu être ouverte.")
        assert "cex-toast--err" in ex.ton()
        assert ex.page.is_enabled("[data-ouvrir]")


# ═══════════════════════════════════════════════════════════════════════════
#  3 · TRANCHER
# ═══════════════════════════════════════════════════════════════════════════

class TestAppliquer:

    def test_la_carto_prend_la_version_proposee(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.page.fill("#cex-comment", "  Parfait  ")
        ex.trancher("approve")
        ex.toast("en sera averti")
        assert _formes(app, decor["ea"]) == ["Recevoir", "Contrôler", "Expédier"]
        assert _carto(app, decor["p1"], "status", "review_comment",
                      "reviewer_id") == ("approved", "Parfait", decor["coord"])

    def test_la_suivante_s_affiche_et_le_bandeau_suit(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.trancher("approve")
        ex.lu(decor["a1"])
        assert ex.cles() == [decor["a1"], decor["c2"]]
        assert ex.bandeau()[0].startswith("2 ")

    def test_la_carto_AFFICHEE_se_recharge_a_la_fermeture(self, ex, decor):
        ex.ouvrir_fenetre()
        avant = ex.charge()
        ex.trancher("approve")
        ex.toast("elle se rechargera à la fermeture")
        assert ex.charge() == avant
        ex.lu(decor["a1"])
        ex.page.keyboard.press("Escape")
        ex.rechargee(avant)

    def test_une_AUTRE_carto_ne_recharge_rien(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["c2"])
        avant = ex.charge()
        ex.trancher("approve")
        texte = ex.toast("en sera averti")
        assert "rechargera" not in texte
        ex.page.keyboard.press("Escape")
        ex.page.wait_for_timeout(250)
        assert ex.charge() == avant
        assert _carto(app, decor["p2"], "status") == ("approved",)

    def test_fermer_pendant_l_enregistrement_recharge_quand_meme(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.retenir.add(_api_c(decor) + "/approve")
        avant = ex.charge()
        ex.trancher("approve")
        ex.attendre_retenues()
        ex.page.keyboard.press("Escape")
        assert ex.charge() == avant
        ex.relacher()
        ex.rechargee(avant)

    def test_une_activite_ecrit_ses_taches_sans_recharger(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["a1"])
        avant = ex.charge()
        ex.trancher("approve")
        assert "rechargera" not in ex.toast("en sera averti")
        assert _taches(app, decor["act"]) == ["Peser", "Étiqueter"]
        ex.page.keyboard.press("Escape")
        ex.page.wait_for_timeout(250)
        assert ex.charge() == avant

    def test_synchro_ratee_l_avertissement_remplace_le_succes(self, ex, decor):
        ex.pannes[("POST", _api_c(decor) + "/approve")] = (
            200, {"status": "ok", "sync_warning": "boum"})
        ex.ouvrir_fenetre()
        ex.trancher("approve")
        ex.toast("n'ont pas pu être mises à jour")
        assert "cex-toast--warn" in ex.ton()


class TestRefuser:

    def test_la_carto_ne_bouge_pas(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.page.fill("#cex-comment", "À revoir")
        avant = ex.charge()
        ex.trancher("reject")
        ex.toast(decor["auteur"])
        assert _formes(app, decor["ea"]) == ["Recevoir", "Trier"]
        assert _carto(app, decor["p1"], "status", "review_comment") == (
            "rejected", "À revoir")
        ex.page.keyboard.press("Escape")
        ex.page.wait_for_timeout(250)
        assert ex.charge() == avant

    def test_une_activite_refusee_n_ecrit_rien(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["a1"])
        ex.trancher("reject")
        ex.toast(decor["auteur"])
        assert _taches(app, decor["act"]) == []
        assert _acti(app, decor["pa"], "status", "review_comment") == ("rejected", None)

    def test_tout_trancher_mene_a_la_fin(self, ex, decor):
        ex.ouvrir_fenetre()
        for cle in (decor["c1"], decor["a1"], decor["c2"]):
            ex.lu(cle)
            ex.trancher("reject")
        ex.page.wait_for_selector(".cex-fini")
        assert not ex.bandeau_visible()
        ex.page.click(".cex-fini [data-cex='fermer']")
        assert not ex.ouverte()

    def test_trancher_la_derniere_remonte_sur_la_precedente(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.choisir(decor["c2"])
        ex.trancher("reject")
        ex.lu(decor["a1"])

    def test_file_partielle_tout_trancher_n_annonce_pas_la_fin(self, ex, decor):
        ex.pannes[("GET", FILE_A)] = (500, {})
        ex.ouvrir_fenetre()
        for cle in (decor["c1"], decor["c2"]):
            ex.lu(cle)
            ex.trancher("reject")
        ex.page.wait_for_selector("#cex-detail .cex-err")
        assert ex.page.locator(".cex-fini").count() == 0
        assert ex.bandeau_visible()


class TestDecisionImpossible:

    @pytest.mark.parametrize("statut,phrase", [
        (403, "Vous ne validez pas les propositions sur cette carto."),
        (500, "La décision n'a pas pu être enregistrée."),
        (None, "La décision n'a pas pu être enregistrée.")])
    def test_le_refus_est_dit_et_le_message_reste(self, app, ex, decor, statut, phrase):
        chemin = _api_c(decor) + "/reject"
        if statut:
            ex.pannes[("POST", chemin)] = (statut, {})
        else:
            ex.coupes.add(chemin)
        ex.ouvrir_fenetre()
        ex.page.fill("#cex-comment", "Un long message")
        ex.trancher("reject")
        ex.toast(phrase)
        ex.attendre("() => document.querySelector('[data-trancher]:enabled')")
        assert ex.page.input_value("#cex-comment") == "Un long message"
        assert ex.choisie() == decor["c1"] and len(ex.cles()) == 3
        assert _carto(app, decor["p1"], "status") == ("pending",)

    def test_deja_tranchee_par_un_autre_elle_quitte_la_liste(self, app, ex, decor):
        from Code.models.models import CartoChangeRequest
        ex.ouvrir_fenetre()
        with app.app_context():
            db.session.get(CartoChangeRequest, decor["p1"]).status = "rejected"
            db.session.commit()
        ex.trancher("approve")
        ex.toast("Cette proposition a déjà été traitée.")
        ex.lu(decor["a1"])
        assert decor["c1"] not in ex.cles()
        assert _formes(app, decor["ea"]) == ["Recevoir", "Trier"]

    def test_un_geste_impossible_est_nomme_et_rien_n_est_ecrit(self, app, ex, decor):
        ex.pannes[("POST", _api_a(decor) + "/approve")] = (
            409, {"code": "rejeu", "rang": 1, "objet": "Étiqueter"})
        ex.ouvrir_fenetre()
        ex.choisir(decor["a1"])
        ex.page.fill("#cex-comment", "gardé")
        ex.trancher("approve")
        ex.toast("Modification 2 impossible à appliquer («\u00a0Étiqueter\u00a0»)")
        ex.attendre("() => document.querySelector('[data-trancher]:enabled')")
        assert ex.choisie() == decor["a1"]
        assert ex.page.input_value("#cex-comment") == "gardé"
        assert _taches(app, decor["act"]) == []

    def test_le_vrai_rejeu_impossible(self, app, ex, decor):
        """L'activité visée a disparu : le serveur refuse TOUT."""
        from Code.models.models import Activities
        ex.ouvrir_fenetre()
        ex.choisir(decor["a1"])
        with app.app_context():
            Activities.query.filter_by(id=decor["act"]).delete()
            db.session.commit()
        ex.trancher("approve")
        ex.toast("Modification 1 impossible à appliquer")
        assert _acti(app, decor["pa"], "status") == ("pending",)
        assert decor["a1"] in ex.cles()


class TestDecisionEnCours:

    def test_les_deux_boutons_se_figent(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.retenir.add(_api_c(decor) + "/approve")
        ex.trancher("approve")
        ex.attendre_retenues()
        assert ex.page.locator("[data-trancher]:disabled").count() == 2
        assert ex.page.locator("[data-trancher='approve'] .fa-spinner").count() == 1
        ex.relacher()
        ex.lu(decor["a1"])

    def test_une_seconde_decision_attend_la_premiere(self, app, ex, decor):
        ex.ouvrir_fenetre()
        ex.retenir.add(_api_c(decor) + "/reject")
        ex.trancher("reject")
        ex.attendre_retenues()
        ex.choisir(decor["c2"])
        ex.trancher("approve")
        ex.page.wait_for_timeout(150)
        assert not [r for r in ex.requetes if r[1] == _api_c(decor, 2) + "/approve"]
        ex.relacher()
        ex.toast(decor["auteur"])
        assert _carto(app, decor["p2"], "status") == ("pending",)

    def test_un_succes_tardif_n_arrache_pas_celle_qu_on_lit(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.retenir.add(_api_c(decor) + "/reject")
        ex.trancher("reject")
        ex.attendre_retenues()
        ex.choisir(decor["c2"])
        ex.page.fill("#cex-comment", "je réponds")
        ex.relacher()
        ex.toast(decor["auteur"])
        ex.attendre("() => document.querySelectorAll('.cex-item').length === 2")
        ex.page.wait_for_timeout(150)
        assert ex.choisie() == decor["c2"]
        assert ex.page.input_value("#cex-comment") == "je réponds"

    def test_un_echec_tardif_non_plus(self, ex, decor):
        ex.ouvrir_fenetre()
        chemin = _api_c(decor) + "/reject"
        ex.retenir.add(chemin)
        ex.trancher("reject")
        ex.attendre_retenues()
        ex.choisir(decor["c2"])
        ex.coupes.add(chemin)
        ex.relacher()
        ex.toast("n'a pas pu être enregistrée")
        ex.page.wait_for_timeout(150)
        assert ex.choisie() == decor["c2"]
        assert len(ex.cles()) == 3


# ═══════════════════════════════════════════════════════════════════════════
#  4 · LA COMPARAISON AVANT / APRÈS
# ═══════════════════════════════════════════════════════════════════════════

VUE = "q => document.querySelector(`.cmp-vue[data-quel=\"${q}\"] iframe`).contentWindow"
CADRAGE = f"q => ({VUE})(q).cartoViewport.get()"
MODE = "() => { const c = document.querySelector('.cmp'); return [c.dataset.mode, c.dataset.vue]; }"


class TestComparaison:

    @pytest.fixture
    def cmp(self, ex, decor):
        ex.ouvrir_fenetre()
        ex.comparaison_prete()
        return ex

    def _agrandir(self, ex, quel="apres"):
        ex.page.locator(f".cmp-voile[data-quel='{quel}']").click()
        ex.attendre("() => document.querySelector('.cmp').dataset.mode === 'loupe'")

    def test_chaque_cote_dessine_SA_carto(self, cmp):
        noms = lambda q: cmp.page.evaluate(  # noqa: E731
            f"q => ({VUE})(q).getCartoState().shapes.map(s => s.label)", q)
        assert noms("avant") == ["Recevoir", "Trier"]
        assert noms("apres") == ["Recevoir", "Contrôler", "Expédier"]

    def test_les_formes_touchees_sont_entourees(self, cmp):
        style = lambda q: cmp.page.evaluate(  # noqa: E731
            f"q => [...({VUE})(q).document.querySelectorAll('head style')]"
            ".map(s => s.textContent).filter(t => t.includes('non-scaling-stroke')).join('')", q)
        assert 'data-id="s2"' in style("apres") and "#22c55e" in style("apres")
        assert 'data-id="s1"' in style("avant") and "#f59e0b" in style("avant")
        assert 'data-id="s0"' not in style("apres")

    def test_les_deux_vues_partagent_le_meme_cadre(self, cmp):
        cmp.page.wait_for_timeout(100)
        a, b = cmp.page.evaluate(CADRAGE, "avant"), cmp.page.evaluate(CADRAGE, "apres")
        assert a["scale"] == pytest.approx(b["scale"], rel=0.02)
        assert a["x"] == pytest.approx(b["x"], abs=2)

    def test_agrandir_montre_la_vue_cliquee(self, cmp):
        self._agrandir(cmp, "avant")
        assert cmp.page.evaluate(MODE) == ["loupe", "avant"]
        assert cmp.page.get_attribute(".cmp-onglet.is-on", "data-quel") == "avant"
        assert cmp.page.get_attribute(".cmp-onglet.is-on", "aria-selected") == "true"

    def test_basculer_garde_le_cadrage(self, cmp):
        self._agrandir(cmp)
        cmp.page.wait_for_timeout(100)
        cmp.page.evaluate(f"() => ({VUE})('apres').cartoViewport.set({{x: 11, y: 22, scale: 0.7}})")
        cmp.page.click(".cmp-onglet[data-quel='avant']")
        assert cmp.page.evaluate(CADRAGE, "avant") == {"x": 11, "y": 22, "scale": 0.7}

    def test_tab_bascule_et_revient(self, cmp):
        self._agrandir(cmp)
        cmp.page.keyboard.press("Tab")
        assert cmp.page.evaluate(MODE)[1] == "avant"
        cmp.page.keyboard.press("Tab")
        assert cmp.page.evaluate(MODE)[1] == "apres"

    def test_echap_ferme_la_loupe_PUIS_la_fenetre(self, cmp):
        self._agrandir(cmp)
        cmp.page.keyboard.press("Escape")
        assert cmp.page.evaluate(MODE)[0] == "vignettes"
        assert cmp.ouverte()
        cmp.page.keyboard.press("Escape")
        assert not cmp.ouverte()

    def test_echap_depuis_la_carte_elle_meme(self, cmp):
        """Une fois la carte cliquée, c'est l'iframe qui reçoit les touches."""
        self._agrandir(cmp)
        cmp.page.evaluate(
            f"() => {{ const w = ({VUE})('apres'); w.document.body.dispatchEvent("
            "new w.KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); }")
        assert cmp.page.evaluate(MODE)[0] == "vignettes"
        assert cmp.ouverte()

    def test_la_croix_de_la_loupe(self, cmp):
        self._agrandir(cmp)
        cmp.page.click(".cmp-x")
        assert cmp.page.evaluate(MODE)[0] == "vignettes"
        assert cmp.ouverte()

    def test_changer_de_proposition_n_empile_pas_les_vues(self, cmp, decor):
        cmp.choisir(decor["c2"])
        cmp.comparaison_prete()
        assert cmp.page.locator(".cmp").count() == 1
        assert f"/changes/{decor['p2']}/" in cmp.page.get_attribute(
            ".cmp-vue[data-quel='apres'] iframe", "src")


class TestComparaisonSansAvant:
    """Une proposition d'avant la conservation du dessin de départ."""

    @pytest.fixture
    def une(self, app, ex, decor):
        from Code.models.models import CartoChangeRequest
        with app.app_context():
            db.session.get(CartoChangeRequest, decor["p1"]).base_diagram = None
            db.session.commit()
        ex.ouvrir_fenetre()
        ex.page.wait_for_selector(".cmp.is-une", timeout=12000)
        ex.comparaison_prete(1)
        return ex

    def test_seule_la_vue_presente_reste(self, une):
        assert une.page.locator(".cmp-vue").count() == 1
        assert une.page.evaluate(MODE) == ["vignettes", "apres"]

    def test_l_onglet_de_la_vue_absente_disparait(self, une):
        une.page.click(".cmp-voile")
        assert une.page.locator(".cmp-onglet").evaluate_all(
            "es => es.map(e => e.dataset.quel)") == ["apres"]

    def test_tab_ne_mene_pas_dans_le_vide(self, une):
        une.page.click(".cmp-voile")
        une.page.keyboard.press("Tab")
        assert une.page.evaluate(MODE) == ["loupe", "apres"]
        assert une.erreurs == []


# ═══════════════════════════════════════════════════════════════════════════
#  5 · EN ANGLAIS, ET POUR QUI NE VALIDE PAS
# ═══════════════════════════════════════════════════════════════════════════

class TestAutresLecteurs:

    def test_en_anglais(self, app, navigateur, decor):  # noqa: F811
        c = _client_flask(app, decor["coord"], decor["ea"])
        with c.session_transaction() as s:
            s["lang"] = "en"
        f = Examen(navigateur, c, decor)
        try:
            f.charger()
            f.ouvrir_fenetre()
            assert f.page.text_content("#cex-sous") == "3 pending"
            assert "Apply to the map" in f.page.text_content("[data-trancher='approve']")
        finally:
            f.fermer()

    def test_l_auteur_n_a_ni_bandeau_ni_fenetre(self, app, navigateur, decor):  # noqa: F811
        f = Examen(navigateur, _client_flask(app, decor["champ"], decor["ea"]), decor)
        try:
            f.charger()
            assert f.page.locator("#cex-bandeau, #cex").count() == 0
        finally:
            f.fermer()
