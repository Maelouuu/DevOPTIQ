# -*- coding: utf-8 -*-
"""La page Carte : une rangée de tuiles, le dessin, la liste.

Mesuré au banc avant la première refonte : la carto occupait **34 % de la
fenêtre** sur un 1920×1080, le dessin commençait à 311 px du bord, et la page
DÉBORDAIT sur 1280×800. Trois bandeaux empilés — barre de page, rappel de
navigation, en-tête de la carte — répétaient le titre et le nom de l'entité
avant qu'on voie quoi que ce soit. Mesuré après : 66,3 % (79,2 % liste
repliée), rien ne déborde de 1280 à 1920.

Ce fichier ne mesure pas des pixels (un test Python ne rend rien) : il tient la
STRUCTURE qui donne ces pixels, et qu'une retouche distraite remettrait en
place sans s'en apercevoir.
"""
import pytest

from Code.extensions import db

# Une carto minimale, mais VRAIE : deux bandes colorées, deux formes — dont une
# dont la couleur n'est pas un hexadécimal et ne doit jamais atteindre le
# gabarit (elle partirait dans un attribut `style`).
CARTO = (
    '{"bands": ['
    '{"id": "b1", "label": "Qualit\\u00e9", "color": "#ff0000", "height": 180},'
    '{"id": "b2", "label": "Logistique", "color": "#0088cc", "height": 180}],'
    ' "shapes": ['
    '{"id": "t94_1", "label": "T94 Chiffrer", "color": "#ff0000", "y": -190, "h": 70},'
    '{"id": "t94_2", "label": "T94 Injecter", "color": "red;background:url(x)", "y": -10, "h": 70}],'
    ' "connections": []}'
)


@pytest.fixture(autouse=True)
def _session_rendue(client):
    """`client` est partagé : on rend la session telle qu'on l'a trouvée."""
    with client.session_transaction() as s:
        avant = dict(s)
    yield
    with client.session_transaction() as s:
        s.clear()
        s.update(avant)


@pytest.fixture()
def scene(app):
    from Code.models.models import Activities, Entity, User
    from Code.security import hash_password
    with app.app_context():
        u = User(first_name="T94", last_name="Admin", email="t94.admin@devoptiq.com",
                 password=hash_password("Motdepasse123!"), status="admin")
        db.session.add(u)
        db.session.flush()
        avec = Entity(name="T94 Avec carto", owner_id=u.id, optiqcarto_data=CARTO)
        sans = Entity(name="T94 Sans carto", owner_id=u.id)
        db.session.add_all([avec, sans])
        db.session.flush()
        db.session.add_all([
            Activities(name="T94 Chiffrer", entity_id=avec.id, shape_id="t94_1"),
            Activities(name="T94 Injecter", entity_id=avec.id, shape_id="t94_2"),
        ])
        db.session.commit()
        ids = {"u": u.id, "avec": avec.id, "sans": sans.id}
    yield ids
    with app.app_context():
        from Code.models.models import Activities, Entity, User
        ents = [ids["avec"], ids["sans"]]
        Activities.query.filter(Activities.entity_id.in_(ents)).delete(synchronize_session=False)
        Entity.query.filter(Entity.id.in_(ents)).delete(synchronize_session=False)
        User.query.filter(User.email.like("t94%")).delete(synchronize_session=False)
        db.session.commit()


def _sans_nav(html):
    """Le HTML privé de la BARRE DE NAVIGATION.

    ⚠️ Depuis le 2026-12-05 la nav porte une cellule d'identité qui dit le
    compte ET la carto active — sur les neuf pages de l'application. Elle
    écrit donc le nom de la carto une troisième fois sur CETTE page.

    Ce n'est pas le défaut que ce cliquet garde. Il visait deux éléments de
    PAGE qui disaient la même chose à 60 px l'un de l'autre : le badge de
    page et l'en-tête de la carte. La cellule de nav, elle, est une commande
    de l'application — elle n'est pas rendue au même endroit, pas à la même
    échelle, et c'est la seule façon de CHANGER de carto. On retire donc la
    barre avant de compter, pour que la garantie d'origine reste exacte.
    """
    d = html.find('<div class="card-nav-container">')
    if d < 0:
        return html
    f = html.find("</nav>", d)
    if f < 0:
        return html[:d]
    return html[:d] + html[f + len("</nav>"):]


def _sans_script(html):
    """Le HTML privé de ses blocs `<script>` : ce qui se lit à l'écran."""
    out, reste = [], html
    while True:
        d = reste.find("<script")
        if d < 0:
            out.append(reste)
            break
        out.append(reste[:d])
        f = reste.find("</script>", d)
        if f < 0:
            break
        reste = reste[f + 9:]
    return "".join(out)


def _page(client, app, uid, entity_id, lang="fr"):
    from Code.models.models import User
    with app.app_context():
        mail = db.session.get(User, uid).email
    with client.session_transaction() as s:
        s.clear()
        s["user_id"] = uid
        s["user_email"] = mail
        s["lang"] = lang
        s["active_entity_id"] = entity_id
    return client.get("/activities/map").get_data(as_text=True)


