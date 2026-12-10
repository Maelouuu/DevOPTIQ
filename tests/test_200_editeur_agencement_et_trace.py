# tests/test_200_editeur_agencement_et_trace.py
"""
L'éditeur carto, EXÉCUTÉ (suite) : l'agencement automatique, le polissage des
tracés, les losanges et les panneaux.

⚠️ Mesuré le 09/12/2026 par la couverture de précision de Chromium sur
test_173/174/188/189/195/199 : 45 fonctions nommées d'`editor.js` n'avaient
JAMAIS été exécutées. Le bloc le plus lourd est celui du bouton « Agencement
auto » du panneau de contrôle : `_computeAutoArrange` (et le canal des flèches
retour), `_reconstructClassicPolish`, `_orthogonalizeStaircase`,
`_separateLanes`, `_straightenAlignedConnectors`, `_realignBundles`,
`_alignDiamondsOnFlow`, `_seatDecorativeDiamonds`, `_insertDiamondOnArrow` —
toute la chaîne que l'import VSDX enclenche aussi.

`optiqarrange.js` n'est pas dans le scaffold de test_173 (la page réelle le
charge, cf. cartography_editor.html) : le premier cas l'ajoute à la page.

Même harnais que test_173 (vrais scripts servis depuis une origine virtuelle).
Chaque cas repose son propre décor : la page est partagée par le module.
"""
import pytest

from test_173_editeur_carto_execute import editeur, ORIGINE  # noqa: F401
from test_199_editeur_gestes_souris import _poser, _p, _c, _toast, _hist


def _arrange(page):
    """Charge optiqarrange.js une fois (la page réelle l'a, le scaffold non)."""
    if not page.evaluate("() => typeof OptiqArrange !== 'undefined'"):
        page.add_script_tag(url=ORIGINE + "/optiqarrange.js")
        page.wait_for_function("() => typeof OptiqArrange !== 'undefined'")


def _co(page, cid):
    return page.evaluate("(i) => state.connections.find(c => c.id === i)", cid)


def _forme(page, i):
    return page.evaluate("(i) => state.shapes.find(s => s.id === i)", i)


def _bande(page, i):
    return page.evaluate(
        "(i) => { const s = state.shapes.find(s => s.id === i);"
        " return (getBandForY(s.y + s.h / 2) || {}).label; }", i)


def _orthogonal(pts):
    return all(abs(a["x"] - b["x"]) < 0.01 or abs(a["y"] - b["y"]) < 0.01
               for a, b in zip(pts, pts[1:]))


# ══════════════════════════════════════════════════════════════════════════
# _computeAutoArrange : le bouton « Agencement auto »
# ══════════════════════════════════════════════════════════════════════════

# A → B → C dans la bande Haut, D dans Bas, et une flèche RETOUR C → A.
FLUX = [
    _p(1, 900, -130, "A"), _p(2, 100, -130, "B"), _p(3, 500, -130, "C"),
    _p(4, 300, 60, "D"),
]
FLECHES = [_c(10, 1, 2), _c(11, 2, 3), _c(12, 3, 1), _c(13, 2, 4)]


