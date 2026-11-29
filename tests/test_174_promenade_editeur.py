# tests/test_174_promenade_editeur.py
"""
LA PROMENADE : des gestes au hasard, des INVARIANTS après chacun.

⚠️⚠️ Un test de cas ne protège que de ce qu'on a pensé à écrire. Les trois
défauts signalés par le pilote le 29/11/2026 étaient dans du code en service
depuis des mois, relu plusieurs fois — personne n'avait pensé à les vérifier.
Écrire un cas de plus après chaque signalement ne change pas cela : on
rattrape toujours d'un coup de retard.

Un invariant, lui, ne décrit AUCUN geste. Il dit ce qui doit rester vrai quoi
qu'on fasse : « une étiquette est sur sa flèche », « une activité est dans la
bande où elle était », « aucune coordonnée n'est hors des nombres ». On tire
alors les gestes au hasard et on vérifie après chacun.

Mesuré : cette promenade attrape les TROIS défauts du 29/11 sans qu'aucun
n'ait été écrit pour eux — le label en 4 gestes, la restauration de bande en
94, la hauteur en 9. **Et elle en a trouvé un QUATRIÈME que personne n'avait
signalé** : réduire une bande sous la taille de son contenu éjectait ses
activités dans la bande suivante — ou dans AUCUNE, sous la dernière.

⚠️ Le hasard est à GRAINE FIXE : la même graine rejoue exactement la même
promenade. Un test instable ne se lit plus.

⚠️ Ces cas sautent là où Chromium n'est pas installé — voir test_173.
"""
import pytest

from test_173_editeur_carto_execute import editeur  # noqa: F401  (fixture)

