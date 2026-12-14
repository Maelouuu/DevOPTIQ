# tests/test_201_editeur_import_vsdx.py
"""
L'éditeur carto, EXÉCUTÉ (suite) : l'IMPORT VISIO, de bout en bout.

⚠️ Aucun test de la suite n'avait jamais appelé `importVSDX` : les parseurs
(`test_43`, `test_103`, `test_104`, `test_107`, `test_153`) sont testés côté
Python, et le harnais navigateur (test_173 et suivants) posait ses décors à la
main. Le chemin réel du bouton « Importer un .vsdx » — JSZip → `vsdxParse` →
`_alignImportedShapes` → rejet des détours → polissage → placement manuel des
losanges → finalisation — ne tournait nulle part.

Ici on importe les VRAIS fichiers de `Code/` (example.vsdx, hard.vsdx) avec le
vrai JSZip (`tests/carto/jszip.min.js`, la page réelle le prend sur un CDN) et
le vrai `vsdx_importer.js`. Les branches d'erreur (annulation, carto vide,
exception, fenêtre des orphelins) passent par un `vsdxParse` remplacé le temps
d'un cas, puis rendu.

⚠️ `reroutePostProcess` n'a AUCUN appelant, et il est inerte : il ne retient
que les tracés de 6 points au moins, or `orthogonalPts` n'en rend jamais plus
de 5 depuis le passage au « Z propre ». Le cas qui le constate est là pour que
le jour où on le rebranche, on sache qu'il ne fait rien.

Même harnais que test_173 (vrais scripts servis depuis une origine virtuelle).
Chaque cas repose son propre décor : la page est partagée par le module.
"""
import base64
import os

import pytest

from test_173_editeur_carto_execute import editeur, RACINE, ORIGINE  # noqa: F401
from test_199_editeur_gestes_souris import _poser, _p, _c, _toast

JSZIP = os.path.join(RACINE, "tests", "carto", "jszip.min.js")
VSDX = os.path.join(RACINE, "Code")

DIALOGUE = """() => {
  if (document.getElementById('vsdx-dialog')) return;
  document.body.insertAdjacentHTML('beforeend',
    '<div id="vsdx-dialog" class="modal-overlay hidden">' +
    '<div id="vsdx-dropzone" class="vsdx-dropzone"></div>' +
    '<div id="vsdx-loading" style="display:none"><div id="vsdx-loading-msg"></div></div>' +
    '<div id="vsdx-status" class="vsdx-status" style="display:none"></div></div>');
}"""

# Remet la fenêtre d'import dans l'état où le bouton la laisse.
FENETRE_NEUVE = """() => {
  document.querySelectorAll('#diamond-place-overlay, .modal-overlay:not(#vsdx-dialog)')
    .forEach(e => e.remove());
  openVSDXDialog();
  clearTimeout(_autoSaveTimerId);
  isDirty = false;
}"""

IMPORTER = """async ([b64, nom]) => {
  const bin = atob(b64), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  await importVSDX(new File([u], nom));
}"""

# Résumé figé de l'état juste après l'import (les cas le lisent sans le rejouer).
RESUME = """() => {
  const byId = {}; for (const s of state.shapes) byId[s.id] = s;
  let bBot = -200; for (const b of state.bands) if (!b.deleted) bBot += b.height;
  let xLo = Infinity, xHi = -Infinity;
  for (const s of state.shapes) { xLo = Math.min(xLo, s.x); xHi = Math.max(xHi, s.x + s.w); }
  const connectes = new Set();
  for (const c of state.connections) { connectes.add(c.fromId); connectes.add(c.toId); }
  return {
    formes: state.shapes.length, fleches: state.connections.length,
    bandes: state.bands.length, groupes: state.groups.length,
    losanges: state.shapes.filter(s => s.type === 'decision').length,
    losanges_libres: state.shapes.filter(s => s.type === 'decision' && !connectes.has(s.id)).length,
    bandWidth: state.bandWidth, droite: xHi,
    nextId: state.nextId,
    maxId: Math.max(...state.shapes.map(s => +s.id).filter(n => !isNaN(n))),
    dirty: isDirty, histIndex: histIndex, histLen: history.length,
    toast: document.getElementById('toast').textContent,
    fenetre_cachee: document.getElementById('vsdx-dialog').classList.contains('hidden'),
    chargement: document.getElementById('vsdx-loading').style.display,
    placement: !!document.getElementById('diamond-place-overlay'),
    couleurs_fausses: state.connections.filter(c => {
      const f = byId[c.fromId];
      return f && f.type !== 'decision' && c.color !== f.color; }).length,
    hors_carto: state.connections.filter(c => (c.userPts || []).some(p =>
      p.y > bBot + 50 || p.y < -250 || p.x < xLo - 50 || p.x > xHi + 50)).length,
    orphelins_affiches: !!document.querySelector('#_orph-clean'),
  };
}"""


def _b64(nom):
    with open(os.path.join(VSDX, nom), "rb") as fh:
        return base64.b64encode(fh.read()).decode()


@pytest.fixture(scope="module")
def vsdx(editeur):
    """La page d'éditeur + JSZip + vsdx_importer.js + la fenêtre d'import."""
    if not editeur.evaluate("() => typeof JSZip !== 'undefined'"):
        with open(JSZIP, encoding="utf-8") as fh:
            editeur.add_script_tag(content=fh.read())
    if not editeur.evaluate("() => typeof vsdxParse === 'function'"):
        editeur.add_script_tag(url=ORIGINE + "/vsdx_importer.js")
        editeur.wait_for_function("() => typeof vsdxParse === 'function'")
    editeur.evaluate(DIALOGUE)
    return editeur


