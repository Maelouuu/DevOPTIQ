# tests/test_173_editeur_carto_execute.py
"""
Le premier contrôle de la suite qui EXÉCUTE l'éditeur carto.

⚠️⚠️ 39 267 lignes de JavaScript vivent dans `static/`, dont 8 445 pour le seul
`editor.js` — et pas une n'était exécutée par la suite. Les sept fichiers de
tests qui « couvrent » l'éditeur l'ouvrent comme du TEXTE et y cherchent des
chaînes : ils vérifient qu'un id est écrit dans un gabarit, qu'un nom de
fonction est présent, qu'une couleur figure dans une feuille. Aucun ne fait le
geste. C'est la zone aveugle, et les trois défauts signalés par le pilote le
29/11/2026 y étaient tous les trois.

Ici on charge les vrais scripts dans Chromium, on appelle les vraies fonctions,
et on lit le vrai état après le geste.

⚠️ Le harnais sert les fichiers depuis une ORIGINE virtuelle (page.route) :
`editor.js` lit `localStorage` au chargement, et un document sans origine
(`set_content`, `about:blank`) le refuse — « Access is denied for this
document ». Un `file://` ne suffirait pas non plus.

⚠️ Ces cas SAUTENT là où Chromium n'est pas installé — l'arbre d'image en
particulier, où l'on ne veut pas embarquer un navigateur. Ils tournent en local
avant livraison. Un contrôle qui saute ne garde rien : c'est le prix de ce
premier pas, pas un état acceptable à demeure.
"""
import os

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(RACINE, "static", "optiqcarto")
ORIGINE = "http://optiqcarto.test"

# ── Scaffold DOM minimal ────────────────────────────────────────────────────
# editor.js lie ses refs SVG au chargement (const gBands = getElementById…) :
# les calques doivent exister AVANT le <script>. init() échoue proprement sur
# les boutons absents, sans empêcher les fonctions de module d'être déclarées.
SCAFFOLD = """<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/style.css">
<style>html,body{margin:0} #canvas{display:block} .hidden{display:none}</style>
</head><body>
<svg id="canvas" width="1700" height="1200" xmlns="http://www.w3.org/2000/svg">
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
  window.OPTIQCARTO_READONLY = false;
  window.OPTIQCARTO_USE_LIBAVOID = false;
</script>
<script src="/color-utils.js"></script>
<script src="/geometry.js"></script>
<script src="/highlight-mode.js"></script>
<script src="/editor.js"></script>
</body></html>"""

# Trois bandes de 200 px, une activité dans chacune.
DECOR = """() => {
  state.bands = [
    { id: 'b1', label: 'Haut',   color: '#ff0000', height: 200 },
    { id: 'b2', label: 'Milieu', color: '#00ff00', height: 200 },
    { id: 'b3', label: 'Bas',    color: '#0000ff', height: 200 },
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
  render();
}"""

# Deux activités côte à côte, une flèche étiquetée entre elles.
DECOR_FLECHE = """() => {
  state.bands = [{ id: 'b1', label: 'Une', color: '#ff0000', height: 900 }];
  state.shapes = [
    { id: 's1', type: 'process', label: 'A', x: 200, y: 100, w: 120, h: 60 },
    { id: 's2', type: 'process', label: 'B', x: 700, y: 100, w: 120, h: 60 },
  ];
  state.connections = [{ id: 'c1', fromId: 's1', toId: 's2', label: 'flux',
                         color: '#333', style: 'solid' }];
  state.showBands = true;
  state.bandWidth = 2000;
  state.shapes.forEach(updateShapeColor);
  render();
  architectLabels(false);   // l'import pose les labels une fois pour toutes
  render();
}"""

OU_SONT = ("() => state.shapes.map(s => "
           "({ id: s.id, y: s.y, bande: (getBandForY(s.y + s.h / 2) || {}).label }))")

