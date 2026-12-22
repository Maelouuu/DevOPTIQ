# -*- coding: utf-8 -*-
"""La CELLULE D'IDENTITÉ de la nav, et le POIDS d'un rôle là où on le coche.

Deux demandes du 2026-12-05 :

· « rajouter en haut à droite de la nav bar, accessible dans toutes les pages,
  une cellule qui affiche le nom de l'utilisateur et l'entité active ; en
  cliquant sur l'entité, une liste déroulante des entités du user ; en
  cliquant dessus cela active la carto sélectionnée — et comme cela recharge
  les données, il faut rester exactement au même endroit qu'avant » ;
· « dans la page RH, lorsque l'on ajoute un rôle à un user, afficher le poids
  des rôles — que l'on sache si le rôle ajouté a un poids important ou non,
  ou même s'il possède un poids ».

⚠️⚠️ Le premier cliquet de ce fichier a attrapé un vrai défaut, et c'est
exactement celui que CLAUDE.md décrit : « un NameError dans le `try` d'une
route devient un repli silencieux ». `_identite()` lisait `session`, qui n'est
PAS importée au niveau module de `Code/app.py` — la cellule n'était rendue
NULLE PART, sans une ligne de journal. Un contrôle qui rend la page et
cherche la cellule le voit ; un contrôle qui lit le gabarit, non.
"""
import io
import os
import re

import pytest

from Code.extensions import db

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAV = "Code/routes/templates/header_buttons.html"
JS_NAV = "static/js/nav_identite.js"
CSS_NAV = "static/cardnav.css"
JS_RH = "static/js/gestion_rh.js"
JS_CHARGE = "static/js/rh_charge.js"
CSS_RH = "static/gestion_rh.css"
HTML_RH = "Code/routes/templates/gestion_rh.html"

#: Les pages qui portent la nav. ⚠️ Pas une liste écrite à la main : elle
#: viendrait à diverger des gabarits. On la DÉDUIT de qui inclut la barre.
GABARITS_NAV = "Code/routes/templates"


def _lire(chemin):
    p = os.path.join(RACINE, chemin)
    if not os.path.isfile(p):
        pytest.skip("absent de l'arbre d'image : %s" % chemin)
    return io.open(p, encoding="utf-8").read()


def _sans_commentaires_js(js):
    """⚠️ Un cliquet qui cherche une chaîne s'attrape sur le COMMENTAIRE qui
    l'explique : un commentaire qui justifie un marqueur le CITE forcément.
    Quatorzième occurrence de cette famille dans ce dépôt."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    return re.sub(r"^\s*//.*$", "", js, flags=re.M)


def _sans_commentaires_css(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _corps_js(js, entete):
    """Le corps de la fonction qui commence par `entete`, bornée sur SON
    accolade. ⚠️ Jamais une fenêtre de n caractères : un commentaire glissé
    dedans déplace tout, et le cliquet lit alors la fonction d'à côté."""
    i = js.index(entete)
    j = js.index("{", i)
    p, k = 0, j
    while k < len(js):
        if js[k] == "{":
            p += 1
        elif js[k] == "}":
            p -= 1
            if p == 0:
                return js[j:k + 1]
        k += 1
    raise AssertionError("accolade jamais refermée : %s" % entete)


def _regles(css, selecteur):
    """TOUTES les règles qui portent exactement ce sélecteur.

    ⚠️⚠️ Pas « la dernière » : la dernière peut vivre dans un `@media`, et
    un cliquet qui ne lit qu'elle accuse une règle qui ne s'applique presque
    jamais. Mesuré ici : `.card-nav` finit par un `width: 100%` de repli
    étroit, et `.navmoi-pop` par un bloc `prefers-reduced-motion`. On
    cherche donc la déclaration DANS L'ENSEMBLE des règles du sélecteur."""
    motif = re.compile(r"(?m)^\s*" + re.escape(selecteur) + r"\s*\{([^}]*)\}")
    trouve = motif.findall(css)
    assert trouve, "règle introuvable : %s" % selecteur
    return trouve


def _declare(css, selecteur, propriete):
    """Cette propriété est-elle déclarée quelque part pour ce sélecteur ?"""
    return any(propriete in corps for corps in _regles(css, selecteur))


def _regle(css, selecteur):
    """Le corps de la DERNIÈRE règle non conditionnelle du sélecteur."""
    return _regles(css, selecteur)[-1]


def _valeur(corps, propriete):
    """La valeur d'une propriété dans un corps de règle, espaces resserrés.

    ⚠️ On vise le dÉBUT d'une déclaration (`;` ou début de corps devant) :
    `border:` est une sous-chaîne de `border-top-color:`, et lire « la
    première occurrence » rendrait la valeur de la seconde."""
    motif = re.compile(r"(?:^|;)\s*" + re.escape(propriete) + r"([^;}]*)")
    m = motif.search(corps)
    return " ".join(m.group(1).split()) if m else None