def _neuf(page):
    _poser(page, [])
    page.evaluate(FENETRE_NEUVE)


def _importer(page, nom):
    _neuf(page)
    page.evaluate(IMPORTER, [_b64(nom), nom])
    return page.evaluate(RESUME)


def _avec_faux_parse(page, corps):
    """Remplace vsdxParse le temps d'un cas (corps = source d'une fonction
    async (file, setStatus, onOrphans, opts))."""
    page.evaluate("(src) => { window.__vp = vsdxParse; vsdxParse = eval('(' + src + ')'); }",
                  corps)


def _rendre_parse(page):
    page.evaluate("() => { if (window.__vp) { vsdxParse = window.__vp; window.__vp = null; } }")


def _statut(page):
    return page.evaluate("""() => {
      const s = document.getElementById('vsdx-status');
      return { texte: s.textContent, classe: s.className, vu: s.style.display !== 'none',
               zone: document.getElementById('vsdx-dropzone').style.display,
               chargement: document.getElementById('vsdx-loading').style.display }; }""")


@pytest.fixture(scope="module")
def exemple(vsdx):
    """Un seul vrai import d'example.vsdx (24 activités, aucun losange)."""
    return _importer(vsdx, "example.vsdx")


# ══════════════════════════════════════════════════════════════════════════
# openVSDXDialog : le bouton « Importer un .vsdx »
# ══════════════════════════════════════════════════════════════════════════

class TestOuvrirLaFenetre:
    def test_la_fenetre_s_ouvre(self, vsdx):
        vsdx.evaluate("() => document.getElementById('vsdx-dialog').classList.add('hidden')")
        vsdx.evaluate("() => openVSDXDialog()")
        assert not vsdx.evaluate(
            "() => document.getElementById('vsdx-dialog').classList.contains('hidden')")

    def test_l_erreur_du_dernier_import_est_effacee(self, vsdx):
        vsdx.evaluate("""() => { const s = document.getElementById('vsdx-status');
          s.style.display = ''; s.textContent = 'Erreur : ancienne'; }""")
        vsdx.evaluate("() => openVSDXDialog()")
        st = _statut(vsdx)
        assert st["texte"] == "" and not st["vu"]

    def test_la_zone_de_depot_revient_sans_surbrillance(self, vsdx):
        vsdx.evaluate("""() => { const d = document.getElementById('vsdx-dropzone');
          d.classList.add('drag-over'); d.style.display = 'none';
          document.getElementById('vsdx-loading').style.display = ''; }""")
        vsdx.evaluate("() => openVSDXDialog()")
        st = _statut(vsdx)
        assert st["zone"] == "" and st["chargement"] == "none"
        assert not vsdx.evaluate(
            "() => document.getElementById('vsdx-dropzone').classList.contains('drag-over')")


# ══════════════════════════════════════════════════════════════════════════
# Un vrai import : example.vsdx
# ══════════════════════════════════════════════════════════════════════════

class TestImportReelExemple:
    def test_les_activites_et_les_fleches_arrivent(self, exemple):
        assert exemple["formes"] == 24 and exemple["fleches"] == 31

    def test_les_bandes_sont_celles_du_fichier(self, exemple):
        assert exemple["bandes"] == 20

    def test_aucun_losange_donc_pas_de_fenetre_de_placement(self, exemple):
        assert exemple["losanges"] == 0 and not exemple["placement"]

    def test_l_import_est_une_modification_non_enregistree(self, exemple):
        assert exemple["dirty"] is True

    def test_l_historique_repart_de_la_carto_importee(self, exemple):
        assert exemple["histIndex"] == 0 and exemple["histLen"] == 1

    def test_la_fenetre_se_ferme_et_le_toast_annonce_l_import(self, exemple):
        assert exemple["fenetre_cachee"] and exemple["chargement"] == "none"
        assert exemple["toast"] == "editor.toast.vsdx_done"

    def test_la_largeur_de_bande_couvre_la_forme_la_plus_a_droite(self, exemple):
        assert exemple["bandWidth"] >= 3200
        assert exemple["bandWidth"] >= exemple["droite"] + 300 - 1

    def test_le_prochain_id_ne_reprend_aucun_id_importe(self, exemple):
        assert exemple["nextId"] > exemple["maxId"]

    def test_chaque_fleche_prend_la_couleur_de_sa_source(self, exemple):
        assert exemple["couleurs_fausses"] == 0

    def test_aucun_coude_garde_ne_sort_de_la_carto(self, exemple):
        assert exemple["hors_carto"] == 0

    def test_pas_de_fenetre_d_orphelins_sur_un_fichier_propre(self, exemple):
        assert not exemple["orphelins_affiches"]


# ══════════════════════════════════════════════════════════════════════════
# Un vrai import avec losanges : hard.vsdx → placement manuel
# ══════════════════════════════════════════════════════════════════════════

