# tests/test_195_editeur_minicarte_calques_export.py
"""
L'éditeur carto, EXÉCUTÉ (suite) : cadrage, mini-carte, export SVG, calques et
création plurielle.

⚠️ Mesuré le 07/12/2026 par la couverture de précision de Chromium sur
test_173/174/188/189/194 : 117 des 217 fonctions nommées d'`editor.js`
n'étaient jamais exécutées. Ce lot en exécute une quarantaine : `fitView`,
toute la mini-carte, `exportSVG` et sa légende, le cycle complet des calques
(liste, activation, désactivation, création, sauvegarde, report du Master) et
la création plurielle (panneau, modale, placement dans les bandes).

⚠️ Les calques parlent au serveur : `fetch` est remplacé par un faux qui
répond selon une table (méthode + URL) et journalise chaque appel. Un appel
absent de la table lève comme une coupure réseau.

Même harnais que test_173 (vrais scripts servis depuis une origine virtuelle).
Chaque cas repose son propre décor : la page est partagée par le module.
"""
import pytest

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)
from test_189_editeur_controle_et_gestes import IDS_PANNEAU, PANNEAUX

# Deux bandes de 200 px : Haut [-200, 0[, Bas [0, 200[.
DECOR = """(spec) => {
  state.bands = spec.bands || [
    { id: 'b1', label: 'Haut', color: '#ff0000', height: 200 },
    { id: 'b2', label: 'Bas',  color: '#0000ff', height: 200 },
  ];
  state.shapes = spec.shapes || [];
  state.connections = spec.connections || [];
  state.groups = [];
  state.showBands = spec.showBands !== false;
  state.bandWidth = spec.bandWidth || 2000;
  state.nextId = 1000;
  clearSelection();
  isDirty = false;
  activeCalqueId = null; _calqueIsNew = false; _baseStateForDiff = null;
  for (const id of ['_bulk-modal', '_bulk-side-panel', 'unsaved-modal',
                    'cal-diff-modal']) document.getElementById(id)?.remove();
  // La fenêtre de report du Master n'a pas d'id : on la ferme par son bouton.
  while (document.getElementById('_prop-skip')) document.getElementById('_prop-skip').click();
  document.getElementById('toast').textContent = '';
  render();
}"""

# Faux `fetch` : table { "GET /url": réponse }. "NETERR" ou absence = coupure.
FAUX_FETCH = """(table) => {
  window.__appels = [];
  window.__table = table;
  window.fetch = async (url, opts) => {
    const m = ((opts && opts.method) || 'GET').toUpperCase();
    window.__appels.push([m, url, (opts && opts.body) || null]);
    const r = window.__table[m + ' ' + url];
    if (r === undefined || r === 'NETERR') throw new TypeError('Failed to fetch');
    return { ok: true, json: async () => JSON.parse(JSON.stringify(r)) };
  };
}"""

# Ce que la section « calques » et son badge exigent dans la page.
DOM_CALQUES = """() => {
  if (document.getElementById('cal-section')) return;
  document.body.insertAdjacentHTML('beforeend', `
    <div id="cal-section">
      <button id="btn-cal-toggle"></button>
      <div id="cal-list"></div><div id="cal-empty"></div>
      <button id="btn-cal-new"></button>
      <div id="cal-new-row" style="display:none">
        <input id="cal-new-input"><button id="cal-new-confirm"></button>
        <button id="cal-new-cancel"></button>
      </div>
    </div>
    <div id="calque-badge" style="display:none"><span id="calque-badge-name"></span>
      <button id="calque-badge-deactivate"></button></div>`);
  initCalqueSection();
}"""

UNSAVED_MODAL = """() => {
  document.body.insertAdjacentHTML('beforeend', `
    <div id="unsaved-modal" style="display:none">
      <button id="unsaved-btn-save"></button><button id="unsaved-btn-discard"></button>
      <button id="unsaved-btn-cancel"></button></div>`);
}"""


def _p(i, x, y, label="A", typ="process", w=120, h=60):
    return {"id": i, "type": typ, "label": label, "x": x, "y": y, "w": w, "h": h,
            "color": "#22c55e"}


def _poser(page, shapes=None, **spec):
    # `updateProps` (appelé par undo et par le changement d'état d'un calque)
    # lit le panneau de propriétés sans garde.
    page.evaluate(PANNEAUX, IDS_PANNEAU)
    spec["shapes"] = shapes or []
    page.evaluate(DECOR, spec)


def _fetch(page, table):
    page.evaluate(FAUX_FETCH, table)


def _appels(page):
    return [tuple(a[:2]) for a in page.evaluate("() => window.__appels")]


def _toast(page):
    return page.evaluate("() => document.getElementById('toast').textContent")


# ══════════════════════════════════════════════════════════════════════════
# fitView : le cadrage
# ══════════════════════════════════════════════════════════════════════════

VUE = "() => ({ x: vpX, y: vpY, s: vpScale })"
CANEVAS = "() => { const r = canvas.getBoundingClientRect(); return [r.width, r.height]; }"


