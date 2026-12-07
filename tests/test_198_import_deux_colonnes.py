# -*- coding: utf-8 -*-
"""« La pop-up d'import est trop complexe. »

⚠️⚠️ MESURÉ AVANT DE REDESSINER, au banc (1600 × 1000, fenêtre 1120 × 860,
corps visible 703 px) :

    avant la première tâche ......... 704 px  (le corps en montre 703)
    bandes empilées au-dessus ....... 8 : 42 + 43 + 58 + 45 + 62 + 65 + 41 + 65
    en-tête d'un groupe d'activité .. 134 px
    une ligne de tâche .............. 76 px, 7 à 12 pastilles
    fichier du pilote (185 lignes,
      25 activités) ................. ≈ 17 500 px de défilement

On ouvrait l'écran de vérification SANS VOIR UNE SEULE TÂCHE.

Tranché sur maquette, à l'échelle réelle, avant d'écrire une ligne — trois
organisations proposées, « deux colonnes » retenue : la vraie décision de cet
écran, ce sont les 25 RATTACHEMENTS, pas les 185 lignes.

Mesuré après, sur le même banc : 43 px pour la ligne d'identité, 90 pour le
bandeau, **133 px avant la première tâche**, et le corps ne défile plus du
tout — ce sont les colonnes qui défilent, chacune pour soi.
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
    nettoyage, le contrôle s'attrape sur sa propre explication. C'est le piège
    le plus régulier de ce dépôt.
    """
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"^\s*//.*$", "", src, flags=re.M)


def _css_nu(src):
    return re.sub(r"/\*.*?\*/", "", src, flags=re.S)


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


def _regles(css, selecteur):
    """TOUTES les règles qui déclarent ce sélecteur, pas seulement la dernière.

    ⚠️ Une règle peut vivre dans un `@media` : lire « la » règle ferait
    accuser un bloc qui ne s'applique presque jamais.
    """
    out = []
    for m in re.finditer(r"(^|[}\s])([^{}]*?)\{([^{}]*)\}", _css_nu(css), flags=re.M):
        sels = [s.strip() for s in m.group(2).split(",")]
        if selecteur in sels:
            out.append(m.group(3))
    return out


JS = lambda: _js_nu(_lire(STATIC, "js", "import_hub.js"))          # noqa: E731
CSS = lambda: _lire(STATIC, "import_hub.css")                      # noqa: E731
TPL = lambda: _lire(GABARITS, "import_hub_modal.html")             # noqa: E731