class TestImportReelAvecLosanges:
    def test_la_fenetre_de_placement_suspend_la_finalisation(self, vsdx):
        vsdx.evaluate("() => { window.OPTIQ_I18N['editor.dp_progress'] = '{0}/{1}'; }")
        try:
            r = _importer(vsdx, "hard.vsdx")
            assert r["losanges"] > 0 and r["placement"]
            # Tant que les losanges ne sont pas posés, l'import n'est pas fini.
            assert r["dirty"] is False and r["toast"] != "editor.toast.vsdx_done"
            prog = vsdx.evaluate("() => document.getElementById('dp-progress').textContent")
            assert prog == "1/%d" % r["losanges_libres"]
            # « Garder tout » : le pré-placement est accepté, l'import se termine.
            vsdx.click("#dp-skip")
            fin = vsdx.evaluate(RESUME)
            assert not fin["placement"]
            assert fin["dirty"] is True and fin["toast"] == "editor.toast.vsdx_done"
            assert fin["losanges_libres"] <= r["losanges_libres"]
        finally:
            vsdx.evaluate("() => { delete window.OPTIQ_I18N['editor.dp_progress'];"
                          " clearTimeout(_autoSaveTimerId); }")


# ══════════════════════════════════════════════════════════════════════════
# Les branches d'échec (vsdxParse remplacé)
# ══════════════════════════════════════════════════════════════════════════

class TestImportEchecs:
    def test_sans_jszip_un_toast_et_rien_ne_bouge(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130, "Garde")])
        vsdx.evaluate("() => { window.__jz = window.JSZip; window.JSZip = undefined; }")
        try:
            vsdx.evaluate("async () => importVSDX(new File([''], 'x.vsdx'))")
            assert _toast(vsdx) == "editor.toast.jszip_error"
            assert vsdx.evaluate("() => state.shapes.map(s => s.label)") == ["Garde"]
        finally:
            vsdx.evaluate("() => { window.JSZip = window.__jz; }")

    def test_annule_l_erreur_s_affiche_et_la_carto_reste(self, vsdx):
        _neuf(vsdx)
        _poser(vsdx, [_p(1, 100, -130, "Garde")])
        _avec_faux_parse(vsdx, "async () => null")
        try:
            vsdx.evaluate("async () => importVSDX(new File([''], 'x.vsdx'))")
            st = _statut(vsdx)
            assert st["texte"] == "editor.vsdx_cancelled"
            assert st["classe"] == "vsdx-status error" and st["vu"]
            assert st["zone"] == "" and st["chargement"] == "none"
            assert vsdx.evaluate("() => state.shapes.length") == 1
        finally:
            _rendre_parse(vsdx)

    def test_fichier_sans_activite_refuse(self, vsdx):
        _neuf(vsdx)
        _avec_faux_parse(vsdx, "async () => ({ bands: [], shapes: [], connections: [],"
                               " groups: [], nextOid: 1 })")
        try:
            vsdx.evaluate("async () => importVSDX(new File([''], 'x.vsdx'))")
            assert _statut(vsdx)["texte"] == "editor.vsdx_no_activity"
        finally:
            _rendre_parse(vsdx)

    def test_une_exception_du_parseur_est_affichee(self, vsdx):
        _neuf(vsdx)
        _avec_faux_parse(vsdx, "async () => { throw new Error('zip illisible'); }")
        try:
            vsdx.evaluate("async () => importVSDX(new File([''], 'x.vsdx'))")
            st = _statut(vsdx)
            assert st["texte"] == "Erreur : zip illisible" and st["vu"]
        finally:
            _rendre_parse(vsdx)

    def test_un_vrai_fichier_corrompu_finit_en_erreur_lisible(self, vsdx):
        _neuf(vsdx)
        vsdx.evaluate(IMPORTER, [base64.b64encode(b"pas un zip").decode(), "x.vsdx"])
        st = _statut(vsdx)
        assert st["texte"].startswith("Erreur : ") and st["vu"]
        assert st["classe"] == "vsdx-status error"


# ══════════════════════════════════════════════════════════════════════════
# La fenêtre des formes orphelines (onOrphans)
# ══════════════════════════════════════════════════════════════════════════

# Le faux parseur demande à l'utilisateur, puis rend une carto ou null selon
# le choix — exactement comme VsdxImporter.parse.
PARSE_ORPHELINS = """async (file, setStatus, onOrphans) => {
  const choix = await onOrphans([{ id: 9, type: 'process', label: '' },
                                 { id: 8, type: 'start-end', label: '' }]);
  window.__choix = choix;
  if (choix === 'cancel') return null;
  return { bands: [{ id: 1, label: 'B', color: '#f00', height: 400 }],
           shapes: [{ id: 1, type: 'process', label: 'A', x: 100, y: -100,
                      w: 120, h: 60, color: '#22c55e' }],
           connections: [], groups: [], nextOid: 1 };
}"""


