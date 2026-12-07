# -*- coding: utf-8 -*-
"""Les neuf points relevés à l'usage le 06/12/2026.

⚠️ Les contrôles qui lisent un FICHIER le résolvent d'abord : `Code/**.py`
n'existe pas dans l'arbre d'image (bytecode-only). Ceux-là sautent ; ceux qui
lisent `static/`, les gabarits ou qui appellent une route tournent partout.
"""
import io
import json
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lire(rel):
    p = os.path.join(RACINE, rel)
    if not os.path.exists(p):
        pytest.skip("absent de cet arbre : %s" % rel)
    return io.open(p, encoding="utf-8").read()


def sans_commentaires_js(src):
    """⚠️ Le contrôle lit AUSSI les commentaires — c'est le piège qui mord le
    plus souvent dans ce dépôt : un commentaire qui explique une règle en cite
    forcément la forme."""
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", " ", src)


def corps_js(src, nom):
    """Le corps d'une fonction JS, borné sur SA propre accolade.

    ⚠️ Découper entre deux noms de fonction casse dès que la voisine part —
    et elle est partie trois fois cette semaine.
    """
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


def sans_commentaires_css(src):
    return re.sub(r"/\*.*?\*/", " ", src, flags=re.S)


def sans_commentaires_py(src):
    """⚠️ Même piège côté Python, et il a mordu ici : le commentaire qui
    EXPLIQUE pourquoi on n'assemble pas une clé en cite forcément une."""
    return re.sub(r"(?m)^\s*#.*$", " ", src)


def regles(css, selecteur):
    """TOUTES les règles qui visent ce sélecteur, pas seulement la dernière :
    une déclaration peut vivre dans n'importe laquelle (le repli étroit, par
    exemple), et lire « la » règle accuse souvent celle qui ne décide rien."""
    css = sans_commentaires_css(css)
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sels = [s.strip() for s in m.group(1).split(",")]
        if selecteur in sels:
            out.append(m.group(2))
    return out


def declare(css, selecteur, prop):
    for corps in regles(css, selecteur):
        for ligne in corps.split(";"):
            if ligne.strip().startswith(prop + ":"):
                return ligne.split(":", 1)[1].strip()
    return None


# ══════════════════════════════════════════════════════════════════════
#  1 · LA CELLULE D'IDENTITÉ DIT QUI VOUS ÊTES
# ══════════════════════════════════════════════════════════════════════
class TestLaCelluleDitQuiVousEtes:

    def test_la_bulle_porte_les_trois_faits(self):
        h = lire("Code/routes/templates/header_buttons.html")
        assert "nav-moi-bulle" in h
        # ⚠️ On lit la BULLE, pas le gabarit : `palier_nom` et le compte de
        # rôles paraissent aussi dans l'`aria-label` — chercher le nom dans
        # tout le fichier laissait le cas vert, la bulle vidée.
        bulle = h[h.index('class="nav-moi-bulle"'):h.index("</span>\n    </span>")]
        assert "compte.nom" in bulle, "le nom complet manque"
        assert "compte.palier_nom" in bulle, "le palier manque"
        assert "compte.n_roles" in bulle or "n_r_1" in bulle, "le compte de rôles manque"

    def test_elle_est_DESSINEE_jamais_un_attribut_title(self):
        """⚠️ L'info-bulle du système sort une seconde plus tard, sans mise en
        forme, et ne se voit jamais au clavier. Les deux cohabitant, elle se
        poserait PAR-DESSUS la nôtre (le piège déjà payé sur la matrice RH)."""
        h = lire("Code/routes/templates/header_buttons.html")
        bloc = h[h.index('class="nav-moi-id"'):h.index("nav-moi-carto")]
        assert "title=" not in bloc, "un title du système cohabite avec la bulle"
        assert "aria-label=" in bloc, "rien ne reste pour un lecteur d'écran"

    def test_elle_ne_vole_pas_le_clic_du_bouton_voisin(self):
        css = lire("static/cardnav.css")
        assert declare(css, ".nav-moi-bulle", "pointer-events") == "none"

    def test_le_compte_de_roles_est_un_COUNT_jamais_une_liste(self):
        """⚠️ Cette cellule est rendue à CHAQUE page : charger les rôles pour
        en compter trois coûterait un aller de plus sur toutes les pages."""
        a = lire("Code/app.py")
        bloc = a[a.index("def _identite"):a.index("def _propose_activites")]
        assert "func.count(UserRole.role_id)" in bloc
        assert ".all()" not in bloc.split("n_roles")[0].rsplit("UserRole", 1)[-1]

    def test_le_palier_ne_s_ASSEMBLE_pas(self):
        """⚠️ Une clé construite échappe au contrôle de couverture, et le jour
        où un palier s'ajoute sa phrase s'afficherait en clair."""
        a = sans_commentaires_py(lire("Code/app.py"))
        bloc = a[a.index("def _identite"):a.index("def _propose_activites")]
        assert "'account.status_' +" not in bloc
        for cle in ("account.status_user", "account.status_champion",
                    "account.status_coordinator", "account.status_admin"):
            assert "'%s'" % cle in bloc, "%s n'est pas écrite en toutes lettres" % cle

    def test_les_deux_formes_du_compte_existent_dans_les_deux_langues(self):
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            for cle in ("nav.me_role_1", "nav.me_role_n"):
                assert TRANSLATIONS[lang].get(cle), "%s manque en %s" % (cle, lang)