# ══════════════════════════════════════════════════════════════════
class TestUneSeuleLigneAuLieuDeHuitBandes:
    """Tout ce qui n'est pas une décision tient sur une ligne."""

    def test_le_titre_nomme_la_FEUILLE_pas_la_nature(self):
        """« Pourquoi il s'appelle Tâches alors que ce n'est ni le nom du
        fichier ni le nom de la feuille ? » — la question était juste : le rail
        de gauche liste les FEUILLES, le titre doit en nommer une."""
        corps = _corps_js(JS(), "tetePart")
        assert "p.feuille" in corps, corps
        assert 'class="imh-tp-f"' in corps, "le titre ne porte pas la feuille"

    def test_la_nature_est_un_bouton_qui_se_CONTESTE(self):
        """⚠️ « Ce n'est pas ça ? » occupait une bande à lui tout seul, sous le
        titre. La nature elle-même se clique : un seul objet, à la place où on
        la lit."""
        js = JS()
        corps = _corps_js(js, "tetePart")
        assert "imh-tp-nat" in corps, corps
        assert "pas_la_bonne_nature" in corps, "le badge ne propose pas de la changer"
        assert "function choixNature(" not in js, (
            "l'ancienne bande « Ce n'est pas ça ? » est toujours rendue")

    def test_le_fichier_et_le_compte_RENTRENT_dans_la_ligne(self):
        """Ils avaient une bande de 42 px pour eux ; ils deviennent la méta de
        la ligne d'identité."""
        corps = _corps_js(JS(), "tetePart")
        assert "p.fichier" in corps and "n_lignes" in corps, corps
        assert 'class="imh-tp-src"' in corps

    def test_la_correspondance_et_la_DESTINATION_sont_dans_la_ligne(self):
        """101 px à elles deux, pour deux confirmations. Elles deviennent une
        pastille et une barre, dans la ligne."""
        js = JS()
        corps = _corps_js(js, "tetePart")
        assert "blocSource(p)" in corps and "blocPortee()" in corps, corps
        # ⚠️ Et l'écran ne les dessine plus une seconde fois : en import
        # multiple, la portée serait rendue deux fois.
        assert _corps_js(js, "ecranRevue").count("blocPortee()") == 0

    def test_la_source_n_est_plus_une_BANDE(self):
        """Elle était une carte de 43 px au-dessus des données ; c'est une
        pastille qui s'ouvre sous la ligne."""
        css = _css_nu(CSS())
        regles = _regles(css, ".imh-source")
        assert regles, ".imh-source n'est plus déclarée"
        assert any("display: flex" in r and "border: 0" in r for r in regles), regles

    def test_le_corps_ne_defile_PLUS_en_deux_colonnes(self):
        """⚠️ Deux ascenseurs imbriqués feraient partir la colonne de gauche
        hors de vue dès qu'on descend dans les tâches — or c'est elle qui porte
        la décision. Mesuré au banc : corps 703, défilement 703."""
        css = _css_nu(CSS())
        assert ".imh-corps:has(.imh-liste-zone.is-duo)" in css, (
            "rien n'empêche le corps de défiler sous les colonnes")
        for r in _regles(css, ".imh-corps:has(.imh-liste-zone.is-duo)"):
            if "overflow" in r:
                assert "hidden" in r, r
                return
        raise AssertionError("le corps garde son overflow: auto")


# ══════════════════════════════════════════════════════════════════
class TestLesTroisBandesDeLIANEnFontPlusQuUne:
    """« Les deux bandes rose-violet avec un bouton entre, ce n'est pas beau et
    on ne comprend rien. » Il y en avait TROIS."""

    def test_les_trois_anciennes_bandes_n_existent_plus(self):
        js = JS()
        for mort in ("function barreRapprocher(", "function barreDejaVu(",
                     "function barreClasser(", "function bilanIA("):
            assert mort not in js, mort + " est toujours là"

    def test_une_seule_fonction_les_remplace(self):
        js = JS()
        assert "function barreIA(" in js
        assert _corps_js(js, "blocListe").count("barreIA(") == 1, (
            "la ligne de l'IA est rendue plus d'une fois")

    def test_elle_couvre_les_QUATRE_cas(self):
        """Rapprocher, revoir, classer, reclasser : les quatre boutons des
        trois anciennes bandes tiennent dans la même ligne."""
        corps = _corps_js(JS(), "barreIA")
        for act in ("'rapprocher'", "'revoir'", "'classer'", "'reclasser'"):
            assert act in corps, act + " a été perdu en chemin"

    def test_l_ATTENTE_se_dit_avec_un_mot(self):
        """⚠️ `ia_en_cours` avait été retirée comme morte en remplaçant les
        trois bandes ; à l'écran, l'état « l'IA travaille » n'avait plus que
        l'icône qui tourne pour se dire, et les boutons éteints sans raison
        visible. Une clé qu'on retire se remet quand son état revient : c'est
        un ÉTAT, pas un décor."""
        corps = _corps_js(JS(), "barreIA")
        assert "if (occupe) restes.unshift(L('ia_en_cours'));" in corps, corps
        assert "'imph.ia_en_cours'" in TPL(), "la clé n'est pas injectée"

    def test_SANS_cle_la_ligne_le_DIT(self):
        """Un silence laisserait croire que la colonne est perdue."""
        corps = _corps_js(JS(), "barreIA")
        assert "CTX.ia" in corps and "classer_sans_ia" in corps
        assert "a_rattacher_sans_ia" in corps

    def test_rien_a_dire_AUCUNE_ligne(self):
        """Une feuille sans compétences et sans rien à rattacher n'a rien à
        dire : une bande y proposerait un geste qui ne mène nulle part."""
        corps = _corps_js(JS(), "barreIA")
        assert "if (!dits.length) return '';" in corps, corps
        assert ("if (!faits.length && !restes.length && !actions.length) return '';"
                in corps), corps


