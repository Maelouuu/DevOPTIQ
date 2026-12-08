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
        assert html.count(">T94 Avec carto<") == 1
        assert html.count("T94 Avec carto") == 2   # le texte, et son title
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

    def test_une_seule_porte_pour_ouvrir_la_liste_et_une_pour_la_fermer(self, app, client, scene):
        """Il y en avait TROIS : la languette, le chevron du tiroir, et un
        bouton « afficher la liste » au coin du dessin. Le troisième ne
        servait à rien — on l'a retiré, et le coin du dessin ne porte plus
        que l'aide et le recadrage."""
        html = _page(client, app, scene["u"], scene["avec"])
        assert 'id="cs-panneau"' not in html
        d = html.index('class="cs-flottants"')
        bloc = html[d:html.index("</div>", d)]
        assert bloc.count("<button") == 2, bloc.count("<button")
        assert 'data-cs="fit"' in bloc
        assert 'data-cs="panneau"' not in bloc
        # Les deux vraies portes, elles, sont toujours là.
        assert 'class="cs-tiroir-x" data-cs="panneau"' in html
        assert 'class="cs-languette" data-cs="panneau"' in html

    def test_le_repli_a_de_quoi_GLISSER(self, app, client, scene):
        """⚠️ `display: none` ne s'anime pas : le repli était instantané,
        donc brut. Il faut un conteneur INTERNE dont la largeur ne bouge pas
        pour que les tuiles glissent au lieu de s'écraser."""
        html = _page(client, app, scene["u"], scene["avec"])
        d = html.index('id="cs-pliable"')
        assert 'class="cs-pliable-in"' in html[d:d + 400]
        js = _lire("static/js/carto_scene.js")
        assert "mesurerPliable" in js
        assert "--cs-pliable-w" in js
        # La mesure se refait quand la police arrive : elle change les largeurs.
        assert "document.fonts" in js

    def test_la_rangee_du_haut_est_dans_le_FLUX(self, app, client, scene):
        """⚠️ Renversement de la passe précédente, et il est voulu : la barre
        FLOTTAIT sur le dessin, elle redevient une rangée au-dessus de lui.
        C'est ce que montre le board, et c'est ce qui rend le tiroir capable
        de POUSSER le dessin au lieu de le recouvrir."""
        html = _page(client, app, scene["u"], scene["avec"])
        barre = html.index('class="cs-bar"')
        corps = html.index('class="carto-container"')
        gauche = html.index('class="carto-left"')
        assert barre < corps < gauche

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

    def test_le_repli_n_emporte_que_les_reglages(self, app, client, scene):
        """« Les boutons prennent trop de place » : les tuiles de réglage se
        rangent derrière un chevron. Mais la tuile PRIMAIRE et le recadrage
        restent DEHORS, toujours à un clic — l'une après la poignée de repli,
        l'autre carrément au coin du dessin.

        ⚠️ C'est « Gérer les entités » qui occupe cette place depuis le
        22/11, et plus « Ouvrir l'éditeur » : sans carto du tout, c'était la
        SEULE chose utile de la page, et elle était rangée derrière un chevron
        replié par défaut. Le cliquet garde la PLACE, pas son occupant."""
        html = _page(client, app, scene["u"], scene["avec"])
        pliable = html.index('id="cs-pliable"')
        poignee = html.index('id="cs-plier"')
        primaire = html.index('cs-tw--prim')
        flottants = html.index('class="cs-flottants"')
        assert pliable < poignee < primaire < flottants
        # Et c'est bien la gestion des entités qui est dehors, l'éditeur
        # dedans — l'inverse de ce qui était livré jusqu'au 22/11.
        assert 'id="carto-wizard-btn"' in html[primaire:flottants]
        assert "cs-t--editeur" in html[pliable:poignee]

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
        for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", css):
            sel, corps = m.group(1).strip(), m.group(2)
            if "cs-" not in sel or sel.startswith("@"):
                continue
            if "margin-bottom: calc(-1" not in corps and "margin: -" not in corps:
                continue
            vus.append(sel)
            cible = sel.split()[-1]
            porteuses = [mm.group(2) for mm in re.finditer(r"([^{}]*)\{([^{}]*)\}", css)
                         if cible in mm.group(1) and "-in" not in mm.group(1)]
            assert any("pointer-events: none" in c for c in porteuses), sel
        # ⚠️ Garde-fou de volume : sans lui, un balayage qui ne lit plus rien
        # passerait au vert en ne vérifiant RIEN.
        assert len(vus) >= 2, vus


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


def _lire(chemin):
    import io
    import os
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return io.open(os.path.join(racine, chemin), encoding="utf-8").read()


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
