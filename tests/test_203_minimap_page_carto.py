# tests/test_203_minimap_page_carto.py
"""
La mini map dans la page Carte, et la boîte de cadrage.

Deux demandes du 11/12/2026 :

  1. la mini map, jusque-là réservée à l'éditeur, doit paraître dans la page
     Carte — celle qui n'affiche que le visuel de la carto ;
  2. un glisser dans la mini map doit ENCADRER la zone à voir, au lieu de
     promener le regard.

⚠️ Le premier point renverse une décision ÉCRITE dans `renderMinimap` : « elle
reste absente du viewer, qui est une vignette posée dans la page Carte ».
C'était vrai quand le viewer faisait 34 % de la fenêtre ; depuis la refonte de
la page Carte il en occupe 66 %. Mais le même gabarit sert TOUJOURS de vraies
vignettes — l'aperçu avant/après d'une proposition, la pop-up de
prévisualisation d'une autre carto — et celles-là ne doivent rien recevoir.
C'est l'invariant le plus important de ce fichier.

⚠️ Les cas de GESTE exécutent le vrai `editor.js` dans Chromium : le symptôme
visé ne se voit qu'en cliquant. Ils SAUTENT là où Chromium n'est pas installé
(l'arbre d'image, où l'on ne veut pas embarquer un navigateur) ; les cas qui
lisent le gabarit et le catalogue, eux, tournent partout.
"""
import json
import os
import re

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(RACINE, "static", "optiqcarto")
GABARITS = os.path.join(RACINE, "Code", "routes", "templates")
VIEWER = os.path.join(GABARITS, "cartography_viewer.html")
ORIGINE = "http://optiqcarto.test"


def _lire(chemin):
    if not os.path.isfile(chemin):
        pytest.skip("absent de cet arbre : %s" % os.path.basename(chemin))
    with open(chemin, encoding="utf-8") as fh:
        return fh.read()


def _sans_commentaires_js(src):
    """⚠️ Un commentaire qui explique une règle en CITE forcément la forme :
    sans ce nettoyage, un contrôle s'attrape sur sa propre explication."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", src)


def _sans_commentaires_html(src):
    return re.sub(r"<!--.*?-->", "", src, flags=re.S)


# ══════════════════════════════════════════════════════════════════════════
# LE HARNAIS — Chromium, les vrais scripts, les vraies fonctions
# ══════════════════════════════════════════════════════════════════════════

def _scaffold(drapeaux):
    """Le scaffold de `test_173`, plus les drapeaux posés AVANT editor.js.

    ⚠️ `renderMinimap` lit les drapeaux à chaque appel, mais `_mini` est mis en
    cache : une fois la mini map construite, elle ne disparaît plus. Pour
    éprouver la GARDE il faut donc une page neuve par jeu de drapeaux."""
    poses = "\n".join("  window.%s = %s;" % (k, json.dumps(v))
                      for k, v in drapeaux.items())
    return """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/style.css">
<style>html,body{margin:0} #canvas{display:block} .hidden{display:none}</style>
</head><body>
<svg id="canvas" width="1200" height="800" xmlns="http://www.w3.org/2000/svg">
  <g id="root-group">
    <g id="g-bands"></g><g id="g-legend"></g><g id="g-groups"></g>
    <g id="g-connections"></g><g id="g-shapes"></g><g id="g-handles"></g>
    <g id="g-ui"></g><g id="g-overlay"></g><g id="g-lasso"></g>
  </g>
</svg>
<div id="status-zoom" class="hidden"></div>
<div id="toast"></div>
<input id="label-editor" class="hidden">
<div id="canvas-map-list" class="hidden"></div>
<div class="bands-tb-dropdown" style="display:block">
  <div class="bands-tb-list" id="bands-tb-list"></div>
</div>
<div id="bands-list"></div>
<div id="multiselect-badge" class="hidden"><span id="multiselect-count"></span></div>
<script>
  window.OPTIQ_I18N = {};
  window.OPTIQCARTO_USE_LIBAVOID = false;
