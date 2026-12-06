# tests/test_193_editeur_agencement_calques_export.py
"""
L'éditeur carto, EXÉCUTÉ (suite de test_173/189) : l'agencement automatique,
la création en masse, l'export SVG, les calques et la mini-carte.

Ce sont les cinq blocs annoncés au carnet du 04/12 comme jamais exécutés :
- « Agencement auto » DÉPLACE toutes les formes et JETTE les tracés Visio ;
- la création en masse pose N formes d'un coup dans des bandes ;
- l'export SVG est le document que l'utilisateur emporte ;
- les calques écrivent sur le serveur (fetch simulé ici, rien ne part) ;
- la mini-carte déplace le regard.

Même harnais que test_173. Chaque cas repose son propre décor.
"""
import pytest

from test_173_editeur_carto_execute import ORIGINE, editeur  # noqa: F401
from test_189_editeur_controle_et_gestes import IDS_PANNEAU, PANNEAUX, _p, _poser


def _toast(page):
    return page.evaluate("() => document.getElementById('toast').textContent")


@pytest.fixture
def arrange(editeur):
    """Charge `optiqarrange.js` (absent du scaffold de test_173) une seule fois."""
    if not editeur.evaluate("() => typeof OptiqArrange !== 'undefined'"):
        editeur.add_script_tag(url=ORIGINE + "/optiqarrange.js")
    assert editeur.evaluate("() => typeof OptiqArrange.arrange") == "function"
    return editeur


# ══════════════════════════════════════════════════════════════════════════
# OptiqArrange.arrange : l'algorithme seul
# ══════════════════════════════════════════════════════════════════════════

ARRANGER = """(spec) => {
  const R = OptiqArrange.arrange(spec.shapes, spec.connections, spec.bands, spec.opt);
  return {
    pos: Object.fromEntries([...R.pos].map(([k, v]) => [k, v])),
    back: [...R.backEdges].sort(),
    ranks: Object.fromEntries([...R.ranks]),
  };
}"""

BANDES = [{"id": "b1", "height": 200}, {"id": "b2", "height": 200}]


def _forme(i, x, y, w=120, h=60):
    return {"id": i, "x": x, "y": y, "w": w, "h": h}


class TestAlgorithmeAgencement:
    def test_carto_vide_rend_des_tables_vides(self, arrange):
        r = arrange.evaluate(ARRANGER, {"shapes": [], "connections": [], "bands": BANDES})
        assert r == {"pos": {}, "back": [], "ranks": {}}

    def test_chaine_rangee_de_gauche_a_droite(self, arrange):
        # Donnée à l'envers : C à gauche, A à droite.
        shapes = [_forme("A", 900, -150), _forme("B", 500, -150), _forme("C", 100, -150)]
        conns = [{"fromId": "A", "toId": "B"}, {"fromId": "B", "toId": "C"}]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": conns, "bands": BANDES})
        assert r["ranks"] == {"A": 0, "B": 1, "C": 2}
        assert r["pos"]["A"]["x"] < r["pos"]["B"]["x"] < r["pos"]["C"]["x"]

    def test_colonnes_espacees_de_la_largeur_plus_l_ecart(self, arrange):
        shapes = [_forme("A", 0, -150), _forme("B", 0, -150)]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "bands": BANDES,
                                        "connections": [{"fromId": "A", "toId": "B"}]})
        # colGap = 90 par défaut, formes de 120 → pas de 210.
        assert r["pos"]["B"]["x"] - r["pos"]["A"]["x"] == 210

    def test_ecart_de_colonnes_parametrable(self, arrange):
        shapes = [_forme("A", 0, -150), _forme("B", 0, -150)]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "bands": BANDES,
                                        "connections": [{"fromId": "A", "toId": "B"}],
                                        "opt": {"colGap": 10}})
        assert r["pos"]["B"]["x"] - r["pos"]["A"]["x"] == 130

    def test_chaque_forme_reste_dans_sa_bande(self, arrange):
        # A dans Haut [-200, 0[, B dans Bas [0, 200[ : centrées verticalement.
        shapes = [_forme("A", 0, -150), _forme("B", 0, 120)]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "bands": BANDES,
                                        "connections": [{"fromId": "A", "toId": "B"}]})
        assert r["pos"]["A"]["y"] == -100 - 30
        assert r["pos"]["B"]["y"] == 100 - 30

    def test_cycle_designe_une_fleche_retour(self, arrange):
        shapes = [_forme("A", 0, -150), _forme("B", 200, -150)]
        conns = [{"fromId": "A", "toId": "B"}, {"fromId": "B", "toId": "A"}]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": conns, "bands": BANDES})
        assert r["back"] == ["B|A"]
        assert r["ranks"] == {"A": 0, "B": 1}

    def test_boucle_sur_soi_et_bout_inconnu_sont_ignores(self, arrange):
        shapes = [_forme("A", 0, -150)]
        conns = [{"fromId": "A", "toId": "A"}, {"fromId": "A", "toId": "Z"}]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": conns, "bands": BANDES})
        assert r["back"] == [] and r["ranks"] == {"A": 0}

    def test_formes_isolees_gardent_leur_ordre_horizontal(self, arrange):
        """Sans flèche, une forme n'est pas entassée en colonne 0 : son rang suit
        son X d'origine, à l'échelle des rangs des formes reliées."""
        shapes = [_forme("A", 0, -150), _forme("B", 300, -150), _forme("C", 600, -150),
                  _forme("I", 600, 120)]
        conns = [{"fromId": "A", "toId": "B"}, {"fromId": "B", "toId": "C"}]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": conns, "bands": BANDES})
        assert r["ranks"]["I"] == 2

    def test_deux_formes_au_meme_rang_s_empilent_sans_chevauchement(self, arrange):
        shapes = [_forme("A", 0, -150), _forme("B", 300, -190), _forme("C", 300, -60)]
        conns = [{"fromId": "A", "toId": "B"}, {"fromId": "A", "toId": "C"}]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": conns, "bands": BANDES})
        b, c = r["pos"]["B"], r["pos"]["C"]
        assert b["x"] == c["x"]
        assert b["y"] + 60 <= c["y"], (b, c)       # B (plus haut à l'origine) reste dessus
        assert -200 <= b["y"] and c["y"] + 60 <= 0  # tous deux dans la bande Haut

    def test_bande_supprimee_n_occupe_plus_de_place(self, arrange):
        r = arrange.evaluate("""() => OptiqArrange.bandRanges(
            [{id: 'a', height: 100}, {id: 'x', height: 50, deleted: true}, {id: 'b'}])""")
        assert r == [{"id": "a", "y0": -200, "y1": -100, "h": 100},
                     {"id": "b", "y0": -100, "y1": 100, "h": 200}]

    def test_forme_au_dessus_des_bandes_rejoint_la_premiere(self, arrange):
        shapes = [_forme("A", 0, -900)]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": [], "bands": BANDES})
        assert r["pos"]["A"]["y"] == -130

    def test_sans_bande_le_y_d_origine_est_garde(self, arrange):
        shapes = [_forme("A", 0, 777)]
        r = arrange.evaluate(ARRANGER, {"shapes": shapes, "connections": [], "bands": []})
        assert r["pos"]["A"]["y"] == 777


