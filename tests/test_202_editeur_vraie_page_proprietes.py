# tests/test_202_editeur_vraie_page_proprietes.py
"""
L'éditeur carto, EXÉCUTÉ sur la VRAIE page : `init()` de bout en bout, le
chargement au démarrage (`_applyLoadedState`) et le panneau de propriétés
(`bindProps`).

⚠️ Le harnais de test_173 sert un SCAFFOLD : quelques calques SVG, pas les
boutons. `init()` y bute sur le premier `getElementById(...).addEventListener`
absent — tout ce qu'il branche après n'avait donc JAMAIS tourné : `bindProps`,
`bindBandProps` (test_201 l'appelait à la main), la restauration de l'état
replié des panneaux, et surtout `_applyLoadedState`, imbriquée dans `init` et
inatteignable autrement.

Ici, le gabarit `cartography_editor.html` est RENDU par Flask (client dédié,
session propre — rien n'est partagé avec `auth_client`), puis servi tel quel à
Chromium. Les vrais scripts viennent de `static/`, JSZip de `tests/carto/`
(la page le prend sur un CDN).

⚠️ AUCUNE requête n'atteint la base. Les lectures (`/cartography/api/...`)
sont servies par des réponses posées cas par cas ; toute écriture (méthode
autre que GET) est NOTÉE puis répondue `{}` sans rien appeler. Les cas qui
vérifient un PATCH lisent cette liste.

⚠️ Ces cas SAUTENT là où Chromium n'est pas installé — voir test_173.
"""
import json
import os

import pytest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JSZIP = os.path.join(RACINE, "tests", "carto", "jszip.min.js")
ORIGINE = "http://devoptiq.test"
PAGE = "/cartography/editor"
VISU = "/cartography/viewer"
CHARGER = "/cartography/api/load/Entit%C3%A9%20Test"


# ══════════════════════════════════════════════════════════════════════════
# Le harnais
# ══════════════════════════════════════════════════════════════════════════

def _rendre(app, chemin):
    """Le HTML de `chemin` tel que Flask le rend pour le compte de test."""
    from Code.models.models import User, Entity
    from Code import mot_de_passe as _mdp

    c = app.test_client()
    with app.app_context():
        u = User.query.filter_by(email="test@devoptiq.com").first()
        e = Entity.query.filter_by(name="Entité Test").first()
        empreinte = _mdp.empreinte_session(u)
        uid, mail, eid = u.id, u.email, e.id
    with c.session_transaction() as s:
        s["user_id"], s["user_email"], s["pwd_at"] = uid, mail, empreinte
        s["active_entity_id"] = eid
        s.pop("active_calque_id", None)
    r = c.get(chemin)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "window.OPTIQCARTO_HAS_CARTO     = false" in html
    return html


@pytest.fixture(scope="module")
def gabarit(app):
    return _rendre(app, PAGE)


@pytest.fixture(scope="module")
def gabarit_visu(app):
    return _rendre(app, VISU)


@pytest.fixture(scope="module")
def chromium():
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


def _drapeaux(html, has_carto, calque):
    html = html.replace("window.OPTIQCARTO_HAS_CARTO     = false",
                        "window.OPTIQCARTO_HAS_CARTO     = %s" % json.dumps(has_carto))
    return html.replace("window.OPTIQCARTO_ACTIVE_CALQUE = null",
                        "window.OPTIQCARTO_ACTIVE_CALQUE = %s" % json.dumps(calque))


def ouvrir(nav, html, has_carto=False, calque=None, reponses=None, chemin_page=PAGE):
    """Ouvre la vraie page. `reponses` : {chemin: objet JSON | 'coupe'}."""
    reponses = reponses or {}
    page = nav.new_page(viewport={"width": 1600, "height": 1000})
    page.erreurs, page.ecrits, page.lus = [], [], []
    page.on("pageerror", lambda e: page.erreurs.append(str(e)))
    corps = _drapeaux(html, has_carto, calque)

    def servir(route):
        req = route.request
        url = req.url
        if "jszip" in url:
            with open(JSZIP, "rb") as fh:
                return route.fulfill(status=200, body=fh.read(),
                                     content_type="application/javascript")
        if not url.startswith(ORIGINE):
            return route.fulfill(status=200, body="", content_type="text/css")
        chemin = url[len(ORIGINE):].split("?")[0]
        if req.method != "GET":
            page.ecrits.append((req.method, chemin, req.post_data))
            return route.fulfill(status=200, body="{}", content_type="application/json")
        if chemin == chemin_page:
            return route.fulfill(status=200, body=corps,
                                 content_type="text/html; charset=utf-8")
        if chemin.startswith("/static/"):
            f = os.path.join(RACINE, chemin.lstrip("/"))
            if os.path.isfile(f):
                genre = "text/css" if f.endswith(".css") else "application/javascript"
                with open(f, "rb") as fh:
                    return route.fulfill(status=200, body=fh.read(), content_type=genre)
            return route.fulfill(status=404, body="")
        page.lus.append(chemin)
        if chemin in reponses:
            if reponses[chemin] == "coupe":
                return route.abort()
            return route.fulfill(status=200, body=json.dumps(reponses[chemin]),
                                 content_type="application/json")
        return route.fulfill(status=404, body="{}", content_type="application/json")

    page.route("**/*", servir)
    page.add_init_script("window.__messages = [];"
                         "window.addEventListener('message', e => window.__messages.push(e.data));")
    page.goto(ORIGINE + chemin_page, wait_until="load")
    return page