__DRAPEAUX__
</script>
<script src="/color-utils.js"></script>
<script src="/geometry.js"></script>
<script src="/highlight-mode.js"></script>
<script src="/editor.js"></script>
</body></html>""".replace("__DRAPEAUX__", poses)


# ⚠️ Chaque forme doit tomber DANS une bande : sans bande, pas de couleur, et
# `renderShapes` tombe sur `darkenColor(undefined)`. Les bandes partent de
# y = -200 — ici -200..100 puis 100..400.
DECOR = """() => {
  state.bands = [
    { id: 'b1', label: 'Haut',   color: '#ff0000', height: 300 },
    { id: 'b2', label: 'Bas',    color: '#0000ff', height: 300 },
  ];
  state.shapes = [
    { id: 's1', type: 'process', label: 'A', x:  200, y: -150, w: 160, h: 80 },
    { id: 's2', type: 'process', label: 'B', x: 1400, y: -150, w: 160, h: 80 },
    { id: 's3', type: 'process', label: 'C', x:  200, y:  150, w: 160, h: 80 },
    { id: 's4', type: 'process', label: 'D', x: 1400, y:  150, w: 160, h: 80 },
  ];
  state.connections = [];
  state.showBands = true;
  state.bandWidth = 2000;
  state.shapes.forEach(updateShapeColor);
  render();
}"""

# Les bornes monde de la boîte en cours, lues AVANT la relâche (qui l'efface).
BORNES_DE_LA_BOITE = """() => {
  const b = _mini.boite;
  if (!b) return null;
  const a = _miniVersMonde(b.x, b.y), c = _miniVersMonde(b.x + b.w, b.y + b.h);
  return { minX: Math.min(a.wx, c.wx), minY: Math.min(a.wy, c.wy),
           maxX: Math.max(a.wx, c.wx), maxY: Math.max(a.wy, c.wy) };
}"""

BOITE = """() => {
  const el = _mini.boiteEl;
  return {
    vue: getComputedStyle(el).display !== 'none',
    x: +el.getAttribute('x'), y: +el.getAttribute('y'),
    w: +el.getAttribute('width'), h: +el.getAttribute('height'),
  };
}"""


@pytest.fixture(scope="module")
def navigateur():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:  # pragma: no cover
        pytest.skip("playwright absent — ce contrôle exécute du JavaScript")

    pw = sync_playwright().start()
    try:
        nav = pw.chromium.launch(args=["--no-sandbox", "--disable-gpu"])
    except Exception as exc:  # pragma: no cover
        pw.stop()
        pytest.skip("chromium indisponible (%s)" % str(exc)[:90])
    yield nav
    nav.close()
    pw.stop()


@pytest.fixture(scope="module")
def ouvrir(navigateur):
    """Fabrique de pages : une par jeu de drapeaux."""
    ouvertes = []

    def _ouvrir(**drapeaux):
        page = navigateur.new_page(viewport={"width": 1250, "height": 900})
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        corps = _scaffold(drapeaux)

        def servir(route):
            chemin = route.request.url.split(ORIGINE, 1)[-1].split("?")[0]
            if chemin in ("", "/", "/harness.html"):
                route.fulfill(status=200,
                              content_type="text/html; charset=utf-8", body=corps)
                return
            f = os.path.join(STATIC, chemin.lstrip("/"))
            if os.path.isfile(f):
                genre = "text/css" if f.endswith(".css") else "application/javascript"
                with open(f, "rb") as fh:
                    route.fulfill(status=200,
                                  content_type=genre + "; charset=utf-8",
                                  body=fh.read())
            else:
                route.fulfill(status=404, body="")

        page.route(ORIGINE + "/**", servir)
        page.goto(ORIGINE + "/harness.html", wait_until="load")
        erreurs.clear()          # init() bute sur les boutons que le scaffold n'a pas
        page.erreurs = erreurs
        ouvertes.append(page)
        return page

    yield _ouvrir
    for p in ouvertes:
        p.close()


@pytest.fixture(scope="module")
def mini(ouvrir):
    """Une mini map construite, décor posé — pour les cas de GESTE."""
    page = ouvrir(OPTIQCARTO_READONLY=False)
    page.evaluate(DECOR)
    page.evaluate("() => { fitView(); renderMinimap(); }")
    return page


def _zone(page):
    """La boîte écran du SVG de la mini map."""
    return page.evaluate(
        "() => { const r = _mini.svg.getBoundingClientRect();"
        " return { x: r.left, y: r.top, w: r.width, h: r.height }; }")


def _remettre(page):
    """Un cadrage de départ connu — les cas de geste partagent une page."""
    page.evaluate("() => { fitView(); renderMinimap(); }")


# ══════════════════════════════════════════════════════════════════════════
# GARDE-FOU DE VOLUME — le harnais lit-il vraiment l'éditeur ?
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ Sans lui, un scaffold cassé ferait passer tous les cas suivants au vert
# en n'exécutant rien du tout.

class TestLeHarnaisExecuteLaVraieMiniMap:
    def test_les_fonctions_de_la_mini_map_repondent(self, mini):
        presentes = mini.evaluate(
            "() => ['renderMinimap','_miniVersMonde','_poserBoite',"
            "'_retirerBoite','_cadrerSurBoite','fitView']"
            ".filter(n => typeof window[n] === 'function')")
        assert len(presentes) == 6, presentes

    def test_la_mini_map_est_construite_et_porte_sa_boite(self, mini):
        etat = mini.evaluate(
            "() => ({ map: !!document.getElementById('carto-minimap'),"
            " boite: !!document.getElementById('mini-boite'),"
            " cadre: !!document.getElementById('mini-frame') })")
        assert etat == {"map": True, "boite": True, "cadre": True}


# ══════════════════════════════════════════════════════════════════════════
# ① LA MINI MAP DANS LA PAGE CARTO
# ══════════════════════════════════════════════════════════════════════════

class TestQuiRecoitLaMiniMap:
    def test_l_editeur_la_garde(self, ouvrir):
        page = ouvrir(OPTIQCARTO_READONLY=False)
        page.evaluate(DECOR)
        page.evaluate("() => renderMinimap()")
        assert page.evaluate("() => !!document.getElementById('carto-minimap')")

    def test_la_page_Carto_la_recoit_quand_elle_la_DEMANDE(self, ouvrir):
        """Le viewer est en lecture seule et n'est pas en consultation : seul
        OPTIQCARTO_MINIMAP peut la lui ouvrir."""
        page = ouvrir(OPTIQCARTO_READONLY=True, OPTIQCARTO_MINIMAP=True)
        page.evaluate(DECOR)
        page.evaluate("() => renderMinimap()")
        assert page.evaluate("() => !!document.getElementById('carto-minimap')")

    def test_une_VIGNETTE_n_en_recoit_AUCUNE(self, ouvrir):
        """⚠️ L'invariant qui protège l'aperçu avant/après d'une proposition et
        la pop-up de prévisualisation : lecture seule sans demande explicite,
        pas de mini map. Un plan n'aurait rien à y piloter, et il couvrirait la
        vignette."""
        page = ouvrir(OPTIQCARTO_READONLY=True)
        page.evaluate(DECOR)
        page.evaluate("() => renderMinimap()")
        assert page.evaluate("() => !document.getElementById('carto-minimap')")

    def test_la_consultation_la_garde_elle_aussi(self, ouvrir):
        """Un palier `user` ouvre l'éditeur en lecture seule : il consulte, donc
        il se déplace — la mini map lui reste."""
        page = ouvrir(OPTIQCARTO_READONLY=True, OPTIQCARTO_CONSULTATION=True)
        page.evaluate(DECOR)
        page.evaluate("() => renderMinimap()")
        assert page.evaluate("() => !!document.getElementById('carto-minimap')")


class TestLaPageDitSiElleVeutUnPlan:
    def test_le_gabarit_pose_le_drapeau_et_son_defaut_est_FAUX(self):
        """⚠️ Le défaut décide pour l'aperçu d'une proposition, qui ne passe
        rien : sans `default(false)`, Jinja rendrait `Undefined` et la vignette
        porterait un plan."""
        html = _sans_commentaires_html(_lire(VIEWER))
        ligne = [l for l in html.splitlines() if "OPTIQCARTO_MINIMAP" in l]
        assert len(ligne) == 1, ligne
        assert "minimap|default(false)|tojson" in ligne[0].replace(" ", ""), ligne[0]

    def test_la_route_du_viewer_la_DEMANDE(self, auth_client):
        r = auth_client.get("/cartography/viewer")
        assert r.status_code == 200
        assert b"window.OPTIQCARTO_MINIMAP       = true;" in r.data

    def test_la_PREVISUALISATION_d_une_autre_carto_ne_la_demande_pas(
            self, auth_client, app):
        """`?entity_id=` est la pop-up d'aperçu de la page Carte : une
        vignette."""
        from Code.models.models import Entity
        with app.app_context():
            e = Entity.query.first()
            assert e is not None, "aucune entité dans le décor"
            eid = e.id
        r = auth_client.get("/cartography/viewer?entity_id=%d" % eid)
        assert r.status_code == 200
        assert b"window.OPTIQCARTO_MINIMAP       = false;" in r.data


class TestOuElleSePose:
    def test_le_viewer_la_pose_au_coin_bas_GAUCHE(self):
        """⚠️ La page Carte pose SES deux boutons (aide, recadrer) au coin
        bas-droit, HORS de l'iframe : une iframe ne s'empile pas au-dessus de ce
        que sa page parente lui pose dessus, donc la mini map y serait
        recouverte."""
        css = _lire(VIEWER).split("<style>", 1)[1].split("</style>", 1)[0]
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        regle = re.search(r"#carto-minimap\s*\{([^}]*)\}", css)
        assert regle, "le viewer ne repositionne pas la mini map"
        corps = regle.group(1)
        assert "left:" in corps and "right: auto" in corps, corps
        assert "bottom:" in corps, corps

    def test_la_regle_PARTAGEE_n_est_pas_touchee(self):
        """Elle sert l'éditeur, où la pastille de zoom occupe ce coin — et elle
        est recopiée dans le dépôt OptiqCarto. `test_49` la tient déjà ; on
        vérifie ici qu'on ne l'a pas déplacée pour les besoins du viewer."""
        css = _lire(os.path.join(STATIC, "style.css"))
        regle = re.search(r"#carto-minimap\s*\{([^}]*)\}", css)
        assert regle, "#carto-minimap introuvable dans la feuille partagée"
        assert "right: var(--corner-gap)" in regle.group(1)
        assert "zoom-pill-h" in regle.group(1)


# ══════════════════════════════════════════════════════════════════════════
# ② LA BOÎTE DE CADRAGE
# ══════════════════════════════════════════════════════════════════════════

class TestUnClicRecentreToujours:
    def test_le_clic_recentre_sur_le_point_vise(self, mini):
        _remettre(mini)
        z = _zone(mini)
        cx, cy = z["x"] + z["w"] * 0.25, z["y"] + z["h"] * 0.25
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(cx, cy)
        mini.mouse.down()
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert (apres["x"], apres["y"]) != (avant["x"], avant["y"]), \
            "le clic n'a pas recentré"
        # Le zoom ne bouge PAS : recentrer n'est pas cadrer.
        assert abs(apres["scale"] - avant["scale"]) < 1e-9

    def test_un_geste_SOUS_le_seuil_reste_un_clic(self, mini):
        """⚠️ Sans seuil, le moindre tremblement de souris ferait une boîte de
        trois pixels — donc un zoom absurde là où l'on voulait recentrer."""
        _remettre(mini)
        z = _zone(mini)
        cx, cy = z["x"] + z["w"] / 2, z["y"] + z["h"] / 2
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(cx, cy)
        mini.mouse.down()
        mini.mouse.move(cx + 3, cy + 2)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert boite["vue"] is False, "une boîte a été dessinée sous le seuil"
        assert abs(apres["scale"] - avant["scale"]) < 1e-9, "le zoom a bougé"

    def test_le_recentrage_se_joue_a_la_RELACHE(self, mini):
        """⚠️ Il se jouait au CLIC : la carto sautait sous le pointeur avant
        chaque encadrement. On ne sait qu'à la fin si le geste était un clic."""
        _remettre(mini)
        z = _zone(mini)
        cx, cy = z["x"] + z["w"] * 0.3, z["y"] + z["h"] * 0.3
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(cx, cy)
        mini.mouse.down()
        pendant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.up()
        assert pendant == avant, "la vue a bougé dès le clic"


