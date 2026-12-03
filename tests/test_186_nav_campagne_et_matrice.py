# -*- coding: utf-8 -*-
"""La NAV d'une analyse de temps, le nom par DÉFAUT d'une analyse de rôle, et
ce que la matrice des compétences (page RH ③) TAISAIT.

Trois réglages demandés le 2026-12-02, trois défauts mesurés avant d'y toucher :

· la barre du mois devient une NAV à deux entrées — la portée d'abord (elle
  décide s'il y a une campagne), la campagne ensuite — et « Mois analysé »
  devient « Campagne » ;
· une analyse de rôle sans nom prenait un libellé GÉNÉRIQUE (« Analyse de
  rôle »), le même pour toutes : deux analyses de deux rôles ne se
  distinguaient pas dans la liste. Elle prend le nom du RÔLE ;
· la matrice des compétences laissait dehors, SANS UN MOT, tout rôle qui ne
  porte aucune activité — donc, depuis que la carte ne désigne plus les
  garants, presque tous. Ajouter un rôle à quelqu'un ne changeait rien à
  l'écran. Et son en-tête collé se posait 36 px TROP BAS dans la vue par
  défaut, recouvrant en permanence la première ligne de la liste.
"""
import io
import os
import re

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

HTML_TEMPS = "Code/routes/templates/time_dashboard.html"
HTML_RH = "Code/routes/templates/gestion_rh.html"
JS_TEMPS = "static/js/time.js"
JS_RH = "static/js/rh_competences.js"
CSS_TEMPS = "static/time.css"
CSS_RH = "static/gestion_rh.css"


def _lire(chemin):
    return io.open(os.path.join(RACINE, chemin), encoding="utf-8").read()