# ══════════════════════════════════════════════════════════════════════
#  2 · LES HACHURES RESSORTENT EN MODE CONNEXIONS
# ══════════════════════════════════════════════════════════════════════
class TestLesHachuresRessortent:

    def test_la_hachure_a_DEUX_forces(self):
        """⚠️ `_cxApply` pose bien `s.color = bleu`, mais une forme extco est
        peinte par sa HACHURE — pastel, traits à 0,65 d'opacité. Posée à côté
        du gris d'un mode Connexions, elle ne ressortait pas."""
        js = sans_commentaires_js(lire("static/optiqcarto/editor.js"))
        assert "function ensureHatchPattern(vividHex, fort)" in js
        bloc = js[js.index("function ensureHatchPattern"):]
        bloc = bloc[:bloc.index("\n}")]
        assert "fort ? '#ffffff'" in bloc, "le fond fort n'est pas franc"
        assert "fort ? '1' : '0.65'" in bloc, "l'opacité ne suit pas la force"

    def test_l_id_du_motif_DIFFERE_selon_la_force(self):
        """Sans ça le premier motif créé serait réemployé pour l'autre force :
        une seule hachure pour les deux, et le mode Connexions ne changerait
        rien du tout."""
        js = sans_commentaires_js(lire("static/optiqcarto/editor.js"))
        bloc = js[js.index("function ensureHatchPattern"):]
        bloc = bloc[:bloc.index("\n}")]
        assert "(fort ? 'hatch_f_' : 'hatch_')" in bloc or "fort ? 'f_' : ''" in bloc

    def test_le_rendu_CHOISIT_la_force(self):
        js = sans_commentaires_js(lire("static/optiqcarto/editor.js"))
        assert "ensureHatchPattern(s.color, _cxVue)" in js
        assert "_cxActive && (_cxMatchedIds.has(String(s.id))" in js


