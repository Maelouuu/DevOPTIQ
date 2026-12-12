# tests/test_204_editeur_barre_et_fenetres.py
"""
L'éditeur carto sur la VRAIE page (suite de test_202) : les écouteurs que
`init()` pose sur la barre d'outils, les fenêtres et le bouton de retour.

test_202 a fait tourner `init()` jusqu'au bout, mais n'exerçait que le
chargement et le panneau de propriétés. Tout le reste de ce que `init()`
branche n'avait JAMAIS reçu un seul clic :

  • la barre d'outils (boutons de forme, sélection, regroupement, pile, lasso,
    alignement, annuler/rétablir, curseur des étiquettes) ;
  • le dépôt d'une forme sur le canevas par glisser-déposer HTML5 ;
  • le menu « Activité » au survol et son panneau « Création plurielle » ;
  • la fenêtre de sensibilité du zoom ;
  • le dossier « Fichier », la liste des bandes, la fenêtre d'import Visio ;
  • les fenêtres « Nouvelle carto » et « Charger » ;
  • le bouton de RETOUR quand il reste des modifications non enregistrées.

Le harnais est celui de test_202 (gabarit rendu par Flask, servi à
Chromium) : AUCUNE requête n'atteint la base, toute écriture est notée puis
répondue `{}`. Les cas qui ont besoin d'un enregistrement RÉUSSI posent leur
propre route, prioritaire, sur `/cartography/api/save`.

⚠️ Ces cas SAUTENT là où Chromium n'est pas installé — voir test_173.
"""
import json

import pytest

from test_202_editeur_vraie_page_proprietes import (  # noqa: F401  (fixtures)
    CHARGER, ETAT, _attendre_chargement, _carto, chromium, gabarit, ouvrir,
)

SAUVER = "/cartography/api/save"
LISTER = "/cartography/api/list"
LECTURE_SEULE = "window.OPTIQCARTO_READONLY = false;"


# ══════════════════════════════════════════════════════════════════════════
# Le harnais
# ══════════════════════════════════════════════════════════════════════════

DECOR = """() => {
  document.getElementById('_bulk-side-panel')?.remove();
  document.getElementById('_bulk-modal')?.remove();
  state = {
    bands: [{ id: 'b1', label: 'Une', color: '#ff0000', height: 900 },
            { id: 'b2', label: 'Deux', color: '#00ff00', height: 600 }],
    shapes: [
      { id: 's1', type: 'process', label: 'A', x: 100, y: -100, w: 120, h: 60 },
      { id: 's2', type: 'process', label: 'B', x: 400, y: 40, w: 120, h: 80 },
      { id: 's3', type: 'process', label: 'C', x: 700, y: -100, w: 120, h: 60 },
    ],
    connections: [
      { id: 'c1', fromId: 's1', toId: 's3', label: 'x', color: '#333', style: 'solid' },
      { id: 'c2', fromId: 's2', toId: 's3', label: 'y', color: '#333', style: 'solid' },
    ],
    groups: [], showBands: true, bandWidth: 2000, nextId: 100,
  };
  state.shapes.forEach(s => updateShapeColor(s));
  clearSelection(); selectedConn = null; selectedGroup = null;
  setLassoMode(false);
  history = [JSON.stringify(state)]; histIndex = 0; isDirty = false;
  ['new-carto-dialog', 'load-dialog', 'vsdx-dialog', 'bands-dialog'].forEach(
    id => document.getElementById(id).classList.add('hidden'));
  document.getElementById('unsaved-modal').style.display = 'none';
  document.getElementById('zoom-sensitivity-popup').classList.remove('open');
  document.getElementById('file-folder-section').classList.remove('open');
  document.getElementById('bands-tb-section').classList.remove('open');
  document.getElementById('process-shape-wrap').classList.remove('open');
  const t = document.getElementById('toast'); t.textContent = ''; t.classList.remove('show');
  render(); updateProps();
}"""


def _poser(page, selection=()):
    page.evaluate(DECOR)
    if selection:
        page.evaluate("(ids) => { ids.forEach(i => selectedShapes.add(i)); render(); updateProps(); }",
                      list(selection))


def _cliquer(page, ident):
    page.evaluate("(id) => document.getElementById(id).click()", ident)


def _toast(page):
    return page.evaluate("() => document.getElementById('toast').textContent")


def _texte(page, cle):
    return page.evaluate("(k) => _L(k)", cle)


def _ouvert(page, ident, classe="open"):
    return page.evaluate("([id, c]) => document.getElementById(id).classList.contains(c)",
                         [ident, classe])


def _cache(page, ident):
    return _ouvert(page, ident, "hidden")


def _sauvegarde_reussie(page, corps=None):
    """Route prioritaire : /api/save répond `ok` (ou `corps`), et l'envoi est noté."""
    corps = corps if corps is not None else {"ok": True}

    def repondre(route):
        page.ecrits.append((route.request.method, SAUVER, route.request.post_data))
        route.fulfill(status=200, body=json.dumps(corps), content_type="application/json")

    page.route("**" + SAUVER, repondre)


def _deposer(page, genre, sous_type=None, dx=500, dy=300):
    return page.evaluate("""([genre, st, dx, dy]) => {
      const dt = new DataTransfer();
      dt.setData('text/plain', genre);
      if (st !== null) dt.setData('text/shape-subtype', st);
      const r = canvas.getBoundingClientRect();
      const ev = new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt,
                                          clientX: r.left + dx, clientY: r.top + dy });
      canvas.dispatchEvent(ev);
      return ev.defaultPrevented;
    }""", [genre, sous_type, dx, dy])


@pytest.fixture(scope="module")
def page_mod(chromium, gabarit):
    page = ouvrir(chromium, gabarit)
    page.wait_for_timeout(200)
    yield page
    page.close()


@pytest.fixture
def ed(page_mod):
    """La page partagée, remise dans un décor connu ; aucune erreur JS tolérée."""
    page_mod.erreurs.clear()
    del page_mod.ecrits[:]
    del page_mod.lus[:]
    _poser(page_mod)
    yield page_mod
    assert page_mod.erreurs == [], page_mod.erreurs[:2]


@pytest.fixture
def neuve(chromium, gabarit):
    """Une page neuve : pour les cas qui naviguent ou posent des routes."""
    page = ouvrir(chromium, gabarit)
    page.wait_for_timeout(200)
    _poser(page)
    yield page
    page.close()