# Distance du label au tracé de SA flèche, en pixels.
DISTANCE_LABEL = """() => {
  const c = state.connections[0];
  const pts = c._computedOrthopts, o = c.labelOffset;
  if (!pts || !o) return -1;
  let d = Infinity;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i], b = pts[i + 1];
    const dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy;
    if (l2 < 1e-6) continue;
    const t = Math.max(0, Math.min(1, ((o.x - a.x) * dx + (o.y - a.y) * dy) / l2));
    d = Math.min(d, Math.hypot(o.x - (a.x + t * dx), o.y - (a.y + t * dy)));
  }
  return Math.round(d);
}"""


def _lire(nom):
    with open(os.path.join(STATIC, nom), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(scope="module")
def editeur():
    """Chromium + les vrais scripts de l'éditeur. Portée module : relancer un
    navigateur par cas coûterait une seconde à chaque fois."""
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

    page = nav.new_page(viewport={"width": 1750, "height": 1300})
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))

    def servir(route):
        chemin = route.request.url.split(ORIGINE, 1)[-1].split("?")[0]
        if chemin in ("", "/", "/harness.html"):
            route.fulfill(status=200, content_type="text/html; charset=utf-8",
                          body=SCAFFOLD)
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
    # init() bute sur les boutons que le scaffold ne porte pas : sans effet ici,
    # les `function` de module sont hoistées.
    erreurs.clear()
    page.erreurs = erreurs
    yield page
    nav.close()
    pw.stop()


# ══════════════════════════════════════════════════════════════════════════
# Le harnais lit-il vraiment l'éditeur ?
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ Sans ce garde-fou, un scaffold cassé ferait passer tous les cas suivants
# au vert en n'exécutant rien du tout.

class TestLeHarnaisExecuteLeVraiEditeur:
    def test_les_fonctions_de_l_editeur_repondent(self, editeur):
        presentes = editeur.evaluate(
            "() => ['render','getBandForY','_deleteBand','_restoreBand',"
            "'_setBandHeight','architectLabels','_suivreLeTrace']"
            ".filter(n => typeof window[n] === 'function' || typeof eval(n) === 'function')")
        assert len(presentes) == 7, presentes

    def test_c_est_bien_le_fichier_du_depot(self, editeur):
        """Le harnais sert `static/optiqcarto/editor.js`, pas une copie."""
        js = _lire("editor.js")
        assert js.count("\n") > 8000, "editor.js a maigri — le harnais vise-t-il le bon fichier ?"
        assert "_suivreLeTrace" in js

    def test_poser_le_decor_ne_leve_aucune_erreur(self, editeur):
        editeur.erreurs.clear()
        editeur.evaluate(DECOR)
        assert not editeur.erreurs, editeur.erreurs[:2]


# ══════════════════════════════════════════════════════════════════════════
# Rendre une bande masquée rend aussi sa place aux activités
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ `_deleteBand` décalait les formes du dessous vers le haut ; `_restoreBand`
# ne faisait que lever le drapeau. Les activités remontaient donc d'une bande, et
# de proche en proche — le gros défaut signalé par le pilote.