# ══════════════════════════════════════════════════════════════════════
#  3 · LE BOUTON QUI NE PEUT PAS SERVIR EST GRIS
# ══════════════════════════════════════════════════════════════════════
class TestLeBoutonEteintEstGris:

    def test_il_est_GRIS_pas_un_peu_moins_vif(self):
        """`saturate(.35)` laissait le vert de « Soumettre » reconnaissable :
        on lisait le geste qu'on vient faire, et il ne répondait pas."""
        css = lire("static/cartography.css")
        f = declare(css, ".cva-b:disabled", "filter")
        assert f and "grayscale" in f, "le bouton éteint garde sa couleur : %r" % f

    def test_le_survol_ne_le_rallume_pas(self):
        """⚠️ Sans cette règle, `.cva-b:hover` et `.cva-b--vert:hover`
        relâchaient la couleur au passage du pointeur."""
        css = sans_commentaires_css(lire("static/cartography.css"))
        assert ".cva-b:disabled:hover" in css


# ══════════════════════════════════════════════════════════════════════
#  4 · ON DIT « CHAMPION », PLUS « DESSINATEUR »
# ══════════════════════════════════════════════════════════════════════
class TestOnDitChampion:

    def test_le_bandeau_parle_de_champion(self):
        from Code.translations import TRANSLATIONS
        fr = TRANSLATIONS["fr"]
        assert "champion" in fr["carte.b_confier_t"].lower()
        assert "dessinateur" not in fr["carte.b_confier_t"].lower()

    def test_plus_aucun_libelle_VISIBLE_ne_dit_dessinateur(self):
        """⚠️ Les deux clés qui s'affichent. `carte.err_pas_dessinateur` parle
        de « dessiner une carte », ce qui reste juste, et le NOM d'une clé
        n'est pas un affichage."""
        from Code.translations import TRANSLATIONS
        for cle in ("carte.b_confier_t", "carte.err_sans_personne"):
            assert "dessinateur" not in TRANSLATIONS["fr"][cle].lower(), cle


# ══════════════════════════════════════════════════════════════════════
#  5 · LES BULLES DE LA BARRE NE SONT PLUS COUPÉES
# ══════════════════════════════════════════════════════════════════════
class TestLesBullesNeSontPlusCoupees:

    def test_la_decoupe_ne_vaut_plus_AU_REPOS(self):
        """⚠️ L'air donné en bas (`--cs-tt-air`) ne réglait que la verticale :
        une bulle de 250 px centrée sur une tuile de ~102 en débordait de
        ~74 de chaque côté, et sortait tranchée à gauche comme à droite."""
        css = lire("static/cartography.css")
        assert declare(css, ".cs-pliable", "overflow") == "visible"

    def test_elle_vaut_repliee_ET_pendant_le_glissement(self):
        """Les deux seuls moments où elle sert : à largeur nulle, et pendant
        les 420 ms du mouvement — sans elle les tuiles déborderaient de la
        boîte qui s'élargit."""
        css = sans_commentaires_css(lire("static/cartography.css"))
        assert ".cs-actions.is-plie .cs-pliable" in css
        assert ".cs-actions.cs-glisse .cs-pliable" in css

    def test_le_script_pose_la_classe_sur_un_vrai_clic_SEULEMENT(self):
        """Au chargement il n'y a pas de transition à couvrir, et la poser là
        couperait les bulles pour rien."""
        js = sans_commentaires_js(lire("static/js/carto_scene.js"))
        bloc = js[js.index("function poserReglages"):]
        bloc = bloc[:bloc.index("\n  }")]
        assert "cs-glisse" in bloc
        assert bloc.index("if (memoriser)") < bloc.index("cs-glisse")


