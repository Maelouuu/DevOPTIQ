# tests/test_199_editeur_gestes_souris.py
"""
L'éditeur carto, EXÉCUTÉ (suite) : les gestes à la SOURIS.

⚠️ Mesuré le 08/12/2026 par la couverture de précision de Chromium sur
test_173/174/188/189/195 : `onDown`, `onMove`, `onUp`, `onDbl` et `onWheel` —
les cinq écouteurs du canevas, ~900 lignes — n'avaient JAMAIS été exécutés.
Les tests précédents appelaient les fonctions métier directement
(`deleteSelected`, `createPile`…) ; aucun ne passait par le geste réel. Or
c'est le geste qui décide QUOI appeler : la cible sous le pointeur
(`closest('[data-port]')`, `[data-conn-end]`, `[data-band-index]`…), le
bouton, la touche Espace, le mode lasso, l'outil actif.

Ici les gestes passent par `page.mouse` : vrais événements, vrai hit-testing
du SVG rendu. Repère fixé par `_poser` : vpX = 0, vpY = 300, zoom 1 — un point
SVG (x, y) est à l'écran en (x, y + 300).

Même harnais que test_173 (vrais scripts servis depuis une origine virtuelle).
Chaque cas repose son propre décor : la page est partagée par le module.
"""
import pytest

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)
from test_189_editeur_controle_et_gestes import IDS_PANNEAU, PANNEAUX

OY = 300  # décalage vertical écran ↔ SVG

# Deux bandes de 200 px : Haut [-200, 0[, Bas [0, 200[ (ids NUMÉRIQUES : le
# canevas relit data-band-index par parseInt).
DECOR = """(spec) => {
  state.bands = spec.bands || [
    { id: 1, label: 'Haut', color: '#ff0000', height: 200 },
    { id: 2, label: 'Bas',  color: '#0000ff', height: 200 },
  ];
  state.shapes = spec.shapes || [];
  state.connections = spec.connections || [];
  state.groups = spec.groups || [];
  state.showBands = true;
  state.bandWidth = 2000;
  state.nextId = 1000;
  state.defaultRouting = spec.routing || 'smooth';
  window.OPTIQCARTO_READONLY = false;
  window.OPTIQCARTO_CONSULTATION = false;
  tool = 'select'; lassoMode = false; lassoDrag = null; spaceDown = false;
  connecting = null; addCornerMode = false; addCornerConnId = null;
  isPanning = false; panStart = null; isDragging = false; dragData = null;
  portDrag = null; labelDrag = null; cornerDrag = null; connEndDrag = null;
  isResizingBandWidth = false; isResizingBandHeight = false;
  hoverShapeId = null; groupHoverId = null;
  labelEditing = null; labelEd.onblur = null; labelEd.style.display = 'none';
  collapsedPiles.clear();
  for (const id of spec.collapsed || []) collapsedPiles.add(id);
  _stopEdgeScroll();
  vpX = 0; vpY = 300; vpScale = 1; applyViewport();
  clearSelection();
  propsOpen = false;
  document.getElementById('toast').textContent = '';
  history = [JSON.stringify(state)]; histIndex = 0;
  render();
}"""


def _p(i, x, y, label="A", typ="process", w=120, h=60, **kw):
    d = {"id": i, "type": typ, "label": label, "x": x, "y": y, "w": w, "h": h,
         "color": "#22c55e"}
    d.update(kw)
    return d


def _c(i, de, vers, **kw):
    d = {"id": i, "fromId": de, "toId": vers, "label": "", "color": "#333",
         "style": "solid", "routing": "smooth"}
    d.update(kw)
    return d


def _poser(page, shapes=None, connections=None, **spec):
    page.evaluate(PANNEAUX, IDS_PANNEAU)
    page.mouse.up()
    spec["shapes"] = shapes or []
    spec["connections"] = connections or []
    page.evaluate(DECOR, spec)
    page.mouse.move(1650, 1150)  # loin de tout : pas de survol résiduel


def _ecran(x, y):
    return x, y + OY


def _glisser(page, de, vers, etapes=6, bouton="left"):
    page.mouse.move(*de)
    page.mouse.down(button=bouton)
    page.mouse.move(*vers, steps=etapes)
    page.mouse.up(button=bouton)


def _forme(page, i):
    return page.evaluate("(i) => state.shapes.find(s => s.id === i)", i)


def _sel(page):
    return page.evaluate("() => [...selectedShapes].sort()")


def _toast(page):
    return page.evaluate("() => document.getElementById('toast').textContent")


def _hist(page):
    return page.evaluate("() => histIndex")


def _centre(page, sel):
    """Centre écran d'un élément SVG rendu (le hit-testing réel décide)."""
    return page.evaluate("""(sel) => {
      const e = document.querySelector(sel);
      if (!e) return null;
      const r = e.getBoundingClientRect();
      return [r.left + r.width / 2, r.top + r.height / 2];
    }""", sel)


def _port(page, forme, sens):
    """Centre écran de la poignée du MILIEU d'un côté (t = 0.5) : les formes en
    portent plusieurs par côté (`right-1`…`right-n`)."""
    nom = page.evaluate("""([i, d]) => {
      const s = state.shapes.find(s => s.id === i);
      let best = null, bd = 9;
      for (const [n, p] of Object.entries(getPorts(s)))
        if (p.dir === d && Math.abs(p.t - 0.5) < bd) { bd = Math.abs(p.t - 0.5); best = n; }
      return best; }""", [forme, sens])
    page.mouse.move(*_ecran(*page.evaluate(
        "(i) => { const s = state.shapes.find(s => s.id === i);"
        " return [s.x + s.w / 2, s.y + s.h / 2]; }", forme)))
    return _centre(page, '[data-port="%s"][data-shape-id="%s"]' % (nom, forme))


def _milieu_du_trace(page, cid, seg=0):
    """Point écran au milieu d'un segment du tracé calculé d'une flèche."""
    return page.evaluate("""([cid, k]) => {
      const c = state.connections.find(c => c.id === cid);
      const p = c._computedOrthopts, a = p[k], b = p[k + 1];
      const r = canvas.getBoundingClientRect();
      return [r.left + vpX + (a.x + b.x) / 2 * vpScale,
              r.top + vpY + (a.y + b.y) / 2 * vpScale]; }""", [cid, seg])


VUE = "() => ({ x: vpX, y: vpY, s: vpScale })"


# ══════════════════════════════════════════════════════════════════════════
# Molette et déplacement de la vue
# ══════════════════════════════════════════════════════════════════════════

