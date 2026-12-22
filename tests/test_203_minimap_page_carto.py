# tests/test_203_minimap_page_carto.py
"""
La mini map dans la page Carte, et la boîte de cadrage.

Deux demandes du 11/12/2026 :

  1. la mini map, jusque-là réservée à l'éditeur, doit paraître dans la page
     Carte — celle qui n'affiche que le visuel de la carto ;
  2. un glisser dans la mini map doit ENCADRER la zone à voir, au lieu de
     promener le regard.

Puis, le 14/12/2026, le PARTAGE des deux gestes : dans le rectangle du cadre
un glisser le DÉPLACE (promener le regard), à côté il encadre comme ci-dessus.
Les deux cohabitent sans modificateur — c'est la POSITION du pointeur qui
tranche, et le curseur le dit avant qu'on clique.

⚠️ Plusieurs cas de `TestUnGlisserEncadre` visaient en fraction du SVG, et
toutes ces fractions tombent DANS le cadre au cadrage de départ (mesuré : le
cadre y fait 179 × 129 pour un SVG de 200 × 144 — seuls les coins sont dehors).
Ils sont réécrits sur un départ hors du cadre : ce qu'ils gardent — la boîte,
le recadrage, les bornes, le sens du tirage — reste vrai, mais à CÔTÉ du cadre.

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


def _cadre(page):
    """Le rectangle du cadre, dans le repère du SVG."""
    return page.evaluate(
        "() => { const f = document.getElementById('mini-frame');"
        " const n = (a) => parseFloat(f.getAttribute(a)) || 0;"
        " return { x: n('x'), y: n('y'), w: n('width'), h: n('height') }; }")


def _point(page, dedans):
    """Un point ÉCRAN sûrement dans le cadre, ou sûrement dehors.

    ⚠️ Il ÉCHOUE plutôt que de rendre un point douteux : viser en fraction du
    SVG, c'est ce qui a fait croire que des cas d'encadrement encadraient
    encore alors qu'ils déplaçaient le cadre."""
    z, c = _zone(page), _cadre(page)
    marge = 6.0
    if dedans:
        assert c["w"] > 3 * marge and c["h"] > 3 * marge, \
            "décor : le cadre est trop petit pour y viser (%s)" % c
        return (z["x"] + c["x"] + c["w"] / 2, z["y"] + c["y"] + c["h"] / 2)
    for px, py in ((3, 3), (z["w"] - 3, 3), (3, z["h"] - 3), (z["w"] - 3, z["h"] - 3),
                   (z["w"] / 2, 3), (3, z["h"] / 2)):
        if not (c["x"] - marge <= px <= c["x"] + c["w"] + marge
                and c["y"] - marge <= py <= c["y"] + c["h"] + marge):
            return (z["x"] + px, z["y"] + py)
    raise AssertionError(
        "décor : le cadre couvre tout le plan, aucun point n'est dehors (%s)" % c)


def _curseur(page):
    return page.evaluate("() => _mini.svg.style.cursor")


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
    def test_le_viewer_la_pose_au_coin_haut_DROIT(self):
        """⚠️⚠️ RENVERSEMENT du 11/12, et il est demande. Elle etait au coin
        bas-GAUCHE parce que la page Carte pose SES deux boutons (aide,
        recadrer) au coin bas-droit, HORS de l'iframe — et une iframe ne
        s'empile pas au-dessus de ce que sa page parente lui pose dessus.

        Mais le prototype pose le bouton des actions au coin BAS-GAUCHE, et
        il la recouvrait de 159 px (mesure du 22/12). Les quatre coins se
        repartissent donc : le dock en bas a gauche, les deux gestes en bas
        a droite, la mini map en haut a droite.
        ⚠️ Le haut-GAUCHE reste libre : la cellule d'identite y flotte."""
        css = _lire(VIEWER).split("<style>", 1)[1].split("</style>", 1)[0]
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        regle = re.search(r"#carto-minimap\s*\{([^}]*)\}", css)
        assert regle, "le viewer ne repositionne pas la mini map"
        corps = regle.group(1)
        assert "right:" in corps and "left: auto" in corps, corps
        assert "top:" in corps and "bottom: auto" in corps, corps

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