class TestCadrage:
    def test_carto_vide_revient_au_cadrage_par_defaut(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { vpX = 123; vpY = 45; vpScale = 1.7; fitView(); }")
        assert editeur.evaluate(VUE) == {"x": 0, "y": 280, "s": 0.5}

    def test_toutes_les_formes_tiennent_dans_le_canevas(self, editeur):
        _poser(editeur, [_p(1, 200, -150), _p(2, 1800, 120), _p(3, 900, 40)])
        editeur.evaluate("() => fitView()")
        w, h = editeur.evaluate(CANEVAS)
        v = editeur.evaluate(VUE)
        for s in editeur.evaluate("() => state.shapes"):
            gx = v["x"] + s["x"] * v["s"]
            dx = v["x"] + (s["x"] + s["w"]) * v["s"]
            hy = v["y"] + s["y"] * v["s"]
            by = v["y"] + (s["y"] + s["h"]) * v["s"]
            assert 0 <= gx and dx <= w and 0 <= hy and by <= h, s["id"]

    def test_bandes_visibles_le_cadre_inclut_la_colonne_d_index(self, editeur):
        _poser(editeur, [_p(1, 500, -150), _p(2, 900, 50)])
        assert editeur.evaluate("() => _boundsForFit().minX") == 0
        editeur.evaluate("() => { state.showBands = false; }")
        assert editeur.evaluate("() => _boundsForFit().minX") == 500

    def test_le_zoom_ne_depasse_pas_deux(self, editeur):
        _poser(editeur, [_p(1, 10, 10, w=20, h=20)], showBands=False)
        editeur.evaluate("() => fitView()")
        assert editeur.evaluate("() => vpScale") == 2

    def test_le_plancher_par_defaut_est_zoom_min(self, editeur):
        _poser(editeur, [_p(1, 0, 0), _p(2, 400000, 0)], showBands=False)
        editeur.evaluate("() => fitView()")
        assert editeur.evaluate("() => vpScale") == editeur.evaluate("() => ZOOM_MIN")

    def test_un_plancher_plus_bas_laisse_descendre_la_vignette(self, editeur):
        _poser(editeur, [_p(1, 0, 0), _p(2, 400000, 0)], showBands=False)
        editeur.evaluate("() => fitView(null, 0.001)")
        assert editeur.evaluate("() => vpScale") < editeur.evaluate("() => ZOOM_MIN")

    def test_cadrage_largeur_aligne_sur_la_largeur(self, editeur):
        _poser(editeur, [_p(1, 0, 0, w=1000, h=3000)], showBands=False)
        editeur.evaluate("() => fitView(null, null, 'largeur')")
        w, _ = editeur.evaluate(CANEVAS)
        assert editeur.evaluate("() => vpScale") == pytest.approx(w / (1000 + 120))

    def test_un_dessin_trop_haut_se_cale_en_haut(self, editeur):
        """Centré, on couperait le premier couloir : une carto se lit d'en haut."""
        _poser(editeur, [_p(1, 0, 0, w=1000, h=3000)], showBands=False)
        editeur.evaluate("() => fitView(null, null, 'largeur')")
        v = editeur.evaluate(VUE)
        # Le haut du dessin (y=0 moins la marge de 60) arrive au bord du canevas.
        assert v["y"] + (0 - 60) * v["s"] == pytest.approx(0)

    def test_des_bornes_imposees_sont_respectees(self, editeur):
        _poser(editeur, [_p(1, 0, 0)], showBands=False)
        editeur.evaluate("() => fitView({ minX: 0, minY: 0, maxX: 5000, maxY: 100 })")
        w, _ = editeur.evaluate(CANEVAS)
        assert editeur.evaluate("() => vpScale") == pytest.approx(w / 5120)

    def test_un_evenement_recu_comme_ecouteur_n_est_pas_pris_pour_des_bornes(self, editeur):
        _poser(editeur, [_p(1, 0, 0, w=400, h=200)], showBands=False)
        attendu = editeur.evaluate("() => { fitView(); return vpScale; }")
        editeur.evaluate("() => { vpScale = 0.3; fitView(new MouseEvent('click')); }")
        assert editeur.evaluate("() => vpScale") == attendu

    def test_une_coordonnee_non_finie_ne_touche_pas_la_vue(self, editeur):
        _poser(editeur, [_p(1, 0, 0)], showBands=False)
        editeur.evaluate("() => { state.shapes[0].x = NaN; vpX = 11; vpY = 22; vpScale = 0.7;"
                         " fitView(); }")
        assert editeur.evaluate(VUE) == {"x": 11, "y": 22, "s": 0.7}


# ══════════════════════════════════════════════════════════════════════════
# Mini-carte
# ══════════════════════════════════════════════════════════════════════════

MINI = "() => document.getElementById('carto-minimap')"


def _mini_rects(page):
    return page.evaluate("() => [...document.querySelectorAll('#mini-content rect')]"
                         ".map(r => r.getAttribute('fill'))")


def _frame(page):
    return page.evaluate("() => { const f = document.getElementById('mini-frame');"
                         " return ['x','y','width','height'].map(a => +f.getAttribute(a)); }")


def _hors_du_cadre(editeur):
    """Un point du SVG de la mini map SÛREMENT hors du cadre.

    ⚠️ Il ÉCHOUE plutôt que de rendre un point douteux. Les deux cas de geste
    ci-dessous visaient (40, 30) et (40, 70) : après `fitView()` ces points
    tombent DANS le cadre, donc ils DÉPLACENT le regard depuis le partage des
    gestes du 14/12 — et un cas qui encadre en croyant encadrer, mais qui
    déplace, ne garde plus rien."""
    x, y, w, h = _frame(editeur)
    z = editeur.evaluate("() => { const r = _mini.svg.getBoundingClientRect();"
                         " return [r.width, r.height]; }")
    for px, py in ((4, 4), (z[0] - 4, 4), (4, z[1] - 4), (z[0] - 4, z[1] - 4),
                   (z[0] / 2, 4), (4, z[1] / 2)):
        if not (x - 6 <= px <= x + w + 6 and y - 6 <= py <= y + h + 6):
            return px, py
    raise AssertionError(
        "décor : le cadre couvre tout le plan, aucun point n'est dehors "
        "(cadre %s, svg %s)" % ((x, y, w, h), z))


class TestMiniCarte:
    def test_une_carto_vide_masque_la_mini_carte(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => renderMinimap()")
        assert editeur.evaluate("() => document.getElementById('carto-minimap')"
                                ".style.display") == "none"

    def test_un_rectangle_par_forme_colore_selon_son_type(self, editeur):
        _poser(editeur, [_p(1, 200, -150), _p(2, 500, -150, typ="special"),
                         _p(3, 800, 50, typ="start-end", w=90, h=90)])
        editeur.evaluate("() => { _miniSig = ''; renderMinimap(); }")
        assert editeur.evaluate("() => document.getElementById('carto-minimap')"
                                ".style.display") == ""
        assert sorted(_mini_rects(editeur)) == ["#94a3b8", "#c7d2fe", "#f9a8d4"]

    def test_le_dessin_n_est_refait_que_si_la_carto_change(self, editeur):
        _poser(editeur, [_p(1, 200, -150), _p(2, 600, 50)])
        editeur.evaluate("() => { _miniSig = ''; renderMinimap(); }")
        editeur.evaluate("() => document.getElementById('mini-content')"
                         ".insertAdjacentHTML('beforeend', '<rect class=\"temoin\"/>')")
        editeur.evaluate("() => renderMinimap()")
        assert editeur.evaluate("() => !!document.querySelector('#mini-content .temoin')")
        editeur.evaluate("() => { state.shapes.push({ id: 3, type: 'process', x: 900,"
                         " y: 50, w: 120, h: 60 }); renderMinimap(); }")
        assert not editeur.evaluate("() => !!document.querySelector('#mini-content .temoin')")
        assert len(_mini_rects(editeur)) == 3

    def test_le_cadre_retrecit_quand_on_zoome(self, editeur):
        _poser(editeur, [_p(1, 200, -150), _p(2, 1600, 50)])
        editeur.evaluate("() => { vpX = 0; vpY = 0; vpScale = 0.25; applyViewport(); }")
        large = _frame(editeur)[2]
        editeur.evaluate("() => { vpScale = 0.5; applyViewport(); }")
        assert _frame(editeur)[2] == pytest.approx(large / 2, abs=0.2)

    def test_les_quatre_poignees_suivent_les_coins_du_cadre(self, editeur):
        _poser(editeur, [_p(1, 200, -150), _p(2, 1600, 50)])
        editeur.evaluate("() => { vpX = -100; vpY = 50; vpScale = 0.6; applyViewport(); }")
        x, y, w, h = _frame(editeur)
        coins = editeur.evaluate(
            "() => Object.fromEntries([...document.querySelectorAll('.mini-handle')]"
            ".map(c => [c.dataset.c, [+c.getAttribute('cx'), +c.getAttribute('cy')]]))")
        assert coins["nw"] == pytest.approx([x, y], abs=0.2)
        assert coins["se"] == pytest.approx([x + w, y + h], abs=0.2)

    def test_un_clic_sur_la_mini_carte_y_centre_le_canevas(self, editeur):
        _poser(editeur, [_p(1, 0, -150), _p(2, 1800, 50)])
        editeur.evaluate("() => { vpScale = 0.5; applyViewport(); }")
        centre = editeur.evaluate("""() => {
          const svg = document.querySelector('#carto-minimap svg');
          const r = svg.getBoundingClientRect();
          const mx = 100, my = 72;
          svg.dispatchEvent(new MouseEvent('mousedown', { bubbles: true,
            clientX: r.left + mx, clientY: r.top + my }));
          window.dispatchEvent(new MouseEvent('mouseup'));
          const c = canvas.getBoundingClientRect();
          const wx = (c.width / 2 - vpX) / vpScale, wy = (c.height / 2 - vpY) / vpScale;
          const attendu = { x: (mx - _mini.offX) / _mini.ms + _mini.bbox.minX,
                            y: (my - _mini.offY) / _mini.ms + _mini.bbox.minY };
          return [wx, wy, attendu.x, attendu.y];
        }""")
        assert centre[0] == pytest.approx(centre[2], abs=0.5)
        assert centre[1] == pytest.approx(centre[3], abs=0.5)

    def test_glisser_A_COTE_du_cadre_ENCADRE_la_zone_a_voir(self, editeur):
        """⚠️ RÉÉCRIT DEUX FOIS — c'est la troisième version de ce cas.

        11/12 : il affirmait « glisser le cadre déplace le regard » (un
        recentrage continu), remplacé par la boîte de cadrage.
        14/12 : les deux gestes se PARTAGENT — dans le cadre on déplace, à côté
        on encadre — et son point de départ (40, 30) tombe dans le cadre après
        `fitView()`. Il partait donc encadrer et déplaçait.

        Ce qu'il garde ici : un glisser À CÔTÉ du cadre recadre, et le geste se
        nettoie derrière lui. Le détail vit dans `test_203_minimap_page_carto`."""
        _poser(editeur, [_p(1, 0, -150), _p(2, 1800, 50)])
        editeur.evaluate("() => { fitView(); renderMinimap(); }")
        px, py = _hors_du_cadre(editeur)
        avant = editeur.evaluate("() => vpScale")
        editeur.evaluate("""([px, py]) => {
          const svg = document.querySelector('#carto-minimap svg');
          const r = svg.getBoundingClientRect();
          svg.dispatchEvent(new MouseEvent('mousedown', { bubbles: true,
            clientX: r.left + px, clientY: r.top + py }));
          window.dispatchEvent(new MouseEvent('mousemove',
            { clientX: r.left + px + 70, clientY: r.top + py + 55 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
        }""", [px, py])
        assert editeur.evaluate("() => vpScale") > avant   # on s'est rapproché
        assert not editeur.evaluate("() => _mini.wrap.classList.contains('dragging')")
        assert editeur.evaluate("() => _mini.boite === null")

    def test_une_boite_PLATE_ne_recadre_rien(self, editeur):
        """Un glisser strictement horizontal donne une boîte de hauteur nulle :
        elle n'encadre aucune zone. On ne cadre pas plutôt que de poser un
        cadrage que personne n'a demandé.

        ⚠️ Il part lui aussi À CÔTÉ du cadre : parti de dedans, le geste serait
        un déplacement et la vue aurait bougé — pour une raison qui n'a rien à
        voir avec la platitude de la boîte."""
        _poser(editeur, [_p(1, 0, -150), _p(2, 1800, 50)])
        editeur.evaluate("() => { fitView(); renderMinimap(); }")
        px, py = _hors_du_cadre(editeur)
        avant = editeur.evaluate("() => cartoViewport.get()")
        editeur.evaluate("""([px, py]) => {
          const svg = document.querySelector('#carto-minimap svg');
          const r = svg.getBoundingClientRect();
          svg.dispatchEvent(new MouseEvent('mousedown', { bubbles: true,
            clientX: r.left + px, clientY: r.top + py }));
          window.dispatchEvent(new MouseEvent('mousemove',
            { clientX: r.left + px + 120, clientY: r.top + py }));
          window.dispatchEvent(new MouseEvent('mouseup'));
        }""", [px, py])
        assert editeur.evaluate("() => cartoViewport.get()") == avant

    def test_glisser_DANS_le_cadre_deplace_le_regard(self, editeur):
        """Le pendant du cas ci-dessus, dans ce fichier : le geste n'est plus
        uniforme, et c'est d'où l'on PART qui le décide. Le détail (l'écart au
        pixel, la borne, le curseur) vit dans `test_203_minimap_page_carto`."""
        _poser(editeur, [_p(1, 0, -150), _p(2, 1800, 50)])
        editeur.evaluate("() => { fitView(); renderMinimap(); }")
        x, y, w, h = _frame(editeur)
        avant = editeur.evaluate("() => cartoViewport.get()")
        editeur.evaluate("""([px, py]) => {
          const svg = document.querySelector('#carto-minimap svg');
          const r = svg.getBoundingClientRect();
          svg.dispatchEvent(new MouseEvent('mousedown', { bubbles: true,
            clientX: r.left + px, clientY: r.top + py }));
          window.dispatchEvent(new MouseEvent('mousemove',
            { clientX: r.left + px + 25, clientY: r.top + py + 16 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
        }""", [x + w / 2, y + h / 2])
        apres = editeur.evaluate("() => cartoViewport.get()")
        assert (apres["x"], apres["y"]) != (avant["x"], avant["y"]), "la vue n'a pas suivi"
        assert apres["scale"] == avant["scale"], "un déplacement a changé le zoom"
        assert editeur.evaluate("() => _mini.boite === null"), "une boîte a été dessinée"

    def test_tirer_une_poignee_change_le_zoom_autour_du_centre(self, editeur):
        _poser(editeur, [_p(1, 0, -150), _p(2, 1800, 50)])
        editeur.evaluate("() => { vpX = 0; vpY = 0; vpScale = 0.5; applyViewport(); }")
        res = editeur.evaluate("""() => {
          const c = canvas.getBoundingClientRect();
          const centre = () => [(c.width / 2 - vpX) / vpScale, (c.height / 2 - vpY) / vpScale];
          const avant = centre();
          const h = document.querySelector('.mini-handle[data-c="se"]');
          h.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
          const r = _mini.svg.getBoundingClientRect();
          window.dispatchEvent(new MouseEvent('mousemove', { clientX: r.right - 2,
            clientY: r.bottom - 2 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
          return { avant, apres: centre(), s: vpScale };
        }""")
        assert res["s"] != 0.5
        assert 0.05 <= res["s"] <= 4
        assert res["apres"] == pytest.approx(res["avant"], abs=0.5)

    def test_la_poignee_du_coin_agrandit_jusqu_au_double(self, editeur):
        _poser(editeur, [_p(1, 200, -150)])
        editeur.evaluate("() => { _miniScale = 1; _applyMiniSize(); }")
        largeur = editeur.evaluate("""() => {
          const g = document.querySelector('.mini-resize');
          g.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, clientX: 500,
            clientY: 500 }));
          window.dispatchEvent(new MouseEvent('mousemove', { clientX: -2000, clientY: 500 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
          return [_miniScale, _mini.wrap.style.width,
                  _mini.svg.getAttribute('viewBox')];
        }""")
        assert largeur == [2, "400px", "0 0 400 288"]
        editeur.evaluate("() => { _miniScale = 1; _applyMiniSize(); }")

    def test_la_mini_carte_ne_retrecit_pas_sous_sa_taille_de_base(self, editeur):
        _poser(editeur, [_p(1, 200, -150)])
        editeur.evaluate("""() => {
          _miniScale = 1; _applyMiniSize();
          const g = document.querySelector('.mini-resize');
          g.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, clientX: 500,
            clientY: 500 }));
          window.dispatchEvent(new MouseEvent('mousemove', { clientX: 1500, clientY: 1500 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
        }""")
        assert editeur.evaluate("() => _miniScale") == 1

    def test_deplacer_l_en_tete_garde_la_mini_carte_dans_l_editeur(self, editeur):
        _poser(editeur, [_p(1, 200, -150)])
        pos = editeur.evaluate("""() => {
          const h = _mini.header, r = h.getBoundingClientRect();
          h.dispatchEvent(new MouseEvent('mousedown', { bubbles: true,
            clientX: r.left + 5, clientY: r.top + 5 }));
          const enCours = _mini.wrap.classList.contains('moving');
          window.dispatchEvent(new MouseEvent('mousemove', { clientX: -5000, clientY: -5000 }));
          window.dispatchEvent(new MouseEvent('mouseup'));
          return [enCours, _mini.wrap.style.left, _mini.wrap.style.top,
                  _mini.wrap.style.right, _mini.wrap.classList.contains('moving')];
        }""")
        assert pos == [True, "0px", "0px", "auto", False]

    def test_absente_du_viewer_en_lecture_seule(self, editeur):
        _poser(editeur, [_p(1, 200, -150)])
        present = editeur.evaluate("""() => {
          document.getElementById('carto-minimap').remove(); _mini = null;
          window.OPTIQCARTO_READONLY = true;
          try { renderMinimap(); return !!document.getElementById('carto-minimap'); }
          finally { window.OPTIQCARTO_READONLY = false; }
        }""")
        assert present is False

    def test_presente_en_consultation(self, editeur):
        _poser(editeur, [_p(1, 200, -150)])
        present = editeur.evaluate("""() => {
          document.getElementById('carto-minimap')?.remove(); _mini = null;
          window.OPTIQCARTO_READONLY = true; window.OPTIQCARTO_CONSULTATION = true;
          try { renderMinimap(); return !!document.getElementById('carto-minimap'); }
          finally { window.OPTIQCARTO_READONLY = false; window.OPTIQCARTO_CONSULTATION = false; }
        }""")
        assert present is True


# ══════════════════════════════════════════════════════════════════════════
# Export SVG
# ══════════════════════════════════════════════════════════════════════════

EXPORTER = """async () => {
  // Le gabarit réel porte un <defs> (marqueurs, hachures) que le scaffold n'a pas.
  if (!canvas.querySelector('defs'))
    canvas.insertBefore(document.createElementNS('http://www.w3.org/2000/svg', 'defs'),
                        canvas.firstChild);
  let blob = null, nom = null;
  const oCreate = URL.createObjectURL, oClick = HTMLAnchorElement.prototype.click;
  URL.createObjectURL = (b) => { blob = b; return 'blob:x'; };
  HTMLAnchorElement.prototype.click = function () { nom = this.download; };
  try { exportSVG(); }
  finally { URL.createObjectURL = oCreate; HTMLAnchorElement.prototype.click = oClick; }
  return { nom, type: blob && blob.type, texte: blob ? await blob.text() : null };
}"""


def _exporter(page):
    return page.evaluate(EXPORTER)


def _doc(texte):
    import xml.etree.ElementTree as ET
    return ET.fromstring(texte)


class TestExportSVG:
    def test_carto_vide_annonce_un_toast_sans_fichier(self, editeur):
        _poser(editeur, [])
        res = _exporter(editeur)
        assert res["nom"] is None
        assert _toast(editeur) == "editor.toast.no_shapes_export"

    def test_le_fichier_est_un_svg_nomme_carto_optiq(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre"), _p(2, 700, 50, "Livrer")])
        res = _exporter(editeur)
        assert res["nom"] == "carto_optiq.svg"
        assert res["type"] == "image/svg+xml"
        assert _toast(editeur) == "editor.toast.svg_done"
        assert _doc(res["texte"]).tag.endswith("svg")

    def test_le_fichier_porte_les_formes_et_la_legende(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre"), _p(2, 700, 50, "Livrer")])
        texte = _exporter(editeur)["texte"]
        assert 'id="g-export-legend"' in texte
        for g in ("g-bands", "g-connections", "g-shapes"):
            assert 'id="%s"' % g in texte
        assert "Vendre" in texte and "Livrer" in texte

    def test_les_reperes_d_edition_ne_partent_pas_a_l_impression(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre")])
        editeur.evaluate("""() => {
          const t = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
          t.setAttribute('data-export-hidden', '1'); t.setAttribute('id', 'temoin-poignee');
          document.getElementById('g-shapes').appendChild(t);
        }""")
        texte = _exporter(editeur)["texte"]
        assert "temoin-poignee" not in texte
        assert 'data-export-hidden="1"' not in texte
        # À l'écran, le repère est toujours là : seule la copie est nettoyée.
        assert editeur.evaluate("() => !!document.getElementById('temoin-poignee')")
        editeur.evaluate("() => document.getElementById('temoin-poignee').remove()")

    def test_la_vue_englobe_l_origine_des_bandes_et_la_legende(self, editeur):
        _poser(editeur, [_p(1, 600, 50, "Loin")])
        texte = _exporter(editeur)["texte"]
        minx, miny, w, h = map(float, _doc(texte).get("viewBox").split())
        legende_y = editeur.evaluate("() => -200 - EXPORT_LEGEND_H")
        largeur_legende = editeur.evaluate("() => EXPORT_LEGEND_W")
        assert minx <= 0
        assert miny <= legende_y
        assert minx + w >= largeur_legende   # une carto étroite n'ampute pas la légende
        assert miny + h >= 50 + 60

    def test_la_palette_porte_ses_trente_familles(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre")])
        texte = _exporter(editeur)["texte"]
        couleurs = editeur.evaluate("() => LEGEND_PALETTE.flat().map(c => c[1])")
        assert len(couleurs) == 30
        manquantes = [c for c in couleurs if c.lower() not in texte.lower()]
        assert not manquantes, manquantes


# ══════════════════════════════════════════════════════════════════════════
# Calques
# ══════════════════════════════════════════════════════════════════════════

ETAT_CALQUE = {
    "bands": [{"id": "b1", "label": "Haut", "color": "#ff0000", "height": 200}],
    "shapes": [{"id": 7, "type": "process", "label": "Du calque", "x": 300, "y": -150,
                "w": 120, "h": 60, "color": "#22c55e"}],
    "connections": [{"id": 9, "fromId": 7, "toId": 404, "color": "#333"}],
}


def _liste(page):
    return page.evaluate(
        "() => [...document.querySelectorAll('#cal-list .cal-item')].map(i => "
        "[i.querySelector('.cal-item-name').textContent, i.classList.contains('active')])")


@pytest.fixture
def calques(editeur):
    editeur.evaluate(DOM_CALQUES)
    _poser(editeur, [_p(1, 300, -150, "Base")])
    yield editeur
    editeur.evaluate("() => { activeCalqueId = null; isDirty = false;"
                     " window.OPTIQCARTO_HAS_CARTO = false; window.confirm = () => true;"
                     " document.getElementById('unsaved-modal')?.remove(); }")


class TestCalquesListe:
    def test_master_en_tete_puis_les_calques(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"},
                                                          {"id": 2, "name": "Hiver"}]})
        calques.evaluate("() => _loadCalqueList()")
        assert _liste(calques) == [["Master", True], ["Été", False], ["Hiver", False]]

    def test_le_calque_actif_est_marque(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}]})
        calques.evaluate("async () => { await _loadCalqueList(); activeCalqueId = 1;"
                         " renderCalqueListUI(); }")
        assert _liste(calques) == [["Master", False], ["Été", True]]

    def test_la_reponse_enveloppee_est_acceptee(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": {"calques": [{"id": 3, "name": "X"}]}})
        calques.evaluate("() => _loadCalqueList()")
        assert [n for n, _ in _liste(calques)] == ["Master", "X"]

    def test_une_coupure_reseau_laisse_le_seul_master(self, calques):
        _fetch(calques, {})
        calques.evaluate("() => _loadCalqueList()")
        assert _liste(calques) == [["Master", True]]

    def test_l_api_suit_la_base_configuree(self, calques):
        _fetch(calques, {"GET /autre/api/calques": []})
        calques.evaluate("async () => { window.OPTIQCARTO_API_BASE = '/autre';"
                         " try { await _loadCalqueList(); }"
                         " finally { delete window.OPTIQCARTO_API_BASE; } }")
        assert _appels(calques) == [("GET", "/autre/api/calques")]

    def test_un_nom_de_calque_s_affiche_en_texte_et_n_execute_rien(self, calques):
        """Le nom est saisi librement et partagé par l'entité : injecté tel quel
        dans innerHTML, il devenait du balisage exécuté chez chaque collègue."""
        nom = '<img src=x onerror="window.__pwn=1">Été'
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": nom}]})
        calques.evaluate("() => { window.__pwn = 0; return _loadCalqueList(); }")
        calques.wait_for_timeout(50)
        assert _liste(calques)[1][0] == nom
        assert calques.evaluate("() => document.querySelectorAll('#cal-list img').length") == 0
        assert calques.evaluate("() => window.__pwn") == 0

    def test_supprimer_sans_confirmer_n_appelle_rien(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}]})
        calques.evaluate("async () => { await _loadCalqueList(); window.__appels = [];"
                         " window.confirm = () => false;"
                         " document.querySelector('.cal-item-del').click(); }")
        assert _appels(calques) == []

    def test_supprimer_un_calque_inactif_recharge_la_liste(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}],
                         "DELETE /cartography/api/calques/1": {"ok": True}})
        calques.evaluate("async () => { await _loadCalqueList(); window.__appels = [];"
                         " window.confirm = () => true;"
                         " window.__table['GET /cartography/api/calques'] = [];"
                         " document.querySelector('.cal-item-del').click(); }")
        calques.wait_for_function("() => window.__appels.length >= 2")
        assert _appels(calques) == [("DELETE", "/cartography/api/calques/1"),
                                    ("GET", "/cartography/api/calques")]
        calques.wait_for_function(
            "() => document.querySelectorAll('#cal-list .cal-item').length === 1")