# ══════════════════════════════════════════════════════════════════
class TestLeTravailDeLIASeVoitLaOuIlSApplique:
    """« L'IA n'est accessible que par un bouton, pas direct dans la pop-up. »"""

    def test_le_classement_se_lit_dans_le_COMPTE_de_chaque_ligne(self):
        """⚠️ C'est ce qui remplace la bande : le compte sépare les savoirs des
        savoir-faire, donc on voit ce que l'IA a décidé sans rien ouvrir."""
        corps = _corps_js(JS(), "contenu")
        assert "naturesDe(p)" in corps, corps
        assert "'savoir'" in corps and "'savoir_faire'" in corps
        assert "cl_n_savoir" in corps and "cl_n_savoir_faire" in corps

    def test_contenu_recoit_la_PART_et_non_son_seul_type(self):
        """Sans elle, la ligne ne saurait pas ce que l'IA a retenu pour cette
        feuille : `S.natures` est indexé par part."""
        js = JS()
        assert "function contenu(p, l)" in js, "la signature n'a pas suivi"
        assert "contenu(p.type, l)" not in js, "un appelant passe encore le type"

    def test_le_rattachement_se_lit_sur_la_LIGNE_de_l_activite(self):
        corps = _corps_js(JS(), "ligneActivite")
        assert "estParIA(g, parIA)" in corps, corps
        assert "etatActivite(g, ia)" in corps


# ══════════════════════════════════════════════════════════════════
class TestLaLigneDeTacheSeCOMPTE:
    """« Les sections de chaque activité sont visuellement très chargées. »
    Mesuré : 7 à 12 pastilles par ligne, ≈ 1 850 sur le fichier du pilote."""

    def test_les_outils_et_les_competences_ne_sont_plus_ENUMERES(self):
        corps = _corps_js(JS(), "contenu")
        assert "c-outil" not in corps, "les outils sont encore une pastille par outil"
        assert "c-comp" not in corps, "les compétences aussi"

    def test_le_detail_revient_au_SURVOL(self):
        """⚠️ Rien n'est perdu : le compte porte la liste en info-bulle."""
        corps = _corps_js(JS(), "contenu")
        assert "title=\"${esc(liste.join(', '))}\"" in corps, corps

    def test_les_deux_ROLES_restent_ecrits(self):
        """Il y en a deux, pas douze, et ce sont des noms de personnes qu'un
        chiffre ne dirait pas.

        ⚠️ On vise l'EMPLOI, pas la présence du nom : à la première écriture ce
        cas cherchait « l.realisateur » n'importe où dans le corps, et il
        restait VERT avec la condition neutralisée — le nom survit dans
        l'interpolation du libellé.
        """
        corps = _corps_js(JS(), "contenu")
        # ⚠️ On borne à l'affectation des rôles : `contenu` sert aussi aux
        # COMPTES, dont les pastilles de statut compteraient ici.
        i = corps.index("const roles = (")
        bloc = corps[i:corps.index(";", corps.index("l.approbateur", i))]
        assert "const roles = (l.realisateur ? `<span class=\"imh-chip\">" in bloc, bloc
        assert "+ (l.approbateur ? `<span class=\"imh-chip\">" in bloc, bloc
        assert bloc.count("imh-chip") == 2, (
            "les rôles ne sont plus les deux seules pastilles de la ligne")