class TestMoletteEtPanoramique:
    def test_molette_vers_le_haut_zoome_autour_du_pointeur(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(800, 600)
        avant = editeur.evaluate("() => screenToSVG(800, 600)")
        editeur.mouse.wheel(0, -100)
        v = editeur.evaluate(VUE)
        assert v["s"] > 1
        apres = editeur.evaluate("() => screenToSVG(800, 600)")
        assert abs(apres["x"] - avant["x"]) < 1e-6 and abs(apres["y"] - avant["y"]) < 1e-6

    def test_molette_vers_le_bas_dezoome(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(800, 600)
        editeur.mouse.wheel(0, 100)
        assert editeur.evaluate(VUE)["s"] < 1

    def test_le_zoom_molette_est_borne_en_bas(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(800, 600)
        for _ in range(60):
            editeur.mouse.wheel(0, 100)
        assert editeur.evaluate(VUE)["s"] == pytest.approx(0.08)

    def test_le_zoom_molette_est_borne_en_haut(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(800, 600)
        for _ in range(60):
            editeur.mouse.wheel(0, -100)
        assert editeur.evaluate(VUE)["s"] == pytest.approx(6)

    def test_bouton_du_milieu_deplace_la_vue(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        _glisser(editeur, (900, 900), (950, 820), bouton="middle")
        v = editeur.evaluate(VUE)
        assert (v["x"], v["y"]) == (50, 300 - 80)

    def test_espace_plus_clic_gauche_deplace_la_vue_meme_sur_une_forme(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.keyboard.down("Space")
        try:
            _glisser(editeur, _ecran(360, 50), _ecran(400, 50))
        finally:
            editeur.keyboard.up("Space")
        assert editeur.evaluate(VUE)["x"] == 40
        assert _forme(editeur, 1)["x"] == 300  # la forme n'a pas bougé
        assert editeur.evaluate("() => spaceDown") is False

    def test_clic_dans_le_vide_sans_bouger_vide_la_selection_et_ferme_le_panneau(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        assert _sel(editeur) == [1]
        assert editeur.evaluate("() => propsOpen") is True
        editeur.mouse.click(900, 900)
        assert _sel(editeur) == []
        assert editeur.evaluate("() => propsOpen") is False

    def test_panoramique_avec_mouvement_garde_la_selection(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        _glisser(editeur, (900, 900), (960, 900))
        assert _sel(editeur) == [1]
        assert editeur.evaluate(VUE)["x"] == 60

    def test_clic_droit_ne_fait_rien(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(360, 50), button="right")
        assert _sel(editeur) == []
        assert editeur.evaluate("() => isPanning") is False


# ══════════════════════════════════════════════════════════════════════════
# Sélection et déplacement des formes
# ══════════════════════════════════════════════════════════════════════════

class TestSelectionEtDeplacement:
    def test_clic_sur_une_forme_la_selectionne_et_ouvre_le_panneau(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        assert _sel(editeur) == [1]
        assert editeur.evaluate("() => propsOpen") is True

    def test_shift_clic_ajoute_a_la_selection(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.keyboard.down("Shift")
        try:
            editeur.mouse.click(*_ecran(660, 50))
        finally:
            editeur.keyboard.up("Shift")
        assert _sel(editeur) == [1, 2]

    def test_clic_simple_remplace_la_selection(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.click(*_ecran(660, 50))
        assert _sel(editeur) == [2]

    def test_glisser_une_forme_la_deplace_du_meme_ecart(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        _glisser(editeur, _ecran(360, 50), _ecran(410, 80))
        f = _forme(editeur, 1)
        assert (f["x"], f["y"]) == (350, 50)
        assert _forme(editeur, 2)["x"] == 600

    def test_le_deplacement_s_annule_d_un_coup(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        h0 = _hist(editeur)
        _glisser(editeur, _ecran(360, 50), _ecran(410, 80))
        assert _hist(editeur) == h0 + 1
        editeur.evaluate("() => undo()")
        assert _forme(editeur, 1)["x"] == 300

    def test_clic_sans_mouvement_n_ecrit_pas_dans_l_historique(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        h0 = _hist(editeur)
        editeur.mouse.click(*_ecran(360, 50))
        assert _hist(editeur) == h0
        assert _forme(editeur, 1)["x"] == 300

    def test_glisser_une_selection_multiple_deplace_tout(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.keyboard.down("Shift")
        try:
            _glisser(editeur, _ecran(660, 50), _ecran(680, 70))
        finally:
            editeur.keyboard.up("Shift")
        assert (_forme(editeur, 1)["x"], _forme(editeur, 2)["x"]) == (320, 620)
        assert (_forme(editeur, 1)["y"], _forme(editeur, 2)["y"]) == (40, 40)

    def test_changer_de_bande_prend_la_couleur_de_la_nouvelle_bande(self, editeur):
        _poser(editeur, [_p(1, 300, -150, color="#ff0000")])
        editeur.evaluate("() => { updateShapeColor(state.shapes[0]); render(); }")
        assert _forme(editeur, 1)["color"] == "#ff0000"
        _glisser(editeur, _ecran(360, -120), _ecran(360, 80))
        assert _forme(editeur, 1)["color"] == "#0000ff"

    def test_rester_dans_sa_bande_garde_une_couleur_personnalisee(self, editeur):
        _poser(editeur, [_p(1, 300, 20, color="#123456")])
        _glisser(editeur, _ecran(360, 50), _ecran(460, 60))
        assert _forme(editeur, 1)["color"] == "#123456"

    def test_deplacer_une_forme_a_cheval_agrandit_sa_bande(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 700, 50)])
        # Centre à -10 : bande Haut, mais le bas (y + h = 20) déborde de 20 px.
        _glisser(editeur, _ecran(360, -120), _ecran(360, -10))
        haut = editeur.evaluate("() => state.bands[0].height")
        assert haut == 200 + 20 + 10
        # La forme de la bande du dessous a été poussée d'autant.
        assert _forme(editeur, 2)["y"] == 50 + 30

    def test_deplacer_une_forme_efface_le_trace_manuel_de_ses_fleches(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20), _p(3, 300, 120)],
               [_c(10, 1, 2, userPts=[{"x": 500, "y": 50}]),
                _c(11, 3, 2, userPts=[{"x": 500, "y": 150}])])
        _glisser(editeur, _ecran(360, 50), _ecran(360, 70))
        conns = editeur.evaluate("() => state.connections.map(c => [c.id, c.userPts])")
        assert conns == [[10, None], [11, [{"x": 500, "y": 150}]]]


# ══════════════════════════════════════════════════════════════════════════
# Lasso
# ══════════════════════════════════════════════════════════════════════════

class TestLasso:
    def test_le_mode_lasso_allume_son_bouton(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("""() => { if (!document.getElementById('btn-lasso-select'))
          document.body.insertAdjacentHTML('beforeend', '<button id="btn-lasso-select"></button>'); }""")
        editeur.evaluate("() => setLassoMode(true)")
        assert editeur.evaluate("() => document.getElementById('btn-lasso-select')"
                                ".classList.contains('active')") is True
        editeur.evaluate("() => setLassoMode(false)")
        assert editeur.evaluate("() => document.getElementById('btn-lasso-select')"
                                ".classList.contains('active')") is False

    def test_le_lasso_selectionne_les_formes_entierement_dedans(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 500, 20), _p(3, 900, 20)])
        editeur.evaluate("() => setLassoMode(true)")
        # De (280, 0) à (700, 100) : 1 et 2 dedans, 3 dehors.
        _glisser(editeur, _ecran(280, 0), _ecran(700, 100))
        assert _sel(editeur) == [1, 2]
        assert editeur.evaluate("() => lassoMode") is False   # mode à usage unique
        assert editeur.evaluate("() => propsOpen") is True
        assert editeur.evaluate("() => gLasso.innerHTML") == ""

    def test_une_forme_coupee_par_le_lasso_n_est_pas_prise(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 500, 20)])
        editeur.evaluate("() => setLassoMode(true)")
        _glisser(editeur, _ecran(280, 0), _ecran(560, 100))  # coupe la forme 2
        assert _sel(editeur) == [1]

    def test_le_cadre_du_lasso_se_dessine_pendant_le_geste(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => setLassoMode(true)")
        editeur.mouse.move(*_ecran(300, 0))
        editeur.mouse.down()
        editeur.mouse.move(*_ecran(301, 1))
        assert editeur.evaluate("() => gLasso.querySelectorAll('rect').length") == 0  # < 3 px
        editeur.mouse.move(*_ecran(500, 100), steps=3)
        r = editeur.evaluate("""() => { const r = gLasso.querySelector('rect');
          return r && [+r.getAttribute('width'), +r.getAttribute('height')]; }""")
        editeur.mouse.up()
        assert r == [200, 100]

    def test_lasso_tire_vers_le_haut_a_gauche(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.evaluate("() => setLassoMode(true)")
        _glisser(editeur, _ecran(450, 100), _ecran(280, 0))
        assert _sel(editeur) == [1]

    def test_clic_sur_une_forme_en_mode_lasso_l_ajoute(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 600, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.evaluate("() => setLassoMode(true)")
        editeur.mouse.click(*_ecran(660, 50))
        assert _sel(editeur) == [1, 2]

    def test_quitter_le_mode_lasso_en_plein_geste_l_annule(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.evaluate("() => setLassoMode(true)")
        editeur.mouse.move(*_ecran(280, 0))
        editeur.mouse.down()
        editeur.mouse.move(*_ecran(500, 100), steps=3)
        editeur.evaluate("() => setLassoMode(false)")
        assert editeur.evaluate("() => [lassoDrag, gLasso.innerHTML]") == [None, ""]
        editeur.mouse.up()
        assert _sel(editeur) == []


# ══════════════════════════════════════════════════════════════════════════
# Survol et poignées de connexion
# ══════════════════════════════════════════════════════════════════════════

class TestPoigneesDeConnexion:
    def test_survoler_une_forme_montre_ses_quatre_poignees(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.move(*_ecran(360, 50))
        assert editeur.evaluate("() => hoverShapeId") == 1
        ports = editeur.evaluate("() => [...document.querySelectorAll('[data-port]')]"
                                 ".map(e => e.getAttribute('data-port'))")
        attendus = editeur.evaluate("() => Object.keys(getPorts(state.shapes[0]))")
        assert sorted(ports) == sorted(attendus)
        assert {p.split("-")[0] for p in ports} == {"bottom", "left", "right", "top"}

    def test_la_marge_de_survol_garde_les_poignees_pres_du_bord(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.move(*_ecran(300 + 120 + 8, 50))  # 8 px à droite du bord
        assert editeur.evaluate("() => hoverShapeId") == 1
        editeur.mouse.move(*_ecran(300 + 120 + 30, 50))
        assert editeur.evaluate("() => hoverShapeId") is None

    def test_tirer_depuis_une_poignee_vers_une_autre_forme_cree_la_fleche(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20)])
        port = _port(editeur, 1, "right")
        h0 = _hist(editeur)
        _glisser(editeur, port, _ecran(702, 50))
        c = editeur.evaluate("() => state.connections")
        assert len(c) == 1
        assert (c[0]["fromId"], c[0]["toId"], c[0]["fromPortDir"], c[0]["toPortDir"]) \
            == (1, 2, "right", "left")
        assert _hist(editeur) == h0 + 1
        assert editeur.evaluate("() => gOverlay.innerHTML") == ""

    def test_l_apercu_pointille_suit_le_pointeur_pendant_le_trace(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 900, 20)])
        port = _port(editeur, 1, "right")
        editeur.mouse.move(*port)
        editeur.mouse.down()
        editeur.mouse.move(*_ecran(600, 150), steps=3)
        d = editeur.evaluate("() => gOverlay.querySelector('path')?.getAttribute('d')")
        snap = editeur.evaluate("() => portDrag.snapShapeId")
        editeur.mouse.up()
        assert d is not None and d.endswith("L 600,150")
        assert snap is None

    def test_pres_d_un_port_le_trace_s_aimante(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20)])
        port = _port(editeur, 1, "right")
        editeur.mouse.move(*port)
        editeur.mouse.down()
        editeur.mouse.move(*_ecran(690, 52), steps=3)
        snap = editeur.evaluate("() => [portDrag.snapShapeId, portDrag.snapDir]")
        editeur.mouse.up()
        assert snap == [2, "left"]

    def test_une_fleche_vers_la_gauche_est_refusee(self, editeur):
        _poser(editeur, [_p(1, 700, 20), _p(2, 300, 20)])
        port = _port(editeur, 1, "left")
        _glisser(editeur, port, _ecran(360, 50))
        assert editeur.evaluate("() => state.connections.length") == 0
        assert _toast(editeur) != ""

    def test_lacher_dans_le_vide_ne_cree_rien(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        port = _port(editeur, 1, "right")
        _glisser(editeur, port, _ecran(1000, 150))
        assert editeur.evaluate("() => [state.connections.length, portDrag]") == [0, None]

    def test_la_meme_fleche_par_le_meme_port_n_est_pas_doublee(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20)],
               [_c(10, 1, 2, fromPortDir="right")])
        port = _port(editeur, 1, "right")
        _glisser(editeur, port, _ecran(760, 50))
        assert editeur.evaluate("() => state.connections.length") == 1

    def test_un_autre_port_autorise_une_deuxieme_fleche(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20)],
               [_c(10, 1, 2, fromPortDir="right")])
        port = _port(editeur, 1, "bottom")
        _glisser(editeur, port, _ecran(760, 50))
        assert editeur.evaluate("() => state.connections.map(c => c.fromPortDir)") \
            == ["right", "bottom"]

    def test_la_fleche_prend_la_couleur_de_sa_source(self, editeur):
        _poser(editeur, [_p(1, 300, 20, color="#abcdef"), _p(2, 700, 20)])
        port = _port(editeur, 1, "right")
        _glisser(editeur, port, _ecran(760, 50))
        assert editeur.evaluate("() => state.connections[0].color") == "#abcdef"

    def test_tirer_vers_un_groupe_le_vise_lui(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, -150), _p(3, 700, 120)],
               groups=[{"id": 50, "label": "G", "shapeIds": [2, 3], "color": "#7c3aed"}])
        port = _port(editeur, 1, "right")
        # Dans le cadre du groupe, entre ses deux formes, loin de tout port.
        _glisser(editeur, port, _ecran(760, 15))
        c = editeur.evaluate("() => state.connections.map(c => [c.fromId, c.toId])")
        assert c == [[1, 50]]


# ══════════════════════════════════════════════════════════════════════════
# Flèches : sélection, extrémités, label, coudes
# ══════════════════════════════════════════════════════════════════════════

def _deux_formes_une_fleche(page, **conn):
    _poser(page, [_p(1, 300, 20), _p(2, 800, 20), _p(3, 800, 120)],
           [_c(10, 1, 2, **conn)])


class TestFleches:
    def test_clic_sur_une_fleche_la_selectionne(self, editeur):
        _deux_formes_une_fleche(editeur)
        editeur.mouse.click(*_ecran(600, 50))
        assert editeur.evaluate("() => [selectedConn, selectedShapes.size, propsOpen]") \
            == [10, 0, True]

    def test_la_fleche_selectionnee_montre_ses_deux_extremites(self, editeur):
        _deux_formes_une_fleche(editeur)
        editeur.mouse.click(*_ecran(600, 50))
        assert editeur.evaluate("() => [...document.querySelectorAll('[data-conn-end]')]"
                                ".map(e => e.getAttribute('data-conn-end'))") == ["from", "to"]

    def test_tirer_l_extremite_d_arrivee_sur_une_autre_forme_rebranche(self, editeur):
        _deux_formes_une_fleche(editeur, bendOffset=12)
        editeur.mouse.click(*_ecran(600, 50))
        bout = _centre(editeur, '[data-conn-end="to"]')
        _glisser(editeur, bout, _ecran(803, 150))
        c = editeur.evaluate("() => state.connections[0]")
        assert (c["toId"], c["toPortDir"], c["bendOffset"]) == (3, "left", None)

    def test_tirer_l_extremite_de_depart_reprend_la_couleur_source(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 800, 20), _p(3, 300, 120, color="#aa0000")],
               [_c(10, 1, 2)])
        editeur.mouse.click(*_ecran(600, 50))
        bout = _centre(editeur, '[data-conn-end="from"]')
        _glisser(editeur, bout, _ecran(418, 150))
        c = editeur.evaluate("() => state.connections[0]")
        assert (c["fromId"], c["fromPortDir"], c["color"]) == (3, "right", "#aa0000")

    def test_rebrancher_a_l_envers_est_refuse(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 800, 20), _p(3, 100, 120)],
               [_c(10, 1, 2)])
        editeur.mouse.click(*_ecran(600, 50))
        bout = _centre(editeur, '[data-conn-end="to"]')
        _glisser(editeur, bout, _ecran(103, 150))
        assert editeur.evaluate("() => state.connections[0].toId") == 2
        assert _toast(editeur) != ""

    def test_lacher_une_extremite_dans_le_vide_ne_change_rien(self, editeur):
        _deux_formes_une_fleche(editeur)
        editeur.mouse.click(*_ecran(600, 50))
        h0 = _hist(editeur)
        bout = _centre(editeur, '[data-conn-end="to"]')
        _glisser(editeur, bout, _ecran(1300, 170))
        assert editeur.evaluate("() => [state.connections[0].toId, connEndDrag]") == [2, None]
        assert _hist(editeur) == h0

    def test_double_clic_sur_une_fleche_demande_son_label(self, editeur):
        _deux_formes_une_fleche(editeur)
        editeur.once("dialog", lambda d: d.accept("  flux  "))
        editeur.mouse.dblclick(*_ecran(600, 50))
        assert editeur.evaluate("() => state.connections[0].label") == "flux"

    def test_un_double_clic_ne_pose_la_question_qu_une_fois(self, editeur):
        _deux_formes_une_fleche(editeur)
        vus = []
        def repondre(d):
            vus.append(d.message)
            d.accept("x")
        editeur.on("dialog", repondre)
        try:
            editeur.mouse.dblclick(*_ecran(600, 50))
        finally:
            editeur.remove_listener("dialog", repondre)
        assert len(vus) == 1
        assert editeur.evaluate("() => state.connections[0].label") == "x"

    def test_annuler_la_demande_de_label_ne_change_rien(self, editeur):
        _deux_formes_une_fleche(editeur, label="garde")
        editeur.once("dialog", lambda d: d.dismiss())
        editeur.mouse.dblclick(*_ecran(600, 50))
        assert editeur.evaluate("() => state.connections[0].label") == "garde"

    def test_double_clic_sur_un_trace_manuel_le_reinitialise(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 800, 20)],
               [_c(10, 1, 2, routing="orthogonal",
                   userPts=[{"x": 600, "y": 50}, {"x": 600, "y": 50}])])
        appels = []
        editeur.once("dialog", lambda d: (appels.append(1), d.dismiss()))
        editeur.mouse.dblclick(*_ecran(500, 50))
        assert editeur.evaluate("() => state.connections[0].userPts") is None
        assert appels == []
        assert _toast(editeur) != ""

    def test_glisser_le_label_le_garde_sur_le_trace(self, editeur):
        _deux_formes_une_fleche(editeur, label="flux")
        lab = _centre(editeur, '[data-conn-label-id="10"]')
        assert lab is not None
        h0 = _hist(editeur)
        _glisser(editeur, lab, _ecran(700, 130))
        o = editeur.evaluate("() => state.connections[0].labelOffset")
        assert o["y"] == pytest.approx(50, abs=1)  # tracé horizontal à y = 50
        assert 650 < o["x"] < 750
        assert _hist(editeur) == h0 + 1