class TestAgencementAuto:
    def test_sans_optiqarrange_annonce_l_indisponibilite(self, editeur):
        _poser(editeur, [_p(1, 100, -130)])
        editeur.evaluate("() => { window.__oa = window.OptiqArrange;"
                         " window.OptiqArrange = undefined; }")
        try:
            avant = _forme(editeur, 1)
            editeur.evaluate("() => _computeAutoArrange()")
            assert _toast(editeur) == "editor.arrange_unavailable"
            assert _forme(editeur, 1)["x"] == avant["x"]
        finally:
            editeur.evaluate("() => { window.OptiqArrange = window.__oa; }")

    def test_carto_vide_ne_touche_rien(self, editeur):
        _arrange(editeur)
        _poser(editeur, [])
        h = _hist(editeur)
        editeur.evaluate("() => _computeAutoArrange()")
        assert _toast(editeur) == "editor.toast.no_shapes_check"
        assert _hist(editeur) == h

    def test_le_flux_avant_se_lit_de_gauche_a_droite(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        a, b, c = (_forme(editeur, i)["x"] for i in (1, 2, 3))
        assert a < b < c, (a, b, c)
        assert _toast(editeur) == "editor.arrange_done"

    def test_chaque_forme_reste_dans_sa_bande(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        assert [_bande(editeur, i) for i in (1, 2, 3, 4)] == \
            ["Haut", "Haut", "Haut", "Bas"]

    def test_la_fleche_avant_part_a_droite_et_arrive_a_gauche(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        c = _co(editeur, 11)
        assert (c["fromPortDir"], c["toPortDir"]) == ("right", "left")

    def test_la_fleche_retour_passe_par_un_canal_au_dessus_de_la_carto(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        c = _co(editeur, 12)
        assert (c["fromPortDir"], c["toPortDir"]) == ("top", "top")
        assert c["fromPortT"] == c["toPortT"] == 0.5
        assert len(c["userPts"]) == 2
        # 1re bande à y = -200, canal 30 px plus haut.
        assert all(p["y"] <= -230 for p in c["userPts"])

    def test_deux_retours_qui_se_recouvrent_prennent_deux_canaux(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES + [_c(14, 3, 2)])
        editeur.evaluate("() => _computeAutoArrange()")
        y1 = _co(editeur, 12)["userPts"][0]["y"]
        y2 = _co(editeur, 14)["userPts"][0]["y"]
        assert abs(y1 - y2) == 18

    def test_les_traces_manuels_sont_jetes(self, editeur):
        _arrange(editeur)
        fl = [dict(f) for f in FLECHES]
        fl[1].update(customPath=[{"x": 0, "y": 0}, {"x": 9, "y": 9}],
                     bendOffset=40, fromPortT=0.2)
        _poser(editeur, FLUX, fl)
        editeur.evaluate("() => _computeAutoArrange()")
        c = _co(editeur, 11)
        assert c.get("customPath") is None and c.get("bendOffset") is None
        assert c.get("fromPortT") is None

    def test_les_marques_internes_ne_restent_pas_dans_l_etat(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        assert editeur.evaluate(
            "() => state.connections.some(c => '_back' in c || '_span' in c)") is False

    def test_l_agencement_s_annule_d_un_coup(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => _computeAutoArrange()")
        editeur.evaluate("() => undo()")
        assert _forme(editeur, 1)["x"] == 900

    def test_le_bouton_du_panneau_de_controle_lance_l_agencement(self, editeur):
        _arrange(editeur)
        _poser(editeur, FLUX, FLECHES)
        editeur.evaluate("() => { document.getElementById('_carto-check-panel')?.remove();"
                         " runCartoCheck(); }")
        btn = editeur.locator("#_ccp-arrange")
        btn.hover()
        assert "0.2" in btn.evaluate("b => b.style.background")
        editeur.mouse.move(5, 5)
        assert "0.1" in btn.evaluate("b => b.style.background")
        btn.click()
        assert editeur.evaluate("() => !document.getElementById('_carto-check-panel')")
        assert _toast(editeur) == "editor.arrange_done"
        assert _forme(editeur, 1)["x"] < _forme(editeur, 2)["x"]

    def test_le_survol_du_bouton_corriger_l_eclaire(self, editeur):
        # Deux formes au même nom : une correction proposée → bouton « Corriger ».
        _poser(editeur, [_p(1, 100, -130, "X"), _p(2, 400, -130, "X")])
        editeur.evaluate("() => { document.getElementById('_carto-check-panel')?.remove();"
                         " runCartoCheck(); }")
        btn = editeur.locator("#_ccp-fix")
        btn.hover()
        assert "0.3" in btn.evaluate("b => b.style.background")
        editeur.mouse.move(5, 5)
        assert "0.18" in btn.evaluate("b => b.style.background")
        editeur.evaluate("() => document.getElementById('_carto-check-panel')?.remove()")


# ══════════════════════════════════════════════════════════════════════════
# _orthogonalizeStaircase : un escalier quasi droit devient droit
# ══════════════════════════════════════════════════════════════════════════

ORTHO = "(pts) => _orthogonalizeStaircase(pts)"


class TestOrthogonaliser:
    def test_un_seul_point_est_rendu_tel_quel(self, editeur):
        assert editeur.evaluate(ORTHO, [{"x": 3, "y": 4}]) == [{"x": 3, "y": 4}]

    def test_la_copie_ne_partage_pas_les_points(self, editeur):
        assert editeur.evaluate(
            "() => { const p = [{x: 1, y: 2}]; return _orthogonalizeStaircase(p)[0] !== p[0]; }")

    def test_un_biais_horizontal_prend_le_y_du_depart(self, editeur):
        out = editeur.evaluate(ORTHO, [{"x": 0, "y": 10}, {"x": 200, "y": 14}])
        assert out == [{"x": 0, "y": 10}, {"x": 200, "y": 10}]

    def test_un_biais_vertical_prend_le_x_du_depart(self, editeur):
        out = editeur.evaluate(ORTHO, [{"x": 50, "y": 0}, {"x": 53, "y": 300}])
        assert out == [{"x": 50, "y": 0}, {"x": 50, "y": 300}]

    def test_le_coude_garde_sa_position_et_chaque_segment_devient_droit(self, editeur):
        pts = [{"x": 0, "y": 0}, {"x": 100, "y": 3},
               {"x": 104, "y": 200}, {"x": 300, "y": 205}]
        out = editeur.evaluate(ORTHO, pts)
        assert _orthogonal(out)
        assert out[0] == {"x": 0, "y": 0} and out[-1] == {"x": 300, "y": 205}
        # Le coude intérieur [1]–[2] : vertical, X médian des deux (100, 104).
        assert out[1]["x"] == out[2]["x"] == 102

    def test_la_classe_de_l_arrivee_prend_la_coordonnee_d_arrivee(self, editeur):
        pts = [{"x": 0, "y": 0}, {"x": 0, "y": 100},
               {"x": 200, "y": 104}]
        out = editeur.evaluate(ORTHO, pts)
        assert out[1]["y"] == out[2]["y"] == 104


# ══════════════════════════════════════════════════════════════════════════
# _straightenAlignedConnectors : flèche droite entre formes désalignées
# ══════════════════════════════════════════════════════════════════════════

REDRESSER = "() => { render(); _straightenAlignedConnectors(); return state.connections; }"


class TestRedresserLesFlechesAlignees:
    def test_verticale_alignee_part_du_bas_et_arrive_en_haut(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 110, 100, "B")],
               [_c(10, 1, 2, userPts=[{"x": 160, "y": 0}])])
        c = editeur.evaluate(REDRESSER)[0]
        assert (c["fromPortDir"], c["toPortDir"]) == ("bottom", "top")
        assert c["userPts"] is None
        # Même X absolu des deux côtés : milieu du recouvrement [110, 220].
        assert abs((100 + c["fromPortT"] * 120) - 165) < 0.01
        assert abs((110 + c["toPortT"] * 120) - 165) < 0.01

    def test_verticale_vers_le_haut_inverse_les_ports(self, editeur):
        _poser(editeur, [_p(1, 110, 100, "A"), _p(2, 100, -180, "B")], [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        assert (c["fromPortDir"], c["toPortDir"]) == ("top", "bottom")

    def test_horizontale_alignee_part_a_droite(self, editeur):
        _poser(editeur, [_p(1, 100, -150, "A"), _p(2, 500, -140, "B")], [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        assert (c["fromPortDir"], c["toPortDir"]) == ("right", "left")
        assert abs((-150 + c["fromPortT"] * 60) - (-140 + c["toPortT"] * 60)) < 0.01

    def test_horizontale_vers_la_gauche(self, editeur):
        _poser(editeur, [_p(1, 500, -140, "A"), _p(2, 100, -150, "B")], [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        assert (c["fromPortDir"], c["toPortDir"]) == ("left", "right")

    def test_trop_courte_reste_telle_quelle(self, editeur):
        # Centres à 90 px l'un de l'autre : sous le seuil de 120.
        _poser(editeur, [_p(1, 100, -150, "A", w=60), _p(2, 190, -140, "B", w=60)],
               [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        assert "fromPortDir" not in c

    def test_verticale_trop_courte_reste_telle_quelle(self, editeur):
        _poser(editeur, [_p(1, 100, -150, "A"), _p(2, 105, -50, "B")], [_c(10, 1, 2)])
        assert "fromPortDir" not in editeur.evaluate(REDRESSER)[0]

    def test_formes_qui_ne_se_recouvrent_pas_gardent_leur_coude(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 200, 100, "B")], [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        assert "fromPortDir" not in c

    def test_horizontales_qui_ne_se_recouvrent_pas(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 500, -100, "B")], [_c(10, 1, 2)])
        assert "fromPortDir" not in editeur.evaluate(REDRESSER)[0]

    def test_une_forme_tierce_au_milieu_bloque_la_droite(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 100, 120, "B"),
                         _p(3, 70, -40, "Mur", w=180)], [_c(10, 1, 2)])
        assert "fromPortDir" not in editeur.evaluate(REDRESSER)[0]

    def test_une_forme_tierce_au_milieu_bloque_l_horizontale(self, editeur):
        _poser(editeur, [_p(1, 100, -150, "A"), _p(2, 600, -150, "B"),
                         _p(3, 350, -180, "Mur", h=120)], [_c(10, 1, 2)])
        assert "fromPortDir" not in editeur.evaluate(REDRESSER)[0]

    def test_une_forme_tierce_sur_le_cote_laisse_une_voie_libre(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 100, 120, "B"),
                         _p(3, 40, -40, "Mur", w=100)], [_c(10, 1, 2)])
        c = editeur.evaluate(REDRESSER)[0]
        x = 100 + c["fromPortT"] * 120
        assert x > 150, x   # au-delà du mur (40..140) + sa marge de 10

    def test_deux_droites_paralleles_prennent_deux_voies(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A"), _p(2, 100, 120, "B")],
               [_c(10, 1, 2), _c(11, 2, 1)])
        cs = editeur.evaluate(REDRESSER)
        x1 = 100 + cs[0]["fromPortT"] * 120
        x2 = 100 + cs[1]["fromPortT"] * 120
        assert abs(x1 - x2) >= 16

    def test_deux_horizontales_paralleles_prennent_deux_voies(self, editeur):
        _poser(editeur, [_p(1, 100, -170, "A", h=100), _p(2, 600, -170, "B", h=100)],
               [_c(10, 1, 2), _c(11, 2, 1)])
        cs = editeur.evaluate(REDRESSER)
        assert abs(cs[0]["fromPortT"] - cs[1]["fromPortT"]) * 100 >= 16

    def test_fleche_vers_une_forme_absente_est_ignoree(self, editeur):
        _poser(editeur, [_p(1, 100, -180, "A")], [_c(10, 1, 99)])
        assert "fromPortDir" not in editeur.evaluate(
            "() => { _straightenAlignedConnectors(); return state.connections[0]; }")


# ══════════════════════════════════════════════════════════════════════════
# _separateLanes : deux flèches superposées sur la même ligne
# ══════════════════════════════════════════════════════════════════════════

class TestSeparerLesVoies:
    def _deux_superposees(self, editeur, **extra):
        # Deux flèches A→B et C→D dont le segment horizontal du milieu passe à
        # la même hauteur (y = 40), toutes deux à tracé manuel.
        shapes = [_p(1, 0, -180, "A"), _p(2, 700, 120, "B"),
                  _p(3, 40, -180, "C", w=60), _p(4, 740, 120, "D", w=60)]
        u1 = [{"x": 60, "y": 40}, {"x": 760, "y": 40}]
        u2 = [{"x": 70, "y": 40}, {"x": 770, "y": 40}]
        cs = [_c(10, 1, 2, routing="orthogonal", userPts=u1,
                 fromPortDir="bottom", toPortDir="top", **extra),
              _c(11, 3, 4, routing="orthogonal", userPts=u2,
                 fromPortDir="bottom", toPortDir="top", **extra)]
        _poser(editeur, shapes, cs, routing="orthogonal")

    def _ys(self, editeur):
        return editeur.evaluate(
            "() => state.connections.map(c => (c.userPts || [])"
            ".filter((p, i, a) => i > 0 && Math.abs(a[i-1].y - p.y) < 0.5).map(p => p.y))")

    def test_deux_segments_superposes_sont_ecartes(self, editeur):
        self._deux_superposees(editeur)
        editeur.evaluate("() => { render(); _separateLanes(); }")
        ys = editeur.evaluate("() => state.connections.map(c => c.userPts[0].y)")
        assert abs(ys[0] - ys[1]) >= 15, ys

    def test_un_tronc_de_fourche_reste_superpose(self, editeur):
        self._deux_superposees(editeur, bundleId="f1", trunkFrom=3)
        editeur.evaluate("() => { render(); _separateLanes(); }")
        ys = editeur.evaluate("() => state.connections.map(c => c.userPts[0].y)")
        assert ys[0] == ys[1] == 40

    def test_sans_trace_manuel_rien_ne_bouge(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B")],
               [_c(10, 1, 2, routing="orthogonal"), _c(11, 1, 2, routing="orthogonal")],
               routing="orthogonal")
        assert editeur.evaluate(
            "() => { render(); _separateLanes(); return state.connections.map(c => c.userPts || null); }"
        ) == [None, None]


# ══════════════════════════════════════════════════════════════════════════
# _realignBundles : le tronc commun d'une fourche
# ══════════════════════════════════════════════════════════════════════════

RECOLLER = "(cs) => { state.connections = cs; return _realignBundles(); }"


def _fourche(bid, t1, t2, depth_key, depth=1):
    return [
        {"id": 1, "bundleId": bid, depth_key: depth, "userPts": t1},
        {"id": 2, "bundleId": bid, depth_key: depth, "userPts": t2},
    ]


class TestRecollerLesFourches:
    def test_le_tronc_de_depart_est_recolle_sur_le_premier(self, editeur):
        cs = _fourche("f1", [{"x": 10, "y": 10}, {"x": 50, "y": 50}],
                      [{"x": 12, "y": 14}, {"x": 90, "y": 90}], "trunkFrom")
        assert editeur.evaluate(RECOLLER, cs) == 1
        u = editeur.evaluate("() => state.connections[1].userPts")
        assert u == [{"x": 10, "y": 10}, {"x": 90, "y": 90}]

    def test_le_tronc_d_arrivee_se_lit_par_la_fin(self, editeur):
        cs = _fourche("t1", [{"x": 0, "y": 0}, {"x": 50, "y": 50}],
                      [{"x": 9, "y": 9}, {"x": 52, "y": 47}], "trunkTo")
        assert editeur.evaluate(RECOLLER, cs) == 1
        u = editeur.evaluate("() => state.connections[1].userPts")
        assert u == [{"x": 9, "y": 9}, {"x": 50, "y": 50}]

    def test_un_tronc_deja_colle_ne_compte_pas(self, editeur):
        cs = _fourche("f1", [{"x": 10, "y": 10}], [{"x": 10, "y": 10}], "trunkFrom")
        assert editeur.evaluate(RECOLLER, cs) == 0

    def test_profondeur_nulle_ne_touche_rien(self, editeur):
        cs = _fourche("f1", [{"x": 10, "y": 10}], [{"x": 40, "y": 40}], "trunkFrom", 0)
        assert editeur.evaluate(RECOLLER, cs) == 0

    def test_une_fleche_seule_n_est_pas_une_fourche(self, editeur):
        cs = [{"id": 1, "bundleId": "f1", "trunkFrom": 2, "userPts": [{"x": 1, "y": 1}]},
              {"id": 2, "bundleId": "f2", "trunkFrom": 2, "userPts": [{"x": 5, "y": 5}]},
              {"id": 3, "bundleId": "f3", "trunkFrom": 2}]
        assert editeur.evaluate(RECOLLER, cs) == 0


# ══════════════════════════════════════════════════════════════════════════
# Losanges : dans le flux, décoratifs, posés à la main
# ══════════════════════════════════════════════════════════════════════════

def _losange(i, x, y, **kw):
    return _p(i, x, y, "?", typ="decision", w=60, h=60, **kw)


class TestLosanges:
    def test_un_losange_du_flux_se_recentre_sur_ses_fleches(self, editeur):
        # A (centre y -120) → losange décalé de 20 px vers le bas : la flèche
        # arrive par un segment horizontal à y = -120, qui impose le Y.
        _poser(editeur, [_p(1, 0, -150, "A"), _losange(2, 300, -130)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        n = editeur.evaluate("() => { render(); return _alignDiamondsOnFlow(); }")
        d = _forme(editeur, 2)
        assert n == 1
        assert d["y"] + 30 == -120, d

    def test_un_losange_deja_centre_ne_bouge_pas(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _losange(2, 300, -150), _p(3, 600, -150, "B")],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left"),
                _c(11, 2, 3, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        assert editeur.evaluate("() => { render(); return _alignDiamondsOnFlow(); }") == 0

    def test_un_losange_isole_n_est_pas_aligne(self, editeur):
        _poser(editeur, [_losange(2, 300, -137)])
        assert editeur.evaluate("() => _alignDiamondsOnFlow()") == 0
        assert _forme(editeur, 2)["y"] == -137

    def _decor_decoratif(self, editeur, **kw):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 270, -100, **kw)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        editeur.evaluate("() => { render(); _seatDecorativeDiamonds(); }")
        return _forme(editeur, 3)

    def test_un_losange_decoratif_proche_est_repose_sur_sa_fleche(self, editeur):
        d = self._decor_decoratif(editeur)
        assert d["y"] + 30 == -120
        assert d["_seatConnId"] == 10

    def test_un_losange_decoratif_loin_de_tout_reste_en_place(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 270, 80)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        editeur.evaluate("() => { render(); _seatDecorativeDiamonds(); }")
        d = _forme(editeur, 3)
        assert d["y"] == 80 and "_seatConnId" not in d

    def test_le_rattachement_de_l_import_l_emporte_sur_la_proximite(self, editeur):
        d = self._decor_decoratif(editeur, seatConnId=10, seatFrac=0.25)
        # Posé au quart du tracé FINAL (horizontal), pas au plus proche (x≈300).
        pts = _co(editeur, 10)["_computedOrthopts"]
        quart = pts[0]["x"] + 0.25 * (pts[-1]["x"] - pts[0]["x"])
        assert abs(d["x"] + 30 - quart) <= 1 and d["y"] + 30 == -120

    def test_le_trace_visio_d_origine_sert_au_rattachement(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 270, 60)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left",
                   customPath=[{"x": 60, "y": 90}, {"x": 660, "y": 90}])],
               routing="orthogonal")
        editeur.evaluate("() => { render(); _seatDecorativeDiamonds(); }")
        d = _forme(editeur, 3)
        assert d["_seatConnId"] == 10 and d["y"] + 30 == -120

    def test_poser_un_losange_sur_une_fleche_la_coupe_en_deux(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 300, -145)],
               [_c(10, 1, 2, label="oui", routing="orthogonal",
                   fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        ok = editeur.evaluate(
            "() => { render(); return _snapDiamondToArrow(state.shapes.find(s => s.id === 3)); }")
        assert ok is True
        cs = editeur.evaluate("() => state.connections.map(c => [c.fromId, c.toId, c.label])")
        assert cs == [[1, 3, ""], [3, 2, "oui"]]
        d = _forme(editeur, 3)
        assert d["y"] + 30 == -120 and d["x"] + 30 == 330

    def test_la_branche_part_vers_la_suite_et_l_entree_vient_de_l_amont(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 300, -145)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        editeur.evaluate(
            "() => { render(); _snapDiamondToArrow(state.shapes.find(s => s.id === 3)); }")
        assert _co(editeur, 10)["toPortDir"] == "left"
        assert _co(editeur, 1000)["fromPortDir"] == "right"

    def test_couper_une_fleche_coudee_repartit_ses_coudes(self, editeur):
        _poser(editeur, [_p(1, 0, -180, "A"), _p(2, 600, 100, "B"),
                         _losange(3, 270, -10)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left",
                   userPts=[{"x": 300, "y": -150}, {"x": 300, "y": 130}])],
               routing="orthogonal")
        assert editeur.evaluate(
            "() => { render(); return _snapDiamondToArrow(state.shapes.find(s => s.id === 3)); }")
        amont, aval = _co(editeur, 10), _co(editeur, 1000)
        assert amont["toPortDir"] == "top" and aval["fromPortDir"] == "bottom"
        assert amont["userPts"] and aval["userPts"]

    def test_un_losange_a_plus_de_14_px_du_trait_n_est_pas_pose(self, editeur):
        # Centre à 22 px du trait (y -98 contre -120) : au-delà de SNAP_LOSANGE.
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B"),
                         _losange(3, 300, -128)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        assert editeur.evaluate(
            "() => { render(); return _snapDiamondToArrow(state.shapes.find(s => s.id === 3)); }"
        ) is False
        assert editeur.evaluate("() => state.connections.length") == 1
        assert _forme(editeur, 3)["y"] == -128

    def test_un_losange_deja_dans_le_flux_n_est_pas_recoupe(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _losange(3, 300, -150)],
               [_c(10, 1, 3, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        assert editeur.evaluate(
            "() => { render(); return _snapDiamondToArrow(state.shapes.find(s => s.id === 3)); }"
        ) is False
        assert editeur.evaluate("() => state.connections.length") == 1

    def test_insertion_sans_trace_calcule_refusee(self, editeur):
        assert editeur.evaluate(
            "() => _insertDiamondOnArrow({type: 'decision'}, {_computedOrthopts: null}, {seg: 0})"
        ) is False
        assert editeur.evaluate(
            "() => _insertDiamondOnArrow({type: 'decision'},"
            " {_computedOrthopts: [{x:0,y:0},{x:9,y:0}]}, {})") is False


# ══════════════════════════════════════════════════════════════════════════
# _reconstructClassicPolish : la chaîne complète de l'import
# ══════════════════════════════════════════════════════════════════════════

class TestPolissage:
    def test_un_escalier_visio_devient_orthogonal(self, editeur):
        _poser(editeur, [_p(1, 0, -180, "A"), _p(2, 600, 100, "B")],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left",
                   userPts=[{"x": 300, "y": -150}, {"x": 306, "y": 130}])],
               routing="orthogonal")
        editeur.evaluate("() => { render(); _reconstructClassicPolish(); }")
        c = _co(editeur, 10)
        assert _orthogonal(c["_computedOrthopts"])

    def test_le_polissage_pose_les_labels_et_cale_le_curseur(self, editeur):
        editeur.evaluate(
            "() => { const s = document.createElement('input'); s.type = 'range';"
            " s.id = 'label-pos-slider'; s.style.display = 'none';"
            " document.body.appendChild(s); }")
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B")],
               [_c(10, 1, 2, label="flux", routing="orthogonal",
                   fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        editeur.evaluate("() => { state._labelPos = 0.37; render(); _reconstructClassicPolish(); }")
        assert _co(editeur, 10)["labelOffset"] is not None
        assert editeur.evaluate("() => document.getElementById('label-pos-slider').value") == "37"

    def test_le_polissage_recentre_le_losange_du_flux(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _losange(2, 300, -130)],
               [_c(10, 1, 2, routing="orthogonal", fromPortDir="right", toPortDir="left")],
               routing="orthogonal")
        editeur.evaluate("() => { render(); _reconstructClassicPolish(); }")
        assert _forme(editeur, 2)["y"] + 30 == -120


# ══════════════════════════════════════════════════════════════════════════
# Curseur des labels, et deux aides de tracé
# ══════════════════════════════════════════════════════════════════════════

class TestLabelsLeLongDesFleches:
    def _decor(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 600, -150, "B")],
               [_c(10, 1, 2, label="flux", routing="orthogonal",
                   fromPortDir="right", toPortDir="left"),
                _c(11, 2, 1, label="  ", routing="orthogonal")],
               routing="orthogonal")
        editeur.evaluate("() => render()")

    def test_t_zero_pose_le_label_cote_source(self, editeur):
        self._decor(editeur)
        editeur.evaluate("() => setLabelsAlongArrows(0)")
        x0 = _co(editeur, 10)["labelOffset"]["x"]
        editeur.evaluate("() => setLabelsAlongArrows(1)")
        x1 = _co(editeur, 10)["labelOffset"]["x"]
        assert 120 < x0 < x1 < 600

    def test_la_position_est_memorisee_dans_l_etat(self, editeur):
        self._decor(editeur)
        editeur.evaluate("() => setLabelsAlongArrows(0.6)")
        assert editeur.evaluate("() => state._labelPos") == 0.6

    def test_un_label_vide_n_est_pas_place(self, editeur):
        self._decor(editeur)
        editeur.evaluate("() => setLabelsAlongArrows(0.5)")
        assert _co(editeur, 11).get("labelOffset") is None

    def test_le_label_est_horizontal_sur_un_segment_horizontal(self, editeur):
        self._decor(editeur)
        editeur.evaluate("() => setLabelsAlongArrows(0.5)")
        assert _co(editeur, 10)["labelOffset"]["a"] == 0

    def test_sans_trace_calcule_le_label_est_retire(self, editeur):
        self._decor(editeur)
        assert editeur.evaluate(
            "() => { const c = state.connections[0]; c.labelOffset = {x: 1, y: 1};"
            " c._computedOrthopts = null; state.connections = [c];"
            " setLabelsAlongArrows(0.5); return 'labelOffset' in c; }") is False

    def test_le_curseur_suit_l_etat(self, editeur):
        editeur.evaluate(
            "() => { if (!document.getElementById('label-pos-slider')) {"
            " const s = document.createElement('input'); s.type = 'range';"
            " s.id = 'label-pos-slider'; document.body.appendChild(s); } }")
        editeur.evaluate("() => { state._labelPos = 0.42; _syncLabelSlider(); }")
        assert editeur.evaluate("() => document.getElementById('label-pos-slider').value") == "42"

    def test_le_curseur_ne_bouge_pas_sans_position(self, editeur):
        editeur.evaluate("() => { const s = document.getElementById('label-pos-slider');"
                         " if (s) s.value = 11; }")
        editeur.evaluate("() => { state._labelPos = null; _syncLabelSlider(); }")
        assert editeur.evaluate("() => document.getElementById('label-pos-slider').value") == "11"


class TestAidesDeTrace:
    SEG = {"pa": {"x": 0, "y": 0}, "pb": {"x": 200, "y": 0}}

    def test_label_sur_le_segment(self, editeur):
        assert editeur.evaluate("(s) => _labelOnSeg({label: 'x', labelOffset: {x: 100, y: 20}}, s)",
                                self.SEG) is True

    def test_label_loin_du_segment(self, editeur):
        assert editeur.evaluate("(s) => _labelOnSeg({label: 'x', labelOffset: {x: 100, y: 60}}, s)",
                                self.SEG) is False

    def test_sans_label_ou_sans_position(self, editeur):
        assert editeur.evaluate("(s) => _labelOnSeg({label: ' ', labelOffset: {x: 0, y: 0}}, s)",
                                self.SEG) is False
        assert editeur.evaluate("(s) => _labelOnSeg({label: 'x'}, s)", self.SEG) is False

    def test_le_detour_horizontal_evite_le_cote_encombre(self, editeur):
        _poser(editeur, [_p(1, 100, -100, "Dessous", h=40)])
        # Segment horizontal y = -110 entre x 0 et 400 ; la forme est en dessous.
        assert editeur.evaluate("() => _chooseDetourDir(true, -110, 0, 400, 30)") == -1
        _poser(editeur, [_p(1, 100, -180, "Dessus", h=40)])
        assert editeur.evaluate("() => _chooseDetourDir(true, -110, 0, 400, 30)") == 1

    def test_le_detour_vertical_evite_le_cote_encombre(self, editeur):
        _poser(editeur, [_p(1, 210, -150, "Droite", w=40)])
        assert editeur.evaluate("() => _chooseDetourDir(false, 200, -200, 0, 30)") == -1
        _poser(editeur, [_p(1, 150, -150, "Gauche", w=40)])
        assert editeur.evaluate("() => _chooseDetourDir(false, 200, -200, 0, 30)") == 1

    def test_a_egalite_le_detour_part_en_haut(self, editeur):
        _poser(editeur, [])
        assert editeur.evaluate("() => _chooseDetourDir(true, 0, 0, 100, 30)") == -1


# ══════════════════════════════════════════════════════════════════════════
# animateLayout, panneaux latéraux
# ══════════════════════════════════════════════════════════════════════════

class TestAnimationEtPanneaux:
    def test_l_animation_arrive_exactement_sur_la_cible(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A")])
        h = _hist(editeur)
        editeur.evaluate(
            "() => animateLayout([{shape: state.shapes[0], tx: 333, ty: -120}], 60)")
        editeur.wait_for_function("() => state.shapes[0].x === 333", timeout=3000)
        assert _forme(editeur, 1)["y"] == -120
        editeur.wait_for_function("(h) => histIndex === h + 1", arg=h, timeout=3000)

    def test_l_animation_passe_par_des_positions_intermediaires(self, editeur):
        _poser(editeur, [_p(1, 0, -150, "A")])
        vus = editeur.evaluate("""() => new Promise(ok => {
          const s = state.shapes[0], xs = new Set();
          animateLayout([{shape: s, tx: 400, ty: -150}], 300);
          const t = setInterval(() => { xs.add(Math.round(s.x));
            if (s.x === 400) { clearInterval(t); ok([...xs]); } }, 10);
        })""")
        assert any(0 < x < 400 for x in vus), vus

    def _panneaux(self, editeur):
        editeur.evaluate("""() => {
          for (const id of ['left-panel', 'properties', 'canvas-wrap',
                            'btn-left-panel-open', 'btn-right-panel-open']) {
            if (!document.getElementById(id)) {
              const d = document.createElement('div'); d.id = id;
              document.body.appendChild(d);
            }
          }
        }""")

    def test_fermer_le_panneau_gauche_le_replie(self, editeur):
        self._panneaux(editeur)
        editeur.evaluate("() => setLeftPanelOpen(false)")
        assert editeur.evaluate(
            "() => [leftPanelOpen, document.getElementById('left-panel').classList.contains('collapsed'),"
            " document.getElementById('canvas-wrap').classList.contains('left-collapsed'),"
            " document.getElementById('btn-left-panel-open').classList.contains('active')]"
        ) == [False, True, True, False]

    def test_ouvrir_le_panneau_gauche_le_deplie(self, editeur):
        self._panneaux(editeur)
        editeur.evaluate("() => { setLeftPanelOpen(false); setLeftPanelOpen(true); }")
        assert editeur.evaluate(
            "() => [leftPanelOpen, document.getElementById('left-panel').classList.contains('collapsed'),"
            " document.getElementById('btn-left-panel-open').classList.contains('active')]"
        ) == [True, False, True]

    def test_tout_ouvrir_ouvre_les_deux_panneaux(self, editeur):
        self._panneaux(editeur)
        editeur.evaluate("() => { setLeftPanelOpen(false); setPropsOpen(false);"
                         " openAllPanels(); _updatePanelBtn(); }")
        assert editeur.evaluate("() => [leftPanelOpen, propsOpen]") == [True, True]
        editeur.evaluate("() => setPropsOpen(false)")


# ══════════════════════════════════════════════════════════════════════════
# Messages de la page parente : mode Connexions, zoom avec halo
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ postMessage est asynchrone : on rend la main un tour avant de lire.

POSTER = "(m) => new Promise(ok => { window.postMessage(m, '*'); setTimeout(ok, 40); })"


def _poster(page, msg):
    page.evaluate(POSTER, msg)


def _defs(page):
    """La page réelle porte un <defs> dans le SVG (cartography_editor.html) ;
    le scaffold de test_173 non. Sans lui, hachures et filtre de halo n'ont
    nulle part où se poser."""
    page.evaluate("() => { if (!canvas.querySelector('defs')) canvas.insertBefore("
                  "document.createElementNS('http://www.w3.org/2000/svg', 'defs'),"
                  " canvas.firstChild); }")


def _couleurs(page):
    return page.evaluate(
        "() => ({ formes: state.shapes.map(s => [s.color, s.strokeColor || null]),"
        " bandes: state.bands.map(b => b.color),"
        " fleches: state.connections.map(c => c.color) })")


class TestModeConnexions:
    def _decor(self, editeur, ext=False):
        _defs(editeur)
        _poster(editeur, {"type": "connexion-reset"})
        _poser(editeur, [_p(1, 0, -150, "A"), _p(2, 300, -150, "B"),
                         _p(3, 600, -150, "C", **({"subtype": "extco"} if ext else {}))],
               [_c(10, 1, 2, color="#123456")])

    def test_la_forme_trouvee_passe_en_bleu_l_origine_en_vert_le_reste_s_eteint(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [2], "originShapeIds": [1]})
        c = _couleurs(editeur)
        assert c["formes"] == [["#22c55e", "#15803d"], ["#3b82f6", "#1d4ed8"],
                               ["#e2e8f0", "#cbd5e1"]]
        assert set(c["bandes"]) == {"#e2e8f0"} and c["fleches"] == ["#e2e8f0"]
        _poster(editeur, {"type": "connexion-reset"})

    def test_la_forme_designee_est_tracee_plus_epais(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [2], "originShapeIds": []})
        assert editeur.evaluate("() => _cxActive") is True
        _poster(editeur, {"type": "connexion-reset"})

    def test_reinitialiser_rend_les_couleurs_d_origine(self, editeur):
        self._decor(editeur)
        avant = _couleurs(editeur)
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [2], "originShapeIds": [1]})
        _poster(editeur, {"type": "connexion-reset"})
        assert _couleurs(editeur) == avant
        assert editeur.evaluate(
            "() => [...state.shapes, ...state.bands, ...state.connections]"
            ".some(o => '_cxOrig' in o)") is False

    def test_deux_surlignages_de_suite_ne_perdent_pas_la_couleur_d_origine(self, editeur):
        self._decor(editeur)
        avant = _couleurs(editeur)
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [2], "originShapeIds": [1]})
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [3], "originShapeIds": []})
        assert _couleurs(editeur)["formes"][2] == ["#3b82f6", "#1d4ed8"]
        _poster(editeur, {"type": "connexion-reset"})
        assert _couleurs(editeur) == avant

    def test_quitter_le_mode_rend_les_couleurs(self, editeur):
        self._decor(editeur)
        avant = _couleurs(editeur)
        _poster(editeur, {"type": "connexion-mode", "active": True})
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [1], "originShapeIds": []})
        _poster(editeur, {"type": "connexion-mode", "active": False})
        assert _couleurs(editeur) == avant
        assert editeur.evaluate("() => _cxActive") is False

    def test_une_extco_designee_prend_la_hachure_forte(self, editeur):
        self._decor(editeur, ext=True)
        _poster(editeur, {"type": "connexion-highlight",
                          "matchedShapeIds": [3], "originShapeIds": []})
        fill = editeur.evaluate(
            "() => document.querySelector('[data-id=\"3\"] rect[data-shape-fill]')"
            "?.getAttribute('fill')")
        assert fill == "url(#hatch_f_3b82f6)"
        assert editeur.evaluate(
            "() => document.querySelector('#hatch_f_3b82f6 rect').getAttribute('fill')") == "#ffffff"
        _poster(editeur, {"type": "connexion-reset"})

    def test_une_extco_hors_mode_garde_la_hachure_pastel(self, editeur):
        self._decor(editeur, ext=True)
        fill = editeur.evaluate(
            "() => document.querySelector('[data-id=\"3\"] rect[data-shape-fill]')"
            "?.getAttribute('fill')")
        assert fill == "url(#hatch_22c55e)"
        assert editeur.evaluate(
            "() => document.querySelector('#hatch_22c55e line').getAttribute('stroke-width')"
        ) == "3.5"

    def test_la_hachure_n_est_definie_qu_une_fois(self, editeur):
        _defs(editeur)
        ids = editeur.evaluate(
            "() => [ensureHatchPattern('#abcdef'), ensureHatchPattern('#abcdef'),"
            " document.querySelectorAll('#hatch_abcdef').length]")
        assert ids == ["hatch_abcdef", "hatch_abcdef", 1]

    def test_un_message_sans_objet_est_ignore(self, editeur):
        self._decor(editeur)
        avant = _couleurs(editeur)
        _poster(editeur, "connexion-highlight")
        assert _couleurs(editeur) == avant