def _attendre_chargement(page):
    page.wait_for_function("() => window.__messages.some(m => m && m.type === 'carto-state-ready')",
                           timeout=5000)


def _carto(**kw):
    base = {
        "bands": [{"id": "b1", "label": "Une", "color": "#ff0000", "height": 400}],
        "shapes": [{"id": "s1", "type": "process", "color": "#4f46e5", "label": "A", "x": 100, "y": -100,
                    "w": 120, "h": 60},
                   {"id": "s2", "type": "process", "color": "#4f46e5", "label": "B", "x": 400, "y": -100,
                    "w": 120, "h": 60}],
        "connections": [{"id": "c1", "fromId": "s1", "toId": "s2", "color": "#333333"}],
    }
    base.update(kw)
    return base


ETAT = """() => ({
  formes: state.shapes.map(s => s.id), fleches: state.connections.map(c => c.id),
  bandes: state.bands.map(b => !!b.deleted), bandWidth: state.bandWidth,
  groupes: (state.groups || []).length, dirty: isDirty, hist: history.length,
  histIndex: histIndex, calque: activeCalqueId,
})"""


# ══════════════════════════════════════════════════════════════════════════
# init() complet sur la vraie page
# ══════════════════════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
def vide(chromium, gabarit):
    """La page sans carto enregistrée (OPTIQCARTO_HAS_CARTO = false)."""
    page = ouvrir(chromium, gabarit)
    page.wait_for_timeout(300)
    yield page
    page.close()


class TestInitCompletSurLaVraiePage:
    def test_aucune_erreur_au_demarrage(self, vide):
        assert vide.erreurs == []

    def test_les_panneaux_demarrent_replies(self, vide):
        r = vide.evaluate("""() => ({
          gauche: document.getElementById('left-panel').classList.contains('collapsed'),
          props: document.getElementById('properties').classList.contains('collapsed'),
          wrap: [...document.getElementById('canvas-wrap').classList] })""")
        assert r["gauche"] and r["props"]
        assert "left-collapsed" in r["wrap"] and "props-collapsed" in r["wrap"]

    def test_sans_carto_aucun_chargement_n_est_demande(self, vide):
        assert not any(c.startswith("/cartography/api/load") for c in vide.lus), vide.lus

    def test_l_outil_de_depart_est_la_selection(self, vide):
        assert vide.evaluate("() => tool") == "select"

    def test_rien_n_est_ecrit_au_demarrage(self, vide):
        assert vide.ecrits == []


# ══════════════════════════════════════════════════════════════════════════
# _applyLoadedState : la carto enregistrée, rechargée au démarrage
# ══════════════════════════════════════════════════════════════════════════