class TestOrphelins:
    def _lancer(self, page):
        _neuf(page)
        _avec_faux_parse(page, PARSE_ORPHELINS)
        page.evaluate("() => { window.__imp = importVSDX(new File([''], 'x.vsdx')); }")
        page.wait_for_selector("#_orph-clean")

    def _finir(self, page):
        page.evaluate("async () => { await window.__imp; }")
        _rendre_parse(page)

    def test_la_question_annonce_le_nombre_d_orphelins(self, vsdx):
        self._lancer(vsdx)
        try:
            assert vsdx.evaluate(
                "() => document.getElementById('vsdx-loading-msg').textContent") \
                == "editor.vsdx_orphans_status"
            texte = vsdx.evaluate(
                "() => document.querySelector('#_orph-clean').closest('.modal-card').textContent")
            assert "editor.vsdx_orphans_title" in texte
        finally:
            vsdx.click("#_orph-keep")
            self._finir(vsdx)

    @pytest.mark.parametrize("bouton,choix", [("#_orph-clean", "clean"),
                                              ("#_orph-keep", "keep")])
    def test_nettoyer_ou_garder_poursuit_l_import(self, vsdx, bouton, choix):
        self._lancer(vsdx)
        vsdx.click(bouton)
        self._finir(vsdx)
        assert vsdx.evaluate("() => window.__choix") == choix
        assert vsdx.evaluate("() => document.querySelector('#_orph-clean')") is None
        assert vsdx.evaluate("() => state.shapes.map(s => s.label)") == ["A"]
        assert _toast(vsdx) == "editor.toast.vsdx_done"

    def test_annuler_arrete_l_import(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130, "Garde")])
        self._lancer(vsdx)
        vsdx.evaluate("() => { state.shapes = [{ id: 1, type: 'process', label: 'Garde',"
                      " x: 100, y: -130, w: 120, h: 60 }]; }")
        vsdx.click("#_orph-cancel")
        self._finir(vsdx)
        assert _statut(vsdx)["texte"] == "editor.vsdx_cancelled"
        assert vsdx.evaluate("() => state.shapes.map(s => s.label)") == ["Garde"]


# ══════════════════════════════════════════════════════════════════════════
# Après le parseur : couleurs et détours (vsdxParse remplacé)
# ══════════════════════════════════════════════════════════════════════════

def _resultat(shapes, connections, groups=None):
    return ("async () => (" + _js({
        "bands": [{"id": 1, "label": "B", "color": "#f00", "height": 600}],
        "shapes": shapes, "connections": connections, "groups": groups or [],
        "nextOid": 50}) + ")")


def _js(o):
    import json
    return json.dumps(o)


class TestApresLeParseur:
    def _importer_faux(self, page, shapes, connections, groups=None):
        _neuf(page)
        _avec_faux_parse(page, _resultat(shapes, connections, groups))
        # Le polissage qui suit recalcule les coudes : on lit le verdict du
        # rejet des détours au moment où il tombe, juste avant lui.
        page.evaluate("""() => { window.__sac = _straightenAlignedConnectors;
          _straightenAlignedConnectors = function () {
            window.__verdict = state.connections.map(c => c.userPts);
            return window.__sac.apply(this, arguments); }; }""")
        try:
            page.evaluate("async () => importVSDX(new File([''], 'x.vsdx'))")
        finally:
            page.evaluate("() => { _straightenAlignedConnectors = window.__sac; }")
            _rendre_parse(page)
        return page.evaluate("() => window.__verdict")

    def test_la_branche_qui_sort_d_un_losange_garde_sa_couleur(self, vsdx):
        sh = [_p(1, 100, -100, "A", color="#ff0000"),
              _p(2, 400, -100, "D", typ="decision", color="#999999"),
              _p(3, 700, -100, "B", color="#00ff00")]
        co = [_c(10, 1, 2, color="#123456"), _c(11, 2, 3, color="#abcdef")]
        self._importer_faux(vsdx, sh, co)
        couleurs = vsdx.evaluate(
            "() => Object.fromEntries(state.connections.map(c => [c.id, c.color]))")
        assert couleurs == {"10": "#ff0000", "11": "#abcdef"}

    def test_un_detour_qui_plonge_loin_des_extremites_est_jete(self, vsdx):
        sh = [_p(1, 100, -100, "A"), _p(2, 900, 100, "B")]
        # Coude 260 px sous B : hors de la boîte des deux formes (+180).
        chemin = [{"x": 220, "y": -70}, {"x": 400, "y": -70},
                  {"x": 400, "y": 420}, {"x": 960, "y": 420}, {"x": 960, "y": 100}]
        assert self._importer_faux(vsdx, sh, [_c(10, 1, 2, customPath=chemin)]) == [None]

    def test_un_trace_visio_raisonnable_est_garde(self, vsdx):
        sh = [_p(1, 100, -100, "A"), _p(2, 900, 100, "B")]
        chemin = [{"x": 220, "y": -70}, {"x": 500, "y": -70},
                  {"x": 500, "y": 130}, {"x": 900, "y": 130}]
        (pts,) = self._importer_faux(vsdx, sh, [_c(10, 1, 2, customPath=chemin)])
        assert pts == [{"x": 500, "y": -70}, {"x": 500, "y": 130}]

    def test_un_coude_hors_des_bandes_est_jete(self, vsdx):
        sh = [_p(1, 100, -100, "A"), _p(2, 100, 200, "B")]
        # Les bandes s'arrêtent à y = 400 : un coude à 520 fuit dans le vide.
        chemin = [{"x": 160, "y": -40}, {"x": 160, "y": 0},
                  {"x": 250, "y": 520}, {"x": 160, "y": 200}]
        assert self._importer_faux(vsdx, sh, [_c(10, 1, 2, customPath=chemin)]) == [None]

    def test_un_detour_vers_un_groupe_est_mesure_sur_le_groupe(self, vsdx):
        sh = [_p(1, 100, -100, "A"), _p(2, 900, -100, "G1"), _p(3, 1100, -100, "G2")]
        groupes = [{"id": "g", "label": "Grp", "shapeIds": [2, 3], "color": "#ccc"}]
        chemin = [{"x": 220, "y": -70}, {"x": 500, "y": -70},
                  {"x": 500, "y": 380}, {"x": 1000, "y": 380}, {"x": 1000, "y": -40}]
        assert self._importer_faux(vsdx, sh, [_c(10, 1, "g", customPath=chemin)],
                                   groupes) == [None]

    def test_un_trace_sans_coude_intermediaire_n_est_pas_juge(self, vsdx):
        sh = [_p(1, 100, -100, "A"), _p(2, 900, -100, "B")]
        chemin = [{"x": 220, "y": -70}, {"x": 900, "y": -70}]
        assert self._importer_faux(vsdx, sh, [_c(10, 1, 2, customPath=chemin)]) \
            == [None]  # jamais posé : rien à juger


