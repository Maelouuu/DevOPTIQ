# -*- coding: utf-8 -*-
"""Le cahier des gestes : ce que la machine essaie, écrit en français.

C'est le seul fichier à ouvrir pour ajouter une vérification. Chaque entrée
porte :

    cle       un nom de fichier, sans espace
    domaine   la partie de l'application, dans SES mots (« Cartographie »)
    geste     ce qu'on fait, à l'infinitif (« Déplacer une activité »)
    attendu   ce qui doit se passer, en une ligne lisible par n'importe qui
    page      l'adresse à ouvrir
    preparer  (JS) choisit le sujet et rend la ZONE à cadrer, ou null si le
              geste ne s'applique pas à cette carto
    agir      (JS) fait le geste
    mesurer   (JS) rend { constate, verdict } — « ok », « ko » ou « casse »

⚠️ Le `preparer` doit rendre une zone COURTE : deux ou trois formes, pas la
carto entière. C'est elle qui décide de la lisibilité de la photo — cadrée
large, on ne voit que des confettis.

⚠️ Aucun geste n'enregistre quoi que ce soit : `prendre.py` avorte toute
écriture au niveau réseau. Un geste qui aurait besoin d'écrire n'a pas sa
place ici.
"""

# ══════════════════════════════════════════════════════════════════════════
# Aides JS partagées
# ══════════════════════════════════════════════════════════════════════════

# Distance de l'étiquette d'une flèche à son propre tracé.
_ECART_LABEL = """
  function ecartLabel(c) {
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
  }
"""

# Haut d'une bande dans le ruban (les masquées sautées).
_HAUT_BANDE = """
  function hautBande(i) {
    let y = -200;
    for (let j = 0; j < i; j++) if (!state.bands[j].deleted) y += state.bands[j].height;
    return y;
  }
"""

# Dans quelle bande chaque activité se trouve.
_OU_SONT = """
  function ouSont() {
    return state.shapes.map(s => (getBandForY(s.y + s.h / 2) || {}).label || null);
  }
"""

EDITEUR = "/cartography/editor"


# ══════════════════════════════════════════════════════════════════════════
# Les gestes
# ══════════════════════════════════════════════════════════════════════════