class TestChargementAuDemarrage:
    def _charge(self, chromium, gabarit, data):
        page = ouvrir(chromium, gabarit, has_carto=True, reponses={CHARGER: data})
        try:
            _attendre_chargement(page)
            return page.evaluate(ETAT), page
        except Exception:
            page.close()
            raise

    def test_la_carto_enregistree_est_chargee_sans_erreur(self, chromium, gabarit):
        etat, page = self._charge(chromium, gabarit, _carto())
        try:
            assert etat["formes"] == ["s1", "s2"] and etat["fleches"] == ["c1"]
            assert page.erreurs == []
            assert CHARGER in page.lus
        finally:
            page.close()

    def test_le_chargement_repart_d_un_historique_propre(self, chromium, gabarit):
        etat, page = self._charge(chromium, gabarit, _carto())
        page.close()
        assert etat["hist"] == 1 and etat["histIndex"] == 0 and etat["dirty"] is False

    def test_largeur_de_bande_absente_vaut_3200(self, chromium, gabarit):
        etat, page = self._charge(chromium, gabarit, _carto())
        page.close()
        assert etat["bandWidth"] == 3200

    def test_largeur_de_bande_enregistree_est_gardee(self, chromium, gabarit):
        etat, page = self._charge(chromium, gabarit, _carto(bandWidth=4100))
        page.close()
        assert etat["bandWidth"] == 4100

    def test_groupes_absents_deviennent_une_liste_vide(self, chromium, gabarit):
        _, page = self._charge(chromium, gabarit, _carto())
        try:
            assert page.evaluate("() => Array.isArray(state.groups) && state.groups.length === 0")
        finally:
            page.close()

    def test_toutes_les_bandes_supprimees_sont_restaurees(self, chromium, gabarit):
        bandes = [{"id": "b1", "label": "X", "color": "#f00", "height": 300, "deleted": True},
                  {"id": "b2", "label": "Y", "color": "#0f0", "height": 300, "deleted": True}]
        etat, page = self._charge(chromium, gabarit, _carto(bands=bandes))
        page.close()
        assert etat["bandes"] == [False, False]

    def test_une_seule_bande_supprimee_reste_supprimee(self, chromium, gabarit):
        bandes = [{"id": "b1", "label": "X", "color": "#f00", "height": 300, "deleted": True},
                  {"id": "b2", "label": "Y", "color": "#0f0", "height": 300}]
        etat, page = self._charge(chromium, gabarit, _carto(bands=bandes))
        page.close()
        assert etat["bandes"] == [True, False]

    def test_une_fleche_vers_une_forme_disparue_est_ecartee(self, chromium, gabarit):
        fl = [{"id": "c1", "fromId": "s1", "toId": "s2", "color": "#333333"},
              {"id": "c2", "fromId": "s1", "toId": "fantome", "color": "#333333"},
              {"id": "c3", "fromId": "fantome", "toId": "s2", "color": "#333333"}]
        etat, page = self._charge(chromium, gabarit, _carto(connections=fl))
        page.close()
        assert etat["fleches"] == ["c1"]

    def test_une_fleche_vers_un_groupe_est_gardee(self, chromium, gabarit):
        groupes = [{"id": 900, "label": "G", "color": "#ccc", "shapeIds": ["s2"]}]
        fl = [{"id": "c1", "fromId": "s1", "toId": 900, "color": "#333333"}]
        etat, page = self._charge(chromium, gabarit, _carto(connections=fl, groups=groupes))
        page.close()
        assert etat["fleches"] == ["c1"]

    def test_les_ids_sont_compares_en_texte(self, chromium, gabarit):
        """Une flèche enregistrée avec des ids numériques vers des formes
        aux ids texte (ou l'inverse) n'est pas prise pour une orpheline."""
        formes = [{"id": 1, "type": "process", "color": "#4f46e5", "label": "A", "x": 0, "y": -100, "w": 120, "h": 60},
                  {"id": "2", "type": "process", "color": "#4f46e5", "label": "B", "x": 300, "y": -100, "w": 120, "h": 60}]
        fl = [{"id": "c1", "fromId": "1", "toId": 2, "color": "#333333"}]
        etat, page = self._charge(chromium, gabarit, _carto(shapes=formes, connections=fl))
        page.close()
        assert etat["fleches"] == ["c1"]

    def test_les_piles_repliees_enregistrees_sont_restaurees(self, chromium, gabarit):
        groupes = [{"id": 7, "isPile": True, "shapeIds": ["s1"]},
                   {"id": 8, "isPile": True, "shapeIds": ["s2"]}]
        _, page = self._charge(chromium, gabarit,
                               _carto(groups=groupes, collapsedPileIds=[8]))
        try:
            assert page.evaluate("() => [...collapsedPiles]") == [8]
        finally:
            page.close()

    def test_sans_etat_enregistre_toutes_les_piles_sont_repliees(self, chromium, gabarit):
        groupes = [{"id": 7, "isPile": True, "shapeIds": ["s1"]},
                   {"id": 8, "isPile": False, "shapeIds": ["s2"]}]
        _, page = self._charge(chromium, gabarit, _carto(groups=groupes))
        try:
            assert page.evaluate("() => [...collapsedPiles]") == [7]
        finally:
            page.close()

    def test_le_chargement_previent_la_page_parente(self, chromium, gabarit):
        _, page = self._charge(chromium, gabarit, _carto())
        try:
            msgs = page.evaluate("() => window.__messages.filter(m => m && m.type)")
            assert {"type": "carto-state-ready"} in msgs
        finally:
            page.close()

    def test_une_reponse_en_erreur_ne_remplace_pas_la_carto(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True,
                      reponses={CHARGER: {"error": "introuvable"}})
        try:
            page.wait_for_timeout(500)
            assert CHARGER in page.lus
            assert page.evaluate("() => state.shapes.length") == 0
            assert not page.evaluate("() => window.__messages.some(m => m && m.type)")
            assert page.erreurs == []
        finally:
            page.close()

    def test_un_reseau_coupe_ne_casse_pas_la_page(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, reponses={CHARGER: "coupe"})
        try:
            page.wait_for_timeout(500)
            assert page.evaluate("() => state.shapes.length") == 0
            assert page.erreurs == []
        finally:
            page.close()