# ══════════════════════════════════════════════════════════════════════
#  6 · L'ACCÈS PAR PERSONNE, ET IL L'EMPORTE
# ══════════════════════════════════════════════════════════════════════
class TestLAccesParPersonne:

    def test_la_matrice_porte_les_personnes(self, auth_client):
        r = auth_client.get("/cartography/api/access/matrice")
        assert r.status_code == 200
        d = r.get_json()
        assert "personnes" in d, "la matrice ne porte pas les personnes"
        assert isinstance(d["personnes"], list)

    def test_chaque_personne_porte_son_adresse(self, auth_client):
        """Deux « Martin » ne se distinguent que par elle."""
        d = auth_client.get("/cartography/api/access/matrice").get_json()
        if not d.get("personnes"):
            pytest.skip("aucun compte lisible dans ce décor")
        assert "sous" in d["personnes"][0]

    def test_la_section_vient_EN_PREMIER(self):
        """La position dit la priorité : `can_read` rend la main dès qu'un
        compte est nommé, AVANT de regarder son palier et ses rôles."""
        js = sans_commentaires_js(lire("static/js/carto_acces.js"))
        bloc = js[js.index("<table class=\"cacc-table\">"):]
        bloc = bloc[:bloc.index("</table>")]
        assert bloc.index("cacc-grp--personnes") < bloc.index("cacc-grp--statuts")
        assert bloc.index("cacc-grp--statuts") < bloc.index("cacc-grp--roles")

    def test_la_REGLE_est_ecrite_la_ou_l_on_coche(self):
        js = sans_commentaires_js(lire("static/js/carto_acces.js"))
        assert "L('pers_regle')" in js, "la règle de priorité n'est dite nulle part"
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            assert TRANSLATIONS[lang].get("map.acces_pers_regle")

    def test_une_case_cochee_OUVRE_vraiment(self, auth_client, app):
        """⚠️ Le bout en bout : la case écrit `EntityUserAccess`, et
        `can_read` rend alors la main AVANT le palier et les rôles."""
        from Code.extensions import db
        from Code.models.models import Entity, EntityUserAccess, User
        d = auth_client.get("/cartography/api/access/matrice").get_json()
        if not d.get("cartos") or not d.get("personnes"):
            pytest.skip("décor sans carto réglable")
        eid, uid = d["cartos"][0]["id"], d["personnes"][0]["id"]
        with app.app_context():
            avant = EntityUserAccess.query.filter_by(entity_id=eid, user_id=uid).first()
            deja = avant is not None
        r = auth_client.post("/cartography/api/access/matrice",
                             json={"cases_personne": [
                                 {"entity_id": eid, "user_id": uid, "on": True}]})
        assert r.status_code == 200
        try:
            with app.app_context():
                assert EntityUserAccess.query.filter_by(
                    entity_id=eid, user_id=uid).first() is not None
                from Code.carto_access import can_read
                e = db.session.get(Entity, eid)
                u = db.session.get(User, uid)
                assert can_read(e, u), "nommé et pourtant refusé"
        finally:
            if not deja:
                auth_client.post("/cartography/api/access/matrice",
                                 json={"cases_personne": [
                                     {"entity_id": eid, "user_id": uid, "on": False}]})

    def test_nommer_ne_rend_PAS_la_carto_commune(self, auth_client, app):
        """⚠️ Contrairement à cocher un rôle : l'accès nommé ouvre une carto
        PRIVÉE aussi, et c'est tout son intérêt — pendant la création elle ne
        l'est pas encore, et c'est pourtant là qu'un champion la dessine."""
        src = lire("Code/routes/carto_sharing.py")
        bloc = src[src.index("cases_pers[:2000]"):src.index("from Code.carto_access import set_statut")]
        assert "is_shared" not in bloc