class TestGlisserHORSDuCadreEncadre:
    """⚠️ RÉÉCRITE le 14/12 : ces cas visaient en fraction du SVG, et ces
    fractions tombent DANS le cadre — elles déplacent le regard depuis le
    partage des deux gestes. Ce qu'ils gardent est intact, le départ change."""

    def test_le_glisser_dessine_la_boite(self, mini):
        _remettre(mini)
        x0, y0 = _point(mini, dedans=False)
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
        x0, y0 = _point(mini, dedans=False)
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
        x0, y0 = _point(mini, dedans=False)
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 30, y0 + 22)
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert apres["scale"] > avant["scale"] * 1.5, (avant, apres)

    def test_la_boite_se_retire_a_la_relache(self, mini):
        _remettre(mini)
        x0, y0 = _point(mini, dedans=False)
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
        x0, y0 = _point(mini, dedans=False)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 600, y0 + 600)      # loin dehors
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["x"] >= -0.01 and boite["y"] >= -0.01, boite
        assert boite["x"] + boite["w"] <= z["w"] + 0.01, (boite, z)
        assert boite["y"] + boite["h"] <= z["h"] + 0.01, (boite, z)

    def test_on_tire_dans_LE_SENS_QU_ON_VEUT(self, mini):
        """Les bornes sont ordonnées : le coin de départ peut être
        n'importe lequel des quatre."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=False)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 50, y0 + 35)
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
        x0, y0 = _point(mini, dedans=False)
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

    def test_le_libelle_dit_LES_DEUX_glissers(self):
        """⚠️ RÉÉCRIT le 14/12. Il interdisait « glissez le cadre pour vous
        déplacer » — au nom d'un geste alors RETIRÉ. Le geste est revenu, en
        partage avec l'encadrement : un cas qui affirme une règle remplacée ne
        garde plus rien. Ce qu'il garde désormais : les deux glissers sont
        nommés, parce que c'est leur distinction qui ne se devine pas."""
        from Code.translations import TRANSLATIONS
        fr = TRANSLATIONS["fr"]["editor.minimap_nav"].lower()
        en = TRANSLATIONS["en"]["editor.minimap_nav"].lower()
        assert "recentrer" in fr and "recentre" in en, (fr, en)
        # le glisser qui DÉPLACE
        assert "déplacer" in fr, fr
        assert "pan" in en, en
        # le glisser qui ENCADRE
        assert "boîte" in fr or "cadrer" in fr, fr
        assert "box" in en, en


# ══════════════════════════════════════════════════════════════════════════
# ③ LE PARTAGE DES DEUX GESTES — dedans on déplace, dehors on encadre
# ══════════════════════════════════════════════════════════════════════════
# La mini map porte les deux sans modificateur : c'est la POSITION du pointeur
# au mousedown qui tranche. Ces cas font les gestes POUR DE VRAI — un geste ne
# se diagnostique qu'en le faisant.