# ══════════════════════════════════════════════════════════════════════════
# _alignImportedShapes : les formes presque alignées le deviennent
# ══════════════════════════════════════════════════════════════════════════

ALIGNER = """([shapes, conns]) => { _alignImportedShapes(shapes, conns);
  return { shapes, conns }; }"""


class TestAlignementApresImport:
    def test_presque_a_la_verticale_les_centres_x_s_alignent(self, vsdx):
        r = vsdx.evaluate(ALIGNER, [
            [_p(1, 100, 0), _p(2, 112, 300)],
            [_c(9, 1, 2, userPts=[{"x": 1, "y": 1}], customPath=[{"x": 0, "y": 0}])]])
        a, b = r["shapes"]
        assert a["x"] == b["x"] == 106
        assert a["y"] == 0 and b["y"] == 300
        assert r["conns"][0]["userPts"] is None and r["conns"][0]["customPath"] is None

    def test_presque_a_l_horizontale_les_centres_y_s_alignent(self, vsdx):
        r = vsdx.evaluate(ALIGNER, [[_p(1, 0, 100), _p(2, 400, 90)], [_c(9, 1, 2)]])
        a, b = r["shapes"]
        assert a["y"] == b["y"] == 95 and (a["x"], b["x"]) == (0, 400)

    def test_un_vrai_decalage_n_est_pas_touche(self, vsdx):
        chemin = [{"x": 5, "y": 5}]
        r = vsdx.evaluate(ALIGNER, [[_p(1, 0, 0), _p(2, 400, 200)],
                                    [_c(9, 1, 2, userPts=chemin)]])
        a, b = r["shapes"]
        assert (a["x"], a["y"], b["x"], b["y"]) == (0, 0, 400, 200)
        assert r["conns"][0]["userPts"] == chemin

    def test_une_forme_tiree_par_deux_voisins_prend_la_moyenne(self, vsdx):
        r = vsdx.evaluate(ALIGNER, [
            [_p(1, 0, 100), _p(2, 400, 110), _p(3, 800, 100)],
            [_c(9, 1, 2), _c(10, 2, 3)]])
        assert [s["y"] for s in r["shapes"]] == [105, 105, 105]

    def test_une_extremite_absente_est_ignoree(self, vsdx):
        r = vsdx.evaluate(ALIGNER, [[_p(1, 0, 100)], [_c(9, 1, 77)]])
        assert r["shapes"][0]["y"] == 100


# ══════════════════════════════════════════════════════════════════════════
# reroutePostProcess : code mort ET inerte
# ══════════════════════════════════════════════════════════════════════════

class TestReroutePostProcessInerte:
    def test_aucun_appelant_dans_les_scripts(self):
        racine = os.path.join(RACINE, "static")
        appels = 0
        for dossier, _, fichiers in os.walk(racine):
            for f in fichiers:
                if f.endswith(".js"):
                    with open(os.path.join(dossier, f), encoding="utf-8") as fh:
                        appels += fh.read().count("reroutePostProcess(")
        assert appels == 1  # sa propre déclaration

    def test_orthogonal_pts_ne_rend_jamais_six_points(self, vsdx):
        n = vsdx.evaluate("""() => { let m = 0; const D = ['left','right','top','bottom'];
          for (const a of D) for (const b of D) for (const dx of [-300, 0, 300])
            for (const dy of [-300, 0, 300])
              m = Math.max(m, orthogonalPts({x:0,y:0,dir:a},{x:dx,y:dy,dir:b}).length);
          return m; }""")
        assert n < 6

    def test_une_fleche_qui_traverse_une_activite_n_est_pas_deviee(self, vsdx):
        c = vsdx.evaluate("""() => {
          const A = {id:1,type:'process',x:0,y:0,w:100,h:60},
                B = {id:2,type:'process',x:400,y:400,w:100,h:60},
                O = {id:3,type:'process',x:200,y:75,w:100,h:60};
          const c = {id:9,fromId:1,toId:2,routing:'orthogonal',
                     fromPortDir:'bottom',toPortDir:'top'};
          reroutePostProcess([A,B,O],[c]); return c; }""")
        assert "bendOffset" not in c


# ══════════════════════════════════════════════════════════════════════════
# _startDiamondPlacement : la fenêtre de placement des losanges
# ══════════════════════════════════════════════════════════════════════════

LOSANGES = [
    _p(1, 100, -130, "A"), _p(2, 600, -130, "B"),
    _p(5, 330, -130, "", typ="decision", w=60, h=60),
    _p(6, 900, 60, "", typ="decision", w=60, h=60),
]


def _placer(page, shapes, conns=None):
    _poser(page, shapes, conns or [])
    page.evaluate("""() => { window.__fini = 0; window.OPTIQ_I18N['editor.dp_progress'] = '{0}/{1}';
      _startDiamondPlacement(() => { window.__fini++; }); }""")