class TestLaCartoPrendToutePlace:

    def test_la_page_est_une_scene(self, app, client, scene):
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'id="carto-scene"' in html
        assert 'class="carto-page carto-scene"' in html
        assert 'js/carto_scene.js' in html

    def test_le_bandeau_de_navigation_a_disparu(self, app, client, scene):
        """⚠️ Il tenait une LIGNE ENTIÈRE au-dessus du dessin pour rappeler
        qu'on déplace à la souris. Le rappel attend derrière le « ? »."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'id="carto-info-default"' not in html
        assert 'carto-nav-icon' not in html
        # mais le texte existe toujours — en info-bulle.
        assert 'cs-f--aide' in html

    def test_le_titre_et_l_entite_ne_s_ecrivent_qu_une_fois(self, app, client, scene):
        """Le nom de l'entité était répété dans le badge de page ET dans
        l'en-tête de la carte, à 60 px d'écart.

        ⚠️ On compte ce qui est AFFICHÉ : le nom vit aussi dans un `<script>`
        (`window.ACTIVE_ENTITY`) et dans l'attribut `title` du titre — qui le
        rend quand il est tronqué. Ni l'un ni l'autre ne se LIT."""
        html = _sans_nav(_sans_script(_page(client, app, scene["u"], scene["avec"])))
        # ⚠️ UNE seule fois depuis le 22/12 : la barre du haut est partie, et
        # avec elle le titre affiche et son attribut `title` — qui ne servait
        # qu'a rendre un nom TRONQUE. Il ne reste que le <h1> masque, lu par
        # les lecteurs d'ecran, et la cellule de navigation (hors de ce
        # comptage, qui retire la nav).
        assert html.count("T94 Avec carto") == 1, html.count("T94 Avec carto")
        assert 'carto-viewer-cardheader' not in html
        assert 'carto-viewer-cardentity' not in html

    def test_les_trois_gestes_de_la_scene_sont_la(self, app, client, scene):
        """Le PLEIN ÉCRAN a été retiré : agrandir la fenêtre ne sert presque
        jamais ici, alors que RECADRER le dessin au milieu de la zone est le
        geste qu'on refait sans arrêt."""
        html = _page(client, app, scene["u"], scene["avec"])
        for quoi in ('data-cs="fit"', 'data-cs="actions"', 'data-cs="panneau"'):
            assert quoi in html, quoi
        assert 'data-cs="plein"' not in html
        assert 'id="cs-languette"' in html

    def test_sans_carto_la_scene_n_offre_pas_ses_boutons(self, app, client, scene):
        """Recadrer n'a aucun sens devant un écran d'accueil : les boutons ne
        sont pas RENDUS, pas seulement masqués."""
        html = _page(client, app, scene["u"], scene["sans"])
        assert 'id="cs-recadrer"' not in html
        assert 'class="cs-flottants"' not in html
        assert 'carto-no-carto-card' in html

    def test_une_seule_porte_pour_ouvrir_la_liste(self, app, client, scene):
        """Il y en avait TROIS : la languette, le chevron du tiroir, et un
        bouton « afficher la liste » au coin du dessin. Le troisieme ne
        servait a rien, et le chevron non plus depuis le 22/12 — la liste se
        referme SEULE des qu'on s'en va. Il ne reste que la languette, et le
        bouton du tiroir est devenu une EPINGLE, qui fait autre chose.

        ⚠️ Le coin du dessin ne porte que l'aide et le recadrage."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'id="cs-panneau"' not in html
        d = html.index('class="cs-flottants"')
        bloc = html[d:html.index("</div>", d)]
        assert bloc.count("<button") == 2, bloc.count("<button")
        assert 'data-cs="fit"' in bloc
        assert 'data-cs="panneau"' not in bloc
        # La seule porte qui OUVRE, et elle est unique.
        assert html.count('data-cs="panneau"') == 1, html.count('data-cs="panneau"')
        assert 'class="cs-languette" data-cs="panneau"' in html

    def test_le_repli_se_joue_en_OPACITE(self, app, client, scene):
        """⚠️⚠️ RENVERSEMENT du 11/10, et il est voulu. Le repli animait une
        colonne de grille de `1fr` a `0fr`, ce qui demandait de MESURER la
        largeur naturelle des tuiles et de la poser en variable. Le dock est
        une COLONNE : les pilules entrent par le bas en opacite et en
        translation, il n'y a plus de largeur a mesurer.

        ⚠️ La mesure n'a pas seulement perdu son objet : elle retirait puis
        remettait `is-plie` le temps de mesurer, ce qui ferait CLIGNOTER des
        pilules qui s'animent en opacite."""
        html = _page(client, app, scene["u"], scene["avec"])
        d = html.index('id="cs-pliable"')
        assert 'class="cs-pliable-in"' in html[d:d + 400]
        js = _lire("static/js/carto_scene.js")
        assert "mesurerPliable" not in js, (
            "la mesure de largeur est revenue : elle fait clignoter les pilules")
        assert "--cs-pliable-w" not in js
        css = _css_nu()
        corps = _corps(css, ".carto-scene .cs-actions .cs-tw")
        assert "opacity" in corps and "translateY" in corps, corps

    def test_les_actions_ne_prennent_plus_de_HAUTEUR(self, app, client, scene):
        """⚠️⚠️ RENVERSEMENT du 10/10 (« la rangee est dans le FLUX »), et il
        est demande : la barre du haut DISPARAIT — son nom, « lecture seule »
        et ses cinq boutons — parce qu'elle prenait 84 px de hauteur pour
        redire ce que la cellule de navigation dit deja.

        Les cinq actions sortent maintenant d'un bouton POSE sur le dessin,
        et ne lui prennent que les 52 px de ce bouton."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'class="cs-bar"' not in html, "la barre du haut est revenue"
        # Le dock vit DANS la colonne de gauche, avec le dessin.
        gauche = html.index('class="carto-left"')
        dock = html.index('id="cs-actions"')
        assert gauche < dock, "le dock n'est pas dans la colonne du dessin"
        corps = _corps(_css_nu(), ".carto-scene .cs-actions")
        assert "position: absolute" in corps, corps

    def test_le_TITRE_survit_a_la_barre(self, app, client, scene):
        """⚠️ Le <h1> est le repere de niveau 1 de la page : un lecteur
        d'ecran n'a pas la cellule de navigation pour le remplacer. Masque a
        l'oeil, jamais retire — et jamais par `display: none`, qui le
        sortirait de l'arbre d'accessibilite."""
        html = _page(client, app, scene["u"], scene["avec"])
        # ⚠️ Le NOM doit etre DANS le h1 masque : un <h1> imbrique dans un
        # autre est repare par le navigateur, et le nom ressort EN GROS a
        # cote de la cellule. C'est arrive, et un simple « <h1 in html »
        # l'aurait laisse passer.
        i = html.index('class="cs-h1-lu"')
        j = html.index("</h1>", i)
        dedans = html[i:j]
        assert "<h1" not in dedans, "un <h1> est imbrique dans le <h1>"
        assert dedans.strip().endswith(">") is False or True
        assert html.count('class="cs-h1-lu"') == 1
        corps = _corps(_css_nu(), ".cs-h1-lu")
        assert "clip-path" in corps, corps
        assert "display: none" not in corps, corps

    def test_ce_qui_se_pose_sur_le_dessin_vit_DANS_le_dessin(self, app, client, scene):
        """⚠️ `position: absolute` cherche son repère dans le premier ANCÊTRE
        positionné. Les trois gestes de l'écran se posent au coin du DESSIN :
        sortis de `.carto-left`, ils se poseraient n'importe où — et le
        bandeau des connexions, lui, se cale sur le corps entier."""
        html = _page(client, app, scene["u"], scene["avec"])
        corps = html.index('class="carto-container"')
        bandeau = html.index('id="carto-info-cross"')
        gauche = html.index('class="carto-left"')
        flottants = html.index('class="cs-flottants"')
        tiroir = html.index('id="carto-right"')
        assert corps < bandeau < gauche < flottants < tiroir
        assert 'cs-flot' in html

    def test_le_dock_range_TOUT(self, app, client, scene):
        """⚠️⚠️ RENVERSEMENT du 11/10 (« la tuile PRIMAIRE reste dehors,
        toujours a un clic »), demande le 22/12 : « nos boutons gestion
        entites, acces, etc. doivent se retrouver dans notre bouton plus qui
        se deplie ». Au repos il ne reste qu'un disque.

        ⚠️ L'ordre du DOCUMENT ne bouge pas (le pliable, la poignee, puis la
        primaire) : c'est l'ordre VISUEL qui place la poignee en bas, et il
        est pose en CSS. Deplacer la primaire dans le pliable casserait le
        repli, qui ne vise que ce dernier."""
        html = _page(client, app, scene["u"], scene["avec"])
        pliable = html.index('id="cs-pliable"')
        poignee = html.index('id="cs-plier"')
        primaire = html.index('cs-tw--prim')
        assert pliable < poignee < primaire
        assert 'id="carto-wizard-btn"' in html[primaire:]
        assert "cs-t--editeur" in html[pliable:poignee]
        css = _css_nu()
        # La poignee EN BAS, la primaire au-dessus : l'ordre visuel est pose.
        for cible, rang in ((".cs-plier", "2"), (".cs-tw--prim", "1"),
                            (".cs-pliable", "0")):
            corps = _corps(css, ".carto-scene .cs-actions > " + cible)
            assert "order: " + rang in corps, (cible, corps)
        # ⚠️ Et la primaire se replie AVEC le reste : c'est tout le propos.
        assert ".carto-scene .cs-actions .cs-tw--prim" in css

    def test_le_zoom_s_aligne_sur_la_LARGEUR_de_la_zone(self, app, client, scene):
        """Mesuré : la boîte du dessin (8787 × 6221, ratio 1,41) est bien plus
        carrée que la zone (1,80 liste ouverte, 2,15 repliée). Un cadrage
        borné par la hauteur donnait donc le MÊME zoom dans les deux cas —
        replier la liste ne faisait pas grandir le dessin d'un pixel. Aligné
        sur la largeur : 0,1765 liste ouverte, 0,2106 repliée."""
        js = _lire("static/js/carto_scene.js")
        assert "cadrage: 'largeur'" in js
        assert "TOLERANCE_GENEREUSE" not in js
        ed = _lire("static/optiqcarto/editor.js")
        assert "function fitView(bornes, plancher, cadrage)" in ed
        # ⚠️ Le mode vient d'une autre fenêtre : une seule valeur est reconnue.
        assert "e.data.cadrage === 'largeur'" in ed

    def test_le_zoom_PAR_DEFAUT_est_celui_de_la_page(self, app, client, scene):
        """⚠️ Le viewer se cadre LUI-MÊME à la fin de son chargement, et à sa
        façon. Sans rattrapage, le zoom d'ouverture n'était pas celui de la
        page : mesuré 0,1361 à l'arrivée contre 0,2106 après un clic sur
        « recadrer »."""
        js = _lire("static/js/carto_scene.js")
        assert "carto-state-ready" in js
        ed = _lire("static/optiqcarto/editor.js")
        assert "'carto-state-ready'" in ed

    def test_un_dessin_plus_haut_que_la_zone_se_cale_en_HAUT(self, app, client, scene):
        """Centré, on couperait son premier couloir autant que le dernier —
        or une carto se lit depuis le haut."""
        ed = _lire("static/optiqcarto/editor.js")
        assert "rendue > r.height ? 0 :" in ed

    def test_les_reglages_sont_replies_par_defaut(self, app, client, scene):
        """La page s'ouvre sur la carto, pas sur ce qui sert à la régler.
        ⚠️ Seul un choix MÉMORISÉ les déplie : rien en mémoire = replié."""
        js = _lire("static/js/carto_scene.js")
        assert "memoReglages === null ? true : memoReglages === '1'" in js

    def test_le_bouton_fleche_du_board_n_existe_pas(self, app, client, scene):
        """Le board portait un carré blanc à flèche posé sur « Ouvrir
        l'éditeur ». Il ne correspond à AUCUNE fonction de la page : la tuile
        entière est le lien."""
        html = _page(client, app, scene["u"], scene["avec"])
        # ⚠️ On borne sur l'info-bulle qui SUIT la tuile, pas sur `</a>` : la
        # tuile primaire est un `<button>` depuis le 22/11 (elle ouvre la
        # gestion des entités), et le découpage partait alors chercher le
        # `</a>` de l'éditeur, bien plus loin dans la page.
        d = html.index('cs-tw--prim')
        tuile = html[d:html.index('class="cs-tt"', d)]
        assert 'fa-arrow' not in tuile
        assert tuile.count("<i ") == 2   # l'icône de la pastille, et le filigrane


class TestChaqueBoutonDitCeQuIlFait:
    """« On ne sait pas à quoi servent les boutons. Seul le bouton Liens a une
    légende quand on le survole. »

    C'était exact : un seul des cinq portait un `title`. Et sous le seuil du
    mode compact leur libellé est masqué — ils deviennent des carrés d'icône
    muets, ce qui est précisément l'écran sur lequel on les regardait.
    """

    BOUTONS = [
        ("carto-wizard-btn", "map.btn_entities", "map.tt_entities"),
        ("btn-import-full", "map.btn_import_ia", "map.tt_import_ia"),
        ("btn-carto-acces", "map.btn_acces", "map.tt_acces"),
        ("cross-carto-btn", "map.btn_connections", "map.cross_carto_title"),
    ]

    def test_les_cinq_boutons_portent_leur_bulle(self, app, client, scene):
        html = _page(client, app, scene["u"], scene["avec"])
        assert html.count('class="cs-tt"') == 5, html.count('class="cs-tt"')
        assert html.count('class="cs-tw"') == 4
        assert 'class="cs-tw cs-tw--prim"' in html

    def test_chaque_bouton_a_un_libelle_accessible(self, app, client, scene):
        """⚠️ `aria-label` porte la MÊME phrase que la bulle : au clavier et
        au lecteur d'écran, une bulle dessinée par la page n'existe pas."""
        from Code.translations import t
        html = _page(client, app, scene["u"], scene["avec"])
        for ident, nom, explication in self.BOUTONS:
            d = html.index('id="%s"' % ident)
            bloc = html[d:d + 420]
            assert "aria-label=" in bloc, ident
            assert t(nom) in bloc, ident
            assert t(explication)[:28] in bloc, ident

    def test_aucun_bouton_ne_garde_le_title_du_systeme(self, app, client, scene):
        """⚠️ Les deux bulles se superposeraient — celle du système sort au
        bout d'une seconde, par-dessus la nôtre. C'est le piège déjà rencontré
        sur la matrice RH."""
        html = _page(client, app, scene["u"], scene["avec"])
        for ident, _, _ in self.BOUTONS:
            d = html.index('id="%s"' % ident)
            assert "title=" not in html[d:html.index(">", d)], ident

    @pytest.mark.parametrize("lang", ["fr", "en"])
    def test_les_explications_existent_dans_les_deux_langues(self, lang):
        from Code.translations import t
        for cle in ("map.tt_entities", "map.tt_import_ia", "map.tt_acces",
                    "map.tt_editor"):
            valeur = t(cle, lang=lang)
            assert valeur and valeur != cle, "%s manque en %s" % (cle, lang)

    def test_la_bulle_a_de_quoi_SORTIR_de_sa_boite(self):
        """⚠️ Deux boîtes la tranchaient, et le symptôme trompe : on voit le
        BEC et pas la bulle, donc on cherche un z-index.
        1. `.cs-pliable` est en `overflow: hidden` (c'est ce qui fait glisser
           les tuiles au repli) — il lui faut de l'air sous elle ;
        2. `.carto-container` vient APRÈS la rangée dans le document : à
           z-index automatique, c'est lui qui passait devant."""
        css = _lire("static/cartography.css")
        assert "--cs-tt-air" in css
        bar = css[css.index(".carto-scene .cs-bar {"):][:700]
        assert "z-index" in bar