class TestCalquesActivation:
    def test_activer_charge_l_etat_et_pose_le_badge(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 5, "name": "Été"}],
                         "GET /cartography/api/calques/5": ETAT_CALQUE,
                         "GET /cartography/api/liaisons": [],
                         "POST /cartography/api/calques/5/apply": {"ok": True}})
        calques.evaluate("async () => { await _loadCalqueList(); isDirty = true;"
                         " await _activateCalque(5); }")
        etat = calques.evaluate("() => ({ actif: activeCalqueId, sale: isDirty,"
                                " labels: state.shapes.map(s => s.label),"
                                " conns: state.connections.length, bw: state.bandWidth,"
                                " badge: document.getElementById('calque-badge').style.display,"
                                " nom: document.getElementById('calque-badge-name').textContent })")
        assert etat == {"actif": 5, "sale": False, "labels": ["Du calque"],
                        "conns": 0,   # la flèche vers une forme absente est écartée
                        "bw": 3200, "badge": "flex", "nom": "Été"}
        assert ("POST", "/cartography/api/calques/5/apply") in _appels(calques)
        assert _liste(calques) == [["Master", False], ["Été", True]]

    def test_une_erreur_du_serveur_laisse_le_master(self, calques):
        _fetch(calques, {"GET /cartography/api/calques/5": {"error": "introuvable"}})
        calques.evaluate("() => _activateCalque(5)")
        assert calques.evaluate("() => activeCalqueId") is None
        assert _toast(calques) == "editor.toast.layer_load_errorintrouvable"
        assert calques.evaluate("() => state.shapes[0].label") == "Base"

    def test_une_coupure_reseau_est_annoncee(self, calques):
        _fetch(calques, {})
        calques.evaluate("() => _activateCalque(5)")
        assert _toast(calques) == "editor.toast.layer_network_error"
        assert calques.evaluate("() => activeCalqueId") is None

    def test_rechoisir_le_calque_actif_revient_au_master(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [],
                         "POST /cartography/api/calques/deactivate": {"ok": True}})
        calques.evaluate("() => { activeCalqueId = 5; return _switchCalque(5); }")
        assert calques.evaluate("() => activeCalqueId") is None
        assert ("POST", "/cartography/api/calques/deactivate") in _appels(calques)
        assert calques.evaluate("() => document.getElementById('calque-badge')"
                                ".style.display") == "none"

    def test_changer_de_calque_avec_des_modifs_annulees_ne_bouge_pas(self, calques):
        calques.evaluate(UNSAVED_MODAL)
        _fetch(calques, {})
        calques.evaluate("() => { isDirty = true; window.__p = _switchCalque(5); }")
        assert calques.evaluate("() => document.getElementById('unsaved-modal')"
                                ".style.display") == "flex"
        calques.evaluate("() => document.getElementById('unsaved-btn-cancel').click()")
        calques.evaluate("() => window.__p")
        assert calques.evaluate("() => [activeCalqueId, isDirty]") == [None, True]
        assert _appels(calques) == []

    def test_changer_de_calque_en_abandonnant_les_modifs(self, calques):
        calques.evaluate(UNSAVED_MODAL)
        _fetch(calques, {"GET /cartography/api/calques/5": ETAT_CALQUE,
                         "GET /cartography/api/liaisons": [],
                         "POST /cartography/api/calques/5/apply": {"ok": True}})
        calques.evaluate("() => { isDirty = true; window.__p = _switchCalque(5); }")
        calques.evaluate("() => document.getElementById('unsaved-btn-discard').click()")
        calques.evaluate("() => window.__p")
        assert calques.evaluate("() => [activeCalqueId, isDirty]") == [5, False]

    def test_echap_dans_la_modale_vaut_annuler(self, calques):
        calques.evaluate(UNSAVED_MODAL)
        _fetch(calques, {})
        calques.evaluate("() => { isDirty = true; window.__p = _switchCalque(5); }")
        calques.keyboard.press("Escape")
        calques.evaluate("() => window.__p")
        assert calques.evaluate("() => activeCalqueId") is None

    def test_ctrl_s_dans_la_modale_enregistre_avant_de_changer(self, calques):
        calques.evaluate(UNSAVED_MODAL)
        _fetch(calques, {"POST /cartography/api/save": {"ok": True},
                         "GET /cartography/api/calques": [],
                         "GET /cartography/api/calques/5": ETAT_CALQUE,
                         "GET /cartography/api/liaisons": [],
                         "POST /cartography/api/calques/5/apply": {"ok": True}})
        calques.evaluate("() => { isDirty = true; window.__p = _switchCalque(5); }")
        calques.keyboard.press("Control+s")
        calques.evaluate("() => window.__p")
        assert _appels(calques)[0] == ("POST", "/cartography/api/save")
        assert calques.evaluate("() => activeCalqueId") == 5

    def test_desactiver_recharge_la_carto_de_l_entite(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [],
                         "POST /cartography/api/calques/deactivate": {"ok": True},
                         "GET /cartography/api/load/Ma%20carto": {
                             "bands": [{"id": "b1", "label": "H", "color": "#f00",
                                        "height": 200}],
                             "shapes": [_p(1, 300, -150, "Rechargée")],
                             "connections": []},
                         "GET /cartography/api/liaisons": []})
        calques.evaluate("""() => { activeCalqueId = 5; window.OPTIQCARTO_HAS_CARTO = true;
          window.OPTIQCARTO_DEFAULT_NAME = 'Ma carto'; return _deactivateCalque(); }""")
        assert calques.evaluate("() => state.shapes[0].label") == "Rechargée"
        assert calques.evaluate("() => isDirty") is False

    def test_le_bouton_du_badge_desactive(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [],
                         "POST /cartography/api/calques/deactivate": {"ok": True}})
        calques.evaluate("() => { activeCalqueId = 5;"
                         " document.getElementById('calque-badge-deactivate').click(); }")
        calques.wait_for_function("() => activeCalqueId === null")