def _fermer(page):
    page.evaluate("""() => { const o = document.getElementById('diamond-place-overlay');
      if (o) o.remove(); delete window.OPTIQ_I18N['editor.dp_progress']; }""")


def _fenetre(page):
    return page.evaluate("""() => {
      const o = document.getElementById('diamond-place-overlay');
      if (!o) return null;
      const p = o.querySelector('#dp-prev');
      return { prog: o.querySelector('#dp-progress').textContent,
               valider: o.querySelector('#dp-valid').textContent.trim(),
               prec_op: p.style.opacity, prec_pe: p.style.pointerEvents,
               vb: o.querySelector('#dp-frame').getAttribute('viewBox'),
               fini: window.__fini }; }""")


class TestPlacementDesLosanges:
    def test_sans_losange_libre_on_termine_tout_de_suite(self, vsdx):
        _placer(vsdx, [_p(1, 100, -130), _p(5, 330, -130, typ="decision")],
                [_c(9, 1, 5)])
        try:
            assert _fenetre(vsdx) is None
            assert vsdx.evaluate("() => window.__fini") == 1
        finally:
            _fermer(vsdx)

    def test_une_erreur_de_la_suite_n_arrete_pas_l_editeur(self, vsdx):
        _poser(vsdx, [])
        vsdx.erreurs.clear()
        vsdx.evaluate("() => _startDiamondPlacement(() => { throw new Error('x'); })")
        assert not vsdx.erreurs

    def test_la_fenetre_montre_le_premier_des_losanges_libres(self, vsdx):
        _placer(vsdx, LOSANGES)
        try:
            f = _fenetre(vsdx)
            assert f["prog"] == "1/2" and f["fini"] == 0
            assert f["valider"] == "editor.dp_next"
            # Cadré sur le losange 5 (centre 360, -100), fenêtre 640 × 457.
            vx, vy, w, _h = (float(v) for v in f["vb"].split())
            assert (vx + w / 2, round(vy)) == (360, round(-100 - 640 * 400 / 560 / 2))
        finally:
            _fermer(vsdx)

    def test_precedent_est_inactif_sur_le_premier(self, vsdx):
        _placer(vsdx, LOSANGES)
        try:
            f = _fenetre(vsdx)
            assert (f["prec_op"], f["prec_pe"]) == ("0.4", "none")
        finally:
            _fermer(vsdx)

    def test_suivant_puis_precedent(self, vsdx):
        _placer(vsdx, LOSANGES)
        try:
            vsdx.click("#dp-valid")
            f = _fenetre(vsdx)
            assert f["prog"] == "2/2" and f["valider"] == "editor.dp_finish"
            assert (f["prec_op"], f["prec_pe"]) == ("1", "auto")
            vsdx.click("#dp-prev")
            assert _fenetre(vsdx)["prog"] == "1/2"
        finally:
            _fermer(vsdx)

    def test_terminer_ferme_et_appelle_la_suite_une_fois(self, vsdx):
        _placer(vsdx, LOSANGES)
        vsdx.click("#dp-valid")
        vsdx.click("#dp-valid")
        assert _fenetre(vsdx) is None
        assert vsdx.evaluate("() => window.__fini") == 1
        _fermer(vsdx)

    def test_garder_tout_termine_d_un_coup(self, vsdx):
        _placer(vsdx, LOSANGES)
        vsdx.click("#dp-skip")
        assert _fenetre(vsdx) is None
        assert vsdx.evaluate("() => window.__fini") == 1
        _fermer(vsdx)

    def test_un_losange_pose_sur_une_fleche_y_est_branche(self, vsdx):
        # Losange 5 posé pile sur la flèche A → B.
        _placer(vsdx, LOSANGES, [_c(9, 1, 2)])
        vsdx.click("#dp-skip")
        ext = vsdx.evaluate(
            "() => state.connections.flatMap(c => [c.fromId, c.toId])")
        assert 5 in ext
        assert 6 not in ext  # loin de toute flèche : reste libre
        _fermer(vsdx)

    def test_glisser_le_losange_le_deplace_dans_le_cadre(self, vsdx):
        _placer(vsdx, LOSANGES)
        try:
            avant = vsdx.evaluate("() => state.shapes.find(s => s.id === 5).x")
            box = vsdx.evaluate("""() => { const r = document.querySelector(
              '#dp-frame > g:last-child').getBoundingClientRect();
              return [r.left + r.width / 2, r.top + r.height / 2]; }""")
            vsdx.mouse.move(*box)
            vsdx.mouse.down()
            vsdx.mouse.move(box[0] + 40, box[1], steps=4)
            vsdx.mouse.up()
            apres = vsdx.evaluate("() => state.shapes.find(s => s.id === 5).x")
            assert apres > avant + 20
        finally:
            _fermer(vsdx)

    def test_le_glisse_ne_sort_pas_du_cadre(self, vsdx):
        _placer(vsdx, LOSANGES)
        try:
            box = vsdx.evaluate("""() => { const r = document.querySelector(
              '#dp-frame > g:last-child').getBoundingClientRect();
              return [r.left + r.width / 2, r.top + r.height / 2]; }""")
            vsdx.mouse.move(*box)
            vsdx.mouse.down()
            vsdx.mouse.move(box[0] - 2000, box[1] - 2000, steps=4)
            vsdx.mouse.up()
            d, vb = vsdx.evaluate("""() => [state.shapes.find(s => s.id === 5),
              document.getElementById('dp-frame').getAttribute('viewBox')]""")
            vx, vy, _, _ = (float(v) for v in vb.split())
            assert d["x"] >= vx - 0.01 and d["y"] >= vy - 0.01
        finally:
            _fermer(vsdx)

    def test_la_fleche_associee_est_soulignee(self, vsdx):
        _poser(vsdx, LOSANGES, [_c(9, 1, 2, label="oui")])
        vsdx.evaluate("""() => { state.shapes.find(s => s.id === 5)._seatConnId = 9;
          render(); window.OPTIQ_I18N['editor.dp_progress'] = '{0}/{1}';
          _startDiamondPlacement(() => {}); }""")
        try:
            r = vsdx.evaluate("""() => {
              const f = document.getElementById('dp-frame');
              return { halo: !!f.querySelector('polyline[stroke="#f4c430"]'),
                       etiquette: [...f.querySelectorAll('text')].map(t => t.textContent),
                       ambre: !!f.querySelector('rect[fill="#fff4cf"]') }; }""")
            assert r["halo"] and r["ambre"] and "oui" in r["etiquette"]
        finally:
            _fermer(vsdx)


