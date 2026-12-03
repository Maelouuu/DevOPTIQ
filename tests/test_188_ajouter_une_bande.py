# tests/test_188_ajouter_une_bande.py
"""
Ajouter une bande, en haut comme en bas — correctif remonté par le boss le
2026-12-03 : « dans les bandes on a bien la possibilité d'ajouter des bandes en
bas mais pas en haut ; normalement en haut on doit pouvoir avoir la possibilité
d'ajouter "donneur d'ordre", "utilisateur final", "Demandeur", "Prescripteur" ».

⚠️⚠️ Mesuré avant de corriger : il n'existait AUCUNE création de bande dans
l'éditeur. Pas un `bands.push`, `openBandsDialog()` n'est appelée par personne,
et `btn-add-band` n'est plus qu'un fantôme — son CSS, et un bouton vide dans le
viewer pour satisfaire le câblage sans garde. Le « + » de la liste RESTAURE une
bande masquée du gabarit, et les six masquées (marché, achats, méthodes,
satisfaction, qualité, talents) sont toutes SOUS « Client ».

⚠️ Et quatre entrées de plus dans `_defaultBands()` n'y auraient RIEN changé :
une carto déjà en base porte ses propres bandes dans `optiqcarto_data`, que la
fabrique du gabarit n'atteint pas — et le boss travaille sur une carto importée.
C'est la leçon de `_extractLaneFill`.

⚠️ Ces cas EXÉCUTENT l'éditeur (harnais de test_173) : ils sautent là où
Chromium n'est pas installé, l'arbre d'image en particulier.
"""
import io
import os

import pytest

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Trois bandes de 200 px, une activité dans chacune. Le ruban commence à -200.
DECOR = """() => {
  state.bands = [
    { id: 1, label: 'Haut',   color: '#ff0000', height: 200 },
    { id: 2, label: 'Milieu', color: '#00ff00', height: 200 },
    { id: 3, label: 'Bas',    color: '#0000ff', height: 200 },
  ];
  state.shapes = [
    { id: 's1', type: 'process', label: 'A', x: 300, y: -150, w: 120, h: 60 },
    { id: 's2', type: 'process', label: 'B', x: 300, y:   50, w: 120, h: 60 },
    { id: 's3', type: 'process', label: 'C', x: 300, y:  250, w: 120, h: 60 },
  ];
  state.connections = [];
  state.showBands = true;
  state.bandWidth = 2000;
  state.shapes.forEach(updateShapeColor);
  window.OPTIQCARTO_READONLY = false;
  _ajoutBandeOuvert = null;
  render();
  renderBandsTbList();
  snapshot();   // le decor devient le point de retour de undo()
}"""

OU_SONT = ("() => state.shapes.map(s => "
           "({ id: s.id, y: s.y, bande: (getBandForY(s.y + s.h / 2) || {}).label }))")


def _lire(chemin):
    f = os.path.join(RACINE, chemin)
    if not os.path.isfile(f):  # arbre d'image : les sources de Code/ sont absentes
        pytest.skip("%s absent de cet arbre" % chemin)
    return io.open(f, encoding="utf-8").read()


def _sans_commentaires_js(js):
    """⚠️ Un commentaire qui explique un correctif CITE ce qu'il corrige : un
    contrôle qui cherche une chaîne doit d'abord les retirer. Douzième fois que
    ce piège se présente dans ce dépôt."""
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


# ══════════════════════════════════════════════════════════════════════════
# Les deux rangées existent, une à chaque bout
# ══════════════════════════════════════════════════════════════════════════