class TestCalquesCreationEtSauvegarde:
    def test_creer_envoie_le_nom_et_l_etat_courant(self, calques):
        _fetch(calques, {"POST /cartography/api/calques": {"ok": True, "id": 8},
                         "GET /cartography/api/calques": [{"id": 8, "name": "Neuf"}]})
        calques.evaluate("() => _createCalque('Neuf')")
        m, url, corps = calques.evaluate("() => window.__appels[0]")
        import json
        corps = json.loads(corps)
        assert (m, url, corps["name"]) == ("POST", "/cartography/api/calques", "Neuf")
        assert corps["state"]["shapes"][0]["label"] == "Base"
        assert calques.evaluate("() => [activeCalqueId, _calqueIsNew]") == [8, True]
        assert _toast(calques) == "editor.toast.layer_created"
        assert _liste(calques) == [["Master", False], ["Neuf", True]]

    def test_creer_refuse_par_le_serveur(self, calques):
        _fetch(calques, {"POST /cartography/api/calques": {"error": "Nom requis"}})
        calques.evaluate("() => _createCalque('x')")
        assert calques.evaluate("() => activeCalqueId") is None
        assert _toast(calques) == "editor.toast.layer_create_errorNom requis"

    def test_creer_sans_reseau(self, calques):
        _fetch(calques, {})
        calques.evaluate("() => _createCalque('x')")
        assert _toast(calques) == "editor.toast.layer_create_net_error"

    def test_le_formulaire_refuse_un_nom_vide(self, calques):
        _fetch(calques, {})
        calques.evaluate("() => { document.getElementById('btn-cal-new').click();"
                         " document.getElementById('cal-new-input').value = '   ';"
                         " document.getElementById('cal-new-confirm').click(); }")
        assert _toast(calques) == "editor.toast.layer_name_required"
        assert _appels(calques) == []

    def test_entree_dans_le_champ_cree_le_calque(self, calques):
        _fetch(calques, {"POST /cartography/api/calques": {"ok": True, "id": 8},
                         "GET /cartography/api/calques": [{"id": 8, "name": "Clavier"}]})
        calques.evaluate("() => document.getElementById('btn-cal-new').click()")
        assert calques.evaluate("() => document.getElementById('cal-new-row')"
                                ".style.display") == "flex"
        calques.fill("#cal-new-input", "  Clavier ")
        calques.press("#cal-new-input", "Enter")
        calques.wait_for_function("() => activeCalqueId === 8")
        assert calques.evaluate("() => document.getElementById('cal-new-row')"
                                ".style.display") == "none"

    def test_echap_dans_le_champ_referme_la_ligne(self, calques):
        calques.evaluate("() => document.getElementById('btn-cal-new').click()")
        calques.press("#cal-new-input", "Escape")
        assert calques.evaluate("() => document.getElementById('cal-new-row')"
                                ".style.display") == "none"

    def test_ouvrir_la_section_charge_la_liste(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}]})
        calques.evaluate("() => { document.getElementById('cal-section').classList"
                         ".remove('open'); document.getElementById('btn-cal-toggle').click(); }")
        assert calques.evaluate("() => document.getElementById('cal-section')"
                                ".classList.contains('open')")
        calques.wait_for_function("() => document.querySelectorAll('#cal-list .cal-item')"
                                  ".length === 2")
        # Un clic ailleurs referme.
        calques.evaluate("() => document.body.click()")
        assert not calques.evaluate("() => document.getElementById('cal-section')"
                                    ".classList.contains('open')")

    def test_enregistrer_un_calque_actif_passe_par_le_calque(self, calques):
        _fetch(calques, {"PUT /cartography/api/calques/5": {"ok": True}})
        ok = calques.evaluate("() => { activeCalqueId = 5; isDirty = true; return saveJSON(); }")
        assert ok is True
        assert _appels(calques) == [("PUT", "/cartography/api/calques/5")]
        assert calques.evaluate("() => isDirty") is False

    def test_enregistrer_un_calque_refuse(self, calques):
        _fetch(calques, {"PUT /cartography/api/calques/5": {"error": "verrou"}})
        ok = calques.evaluate("() => { activeCalqueId = 5; isDirty = true; return saveJSON(); }")
        assert ok is False
        assert _toast(calques) == "editor.toast.error_prefixverrou"
        assert calques.evaluate("() => isDirty") is True

    def test_enregistrer_un_calque_sans_reseau(self, calques):
        _fetch(calques, {})
        ok = calques.evaluate("() => { activeCalqueId = 5; return _saveCalque('/cartography'); }")
        assert ok is False
        assert _toast(calques) == "editor.toast.save_network_error"

    def test_sans_calque_actif_rien_n_est_envoye(self, calques):
        _fetch(calques, {})
        assert calques.evaluate("() => _saveCalque('/cartography')") is False
        assert _appels(calques) == []

    def test_un_calque_neuf_trop_different_demande_confirmation(self, calques):
        calques.evaluate("""() => document.body.insertAdjacentHTML('beforeend', `
          <div id="cal-diff-modal" style="display:none"><p id="cal-diff-desc"></p>
          <button id="cal-diff-confirm"></button><button id="cal-diff-cancel"></button></div>`)""")
        _fetch(calques, {"PUT /cartography/api/calques/5": {"ok": True}})
        calques.evaluate("""() => {
          _baseStateForDiff = JSON.parse(JSON.stringify(state));
          activeCalqueId = 5; _calqueIsNew = true;
          state.bands = [];
          state.shapes = [{ id: 99, type: 'process', label: 'Tout autre', x: 0, y: 0,
                            w: 10, h: 10 }];
          window.__p = _saveCalque('/cartography');
        }""")
        assert calques.evaluate("() => document.getElementById('cal-diff-modal')"
                                ".style.display") == "flex"
        calques.evaluate("() => document.getElementById('cal-diff-cancel').click()")
        assert calques.evaluate("() => window.__p") is False
        assert _appels(calques) == []
        # Toujours « neuf » : la prochaine sauvegarde redemandera.
        assert calques.evaluate("() => _calqueIsNew") is True
        calques.evaluate("() => { window.__p = _saveCalque('/cartography'); }")
        calques.evaluate("() => document.getElementById('cal-diff-confirm').click()")
        assert calques.evaluate("() => window.__p") is True
        assert calques.evaluate("() => [_calqueIsNew, _baseStateForDiff]") == [False, None]
        calques.evaluate("() => document.getElementById('cal-diff-modal').remove()")