class TestZoomSurUneActivite:
    def _decor(self, editeur):
        _defs(editeur)
        _poser(editeur, [_p(1, 0, -150, "Préparer la commande"),
                         _p(2, 400, 50, "Livrer")])
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "§aucune§"})

    def _halos(self, editeur):
        return editeur.evaluate(
            "() => [...document.querySelectorAll('#g-shapes > ellipse')]"
            ".map(e => [+e.getAttribute('cx'), +e.getAttribute('cy')])")

    def test_le_nom_exact_pose_le_halo_sur_la_forme(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "  LIVRER "})
        assert editeur.evaluate("() => _haloShapeId") == 2
        assert self._halos(editeur) == [[460, 80], [460, 80]]
        assert editeur.evaluate("() => !!document.getElementById('_halo-glow-filter')")

    def test_la_vue_est_centree_sur_la_forme(self, editeur):
        self._decor(editeur)
        editeur.evaluate("() => { vpScale = 0.3; applyViewport(); }")
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "Livrer"})
        v = editeur.evaluate("() => ({ s: vpScale, x: vpX, y: vpY,"
                             " w: canvas.getBoundingClientRect().width,"
                             " h: canvas.getBoundingClientRect().height })")
        assert v["s"] == 0.6
        assert abs(v["x"] + 460 * 0.6 - v["w"] / 2) < 0.01
        assert abs(v["y"] + 80 * 0.6 - v["h"] / 2) < 0.01

    def test_un_nom_partiel_trouve_la_forme(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "commande"})
        assert editeur.evaluate("() => _haloShapeId") == 1

    def test_un_nom_inconnu_retire_le_halo(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "Livrer"})
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "Rien du tout"})
        assert editeur.evaluate("() => _haloShapeId") is None
        editeur.evaluate("() => render()")
        assert self._halos(editeur) == []

    def test_un_nom_vide_ne_change_rien(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "Livrer"})
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "   "})
        assert editeur.evaluate("() => _haloShapeId") == 2
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "§aucune§"})

    def test_le_filtre_de_flou_n_est_cree_qu_une_fois(self, editeur):
        self._decor(editeur)
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "Livrer"})
        editeur.evaluate("() => { render(); render(); }")
        assert editeur.evaluate(
            "() => document.querySelectorAll('#_halo-glow-filter').length") == 1
        _poster(editeur, {"type": "zoom-to-activity", "activityName": "§aucune§"})


class TestConsultationVerrouilleLesProprietes:
    def test_les_champs_du_panneau_sont_desactives(self, editeur):
        editeur.evaluate("""() => {
          document.getElementById('properties')?.remove();
          const p = document.createElement('div'); p.id = 'properties';
          p.innerHTML = '<input id="_v1"><textarea id="_v2"></textarea>'
                      + '<select id="_v3"></select><button id="_v4">x</button>';
          document.body.appendChild(p);
          _verrouillerProprietes();
        }""")
        etat = editeur.evaluate(
            "() => ['_v1','_v2','_v3','_v4'].map(i => [document.getElementById(i).disabled,"
            " document.getElementById(i).getAttribute('aria-disabled')])")
        assert etat == [[True, "true"], [True, "true"], [True, "true"], [False, None]]
        editeur.evaluate("() => document.getElementById('properties').remove()")

    def test_sans_panneau_rien_ne_leve(self, editeur):
        editeur.erreurs.clear()
        editeur.evaluate("() => { const p = document.getElementById('properties');"
                         " if (p) p.remove(); _verrouillerProprietes(); }")
        assert not editeur.erreurs


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__, "-q"])