class TestRestaurerUneBande:
    def test_l_aller_retour_est_neutre(self, editeur):
        editeur.evaluate(DECOR)
        # la bande du milieu doit être vide : sinon _deleteBand attend une pop-up
        editeur.evaluate("() => { state.shapes = state.shapes.filter(s => s.id !== 's2');"
                         " render(); }")
        avant = editeur.evaluate(OU_SONT)
        editeur.evaluate("async () => { await _deleteBand(1); }")
        editeur.evaluate("() => { _restoreBand(1); }")
        assert editeur.evaluate(OU_SONT) == avant

    def test_chaque_activite_reste_dans_SA_bande(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { state.shapes = state.shapes.filter(s => s.id !== 's2');"
                         " render(); }")
        editeur.evaluate("async () => { await _deleteBand(1); }")
        editeur.evaluate("() => { _restoreBand(1); }")
        assert [s["bande"] for s in editeur.evaluate(OU_SONT)] == ["Haut", "Bas"]

    def test_les_coudes_poses_a_la_main_suivent(self, editeur):
        """Sans eux, la flèche traverse la carte après le décalage."""
        editeur.evaluate(DECOR)
        editeur.evaluate("""() => {
          state.shapes = state.shapes.filter(s => s.id !== 's2');
          state.connections = [{ id:'c1', fromId:'s1', toId:'s3', color:'#333',
                                 userPts: [{ x: 500, y: 300 }] }];
          render();
        }""")
        editeur.evaluate("async () => { await _deleteBand(1); }")
        apres_masque = editeur.evaluate("() => state.connections[0].userPts[0].y")
        editeur.evaluate("() => { _restoreBand(1); }")
        assert apres_masque == 100
        assert editeur.evaluate("() => state.connections[0].userPts[0].y") == 300


# ══════════════════════════════════════════════════════════════════════════
# Changer la hauteur d'une bande emmène les activités du dessous
# ══════════════════════════════════════════════════════════════════════════
# Deuxième chemin vers le même symptôme : agrandir une bande déplaçait la
# frontière de toutes celles du dessous, et les activités restaient sur place.

class TestHauteurDUneBande:
    def test_les_activites_du_dessous_suivent(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { _setBandHeight(0, 400); }")
        ou = editeur.evaluate(OU_SONT)
        assert [s["bande"] for s in ou] == ["Haut", "Milieu", "Bas"]
        assert [s["y"] for s in ou] == [-150, 250, 450]

    def test_ce_que_la_bande_contient_ne_bouge_pas(self, editeur):
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { _setBandHeight(0, 400); }")
        assert editeur.evaluate("() => state.shapes[0].y") == -150

    def test_l_aller_retour_est_neutre(self, editeur):
        editeur.evaluate(DECOR)
        avant = editeur.evaluate(OU_SONT)
        editeur.evaluate("() => { _setBandHeight(0, 400); }")
        # ⚠️ Sans cette vérification au MILIEU, le cas reste vert quand rien ne
        # décale : ne rien faire deux fois est aussi « neutre ». Et elle porte
        # sur les Y, pas sur la ligne entière : agrandir la bande change le
        # champ `bande` de toute façon, défaut ou pas.
        apres = editeur.evaluate(OU_SONT)
        assert [s["y"] for s in apres] != [s["y"] for s in avant], "rien n'a bougé"
        editeur.evaluate("() => { _setBandHeight(0, 200); }")
        assert editeur.evaluate(OU_SONT) == avant

    def test_la_hauteur_est_bornee(self, editeur):
        """Plancher absolu de 60 px sur une bande VIDE, plafond de 800 ; le
        plancher qui dépend du CONTENU est le sujet de test_174."""
        editeur.evaluate(DECOR)
        editeur.evaluate("() => { state.shapes = []; render();"
                         " _setBandHeight(0, 5); }")
        assert editeur.evaluate("() => state.bands[0].height") == 60
        editeur.evaluate("() => { _setBandHeight(0, 9000); }")
        assert editeur.evaluate("() => state.bands[0].height") == 800

    def test_le_champ_de_hauteur_attend_la_sortie_du_champ(self):
        """⚠️ Sur `input`, taper « 400 » passerait par 4 puis 40 : deux décalages
        de centaines de pixels avant le bon."""
        js = _lire("editor.js")
        bloc = js.split("querySelectorAll('.bh')", 1)[1][:200]
        assert "'change'" in bloc, bloc[:120]
        assert "'input'" not in bloc, bloc[:120]


# ══════════════════════════════════════════════════════════════════════════
# L'étiquette d'une flèche suit sa flèche
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ `labelOffset` est une position ABSOLUE malgré son nom. Mesuré avant
# correctif : après un déplacement de 400 px, l'étiquette était à 298 px de son
# propre trait.

class TestLeLabelSuitSaFleche:
    def test_la_forme_d_arrivee_bouge(self, editeur):
        editeur.evaluate(DECOR_FLECHE)
        assert editeur.evaluate(DISTANCE_LABEL) <= 2
        editeur.evaluate("() => { state.shapes[1].y = 500; render(); }")
        assert editeur.evaluate(DISTANCE_LABEL) <= 2

    def test_la_forme_de_depart_bouge(self, editeur):
        """⚠️ Le label posé par l'import vit près de la POINTE : déplacer le
        départ ne décolle rien de ce côté-là (mesuré : 0 px, défaut ou pas).
        Pour que le cas garde quelque chose, le label est d'abord posé près du
        départ — c'est là que le geste de l'utilisateur se voit."""
        editeur.evaluate(DECOR_FLECHE)
        editeur.evaluate("""() => {
          const c = state.connections[0];
          const p = _pointAlongPath(c._computedOrthopts, 0.08);
          c.labelOffset = { x: p.x, y: p.y, a: p.a };
          renderConnections();
        }""")
        assert editeur.evaluate(DISTANCE_LABEL) <= 2
        editeur.evaluate("() => { state.shapes[0].y = 700; render(); }")
        assert editeur.evaluate(DISTANCE_LABEL) <= 2

    def test_la_forme_change_de_taille(self, editeur):
        editeur.evaluate(DECOR_FLECHE)
        editeur.evaluate("() => { state.shapes[1].w = 420; state.shapes[1].h = 260;"
                         " render(); }")
        assert editeur.evaluate(DISTANCE_LABEL) <= 2

    def test_l_ancrage_change_de_cote(self, editeur):
        editeur.evaluate(DECOR_FLECHE)
        editeur.evaluate("() => { state.connections[0].toPortDir = 'bottom';"
                         " state.connections[0].fromPortDir = 'top'; render(); }")
        assert editeur.evaluate(DISTANCE_LABEL) <= 2

    def test_le_label_reste_a_la_MEME_fraction_de_sa_fleche(self, editeur):
        """Il ne se recentre pas : il garde sa place le long du trait."""
        frac = """() => {
          const c = state.connections[0], pts = c._computedOrthopts, o = c.labelOffset;
          let total = 0; const cum = [0];
          for (let i = 0; i < pts.length - 1; i++) {
            total += Math.hypot(pts[i+1].x - pts[i].x, pts[i+1].y - pts[i].y);
            cum.push(total);
          }
          let best = { d: Infinity, f: 0 };
          for (let i = 0; i < pts.length - 1; i++) {
            const a = pts[i], b = pts[i+1];
            const dx = b.x-a.x, dy = b.y-a.y, l2 = dx*dx+dy*dy;
            if (l2 < 1e-6) continue;
            const t = Math.max(0, Math.min(1, ((o.x-a.x)*dx + (o.y-a.y)*dy)/l2));
            const d = Math.hypot(o.x-(a.x+t*dx), o.y-(a.y+t*dy));
            if (d < best.d) best = { d, f: (cum[i] + t*Math.sqrt(l2)) / total };
          }
          return Math.round(best.f * 100);
        }"""
        editeur.evaluate(DECOR_FLECHE)
        # on le pose au quart du tracé, comme un glissé à la main
        editeur.evaluate("""() => {
          const c = state.connections[0];
          const p = _pointAlongPath(c._computedOrthopts, 0.25);
          c.labelOffset = { x: p.x, y: p.y, a: p.a };
          renderConnections();
        }""")
        avant = editeur.evaluate(frac)
        editeur.evaluate("() => { state.shapes[1].y = 500; render(); }")
        apres = editeur.evaluate(frac)
        assert abs(apres - avant) <= 3, (avant, apres)

    def test_un_rendu_qui_ne_bouge_rien_ne_reprojette_aucun_label(self, editeur):
        """La garde « tracé inchangé » est une ÉCONOMIE, pas un correctif :
        mesuré, la dérive après 50 re-rendus vaut 0 px avec elle comme sans.
        Ce qu'elle évite, c'est une projection par flèche étiquetée à chaque
        frame — sur une carto de 243 flèches, pendant un glissé, cela compte.
        Le cas mesure donc ce qu'elle fait vraiment : aucun appel."""
        editeur.evaluate(DECOR_FLECHE)
        appels = editeur.evaluate("""() => {
          const vrai = _projectOnPolyline;
          let n = 0;
          window._projectOnPolyline = (...a) => { n++; return vrai(...a); };
          for (let i = 0; i < 20; i++) renderConnections();
          window._projectOnPolyline = vrai;
          return n;
        }""")
        assert appels == 0, "%d projections pour un tracé qui n'a pas bougé" % appels

    def test_un_label_tire_A_COTE_du_trait_y_reste(self, editeur):
        """La pop-up de placement des losanges laisse poser le label hors du
        trait : son écart perpendiculaire doit survivre au déplacement."""
        editeur.evaluate(DECOR_FLECHE)
        editeur.evaluate("""() => {
          const c = state.connections[0];
          const p = _pointAlongPath(c._computedOrthopts, 0.5);
          c.labelOffset = { x: p.x, y: p.y - 40, a: p.a };   // 40 px au-dessus
          renderConnections();
        }""")
        assert editeur.evaluate(DISTANCE_LABEL) == 40
        # ⚠️ Éloigner l'arrivée à l'horizontale ne prouve rien : le tracé reste
        # sur la même ligne, donc l'écart reste 40 défaut ou pas (mesuré). Il
        # faut un geste qui TOURNE le segment.
        editeur.evaluate("() => { state.shapes[1].y = 600; render(); }")
        assert editeur.evaluate(DISTANCE_LABEL) == 40

    def test_une_fleche_sans_etiquette_ne_recoit_pas_de_position(self, editeur):
        editeur.evaluate(DECOR_FLECHE)
        editeur.evaluate("() => { state.connections[0].label = '';"
                         " delete state.connections[0].labelOffset;"
                         " state.shapes[1].y = 500; render(); }")
        assert not editeur.evaluate("() => !!state.connections[0].labelOffset")


# ══════════════════════════════════════════════════════════════════════════
# Une bande masquée reste à LIRE
# ══════════════════════════════════════════════════════════════════════════
# C'est son nom qui permet de choisir laquelle rendre. L'opacité de 0.45 se
# cumulait à une encre déjà sombre : mesuré 1,67:1, sous le plancher AA de 4,5.

def _luminance(rgb):
    def canal(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * canal(rgb[0]) + 0.7152 * canal(rgb[1]) + 0.0722 * canal(rgb[2])


def _contraste(a, b):
    la, lb = _luminance(a), _luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _rgb(txt):
    return [int(v) for v in txt.replace("rgba(", "").replace("rgb(", "")
            .rstrip(")").split(",")[:3]]


class TestUneBandeMasqueeResteLisible:
    def _mesurer(self, page):
        page.evaluate(DECOR)
        page.evaluate("() => { state.bands[1].deleted = true; renderBandsTbList(); }")
        return page.evaluate("""() => {
          const row = document.querySelectorAll('.bands-tb-row')[1];
          const lab = row.querySelector('.bands-tb-row-label');
          return {
            texte: lab.textContent,
            encre: getComputedStyle(lab).color,
            opacite: getComputedStyle(row).opacity,
            fond: getComputedStyle(document.querySelector('.bands-tb-dropdown'))
                    .backgroundColor,
            barre: getComputedStyle(lab).textDecorationLine,
          };
        }""")

    def test_le_contraste_tient_le_plancher_AA(self, editeur):
        m = self._mesurer(editeur)
        op = float(m["opacite"])
        encre, fond = _rgb(m["encre"]), _rgb(m["fond"])
        # l'opacité de la LIGNE se cumule à l'encre : on mesure ce qu'on voit
        vu = [round(op * encre[i] + (1 - op) * fond[i]) for i in range(3)]
        c = _contraste(vu, fond)
        assert c >= 4.5, "contraste %.2f:1 sur %s — illisible" % (c, m["encre"])

    def test_le_nom_de_la_bande_est_bien_la(self, editeur):
        assert self._mesurer(editeur)["texte"] == "Milieu"

    def test_l_etat_masque_se_voit_quand_meme(self, editeur):
        """Lisible ne veut pas dire indistinguable d'une bande active."""
        assert "line-through" in self._mesurer(editeur)["barre"]