def _valeur_declaree(css, selecteur, propriete):
    """La valeur que ce sélecteur donne à cette propriété, où qu'elle soit.

    ⚠️⚠️ Jamais `_valeur(_regle(...))` : `_regle` rend la DERNIÈRE règle, et
    pour `.card-nav` c'est le repli étroit, où il ne reste qu'un `width`.
    Mesuré : la comparaison y lisait `None` et accusait une règle qui ne
    déclare rien. On parcourt toutes les règles, la dernière qui déclare
    gagne — c'est ce que fait le navigateur à spécificité égale."""
    vu = None
    for corps in _regles(css, selecteur):
        v = _valeur(corps, propriete)
        if v is not None:
            vu = v
    return vu


# ═══════════════════════════════════════════════════════════════════════════
#  ① La cellule est RENDUE, et partout
# ═══════════════════════════════════════════════════════════════════════════

def _pages_avec_nav(app):
    """Les chemins des pages qui incluent la barre de navigation.

    ⚠️ Déduits des gabarits ET de `url_map` : une liste de chemins écrite à la
    main vise à côté dès qu'une route déménage — c'est ce qui avait fait
    passer `/roles/view` (inexistant) pour une page vérifiée dans `test_78`.
    """
    dossier = os.path.join(RACINE, GABARITS_NAV)
    porteurs = set()
    for nom in os.listdir(dossier):
        if not nom.endswith(".html"):
            continue
        if "header_buttons.html" in io.open(
                os.path.join(dossier, nom), encoding="utf-8").read():
            porteurs.add(nom)
    porteurs.discard("header_buttons.html")

    chemins = []
    for r in app.url_map.iter_rules():
        if r.arguments or "GET" not in (r.methods or set()):
            continue
        if str(r.rule).startswith("/static"):
            continue
        chemins.append(str(r.rule))
    return porteurs, chemins


class TestLaCelluleEstRendue:
    """⚠️ C'est LE cliquet de ce fichier : il rend les pages et cherche la
    cellule. Le gabarit était juste ; `_identite()` levait un NameError avalé
    par son `except`, et la cellule n'existait nulle part."""

    PAGES = ["/activities/view", "/gestion_rh/", "/comptes/",
             "/gestion_outils/", "/parametres/", "/roles_view/",
             "/competences/view", "/temps/", "/activities/map"]

    def test_la_cellule_porte_le_NOM_et_la_CARTO_sur_chaque_page(self, auth_client, app):
        from Code.models.models import Entity, User
        with app.app_context():
            u = User.query.filter_by(email="test@devoptiq.com").first()
            u.first_name, u.last_name = "Jean", "Dupont"
            e = Entity(name="Carto du cliquet nav %s" % _marque(),
                       owner_id=u.id)
            db.session.add(e)
            db.session.commit()
            eid, nom_carto = e.id, e.name
            _A_EFFACER["entites"].add(eid)
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = eid

        vus = 0
        for page in self.PAGES:
            r = auth_client.get(page, follow_redirects=True)
            if r.status_code != 200:
                continue
            h = r.data.decode("utf-8", "replace")
            if 'id="card-nav"' not in h:
                continue           # cette page ne porte pas la barre
            vus += 1
            assert 'id="nav-moi"' in h, "cellule absente de %s" % page
            assert "Jean Dupont" in h, "le nom manque sur %s" % page
            assert nom_carto in h, "la carto active manque sur %s" % page
        # ⚠️ Garde-fou de VOLUME : sans lui, un jour où toutes les pages
        # rendraient autre chose qu'un 200, le cliquet verdirait sans rien lire.
        assert vus >= 6, "seulement %d page(s) lue(s)" % vus

    def test_la_cellule_est_ABSENTE_de_l_editeur_et_du_viewer(self):
        """⚠️ « uniquement absente dans l'outil » : l'éditeur et le viewer
        n'incluent pas la barre — c'est ce qui le garantit, pas une condition
        dans le gabarit."""
        for g in ("cartography_editor.html", "cartography_viewer.html"):
            s = _lire(os.path.join(GABARITS_NAV, g))
            assert "header_buttons.html" not in s, g
            assert "nav-moi" not in s, g

    def test_le_catalogue_est_injecte_en_tojson(self):
        """⚠️ `| tojson`, jamais `"{{ t(...) }}"` : le navigateur ne décode pas
        les entités HTML dans un `<script>`, et « c&#39;est » s'afficherait tel
        quel. C'est le défaut relevé 34 fois en septembre."""
        s = _lire(NAV)
        bloc = s[s.index("window.NAVID_I18N"):]
        bloc = bloc[:bloc.index("</script>")]
        assert bloc.count("| tojson") >= 8, bloc
        assert '"{{ t(' not in bloc