def _sans_commentaires_js(js):
    """⚠️ Un contrôle qui cherche une chaîne s'attrape sur le COMMENTAIRE qui
    l'explique — un commentaire qui justifie un marqueur le CITE forcément.
    Treizième occurrence de cette famille dans ce dépôt."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def _sans_commentaires_css(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _sans_commentaires_html(h):
    h = re.sub(r"<!--.*?-->", "", h, flags=re.S)
    return re.sub(r"\{#.*?#\}", "", h, flags=re.S)


def _regle(css, selecteur):
    """Le CORPS de la règle qui porte exactement ce sélecteur.

    ⚠️ On borne sur l'accolade, jamais sur une fenêtre de n caractères : un
    commentaire glissé entre les deux déplace tout, et le cliquet lit alors
    la règle d'à côté.
    """
    i = css.index(selecteur + " {")
    return css[i + len(selecteur) + 2:css.index("}", i)]


# ═══════════════════════════════════════════════════════════════════════════
#  LA NAV — la portée, puis la campagne
# ═══════════════════════════════════════════════════════════════════════════

class TestLaNavDeLAnalyse:

    def test_les_deux_entrees_sont_dans_CET_ordre(self):
        """La PORTÉE d'abord : c'est elle qui décide s'il y a une campagne.
        On lisait l'inverse, et le mois se réglait avant qu'on sache s'il
        s'appliquait."""
        h = _sans_commentaires_html(_lire(HTML_TEMPS))
        nav = h.split('<div class="tm-mois">', 1)[1].split("<!-- ──", 1)[0]
        portee = nav.index('class="tm-nav-i tm-gen-f"')
        campagne = nav.index('id="tm-mois-f"')
        assert portee < campagne, (
            "la portée doit venir AVANT la campagne dans la nav")

    def test_l_interrupteur_a_QUITTE_le_formulaire_du_role(self):
        """Il vit dans la nav, avec la campagne qu'il décide — et non plus
        perdu dans la rangée des champs du rôle."""
        h = _sans_commentaires_html(_lire(HTML_TEMPS))
        role = h.split('id="subtab-role"', 1)[1].split('id="subtab-faiblesse"', 1)[0]
        assert 'id="role-generique"' not in role, (
            "l'interrupteur ne doit plus vivre dans le formulaire du rôle")
        nav = h.split('<div class="tm-mois">', 1)[1]
        assert 'id="role-generique"' in nav.split("</div>\n\n", 1)[0], (
            "il doit vivre dans la nav")

    def test_la_portee_n_existe_que_pour_une_analyse_de_ROLE(self):
        """⚠️ `#tm-travail` porte déjà le type (`ouvrirAnalyse` pose
        `data-analyse`) : on le LIT plutôt que de tenir un second état en JS,
        qui finirait par se désynchroniser."""
        css = _sans_commentaires_css(_lire(CSS_TEMPS))
        assert re.search(
            r'#tm-travail:not\(\[data-analyse="role"\]\)\s+\.tm-gen-f\s*\{[^}]*'
            r'display:\s*none', css), (
            "la portée doit être masquée hors d'une analyse de rôle")

    def test_c_est_l_ENTREE_de_la_campagne_qui_se_masque(self):
        """⚠️ Et jamais la nav entière : l'interrupteur y vit maintenant, et
        masquer la nav le ferait disparaître avec elle — coché une fois, on
        ne pourrait plus le décocher."""
        js = _sans_commentaires_js(_lire(JS_TEMPS))
        corps = js.split("function majGenerique()", 1)[1].split("\n  }", 1)[0]
        assert "tm-mois-f" in corps, corps
        assert "querySelector('.tm-mois')" not in corps, (
            "masquer la nav entière emporterait l'interrupteur")

    def test_l_entree_masquee_declare_son_hidden(self):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR, et `.tm-nav-i` pose un
        `display: flex` : une classe d'auteur l'emporte. Onzième fois que ce
        piège se présente dans ce dépôt."""
        css = _sans_commentaires_css(_lire(CSS_TEMPS))
        assert re.search(r"\.tm-nav-i\[hidden\]\s*\{[^}]*display:\s*none", css)

    def test_le_mois_s_appelle_desormais_CAMPAGNE(self):
        from Code.translations import TRANSLATIONS
        assert TRANSLATIONS["fr"]["time.periode_label"] == "Campagne"
        assert TRANSLATIONS["en"]["time.periode_label"] == "Campaign"

    def test_l_aide_dit_ENCORE_que_c_est_un_mois(self):
        """Le mot « Campagne » ne dit plus « mois » : l'aide doit le dire,
        sinon on ne sait plus ce que le mini calendrier choisit."""
        from Code.translations import TRANSLATIONS
        assert "mois" in TRANSLATIONS["fr"]["time.periode_aide"].lower()
        assert "month" in TRANSLATIONS["en"]["time.periode_aide"].lower()


# ═══════════════════════════════════════════════════════════════════════════
#  LE NOM PAR DÉFAUT D'UNE ANALYSE DE RÔLE
# ═══════════════════════════════════════════════════════════════════════════

class TestLeNomParDefautEstCeluiDuRole:

    def _carto(self, ids):
        from Code.extensions import db
        from Code.models.models import Activities, Entity, Role
        e = Entity(name="T186-%d" % os.getpid(), owner_id=ids["user_id"])
        db.session.add(e)
        db.session.commit()
        a = Activities(name="T186-a", entity_id=e.id, duration_minutes=60)
        r = Role(name="T186 Soudure", entity_id=e.id)
        db.session.add_all([a, r])
        db.session.commit()
        return e, a, r

    def _menage(self, e, a, r, rid=None):
        from Code.extensions import db
        from Code.models.models import (Activities, Entity, Role,
                                        TimeRoleAnalysis, TimeRoleLine)
        if rid:
            for ln in TimeRoleLine.query.filter_by(role_analysis_id=rid).all():
                db.session.delete(ln)
            obj = db.session.get(TimeRoleAnalysis, rid)
            if obj:
                db.session.delete(obj)
            db.session.commit()
        for obj in (db.session.get(Activities, a.id), db.session.get(Role, r.id),
                    db.session.get(Entity, e.id)):
            if obj:
                db.session.delete(obj)
        db.session.commit()

    def test_un_nom_VIDE_prend_le_nom_du_role(self, auth_client, ids):
        """Personne ne retape « Qualité » au-dessus d'une liste où l'on vient
        de choisir Qualité. Le libellé générique nommait toutes les analyses
        pareil : deux analyses de deux rôles ne se distinguaient pas."""
        from Code.extensions import db
        from Code.models.models import TimeRoleAnalysis
        e, a, r = self._carto(ids)
        rid = None
        try:
            j = auth_client.post("/temps/api/role_analysis", json={
                "role_id": r.id, "name": "",
                "lines": [{"activity_id": a.id, "duration": 30,
                           "recurrence": "journalier", "frequency": 1}],
            }).get_json()
            rid = j["id"]
            assert db.session.get(TimeRoleAnalysis, rid).name == "T186 Soudure"
        finally:
            self._menage(e, a, r, rid)

    def test_un_nom_DONNE_est_garde(self, auth_client, ids):
        from Code.extensions import db
        from Code.models.models import TimeRoleAnalysis
        e, a, r = self._carto(ids)
        rid = None
        try:
            j = auth_client.post("/temps/api/role_analysis", json={
                "role_id": r.id, "name": "  Ma mesure de novembre  ",
                "lines": [{"activity_id": a.id, "duration": 30,
                           "recurrence": "journalier", "frequency": 1}],
            }).get_json()
            rid = j["id"]
            assert db.session.get(TimeRoleAnalysis, rid).name == "Ma mesure de novembre"
        finally:
            self._menage(e, a, r, rid)

    def test_a_la_modification_un_nom_VIDE_retombe_sur_le_role(self, auth_client, ids):
        """⚠️ Et la clé ABSENTE ne touche à RIEN : le renommage seul reste
        possible, et un client plus ancien ne doit rien écraser. Même règle
        que `evidence` dans `/mastery/evaluate`."""
        from Code.extensions import db
        from Code.models.models import TimeRoleAnalysis
        e, a, r = self._carto(ids)
        rid = None
        try:
            rid = auth_client.post("/temps/api/role_analysis", json={
                "role_id": r.id, "name": "Un nom posé",
                "lines": [{"activity_id": a.id, "duration": 30,
                           "recurrence": "journalier", "frequency": 1}],
            }).get_json()["id"]

            auth_client.patch("/temps/api/role_analysis/%d" % rid,
                              json={"periode": "2026-10"})
            db.session.expire_all()
            assert db.session.get(TimeRoleAnalysis, rid).name == "Un nom posé", (
                "la clé absente ne doit rien toucher")

            auth_client.patch("/temps/api/role_analysis/%d" % rid,
                              json={"name": "   "})
            db.session.expire_all()
            assert db.session.get(TimeRoleAnalysis, rid).name == "T186 Soudure", (
                "un nom vidé retombe sur le nom du rôle")
        finally:
            self._menage(e, a, r, rid)

    def test_le_navigateur_n_envoie_PLUS_de_defaut(self):
        """⚠️ Le défaut se calcule au SERVEUR, qui connaît le rôle, et la même
        règle sert alors à la création comme à la modification. Un défaut posé
        côté client gagnerait sur le sien, et il faudrait tenir les deux."""
        js = _sans_commentaires_js(_lire(JS_TEMPS))
        i = js.index("role_id: parseInt($('#role-select').value,10)")
        bout = js[i:i + 420]
        assert "role_analysis_defaut" not in bout, bout
        assert "name: ($('#role-name').value || '').trim()" in bout, bout

    def test_la_cle_du_libelle_generique_est_PARTIE(self):
        """Une clé qu'on retire en même temps que son dernier lecteur ne
        laisse rien derrière elle."""
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert "time.role_analysis_defaut" not in TRANSLATIONS[lang]
        assert "role_analysis_defaut" not in _lire(HTML_TEMPS)
        assert "role_analysis_defaut" not in _lire(JS_TEMPS)

    def test_l_invite_du_champ_dit_ce_qu_il_advient(self):
        """Le champ reste OPTIONNEL et vide : son invite dit ce qui se passe
        si l'on ne tape rien."""
        from Code.translations import TRANSLATIONS
        assert "rôle" in TRANSLATIONS["fr"]["time.role_analysis_ph"]
        assert "role" in TRANSLATIONS["en"]["time.role_analysis_ph"].lower()