# ══════════════════════════════════════════════════════════════════════════
# exportCartoPackage : on n'exporte pas une version périmée
# ══════════════════════════════════════════════════════════════════════════

class TestExportPaquet:
    def test_carto_modifiee_et_sauvegarde_ratee_on_n_exporte_pas(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130)])
        url = vsdx.url
        vsdx.evaluate("""async () => { window.__sj = saveJSON; saveJSON = async () => false;
          isDirty = true; try { await exportCartoPackage(); }
          finally { saveJSON = window.__sj; isDirty = false; } }""")
        assert _toast(vsdx) == "editor.toast.export_carto_needs_save"
        assert vsdx.url == url


# ══════════════════════════════════════════════════════════════════════════
# exportPDF : l'impression passe par une iframe de la page
# ══════════════════════════════════════════════════════════════════════════

class TestExportPDF:
    @pytest.fixture(autouse=True)
    def _defs(self, vsdx):
        # La page réelle porte ses marqueurs de flèche dans un <defs> du canevas.
        vsdx.evaluate("""() => { if (!canvas.querySelector('defs'))
          canvas.insertBefore(document.createElementNS('http://www.w3.org/2000/svg', 'defs'),
                              canvas.firstChild); }""")

    def _nettoyer(self, page):
        page.evaluate("() => { const f = document.getElementById('pdf-print-frame');"
                      " if (f) f.remove(); }")

    def test_carto_vide_rien_a_imprimer(self, vsdx):
        _poser(vsdx, [])
        vsdx.evaluate("() => exportPDF()")
        assert _toast(vsdx) == "editor.toast.no_shapes_export"
        assert vsdx.evaluate("() => document.getElementById('pdf-print-frame')") is None

    def test_le_document_imprime_contient_la_carto_en_image(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130, "Activité imprimée")])
        try:
            vsdx.evaluate("() => exportPDF()")
            f = vsdx.evaluate("""() => { const f = document.getElementById('pdf-print-frame');
              return { cache: f.style.visibility, doc: f.srcdoc }; }""")
            assert f["cache"] == "hidden"
            assert "size:A4 landscape" in f["doc"] and "<img" in f["doc"]
            assert "data:image/svg+xml" in f["doc"]
        finally:
            self._nettoyer(vsdx)

    def test_l_impression_part_et_le_toast_le_dit(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130)])
        try:
            vsdx.evaluate("() => exportPDF()")
            vsdx.wait_for_function(
                "() => document.getElementById('toast').textContent === 'editor.toast.pdf_done'",
                timeout=5000)
        finally:
            self._nettoyer(vsdx)

    def test_un_second_export_remplace_la_premiere_iframe(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130)])
        try:
            vsdx.evaluate("() => { exportPDF(); exportPDF(); }")
            assert vsdx.evaluate(
                "() => document.querySelectorAll('#pdf-print-frame').length") == 1
        finally:
            self._nettoyer(vsdx)


# ══════════════════════════════════════════════════════════════════════════
# bindBandProps : le panneau de propriétés d'une bande
# ══════════════════════════════════════════════════════════════════════════

CHAMPS_BANDE = """() => {
  for (const id of ['band-label','band-color','band-font-size','band-height',
                    'prop-delete-band','band-pastel-preview']) {
    const e = document.getElementById(id); if (e) e.remove();
  }
  const box = document.createElement('div'); box.id = '__bande';
  box.innerHTML = '<input id="band-label"><input id="band-color" type="color">' +
    '<input id="band-font-size" type="number"><input id="band-height" type="number">' +
    '<div id="band-pastel-preview"></div><button id="prop-delete-band"></button>';
  document.body.appendChild(box);
  bindBandProps();
  selectedBand = 1;
}"""

BANDES = [{"id": 1, "label": "Haut", "color": "#ff0000", "height": 200, "key": "k.haut",
           "bodyColor": "#fee"},
          {"id": 2, "label": "Bas", "color": "#0000ff", "height": 200}]


def _saisir(page, champ, valeur, evt="input"):
    page.evaluate("""([id, v, e]) => { const el = document.getElementById(id);
      el.value = v; el.dispatchEvent(new Event(e)); }""", [champ, valeur, evt])