class TestLaCelluleEstDansLeCoin:
    """⚠️ Elle n'est PAS un contenu de la barre. La nav dit où l'on peut
    aller ; la cellule dit qui on est et sur quelle carto — un objet à part,
    posé dans le coin à sa gauche."""

    def test_elle_est_une_SOEUR_de_la_barre(self):
        gab = _lire(os.path.join(GABARITS_NAV, "header_buttons.html"))
        gab = re.sub(r"<!--.*?-->", "", gab, flags=re.S)
        i = gab.index('id="nav-moi"')
        j = gab.index("<nav id=\"card-nav\"")
        assert i < j, (
            "la cellule est encore DANS la barre : elle doit la précéder "
            "dans le conteneur")
        assert "nav-moi-hors" in gab

    def test_le_conteneur_RESERVE_sa_place(self):
        """⚠️⚠️ Posée en absolu SANS réserve, elle passerait sous la barre :
        celle-ci est centrée et occupe jusqu'à 82 % de la largeur.
        ⚠️⚠️ Et c'est en BAS de gamme d'écran que ça mord, pas en haut : passé
        son plafond de 1300 px la barre s'écarte d'elle-même. Mesuré, réserve
        retirée puis remise — chevauchement +16 px à 1280, +3 à 1360 comme à
        1024, puis de la marge seulement à partir de 1440 (−11), 1500 (−21)
        et 1920 (−203) : le seuil est vers 1380 px réels. La réserve n'est donc
        pas un confort de grand écran, c'est ce qui rend le coin utilisable
        sur un portable.
        ⚠️ UNE seule constante pour les deux : deux finiraient par se
        chevaucher."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        # ⚠️ `_declare`, pas `_regle` : la DERNIÈRE règle du conteneur vit dans
        # un `@media` étroit, où il ne reste que le `--moi-w` resserré.
        assert _declare(css, ".card-nav-container", "--moi-w:"), (
            "la réserve n'est pas nommée")
        assert _declare(css, ".card-nav-container", "var(--moi-w)"), (
            "le conteneur ne recule pas la barre de la largeur de la cellule")
        assert _declare(css, ".nav-moi-hors", "position: absolute")
        assert _declare(css, ".nav-moi-hors", "var(--moi-w)"), (
            "la cellule ne lit pas la même constante que la réserve")
        assert _declare(css, ".nav-moi-hors", "pointer-events: all"), (
            "le conteneur refuse les clics : la cellule doit les reprendre")

    def test_elle_est_ASSORTIE_a_la_barre_par_son_CONTOUR(self):
        """⚠️⚠️ RENVERSEMENT assumé. Ce cas exigeait un DÉGRADÉ sur son fond
        (« c'est sa couleur qui dit que c'est un objet à part ») — c'est
        exactement ce qui a été refusé :

            « j'aimerais que le fond soit plus sobre mais que le contour de la
              cellule lui soit coloré à l'instar du contour de la nav, qu'ils
              soient assortis. »

        ⚠️ Le cliquet COMPARE les deux règles au lieu d'épingler une couleur :
        une valeur épinglée tombe à la première palette, une égalité survit —
        et c'est l'égalité qui est demandée."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        for prop in ("border:", "border-top-color:", "background:"):
            a = _valeur_declaree(css, ".nav-moi", prop)
            b = _valeur_declaree(css, ".card-nav", prop)
            assert a and a == b, (
                "%s de la cellule (%r) ne répond pas à celui de la barre "
                "(%r) : il doit être le même" % (prop.rstrip(':'), a, b))

    def test_son_fond_est_SOBRE(self):
        """⚠️ Un aplat émeraude criait à côté de la barre au lieu de lui
        répondre. Le fond ne porte plus aucune couleur propre."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        corps = _regle(css, ".nav-moi")
        assert "linear-gradient" not in corps, (
            "la cellule reprend un dégradé : son fond doit rester sobre, et "
            "c'est son contour qui porte la couleur")
        assert "backdrop-filter" in corps, (
            "sans le verre, le fond n'est pas celui de la barre")

    def test_elle_est_OVALE(self):
        """⚠️ « des bords plus ovales et non un rectangle avec les angles un
        peu arrondis ». La barre a un rayon de 32 pour 68 px de haut — presque
        une pilule ; à 54 px de haut, seule une VRAIE pilule lui répond."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        r = _valeur(_regle(css, ".nav-moi"), "border-radius:")
        assert r == "999px", (
            "la cellule n'est pas une pilule : %r" % r)
        # ⚠️ La pastille de carto qui vit dedans la suit : un rectangle adouci
        # dans une pilule se lit comme un défaut d'emboîtement.
        assert _valeur(_regle(css, ".nav-moi-carto"), "border-radius:") == "999px", (
            "la pastille de carto garde des angles de rectangle")

    def test_pas_de_transform_pour_la_centrer(self):
        """⚠️ Un `transform` ferait de la cellule le repère des descendants
        `position: fixed`."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        assert not _declare(css, ".nav-moi-hors", "transform"), (
            "une de ses règles la transforme : elle deviendrait le repère de "
            "tout descendant `position: fixed`")

    def test_le_repli_mobile_est_declare_APRES(self):
        """⚠️⚠️ À spécificité égale c'est la DERNIÈRE déclaration qui gagne,
        media ou pas. Posé dans le bloc mobile qui vit plus haut, le
        `position: static` perdait contre le `position: absolute` déclaré plus
        bas : mesuré, la cellule chevauchait encore la barre de 144 px."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        # ⚠️ On repère la règle qui POSE l'absolu, pas le premier
        # `.nav-moi-hors {` venu : déplacer le repli plus haut l'emmènerait
        # avec son propre sélecteur, et le cliquet lirait celui-là.
        i = css.index("position: absolute", css.index(".nav-moi-hors {"))
        j = css.find("position: static", i)
        assert j > i, (
            "le repli mobile n'est pas déclaré après la règle qu'il remplace")