class TestGlisserLeCADRELeDeplace:
    def test_le_cadre_suit_le_pointeur_au_PIXEL(self, mini):
        """La garantie du geste : on saisit le cadre, il va où va la main.
        Mesuré à l'écran sur la vraie carto : écart 0,00 px dans les deux mini
        maps."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        avant = _cadre(mini)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + 24 * i / 6, y0 + 14 * i / 6)
        mini.mouse.up()
        apres = _cadre(mini)
        assert abs(apres["x"] - avant["x"] - 24) < 1.2, (avant, apres)
        assert abs(apres["y"] - avant["y"] - 14) < 1.2, (avant, apres)

    def test_le_deplacement_ne_touche_PAS_au_zoom(self, mini):
        """Promener le regard n'est pas cadrer : la taille de ce qu'on voit ne
        change pas."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + 18 * i / 6, y0 + 12 * i / 6)
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert abs(apres["scale"] - avant["scale"]) < 1e-9, (avant, apres)

    def test_le_cadre_ne_SAUTE_pas_sous_le_pointeur(self, mini):
        """⚠️ Ce qui distingue un DÉPLACEMENT d'un recentrage continu : l'écart
        entre le point saisi et le cadre est gardé. Un recentrage collerait le
        CENTRE du cadre sous le pointeur dès le premier pixel — et le cadre
        couvre souvent la moitié du plan, donc le saut se verrait."""
        _remettre(mini)
        z, c = _zone(mini), _cadre(mini)
        # saisi près du bord gauche du cadre, loin de son centre
        x0 = z["x"] + c["x"] + c["w"] * 0.18
        y0 = z["y"] + c["y"] + c["h"] * 0.5
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + 20 * i / 6, y0)
        mini.mouse.up()
        apres = _cadre(mini)
        centre = z["x"] + apres["x"] + apres["w"] / 2
        assert abs(centre - (x0 + 20)) > 8, \
            "le centre du cadre est venu se coller au pointeur : c'est un recentrage"

    def test_partir_du_cadre_ne_dessine_AUCUNE_boite(self, mini):
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 40, y0 + 28)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["vue"] is False, "un déplacement a dessiné une boîte"

    def test_la_vue_bouge_EN_CHEMIN(self, mini):
        """L'exact inverse de l'encadrement, qui attend la relâche : ici on
        PROMÈNE le regard, donc il faut le voir bouger pendant le geste."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + 30 * i / 6, y0 + 20 * i / 6)
        pendant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.up()
        assert pendant != avant, "la vue n'a pas suivi pendant le glisser"

    def test_le_delta_part_de_l_ORIGINE_du_cadre(self, mini):
        """⚠️ Le piège de ce geste : le cadre qu'on lit a DÉJÀ bougé sous l'effet
        du mouvement précédent. Lu à chaque pas et additionné du delta TOTAL, le
        geste s'EMBALLE — il double à chaque mouvement. On vérifie donc que le
        cadre a parcouru exactement le geste, pas un multiple.

        ⚠️ Un cas d'aller-RETOUR a été essayé ici, puis retiré : la
        réversibilité est DÉRIVÉE de « le cadre suit le pointeur au pixel », donc
        aucun défaut ne la fait tomber seule — deux injections l'ont laissée
        verte (un delta incrémental télescope, et une valeur absolue revient à
        zéro au retour). Ne pas le réécrire."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        avant = _cadre(mini)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + 36 * i / 6, y0 + 24 * i / 6)
        mini.mouse.up()
        apres = _cadre(mini)
        assert abs(apres["x"] - avant["x"] - 36) < 1.2, \
            "le cadre a parcouru %.1f px pour un geste de 36" % (apres["x"] - avant["x"])
        assert abs(apres["y"] - avant["y"] - 24) < 1.2, (avant, apres)

    def test_le_centre_du_cadre_reste_SUR_le_plan(self, mini):
        """⚠️ Le glisser se poursuit sur la FENÊTRE, et `applyViewport` ne borne
        pas la translation : sans borne on tire la carto entièrement hors du
        champ, et seul « Centrer » la ramène. La mini map EST le plan complet."""
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = _point(mini, dedans=True)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 9):
            mini.mouse.move(x0 + 900 * i / 8, y0 + 700 * i / 8)
        mini.mouse.up()
        c = _cadre(mini)
        cx, cy = c["x"] + c["w"] / 2, c["y"] + c["h"] / 2
        assert -0.5 <= cx <= z["w"] + 0.5, (c, z)
        assert -0.5 <= cy <= z["h"] + 0.5, (c, z)

    def test_un_geste_SOUS_le_seuil_dans_le_cadre_reste_un_clic(self, mini):
        """Le seuil vaut des deux côtés : sans lui, un clic qui tremble d'un
        pixel déplacerait la vue au lieu de recentrer."""
        _remettre(mini)
        x0, y0 = _point(mini, dedans=True)
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        mini.mouse.move(x0 + 3, y0 + 2)
        pendant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.up()
        apres = mini.evaluate("() => cartoViewport.get()")
        assert pendant == avant, "la vue a bougé sous le seuil"
        # relâché, c'est un clic : il recentre
        assert abs(apres["scale"] - avant["scale"]) < 1e-9


class TestDOuLOnPartDecideDuGeste:
    """⚠️ Le choix est figé AU MOUSEDOWN : le cadre bouge pendant un
    déplacement, donc le tester après coup testerait un cadre déjà déplacé."""

    def test_parti_du_CADRE_on_deplace_meme_en_sortant(self, mini):
        _remettre(mini)
        z = _zone(mini)
        x0, y0 = _point(mini, dedans=True)
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        # on sort largement de la mini map en chemin
        for i in range(1, 7):
            mini.mouse.move(x0 + 300 * i / 6, y0 + 200 * i / 6)
        boite = mini.evaluate(BOITE)
        mini.mouse.up()
        assert boite["vue"] is False, "sortir du cadre a basculé en encadrement"

    def test_parti_du_DEHORS_on_encadre_meme_en_entrant(self, mini):
        _remettre(mini)
        z, c = _zone(mini), _cadre(mini)
        x0, y0 = _point(mini, dedans=False)
        # on vise le centre du cadre : on y ENTRE en chemin
        cx = z["x"] + c["x"] + c["w"] / 2
        cy = z["y"] + c["y"] + c["h"] / 2
        avant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.move(x0, y0)
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + (cx - x0) * i / 6, y0 + (cy - y0) * i / 6)
        boite = mini.evaluate(BOITE)
        pendant = mini.evaluate("() => cartoViewport.get()")
        mini.mouse.up()
        assert boite["vue"] is True, "entrer dans le cadre a basculé en déplacement"
        assert pendant == avant, "la vue a bougé pendant un encadrement"