@pytest.fixture(scope="module")
def lecture(chromium, gabarit):
    """La vraie page ouverte par un compte qui ne fait que consulter."""
    assert LECTURE_SEULE in gabarit
    html = gabarit.replace(LECTURE_SEULE, "window.OPTIQCARTO_READONLY = true;")
    page = ouvrir(chromium, html)
    page.wait_for_timeout(200)
    yield page
    page.close()


# ══════════════════════════════════════════════════════════════════════════
# Barre d'outils : les boutons de forme et d'outil
# ══════════════════════════════════════════════════════════════════════════

class TestBoutonsDOutil:
    def test_les_boutons_de_forme_sont_glissables(self, ed):
        r = ed.evaluate("""() => [...document.querySelectorAll(
              '[data-tool="process"], .shape-sub-btn[data-shape-type]')].map(b => b.getAttribute('draggable'))""")
        assert r and set(r) == {"true"}

    def test_cliquer_un_bouton_de_forme_invite_a_glisser(self, ed):
        ed.evaluate("() => document.querySelector('[data-tool=\"process\"]').click()")
        assert _toast(ed) == _texte(ed, "editor.toast.drag_to_canvas")

    def test_cliquer_un_bouton_de_forme_ne_change_pas_d_outil(self, ed):
        ed.evaluate("() => document.querySelector('[data-tool=\"process\"]').click()")
        assert ed.evaluate("() => tool") == "select"

    def test_le_bouton_selection_remet_l_outil_selection(self, ed):
        ed.evaluate("() => setTool('connect')")
        ed.evaluate("() => document.querySelector('[data-tool=\"select\"]').click()")
        assert ed.evaluate("() => tool") == "select"

    def test_glisser_le_bouton_principal_transporte_une_activite_normale(self, ed):
        r = ed.evaluate("""() => {
          const dt = new DataTransfer();
          const b = document.querySelector('[data-tool="process"]');
          b.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt }));
          return [dt.getData('text/plain'), dt.getData('text/shape-subtype')];
        }""")
        assert r == ["process", "normal"]

    def test_glisser_un_sous_bouton_transporte_son_sous_type(self, ed):
        r = ed.evaluate("""() => {
          const dt = new DataTransfer();
          const b = document.querySelector('.shape-sub-btn[data-shape-subtype="extco"]');
          b.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt }));
          return [dt.getData('text/plain'), dt.getData('text/shape-subtype')];
        }""")
        assert r == ["process", "extco"]

    def test_glisser_un_losange_transporte_decision(self, ed):
        r = ed.evaluate("""() => {
          const dt = new DataTransfer();
          const b = document.querySelector('.shape-sub-btn[data-shape-type="decision"]');
          b.dispatchEvent(new DragEvent('dragstart', { bubbles: true, cancelable: true, dataTransfer: dt }));
          return dt.getData('text/plain');
        }""")
        assert r == "decision"


# ══════════════════════════════════════════════════════════════════════════
# Dépôt d'une forme sur le canevas (glisser-déposer HTML5)
# ══════════════════════════════════════════════════════════════════════════

class TestDeposerUneForme:
    def test_survoler_le_canevas_autorise_le_depot(self, ed):
        """⚠️ `dropEffect` n'est réglable que pendant un VRAI glisser : sur un
        événement synthétique, Chromium le laisse à « none ». Seul
        `preventDefault` — ce qui autorise le dépôt — est observable ici."""
        r = ed.evaluate("""() => {
          const ev = new DragEvent('dragover', { bubbles: true, cancelable: true,
                                                 dataTransfer: new DataTransfer() });
          canvas.dispatchEvent(ev);
          return ev.defaultPrevented;
        }""")
        assert r is True

    def test_deposer_une_activite_l_ajoute_a_la_carto(self, ed):
        assert _deposer(ed, "process", "normal") is True
        r = ed.evaluate("() => state.shapes.at(-1)")
        assert len(ed.evaluate("() => state.shapes")) == 4
        assert r["type"] == "process" and r["subtype"] == "normal" and r["id"] == 100

    def test_la_forme_deposee_est_centree_sur_le_point_de_depot(self, ed):
        # ⚠️ Un `DragEvent` construit TRONQUE clientX/clientY à l'entier, et le
        # bord du canevas est fractionnaire (panneaux en cours d'animation) :
        # on vise donc un point entier, et on le convertit tel quel.
        r = ed.evaluate("""() => {
          const r0 = canvas.getBoundingClientRect();
          const cx = Math.round(r0.left) + 500, cy = Math.round(r0.top) + 300;
          const p = screenToSVG(cx, cy);
          const dt = new DataTransfer(); dt.setData('text/plain', 'process');
          canvas.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt,
                                                       clientX: cx, clientY: cy }));
          const s = state.shapes.at(-1);
          return [s.x + s.w / 2, s.y + s.h / 2, p.x, p.y, vpScale]; }""")
        assert abs(r[0] - r[2]) <= 1 and abs(r[1] - r[3]) <= 1, r

    def test_la_forme_deposee_est_selectionnee_et_historisee(self, ed):
        _deposer(ed, "process", "normal")
        r = ed.evaluate("() => [[...selectedShapes], history.length, state.nextId]")
        assert r == [[100], 2, 101]

    def test_deposer_annonce_l_ajout(self, ed):
        _deposer(ed, "process", "normal")
        assert _toast(ed) == _texte(ed, "editor.toast.shape_added")

    def test_une_activite_externe_prend_son_libelle_d_activite_externe(self, ed):
        _deposer(ed, "process", "external")
        s = ed.evaluate("() => state.shapes.at(-1)")
        assert s["subtype"] == "external" and s["labelKey"] == "editor.shape_ext_activity"

    def test_une_entreprise_externe_prend_son_libelle(self, ed):
        _deposer(ed, "process", "extco")
        s = ed.evaluate("() => state.shapes.at(-1)")
        assert s["subtype"] == "extco" and s["labelKey"] == "editor.shape_ext_company"
        assert s["label"] == _texte(ed, "editor.shape_ext_company")

    def test_sans_sous_type_le_defaut_de_la_forme_s_applique(self, ed):
        _deposer(ed, "decision", None)
        s = ed.evaluate("() => state.shapes.at(-1)")
        d = ed.evaluate("() => SHAPE_DEFAULTS['decision']")
        assert s["type"] == "decision" and s["subtype"] == (d.get("subtype") or "normal")
        assert s["w"] == d["w"] and s["h"] == d["h"]

    def test_un_type_inconnu_n_ajoute_rien(self, ed):
        _deposer(ed, "fantome", "normal")
        assert ed.evaluate("() => [state.shapes.length, history.length]") == [3, 1]

    def test_un_glisser_venu_d_ailleurs_n_ajoute_rien(self, ed):
        """Un texte déposé depuis une autre application n'est pas un type de forme."""
        _deposer(ed, "Bonjour tout le monde", None)
        assert ed.evaluate("() => state.shapes.length") == 3

    def test_un_point_de_depot_non_fini_n_ajoute_rien(self, ed):
        ed.evaluate("() => { vpX = NaN; }")
        try:
            _deposer(ed, "process", "normal")
            assert ed.evaluate("() => state.shapes.length") == 3
        finally:
            ed.evaluate("() => { vpX = 0; applyViewport(); }")


