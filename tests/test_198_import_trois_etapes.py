# -*- coding: utf-8 -*-
"""La fenêtre d'import : le parcours se DÉCOUPE en trois temps.

⚠️⚠️ CE FICHIER REMPLACE « deux colonnes », retenu la veille sur maquette et
refusé à l'écran : « je ne suis encore vraiment pas convaincu, visuellement
c'est très chargé, tu le vois bien avec le screen ; de plus la section sur le
côté nous prend pas mal d'espace ».

La maquette qui les avait fait retenir mentait par son ÉCHANTILLON — douze
activités aux noms courts, deux ou trois pastilles. Le fichier réel du pilote
en porte 41, aux noms anglais qui passent sur deux lignes, et quatre
pastilles par ligne. **Une maquette se dessine au VOLUME RÉEL** : c'est la
leçon de cette passe, et `tools/devrun_import.py` sert désormais
`pilote_lourd.xlsx` pour qu'on ne puisse plus juger sur le cas heureux.

Ce qui remplace, tranché sur maquette aux vrais chiffres :

    Nature → Fichier → ① Chargement → ② Rattacher → ③ Vérifier → Import

① le chargement devient BLOQUANT : l'IA y travaille, une fois, et plus un
  seul bouton ne la demande ;
② le rattachement devient une ÉTAPE qui ne pose qu'UNE question, pleine
  largeur, et qui EST le compte rendu de l'IA ;
③ la vérification ne montre que ce qui va s'écrire — trois chiffres et ce qui
  part avec — le reste derrière des sections repliées.

Mesuré au banc (1600 × 1000, fenêtre 1120 × 860, corps visible 703 px), sur
`pilote_lourd.xlsx` (20 activités, 126 lignes) :

    ③ Vérifier ......... 424 px de contenu pour 703 visibles → AUCUN
                         défilement, là où la liste d'avant en demandait
                         ≈ 17 500
    ② Rattacher ........ 1 841 px pour 19 décisions (5 307 avant le
                         correctif de `.imh-sel`, voir plus bas)
    fuites de langue ... 0 sur 241 textes relevés, attributs compris
    clés brutes ........ 0 · erreurs console : 0 · débordement : 0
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
TR = lambda: _lire(RACINE, "Code", "translations.py")              # noqa: E731


# ══════════════════════════════════════════════════════════════════
class TestLeChargementEstBloquant:
    """⚠️⚠️ « On ne doit pas avoir de bouton pour demander à l'IA : cela doit
    se faire lors du chargement, et on ne doit pas quitter la fenêtre de
    chargement avant d'avoir eu ses retours. »"""

    def test_le_depot_passe_par_preparer(self):
        js = JS()
        corps = _corps_js(js, "recevoir")
        assert "await preparer()" in corps, (
            "le dépôt n'attend plus l'IA : il rend la main avant qu'elle ait "
            "répondu")
        assert "S.ecran = 'revue'" not in corps

    def test_preparer_attend_l_IA_AVANT_de_poser_l_ecran_suivant(self):
        corps = _corps_js(JS(), "preparer")
        i_rap = corps.index("rapprocherAuto")
        i_cla = corps.index("classerAuto")
        i_fin = corps.rindex("S.ecran =")
        assert i_rap < i_fin and i_cla < i_fin, (
            "l'écran suivant est posé avant que l'IA ait fini")
        assert "S.ecran = 'chargement'" in corps

    def test_plus_AUCUN_bouton_ne_demande_l_IA(self):
        js = JS()
        for action in ('data-action="rapprocher"', 'data-action="classer"',
                       'data-action="reclasser"', 'data-action="revoir"',
                       'data-action="rp-appliquer"'):
            assert action not in js, action + " : un bouton demande encore l'IA"

    def test_le_tiroir_de_classement_a_disparu_AVEC_ses_libelles(self):
        """Un écran injoignable est un piège : on croit le tenir à jour."""
        js, tr = JS(), TR()
        for mort in ("blocClassement", "appliquerClassement", "S.classement"):
            assert mort not in js, mort + " survit sans écran pour l'ouvrir"
        for cle in ("cl_appliquer", "cl_titre", "cl_bilan", "cl_q"):
            assert "'imph.%s'" % cle not in tr, (
                cle + " : une clé qu'on garde sans lecteur est une clé qui pourrit")
        # ⚠️ Les TROIS natures restent : `libNature` les lit toujours.
        for vivante in ("cl_savoir", "cl_savoir_faire", "cl_competence"):
            assert tr.count("'imph.%s'" % vivante) == 2, vivante

    def test_le_chargement_n_est_PAS_une_etape_du_rail(self):
        """On ne le traverse pas, on l'attend : une étape de plus ferait
        croire qu'il y a quelque chose à y faire."""
        corps = _corps_js(JS(), "rendreTete")
        i = corps.index("S.ecran === 'chargement'")
        j = corps.index("return", i)
        assert "dom.etapes.innerHTML = ''" in corps[i:j]

    def test_le_rail_VIDE_ne_se_dessine_pas(self):
        """⚠️ Vidé, il gardait son fond et son padding : une pastille grise
        flottait à côté de la croix. Vu SUR CAPTURE."""
        assert _regles(CSS(), ".imh-etapes:empty"), (
            "le rail vide garde sa pastille")

    def test_le_chargement_n_a_qu_une_sortie(self):
        corps = _corps_js(JS(), "rendrePied")
        i = corps.index("S.ecran === 'chargement'")
        j = corps.index("return;", i)
        bout = corps[i:j]
        assert "annuler" in bout
        assert "continuer" not in bout and "importer" not in bout, (
            "on avance ou on recule depuis le chargement")

    def test_changer_de_carto_REPASSE_par_le_chargement(self):
        """Les activités candidates changent : ce que l'IA avait rapproché ne
        vaut plus."""
        js = JS()
        assert "planifier(relancer)" in js
        assert js.count("planifier(verifierTout)") <= 1, (
            "un chemin change la portée sans repasser par le chargement")
        corps = _corps_js(js, "relancer")
        assert "preparer()" in corps