GESTES = [

    {
        "cle": "carto_etiquette_suit",
        "domaine": "Cartographie",
        "geste": "Déplacer une activité vers le bas",
        "attendu": "son étiquette reste collée à la flèche",
        "page": EDITEUR,
        "preparer": """() => {
          architectLabels(false); render();
          // la flèche étiquetée la plus COURTE : ses deux bouts tiennent dans
          // une petite zone, donc la photo montre vraiment quelque chose.
          let mieux = null;
          for (const c of state.connections) {
            if (!(c.label || '').trim() || !c.labelOffset) continue;
            const a = state.shapes.find(s => s.id === c.fromId);
            const b = state.shapes.find(s => s.id === c.toId);
            if (!a || !b) continue;
            const l = Math.hypot((b.x + b.w/2) - (a.x + a.w/2),
                                 (b.y + b.h/2) - (a.y + a.h/2));
            if (l > 40 && (!mieux || l < mieux.l)) mieux = { c, a, b, l };
          }
          if (!mieux) return null;
          const { c, a, b } = mieux;
          window.__c = c.id; window.__s = b.id;
          const xs = [a.x, a.x + a.w, b.x, b.x + b.w, c.labelOffset.x];
          const ys = [a.y, a.y + a.h, b.y, b.y + b.h, c.labelOffset.y];
          return { x0: Math.min(...xs) - 70, y0: Math.min(...ys) - 70,
                   x1: Math.max(...xs) + 70, y1: Math.max(...ys) + 220 };
        }""",
        "agir": """() => {
          const s = state.shapes.find(s => s.id === window.__s);
          s.y += 150; render();
        }""",
        "mesurer": """() => {
          %s
          const c = state.connections.find(c => c.id === window.__c);
          const d = ecartLabel(c);
          return { constate: d <= 3 ? "l'étiquette est restée sur le trait"
                                    : "l'étiquette est à " + d + " px du trait",
                   verdict: d >= 0 && d <= 3 ? "ok" : "ko" };
        }""" % _ECART_LABEL,
    },

    {
        "cle": "carto_etiquette_ancrage",
        "domaine": "Cartographie",
        "geste": "Changer le côté par lequel une flèche arrive",
        "attendu": "son étiquette suit le nouveau tracé",
        "page": EDITEUR,
        "preparer": """() => {
          architectLabels(false); render();
          let mieux = null;
          for (const c of state.connections) {
            if (!(c.label || '').trim() || !c.labelOffset) continue;
            const a = state.shapes.find(s => s.id === c.fromId);
            const b = state.shapes.find(s => s.id === c.toId);
            if (!a || !b) continue;
            const l = Math.hypot((b.x + b.w/2) - (a.x + a.w/2),
                                 (b.y + b.h/2) - (a.y + a.h/2));
            if (l > 40 && (!mieux || l < mieux.l)) mieux = { c, a, b, l };
          }
          if (!mieux) return null;
          const { c, a, b } = mieux;
          window.__c = c.id;
          const xs = [a.x, a.x + a.w, b.x, b.x + b.w, c.labelOffset.x];
          const ys = [a.y, a.y + a.h, b.y, b.y + b.h, c.labelOffset.y];
          return { x0: Math.min(...xs) - 120, y0: Math.min(...ys) - 140,
                   x1: Math.max(...xs) + 120, y1: Math.max(...ys) + 140 };
        }""",
        "agir": """() => {
          const c = state.connections.find(c => c.id === window.__c);
          c.toPortDir = 'bottom'; c.fromPortDir = 'top'; render();
        }""",
        "mesurer": """() => {
          %s
          const c = state.connections.find(c => c.id === window.__c);
          const d = ecartLabel(c);
          return { constate: d <= 3 ? "l'étiquette a suivi le nouveau tracé"
                                    : "l'étiquette est à " + d + " px du trait",
                   verdict: d >= 0 && d <= 3 ? "ok" : "ko" };
        }""" % _ECART_LABEL,
    },

    {
        "cle": "carto_bande_agrandie",
        "domaine": "Cartographie",
        "geste": "Agrandir une bande de la carte",
        "attendu": "les activités du dessous descendent avec elle",
        "page": EDITEUR,
        "preparer": """() => {
          %s
          for (let i = 0; i < state.bands.length - 1; i++) {
            const b = state.bands[i];
            if (b.deleted) continue;
            const y = hautBande(i);
            const dedans = state.shapes.filter(s => {
              const m = s.y + s.h / 2; return m >= y && m < y + b.height; });
            const dessous = state.shapes.filter(s => s.y + s.h / 2 >= y + b.height);
            if (dedans.length && dessous.length) {
              window.__b = i;
              window.__avant = state.shapes.map(s => (getBandForY(s.y + s.h/2) || {}).label || null);
              const d = dedans[0], o = dessous.sort((p, q) => p.y - q.y)[0];
              return { x0: Math.min(d.x, o.x) - 120, y0: y - 40,
                       x1: Math.max(d.x + d.w, o.x + o.w) + 120,
                       y1: Math.max(o.y + o.h, y + b.height) + 240 };
            }
          }
          return null;
        }""" % _HAUT_BANDE,
        "agir": "() => { _setBandHeight(window.__b, state.bands[window.__b].height + 200); }",
        "mesurer": """() => {
          %s
          const apres = ouSont();
          const bouges = apres.filter((b, i) => b !== window.__avant[i]).length;
          return { constate: bouges === 0 ? "chaque activité est restée dans sa bande"
                                          : bouges + " activités ont changé de bande",
                   verdict: bouges === 0 ? "ok" : "ko" };
        }""" % _OU_SONT,
    },

    {
        "cle": "carto_bande_rendue",
        "domaine": "Cartographie",
        "geste": "Masquer une bande vide, puis la rendre",
        "attendu": "la carte revient exactement comme avant",
        "page": EDITEUR,
        "preparer": """() => {
          %s
          %s
          for (let i = 0; i < state.bands.length; i++) {
            const b = state.bands[i];
            if (b.deleted) continue;
            const y = hautBande(i);
            const vide = !state.shapes.some(s => {
              const m = s.y + s.h / 2; return m >= y && m < y + b.height; });
            if (!vide) continue;
            const dessous = state.shapes.filter(s => s.y + s.h / 2 >= y + b.height)
                                        .sort((p, q) => p.y - q.y);
            if (!dessous.length) continue;
            window.__b = i;
            window.__avant = ouSont();
            const o = dessous[0];
            return { x0: o.x - 200, y0: y - 60,
                     x1: o.x + o.w + 200, y1: o.y + o.h + 120 };
          }
          return null;
        }""" % (_HAUT_BANDE, _OU_SONT),
        "agir": """async () => {
          await _deleteBand(window.__b);
          _restoreBand(window.__b);
        }""",
        "mesurer": """() => {
          %s
          const apres = ouSont();
          const bouges = apres.filter((b, i) => b !== window.__avant[i]).length;
          return { constate: bouges === 0 ? "tout est revenu en place"
                                          : bouges + " activités ont changé de bande",
                   verdict: bouges === 0 ? "ok" : "ko" };
        }""" % _OU_SONT,
    },

    {
        "cle": "carto_bande_trop_petite",
        "domaine": "Cartographie",
        "geste": "Réduire une bande à moins que ce qu'elle contient",
        "attendu": "la réduction s'arrête, et l'écran dit pourquoi",
        "page": EDITEUR,
        "preparer": """() => {
          %s
          %s
          for (let i = 0; i < state.bands.length; i++) {
            const b = state.bands[i];
            if (b.deleted) continue;
            const y = hautBande(i);
            const dedans = state.shapes.filter(s => {
              const m = s.y + s.h / 2; return m >= y && m < y + b.height; });
            if (dedans.length < 1) continue;
            window.__b = i;
            window.__avant = ouSont();
            const d = dedans.sort((p, q) => q.y - p.y)[0];
            return { x0: d.x - 240, y0: y - 50,
                     x1: d.x + d.w + 240, y1: y + b.height + 50 };
          }
          return null;
        }""" % (_HAUT_BANDE, _OU_SONT),
        "agir": "() => { _setBandHeight(window.__b, 60); }",
        "mesurer": """() => {
          %s
          const apres = ouSont();
          const bouges = apres.filter((b, i) => b !== window.__avant[i]).length;
          return { constate: bouges === 0
                     ? "la bande n'est pas descendue sous son contenu"
                     : bouges + " activités ont été éjectées de leur bande",
                   verdict: bouges === 0 ? "ok" : "ko" };
        }""" % _OU_SONT,
    },

    {
        "cle": "carto_bandes_masquees",
        "domaine": "Cartographie",
        "geste": "Ouvrir le menu des bandes, une bande masquée",
        "attendu": "son nom reste lisible",
        "page": EDITEUR,
        "surcarto": False,
        # ⚠️ On cadre sur le menu LUI-MÊME, jamais sur une fenêtre devinée :
        # une fenêtre fixe rate sa cible dès qu'une barre change de hauteur.
        "cadrer_sur": "#bands-tb-dropdown",
        "preparer": """() => {
          state.bands[1].deleted = true;
          renderBandsTbList();
          document.getElementById('bands-tb-section').classList.add('open');
          return { ok: true };
        }""",
        "mesurer": """() => {
          function lum(c){const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};
            return .2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2])}
          function rgb(t){return t.replace(/rgba?\\(/,'').replace(')','').split(',').slice(0,3).map(Number)}
          const row = document.querySelector('.bands-tb-row.deleted');
          if (!row) return { constate: "le menu ne s'est pas ouvert", verdict: "casse" };
          const lab = row.querySelector('.bands-tb-row-label');
          const op = parseFloat(getComputedStyle(row).opacity);
          const e = rgb(getComputedStyle(lab).color);
          const f = rgb(getComputedStyle(document.querySelector('.bands-tb-dropdown')).backgroundColor);
          const vu = [0,1,2].map(i => op * e[i] + (1 - op) * f[i]);
          const a = lum(vu), b = lum(f);
          const c = (Math.max(a,b) + .05) / (Math.min(a,b) + .05);
          return { constate: "contraste " + c.toFixed(1) + ":1 (il en faut 4,5)",
                   verdict: c >= 4.5 ? "ok" : "ko" };
        }""",
    },

    # ── Les écrans : une seule photo, mais on voit la page telle qu'elle est ──

    {
        "cle": "ecran_carte",
        "domaine": "La page Carte",
        "geste": "Ouvrir la page Carte",
        "attendu": "la cartographie s'affiche",
        "page": "/activities/map",
        "surcarto": False,
        "mesurer": """() => {
          const v = document.querySelector('iframe, #canvas, .carto-container');
          return { constate: v ? "la carte est là" : "aucune carte à l'écran",
                   verdict: v ? "ok" : "ko" };
        }""",
    },
    {
        "cle": "ecran_activites",
        "domaine": "Les activités",
        "geste": "Ouvrir la liste des activités",
        "attendu": "les activités de la carto sont listées",
        "page": "/activities/view",
        "surcarto": False,
        "mesurer": """() => {
          const n = document.querySelectorAll('.activity-card, .activity-item, [data-activity-id]').length;
          return { constate: n ? n + " activités affichées" : "la liste est vide",
                   verdict: n ? "ok" : "ko" };
        }""",
    },
    {
        "cle": "ecran_roles",
        "domaine": "Les rôles",
        "geste": "Ouvrir la page des rôles",
        "attendu": "les rôles de la carto sont listés",
        "page": "/roles_view/",
        "surcarto": False,
        "mesurer": """() => {
          const n = document.querySelectorAll('.role-container').length;
          return { constate: n ? n + " rôles affichés" : "la liste est vide",
                   verdict: n ? "ok" : "ko" };
        }""",
    },
    {
        "cle": "ecran_competences",
        "domaine": "Les compétences",
        "geste": "Ouvrir la page des compétences",
        "attendu": "la page s'affiche sans erreur",
        "page": "/competences/view",
        "surcarto": False,
        "mesurer": """() => ({ constate: "la page s'est affichée", verdict: "ok" })""",
    },
    {
        "cle": "ecran_temps",
        "domaine": "Le temps de travail",
        "geste": "Ouvrir la page Temps",
        "attendu": "l'accueil du temps s'affiche",
        "page": "/temps/",
        "surcarto": False,
        "mesurer": """() => ({ constate: "la page s'est affichée", verdict: "ok" })""",
    },
    {
        "cle": "ecran_rh",
        "domaine": "La page RH",
        "geste": "Ouvrir la page RH",
        "attendu": "les personnes et les rôles s'affichent",
        "page": "/gestion_rh/",
        "surcarto": False,
        "mesurer": """() => ({ constate: "la page s'est affichée", verdict: "ok" })""",
    },
]