class TestLectureSeuleBarre:
    def test_les_boutons_de_forme_ne_sont_pas_glissables(self, lecture):
        r = lecture.evaluate("""() => [...document.querySelectorAll(
              '[data-tool="process"], .shape-sub-btn[data-shape-type]')].map(b => b.getAttribute('draggable'))""")
        assert r and set(r) == {"false"}

    def test_le_glisser_d_un_bouton_est_annule(self, lecture):
        r = lecture.evaluate("""() => {
          const out = [];
          for (const b of document.querySelectorAll('[data-tool="process"], .shape-sub-btn')) {
            const ev = new DragEvent('dragstart', { bubbles: true, cancelable: true,
                                                    dataTransfer: new DataTransfer() });
            b.dispatchEvent(ev); out.push(ev.defaultPrevented);
          }
          return out; }""")
        assert r and all(r)

    def test_un_depot_ne_pose_aucune_forme(self, lecture):
        avant = lecture.evaluate("() => state.shapes.length")
        _deposer(lecture, "process", "normal")
        assert lecture.evaluate("() => state.shapes.length") == avant

    def test_le_bouton_grouper_ne_fait_rien(self, lecture):
        lecture.evaluate("() => { state.shapes = [{id:'a',type:'process',x:0,y:0,w:10,h:10},"
                         "{id:'b',type:'process',x:50,y:0,w:10,h:10}]; selectedShapes.add('a');"
                         "selectedShapes.add('b'); state.groups = []; }")
        _cliquer(lecture, "btn-group-create")
        assert lecture.evaluate("() => state.groups.length") == 0

    def test_le_retour_n_est_pas_intercepte(self, lecture):
        """En consultation, rien n'est à enregistrer : le retour ne demande rien."""
        ok = lecture.evaluate("""() => { isDirty = true;
          const a = document.getElementById('btn-back-floating');
          const ev = new MouseEvent('click', { bubbles: true, cancelable: true });
          a.addEventListener('click', e => e.preventDefault(), { once: true });
          a.dispatchEvent(ev);
          return document.getElementById('unsaved-modal').style.display; }""")
        assert ok == "none"

    def test_l_enregistrement_est_inerte(self, lecture):
        del lecture.ecrits[:]
        r = lecture.evaluate("async () => await saveJSON()")
        assert r is None and lecture.ecrits == []


# ══════════════════════════════════════════════════════════════════════════
# Menu « Activité » au survol et panneau « Création plurielle »
# ══════════════════════════════════════════════════════════════════════════

ENTRER = "(sel) => document.querySelector(sel).dispatchEvent(new MouseEvent('mouseenter'))"
SORTIR = """([sel, vers]) => document.querySelector(sel).dispatchEvent(
  new MouseEvent('mouseleave', { relatedTarget: vers ? document.querySelector(vers) : null }))"""