def _bande1(page):
    return page.evaluate("() => state.bands.find(b => b.id === 1) || null")


class TestProprietesDeBande:
    @pytest.fixture(autouse=True)
    def _panneau(self, vsdx):
        _poser(vsdx, [_p(1, 100, -130)], bands=BANDES)
        vsdx.evaluate(CHAMPS_BANDE)
        yield
        vsdx.evaluate("() => { const b = document.getElementById('__bande');"
                      " if (b) b.remove(); selectedBand = null; }")

    def test_renommer_oublie_la_cle_de_traduction(self, vsdx):
        _saisir(vsdx, "band-label", "Direction")
        b = _bande1(vsdx)
        assert b["label"] == "Direction" and "key" not in b

    def test_la_couleur_repeint_les_activites_de_la_bande(self, vsdx):
        avant = vsdx.evaluate("() => state.shapes[0].color")
        _saisir(vsdx, "band-color", "#00aa00")
        b = _bande1(vsdx)
        assert b["color"] == "#00aa00" and "bodyColor" not in b
        assert vsdx.evaluate("() => state.shapes[0].color") != avant
        assert vsdx.evaluate(
            "() => document.getElementById('band-pastel-preview').style.background") != ""

    @pytest.mark.parametrize("saisie,attendu", [("3", 8), ("40", 24), ("15", 15), ("x", 11)])
    def test_la_taille_de_police_est_bornee(self, vsdx, saisie, attendu):
        _saisir(vsdx, "band-font-size", saisie)
        assert _bande1(vsdx)["fontSize"] == attendu

    @pytest.mark.parametrize("saisie,attendu", [("10", 60), ("320", 320), ("", 150)])
    def test_la_hauteur_a_un_minimum(self, vsdx, saisie, attendu):
        _saisir(vsdx, "band-height", saisie)
        assert _bande1(vsdx)["height"] == attendu

    def test_valider_le_champ_cree_une_etape_d_historique(self, vsdx):
        h = vsdx.evaluate("() => histIndex")
        _saisir(vsdx, "band-label", "Z")
        _saisir(vsdx, "band-label", "Z", evt="change")
        assert vsdx.evaluate("() => histIndex") == h + 1

    def test_sans_bande_selectionnee_rien_ne_change(self, vsdx):
        vsdx.evaluate("() => { selectedBand = null; }")
        _saisir(vsdx, "band-label", "Perdu")
        _saisir(vsdx, "band-color", "#123456")
        assert _bande1(vsdx)["label"] == "Haut"

    def test_supprimer_retire_la_bande_et_le_dit(self, vsdx):
        vsdx.evaluate("() => document.getElementById('prop-delete-band').click()")
        assert vsdx.evaluate("() => state.bands.map(b => b.id)") == [2]
        assert vsdx.evaluate("() => selectedBand") is None
        assert _toast(vsdx) == "editor.toast.band_deleted"

    def test_supprimer_sans_selection_ne_fait_rien(self, vsdx):
        vsdx.evaluate("() => { selectedBand = null; }")
        vsdx.evaluate("() => document.getElementById('prop-delete-band').click()")
        assert len(vsdx.evaluate("() => state.bands")) == 2


# ══════════════════════════════════════════════════════════════════════════
# initFolder : le menu « Fichier »
# ══════════════════════════════════════════════════════════════════════════

DOSSIER = """() => {
  const old = document.getElementById('file-folder-section'); if (old) old.remove();
  const t = document.getElementById('btn-folder-toggle'); if (t) t.remove();
  document.body.insertAdjacentHTML('beforeend',
    '<div id="file-folder-section" style="position:fixed;left:0;top:0;z-index:99999">' +
    '<button id="btn-folder-toggle">F</button>' +
    '<button class="folder-action-btn" id="__act">Act</button></div>' +
    '<button id="__dehors" style="position:fixed;left:200px;top:0;z-index:99999">dehors</button>');
  initFolder();
}"""


def _ouvert(page):
    return page.evaluate(
        "() => document.getElementById('file-folder-section').classList.contains('open')")


class TestMenuFichier:
    @pytest.fixture(autouse=True)
    def _menu(self, vsdx):
        vsdx.evaluate(DOSSIER)
        yield
        vsdx.evaluate("() => ['file-folder-section','__dehors'].forEach(i => {"
                      " const e = document.getElementById(i); if (e) e.remove(); })")

    def test_le_bouton_ouvre_puis_referme(self, vsdx):
        vsdx.click("#btn-folder-toggle")
        assert _ouvert(vsdx)
        vsdx.click("#btn-folder-toggle")
        assert not _ouvert(vsdx)

    def test_un_clic_ailleurs_referme(self, vsdx):
        vsdx.click("#btn-folder-toggle")
        vsdx.click("#__dehors")
        assert not _ouvert(vsdx)

    def test_une_action_referme_le_menu_apres_coup(self, vsdx):
        vsdx.click("#btn-folder-toggle")
        vsdx.click("#__act")
        assert _ouvert(vsdx)  # encore ouvert le temps du clic
        vsdx.wait_for_function(
            "() => !document.getElementById('file-folder-section').classList.contains('open')",
            timeout=2000)

    def test_sans_le_menu_dans_la_page_rien_ne_casse(self, vsdx):
        vsdx.evaluate("() => document.getElementById('file-folder-section').remove()")
        vsdx.erreurs.clear()
        vsdx.evaluate("() => initFolder()")
        assert not vsdx.erreurs