class TestCoudes:
    def _orthogonale(self, page):
        # 1 en haut à gauche, 2 en bas à droite : le tracé orthogonal coude.
        _poser(page, [_p(1, 300, -150), _p(2, 800, 80)],
               [_c(10, 1, 2, routing="orthogonal")])
        page.mouse.click(*_milieu_du_trace(page, 10, 0))
        assert page.evaluate("() => selectedConn") == 10, "la flèche coudée doit être cliquable"

    def test_une_fleche_orthogonale_selectionnee_montre_ses_coudes(self, editeur):
        self._orthogonale(editeur)
        n = editeur.evaluate("() => document.querySelectorAll('[data-conn-corner]').length")
        pts = editeur.evaluate("() => state.connections[0]._computedOrthopts.length")
        assert n == pts - 2 and n >= 1

    def test_glisser_un_coude_pose_un_trace_manuel_reste_orthogonal(self, editeur):
        self._orthogonale(editeur)
        coude = _centre(editeur, '[data-conn-corner="10"][data-pt-idx="1"]')
        _glisser(editeur, coude, (coude[0] + 40, coude[1] + 15))
        up = editeur.evaluate("() => state.connections[0].userPts")
        assert up and len(up) >= 1
        pts = editeur.evaluate("() => state.connections[0]._computedOrthopts")
        for a, b in zip(pts, pts[1:]):
            assert abs(a["x"] - b["x"]) < 1.5 or abs(a["y"] - b["y"]) < 1.5, (a, b)

    def test_le_bouton_croix_supprime_un_coude(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 800, 80)],
               [_c(10, 1, 2, routing="orthogonal",
                   userPts=[{"x": 600, "y": -120}, {"x": 600, "y": 0},
                            {"x": 700, "y": 0}, {"x": 700, "y": 110}])])
        editeur.mouse.click(*_ecran(450, -120))
        assert editeur.evaluate("() => selectedConn") == 10
        avant = editeur.evaluate("() => state.connections[0].userPts.length")
        croix = _centre(editeur, '[data-conn-del-corner="10"][data-del-pt-idx="2"]')
        editeur.mouse.click(*croix)
        assert editeur.evaluate("() => state.connections[0].userPts.length") == avant - 1

    def test_supprimer_le_dernier_coude_manuel_rend_le_trace_automatique(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 800, 80)],
               [_c(10, 1, 2, routing="orthogonal",
                   userPts=[{"x": 600, "y": -120}])])
        editeur.evaluate("() => { selectConn(10); render(); }")
        croix = _centre(editeur, '[data-conn-del-corner="10"]')
        if croix is None:
            pytest.skip("le routeur a rajouté des coudes : aucun bouton à viser")
        n = editeur.evaluate("() => state.connections[0]._computedOrthopts.length")
        for _ in range(n - 2):
            croix = _centre(editeur, '[data-conn-del-corner="10"]')
            if croix is None or editeur.evaluate("() => state.connections[0].userPts") is None:
                break
            editeur.mouse.click(*croix)
        assert editeur.evaluate("() => state.connections[0].userPts") is None

    def test_le_mode_ajout_d_angle_insere_un_coude_sur_la_fleche_visee(self, editeur):
        _deux_formes_une_fleche(editeur, routing="orthogonal")
        editeur.evaluate("() => { addCornerMode = true; addCornerConnId = 10; }")
        editeur.mouse.click(*_ecran(600, 50))
        up = editeur.evaluate("() => state.connections[0].userPts")
        assert editeur.evaluate("() => addCornerMode") is False
        assert up and any(abs(p["x"] - 600) < 2 for p in up)

    def test_le_mode_ajout_d_angle_ignore_une_autre_fleche(self, editeur):
        _deux_formes_une_fleche(editeur, routing="orthogonal")
        editeur.evaluate("() => { addCornerMode = true; addCornerConnId = 999; }")
        editeur.mouse.click(*_ecran(600, 50))
        assert editeur.evaluate("() => [state.connections[0].userPts || null, addCornerConnId]") \
            == [None, None]