# ══════════════════════════════════════════════════════════════════════════
# _computeAutoArrange : le bouton, sur la vraie carto
# ══════════════════════════════════════════════════════════════════════════

class TestBoutonAgencementAuto:
    def test_carto_vide_annonce_un_toast_sans_snapshot(self, arrange):
        _poser(arrange, [])
        avant = arrange.evaluate("() => history.length")
        arrange.evaluate("() => _computeAutoArrange()")
        assert _toast(arrange) == "editor.toast.no_shapes_check"
        assert arrange.evaluate("() => history.length") == avant

    def test_sans_module_d_agencement_le_bouton_previent(self, arrange):
        _poser(arrange, [_p(1, 300, -150, "A")])
        arrange.evaluate("""() => { const o = window.OptiqArrange; window.OptiqArrange = {};
          try { _computeAutoArrange(); } finally { window.OptiqArrange = o; } }""")
        assert _toast(arrange) == "editor.arrange_unavailable"

    def test_agencement_reordonne_et_jette_les_traces_visio(self, arrange):
        _poser(arrange, [_p(1, 900, -150, "A"), _p(2, 300, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2,
                 "userPts": [{"x": 5, "y": 5}], "customPath": "M0 0",
                 "labelOffset": {"x": 1, "y": 1}}])
        arrange.erreurs.clear()
        r = arrange.evaluate("""() => { _computeAutoArrange();
          const c = state.connections[0];
          const by = Object.fromEntries(state.shapes.map(s => [s.id, s.x]));
          return { ax: by[1], bx: by[2], userPts: c.userPts, customPath: c.customPath,
                   from: c.fromPortDir, to: c.toPortDir, back: '_back' in c,
                   dirty: isDirty }; }""")
        assert not arrange.erreurs, arrange.erreurs[:2]
        assert r["ax"] < r["bx"]
        assert r["userPts"] is None and r["customPath"] is None
        assert (r["from"], r["to"]) == ("right", "left")
        assert r["back"] is False          # marqueur de travail nettoyé
        assert r["dirty"] is True
        assert _toast(arrange) == "editor.arrange_done"

    def test_fleche_retour_passe_par_le_canal_au_dessus_de_la_carto(self, arrange):
        _poser(arrange, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}, {"id": 8, "fromId": 2, "toId": 1}])
        r = arrange.evaluate("""() => { _computeAutoArrange();
          const c = state.connections.find(c => c.id === 8);
          return { from: c.fromPortDir, to: c.toPortDir, pts: c.userPts,
                   t: [c.fromPortT, c.toPortT] }; }""")
        assert (r["from"], r["to"]) == ("top", "top")
        assert r["t"] == [0.5, 0.5]
        assert len(r["pts"]) == 2 and {p["y"] for p in r["pts"]} == {-230}

    def test_deux_retours_qui_se_croisent_prennent_deux_voies(self, arrange):
        _poser(arrange, [_p(1, 100, -150, "A"), _p(2, 300, -150, "B"),
                         _p(3, 500, -150, "C"), _p(4, 700, -150, "D")],
               [{"id": 1, "fromId": 1, "toId": 2}, {"id": 2, "fromId": 2, "toId": 3},
                {"id": 3, "fromId": 3, "toId": 4},
                {"id": 4, "fromId": 4, "toId": 1}, {"id": 5, "fromId": 3, "toId": 2}])
        voies = arrange.evaluate("""() => { _computeAutoArrange();
          return state.connections.filter(c => c.fromPortDir === 'top')
            .map(c => c.userPts[0].y).sort((a, b) => a - b); }""")
        # Le plus long (D→A) prend la voie 0 (-230) ; C→B est inclus dans son
        # intervalle → voie 1 (-248).
        assert voies == [-248, -230]

    def test_agencement_se_defait(self, arrange):
        _poser(arrange, [_p(1, 900, -150, "A"), _p(2, 300, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        arrange.evaluate("() => { snapshot(); _computeAutoArrange(); undo(); }")
        xs = arrange.evaluate("() => state.shapes.map(s => s.x)")
        assert xs == [900, 300]


# ══════════════════════════════════════════════════════════════════════════
# Création en masse : la fenêtre et la pose
# ══════════════════════════════════════════════════════════════════════════

def _bandes(page, bandes, shapes=None):
    page.evaluate(PANNEAUX, IDS_PANNEAU)
    page.evaluate("""(spec) => { state.bands = spec.bands; state.shapes = spec.shapes;
      state.connections = []; state.groups = []; state.showBands = true;
      state.bandWidth = 2000; state.nextId = 500; clearSelection();
      document.getElementById('_bulk-modal')?.remove(); render(); }""",
                  {"bands": bandes, "shapes": shapes or []})


DEUX_BANDES = [{"id": "h", "label": "Haut", "color": "#ff0000", "height": 200},
               {"id": "b", "label": "Bas", "color": "#0000ff", "height": 200}]

POSES = "() => state.shapes.map(s => ({ id: s.id, x: s.x, y: s.y, label: s.label, " \
        "type: s.type, subtype: s.subtype }))"


class TestCreationEnMasse:
    def test_pose_dans_la_bande_demandee(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("() => _createBulkShapes('process', null, [{bandIdx: 1, count: 2}], 'Act')")
        poses = editeur.evaluate(POSES)
        assert len(poses) == 2
        assert all(0 <= p["y"] < 200 for p in poses)
        assert [p["label"] for p in poses] == ["Act 1", "Act 2"]
        assert _toast(editeur) == "editor.toast.bulk_created"

    def test_numerotation_continue_d_une_bande_a_l_autre(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("""() => _createBulkShapes('process', null,
            [{bandIdx: 0, count: 1}, {bandIdx: 1, count: 2}], 'T')""")
        assert [p["label"] for p in editeur.evaluate(POSES)] == ["T 1", "T 2", "T 3"]

    def test_sans_numerotation_toutes_portent_le_meme_nom(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("() => _createBulkShapes('process', null, [{bandIdx: 0, count: 2}], 'X', false)")
        assert {p["label"] for p in editeur.evaluate(POSES)} == {"X"}

    def test_sans_nom_les_formes_restent_vides(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("() => _createBulkShapes('process', null, [{bandIdx: 0, count: 1}])")
        assert editeur.evaluate(POSES)[0]["label"] == ""

    def test_ne_pose_pas_sur_une_forme_existante(self, editeur):
        existante = _p(1, 164, -182, "Là", w=200, h=164)
        _bandes(editeur, DEUX_BANDES, [existante])
        editeur.evaluate("() => _createBulkShapes('process', null, [{bandIdx: 0, count: 3}], 'N')")
        neuves = [p for p in editeur.evaluate(POSES) if p["id"] != 1]
        assert len(neuves) == 3
        assert all(p["x"] >= 164 + 200 for p in neuves), neuves

    def test_bande_pleine_annonce_une_pose_partielle(self, editeur):
        etroite = [{"id": "h", "label": "H", "color": "#f00", "height": 200}]
        _bandes(editeur, etroite)
        editeur.evaluate("() => { state.bandWidth = 600; }")
        editeur.evaluate("() => _createBulkShapes('process', null, [{bandIdx: 0, count: 30}], 'P')")
        n = len(editeur.evaluate(POSES))
        assert 0 < n < 30
        assert _toast(editeur) == "editor.toast.bulk_partial"

    def test_bande_supprimee_ou_inconnue_est_sautee(self, editeur):
        bandes = [dict(DEUX_BANDES[0], deleted=True), DEUX_BANDES[1]]
        _bandes(editeur, bandes)
        editeur.evaluate("""() => _createBulkShapes('process', null,
            [{bandIdx: 0, count: 2}, {bandIdx: 7, count: 2}, {bandIdx: 1, count: 1}], 'Z')""")
        poses = editeur.evaluate(POSES)
        # Haut masquée : Bas commence à -200.
        assert len(poses) == 1 and -200 <= poses[0]["y"] < 0

    def test_type_inconnu_ne_pose_rien(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        avant = editeur.evaluate("() => history.length")
        editeur.evaluate("() => _createBulkShapes('licorne', null, [{bandIdx: 0, count: 2}])")
        assert editeur.evaluate(POSES) == []
        assert editeur.evaluate("() => history.length") == avant

    def test_sous_type_transmis_a_la_forme(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("() => _createBulkShapes('process', 'external', [{bandIdx: 0, count: 1}])")
        assert editeur.evaluate(POSES)[0]["subtype"] == "external"

    def test_la_fenetre_liste_les_bandes_actives(self, editeur):
        bandes = [dict(DEUX_BANDES[0], deleted=True), DEUX_BANDES[1]]
        _bandes(editeur, bandes)
        editeur.evaluate("() => _openBulkModal('process', null, 'Activité', 'process')")
        r = editeur.evaluate("""() => ({
          lignes: [...document.querySelectorAll('#_bulk-modal ._bulk-val')].map(v => v.dataset.bi),
          styles: !!document.getElementById('_bulk-modal-styles') })""")
        assert r == {"lignes": ["1"], "styles": True}

    def test_sans_bande_la_fenetre_ne_s_ouvre_pas(self, editeur):
        _bandes(editeur, [])
        editeur.evaluate("() => _openBulkModal('process', null, 'Activité', 'process')")
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")
        assert _toast(editeur) == "editor.toast.no_bands"

    def test_les_compteurs_sont_bornes_de_0_a_30(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        r = editeur.evaluate("""() => {
          _openBulkModal('process', null, 'Activité', 'process');
          const m = document.getElementById('_bulk-modal');
          const dec = m.querySelector('._bs-dec[data-bi="0"]');
          const inc = m.querySelector('._bs-inc[data-bi="1"]');
          for (let i = 0; i < 5; i++) dec.click();
          for (let i = 0; i < 40; i++) inc.click();
          return [...m.querySelectorAll('._bulk-val')].map(v => v.textContent); }""")
        assert r == ["0", "30"]

    def test_valider_cree_selon_les_compteurs_et_le_nom(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("""() => {
          _openBulkModal('process', null, 'Activité', 'process');
          const m = document.getElementById('_bulk-modal');
          m.querySelector('._bs-dec[data-bi="0"]').click();       // Haut : 0
          m.querySelector('._bs-inc[data-bi="1"]').click();       // Bas  : 2
          m.querySelector('#_bulk-name-input').value = '  Lot  ';
          m.querySelector('#_bulk-autonumber').checked = true;
          m.querySelector('#_bulk-ok').click(); }""")
        poses = editeur.evaluate(POSES)
        assert [p["label"] for p in poses] == ["Lot 1", "Lot 2"]
        assert all(0 <= p["y"] < 200 for p in poses)
        assert editeur.evaluate("() => !document.getElementById('_bulk-modal')")

    def test_valider_avec_tout_a_zero_ne_cree_rien(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        editeur.evaluate("""() => {
          _openBulkModal('process', null, 'Activité', 'process');
          const m = document.getElementById('_bulk-modal');
          m.querySelectorAll('._bs-dec').forEach(b => b.click());
          m.querySelector('#_bulk-ok').click(); }""")
        assert editeur.evaluate(POSES) == []
        assert _toast(editeur) == "editor.toast.no_shapes_create"

    def test_annuler_ou_cliquer_le_fond_ferme_sans_creer(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        r = editeur.evaluate("""() => {
          _openBulkModal('process', null, 'A', 'process');
          document.getElementById('_bulk-cancel').click();
          const apres1 = !document.getElementById('_bulk-modal');
          _openBulkModal('process', null, 'A', 'process');
          const m = document.getElementById('_bulk-modal');
          m.querySelector('#_bulk-ok').parentElement.click();   // clic DANS la fenêtre
          const reste = !!document.getElementById('_bulk-modal');
          m.dispatchEvent(new MouseEvent('click', {bubbles: true}));  // clic sur le fond
          return [apres1, reste, !document.getElementById('_bulk-modal'), state.shapes.length]; }""")
        assert r == [True, True, True, 0]

    def test_rouvrir_remplace_la_fenetre(self, editeur):
        _bandes(editeur, DEUX_BANDES)
        n = editeur.evaluate("""() => { _openBulkModal('process', null, 'A', 'process');
          _openBulkModal('process', null, 'A', 'process');
          return document.querySelectorAll('#_bulk-modal').length; }""")
        assert n == 1


# ══════════════════════════════════════════════════════════════════════════
# exportSVG : le document emporté
# ══════════════════════════════════════════════════════════════════════════

EXPORTER = """async () => {
  let capture = null, nom = null;
  const oc = URL.createObjectURL, oclick = HTMLAnchorElement.prototype.click;
  URL.createObjectURL = (b) => { capture = b; return 'blob:test'; };
  HTMLAnchorElement.prototype.click = function () { nom = this.download; };
  try { exportSVG(); } finally {
    URL.createObjectURL = oc; HTMLAnchorElement.prototype.click = oclick; }
  return { nom, type: capture && capture.type, texte: capture ? await capture.text() : null };
}"""


@pytest.fixture
def avec_defs(editeur):
    """Le gabarit réel (`cartography_editor.html`) ouvre le canevas par un
    `<defs>` que le scaffold de test_173 n'a pas : `exportSVG` le clone."""
    editeur.evaluate("""() => { if (!canvas.querySelector('defs'))
      canvas.insertBefore(document.createElementNS('http://www.w3.org/2000/svg', 'defs'),
                          canvas.firstChild); }""")
    return editeur


class TestExportSVG:
    def test_carto_vide_ne_telecharge_rien(self, avec_defs):
        _poser(avec_defs, [])
        r = avec_defs.evaluate(EXPORTER)
        assert r["nom"] is None
        assert _toast(avec_defs) == "editor.toast.no_shapes_export"

    def test_export_telecharge_un_svg_nomme(self, avec_defs):
        _poser(avec_defs, [_p(1, 300, -150, "Vendre"), _p(2, 600, -150, "Livrer")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        r = avec_defs.evaluate(EXPORTER)
        assert r["nom"] == "carto_optiq.svg"
        assert r["type"] == "image/svg+xml"
        assert r["texte"].startswith("<svg")
        assert "Vendre" in r["texte"] and "Livrer" in r["texte"]
        assert _toast(avec_defs) == "editor.toast.svg_done"

    def test_export_porte_bandes_fleches_formes_et_legende(self, avec_defs):
        _poser(avec_defs, [_p(1, 300, -150, "A"), _p(2, 600, -150, "B")],
               [{"id": 9, "fromId": 1, "toId": 2}])
        texte = avec_defs.evaluate(EXPORTER)["texte"]
        for gid in ("g-bands", "g-legend", "g-connections", "g-shapes"):
            assert 'id="%s"' % gid in texte, gid
        assert 'id="g-handles"' not in texte and 'id="g-overlay"' not in texte

    def test_les_reperes_d_edition_sont_retires(self, avec_defs):
        _poser(avec_defs, [_p(1, 300, -150, "A")])
        texte = avec_defs.evaluate("""async () => {
          const r = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
          r.setAttribute('data-export-hidden', '1'); r.setAttribute('id', 'halo-test');
          document.getElementById('g-shapes').appendChild(r);
          return (await (""" + EXPORTER + """)()).texte; }""")
        assert "halo-test" not in texte
        assert avec_defs.evaluate("() => !!document.getElementById('halo-test')"), \
            "l'export ne doit pas toucher au canevas affiché"

    def test_cadre_inclut_l_origine_et_la_legende(self, avec_defs):
        _poser(avec_defs, [_p(1, 1500, 100, "Loin")])
        vb = avec_defs.evaluate("""async () => {
          const t = (await (""" + EXPORTER + """)()).texte;
          return new DOMParser().parseFromString(t, 'image/svg+xml')
            .documentElement.getAttribute('viewBox').split(' ').map(Number); }""")
        min_x, min_y, w, h = vb
        assert min_x <= -50                     # x = 0 (origine des bandes) visible
        assert min_y < -200 - 50                # bande de légende au-dessus
        assert min_x + w >= 1500 + 120 + 10     # la forme lointaine est dedans


# ══════════════════════════════════════════════════════════════════════════
# Calques : la liste, l'activation, la création, l'enregistrement
# ══════════════════════════════════════════════════════════════════════════

CALQUE_DOM = """() => {
  for (const [id, tag] of [['cal-list', 'div'], ['cal-empty', 'div'], ['cal-section', 'div'],
                           ['calque-badge', 'div'], ['calque-badge-name', 'span'],
                           ['save-progress-popup', 'div'], ['save-popup-saving', 'div'],
                           ['save-popup-done', 'div']]) {
    if (document.getElementById(id)) continue;
    const e = document.createElement(tag); e.id = id; document.body.appendChild(e);
  }
  document.getElementById('calque-badge').style.display = 'none';
  document.getElementById('cal-diff-modal')?.remove();
  document.getElementById('unsaved-modal')?.remove();
  activeCalqueId = null; _calqueIsNew = false; _baseStateForDiff = null; _calqueList = [];
  isDirty = false;
  window.OPTIQCARTO_API_BASE = '/carto-test';
  window.OPTIQCARTO_HAS_CARTO = false;
}"""

# fetch simulé : `routes` associe « MÉTHODE chemin » à une réponse JSON (ou
# 'THROW' pour une coupure réseau). Les appels sont relevés dans window.__appels.
FETCH = """(routes) => {
  window.__appels = [];
  window.fetch = async (url, opts) => {
    const m = (opts && opts.method) || 'GET';
    window.__appels.push({ m, url, body: opts && opts.body ? JSON.parse(opts.body) : null });
    const r = routes[m + ' ' + url];
    if (r === 'THROW' || r === undefined) throw new TypeError('réseau coupé');
    return { ok: true, json: async () => r };
  };
}"""


def _calques(page, routes):
    page.evaluate(PANNEAUX, IDS_PANNEAU)
    page.evaluate(CALQUE_DOM)
    page.evaluate(FETCH, routes)


def _appels(page):
    return page.evaluate("() => window.__appels.map(a => a.m + ' ' + a.url)")


ETAT_CALQUE = {"bands": [{"id": "z", "label": "Calque", "color": "#123456", "height": 300}],
               "shapes": [{"id": 70, "type": "process", "label": "Du calque", "x": 300,
                           "y": -150, "w": 120, "h": 60, "color": "#22c55e"},
                          {"id": 71, "type": "process", "label": "Autre", "x": 600,
                           "y": -150, "w": 120, "h": 60, "color": "#22c55e"}],
               "connections": [{"id": 1, "fromId": 70, "toId": 71, "color": "#333"},
                               {"id": 2, "fromId": 70, "toId": 999, "color": "#333"}]}


class TestCalques:
    def test_liste_commence_toujours_par_master(self, editeur):
        _calques(editeur, {"GET /carto-test/api/calques": [{"id": 3, "name": "Été"},
                                                           {"id": 4, "name": "Hiver"}]})
        noms = editeur.evaluate("""async () => { await _loadCalqueList();
          return [...document.querySelectorAll('#cal-list .cal-item-name')].map(e => e.textContent); }""")
        assert noms == ["Master", "Été", "Hiver"]
        assert editeur.evaluate(
            "() => document.querySelector('#cal-list .cal-item-master').classList.contains('active')")

    def test_liste_accepte_l_enveloppe_calques(self, editeur):
        _calques(editeur, {"GET /carto-test/api/calques": {"calques": [{"id": 5, "name": "V2"}]}})
        n = editeur.evaluate("async () => { await _loadCalqueList(); return _calqueList.length; }")
        assert n == 1

    def test_liste_en_panne_reste_sur_master_seul(self, editeur):
        _calques(editeur, {})
        n = editeur.evaluate("""async () => { _calqueList = [{id: 1, name: 'x'}];
          await _loadCalqueList();
          return [_calqueList.length, document.querySelectorAll('#cal-list .cal-item').length]; }""")
        assert n == [0, 1]

    def test_activer_un_calque_charge_son_etat_et_filtre_les_fleches_orphelines(self, editeur):
        _calques(editeur, {"GET /carto-test/api/calques/3": ETAT_CALQUE,
                           "POST /carto-test/api/calques/3/apply": {"ok": True}})
        editeur.evaluate("() => { _calqueList = [{id: 3, name: 'Été'}]; isDirty = true; }")
        r = editeur.evaluate("""async () => { await _activateCalque(3);
          return { actif: activeCalqueId, dirty: isDirty,
                   labels: state.shapes.map(s => s.label),
                   fleches: state.connections.map(c => c.id), bw: state.bandWidth,
                   badge: document.getElementById('calque-badge').style.display,
                   nom: document.getElementById('calque-badge-name').textContent,
                   hist: history.length }; }""")
        assert r["actif"] == 3 and r["dirty"] is False
        assert r["labels"] == ["Du calque", "Autre"]
        assert r["fleches"] == [1]                   # 70 → 999 retirée
        assert r["bw"] == 3200
        assert (r["badge"], r["nom"]) == ("flex", "Été")
        assert r["hist"] == 1                        # pas de « défaire » vers l'autre carto
        assert "POST /carto-test/api/calques/3/apply" in _appels(editeur)

    def test_activer_un_calque_en_erreur_ne_change_rien(self, editeur):
        _calques(editeur, {"GET /carto-test/api/calques/3": {"error": "introuvable"}})
        _poser(editeur, [_p(1, 300, -150, "Reste")])
        r = editeur.evaluate("""async () => { await _activateCalque(3);
          return [activeCalqueId, state.shapes.map(s => s.label)]; }""")
        assert r == [None, ["Reste"]]
        assert _toast(editeur) == "editor.toast.layer_load_errorintrouvable"

    def test_activer_sans_reseau_previent(self, editeur):
        _calques(editeur, {})
        editeur.evaluate("async () => { await _activateCalque(3); }")
        assert _toast(editeur) == "editor.toast.layer_network_error"
        assert editeur.evaluate("() => activeCalqueId") is None

    def test_rebasculer_sur_le_calque_actif_revient_au_master(self, editeur):
        _calques(editeur, {"POST /carto-test/api/calques/deactivate": {"ok": True}})
        r = editeur.evaluate("""async () => { activeCalqueId = 3;
          _updateCalqueBadge('Été'); await _switchCalque(3);
          return [activeCalqueId, document.getElementById('calque-badge').style.display]; }""")
        assert r == [None, "none"]
        assert _appels(editeur) == ["POST /carto-test/api/calques/deactivate"]

    def test_desactiver_recharge_la_carto_de_base(self, editeur):
        _calques(editeur, {"POST /carto-test/api/calques/deactivate": {"ok": True},
                           "GET /carto-test/api/load?name=Base": ETAT_CALQUE})
        url = editeur.evaluate("() => _cartoLoadUrl('Base')")
        editeur.evaluate(FETCH, {"POST /carto-test/api/calques/deactivate": {"ok": True},
                                 "GET " + url: ETAT_CALQUE})
        labels = editeur.evaluate("""async () => { activeCalqueId = 3;
          window.OPTIQCARTO_HAS_CARTO = true; window.OPTIQCARTO_DEFAULT_NAME = 'Base';
          try { await _deactivateCalque(); } finally { window.OPTIQCARTO_HAS_CARTO = false; }
          return state.shapes.map(s => s.label); }""")
        assert labels == ["Du calque", "Autre"]
        assert "GET " + url in _appels(editeur)

    def test_changement_non_enregistre_et_annuler_garde_le_calque(self, editeur):
        _calques(editeur, {})
        r = editeur.evaluate("""async () => {
          const m = document.createElement('div'); m.id = 'unsaved-modal';
          m.innerHTML = '<button id="unsaved-btn-save"></button>'
            + '<button id="unsaved-btn-discard"></button><button id="unsaved-btn-cancel"></button>';
          document.body.appendChild(m);
          activeCalqueId = 3; isDirty = true;
          const p = _switchCalque(4);
          document.getElementById('unsaved-btn-cancel').click();
          await p;
          return [activeCalqueId, isDirty, window.__appels.length]; }""")
        assert r == [3, True, 0]

    def test_changement_non_enregistre_et_abandonner_bascule(self, editeur):
        _calques(editeur, {"GET /carto-test/api/calques/4": ETAT_CALQUE,
                           "POST /carto-test/api/calques/4/apply": {"ok": True}})
        r = editeur.evaluate("""async () => {
          const m = document.createElement('div'); m.id = 'unsaved-modal';
          m.innerHTML = '<button id="unsaved-btn-save"></button>'
            + '<button id="unsaved-btn-discard"></button><button id="unsaved-btn-cancel"></button>';
          document.body.appendChild(m);
          activeCalqueId = 3; isDirty = true;
          const p = _switchCalque(4);
          document.getElementById('unsaved-btn-discard').click();
          await p;
          return [activeCalqueId, isDirty]; }""")
        assert r == [4, False]

    def test_creer_un_calque_envoie_l_etat_et_l_active(self, editeur):
        _calques(editeur, {"POST /carto-test/api/calques": {"id": 12},
                           "GET /carto-test/api/calques": [{"id": 12, "name": "Neuf"}]})
        _poser(editeur, [_p(1, 300, -150, "A")])
        r = editeur.evaluate("""async () => { await _createCalque('Neuf');
          const envoi = window.__appels.find(a => a.m === 'POST');
          return { actif: activeCalqueId, neuf: _calqueIsNew, base: !!_baseStateForDiff,
                   nom: envoi.body.name, formes: envoi.body.state.shapes.length,
                   badge: document.getElementById('calque-badge-name').textContent }; }""")
        assert r == {"actif": 12, "neuf": True, "base": True, "nom": "Neuf", "formes": 1,
                     "badge": "Neuf"}
        assert _toast(editeur) == "editor.toast.layer_created"

    def test_creer_un_calque_refuse_previent_sans_activer(self, editeur):
        _calques(editeur, {"POST /carto-test/api/calques": {"error": "doublon"}})
        editeur.evaluate("async () => { await _createCalque('Double'); }")
        assert editeur.evaluate("() => activeCalqueId") is None
        assert _toast(editeur) == "editor.toast.layer_create_errordoublon"

    def test_creer_sans_reseau_previent(self, editeur):
        _calques(editeur, {})
        editeur.evaluate("async () => { await _createCalque('X'); }")
        assert _toast(editeur) == "editor.toast.layer_create_net_error"

    def test_enregistrer_sans_calque_actif_ne_fait_rien(self, editeur):
        _calques(editeur, {})
        assert editeur.evaluate("async () => await _saveCalque('/carto-test')") is False
        assert _appels(editeur) == []

    def test_enregistrer_un_calque_envoie_l_etat_en_put(self, editeur):
        _calques(editeur, {"PUT /carto-test/api/calques/5": {"ok": True}})
        _poser(editeur, [_p(1, 300, -150, "A")])
        r = editeur.evaluate("""async () => { activeCalqueId = 5; isDirty = true;
          const ok = await _saveCalque('/carto-test');
          return [ok, isDirty, window.__appels[0].body.state.shapes[0].label,
                  document.getElementById('save-popup-done').style.display]; }""")
        assert r == [True, False, "A", "flex"]

    def test_enregistrer_refuse_garde_le_calque_modifie(self, editeur):
        _calques(editeur, {"PUT /carto-test/api/calques/5": {"ok": False, "error": "verrou"}})
        r = editeur.evaluate("""async () => { activeCalqueId = 5; isDirty = true;
          return [await _saveCalque('/carto-test'), isDirty,
                  document.getElementById('save-progress-popup').style.display]; }""")
        assert r == [False, True, "none"]
        assert _toast(editeur) == "editor.toast.error_prefixverrou"

    def test_enregistrer_sans_reseau_previent(self, editeur):
        _calques(editeur, {})
        r = editeur.evaluate("async () => { activeCalqueId = 5; return await _saveCalque('/carto-test'); }")
        assert r is False
        assert _toast(editeur) == "editor.toast.save_network_error"

    def test_calque_neuf_trop_different_demande_confirmation(self, editeur):
        _calques(editeur, {"PUT /carto-test/api/calques/5": {"ok": True}})
        r = editeur.evaluate("""async () => {
          const m = document.createElement('div'); m.id = 'cal-diff-modal';
          m.innerHTML = '<p id="cal-diff-desc"></p><button id="cal-diff-confirm"></button>'
            + '<button id="cal-diff-cancel"></button>';
          document.body.appendChild(m);
          _baseStateForDiff = { bands: [], shapes: [{id: 1}], connections: [], groups: [] };
          state.shapes = [{id: 2, type: 'process', x: 0, y: 0, w: 10, h: 10}];
          activeCalqueId = 5; _calqueIsNew = true;
          const p = _saveCalque('/carto-test');
          await new Promise(r => setTimeout(r, 0));
          const ouvert = m.style.display;
          document.getElementById('cal-diff-cancel').click();
          const res = await p;
          return [ouvert, res, window.__appels.length, _calqueIsNew]; }""")
        assert r == ["flex", False, 0, True]

    def test_calque_neuf_confirme_est_enregistre_puis_n_est_plus_neuf(self, editeur):
        _calques(editeur, {"PUT /carto-test/api/calques/5": {"ok": True}})
        r = editeur.evaluate("""async () => {
          const m = document.createElement('div'); m.id = 'cal-diff-modal';
          m.innerHTML = '<p id="cal-diff-desc"></p><button id="cal-diff-confirm"></button>'
            + '<button id="cal-diff-cancel"></button>';
          document.body.appendChild(m);
          _baseStateForDiff = { bands: [], shapes: [{id: 1}], connections: [], groups: [] };
          state.shapes = [{id: 2, type: 'process', x: 0, y: 0, w: 10, h: 10}];
          activeCalqueId = 5; _calqueIsNew = true;
          const p = _saveCalque('/carto-test');
          await new Promise(r => setTimeout(r, 0));
          document.getElementById('cal-diff-confirm').click();
          return [await p, _calqueIsNew, _baseStateForDiff]; }""")
        assert r == [True, False, None]

    def test_ecart_de_calque_mesure_par_element(self, editeur):
        r = editeur.evaluate("""() => [
          _calcDiffPercent({}, {}),
          _calcDiffPercent({shapes: [{id: 1, x: 0}]}, {shapes: [{id: 1, x: 0}]}),
          _calcDiffPercent({shapes: [{id: 1, x: 0}, {id: 2}]}, {shapes: [{id: 1, x: 5}, {id: 2}]}),
          _calcDiffPercent({bands: [{id: 'b', deleted: true}]}, {bands: []}),
          _calcDiffPercent({shapes: [{id: 1}]}, {shapes: [{id: 2}]}),
        ]""")
        assert r == [0, 0, 0.5, 0, 1]

    def test_supprimer_un_calque_demande_confirmation(self, editeur):
        _calques(editeur, {"DELETE /carto-test/api/calques/3": {"ok": True},
                           "GET /carto-test/api/calques": []})
        r = editeur.evaluate("""async () => {
          _calqueList = [{id: 3, name: 'Été'}]; renderCalqueListUI();
          const del = document.querySelector('#cal-list .cal-item[data-id="3"] .cal-item-del');
          const oc = window.confirm;
          window.confirm = () => false; del.click();
          await new Promise(r => setTimeout(r, 0));
          const refus = window.__appels.length;
          window.confirm = () => true; del.click();
          await new Promise(r => setTimeout(r, 20));
          window.confirm = oc;
          return [refus, window.__appels.map(a => a.m + ' ' + a.url), _calqueList.length]; }""")
        assert r == [0, ["DELETE /carto-test/api/calques/3", "GET /carto-test/api/calques"], 0]

    def test_badge_sans_nom_se_masque(self, editeur):
        _calques(editeur, {})
        r = editeur.evaluate("""() => { _updateCalqueBadge('X');
          const a = document.getElementById('calque-badge').style.display;
          _updateCalqueBadge(null);
          return [a, document.getElementById('calque-badge').style.display]; }""")
        assert r == ["flex", "none"]


# ══════════════════════════════════════════════════════════════════════════
# Mini-carte
# ══════════════════════════════════════════════════════════════════════════

class TestMiniCarte:
    def test_sans_forme_la_mini_carte_est_masquee(self, editeur):
        _poser(editeur, [])
        r = editeur.evaluate("""() => { renderMinimap();
          return document.getElementById('carto-minimap').style.display; }""")
        assert r == "none"

    def test_une_vignette_par_forme_coloree_par_type(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A"), _p(2, 600, -150, "R", typ="start-end"),
                         _p(3, 900, -150, "S", typ="special")])
        fills = editeur.evaluate("""() => { renderMinimap();
          return [...document.querySelectorAll('#mini-content rect')].map(r => r.getAttribute('fill')); }""")
        assert fills == ["#94a3b8", "#c7d2fe", "#f9a8d4"]
        assert editeur.evaluate("() => document.getElementById('carto-minimap').style.display") == ""

    def test_un_seul_widget_meme_apres_plusieurs_rendus(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        n = editeur.evaluate("""() => { renderMinimap(); renderMinimap();
          return document.querySelectorAll('#carto-minimap').length; }""")
        assert n == 1

    def test_bornes_incluent_l_origine_quand_les_bandes_sont_visibles(self, editeur):
        _poser(editeur, [_p(1, 1000, -150, "A")])
        b = editeur.evaluate("() => _miniBounds()")
        assert b["minX"] < 0
        editeur.evaluate("() => { state.showBands = false; }")
        assert editeur.evaluate("() => _miniBounds()")["minX"] > 900

    def test_clic_sur_la_mini_carte_centre_le_regard(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 2000, -150, "B")])
        r = editeur.evaluate("""() => { renderMinimap();
          const m = _mini, b = m.bbox;
          // Point de la mini-carte correspondant au centre monde de B.
          const wx = 2060, wy = -120;
          _centerCanvasOnMini(m.offX + (wx - b.minX) * m.ms, m.offY + (wy - b.minY) * m.ms);
          const rc = canvas.getBoundingClientRect();
          return [(rc.width / 2 - vpX) / vpScale, (rc.height / 2 - vpY) / vpScale]; }""")
        assert abs(r[0] - 2060) < 1 and abs(r[1] + 120) < 1

    def test_le_cadre_suit_le_regard(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 2000, -150, "B")])
        r = editeur.evaluate("""() => { renderMinimap();
          vpX = 0; vpY = 0; vpScale = 1; _updateMinimapFrame();
          const x1 = +_mini.frame.getAttribute('x');
          vpX = -500; _updateMinimapFrame();
          const x2 = +_mini.frame.getAttribute('x');
          const se = _mini.handles.find(h => h.dataset.c === 'se');
          return [x1, x2, +se.getAttribute('cx') > x2]; }""")
        assert r[1] > r[0] and r[2] is True

    def test_agrandir_est_borne_au_double(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        r = editeur.evaluate("""() => { renderMinimap();
          _miniScale = 5; _miniScale = Math.max(1, Math.min(2, _miniScale)); _applyMiniSize();
          const w = _mini.svg.getAttribute('width');
          _miniScale = 1; _applyMiniSize();
          return [w, _mini.svg.getAttribute('width')]; }""")
        assert r == ["400", "200"]

    def test_poignee_de_coin_agrandit_par_glisser(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        r = editeur.evaluate("""() => { renderMinimap(); _miniScale = 1; _applyMiniSize();
          const h = _mini.resizer;
          h.dispatchEvent(new MouseEvent('mousedown', {clientX: 500, clientY: 500, bubbles: true}));
          window.dispatchEvent(new MouseEvent('mousemove', {clientX: 400, clientY: 500}));
          const mi = _miniScale;
          window.dispatchEvent(new MouseEvent('mousemove', {clientX: -2000, clientY: 500}));
          const max = _miniScale;
          window.dispatchEvent(new MouseEvent('mouseup', {}));
          window.dispatchEvent(new MouseEvent('mousemove', {clientX: 900, clientY: 900}));
          const apres = _miniScale;
          _miniScale = 1; _applyMiniSize();
          return [mi, max, apres]; }""")
        assert r == [1.5, 2, 2]

    def test_mini_carte_absente_du_viewer_en_lecture_seule(self, editeur):
        _poser(editeur, [_p(1, 300, -150, "A")])
        r = editeur.evaluate("""() => { renderMinimap();
          const w = document.getElementById('carto-minimap'); w.style.display = 'none';
          window.OPTIQCARTO_READONLY = true; window.OPTIQCARTO_CONSULTATION = false;
          try { renderMinimap(); } finally { window.OPTIQCARTO_READONLY = false; }
          return w.style.display; }""")
        assert r == "none"    # rien n'a été retouché


# ══════════════════════════════════════════════════════════════════════════
# vsdx_importer.js — detectShapeType : le maître Visio → le type de forme
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ `vsdxParse` passe par JSZip, servi depuis un CDN par le gabarit : hors
# ligne, on n'exécute que la classification, qui est pure.

@pytest.fixture
def importeur(editeur):
    if not editeur.evaluate("() => typeof detectShapeType === 'function'"):
        editeur.add_script_tag(url=ORIGINE + "/vsdx_importer.js")
    return editeur


def _type(page, nom, visio=None, ellipse=False, losange=False, sous=False, stade=False):
    return page.evaluate("(a) => detectShapeType(...a)",
                         [nom, visio, ellipse, losange, sous, stade])


class TestClassificationVisio:
    @pytest.mark.parametrize("nom", ["Decision", "Losange", "Gateway exclusive",
                                     "Si grand", "  DÉCISION  ", "big-if"])
    def test_decision_par_le_nom(self, importeur, nom):
        assert _type(importeur, nom) == "decision"

    def test_decision_par_la_geometrie(self, importeur):
        assert _type(importeur, "Forme 12", losange=True) == "decision"

    def test_capsule_externe_reste_un_processus_meme_nommee_goto(self, importeur):
        """« Goto X » en forme de capsule = processus externe, pas un renvoi."""
        assert _type(importeur, "Goto Achats", stade=True) == "process"

    @pytest.mark.parametrize("nom", ["Goto Achats", "Ext. ret", "Aller à Ventes",
                                     "Autre carte"])
    def test_renvoi_hors_page_par_le_nom(self, importeur, nom):
        assert _type(importeur, nom) == "special"

    @pytest.mark.parametrize("nom", ["Subprocess", "Processus prédéfini", "Sous-activité",
                                     "Off-page", "Multi instance"])
    def test_sous_processus_par_le_nom(self, importeur, nom):
        assert _type(importeur, nom) == "special"

    def test_sous_processus_par_la_geometrie(self, importeur):
        assert _type(importeur, "Rectangle", sous=True) == "special"

    @pytest.mark.parametrize("nom", ["Terminator", "Start", "end", "Début/Fin",
                                     "Cercle", "Start_End"])
    def test_debut_fin_par_le_nom(self, importeur, nom):
        assert _type(importeur, nom) == "start-end"

    def test_debut_fin_par_la_geometrie(self, importeur):
        assert _type(importeur, "Forme", ellipse=True) == "start-end"

    def test_groupe_visio_hors_couloir_est_un_sous_processus(self, importeur):
        assert _type(importeur, "Bloc", visio="Group") == "special"

    @pytest.mark.parametrize("nom", ["Process", "", None, "Tâche", "Rectangle arrondi"])
    def test_par_defaut_un_processus(self, importeur, nom):
        assert _type(importeur, nom) == "process"

    def test_un_mot_contenu_ne_suffit_pas(self, importeur):
        """`\\b` : « eventail » ne contient pas le mot « event »."""
        assert _type(importeur, "Eventail") == "process"


# ══════════════════════════════════════════════════════════════════════════
# exportPDF : impression par iframe masquée (pas de popup)
# ══════════════════════════════════════════════════════════════════════════

class TestExportPDF:
    def test_carto_vide_n_imprime_rien(self, avec_defs):
        _poser(avec_defs, [])
        avec_defs.evaluate("() => { document.getElementById('pdf-print-frame')?.remove(); exportPDF(); }")
        assert avec_defs.evaluate("() => !document.getElementById('pdf-print-frame')")
        assert _toast(avec_defs) == "editor.toast.no_shapes_export"

    def test_le_document_imprime_est_l_image_de_la_carto_en_a4(self, avec_defs):
        _poser(avec_defs, [_p(1, 300, -150, "Imprimée")])
        r = avec_defs.evaluate("""() => { exportPDF();
          const f = document.getElementById('pdf-print-frame');
          const doc = new DOMParser().parseFromString(f.srcdoc, 'text/html');
          const src = doc.querySelector('img').getAttribute('src');
          const svg = decodeURIComponent(src.split(',').slice(1).join(','));
          const el = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
          return { cache: f.style.visibility, prefixe: src.startsWith('data:image/svg+xml'),
                   w: el.getAttribute('width'), h: el.getAttribute('height'),
                   texte: svg.includes('Imprimée'), a4: f.srcdoc.includes('A4 landscape') }; }""")
        assert r == {"cache": "hidden", "prefixe": True, "w": "287mm", "h": "200mm",
                     "texte": True, "a4": True}

    def test_relancer_remplace_l_iframe_precedente(self, avec_defs):
        _poser(avec_defs, [_p(1, 300, -150, "A")])
        # La 1re iframe, retirée avant chargement, garde son filet de 8 s : on
        # l'écarte, sinon son « erreur d'impression » tomberait sur un autre cas.
        n = avec_defs.evaluate("""() => { const o = window.setTimeout;
          window.setTimeout = (f, ms, ...a) => ms === 8000 ? 0 : o(f, ms, ...a);
          try { exportPDF(); exportPDF(); } finally { window.setTimeout = o; }
          return document.querySelectorAll('#pdf-print-frame').length; }""")
        assert n == 1

    def test_l_impression_part_une_fois_le_document_charge(self, avec_defs):
        """Le `about:blank` initial de l'iframe émet un `load` SANS image : il ne
        doit pas consommer l'écouteur (défaut corrigé, voir le commentaire)."""
        _poser(avec_defs, [_p(1, 300, -150, "A")])
        avec_defs.evaluate("() => { document.getElementById('toast').textContent = ''; exportPDF(); }")
        avec_defs.wait_for_function(
            "() => document.getElementById('toast').textContent === 'editor.toast.pdf_done'",
            timeout=5000)


# ══════════════════════════════════════════════════════════════════════════
# Sauvegarde automatique : le compte à rebours
# ══════════════════════════════════════════════════════════════════════════

AUTOSAVE_DOM = """() => {
  for (const [id, tag] of [['autosave-toast', 'div'], ['autosave-secs', 'span'],
                           ['autosave-btn-skip', 'button'], ['autosave-btn-now', 'button']]) {
    if (!document.getElementById(id)) {
      const e = document.createElement(tag); e.id = id; document.body.appendChild(e); }
  }
  clearInterval(_autoSaveToastInterval); _autoSaveToastInterval = null;
  clearTimeout(_autoSaveTimerId);
  document.getElementById('autosave-toast').style.display = 'none';
}"""


class TestSauvegardeAuto:
    def test_rien_a_enregistrer_pas_de_compte_a_rebours(self, editeur):
        editeur.evaluate(AUTOSAVE_DOM)
        r = editeur.evaluate("""() => { isDirty = false; _triggerAutoSave();
          return document.getElementById('autosave-toast').style.display; }""")
        assert r == "none"

    def test_lecture_seule_pas_de_compte_a_rebours(self, editeur):
        editeur.evaluate(AUTOSAVE_DOM)
        r = editeur.evaluate("""() => { isDirty = true; window.OPTIQCARTO_READONLY = true;
          try { _triggerAutoSave(); } finally { window.OPTIQCARTO_READONLY = false; isDirty = false; }
          return document.getElementById('autosave-toast').style.display; }""")
        assert r == "none"

    def test_modification_affiche_trente_secondes_qui_decomptent(self, editeur):
        editeur.evaluate(AUTOSAVE_DOM)
        r = editeur.evaluate("""async () => { isDirty = true; _triggerAutoSave();
          const d = document.getElementById('autosave-toast').style.display;
          const s0 = document.getElementById('autosave-secs').textContent;
          await new Promise(r => setTimeout(r, 1100));
          const s1 = document.getElementById('autosave-secs').textContent;
          document.getElementById('autosave-btn-skip').click(); isDirty = false;
          return [d, s0, s1]; }""")
        assert r == ["flex", "30", "29"]

    def test_plus_tard_ferme_et_ne_sauve_pas(self, editeur):
        editeur.evaluate(AUTOSAVE_DOM)
        r = editeur.evaluate("""() => { let appel = 0; const o = saveJSON;
          saveJSON = async () => { appel++; return true; };
          try { isDirty = true; _triggerAutoSave();
                document.getElementById('autosave-btn-skip').click(); }
          finally { saveJSON = o; isDirty = false; }
          return [appel, _autoSaveToastInterval,
                  document.getElementById('autosave-toast').style.display]; }""")
        assert r == [0, None, "none"]

    def test_maintenant_enregistre(self, editeur):
        editeur.evaluate(AUTOSAVE_DOM)
        r = editeur.evaluate("""() => { let appel = 0; const o = saveJSON;
          saveJSON = async () => { appel++; return true; };
          try { isDirty = true; _triggerAutoSave();
                document.getElementById('autosave-btn-now').click(); }
          finally { saveJSON = o; isDirty = false; }
          return appel; }""")
        assert r == 1