# ══════════════════════════════════════════════════════════════════════
#  7 · LA PAGE PARTAGE N'EXISTE PLUS
# ══════════════════════════════════════════════════════════════════════
class TestLaPagePartageEstPartie:

    def test_la_page_ne_repond_plus(self, auth_client):
        assert auth_client.get("/share/").status_code == 404

    @pytest.mark.parametrize("f", [
        "Code/routes/templates/share.html",
        "static/js/share.js",
        "static/share.css",
    ])
    def test_ses_fichiers_sont_partis(self, f):
        assert not os.path.exists(os.path.join(RACINE, f)), f

    def test_le_bouton_violet_est_parti(self):
        """Il menait à la page Partage : tout le réglage de l'accès vit
        maintenant dans la fenêtre « Accès » de la barre du haut, qui le
        montre pour TOUTES les cartos à la fois."""
        g = lire("Code/routes/templates/activities_map.html")
        assert "wizard-share-btn" not in g
        js = sans_commentaires_js(lire("static/js/activities_map.js"))
        assert "wizard-share-btn" not in js
        # ⚠️ On vise la PAGE, pas la chaîne « /share/ » : elle est la
        # sous-chaîne de `/activities/api/entities/<id>/share/candidates`, une
        # route d'API du dépôt de copie qui reste parfaitement vivante.
        assert "/share/?entity_id" not in js
        assert '"/share/"' not in js

    def test_la_cle_part_avec_son_seul_lecteur(self):
        """⚠️ Une clé qu'on retire SANS retirer son lecteur s'affiche telle
        quelle à l'écran, sans rien lever ; l'inverse ne laisse rien."""
        from Code.translations import TRANSLATIONS
        assert "map.entity_btn_share" not in TRANSLATIONS["fr"]
        assert "map.entity_btn_share" not in TRANSLATIONS["en"]

    def test_le_bouton_COPIE_reste(self):
        """Déposer une copie est autre chose : le destinataire repart avec SA
        carto, qui ne reçoit plus rien. C'est une action sur l'entité."""
        g = lire("Code/routes/templates/activities_map.html")
        assert "wizard-copy-btn" in g