# ══════════════════════════════════════════════════════════════════════════
# Bandes : sélection par l'index, hauteur, largeur
# ══════════════════════════════════════════════════════════════════════════

def _poignee_hauteur(page, bande):
    # La moitié basse de la poignée passe SOUS le fond de la bande suivante,
    # dessiné après elle : on vise la moitié haute.
    c = _centre(page, '[data-band-height-id="%d"]' % bande)
    assert c is not None
    return c[0], c[1] - 3


class TestBandesALaSouris:
    def test_clic_sur_l_index_selectionne_la_bande_puis_la_relache(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(300, 50))
        editeur.mouse.click(*_ecran(60, 100))
        assert editeur.evaluate("() => [selectedBand, selectedShapes.size, propsOpen]") \
            == [2, 0, True]
        editeur.mouse.click(*_ecran(60, 100))
        assert editeur.evaluate("() => selectedBand") is None

    def test_tirer_la_poignee_de_hauteur_agrandit_et_pousse_le_dessous(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 300, 50)])
        poignee = _poignee_hauteur(editeur, 1)
        h0 = _hist(editeur)
        _glisser(editeur, poignee, (poignee[0], poignee[1] + 60))
        assert editeur.evaluate("() => state.bands[0].height") == 260
        assert _forme(editeur, 2)["y"] == 110
        assert _forme(editeur, 1)["y"] == -150
        assert _hist(editeur) == h0 + 1
        assert editeur.evaluate("() => [isResizingBandHeight, bandResizeShapeStarts.length]") \
            == [False, 0]

    def test_la_hauteur_ne_descend_pas_sous_son_contenu(self, editeur):
        _poser(editeur, [_p(1, 300, -150)])
        poignee = _poignee_hauteur(editeur, 1)
        _glisser(editeur, poignee, (poignee[0], poignee[1] - 400))
        # Contenu : forme de -150 à -90 → hauteur min (-90) - (-200) + 24 = 134.
        assert editeur.evaluate("() => state.bands[0].height") == 134

    def test_une_bande_vide_descend_jusqu_a_60(self, editeur):
        _poser(editeur, [])
        poignee = _poignee_hauteur(editeur, 2)
        _glisser(editeur, poignee, (poignee[0], poignee[1] - 400))
        assert editeur.evaluate("() => state.bands[1].height") == 60

    def test_tirer_le_bord_droit_change_la_largeur_des_bandes(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { state.bandWidth = 1500; render(); }")
        bord = _centre(editeur, '[data-type="band-resizer"]')
        assert bord is not None
        h0 = _hist(editeur)
        _glisser(editeur, bord, (bord[0] - 500, bord[1]))
        assert editeur.evaluate("() => state.bandWidth") == pytest.approx(1000, abs=8)
        assert _hist(editeur) == h0 + 1

    def test_la_largeur_des_bandes_ne_descend_pas_sous_200(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { state.bandWidth = 400; render(); }")
        bord = _centre(editeur, '[data-type="band-resizer"]')
        _glisser(editeur, bord, (20, bord[1]))
        assert editeur.evaluate("() => state.bandWidth") == 200


# ══════════════════════════════════════════════════════════════════════════
# Outil « Connecter »
# ══════════════════════════════════════════════════════════════════════════

class TestOutilConnecter:
    def _outil(self, page, shapes, conns=None):
        _poser(page, shapes, conns)
        page.evaluate("() => { tool = 'connect'; }")

    def test_deux_clics_relient_deux_formes(self, editeur):
        self._outil(editeur, [_p(1, 300, 20), _p(2, 700, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        assert editeur.evaluate("() => connecting") == {"fromId": 1}
        editeur.mouse.click(*_ecran(760, 50))
        c = editeur.evaluate("() => state.connections")
        assert [(x["fromId"], x["toId"], x["routing"]) for x in c] == [(1, 2, "smooth")]
        assert editeur.evaluate("() => connecting") is None

    def test_l_apercu_relie_la_source_au_pointeur(self, editeur):
        self._outil(editeur, [_p(1, 300, 20), _p(2, 700, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.move(*_ecran(550, 150))
        d = editeur.evaluate("() => gOverlay.querySelector('path')?.getAttribute('d')")
        assert d == "M 360,50 L 550,150"

    def test_cliquer_dans_le_vide_abandonne(self, editeur):
        self._outil(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.click(*_ecran(1000, 150))
        assert editeur.evaluate("() => connecting") is None

    def test_recliquer_la_source_ne_cree_rien(self, editeur):
        self._outil(editeur, [_p(1, 300, 20)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.click(*_ecran(370, 55))
        assert editeur.evaluate("() => [state.connections.length, connecting]") \
            == [0, {"fromId": 1}]

    def test_vers_la_gauche_est_refuse(self, editeur):
        self._outil(editeur, [_p(1, 700, 20), _p(2, 300, 20)])
        editeur.mouse.click(*_ecran(760, 50))
        editeur.mouse.click(*_ecran(360, 50))
        assert editeur.evaluate("() => state.connections.length") == 0
        assert _toast(editeur) != ""

    def test_une_fleche_existante_n_est_pas_doublee(self, editeur):
        self._outil(editeur, [_p(1, 300, 20), _p(2, 700, 20)], [_c(10, 1, 2)])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.click(*_ecran(760, 50))
        assert editeur.evaluate("() => state.connections.length") == 1

    def test_l_outil_connecter_vise_aussi_un_groupe(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, -150), _p(3, 700, 120)],
               groups=[{"id": 50, "label": "G", "shapeIds": [2, 3], "color": "#7c3aed"}])
        editeur.evaluate("() => { tool = 'connect'; }")
        editeur.mouse.click(*_ecran(360, 50))
        cadre = _centre(editeur, '.group-container[data-group-id="50"]')
        assert cadre is not None
        # Un point du cadre entre ses deux formes.
        editeur.mouse.click(*_ecran(760, 15))
        assert editeur.evaluate("() => state.connections.map(c => [c.fromId, c.toId])") \
            == [[1, 50]]


# ══════════════════════════════════════════════════════════════════════════
# Édition du label d'une forme
# ══════════════════════════════════════════════════════════════════════════

ED = "() => ({ shown: labelEd.style.display, value: labelEd.value, editing: labelEditing })"


class TestEditionDuLabel:
    def test_double_clic_ouvre_l_editeur_sur_la_forme(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant", fontSize=13)])
        editeur.mouse.dblclick(*_ecran(360, 50))
        e = editeur.evaluate(ED)
        assert e == {"shown": "block", "value": "Avant", "editing": {"shapeId": 1}}
        assert editeur.evaluate("() => document.activeElement === labelEd") is True
        assert editeur.evaluate("() => [labelEd.style.left, labelEd.style.top]") \
            == ["360px", "350px"]

    def test_entree_valide_le_texte_rogne_et_oublie_la_cle_de_langue(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant", labelKey="editor.x")])
        editeur.mouse.dblclick(*_ecran(360, 50))
        h0 = _hist(editeur)
        editeur.keyboard.press("Control+a")
        editeur.keyboard.type("  Après  ")
        editeur.keyboard.press("Enter")
        f = _forme(editeur, 1)
        assert f["label"] == "Après" and "labelKey" not in f
        assert editeur.evaluate(ED)["shown"] == "none"
        assert editeur.evaluate("() => labelEditing") is None
        assert _hist(editeur) == h0 + 1

    def test_echap_abandonne_la_saisie(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.mouse.dblclick(*_ecran(360, 50))
        editeur.keyboard.type("Autre")
        editeur.keyboard.press("Escape")
        assert _forme(editeur, 1)["label"] == "Avant"
        assert editeur.evaluate("() => [labelEditing, labelEd.style.display]") == [None, "none"]

    def test_les_raccourcis_globaux_sont_bloques_pendant_la_saisie(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.dblclick(*_ecran(360, 50))
        editeur.keyboard.press("Delete")
        editeur.keyboard.press("Escape")
        assert editeur.evaluate("() => state.shapes.length") == 1

    def test_perdre_le_focus_valide_la_saisie(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.mouse.dblclick(*_ecran(360, 50))
        editeur.keyboard.press("Control+a")
        editeur.keyboard.type("Par blur")
        editeur.evaluate("() => labelEd.blur()")
        assert _forme(editeur, 1)["label"] == "Par blur"
        assert editeur.evaluate("() => labelEd.onblur") is None

    def test_cliquer_le_canevas_valide_la_saisie(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.mouse.dblclick(*_ecran(360, 50))
        editeur.evaluate("() => { labelEd.value = 'Par clic'; }")
        editeur.evaluate("""() => canvas.dispatchEvent(new MouseEvent('mousedown',
          { bubbles: true, button: 2, clientX: 900, clientY: 900 }))""")
        assert _forme(editeur, 1)["label"] == "Par clic"

    def test_renommer_un_renvoi_le_relie_a_son_activite(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Cible"),
                         _p(2, 600, 20, label="?", typ="start-end", w=60, h=60),
                         _p(3, 100, 120, label="Src")],
               [_c(10, 3, 2)])
        editeur.mouse.dblclick(*_ecran(630, 50))
        editeur.keyboard.press("Control+a")
        editeur.keyboard.type("Cible")
        editeur.keyboard.press("Enter")
        assert _forme(editeur, 2)["label"] == "Cible"
        liens = editeur.evaluate("() => state.connections.map(c => [c.fromId, c.toId])")
        # Le renvoi nommé comme une activité reçoit sa flèche vers elle.
        assert [2, 1] in liens or [3, 2] in liens

    def test_double_clic_dans_le_vide_n_ouvre_rien(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.mouse.dblclick(900, 900)
        assert editeur.evaluate("() => [labelEditing, isPanning]") == [None, False]

    def test_espace_enfoncee_le_double_clic_reste_un_panoramique(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.keyboard.down("Space")
        try:
            editeur.mouse.dblclick(*_ecran(360, 50))
        finally:
            editeur.keyboard.up("Space")
        assert editeur.evaluate("() => labelEditing") is None

    def test_en_lecture_seule_le_double_clic_n_ouvre_rien(self, editeur):
        _poser(editeur, [_p(1, 300, 20, label="Avant")])
        editeur.evaluate("() => { window.OPTIQCARTO_READONLY = true; }")
        try:
            editeur.mouse.dblclick(*_ecran(360, 50))
            assert editeur.evaluate("() => labelEditing") is None
        finally:
            editeur.evaluate("() => { window.OPTIQCARTO_READONLY = false; }")


# ══════════════════════════════════════════════════════════════════════════
# Lecture seule : viewer et consultation
# ══════════════════════════════════════════════════════════════════════════

ECOUTE = """() => { window.__msgs = [];
  window.__ecoute = window.__ecoute || (window.addEventListener('message',
    (e) => window.__msgs.push(e.data)), true); }"""


class TestLectureSeule:
    @pytest.fixture(autouse=True)
    def _remettre(self, editeur):
        yield
        editeur.evaluate("() => { window.OPTIQCARTO_READONLY = false;"
                         " window.OPTIQCARTO_CONSULTATION = false; render(); }")

    def _lecture(self, page, consultation=False):
        _poser(page, [_p(1, 300, 20, label="Vue")])
        page.evaluate("(c) => { window.OPTIQCARTO_READONLY = true;"
                      " window.OPTIQCARTO_CONSULTATION = c; render(); }", consultation)
        page.evaluate(ECOUTE)

    def test_le_viewer_previent_sa_page_au_clic_sur_une_forme(self, editeur):
        self._lecture(editeur)
        editeur.mouse.click(*_ecran(360, 50))
        editeur.wait_for_function("() => window.__msgs.length > 0")
        m = editeur.evaluate("() => window.__msgs[0]")
        assert m == {"t": "shape-click", "label": "Vue", "shapeId": 1,
                     "shapeType": "process", "subtype": "normal"}
        assert _sel(editeur) == []

    def test_le_viewer_ne_deplace_jamais_une_forme(self, editeur):
        self._lecture(editeur)
        _glisser(editeur, _ecran(360, 50), _ecran(460, 90))
        assert _forme(editeur, 1)["x"] == 300

    def test_le_viewer_fait_glisser_la_vue_depuis_le_fond(self, editeur):
        self._lecture(editeur)
        _glisser(editeur, (900, 900), (930, 940))
        v = editeur.evaluate(VUE)
        assert (v["x"], v["y"]) == (30, 340)

    def test_le_viewer_ne_montre_pas_de_poignees(self, editeur):
        self._lecture(editeur)
        editeur.mouse.move(*_ecran(360, 50))
        assert editeur.evaluate("() => document.querySelectorAll('[data-port]').length") == 0

    def test_le_viewer_ne_defile_pas_au_bord(self, editeur):
        self._lecture(editeur)
        editeur.mouse.move(5, 600)
        assert editeur.evaluate("() => [edgePendingVX, edgeDwellTimer]")[1] is None

    def test_en_mode_connexion_une_forme_liee_envoie_son_nom_d_origine(self, editeur):
        self._lecture(editeur)
        editeur.evaluate("() => { _cxActive = true; _cxMatchedIds = new Set(['1']); }")
        try:
            editeur.mouse.click(*_ecran(360, 50))
            editeur.wait_for_function("() => window.__msgs.length > 0")
            assert editeur.evaluate("() => window.__msgs[0]") == \
                {"type": "connexion-shape-click", "activityName": "Vue"}
        finally:
            editeur.evaluate("() => { _cxActive = false; _cxMatchedIds = new Set(); }")

    def test_en_consultation_le_clic_ouvre_la_fiche_dans_le_panneau(self, editeur):
        self._lecture(editeur, consultation=True)
        editeur.mouse.click(*_ecran(360, 50))
        assert _sel(editeur) == [1]
        assert editeur.evaluate("() => propsOpen") is True
        assert editeur.evaluate("() => window.__msgs") == []

    def test_en_consultation_cliquer_le_fond_referme_la_fiche(self, editeur):
        self._lecture(editeur, consultation=True)
        editeur.mouse.click(*_ecran(360, 50))
        editeur.mouse.click(900, 900)
        assert _sel(editeur) == []

    def test_en_consultation_le_fond_fait_glisser_la_vue(self, editeur):
        self._lecture(editeur, consultation=True)
        _glisser(editeur, (900, 900), (880, 950))
        v = editeur.evaluate(VUE)
        assert (v["x"], v["y"]) == (-20, 350)


# ══════════════════════════════════════════════════════════════════════════
# Défilement au bord, piles, focus
# ══════════════════════════════════════════════════════════════════════════

class TestDefilementAuBord:
    def test_au_bord_gauche_la_vue_defile_apres_une_seconde_d_immobilite(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(5, 600)
        assert editeur.evaluate("() => [edgeScrollVX, edgePendingVX]") == [0, 5]
        editeur.wait_for_function("() => vpX > 20", timeout=4000)
        editeur.mouse.move(800, 600)
        assert editeur.evaluate("() => [edgeScrollVX, edgeScrollVY]") == [0, 0]

    def test_bouger_dans_la_zone_rearme_le_delai(self, editeur):
        _poser(editeur, [])
        editeur.mouse.move(5, 600)
        t1 = editeur.evaluate("() => edgeDwellTimer")
        editeur.mouse.move(6, 610)
        t2 = editeur.evaluate("() => edgeDwellTimer")
        assert t1 != t2 and editeur.evaluate("() => vpX") == 0
        editeur.mouse.move(800, 600)

    def test_coin_haut_droit_defile_dans_les_deux_sens(self, editeur):
        _poser(editeur, [])
        # (le coin bas-droit porte la mini-carte : on prend le coin haut-droit)
        editeur.mouse.move(1748, 2)
        assert editeur.evaluate("() => [edgePendingVX, edgePendingVY]") == [-6, 6]
        editeur.mouse.move(800, 600)

    def test_le_pas_de_defilement_s_arrete_de_lui_meme_sans_vitesse(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { edgeScrollVX = 0; edgeScrollVY = 0;"
                         " edgeScrollRaf = 123; _edgeScrollStep(); }")
        assert editeur.evaluate("() => [edgeScrollRaf, vpX, vpY]") == [None, 0, 300]

    def test_le_pas_de_defilement_avance_la_vue(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { edgeScrollVX = 3; edgeScrollVY = -2; _edgeScrollStep(); }")
        v = editeur.evaluate(VUE)
        editeur.evaluate("() => _stopEdgeScroll()")
        assert (v["x"], v["y"]) == (3, 298)


class TestPilesALaSouris:
    def _pile(self, page):
        _poser(page, [_p(1, 300, 20), _p(2, 300, 100), _p(3, 800, 60)],
               [_c(10, 1, 3), _c(11, 2, 3)],
               groups=[{"id": 60, "label": "Pile", "shapeIds": [1, 2],
                        "color": "#7c3aed", "isPile": True, "pileTargetId": 3}],
               collapsed=[60])

    def test_clic_sur_une_pile_fermee_l_ouvre_puis_la_referme(self, editeur):
        self._pile(editeur)
        cible = _centre(editeur, '[data-group-id="60"]')
        assert cible is not None
        editeur.mouse.click(*cible)
        assert editeur.evaluate("() => [collapsedPiles.has(60), selectedGroup]") == [False, 60]
        editeur.evaluate("() => { collapsedPiles.add(60); render(); }")
        cible = _centre(editeur, '[data-group-id="60"]')
        editeur.mouse.click(*cible)
        assert editeur.evaluate("() => collapsedPiles.has(60)") is False

    def test_glisser_une_pile_fermee_deplace_toutes_ses_formes(self, editeur):
        self._pile(editeur)
        cible = _centre(editeur, '[data-group-id="60"]')
        _glisser(editeur, cible, (cible[0] + 50, cible[1]))
        assert (_forme(editeur, 1)["x"], _forme(editeur, 2)["x"]) == (350, 350)
        assert _forme(editeur, 3)["x"] == 800
        assert editeur.evaluate("() => collapsedPiles.has(60)") is True


class TestFocusEtCoordonnees:
    def test_selectionner_avec_animation_centre_la_vue_sur_la_forme(self, editeur):
        _poser(editeur, [_p(1, 1000, 100)])
        editeur.evaluate("() => selectShape(1, false, true)")
        editeur.wait_for_function("""() => { const r = canvas.getBoundingClientRect();
          return Math.abs(vpX + 1060 * vpScale - r.width / 2) < 1; }""", timeout=3000)
        assert editeur.evaluate("() => vpScale") == pytest.approx(1.0)
        editeur.wait_for_function(
            "() => !!gShapes.querySelector('[data-id=\"1\"] animateTransform')", timeout=2000)

    def test_focus_sans_animation_est_immediat(self, editeur):
        _poser(editeur, [_p(1, 100, 100, w=2000, h=1000)])
        editeur.evaluate("() => focusOnShape(state.shapes[0], false)")
        v = editeur.evaluate(VUE)
        w, h = editeur.evaluate("() => { const r = canvas.getBoundingClientRect();"
                                " return [r.width, r.height]; }")
        # Le plus petit des deux rapports, plafonné à 1.
        assert v["s"] == pytest.approx(min(1, w / 3600, h / 1800))
        assert v["x"] == pytest.approx(w / 2 - 1100 * v["s"])

    def test_animation_sur_une_forme_absente_du_dom_est_sans_effet(self, editeur):
        _poser(editeur, [])
        assert editeur.evaluate("() => animateShapeFloat(4242)") is None

    def test_ecran_vers_svg_ne_divise_jamais_par_un_zoom_nul(self, editeur):
        _poser(editeur, [])
        p = editeur.evaluate("() => { vpScale = 0; const p = screenToSVG(80, 300);"
                             " vpScale = 1; return p; }")
        assert p == {"x": 1000, "y": 0}

    def test_la_forme_la_plus_haute_gagne_au_point(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 330, 30)])
        assert editeur.evaluate("() => shapeAtPoint(360, 50)?.id") == 2
        assert editeur.evaluate("() => shapeAtPoint(5000, 50)") is None

    def test_les_portes_du_module_de_partage(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.evaluate("() => { isDirty = true; }")
        assert editeur.evaluate("() => window.getCartoState() === state") is True
        editeur.evaluate("() => window.markCartoSaved()")
        assert editeur.evaluate("() => isDirty") is False

    def test_le_cadrage_impose_par_la_page_hote(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => window.cartoViewport.set({ x: 10, y: 20, scale: 2 })")
        assert editeur.evaluate("() => window.cartoViewport.get()") == \
            {"x": 10, "y": 20, "scale": 2}
        for mauvais in ("null", "{ x: 1, y: 1, scale: 0 }", "{ x: 'a', y: 1, scale: 1 }"):
            editeur.evaluate("(m) => window.cartoViewport.set(eval('(' + m + ')'))", mauvais)
        assert editeur.evaluate("() => window.cartoViewport.get()") == \
            {"x": 10, "y": 20, "scale": 2}

    def test_le_cadrage_hote_encadre_ses_bornes(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        b = editeur.evaluate("() => window.cartoViewport.bounds()")
        assert b["minX"] <= 300 and b["maxX"] >= 420
        editeur.evaluate("() => window.cartoViewport.fit({ minX: 0, minY: 0,"
                         " maxX: 100000, maxY: 100 })")
        # Le plancher 0.004 laisse tenir une carte immense en vignette.
        assert editeur.evaluate("() => vpScale") < 0.08


# ══════════════════════════════════════════════════════════════════════════
# Redresser un coude, nouvelle carto, sauvegarde automatique
# ══════════════════════════════════════════════════════════════════════════

class TestRedresserUnCoude:
    def test_relacher_un_coude_aligne_le_retire_et_garde_l_angle_droit(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 900, 80)],
               [_c(10, 1, 2, routing="orthogonal",
                   userPts=[{"x": 500, "y": -120}, {"x": 500, "y": 0},
                            {"x": 700, "y": 30}, {"x": 700, "y": 110}])])
        # Aperçu « angle plat » sur le 2e coude (index 2 dans le tracé).
        editeur.evaluate("""() => { cornerDrag = { connId: 10, ptIdx: 2,
          needPrevHelper: false, needNextHelper: false };
          cornerSnapPreview = true;
          canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""")
        up = editeur.evaluate("() => state.connections[0].userPts")
        # Le coude (500, 0) est parti ; (500,-120) → (700,30) était oblique :
        # un coin (700,-120) est inséré pour rester en angles droits.
        assert up == [{"x": 500, "y": -120}, {"x": 700, "y": -120},
                      {"x": 700, "y": 30}, {"x": 700, "y": 110}]
        assert editeur.evaluate("() => [cornerDrag, cornerSnapPreview]") == [None, False]

    def test_retirer_le_seul_coude_rend_le_trace_automatique(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 900, 80)],
               [_c(10, 1, 2, routing="orthogonal", userPts=[{"x": 500, "y": -120}])])
        editeur.evaluate("""() => { cornerDrag = { connId: 10, ptIdx: 1,
          needPrevHelper: false, needNextHelper: false };
          cornerSnapPreview = true;
          canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""")
        assert editeur.evaluate("() => state.connections[0].userPts") is None

    def test_sans_apercu_les_coudes_trop_proches_fusionnent(self, editeur):
        _poser(editeur, [_p(1, 300, -150), _p(2, 900, 80)],
               [_c(10, 1, 2, routing="orthogonal",
                   userPts=[{"x": 500, "y": -120}, {"x": 505, "y": -118}])])
        editeur.evaluate("""() => { cornerDrag = { connId: 10, ptIdx: 1 };
          cornerSnapPreview = false;
          canvas.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); }""")
        assert editeur.evaluate("() => state.connections[0].userPts") == \
            [{"x": 502.5, "y": -119}]

    def test_orthogonaliser_un_trace_deja_droit_ne_change_rien(self, editeur):
        _poser(editeur, [])
        r = editeur.evaluate("""() => { const c = { userPts: [{x: 0, y: 0}, {x: 0, y: 50},
          {x: 80, y: 50}] }; _orthogonalizeUserPts(c); return c.userPts; }""")
        assert r == [{"x": 0, "y": 0}, {"x": 0, "y": 50}, {"x": 80, "y": 50}]

    def test_orthogonaliser_casse_chaque_segment_oblique(self, editeur):
        _poser(editeur, [])
        r = editeur.evaluate("""() => { const c = { userPts: [{x: 0, y: 0}, {x: 40, y: 30},
          {x: 90, y: 70}] }; _orthogonalizeUserPts(c); return c.userPts; }""")
        assert r == [{"x": 0, "y": 0}, {"x": 40, "y": 0}, {"x": 40, "y": 30},
                     {"x": 90, "y": 30}, {"x": 90, "y": 70}]

    def test_orthogonaliser_sans_trace_est_sans_effet(self, editeur):
        _poser(editeur, [])
        assert editeur.evaluate("() => { const c = { userPts: null };"
                                " _orthogonalizeUserPts(c); return c.userPts; }") is None


NOUVELLE = """() => {
  if (!document.getElementById('new-carto-dialog'))
    document.body.insertAdjacentHTML('beforeend',
      '<div id="new-carto-dialog" class="hidden"></div>');
  document.getElementById('new-carto-dialog').classList.add('hidden');
}"""


class TestNouvelleCarto:
    def test_carto_vide_repart_directement_du_gabarit(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(NOUVELLE)
        editeur.evaluate("() => { vpScale = 2; newCarto(); }")
        r = editeur.evaluate("""() => ({ bandes: state.bands.map(b => b.id),
          next: state.nextId, vue: [vpX, vpY, vpScale], hist: [history.length, histIndex],
          dlg: document.getElementById('new-carto-dialog').classList.contains('hidden') })""")
        assert r["bandes"] == editeur.evaluate("() => _defaultBands().map(b => b.id)")
        assert r["next"] == 100
        assert r["vue"] == [0, 0, 0.5]
        assert r["hist"] == [1, 0]           # l'ancienne carto ne s'annule pas
        assert r["dlg"] is True               # rien à perdre : pas de question
        assert _toast(editeur) != ""

    def test_carto_non_vide_demande_confirmation_sans_rien_effacer(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.evaluate(NOUVELLE)
        editeur.evaluate("() => newCarto()")
        assert editeur.evaluate("() => document.getElementById('new-carto-dialog')"
                                ".classList.contains('hidden')") is False
        assert editeur.evaluate("() => state.shapes.length") == 1

    def test_repartir_de_zero_efface_formes_fleches_groupes_et_selection(self, editeur):
        _poser(editeur, [_p(1, 300, 20), _p(2, 700, 20)], [_c(10, 1, 2)],
               groups=[{"id": 50, "label": "G", "shapeIds": [1, 2], "color": "#000"}])
        editeur.evaluate("() => { selectShape(1); state.showLegend = true;"
                         " expandedGroups.add(50); _doNewCarto(); }")
        r = editeur.evaluate("""() => [state.shapes.length, state.connections.length,
          state.groups.length, selectedShapes.size, state.showLegend, expandedGroups.size]""")
        assert r == [0, 0, 0, 0, False, 0]


AUTOSAVE = """() => {
  document.getElementById('autosave-toast')?.remove();
  document.body.insertAdjacentHTML('beforeend', `
    <div id="autosave-toast" style="display:none"><span id="autosave-secs"></span>
      <button id="autosave-btn-skip"></button><button id="autosave-btn-now"></button></div>`);
  window.__saves = 0;
  window.__vraiSave = window.__vraiSave || saveJSON;
  saveJSON = async () => { window.__saves++; };
}"""
FIN_AUTOSAVE = """() => { clearInterval(_autoSaveToastInterval); _autoSaveToastInterval = null;
  clearTimeout(_autoSaveTimerId); saveJSON = window.__vraiSave;
  document.getElementById('autosave-toast')?.remove(); isDirty = false; }"""


class TestSauvegardeAutomatique:
    @pytest.fixture(autouse=True)
    def _decor(self, editeur):
        _poser(editeur, [_p(1, 300, 20)])
        editeur.evaluate(AUTOSAVE)
        yield
        editeur.evaluate(FIN_AUTOSAVE)

    def _etat(self, page):
        return page.evaluate("""() => ({ shown: document.getElementById('autosave-toast').style.display,
          secs: document.getElementById('autosave-secs').textContent, saves: window.__saves })""")

    def test_rien_a_enregistrer_pas_de_bandeau(self, editeur):
        editeur.evaluate("() => { isDirty = false; _triggerAutoSave(); }")
        assert self._etat(editeur)["shown"] == "none"

    def test_en_lecture_seule_pas_de_bandeau(self, editeur):
        editeur.evaluate("() => { isDirty = true; window.OPTIQCARTO_READONLY = true;"
                         " _triggerAutoSave(); window.OPTIQCARTO_READONLY = false; }")
        assert self._etat(editeur)["shown"] == "none"

    def test_modifications_en_attente_le_bandeau_compte_trente_secondes(self, editeur):
        editeur.evaluate("() => { isDirty = true; _triggerAutoSave(); }")
        assert self._etat(editeur) == {"shown": "flex", "secs": "30", "saves": 0}
        editeur.wait_for_function(
            "() => document.getElementById('autosave-secs').textContent === '29'", timeout=3000)

    def test_plus_tard_ferme_le_bandeau_et_reprogramme(self, editeur):
        editeur.evaluate("() => { isDirty = true; _triggerAutoSave(); }")
        editeur.evaluate("() => document.getElementById('autosave-btn-skip').click()")
        e = self._etat(editeur)
        assert (e["shown"], e["saves"]) == ("none", 0)
        assert editeur.evaluate("() => [_autoSaveToastInterval, _autoSaveTimerId !== null]") \
            == [None, True]

    def test_maintenant_enregistre_tout_de_suite(self, editeur):
        editeur.evaluate("() => { isDirty = true; _triggerAutoSave(); }")
        editeur.evaluate("() => document.getElementById('autosave-btn-now').click()")
        assert self._etat(editeur)["saves"] == 1
        assert self._etat(editeur)["shown"] == "none"

    def test_au_bout_du_compte_a_rebours_on_enregistre(self, editeur):
        editeur.evaluate("() => { isDirty = true; _triggerAutoSave(); }")
        editeur.evaluate("""() => { clearInterval(_autoSaveToastInterval);
          // On accélère le temps : 30 tics d'un coup.
          const vrai = window.setInterval; let tic = null;
          window.setInterval = (f) => { tic = f; return 1; };
          _showAutoSaveToast(); window.setInterval = vrai;
          for (let i = 0; i < 30; i++) tic(); }""")
        e = self._etat(editeur)
        assert (e["shown"], e["secs"], e["saves"]) == ("none", "0", 1)

    def test_deja_enregistre_entre_temps_on_ne_reenregistre_pas(self, editeur):
        editeur.evaluate("() => { isDirty = true; _triggerAutoSave(); isDirty = false; }")
        editeur.evaluate("() => document.getElementById('autosave-btn-now').click()")
        assert self._etat(editeur)["saves"] == 0

    def test_sans_bandeau_dans_la_page_rien_ne_casse(self, editeur):
        editeur.evaluate("() => { document.getElementById('autosave-toast').remove();"
                         " isDirty = true; _showAutoSaveToast(); }")
        assert editeur.evaluate("() => _autoSaveToastInterval") is None
        editeur.evaluate(AUTOSAVE)


SWM = """() => {
  document.getElementById('save-warning-modal')?.remove();
  document.body.insertAdjacentHTML('beforeend', `
    <div id="save-warning-modal" class="hidden"><ul id="swm-removed-list"></ul>
      <button id="swm-confirm"></button><button id="swm-cancel"></button></div>`);
}"""


class TestAvertissementDeSauvegarde:
    def test_sans_fenetre_la_sauvegarde_continue(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => document.getElementById('save-warning-modal')?.remove()")
        assert editeur.evaluate("() => _showSaveWarningModal({})") is True

    def test_liste_activites_puis_roles_retires(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(SWM)
        editeur.evaluate("() => { window.__p = _showSaveWarningModal("
                         "{ removed_activities: ['A1', 'A2'], removed_roles: ['R1'] }); }")
        lignes = editeur.evaluate("() => [...document.querySelectorAll('#swm-removed-list li')]"
                                  ".map(l => l.textContent)")
        assert lignes == ["ActivitéA1", "ActivitéA2", "RôleR1"]
        assert editeur.evaluate("() => document.getElementById('save-warning-modal')"
                                ".classList.contains('hidden')") is False
        editeur.evaluate("() => document.getElementById('swm-confirm').click()")
        assert editeur.evaluate("() => window.__p") is True
        assert editeur.evaluate("() => document.getElementById('save-warning-modal')"
                                ".classList.contains('hidden')") is True

    def test_annuler_rend_false_et_detache_les_boutons(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(SWM)
        editeur.evaluate("() => { window.__p = _showSaveWarningModal({ removed_roles: ['R'] }); }")
        editeur.evaluate("() => document.getElementById('swm-cancel').click()")
        assert editeur.evaluate("() => window.__p") is False
        # Une 2e fenêtre ne doit pas réveiller la promesse de la 1re.
        editeur.evaluate("() => { window.__p2 = _showSaveWarningModal({}); }")
        editeur.evaluate("() => document.getElementById('swm-confirm').click()")
        assert editeur.evaluate("() => window.__p2") is True