# ══════════════════════════════════════════════════════════════════
class TestLesDeuxColonnes:

    def test_la_gauche_porte_les_activites_la_droite_leurs_taches(self):
        js = JS()
        for f in ("function colonneActivites(", "function voletActivite(",
                  "function activiteOuverte(", "function etatActivite("):
            assert f in js, f + " manque"
        corps = _corps_js(js, "blocListe")
        assert "colonneActivites(p, v, g)" in corps and "voletActivite(p, v, g, filtre)" in corps

    def test_l_ancienne_liste_a_plat_n_existe_plus(self):
        js = JS()
        assert "function listeTaches(" not in js
        assert "function groupe(" not in js

    def test_les_roles_et_les_outils_GARDENT_leur_liste_a_plat(self):
        """Ils n'ont rien à rattacher : deux colonnes y seraient une colonne
        de gauche vide."""
        corps = _corps_js(JS(), "blocListe")
        assert "if (p.type !== 'taches')" in corps, corps
        assert "listePlate(p, v, filtre)" in corps

    def test_on_entre_sur_ce_qui_RESTE_A_FAIRE(self):
        """⚠️ Par défaut la première activité qui réclame une décision : sinon
        la moitié droite de la fenêtre s'ouvre sur ce qui est déjà réglé."""
        corps = _corps_js(JS(), "activiteOuverte")
        assert "mode === 'a_rattacher'" in corps, corps

    def test_l_etat_se_dit_a_UN_SEUL_endroit(self):
        """Les deux colonnes le lisent : deux libellés pour un même fait
        finiraient par diverger."""
        js = JS()
        assert _corps_js(js, "ligneActivite").count("etatActivite(") == 1
        assert _corps_js(js, "voletActivite").count("etatActivite(") == 1
        assert "function legende(" not in js, "l'ancien libellé est toujours là"

    def test_l_ordre_de_la_colonne_ne_BOUGE_jamais(self):
        """⚠️ C'est celui du fichier. Trier par urgence déplacerait sous le
        pointeur la ligne qu'on vient de rattacher — d'où un interrupteur qui
        FILTRE, et jamais un tri."""
        corps = _corps_js(JS(), "colonneActivites")
        assert ".sort(" not in corps, corps
        assert "data-action=\"act-rat\"" in corps, "pas d'interrupteur « à rattacher »"

    def test_un_groupe_SANS_NOM_reste_cliquable(self):
        """⚠️ Il porte la chaîne VIDE : on teste la présence de l'attribut,
        jamais sa vérité."""
        js = JS()
        assert "ds.activiteSel !== undefined" in js, (
            "un groupe sans nom d'activité ne s'ouvrirait jamais")

    def test_le_filtre_MASQUE_et_ne_re_rend_pas(self):
        """⚠️ Le curseur du champ qu'on tape ne doit pas se perdre."""
        js = JS()
        corps = _corps_js(js, "filtrerActivites")
        assert "el.hidden" in corps and "rendre()" not in corps, corps
        assert "correspond(" in corps, "une seconde normalisation finirait par diverger"
        assert "if (e.target.id === 'imh-act-q') filtrerActivites(e.target.value);" in js, (
            "le champ écoute `change`, donc il ne filtre rien pendant la frappe")

    def test_ce_que_l_IA_vient_de_rattacher_se_RETROUVE(self):
        """Le repère suivait l'ancienne carte ; il suit la ligne de gauche."""
        js = JS()
        assert "'.imh-ca.is-recent'" in js, js[js.index("function montrerRecents"):][:400]

    def test_les_colonnes_REMPLISSENT_la_hauteur_en_import_multiple(self):
        """⚠️ Le rail des feuilles vit dans une grille : sans `flex: 1`, elle
        prend la hauteur de son contenu et les colonnes s'arrêtaient à 337 px
        au milieu d'un corps de 703 — mesuré au banc."""
        css = _css_nu(CSS())
        regles = _regles(css, ".imh-revue:has(.imh-liste-zone.is-duo) .imh-split")
        assert regles, "la grille de l'import multiple n'est pas reprise"
        assert any("flex: 1" in r for r in regles), regles

    def test_sous_980px_la_gauche_repasse_AU_DESSUS(self):
        """⚠️ En px RÉELS : la fenêtre n'a plus la place de deux colonnes, et
        la liste des tâches partirait hors de l'écran."""
        css = _css_nu(CSS())
        bloc = css[css.index("@media (max-width: 980px)"):]
        bloc = bloc[:bloc.index("\n}\n", bloc.index(".imh-duo"))]
        assert "grid-template-columns: minmax(0, 1fr)" in bloc, bloc
        assert "max-height" in bloc, "la colonne de gauche prendrait tout l'écran"


