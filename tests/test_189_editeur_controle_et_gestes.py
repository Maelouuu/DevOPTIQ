# tests/test_189_editeur_controle_et_gestes.py
"""
L'éditeur carto, EXÉCUTÉ : le contrôle de cohérence, ses corrections, et les
gestes de sélection (aligner, supprimer, défaire).

⚠️ Mesuré le 04/12/2026 par la couverture de précision de Chromium (CDP
`Profiler.takePreciseCoverage`) sur test_173/174/188 : 149 des 204 fonctions
nommées d'`editor.js` n'étaient JAMAIS exécutées. Parmi elles, tout le
« diagnosticien » (`runCartoCheck` → `_computeFixes` → `_showFixPreview` →
`_applyFixes`) : un bouton qui SUPPRIME des renvois et RENOMME des activités
sur la carto de l'utilisateur, sans un seul contrôle qui le fasse tourner.

Même harnais que test_173 (vrais scripts servis depuis une origine virtuelle).
Chaque cas repose son propre décor : la page est partagée par le module.
"""
import pytest

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)

# Deux bandes : Haut [-200, 0[, Bas [0, 200[.
DECOR_CTRL = """(spec) => {
  state.bands = [
    { id: 'b1', label: 'Haut', color: '#ff0000', height: 200 },
    { id: 'b2', label: 'Bas',  color: '#0000ff', height: 200 },
  ];
  state.shapes = spec.shapes;
  // ⚠️ `ensureMarker` lit `c.color` sans défaut : une flèche sans couleur lève.
  state.connections = (spec.connections || []).map(c => ({ color: '#333', ...c }));
  state.groups = spec.groups || [];
  state.showBands = true;
  state.bandWidth = 2000;
  state.nextId = 1000;
  clearSelection();
  document.getElementById('_carto-check-panel')?.remove();
  document.getElementById('_carto-fix-overlay')?.remove();
  render();
}"""

# Ce que `setPropsOpen` / `updateProps` lisent sans garde : absents du scaffold
# de test_173, ils feraient lever `deleteSelected` / `undo` APRÈS la mutation.
IDS_PANNEAU = [
    "canvas-wrap", "properties", "prop-nothing", "prop-shape", "prop-connection",
    "prop-band", "prop-group", "prop-align", "prop-align-count", "prop-label",
    "prop-color", "prop-text-color", "prop-stroke-color", "prop-stroke-group",
    "prop-font-size", "prop-width", "prop-height", "prop-validation-enabled",
    "prop-validation-color", "prop-subtype-row", "prop-variant-row",
    "prop-liaison-row", "prop-liaison-label", "conn-color", "conn-label",
    "conn-style-solid", "conn-style-dashed", "conn-routing-ortho",
    "conn-routing-smooth", "band-label", "band-color", "band-height",
    "band-font-size", "band-pastel-preview", "group-label-input",
    "group-color-input", "group-shapes-list", "add-corner-group",
    "subtype-btn-normal", "subtype-btn-external", "subtype-btn-extco",
    "variant-btn-0", "variant-btn-1",
]
PANNEAUX = """(ids) => {
  for (const id of ids) {
    if (document.getElementById(id)) continue;
    const el = document.createElement(id === 'group-shapes-list' ? 'div' : 'input');
    el.id = id; el.style.display = 'none';
    document.body.appendChild(el);
  }
}"""

ISSUES = "() => { const out = []; const o = window._showCheckPanel; " \
         "window._showCheckPanel = (i) => out.push(...i); try { runCartoCheck(); } " \
         "finally { window._showCheckPanel = o; } " \
         "return out.map(i => [i.type, i.shape.id]); }"


def _p(i, x, y, label, typ="process", w=120, h=60):
    return {"id": i, "type": typ, "label": label, "x": x, "y": y, "w": w, "h": h,
            "color": "#22c55e"}


def _poser(page, shapes, connections=None, groups=None):
    page.evaluate(PANNEAUX, IDS_PANNEAU)
    page.evaluate(DECOR_CTRL, {"shapes": shapes, "connections": connections or [],
                               "groups": groups or []})


def _issues(page):
    return sorted(tuple(x) for x in page.evaluate(ISSUES))


# ══════════════════════════════════════════════════════════════════════════
# runCartoCheck : ce que le diagnosticien relève
# ══════════════════════════════════════════════════════════════════════════