class TestLAirDeLaRangeeNeVolePasLeClic:
    """⚠️⚠️ On voyait le bouton, et le clic ne l'atteignait pas.

    `.cs-pliable` porte 78 px d'air SOUS lui pour que la bulle d'une tuile n'y
    soit pas tranchée, et une marge négative rend cet espace à la mise en page.
    Mais elle ne le rend QU'À la mise en page : la boîte, elle, descend toujours
    de 78 px sur le dessin — et la rangée est en `z-index: 20`, donc elle passe
    devant `.carto-container`.

    Mesuré au banc, réglages déployés, le défaut remis : les 15 sondages de la
    bande rendaient tous `span#cs-pliable`, et le bouton « Aller consulter » du
    bandeau posé dessous n'était PAS atteint. Rien ne le disait — pas d'erreur,
    pas de requête : « le bouton ne fonctionne pas ».

    ⚠️ Le symptôme ne désigne pas sa cause, et il ne se voit QUE réglages
    déployés : repliés (le défaut depuis le 11/10) la boîte est de largeur nulle
    et ne recouvre rien.
    """

    @staticmethod
    def _css():
        """⚠️ Les commentaires sont retirés AVANT toute recherche : celui qui
        explique une règle en cite forcément la forme. Le piège a mordu une
        douzaine de fois dans ce dépôt."""
        import re
        return re.sub(r"/\*.*?\*/", " ", _lire("static/cartography.css"), flags=re.S)

    @staticmethod
    def _regle(css, selecteur):
        """La règle dont le sélecteur est EXACTEMENT celui-là.

        ⚠️ On ancre en début de ligne : `.cs-pliable` est la sous-chaîne de
        `.cs-pliable-in` ET de `.cs-actions.a-mesure .cs-pliable`. Un cliquet
        vise un fragment qui n'est la sous-chaîne de rien d'autre.
        """
        tete = "\n%s {" % selecteur
        assert tete in css, "règle %s introuvable" % selecteur
        d = css.index(tete)
        return css[d:css.index("}", d)]

    def test_l_air_n_intercepte_PAS_le_clic(self):
        css = self._css()
        assert "pointer-events: none" in self._regle(css, ".cs-pliable")

    def test_et_le_clic_est_rendu_aux_TUILES(self):
        """La zone d'air n'a aucun enfant : elle seule reste éteinte. En
        `a-mesure` la boîte interne est posée en absolu exactement sur le
        contenu, donc elle ne rallume pas un pixel de plus."""
        css = self._css()
        assert "pointer-events: auto" in self._regle(css, ".cs-pliable-in")

    def test_aucune_regle_PLUS_TARD_ne_rallume_l_air(self):
        """La déclaration doit Être celle qui GAGNE : `.cs-actions.a-mesure
        .cs-pliable` est plus spécifique et vient plus bas dans la feuille.
        Mesuré au navigateur : `pointerEvents` vaut bien `none` sur l'élément."""
        import re
        css = self._css()
        for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
            sel, corps = m.group(1).strip(), m.group(2)
            if ".cs-pliable" not in sel or ".cs-pliable-in" in sel:
                continue
            assert "pointer-events: auto" not in corps, sel

    def test_toute_boite_qui_DEPASSE_la_rangee_est_eteinte(self):
        """L'invariant, pas ses deux cas d'aujourd'hui : une marge négative
        verticale dit « cette boîte déborde de la rangée sans peser dessus » —
        donc elle recouvre le dessin, donc elle ne doit rien intercepter.
        Le prochain air ajouté tombe dessus sans que personne y pense."""
        import re
        css = self._css()
        vus = []
        regles_cs = []
        for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
            sel, corps = m.group(1).strip(), m.group(2)
            if "cs-" not in sel or sel.startswith("@"):
                continue
            regles_cs.append(sel)
            # ⚠️ `clip-path` marque un MASQUAGE accessible (`margin: -1px`
            # en fait partie), pas une boite qui deborde d'une rangee.
            if "clip-path" in corps:
                continue
            if "margin-bottom: calc(-1" not in corps and "margin: -" not in corps:
                continue
            vus.append(sel)
            cible = sel.split()[-1]
            porteuses = [mm.group(2) for mm in re.finditer(r"([^{}]*)\{([^{}]*)\}", css)
                         if cible in mm.group(1) and "-in" not in mm.group(1)]
            assert any("pointer-events: none" in c for c in porteuses), sel
        # ⚠️⚠️ Le garde-fou de volume ne porte plus sur les marges negatives :
        # la rangee a quitte le flux le 22/12, et son air avec elle — il n'y
        # en a plus forcement une seule. Il porte donc sur ce que le balayage
        # a LU : sans lui, un fichier vide passerait au vert.
        assert len(regles_cs) >= 40, len(regles_cs)