class TestLaNavNeChargeAucuneListe:
    """⚠️⚠️ Le processeur de contexte tourne au rendu de CHAQUE page.
    `readable_entities` appelle `can_read` entité par entité : l'y mettre, ce
    serait payer la liste partout pour un panneau que presque personne
    n'ouvre. La liste n'arrive qu'au clic."""

    def test_rendre_une_page_n_appelle_pas_readable_entities(self, auth_client, app, monkeypatch):
        import Code.carto_access as acces
        vrai = acces.readable_entities
        appels = {"n": 0}

        def espion(*a, **k):
            appels["n"] += 1
            return vrai(*a, **k)

        monkeypatch.setattr(acces, "readable_entities", espion)
        from Code.models.models import Entity, User
        with app.app_context():
            u = User.query.filter_by(email="test@devoptiq.com").first()
            e = Entity(name="Carto du cout nav %s" % _marque(),
                       owner_id=u.id)
            db.session.add(e)
            db.session.commit()
            eid = e.id
            _A_EFFACER["entites"].add(eid)
        with auth_client.session_transaction() as s:
            s["active_entity_id"] = eid

        r = auth_client.get("/parametres/", follow_redirects=True)
        assert r.status_code == 200
        assert 'id="nav-moi"' in r.data.decode("utf-8", "replace")
        assert appels["n"] == 0, (
            "la nav a chargé la liste des cartos : %d appel(s)" % appels["n"])


# ═══════════════════════════════════════════════════════════════════════════
#  ② Le panneau : posé sur le BODY, converti par le zoom
# ═══════════════════════════════════════════════════════════════════════════