class TestEcartEntreCalques:
    BASE = {"bands": [{"id": "b1"}, {"id": "b2", "deleted": True}],
            "shapes": [{"id": 1}, {"id": 2}, {"id": 3}], "connections": [], "groups": []}

    def _ecart(self, page, a, b):
        return page.evaluate("([a, b]) => _calcDiffPercent(a, b)", [a, b])

    def test_deux_etats_identiques_ne_different_pas(self, editeur):
        assert self._ecart(editeur, self.BASE, self.BASE) == 0

    def test_deux_etats_vides_ne_different_pas(self, editeur):
        assert self._ecart(editeur, {}, {}) == 0

    def test_une_forme_modifiee_sur_quatre_elements(self, editeur):
        autre = dict(self.BASE, shapes=[{"id": 1}, {"id": 2}, {"id": 3, "label": "x"}])
        assert self._ecart(editeur, self.BASE, autre) == pytest.approx(0.25)

    def test_ajout_et_suppression_comptent_chacun(self, editeur):
        autre = dict(self.BASE, shapes=[{"id": 1}, {"id": 2}, {"id": 4}])
        assert self._ecart(editeur, self.BASE, autre) == pytest.approx(2 / 5)

    def test_une_bande_masquee_ne_compte_pas(self, editeur):
        autre = dict(self.BASE, bands=[{"id": "b1"}])
        assert self._ecart(editeur, self.BASE, autre) == 0