# ══════════════════════════════════════════════════════════════════════════
# La promenade, en JavaScript : elle vit dans la page, avec l'éditeur.
# ══════════════════════════════════════════════════════════════════════════
PROMENADE = r"""(args) => {
  const [graine, pas] = args;
  // Hasard reproductible.
  let s = graine >>> 0;
  const rnd = () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
  const pick = a => a[Math.floor(rnd() * a.length)];
  const entre = (a, b) => a + Math.floor(rnd() * (b - a + 1));

  // ── décor : 4 bandes, 8 activités, 6 flèches étiquetées ──
  state.bands = [];
  for (let i = 0; i < 4; i++)
    state.bands.push({ id: 'b' + i, label: 'Bande ' + i,
                       color: ['#ff0000','#00aa00','#0000ff','#aa7700'][i],
                       height: 200 });
  state.shapes = [];
  for (let i = 0; i < 8; i++)
    state.shapes.push({ id: 's' + i, type: 'process', label: 'Act ' + i,
                        x: 200 + (i % 4) * 260, y: -150 + Math.floor(i / 4) * 200,
                        w: 140, h: 60 });
  state.connections = [];
  for (let i = 0; i < 6; i++)
    state.connections.push({ id: 'c' + i, fromId: 's' + i, toId: 's' + (i + 1),
                             label: 'flux ' + i, color: '#333', style: 'solid' });
  state.showBands = true; state.bandWidth = 2400;
  state.shapes.forEach(updateShapeColor);
  render();
  architectLabels(false);
  render();

  // ── LES INVARIANTS — ils ne décrivent aucun geste ──
  function invariants(ou) {
    const casses = [];

    // I1 — une étiquette est SUR sa flèche.
    for (const c of state.connections) {
      if (!(c.label || '').trim() || !c.labelOffset) continue;
      const pts = c._computedOrthopts;
      if (!pts || pts.length < 2) continue;
      let d = Infinity;
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        const dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy;
        if (l2 < 1e-6) continue;
        const t = Math.max(0, Math.min(1,
          ((c.labelOffset.x - a.x) * dx + (c.labelOffset.y - a.y) * dy) / l2));
        d = Math.min(d, Math.hypot(c.labelOffset.x - (a.x + t * dx),
                                   c.labelOffset.y - (a.y + t * dy)));
      }
      if (Number.isFinite(d) && d > 3)
        casses.push('I1 étiquette ' + c.id + ' à ' + Math.round(d) + ' px de sa flèche');
    }

    // I2 — une activité reste dans la bande où elle était.
    for (const sh of state.shapes) {
      const b = getBandForY(sh.y + sh.h / 2);
      if (sh._bandeAttendue && (!b || b.id !== sh._bandeAttendue))
        casses.push('I2 ' + sh.id + ' était dans ' + sh._bandeAttendue
                    + ', est dans ' + (b ? b.id : 'aucune'));
    }

    // I3 — aucune coordonnée hors des nombres : c'est ce qui FIGE la page
    //      (rect x="Infinity", circle cx="NaN") sans lever la moindre erreur.
    for (const sh of state.shapes)
      if (![sh.x, sh.y, sh.w, sh.h].every(Number.isFinite))
        casses.push('I3 ' + sh.id + ' a une coordonnée non finie');

    return casses.map(m => ou + ' | ' + m);
  }

  for (const sh of state.shapes) {
    const b = getBandForY(sh.y + sh.h / 2);
    sh._bandeAttendue = b ? b.id : null;
  }

  // ── les gestes, au hasard ──
  const trouve = [];
  let joues = 0;
  for (let n = 0; n < pas && trouve.length < 8; n++) {
    const geste = pick(['deplacer', 'redimensionner', 'masquer', 'rendre',
                        'hauteur', 'ancrage']);
    let quoi = geste;
    try {
      if (geste === 'deplacer') {
        const sh = pick(state.shapes);
        sh.x += entre(-200, 200); sh.y += entre(-120, 120);
        render();
        // déplacer change volontairement de bande : on re-mémorise
        const b = getBandForY(sh.y + sh.h / 2);
        sh._bandeAttendue = b ? b.id : null;
        quoi += ' ' + sh.id;
      } else if (geste === 'redimensionner') {
        const sh = pick(state.shapes);
        sh.w = Math.max(60, sh.w + entre(-60, 120));
        sh.h = Math.max(40, sh.h + entre(-20, 60));
        render();
        const b = getBandForY(sh.y + sh.h / 2);
        sh._bandeAttendue = b ? b.id : null;
        quoi += ' ' + sh.id;
      } else if (geste === 'masquer') {
        // ⚠️ une bande VIDE seulement : sur une bande pleine, _deleteBand
        // attend une pop-up que personne n'ouvrira ici.
        const i = state.bands.findIndex((b, j) => {
          if (b.deleted) return false;
          let y = -200;
          for (let k = 0; k < j; k++)
            if (!state.bands[k].deleted) y += state.bands[k].height;
          return !state.shapes.some(sh => {
            const m = sh.y + sh.h / 2; return m >= y && m < y + b.height; });
        });
        if (i < 0) continue;
        _deleteBand(i); quoi += ' ' + i;
      } else if (geste === 'rendre') {
        const i = state.bands.findIndex(b => b.deleted);
        if (i < 0) continue;
        _restoreBand(i); quoi += ' ' + i;
      } else if (geste === 'hauteur') {
        const i = entre(0, state.bands.length - 1);
        if (state.bands[i].deleted) continue;
        _setBandHeight(i, entre(80, 600)); quoi += ' ' + i;
      } else if (geste === 'ancrage') {
        const c = pick(state.connections);
        c.toPortDir = pick(['top', 'bottom', 'left', 'right']);
        c.fromPortDir = pick(['top', 'bottom', 'left', 'right']);
        render(); quoi += ' ' + c.id;
      }
    } catch (e) {
      trouve.push('geste ' + n + ' (' + quoi + ') a LEVÉ : ' + e.message);
      continue;
    }
    joues++;
    for (const c of invariants('geste ' + n + ' (' + quoi + ')'))
      if (trouve.length < 8) trouve.push(c);
  }
  return { joues, casses: trouve };
}"""

# ⚠️ Douze graines × 300 pas : c'est un RÉGLAGE MESURÉ, pas un chiffre rond.
# Les quatre défauts connus ont été remis un par un et comptés :
#
#   code actuel                   0 graine sur 12 déclenche — aucun faux positif
#   le label ne suit pas         12 / 12, dès le geste 0
#   la hauteur ne décale rien    12 / 12, au geste 61
#   la réduction éjecte          12 / 12, au geste 109
#   _restoreBand ne rend rien     5 / 12, au geste 271
#
# ⚠️ Le dernier dit la limite du procédé : le hasard attrape ce qu'il CROISE.
# À 200 pas et 3 graines — le premier réglage — il passait à côté. C'est
# pourquoi les cas nommés de test_173 restent : les deux filets se complètent,
# aucun ne suffit.
GRAINES = list(range(1, 13))
PAS = 300