class TestChargementDuCalqueActif:
    CALQUE = "/cartography/api/calques/5"
    LISTE = "/cartography/api/calques"

    def test_le_calque_actif_est_charge_a_la_place_de_la_base(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, calque=5, reponses={
            self.CALQUE: _carto(shapes=[{"id": "k1", "type": "process", "color": "#4f46e5", "label": "Cal",
                                         "x": 0, "y": -100, "w": 120, "h": 60}],
                                connections=[]),
            self.LISTE: [{"id": 5, "name": "Hypothèse B"}],
            CHARGER: _carto(),
        })
        try:
            _attendre_chargement(page)
            page.wait_for_function("() => _calqueList.length === 1", timeout=3000)
            etat = page.evaluate(ETAT)
            assert etat["formes"] == ["k1"] and etat["calque"] == 5
            assert CHARGER not in page.lus
            assert page.evaluate("() => _calqueIsNew") is False
            badge = page.evaluate("""() => ({
              nom: (document.getElementById('calque-badge-name') || {}).textContent,
              vu: (document.getElementById('calque-badge') || {style: {}}).style.display })""")
            assert badge == {"nom": "Hypothèse B", "vu": "flex"}
        finally:
            page.close()

    def test_calque_absent_de_la_liste_prend_le_nom_generique(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, calque=5, reponses={
            self.CALQUE: _carto(), self.LISTE: {"calques": []},
        })
        try:
            _attendre_chargement(page)
            page.wait_for_function(
                "() => document.getElementById('calque-badge').style.display === 'flex'",
                timeout=3000)
            assert page.evaluate(
                "() => document.getElementById('calque-badge-name').textContent") == "Calque"
        finally:
            page.close()

    def test_calque_introuvable_retombe_sur_la_carto_de_base(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, calque=5, reponses={
            self.CALQUE: {"error": "calque supprimé"}, CHARGER: _carto(),
        })
        try:
            _attendre_chargement(page)
            etat = page.evaluate(ETAT)
            assert etat["formes"] == ["s1", "s2"]
            assert etat["calque"] is None
            assert CHARGER in page.lus and self.LISTE not in page.lus
        finally:
            page.close()

    def test_calque_injoignable_retombe_sur_la_carto_de_base(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, calque=5, reponses={
            self.CALQUE: "coupe", CHARGER: _carto(),
        })
        try:
            _attendre_chargement(page)
            assert page.evaluate(ETAT)["formes"] == ["s1", "s2"]
            assert page.erreurs == []
        finally:
            page.close()

    def test_calque_et_base_injoignables_laissent_la_page_vide(self, chromium, gabarit):
        page = ouvrir(chromium, gabarit, has_carto=True, calque=5, reponses={
            self.CALQUE: {"error": "x"}, CHARGER: "coupe",
        })
        try:
            page.wait_for_timeout(500)
            assert page.evaluate("() => state.shapes.length") == 0
            assert page.erreurs == []
        finally:
            page.close()


# ══════════════════════════════════════════════════════════════════════════
# bindProps : le panneau de propriétés, branché par init() sur la vraie page
# ══════════════════════════════════════════════════════════════════════════

DECOR = """(spec) => {
  state = {
    bands: [{ id: 'b1', label: 'Une', color: '#ff0000', height: 900 }],
    shapes: [
      { id: 's1', type: 'process', label: 'A', labelKey: 'k.a', x: 100, y: -100, w: 120, h: 60 },
      { id: 's2', type: 'process', label: 'B', x: 400, y: -100, w: 120, h: 60 },
      { id: 's3', type: 'decision', label: '?', x: 700, y: -100, w: 80, h: 80 },
      { id: 'r1', type: 'start-end', label: '', x: 100, y: 200, w: 100, h: 40 },
    ],
    connections: [
      { id: 'c1', fromId: 's1', toId: 's2', label: 'x', color: '#333', style: 'solid' },
      { id: 'c2', fromId: 's2', toId: 's3', label: 'y', color: '#333', style: 'solid',
        mirrorConnId: 'c3', routing: 'orthogonal' },
      { id: 'c3', fromId: 's3', toId: 's1', label: 'y', color: '#333', style: 'solid' },
    ],
    groups: [{ id: 50, label: 'G', color: '#cccccc', shapeIds: ['s1', 's2'] }],
    showBands: true, bandWidth: 2000, nextId: 100,
  };
  state.shapes.forEach(s => { if (s.type === 'process') updateShapeColor(s); });
  _liaisonByActivityId = {};
  clearSelection(); selectedConn = null; selectedGroup = null;
  addCornerMode = false; addCornerConnId = null; canvas.style.cursor = '';
  document.getElementById('btn-add-corner')?.classList.remove('active');
  history = [JSON.stringify(state)]; histIndex = 0; isDirty = false;
  if (spec.formes) for (const id of spec.formes) selectedShapes.add(id);
  if (spec.fleche) selectedConn = spec.fleche;
  if (spec.groupe) selectedGroup = spec.groupe;
  render(); updateProps();
}"""


def _poser(page, formes=None, fleche=None, groupe=None):
    page.evaluate(DECOR, {"formes": formes, "fleche": fleche, "groupe": groupe})