class TestReportDuMaster:
    def test_enregistrer_le_master_propose_le_report_aux_calques(self, calques):
        nom = '<b id="injecte">Été</b>'
        _fetch(calques, {"POST /cartography/api/save": {"ok": True},
                         "GET /cartography/api/calques": [{"id": 1, "name": nom},
                                                          {"id": 2, "name": "Hiver"}],
                         "PUT /cartography/api/calques/1": {"ok": True},
                         "PUT /cartography/api/calques/2": {"error": "x"}})
        assert calques.evaluate("() => saveJSON()") is True
        calques.wait_for_selector("#_prop-apply")
        libelles = calques.evaluate(
            "() => [...document.querySelectorAll('.calque-propagate-cb')]"
            ".map(cb => cb.nextElementSibling.textContent.trim())")
        assert libelles == [nom, "Hiver"]
        assert calques.evaluate("() => !document.getElementById('injecte')")
        calques.evaluate("() => document.getElementById('_prop-apply').click()")
        calques.wait_for_function(
            "() => document.getElementById('toast').textContent.startsWith('1 ')")
        assert _toast(calques) == ("1 editor.master_propagate_done "
                                   "editor.propagate_failures")
        puts = [a for a in _appels(calques) if a[0] == "PUT"]
        assert sorted(puts) == [("PUT", "/cartography/api/calques/1"),
                                ("PUT", "/cartography/api/calques/2")]

    def test_decocher_tout_n_envoie_rien(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}]})
        calques.evaluate("() => _offerMasterPropagation('/cartography')")
        calques.wait_for_selector("#_prop-apply")
        calques.evaluate("() => { document.querySelector('.calque-propagate-cb').checked = false;"
                         " window.__appels = [];"
                         " document.getElementById('_prop-apply').click(); }")
        assert _appels(calques) == []
        assert calques.evaluate("() => !document.getElementById('_prop-apply')")

    def test_passer_ferme_sans_rien_envoyer(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": [{"id": 1, "name": "Été"}]})
        calques.evaluate("() => _offerMasterPropagation('/cartography')")
        calques.wait_for_selector("#_prop-skip")
        calques.evaluate("() => { window.__appels = [];"
                         " document.getElementById('_prop-skip').click(); }")
        assert _appels(calques) == []
        assert calques.evaluate("() => !document.getElementById('_prop-skip')")

    def test_aucun_calque_aucune_fenetre(self, calques):
        _fetch(calques, {"GET /cartography/api/calques": []})
        calques.evaluate("() => _offerMasterPropagation('/cartography')")
        assert calques.evaluate("() => !document.getElementById('_prop-apply')")


# ══════════════════════════════════════════════════════════════════════════
# Création plurielle
# ══════════════════════════════════════════════════════════════════════════

CREES = ("() => state.shapes.filter(s => s.id >= 1000).map(s => ({ id: s.id, label: s.label,"
         " x: s.x, y: s.y, w: s.w, h: s.h, color: s.color,"
         " bande: (getBandForY(s.y + s.h / 2) || {}).label }))")


def _creer(page, counts, nom="", auto=True, typ="process", sous=None):
    page.evaluate("([t, st, c, n, a]) => _createBulkShapes(t, st, c, n, a)",
                  [typ, sous, counts, nom, auto])
    return page.evaluate(CREES)


def _chevauchent(a, b):
    return (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
            and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"])


class TestCreationPlurielle:
    def test_chaque_forme_tombe_dans_sa_bande(self, editeur):
        _poser(editeur, [])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 2}, {"bandIdx": 1, "count": 3}])
        assert sorted(c["bande"] for c in crees) == ["Bas", "Bas", "Bas", "Haut", "Haut"]
        assert {c["bande"]: c["color"] for c in crees} == {"Haut": "#ff0000", "Bas": "#0000ff"}
        assert _toast(editeur) == "editor.toast.bulk_created"

    def test_les_formes_creees_ne_se_chevauchent_pas_ni_l_existant(self, editeur):
        _poser(editeur, [_p(1, 160, -180, "Déjà là", w=200, h=150)])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 6}])
        toutes = crees + [dict(_p(1, 160, -180, w=200, h=150))]
        for i, a in enumerate(toutes):
            for b in toutes[i + 1:]:
                assert not _chevauchent(a, b), (a, b)

    def test_numerotation_automatique(self, editeur):
        _poser(editeur, [])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 2}, {"bandIdx": 1, "count": 1}],
                       nom="Tâche")
        assert sorted(c["label"] for c in crees) == ["Tâche 1", "Tâche 2", "Tâche 3"]

    def test_sans_numerotation_le_nom_est_repete(self, editeur):
        _poser(editeur, [])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 2}], nom="Contrôle", auto=False)
        assert [c["label"] for c in crees] == ["Contrôle", "Contrôle"]

    def test_sans_nom_les_formes_sont_vides(self, editeur):
        _poser(editeur, [])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 1}], nom="")
        assert crees[0]["label"] == ""

    def test_une_bande_pleine_annonce_ce_qui_n_a_pas_tenu(self, editeur):
        _poser(editeur, [], bandWidth=600)
        crees = _creer(editeur, [{"bandIdx": 0, "count": 30}])
        assert 0 < len(crees) < 30
        assert _toast(editeur) == "editor.toast.bulk_partial"

    def test_une_bande_supprimee_est_sautee(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { state.bands[0].deleted = true; }")
        crees = _creer(editeur, [{"bandIdx": 0, "count": 2}, {"bandIdx": 1, "count": 1}])
        assert len(crees) == 1
        # Haut masquée, Bas remonte à [-200, 0[ : la forme y est.
        assert crees[0]["bande"] == "Bas"

    def test_un_type_inconnu_ne_cree_rien(self, editeur):
        _poser(editeur, [])
        assert _creer(editeur, [{"bandIdx": 0, "count": 2}], typ="nimporte") == []

    def test_la_creation_se_defait_d_un_coup(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => snapshot()")
        _creer(editeur, [{"bandIdx": 0, "count": 3}])
        editeur.evaluate("() => undo()")
        assert editeur.evaluate(CREES) == []

    def test_le_renvoi_garde_sa_taille_et_son_sous_type(self, editeur):
        _poser(editeur, [])
        crees = _creer(editeur, [{"bandIdx": 0, "count": 1}], typ="start-end")
        assert (crees[0]["w"], crees[0]["h"]) == (90, 90)
        sous = editeur.evaluate("() => state.shapes.find(s => s.id >= 1000).subtype")
        assert sous == "normal"
        _poser(editeur, [])
        _creer(editeur, [{"bandIdx": 0, "count": 1}], sous="external")
        assert editeur.evaluate("() => state.shapes.find(s => s.id >= 1000).subtype") \
            == "external"


def _modale(page, typ="process", sous=None):
    page.evaluate("([t, s]) => _openBulkModal(t, s, 'Activité', 'normal')", [typ, sous])


class TestModaleCreationPlurielle:
    def test_sans_bande_pas_de_modale(self, editeur):
        _poser(editeur, [], bands=[])
        _modale(editeur)
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")
        assert _toast(editeur) == "editor.toast.no_bands"

    def test_une_ligne_par_bande_active(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => { state.bands.push({ id: 'b3', label: 'Cachée',"
                         " color: '#000', height: 200, deleted: true }); }")
        _modale(editeur)
        assert editeur.evaluate("() => document.querySelectorAll('#_bulk-modal ._bulk-val')"
                                ".length") == 2

    def test_les_compteurs_sont_bornes_entre_zero_et_trente(self, editeur):
        _poser(editeur, [])
        _modale(editeur)
        vals = editeur.evaluate("""() => {
          const m = document.getElementById('_bulk-modal');
          const dec = m.querySelector('._bs-dec[data-bi="0"]');
          const inc = m.querySelector('._bs-inc[data-bi="1"]');
          for (let i = 0; i < 5; i++) dec.click();
          for (let i = 0; i < 40; i++) inc.click();
          return [...m.querySelectorAll('._bulk-val')].map(v => v.textContent);
        }""")
        assert vals == ["0", "30"]

    def test_valider_cree_selon_les_compteurs_et_le_nom(self, editeur):
        """⚠️ Le geste a changé le 09/12, pas le SUJET : les compteurs partent
        désormais de ZÉRO. Ils partaient de 1, et « Créer » garde tout ce qui
        est `> 0` — demander 2 sur une bande en posait 2 là **et une sur
        chacune des autres**. Le cas cliquait donc une fois en moins et une
        fois en trop ; garder sa prémisse, ce serait affirmer ce qu'on vient
        de retirer. Deux formes dans « Bas », et rien ailleurs."""
        _poser(editeur, [])
        _modale(editeur)
        editeur.evaluate("""() => {
          const m = document.getElementById('_bulk-modal');
          const inc = m.querySelector('._bs-inc[data-bi="1"]');
          inc.click(); inc.click();
          m.querySelector('#_bulk-name-input').value = '  Étape ';
          m.querySelector('#_bulk-autonumber').checked = true;
          m.querySelector('#_bulk-ok').click();
        }""")
        crees = editeur.evaluate(CREES)
        assert sorted((c["bande"], c["label"]) for c in crees) == [
            ("Bas", "Étape 1"), ("Bas", "Étape 2")]
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")

    def test_tout_a_zero_n_cree_rien(self, editeur):
        _poser(editeur, [])
        _modale(editeur)
        editeur.evaluate("""() => {
          const m = document.getElementById('_bulk-modal');
          m.querySelectorAll('._bs-dec').forEach(b => b.click());
          m.querySelector('#_bulk-ok').click();
        }""")
        assert editeur.evaluate(CREES) == []
        assert _toast(editeur) == "editor.toast.no_shapes_create"

    def test_annuler_ou_cliquer_le_fond_ferme(self, editeur):
        _poser(editeur, [])
        _modale(editeur)
        editeur.evaluate("() => document.getElementById('_bulk-cancel').click()")
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")
        _modale(editeur)
        editeur.evaluate("() => { const o = document.getElementById('_bulk-modal');"
                         " o.dispatchEvent(new MouseEvent('click', { bubbles: true })); }")
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")
        assert editeur.evaluate(CREES) == []

    def test_le_nom_d_une_bande_s_affiche_en_texte(self, editeur):
        """Le nom d'une bande est saisi par l'utilisateur (ou lu dans un Visio
        importé) : il ne doit pas devenir du balisage dans la modale."""
        _poser(editeur, [], bands=[
            {"id": "b1", "label": '<img src=x onerror="window.__pwn=2">R&D', "color": "#f00",
             "height": 200}])
        editeur.evaluate("() => { window.__pwn = 0; }")
        _modale(editeur)
        editeur.wait_for_timeout(50)
        ligne = editeur.evaluate(
            "() => { const s = document.querySelector('#_bulk-modal ._bulk-band-list span[title]');"
            " return [s.textContent, s.title]; }")
        assert ligne == ['<img src=x onerror="window.__pwn=2">R&D'] * 2
        assert editeur.evaluate("() => document.querySelectorAll('#_bulk-modal img').length") == 0
        assert editeur.evaluate("() => window.__pwn") == 0

    def test_une_bande_sans_nom_est_nommee(self, editeur):
        _poser(editeur, [], bands=[{"id": "b1", "label": "", "color": "#f00", "height": 200}])
        _modale(editeur)
        assert editeur.evaluate(
            "() => document.querySelector('#_bulk-modal ._bulk-band-list span[title]')"
            ".textContent") == "(sans nom)"


class TestPanneauCreationPlurielle:
    PANNEAU = """([t, s]) => {
      document.getElementById('_bulk-wrap')?.remove();
      document.body.insertAdjacentHTML('beforeend', `<div id="_bulk-wrap" class="open">
        <button id="_bulk-anchor">+</button><div class="shape-sub-dropdown"></div></div>`);
      const w = document.getElementById('_bulk-wrap');
      _showBulkPanel(t, s, w, document.getElementById('_bulk-anchor'));
    }"""

    def test_le_panneau_nomme_la_forme_et_ouvre_la_modale(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(self.PANNEAU, ["special", None])
        assert "editor.shape_subactivity" in editeur.evaluate(
            "() => document.getElementById('_bulk-side-panel').textContent")
        editeur.evaluate("() => document.getElementById('_bulk-open-modal').click()")
        assert editeur.evaluate("() => !document.getElementById('_bulk-side-panel')")
        assert editeur.evaluate("() => !document.getElementById('_bulk-wrap')"
                                ".classList.contains('open')")
        assert "editor.shape_subactivity" in editeur.evaluate(
            "() => document.getElementById('_bulk-modal').textContent")
        editeur.evaluate("() => document.getElementById('_bulk-modal').remove()")

    @pytest.mark.parametrize("sous,cle", [("external", "editor.shape_ext_activity"),
                                          ("extco", "editor.shape_extco")])
    def test_le_sous_type_l_emporte_sur_le_type(self, editeur, sous, cle):
        _poser(editeur, [])
        editeur.evaluate(self.PANNEAU, ["process", sous])
        assert cle in editeur.evaluate(
            "() => document.getElementById('_bulk-side-panel').textContent")
        assert editeur.evaluate(
            "() => !!document.querySelector('#_bulk-side-panel .shape-sub-preview--%s')" % sous)

    def test_sans_menu_deroulant_pas_de_panneau(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("""() => {
          document.getElementById('_bulk-side-panel')?.remove();
          const w = document.createElement('div');
          _showBulkPanel('process', null, w, w);
        }""")
        assert editeur.evaluate("() => !document.getElementById('_bulk-side-panel')")

    def test_quitter_le_panneau_vers_l_exterieur_le_ferme(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(self.PANNEAU, ["process", None])
        editeur.evaluate("""() => {
          const p = document.getElementById('_bulk-side-panel');
          p.dispatchEvent(new MouseEvent('mouseenter'));
          p.dispatchEvent(new MouseEvent('mouseleave', { relatedTarget: document.body }));
        }""")
        assert editeur.evaluate("() => !document.getElementById('_bulk-side-panel')")

    def test_revenir_vers_le_menu_garde_le_panneau(self, editeur):
        _poser(editeur, [])
        editeur.evaluate(self.PANNEAU, ["process", None])
        editeur.evaluate("""() => {
          const p = document.getElementById('_bulk-side-panel');
          p.dispatchEvent(new MouseEvent('mouseleave',
            { relatedTarget: document.getElementById('_bulk-anchor') }));
        }""")
        assert editeur.evaluate("() => !!document.getElementById('_bulk-side-panel')")
        editeur.evaluate("() => document.getElementById('_bulk-side-panel').remove()")


# ══════════════════════════════════════════════════════════════════════════
# Les noms saisis s'affichent en TEXTE (liste latérale, ouverture de fichier)
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ La carto d'une entité est partagée : un libellé d'activité, de bande, de
# flèche ou de groupe écrit par un collègue (ou lu dans un Visio importé)
# arrivait tel quel dans innerHTML — du balisage exécuté chez qui ouvre
# l'éditeur.

PIEGE = '<img src=x onerror="window.__pwn=(window.__pwn||0)+1">'


def _liste_laterale(page):
    page.wait_for_timeout(50)
    return page.evaluate(
        "() => ({ textes: [...document.querySelectorAll('#canvas-map-list span')]"
        ".map(s => s.textContent), imgs: document.querySelectorAll("
        "'#canvas-map-list img').length, pwn: window.__pwn || 0 })")


class TestNomsAffichesEnTexte:
    def test_libelles_de_forme_de_bande_et_de_fleche(self, editeur):
        editeur.evaluate("() => { window.__pwn = 0; }")
        _poser(editeur, [_p(1, 300, -150, "A" + PIEGE), _p(2, 700, -150, "B")],
               bands=[{"id": "b1", "label": "Bande" + PIEGE, "color": "#f00",
                       "height": 400}],
               connections=[{"id": 9, "fromId": 1, "toId": 2, "color": "#333",
                             "label": "flux" + PIEGE}])
        editeur.evaluate("() => renderCanvasMap()")
        res = _liste_laterale(editeur)
        assert res["imgs"] == 0 and res["pwn"] == 0
        for attendu in ("A" + PIEGE, "Bande" + PIEGE, "flux" + PIEGE):
            assert attendu in res["textes"], attendu

    def test_fleche_sans_libelle_nommee_par_ses_bouts(self, editeur):
        editeur.evaluate("() => { window.__pwn = 0; }")
        _poser(editeur, [_p(1, 300, -150, "A" + PIEGE), _p(2, 700, -150, "B")],
               connections=[{"id": 9, "fromId": 1, "toId": 2, "color": "#333"}])
        editeur.evaluate("() => renderCanvasMap()")
        res = _liste_laterale(editeur)
        assert "A%s → B" % PIEGE in res["textes"]
        assert res["imgs"] == 0 and res["pwn"] == 0

    def test_groupe_deplie_et_ses_membres(self, editeur):
        editeur.evaluate("() => { window.__pwn = 0; }")
        _poser(editeur, [_p(1, 300, -150, "Membre" + PIEGE)])
        editeur.evaluate("""(piege) => {
          state.groups = [{ id: 50, label: 'Groupe' + piege, shapeIds: [1] }];
          expandedGroups.add(50);
          renderCanvasMap();
        }""", PIEGE)
        res = _liste_laterale(editeur)
        assert "Groupe" + PIEGE in res["textes"]
        assert "Membre" + PIEGE in res["textes"]
        assert res["imgs"] == 0 and res["pwn"] == 0
        editeur.evaluate("() => { expandedGroups.delete(50); state.groups = []; }")

    def test_une_couleur_ne_sort_pas_de_son_attribut(self, editeur):
        _poser(editeur, [dict(_p(1, 300, -150, "A"), color='red"><b id="hors-style">')])
        editeur.evaluate("() => { state.shapes[0].color = 'red\"><b id=\"hors-style\">';"
                         " renderCanvasMap(); }")
        assert editeur.evaluate("() => !document.getElementById('hors-style')")

    def test_un_nom_de_fichier_dans_la_fenetre_d_ouverture(self, editeur):
        editeur.evaluate("""() => {
          window.__pwn = 0;
          if (!document.getElementById('load-dialog'))
            document.body.insertAdjacentHTML('beforeend',
              '<div id="load-dialog" class="hidden"><div id="load-list"></div></div>');
        }""")
        _fetch(editeur, {"GET /cartography/api/list": ["Carto" + PIEGE, "Simple"]})
        editeur.evaluate("() => openLoadDialog()")
        editeur.wait_for_timeout(50)
        res = editeur.evaluate("() => ({ noms: [...document.querySelectorAll("
                               "'#load-list .load-item span')].map(s => s.textContent),"
                               " imgs: document.querySelectorAll('#load-list img').length,"
                               " pwn: window.__pwn, ouvert: !document.getElementById("
                               "'load-dialog').classList.contains('hidden') })")
        assert res == {"noms": ["Carto" + PIEGE, "Simple"], "imgs": 0, "pwn": 0,
                       "ouvert": True}
        editeur.evaluate("() => document.getElementById('load-dialog').classList.add('hidden')")


class TestAucuneErreurDePage:
    def test_le_module_n_a_leve_aucune_erreur_non_rattrapee(self, editeur):
        assert not editeur.erreurs, editeur.erreurs[:3]