class TestLeCurseurDitLeGeste:
    """⚠️ Sans lui, la différence entre « déplacer le cadre » et « encadrer une
    zone » ne se devine pas. Le cadre porte `pointer-events: none`, donc aucun
    `:hover` CSS ne peut le dire — c'est la position qui le fait."""

    def test_dedans_il_annonce_le_deplacement(self, mini):
        _remettre(mini)
        mini.mouse.move(*_point(mini, dedans=True))
        assert _curseur(mini) == "move", _curseur(mini)

    def test_dehors_il_annonce_l_encadrement(self, mini):
        _remettre(mini)
        mini.mouse.move(*_point(mini, dedans=False))
        assert _curseur(mini) == "crosshair", _curseur(mini)

    def test_il_ne_CLIGNOTE_pas_pendant_un_geste(self, mini):
        """Le geste est déjà choisi : le curseur ne doit pas changer au gré de
        la position pendant qu'on le fait.

        ⚠️ Le pointeur doit rester DANS le SVG : sorti, le `mousemove` ne tire
        plus du tout et le cas resterait vert quoi qu'on fasse. On part donc
        d'un coin et on ENTRE dans le cadre — le geste est un encadrement, le
        curseur doit rester celui de l'encadrement."""
        _remettre(mini)
        z, c = _zone(mini), _cadre(mini)
        x0, y0 = _point(mini, dedans=False)
        cx = z["x"] + c["x"] + c["w"] / 2
        cy = z["y"] + c["y"] + c["h"] / 2
        mini.mouse.move(x0, y0)
        assert _curseur(mini) == "crosshair"
        mini.mouse.down()
        for i in range(1, 7):
            mini.mouse.move(x0 + (cx - x0) * i / 6, y0 + (cy - y0) * i / 6)
        pendant = _curseur(mini)
        mini.mouse.up()
        assert pendant == "crosshair", \
            "le curseur a bascule en %r alors qu'on encadre" % pendant

    def test_le_cadre_ne_vole_AUCUN_clic(self):
        """⚠️ Il reste `pointer-events: none`, comme la boîte : rien dans ce SVG
        n'intercepte, c'est le code qui décide. Sans quoi la cible dirait le
        mode et la position ferait le calcul — deux sources qui divergent."""
        css = _lire(os.path.join(STATIC, "style.css"))
        bloc = css[css.index("#carto-minimap .mini-frame"):]
        bloc = bloc[:bloc.index("}")]
        assert "pointer-events: none" in bloc, bloc


class TestLeCadreSuitLaLargeurDuCANEVAS:
    """⚠️ Le cadre dépend de `worldW = r.width / vpScale`, et un changement de
    mise en page — un panneau qui se replie, le canevas qui se pose au
    chargement — n'émet aucun `resize` de fenêtre. Mesuré à l'ouverture de
    l'éditeur : le cadre portait une largeur calculée sur un canevas de 1086 px
    alors qu'il en faisait 1590. Cosmétique tant que le cadre n'était qu'un
    repère ; depuis qu'on le SAISIT, c'est sa zone sensible qui mentait."""

    def test_un_canevas_qui_change_de_largeur_rafraichit_le_cadre(self, mini):
        _remettre(mini)
        avant = _cadre(mini)
        mini.evaluate("() => { canvas.style.width = '640px'; }")
        mini.wait_for_timeout(250)
        apres = _cadre(mini)
        attendu = mini.evaluate(
            "() => { const r = canvas.getBoundingClientRect();"
            " return Math.max(6, (r.width / vpScale) * _mini.ms); }")
        mini.evaluate("() => { canvas.style.width = ''; }")
        mini.wait_for_timeout(250)
        assert abs(apres["w"] - attendu) < 1.0, (avant, apres, attendu)
        assert abs(apres["w"] - avant["w"]) > 1.0, \
            "le cadre n'a pas suivi le canevas (%s -> %s)" % (avant["w"], apres["w"])