def _saisir(page, champ, valeur, evt="input"):
    page.evaluate("""([id, v, e]) => { const el = document.getElementById(id);
      el.value = v; el.dispatchEvent(new Event(e, { bubbles: true })); }""",
                  [champ, valeur, evt])


def _cliquer(page, bouton):
    page.evaluate("(id) => document.getElementById(id).click()", bouton)


def _forme(page, i):
    return page.evaluate("(i) => state.shapes.find(s => s.id === i) || null", i)


def _fleche(page, i):
    return page.evaluate("(i) => state.connections.find(c => c.id === i) || null", i)


def _hist(page):
    return page.evaluate("() => history.length")


@pytest.fixture(scope="module")
def panneau(chromium, gabarit):
    page = ouvrir(chromium, gabarit)
    page.wait_for_timeout(200)
    yield page
    page.close()


@pytest.fixture(autouse=False)
def propre(panneau):
    panneau.erreurs.clear()
    del panneau.ecrits[:]
    yield panneau
    assert panneau.erreurs == [], panneau.erreurs[:2]


class TestProprietesDeForme:
    def test_le_libelle_s_ecrit_sur_toutes_les_formes_choisies(self, propre):
        _poser(propre, formes=["s1", "s2"])
        _saisir(propre, "prop-label", "Valider")
        assert _forme(propre, "s1")["label"] == "Valider"
        assert _forme(propre, "s2")["label"] == "Valider"
        assert _forme(propre, "s3")["label"] == "?"

    def test_un_libelle_saisi_oublie_sa_cle_de_traduction(self, propre):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-label", "Texte libre")
        assert "labelKey" not in _forme(propre, "s1")

    def test_un_renvoi_prend_la_couleur_de_l_activite_qu_il_nomme(self, propre):
        _poser(propre, formes=["r1"])
        couleur_b = _forme(propre, "s2")["color"]
        _saisir(propre, "prop-label", "  b ")
        r = _forme(propre, "r1")
        assert r["color"] == couleur_b and r["textColor"] == "#ffffff"

    def test_un_renvoi_sans_correspondance_redevient_blanc(self, propre):
        _poser(propre, formes=["r1"])
        _saisir(propre, "prop-label", "Inconnue")
        r = _forme(propre, "r1")
        assert r["color"] == "#ffffff" and r["textColor"] == "#000000"

    def test_saisir_n_ecrit_pas_l_historique_valider_si(self, propre):
        _poser(propre, formes=["s1"])
        avant = _hist(propre)
        _saisir(propre, "prop-label", "Z")
        assert _hist(propre) == avant
        _saisir(propre, "prop-label", "Z", evt="change")
        assert _hist(propre) == avant + 1
        assert propre.evaluate("() => isDirty") is True

    @pytest.mark.parametrize("texte,bloque", [("a\nb\nc\nd", True), ("a\nb\nc", False)])
    def test_entree_est_bloquee_a_partir_de_quatre_lignes(self, propre, texte, bloque):
        _poser(propre, formes=["s1"])
        r = propre.evaluate("""(t) => { const el = document.getElementById('prop-label');
          el.value = t;
          const ev = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true });
          el.dispatchEvent(ev); return ev.defaultPrevented; }""", texte)
        assert r is bloque

    def test_une_autre_touche_n_est_jamais_bloquee(self, propre):
        _poser(propre, formes=["s1"])
        assert propre.evaluate("""() => { const el = document.getElementById('prop-label');
          el.value = 'a\\nb\\nc\\nd';
          const ev = new KeyboardEvent('keydown', { key: 'a', cancelable: true });
          el.dispatchEvent(ev); return ev.defaultPrevented; }""") is False

    @pytest.mark.parametrize("couleur,texte", [("#111111", "#ffffff"), ("#fefefe", "#374151")])
    def test_la_couleur_de_fond_choisit_un_texte_lisible(self, propre, couleur, texte):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-color", couleur)
        s = _forme(propre, "s1")
        assert s["color"] == couleur and s["textColor"] == texte

    def test_la_couleur_du_texte_se_regle_seule(self, propre):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-text-color", "#123456")
        assert _forme(propre, "s1")["textColor"] == "#123456"

    @pytest.mark.parametrize("saisie,attendu", [("250", 250), ("10", 60), ("", 60)])
    def test_la_largeur_ne_descend_pas_sous_60(self, propre, saisie, attendu):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-width", saisie)
        assert _forme(propre, "s1")["w"] == attendu

    @pytest.mark.parametrize("saisie,attendu", [("90", 90), ("5", 40), ("", 40)])
    def test_la_hauteur_ne_descend_pas_sous_40(self, propre, saisie, attendu):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-height", saisie)
        assert _forme(propre, "s1")["h"] == attendu

    @pytest.mark.parametrize("saisie,attendu", [("18", 18), ("2", 8), ("99", 40), ("", 13)])
    def test_la_taille_de_police_est_bornee(self, propre, saisie, attendu):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-font-size", saisie)
        assert _forme(propre, "s1")["fontSize"] == attendu

    def test_le_contour_ne_touche_que_les_activites(self, propre):
        _poser(propre, formes=["s1", "s3"])
        _saisir(propre, "prop-stroke-color", "#00ff00")
        s1, s3 = _forme(propre, "s1"), _forme(propre, "s3")
        assert s1["strokeColor"] == "#00ff00" and s1["customStroke"] is True
        assert "customStroke" not in s3

    def test_la_couleur_de_validation_s_ecrit(self, propre):
        _poser(propre, formes=["s1"])
        _saisir(propre, "prop-validation-color", "#abcdef")
        assert _forme(propre, "s1")["validationColor"] == "#abcdef"