# ══════════════════════════════════════════════════════════════════
class TestLIARapprocheToutSeule:
    """Elle APPLIQUE ce dont elle est sûre ; ce dont elle DOUTE reste au
    lecteur, et l'étape « Rattacher » EST le compte rendu."""

    def test_ce_dont_elle_DOUTE_n_est_pas_applique(self):
        corps = _corps_js(JS(), "rapprocherAuto")
        assert "confiance !== 'low'" in corps, (
            "un « low » posé tout seul se glisserait dans l'import sans que "
            "personne ne l'ait vu")

    def test_un_echec_est_SILENCIEUX(self):
        corps = _corps_js(JS(), "rapprocherAuto")
        i = corps.rindex("catch")
        assert "S.erreur" not in corps[i:], (
            "une analyse que personne n'a demandée bloque le chargement")

    def test_chaque_rapprochement_porte_sa_RAISON(self):
        corps = _corps_js(JS(), "ligneRattacher")
        assert "e.raison" in corps and "jauge(e.conf)" in corps, (
            "l'écran n'est plus le compte rendu de l'IA")

    def test_l_ancien_compte_rendu_a_disparu(self):
        js = JS()
        for mort in ("blocRapport", "S.rapport", "appliquerRapport"):
            assert mort not in js, mort


# ══════════════════════════════════════════════════════════════════
class TestEtapeRattacher:
    """Une seule question, sur toute la largeur."""

    def test_l_etape_n_apparait_QUE_s_il_y_a_de_quoi_rattacher(self):
        """Un palier qu'on ne visitera jamais n'est pas un palier."""
        corps = _corps_js(JS(), "rendreTete")
        assert "if (aRattacher())" in corps
        corps2 = _corps_js(JS(), "preparer")
        assert "aRattacher() ? 'rattacher' : 'verifier'" in corps2

    def test_la_liste_est_FIGEE_a_l_entree(self):
        """⚠️ Remplir une activité la ferait sortir de `aDecider`, et toutes
        les suivantes remonteraient sous le pointeur."""
        js = JS()
        assert "figerRattacher()" in _corps_js(js, "preparer")
        corps = _corps_js(js, "ecranRattacher")
        assert "S.raFige" in corps, "la liste se recalcule à chaque rendu"

    def test_on_n_EMPECHE_pas_de_continuer(self):
        """Refuser 160 tâches parce que 4 activités ne s'apparient pas serait
        un recul : l'écran « Vérifier » les nomme, et on revient finir."""
        corps = _corps_js(JS(), "rendrePied")
        i = corps.index("S.ecran === 'rattacher'")
        j = corps.index("} else if", i)
        bout = corps[i:j]
        assert 'data-action="continuer"' in bout
        assert "disabled" not in bout, "le pied bloque au lieu de dire"
        assert "ra_reste" in bout, "il ne dit pas ce qui reste"

    def test_le_detail_d_une_activite_se_DEPLIE(self):
        js = JS()
        assert "data-ra-voir=" in js
        corps = _corps_js(js, "clic")
        assert "S.raOuverte === ds.raVoir ? null : ds.raVoir" in corps, (
            "recliquer ne referme pas")