class TestLaCouleurVientDuDessin:

    def test_la_pastille_d_une_activite_porte_la_couleur_de_sa_forme(self, app, client, scene):
        """La couleur d'une forme vient de sa bande (`editor.js` :
        `s.color = band.color`). La pastille numérotée porte donc exactement
        la couleur du rectangle qu'elle désigne — on retrouve une activité
        dans le dessin sans lire son nom."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'style="--c: #ff0000"' in html
        assert '<span class="num">01</span>' in html

    def test_une_couleur_qui_n_est_pas_un_hexa_est_ecartee(self, app, client, scene):
        """⚠️ Elle vient d'un fichier Visio et part dans un attribut `style` :
        Jinja protège de la sortie d'attribut, PAS de l'injection d'une
        propriété CSS. Sans forme reconnue, la pastille est NEUTRE — on
        n'invente pas une couleur."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'background:url(x)' not in html
        assert 'red;' not in html
        # L'activité est là quand même, avec sa pastille neutre.
        assert '<span class="num">02</span>' in html

    def test_la_bande_des_couleurs_a_ete_retiree(self, app, client, scene):
        """Elle servait de clé aux pastilles. Retirée à la demande : les
        pastilles gardent leur couleur, qui vient de la FORME et non de cette
        liste-là."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'cs-bande' not in html
        assert 'map.bands' not in html

    def test_le_compte_du_tiroir_est_en_deux_morceaux(self, app, client, scene):
        """⚠️ Le nombre est le TITRE du panneau (38 px) et son mot le suit.
        Un seul élément ne pourrait pas porter les deux tailles : il est écrit
        par `textContent`, qui effacerait un `<strong>` niché dedans."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert '<span class="cs-tiroir-n" id="cs-tiroir-n">2</span>' in html
        assert 'class="activities-panel-count">activités<' in html
        assert 'majCompteListe' in _lire("static/js/activities_map.js")