class TestPastilleDeValidation:
    def _cocher(self, page, oui):
        page.evaluate("""(oui) => { const el = document.getElementById('prop-validation-enabled');
          el.checked = oui; el.dispatchEvent(new Event('change')); }""", oui)

    def test_cocher_pose_la_pastille_et_sa_couleur_par_defaut(self, propre):
        _poser(propre, formes=["s1"])
        avant = _hist(propre)
        self._cocher(propre, True)
        s = _forme(propre, "s1")
        assert s["validationBadge"] is True
        assert s["validationColor"].lower() == propre.evaluate(
            "() => document.getElementById('prop-validation-color').value").lower()
        assert propre.evaluate("() => document.getElementById('prop-validation-color').disabled") is False
        assert _hist(propre) == avant + 1

    def test_cocher_garde_une_couleur_deja_choisie(self, propre):
        _poser(propre, formes=["s1"])
        propre.evaluate("() => { state.shapes[0].validationColor = '#010203'; }")
        self._cocher(propre, True)
        assert _forme(propre, "s1")["validationColor"] == "#010203"

    def test_decocher_retire_la_pastille_et_grise_la_couleur(self, propre):
        _poser(propre, formes=["s1"])
        self._cocher(propre, True)
        self._cocher(propre, False)
        assert _forme(propre, "s1")["validationBadge"] is False
        assert propre.evaluate("() => document.getElementById('prop-validation-color').disabled") is True


class TestSousTypeEtVariante:
    def test_le_bouton_extco_change_le_sous_type_des_activites_seulement(self, propre):
        _poser(propre, formes=["s1", "s3"])
        avant = _hist(propre)
        _cliquer(propre, "subtype-btn-extco")
        assert _forme(propre, "s1")["subtype"] == "extco"
        assert "subtype" not in _forme(propre, "s3")
        assert _hist(propre) == avant + 1

    def test_le_bouton_normal_ramene_l_activite(self, propre):
        _poser(propre, formes=["s1"])
        _cliquer(propre, "subtype-btn-extco")
        _cliquer(propre, "subtype-btn-normal")
        assert _forme(propre, "s1")["subtype"] == "normal"

    def test_le_bouton_externe_n_existe_pas_dans_l_editeur(self, propre):
        """`bindProps` branche `subtype-btn-external` avec `?.` : le gabarit de
        l'éditeur ne le porte plus (seul le visualiseur le garde, vide). Le
        sous-type « externe » ne se pose donc plus depuis le panneau."""
        assert propre.evaluate("() => document.getElementById('subtype-btn-external')") is None

    def test_la_variante_de_couleur_est_appliquee(self, propre):
        _poser(propre, formes=["s1"])
        fidele = _forme(propre, "s1")["color"]
        _cliquer(propre, "variant-btn-1")
        s = _forme(propre, "s1")
        assert s["colorVariant"] == 1
        _cliquer(propre, "variant-btn-0")
        s0 = _forme(propre, "s1")
        assert s0["colorVariant"] == 0 and s0["color"] == fidele

    def test_supprimer_la_forme_emporte_ses_fleches_et_son_groupe(self, propre):
        _poser(propre, formes=["s1"])
        _cliquer(propre, "prop-delete-shape")
        assert _forme(propre, "s1") is None
        assert propre.evaluate("() => state.connections.map(c => c.id)") == ["c2"]
        assert propre.evaluate("() => state.groups[0].shapeIds") == ["s2"]
        assert propre.evaluate("() => selectedShapes.size") == 0