# ══════════════════════════════════════════════════════════════════
class TestEtapeVerifier:
    """Trois chiffres, ce qui part avec, et le reste replié."""

    def test_l_ecran_ne_porte_que_le_recap_et_les_sections(self):
        corps = _corps_js(JS(), "ecranVerifier")
        assert "blocRecap()" in corps and "sectionsVerifier()" in corps
        assert "blocListe" not in corps

    def test_les_trois_chiffres_sont_ceux_qui_vont_s_ecrire(self):
        corps = _corps_js(JS(), "blocRecap")
        for cle in ("ve_ajoutees", "ve_deja", "ve_activites"):
            assert cle in corps, cle

    def test_une_section_VIDE_ne_parait_pas(self):
        """Un titre au-dessus de rien se lit comme un défaut."""
        corps = _corps_js(JS(), "sectionsVerifier")
        for garde in ("if (total)", "if (libs)", "if (dehors.length)"):
            assert garde in corps, garde + " : la section paraît même vide"

    def test_recliquer_la_section_ouverte_la_REFERME(self):
        """Sans ce retour, on ne revient jamais au récapitulatif."""
        corps = _corps_js(JS(), "clic")
        assert "S.ouverte === ds.section ? null : ds.section" in corps

    def test_la_destination_n_est_rendue_qu_UNE_fois(self):
        """⚠️ Elle l'était deux fois en import multiple : dans le
        récapitulatif, et de nouveau dans la ligne d'identité. Vu SUR
        CAPTURE."""
        js = JS()
        assert "blocPortee()" not in _corps_js(js, "tetePart")
        assert "blocPortee()" in _corps_js(js, "blocRecap")

    def test_les_savoirs_se_lisent_sur_TOUTES_les_feuilles(self):
        """⚠️ La marque de la section compte les libellés de toutes les
        feuilles : n'en lire qu'une faisait diverger le compte et la liste."""
        corps = _corps_js(JS(), "blocSavoirs")
        assert "partsTaches()" in corps and "parts.map" in corps
        assert "partsTaches()[0]" not in corps

    def test_le_classement_se_corrige_DANS_sa_section(self):
        js = JS()
        assert 'data-action="ve-nature"' in js
        corps = _corps_js(js, "clic")
        assert "'ve-nature'" in corps

    def test_le_retour_mene_a_l_etape_PRECEDENTE(self):
        """Un parcours découpé se remonte marche par marche."""
        corps = _corps_js(JS(), "rendrePied")
        i = corps.index("S.ecran === 'verifier') {")
        j = corps.index("if (S.ecran === 'fin')", i)
        assert 'data-action="retour-rattacher"' in corps[i:j]
        assert "aRattacher()" in corps[i:j], (
            "il renvoie au dépôt même quand une étape le précède")