# ══════════════════════════════════════════════════════════════════
class TestCeQuiDisparait:
    """Ce qui décrivait ce que l'écran montre déjà."""

    def test_le_paragraphe_sur_l_IA_a_quitte_le_classement(self):
        """« L'IA propose une nature pour chaque libellé… » : le titre, les
        trois boutons de chaque ligne et le bilan le disaient déjà."""
        js = JS()
        assert "cl_consigne" not in js, "la phrase est toujours rendue"
        assert "'imph.cl_consigne'" not in TPL(), "la clé est encore injectée"

    @pytest.mark.parametrize("cle", [
        "ap_activites", "voir_tout", "rp_appliques", "ia_reclasser",
        "cl_auto", "ia_rapprocher_texte", "feuille_contient", "cl_consigne",
    ])
    def test_une_cle_part_AVEC_son_dernier_lecteur(self, cle):
        """⚠️ Une clé retirée sans lui s'affiche TELLE QUELLE à l'écran, sans
        rien lever ; une clé laissée sans lecteur pourrit."""
        assert "'%s'" % cle not in JS(), cle + " est encore lue"
        assert "'imph.%s'" % cle not in TPL(), cle + " est encore injectée"
        tr = _lire(RACINE, "Code", "translations.py")
        assert "'imph.%s'" % cle not in tr, cle + " traîne dans le catalogue"

    def test_tout_cocher_n_est_plus_une_TUILE(self):
        """« Le bouton tout cocher est un peu moche. » C'est une ACTION, pas un
        compteur — et elle porte sur toute la feuille, pas sur l'activité
        ouverte à droite : elle reste donc au bout des compteurs."""
        css = _css_nu(CSS())
        regles = _regles(css, ".imh-tout")
        assert regles, ".imh-tout n'est plus déclarée"
        r = regles[-1]
        assert "border" in r and "border-radius" in r, r
        assert "margin-left: auto" in r, "elle ne se range pas au bout de la rangée"


# ══════════════════════════════════════════════════════════════════
class TestLesClesNeuves:

    @pytest.mark.parametrize("cle", [
        "col_titre", "col_rat", "col_q", "ia_rattachees", "ia_reste_rat"])
    def test_lue_injectee_et_traduite(self, cle):
        """⚠️ L'accesseur rend la CLÉ quand elle manque : une clé oubliée
        s'affiche telle quelle, sans rien lever."""
        assert "'%s'" % cle in JS(), cle + " n'est lue nulle part"
        assert "'imph.%s'" % cle in TPL(), cle + " n'est pas injectée"
        tr = _lire(RACINE, "Code", "translations.py")
        assert tr.count("'imph.%s'" % cle) == 2, (
            "%s manque dans l'une des deux langues" % cle)

    def test_l_anglais_n_est_pas_le_francais_recopie(self):
        tr = _lire(RACINE, "Code", "translations.py")
        for cle in ("col_titre", "col_q", "ia_reste_rat"):
            vals = re.findall(r"'imph\.%s': '([^']*)'" % cle, tr)
            assert len(vals) == 2 and vals[0] != vals[1], (cle, vals)