class TestLibelleDeLiaison:
    LIAISON = """(lbl) => { _liaisonByActivityId['s1'] = { id: 77, display_label: lbl }; }"""

    def test_le_libelle_est_mis_a_jour_tout_de_suite_puis_envoye_une_fois(self, propre):
        _poser(propre, formes=["s1"])
        propre.evaluate(self.LIAISON, "ancien")
        _saisir(propre, "prop-liaison-label", " Vers Achats ")
        _saisir(propre, "prop-liaison-label", " Vers Achats 2 ")
        assert propre.evaluate("() => _liaisonByActivityId['s1'].display_label") == "Vers Achats 2"
        assert propre.ecrits == []
        propre.wait_for_timeout(900)
        assert len(propre.ecrits) == 1, propre.ecrits
        methode, chemin, corps = propre.ecrits[0]
        assert (methode, chemin) == ("PATCH", "/cartography/api/liaisons/77")
        assert json.loads(corps) == {"display_label": "Vers Achats 2"}

    def test_un_libelle_vide_est_envoye_comme_absent(self, propre):
        _poser(propre, formes=["s1"])
        propre.evaluate(self.LIAISON, "ancien")
        _saisir(propre, "prop-liaison-label", "   ")
        propre.wait_for_timeout(900)
        assert json.loads(propre.ecrits[-1][2]) == {"display_label": None}

    def test_une_activite_sans_liaison_n_envoie_rien(self, propre):
        _poser(propre, formes=["s2"])
        _saisir(propre, "prop-liaison-label", "x")
        propre.wait_for_timeout(900)
        assert propre.ecrits == []

    def test_sans_selection_rien_n_est_envoye(self, propre):
        _poser(propre)
        propre.evaluate(self.LIAISON, "ancien")
        _saisir(propre, "prop-liaison-label", "x")
        propre.wait_for_timeout(900)
        assert propre.ecrits == []
        assert propre.evaluate("() => _liaisonByActivityId['s1'].display_label") == "ancien"


class TestProprietesDeFleche:
    def _style(self, page, valeur):
        page.evaluate("""(v) => { const r = document.querySelector(
          'input[name="conn-style"][value="' + v + '"]');
          r.checked = true; r.dispatchEvent(new Event('change')); }""", valeur)

    def test_le_style_de_trait_suit_jusqu_au_miroir(self, propre):
        _poser(propre, fleche="c2")
        self._style(propre, "dashed")
        assert _fleche(propre, "c2")["style"] == "dashed"
        assert _fleche(propre, "c3")["style"] == "dashed"

    def test_le_style_sans_miroir_ne_touche_que_la_fleche(self, propre):
        _poser(propre, fleche="c1")
        self._style(propre, "dashed")
        assert _fleche(propre, "c1")["style"] == "dashed"
        assert _fleche(propre, "c3")["style"] == "solid"

    def test_le_style_sans_fleche_choisie_ne_fait_rien(self, propre):
        _poser(propre)
        avant = _hist(propre)
        self._style(propre, "dashed")
        assert _hist(propre) == avant
        assert all(c["style"] == "solid" for c in propre.evaluate("() => state.connections"))

    def test_le_libelle_de_fleche_suit_jusqu_au_miroir(self, propre):
        _poser(propre, fleche="c2")
        _saisir(propre, "conn-label", "commande")
        assert _fleche(propre, "c2")["label"] == "commande"
        assert _fleche(propre, "c3")["label"] == "commande"

    def test_la_couleur_de_fleche_s_ecrit(self, propre):
        _poser(propre, fleche="c1")
        _saisir(propre, "conn-color", "#ff8800")
        assert _fleche(propre, "c1")["color"] == "#ff8800"

    def test_avancer_echange_avec_la_suivante(self, propre):
        _poser(propre, fleche="c1")
        _cliquer(propre, "btn-conn-forward")
        assert propre.evaluate("() => state.connections.map(c => c.id)") == ["c2", "c1", "c3"]

    def test_avancer_la_derniere_ne_fait_rien(self, propre):
        _poser(propre, fleche="c3")
        avant = _hist(propre)
        _cliquer(propre, "btn-conn-forward")
        assert propre.evaluate("() => state.connections.map(c => c.id)") == ["c1", "c2", "c3"]
        assert _hist(propre) == avant

    def test_reculer_echange_avec_la_precedente(self, propre):
        _poser(propre, fleche="c3")
        _cliquer(propre, "btn-conn-backward")
        assert propre.evaluate("() => state.connections.map(c => c.id)") == ["c1", "c3", "c2"]

    def test_reculer_la_premiere_ne_fait_rien(self, propre):
        _poser(propre, fleche="c1")
        _cliquer(propre, "btn-conn-backward")
        assert propre.evaluate("() => state.connections.map(c => c.id)") == ["c1", "c2", "c3"]

    def test_avancer_sans_fleche_choisie_ne_corrompt_pas_la_liste(self, propre):
        _poser(propre)
        _cliquer(propre, "btn-conn-forward")
        r = propre.evaluate("() => ({ ids: state.connections.map(c => c && c.id),"
                            " cles: Object.keys(state.connections) })")
        assert r == {"ids": ["c1", "c2", "c3"], "cles": ["0", "1", "2"]}

    def test_supprimer_la_fleche(self, propre):
        _poser(propre, fleche="c1")
        _cliquer(propre, "prop-delete-conn")
        assert _fleche(propre, "c1") is None
        assert propre.evaluate("() => selectedConn") is None