# ═══════════════════════════════════════════════════════════════════════════
#  PAGE RH ③ — l'en-tête collé, la hauteur, et ce que la matrice TAISAIT
# ═══════════════════════════════════════════════════════════════════════════

class TestLEnTeteColleEtLaHauteur:

    def test_un_en_tete_SEUL_colle_en_HAUT(self):
        """⚠️⚠️ La rangée des rôles est SEULE dès qu'aucune carto n'est
        filtrée — la vue par défaut de ce bloc — et elle portait quand même le
        `top: 36px` écrit pour le cas à DEUX rangées. Mesuré : elle se collait
        28,8 px réels SOUS le haut de sa zone et recouvrait en permanence la
        première ligne de la liste, dès le repos."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        assert "top: 0" in _regle(css, ".rhc-t thead th"), (
            "une rangée d'en-tête seule doit coller en haut de sa zone")
        # ⚠️ ANCRÉ en début de ligne : `.rhc-t2 th {` est une SOUS-CHAÎNE de
        # `.rhc-t1 + .rhc-t2 th {`, et le cliquet accusait la règle qu'il
        # demande. Un cliquet vise un fragment qui n'est la sous-chaîne de
        # rien d'autre.
        assert not re.search(r"(?m)^\.rhc-t2 th \s*\{", css), (
            "la seconde rangée ne se décale QUE lorsqu'elle suit la première")

    def test_la_seconde_rangee_ne_se_decale_QUE_si_elle_suit_la_premiere(self):
        css = _sans_commentaires_css(_lire(CSS_RH))
        assert "top: var(--rhc-t1" in _regle(css, ".rhc-t1 + .rhc-t2 th")

    def test_la_hauteur_des_deux_rangees_vient_d_UN_seul_jeton(self):
        """Une valeur, deux emplois : elle dimensionne la première rangée et
        pose la seconde en dessous. Deux constantes finiraient par diverger,
        et les deux rangées se recouvriraient."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        assert "--rhc-t1:" in _regle(css, ".rhc-scroll")
        assert "var(--rhc-t1" in _regle(css, ".rhc-t1 th")
        assert "var(--rhc-t1" in _regle(css, ".rhc-t1 + .rhc-t2 th")

    def test_PAS_de_vh_qui_ignore_le_zoom(self):
        """⚠️⚠️ `body.pg` porte `zoom: .8` (ui-theme), et les unités de
        FENÊTRE passent elles aussi par ce zoom : `min(68vh, 720px)` se
        résolvait — mesuré — à 542 px réels sur un écran de 1 000, soit 54 %
        et non 68 %. La molette se retrouvait prise dans une fenêtre d'un
        tiers trop courte. Même piège que la fenêtre de bienvenue."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        bloc = _regle(css, ".rhc-scroll")
        m = re.search(r"max-height:\s*min\((\d+)vh,\s*(\d+)px\)", bloc)
        assert m, bloc
        vh, px = int(m.group(1)), int(m.group(2))
        assert round(vh * 0.8) == 68, (
            "%dvh se résout à %d %% de l'écran, pas 68 %%" % (vh, round(vh * .8)))
        assert round(px * 0.8) == 720, (
            "%dpx se résout à %d px réels, pas 720" % (px, round(px * .8)))


class TestLaMatriceDitCeQuElleLaisseDehors:
    """⚠️⚠️ Un rôle qui ne porte aucune activité n'a pas de colonne — une
    colonne de cases vides n'apprend rien — mais l'écran le TAISAIT : ajouter
    un rôle à quelqu'un ne changeait alors RIEN, sans un mot. Depuis que la
    carte ne désigne plus les garants (2026-11-30), c'est le cas de la plupart
    des rôles d'une carto neuve."""

    class _Decor:
        def __init__(self, ids):
            self.ids = ids

        def __enter__(self):
            from Code.extensions import db
            from Code.models.models import (Activities, Entity, Role, User,
                                            UserRole, activity_roles)
            from Code.security import hash_password
            self.ent = Entity(name="T186m-%d" % id(self), owner_id=self.ids["user_id"])
            db.session.add(self.ent)
            db.session.commit()
            self.act = Activities(name="T186m-a", entity_id=self.ent.id)
            self.porteur = Role(name="T186m Porteur", entity_id=self.ent.id)
            self.muet = Role(name="T186m Muet", entity_id=self.ent.id)
            self.muet2 = Role(name="T186m Muet2", entity_id=self.ent.id)
            db.session.add_all([self.act, self.porteur, self.muet, self.muet2])
            db.session.commit()
            db.session.execute(activity_roles.insert().values(
                activity_id=self.act.id, role_id=self.porteur.id, status="Acteur"))
            self.gens = []
            for prenom, roles in (("T186A", (self.porteur, self.muet)),
                                  ("T186B", (self.muet2,))):
                u = User(email="%s-%d@t.local" % (prenom.lower(), id(self)),
                         first_name=prenom, last_name="X",
                         password=hash_password("x"), status="user")
                db.session.add(u)
                db.session.commit()
                for r in roles:
                    db.session.add(UserRole(user_id=u.id, role_id=r.id))
                self.gens.append(u)
            db.session.commit()
            return self

        def __exit__(self, *_):
            from Code.extensions import db
            from Code.models.models import (Activities, Entity, Role, User,
                                            UserRole, activity_roles)
            for u in self.gens:
                for ur in UserRole.query.filter_by(user_id=u.id).all():
                    db.session.delete(ur)
                obj = db.session.get(User, u.id)
                if obj:
                    db.session.delete(obj)
            db.session.commit()
            for r in (self.porteur, self.muet, self.muet2):
                db.session.execute(activity_roles.delete().where(
                    activity_roles.c.role_id == r.id))
            db.session.commit()
            for r in (self.porteur, self.muet, self.muet2):
                obj = db.session.get(Role, r.id)
                if obj:
                    db.session.delete(obj)
            obj = db.session.get(Activities, self.act.id)
            if obj:
                db.session.delete(obj)
            db.session.commit()
            obj = db.session.get(Entity, self.ent.id)
            if obj:
                db.session.delete(obj)
            db.session.commit()

    def _tableau(self, app, ids):
        """⚠️ `test_request_context`, et pas `app_context` : `tableau_global`
        lit la SESSION (`Entity.accessible`, `nom_affiche`) et lève hors
        requête. Même piège que `_domaines_en_ecart`."""
        from Code.competences_globales import tableau_global
        from Code.models.models import User
        with app.test_request_context():
            return tableau_global(db.session.get(User, ids["user_id"]))

    def test_les_roles_SANS_activite_sont_NOMMES(self, app, ids):
        with app.app_context(), self._Decor(ids) as d:
            t = self._tableau(app, ids)["tait"]
            noms = {r["name"] for r in t["roles"]}
            assert "T186m Muet" in noms and "T186m Muet2" in noms, noms
            assert "T186m Porteur" not in noms, (
                "un rôle qui porte une activité a sa colonne, il n'est pas tu")

    def test_chaque_role_tu_porte_SON_compte_de_titulaires(self, app, ids):
        with app.app_context(), self._Decor(ids) as d:
            t = self._tableau(app, ids)["tait"]
            par_nom = {r["name"]: r["n_titulaires"] for r in t["roles"]}
            assert par_nom["T186m Muet"] == 1, par_nom

    def test_les_personnes_SANS_LIGNE_sont_comptees(self, app, ids):
        """Quelqu'un qui ne tient que des rôles sans activité n'apparaît pas
        du tout dans la matrice : l'écran doit le dire aussi."""
        with app.app_context(), self._Decor(ids) as d:
            j = self._tableau(app, ids)
            gens = {"%s" % p["prenom"] for p in j["personnes"]}
            assert "T186A" in gens, "celui qui tient un rôle porteur a sa ligne"
            assert "T186B" not in gens, "celui qui n'en tient aucun n'en a pas"
            assert j["tait"]["n_personnes"] >= 1, j["tait"]

    def test_le_role_SYSTEME_n_est_JAMAIS_nomme(self, app, ids):
        """Le développeur de compétences ne portera jamais d'activité : le
        nommer inviterait à une action qui n'a pas lieu d'être."""
        from Code.extensions import db
        from Code.models.models import UserRole
        from Code.roles_permanents import est_permanent, role_dev_competences
        with app.app_context(), self._Decor(ids) as d:
            dev = role_dev_competences(d.ent.id)
            lien = UserRole(user_id=d.gens[0].id, role_id=dev.id)
            db.session.add(lien)
            db.session.commit()
            try:
                t = self._tableau(app, ids)["tait"]
                assert not any(est_permanent(r["name"]) for r in t["roles"]), (
                    [r["name"] for r in t["roles"]])
            finally:
                obj = db.session.get(UserRole, (lien.user_id, lien.role_id))
                if obj:
                    db.session.delete(obj)
                    db.session.commit()

    def test_la_liste_des_noms_est_PLAFONNEE(self):
        """Une carto du pilote porte une centaine de rôles sans activité : la
        note dirait alors plus que la matrice qu'elle explique."""
        from Code.competences_globales import NOMMES
        assert 5 <= NOMMES <= 30, NOMMES

    def test_le_cout_ne_grandit_PAS_avec_les_roles_muets(self, app, ids):
        """⚠️ Un nombre FIXE de requêtes : c'est la règle de ce module, et
        c'est le défaut qui mettait ce tableau à deux minutes et demie."""
        from sqlalchemy import event
        from Code.extensions import db
        from Code.models.models import Role, UserRole
        with app.app_context(), self._Decor(ids) as d:
            compte = []

            def _vu(*_a, **_k):
                compte.append(1)

            event.listen(db.engine, "before_cursor_execute", _vu)
            try:
                self._tableau(app, ids)
                avant = len(compte)
                extras = []
                for i in range(6):
                    r = Role(name="T186m X%d" % i, entity_id=d.ent.id)
                    db.session.add(r)
                    db.session.commit()
                    db.session.add(UserRole(user_id=d.gens[0].id, role_id=r.id))
                    db.session.commit()
                    extras.append(r)
                del compte[:]
                self._tableau(app, ids)
                apres = len(compte)
            finally:
                event.remove(db.engine, "before_cursor_execute", _vu)
                for r in extras:
                    for ur in UserRole.query.filter_by(role_id=r.id).all():
                        db.session.delete(ur)
                    obj = db.session.get(Role, r.id)
                    if obj:
                        db.session.delete(obj)
                db.session.commit()
            assert apres == avant, (
                "six rôles muets de plus ont coûté %d requête(s)" % (apres - avant))

    def test_les_quatre_libelles_existent_dans_les_DEUX_langues(self):
        from Code.translations import TRANSLATIONS
        for cle in ("rh.comp_tait_titre", "rh.comp_tait_quoi",
                    "rh.comp_tait_gens", "rh.comp_tait_autres"):
            for lang in ("fr", "en"):
                assert TRANSLATIONS[lang].get(cle), "%s / %s" % (cle, lang)
            assert TRANSLATIONS["fr"][cle] != TRANSLATIONS["en"][cle], cle

    def test_les_quatre_libelles_sont_INJECTES(self):
        """Un accesseur rend la CLÉ quand elle manque : une clé non injectée
        ne lève rien, elle s'affiche telle quelle."""
        h = _lire(HTML_RH)
        for cle in ("tait_titre", "tait_quoi", "tait_gens", "tait_autres"):
            assert cle + ":" in h, cle

    def test_la_note_dit_OU_agir(self):
        """Une explication qui laisse sans geste ne vaut guère mieux que le
        silence."""
        from Code.translations import TRANSLATIONS
        assert "garant" in TRANSLATIONS["fr"]["rh.comp_tait_quoi"]
        assert "charge" in TRANSLATIONS["en"]["rh.comp_tait_quoi"]

    def test_le_titre_de_la_note_ne_vise_PAS_une_balise_partagee(self):
        """⚠️ `.rhc-tait b { display: block }` atteignait AUSSI le compte de
        chaque pastille, qui passait donc à la ligne : mesuré, 38,5 px de haut
        pour un libellé de 12 px. Même spécificité que `.rhc-tait-r b`,
        déclarée plus haut — et comme celle-ci ne pose pas de `display`, c'est
        la première qui gagnait."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        assert not re.search(r"\.rhc-tait\s+b\s*\{", css), (
            "le titre doit viser sa classe, pas la balise `b` que les "
            "pastilles emploient aussi")
        assert ".rhc-tait-t {" in css
        js = _sans_commentaires_js(_lire(JS_RH))
        assert 'class="rhc-tait-t"' in js