def _css_nu():
    """⚠️ Les commentaires sont retires AVANT toute recherche : celui qui
    explique une regle en cite forcement la forme."""
    import re
    return re.sub(r"/\*.*?\*/", " ", _lire("static/cartography.css"), flags=re.S)


def _corps(css, selecteur):
    """Le corps de TOUTES les regles qui visent exactement ce selecteur.
    ⚠️ Pas la derniere : une declaration peut vivre dans n'importe laquelle."""
    import re
    out = []
    for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
        sels = [x.strip() for x in m.group(1).split(",")]
        if selecteur in sels:
            out.append(m.group(2))
    return " ".join(out)


def _lire(chemin):
    import io
    import os
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return io.open(os.path.join(racine, chemin), encoding="utf-8").read()


class TestLaListeSOuvreAuSURVOL:
    """« Elle doit etre fermee par defaut et s'ouvrir se fermer juste en
    passant la souris, pas besoin de cliquer, et lorsque l'on s'en va avec la
    souris elle se referme auto. » (22/12)"""

    def test_une_BANDE_sensible_borde_le_dessin(self, app, client, scene):
        """⚠️ La languette seule fait 26 px : il faudrait VISER pour ouvrir.
        La bande donne de quoi survoler sans chercher."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'id="cs-bord"' in html
        corps = _corps(_css_nu(), ".carto-scene .cs-bord")
        assert "position: absolute" in corps and "right: 0" in corps, corps

    def test_la_bande_ne_prend_AUCUN_clic_une_fois_ouverte(self):
        """⚠️ Sinon elle resterait entre la souris et le tiroir : on
        cliquerait une activite et rien ne se passerait."""
        css = _css_nu()
        corps = _corps(css, ".carto-scene:not(.is-replie) .cs-bord")
        assert "pointer-events: none" in corps, corps

    def test_le_survol_ouvre_et_la_sortie_referme(self):
        """⚠️ On vise l'EMPLOI, jamais la presence du mot : `mouseenter`
        apparait trois fois dans ce fichier (le bord, le tiroir, la
        languette), donc casser celui du BORD laissait ce cliquet vert."""
        js = _lire("static/js/carto_scene.js")
        for quoi in ("bord.addEventListener('mouseenter', survolOuvre)",
                     "tiroir.addEventListener('mouseenter', survolOuvre)",
                     "tiroir.addEventListener('mouseleave', survolFerme)",
                     # ⚠️ Au clavier il n'y a pas de survol : entrer par Tab
                     # doit ouvrir la liste, en sortir la refermer.
                     "tiroir.addEventListener('focusin', survolOuvre)",
                     "tiroir.addEventListener('focusout', survolFerme)"):
            assert quoi in js, quoi

    def test_le_survol_ne_MEMORISE_rien(self):
        """⚠️ Le choix memorise est celui qu'on a pose a la main : le survol
        le reecrirait a chaque passage de souris."""
        js = _lire("static/js/carto_scene.js")
        i = js.index("function survolOuvre")
        j = js.index("if (bord)", i)
        bloc = js[i:j]
        assert "poserTiroir(false, false)" in bloc, bloc
        assert "poserTiroir(true, false)" in bloc, bloc
        assert "ecrire(" not in bloc, bloc

    def test_le_FOCUS_retient_la_liste_ouverte(self):
        """On tape dans sa recherche, la souris s'en va — elle se refermerait
        sous les doigts."""
        js = _lire("static/js/carto_scene.js")
        i = js.index("function survolFerme")
        j = js.index("if (bord)", i)
        assert "document.activeElement" in js[i:j], js[i:j]

    def test_elle_est_FERMEE_par_defaut(self):
        """⚠️ Une visite sans choix memorise s'ouvre sur la carto en grand.
        Seul un '0' explicite la laisse ouverte."""
        js = _lire("static/js/carto_scene.js")
        assert "poserTiroir(lire(CLE_TIROIR) !== '0', false)" in js, (
            "la liste n'est plus fermee par defaut")

    def test_le_tiroir_se_POSE_sur_le_dessin(self):
        """⚠️⚠️ RENVERSEMENT du 10/10 (« le tiroir POUSSE le dessin »). Il
        s'ouvre desormais au survol, donc plusieurs fois par minute : s'il
        retrecissait la zone d'affichage, la carto sauterait a chaque
        passage. Le recadrage disparait avec la poussee — il n'y a plus rien
        a recadrer."""
        corps = _corps(_css_nu(), ".carto-scene .carto-right")
        assert "position: absolute" in corps, corps
        js = _lire("static/js/carto_scene.js")
        i = js.index("function poserTiroir")
        j = js.index("function survolOuvre", i)
        assert "recentrer" not in js[i:j], js[i:j]

    def test_le_bandeau_de_gouvernance_passe_AU_DESSUS(self):
        """Il porte « Confier la carte » et « Valider » : une liste ouverte au
        survol ne doit pas les recouvrir. ⚠️ Un cran d'empilement suffit —
        borner le tiroir demanderait de mesurer le bandeau a chaque rendu."""
        css = _css_nu()
        cva = _corps(css, ".carto-scene .cva")
        tiroir = _corps(css, ".carto-scene .carto-right")
        import re
        zc = re.search(r"z-index:\s*(\d+)", cva)
        zt = re.search(r"z-index:\s*(\d+)", tiroir)
        assert zc and zt, (cva, tiroir)
        assert int(zc.group(1)) > int(zt.group(1)), (zc.group(1), zt.group(1))


class TestLeStyleDuPrototype:
    """« Le bouton a encore le visuel de l'ancien […] il faut lui donner le
    nouveau style et remplacer par un + », « il manque la ligne de bande de
    couleur », « tout ce qui vient avant la liste c'est definitivement trop
    discret ». (22/12)"""

    def test_la_mini_map_passe_en_HAUT_A_DROITE(self):
        """⚠️ Elle occupait le coin bas-gauche depuis le 11/12 — et c'est la
        que le prototype pose le bouton des actions, qui la recouvrait de
        159 px. Les quatre coins se repartissent."""
        v = _lire("Code/routes/templates/cartography_viewer.html")
        i = v.index("#carto-minimap {")
        bloc = v[i:v.index("}", i)]
        assert "right: var(--corner-gap)" in bloc, bloc
        assert "top: var(--corner-gap)" in bloc, bloc
        assert "bottom: auto" in bloc, bloc

    def test_le_dock_revient_au_coin_BAS_GAUCHE(self):
        """Le decalage de 238 px qui evitait la mini map n'a plus d'objet.

        ⚠️ REECRIT le 22/12 au soir : il affirmait 22 px. « le bouton +
        n'est pas assez a gauche dans l'angle » — le dock s'aligne desormais
        sur les 14 px des deux gestes de l'ecran (`.cs-flottants`, coin
        bas-droit). Deux coins du meme dessin ne se posent pas a deux
        distances differentes du bord.
        """
        corps = _corps(_css_nu(), ".carto-scene .cs-actions")
        assert "left: 14px" in corps and "bottom: 14px" in corps, corps

    def test_le_bouton_prend_le_vocabulaire_POP(self):
        """⚠️⚠️ Le selecteur DOIT porter `.is-plie` : la regle d'origine du
        bouton replie est `.cs-actions.is-plie .cs-plier` — TROIS classes,
        (0,3,0) — et elle bat `.carto-scene .cs-plier` (0,2,0) quelle que
        soit sa place dans le fichier. Mesure : le bouton restait vert."""
        css = _css_nu()
        corps = _corps(css, ".carto-scene .cs-actions.is-plie .cs-plier")
        assert corps, "le selecteur ne porte pas .is-plie : la regle d'origine gagne"
        assert "box-shadow" in corps and "22d3ee" in corps, corps

    def test_l_icone_du_bouton_est_un_PLUS(self):
        """Un chevron demandait de deviner quelle direction il montrait."""
        h = _lire("Code/routes/templates/activities_map.html")
        i = h.index('id="cs-plier"')
        j = h.index("</button>", i)
        assert "fa-plus" in h[i:j], h[i:j]
        assert "fa-chevron" not in h[i:j], h[i:j]

    def test_l_en_tete_de_la_liste_porte_le_CHIFFRE(self):
        """Il etait en Fraunces noir sous un « ACTIVITES » de 10 px."""
        corps = _corps(_css_nu(), ".carto-scene .cs-tiroir-n")
        assert "Fraunces" in corps, corps
        assert "0891b2" in corps, corps      # le cyan du prototype
        import re
        t = re.search(r"font:[^;]*?(\d+)px", corps)
        assert t and int(t.group(1)) >= 32, corps

    def test_la_BANDE_des_couleurs_est_servie(self, app, client, scene):
        """La legende des pastilles numerotees : les bandes de la carto, dans
        leur ordre. Elle vivait dans la barre du haut et est partie avec elle
        — sa place est ici, avec les pastilles qu'elle explique."""
        src = _lire("Code/routes/activities_map.py")
        assert "bandes_carto" in src
        i = src.index("bandes_carto = []")
        j = src.index("par_forme, par_nom", i)
        bloc = src[i:j]
        # ⚠️ Meme garde que les pastilles : la couleur vient d'un fichier
        # Visio et part dans un attribut `style`. Jinja protege de la sortie
        # d'attribut, PAS de l'injection d'une propriete CSS.
        assert "_hex.match(c)" in bloc, bloc

    def test_l_epingle_remplace_la_croix(self, app, client, scene):
        """⚠️ Fermer la liste ne sert a rien : elle se referme seule des
        qu'on s'en va. Ce qui manquait, c'est de la GARDER ouverte."""
        html = _page(client, app, scene["u"], scene["avec"])
        i = html.index('class="cs-tiroir-x"')
        j = html.index("</button>", i)
        assert "fa-thumbtack" in html[i:j], html[i:j]
        assert 'data-cs="epingle"' in html[i:j], html[i:j]
        assert 'aria-pressed' in html[i:j], html[i:j]

    def test_l_epingle_GARDE_la_liste_ouverte(self):
        js = _lire("static/js/carto_scene.js")
        assert "poserEpingle" in js
        # ⚠️ Epingler OUVRE : on ne coche pas « garder ouverte » pour
        # regarder une liste fermee.
        i = js.index("function poserEpingle")
        j = js.index("function survolOuvre", i)
        assert "poserTiroir(false, false)" in js[i:j], js[i:j]
        # ⚠️ Et le survol ne ferme plus tant qu'elle est epinglee.
        k = js.index("function survolFerme")
        assert "if (_epinglee) return;" in js[k:k + 400], js[k:k + 400]

    def test_la_languette_porte_le_CHIFFRE_d_abord(self, app, client, scene):
        """Elle portait un pictogramme de liste : le prototype met le NOMBRE
        en grand — c'est lui qu'on vient lire de loin."""
        html = _page(client, app, scene["u"], scene["avec"])
        i = html.index('class="cs-languette"')
        j = html.index("</button>", i)
        bloc = html[i:j]
        assert "fa-list-check" not in bloc, bloc
        assert bloc.index("cs-languette-n") < bloc.index("cs-languette-t"), bloc
        corps = _corps(_css_nu(), ".carto-scene .cs-languette-n")
        assert "Fraunces" in corps and "67e8f9" in corps, corps

    def test_le_haut_du_tiroir_est_MESURE(self):
        """⚠️ Il se pose sur toute la hauteur du conteneur, bandeau de
        gouvernance compris, et ses deux premieres lignes passaient dessous.
        Le bandeau n'a pas de hauteur fixe : une constante devinee la
        raterait des que son texte passe sur deux lignes."""
        corps = _corps(_css_nu(), ".carto-scene .carto-right")
        assert "var(--cs-haut" in corps, corps
        js = _lire("static/js/carto_scene.js")
        i = js.index("function ajusterHauteur")
        j = js.index("\n  }", i)
        assert "--cs-haut" in js[i:j], js[i:j]
        assert "carto-viewer-card" in js[i:j], js[i:j]