# ══════════════════════════════════════════════════════════════════
class TestDeQuelleFeuilleParleLeControle:
    """⚠️⚠️ Les deux étapes montrent PLUSIEURS feuilles à la fois, là où
    l'écran d'avant n'en montrait qu'une : une case cochée, un select ou un
    filtre écrirait sinon dans la part ACTIVE."""

    def test_chaque_bloc_de_feuille_porte_son_identifiant(self):
        js = JS()
        for nom in ("ecranRattacher", "blocLignes", "blocSavoirs"):
            assert "data-part-id=" in _corps_js(js, nom), nom

    def test_les_deux_repartiteurs_resolvent_la_part(self):
        js = JS()
        assert "function partDe(" in js
        for nom in ("clic", "changement"):
            assert "partDe(el)" in _corps_js(js, nom), nom

    def test_partDe_retombe_sur_la_part_ACTIVE(self):
        """Un contrôle hors de tout bloc (le récapitulatif) doit encore
        trouver une part."""
        assert "partActive()" in _corps_js(JS(), "partDe")


# ══════════════════════════════════════════════════════════════════
class TestCeQuiNeSeVoitQuALEcran:

    def test_le_select_ne_prend_pas_la_HAUTEUR_de_sa_colonne(self):
        """⚠️⚠️ `.imh-sel` porte `flex: 1 1 220px`, écrit pour une rangée.
        Posé dans une colonne, cette base de 220 px est une HAUTEUR : le
        select sortait à 218 px de haut et la ligne de rattachement à 280.
        Mesuré à l'écran, pas au calcul — après : 1 841 px au lieu de 5 307."""
        r = _regles(CSS(), ".imh-ra-d .imh-sel")
        assert r and "flex: none" in r[0], (
            "la base de 220 px redevient une hauteur")

    @pytest.mark.parametrize("classe", ["imh-fe"])
    def test_hidden_est_declare_a_la_main(self, classe):
        """⚠️ `[hidden]` est une règle du NAVIGATEUR : une classe d'auteur qui
        pose un `display` l'emporte. Treizième fois dans ce dépôt."""
        css = _css_nu(CSS())
        assert ".%s[hidden]" % classe in css, classe

    def test_le_filtre_de_recherche_ecoute_input_et_pas_change(self):
        """`change` n'arrive qu'à la perte de focus : il ne filtrerait rien
        pendant qu'on tape, et rien ne le dirait."""
        corps = _corps_js(JS(), "brancher")
        i = corps.index("'input'")
        assert "imh-inv-q" in corps[i:], "la recherche n'écoute plus `input`"


# ══════════════════════════════════════════════════════════════════
class TestLaLigneDeTacheSeCOMPTE:
    """Sept à douze pastilles par ligne noyaient le nom de la tâche."""

    def test_les_outils_et_les_competences_ne_sont_plus_ENUMERES(self):
        """⚠️ Et le compte MONTRE le travail de l'IA là où il s'applique : il
        sépare les savoirs des savoir-faire. C'est ce qui a remplacé la bande
        rose qui l'annonçait au-dessus de la liste."""
        corps = _corps_js(JS(), "contenu")
        assert "const compte = (liste, cle, cl) =>" in corps, (
            "les pastilles sont de nouveau énumérées")
        for cle in ("'ap_outils'", "'cl_n_savoir'", "'cl_n_savoir_faire'",
                    "'ap_competences'"):
            assert "compte(" in corps and cle in corps, cle

    def test_le_detail_revient_au_SURVOL(self):
        assert "cursor: help" in _css_nu(CSS())

    def test_les_deux_ROLES_restent_ecrits(self):
        """Il y en a DEUX, pas douze, et ce sont des noms de personnes qu'un
        chiffre ne dirait pas.

        ⚠️ Le contrôle vise la VALEUR, pas la présence du nom : une pastille
        qui compterait les rôles citerait `l.realisateur` dans sa condition
        tout en n'écrivant qu'un chiffre.
        """
        corps = _corps_js(JS(), "contenu")
        assert "{ x: l.realisateur }" in corps, (
            "le réalisateur est compté au lieu d'être nommé")
        assert "{ x: l.approbateur }" in corps, (
            "l'approbateur est compté au lieu d'être nommé")

    def test_contenu_recoit_la_PART_et_non_son_seul_type(self):
        """`S.natures` est indexé par part : sans elle, la ligne ne sait pas
        ce que l'IA a retenu pour cette feuille."""
        js = JS()
        assert "function contenu(p, l)" in js