class TestLaPromenade:
    @pytest.mark.parametrize("graine", GRAINES)
    def test_aucun_invariant_ne_casse(self, editeur, graine):  # noqa: F811
        r = editeur.evaluate(PROMENADE, [graine, PAS])
        assert not r["casses"], "\n".join(r["casses"])

    @pytest.mark.parametrize("graine", GRAINES[:3])
    def test_la_promenade_joue_VRAIMENT_des_gestes(self, editeur, graine):  # noqa: F811
        """⚠️ Garde-fou de volume : une promenade qui ne jouerait aucun geste
        verdirait sans rien lire. Mesuré, chaque graine en joue plus de 200
        (les autres sont sautés : pas de bande vide à masquer, rien à
        restaurer)."""
        r = editeur.evaluate(PROMENADE, [graine, PAS])
        assert r["joues"] >= 150, "%d gestes joués sur %d" % (r["joues"], PAS)

    def test_les_graines_donnent_des_promenades_DIFFERENTES(self, editeur):  # noqa: F811
        """Sinon trois graines ne valent qu'une."""
        comptes = {g: editeur.evaluate(PROMENADE, [g, 40])["joues"] for g in GRAINES}
        assert len(set(comptes.values())) > 1, comptes

    def test_la_meme_graine_rejoue_la_MEME_promenade(self, editeur):  # noqa: F811
        """Un test instable ne se lit plus."""
        a = editeur.evaluate(PROMENADE, [7, 60])
        b = editeur.evaluate(PROMENADE, [7, 60])
        assert a == b


# ══════════════════════════════════════════════════════════════════════════
# Le quatrième défaut — trouvé PAR la promenade, pas signalé
# ══════════════════════════════════════════════════════════════════════════

class TestReduireUneBandeNEjectePasSonContenu:
    """⚠️ `_setBandHeight` acceptait n'importe quelle hauteur ≥ 60. Réduire une
    bande sous la position de ses activités les faisait sortir par le bas :
    elles tombaient dans la bande suivante, ou dans AUCUNE sous la dernière.
    Personne ne l'avait signalé ; la promenade l'a trouvé en 109 gestes."""

    DECOR = """() => {
      state.bands = [
        { id: 'b1', label: 'Haut',   color: '#ff0000', height: 300 },
        { id: 'b2', label: 'Milieu', color: '#00ff00', height: 300 },
      ];
      state.shapes = [
        // midY = -200 + 240 + 30 = 70 → il faut au moins 271 px de bande
        { id: 's1', type: 'process', label: 'A', x: 300, y: 40, w: 120, h: 60 },
        { id: 's2', type: 'process', label: 'B', x: 300, y: 200, w: 120, h: 60 },
      ];
      state.connections = [];
      state.showBands = true; state.bandWidth = 2000;
      state.shapes.forEach(updateShapeColor);
      render();
      return getBandForY(state.shapes[0].y + 30).id;
    }"""

    def test_la_reduction_s_arrete_au_contenu(self, editeur):  # noqa: F811
        assert editeur.evaluate(self.DECOR) == "b1"
        editeur.evaluate("() => { _setBandHeight(0, 80); }")
        assert editeur.evaluate(
            "() => getBandForY(state.shapes[0].y + 30).id") == "b1"

    def test_la_hauteur_s_arrete_juste_au_dessus_du_contenu(self, editeur):  # noqa: F811
        editeur.evaluate(self.DECOR)
        editeur.evaluate("() => { _setBandHeight(0, 80); }")
        # haut = -200, midY de s1 = 70 → plancher = 70 - (-200) + 1 = 271
        assert editeur.evaluate("() => state.bands[0].height") == 271

    def test_une_bande_VIDE_se_reduit_librement(self, editeur):  # noqa: F811
        """Le plancher ne vaut que pour ce qu'elle contient."""
        editeur.evaluate(self.DECOR)
        editeur.evaluate("() => { state.shapes = []; render();"
                         " _setBandHeight(0, 80); }")
        assert editeur.evaluate("() => state.bands[0].height") == 80

    def test_l_utilisateur_est_PREVENU(self, editeur):  # noqa: F811
        """Une valeur qu'on refuse en silence se lit comme un champ cassé.
        ⚠️ Le harnais n'a pas de catalogue : `_L` y rend la CLÉ BRUTE. On
        l'injecte pour vérifier aussi que la hauteur retenue y passe — la
        présence de la clé dans les deux langues est tenue par test_89."""
        editeur.evaluate(self.DECOR)
        editeur.evaluate("""() => {
          window.OPTIQ_I18N = { 'editor.band_min': 'Ramenée à {0} px.' };
          window.__toasts = [];
          const vrai = showToast;
          window.showToast = m => { window.__toasts.push(m); };
          _setBandHeight(0, 80);
          window.showToast = vrai;
          window.OPTIQ_I18N = {};
        }""")
        toasts = editeur.evaluate("() => window.__toasts")
        assert toasts == ["Ramenée à 271 px."], toasts