class TestUnGlisserEncadre:
    def test_le_glisser_dessine_la_boite(self, mini):
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.25, z["y"] + z["h"] * 0.25
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 60, y0 + 40)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["vue"] is True, "aucune boîte dessinée"
        assert boite["w"] > 50 and boite["h"] > 30, boite

    def test_le_glisser_ne_bouge_PAS_la_vue_en_chemin(self, mini):
        """La vue se recadre à la relâche, une fois pour toutes : la promener
        pendant qu'on encadre rendrait l'encadrement illisible."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.2, z["y"] + z["h"] * 0.2
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 70, y0 + 50)
        pendant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.up()
        assert pendant == avant, "la vue a bougé pendant le glisser"

    def test_la_relache_RECADRE_sur_la_boite(self, mini):
        """Encadrer une petite zone rapproche : c'est tout l'objet du geste."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.35, z["y"] + z["h"] * 0.35
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 30, y0 + 22)
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert apres["scale"] > avant["scale"] * 1.5, (avant, apres)

    def test_la_boite_se_retire_a_la_relache(self, mini):
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.3, z["y"] + z["h"] * 0.3
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 50, y0 + 35)
        mini.mouse.up()
        boite = mini.evaluate(BOITE)
        assert boite["vue"] is False, "la boîte est restée à l'écran"
        assert mini.evaluate("() => _mini.boite === null")

    def test_la_boite_est_BORNEE_a_la_mini_map(self, mini):
        """⚠️ Le glisser se poursuit sur la FENÊTRE : sans borne, la boîte sort
        de la mini map et on ne voit plus ce qu'on encadre."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.5, z["y"] + z["h"] * 0.5
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 600, y0 + 600)      # loin dehors
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["x"] >= -0.01 and boite["y"] >= -0.01, boite
        assert boite["x"] + boite["w"] <= z["w"] + 0.01, (boite, z)
        assert boite["y"] + boite["h"] <= z["h"] + 0.01, (boite, z)

    def test_un_glisser_vers_le_HAUT_GAUCHE_encadre_pareil(self, mini):
        """Les bornes sont ordonnées : on tire dans le sens qu'on veut."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.7, z["y"] + z["h"] * 0.7
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 - 50, y0 - 35)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["w"] > 40 and boite["h"] > 25, boite