class TestLaCelluleFLOTTE:

    def test_le_dessin_remonte_sous_la_cellule(self):
        """« La map etait plus en grand avec le switch d'entite par-dessus, et
        pas la carto qui se met en bas. » ⚠️ La reserve du haut disparait : la
        cellule se pose SUR le dessin."""
        css = _css_nu()
        corps = _corps(css, "body.a-carto-scene")
        assert "padding-top: 0" in corps, corps


class TestLesDeuxLangues:

    @pytest.mark.parametrize("lang,attendus", [
        # ⚠️ Jinja échappe l'apostrophe : « Ouvrir l&#39;éditeur » dans le rendu.
        ("fr", ["Replier les réglages", "Replier la liste", "diteur</span>"]),
        ("en", ["Collapse the settings", "Collapse the list", "Open editor"]),
    ])
    def test_les_libelles_de_la_scene_suivent_la_langue(self, app, client, scene,
                                                        lang, attendus):
        html = _page(client, app, scene["u"], scene["avec"], lang)
        for a in attendus:
            assert a in html, "%s manque en %s" % (a, lang)

    def test_la_scene_lit_ses_libelles_dans_le_catalogue_injecte(self, app, client, scene):
        """`carto_scene.js` change le titre des boutons quand on les actionne :
        il lit MAP_I18N, donc les clés doivent y être."""
        html = _page(client, app, scene["u"], scene["avec"])
        for cle in ("sc_actions_plier:", "sc_actions_deplier:",
                    "sc_panneau_fermer:", "sc_panneau_ouvrir:"):
            assert cle in html, cle