# ══════════════════════════════════════════════════════════════════
class TestLesClesNeuves:

    NEUVES = ["ch_titre", "ch_lire", "ch_lu", "ch_rapprochees", "ch_classes",
              "ch_ne_fermez", "etape_rattacher", "ra_titre", "ra_sous",
              "ra_voir", "ra_reste", "continuer", "retour_rattacher",
              "ve_ajoutees", "ve_deja", "ve_activites", "ve_avec",
              "ve_sec_feuilles", "ve_sec_lignes", "ve_sec_ia",
              "ve_sec_dehors", "ve_a_verifier", "ve_doute", "ve_reste"]

    @pytest.mark.parametrize("cle", NEUVES)
    def test_lue_injectee_et_traduite(self, cle):
        """⚠️ L'accesseur rend la CLÉ quand elle manque : une clé oubliée
        s'affiche telle quelle, sans rien lever."""
        assert "'%s'" % cle in JS(), cle + " n'est lue nulle part"
        assert "'imph.%s'" % cle in TPL(), cle + " n'est pas injectée"
        assert TR().count("'imph.%s'" % cle) == 2, (
            "%s manque dans l'une des deux langues" % cle)

    def test_l_anglais_n_est_pas_le_francais_recopie(self):
        """⚠️ Une valeur qui porte une apostrophe est écrite entre guillemets
        DOUBLES : un motif qui n'accepte que les simples n'en relève qu'une,
        et le contrôle accuse une traduction parfaitement saine."""
        tr = TR()
        for cle in ("ch_titre", "ra_sous", "ve_sec_dehors"):
            vals = re.findall(
                r"'imph\.%s': (?:'([^']*)'|\"([^\"]*)\")" % cle, tr)
            vals = [a or b for a, b in vals]
            assert len(vals) == 2 and vals[0] != vals[1], (cle, vals)

    def test_aucune_cle_LUE_ne_manque_au_catalogue(self):
        """Le contrôle de volume : si les repères changent et qu'on ne relève
        plus rien, ce fichier passerait au vert en ne lisant RIEN."""
        js, tpl = JS(), TPL()
        injectees = set(re.findall(r"^\s{4}([a-z0-9_]+):", tpl, re.M))
        assert len(injectees) > 200, len(injectees)
        lues = set(re.findall(r"(?<![\w$])[LFP]\(\s*'([a-z0-9_]+)'", js))
        lues |= (set(re.findall(r"'([a-z0-9_]{3,})'", js)) & injectees)
        assert len(lues) > 200, len(lues)
        assert not (lues - injectees), sorted(lues - injectees)

    def test_une_cle_part_AVEC_son_dernier_lecteur(self):
        """Les libellés des écrans retirés ne sont plus tenus pour rien."""
        tr = TR()
        for cle in ("rp_titre", "rp_appliquer", "rail_gardees", "ia_rapprocher",
                    "col_titre", "ia_rattachees", "ap_titre", "n_feuilles"):
            assert "'imph.%s'" % cle not in tr, cle + " survit sans lecteur"