class TestLeCadrageEstCELUIDeFitView:
    def test_le_geste_rend_EXACTEMENT_fitView_sur_les_memes_bornes(self, mini):
        """⚠️ `fitView` sait cadrer sur des bornes, et il porte quatre
        garde-fous payés un par un — plancher de zoom, plafond à 2, canevas pas
        encore posé, bornes non finies. Refaire ce calcul ici, ce serait les
        refaire tous et en oublier un. On vérifie donc l'ÉGALITÉ : deux chemins
        indépendants, le même résultat."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.3, z["y"] + z["h"] * 0.3
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 55, y0 + 38)
        bornes = mini.evaluate(BORNES_DE_LA_BOITE)
        mini.mouse.up()
        par_le_geste = mini.evaluate("() => cartoViewport.get()")

        assert bornes is not None, "aucune boîte au moment de la lecture"
        _remettre(mini)
        mini.evaluate("(b) => fitView(b)", bornes)
        en_direct = mini.evaluate("() => cartoViewport.get()")

        for cle in ("x", "y", "scale"):
            assert abs(par_le_geste[cle] - en_direct[cle]) < 0.01, \
                (cle, par_le_geste, en_direct)

    def test_une_boite_minuscule_ne_depasse_pas_le_plafond_de_zoom(self, mini):
        """Le plafond vient de fitView (2). Sans lui, une boîte de six pixels
        donnerait un zoom qui ne montre plus rien."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.5, z["y"] + z["h"] * 0.5
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 7, y0 + 7)
        mini.mouse.up()
        assert mini.evaluate("() => cartoViewport.get().scale") <= 2.0

    def test_le_cadrage_reste_fini_et_positif(self, mini):
        """Le piège déjà payé : un zoom nul ou non fini rend la carto invisible
        ET empoisonne tout ce qui se calcule à partir de lui, sans lever."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = z["x"] + z["w"] * 0.4, z["y"] + z["h"] * 0.4
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 45, y0 + 2)        # boîte très plate
        mini.mouse.up()
        v = mini.evaluate("() => cartoViewport.get()")
        assert v["scale"] > 0, v
        assert all(isinstance(v[k], (int, float)) for k in ("x", "y", "scale")), v
        assert mini.evaluate(
            "() => Number.isFinite(vpX) && Number.isFinite(vpY)"
            " && Number.isFinite(vpScale)")


class TestCeQuiNeDoitPasAvoirChange:
    def test_les_poignees_de_coin_zooment_TOUJOURS(self, mini):
        """Elles zooment autour du centre de la vue — une autre intention que
        la boîte, et un geste que la boîte ne remplace pas."""
        _remettre(mini)
        pose = mini.evaluate(
            "() => { const h = _mini.handles.find(x => x.dataset.c === 'se');"
            " const r = h.getBoundingClientRect();"
            " return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }")
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(pose["x"], pose["y"])
        mini.mouse.down()
        mini.mouse.move(pose["x"] - 30, pose["y"] - 20)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert boite["vue"] is False, "une poignée a dessiné une boîte"
        assert abs(apres["scale"] - avant["scale"]) > 1e-6, (avant, apres)

    def test_aucune_erreur_de_console_sur_tout_le_parcours(self, mini):
        assert mini.erreurs == [], mini.erreurs


# ══════════════════════════════════════════════════════════════════════════
# L'INFO-BULLE — elle dit le geste, dans les deux langues
# ══════════════════════════════════════════════════════════════════════════

class TestLInfoBulleDitLeGeste:
    def test_elle_est_un_element_title_et_non_un_attribut(self):
        """⚠️ SVG porte son info-bulle par un élément `<title>` ENFANT ; un
        attribut `title` sur un `<svg>` n'est pas ce qu'il est sur un élément
        HTML. C'est aussi ce qui nomme la mini map pour un lecteur d'écran."""
        js = _sans_commentaires_js(_lire(os.path.join(STATIC, "editor.js")))
        debut = js.index("function _buildMinimap")
        corps = js[debut:js.index("\n}", debut)]
        assert "<title>${_L('editor.minimap_nav')}</title>" in corps, \
            "l'info-bulle n'est pas un élément <title>"
        assert "title=\"${_L('editor.minimap_nav')}\"" not in corps

    def test_le_libelle_existe_dans_les_DEUX_langues(self):
        from Code.translations import TRANSLATIONS
        for langue in ("fr", "en"):
            v = TRANSLATIONS[langue].get("editor.minimap_nav")
            assert v, langue
            assert len(v) > 20, (langue, v)
        assert TRANSLATIONS["fr"]["editor.minimap_nav"] != \
            TRANSLATIONS["en"]["editor.minimap_nav"]

    def test_le_libelle_dit_le_NOUVEAU_geste(self):
        """⚠️ Il annonçait « glissez le cadre pour vous déplacer » : un libellé
        qui décrit un geste retiré envoie chercher ce qui n'existe plus."""
        from Code.translations import TRANSLATIONS
        fr = TRANSLATIONS["fr"]["editor.minimap_nav"].lower()
        en = TRANSLATIONS["en"]["editor.minimap_nav"].lower()
        assert "recentrer" in fr and "encadrer" in fr, fr
        assert "recentre" in en and "box" in en, en
        assert "pour vous déplacer" not in fr, fr
        assert "to pan" not in en, en