# ══════════════════════════════════════════════════════════════════════════
# ④ L'EN-TÊTE DE LA MINI MAP DU VISUEL — une poignée, pas un blanc de plus
# ══════════════════════════════════════════════════════════════════════════

def _bloc_viewer(selecteur):
    """La règle du viewer pour ce sélecteur, commentaires retirés.

    ⚠️ Les commentaires de ce gabarit CITENT les couleurs qu'ils expliquent :
    sans ce nettoyage, un contrôle s'attrape sur sa propre explication."""
    html = _sans_commentaires_html(_lire(VIEWER))
    i = html.index(selecteur)
    return html[i:html.index("}", i)]


class TestLEnTeteDuVisuelSeVOIT:
    def test_elle_porte_une_vraie_surface_et_non_un_blanc(self):
        """⚠️ Premier essai : `#f8fafc`, sur un panneau blanc à 96 % dont le
        plan est `#eef1f6`. Trois blancs côte à côte : l'en-tête avait DISPARU.
        On avait raccordé en effaçant — or c'est une POIGNÉE."""
        bloc = _bloc_viewer("#carto-minimap .mini-header")
        fonds = re.findall(r"#([0-9a-fA-F]{6})", bloc)
        assert fonds, bloc
        sombres = [h for h in fonds
                   if (int(h[0:2], 16) + int(h[2:4], 16) + int(h[4:6], 16)) / 3 < 200]
        assert sombres, "l'en-tête est encore un blanc : %s" % fonds

    def test_elle_est_ASSORTIE_au_cadre(self):
        """Les deux seuls éléments colorés du panneau. ⚠️ On garde l'ÉGALITÉ,
        jamais une couleur épinglée : une valeur épinglée tombe à la première
        palette, une égalité survit.

        ⚠️⚠️ On lit la règle qui GAGNE. Le cadre est déclaré deux fois : dans
        `optiqcarto/style.css`, PARTAGÉE avec l'éditeur et recopiée dans le
        dépôt OptiqCarto — donc qu'on ne touche pas — et dans la feuille en
        ligne du viewer, lue après à spécificité égale. Lire la première
        faisait accuser une page dont le rendu est juste."""
        cadre = _bloc_viewer("#carto-minimap .mini-frame")
        if not cadre.strip():
            css = _lire(os.path.join(STATIC, "style.css"))
            cadre = css[css.index("#carto-minimap .mini-frame"):]
            cadre = cadre[:cadre.index("}")]
        teinte = re.search(r"stroke:\s*#([0-9a-fA-F]{6})", cadre)
        assert teinte, cadre
        entete = _bloc_viewer("#carto-minimap .mini-header")
        assert teinte.group(1).lower() in entete.lower(), \
            "l'en-tête n'emploie pas la teinte du cadre (#%s)" % teinte.group(1)

    def test_elle_reste_une_POIGNEE(self):
        """C'est par elle qu'on déplace la mini map : son curseur le dit, et
        l'override du viewer ne doit pas l'effacer."""
        css = _lire(os.path.join(STATIC, "style.css"))
        bloc = css[css.index("#carto-minimap .mini-header"):]
        bloc = bloc[:bloc.index("}")]
        assert "cursor: move" in bloc, bloc
        assert "cursor" not in _bloc_viewer("#carto-minimap .mini-header")

    def test_le_grip_suit_l_encre_de_l_en_tete(self):
        """Un grip sombre sur un fond sombre ne dit plus qu'on peut attraper."""
        grip = _bloc_viewer("#carto-minimap .mini-grip")
        assert "255, 255, 255" in grip or "#fff" in grip.lower(), grip

    def test_l_EDITEUR_garde_son_en_tete_sombre(self):
        """⚠️ La demande portait sur le VISUEL. L'en-tête de l'éditeur est son
        chrome : elle ne bouge pas."""
        css = _lire(os.path.join(STATIC, "style.css"))
        bloc = css[css.index("#carto-minimap .mini-header"):]
        bloc = bloc[:bloc.index("}")]
        assert "--bg-toolbar" in bloc, bloc
        assert "--pink" in bloc, bloc