# ══════════════════════════════════════════════════════════════════════
#  8 · CE QUE LA FEUILLE APPORTE EN PLUS DES TÂCHES
# ══════════════════════════════════════════════════════════════════════
class TestCeQueLaFeuilleApporte:

    def test_le_serveur_compte_des_DISTINCTS(self):
        """« 185 outils » pour 185 lignes qui en citent trois ne dirait rien
        de ce qui sera créé."""
        from Code.routes.import_hub import _apporte
        lignes = [
            {"activite": "Chiffrer", "garant": "Acheteur", "outils": "SAP, Excel",
             "competences": "Négociation"},
            {"activite": "Chiffrer", "garant": "Acheteur", "outils": "SAP",
             "realisateur": "Technicien", "competences": "Négociation, Lecture de plan"},
        ]
        a = _apporte(lignes)
        assert a["activites"] == 1, a
        assert a["outils"] == 2, a
        assert a["competences"] == 2, a
        assert a["garants"] == 1 and a["roles"] == 2, a

    def test_la_verification_le_renvoie(self):
        src = lire("Code/routes/import_hub.py")
        bloc = src[src.index("def _verifier_taches"):src.index("def _activites_sans_taches")]
        assert '"apporte": _apporte(lignes)' in bloc

    def test_l_ecran_le_MONTRE(self):
        """⚠️ RÉÉCRIT le 07/12 : `blocApporte` est parti avec la liste des
        feuilles ; ce que l'import apporte EN PLUS des tâches se lit
        désormais dans le RÉCAPITULATIF de l'écran « Vérifier », en grand et
        une seule fois pour tout le fichier. La garantie ne bouge pas :
        l'écran dit ce qu'il va écrire."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "blocRecap")
        assert "v.apporte" in corps, "le récapitulatif ne lit plus `apporte`"
        assert "ve_avec" in corps, "la rangée n'est pas nommée"
        assert "function blocApporte" not in js, (
            "l'ancienne pastille survit sans lecteur")

    def test_une_nature_a_ZERO_ne_s_affiche_pas(self):
        """« 0 outil » n'apprend rien, et la rangée disparaît entièrement
        quand le fichier n'apporte rien d'autre."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "blocRecap")
        assert "const puce = (n, lib, cl) => n ?" in corps, corps
        assert "${avec ? " in corps, "la rangée paraît même vide"

    def test_les_libelles_ne_s_ASSEMBLENT_pas(self):
        """Une clé assemblée échappe au contrôle de couverture : le jour où
        une nature s'ajoute, sa phrase s'afficherait en clair."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "blocRecap")
        assert "'ap_' +" not in corps
        for cle in ("ap_roles", "ap_outils", "ap_competences",
                    "cl_n_savoir", "cl_n_savoir_faire"):
            assert "'%s'" % cle in corps, cle

    def test_les_cles_existent_dans_les_deux_langues(self):
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            for cle in ("imph.ve_avec", "imph.ap_roles", "imph.ap_outils",
                        "imph.ap_competences", "imph.cl_n_savoir"):
                assert TRANSLATIONS[lang].get(cle), "%s manque en %s" % (cle, lang)


# ══════════════════════════════════════════════════════════════════════
#  9 · LE CLASSEMENT SE FAIT SANS ATTENDRE
# ══════════════════════════════════════════════════════════════════════
class TestLeClassementSeFaitSansAttendre:
    """⚠️⚠️ RÉÉCRIT le 07/12 : il ne tourne plus à la VÉRIFICATION mais au
    CHARGEMENT, qui est devenu bloquant — « on ne doit pas avoir de bouton
    pour demander à l'IA, et on ne doit pas quitter la fenêtre de chargement
    avant d'avoir eu ses retours ». Tout le reste tient."""

    def test_le_CHARGEMENT_le_lance(self):
        """⚠️ Attendre un clic, c'est compter sur un geste qu'on oublie — et
        tout ce que la colonne « Skills / Knowledge » portait finissait alors
        en compétences, en vrac."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "preparer")
        assert "classerAuto(p)" in corps, corps
        assert "classerAuto" not in corps_js(js, "verifier"), (
            "il repart à chaque vérification")

    def test_il_APPLIQUE_sans_ouvrir_d_ecran(self):
        """On n'est pas venu classer : il décide, et la section dit ce qu'il
        a décidé."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "classerAuto")
        assert "S.natures[p.id] = out" in corps, "il n'applique rien"
        assert "S.ecran" not in corps, "il détourne l'écran"

    def test_ce_dont_l_IA_doute_n_est_PAS_retenu(self):
        """Un « low » posé tout seul se glisserait dans l'import sans que
        personne ne l'ait vu."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        assert "confiance !== 'low'" in corps_js(js, "classerAuto")

    def test_il_ne_se_relance_pas_pour_rien(self):
        """La portée change, la liste se revérifie, et l'IA serait rappelée
        pour rien — un appel qui coûte."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        assert "if (S.examenCl[p.id]" in corps_js(js, "classerAuto")

    def test_un_echec_est_SILENCIEUX(self):
        """⚠️ `S.erreur` bloquerait le chargement pour une analyse que
        personne n'a demandée, et la section montrera de toute façon ce qui
        reste en compétence."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        assert "S.erreur" not in corps_js(js, "classerAuto")

    def test_le_doute_se_VOIT_dans_la_section(self):
        """⚠️ Ce qui comptait ici et qui ne bouge pas : la pré-décision se
        voit, avec son doute, parce que personne ne l'a prise à la main. Elle
        se lit maintenant sur la LIGNE du libellé, et la marque de la section
        en porte le compte."""
        js = sans_commentaires_js(lire("static/js/import_hub.js"))
        corps = corps_js(js, "blocSavoirs")
        assert "confiance === 'low'" in corps, "le doute ne se signale plus"
        assert "ve_doute" in corps, corps
        marque = corps_js(js, "sectionsVerifier")
        assert "confiance === 'low'" in marque and "ve_a_verifier" in marque, (
            "la section ne compte plus ce qui est à vérifier")
        from Code.translations import TRANSLATIONS
        for lang in ("fr", "en"):
            for cle in ("imph.ve_doute", "imph.ve_a_verifier"):
                assert TRANSLATIONS[lang].get(cle), "%s manque en %s" % (cle, lang)