class TestLePanneauEstPoseSurLeBody:

    def test_la_barre_est_en_overflow_hidden(self):
        """La RAISON du choix : un panneau posé dans `.card-nav` y serait
        coupé au ras. Si cette règle disparaît un jour, la note du JS ment."""
        css = _sans_commentaires_css(_lire(CSS_NAV))
        assert _declare(css, ".card-nav", "overflow: hidden")

    def test_le_panneau_est_un_enfant_du_BODY(self):
        js = _sans_commentaires_js(_lire(JS_NAV))
        assert "document.body.appendChild(panneau)" in js
        css = _sans_commentaires_css(_lire(CSS_NAV))
        assert _declare(css, ".navmoi-pop", "position: fixed")

    def test_les_coordonnees_sont_DIVISEES_par_le_zoom(self):
        """⚠️ `getBoundingClientRect()` rend DÉJÀ des pixels d'écran ; seules
        les coordonnées qu'on ÉCRIT repassent par le zoom. On divise donc à
        l'écriture — et on MULTIPLIE une taille mesurée pour la comparer à
        la fenêtre. Huitième fois que ce piège se présente."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_NAV)), "function placer(")
        assert "zoomBody()" in corps
        for champ in ("left", "top"):
            motif = re.compile(r"panneau\.style\." + champ + r"\s*=\s*\(\(?[^;]*/ z\)")
            assert motif.search(corps), "%s n'est pas divisé par le zoom" % champ
        assert "offsetWidth * z" in corps


class TestLeBoutonNeSeReferemPasToutSeul:

    def test_le_clic_du_bouton_ne_remonte_pas_au_document(self):
        """⚠️ Sans `stopPropagation`, le clic du document que `ouvrir` vient
        de brancher refermerait le panneau dans la même foulée."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_NAV)), "function brancher(")
        assert "e.stopPropagation()" in corps

    def test_le_panneau_se_ferme_sur_echap_et_sur_un_clic_dehors(self):
        js = _sans_commentaires_js(_lire(JS_NAV))
        assert "document.addEventListener('click', dehors, true)" in js
        assert "document.addEventListener('keydown', touche, true)" in js
        assert "'Escape'" in _corps_js(js, "function touche(")


# ═══════════════════════════════════════════════════════════════════════════
#  ③ On reste exactement où l'on était
# ═══════════════════════════════════════════════════════════════════════════

class TestOnResteOuLOnEtait:

    def test_la_place_est_gardee_AVANT_la_requete(self):
        """Si le rechargement part, la trace doit déjà être écrite."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_NAV)), "function basculer(")
        assert corps.index("garderLaPlace()") < corps.index("fetch("), corps

    def test_on_recharge_la_MEME_page(self):
        js = _sans_commentaires_js(_lire(JS_NAV))
        assert "location.reload()" in _corps_js(js, "function basculer(")

    def test_on_ne_replace_que_sur_la_meme_page_et_si_la_trace_est_fraiche(self):
        """⚠️ Un retour en arrière une demi-heure plus tard ne doit pas faire
        sauter le défilement de quelqu'un qui n'a rien demandé."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_NAV)),
                          "function rendreLaPlace(")
        assert "d.ou !== ici()" in corps
        assert re.search(r"Date\.now\(\)\s*-\s*\(d\.t\s*\|\|\s*0\)\s*>", corps), corps

    def test_le_geste_de_l_utilisateur_arrete_le_replacement(self):
        """Beaucoup de pages se remplissent par `fetch` : on réessaie tant que
        le document grandit — mais jamais contre quelqu'un qui défile."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_NAV)),
                          "function rendreLaPlace(")
        for ev in ("'wheel'", "'touchstart'", "'keydown'"):
            assert ev in corps, ev
        assert "if (lache) return;" in corps

    def test_le_stockage_refuse_ne_casse_rien(self):
        """Un navigateur en navigation privée refuse `sessionStorage` : la
        bascule doit marcher quand même, sans le replacement."""
        js = _sans_commentaires_js(_lire(JS_NAV))
        for f in ("function garderLaPlace(", "function rendreLaPlace("):
            assert "try {" in _corps_js(js, f), f


# ═══════════════════════════════════════════════════════════════════════════
#  ④ Le POIDS d'un rôle, là où on le coche
# ═══════════════════════════════════════════════════════════════════════════

#: Ce que ce fichier a cree, pour le rendre a la fin.
_A_EFFACER = {"entites": set()}


@pytest.fixture(autouse=True)
def _rendu(app):
    """⚠️⚠️ Ce fichier rend la base telle qu'il l'a trouvée.

    Deux rouges relevés en suite COMPLÈTE venaient d'ici, et aucun des deux
    ne parlait du sujet : `test_31` lisait « Jean Dupont » là où il attend
    « Test User » (le compte PARTAGÉ renommé et jamais rendu), et `test_51`
    comptait deux cartos du même nom (des entités créées et jamais
    effacées). Le symptôme ne désigne jamais sa cause.
    """
    from Code.models.models import User
    with app.app_context():
        u = User.query.filter_by(email="test@devoptiq.com").first()
        avant = (u.first_name, u.last_name) if u is not None else None
    yield
    from Code.models.models import (Activities, Entity, Role,
                                    TimeRoleAnalysis, TimeRoleLine, User)
    with app.app_context():
        u = User.query.filter_by(email="test@devoptiq.com").first()
        if u is not None and avant is not None:
            u.first_name, u.last_name = avant
        for eid in list(_A_EFFACER["entites"]):
            roles = [r.id for r in Role.query.filter_by(entity_id=eid).all()]
            if roles:
                ans = [a.id for a in TimeRoleAnalysis.query.filter(
                    TimeRoleAnalysis.role_id.in_(roles)).all()]
                if ans:
                    TimeRoleLine.query.filter(
                        TimeRoleLine.role_analysis_id.in_(ans)).delete(
                            synchronize_session=False)
                    TimeRoleAnalysis.query.filter(
                        TimeRoleAnalysis.id.in_(ans)).delete(
                            synchronize_session=False)
                Role.query.filter(Role.id.in_(roles)).delete(
                    synchronize_session=False)
            Activities.query.filter_by(entity_id=eid).delete(
                synchronize_session=False)
            ent = db.session.get(Entity, eid)
            if ent is not None:
                db.session.delete(ent)
        _A_EFFACER["entites"].clear()
        db.session.commit()


def _marque():
    return "t191-%d" % (abs(hash(os.urandom(8))) % 10 ** 7)


def _decor_poids(app, auth_client, n_roles=1, heures=4.0):
    """Une carto, une activité, `n_roles` rôles — le premier PESÉ."""
    from Code.models.models import (Activities, Entity, Role, TimeRoleAnalysis,
                                    TimeRoleLine, User)
    with app.app_context():
        u = User.query.filter_by(email="test@devoptiq.com").first()
        # ⚠️ Un nom UNIQUE : deux entités du même nom font tomber le cliquet
        # des noms uniques (`test_51`), trois fichiers plus loin.
        e = Entity(name="Carto du poids %s" % _marque(), owner_id=u.id)
        db.session.add(e)
        db.session.flush()
        a = Activities(name="Activité pesée %d" % e.id, entity_id=e.id)
        db.session.add(a)
        db.session.flush()
        ids = []
        for i in range(n_roles):
            r = Role(name="Rôle pesé %d-%d" % (e.id, i), entity_id=e.id)
            db.session.add(r)
            db.session.flush()
            ids.append(r.id)
        # Seul le PREMIER porte une analyse générique : les autres doivent
        # rendre NUL, et c'est ce qui distingue « pas pesé » de « zéro ».
        an = TimeRoleAnalysis(role_id=ids[0], name="Poids par défaut",
                              generique=True)
        db.session.add(an)
        db.session.flush()
        db.session.add(TimeRoleLine(role_analysis_id=an.id, activity_id=a.id,
                                    recurrence="hebdomadaire", frequency=1,
                                    duration_minutes=heures * 60))
        db.session.commit()
        eid = e.id
        _A_EFFACER["entites"].add(eid)
    with auth_client.session_transaction() as s:
        s["active_entity_id"] = eid
    return eid, ids


class TestLeTableauRHSertLePoids:

    def test_chaque_role_porte_un_poids(self, auth_client, app):
        _decor_poids(app, auth_client)
        r = auth_client.get("/gestion_rh/api/tableau")
        assert r.status_code == 200
        roles = r.get_json()["roles"]
        assert roles, "aucun rôle servi"
        for x in roles:
            assert "poids" in x, x

    def test_un_role_sans_analyse_rend_NUL_jamais_zero(self, auth_client, app):
        """⚠️ « Non pesé » n'est pas « zéro » : un rôle sans analyse ne demande
        pas rien — on ne sait pas ce qu'il demande, et cela se corrige en le
        pesant, pas en lui ajoutant des gens."""
        _eid, ids = _decor_poids(app, auth_client, n_roles=3)
        roles = {x["id"]: x for x in
                 auth_client.get("/gestion_rh/api/tableau").get_json()["roles"]}
        assert roles[ids[0]]["poids"] is not None
        for rid in ids[1:]:
            assert roles[rid]["poids"] is None, (
                "un rôle sans analyse doit rendre NUL, pas %r"
                % (roles[rid]["poids"],))

    def test_le_poids_servi_est_CELUI_de_la_page_Roles(self, auth_client, app):
        """⚠️ UNE source. Deux lectures d'un même poids finiraient par afficher
        deux chiffres du même rôle sur deux écrans."""
        from Code.charge_travail import poids_des_roles
        _eid, ids = _decor_poids(app, auth_client)
        servi = {x["id"]: x["poids"] for x in
                 auth_client.get("/gestion_rh/api/tableau").get_json()["roles"]}
        with app.app_context():
            attendu = poids_des_roles()
        a, b = servi[ids[0]], attendu[ids[0]]
        # ⚠️ On compare ce qui ne dépend PAS de la langue : `part_txt` suit la
        # session (« 11 % » en français, « 11% » en anglais), et les deux
        # lectures d'ici ne sont pas dans le même contexte. Ce qui doit être
        # identique, ce sont les CHIFFRES.
        assert a["annuel_min"] == pytest.approx(b["annuel_min"])
        assert a["part"] == pytest.approx(b["part"])
        assert a["heures"] == b["heures"]
        assert a["n_activites"] == b["n_activites"]
        assert a["part_txt"], "la part doit être mise en forme par le serveur"

    def test_le_poids_coute_un_nombre_FIXE_de_requetes(self, auth_client, app):
        """Coût FIXE : `poids_des_roles` lit les analyses ET leurs lignes en
        bloc (`selectinload`). Une requête par analyse, c'est le défaut qui a
        mis le tableau des compétences à deux minutes et demie.

        ⚠️ On mesure CE QU'ON A AJOUTÉ, pas la route entière : `api_tableau`
        coûte déjà ~7 requêtes de plus pour 8 rôles de plus, et c'est
        ANTÉRIEUR (mesuré). Un cliquet qui accuse la route accuserait un coût
        qui ne lui appartient pas, et il tomberait le jour où quelqu'un le
        corrige.

        ⚠️⚠️ Et on ajoute des rôles PESÉS, pas des rôles muets : cette
        fonction ne touche que les analyses génériques. Avec un seul rôle
        pesé au décor, le cliquet restait VERT même en remettant une requête
        par analyse dans la boucle — il ne gardait rien.
        """
        from sqlalchemy import event
        from Code.charge_travail import poids_des_roles
        from Code.models.models import (Activities, Role, TimeRoleAnalysis,
                                        TimeRoleLine)
        eid, _ids = _decor_poids(app, auth_client, n_roles=1)

        def compter():
            n = {"q": 0}

            def avant(*a, **k):
                n["q"] += 1

            event.listen(db.engine, "before_cursor_execute", avant)
            try:
                poids_des_roles()
            finally:
                event.remove(db.engine, "before_cursor_execute", avant)
            return n["q"]

        with app.app_context():
            avant_n = compter()
            a = Activities.query.filter_by(entity_id=eid).first()
            for i in range(8):
                r = Role(name="Rôle pesé en plus %d-%d" % (eid, i),
                         entity_id=eid)
                db.session.add(r)
                db.session.flush()
                an = TimeRoleAnalysis(role_id=r.id, name="g%d" % i,
                                      generique=True)
                db.session.add(an)
                db.session.flush()
                db.session.add(TimeRoleLine(
                    role_analysis_id=an.id, activity_id=a.id,
                    recurrence="mensuel", frequency=1, duration_minutes=120))
            db.session.commit()
            apres_n = compter()
        assert apres_n == avant_n, (
            "huit rôles PESÉS de plus coûtent %d requête(s) de plus"
            % (apres_n - avant_n))


class TestLaPastilleDitLePoids:

    def test_une_seule_echelle_de_chaleur(self):
        """⚠️ `RHCharge.niveau` est exposée et LUE : deux barèmes pour une
        seule chaleur finiraient par ne plus dire la même chose du même rôle."""
        charge = _sans_commentaires_js(_lire(JS_CHARGE))
        assert re.search(r"window\.RHCharge\s*=\s*\{[^}]*niveau:\s*niveau",
                         charge), "niveau n'est pas exposée"
        rh = _sans_commentaires_js(_lire(JS_RH))
        assert "window.RHCharge.niveau(" in _corps_js(rh, "function pastillePoids(")

    def test_non_pese_porte_sa_propre_marque(self):
        corps = _corps_js(_sans_commentaires_js(_lire(JS_RH)),
                          "function pastillePoids(")
        assert "est-muet" in corps
        assert "poids_non" in corps

    def test_la_pastille_est_posee_dans_la_ligne_du_role(self):
        rh = _sans_commentaires_js(_lire(JS_RH))
        corps = _corps_js(rh, "function ligneRolePersonne(")
        assert "pastillePoids(r)" in corps

    def test_le_chiffre_ne_passe_jamais_a_la_ligne(self):
        """⚠️ C'est le NOM du rôle qui cède, jamais le chiffre : on vient le
        lire pour décider.

        ⚠️⚠️ La seconde moitié de ce cas — « sur deux lignes, la pastille
        ferait grandir la ligne entière » — est RENVERSÉE : c'était le mauvais
        arbitrage. Mesuré sous le `zoom: .8` que `body.pg` porte, le chiffre
        sortait à 10,0 px RÉELS et la part à 8,8, quand le plancher de
        l'échelle est 11. La pastille tient donc sur deux lignes ; `nowrap`
        garde chacune d'un seul tenant, ce qui est la garantie qui comptait.
        """
        css = _sans_commentaires_css(_lire(CSS_RH))
        assert _declare(css, ".grh-poids", "white-space: nowrap")
        assert _declare(css, ".grh-poids", "flex-shrink: 0")

    def test_le_nombre_porte_son_UNITE(self):
        """⚠️ « 262 » ne dit ni de quoi ni par an. L'unité vit dans le
        catalogue : « h/an » se dit « h/yr » en anglais."""
        from Code.translations import TRANSLATIONS
        assert "h/an" in TRANSLATIONS["fr"]["rh.poids_h"]
        assert "h/yr" in TRANSLATIONS["en"]["rh.poids_h"]
        corps = _corps_js(_sans_commentaires_js(_lire(JS_RH)),
                          "function pastillePoids(")
        assert "L('poids_h')" in corps, (
            "le nombre d'heures est rendu NU, sans son unité")

    def test_la_part_se_DIT(self):
        """⚠️ « 17 % » seul ne dit pas de quoi. La phrase vit dans le
        catalogue, et l'espace avant le signe reste une affaire du serveur
        (`pourcent`) : une convention FRANÇAISE, pas une mise en forme."""
        from Code.translations import TRANSLATIONS
        assert "temps plein" in TRANSLATIONS["fr"]["rh.poids_part"]
        assert "full-time" in TRANSLATIONS["en"]["rh.poids_part"]
        corps = _corps_js(_sans_commentaires_js(_lire(JS_RH)),
                          "function pastillePoids(")
        assert "L('poids_part')" in corps, (
            "la part est rendue NUE, sans dire de quoi")

    def test_les_deux_lignes_passent_le_plancher(self):
        """⚠️ Le plancher de l'échelle est 11 px RÉELS, et `body.pg` porte un
        `zoom: .8` : il faut donc 13,75 px ÉCRITS. C'est ce qui était reproché
        — « des chiffres écrits en tout petit »."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        for sel, mini in ((".grh-poids b", 15.0), (".grh-poids > span", 13.5)):
            corps = _regle(css, sel)
            m = re.search(r"font-size:\s*([\d.]+)px", corps)
            assert m, "pas de taille sur %s" % sel
            assert float(m.group(1)) >= mini, (
                "%s à %s px : sous ce qui a été mesuré lisible" % (sel, m.group(1)))

    def test_la_SECTION_des_roles_montre_le_poids(self):
        """⚠️ Le poids est un fait du RÔLE, comme son nombre de titulaires :
        on ne devrait pas avoir à ouvrir une fiche pour le connaître. Il
        n'apparaissait que dans la fenêtre où l'on coche."""
        corps = _corps_js(_sans_commentaires_js(_lire(JS_RH)),
                          "function rendreRoles(")
        assert "pastillePoids(r)" in corps, (
            "la section ② des rôles n'affiche pas le poids")

    def test_la_rampe_de_chaleur_est_reprise_telle_quelle(self):
        """La pastille lit `--ch-*`, déclarée sur `:root` : ce panneau est une
        FENÊTRE, il ne descend d'aucun bloc."""
        css = _sans_commentaires_css(_lire(CSS_RH))
        for n in range(6):
            assert _declare(css, ".grh-poids.n%d" % n, "var(--ch-%d)" % n)