class TestMenuActivite:
    def test_le_survol_ouvre_le_menu_aussitot(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        assert _ouvert(ed, "process-shape-wrap")

    def test_quitter_le_menu_le_referme_apres_un_court_delai(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(SORTIR, ["#process-shape-wrap", None])
        assert _ouvert(ed, "process-shape-wrap")
        ed.wait_for_timeout(260)
        assert not _ouvert(ed, "process-shape-wrap")

    def test_revenir_avant_le_delai_garde_le_menu_ouvert(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(SORTIR, ["#process-shape-wrap", None])
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.wait_for_timeout(260)
        assert _ouvert(ed, "process-shape-wrap")

    def test_une_seconde_de_survol_ouvre_la_creation_plurielle(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        assert ed.evaluate("() => !!document.getElementById('_bulk-side-panel')")

    def test_le_panneau_pluriel_s_aligne_sur_le_bouton_survole(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        r = ed.evaluate("""() => [parseFloat(document.getElementById('_bulk-side-panel').style.top),
          document.querySelector('.shape-sub-btn[data-shape-type="special"]').getBoundingClientRect().top]""")
        assert abs(r[0] - r[1]) < 0.5

    def test_quitter_le_bouton_avant_la_seconde_n_ouvre_rien(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="process"]')
        ed.evaluate(SORTIR, ['.shape-sub-btn[data-shape-type="process"]', None])
        ed.wait_for_timeout(1150)
        assert not ed.evaluate("() => !!document.getElementById('_bulk-side-panel')")

    def test_passer_a_un_autre_bouton_remplace_le_panneau(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-subtype="extco"]')
        assert not ed.evaluate("() => !!document.getElementById('_bulk-side-panel')")
        ed.wait_for_timeout(1150)
        assert ed.evaluate("() => document.querySelectorAll('#_bulk-side-panel').length") == 1
        assert ed.evaluate("() => !!document.querySelector('#_bulk-side-panel .shape-sub-preview--extco')")

    def test_glisser_vers_le_panneau_pluriel_garde_le_menu(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        ed.evaluate(SORTIR, ["#process-shape-wrap", "#_bulk-open-modal"])
        ed.wait_for_timeout(260)
        assert _ouvert(ed, "process-shape-wrap")
        assert ed.evaluate("() => !!document.getElementById('_bulk-side-panel')")

    def test_quitter_le_menu_ferme_aussi_le_panneau_pluriel(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        ed.evaluate(SORTIR, ["#process-shape-wrap", None])
        ed.wait_for_timeout(260)
        assert not ed.evaluate("() => !!document.getElementById('_bulk-side-panel')")

    def test_cliquer_creation_plurielle_ouvre_la_fenetre(self, ed):
        ed.evaluate(ENTRER, "#process-shape-wrap")
        ed.evaluate(ENTRER, '.shape-sub-btn[data-shape-type="special"]')
        ed.wait_for_timeout(1150)
        _cliquer(ed, "_bulk-open-modal")
        r = ed.evaluate("""() => [!!document.getElementById('_bulk-side-panel'),
          !!document.getElementById('_bulk-modal'),
          document.getElementById('process-shape-wrap').classList.contains('open')]""")
        assert r == [False, True, False]


# ══════════════════════════════════════════════════════════════════════════
# Panneaux latéraux, recherche, regroupement, pile, lasso, alignement
# ══════════════════════════════════════════════════════════════════════════

class TestPanneauxLateraux:
    def test_le_bouton_gauche_ouvre_puis_ferme_le_panneau(self, ed):
        _cliquer(ed, "btn-left-panel-open")
        assert not _ouvert(ed, "left-panel", "collapsed")
        assert _ouvert(ed, "btn-left-panel-open", "active")
        _cliquer(ed, "btn-left-panel-open")
        assert _ouvert(ed, "left-panel", "collapsed")
        assert _ouvert(ed, "canvas-wrap", "left-collapsed")

    def test_la_croix_du_panneau_gauche_le_ferme(self, ed):
        _cliquer(ed, "btn-left-panel-open")
        _cliquer(ed, "btn-close-left-panel")
        assert ed.evaluate("() => leftPanelOpen") is False
        assert _ouvert(ed, "left-panel", "collapsed")

    def test_le_bouton_droit_ouvre_puis_ferme_les_proprietes(self, ed):
        _cliquer(ed, "btn-right-panel-open")
        assert not _ouvert(ed, "properties", "collapsed")
        assert not _ouvert(ed, "canvas-wrap", "props-collapsed")
        _cliquer(ed, "btn-right-panel-open")
        assert _ouvert(ed, "properties", "collapsed")

    def test_la_croix_des_proprietes_les_ferme(self, ed):
        _cliquer(ed, "btn-right-panel-open")
        _cliquer(ed, "btn-close-props")
        assert ed.evaluate("() => propsOpen") is False

    def test_ouvrir_les_proprietes_ramene_la_forme_choisie_en_vue(self, ed):
        ed.evaluate("() => { vpScale = 1; vpX = 0; selectedShapes.add('s3');"
                    "state.shapes.find(s => s.id === 's3').x = canvas.getBoundingClientRect().width - 100;"
                    "applyViewport(); }")
        try:
            _cliquer(ed, "btn-right-panel-open")
            r = ed.evaluate("""() => { const s = state.shapes.find(s => s.id === 's3');
              return [(s.x + s.w) * vpScale + vpX, canvas.getBoundingClientRect().width - 244 - 16]; }""")
            assert r[0] <= r[1] + 0.5
        finally:
            _cliquer(ed, "btn-close-props")
            ed.evaluate("() => { vpX = 0; applyViewport(); }")

    def test_la_recherche_filtre_l_index(self, ed):
        ed.evaluate("""() => { const i = document.getElementById('cmap-search');
          i.value = 'Àbc'; i.dispatchEvent(new Event('input', { bubbles: true })); }""")
        try:
            assert ed.evaluate("() => _filtreIndex") == "Àbc"
        finally:
            ed.evaluate("""() => { const i = document.getElementById('cmap-search');
              i.value = ''; i.dispatchEvent(new Event('input', { bubbles: true })); }""")
        assert ed.evaluate("() => _filtreIndex") == ""


class TestBoutonsDEdition:
    def test_grouper_sans_deux_formes_previent(self, ed):
        _poser(ed, ["s1"])
        _cliquer(ed, "btn-group-create")
        assert ed.evaluate("() => state.groups.length") == 0
        assert _toast(ed) == _texte(ed, "editor.toast.group_min")

    def test_grouper_deux_formes_cree_le_groupe(self, ed):
        _poser(ed, ["s1", "s2"])
        _cliquer(ed, "btn-group-create")
        g = ed.evaluate("() => state.groups")
        assert len(g) == 1 and sorted(g[0]["shapeIds"]) == ["s1", "s2"]
        assert ed.evaluate("() => [selectedGroup, selectedShapes.size]") == [g[0]["id"], 0]

    def test_empiler_sans_deux_formes_previent(self, ed):
        _poser(ed, ["s1"])
        _cliquer(ed, "btn-add-pile")
        assert _toast(ed) == _texte(ed, "editor.pile_min2")

    PILE = """(etiquettes) => {
      state.shapes = [1, 2, 3].map(i => ({ id: i, type: 'process', color: '#4f46e5', label: 'F' + i,
                                          x: i * 250, y: -100, w: 120, h: 60 }));
      state.connections = [
        { id: 10, fromId: 1, toId: 3, label: etiquettes[0], color: '#333' },
        { id: 11, fromId: 2, toId: 3, label: etiquettes[1], color: '#333' }];
      state.groups = []; clearSelection(); selectedShapes.add(1); selectedShapes.add(2);
      render(); document.getElementById('btn-add-pile').click();
      return state.groups; }"""

    def test_empiler_deux_formes_vers_une_meme_cible_cree_la_pile(self, ed):
        g = ed.evaluate(self.PILE, ["ok", "ok"])
        assert len(g) == 1 and g[0]["isPile"] is True
        assert g[0]["pileTargetId"] == 3 and g[0]["label"] == "ok"
        assert ed.evaluate("(id) => collapsedPiles.has(id)", g[0]["id"])
        assert _toast(ed) == _texte(ed, "editor.pile_created")

    def test_empiler_des_fleches_aux_libelles_differents_previent(self, ed):
        assert ed.evaluate(self.PILE, ["x", "y"]) == []
        t = _toast(ed)
        assert '"x"' in t and '"y"' in t

    def test_empiler_sans_cible_commune_previent(self, ed):
        _poser(ed, ["s1", "s3"])
        _cliquer(ed, "btn-add-pile")
        assert ed.evaluate("() => state.groups.length") == 0

    def test_le_lasso_s_arme_et_se_desarme(self, ed):
        _cliquer(ed, "btn-lasso-select")
        assert ed.evaluate("() => lassoMode") is True and _ouvert(ed, "btn-lasso-select", "active")
        _cliquer(ed, "btn-lasso-select")
        assert ed.evaluate("() => lassoMode") is False and not _ouvert(ed, "btn-lasso-select", "active")

    def test_aligner_au_centre_horizontal(self, ed):
        _poser(ed, ["s1", "s2"])
        ed.evaluate("() => document.querySelector('.align-btn[data-align=\"cy\"]').click()")
        r = ed.evaluate("() => state.shapes.filter(s => s.id !== 's3').map(s => s.y + s.h / 2)")
        assert r[0] == r[1]

    def test_aligner_au_centre_vertical(self, ed):
        _poser(ed, ["s1", "s2"])
        ed.evaluate("() => document.querySelector('.align-btn[data-align=\"cx\"]').click()")
        r = ed.evaluate("() => state.shapes.filter(s => s.id !== 's3').map(s => s.x + s.w / 2)")
        assert r[0] == r[1]

    def test_aligner_une_seule_forme_ne_fait_rien(self, ed):
        _poser(ed, ["s1"])
        ed.evaluate("() => document.querySelector('.align-btn[data-align=\"cx\"]').click()")
        assert ed.evaluate("() => history.length") == 1

    def test_annuler_puis_retablir_par_les_boutons(self, ed):
        _deposer(ed, "process", "normal")
        _cliquer(ed, "btn-undo")
        assert ed.evaluate("() => state.shapes.length") == 3
        _cliquer(ed, "btn-redo")
        assert ed.evaluate("() => state.shapes.length") == 4

    def test_le_bouton_supprimer_retire_la_selection(self, ed):
        _poser(ed, ["s2"])
        _cliquer(ed, "btn-delete")
        assert "s2" not in ed.evaluate("() => state.shapes.map(s => s.id)")

    def test_le_bouton_cadrer_recadre_la_vue(self, ed):
        ed.evaluate("() => { vpX = 99999; vpY = 99999; applyViewport(); }")
        _cliquer(ed, "btn-fit")
        assert ed.evaluate("() => [vpX, vpY]") != [99999, 99999]

    def test_verifier_une_carto_vide_le_dit(self, ed):
        ed.evaluate("() => { state.shapes = []; state.connections = []; render(); }")
        _cliquer(ed, "btn-architect")
        assert _toast(ed) == _texte(ed, "editor.toast.no_shapes_check")

    def test_le_curseur_d_etiquettes_les_deplace_en_direct(self, ed):
        ed.evaluate("""() => { const s = document.getElementById('label-pos-slider');
          s.value = '30'; s.dispatchEvent(new Event('input', { bubbles: true })); }""")
        assert ed.evaluate("() => state._labelPos") == pytest.approx(0.3)
        assert ed.evaluate("() => history.length") == 1

    def test_relacher_le_curseur_d_etiquettes_historise(self, ed):
        ed.evaluate("""() => { const s = document.getElementById('label-pos-slider');
          s.value = '60'; s.dispatchEvent(new Event('input', { bubbles: true }));
          s.dispatchEvent(new Event('change', { bubbles: true })); }""")
        assert ed.evaluate("() => history.length") == 2


# ══════════════════════════════════════════════════════════════════════════
# Sensibilité du zoom
# ══════════════════════════════════════════════════════════════════════════

ZSENS = """([id, v, evt]) => { const el = document.getElementById(id);
  el.value = String(v); el.dispatchEvent(new Event(evt, { bubbles: true }));
  return [_zoomSens, document.getElementById('zsens-slider').value,
          document.getElementById('zsens-value').value,
          localStorage.getItem('optiqcarto-zoom-sens')]; }"""


class TestSensibiliteDuZoom:
    def test_la_pastille_ouvre_puis_ferme_la_fenetre(self, ed):
        _cliquer(ed, "zoom-pill")
        assert _ouvert(ed, "zoom-sensitivity-popup")
        _cliquer(ed, "zoom-pill")
        assert not _ouvert(ed, "zoom-sensitivity-popup")

    def test_un_clic_ailleurs_ferme_la_fenetre(self, ed):
        _cliquer(ed, "zoom-pill")
        ed.evaluate("() => document.body.click()")
        assert not _ouvert(ed, "zoom-sensitivity-popup")

    def test_un_clic_dans_la_fenetre_la_garde_ouverte(self, ed):
        _cliquer(ed, "zoom-pill")
        _cliquer(ed, "zsens-slider")
        assert _ouvert(ed, "zoom-sensitivity-popup")

    def test_le_curseur_regle_et_memorise_la_sensibilite(self, ed):
        assert ed.evaluate(ZSENS, ["zsens-slider", 20, "input"]) == [20, "20", "20", "20"]

    def test_la_saisie_au_dessus_de_30_est_bornee(self, ed):
        assert ed.evaluate(ZSENS, ["zsens-value", 99, "input"])[0] == 30

    def test_la_saisie_sous_3_est_bornee(self, ed):
        assert ed.evaluate(ZSENS, ["zsens-value", 1, "change"])[:3] == [3, "3", "3"]

    def test_une_saisie_decimale_est_arrondie(self, ed):
        assert ed.evaluate(ZSENS, ["zsens-value", 7.6, "change"])[0] == 8

    def test_la_sensibilite_memorisee_est_reprise_au_demarrage(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit)
        try:
            page.evaluate("() => localStorage.setItem('optiqcarto-zoom-sens', '25')")
            page.reload(wait_until="load")
            page.wait_for_timeout(150)
            assert page.evaluate("() => [_zoomSens, document.getElementById('zsens-slider').value]") == [25, "25"]
        finally:
            page.evaluate("() => localStorage.removeItem('optiqcarto-zoom-sens')")
            page.close()


# ══════════════════════════════════════════════════════════════════════════
# Dossier « Fichier », liste des bandes, fenêtre d'import Visio
# ══════════════════════════════════════════════════════════════════════════

class TestDossierFichier:
    def test_le_dossier_s_ouvre_puis_se_ferme(self, ed):
        _cliquer(ed, "btn-folder-toggle")
        assert _ouvert(ed, "file-folder-section")
        _cliquer(ed, "btn-folder-toggle")
        assert not _ouvert(ed, "file-folder-section")

    def test_un_clic_ailleurs_ferme_le_dossier(self, ed):
        _cliquer(ed, "btn-folder-toggle")
        ed.evaluate("() => document.body.click()")
        assert not _ouvert(ed, "file-folder-section")

    def test_une_action_du_dossier_le_referme(self, ed):
        _cliquer(ed, "btn-folder-toggle")
        _cliquer(ed, "btn-import-vsdx")
        ed.wait_for_timeout(200)
        assert not _ouvert(ed, "file-folder-section")


class TestListeDesBandes:
    def test_le_bouton_ouvre_la_liste_et_la_remplit(self, ed):
        _cliquer(ed, "btn-bands-catalog")
        assert _ouvert(ed, "bands-tb-section")
        assert ed.evaluate("() => document.querySelectorAll('#bands-tb-list .bands-tb-row').length") == 2

    def test_un_second_clic_ferme_la_liste(self, ed):
        _cliquer(ed, "btn-bands-catalog")
        _cliquer(ed, "btn-bands-catalog")
        assert not _ouvert(ed, "bands-tb-section")

    def test_un_clic_hors_de_la_liste_la_ferme(self, ed):
        _cliquer(ed, "btn-bands-catalog")
        ed.evaluate("() => document.body.click()")
        assert not _ouvert(ed, "bands-tb-section")

    def test_un_clic_dans_la_liste_la_garde_ouverte(self, ed):
        _cliquer(ed, "btn-bands-catalog")
        _cliquer(ed, "bands-tb-list")
        assert _ouvert(ed, "bands-tb-section")

    def test_la_liste_est_relue_a_chaque_ouverture(self, ed):
        _cliquer(ed, "btn-bands-catalog")
        _cliquer(ed, "btn-bands-catalog")
        ed.evaluate("() => { state.bands.push({ id: 'b3', label: 'Trois', color: '#00f', height: 300 }); }")
        _cliquer(ed, "btn-bands-catalog")
        assert ed.evaluate("() => document.querySelectorAll('#bands-tb-list .bands-tb-row').length") == 3


class TestFenetreVisio:
    def test_le_bouton_ouvre_la_fenetre_remise_a_zero(self, ed):
        ed.evaluate("""() => { const st = document.getElementById('vsdx-status');
          st.style.display = ''; st.textContent = 'vieux'; }""")
        _cliquer(ed, "btn-import-vsdx")
        r = ed.evaluate("""() => [document.getElementById('vsdx-dialog').classList.contains('hidden'),
          document.getElementById('vsdx-status').style.display,
          document.getElementById('vsdx-status').textContent]""")
        assert r == [False, "none", ""]

    def test_la_croix_ferme_la_fenetre(self, ed):
        _cliquer(ed, "btn-import-vsdx")
        _cliquer(ed, "vsdx-dialog-close")
        assert _cache(ed, "vsdx-dialog")

    def test_un_clic_sur_le_fond_ferme_la_fenetre(self, ed):
        _cliquer(ed, "btn-import-vsdx")
        _cliquer(ed, "vsdx-dialog")
        assert _cache(ed, "vsdx-dialog")

    def test_un_clic_dans_la_fenetre_la_garde_ouverte(self, ed):
        _cliquer(ed, "btn-import-vsdx")
        _cliquer(ed, "vsdx-dropzone")
        assert not _cache(ed, "vsdx-dialog")


# ══════════════════════════════════════════════════════════════════════════
# Fenêtre « Nouvelle carto »
# ══════════════════════════════════════════════════════════════════════════

class TestNouvelleCarto:
    def test_une_carto_vide_repart_sans_rien_demander(self, ed):
        ed.evaluate("() => { state.shapes = []; state.connections = []; state.nextId = 555; }")
        _cliquer(ed, "btn-new-carto")
        assert _cache(ed, "new-carto-dialog")
        assert ed.evaluate("() => state.nextId") == 100
        assert _toast(ed) == _texte(ed, "editor.toast.new_carto")

    def test_une_carto_remplie_demande_confirmation(self, ed):
        _cliquer(ed, "btn-new-carto")
        assert not _cache(ed, "new-carto-dialog")
        assert ed.evaluate("() => state.shapes.length") == 3

    def test_la_croix_ferme_sans_rien_effacer(self, ed):
        _cliquer(ed, "btn-new-carto")
        _cliquer(ed, "new-carto-dialog-close")
        assert _cache(ed, "new-carto-dialog")
        assert ed.evaluate("() => state.shapes.length") == 3

    def test_un_clic_sur_le_fond_ferme_sans_rien_effacer(self, ed):
        _cliquer(ed, "btn-new-carto")
        _cliquer(ed, "new-carto-dialog")
        assert _cache(ed, "new-carto-dialog")
        assert ed.evaluate("() => state.shapes.length") == 3

    def test_confirmer_efface_tout_sans_enregistrer(self, ed):
        _cliquer(ed, "btn-new-carto")
        _cliquer(ed, "new-carto-confirm")
        r = ed.evaluate("""() => [state.shapes.length, state.connections.length, state.groups.length,
          state.nextId, vpScale, history.length, histIndex]""")
        assert r == [0, 0, 0, 100, 0.5, 1, 0]
        assert ed.ecrits == []

    def test_confirmer_remet_les_bandes_par_defaut(self, ed):
        _cliquer(ed, "btn-new-carto")
        _cliquer(ed, "new-carto-confirm")
        r = ed.evaluate("() => [JSON.stringify(state.bands.map(b => b.label)), "
                        "JSON.stringify(_defaultBands().map(b => b.label))]")
        assert r[0] == r[1]

    def test_enregistrer_puis_effacer(self, neuve):
        _sauvegarde_reussie(neuve)
        _cliquer(neuve, "btn-new-carto")
        _cliquer(neuve, "new-carto-save")
        neuve.wait_for_function("() => state.shapes.length === 0", timeout=3000)
        envois = [e for e in neuve.ecrits if e[1] == SAUVER]
        assert len(envois) == 1
        assert [s["id"] for s in json.loads(envois[0][2])["diagram"]["shapes"]] == ["s1", "s2", "s3"]
        assert _cache(neuve, "new-carto-dialog")

    def test_un_enregistrement_refuse_n_empeche_pas_d_effacer(self, neuve):
        """Le dialogue ne retient pas la carto si l'enregistrement échoue :
        le comportement voulu par le code (`await saveJSON(); _doNewCarto()`)."""
        _cliquer(neuve, "btn-new-carto")
        _cliquer(neuve, "new-carto-save")
        neuve.wait_for_function("() => state.shapes.length === 0", timeout=3000)
        assert any(e[1] == SAUVER for e in neuve.ecrits)


# ══════════════════════════════════════════════════════════════════════════
# Fenêtre « Charger »
# ══════════════════════════════════════════════════════════════════════════

class TestFenetreCharger:
    def _ouvrir(self, chromium, gabarit, reponses):
        page = ouvrir(chromium, gabarit, reponses=reponses)
        page.wait_for_timeout(150)
        _poser(page)
        _cliquer(page, "btn-load")
        return page

    def test_une_liste_vide_l_annonce(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: []})
        try:
            page.wait_for_selector("#load-list .load-empty", timeout=3000)
            assert not _cache(page, "load-dialog")
            assert LISTER in page.lus
        finally:
            page.close()

    def test_chaque_carto_a_sa_ligne_et_son_nom_echappe(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: ["Alpha", "<b>x</b>"]})
        try:
            page.wait_for_selector("#load-list .load-item", timeout=3000)
            r = page.evaluate("() => [...document.querySelectorAll('#load-list .load-item span')].map(s => s.textContent)")
            assert r == ["Alpha", "<b>x</b>"]
            assert page.evaluate("() => document.querySelectorAll('#load-list b').length") == 0
        finally:
            page.close()

    def test_choisir_une_carto_la_charge_et_ferme(self, chromium, gabarit):
        data = _carto(bands=[{"id": "b1", "label": "U", "height": 300, "fontSize": 11, "textColor": "#000"}],
                      shapes=[{"id": "s1", "type": "process", "color": "#4f46e5", "label": "A",
                               "x": 0, "y": 0, "w": 100, "h": 50},
                              {"id": "s2", "type": "process", "color": "#4f46e5", "label": "B",
                               "x": 300, "y": 0, "w": 100, "h": 50, "fontSize": 24}])
        page = self._ouvrir(chromium, gabarit, {LISTER: ["Alpha"], "/cartography/api/load/Alpha": data})
        try:
            page.wait_for_selector("#load-list .load-item span", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-item span').click()")
            page.wait_for_function("() => document.getElementById('load-dialog').classList.contains('hidden')",
                                   timeout=3000)
            r = page.evaluate("""() => ({ formes: state.shapes.map(s => [s.id, s.fontSize]),
              bande: state.bands[0], hist: history.length, groups: state.groups, bw: state.bandWidth })""")
            assert r["formes"] == [["s1", 26], ["s2", 24]]
            assert r["bande"]["fontSize"] == 22 and r["bande"]["color"] == "#22c55e"
            assert "textColor" not in r["bande"]
            assert r["hist"] == 1 and r["groups"] == [] and r["bw"] == 3200
            assert _toast(page) == _texte(page, "editor.toast.loaded_prefix") + "Alpha"
            assert page.erreurs == []
        finally:
            page.close()

    def test_les_fleches_orphelines_sont_ecartees_au_chargement(self, chromium, gabarit):
        fl = [{"id": "c1", "fromId": "s1", "toId": "s2"}, {"id": "c2", "fromId": "s1", "toId": "zz"}]
        page = self._ouvrir(chromium, gabarit, {LISTER: ["A"], "/cartography/api/load/A": _carto(connections=fl)})
        try:
            page.wait_for_selector("#load-list .load-item span", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-item span').click()")
            page.wait_for_function("() => state.shapes.length === 2", timeout=3000)
            assert page.evaluate("() => state.connections.map(c => c.id)") == ["c1"]
        finally:
            page.close()

    def test_toutes_les_bandes_supprimees_sont_restaurees_au_chargement(self, chromium, gabarit):
        bandes = [{"id": "b1", "label": "U", "color": "#f00", "height": 300, "deleted": True}]
        page = self._ouvrir(chromium, gabarit, {LISTER: ["A"], "/cartography/api/load/A": _carto(bands=bandes)})
        try:
            page.wait_for_selector("#load-list .load-item span", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-item span').click()")
            page.wait_for_function("() => state.shapes.length === 2", timeout=3000)
            assert page.evaluate("() => state.bands.map(b => b.deleted)") == [False]
        finally:
            page.close()

    def test_une_carto_en_erreur_n_est_pas_chargee(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: ["A"], "/cartography/api/load/A": {"error": "perdue"}})
        try:
            page.wait_for_selector("#load-list .load-item span", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-item span').click()")
            page.wait_for_function("() => document.getElementById('toast').textContent.includes('perdue')",
                                   timeout=3000)
            assert page.evaluate("() => state.shapes.length") == 3
            assert not _cache(page, "load-dialog")
        finally:
            page.close()

    def test_supprimer_confirme_envoie_la_suppression(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: ["A", "B b"]})
        page.on("dialog", lambda d: d.accept())
        try:
            page.wait_for_selector("#load-list .load-delete", timeout=3000)
            page.evaluate("() => document.querySelectorAll('#load-list .load-delete')[1].click()")
            page.wait_for_function("() => document.querySelectorAll('#load-list .load-item').length === 1",
                                   timeout=3000)
            assert ("DELETE", "/cartography/api/delete/B%20b", None) in page.ecrits
            assert page.evaluate("() => state.shapes.length") == 3
        finally:
            page.close()

    def test_supprimer_refuse_ne_supprime_rien(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: ["A"]})
        page.on("dialog", lambda d: d.dismiss())
        try:
            page.wait_for_selector("#load-list .load-delete", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-delete').click()")
            page.wait_for_timeout(200)
            assert page.ecrits == []
            assert page.evaluate("() => document.querySelectorAll('#load-list .load-item').length") == 1
        finally:
            page.close()

    def test_supprimer_la_derniere_relit_la_liste(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: ["Seule"]})
        page.on("dialog", lambda d: d.accept())
        try:
            page.wait_for_selector("#load-list .load-delete", timeout=3000)
            page.evaluate("() => document.querySelector('#load-list .load-delete').click()")
            page.wait_for_timeout(400)
            assert page.lus.count(LISTER) == 2
        finally:
            page.close()

    def test_la_croix_et_le_fond_ferment_la_fenetre(self, chromium, gabarit):
        page = self._ouvrir(chromium, gabarit, {LISTER: []})
        try:
            page.wait_for_selector("#load-list .load-empty", timeout=3000)
            _cliquer(page, "load-dialog-close")
            assert _cache(page, "load-dialog")
            page.evaluate("() => document.getElementById('load-dialog').classList.remove('hidden')")
            _cliquer(page, "load-dialog")
            assert _cache(page, "load-dialog")
        finally:
            page.close()

    def test_le_fond_de_la_fenetre_des_bandes_la_ferme(self, ed):
        ed.evaluate("() => document.getElementById('bands-dialog').classList.remove('hidden')")
        _cliquer(ed, "bands-dialog")
        assert _cache(ed, "bands-dialog")


# ══════════════════════════════════════════════════════════════════════════
# Retour avec des modifications non enregistrées
# ══════════════════════════════════════════════════════════════════════════

def _retour(page):
    page.evaluate("() => document.getElementById('btn-back-floating').click()")


def _modale(page):
    return page.evaluate("() => document.getElementById('unsaved-modal').style.display")


class TestRetourAvecModifications:
    def test_sans_modification_le_retour_part_directement(self, neuve):
        _retour(neuve)
        neuve.wait_for_url("**/activities/map", timeout=3000)
        assert "/activities/map" in neuve.lus

    def test_avec_modifications_la_fenetre_s_ouvre(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        assert _modale(neuve) == "flex"
        assert neuve.url.endswith("/cartography/editor")

    def test_annuler_reste_sur_l_editeur(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-btn-cancel")
        neuve.wait_for_timeout(200)
        assert _modale(neuve) == "none"
        assert neuve.evaluate("() => isDirty") is True
        assert "/activities/map" not in neuve.lus

    def test_echap_annule(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        neuve.keyboard.press("Escape")
        neuve.wait_for_timeout(200)
        assert _modale(neuve) == "none" and "/activities/map" not in neuve.lus

    def test_un_clic_sur_le_fond_annule(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-modal")
        neuve.wait_for_timeout(200)
        assert _modale(neuve) == "none" and "/activities/map" not in neuve.lus

    def test_un_clic_dans_la_carte_n_annule_pas(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        neuve.evaluate("() => document.querySelector('#unsaved-modal .unsaved-card').click()")
        assert _modale(neuve) == "flex"

    def test_abandonner_part_sans_enregistrer(self, neuve):
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-btn-discard")
        neuve.wait_for_url("**/activities/map", timeout=3000)
        assert not any(e[1] == SAUVER for e in neuve.ecrits)

    def test_enregistrer_puis_partir(self, neuve):
        _sauvegarde_reussie(neuve)
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-btn-save")
        neuve.wait_for_url("**/activities/map", timeout=3000)
        assert [e for e in neuve.ecrits if e[1] == SAUVER]

    def test_ctrl_s_enregistre_puis_part(self, neuve):
        _sauvegarde_reussie(neuve)
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        neuve.keyboard.press("Control+s")
        neuve.wait_for_url("**/activities/map", timeout=3000)
        assert len([e for e in neuve.ecrits if e[1] == SAUVER]) >= 1

    def test_un_enregistrement_refuse_retient_sur_la_page(self, neuve):
        _sauvegarde_reussie(neuve, {"ok": False, "error": "verrou"})
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-btn-save")
        neuve.wait_for_function("() => document.getElementById('toast').textContent.includes('verrou')",
                                timeout=3000)
        assert neuve.url.endswith("/cartography/editor")
        assert neuve.evaluate("() => isDirty") is True

    def test_la_fenetre_ne_garde_pas_l_ecoute_du_clavier(self, neuve):
        """Après un choix, Échap ne doit plus rien résoudre : l'écouteur est retiré."""
        neuve.evaluate("() => { isDirty = true; }")
        _retour(neuve)
        _cliquer(neuve, "unsaved-btn-cancel")
        neuve.evaluate("() => { document.getElementById('unsaved-modal').style.display = 'flex'; }")
        neuve.keyboard.press("Escape")
        assert _modale(neuve) == "flex"

    def test_quitter_la_page_avec_modifications_est_retenu(self, neuve):
        r = neuve.evaluate("""() => { isDirty = true;
          const ev = new Event('beforeunload', { cancelable: true });
          window.dispatchEvent(ev); return ev.defaultPrevented; }""")
        assert r is True

    def test_quitter_la_page_sans_modification_est_libre(self, neuve):
        r = neuve.evaluate("""() => { isDirty = false;
          const ev = new Event('beforeunload', { cancelable: true });
          window.dispatchEvent(ev); return ev.defaultPrevented; }""")
        assert r is False


# ══════════════════════════════════════════════════════════════════════════
# Constats : le gabarit et les branches d'init()
# ══════════════════════════════════════════════════════════════════════════

class TestConstatsDuGabarit:
    def test_le_menu_de_routage_n_existe_pas_dans_l_editeur(self, gabarit):
        """`init()` branche un menu « Connecter » (routage courbe/orthogonal)
        qui n'est plus dans le gabarit : la branche est morte. Le jour où il
        revient, ce test tombe et rappelle de le couvrir."""
        assert 'id="connect-tool-wrap"' not in gabarit
        assert "conn-routing-btn" not in gabarit

    def test_les_boutons_nouvelle_carto_et_charger_sont_caches(self, gabarit):
        """Ils existent (init() y pose ses écouteurs) mais sont masqués :
        seule la carto de l'entité se charge par l'interface."""
        import re
        for ident in ("btn-new-carto", "btn-load"):
            m = re.search(r'<button[^>]*id="%s"[^>]*>' % ident, gabarit)
            assert m and "display:none" in m.group(0)

    def test_chaque_bouton_branche_par_init_existe(self, gabarit):
        for ident in ("btn-close-left-panel", "btn-close-props", "btn-left-panel-open",
                      "btn-right-panel-open", "btn-group-create", "btn-add-pile", "btn-lasso-select",
                      "zoom-pill", "btn-new-carto", "btn-architect", "label-pos-slider", "btn-undo",
                      "btn-redo", "btn-fit", "btn-delete", "btn-export-svg", "btn-export-pdf",
                      "btn-export-carto", "btn-save", "btn-load", "btn-import-vsdx",
                      "vsdx-dialog-close", "vsdx-file-input", "vsdx-dropzone", "new-carto-dialog-close",
                      "new-carto-save", "new-carto-confirm", "load-dialog-close", "btn-back-floating",
                      "unsaved-btn-save", "unsaved-btn-discard", "unsaved-btn-cancel"):
            assert 'id="%s"' % ident in gabarit, ident

    def test_le_retour_vise_la_page_carte(self, gabarit):
        import re
        m = re.search(r'<a[^>]*id="btn-back-floating"[^>]*>', gabarit)
        assert m and 'href="/activities/map"' in m.group(0)