class TestLesDeuxRangeesDAjout:
    def test_une_rangee_a_chaque_bout_de_la_liste(self, editeur):
        """⚠️ La rangée est AU BOUT qu'elle vise : la liste EST la position, il
        n'y a pas de sélecteur « en haut / en bas » à régler à côté."""
        editeur.evaluate(DECOR)
        enfants = editeur.evaluate(
            "() => [...document.getElementById('bands-tb-list').children]"
            ".map(e => e.className.split(' ')[0])")
        assert enfants[0] == "bands-tb-add", enfants[:3]
        assert enfants[-1] == "bands-tb-add", enfants[-3:]
        assert enfants.count("bands-tb-add") == 2, enfants

    def test_les_bandes_restent_entre_les_deux(self, editeur):
        editeur.evaluate(DECOR)
        rangs = editeur.evaluate(
            "() => [...document.querySelectorAll('#bands-tb-list .bands-tb-row')]"
            ".map(e => e.querySelector('.bands-tb-row-label').textContent)")
        assert rangs == ["Haut", "Milieu", "Bas"], rangs

    def test_les_quatre_acteurs_ne_sont_proposes_qu_EN_HAUT(self, editeur):
        """Le haut d'une carto AFDEC est le côté CLIENT. ⚠️ Le bas est le côté
        fournisseur et n'a AUCUNE suggestion : personne n'en a nommé, et on ne
        les invente pas."""
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        haut = editeur.evaluate(
            "() => [...document.querySelectorAll('.bands-tb-add.open .bands-tb-chip')]"
            ".map(e => e.dataset.k)")
        assert haut == ["donneur_ordre", "utilisateur_final", "demandeur", "prescripteur"], haut

        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").last.locator(".bands-tb-add-b").click()
        bas = editeur.evaluate(
            "() => document.querySelectorAll('.bands-tb-add.open .bands-tb-chip').length")
        champ = editeur.evaluate(
            "() => !!document.querySelector('.bands-tb-add.open .bands-tb-nom')")
        assert bas == 0
        assert champ, "le bas doit garder sa saisie libre"

    def test_une_seule_rangee_depliee_a_la_fois(self, editeur):
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        editeur.locator(".bands-tb-add").last.locator(".bands-tb-add-b").click()
        ouvertes = editeur.evaluate("() => document.querySelectorAll('.bands-tb-add.open').length")
        assert ouvertes == 1


# ══════════════════════════════════════════════════════════════════════════
# EN HAUT : chaque activité garde SA bande
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ C'est l'invariant que la promenade de test_174 appelle I2. Sans le décalage,
# la bande neuve prend la place de la première et tout remonte d'une bande —
# exactement le défaut de `_restoreBand` corrigé le 29/11.