class TestLeStyleDuPrototype:
    """« Le style lui est parfait, le bouton en bas retravaille et un peu plus
    rectangle que le notre qui fait plus ovale. » (22/12)
    ⚠️ Sans les sigles du prototype : « je n'aime pas les petites lettres »."""

    @staticmethod
    def _bloc(css, fragment):
        """Le corps de la regle dont le selecteur PORTE ce fragment.

        ⚠️ `_regles` est ancre sur le selecteur EXACT, en debut de ligne : il
        ne voit pas une regle dont le selecteur tient sur deux lignes, et le
        pied en est une (`.nav-bienvenue,` puis `.logout-btn {`). Mesure :
        elle rendait zero regle, et le cliquet tombait sur son propre assert
        au lieu de garder quoi que ce soit."""
        import re
        out = []
        for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
            if fragment in m.group(1):
                out.append(m.group(2))
        assert out, "regle introuvable : %s" % fragment
        return " ".join(out)

    def test_la_page_ouverte_porte_une_PILULE_pleine(self):
        """Elle avait un fond gris translucide, qui ne la designait pas."""
        css = _lire("static/cardnav.css")
        corps = " ".join(_regles(css, "body.a-carto-scene .nav-card.active"))
        assert "var(--ic-c" in corps, corps
        assert "box-shadow" in corps, corps
        # ⚠️ Le voile gris de l'etat actif vient d'un `::before` herite : pose
        # sur la couleur, il la ternit.
        voile = " ".join(_regles(css, "body.a-carto-scene .nav-card.active::before"))
        assert "opacity: 0" in voile, voile

    def test_le_pied_est_plus_RECTANGULAIRE(self):
        """Les deux boutons prenaient le rayon plein de la barre et se
        lisaient comme deux galets ; le prototype les pose en rectangles
        arrondis, qui repondent a la pilule de la page active."""
        import re
        css = _lire("static/cardnav.css")
        corps = self._bloc(css, "body.a-carto-scene .card-nav .nav-bienvenue")
        m = re.findall(r"border-radius:\s*(\d+)px", corps)
        assert m, corps
        assert int(m[-1]) <= 16, corps