class TestControleDeCarto:
    def test_carto_vide_annonce_un_toast_sans_panneau(self, editeur):
        _poser(editeur, [])
        editeur.evaluate("() => runCartoCheck()")
        assert editeur.evaluate("() => document.getElementById('toast').textContent") \
            == "editor.toast.no_shapes_check"
        assert editeur.evaluate("() => !document.getElementById('_carto-check-panel')")

    def test_activite_sans_fleche_est_isolee(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 1}])
        assert ("isolated", 2) in _issues(editeur)
        assert ("isolated", 1) not in _issues(editeur)

    def test_fleche_vers_un_groupe_connecte_ses_membres(self, editeur):
        """Le cadre d'un groupe expose des poignées : ses membres ne sont pas
        « sans connexion » (même règle que `_bouts` côté serveur)."""
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 50}],
               [{"id": 50, "shapeIds": [2]}])
        assert not [i for i in _issues(editeur) if i[0] == "isolated"]

    def test_renvoi_sans_activite_homonyme_est_signale(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre"),
                         _p(2, 100, -150, "Acheter", typ="start-end", w=90, h=90),
                         _p(3, 100, 50, "  vendre ", typ="start-end", w=90, h=90)],
               [{"id": 9, "fromId": 2, "toId": 1}, {"id": 8, "fromId": 3, "toId": 1}])
        renvois = [i for i in _issues(editeur) if i[0] == "renvoi"]
        assert renvois == [("renvoi", 2)]

    def test_renvoi_sans_nom_est_signale(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"),
                         _p(2, 100, -150, "", typ="start-end", w=90, h=90)],
               [{"id": 9, "fromId": 2, "toId": 1}])
        assert ("renvoi", 2) in _issues(editeur)

    def test_activite_sous_la_derniere_bande_est_hors_bande(self, editeur):
        _poser(editeur, [_p(1, 300, 400, "Perdue"), _p(2, 600, 50, "Dedans")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        assert [i for i in _issues(editeur) if i[0] == "outofband"] == [("outofband", 1)]

    def test_une_bande_masquee_ne_compte_plus(self, editeur):
        _poser(editeur, [_p(1, 300, 50, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        # Bas masquée : Haut reste seule, [-200, 0[ → A (milieu 80) en sort.
        editeur.evaluate("() => { state.bands[1].deleted = true; }")
        assert ("outofband", 1) in _issues(editeur)

    def test_noms_en_double_signalent_chaque_occurrence(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Double"), _p(2, 600, -150, "Double"),
                         _p(3, 900, -150, "Seul")],
               [{"id": 9, "fromId": 1, "toId": 2}, {"id": 8, "fromId": 2, "toId": 3}])
        assert [i for i in _issues(editeur) if i[0] == "duplicate"] == \
            [("duplicate", 1), ("duplicate", 2)]

    def test_chevauchement_designe_la_forme_la_plus_a_droite(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 340, -140, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        assert [i for i in _issues(editeur) if i[0] == "overlap"] == [("overlap", 2)]

    def test_frolement_de_six_pixels_n_est_pas_un_chevauchement(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 414, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        assert not [i for i in _issues(editeur) if i[0] == "overlap"]

    def test_carto_saine_affiche_le_panneau_vert_sans_bouton_corriger(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        editeur.evaluate("() => runCartoCheck()")
        etat = editeur.evaluate("""() => {
          const p = document.getElementById('_carto-check-panel');
          return { ok: p.innerHTML.includes('editor.chk_ok'),
                   fix: !!p.querySelector('#_ccp-fix'),
                   arrange: !!p.querySelector('#_ccp-arrange') };
        }""")
        assert etat == {"ok": True, "fix": False, "arrange": True}

    def test_le_panneau_liste_une_ligne_par_erreur_et_se_ferme(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")])
        editeur.evaluate("() => runCartoCheck()")
        lignes = editeur.evaluate(
            "() => document.querySelectorAll('#_carto-check-panel ._ccp-goto').length")
        assert lignes == 2
        editeur.evaluate("() => document.getElementById('_ccp-close').click()")
        assert editeur.evaluate("() => !document.getElementById('_carto-check-panel')")

    def test_relancer_le_controle_ne_duplique_pas_le_panneau(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        editeur.evaluate("() => { runCartoCheck(); runCartoCheck(); }")
        assert editeur.evaluate(
            "() => document.querySelectorAll('#_carto-check-panel').length") == 1


# ══════════════════════════════════════════════════════════════════════════
# _computeFixes : les corrections proposées, sans rien appliquer
# ══════════════════════════════════════════════════════════════════════════

FIXES = """() => {
  const issues = []; const o = window._showCheckPanel;
  window._showCheckPanel = (i) => issues.push(...i);
  try { runCartoCheck(); } finally { window._showCheckPanel = o; }
  return _computeFixes(issues).map(f => ({ type: f.type, id: f.shape.id,
    after: f.after || null, newLabel: f.newLabel || null }));
}"""


class TestCorrectionsProposees:
    def test_hors_bande_est_recentre_dans_la_bande_la_plus_proche(self, editeur):
        _poser(editeur, [_p(1, 300, 400, "Perdue"), _p(2, 600, 50, "Dedans")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        fixes = editeur.evaluate(FIXES)
        # Bas = [0, 200[ ; forme de 60 → y = 0 + (200 - 60) / 2 = 70, x intact.
        assert fixes == [{"type": "outofband", "id": 1, "after": {"x": 300, "y": 70},
                          "newLabel": None}]

    def test_doublon_garde_la_premiere_occurrence_et_saute_les_noms_pris(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "Vendre"), _p(2, 600, -150, "Vendre"),
                         _p(3, 900, -150, "Vendre (2)")],
               [{"id": 9, "fromId": 1, "toId": 2}, {"id": 8, "fromId": 2, "toId": 3}])
        fixes = [f for f in editeur.evaluate(FIXES) if f["type"] == "duplicate"]
        assert fixes == [{"type": "duplicate", "id": 2, "after": None,
                          "newLabel": "Vendre (3)"}]

    def test_renvoi_orphelin_est_propose_a_la_suppression(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"),
                         _p(2, 100, -150, "Fantome", typ="start-end", w=90, h=90)],
               [{"id": 9, "fromId": 2, "toId": 1}])
        assert {"type": "renvoi", "id": 2, "after": None, "newLabel": None} \
            in editeur.evaluate(FIXES)

    def test_chevauchement_trouve_une_place_libre_dans_la_meme_bande(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 340, -140, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        fix = [f for f in editeur.evaluate(FIXES) if f["type"] == "overlap"][0]
        a = {"x": 300, "y": -150, "w": 120, "h": 60}
        b = dict(fix["after"], w=120, h=60)
        assert fix["id"] == 2
        assert b["x"] >= a["x"] + a["w"] + 10 or b["x"] + b["w"] <= a["x"] - 10 \
            or b["y"] >= a["y"] + a["h"] + 10 or b["y"] + b["h"] <= a["y"] - 10
        assert -200 <= b["y"] and b["y"] + b["h"] <= 0, "la forme a quitté sa bande"

    def test_place_libre_inutile_quand_rien_ne_touche(self, editeur):
        assert editeur.evaluate("""() => _findFreeSpot(
            { x: 0, y: 0, w: 50, h: 50 }, [{ x: 500, y: 0, w: 50, h: 50 }], 10, [])""") is None

    def test_place_libre_introuvable_rend_null(self, editeur):
        """Bande trop basse pour la forme : aucun candidat ne tient dedans."""
        assert editeur.evaluate("""() => _findFreeSpot(
            { x: 0, y: 0, w: 50, h: 50 }, [{ x: 0, y: 0, w: 50, h: 50 }], 10,
            [{ y: 0, yEnd: 40 }])""") is None

    def test_bande_la_plus_proche_par_dessus_et_par_dessous(self, editeur):
        r = editeur.evaluate("""() => {
          const rg = [{ y: -200, yEnd: 0 }, { y: 0, yEnd: 200 }];
          return [_nearestBand(-500, rg).y, _nearestBand(900, rg).y, _nearestBand(50, rg).y];
        }""")
        assert r == [-200, 0, 0]


# ══════════════════════════════════════════════════════════════════════════
# Aperçu puis application : le chemin du bouton « Corriger »
# ══════════════════════════════════════════════════════════════════════════

DECOR_TROIS_ERREURS = [
    _p(1, 300, 400, "Perdue"),                                   # hors bande
    _p(2, 600, -150, "Vendre"), _p(3, 900, -150, "Vendre"),      # doublon
    _p(4, 100, 50, "Fantome", typ="start-end", w=90, h=90),      # renvoi orphelin
]
FLECHES_TROIS_ERREURS = [
    {"id": 90, "fromId": 1, "toId": 2, "userPts": [{"x": 500, "y": 300}]},
    {"id": 91, "fromId": 2, "toId": 3, "userPts": [{"x": 750, "y": -120}]},
    {"id": 92, "fromId": 4, "toId": 3},
]


def _ouvrir_apercu(page):
    _poser(page, DECOR_TROIS_ERREURS, FLECHES_TROIS_ERREURS)
    page.evaluate("() => runCartoCheck()")
    page.evaluate("() => document.getElementById('_ccp-fix').click()")


class TestAppliquerLesCorrections:
    def test_le_bouton_annonce_le_nombre_de_corrections(self, editeur):
        _poser(editeur, DECOR_TROIS_ERREURS, FLECHES_TROIS_ERREURS)
        editeur.evaluate("() => runCartoCheck()")
        assert editeur.evaluate(
            "() => document.getElementById('_ccp-fix').textContent.trim()") == "editor.fix_btn"
        assert editeur.evaluate("() => _computeFixes([]).length") == 0

    def test_l_apercu_montre_une_carte_cochee_par_correction(self, editeur):
        _ouvrir_apercu(editeur)
        etat = editeur.evaluate("""() => {
          const ov = document.getElementById('_carto-fix-overlay');
          return { cases: [...ov.querySelectorAll('._cfx')].map(c => c.checked),
                   vignettes: ov.querySelectorAll('svg').length,
                   n: ov.querySelector('#_cfx-n').textContent };
        }""")
        assert etat == {"cases": [True, True, True], "vignettes": 3, "n": "(3)"}

    def test_l_apercu_ne_modifie_rien_avant_validation(self, editeur):
        _ouvrir_apercu(editeur)
        etat = editeur.evaluate(
            "() => state.shapes.map(s => [s.id, s.y, s.label])")
        assert etat == [[1, 400, "Perdue"], [2, -150, "Vendre"], [3, -150, "Vendre"],
                        [4, 50, "Fantome"]]

    def test_annuler_ferme_l_apercu_sans_rien_toucher(self, editeur):
        _ouvrir_apercu(editeur)
        editeur.evaluate("() => document.getElementById('_cfx-cancel').click()")
        assert editeur.evaluate("() => !document.getElementById('_carto-fix-overlay')")
        assert editeur.evaluate("() => state.shapes.length") == 4

    def test_decocher_met_a_jour_le_compteur(self, editeur):
        _ouvrir_apercu(editeur)
        n = editeur.evaluate("""() => {
          const cb = document.querySelector('#_carto-fix-overlay ._cfx');
          cb.checked = false; cb.dispatchEvent(new Event('change'));
          return document.getElementById('_cfx-n').textContent;
        }""")
        assert n == "(2)"

    def test_valider_applique_les_trois_corrections(self, editeur):
        _ouvrir_apercu(editeur)
        editeur.evaluate("() => document.getElementById('_cfx-apply').click()")
        etat = editeur.evaluate("""() => ({
          formes: state.shapes.map(s => [s.id, s.y, s.label]),
          fleches: state.connections.map(c => c.id) })""")
        assert etat["formes"] == [[1, 70, "Perdue"], [2, -150, "Vendre"],
                                  [3, -150, "Vendre (2)"]]
        assert etat["fleches"] == [90, 91], "la flèche du renvoi supprimé doit partir"

    def test_seules_les_fleches_d_une_forme_deplacee_sont_rerouteees(self, editeur):
        """Un renommage ne déplace rien : les coudes Visio de 91 restent."""
        _ouvrir_apercu(editeur)
        editeur.evaluate("() => document.getElementById('_cfx-apply').click()")
        pts = editeur.evaluate(
            "() => state.connections.map(c => [c.id, c.userPts])")
        assert pts == [[90, None], [91, [{"x": 750, "y": -120}]]]

    def test_appliquer_relance_le_controle_et_le_rend_propre(self, editeur):
        _ouvrir_apercu(editeur)
        editeur.evaluate("() => document.getElementById('_cfx-apply').click()")
        assert editeur.evaluate(
            "() => document.getElementById('_carto-check-panel').innerHTML"
            ".includes('editor.chk_ok')")

    def test_appliquer_ouvre_un_point_d_annulation(self, editeur):
        _ouvrir_apercu(editeur)
        editeur.evaluate("() => document.getElementById('_cfx-apply').click()")
        editeur.evaluate("() => undo()")
        assert editeur.evaluate("() => state.shapes.map(s => s.label)") == \
            ["Perdue", "Vendre", "Vendre", "Fantome"]

    def test_valider_sans_aucune_case_ne_touche_rien(self, editeur):
        _ouvrir_apercu(editeur)
        editeur.evaluate("""() => document.querySelectorAll('#_carto-fix-overlay ._cfx')
                                   .forEach(c => { c.checked = false; })""")
        editeur.evaluate("() => document.getElementById('_cfx-apply').click()")
        assert editeur.evaluate("() => document.getElementById('toast').textContent") \
            == "editor.fix_none_selected"
        assert editeur.evaluate("() => state.shapes.length") == 4

    def test_apercu_sans_correction_affiche_un_toast(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        editeur.evaluate("() => _showFixPreview([])")
        assert editeur.evaluate("() => document.getElementById('toast').textContent") \
            == "editor.fix_none"
        assert editeur.evaluate("() => !document.getElementById('_carto-fix-overlay')")

    def test_appliquer_une_liste_vide_ne_pose_pas_de_snapshot(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        avant = editeur.evaluate("() => history.length")
        editeur.evaluate("() => _applyFixes([])")
        assert editeur.evaluate("() => history.length") == avant

    def test_vignette_de_chevauchement_trace_la_fleche_de_deplacement(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 340, -140, "Bxxxxxxxxxxxxxxxxxxx",
                                                   typ="decision")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        svg = editeur.evaluate("""() => _fixThumb({ type: 'overlap',
            shape: state.shapes[1], after: { x: 600, y: -140 } })""")
        assert 'marker-end="url(#_cfx-arw)"' in svg
        assert 'stroke-dasharray="5,4"' in svg, "l'ancienne position en pointillés rouges"
        assert "<path" in svg, "un losange se dessine en chemin, pas en rectangle"

    def test_vignette_tronque_et_echappe_le_libelle(self, editeur):
        svg = editeur.evaluate("""() => _thumbShape({ x: 0, y: 0, w: 10, h: 10,
            type: 'process', label: '<b>&un tres long nom</b>' }, {})""")
        assert "&lt;b&gt;&amp;un tres lon…" in svg
        assert "<b>" not in svg


# ══════════════════════════════════════════════════════════════════════════
# Aligner et répartir une sélection
# ══════════════════════════════════════════════════════════════════════════

ALIGNER = """(mode) => {
  state.bands = [{ id: 'b', label: 'U', color: '#fff', height: 2000 }];
  state.shapes = [
    { id: 1, type: 'process', label: 'A', x: 100, y: 100, w: 100, h: 50 },
    { id: 2, type: 'process', label: 'B', x: 400, y: 300, w: 200, h: 80 },
    { id: 3, type: 'process', label: 'C', x: 250, y: 160, w: 60,  h: 40 },
  ];
  state.shapes.forEach(s => { s.color = '#22c55e'; });
  state.connections = []; state.groups = [];
  clearSelection(); [1, 2, 3].forEach(i => selectedShapes.add(i));
  alignSelectedShapes(mode);
  return state.shapes.map(s => [s.x, s.y]);
}"""


class TestAlignerLaSelection:
    @pytest.fixture(autouse=True)
    def _panneaux(self, editeur):
        editeur.evaluate(PANNEAUX, IDS_PANNEAU)

    @pytest.mark.parametrize("mode,attendu", [
        ("left",   [[100, 100], [100, 300], [100, 160]]),
        ("right",  [[500, 100], [400, 300], [540, 160]]),
        ("top",    [[100, 100], [400, 100], [250, 100]]),
        ("bottom", [[100, 330], [400, 300], [250, 340]]),
    ])
    def test_aligner_sur_un_bord(self, editeur, mode, attendu):
        assert editeur.evaluate(ALIGNER, mode) == attendu

    def test_centrer_horizontalement(self, editeur):
        # centres 150, 500, 280 → moyenne 310
        assert [p[0] for p in editeur.evaluate(ALIGNER, "cx")] == [260, 210, 280]

    def test_centrer_verticalement(self, editeur):
        # centres 125, 340, 180 → moyenne 215
        assert [p[1] for p in editeur.evaluate(ALIGNER, "cy")] == [190, 175, 195]

    def test_repartir_horizontalement_egalise_les_ecarts(self, editeur):
        xs = [p[0] for p in editeur.evaluate(ALIGNER, "distH")]
        # étendue 100→600 = 500, largeurs 360 → écart 70
        assert xs == [100, 400, 270]

    def test_repartir_verticalement_egalise_les_ecarts(self, editeur):
        ys = [p[1] for p in editeur.evaluate(ALIGNER, "distV")]
        # étendue 100→380 = 280, hauteurs 170 → écart 55
        assert ys == [100, 300, 205]

    def test_une_seule_forme_ne_bouge_pas(self, editeur):
        r = editeur.evaluate("""() => {
          state.shapes = [{ id: 1, type: 'process', x: 10, y: 10, w: 10, h: 10, color: '#22c55e' }];
          clearSelection(); selectedShapes.add(1);
          const h = history.length; alignSelectedShapes('left');
          return [state.shapes[0].x, history.length === h];
        }""")
        assert r == [10, True]

    def test_ids_selectionnes_disparus_ne_comptent_pas(self, editeur):
        r = editeur.evaluate("""() => {
          state.shapes = [{ id: 1, type: 'process', x: 10, y: 10, w: 10, h: 10, color: '#22c55e' }];
          clearSelection(); selectedShapes.add(1); selectedShapes.add(77);
          const h = history.length; alignSelectedShapes('right');
          return history.length === h;
        }""")
        assert r is True


# ══════════════════════════════════════════════════════════════════════════
# Supprimer la sélection
# ══════════════════════════════════════════════════════════════════════════

class TestSupprimerLaSelection:
    def _decor(self, page):
        _poser(page, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B"), _p(3, 900, -150, "C")],
               [{"id": 10, "fromId": 1, "toId": 2}, {"id": 11, "fromId": 2, "toId": 3}],
               [{"id": 50, "shapeIds": [1, 2]}, {"id": 51, "shapeIds": [2]}])

    def test_supprimer_une_forme_emporte_ses_fleches(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { selectedShapes.add(2); deleteSelected();
          return [state.shapes.map(s => s.id), state.connections.map(c => c.id)]; }""")
        assert r == [[1, 3], []]

    def test_un_groupe_vide_disparait_un_groupe_entame_reste(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { selectedShapes.add(2); deleteSelected();
          return state.groups.map(g => [g.id, g.shapeIds]); }""")
        assert r == [[50, [1]]]

    def test_supprimer_vide_la_selection_et_ferme_le_panneau(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { selectedShapes.add(1); deleteSelected();
          return [selectedShapes.size, document.getElementById('canvas-wrap')
                  .classList.contains('props-collapsed')]; }""")
        assert r == [0, True]

    def test_supprimer_une_fleche_seule(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { selectedConn = 10; deleteSelected();
          return [state.shapes.length, state.connections.map(c => c.id), selectedConn]; }""")
        assert r == [3, [11], None]

    def test_en_lecture_seule_rien_ne_part(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { window.OPTIQCARTO_READONLY = true;
          try { selectedShapes.add(1); deleteSelected(); }
          finally { window.OPTIQCARTO_READONLY = false; }
          return state.shapes.length; }""")
        assert r == 3

    def test_supprimer_puis_defaire_rend_la_forme(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { snapshot(); selectedShapes.add(3); deleteSelected();
          undo(); const apres_undo = state.shapes.map(s => s.id);
          redo(); return [apres_undo, state.shapes.map(s => s.id)]; }""")
        assert r == [[1, 2, 3], [1, 2]]

    def test_defaire_au_debut_de_l_historique_ne_fait_rien(self, editeur):
        r = editeur.evaluate("""() => { history = [JSON.stringify(state)]; histIndex = 0;
          const avant = JSON.stringify(state); undo(); redo();
          return JSON.stringify(state) === avant; }""")
        assert r is True

    def test_defaire_est_bloque_en_lecture_seule(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { snapshot(); state.shapes.pop(); snapshot();
          window.OPTIQCARTO_READONLY = true;
          try { undo(); } finally { window.OPTIQCARTO_READONLY = false; }
          return state.shapes.length; }""")
        assert r == 2


# ══════════════════════════════════════════════════════════════════════════
# Renvois : couleur et lien automatique
# ══════════════════════════════════════════════════════════════════════════

class TestRenvois:
    def _decor(self, page):
        _poser(page, [
            {**_p(1, 600, -150, "Vendre"), "color": "#ff0000"},
            {**_p(2, 300, 50, "Acheter"), "color": "#00ff00"},
            _p(3, 700, 50, "vendre", typ="start-end", w=90, h=90),
        ], [{"id": 20, "fromId": 2, "toId": 3, "label": "commande", "style": "dashed"}])

    def test_renvoi_prend_la_couleur_de_son_activite(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { const s = state.shapes[2]; _updateRenvoiColor(s);
          return [s.color, s.textColor]; }""")
        assert r == ["#ff0000", "#ffffff"]

    def test_renvoi_sans_correspondance_redevient_blanc(self, editeur):
        r = editeur.evaluate("""() => {
          const a = { id: 1, type: 'start-end', label: 'Inconnu', color: '#123456' };
          const b = { id: 2, type: 'start-end', label: '  ', color: '#123456' };
          state.shapes = [a, b]; _updateRenvoiColor(a); _updateRenvoiColor(b);
          return [a.color, a.textColor, b.color]; }""")
        assert r == ["#ffffff", "#000000", "#ffffff"]

    def test_fleche_vers_un_renvoi_cree_le_renvoi_miroir_pres_de_l_activite(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => { _checkRenvoiAutoLink(2, 3);
          const r2 = state.shapes[3];
          const m = state.connections[1];
          return { n: state.shapes.length, label: r2.label, color: r2.color,
                   type: r2.type, aGauche: r2.x + r2.w < 600,
                   centreY: r2.y + r2.h / 2,
                   miroir: [m.fromId === r2.id, m.toId, m.label, m.style, m.mirrorConnId],
                   origine: state.connections[0].mirrorConnId === m.id }; }""")
        assert r == {"n": 4, "label": "Acheter", "color": "#00ff00", "type": "start-end",
                     "aGauche": True, "centreY": -120,
                     "miroir": [True, 1, "commande", "dashed", 20], "origine": True}

    def test_le_lien_automatique_est_idempotent(self, editeur):
        self._decor(editeur)
        n = editeur.evaluate("""() => { _checkRenvoiAutoLink(2, 3); _checkRenvoiAutoLink(2, 3);
          return [state.shapes.length, state.connections.length]; }""")
        assert n == [4, 2]

    @pytest.mark.parametrize("de,vers", [(3, 2), (2, 1), (2, 99)])
    def test_hors_activite_vers_renvoi_rien_n_est_cree(self, editeur, de, vers):
        self._decor(editeur)
        assert editeur.evaluate(
            "([d, v]) => { _checkRenvoiAutoLink(d, v); return state.shapes.length; }",
            [de, vers]) == 3

    def test_renvoi_sans_nom_ou_sans_homonyme_ne_cree_rien(self, editeur):
        self._decor(editeur)
        r = editeur.evaluate("""() => {
          state.shapes[2].label = ''; _checkRenvoiAutoLink(2, 3); const a = state.shapes.length;
          state.shapes[2].label = 'Personne'; _checkRenvoiAutoLink(2, 3);
          return [a, state.shapes.length]; }""")
        assert r == [3, 3]


# ══════════════════════════════════════════════════════════════════════════
# Une forme qui déborde de sa bande l'agrandit
# ══════════════════════════════════════════════════════════════════════════

class TestFormeQuiDeborde:
    def test_la_bande_grandit_et_le_dessous_descend(self, editeur):
        _poser(editeur, [_p(1, 300, -80, "Haute", h=120), _p(2, 300, 50, "Dessous")],
               [{"id": 9, "fromId": 1, "toId": 2, "userPts": [{"x": 400, "y": 100},
                                                               {"x": 400, "y": -50}]}])
        r = editeur.evaluate("""() => { _fitShapeIntoBand(state.shapes[0]);
          return [state.bands[0].height, state.shapes[1].y,
                  state.connections[0].userPts.map(p => p.y)]; }""")
        # bas de forme 40, bas de bande 0 → delta = 40 + 10
        assert r == [250, 100, [150, -50]]

    def test_forme_contenue_ne_change_rien(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 300, 50, "B")])
        r = editeur.evaluate("""() => { _fitShapeIntoBand(state.shapes[0]);
          return [state.bands[0].height, state.shapes[1].y]; }""")
        assert r == [200, 50]

    def test_forme_hors_de_toute_bande_est_ignoree(self, editeur):
        _poser(editeur, [_p(1, 300, 900, "Loin")])
        r = editeur.evaluate("""() => { _fitShapeIntoBand(state.shapes[0]);
          return state.bands.map(b => b.height); }""")
        assert r == [200, 200]


# ══════════════════════════════════════════════════════════════════════════
# Calques : part des éléments modifiés
# ══════════════════════════════════════════════════════════════════════════

class TestEcartDeCalque:
    def test_deux_etats_vides_ne_different_pas(self, editeur):
        assert editeur.evaluate("() => _calcDiffPercent({}, {})") == 0

    def test_identiques(self, editeur):
        assert editeur.evaluate("""() => { const s = { shapes: [{ id: 1, x: 0 }],
            connections: [{ id: 2 }], groups: [{ id: 3 }], bands: [{ id: 4 }] };
            return _calcDiffPercent(s, JSON.parse(JSON.stringify(s))); }""") == 0

    def test_un_modifie_et_un_ajoute_font_deux_sur_quatre(self, editeur):
        r = editeur.evaluate("""() => _calcDiffPercent(
          { shapes: [{ id: 1, x: 0 }, { id: 2, x: 0 }, { id: 3, x: 0 }] },
          { shapes: [{ id: 1, x: 0 }, { id: 2, x: 5 }, { id: 3, x: 0 }, { id: 4 }] })""")
        assert r == 0.5

    def test_une_bande_masquee_compte_comme_retiree(self, editeur):
        r = editeur.evaluate("""() => _calcDiffPercent(
          { bands: [{ id: 1 }, { id: 2 }] },
          { bands: [{ id: 1 }, { id: 2, deleted: true }] })""")
        assert r == 0.5


# ══════════════════════════════════════════════════════════════════════════
# Groupes et piles
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ Une pile n'est pas un simple groupe : elle n'a de sens que si TOUTES ses
# activités alimentent la MÊME cible avec le MÊME libellé de flèche. Chaque
# refus a son message ; aucun n'était exécuté.

TOAST = "() => document.getElementById('toast').textContent"


class TestGroupesEtPiles:
    def _decor(self, page, fleches):
        _poser(page, [_p(1, 300, -150, "A"), _p(2, 300, 50, "B"), _p(3, 700, -50, "Cible"),
                      _p(4, 700, 100, "Autre")], fleches)

    def _choisir(self, page, ids):
        page.evaluate("(ids) => { clearSelection(); ids.forEach(i => selectedShapes.add(i)); }",
                      ids)

    def test_grouper_deux_formes_cree_le_groupe_et_le_selectionne(self, editeur):
        self._decor(editeur, [])
        self._choisir(editeur, [1, 2])
        r = editeur.evaluate("""() => { createGroup();
          const g = state.groups[0];
          return [state.groups.length, g.shapeIds, g.isPile || false, selectedGroup === g.id,
                  selectedShapes.size, document.getElementById('toast').textContent]; }""")
        assert r == [1, [1, 2], False, True, 0, "editor.toast.group_created"]

    def test_grouper_une_seule_forme_est_refuse(self, editeur):
        self._decor(editeur, [])
        self._choisir(editeur, [1])
        editeur.evaluate("() => createGroup()")
        assert editeur.evaluate("() => state.groups.length") == 0
        assert editeur.evaluate(TOAST) == "editor.toast.group_min"

    def test_grouper_en_lecture_seule_ne_fait_rien(self, editeur):
        self._decor(editeur, [])
        self._choisir(editeur, [1, 2])
        r = editeur.evaluate("""() => { window.OPTIQCARTO_READONLY = true;
          try { createGroup(); createPile(); } finally { window.OPTIQCARTO_READONLY = false; }
          return state.groups.length; }""")
        assert r == 0

    def test_pile_valide_vise_la_cible_commune_et_reste_fermee(self, editeur):
        self._decor(editeur, [{"id": 10, "fromId": 1, "toId": 3, "label": "dossier"},
                              {"id": 11, "fromId": 2, "toId": 3, "label": "dossier"}])
        self._choisir(editeur, [1, 2])
        r = editeur.evaluate("""() => { createPile(); const g = state.groups[0];
          return [g.isPile, g.pileTargetId, g.label, g.shapeIds,
                  collapsedPiles.has(g.id)]; }""")
        assert r == [True, 3, "dossier", [1, 2], True]
        assert editeur.evaluate(TOAST) == "editor.pile_created"

    def test_pile_sans_libelle_s_appelle_pile(self, editeur):
        self._decor(editeur, [{"id": 10, "fromId": 1, "toId": 3},
                              {"id": 11, "fromId": 2, "toId": 3}])
        self._choisir(editeur, [1, 2])
        assert editeur.evaluate("() => { createPile(); return state.groups[0].label; }") == "Pile"

    @pytest.mark.parametrize("fleches,selection,message", [
        ([], [1], "editor.pile_min2"),
        ([{"id": 10, "fromId": 1, "toId": 2}], [1, 2], "editor.pile_no_target"),
        ([{"id": 10, "fromId": 1, "toId": 3}, {"id": 11, "fromId": 2, "toId": 4}],
         [1, 2], "editor.pile_many_targets"),
        ([{"id": 10, "fromId": 1, "toId": 3}], [1, 2], "editor.pile_not_all"),
        ([{"id": 10, "fromId": 1, "toId": 3, "label": "x"},
          {"id": 11, "fromId": 2, "toId": 3, "label": "y"}], [1, 2], "editor.pile_labels"),
    ], ids=["une_forme", "aucune_cible_externe", "deux_cibles", "une_forme_non_reliee",
            "libelles_differents"])
    def test_pile_refusee(self, editeur, fleches, selection, message):
        self._decor(editeur, fleches)
        self._choisir(editeur, selection)
        editeur.evaluate("() => createPile()")
        assert editeur.evaluate("() => state.groups.length") == 0
        assert editeur.evaluate(TOAST) == message

    def test_cadre_du_groupe_entoure_ses_membres_avec_marge_et_titre(self, editeur):
        self._decor(editeur, [])
        r = editeur.evaluate("() => getGroupBounds({ shapeIds: [1, 2] })")
        # x 300..420, y -150..110 ; marge 22, bandeau de titre 24
        assert r == {"x": 278, "y": -196, "w": 164, "h": 328}

    def test_groupe_vide_n_a_ni_cadre_ni_ports(self, editeur):
        self._decor(editeur, [])
        assert editeur.evaluate("() => [getGroupBounds({ shapeIds: [99] }),"
                                " getGroupPorts({ shapeIds: [99] })]") == [None, None]

    def test_ports_du_groupe_au_milieu_de_chaque_cote(self, editeur):
        self._decor(editeur, [])
        r = editeur.evaluate("() => getGroupPorts({ shapeIds: [1, 2] })")
        assert r["top"] == {"x": 360, "y": -196, "dir": "top"}
        assert r["bottom"] == {"x": 360, "y": 132, "dir": "bottom"}
        assert r["left"] == {"x": 278, "y": -32, "dir": "left"}
        assert r["right"] == {"x": 442, "y": -32, "dir": "right"}


# ══════════════════════════════════════════════════════════════════════════
# Sens d'une flèche et géométrie des coudes
# ══════════════════════════════════════════════════════════════════════════

class TestGeometrieDesFleches:
    def test_fleche_vers_la_gauche_est_a_rebours(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 700, -150, "B")],
               groups=[{"id": 50, "shapeIds": [1]}])
        r = editeur.evaluate("() => [wouldBeBackwards(1, 2), wouldBeBackwards(2, 1),"
                             " wouldBeBackwards(2, 50), wouldBeBackwards(1, 404)]")
        assert r == [False, True, True, False]

    def test_angle_d_un_coude(self, editeur):
        r = editeur.evaluate("""() => [
          cornerAngleDeg({x:0,y:0}, {x:10,y:0}, {x:10,y:10}),
          cornerAngleDeg({x:0,y:0}, {x:10,y:0}, {x:20,y:0}),
          cornerAngleDeg({x:10,y:0}, {x:10,y:0}, {x:20,y:0})].map(Math.round)""")
        assert r == [90, 180, 0]

    def test_point_le_plus_proche_sur_un_segment(self, editeur):
        r = editeur.evaluate("""() => [
          closestPointOnSegment({x:0,y:0}, {x:100,y:0}, {x:40,y:30}),
          closestPointOnSegment({x:0,y:0}, {x:100,y:0}, {x:-50,y:5}),
          closestPointOnSegment({x:5,y:5}, {x:5,y:5}, {x:90,y:90})]""")
        assert r == [{"x": 40, "y": 0}, {"x": 0, "y": 0}, {"x": 5, "y": 5}]

    def test_inserer_un_coude_sur_le_segment_le_plus_proche(self, editeur):
        r = editeur.evaluate("""() => {
          const c = { _computedOrthopts: [{x:0,y:0}, {x:100,y:0}, {x:100,y:100}] };
          insertCornerOnConn(c, 104, 60);
          return c.userPts; }""")
        # Segment 2 (vertical) le plus proche : le coude (100, 60) s'insère APRÈS
        # le coude existant (100, 0), recopié du tracé calculé.
        assert r == [{"x": 100, "y": 0}, {"x": 100, "y": 60}]

    def test_inserer_un_coude_conserve_les_coudes_existants(self, editeur):
        r = editeur.evaluate("""() => {
          const c = { _computedOrthopts: [{x:0,y:0}, {x:100,y:0}, {x:100,y:100}] };
          insertCornerOnConn(c, 50, 3);
          return c.userPts; }""")
        assert r == [{"x": 50, "y": 0}, {"x": 100, "y": 0}]

    def test_inserer_sans_trace_calcule_ne_fait_rien(self, editeur):
        assert editeur.evaluate("""() => { const c = { _computedOrthopts: [{x:0,y:0}] };
          insertCornerOnConn(c, 5, 5); return c.userPts === undefined; }""") is True

    def test_coudes_trop_proches_fusionnent_en_leur_milieu(self, editeur):
        r = editeur.evaluate("""() => {
          const c = { userPts: [{x:0,y:0}, {x:10,y:0}, {x:200,y:0}] };
          mergeOverlappingCorners(c); return c.userPts; }""")
        assert r == [{"x": 5, "y": 0}, {"x": 200, "y": 0}]

    def test_deux_coudes_confondus_n_en_font_plus_qu_un(self, editeur):
        r = editeur.evaluate("""() => {
          const c = { userPts: [{x:0,y:0}, {x:2,y:2}] };
          mergeOverlappingCorners(c); return c.userPts; }""")
        assert r == [{"x": 1, "y": 1}]

    def test_aimanter_sur_un_trace_borne_l_ecart_perpendiculaire(self, editeur):
        r = editeur.evaluate("""() => {
          const pts = [{x:0,y:0}, {x:100,y:0}];
          return [snapToPolyline(pts, 50, 10), snapToPolyline(pts, 50, 200),
                  snapToPolyline(pts, -40, 0), snapToPolyline([{x:3,y:3}], 7, 8)]; }""")
        assert r[0] == {"x": 50, "y": 10}
        assert r[1] == {"x": 50, "y": 45}, "écart borné à maxPerp"
        assert r[2] == {"x": 5, "y": 0}, "jamais au tout début du segment (t ≥ 0,05)"
        assert r[3] == {"x": 7, "y": 8}, "pas de segment : point inchangé"