class TestEnHautRienNeChangeDeBande:
    def test_les_activites_gardent_leur_bande(self, editeur):
        editeur.evaluate(DECOR)
        avant = editeur.evaluate(OU_SONT)
        editeur.evaluate("() => _ajouterBande('haut', 'Donneur d\\'ordre')")
        apres = editeur.evaluate(OU_SONT)
        assert [s["bande"] for s in apres] == [s["bande"] for s in avant], (avant, apres)
        # et elles ont bien DESCENDU de la hauteur de la bande neuve
        assert [s["y"] for s in apres] == [s["y"] + 100 for s in avant]

    def test_la_bande_se_pose_en_PREMIERE(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => _ajouterBande('haut', 'Prescripteur')")
        noms = editeur.evaluate("() => state.bands.map(b => b.label)")
        assert noms == ["Prescripteur", "Haut", "Milieu", "Bas"], noms


# ══════════════════════════════════════════════════════════════════════════
# EN BAS : on ne décale RIEN
# ══════════════════════════════════════════════════════════════════════════

class TestEnBasRienNeBouge:
    def test_aucune_activite_ne_se_deplace(self, editeur):
        """⚠️ La bande allonge le ruban. Décaler ferait descendre une forme
        restée sous la dernière bande, qui n'en aurait toujours aucune ; sans
        décalage elle en gagne une."""
        editeur.evaluate(DECOR)
        avant = editeur.evaluate(OU_SONT)
        editeur.evaluate("() => _ajouterBande('bas', 'Fournisseur')")
        apres = editeur.evaluate(OU_SONT)
        assert [s["y"] for s in apres] == [s["y"] for s in avant], (avant, apres)
        assert [s["bande"] for s in apres] == [s["bande"] for s in avant]

    def test_la_bande_se_pose_en_DERNIERE(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => _ajouterBande('bas', 'Fournisseur')")
        noms = editeur.evaluate("() => state.bands.map(b => b.label)")
        assert noms == ["Haut", "Milieu", "Bas", "Fournisseur"], noms

    def test_une_forme_orpheline_sous_la_derniere_bande_en_gagne_une(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { state.shapes.push({ id: 's9', type: 'process',"
                         " label: 'Orpheline', x: 300, y: 440, w: 120, h: 60,"
                         " color: '#22c55e', textColor: '#ffffff' });"
                         " state.shapes.forEach(updateShapeColor); render(); }")
        assert editeur.evaluate(
            "() => getBandForY(470) === null"), "la forme doit être hors bande AVANT"
        editeur.evaluate("() => _ajouterBande('bas', 'Fournisseur')")
        assert editeur.evaluate(
            "() => (getBandForY(470) || {}).label") == "Fournisseur"


# ══════════════════════════════════════════════════════════════════════════
# Ce que l'ajout REFUSE
# ══════════════════════════════════════════════════════════════════════════

class TestCeQueLAjoutRefuse:
    def test_une_bande_sans_nom_est_refusee(self, editeur):
        """⚠️ Une bande sans libellé ne produit AUCUN rôle côté serveur
        (`if not name: continue`) : elle n'existerait que dans le dessin."""
        editeur.evaluate(DECOR)
        for vide in ("", "   ", None):
            arg = "null" if vide is None else repr(vide).replace("'", '"')
            pose = editeur.evaluate("() => _ajouterBande('haut', %s)" % arg)
            assert pose is False, vide
        assert editeur.evaluate("() => state.bands.length") == 3

    def test_le_bouton_reste_ETEINT_tant_que_le_champ_est_vide(self, editeur):
        """Plutôt que de refuser après coup, le pied du formulaire le dit avant."""
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        ok = editeur.locator(".bands-tb-add.open .bands-tb-ok")
        assert ok.is_disabled()
        editeur.locator(".bands-tb-add.open .bands-tb-nom").fill("Demandeur")
        assert ok.is_enabled()
        editeur.locator(".bands-tb-add.open .bands-tb-nom").fill("   ")
        assert ok.is_disabled()

    def test_la_LECTURE_SEULE_refuse(self, editeur):
        """⚠️ Masquer un bouton ne désarme pas ce qu'il appelle : les fonctions
        qui écrivent se refusent elles-mêmes."""
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { window.OPTIQCARTO_READONLY = true; }")
        try:
            pose = editeur.evaluate("() => _ajouterBande('haut', 'Donneur d\\'ordre')")
            assert pose is False
            assert editeur.evaluate("() => state.bands.length") == 3
        finally:
            editeur.evaluate("() => { window.OPTIQCARTO_READONLY = false; }")


# ══════════════════════════════════════════════════════════════════════════
# L'identité de la bande neuve
# ══════════════════════════════════════════════════════════════════════════

class TestLIdentiteDeLaBandeNeuve:
    def test_l_id_est_UNIQUE(self, editeur):
        """⚠️ Le serveur retrouve le rôle d'une bande par son LIBELLÉ mais
        l'indexe par `band.id` (`band_to_role[band['id']]`) : deux bandes du
        même id s'écraseraient l'une l'autre."""
        editeur.evaluate(DECOR)
        for i in range(4):
            editeur.evaluate("() => _ajouterBande('haut', 'B%d')" % i)
        ids = editeur.evaluate("() => state.bands.map(b => b.id)")
        assert len(ids) == len(set(ids)) == 7, ids

    def test_elle_a_la_forme_de_Client_et_de_Fournisseur(self, editeur):
        """Les deux bandes d'ACTEUR du gabarit : blanche, 100 px. Ce sont
        celles avec lesquelles elle s'aligne."""
        editeur.evaluate(DECOR)
        editeur.evaluate("() => _ajouterBande('haut', 'Utilisateur final')")
        b = editeur.evaluate("() => state.bands[0]")
        assert b["color"].lower() == "#ffffff"
        assert b["height"] == 100
        assert b["fontSize"] == 11

    def test_un_acteur_du_catalogue_garde_sa_CLE_un_nom_saisi_non(self, editeur):
        """Une bande venue du catalogue suit la langue, comme celles du
        gabarit ; un nom saisi à la main est à son auteur — pas de clé, rien ne
        le réécrira (`_applyTemplateI18n`)."""
        editeur.evaluate(DECOR)
        editeur.evaluate("() => _ajouterBande('haut', 'Ordering party', 'donneur_ordre')")
        editeur.evaluate("() => _ajouterBande('bas', 'Ma bande')")
        assert editeur.evaluate("() => state.bands[0].key") == "donneur_ordre"
        assert editeur.evaluate("() => state.bands.at(-1).key") is None

    def test_le_chip_pose_le_LIBELLE_de_la_langue_courante(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { window.OPTIQ_I18N = "
                         "{ 'editor.dband.demandeur': 'Requester' }; }")
        try:
            editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
            editeur.locator('.bands-tb-chip[data-k="demandeur"]').click()
            assert editeur.evaluate("() => state.bands[0].label") == "Requester"
            assert editeur.evaluate("() => state.bands[0].key") == "demandeur"
        finally:
            editeur.evaluate("() => { window.OPTIQ_I18N = {}; }")

    def test_le_geste_entre_dans_l_HISTORIQUE(self, editeur):
        """`snapshot()` avant le rendu : sans lui, Ctrl+Z ne défait rien —
        c'est le défaut corrigé en mai 2026 sur les bascules de bande
        (`saveHistory()` qui n'existait plus).

        ⚠️ On regarde l'HISTORIQUE, pas `undo()` : celui-ci termine par
        `updateProps()`, qui lit le panneau de propriétés que le scaffold ne
        porte pas. Ce qui se garde ici est que le geste y est ENTRÉ — ce que
        `undo()` fera ensuite est son affaire, et d'autres cas l'éprouvent."""
        editeur.evaluate(DECOR)
        rang = editeur.evaluate("() => histIndex")
        editeur.evaluate("() => _ajouterBande('haut', 'Prescripteur')")
        assert editeur.evaluate("() => histIndex") == rang + 1,             "l'ajout n'a posé aucun point de retour"
        assert editeur.evaluate("() => state.bands.length") == 4
        # Le point d'avant porte bien la carto sans la bande neuve.
        avant = editeur.evaluate("() => JSON.parse(history[histIndex - 1]).bands.length")
        assert avant == 3, avant


# ══════════════════════════════════════════════════════════════════════════
# Le formulaire ne se retourne pas contre celui qui tape
# ══════════════════════════════════════════════════════════════════════════

class TestLeFormulaireNeSeRetournePasContreLaSaisie:
    def test_la_frappe_ne_RE_REND_pas_la_liste(self, editeur):
        """⚠️ Réécrire la liste à chaque touche ferait perdre le curseur du
        champ qu'on tape — le piège déjà payé sur les cartes du plan de
        formation et sur l'autre sens de l'import."""
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        editeur.evaluate("() => { document.querySelector("
                         "'.bands-tb-add.open .bands-tb-nom').dataset.marque = 'x'; }")
        editeur.locator(".bands-tb-add.open .bands-tb-nom").type("Donneur")
        survit = editeur.evaluate("() => (document.querySelector("
                                  "'.bands-tb-add.open .bands-tb-nom') || {}).dataset?.marque")
        assert survit == "x", "le champ a été remplacé pendant la frappe"
        focus = editeur.evaluate("() => document.activeElement.className")
        assert "bands-tb-nom" in focus, focus

    def test_Entree_pose_la_bande(self, editeur):
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        editeur.locator(".bands-tb-add.open .bands-tb-nom").fill("Donneur d'ordre")
        editeur.locator(".bands-tb-add.open .bands-tb-nom").press("Enter")
        assert editeur.evaluate("() => state.bands[0].label") == "Donneur d'ordre"
        assert editeur.evaluate(
            "() => document.querySelectorAll('.bands-tb-add.open').length") == 0

    def test_Echap_referme_sans_rien_poser(self, editeur):
        editeur.evaluate(DECOR)
        editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
        editeur.locator(".bands-tb-add.open .bands-tb-nom").fill("Rien")
        editeur.locator(".bands-tb-add.open .bands-tb-nom").press("Escape")
        assert editeur.evaluate("() => state.bands.length") == 3
        assert editeur.evaluate(
            "() => document.querySelectorAll('.bands-tb-add.open').length") == 0

    def test_le_clic_n_atteint_JAMAIS_le_document(self, editeur):
        """⚠️ Le clic du document referme le menu quand sa cible n'est pas dans
        la section — et la cible est déjà DÉTACHÉE quand l'événement remonte,
        puisque poser une bande re-rend la liste. Même piège que le panneau du
        développeur de compétences.

        ⚠️ Ce cas garde une PROPRIÉTÉ, tenue par DEUX garde-fous : celui du
        chip (qui agit avant le re-rendu, donc sans dépendre du fait qu'un
        chemin de propagation reste valide une fois le nœud détaché) et celui
        de la rangée, qui couvre le remplissage du formulaire. Pour le vérifier
        rouge, il faut retirer les DEUX."""
        editeur.evaluate(DECOR)
        editeur.evaluate("""() => {
          window.__recus = 0;
          window.__compteur = () => { window.__recus++; };
          document.addEventListener('click', window.__compteur);
        }""")
        try:
            editeur.locator(".bands-tb-add").first.locator(".bands-tb-add-b").click()
            editeur.locator('.bands-tb-chip[data-k="demandeur"]').click()
            assert editeur.evaluate("() => window.__recus") == 0, \
                "un clic du formulaire a remonté jusqu'au document"
        finally:
            editeur.evaluate("() => document.removeEventListener('click', window.__compteur)")

    def test_poser_une_bande_ne_leve_aucune_erreur(self, editeur):
        editeur.evaluate(DECOR)
        editeur.erreurs.clear()
        editeur.locator(".bands-tb-add").last.locator(".bands-tb-add-b").click()
        editeur.locator(".bands-tb-add.open .bands-tb-nom").fill("Fournisseur")
        editeur.locator(".bands-tb-add.open .bands-tb-ok").click()
        assert not editeur.erreurs, editeur.erreurs[:2]
        assert editeur.evaluate("() => state.bands.at(-1).label") == "Fournisseur"


# ══════════════════════════════════════════════════════════════════════════
# Les libellés, et le seul endroit où le geste vit
# ══════════════════════════════════════════════════════════════════════════

class TestLesLibellesEtLUniquePorte:
    CLES = ["editor.band_add_top", "editor.band_add_bottom", "editor.band_add_sugg",
            "editor.band_added", "editor.dband.donneur_ordre",
            "editor.dband.utilisateur_final", "editor.dband.demandeur",
            "editor.dband.prescripteur"]

    def test_les_huit_cles_existent_dans_les_DEUX_langues(self):
        """⚠️ On lit les DICTIONNAIRES, pas `t()` : une clé absente de l'anglais
        retombe silencieusement sur le français, et le contrôle resterait vert."""
        from Code.translations import TRANSLATIONS
        for cle in self.CLES:
            for lang in ("fr", "en"):
                assert cle in TRANSLATIONS[lang], "%s manque en %s" % (cle, lang)
            assert TRANSLATIONS["fr"][cle] != TRANSLATIONS["en"][cle], cle

    def test_aucune_cle_n_est_ASSEMBLEE_dans_le_gabarit(self):
        """⚠️ Une clé construite par concaténation échappe au contrôle de
        couverture de test_78. Les quatre acteurs sont écrits en toutes lettres
        dans `SUGGESTIONS_HAUT`, et la clé est résolue au clic."""
        js = _sans_commentaires_js(_lire("static/optiqcarto/editor.js"))
        assert "const SUGGESTIONS_HAUT = ['donneur_ordre', 'utilisateur_final', " \
               "'demandeur', 'prescripteur']" in js

    def test_le_geste_vit_dans_la_liste_de_la_BARRE_et_nulle_part_ailleurs(self):
        """⚠️ `openBandsDialog()` n'est appelée par PERSONNE — mesuré — et sa
        fenêtre ne distingue même pas les bandes masquées. Deux portes pour un
        même geste finissent par donner deux comportements."""
        js = _sans_commentaires_js(_lire("static/optiqcarto/editor.js"))
        assert js.count("_ligneAjoutBande(") == 3, \
            "deux appels dans renderBandsTbList, plus la définition"
        debut = js.index("function renderBandsList()")
        fin = js.index("function showToast(")
        assert "_ligneAjoutBande" not in js[debut:fin], \
            "la fenêtre morte ne doit pas porter une seconde porte"

    def test_la_peau_des_rangees_est_declaree(self):
        css = _lire("static/optiqcarto/style.css")
        for classe in (".bands-tb-add ", ".bands-tb-add-b", ".bands-tb-form",
                       ".bands-tb-chip", ".bands-tb-nom", ".bands-tb-ok"):
            assert classe in css, classe
        # ⚠️ Éteint, le bouton garde sa FORME et change d'ENCRE : une simple
        # opacité se lit comme un décor.
        bloc = css[css.index(".bands-tb-ok:disabled"):][:220]
        assert "opacity" not in bloc, bloc
        assert "color:" in bloc