class TestLesDeuxLangues:

    CLES_NAV = ["nav.me_change", "nav.me_no_carto", "nav.me_lecture",
                "nav.me_vide", "nav.me_seule", "nav.me_err", "nav.me_active",
                "nav.me_act_1", "nav.me_act_n"]
    CLES_RH = ["rh.poids_non", "rh.poids_non_d", "rh.poids_d",
               "rh.poids_h", "rh.poids_part"]

    def test_chaque_cle_existe_dans_les_deux_langues(self):
        """⚠️ On lit les DICTIONNAIRES, pas `t()` : une clé absente de
        l'anglais retombe silencieusement sur le français, et un contrôle qui
        passerait par `t()` resterait vert."""
        from Code.translations import TRANSLATIONS
        for cle in self.CLES_NAV + self.CLES_RH:
            for lang in ("fr", "en"):
                assert cle in TRANSLATIONS[lang], "%s absente de %s" % (cle, lang)
            assert TRANSLATIONS["en"][cle] != TRANSLATIONS["fr"][cle] or \
                cle == "nav.me_active", cle

    def test_aucune_cle_n_est_assemblee(self):
        """⚠️ Une clé construite (`t('nav.me_' + x)`) échappe au contrôle de
        couverture, et le jour où un cas s'ajoute sa phrase s'afficherait en
        clair."""
        s = _lire(NAV)
        assert not re.search(r"t\('nav\.me_'\s*[~+]", s), s

    def test_le_pluriel_des_activites_a_ses_deux_formes(self):
        """⚠️ Le singulier ne couvre pas les mêmes nombres d'une langue à
        l'autre : « 0 activité » en français, « 0 activities » en anglais."""
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert "{n}" not in TRANSLATIONS[lang]["nav.me_act_1"]
            assert "{n}" in TRANSLATIONS[lang]["nav.me_act_n"]