class TestAjouterUnAngle:
    def test_sur_une_fleche_orthogonale_le_mode_s_allume_puis_s_eteint(self, propre):
        _poser(propre, fleche="c2")
        _cliquer(propre, "btn-add-corner")
        r = propre.evaluate("""() => ({ mode: addCornerMode, cible: addCornerConnId,
          curseur: canvas.style.cursor,
          actif: document.getElementById('btn-add-corner').classList.contains('active') })""")
        assert r["mode"] is True and r["cible"] == "c2" and r["actif"] is True
        assert "crosshair" in r["curseur"]
        _cliquer(propre, "btn-add-corner")
        r = propre.evaluate("""() => ({ mode: addCornerMode, cible: addCornerConnId,
          curseur: canvas.style.cursor,
          actif: document.getElementById('btn-add-corner').classList.contains('active') })""")
        assert r == {"mode": False, "cible": None, "curseur": "", "actif": False}

    def test_sur_une_fleche_non_orthogonale_rien_ne_change(self, propre):
        _poser(propre, fleche="c1")
        _cliquer(propre, "btn-add-corner")
        assert propre.evaluate("() => addCornerMode") is False

    def test_sans_fleche_choisie_rien_ne_change(self, propre):
        _poser(propre)
        _cliquer(propre, "btn-add-corner")
        assert propre.evaluate("() => addCornerMode") is False


class TestProprietesDeGroupe:
    def test_renommer_le_groupe(self, propre):
        _poser(propre, groupe=50)
        avant = _hist(propre)
        _saisir(propre, "group-label-input", "Achats")
        assert propre.evaluate("() => state.groups[0].label") == "Achats"
        _saisir(propre, "group-label-input", "Achats", evt="change")
        assert _hist(propre) == avant + 1

    def test_recolorer_le_groupe(self, propre):
        _poser(propre, groupe=50)
        avant = _hist(propre)
        _saisir(propre, "group-color-input", "#00aaff")
        assert propre.evaluate("() => state.groups[0].color") == "#00aaff"
        _saisir(propre, "group-color-input", "#00aaff", evt="change")
        assert _hist(propre) == avant + 1

    def test_sans_groupe_choisi_la_saisie_ne_touche_rien(self, propre):
        _poser(propre)
        _saisir(propre, "group-label-input", "Achats")
        _saisir(propre, "group-color-input", "#00aaff")
        assert propre.evaluate("() => [state.groups[0].label, state.groups[0].color]") == \
            ["G", "#cccccc"]

    def test_supprimer_le_groupe_garde_ses_formes(self, propre):
        _poser(propre, groupe=50)
        _cliquer(propre, "prop-delete-group")
        assert propre.evaluate("() => state.groups.length") == 0
        assert propre.evaluate("() => selectedGroup") is None
        assert propre.evaluate("() => state.shapes.length") == 4


# ══════════════════════════════════════════════════════════════════════════
# Le visualiseur : même editor.js, panneau factice, lecture seule
# ══════════════════════════════════════════════════════════════════════════
# ⚠️ Les radios `conn-routing` et le bouton `subtype-btn-external` n'existent
# QUE dans le gabarit du visualiseur (cachés) : c'est le seul endroit où ces
# deux branches de `bindProps` sont branchées.

@pytest.fixture(scope="module")
def visu(chromium, gabarit_visu):
    page = ouvrir(chromium, gabarit_visu, chemin_page=VISU)
    page.wait_for_timeout(200)
    yield page
    page.close()


class TestVisualiseur:
    def test_le_visualiseur_demarre_sans_erreur_et_en_lecture_seule(self, visu):
        assert visu.erreurs == []
        assert visu.evaluate("() => window.OPTIQCARTO_READONLY") is True

    def test_le_trace_de_fleche_se_regle_depuis_les_radios(self, visu):
        _poser(visu, fleche="c1")
        visu.evaluate("""() => { const r = document.getElementById('conn-routing-ortho');
          r.checked = true; r.dispatchEvent(new Event('change')); }""")
        assert _fleche(visu, "c1")["routing"] == "orthogonal"
        assert visu.evaluate("() => history.length") == 2

    def test_le_trace_sans_fleche_choisie_ne_fait_rien(self, visu):
        _poser(visu)
        visu.evaluate("""() => { const r = document.getElementById('conn-routing-ortho');
          r.checked = true; r.dispatchEvent(new Event('change')); }""")
        assert _fleche(visu, "c1").get("routing") is None
        assert visu.evaluate("() => history.length") == 1

    def test_le_sous_type_externe_se_pose(self, visu):
        _poser(visu, formes=["s1"])
        _cliquer(visu, "subtype-btn-external")
        assert _forme(visu, "s1")["subtype"] == "external"

    def test_supprimer_ne_fait_rien_en_lecture_seule(self, visu):
        _poser(visu, formes=["s1"])
        _cliquer(visu, "prop-delete-shape")
        assert _forme(visu, "s1") is not None
        _poser(visu, fleche="c1")
        _cliquer(visu, "prop-delete-conn")
        assert _fleche(visu, "c1") is not None

    def test_le_visualiseur_n_ecrit_jamais(self, visu):
        assert visu.ecrits == []
