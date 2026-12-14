'use strict';

/* ══════════════════════════════════════════════════
   OptiqCarto — Éditeur SVG
   Dépendances chargées avant ce fichier :
     color-utils.js  — utilitaires couleur purs
     geometry.js     — géométrie & chemins SVG purs
     vsdx_importer.js
   ══════════════════════════════════════════════════ */

// Localisation : lit window.OPTIQ_I18N injecté par Flask, fallback = clé brute
const _L = (key, ...subs) => {
  const s = (window.OPTIQ_I18N && window.OPTIQ_I18N[key]) || key;
  return subs.length ? s.replace(/\{(\d+)\}/g, (_, i) => subs[i] ?? '') : s;
};

function getBandForY(midY) {
  let y = -200;
  for (const band of state.bands) {
    if (band.deleted) continue; // cohérent avec renderBands qui saute aussi les bandes supprimées
    if (midY >= y && midY < y + band.height) return band;
    y += band.height;
  }
  return null;
}

function updateShapeColor(s) {
  if (s.type === 'decision') { s.color = '#9ca3af'; s.textColor = bandTextColor('#9ca3af'); return; }
  if (s.type === 'start-end') return; // Renvoi : couleur gérée par _updateRenvoiColor
  if (s.subtype === 'extco') return; // Activité hachurée : couleur gérée manuellement uniquement
  const band = getBandForY(s.y + s.h / 2);
  if (!band) return;
  s.color = s.colorVariant === 1 ? bandMutedColor(band.color) : band.color;
  s.textColor = bandTextColor(s.color); // blanc ou noir selon luminance du fond
  if (s.type === 'process' && !s.customStroke) {
    s.strokeColor = darkenColor(band.color, 0.65);
  }
  state.connections.forEach(c => { if (c.fromId === s.id) c.color = s.color; });
}

// Renvoi : colorier le cercle selon le nom de l'activité correspondante
function _updateRenvoiColor(s) {
  const label = (s.label || '').trim().toLowerCase();
  if (!label) { s.color = '#ffffff'; s.textColor = '#000000'; return; }
  const match = state.shapes.find(
    o => o.id !== s.id && o.type === 'process' &&
         (o.label || '').trim().toLowerCase() === label
  );
  if (match) { s.color = match.color; s.textColor = '#ffffff'; }
  else        { s.color = '#ffffff';   s.textColor = '#000000'; }
}

// Quand une activité B se connecte à un Renvoi R1 (flèche entrante dans R1) :
// → crée automatiquement un second Renvoi coloré comme B, positionné près de
//   l'activité A (celle que R1 référence via son label), et le connecte à A.
function _checkRenvoiAutoLink(fromShapeId, toShapeId) {
  const actB   = state.shapes.find(s => s.id === fromShapeId); // source = activité
  const renvoi = state.shapes.find(s => s.id === toShapeId);   // cible  = renvoi
  if (!actB || !renvoi) return;
  if (actB.type !== 'process' || renvoi.type !== 'start-end') return;

  const renvoiLabel = (renvoi.label || '').trim().toLowerCase();
  if (!renvoiLabel) return;

  const actA = state.shapes.find(
    s => s.type === 'process' && s.id !== fromShapeId &&
         (s.label || '').trim().toLowerCase() === renvoiLabel
  );
  if (!actA) return;

  // Idempotency: abort if R2 (label = actB, connected to actA) already exists
  const actBLabel = (actB.label || '').trim().toLowerCase();
  if (state.shapes.some(s =>
      s.type === 'start-end' && s.id !== renvoi.id &&
      (s.label || '').trim().toLowerCase() === actBLabel &&
      state.connections.some(c => c.fromId === s.id && c.toId === actA.id)
  )) return;

  // Connexion originale actB → renvoi (vient d'être créée juste avant l'appel)
  const origConn = state.connections.find(c => c.fromId === fromShapeId && c.toId === toShapeId);

  // Créer R2 à gauche de A — écart calculé pour que le label de connexion soit visible
  const R2W = SHAPE_DEFAULTS['start-end'].w;
  const R2H = SHAPE_DEFAULTS['start-end'].h;
  const _connLabel = origConn ? (origConn.label || '') : '';
  const _labelPx   = Math.max(80, _connLabel.length * 7 + 90); // 7px/char + corners + margin
  const r2x = Math.max(INDEX_W_SVG + 4, Math.round(actA.x - R2W - _labelPx));
  const r2y = Math.round(actA.y + actA.h / 2 - R2H / 2);
  const r2 = {
    id: state.nextId++,
    type: 'start-end',
    x: r2x, y: r2y, w: R2W, h: R2H,
    label:          actB.label || '',
    color:          actB.color,
    textColor:      '#ffffff',
    strokeColor:    '',
    validationBadge: false,
    validationColor: '#4DB868',
    fontSize:       SHAPE_DEFAULTS['start-end'].fontSize,
    colorVariant:   0,
    subtype:        'normal',
  };
  state.shapes.push(r2);

  // Connexion R2 → A — même style et label que la connexion originale
  if (!wouldBeBackwards(r2.id, actA.id) &&
      !state.connections.some(c => c.fromId === r2.id && c.toId === actA.id)) {
    const mirrorConn = {
      id:       state.nextId++,
      fromId:   r2.id,
      toId:     actA.id,
      style:    origConn ? origConn.style  : 'solid',
      routing:  'orthogonal',
      color:    actB.color,
      label:    origConn ? origConn.label  : '',
      mirrorConnId: origConn ? origConn.id : null,
    };
    if (origConn) origConn.mirrorConnId = mirrorConn.id;
    state.connections.push(mirrorConn);
  }
}

// ── Défauts par type de forme ─────────────────────
function _defaultBands() {
  // Gabarit proposé à la création d'une carto. `key` = entrée du catalogue de
  // traduction : le libellé est réécrit à chaque ouverture tant que la bande n'a
  // pas été renommée à la main (cf. _applyTemplateI18n).
  return [
    { id:  0, key: 'client',        color: '#FFFFFF', fontSize: 11, height: 100 },
    { id:  1, key: 'market',        color: '#C00000', fontSize: 11, height: 220, deleted: true },
    { id:  2, key: 'sales',         color: '#FF0000', fontSize: 11, height: 220 },
    { id:  3, key: 'admin',         color: '#92D050', fontSize: 11, height: 220 },
    { id:  4, key: 'purchasing',    color: '#4F6228', fontSize: 11, height: 220, deleted: true },
    { id:  5, key: 'project',       color: '#95B3D7', fontSize: 11, height: 220 },
    { id:  6, key: 'design',        color: '#548DD4', fontSize: 11, height: 220 },
    { id:  7, key: 'methods',       color: '#365F91', fontSize: 11, height: 220, deleted: true },
    { id:  8, key: 'satisfaction',  color: '#FFFF00', fontSize: 11, height: 220, deleted: true },
    { id:  9, key: 'quality',       color: '#5F497A', fontSize: 11, height: 220, deleted: true },
    { id: 10, key: 'production',    color: '#0070C0', fontSize: 11, height: 220 },
    { id: 11, key: 'planning',      color: '#FF9900', fontSize: 11, height: 220 },
    { id: 12, key: 'tech_analysis', color: '#984806', fontSize: 11, height: 220 },
    { id: 13, key: 'logistics',     color: '#CC9900', fontSize: 11, height: 220 },
    { id: 14, key: 'steering',      color: '#D9D9D9', fontSize: 11, height: 220 },
    { id: 15, key: 'talents',       color: '#92D050', fontSize: 11, height: 220, deleted: true },
    // Index vert pastel, corps blanc : bandeau lisible sans teinter la bande.
    { id: 17, key: 'network',       color: '#A9DFBF', bodyColor: '#FFFFFF', fontSize: 11, height: 220 },
    { id: 18, key: 'other',         color: '#A9DFBF', bodyColor: '#FFFFFF', fontSize: 11, height: 220 },
    { id: 16, key: 'supplier',      color: '#FFFFFF', fontSize: 11, height: 100 },
  ].map(b => Object.assign({}, b, { label: _L('editor.dband.' + b.key) }));
}

// Le texte pré-rempli d'une forme suit la langue de l'interface : `labelKey`
// reste posée sur la forme tant que son texte n'a pas été retouché.
const SHAPE_DEFAULTS = {
  process:     { labelKey: 'editor.shape_activity',    color: '#22c55e', textColor: '#ffffff', validationBadge: false, validationColor: '#4DB868', w: 130, h: 90,  fontSize: 18, subtype: 'normal' },
  'start-end': { labelKey: 'editor.shape_renvoi',      color: '#ffffff', textColor: '#000000', validationBadge: false, validationColor: '#4DB868', w: 90,  h: 90,  fontSize: 13, subtype: 'normal' },
  special:     { labelKey: 'editor.shape_subactivity', color: '#f59e0b', textColor: '#ffffff', validationBadge: false, validationColor: '#4DB868', w: 130, h: 90,  fontSize: 13, subtype: 'normal' },
  decision:    { labelKey: 'editor.shape_decision',    color: '#9ca3af', textColor: '#ffffff', validationBadge: false, validationColor: '#4DB868', w: 100, h: 100, fontSize: 13, subtype: 'normal' },
};
Object.values(SHAPE_DEFAULTS).forEach(d => { d.label = _L(d.labelKey); });

// Réécrit les libellés du gabarit dans la langue courante. On le fait à
// L'OUVERTURE plutôt qu'au rendu : `label` part tel quel vers la base
// (_sync_carto_to_db), qui ne saurait pas résoudre une clé de traduction.
function _applyTemplateI18n(st) {
  if (!st) return;
  (st.bands  || []).forEach(b => { if (b.key)      b.label = _L('editor.dband.' + b.key); });
  (st.shapes || []).forEach(s => { if (s.labelKey) s.label = _L(s.labelKey); });
}

const HINTS = {
  select:    'Clic = sélectionner · Glisser = déplacer · Double-clic = éditer texte · Suppr = supprimer',
  connect:   'Cliquez sur la forme source, puis sur la forme destination · Échap = annuler',
  process:   'Cliquez sur le canevas pour placer l\'activité',
  'start-end': 'Cliquez sur le canevas pour placer un renvoi',
  special:   'Cliquez sur le canevas pour placer le résultat',
};

// ── État principal ────────────────────────────────
let state = {
  shapes: [],
  connections: [],
  groups: [],   // { id, label, shapeIds:[], color:'#b3a0ff' }
  bands: _defaultBands(),
  showBands: true,
  showLegend: false,
  nextId: 100,
  bandWidth: 3200,
  defaultRouting: 'orthogonal',
};

let history = [JSON.stringify(state)];
let histIndex = 0;

// ── Viewport ──────────────────────────────────────
// vpScale=0.5 → affichage "100%" (×200 dans la status bar)
let vpX = 0, vpY = 280, vpScale = 0.5;
// Sensibilité zoom (% par cran de molette) — persistée en localStorage
let _zoomSens = Math.max(3, Math.min(30, parseFloat(localStorage.getItem('optiqcarto-zoom-sens') || '12')));

// ── Interaction ───────────────────────────────────
let tool = 'select';
let selectedShapes = new Set();
let lassoMode  = false;
let lassoDrag  = null; // { startSX, startSY, curSX, curSY }
let selectedConn = null;
let selectedBand = null;        // id de la bande sélectionnée
let connecting = null;          // { fromId }
let hoverShapeId = null;        // pour affichage ports
let isDragging = false;
let dragData = null;            // { shapes: [{id,ox,oy}], mx, my }
let isPanning = false;
let panStart = null;            // { sx, sy, vpX, vpY }
let isResizingBandWidth = false;
let isResizingBandHeight = false;
let bandHeightResizingId = null;
let bandHeightStartY = 0;
let bandHeightStartValue = 0;
let bandResizeShapeStarts = []; // [{shape, startY}] for shapes below the resized band
let bandResizeMinHeight   = 60; // computed from band content at start of resize
let edgeScrollVX = 0, edgeScrollVY = 0;
let edgeScrollRaf = null;
// Délai d'immobilité avant que le défilement par les bords s'active (évite les
// déplacements involontaires en passant la souris vers le menu du haut).
let edgeDwellTimer = null;
let edgePendingVX = 0, edgePendingVY = 0;
let spaceDown = false;
let labelEditing = null;        // { shapeId }
let portDrag = null;            // { fromShapeId, fromPort:{x,y,dir} } — drag depuis un port
let connEndDrag = null;     // { connId, which:'from'|'to', curX, curY, snapShapeId, snapDir }
let bendDrag = null;        // legacy — kept for undo compat
let segDrag  = null;        // legacy — kept for undo compat
let cornerDrag = null;     // { connId, ptIdx, startX, startY, startPts }
let cornerSnapPreview = false; // true quand l'angle du coin draggé ≈ 180° (177–183°)
let addCornerMode = false;
let addCornerConnId = null;
let labelDrag = null;       // { connId, startLx, startLy, startX, startY }
let markerIds = new Map();      // "color-style" → markerId
const hatchIds = new Set();     // pattern IDs déjà créés dans les defs
let leftPanelOpen = false;
let propsOpen = false;
let isDirty = false;

// Points d'accroche de carto_sharing.js (carto commune). Un `let` de tête n'est
// pas exposé sur window : sans ces deux portes, le module de gouvernance devrait
// se raccrocher à des variables internes de l'éditeur.
window.getCartoState  = () => state;
window.markCartoSaved = () => { isDirty = false; };
// Le cadrage, piloté par la page qui embarque le viewer : la fenêtre
// d'examen des propositions montre deux cartos (avant / après) qui doivent
// partager le même cadre, et passer de l'une à l'autre ne doit pas le perdre.
window.cartoViewport = {
  get: () => ({ x: vpX, y: vpY, scale: vpScale }),
  set: (v) => {
    if (!v || !Number.isFinite(+v.x) || !Number.isFinite(+v.y)
        || !Number.isFinite(+v.scale) || +v.scale <= 0) return;
    vpX = +v.x; vpY = +v.y; vpScale = +v.scale;
    applyViewport();
  },
  bounds: () => _boundsForFit(),
  // Plancher bas : le cadre imposé sert aussi aux vignettes, où une grande
  // carto doit tenir ENTIÈRE.
  fit: (bornes) => fitView(bornes, 0.004),
};
let _autoSaveTimerId = null;
let _autoSaveToastInterval = null;
let activeCalqueId = null;
let _calqueIsNew = false;
let _baseStateForDiff = null;
let _calqueList = [];
let selectedGroup = null;
let groupHoverId  = null;   // groupe survolé : montre ses poignées de connexion
let groupHighlightId = null;
let expandedGroups = new Set();
let collapsedPiles = new Set(); // IDs of pile groups collapsed on canvas
// extco activity_id → { id, display_label, origin_entity_name }
let _liaisonByActivityId = {};
// ID de la forme à mettre en évidence (zoom-to-activity) — null = aucune
let _haloShapeId = null;

// ── Refs DOM ──────────────────────────────────────
const canvas    = document.getElementById('canvas');
const rootGroup = document.getElementById('root-group');
const gBands    = document.getElementById('g-bands');
const gLegend   = document.getElementById('g-legend');
const gGroups   = document.getElementById('g-groups');
const gConns    = document.getElementById('g-connections');
const gShapes   = document.getElementById('g-shapes');
const gHandles  = document.getElementById('g-handles');
const gUI       = document.getElementById('g-ui');
const gOverlay  = document.getElementById('g-overlay');
const gLasso    = document.getElementById('g-lasso');
const statusZoom = document.getElementById('status-zoom');
const labelEd   = document.getElementById('label-editor');

/* ══════════════════════════════════════════════════
   COORD TRANSFORMS
   ══════════════════════════════════════════════════ */

// Bornes du zoom — les MÊMES que la molette. `fitView` les ignorait, et un
// « ajuster » joué sur un canevas pas encore posé (largeur 0 : onglet caché,
// iframe repliée) rendait un facteur NUL. Tout ce qui divise par le zoom
// partait alors à l'infini. Mesuré : scale(0) → une forme déposée naissait à
// une abscisse non finie, la carto devenait invisible et le navigateur
// s'étranglait sur des attributs SVG « NaN ».
const ZOOM_MIN = 0.08, ZOOM_MAX = 6;

function screenToSVG(sx, sy) {
  const r = canvas.getBoundingClientRect();
  // ⚠️ Jamais de division par un zoom nul : le point rendu doit rester un point.
  const k = (Number.isFinite(vpScale) && vpScale > 0) ? vpScale : ZOOM_MIN;
  return {
    x: (sx - r.left - vpX) / k,
    y: (sy - r.top  - vpY) / k,
  };
}

function applyViewport() {
  // ⚠️ Dernier filet. Un `scale(0)` ou un `translate(NaN,NaN)` ne se voit pas
  // comme une erreur : la carto DISPARAÎT, le navigateur s'étrangle sur des
  // attributs SVG « NaN » et la page paraît gelée — sans qu'aucune exception
  // ne soit levée. Les chemins connus sont bouchés en amont (fitView borne son
  // facteur, screenToSVG ne divise plus par zéro, le dépôt refuse un point non
  // fini) ; celui-ci garantit qu'aucun chemin restant ne peut rendre la vue
  // illisible. On repart du cadrage par défaut plutôt que d'écrire l'absurde.
  if (!Number.isFinite(vpX) || !Number.isFinite(vpY)
      || !Number.isFinite(vpScale) || vpScale <= 0) {
    vpX = 0; vpY = 280; vpScale = 0.5;
  }
  rootGroup.setAttribute('transform', `translate(${vpX},${vpY}) scale(${vpScale})`);
  // vpScale 0.5 = "100%", 1.0 = "200%" (×200 pour que le défaut 50% s'affiche 100%)
  if (statusZoom) statusZoom.textContent = Math.round(vpScale * 200) + '%';
  if (window.__miniReady) renderMinimap();   // mini-carte (outil) — voir bloc MINIMAP
}

/* ══════════════════════════════════════════════════
   SVG HELPERS
   ══════════════════════════════════════════════════ */

function el(tag, attrs = {}, parent) {
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function txt(text, attrs = {}, parent) {
  const e = el('text', attrs, parent);
  e.textContent = text;
  return e;
}

/* ══════════════════════════════════════════════════
   ARROWHEAD MARKERS (dynamiques par couleur)
   ══════════════════════════════════════════════════ */

function ensureMarker(color) {
  if (markerIds.has(color)) return markerIds.get(color);
  const id = 'ah_' + color.replace('#', '');
  const defs = canvas.querySelector('defs');
  const marker = el('marker', {
    id,
    viewBox: '0 0 12 12',
    refX: '10',
    refY: '6',
    markerWidth: '7',
    markerHeight: '7',
    orient: 'auto-start-reverse',
  }, defs);
  el('path', { d: 'M1,1 L11,6 L1,11 Z', fill: color, stroke: 'none' }, marker);
  markerIds.set(color, id);
  return id;
}

/* ⚠️⚠️ DEUX forces, et la seconde existe pour le mode Connexions.
   Au repos, une hachure dit « cette activité vient d'une autre carto » sans
   crier : fond PASTEL, traits à 0,65 d'opacité. En mode Connexions tout le
   reste est éteint à `#e2e8f0` et la forme reçoit `s.color = bleu` — mais
   c'est la HACHURE qui la peint, pas `s.color` : le pastel bleu tombait
   presque sur le gris, et « on ne les voyait pas ressortir ».
   La hachure FORTE garde le signal (on voit que c'est hachuré) et le rend
   franc : fond blanc, traits pleins et plus épais. */
function ensureHatchPattern(vividHex, fort) {
  const id = 'hatch_' + (fort ? 'f_' : '') + vividHex.replace('#', '');
  if (hatchIds.has(id)) return id;
  const pastelHex = fort ? '#ffffff' : bandPastel(vividHex);
  const defs = canvas.querySelector('defs');
  const pattern = el('pattern', {
    id, width: '10', height: '10',
    patternUnits: 'userSpaceOnUse',
    patternTransform: 'rotate(45)',
  }, defs);
  el('rect', { width: '10', height: '10', fill: pastelHex }, pattern);
  el('line', { x1: '0', y1: '0', x2: '0', y2: '10',
    stroke: vividHex, 'stroke-width': fort ? '5' : '3.5',
    opacity: fort ? '1' : '0.65' }, pattern);
  hatchIds.add(id);
  return id;
}

/* ══════════════════════════════════════════════════
   SHAPE GEOMETRY (state-dependent)
   Fonctions pures (getPorts, hitShape, etc.) → geometry.js
   ══════════════════════════════════════════════════ */

function getGroupBounds(grp) {
  const PAD = 22, LABEL_H = 24;
  const shapes = state.shapes.filter(s => grp.shapeIds.includes(s.id));
  if (shapes.length === 0) return null;
  const xs = shapes.flatMap(s => [s.x, s.x + s.w]);
  const ys = shapes.flatMap(s => [s.y, s.y + s.h]);
  const gx = Math.min(...xs) - PAD;
  const gy = Math.min(...ys) - PAD - LABEL_H;
  const gw = Math.max(...xs) - Math.min(...xs) + PAD * 2;
  const gh = Math.max(...ys) - Math.min(...ys) + PAD * 2 + LABEL_H;
  return { x: gx, y: gy, w: gw, h: gh };
}

// Returns true if fromId→toId would be a "backwards" arrow (target is left of source)
function wouldBeBackwards(fromId, toId) {
  function getCX(id) {
    const s = state.shapes.find(s => s.id === id);
    if (s) return s.x + s.w / 2;
    const g = state.groups && state.groups.find(g => g.id === id);
    if (g) { const b = getGroupBounds(g); return b ? b.x + b.w / 2 : null; }
    return null;
  }
  const fx = getCX(fromId), tx = getCX(toId);
  if (fx === null || tx === null) return false;
  return tx < fx; // block only when target is strictly left of source
}

// Returns the X coordinate of a specific port on a shape (falls back to center X)
function _portX(shapeId, dir, t) {
  const s = state.shapes.find(s => s.id === shapeId);
  if (!s) return null;
  if (dir) {
    const p = getDetailedPorts(s).find(p => p.dir === dir && (t === undefined || Math.abs(p.t - t) < 0.02));
    if (p) return p.x;
  }
  return s.x + s.w / 2;
}

function getGroupPorts(grp) {
  const b = getGroupBounds(grp);
  if (!b) return null;
  const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
  return {
    top:    { x: cx,         y: b.y,         dir: 'top'    },
    bottom: { x: cx,         y: b.y + b.h,   dir: 'bottom' },
    left:   { x: b.x,         y: cy,          dir: 'left'   },
    right:  { x: b.x + b.w,  y: cy,          dir: 'right'  },
  };
}

// Ports de connexion d'un groupe : même ÉCART que ceux d'une activité
// (pas le même nombre). L'espacement suit SHAPE_DEFAULTS.process, la quantité
// est proportionnelle à la taille du groupe. Coordonnées alignées sur spreadPort
// (_halo = 0 pour un groupe), pour que le point dessiné = point d'ancrage réel.
function getGroupDetailedPorts(grpOrBounds) {
  const b = grpOrBounds && grpOrBounds.shapeIds ? getGroupBounds(grpOrBounds) : grpOrBounds;
  if (!b) return [];
  const STEP_X = SHAPE_DEFAULTS.process.w / 6; // écart top/bottom d'une activité (~21.7)
  const STEP_Y = SHAPE_DEFAULTS.process.h / 5; // écart left/right d'une activité (18)
  const nX = Math.max(1, Math.round(b.w / STEP_X));
  const nY = Math.max(1, Math.round(b.h / STEP_Y));
  const ports = [];
  for (let i = 0; i <= nX; i++) {
    const t = i / nX; // coins inclus (comme top/bottom d'une activité)
    ports.push({ x: b.x + b.w * t, y: b.y,        dir: 'top',    t });
    ports.push({ x: b.x + b.w * t, y: b.y + b.h,  dir: 'bottom', t });
  }
  for (let i = 1; i <= nY; i++) {
    const t = (i - 0.5) / nY; // en retrait des coins (comme left/right d'une activité)
    ports.push({ x: b.x,         y: b.y + b.h * t, dir: 'left',  t });
    ports.push({ x: b.x + b.w,   y: b.y + b.h * t, dir: 'right', t });
  }
  return ports;
}

function shapeAtPoint(px, py) {
  // Iterate reverse to hit top-most first
  for (let i = state.shapes.length - 1; i >= 0; i--) {
    if (hitShape(state.shapes[i], px, py)) return state.shapes[i];
  }
  return null;
}

// ── Les lignes croisées se superposent librement (pas de bridges) ──

/* ══════════════════════════════════════════════════
   RENDER — BANDS
   ══════════════════════════════════════════════════ */

const INDEX_W_SVG = 140; // Largeur SVG de la zone index des bandes (suit le pan/zoom)

function renderBands() {
  gBands.innerHTML = '';
  gUI.innerHTML = '';

  if (!state.showBands || state.bands.length === 0) return;

  let y = -200;
  const bw = state.bandWidth;

  for (const band of state.bands) {
    if (band.deleted) continue;
    const isSel = selectedBand === band.id;
    const g = el('g', {}, gBands);
    const bgColor = band.bodyColor || bandBgColor(band.color);

    // Fond de la bande → très pâle pour faire ressortir les formes
    el('rect', { x: 0, y, width: bw, height: band.height, fill: bgColor }, g);

    // ── Zone index (gauche) ────
    // On utilise band.color directement — pas de conversion via bandIndexColor
    // pour éviter que pastelToVivid() produise du gris sur les couleurs peu saturées.
    const idxColor = band.color || '#9ca3af';
    el('rect', {
      x: 0, y, width: INDEX_W_SVG, height: band.height,
      fill: isSel ? darkenColor(idxColor, 0.78) : idxColor,
      'data-band-index': band.id,
      cursor: 'pointer',
    }, g);

    // Séparateur droit de la zone index
    el('line', {
      x1: INDEX_W_SVG, y1: y, x2: INDEX_W_SVG, y2: y + band.height,
      stroke: darkenColor(idxColor, 0.72),
      'stroke-width': '3',
      'pointer-events': 'none',
    }, g);

    // Label multi-ligne de la bande — vertical (rotation -90°)
    {
      const cx = INDEX_W_SVG / 2, cy = y + band.height / 2;
      const fs = Math.min(band.fontSize || 11, 14);
      const charW = fs * 0.65;
      const charsPerLine = Math.max(5, Math.floor((band.height - 24) / charW));
      const lineH = fs * 1.4;
      const words = (band.label || '').split(' ');
      const lines = [];
      let cur = '';
      for (const w of words) {
        const test = cur ? cur + ' ' + w : w;
        if (test.length <= charsPerLine || !cur) { cur = test; }
        else { lines.push(cur); cur = w; }
      }
      if (cur) lines.push(cur);
      const tg = el('g', { transform: `rotate(-90, ${cx}, ${cy})`, 'pointer-events': 'none' }, g);
      const fill = bandTextColor(idxColor);
      lines.forEach((ln, li) => {
        const oy = (li - (lines.length - 1) / 2) * lineH;
        txt(ln.toUpperCase(), {
          x: cx, y: cy + oy,
          'text-anchor': 'middle', 'dominant-baseline': 'middle',
          fill, 'font-size': fs, 'font-family': 'Segoe UI, sans-serif',
          'font-weight': '700', 'letter-spacing': '0.8',
        }, tg);
      });
    }

    // Bordure basse
    el('line', {
      x1: 0, y1: y + band.height, x2: bw, y2: y + band.height,
      stroke: darkenColor(idxColor, 0.72), 'stroke-width': '3', 'pointer-events': 'none',
    }, g);

    // Poignée invisible de resize hauteur (sur/autour du trait bas)
    el('rect', {
      x: INDEX_W_SVG, y: y + band.height - 5,
      width: bw - INDEX_W_SVG, height: 10,
      fill: 'transparent',
      cursor: 'ns-resize',
      'data-type': 'band-height-resizer',
      'data-band-height-id': band.id,
    }, g);

    y += band.height;
  }

  // ── Contrôles UI (non-données carto) ──────────────────────
  const firstY = -200;
  const totalH = y - firstY;

  // Poignée de redimensionnement (droite)
  const rg = el('g', { 'data-type': 'band-resizer', cursor: 'ew-resize' }, gUI);
  el('rect', { x: bw - 8, y: firstY, width: 16, height: totalH, fill: 'rgba(59,130,246,0.05)' }, rg);
  el('line', {
    x1: bw, y1: firstY, x2: bw, y2: y,
    stroke: 'rgba(59,130,246,0.45)', 'stroke-width': '2', 'stroke-dasharray': '5,4', 'pointer-events': 'none',
  }, rg);
  const midY = firstY + totalH / 2;
  [-14, -7, 0, 7, 14].forEach(dy => {
    el('circle', { cx: bw, cy: midY + dy, r: '2.5', fill: 'rgba(59,130,246,0.55)', 'pointer-events': 'none' }, rg);
  });

}

/* ══════════════════════════════════════════════════
   RENDER — LEGEND
   ══════════════════════════════════════════════════ */

function renderLegend() {
  gLegend.innerHTML = ''; // légende SVG vide — la légende est dans le left-panel HTML
}

/* ══════════════════════════════════════════════════
   MESURE DU TEXTE
   ══════════════════════════════════════════════════ */

/* ⚠️ Le texte se MESURE, il ne s'estime pas au nombre de caractères.
   Le fond blanc d'une étiquette de flèche était dimensionné à 6 px par
   caractère pour un texte rendu en 14 px — mesuré, un caractère en fait
   7,94 en moyenne. Les lettres qui dépassaient n'avaient donc plus rien
   derrière elles et tombaient sur le trait : c'est le « words are getting
   overlapped on the line if exceed than specific length » du pilote.
   Un SEUL contexte de canevas, réutilisé : measureText coûte moins d'une
   microseconde, mais en créer un par appel coûterait cher. */
let _mesureCtx = null;
function mesurerTexte(texte, police) {
  const t = String(texte == null ? '' : texte);
  if (_mesureCtx === null) {
    const cv = document.createElement('canvas');
    _mesureCtx = (cv.getContext && cv.getContext('2d')) || false;
  }
  // Sans canevas (très vieux navigateur), on retombe sur une estimation —
  // mais sur la bonne : 7,9 px par caractère à 14 px, pas 6.
  if (!_mesureCtx) return t.length * 7.9;
  _mesureCtx.font = police;
  return _mesureCtx.measureText(t).width;
}

/* ⚠️ Ces deux polices DOIVENT suivre ce que le rendu SVG écrit plus bas.
   Une mesure faite dans une autre police ne mesure rien. */
const POLICE_ETIQUETTE = '600 14px "Segoe UI", sans-serif';
// La pop-up de placement des losanges écrit plus petit, et en gras quand
// la flèche est mise en avant : on mesure dans la plus LARGE des deux.
const POLICE_PLACEMENT = '700 9.5px "Segoe UI", sans-serif';
function policeForme(taille) {
  return '700 ' + taille + 'px "Segoe UI", system-ui, sans-serif';
}
const MARGE_ETIQUETTE = 8;   // de chaque côté du texte d'une étiquette
const MARGE_FORME     = 10;  // marge intérieure d'une forme
const POLICE_MIN      = 10;  // plancher : en dessous, on pose une ellipse
const INTERLIGNE      = 1.32;

/* Largeur utile de la i-ème ligne sur n, dans cette forme.
   ⚠️ Un losange n'offre pas la même largeur partout : à la distance dy de son
   centre, sa demi-largeur vaut (w/2)·(1 − 2·dy/h). L'ancien code prenait
   0,52·w — la largeur à MI-HAUTEUR — pour TOUTES les lignes, si bien que
   celles du haut et du bas sortaient sur les côtés. C'est « in a diamond ». */
/* ⚠️ La marge est PROPORTIONNELLE : mesuré au banc, 10 px de chaque côté sur
   un renvoi de 50 px laissent 30 px de texte — 40 % de la forme donnée à du
   vide, et un mot courant n'y tient plus même à la police plancher. */
function _margeForme(s) {
  return Math.min(MARGE_FORME, s.w * 0.12, s.h * 0.12);
}

function _largeurUtile(s, i, n, taille) {
  const marge = _margeForme(s);
  if (s.type !== 'decision') return Math.max(0, s.w - 2 * marge);
  const lineH = taille * INTERLIGNE;
  const dy = Math.abs((i - (n - 1) / 2) * lineH) + lineH / 2;  // le bord le plus éloigné
  const demi = (s.w / 2) * Math.max(0, 1 - (2 * dy) / s.h);
  return Math.max(0, 2 * demi - 2 * marge);
}

/* Découpe le libellé en AU PLUS n lignes qui tiennent à cette taille.
   Rend null quand ça ne tient pas : l'appelant essaie alors une ligne de
   plus, puis une police plus petite. */
function _decouperDansForme(s, taille, n) {
  const mots = String(s.label || '').split(/\s+/).filter(Boolean);
  if (!mots.length) return [];
  const police = policeForme(taille);
  const lignes = [];
  let cur = '';
  for (const mot of mots) {
    const essai = cur ? cur + ' ' + mot : mot;
    if (mesurerTexte(essai, police) <= _largeurUtile(s, lignes.length, n, taille)) { cur = essai; continue; }
    if (!cur) return null;                       // un mot seul, déjà trop large
    lignes.push(cur);
    if (lignes.length >= n) return null;
    cur = mot;
    if (mesurerTexte(cur, police) > _largeurUtile(s, lignes.length, n, taille)) return null;
  }
  if (cur) lignes.push(cur);
  return lignes.length <= n ? lignes : null;
}

/* Le dernier recours : au plancher, on garde ce qui tient et on pose une
   ELLIPSE. ⚠️ L'ancien `wrapText` finissait par `.slice(0, 4)` — au-delà de
   quatre lignes, la fin du libellé DISPARAISSAIT sans rien dire. Un texte
   coupé doit se voir. */
function _couperAvecEllipse(s, taille, n) {
  const police = policeForme(taille);
  const mots = String(s.label || '').split(/\s+/).filter(Boolean);
  const lignes = [];
  let cur = '', i = 0;
  while (i < mots.length && lignes.length < n) {
    const essai = cur ? cur + ' ' + mots[i] : mots[i];
    if (!cur || mesurerTexte(essai, police) <= _largeurUtile(s, lignes.length, n, taille)) { cur = essai; i++; continue; }
    lignes.push(cur); cur = '';
  }
  if (cur && lignes.length < n) { lignes.push(cur); cur = ''; }
  if ((i < mots.length || cur) && lignes.length) {
    const dispo = _largeurUtile(s, lignes.length - 1, n, taille);
    let fin = lignes[lignes.length - 1];
    while (fin && mesurerTexte(fin + '…', police) > dispo) fin = fin.slice(0, -1);
    lignes[lignes.length - 1] = fin.replace(/\s+$/, '') + '…';
  }
  return lignes;
}

/* ⚠️ Trois défauts corrigés ensemble, dont un que personne n'avait signalé :
   1. la hauteur n'était JAMAIS vérifiée — 4 lignes à 18 px font 95 px dans
      une forme de 90, et le texte sortait par le haut et par le bas ;
   2. au-delà de 4 lignes, le texte était coupé EN SILENCE ;
   3. aucune marge intérieure, et un losange mesuré à mi-hauteur.
   On cherche la plus GRANDE police qui tienne, en largeur ET en hauteur. */
const _cacheForme = new Map();
function ajusterTexteForme(s) {
  const base = Math.max(6, s.fontSize || 13);
  const plancher = Math.min(POLICE_MIN, base);   // ne jamais GROSSIR ce qui a été réglé à la main
  const cle = [s.label, s.w, s.h, base, s.type].join('\u0001');
  const vu = _cacheForme.get(cle);
  if (vu) return vu;

  const zoneH = Math.max(0, s.h - 2 * _margeForme(s));
  let pose = null;
  for (let taille = base; taille >= plancher && !pose; taille -= 1) {
    const nMax = Math.max(1, Math.floor(zoneH / (taille * INTERLIGNE)));
    for (let n = 1; n <= nMax; n++) {
      const lignes = _decouperDansForme(s, taille, n);
      if (lignes) { pose = { lignes, taille, lineH: taille * INTERLIGNE, tronque: false }; break; }
    }
  }
  if (!pose) {
    const n = Math.max(1, Math.floor(zoneH / (plancher * INTERLIGNE)));
    pose = { lignes: _couperAvecEllipse(s, plancher, n), taille: plancher,
             lineH: plancher * INTERLIGNE, tronque: true };
  }
  // Le cache sert le GLISSÉ : une forme qu'on déplace est redessinée à chaque
  // image, et sa pose ne change pas tant que son libellé et sa boîte sont les
  // mêmes. On le vide quand il grossit plutôt que d'invalider à la main.
  if (_cacheForme.size > 2000) _cacheForme.clear();
  _cacheForme.set(cle, pose);
  return pose;
}

/* ══════════════════════════════════════════════════
   RENDER — CONNECTIONS
   ══════════════════════════════════════════════════ */

// Snap a point (px,py) to the nearest point on a polyline, with max perpendicular offset.
function snapToPolyline(pts, px, py, maxPerp = 45) {
  let bestDist = Infinity, bestOnSeg = null, bestSegIdx = -1;
  for (let i = 0; i < pts.length - 1; i++) {
    const pa = pts[i], pb = pts[i + 1];
    const dx = pb.x - pa.x, dy = pb.y - pa.y;
    const len2 = dx * dx + dy * dy;
    if (len2 < 1) continue;
    const t = Math.max(0.05, Math.min(0.95, ((px - pa.x) * dx + (py - pa.y) * dy) / len2));
    const ox = pa.x + t * dx, oy = pa.y + t * dy;
    const d = Math.hypot(px - ox, py - oy);
    if (d < bestDist) { bestDist = d; bestOnSeg = { x: ox, y: oy, i }; bestSegIdx = i; }
  }
  if (!bestOnSeg) return { x: px, y: py };
  const pa = pts[bestSegIdx], pb = pts[bestSegIdx + 1];
  const dx = pb.x - pa.x, dy = pb.y - pa.y;
  const slen = Math.hypot(dx, dy);
  if (slen < 1) return bestOnSeg;
  const nx = -dy / slen, ny = dx / slen;
  const perp = (px - bestOnSeg.x) * nx + (py - bestOnSeg.y) * ny;
  const clampedPerp = Math.max(-maxPerp, Math.min(maxPerp, perp));
  return { x: bestOnSeg.x + nx * clampedPerp, y: bestOnSeg.y + ny * clampedPerp };
}

// Garantit que le premier ET le dernier segment sont le long de l'AXE de leur port,
// pour que la tête de flèche pointe pile dans le côté de la forme. Le port est
// recalculé par spreadPort (t dérivé) et ne coïncide pas toujours avec la fin du
// tracé → le dernier segment peut finir PERPENDICULAIRE à l'axe du port (ex. segment
// horizontal dans un port « bottom ») → le marqueur SVG s'oriente le long de ce
// segment → la pointe « pivote » de 90°. On repositionne le dernier coude pour que
// l'approche finale suive l'axe du port (copie : l'état sauvegardé n'est pas touché).
function _alignPortApproach(pts, fdir, tdir) {
  if (!pts || pts.length < 3) return pts;
  const out = pts.map(p => ({ x: p.x, y: p.y }));
  const n = out.length;
  const fix = (portIdx, adjIdx, p2Idx, dir) => {
    const port = out[portIdx], adj = out[adjIdx], p2 = out[p2Idx];
    const vert = (dir === 'top' || dir === 'bottom');
    // segment port→adj déjà le long de l'axe du port ?
    if (vert ? Math.abs(adj.x - port.x) < 1.5 : Math.abs(adj.y - port.y) < 1.5) return;
    // Éviter un dernier segment dégénéré (le coude collerait au port).
    if (vert ? Math.abs(p2.y - port.y) < 4 : Math.abs(p2.x - port.x) < 4) return;
    // Reposer le coude : port→adj le long de l'axe du port, p2→adj perpendiculaire.
    if (vert) { adj.x = port.x; adj.y = p2.y; }
    else      { adj.y = port.y; adj.x = p2.x; }
  };
  fix(n - 1, n - 2, n - 3, tdir);        // pointe (porte le marqueur → priorité)
  if (n >= 4) fix(0, 1, 2, fdir);        // sortie : seulement si son coude est distinct
  return out;                            // de celui de la pointe (sinon ils se battent)
}

// ⚠️ `labelOffset` est une position ABSOLUE dans le repère de la carte, pas un
// offset : son nom ment. Quand la flèche bouge — forme déplacée, ancrage changé,
// forme redimensionnée — le tracé est recalculé et le label, lui, restait où il
// était. Mesuré : après un déplacement de 400 px, l'étiquette se retrouvait à
// 298 px de son propre trait, « à se balader n'importe où ».
//
// On le reporte donc à la MÊME FRACTION du nouveau tracé (arc-length), en
// conservant l'écart perpendiculaire que l'utilisateur lui a éventuellement
// donné et en réorientant le texte sur le nouveau segment.
//
// ⚠️ Appelée AVANT d'écraser `_computedOrthopts` : c'est l'ancien tracé qui dit
// où le label en était. Au premier rendu il n'y en a pas → rien à suivre.
function _suivreLeTrace(c, nouveaux) {
  const anciens = c._computedOrthopts;
  if (!c.labelOffset || !anciens || anciens.length < 2 || !nouveaux || nouveaux.length < 2) return;
  // Tracé inchangé : rien à suivre. ⚠️ C'est une ÉCONOMIE, pas un correctif —
  // mesuré, la dérive après 50 re-rendus vaut 0 px avec ou sans. Ce qu'elle
  // évite, c'est une projection par flèche étiquetée à CHAQUE frame : sur une
  // carto de 243 flèches, pendant un glissé, cela se paie.
  if (anciens.length === nouveaux.length
      && anciens.every((p, i) => Math.abs(p.x - nouveaux[i].x) < 0.5
                              && Math.abs(p.y - nouveaux[i].y) < 0.5)) return;
  const p = _projectOnPolyline(c.labelOffset.x, c.labelOffset.y, anciens);
  if (!p || !Number.isFinite(p.frac) || p.x === undefined) return;
  // Écart perpendiculaire SIGNÉ au segment d'origine, pour le réappliquer au
  // nouveau : un label tiré à côté du trait y reste, du même côté.
  const sa = anciens[p.seg], sb = anciens[p.seg + 1];
  const sl = Math.hypot(sb.x - sa.x, sb.y - sa.y);
  let perp = 0;
  if (sl > 1e-6) {
    perp = (c.labelOffset.x - p.x) * (-(sb.y - sa.y) / sl)
         + (c.labelOffset.y - p.y) * ((sb.x - sa.x) / sl);
  }
  const q = _pointAlongPath(nouveaux, p.frac);
  if (!q || !Number.isFinite(q.x) || !Number.isFinite(q.y)) return;
  let nx = q.x, ny = q.y;
  if (Math.abs(perp) > 0.5) {
    // Normale du nouveau segment à cette fraction (q.a vaut 0 si horizontal).
    if (q.a === 0) ny += perp; else nx -= perp;
  }
  c.labelOffset = { x: nx, y: ny, a: q.a };
}

function renderConnections() {
  gConns.innerHTML = '';

  // Pré-calcul du port spread (répartition des connexions sur chaque côté)
  const OPP = { right:'left', left:'right', top:'bottom', bottom:'top' };
  // fromUsage : connexions sortantes par (shapeId-dir) — pour bundleOffset seulement
  const fromUsage = {};
  // unifiedUsage : TOUTES les connexions (entrantes + sortantes) par (shapeId-dir)
  // → garantit qu'aucun point n'est partagé entre une flèche entrante et sortante
  const unifiedUsage = {};

  function _resolveEp(eid) {
    const s = state.shapes.find(s => s.id === eid);
    if (s) {
      // Si la forme est dans un groupe fermé (pile), router vers les bords du groupe
      const parentGrp = state.groups && state.groups.find(g => g.isPile && collapsedPiles.has(g.id) && g.shapeIds.includes(s.id));
      if (parentGrp) {
        const b = getGroupBounds(parentGrp);
        if (b) {
          const bw = 140, bh = 72;
          return { id: parentGrp.id,
                   x: (b.x + b.w / 2) - bw / 2, y: (b.y + b.h / 2) - bh / 2,
                   w: bw, h: bh, _halo: 0, _type: 'group' };
        }
      }
      return { id: s.id, x: s.x, y: s.y, w: s.w, h: s.h, _halo: s.type === 'process' ? 7 : 0, _type: s.type };
    }
    const grp = state.groups && state.groups.find(g => g.id === eid);
    if (grp) { const b = getGroupBounds(grp); if (b) return { id: grp.id, x: b.x, y: b.y, w: b.w, h: b.h, _halo: 0, _type: 'group' }; }
    return null;
  }

  for (const c of state.connections) {
    const from = _resolveEp(c.fromId);
    const to   = _resolveEp(c.toId);
    if (!from || !to) continue;
    // Ignorer les connexions internes à une pile fermée
    if (from._type === 'group' && to._type === 'group' && from.id === to.id) continue;
    const dx = (to.x + to.w/2) - (from.x + from.w/2);
    const dy = (to.y + to.h/2) - (from.y + from.h/2);
    const fdir = c.fromPortDir || (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'bottom' : 'top'));
    const tdir = c.toPortDir || OPP[fdir];
    const fk = `${c.fromId}-${fdir}`, tk = `${c.toId}-${tdir}`;
    // fromUsage : sortantes uniquement (pour bundleOffset)
    if (!fromUsage[fk]) fromUsage[fk] = [];
    fromUsage[fk].push(c.id);
    // unifiedUsage : entrantes + sortantes mélangées (pour point physique unique)
    // La clé de tri est la position de l'AUTRE extrémité. Sans elle l'ordre
    // d'attache dépend de l'ordre de state.connections : deux flèches parallèles
    // entre les deux mêmes formes se retrouvaient interverties (celle du haut
    // passait en bas), alors que Visio les dessine côte à côte.
    const fHoriz = (fdir === 'left' || fdir === 'right');
    const tHoriz = (tdir === 'left' || tdir === 'right');
    if (!unifiedUsage[fk]) unifiedUsage[fk] = [];
    unifiedUsage[fk].push({ connId: c.id, end: 'from',
                            _k: fHoriz ? to.y + to.h/2 : to.x + to.w/2 });
    if (!unifiedUsage[tk]) unifiedUsage[tk] = [];
    unifiedUsage[tk].push({ connId: c.id, end: 'to',
                            _k: tHoriz ? from.y + from.h/2 : from.x + from.w/2 });
  }
  for (const list of Object.values(unifiedUsage)) list.sort((a, b) => a._k - b._k);

  // spreadPort: attache une connexion au bord d'une forme.
  // Si explicitT est fourni (depuis VSDX ou drag manuel), l'utilise directement
  // pour une précision pixel-perfect. Sinon, auto-spread équidistant via fromUsage.
  function spreadPort(ep, dir, connId, end, explicitT) {
    const h = ep._halo || 0;
    const cx = ep.x + ep.w / 2, cy = ep.y + ep.h / 2;
    // Decision diamond: always connect to the exact tip (no spread)
    if (ep._type === 'decision') {
      switch (dir) {
        case 'left':   return { x: ep.x,         y: cy,          dir: 'left'   };
        case 'right':  return { x: ep.x + ep.w,  y: cy,          dir: 'right'  };
        case 'top':    return { x: cx,            y: ep.y,        dir: 'top'    };
        case 'bottom': return { x: cx,            y: ep.y + ep.h, dir: 'bottom' };
      }
    }
    // Explicit T: use it directly (VSDX import or user-set position)
    if (explicitT !== undefined) {
      const t = explicitT;
      switch (dir) {
        case 'left':   return { x: ep.x - h,           y: ep.y + ep.h * t, dir: 'left'   };
        case 'right':  return { x: ep.x + ep.w + h,    y: ep.y + ep.h * t, dir: 'right'  };
        case 'top':    return { x: ep.x + ep.w * t,    y: ep.y - h,        dir: 'top'    };
        case 'bottom': return { x: ep.x + ep.w * t,    y: ep.y + ep.h + h, dir: 'bottom' };
      }
    }
    // Auto-spread : répartit sur ce côté TOUTES les connexions qui l'utilisent —
    // entrantes ET sortantes (unifiedUsage) — pour qu'aucune flèche n'atterrisse sur
    // le même point qu'une autre (un point de connexion = un seul branchement). Avant,
    // on ne comptait que les sortantes (fromUsage) → 2 flèches entrantes se posaient
    // toutes deux au centre (t=0.5) et se superposaient.
    const key = `${ep.id}-${dir}`;
    const users = unifiedUsage[key] || [];
    const idx = users.findIndex(u => u.connId === connId && u.end === end);
    const n   = users.length;
    const t   = (idx < 0 || n <= 1) ? 0.5 : (idx + 1) / (n + 1);
    switch (dir) {
      case 'left':   return { x: ep.x - h,           y: ep.y + ep.h * t, dir: 'left'   };
      case 'right':  return { x: ep.x + ep.w + h,    y: ep.y + ep.h * t, dir: 'right'  };
      case 'top':    return { x: ep.x + ep.w * t,    y: ep.y - h,        dir: 'top'    };
      case 'bottom': return { x: ep.x + ep.w * t,    y: ep.y + ep.h + h, dir: 'bottom' };
      default:       return { x: cx, y: cy, dir };
    }
  }

  const _connById = {};
  for (const c of state.connections) _connById[c.id] = c;

  const placedLabels = []; // bounding boxes des labels déjà placés
  const placedPaths  = []; // segments des connexions déjà rendues (évite labels aux croisements)
  const labelQueue   = []; // labels collectés en passe 1, rendus en passe 2 (toujours au-dessus)

  // ── Passe 1 : chemins de toutes les connexions ────────────────────────────
  for (const c of state.connections) {
    const from = _resolveEp(c.fromId);
    const to   = _resolveEp(c.toId);
    if (!from || !to) continue;
    // Masquer les connexions internes à un groupe fermé (les deux extrémités dans le même groupe)
    if (from._type === 'group' && to._type === 'group' && from.id === to.id) continue;

    const dx = (to.x + to.w/2) - (from.x + from.w/2);
    const dy = (to.y + to.h/2) - (from.y + from.h/2);
    const fdir = c.fromPortDir || (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'bottom' : 'top'));
    const tdir = c.toPortDir || OPP[fdir]; // indépendant si défini explicitement

    // Vers un LOSANGE : ni pointe ni marge (voir plus bas) — le flux ne s'arrete
    // pas a la decision, il se divise.
    const versLosange = to._type === 'decision';
    const fp = spreadPort(from, fdir, c.id, 'from', c.fromPortT);
    const tp = spreadPort(to,   tdir, c.id, 'to',   c.toPortT);
    const routing = 'orthogonal';

    // Routing orthogonal pur avec évitement des formes (toutes connexions, y compris importées)
    let orthopts, d, _usedFp = fp, _usedTp = tp;
    {
      const fk2 = `${c.fromId}-${fdir}`;
      const fUsers2 = fromUsage[fk2] || [];
      // Les branches d'une fourche partent toutes du MÊME point de connexion :
      // elles doivent partager un tronc, donc recevoir le même décalage. On ne
      // compte donc que les points de départ DISTINCTS — sinon un « une flèche
      // qui se divise en deux » ressort en deux traits parallèles décalés.
      const _okeys = fUsers2.map(id => {
        const o = _connById[id];
        return o && o.fromPortT !== undefined ? o.fromPortT.toFixed(4) : 'c' + id;
      });
      const _ouniq = [...new Set(_okeys)];
      const fIdx2 = _ouniq.indexOf(_okeys[fUsers2.indexOf(c.id)]);
      const fN2 = _ouniq.length;
      const bundleOffset = fN2 > 1 ? (fIdx2 - (fN2 - 1) / 2) * 14 : 0;
      if (c.userPts && c.userPts.length >= 1) {
        orthopts = [fp, ...c.userPts, tp];
      } else {
        const userOffset = c.bendOffset || { dx: 0, dy: 0 };
        orthopts = orthogonalPts(fp, tp, bundleOffset, userOffset);
        // Skip obstacle avoidance while dragging a corner (expensive + causes jitter)
        if (!cornerDrag || cornerDrag.connId !== c.id) {
          orthopts = avoidShapes(orthopts, state.shapes, c.fromId, c.toId);
          orthopts = simplifyPath(orthopts);
        }
      }
      // Le label suit sa flèche : reprojeté à la même fraction du tracé AVANT
      // qu'on n'écrase l'ancien (voir _suivreLeTrace).
      _suivreLeTrace(c, orthopts);
      c._computedOrthopts = orthopts;
      // Enregistrer les segments pour pénaliser les labels des connexions suivantes
      for (let _pi = 0; _pi < orthopts.length - 1; _pi++)
        placedPaths.push({ ax: orthopts[_pi].x, ay: orthopts[_pi].y, bx: orthopts[_pi+1].x, by: orthopts[_pi+1].y, connId: c.id });
      // Snap-to-straight preview : dessiner le tracé SANS le coin en cours de suppression
      let displayOrthopts = orthopts;
      if (cornerSnapPreview && cornerDrag && cornerDrag.connId === c.id) {
        const si = cornerDrag.ptIdx;
        displayOrthopts = orthopts.filter((_, idx) => idx !== si);
        if (displayOrthopts.length < 2) displayOrthopts = orthopts;
      }
      // Aligne les segments d'extrémité sur l'axe des ports → la tête pointe droit
      // dans la forme (fini les pointes qui pivotent sur un micro-jog terminal).
      displayOrthopts = _alignPortApproach(displayOrthopts, fp.dir, tp.dir);
      // tipPad = 18 : approche droite garantie avant la tête (~16 px) → la pointe
      // ne se pose jamais sur un virage (« padding » demandé pour les pointes).
      // Vers un losange : marge nulle, le trait touche la pointe (la zone
      // sensible autour de la decision reste la plus petite possible).
      d = polylineToPath(displayOrthopts, 12, versLosange ? 0 : 18);
    }
    const isSel = selectedConn === c.id;
    const color = isSel ? '#1f7a54' : c.color;
    const mId = ensureMarker(color);

    // Zone de clic invisible (plus large)
    el('path', {
      d, fill: 'none', stroke: 'transparent', 'stroke-width': '14',
      'data-id': c.id, 'data-type': 'conn', cursor: 'pointer',
    }, gConns);

    // Chemin visible
    el('path', {
      d, fill: 'none',
      stroke: color,
      'stroke-width': isSel ? '4.5' : '3',
      'stroke-dasharray': c.style === 'dashed' ? '9,6' : 'none',
      ...(versLosange ? {} : { 'marker-end': `url(#${mId})` }),
      'data-id': c.id, 'data-type': 'conn', cursor: 'pointer',
      'pointer-events': 'none',
    }, gConns);

    // Label : placement par score — évite les coins, les formes, et les croisements.
    // Toujours SUR la flèche (perp=0), aligné sur la direction dominante (H ou V).
    if (c.label) {
      const labelLines = c.label.split('\n');
      // ⚠️ Largeur MESURÉE, plus estimée à 6 px par caractère : le fond
      // était trop étroit d'un quart, et les lettres qui dépassaient
      // tombaient sur le trait. La marge est nécessaire aussi — sans elle,
      // même à la bonne largeur, la première et la dernière lettre touchent
      // le bord et le trait passe au ras des jambages.
      const largeurTexte = Math.max(...labelLines.map(l => mesurerTexte(l, POLICE_ETIQUETTE)));
      const lw = Math.max(20, Math.ceil(largeurTexte) + MARGE_ETIQUETTE * 2);
      // ⚠️ 18, pas 13 : un interligne INFÉRIEUR à la police faisait se
      // chevaucher les deux lignes d'une étiquette sur deux lignes.
      const lineH = 18;
      const lh = lineH * labelLines.length + 6;
      let lx, ly, angle = 0;

      // Déterminer la direction dominante de la flèche (H ou V)
      let totalH = 0, totalV = 0;
      for (let i = 0; i < orthopts.length - 1; i++) {
        totalH += Math.abs(orthopts[i+1].x - orthopts[i].x);
        totalV += Math.abs(orthopts[i+1].y - orthopts[i].y);
      }
      const arrowMajorH = totalH >= totalV;

      if (c.labelOffset) {
        lx = c.labelOffset.x;
        ly = c.labelOffset.y;
        // Orientation figée par l'agencement auto (parallèle au segment) si dispo,
        // sinon direction dominante de la flèche.
        angle = (c.labelOffset.a !== undefined) ? c.labelOffset.a : (arrowMajorH ? 0 : -90);
      } else {
        // Segment préféré : dans la direction dominante, on privilégie le segment
        // le plus PROCHE DE LA POINTE (fin de flèche) suffisamment long, pour que le
        // label se pose près du bout ; à défaut le plus long dominant, puis le plus long.
        let longestSeg = 0, longestLen = 0, longestForcedSeg = -1, longestForcedLen = 0, lastForcedSeg = -1;
        for (let i = 0; i < orthopts.length - 1; i++) {
          const pa = orthopts[i], pb = orthopts[i + 1];
          const l = Math.hypot(pb.x - pa.x, pb.y - pa.y);
          const segH = Math.abs(pb.y - pa.y) < 2;
          if (l > longestLen) { longestLen = l; longestSeg = i; }
          if (segH === arrowMajorH && l > longestForcedLen) { longestForcedLen = l; longestForcedSeg = i; }
          if (segH === arrowMajorH && l >= 55) lastForcedSeg = i;
        }
        const preferSeg = lastForcedSeg >= 0 ? lastForcedSeg
                        : (longestForcedSeg >= 0 ? longestForcedSeg : longestSeg);

        // Générer des candidats le long des segments dans la direction dominante.
        // perp=0 UNIQUEMENT : le label est toujours sur la flèche, jamais à côté.
        const CANDS = [];
        for (let i = 0; i < orthopts.length - 1; i++) {
          const pa = orthopts[i], pb = orthopts[i + 1];
          const sdx = pb.x - pa.x, sdy = pb.y - pa.y;
          const slen = Math.hypot(sdx, sdy);
          if (slen < 10) continue;
          const isH = Math.abs(sdy) < Math.abs(sdx);
          if (isH !== arrowMajorH) continue;
          const step = (i === preferSeg) ? 0.06 : 0.18;
          for (let t = step; t <= 1 - step; t += step) {
            CANDS.push({ x: pa.x + sdx * t, y: pa.y + sdy * t, isH, onPref: i === preferSeg });
          }
        }
        // Fallback : tous les segments si aucun dans la direction dominante
        if (CANDS.length === 0) {
          for (let i = 0; i < orthopts.length - 1; i++) {
            const pa = orthopts[i], pb = orthopts[i + 1];
            const sdx = pb.x - pa.x, sdy = pb.y - pa.y;
            if (Math.hypot(sdx, sdy) < 4) continue;
            const isH = Math.abs(sdy) < Math.abs(sdx);
            CANDS.push({ x: pa.x + sdx * 0.5, y: pa.y + sdy * 0.5, isH, onPref: false });
          }
        }
        if (CANDS.length === 0) CANDS.push({ x: (fp.x + tp.x) / 2, y: (fp.y + tp.y) / 2, isH: arrowMajorH, onPref: true });

        function labelScore(cx, cy, isH, onPref) {
          const hw2 = isH ? lw / 2 : lh / 2;
          const hh2 = isH ? lh / 2 : lw / 2;
          const M = 8;
          let s = onPref ? 0 : 6000;
          for (const sh of state.shapes) {
            const ox = Math.max(0, Math.min(cx + hw2 + M, sh.x + sh.w) - Math.max(cx - hw2 - M, sh.x));
            const oy = Math.max(0, Math.min(cy + hh2 + M, sh.y + sh.h) - Math.max(cy - hh2 - M, sh.y));
            s += ox * oy * 20;
          }
          for (const pl of placedLabels) {
            const ox = Math.max(0, Math.min(cx + hw2 + M, pl.lx + pl.hw) - Math.max(cx - hw2 - M, pl.lx - pl.hw));
            const oy = Math.max(0, Math.min(cy + hh2 + M, pl.ly + pl.hh) - Math.max(cy - hh2 - M, pl.ly - pl.hh));
            s += ox * oy * 40;
          }
          // Forte pénalité sur les coins/virages du tracé
          for (let k = 1; k < orthopts.length - 1; k++) {
            const cp = orthopts[k];
            const dc = Math.hypot(cx - cp.x, cy - cp.y);
            if (dc < 40) s += (40 - dc) * 350;
          }
          // Pénalité boîte-segment : interdit si la boîte du label chevauche une autre flèche.
          // Utilise la distance du BORD de la boîte au segment (pas du centre), ce qui
          // garantit qu'aucun label ne s'affiche visuellement sur une autre flèche.
          for (const seg of placedPaths) {
            if (seg.connId === c.id) continue; // propre connexion → on peut s'y poser
            const abx = seg.bx - seg.ax, aby = seg.by - seg.ay;
            const segLen2 = abx*abx + aby*aby;
            if (segLen2 < 1) continue;
            const t2 = Math.max(0, Math.min(1, ((cx - seg.ax)*abx + (cy - seg.ay)*aby) / segLen2));
            const px = seg.ax + t2*abx, py = seg.ay + t2*aby;
            // Distance du bord de la boîte au point le plus proche du segment
            const bdx = Math.max(0, Math.abs(cx - px) - hw2);
            const bdy = Math.max(0, Math.abs(cy - py) - hh2);
            const boxDist = Math.hypot(bdx, bdy);
            if (boxDist < 1) s += 800000;           // chevauchement réel → position interdite
            else if (boxDist < 55) s += (55 - boxDist) * 150;
          }
          return s;
        }

        let bestCand = CANDS[0], bestScore = Infinity;
        for (const cand of CANDS) {
          const score = labelScore(cand.x, cand.y, cand.isH, cand.onPref);
          if (score < bestScore) { bestScore = score; bestCand = cand; }
        }
        lx = bestCand.x; ly = bestCand.y;
        angle = bestCand.isH ? 0 : -90;
      }

      const hw = angle !== 0 ? lh / 2 : lw / 2;
      const hh = angle !== 0 ? lw / 2 : lh / 2;
      placedLabels.push({ lx, ly, hw, hh });
      labelQueue.push({ c, lx, ly, angle, lw, lh, lineH, labelLines, color });
    }

    // Poignées d'extrémité (visibles quand la connexion est sélectionnée)
    if (isSel) {
      for (const [pt, which] of [[_usedFp, 'from'], [_usedTp, 'to']]) {
        el('circle', {
          cx: String(pt.x), cy: String(pt.y), r: '8',
          fill: '#1f7a54', stroke: '#ffffff', 'stroke-width': '2.5',
          cursor: 'grab',
          'data-conn-id': String(c.id), 'data-conn-end': which,
          style: 'pointer-events:all',
        }, gConns);
      }
      // Poignées de coin — une par vertex intermédiaire, déplaçable librement en X et Y
      if (routing === 'orthogonal' && orthopts.length >= 3) {
        for (let ci = 1; ci <= orthopts.length - 2; ci++) {
          const pt = orthopts[ci];
          const hs = 6; // demi-taille du losange
          const isSnapping = cornerSnapPreview && cornerDrag &&
                             cornerDrag.connId === c.id && cornerDrag.ptIdx === ci;
          el('rect', {
            x: String(pt.x - hs), y: String(pt.y - hs),
            width: String(hs * 2), height: String(hs * 2),
            rx: '2',
            fill: isSnapping ? 'rgba(239,68,68,0.12)' : '#ffffff',
            stroke: isSnapping ? '#ef4444' : '#1f7a54',
            'stroke-width': '2.5',
            'stroke-dasharray': isSnapping ? '3,2' : 'none',
            transform: `rotate(45,${pt.x},${pt.y})`,
            cursor: 'move',
            'data-conn-corner': String(c.id), 'data-pt-idx': String(ci),
            style: 'pointer-events:all',
          }, gConns);
          // Delete button — small × circle at top-right of diamond
          const dr = Math.max(5, 5 / vpScale);
          const dcx = pt.x + hs + dr * 0.8;
          const dcy = pt.y - hs - dr * 0.8;
          el('circle', {
            cx: String(dcx), cy: String(dcy), r: String(dr),
            fill: '#ef4444', stroke: '#fff', 'stroke-width': '1.5',
            cursor: 'pointer',
            'data-conn-del-corner': String(c.id), 'data-del-pt-idx': String(ci),
            style: 'pointer-events:all',
          }, gConns);
          txt('×', {
            x: String(dcx), y: String(dcy),
            'text-anchor': 'middle', 'dominant-baseline': 'middle',
            fill: '#fff', 'font-size': String(Math.max(8, 8 / vpScale)),
            'font-weight': '700', 'pointer-events': 'none',
          }, gConns);
        }
      }
    }
  }

  // ── Passe 2 : labels par-dessus tous les chemins ─────────────────────────
  for (const { c, lx, ly, angle, lw, lh, lineH, labelLines, color } of labelQueue) {
    const lg = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    lg.setAttribute('transform', `translate(${lx},${ly}) rotate(${angle})`);
    lg.setAttribute('data-conn-label-id', String(c.id));
    lg.style.cursor = 'grab';
    el('rect', {
      x: String(-lw / 2), y: String(-lh / 2), width: String(lw), height: String(lh),
      rx: '3', fill: 'rgba(255,255,255,0.96)',
    }, lg);
    if (labelLines.length === 1) {
      txt(c.label, {
        x: '0', y: '0',
        'text-anchor': 'middle', 'dominant-baseline': 'middle',
        fill: color, 'font-size': '14', 'font-family': 'Segoe UI, sans-serif', 'font-weight': '600',
      }, lg);
    } else {
      const textEl = el('text', { 'text-anchor': 'middle', fill: color, 'font-size': '14', 'font-family': 'Segoe UI, sans-serif', 'font-weight': '600' }, lg);
      labelLines.forEach((line, i) => {
        const ts = document.createElementNS('http://www.w3.org/2000/svg', 'tspan');
        ts.setAttribute('x', '0');
        ts.setAttribute('y', String((i - (labelLines.length - 1) / 2) * lineH));
        ts.setAttribute('dominant-baseline', 'middle');
        ts.textContent = line;
        textEl.appendChild(ts);
      });
    }
    gConns.appendChild(lg);
  }
}

/* ══════════════════════════════════════════════════
   RENDER — SHAPES
   ══════════════════════════════════════════════════ */

function _drawHaloForShape(shape, parent) {
  const pad = 18;
  const cx = shape.x + shape.w / 2;
  const cy = shape.y + shape.h / 2;
  const rx0 = shape.w / 2 + pad;
  const ry0 = shape.h / 2 + pad;
  // Ensure blur filter exists in defs
  const defs = canvas.querySelector('defs');
  if (defs && !document.getElementById('_halo-glow-filter')) {
    const flt = document.createElementNS('http://www.w3.org/2000/svg', 'filter');
    flt.setAttribute('id', '_halo-glow-filter');
    flt.setAttribute('x', '-60%'); flt.setAttribute('y', '-60%');
    flt.setAttribute('width', '220%'); flt.setAttribute('height', '220%');
    const blur = document.createElementNS('http://www.w3.org/2000/svg', 'feGaussianBlur');
    blur.setAttribute('stdDeviation', '6'); blur.setAttribute('result', 'blur');
    const merge = document.createElementNS('http://www.w3.org/2000/svg', 'feMerge');
    const n1 = document.createElementNS('http://www.w3.org/2000/svg', 'feMergeNode');
    n1.setAttribute('in', 'blur');
    const n2 = document.createElementNS('http://www.w3.org/2000/svg', 'feMergeNode');
    n2.setAttribute('in', 'SourceGraphic');
    merge.appendChild(n1); merge.appendChild(n2);
    flt.appendChild(blur); flt.appendChild(merge);
    defs.appendChild(flt);
  }
  function mkAnim(attr, vals, dur) {
    const a = document.createElementNS('http://www.w3.org/2000/svg', 'animate');
    a.setAttribute('attributeName', attr);
    a.setAttribute('values', vals);
    a.setAttribute('dur', dur + 's');
    a.setAttribute('repeatCount', 'indefinite');
    return a;
  }
  // Outer glow ring
  const outer = document.createElementNS('http://www.w3.org/2000/svg', 'ellipse');
  outer.setAttribute('cx', cx); outer.setAttribute('cy', cy);
  outer.setAttribute('rx', rx0 + 5); outer.setAttribute('ry', ry0 + 5);
  outer.setAttribute('fill', 'none');
  outer.setAttribute('stroke', '#ec4899');
  outer.setAttribute('stroke-width', '10');
  outer.setAttribute('pointer-events', 'none');
  outer.setAttribute('filter', 'url(#_halo-glow-filter)');
  outer.appendChild(mkAnim('stroke-opacity', '0.7;0.1;0.7', 1.6));
  outer.appendChild(mkAnim('rx', `${rx0+5};${rx0+13};${rx0+5}`, 1.6));
  outer.appendChild(mkAnim('ry', `${ry0+5};${ry0+13};${ry0+5}`, 1.6));
  parent.appendChild(outer);
  // Sharp inner ring
  const inner = document.createElementNS('http://www.w3.org/2000/svg', 'ellipse');
  inner.setAttribute('cx', cx); inner.setAttribute('cy', cy);
  inner.setAttribute('rx', rx0); inner.setAttribute('ry', ry0);
  inner.setAttribute('fill', 'none');
  inner.setAttribute('stroke', '#ec4899');
  inner.setAttribute('stroke-width', '3');
  inner.setAttribute('pointer-events', 'none');
  inner.appendChild(mkAnim('stroke-opacity', '1;0.4;1', 1.6));
  inner.appendChild(mkAnim('rx', `${rx0};${rx0+8};${rx0}`, 1.6));
  inner.appendChild(mkAnim('ry', `${ry0};${ry0+8};${ry0}`, 1.6));
  parent.appendChild(inner);
}

function renderShapes() {
  gShapes.innerHTML = '';

  // Build set of shapes hidden by a collapsed pile
  const hiddenByPile = new Set();
  for (const grp of (state.groups || [])) {
    if (grp.isPile && collapsedPiles.has(grp.id)) {
      grp.shapeIds.forEach(id => hiddenByPile.add(id));
    }
  }

  // Halo de mise en évidence (zoom-to-activity depuis le parent)
  if (_haloShapeId !== null) {
    const hs = state.shapes.find(s => s.id === _haloShapeId);
    if (hs) _drawHaloForShape(hs, gShapes);
  }

  for (const s of state.shapes) {
    if (hiddenByPile.has(s.id)) continue; // hidden inside collapsed pile
    const isSel   = selectedShapes.has(s.id);
    const isHover = hoverShapeId === s.id;
    const g = el('g', {
      'data-id': s.id, 'data-type': 'shape',
      class: 'shape-group',
      cursor: window.OPTIQCARTO_READONLY ? 'pointer' : (tool === 'connect' ? 'crosshair' : 'pointer'),
    }, gShapes);

    // Shadow filter
    const filterAttr = isSel ? 'url(#f-shadow-sel)' : 'url(#f-shadow)';

    // ── Draw shape ──────────────────────────────
    let shapeEl;

    if (s.type === 'process') {
      const isExternal = s.subtype === 'external';
      const isExtCo    = s.subtype === 'extco';
      const haloGap = 7;
      const shapeRx = isExternal ? s.h / 2 : 16;
      // Auréole
      el('rect', {
        x: s.x - haloGap, y: s.y - haloGap,
        width: s.w + haloGap * 2, height: s.h + haloGap * 2,
        rx: shapeRx + haloGap, ry: shapeRx + haloGap,
        fill: 'none',
        stroke: s.strokeColor || darkenColor(s.color, 0.65),
        // ⚠️ L'auréole s'épaissit avec la hachure forte : une seule et même
        // désignation, dite deux fois plutôt qu'une.
        'stroke-width': (_cxActive && (_cxMatchedIds.has(String(s.id))
                         || _cxOriginIds.has(String(s.id)))) ? '4' : '2.5',
        'pointer-events': 'none',
      }, g);
      // ⚠️ En mode Connexions, la hachure d'une forme DÉSIGNÉE passe en
      // version forte : c'est elle qu'on est venu voir.
      const _cxVue = _cxActive && (_cxMatchedIds.has(String(s.id))
                                   || _cxOriginIds.has(String(s.id)));
      const shapeFill = isExtCo
        ? `url(#${ensureHatchPattern(s.color, _cxVue)})` : s.color;
      shapeEl = el('rect', {
        x: s.x, y: s.y, width: s.w, height: s.h,
        rx: shapeRx, ry: shapeRx,
        fill: shapeFill,
        filter: filterAttr,
        'data-shape-fill': '1',
      }, g);
      el('rect', {
        x: s.x + 1, y: s.y + 1, width: s.w - 2, height: s.h * 0.55,
        rx: shapeRx - 1, ry: shapeRx - 1,
        fill: 'url(#shape-shine)',
        'pointer-events': 'none',
      }, g);
    } else if (s.type === 'start-end') {
      shapeEl = el('ellipse', {
        cx: s.x + s.w / 2, cy: s.y + s.h / 2,
        rx: s.w / 2, ry: s.h / 2,
        fill: s.color,
        filter: filterAttr,
        'data-shape-fill': '1',
      }, g);
      el('ellipse', {
        cx: s.x + s.w / 2, cy: s.y + s.h * 0.35,
        rx: s.w * 0.38, ry: s.h * 0.28,
        fill: 'url(#shape-shine)',
        'pointer-events': 'none',
      }, g);
    } else if (s.type === 'decision') {
      const dPath = roundedDiamond(s.x, s.y, s.w, s.h, 14);
      shapeEl = el('path', {
        d: dPath,
        fill: s.color,
        filter: filterAttr,
        'data-shape-fill': '1',
      }, g);
      // Shine : triangle supérieur arrondi
      const cx = s.x + s.w / 2, cy = s.y + s.h / 2;
      const len = Math.hypot(s.w/2, s.h/2);
      const rx14 = 14 * (s.w/2) / len, ry14 = 14 * (s.h/2) / len;
      const shinePath = `M ${cx-rx14},${s.y+ry14}` +
        ` Q ${cx},${s.y} ${cx+rx14},${s.y+ry14}` +
        ` L ${s.x+s.w-rx14},${cy-ry14}` +
        ` Q ${s.x+s.w},${cy} ${cx},${cy}` +
        ` L ${cx-rx14},${s.y+ry14} Z`;
      el('path', {
        d: shinePath,
        fill: 'url(#shape-shine)',
        'pointer-events': 'none',
      }, g);
    } else {
      shapeEl = el('path', {
        d: wavyPath(s.x, s.y, s.w, s.h),
        fill: s.color,
        filter: filterAttr,
        'data-shape-fill': '1',
      }, g);
      el('path', {
        d: wavyPath(s.x, s.y, s.w, s.h * 0.52),
        fill: 'url(#shape-shine)',
        'pointer-events': 'none',
        opacity: '0.7',
      }, g);
    }

    // ── Label ────────────────────────────────────
    if (s.label) {
      // ⚠️ La pose est MESURÉE : la police se réduit jusqu'à ce que le
      // libellé tienne en largeur ET en hauteur, et au plancher on pose
      // une ellipse plutôt que de couper en silence. Voir
      // `ajusterTexteForme`, qui porte le détail des trois défauts.
      const pose = ajusterTexteForme(s);
      const lines = pose.lignes;
      const lineH = pose.lineH;
      const totalH = lines.length * lineH;
      const startY = s.y + s.h / 2 - totalH / 2 + lineH / 2;

      lines.forEach((line, i) => {
        txt(line, {
          x: s.x + s.w / 2,
          y: startY + i * lineH,
          'text-anchor': 'middle',
          'dominant-baseline': 'middle',
          fill: s.textColor,
          'font-size': pose.taille,
          'font-family': 'Segoe UI, system-ui, sans-serif',
          'font-weight': '700',
          'pointer-events': 'none',
        }, g);
      });
    }

    // ── Liaison sub-label (below extco shapes) — badge fond blanc + contour couleur ──
    if (s.subtype === 'extco') {
      const liaison = _liaisonByActivityId[String(s.id)];
      const subLabelText = liaison
        ? (liaison.display_label || liaison.origin_entity_name || '')
        : (s.crossCartoSource || '');
      if (subLabelText) {
        const fz    = Math.max(9, Math.min(12, (s.fontSize || 18) * 0.65));
        const padX  = 7, padY = 3;
        const approxW = subLabelText.length * fz * 0.60;
        const bw    = Math.max(approxW + padX * 2, 40);
        const bh    = fz + padY * 2;
        const bx    = s.x + s.w / 2 - bw / 2;
        const by    = s.y + s.h + 5;   // 5px gap → la flèche s'arrête avant le contour
        const bc    = s.color || '#94a3b8';
        // Rectangle fond blanc + contour couleur activité
        el('rect', {
          x: String(bx), y: String(by),
          width: String(bw), height: String(bh),
          rx: '3',
          fill: '#ffffff',
          stroke: bc,
          'stroke-width': '1.5',
          'pointer-events': 'none',
        }, g);
        txt(subLabelText, {
          x: String(s.x + s.w / 2),
          y: String(by + bh / 2),
          'text-anchor': 'middle',
          'dominant-baseline': 'middle',
          fill: bc,
          'font-size': String(fz),
          'font-family': 'Segoe UI, system-ui, sans-serif',
          'font-weight': '600',
          'pointer-events': 'none',
        }, g);
      }
    }

    // ── Validation badge (bottom-right corner) ───
    if (s.validationBadge) {
      const badgeR  = Math.max(12, Math.min(18, s.h * 0.22));
      const badgeX  = s.x + s.w - (s.type === 'decision' ? badgeR * 0.4 : -badgeR * 0.3);
      const badgeY  = s.y + s.h - (s.type === 'decision' ? badgeR * 0.4 : -badgeR * 0.3);
      const bColor  = s.validationColor || '#4DB868';

      // outer white halo
      el('circle', { cx: badgeX, cy: badgeY, r: badgeR + 2.5, fill: '#fff', 'pointer-events': 'none' }, g);
      // colored badge circle
      el('circle', { cx: badgeX, cy: badgeY, r: badgeR, fill: bColor, 'pointer-events': 'none' }, g);
      // shine arc on badge
      el('circle', { cx: badgeX, cy: badgeY - badgeR * 0.2, r: badgeR * 0.55,
        fill: 'rgba(255,255,255,0.18)', 'pointer-events': 'none' }, g);
      // checkmark path (scaled to badge radius)
      const s1 = badgeR * 0.32, s2 = badgeR * 0.52, s3 = badgeR * 0.78;
      const ckPath = `M ${badgeX - s3},${badgeY} L ${badgeX - s1},${badgeY + s2} L ${badgeX + s3},${badgeY - s2}`;
      el('path', {
        d: ckPath,
        fill: 'none',
        stroke: '#ffffff',
        'stroke-width': Math.max(1.5, badgeR * 0.22),
        'stroke-linecap': 'round',
        'stroke-linejoin': 'round',
        'pointer-events': 'none',
      }, g);
    }

    // ── Port handles (masqués en lecture seule) ──
    if (isHover && !portDrag && !window.OPTIQCARTO_READONLY && selectedConn === null) {
      // Taille fixe en pixels écran : 10px quelle que soit le zoom
      const ps = 10 / vpScale;
      const sw = 1.5 / vpScale;
      for (const [pName, p] of Object.entries(getPorts(s))) {
        el('rect', {
          x: p.x - ps / 2, y: p.y - ps / 2,
          width: ps, height: ps,
          fill: tool === 'connect' ? '#1f7a54' : '#3b82f6',
          stroke: '#ffffff',
          'stroke-width': sw,
          rx: '2',
          'data-port': pName,
          'data-shape-id': s.id,
          cursor: 'crosshair',
        }, g);
      }
    }

    // ── Connecting source highlight ───────────────
    if (connecting && connecting.fromId === s.id) {
      if (s.type === 'process' || s.type === 'special') {
        el('rect', { x: s.x - 3, y: s.y - 3, width: s.w + 6, height: s.h + 6, rx: '14', fill: 'none', stroke: '#1f7a54', 'stroke-width': '2.5', 'stroke-dasharray': '6,3', 'pointer-events': 'none' }, g);
      } else if (s.type === 'start-end') {
        el('ellipse', { cx: s.x + s.w / 2, cy: s.y + s.h / 2, rx: s.w / 2 + 4, ry: s.h / 2 + 4, fill: 'none', stroke: '#1f7a54', 'stroke-width': '2.5', 'stroke-dasharray': '6,3', 'pointer-events': 'none' }, g);
      } else if (s.type === 'decision') {
        const cx = s.x + s.w / 2, cy = s.y + s.h / 2;
        const p = 4;
        el('path', {
          d: `M ${cx},${s.y - p} L ${s.x + s.w + p},${cy} L ${cx},${s.y + s.h + p} L ${s.x - p},${cy} Z`,
          fill: 'none', stroke: '#1f7a54', 'stroke-width': '2.5', 'stroke-dasharray': '6,3', 'pointer-events': 'none',
        }, g);
      }
    }
  }
}

/* ══════════════════════════════════════════════════
   RENDER — HANDLES (selection)
   ══════════════════════════════════════════════════ */

function cornerAngleDeg(prev, corner, next) {
  const ax = prev.x - corner.x, ay = prev.y - corner.y;
  const bx = next.x - corner.x, by = next.y - corner.y;
  const la = Math.hypot(ax, ay), lb = Math.hypot(bx, by);
  if (la < 0.001 || lb < 0.001) return 0;
  const dot = Math.max(-1, Math.min(1, (ax * bx + ay * by) / (la * lb)));
  return Math.acos(dot) * 180 / Math.PI;
}

function closestPointOnSegment(a, b, p) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const len2 = dx * dx + dy * dy;
  if (len2 < 0.001) return { x: a.x, y: a.y };
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len2));
  return { x: a.x + t * dx, y: a.y + t * dy };
}

function insertCornerOnConn(conn, cx, cy) {
  const pts = conn._computedOrthopts || [];
  if (pts.length < 2) return;
  let bestSeg = -1, bestDist = Infinity, bestPt = null;
  for (let i = 0; i < pts.length - 1; i++) {
    const cp = closestPointOnSegment(pts[i], pts[i + 1], { x: cx, y: cy });
    const d = Math.hypot(cp.x - cx, cp.y - cy);
    if (d < bestDist) { bestDist = d; bestSeg = i; bestPt = cp; }
  }
  if (bestSeg < 0) return;
  if (!conn.userPts) conn.userPts = pts.slice(1, -1).map(p => ({ x: p.x, y: p.y }));
  conn.userPts.splice(bestSeg, 0, { x: bestPt.x, y: bestPt.y });
}

function mergeOverlappingCorners(conn) {
  if (!conn.userPts || conn.userPts.length < 2) return;
  const THRESH = 14;
  let changed = true;
  while (changed) {
    changed = false;
    for (let i = 0; i < conn.userPts.length - 1; i++) {
      const a = conn.userPts[i], b = conn.userPts[i + 1];
      if (Math.hypot(a.x - b.x, a.y - b.y) < THRESH) {
        conn.userPts.splice(i, 2, { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
        changed = true; break;
      }
    }
  }
  if (conn.userPts.length === 0) conn.userPts = null;
}

// Ensure all segments in conn.userPts are either purely horizontal or purely vertical.
// Inserts an intermediate corner whenever an oblique segment is detected.
function _orthogonalizeUserPts(conn) {
  if (!conn.userPts || conn.userPts.length === 0) return;
  const pts = conn.userPts;
  let changed = true;
  const MAX_PASS = 20;
  let pass = 0;
  while (changed && pass++ < MAX_PASS) {
    changed = false;
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1];
      if (Math.abs(a.x - b.x) > 1 && Math.abs(a.y - b.y) > 1) {
        // Oblique segment: insert a corner to break it into H + V
        pts.splice(i + 1, 0, { x: b.x, y: a.y });
        changed = true;
        break;
      }
    }
  }
}

// Grow the majority band so the given shape is fully contained, shifting lower content.
function _fitShapeIntoBand(s) {
  const majorBand = getBandForY(s.y + s.h / 2);
  if (!majorBand) return;

  // Compute the top Y of majorBand in SVG coordinates
  let bandTopY = -200;
  for (const b of state.bands) {
    if (b.deleted) continue;
    if (b.id === majorBand.id) break;
    bandTopY += b.height;
  }
  const bandBottomY = bandTopY + majorBand.height;
  const shapeBottom = s.y + s.h;

  if (shapeBottom <= bandBottomY) return; // Already contained, nothing to do

  const delta = Math.ceil(shapeBottom - bandBottomY) + 10; // 10px padding
  majorBand.height += delta;

  // Shift all shapes whose center was below the old band bottom
  for (const other of state.shapes) {
    if (other.id === s.id) continue;
    if ((other.y + other.h / 2) > bandBottomY) other.y += delta;
  }

  // Shift conn.userPts below the old band bottom
  for (const conn of state.connections) {
    if (!conn.userPts) continue;
    for (const pt of conn.userPts) {
      if (pt.y > bandBottomY) pt.y += delta;
    }
  }
}

const SEL_PINK = '#ff1d8e';

function renderHandles() {
  gHandles.innerHTML = '';

  // Pas de cadre englobant la sélection multiple : dès que deux formes
  // sélectionnées en encadrent une troisième qui ne l'est pas, le cadre affirme
  // une appartenance fausse. Le repère reste donc porté par CHAQUE forme, et le
  // compte est annoncé par le badge « SÉLECTION MULTIPLE » en haut du canevas.
  for (const id of selectedShapes) {
    const s = state.shapes.find(x => x.id === id);
    if (!s) continue;
    // Les activités portent une auréole de 7px : on passe au large sinon le
    // repère se superpose à leur propre contour.
    const pad = 6 + (s.type === 'process' ? 7 : 0);
    const rx = 14 + pad;
    const bx = s.x - pad, by = s.y - pad, bw = s.w + pad * 2, bh = s.h + pad * 2;

    // Aura — un anneau flouté (f-sel-aura), pas une pile d'anneaux : simuler un
    // dégradé par opacités successives se voit en bandes dès qu'on zoome. Elle
    // détache la forme du fond de bande.
    el('rect', {
      x: bx - 7, y: by - 7, width: bw + 14, height: bh + 14,
      rx: String(rx + 7), ry: String(rx + 7),
      fill: 'none', stroke: 'rgba(255,29,142,0.85)', 'stroke-width': '10',
      filter: 'url(#f-sel-aura)',
      'pointer-events': 'none',
    }, gHandles);
    // Contour en tirets alternés rose / noir : les tirets noirs sont posés
    // PAR-DESSUS un anneau rose plein. C'est l'alternance qui rend le repère
    // lisible partout — une bande pâle avale un contour sombre, une activité
    // foncée avale un contour clair, mais aucun fond ne peut avaler les deux.
    el('rect', {
      x: bx, y: by, width: bw, height: bh, rx: String(rx), ry: String(rx),
      fill: 'none', stroke: SEL_PINK, 'stroke-width': '4.5',
      'pointer-events': 'none',
    }, gHandles);
    el('rect', {
      x: bx, y: by, width: bw, height: bh, rx: String(rx), ry: String(rx),
      fill: 'none', stroke: '#000000', 'stroke-width': '4.5',
      'stroke-dasharray': '11,11',
      'pointer-events': 'none',
    }, gHandles);
  }

  // Indicateurs de port (snap halo) lors du drag depuis un port bleu OU drag d'extrémité de connexion
  const snapDrag = portDrag || connEndDrag;
  if (snapDrag) {
    const curX  = portDrag ? portDrag.curX  : connEndDrag.curX;
    const curY  = portDrag ? portDrag.curY  : connEndDrag.curY;
    const snapId = portDrag ? portDrag.snapShapeId : connEndDrag.snapShapeId;
    const snapDir = portDrag ? portDrag.snapDir    : connEndDrag.snapDir;
    const snapT   = portDrag ? portDrag.snapT      : connEndDrag.snapT;
    const skipId  = portDrag ? portDrag.fromShapeId : null;

    const SHOW_R = 120;
    for (const s of state.shapes) {
      if (skipId !== null && s.id === skipId) continue;
      const distToShape = Math.hypot(curX - (s.x + s.w/2), curY - (s.y + s.h/2));
      if (distToShape > SHOW_R + Math.max(s.w, s.h)) continue;
      const dPorts = getDetailedPorts(s);
      for (const pt of dPorts) {
        const isSnap = s.id === snapId &&
                       pt.dir === snapDir &&
                       Math.abs(pt.t - snapT) < 0.01;
        el('circle', {
          cx: String(pt.x), cy: String(pt.y), r: isSnap ? '9' : '5',
          fill: isSnap ? '#22c55e' : 'rgba(34,197,94,0.45)',
          stroke: '#ffffff', 'stroke-width': isSnap ? '2' : '1.5',
          'pointer-events': 'none',
        }, gHandles);
        if (isSnap) {
          el('circle', {
            cx: String(pt.x), cy: String(pt.y), r: '16',
            fill: 'none', stroke: '#22c55e', 'stroke-width': '1.5',
            'stroke-dasharray': '4,3', 'pointer-events': 'none',
            opacity: '0.7',
          }, gHandles);
        }
      }
    }
    // Ports des groupes (mêmes points de branchement que les activités)
    for (const grp of (state.groups || [])) {
      if (skipId !== null && grp.id === skipId) continue;
      const b = getGroupBounds(grp);
      if (!b) continue;
      const gcx = b.x + b.w / 2, gcy = b.y + b.h / 2;
      if (Math.hypot(curX - gcx, curY - gcy) > SHOW_R + Math.max(b.w, b.h)) continue;
      for (const pt of getGroupDetailedPorts(b)) {
        const isSnap = grp.id === snapId &&
                       pt.dir === snapDir &&
                       Math.abs(pt.t - snapT) < 0.01;
        el('circle', {
          cx: String(pt.x), cy: String(pt.y), r: isSnap ? '9' : '5',
          fill: isSnap ? '#22c55e' : 'rgba(34,197,94,0.45)',
          stroke: '#ffffff', 'stroke-width': isSnap ? '2' : '1.5',
          'pointer-events': 'none',
        }, gHandles);
        if (isSnap) {
          el('circle', {
            cx: String(pt.x), cy: String(pt.y), r: '16',
            fill: 'none', stroke: '#22c55e', 'stroke-width': '1.5',
            'stroke-dasharray': '4,3', 'pointer-events': 'none',
            opacity: '0.7',
          }, gHandles);
        }
      }
    }
  }
}

/* ══════════════════════════════════════════════════
   RENDER — GROUPS (containers visuels)
   ══════════════════════════════════════════════════ */

function renderGroups() {
  if (!gGroups) return;
  gGroups.innerHTML = '';
  if (!state.groups || state.groups.length === 0) return;

  for (const grp of state.groups) {
    const shapes = state.shapes.filter(s => grp.shapeIds.includes(s.id));
    if (shapes.length === 0) continue;

    const PAD = 22, LABEL_H = 24;
    const xs = shapes.flatMap(s => [s.x, s.x + s.w]);
    const ys = shapes.flatMap(s => [s.y, s.y + s.h]);
    const gx = Math.min(...xs) - PAD;
    const gy = Math.min(...ys) - PAD - LABEL_H;
    const gw = Math.max(...xs) - Math.min(...xs) + PAD * 2;
    const gh = Math.max(...ys) - Math.min(...ys) + PAD * 2 + LABEL_H;

    const color = grp.color || '#b3a0ff';
    const isSel = selectedGroup === grp.id;
    const isHL  = groupHighlightId === grp.id;

    const isCollapsedPile = grp.isPile && collapsedPiles.has(grp.id);

    const grpG = el('g', {
      class: 'group-container',
      'data-group-id': String(grp.id),
    }, gGroups);
    grpG.style.cursor = isCollapsedPile ? 'move' : 'pointer';

    if (grp.isPile) {
      const isCollapsed = collapsedPiles.has(grp.id);

      // When collapsed: compact card stack; when expanded: full bounding box
      let bx = gx, by = gy, bw = gw, bh = gh;
      if (isCollapsed) {
        bw = 140; bh = 72;
        bx = (gx + gw / 2) - bw / 2;
        by = (gy + gh / 2) - bh / 2;
      }

      // Stacked card effect for piles
      for (const [dx, dy] of [[8, 8], [4, 4]]) {
        el('rect', {
          x: bx + dx, y: by + dy, width: bw, height: bh, rx: 14, ry: 14,
          fill: 'rgba(124,58,237,0.10)',
          stroke: 'rgba(124,58,237,0.45)',
          'stroke-width': '2',
          'pointer-events': 'none',
        }, grpG);
      }
      el('rect', {
        x: bx, y: by, width: bw, height: bh, rx: 14, ry: 14,
        fill: isSel ? 'rgba(124,58,237,0.26)' : (isHL ? 'rgba(124,58,237,0.22)' : 'rgba(124,58,237,0.16)'),
        stroke: isSel || isHL ? '#9f7aea' : color,
        'stroke-width': isSel || isHL ? '4.5' : '3.5',
        'stroke-dasharray': '10,6',
      }, grpG);

      // Pile label badge — toggles collapse on click
      const chevron = isCollapsed ? '▸' : '▾';
      const pileLabel = (grp.label || 'Pile') + '  ' + chevron + '  ' + shapes.length;
      const lblW = Math.min(160, pileLabel.length * 7.5 + 16);
      const badgeX = bx + 10;
      const badgeY = by - 18;

      const badgeG = document.createElementNS('http://www.w3.org/2000/svg', 'g');
      badgeG.style.cursor = 'pointer';
      el('rect', { x: badgeX, y: badgeY, width: lblW, height: 18, rx: 6, fill: '#7c3aed', opacity: '0.92' }, badgeG);
      const bt = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      bt.setAttribute('x', String(badgeX + lblW / 2));
      bt.setAttribute('y', String(badgeY + 12));
      bt.setAttribute('text-anchor', 'middle');
      bt.setAttribute('fill', '#ffffff');
      bt.setAttribute('font-size', '10');
      bt.setAttribute('font-weight', '700');
      bt.setAttribute('font-family', 'Segoe UI, sans-serif');
      bt.setAttribute('pointer-events', 'none');
      bt.textContent = pileLabel;
      badgeG.appendChild(bt);
      grpG.appendChild(badgeG);

      badgeG.addEventListener('click', e => {
        e.stopPropagation();
        if (collapsedPiles.has(grp.id)) collapsedPiles.delete(grp.id);
        else collapsedPiles.add(grp.id);
        render();
      });
    } else {
      // Le fond reprend la couleur du groupe (et non plus un violet fixe quasi
      // invisible) : c'est ce qui rend le périmètre lisible d'un coup d'œil.
      el('rect', {
        x: gx, y: gy, width: gw, height: gh, rx: 18, ry: 18,
        fill: isHL ? hexToRgba('#fccdff', 0.22) : hexToRgba(color, isSel ? 0.26 : 0.16),
        stroke: isHL ? '#fccdff' : color,
        'stroke-width': isSel || isHL ? '4.5' : '3.5',
        'stroke-dasharray': '10,6',
      }, grpG);

      // Badge label for regular groups
      const lblW = Math.min(120, (grp.label || 'Groupe').length * 8 + 20);
      el('rect', { x: gx + 12, y: gy + 5, width: lblW, height: LABEL_H - 6, rx: 7, fill: isHL ? '#fccdff' : color, opacity: '0.9' }, grpG);
      const t = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      t.setAttribute('x', String(gx + 12 + lblW / 2));
      t.setAttribute('y', String(gy + 17));
      t.setAttribute('text-anchor', 'middle');
      t.setAttribute('fill', isHL ? '#5b0070' : '#ffffff');
      t.setAttribute('font-size', '11');
      t.setAttribute('font-weight', '700');
      t.setAttribute('font-family', 'Segoe UI, sans-serif');
      t.setAttribute('pointer-events', 'none');
      t.textContent = grp.label || 'Groupe';
      grpG.appendChild(t);
    }

    // Poignées de connexion du groupe : sans elles, on pouvait viser un groupe
    // avec une flèche mais jamais en partir. Mêmes points que ceux sur lesquels
    // une flèche s'aimante (getGroupDetailedPorts) — écart constant, quantité
    // proportionnelle à la taille du groupe, donc alignables sur les activités.
    // Dessinées en dernier pour rester nettes par-dessus le cadre.
    if (!window.OPTIQCARTO_READONLY && !portDrag && selectedConn === null &&
        (isSel || isHL || groupHoverId === grp.id)) {
      const ps = 10 / vpScale, sw = 1.5 / vpScale;
      const byDir = { top: [], bottom: [], left: [], right: [] };
      for (const p of getGroupDetailedPorts({ x: gx, y: gy, w: gw, h: gh })) byDir[p.dir].push(p);

      for (const dir of ['top', 'bottom', 'left', 'right']) {
        const list = byDir[dir];
        // La poignée mesure 10 px à l'écran quel que soit le zoom : dézoomé, des
        // points espacés de 21 px carto se recouvrent et forment un bandeau plein.
        // On n'en montre qu'un sur k — l'écart affiché reste régulier, et
        // l'aimantation, elle, continue d'utiliser la grille complète.
        let k = 1;
        if (list.length > 1) {
          const horiz = dir === 'top' || dir === 'bottom';
          const gapPx = Math.abs(horiz ? list[1].x - list[0].x : list[1].y - list[0].y) * vpScale;
          k = Math.max(1, Math.ceil(14 / Math.max(gapPx, 0.01)));
        }
        for (let i = 0; i < list.length; i += k) {
          const p = list[i];
          el('rect', {
            x: p.x - ps / 2, y: p.y - ps / 2, width: ps, height: ps,
            fill: tool === 'connect' ? '#1f7a54' : '#7c3aed',
            stroke: '#ffffff', 'stroke-width': sw, rx: '2',
            'data-port': p.dir,
            'data-group-port': String(grp.id),
            'data-port-t': String(p.t),
            cursor: 'crosshair',
          }, grpG);
        }
      }
    }

    grpG.addEventListener('click', e => {
      e.stopPropagation();
      if (tool !== 'select') return;
      selectedGroup = selectedGroup === grp.id ? null : grp.id;
      selectedShapes.clear(); selectedConn = null; selectedBand = null;
      render(); updateProps();
      if (selectedGroup !== null) setPropsOpen(true);
    });
  }
}

/* ══════════════════════════════════════════════════
   HIGHLIGHT GROUPE (grise tout sauf le groupe ciblé)
   ══════════════════════════════════════════════════ */

function applyGroupHighlight() {
  if (groupHighlightId === null) {
    gOverlay.innerHTML = '';
    // Reset opacities
    gShapes.querySelectorAll('.shape-group').forEach(sg => { sg.style.opacity = ''; });
    gConns.querySelectorAll('path[data-type="conn"]').forEach(p => { p.style.opacity = ''; p.style.stroke = ''; });
    return;
  }
  const grp = state.groups.find(g => g.id === groupHighlightId);
  if (!grp) { groupHighlightId = null; applyGroupHighlight(); return; }

  const inGroup = new Set(grp.shapeIds);
  const inConnGroup = new Set(
    state.connections
      .filter(c => inGroup.has(c.fromId) || inGroup.has(c.toId))
      .map(c => c.id)
  );

  // Dim shapes not in group
  gShapes.querySelectorAll('.shape-group').forEach(sg => {
    const id = parseInt(sg.getAttribute('data-id'));
    sg.style.opacity = inGroup.has(id) ? '1' : '0.07';
  });

  // Dim + recolor connections
  gConns.querySelectorAll('path[data-type="conn"]').forEach(p => {
    const id = parseInt(p.getAttribute('data-id'));
    if (inConnGroup.has(id)) {
      p.style.opacity = '1';
      p.setAttribute('stroke', '#fccdff');
    } else {
      p.style.opacity = '0.07';
    }
  });

  // Tint overlay on highlighted shapes
  gOverlay.innerHTML = '';
  state.shapes.filter(s => inGroup.has(s.id)).forEach(s => {
    if (s.type === 'process' || s.type === 'special') {
      el('rect', { x: s.x, y: s.y, width: s.w, height: s.h, rx: '16', fill: '#fccdff', opacity: '0.22', 'pointer-events': 'none' }, gOverlay);
    } else if (s.type === 'start-end') {
      el('ellipse', { cx: s.x + s.w/2, cy: s.y + s.h/2, rx: s.w/2, ry: s.h/2, fill: '#fccdff', opacity: '0.22', 'pointer-events': 'none' }, gOverlay);
    } else if (s.type === 'decision') {
      const cx = s.x + s.w/2, cy = s.y + s.h/2;
      el('path', { d: `M ${cx},${s.y} L ${s.x+s.w},${cy} L ${cx},${s.y+s.h} L ${s.x},${cy} Z`, fill: '#fccdff', opacity: '0.22', 'pointer-events': 'none' }, gOverlay);
    }
  });
}

/* ══════════════════════════════════════════════════
   RENDER ALL
   ══════════════════════════════════════════════════ */

function updateMultiselectBadge() {
  const badge = document.getElementById('multiselect-badge');
  const countEl = document.getElementById('multiselect-count');
  if (!badge) return;
  if (selectedShapes.size > 1) {
    if (countEl) countEl.textContent = String(selectedShapes.size);
    badge.style.display = 'flex';
  } else {
    badge.style.display = 'none';
  }
}

function render() {
  renderBands();
  renderLegend();
  renderGroups();
  renderConnections();
  renderShapes();
  renderHandles();
  renderCanvasMap();
  applyGroupHighlight();
  updateMultiselectBadge();
}

/* ══════════════════════════════════════════════════
   RENDER — CANVAS MAP (left panel live list)
   ══════════════════════════════════════════════════ */

/* ── Recherche dans l'index du canevas ───────────────────────
   ⚠️ Elle MASQUE les lignes, elle ne redessine pas la liste : `render()` la
   reconstruit déjà à chaque image, et la reconstruire à chaque frappe ferait
   perdre le curseur du champ qu'on tape.
   ⚠️ Et elle écoute `input`, pas `change` : branchée sur `change`, elle ne
   filtrerait rien PENDANT la frappe, sans la moindre erreur pour le dire. */
let _filtreIndex = '';

function _normIndex(t) {
  return String(t == null ? '' : t)
    .toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();
}

function _filtrerIndex() {
  const list = document.getElementById('canvas-map-list');
  if (!list) return;
  const q = _normIndex(_filtreIndex);
  let section = null, vusSection = 0, total = 0, montres = 0;
  for (const el of Array.from(list.children)) {
    if (el.classList.contains('left-section-label')) {
      // ⚠️ Une section dont toutes les lignes sont masquées n'annonce plus
      // rien : on la masque aussi, sinon on lit « Formes » suivi de rien.
      if (section) section.hidden = vusSection === 0;
      section = el; vusSection = 0;
      continue;
    }
    total++;
    const ok = !q || _normIndex(el.textContent).includes(q);
    el.hidden = !ok;
    if (ok) { vusSection++; montres++; }
  }
  if (section) section.hidden = vusSection === 0;

  const compte = document.getElementById('cmap-count');
  if (!compte) return;
  compte.textContent = q
    ? (montres ? _L('editor.cmap_sur', montres, total) : _L('editor.cmap_vide'))
    : (total === 1 ? _L('editor.cmap_total_1') : _L('editor.cmap_total', total));
}

function renderCanvasMap() {
  const list = document.getElementById('canvas-map-list');
  if (!list) return;
  list.innerHTML = '';

  // ── Groupes ─────────────────────────────────────
  if (state.groups && state.groups.length > 0) {
    const gl = document.createElement('div');
    gl.className = 'left-section-label';
    gl.innerHTML = '<i class="fa-solid fa-object-group"></i> Groupes';
    list.appendChild(gl);

    state.groups.forEach(grp => {
      const isHL = groupHighlightId === grp.id;
      const isExp = expandedGroups.has(grp.id);
      const color = grp.color || '#b3a0ff';

      const header = document.createElement('div');
      header.className = 'cmap-group-header' + (isHL ? ' highlighted' : '') + (isExp ? ' open' : '');
      header.innerHTML = `
        <span class="cmap-group-dot" style="background:${_esc(color)}"></span>
        <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${_esc(grp.label || 'Groupe')}</span>
        <span class="cmap-group-count">${grp.shapeIds.length}</span>
        <i class="fa-solid fa-chevron-right cmap-group-arrow"></i>`;

      header.addEventListener('click', () => {
        if (groupHighlightId === grp.id) {
          groupHighlightId = null;
        } else {
          groupHighlightId = grp.id;
          fitView();
        }
        render();
      });

      header.querySelector('.cmap-group-arrow').addEventListener('click', e => {
        e.stopPropagation();
        if (expandedGroups.has(grp.id)) expandedGroups.delete(grp.id);
        else expandedGroups.add(grp.id);
        renderCanvasMap();
      });

      list.appendChild(header);

      if (isExp) {
        state.shapes.filter(s => grp.shapeIds.includes(s.id)).forEach(s => {
          const sub = document.createElement('div');
          sub.className = 'cmap-group-subitem';
          sub.innerHTML = `<span class="cmap-color-swatch" style="background:${_esc(s.color)}"></span><span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${_esc(s.label || '(sans label)')}</span>`;
          sub.addEventListener('click', () => {
            selectShape(s.id, false, false);
            if (!propsOpen) setPropsOpen(true);
            render(); updateProps();
          });
          list.appendChild(sub);
        });
      }
    });
  }

  // ── Bandes ──────────────────────────────────────
  if (state.bands.length > 0) {
    const bl = document.createElement('div');
    bl.className = 'left-section-label';
    bl.innerHTML = '<i class="fa-solid fa-table-columns"></i> Bandes';
    list.appendChild(bl);

    state.bands.forEach(band => {
      const item = document.createElement('div');
      item.className = 'cmap-item' + (selectedBand === band.id ? ' selected' : '');
      item.innerHTML = `<span class="cmap-color-swatch" style="background:${_esc(band.color)}"></span><span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${_esc(band.label || '(sans nom)')}</span>`;
      item.addEventListener('click', () => {
        selectedShapes.clear(); selectedConn = null;
        selectedBand = (selectedBand === band.id) ? null : band.id;
        if (selectedBand !== null && !propsOpen) setPropsOpen(true);
        render(); updateProps();
      });
      list.appendChild(item);
    });
  }

  // Formes (exclude shapes that belong to pile groups — they appear under Groupes)
  const pileShapeIds = new Set(
    (state.groups || []).filter(g => g.isPile).flatMap(g => g.shapeIds)
  );
  const nonPileShapes = state.shapes.filter(s => !pileShapeIds.has(s.id));
  if (nonPileShapes.length > 0) {
    const sl = document.createElement('div');
    sl.className = 'left-section-label';
    sl.innerHTML = '<i class="fa-solid fa-shapes"></i> Formes';
    list.appendChild(sl);

    const sorted = [...nonPileShapes].sort((a, b) =>
      (a.label || '').localeCompare(b.label || '', 'fr', { sensitivity: 'base' })
    );
    sorted.forEach(s => {
      const isSel = selectedShapes.has(s.id);
      const item = document.createElement('div');
      item.className = 'cmap-item' + (isSel ? ' selected' : '');
      item.innerHTML = `<span class="cmap-color-swatch" style="background:${_esc(s.color)}"></span><span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${_esc(s.label || '(sans label)')}</span>`;
      item.addEventListener('click', () => {
        selectShape(s.id, false, false);
        focusOnShape(s, true);
        if (!propsOpen) setPropsOpen(true);
        render(); updateProps();
      });
      list.appendChild(item);
    });
  }

  // Connexions
  if (state.connections.length > 0) {
    const cl = document.createElement('div');
    cl.className = 'left-section-label';
    cl.innerHTML = `<i class="fa-solid fa-bezier-curve"></i> ${_L('carto.connections')}`;
    list.appendChild(cl);

    const connSorted = [...state.connections].sort((a, b) => {
      const la = a.label || (state.shapes.find(s => s.id === a.fromId)?.label || '') + ' → ' + (state.shapes.find(s => s.id === a.toId)?.label || '');
      const lb = b.label || (state.shapes.find(s => s.id === b.fromId)?.label || '') + ' → ' + (state.shapes.find(s => s.id === b.toId)?.label || '');
      return la.localeCompare(lb, 'fr', { sensitivity: 'base' });
    });
    connSorted.forEach(c => {
      const isSel = selectedConn === c.id;
      const from = state.shapes.find(s => s.id === c.fromId);
      const to   = state.shapes.find(s => s.id === c.toId);
      const item = document.createElement('div');
      item.className = 'cmap-item' + (isSel ? ' selected' : '');
      const label = c.label || `${from?.label || '?'} → ${to?.label || '?'}`;
      item.innerHTML = `<span class="cmap-color-swatch" style="background:${_esc(c.color)};border-radius:50%"></span><span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${_esc(label)}</span>`;
      item.addEventListener('click', () => {
        selectConn(c.id);
        if (!propsOpen) setPropsOpen(true);
        render(); updateProps();
      });
      list.appendChild(item);
    });
  }

  // La liste vient d'être reconstruite : le filtre en cours doit s'y
  // reposer, sinon taper puis déplacer une forme rendrait tout visible.
  _filtrerIndex();
}

/* ══════════════════════════════════════════════════
   HISTORY
   ══════════════════════════════════════════════════ */

function snapshot() {
  state.collapsedPileIds = [...collapsedPiles]; // persistance de l'état ouvert/fermé
  history = history.slice(0, histIndex + 1);
  history.push(JSON.stringify(state));
  histIndex = history.length - 1;
  if (!isDirty) {
    isDirty = true;
    _scheduleAutoSave();
  }
}

function _restoreCollapsedPiles() {
  if (state.collapsedPileIds) {
    collapsedPiles = new Set(state.collapsedPileIds.map(Number));
  } else {
    // Aucune donnée sauvegardée : toutes les piles sont fermées par défaut
    collapsedPiles = new Set((state.groups || []).filter(g => g.isPile).map(g => g.id));
  }
}

function undo() {
  if (window.OPTIQCARTO_READONLY) return;
  if (histIndex <= 0) return;
  histIndex--;
  state = JSON.parse(history[histIndex]);
  _restoreCollapsedPiles();
  clearSelection();
  render();
  updateProps();
  showToast(_L('editor.toast.undo'));
}

function redo() {
  if (window.OPTIQCARTO_READONLY) return;
  if (histIndex >= history.length - 1) return;
  histIndex++;
  state = JSON.parse(history[histIndex]);
  _restoreCollapsedPiles();
  clearSelection();
  render();
  updateProps();
  showToast(_L('editor.toast.redo'));
}

/* ══════════════════════════════════════════════════
   SELECTION
   ══════════════════════════════════════════════════ */

function clearSelection() {
  selectedShapes.clear();
  selectedConn = null;
  selectedBand = null;
  selectedGroup = null;
}

function selectShape(id, additive = false, triggerAnimation = false) {
  if (!additive) selectedShapes.clear();
  selectedShapes.add(id);
  selectedConn = null;
  selectedBand = null;
  selectedGroup = null;
  if (triggerAnimation) {
    const s = state.shapes.find(s => s.id === id);
    if (s) {
      focusOnShape(s, true);
      requestAnimationFrame(() => animateShapeFloat(id));
    }
  }
}

/* ══════════════════════════════════════════════════
   SELECTION ANIMATION
   ══════════════════════════════════════════════════ */

function focusOnShape(s, animate = true) {
  const r = canvas.getBoundingClientRect();
  const targetScale = Math.min(1.0, Math.min(r.width / (s.w * 1.8), r.height / (s.h * 1.8)));
  const targetX = r.width  / 2 - (s.x + s.w / 2) * targetScale;
  const targetY = r.height / 2 - (s.y + s.h / 2) * targetScale;

  if (!animate) {
    vpX = targetX; vpY = targetY; vpScale = targetScale;
    applyViewport();
    return;
  }

  const startX = vpX, startY = vpY, startScale = vpScale;
  const t0 = performance.now();
  const duration = 400;
  function ease(t) { return t < 0.5 ? 2*t*t : -1 + (4 - 2*t)*t; }

  function frame(now) {
    const raw = Math.min((now - t0) / duration, 1);
    const e = ease(raw);
    vpX = startX + (targetX - startX) * e;
    vpY = startY + (targetY - startY) * e;
    vpScale = startScale + (targetScale - startScale) * e;
    applyViewport();
    if (raw < 1) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

function animateShapeFloat(shapeId) {
  const g = gShapes.querySelector(`[data-id="${shapeId}"]`);
  if (!g) return;
  const at = document.createElementNS('http://www.w3.org/2000/svg', 'animateTransform');
  at.setAttribute('attributeName', 'transform');
  at.setAttribute('type', 'translate');
  at.setAttribute('values', '0,0; 0,-6; 0,0; 0,6; 0,0');
  at.setAttribute('dur', '1.8s');
  at.setAttribute('repeatCount', '2');
  at.setAttribute('additive', 'sum');
  g.appendChild(at);
  setTimeout(() => { if (at.parentNode) at.remove(); }, 3700);
}

function selectConn(id) {
  selectedShapes.clear();
  selectedConn = id;
  selectedBand = null;
  selectedGroup = null;
}

/* ══════════════════════════════════════════════════
   LASSO (BOX SELECT)
   ══════════════════════════════════════════════════ */

function setLassoMode(active) {
  lassoMode = active;
  const btn = document.getElementById('btn-lasso-select');
  if (btn) btn.classList.toggle('active', active);
  if (!active && lassoDrag) _cancelLasso();
}

function _cancelLasso() {
  lassoDrag = null;
  if (gLasso) gLasso.innerHTML = '';
}

function _updateLassoRect() {
  if (!lassoDrag || !gLasso) return;
  const r  = canvas.getBoundingClientRect();
  const lx = Math.min(lassoDrag.startSX, lassoDrag.curSX) - r.left;
  const ly = Math.min(lassoDrag.startSY, lassoDrag.curSY) - r.top;
  const lw = Math.abs(lassoDrag.curSX - lassoDrag.startSX);
  const lh = Math.abs(lassoDrag.curSY - lassoDrag.startSY);
  gLasso.innerHTML = '';
  if (lw < 3 && lh < 3) return;
  el('rect', {
    x: lx, y: ly, width: lw, height: lh,
    fill: 'rgba(59,130,246,0.07)',
    stroke: '#3b82f6',
    'stroke-width': '1.5',
    'stroke-dasharray': '5,4',
    rx: '3', ry: '3',
    'pointer-events': 'none',
  }, gLasso);
}

function _finalizeLasso() {
  if (!lassoDrag) return;
  const { x: wx1, y: wy1 } = screenToSVG(
    Math.min(lassoDrag.startSX, lassoDrag.curSX),
    Math.min(lassoDrag.startSY, lassoDrag.curSY)
  );
  const { x: wx2, y: wy2 } = screenToSVG(
    Math.max(lassoDrag.startSX, lassoDrag.curSX),
    Math.max(lassoDrag.startSY, lassoDrag.curSY)
  );
  for (const s of state.shapes) {
    if (s.x >= wx1 && s.y >= wy1 && (s.x + s.w) <= wx2 && (s.y + s.h) <= wy2) {
      selectedShapes.add(s.id);
    }
  }
  _cancelLasso();
  setLassoMode(false);
  if (selectedShapes.size > 0 && !propsOpen) setPropsOpen(true);
  render();
  updateProps();
}

/* ══════════════════════════════════════════════════
   PILES
   ══════════════════════════════════════════════════ */

function createPile() {
  if (window.OPTIQCARTO_READONLY) return;
  if (selectedShapes.size < 2) {
    showToast(_L('editor.pile_min2'));
    return;
  }
  const selIds = [...selectedShapes];

  // Collect connections from selected shapes to shapes OUTSIDE the selection
  const connsToTarget = {};   // targetId → [{ fromId, label }]
  for (const fromId of selIds) {
    for (const conn of state.connections) {
      if (conn.fromId === fromId && !selIds.includes(conn.toId) && conn.toId != null) {
        if (!connsToTarget[conn.toId]) connsToTarget[conn.toId] = [];
        connsToTarget[conn.toId].push({ fromId, label: conn.label || '' });
      }
    }
  }

  const targetIds = Object.keys(connsToTarget);

  if (targetIds.length === 0) {
    showToast(_L('editor.pile_no_target'));
    return;
  }
  if (targetIds.length > 1) {
    showToast(_L('editor.pile_many_targets', targetIds.length));
    return;
  }

  const targetId = parseInt(targetIds[0]);
  const entries  = connsToTarget[targetIds[0]];

  // Check every selected shape has a connection to target
  const connectedFromIds = new Set(entries.map(e => e.fromId));
  for (const id of selIds) {
    if (!connectedFromIds.has(id)) {
      showToast(_L('editor.pile_not_all'));
      return;
    }
  }

  // Check all connections share the same label
  const uniqueLabels = [...new Set(entries.map(e => e.label))];
  if (uniqueLabels.length > 1) {
    showToast(_L('editor.pile_labels',
      uniqueLabels.map(l => '"' + (l || _L('editor.pile_empty_label')) + '"').join(', ')));
    return;
  }

  if (!state.groups) state.groups = [];
  const id = state.nextId++;
  collapsedPiles.add(id); // fermée par défaut
  state.groups.push({
    id,
    label: uniqueLabels[0] || 'Pile',
    shapeIds: selIds,
    color: '#7c3aed',
    isPile: true,
    pileTargetId: targetId,
  });
  clearSelection();
  selectedGroup = id;
  snapshot();
  render();
  showToast(_L('editor.pile_created'));
}

/* ══════════════════════════════════════════════════
   EDGE AUTO-SCROLL
   ══════════════════════════════════════════════════ */

const EDGE_SCROLL_ZONE  = 40;   // px from canvas edge
const EDGE_SCROLL_SPEED =  6;   // max px/frame at the very edge
const EDGE_DWELL_MS     = 1000; // la souris doit rester immobile ~1s avant activation

function _clearEdgeDwell() {
  if (edgeDwellTimer) { clearTimeout(edgeDwellTimer); edgeDwellTimer = null; }
}

function _edgeScrollStep() {
  if (edgeScrollVX === 0 && edgeScrollVY === 0) { edgeScrollRaf = null; return; }
  vpX += edgeScrollVX;
  vpY += edgeScrollVY;
  applyViewport();
  edgeScrollRaf = requestAnimationFrame(_edgeScrollStep);
}

function _updateEdgeScroll(clientX, clientY) {
  // Auto-scroll au bord réservé à l'OUTIL (éditeur). En lecture seule (viewer),
  // approcher la souris d'un bord ne doit PAS déplacer la carto.
  if (window.OPTIQCARTO_READONLY || isPanning) {
    edgeScrollVX = 0; edgeScrollVY = 0; _clearEdgeDwell(); return;
  }
  const r = canvas.getBoundingClientRect();
  const dL = clientX - r.left, dR = r.right  - clientX;
  const dT = clientY - r.top,  dB = r.bottom - clientY;
  const Z  = EDGE_SCROLL_ZONE, S = EDGE_SCROLL_SPEED;
  const vx = dL < Z ? +Math.round((Z - dL) / Z * S)
           : dR < Z ? -Math.round((Z - dR) / Z * S) : 0;
  const vy = dT < Z ? +Math.round((Z - dT) / Z * S)
           : dB < Z ? -Math.round((Z - dB) / Z * S) : 0;

  // Hors zone → on coupe tout.
  if (vx === 0 && vy === 0) {
    edgeScrollVX = 0; edgeScrollVY = 0; _clearEdgeDwell(); return;
  }

  // Dans la zone, mais la souris vient de bouger → on (ré)arme le délai
  // d'immobilité. Le défilement ne démarre qu'après EDGE_DWELL_MS sans mouvement.
  edgeScrollVX = 0; edgeScrollVY = 0;        // pause tant que ça bouge
  edgePendingVX = vx; edgePendingVY = vy;
  _clearEdgeDwell();
  edgeDwellTimer = setTimeout(() => {
    edgeDwellTimer = null;
    edgeScrollVX = edgePendingVX; edgeScrollVY = edgePendingVY;
    if ((edgeScrollVX !== 0 || edgeScrollVY !== 0) && !edgeScrollRaf)
      edgeScrollRaf = requestAnimationFrame(_edgeScrollStep);
  }, EDGE_DWELL_MS);
}

function _stopEdgeScroll() {
  edgeScrollVX = 0; edgeScrollVY = 0;
  _clearEdgeDwell();
  if (edgeScrollRaf) { cancelAnimationFrame(edgeScrollRaf); edgeScrollRaf = null; }
}

canvas.addEventListener('mouseleave', _stopEdgeScroll);

// ⚠️ `_edgeScrollStep` se rappelle lui-même tant qu'une vitesse est posée, et
// SEULS un déplacement de souris ou une sortie du canevas l'arrêtaient. Or un
// glisser-déposer HTML5 (une forme tirée depuis la barre d'outils) n'émet NI
// mousemove NI mouseleave : une fois lancé, le défilement continuait sous le
// pointeur, la carto filait toute seule et la forme atterrissait ailleurs que
// là où on visait. Tout ce qui met fin au geste le coupe désormais.
for (const ev of ['mouseup', 'dragstart', 'dragend', 'drop', 'blur'])
  window.addEventListener(ev, _stopEdgeScroll);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) _stopEdgeScroll();
});

/* ══════════════════════════════════════════════════
   MOUSE EVENTS
   ══════════════════════════════════════════════════ */

canvas.addEventListener('mousedown', onDown);
canvas.addEventListener('mousemove', onMove);
canvas.addEventListener('mouseup',   onUp);
// ⚠️ Pas d'écouteur `dblclick` : sur une forme ou une flèche, `onDown`
// re-rend le SVG et REMPLACE le nœud pressé. Le navigateur, qui ne trouve plus
// de cible commune entre l'appui et le relâché, n'émet alors ni `click` ni
// `dblclick` — mesuré dans Chromium : renommer une activité ou étiqueter une
// flèche au double-clic ne faisait plus rien. Le double appui est lu sur
// `mousedown` (e.detail = nombre de clics, compté par le système, pas par cible).
canvas.addEventListener('wheel',     onWheel, { passive: false });
canvas.addEventListener('contextmenu', e => e.preventDefault());

function onDown(e) {
  e.preventDefault();
  if (labelEditing) commitLabel();
  if (e.button === 0 && e.detail === 2 && !spaceDown && onDbl(e)) return;

  // Middle-button pan or Space+Left
  if (e.button === 1 || (e.button === 0 && spaceDown)) {
    isPanning = true;
    panStart = { sx: e.clientX, sy: e.clientY, vpX, vpY };
    canvas.style.cursor = 'grabbing';
    return;
  }
  if (e.button !== 0) return;

  // ── Mode lecture seule ──────────────────────────────────────────────
  // Deux lieux, un seul drapeau, et ils n'attendent PAS la même chose d'un clic
  // sur une forme :
  //   · le viewer est une vignette posée dans la page Carte — il previent sa
  //     page parente, qui ouvre la fiche de l'activité ;
  //   · l'éditeur ouvert par un compte qui consulte n'a pas de page parente :
  //     un message envoyé à lui-même ne mènerait nulle part. Il montre donc la
  //     forme dans son panneau Propriétés, en lecture.
  if (window.OPTIQCARTO_READONLY) {
    const shapeTarget = e.target.closest('[data-type="shape"]');
    if (window.OPTIQCARTO_CONSULTATION) {
      if (shapeTarget) {
        const sid = parseInt(shapeTarget.getAttribute('data-id'));
        if (state.shapes.some(sh => sh.id === sid)) {
          selectShape(sid);
          render(); updateProps(); setPropsOpen(true);
          return;
        }
      }
      // Cliquer le fond referme la fiche : sans ça le panneau reste sur une
      // activité qu'on ne regarde plus.
      clearSelection(); render(); updateProps();
      isPanning = true;
      panStart = { sx: e.clientX, sy: e.clientY, vpX, vpY, moved: false };
      return;
    }
    if (shapeTarget) {
      const sid = parseInt(shapeTarget.getAttribute('data-id'));
      const s = state.shapes.find(s => s.id === sid);
      if (s) {
        // En mode connexion, les formes bleues (extco liées) envoient connexion-shape-click
        const origLabel = (s._cxOrig && s.label) || s.label;
        if (_cxActive && _cxMatchedIds.has(String(s.id))) {
          try { window.parent.postMessage({ type: 'connexion-shape-click', activityName: origLabel }, '*'); } catch(_) {}
        } else {
          try { window.parent.postMessage({ t: 'shape-click', label: origLabel, shapeId: s.id, shapeType: s.type, subtype: s.subtype || 'normal' }, '*'); } catch(_) {}
        }
      }
      return;
    }
    isPanning = true;
    panStart = { sx: e.clientX, sy: e.clientY, vpX, vpY, moved: false };
    return;
  }

  const { x, y } = screenToSVG(e.clientX, e.clientY);

  // ── Drag depuis une poignée de port (toujours actif) ─────
  const portEl = e.target.closest('[data-port]');
  if (portEl && !spaceDown) {
    const portName = portEl.getAttribute('data-port');

    // Poignée d'un GROUPE : la source est le groupe lui-même (les connexions
    // savent déjà viser un groupe, cf. _resolveEp).
    const groupPortId = portEl.getAttribute('data-group-port');
    if (groupPortId) {
      const grp = (state.groups || []).find(g => g.id === parseInt(groupPortId));
      const b = grp && getGroupBounds(grp);
      if (b) {
        // data-port-t : position exacte du point le long du côté (les groupes en
        // ont autant que leur taille le permet, pas seulement le milieu).
        const tAttr = portEl.getAttribute('data-port-t');
        const t = tAttr === null ? 0.5 : parseFloat(tAttr);
        const pts = {
          left:   { x: b.x,            y: b.y + b.h * t, dir: 'left',   t },
          right:  { x: b.x + b.w,      y: b.y + b.h * t, dir: 'right',  t },
          top:    { x: b.x + b.w * t,  y: b.y,           dir: 'top',    t },
          bottom: { x: b.x + b.w * t,  y: b.y + b.h,     dir: 'bottom', t },
        };
        portDrag = { fromShapeId: grp.id, fromPort: pts[portName] || pts.right,
                     curX: 0, curY: 0, snapShapeId: null, snapDir: null, snapT: 0.5 };
        canvas.style.cursor = 'crosshair';
      }
      return;
    }

    const fromShapeId = parseInt(portEl.getAttribute('data-shape-id'));
    const shape = state.shapes.find(s => s.id === fromShapeId);
    if (shape) {
      portDrag = { fromShapeId, fromPort: getPorts(shape)[portName], curX: 0, curY: 0, snapShapeId: null, snapDir: null, snapT: 0.5 };
      canvas.style.cursor = 'crosshair';
    }
    return;
  }

  // ── Clic sur zone index de bande (SVG, suit le pan) ──────
  const bandIndexTarget = e.target.closest('[data-band-index]');
  if (bandIndexTarget) {
    const bid = parseInt(bandIndexTarget.getAttribute('data-band-index'));
    selectedShapes.clear();
    selectedConn = null;
    selectedBand = (selectedBand === bid) ? null : bid;
    if (selectedBand !== null && !propsOpen) setPropsOpen(true);
    render(); updateProps();
    return;
  }

  // ── Contrôles UI bandes (actifs quel que soit l'outil) ──
  const bandResizerTarget = e.target.closest('[data-type="band-resizer"]');
  if (bandResizerTarget) {
    isResizingBandWidth = true;
    canvas.style.cursor = 'ew-resize';
    return;
  }
  const bandHeightTarget = e.target.closest('[data-type="band-height-resizer"]');
  if (bandHeightTarget) {
    isResizingBandHeight = true;
    bandHeightResizingId = parseInt(bandHeightTarget.getAttribute('data-band-height-id'));
    const b = state.bands.find(b => b.id === bandHeightResizingId);
    bandHeightStartY = e.clientY;
    bandHeightStartValue = b ? b.height : 180;
    // Compute bottom Y of the resized band at start time
    const bandIdx = state.bands.findIndex(bi => bi.id === bandHeightResizingId);
    let bandBottomY = -200;
    for (let j = 0; j <= bandIdx; j++) {
      if (!state.bands[j].deleted) bandBottomY += state.bands[j].height;
    }
    // Store start Y of all shapes below this band so we can shift them
    bandResizeShapeStarts = state.shapes
      .filter(s => !s.deleted && (s.y + s.h / 2) > bandBottomY)
      .map(s => ({ shape: s, startY: s.y }));
    // Compute minimum height: must contain all shapes whose midpoint is inside this band
    const bandTopY = bandBottomY - bandHeightStartValue;
    let minH = 60;
    for (const s of state.shapes) {
      if (s.deleted) continue;
      const midY = s.y + s.h / 2;
      if (midY > bandTopY && midY <= bandBottomY)
        minH = Math.max(minH, (s.y + s.h) - bandTopY + 24);
    }
    bandResizeMinHeight = minH;
    canvas.style.cursor = 'ns-resize';
    return;
  }
  /* ── Select tool ── */
  if (tool === 'select') {
    // ── Lasso (box select) mode ──
    if (lassoMode) {
      const shapeEl = e.target.closest('[data-type="shape"]');
      if (shapeEl) {
        // Shift-click or plain click on shape while lasso is on → add to selection
        selectShape(parseInt(shapeEl.getAttribute('data-id')), true, false);
        render(); updateProps();
      } else {
        lassoDrag = { startSX: e.clientX, startSY: e.clientY, curSX: e.clientX, curSY: e.clientY };
      }
      return;
    }

    // Drag du label d'une connexion
    const labelEl = e.target.closest('[data-conn-label-id]');
    if (labelEl) {
      const cid = parseInt(labelEl.getAttribute('data-conn-label-id'));
      if (state.connections.find(c => c.id === cid)) {
        labelDrag = { connId: cid };
        canvas.style.cursor = 'grabbing';
      }
      return;
    }

    // Mode ajout d'angle — clic sur la flèche pour insérer un corner
    if (addCornerMode) {
      addCornerMode = false;
      canvas.style.cursor = '';
      document.getElementById('btn-add-corner')?.classList.remove('active');
      const connHit = e.target.closest('[data-type="conn"]');
      if (connHit) {
        const cid = parseInt(connHit.getAttribute('data-id'));
        if (cid === addCornerConnId) {
          const conn = state.connections.find(c => c.id === cid);
          if (conn) {
            const { x, y } = screenToSVG(e.clientX, e.clientY);
            insertCornerOnConn(conn, x, y);
            snapshot(); render(); updateProps();
          }
        }
      }
      addCornerConnId = null;
      return;
    }

    // Suppression d'un coin de connexion via le bouton ×
    const delCornerEl = e.target.closest('[data-conn-del-corner]');
    if (delCornerEl) {
      const cid    = parseInt(delCornerEl.getAttribute('data-conn-del-corner'));
      const ptIdx  = parseInt(delCornerEl.getAttribute('data-del-pt-idx'));
      const conn   = state.connections.find(c => c.id === cid);
      if (conn) {
        if (!conn.userPts) {
          const pts = conn._computedOrthopts || [];
          conn.userPts = pts.slice(1, -1).map(p => ({ x: p.x, y: p.y }));
        }
        if (ptIdx >= 1 && ptIdx - 1 < conn.userPts.length) {
          conn.userPts.splice(ptIdx - 1, 1);
          if (conn.userPts.length === 0) conn.userPts = null;
        }
        snapshot(); render();
      }
      return;
    }

    // Drag d'un coin de connexion — déplacement libre en X et Y
    const cornerEl = e.target.closest('[data-conn-corner]');
    if (cornerEl) {
      const cid   = parseInt(cornerEl.getAttribute('data-conn-corner'));
      let   ptIdx = parseInt(cornerEl.getAttribute('data-pt-idx'));
      const { x, y } = screenToSVG(e.clientX, e.clientY);
      const conn = state.connections.find(c => c.id === cid);
      if (!conn) return;
      const pts = conn._computedOrthopts || [];
      if (ptIdx < 1 || ptIdx >= pts.length - 1) return;
      if (!conn.userPts) conn.userPts = pts.slice(1, -1).map(p => ({ x: p.x, y: p.y }));

      // Pre-expand: insert helper corners when dragged corner is adjacent to src or dst.
      // This guarantees all angles stay at 90° during drag.
      const N = pts.length;
      const needPrevHelper = ptIdx === 1;
      const needNextHelper = ptIdx === N - 2;

      let srcToCornerIsH = false, cornerToDstIsH = false;
      if (needPrevHelper || needNextHelper) {
        srcToCornerIsH = Math.abs(pts[1].x - pts[0].x) > Math.abs(pts[1].y - pts[0].y);
        cornerToDstIsH = Math.abs(pts[N-1].x - pts[N-2].x) > Math.abs(pts[N-1].y - pts[N-2].y);
        if (needPrevHelper) {
          const A = srcToCornerIsH
            ? { x: pts[ptIdx].x, y: pts[0].y }
            : { x: pts[0].x,     y: pts[ptIdx].y };
          conn.userPts.splice(ptIdx - 1, 0, A);
          ptIdx++; // dragged corner shifted right
        }
        if (needNextHelper) {
          const origCorner = pts[needPrevHelper ? ptIdx - 1 : N - 2];
          const B = cornerToDstIsH
            ? { x: origCorner.x, y: pts[N-1].y }
            : { x: pts[N-1].x,   y: origCorner.y };
          conn.userPts.splice(ptIdx, 0, B);
        }
      }

      // Rebuild startPts from expanded userPts
      const newStartPts = [pts[0], ...conn.userPts.map(p => ({ x: p.x, y: p.y })), pts[N-1]];

      cornerSnapPreview = false;
      cornerDrag = {
        connId: cid, ptIdx,
        startX: x, startY: y,
        startPts: newStartPts,
        needPrevHelper, needNextHelper,
        srcToCornerIsH, cornerToDstIsH,
        noSnap: needPrevHelper || needNextHelper,
      };
      canvas.style.cursor = 'move';
      return;
    }

    // Drag d'une extrémité de connexion
    const connEndEl = e.target.closest('[data-conn-end]');
    if (connEndEl) {
      const cid  = parseInt(connEndEl.getAttribute('data-conn-id'));
      const which = connEndEl.getAttribute('data-conn-end');
      connEndDrag = { connId: cid, which, curX: x, curY: y, snapShapeId: null, snapDir: null };
      canvas.style.cursor = 'grabbing';
      return;
    }

    // Did we click a connection?
    const connTarget = e.target.closest('[data-type="conn"]');
    if (connTarget) {
      const cid = parseInt(connTarget.getAttribute('data-id'));
      selectConn(cid);
      if (!propsOpen) setPropsOpen(true);
      render();
      updateProps();
      return;
    }

    // Drag d'une pile fermée → déplace toutes ses formes ensemble
    const collapsedGrpTarget = e.target.closest('[data-group-id]');
    if (collapsedGrpTarget) {
      const gid = parseInt(collapsedGrpTarget.getAttribute('data-group-id'));
      const grp = state.groups && state.groups.find(g => g.id === gid);
      if (grp && grp.isPile && collapsedPiles.has(gid)) {
        selectedGroup = gid;
        selectedShapes.clear(); selectedConn = null; selectedBand = null;
        dragData = {
          mx: x, my: y,
          moved: false,
          pileGroupId: gid,
          shapes: grp.shapeIds.map(id => {
            const s = state.shapes.find(s => s.id === id);
            const b = s ? getBandForY(s.y + s.h / 2) : null;
            return s ? { id, ox: s.x, oy: s.y, bandId: b ? b.id : null } : null;
          }).filter(Boolean),
        };
        isDragging = true;
        // Ne pas appeler render() ici : le DOM serait reconstruit avant le click event,
        // ce qui empêcherait le toggle de la pile par clic simple.
        updateProps();
        if (!propsOpen) setPropsOpen(true);
        return;
      }
    }

    // Did we click a shape?
    const shapeTarget = e.target.closest('[data-type="shape"]');
    if (shapeTarget) {
      const sid = parseInt(shapeTarget.getAttribute('data-id'));
      selectShape(sid, e.shiftKey, false);
      if (!propsOpen) setPropsOpen(true);

      // Prepare drag
      dragData = {
        mx: x, my: y, moved: false,
        shapes: [...selectedShapes].map(id => {
          const s = state.shapes.find(s => s.id === id);
          const b = getBandForY(s.y + s.h / 2);
          return { id, ox: s.x, oy: s.y, bandId: b ? b.id : null };
        }),
      };
      isDragging = true;
      render();
      updateProps();
      return;
    }

    // Start panning; deselect only on mouseup if the mouse didn't actually move
    isPanning = true;
    panStart = { sx: e.clientX, sy: e.clientY, vpX, vpY, moved: false };
    return;
  }

  /* ── Connect tool ── */
  if (tool === 'connect') {
    const shapeTarget = e.target.closest('[data-type="shape"]');
    const groupTarget = !shapeTarget ? e.target.closest('[data-group-id]') : null;
    const targetEl = shapeTarget || groupTarget;
    if (!targetEl) { connecting = null; render(); return; }

    const sid = shapeTarget
      ? parseInt(shapeTarget.getAttribute('data-id'))
      : parseInt(groupTarget.getAttribute('data-group-id'));

    if (!connecting) {
      connecting = { fromId: sid };
      render();
    } else if (connecting.fromId !== sid) {
      const exists = state.connections.some(c => c.fromId === connecting.fromId && c.toId === sid);
      if (!exists) {
        if (wouldBeBackwards(connecting.fromId, sid)) {
          showToast(_L('editor.toast.backward_arrow'));
        } else {
          const fromShape = state.shapes.find(s => s.id === connecting.fromId);
          state.connections.push({
            id: state.nextId++,
            fromId: connecting.fromId,
            toId: sid,
            style: 'solid',
            routing: state.defaultRouting || 'smooth',
            color: fromShape ? fromShape.color : '#9ca3af',
            label: '',
            decisionBranch: null,
          });
          _checkRenvoiAutoLink(connecting.fromId, sid);
          snapshot();
        }
      }
      connecting = null;
      render();
    }
    return;
  }

  // Les formes sont créées uniquement par drag & drop depuis la barre d'outils
}

function onMove(e) {
  _updateEdgeScroll(e.clientX, e.clientY);

  /* ── Lasso drag ── */
  if (lassoDrag) {
    lassoDrag.curSX = e.clientX;
    lassoDrag.curSY = e.clientY;
    _updateLassoRect();
    return;
  }

  /* ── Band width resizing ── */
  if (isResizingBandWidth) {
    const { x } = screenToSVG(e.clientX, e.clientY);
    state.bandWidth = Math.max(200, Math.round(x));
    render();
    return;
  }

  /* ── Band height resizing ── */
  if (isResizingBandHeight) {
    const dy = (e.clientY - bandHeightStartY) / vpScale;
    const b = state.bands.find(b => b.id === bandHeightResizingId);
    if (b) {
      const newHeight = Math.max(bandResizeMinHeight, Math.round(bandHeightStartValue + dy));
      const delta = newHeight - bandHeightStartValue;
      b.height = newHeight;
      for (const { shape, startY } of bandResizeShapeStarts) {
        shape.y = startY + delta;
      }
      render();
    }
    return;
  }

  /* ── Panning ── */
  if (isPanning && panStart) {
    const dx = e.clientX - panStart.sx;
    const dy = e.clientY - panStart.sy;
    if (!panStart.moved && Math.hypot(dx, dy) > 4) {
      panStart.moved = true;
      canvas.style.cursor = 'grabbing';
    }
    vpX = panStart.vpX + dx;
    vpY = panStart.vpY + dy;
    applyViewport();
    return;
  }

  /* ── Port drag — aperçu de la connexion ── */
  if (portDrag) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    portDrag.curX = x;
    portDrag.curY = y;
    portDrag.snapShapeId = null;
    portDrag.snapDir     = null;
    portDrag.snapT       = 0.5;
    portDrag.snapX       = null;
    portDrag.snapY       = null;

    const SNAP_R = 55;
    let bestDist = SNAP_R, bestId = null, bestPt = null;
    for (const s of state.shapes) {
      if (s.id === portDrag.fromShapeId) continue;
      for (const pt of getDetailedPorts(s)) {
        const d = Math.hypot(x - pt.x, y - pt.y);
        if (d < bestDist) { bestDist = d; bestId = s.id; bestPt = pt; }
      }
    }
    for (const grp of (state.groups || [])) {
      if (grp.id === portDrag.fromShapeId) continue;
      for (const pt of getGroupDetailedPorts(grp)) {
        const d = Math.hypot(x - pt.x, y - pt.y);
        if (d < bestDist) { bestDist = d; bestId = grp.id; bestPt = pt; }
      }
    }
    if (bestId !== null && bestPt) {
      portDrag.snapShapeId = bestId;
      portDrag.snapDir     = bestPt.dir;
      portDrag.snapT       = bestPt.t;
      portDrag.snapX       = bestPt.x;
      portDrag.snapY       = bestPt.y;
    }

    gOverlay.innerHTML = '';
    const fp = portDrag.fromPort;
    const tx = (portDrag.snapShapeId !== null && portDrag.snapX != null) ? portDrag.snapX : x;
    const ty = (portDrag.snapShapeId !== null && portDrag.snapY != null) ? portDrag.snapY : y;
    el('path', {
      d: `M ${fp.x},${fp.y} L ${tx},${ty}`,
      fill: 'none', stroke: '#3b82f6',
      'stroke-width': `${Math.max(1, 2 / vpScale)}`,
      'stroke-dasharray': `${Math.max(4, 7 / vpScale)},${Math.max(3, 5 / vpScale)}`,
      'pointer-events': 'none',
    }, gOverlay);
    renderHandles();
    return;
  }

  /* ── Drag d'un label de connexion (contraint au polyline) ── */
  if (labelDrag) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    const conn = state.connections.find(c => c.id === labelDrag.connId);
    if (conn) {
      if (conn._computedOrthopts && conn._computedOrthopts.length >= 2) {
        conn.labelOffset = snapToPolyline(conn._computedOrthopts, x, y, 0);
      } else {
        conn.labelOffset = { x, y };
      }
      render();
    }
    return;
  }

  /* ── Drag d'un coin de connexion (X et Y libres) ── */
  if (cornerDrag) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    const conn = state.connections.find(c => c.id === cornerDrag.connId);
    if (!conn || !conn.userPts) return;
    const dx   = x - cornerDrag.startX;
    const dy   = y - cornerDrag.startY;
    const sp   = cornerDrag.startPts; // snapshot des orthopts au début du drag
    const i    = cornerDrag.ptIdx;    // index dans orthopts (1..N-2)
    const N    = sp.length;

    const newX = sp[i].x + dx;
    const newY = sp[i].y + dy;

    // Déplacer le coin draggé (userPts[i-1])
    conn.userPts[i - 1] = { x: newX, y: newY };

    // Propagation aux coins adjacents pour maintenir l'orthogonalité
    const prevIsH = i > 0 &&
      Math.abs(sp[i - 1].x - sp[i].x) > Math.abs(sp[i - 1].y - sp[i].y);
    const nextIsH = i < N - 1 &&
      Math.abs(sp[i + 1].x - sp[i].x) > Math.abs(sp[i + 1].y - sp[i].y);

    // Segment précédent horizontal → propager Y au coin précédent
    if (prevIsH && i - 2 >= 0) {
      conn.userPts[i - 2] = { x: sp[i - 1].x, y: newY };
    }
    // Segment précédent vertical → propager X au coin précédent
    if (!prevIsH && i - 2 >= 0) {
      conn.userPts[i - 2] = { x: newX, y: sp[i - 1].y };
    }
    // Segment suivant horizontal → propager Y au coin suivant
    if (nextIsH && i < N - 2) {
      conn.userPts[i] = { x: sp[i + 1].x, y: newY };
    }
    // Segment suivant vertical → propager X au coin suivant
    if (!nextIsH && i < N - 2) {
      conn.userPts[i] = { x: newX, y: sp[i + 1].y };
    }

    // Analytically override helper positions to guarantee right angles even when
    // the direction detection above is ambiguous (degenerate initial positions).
    if (cornerDrag.needPrevHelper) {
      // A is at userPts[i-2]; fp is sp[0]
      conn.userPts[i - 2] = cornerDrag.srcToCornerIsH
        ? { x: newX,      y: sp[0].y }
        : { x: sp[0].x,   y: newY    };
    }
    if (cornerDrag.needNextHelper) {
      // B is at userPts[i]; tp is sp[N-1]
      conn.userPts[i] = cornerDrag.cornerToDstIsH
        ? { x: newX,      y: sp[N - 1].y }
        : { x: sp[N - 1].x, y: newY      };
    }

    // Snap-to-straight : angle ≈ 180° (177–183°) → preview suppression
    // Disabled when helpers were auto-inserted (noSnap) to avoid false positives.
    if (!cornerDrag.noSnap) {
      const up = conn.userPts;
      const prevPt = (i - 2 >= 0 && up[i - 2]) ? up[i - 2] : sp[0];
      const nextPt = (i <= up.length - 1 && up[i])  ? up[i]  : sp[N - 1];
      const angle  = cornerAngleDeg(prevPt, { x: newX, y: newY }, nextPt);
      cornerSnapPreview = angle >= 177 && angle <= 183;
    }

    render();
    return;
  }

  /* ── Drag d'extrémité de connexion ── */
  if (connEndDrag) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    connEndDrag.curX = x;
    connEndDrag.curY = y;
    connEndDrag.snapShapeId = null;
    connEndDrag.snapDir    = null;
    connEndDrag.snapT      = 0.5;

    const SNAP_R = 55; // rayon de snap en px SVG
    let bestDist = SNAP_R, bestId = null, bestPt = null;
    for (const s of state.shapes) {
      for (const pt of getDetailedPorts(s)) {
        const d = Math.hypot(x - pt.x, y - pt.y);
        if (d < bestDist) { bestDist = d; bestId = s.id; bestPt = pt; }
      }
    }
    for (const grp of (state.groups || [])) {
      for (const pt of getGroupDetailedPorts(grp)) {
        const d = Math.hypot(x - pt.x, y - pt.y);
        if (d < bestDist) { bestDist = d; bestId = grp.id; bestPt = pt; }
      }
    }
    if (bestId !== null && bestPt) {
      connEndDrag.snapShapeId = bestId;
      connEndDrag.snapDir    = bestPt.dir;
      connEndDrag.snapT      = bestPt.t;
    }
    renderHandles();
    return;
  }

  /* ── Dragging shapes ── */
  if (isDragging && dragData) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    const dx = x - dragData.mx;
    const dy = y - dragData.my;
    if (Math.abs(dx) > 1 || Math.abs(dy) > 1) dragData.moved = true;
    for (const { id, ox, oy } of dragData.shapes) {
      const s = state.shapes.find(s => s.id === id);
      if (s) { s.x = ox + dx; s.y = oy + dy; }
    }
    render();
    return;
  }

  /* ── Hover tracking (tous les modes — port handles) ── */
  const hoverTarget = e.target.closest('[data-type="shape"]');
  const portTarget  = !hoverTarget ? e.target.closest('[data-port]') : null;
  let newHover = hoverTarget
    ? parseInt(hoverTarget.getAttribute('data-id'))
    : (portTarget ? parseInt(portTarget.getAttribute('data-shape-id')) : null);
  // Fallback: expand detection to border/stroke area so ports stay visible near edges
  if (newHover === null && !portDrag && !isDragging) {
    const { x: hx, y: hy } = screenToSVG(e.clientX, e.clientY);
    const BORDER = 12;
    for (let i = state.shapes.length - 1; i >= 0; i--) {
      const s = state.shapes[i];
      if (hx >= s.x - BORDER && hx <= s.x + s.w + BORDER &&
          hy >= s.y - BORDER && hy <= s.y + s.h + BORDER) {
        newHover = s.id;
        break;
      }
    }
  }
  if (newHover !== hoverShapeId) {
    hoverShapeId = newHover;
    renderShapes();
    renderHandles();
  }

  // Survol d'un groupe (cadre ou poignée) → ses points de connexion s'affichent.
  if (!portDrag && !isDragging) {
    const cadre = e.target.closest('.group-container');
    const surGroupe = cadre ? parseInt(cadre.getAttribute('data-group-id')) : null;
    if (surGroupe !== groupHoverId) {
      groupHoverId = surGroupe;
      renderGroups();
    }
  }

  /* ── Aperçu outil Connecter ── */
  if (tool === 'connect') {
    gOverlay.innerHTML = '';
    if (connecting) {
      const from = state.shapes.find(s => s.id === connecting.fromId);
      if (from) {
        const { x, y } = screenToSVG(e.clientX, e.clientY);
        const fp = { x: from.x + from.w / 2, y: from.y + from.h / 2, dir: 'right' };
        el('path', {
          d: `M ${fp.x},${fp.y} L ${x},${y}`,
          fill: 'none', stroke: '#1f7a54',
          'stroke-width': `${Math.max(1, 2 / vpScale)}`,
          'stroke-dasharray': `${Math.max(4, 7 / vpScale)},${Math.max(3, 5 / vpScale)}`,
          'pointer-events': 'none',
        }, gOverlay);
      }
    }
  } else if (!connecting) {
    gOverlay.innerHTML = '';
  }
}

function onUp(e) {
  edgeScrollVX = 0; edgeScrollVY = 0;

  /* ── Fin du lasso ── */
  if (lassoDrag) {
    _finalizeLasso();
    return;
  }

  /* ── Fin du drag d'un label ── */
  if (labelDrag) {
    labelDrag = null;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    snapshot();
    render();
    return;
  }

  /* ── Fin du drag d'un coin ── */
  if (cornerDrag) {
    const conn = state.connections.find(c => c.id === cornerDrag.connId);
    if (conn) {
      if (cornerSnapPreview) {
        // Remove dragged corner + any auto-inserted helpers around it
        const nPrev = cornerDrag.needPrevHelper ? 1 : 0;
        const nNext = cornerDrag.needNextHelper ? 1 : 0;
        const removeStart = cornerDrag.ptIdx - 1 - nPrev;
        const removeCount = 1 + nPrev + nNext;
        if (conn.userPts && removeStart >= 0 && removeStart < conn.userPts.length) {
          conn.userPts.splice(removeStart, removeCount);
          if (conn.userPts.length === 0) conn.userPts = null;
          else _orthogonalizeUserPts(conn); // ensure remaining segments stay 90°
        }
      } else {
        mergeOverlappingCorners(conn);
      }
    }
    cornerSnapPreview = false;
    cornerDrag = null;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    snapshot();
    render();
    return;
  }

  /* ── Fin du drag d'extrémité de connexion ── */
  if (connEndDrag) {
    const { connId, which, snapShapeId, snapDir, snapT } = connEndDrag;
    connEndDrag = null;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    if (snapShapeId && snapDir) {
      const conn = state.connections.find(c => c.id === connId);
      if (conn) {
        const newFromId = which === 'from' ? snapShapeId : conn.fromId;
        const newToId   = which === 'to'   ? snapShapeId : conn.toId;
        // Compare actual port X positions to avoid false positives on vertical connections
        const _fromPx = _portX(which === 'from' ? snapShapeId : conn.fromId,
                                which === 'from' ? snapDir     : conn.fromPortDir,
                                which === 'from' ? snapT       : conn.fromPortT);
        const _toPx   = _portX(which === 'to'   ? snapShapeId : conn.toId,
                                which === 'to'   ? snapDir     : conn.toPortDir,
                                which === 'to'   ? snapT       : conn.toPortT);
        const _isBackwards = (_fromPx !== null && _toPx !== null)
          ? _toPx < _fromPx
          : wouldBeBackwards(newFromId, newToId);
        if (_isBackwards) {
          showToast(_L('editor.toast.backward_arrow'));
        } else {
          if (which === 'from') {
            conn.fromId      = snapShapeId;
            conn.fromPortDir = snapDir;
            conn.fromPortT   = snapT;
            const src = state.shapes.find(s => s.id === snapShapeId);
            if (src) conn.color = src.color;
          } else {
            conn.toId      = snapShapeId;
            conn.toPortDir = snapDir;
            conn.toPortT   = snapT;
          }
          // Le point d'ancrage a changé : reset du coude manuel pour éviter les angles non-90°
          conn.bendOffset = null;
          snapshot();
        }
      }
    }
    render();
    return;
  }

  if (isResizingBandWidth) {
    isResizingBandWidth = false;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    snapshot();
    return;
  }
  if (isResizingBandHeight) {
    isResizingBandHeight = false;
    bandHeightResizingId = null;
    bandResizeShapeStarts = [];
    bandResizeMinHeight   = 60;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    snapshot();
    return;
  }

  /* ── Fin du drag depuis un port ── */
  if (portDrag) {
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    let target = null;
    let toPortDir = null, toPortT = null;

    if (portDrag.snapShapeId !== null && portDrag.snapShapeId !== undefined) {
      const snapShape = state.shapes.find(s => s.id === portDrag.snapShapeId);
      if (snapShape) {
        target = snapShape;
      } else {
        const snapGroup = state.groups && state.groups.find(g => g.id === portDrag.snapShapeId);
        const gb = snapGroup && getGroupBounds(snapGroup);
        target = gb ? { ...gb, id: snapGroup.id } : null;
      }
      toPortDir = portDrag.snapDir;
      toPortT   = portDrag.snapT;
    } else {
      const shapeHit = shapeAtPoint(x, y);
      const groupHit = !shapeHit && state.groups && state.groups.find(g => {
        const b = getGroupBounds(g);
        return b && x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h;
      });
      target = shapeHit || (groupHit ? { ...getGroupBounds(groupHit), id: groupHit.id } : null);
    }

    if (target && target.id !== portDrag.fromShapeId) {
      const fp = portDrag.fromPort;
      // Autoriser plusieurs connexions entre mêmes shapes si ports différents
      const exists = state.connections.some(
        c => c.fromId === portDrag.fromShapeId &&
             c.toId   === target.id &&
             c.fromPortDir === fp.dir
      );
      if (!exists) {
        // Compare actual port X positions rather than shape centers
        const _toPx = portDrag.snapShapeId
          ? (() => { const _s = state.shapes.find(s => s.id === portDrag.snapShapeId); const _p = _s && getDetailedPorts(_s).find(p => p.dir === portDrag.snapDir && Math.abs(p.t - portDrag.snapT) < 0.02); return _p ? _p.x : (_s ? _s.x + _s.w / 2 : null); })()
          : (target.x + target.w / 2);
        if (_toPx !== null && _toPx < portDrag.fromPort.x) {
          showToast(_L('editor.toast.backward_arrow'));
        } else {
          const fromShape = state.shapes.find(s => s.id === portDrag.fromShapeId)
            || (state.groups || []).find(g => g.id === portDrag.fromShapeId);
          const conn = {
            id: state.nextId++,
            fromId: portDrag.fromShapeId,
            toId: target.id,
            fromPortDir: fp.dir,
            fromPortT:   fp.t !== undefined ? fp.t : undefined,
            style: 'solid',
            routing: state.defaultRouting || 'smooth',
            color: fromShape ? fromShape.color : '#9ca3af',
            label: '',
          };
          if (toPortDir) { conn.toPortDir = toPortDir; conn.toPortT = toPortT; }
          state.connections.push(conn);
          _checkRenvoiAutoLink(portDrag.fromShapeId, target.id);
          snapshot();
        }
      }
    }
    portDrag = null;
    gOverlay.innerHTML = '';
    render();
    canvas.style.cursor = spaceDown ? 'grab' : '';
    return;
  }

  if (isPanning) {
    isPanning = false;
    const panDidMove = panStart && panStart.moved;
    panStart = null;
    canvas.style.cursor = spaceDown ? 'grab' : '';
    // Click on empty area (no pan movement) → deselect
    if (!panDidMove) {
      const hadSelection = selectedBand !== null || selectedGroup !== null || selectedShapes.size > 0 || selectedConn !== null;
      clearSelection();
      if (hadSelection) { if (propsOpen) setPropsOpen(false); render(); updateProps(); }
    }
  }
  if (isDragging) {
    isDragging = false;
    if (dragData) {
      if (dragData.moved) {
        for (const { id, bandId: prevBandId } of dragData.shapes) {
          const s = state.shapes.find(s => s.id === id);
          if (s) {
            const newBand = getBandForY(s.y + s.h / 2);
            // Only sync band color when shape moved to a different band
            if (prevBandId === null || !newBand || prevBandId !== newBand.id) {
              updateShapeColor(s);
            }
            // Grow the majority band to fully contain the shape if it straddles two bands
            _fitShapeIntoBand(s);
          }
          // Les tracés manuels deviennent incohérents quand la shape source/cible bouge
          for (const conn of state.connections) {
            if (conn.fromId === id || conn.toId === id) conn.userPts = null;
          }
          if (s) _snapDiamondToArrow(s);
        }
        snapshot();
        render();
      } else if (dragData.pileGroupId != null) {
        // Clic sans mouvement sur pile fermée → ouvre/ferme la pile
        const gid = dragData.pileGroupId;
        if (collapsedPiles.has(gid)) collapsedPiles.delete(gid);
        else collapsedPiles.add(gid);
        render();
      }
      dragData = null;
    }
  }
}

// Rend true quand le double appui a été consommé (forme ou flèche visée).
function onDbl(e) {
  if (window.OPTIQCARTO_READONLY) return false;
  const st = e.target.closest('[data-type="shape"]');
  if (st) {
    const sid = parseInt(st.getAttribute('data-id'));
    const s = state.shapes.find(s => s.id === sid);
    if (!s) return false;
    startLabelEdit(s);
    return true;
  }
  const ct = e.target.closest('[data-type="conn"]');
  if (ct) {
    const cid = parseInt(ct.getAttribute('data-id'));
    const c = state.connections.find(c => c.id === cid);
    if (!c) return false;
    if (c.userPts) {
      // Double-clic sur connexion avec tracé manuel → réinitialise le tracé
      c.userPts = null;
      snapshot(); render();
      showToast(_L('editor.toast.path_reset'));
    } else {
      const v = prompt(_L('editor.prompt.conn_label'), c.label || '');
      if (v !== null) { c.label = v.trim(); snapshot(); render(); }
    }
    return true;
  }
  return false;
}

function onWheel(e) {
  e.preventDefault();
  const step   = _zoomSens / 100;
  const factor = e.deltaY < 0 ? (1 + step) : (1 / (1 + step));
  const r = canvas.getBoundingClientRect();
  const cx = e.clientX - r.left;
  const cy = e.clientY - r.top;
  vpX = cx + factor * (vpX - cx);
  vpY = cy + factor * (vpY - cy);
  vpScale = Math.max(0.08, Math.min(6, vpScale * factor));
  applyViewport();
}

/* ══════════════════════════════════════════════════
   KEYBOARD
   ══════════════════════════════════════════════════ */

document.addEventListener('keydown', e => {
  const _active = document.activeElement;
  if (labelEditing || _active === labelEd || _active?.tagName === 'INPUT' || _active?.tagName === 'TEXTAREA') return;

  if (e.code === 'Space') {
    e.preventDefault();
    spaceDown = true;
    canvas.style.cursor = 'grab';
  }
  if ((e.key === 'z' || e.key === 'Z') && (e.ctrlKey || e.metaKey)) { e.preventDefault(); undo(); }
  if ((e.key === 'y' || e.key === 'Y') && (e.ctrlKey || e.metaKey)) { e.preventDefault(); redo(); }
  if ((e.key === 's' || e.key === 'S') && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveJSON(); }
  if ((e.key === 'e' || e.key === 'E') && (e.ctrlKey || e.metaKey)) { e.preventDefault(); exportSVG(); }

  if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); deleteSelected(); }
  if ((e.key === 'g' || e.key === 'G') && !e.ctrlKey && !e.metaKey) { e.preventDefault(); createGroup(); }
  if (e.key === 'Escape') {
    connecting = null; hoverShapeId = null;
    portDrag = null; gOverlay.innerHTML = '';
    groupHighlightId = null;
    applyGroupHighlight();
    setTool('select');
  }
  if (e.key === 'f' || e.key === 'F') fitView();

  // Tool shortcuts
  if (!e.ctrlKey && !e.metaKey) {
    if (e.key === 'v' || e.key === 'V') setTool('select');
    if (e.key === 'c' || e.key === 'C') setTool('connect');
  }
});

document.addEventListener('keyup', e => {
  if (e.code === 'Space') {
    spaceDown = false;
    canvas.style.cursor = '';
  }
});

/* ══════════════════════════════════════════════════
   LABEL EDITING (floating overlay)
   ══════════════════════════════════════════════════ */

function startLabelEdit(s) {
  const r = canvas.getBoundingClientRect();
  const sx = (s.x + s.w / 2) * vpScale + vpX + r.left;
  const sy = (s.y + s.h / 2) * vpScale + vpY + r.top;
  const sw = s.w * vpScale;
  const sh = s.h * vpScale;

  labelEd.value = s.label || '';
  labelEd.style.cssText = `
    display: block;
    left: ${sx}px;
    top: ${sy}px;
    width: ${Math.max(sw, 120)}px;
    font-size: ${s.fontSize * vpScale}px;
  `;
  labelEditing = { shapeId: s.id };
  labelEd.focus();
  labelEd.select();

  labelEd.onkeydown = ev => {
    ev.stopPropagation(); // bloque tous les raccourcis globaux (Delete, Espace, etc.)
    if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); commitLabel(); }
    if (ev.key === 'Escape') { ev.preventDefault(); labelEditing = null; labelEd.style.display = 'none'; }
  };
  labelEd.onblur = commitLabel;
}

function commitLabel() {
  if (!labelEditing) return;
  const s = state.shapes.find(s => s.id === labelEditing.shapeId);
  if (s) {
    s.label = labelEd.value.trim();
    delete s.labelKey;           // texte saisi : il ne suit plus la langue
    if (s.type === 'start-end') {
      _updateRenvoiColor(s);
      // Regression fix: auto-link wasn't created when label was set after connection
      for (const conn of state.connections) {
        if (conn.toId === s.id) { _checkRenvoiAutoLink(conn.fromId, s.id); break; }
      }
    }
    snapshot(); render();
  }
  labelEditing = null;
  labelEd.style.display = 'none';
  labelEd.onblur = null;
}

/* ══════════════════════════════════════════════════
   DELETE
   ══════════════════════════════════════════════════ */

function deleteSelected() {
  if (window.OPTIQCARTO_READONLY) return;
  if (selectedShapes.size > 0) {
    const ids = [...selectedShapes];
    state.shapes = state.shapes.filter(s => !ids.includes(s.id));
    state.connections = state.connections.filter(
      c => !ids.includes(c.fromId) && !ids.includes(c.toId)
    );
    // Nettoyer les groupes dont les shapes ont été supprimées
    if (state.groups) {
      state.groups.forEach(g => { g.shapeIds = g.shapeIds.filter(id => !ids.includes(id)); });
      state.groups = state.groups.filter(g => g.shapeIds.length > 0);
    }
    clearSelection();
    snapshot(); render(); updateProps();
    setPropsOpen(false);
  } else if (selectedConn !== null) {
    state.connections = state.connections.filter(c => c.id !== selectedConn);
    selectedConn = null;
    snapshot(); render(); updateProps();
    setPropsOpen(false);
  }
}

/* ══════════════════════════════════════════════════
   TOOL MANAGEMENT
   ══════════════════════════════════════════════════ */

function setTool(t) {
  tool = t;
  connecting = null;
  hoverShapeId = null;
  gOverlay.innerHTML = '';

  document.querySelectorAll('[data-tool]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tool === t);
  });

  const cursors = { select: 'default', connect: 'crosshair', process: 'crosshair', 'start-end': 'crosshair', special: 'crosshair' };
  canvas.style.cursor = cursors[t] || 'default';

  render();
}

/* ══════════════════════════════════════════════════
   PROPERTIES PANEL
   ══════════════════════════════════════════════════ */

function updateProps() {
  const nothing  = document.getElementById('prop-nothing');
  const shapeSec = document.getElementById('prop-shape');
  const connSec  = document.getElementById('prop-connection');
  const bandSec  = document.getElementById('prop-band');
  const groupSec = document.getElementById('prop-group');

  nothing.style.display  = 'none';
  shapeSec.style.display = 'none';
  connSec.style.display  = 'none';
  bandSec.style.display  = 'none';
  if (groupSec) groupSec.style.display = 'none';
  const alignSec = document.getElementById('prop-align');
  if (alignSec) alignSec.style.display = 'none';

  // Invariant : selectedGroup ne peut pas coexister avec une sélection de forme/connexion
  if (selectedGroup !== null && (selectedShapes.size > 0 || selectedConn !== null)) selectedGroup = null;

  // ── Groupe sélectionné ────────────────────────────
  if (selectedGroup !== null && groupSec) {
    const grp = state.groups && state.groups.find(g => g.id === selectedGroup);
    if (!grp) { nothing.style.display = ''; return; }
    groupSec.style.display = '';
    document.getElementById('group-label-input').value = grp.label || '';
    document.getElementById('group-color-input').value = grp.color || '#b3a0ff';
    _renderGroupShapesList(grp);
    return;
  }

  if (selectedBand !== null) {
    bandSec.style.display = '';
    const band = state.bands.find(b => b.id === selectedBand);
    if (!band) return;
    document.getElementById('band-label').value     = band.label || '';
    document.getElementById('band-color').value     = band.color || '#22c55e';
    document.getElementById('band-font-size').value = band.fontSize || 22;
    document.getElementById('band-height').value    = band.height;
    const pastelEl = document.getElementById('band-pastel-preview');
    if (pastelEl) pastelEl.style.background = bandPastel(band.color || '#22c55e');
    return;
  }

  if (selectedShapes.size === 0 && selectedConn === null) {
    nothing.style.display = '';
    return;
  }

  if (selectedShapes.size > 0) {
    shapeSec.style.display = '';
    // Alignment panel — visible only when 2+ shapes selected
    if (alignSec) {
      if (selectedShapes.size >= 2) {
        alignSec.style.display = '';
        alignSec.style.opacity = '';
        alignSec.style.transform = '';
        alignSec.style.transition = '';
        const countEl = document.getElementById('prop-align-count');
        if (countEl) countEl.textContent = selectedShapes.size;
        alignSec.querySelectorAll('.align-btn').forEach(btn => {
          btn.style.background = 'linear-gradient(160deg,#4DB868 0%,#389E52 100%)';
          btn.style.border = '2px solid #389E52';
          btn.style.color = '#fff';
        });
      } else {
        alignSec.style.display = 'none';
      }
    }
    const id = [...selectedShapes][0];
    const s = state.shapes.find(s => s.id === id);
    if (!s) return;
    document.getElementById('prop-label').value      = s.label    || '';
    document.getElementById('prop-color').value      = s.color;
    document.getElementById('prop-text-color').value = s.textColor;
    document.getElementById('prop-width').value      = s.w;
    document.getElementById('prop-height').value     = s.h;
    document.getElementById('prop-font-size').value  = s.fontSize;
    const strokeGroup = document.getElementById('prop-stroke-group');
    if (strokeGroup) {
      strokeGroup.style.display = s.type === 'process' ? '' : 'none';
      if (s.type === 'process') {
        document.getElementById('prop-stroke-color').value = s.strokeColor || darkenColor(s.color, 0.65);
      }
    }
    document.getElementById('prop-validation-enabled').checked = !!s.validationBadge;
    document.getElementById('prop-validation-color').value  = s.validationColor || '#4DB868';
    document.getElementById('prop-validation-color').disabled  = !s.validationBadge;
    // Subtype (normal / externe) — uniquement pour process
    const subtypeRow = document.getElementById('prop-subtype-row');
    if (subtypeRow) {
      subtypeRow.style.display = s.type === 'process' ? '' : 'none';
      if (s.type === 'process') {
        const sub = s.subtype || 'normal';
        document.getElementById('subtype-btn-normal')?.classList.toggle('active', sub === 'normal');
        document.getElementById('subtype-btn-external')?.classList.toggle('active', sub === 'external');
        document.getElementById('subtype-btn-extco')?.classList.toggle('active', sub === 'extco');
      }
    }
    // Liaison label — visible only for extco shapes that have an active liaison
    const liaisonRow = document.getElementById('prop-liaison-row');
    if (liaisonRow) {
      const liaison = s.subtype === 'extco' ? _liaisonByActivityId[String(s.id)] : null;
      liaisonRow.style.display = liaison ? '' : 'none';
      if (liaison) {
        const liaisonInput = document.getElementById('prop-liaison-label');
        if (liaisonInput) liaisonInput.value = liaison.display_label || '';
      }
    }
    // Variante couleur (0=fidèle, 1=moins fidèle)
    const band = getBandForY(s.y + s.h / 2);
    const v0El = document.getElementById('variant-btn-0');
    const v1El = document.getElementById('variant-btn-1');
    if (v0El && v1El && s.type !== 'decision') {
      const vRow = document.getElementById('prop-variant-row');
      if (vRow) vRow.style.display = '';
      v0El.classList.toggle('active', (s.colorVariant || 0) === 0);
      v1El.classList.toggle('active', (s.colorVariant || 0) === 1);
      if (band) {
        v0El.style.background = band.color;
        v1El.style.background = bandMutedColor(band.color);
      }
    } else {
      const vRow = document.getElementById('prop-variant-row');
      if (vRow) vRow.style.display = 'none';
    }
    return;
  }

  if (selectedConn !== null) {
    connSec.style.display = '';
    const c = state.connections.find(c => c.id === selectedConn);
    if (!c) return;
    document.getElementById('conn-style-solid').checked  = c.style !== 'dashed';
    document.getElementById('conn-style-dashed').checked = c.style === 'dashed';
    const rSmooth = document.getElementById('conn-routing-smooth');
    const rOrtho  = document.getElementById('conn-routing-ortho');
    if (rSmooth) rSmooth.checked = (c.routing || 'smooth') === 'smooth';
    if (rOrtho)  rOrtho.checked  = c.routing === 'orthogonal';
    document.getElementById('conn-color').value = c.color || '#9ca3af';
    document.getElementById('conn-label').value = c.label || '';
    const addCornerGroup = document.getElementById('add-corner-group');
    if (addCornerGroup) addCornerGroup.style.display = c.routing === 'orthogonal' ? '' : 'none';
  }
}

// Les formes DU groupe d'abord, le reste ensuite : la liste affichait toutes
// les activités de la carto dans l'ordre du modèle, on ne reconnaissait pas
// « son » groupe dedans.
function _renderGroupShapesList(grp) {
  const container = document.getElementById('group-shapes-list');
  if (!container) return;
  container.innerHTML = '';
  const membres = state.shapes.filter(s => grp.shapeIds.includes(s.id));
  const autres  = state.shapes.filter(s => !grp.shapeIds.includes(s.id));
  const parNom = (a, b) => (a.label || '').localeCompare(b.label || '', undefined, { sensitivity: 'base' });
  membres.sort(parNom); autres.sort(parNom);

  const titre = (texte) => {
    const h = document.createElement('div');
    h.className = 'group-shape-sep';
    h.textContent = texte;
    container.appendChild(h);
  };
  if (membres.length) titre(_L('editor.group_members', membres.length));
  let separateurPose = false;

  for (const s of membres.concat(autres)) {
    if (!separateurPose && !grp.shapeIds.includes(s.id)) {
      titre(_L('editor.group_add'));
      separateurPose = true;
    }
    const inGroup = grp.shapeIds.includes(s.id);
    const row = document.createElement('div');
    row.className = 'group-shape-row' + (inGroup ? ' in-group' : '');
    const cb = document.createElement('input');
    cb.type = 'checkbox'; cb.checked = inGroup;
    cb.addEventListener('change', () => {
      if (cb.checked) { if (!grp.shapeIds.includes(s.id)) grp.shapeIds.push(s.id); }
      else grp.shapeIds = grp.shapeIds.filter(id => id !== s.id);
      snapshot(); render();
    });
    const lbl = document.createElement('label');
    lbl.textContent = s.label || `#${s.id}`;
    row.appendChild(cb); row.appendChild(lbl);
    container.appendChild(row);
  }
}

function bindProps() {
  // Bouton "Ajouter un angle"
  document.getElementById('btn-add-corner')?.addEventListener('click', () => {
    const c = state.connections.find(c => c.id === selectedConn);
    if (!c || c.routing !== 'orthogonal') return;
    addCornerMode = !addCornerMode;
    addCornerConnId = addCornerMode ? selectedConn : null;
    canvas.style.cursor = addCornerMode
      ? 'url("data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' width=\'20\' height=\'20\'%3E%3Crect x=\'7\' y=\'7\' width=\'6\' height=\'6\' fill=\'%23111827\' transform=\'rotate(45 10 10)\'/%3E%3C/svg%3E") 10 10, crosshair'
      : '';
    document.getElementById('btn-add-corner')?.classList.toggle('active', addCornerMode);
  });

  // Shape
  const prop = (id, fn) => {
    const el = document.getElementById(id);
    el.addEventListener('input', e => { fn(e.target.value); render(); });
    el.addEventListener('change', snapshot);
  };

  prop('prop-label', v => {
    for (const id of selectedShapes) {
      const s = state.shapes.find(s => s.id === id);
      if (!s) continue;
      s.label = v;
      delete s.labelKey;         // texte saisi : il ne suit plus la langue
      if (s.type === 'start-end') _updateRenvoiColor(s);
    }
  });
  // Bloquer les retours à la ligne au-delà de 4 lignes
  document.getElementById('prop-label')?.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.value.split('\n').length >= 4) e.preventDefault();
  });
  prop('prop-color', v => {
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) { s.color = v; s.textColor = bandTextColor(v); } }
  });
  prop('prop-text-color', v => {
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) s.textColor = v; }
  });
  prop('prop-width', v => {
    const n = Math.max(60, parseInt(v) || 60);
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) s.w = n; }
  });
  prop('prop-height', v => {
    const n = Math.max(40, parseInt(v) || 40);
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) s.h = n; }
  });
  prop('prop-font-size', v => {
    const n = Math.max(8, Math.min(40, parseInt(v) || 13));
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) s.fontSize = n; }
  });
  prop('prop-stroke-color', v => {
    for (const id of selectedShapes) {
      const s = state.shapes.find(s => s.id === id);
      if (s && s.type === 'process') { s.strokeColor = v; s.customStroke = true; }
    }
  });
  prop('prop-validation-color', v => {
    for (const id of selectedShapes) { const s = state.shapes.find(s => s.id === id); if (s) s.validationColor = v; }
  });
  document.getElementById('prop-validation-enabled').addEventListener('change', e => {
    const colorInput = document.getElementById('prop-validation-color');
    colorInput.disabled = !e.target.checked;
    for (const id of selectedShapes) {
      const s = state.shapes.find(s => s.id === id);
      if (s) {
        s.validationBadge = e.target.checked;
        if (e.target.checked && !s.validationColor) s.validationColor = colorInput.value || '#4DB868';
      }
    }
    snapshot(); render();
  });
  // Subtype activité (normale / externe / extco)
  const subtypeMap = { 'subtype-btn-normal': 'normal', 'subtype-btn-external': 'external', 'subtype-btn-extco': 'extco' };
  Object.entries(subtypeMap).forEach(([btnId, sub]) => {
    document.getElementById(btnId)?.addEventListener('click', () => {
      for (const id of selectedShapes) {
        const s = state.shapes.find(s => s.id === id);
        if (s && s.type === 'process') s.subtype = sub;
      }
      snapshot(); render(); updateProps();
    });
  });

  // Liaison label — PATCH to API on change (debounced)
  let _liaisonLabelTimer = null;
  document.getElementById('prop-liaison-label')?.addEventListener('input', e => {
    const id = [...selectedShapes][0];
    if (!id) return;
    const liaison = _liaisonByActivityId[String(id)];
    if (!liaison) return;
    // Optimistic update in-memory
    liaison.display_label = e.target.value.trim() || null;
    render();
    clearTimeout(_liaisonLabelTimer);
    _liaisonLabelTimer = setTimeout(async () => {
      const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
      try {
        await fetch(`${apiBase}/api/liaisons/${liaison.id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ display_label: liaison.display_label }),
        });
      } catch (_) {}
    }, 600);
  });

  document.getElementById('prop-delete-shape').addEventListener('click', deleteSelected);

  // Variante couleur (fidèle / moins fidèle)
  ['variant-btn-0', 'variant-btn-1'].forEach((btnId, variantVal) => {
    document.getElementById(btnId)?.addEventListener('click', () => {
      for (const id of selectedShapes) {
        const s = state.shapes.find(s => s.id === id);
        if (s) { s.colorVariant = variantVal; updateShapeColor(s); }
      }
      snapshot(); render(); updateProps();
    });
  });

  // Connection — style trait (propagé au miroir renvoi si présent)
  document.querySelectorAll('input[name="conn-style"]').forEach(r => {
    r.addEventListener('change', e => {
      const c = state.connections.find(c => c.id === selectedConn);
      if (!c) return;
      c.style = e.target.value;
      const mirror = c.mirrorConnId != null && state.connections.find(m => m.id === c.mirrorConnId);
      if (mirror) mirror.style = c.style;
      snapshot(); render();
    });
  });
  // Connection — routing
  document.querySelectorAll('input[name="conn-routing"]').forEach(r => {
    r.addEventListener('change', e => {
      const c = state.connections.find(c => c.id === selectedConn);
      if (c) { c.routing = e.target.value; snapshot(); render(); }
    });
  });
  // Z-order
  document.getElementById('btn-conn-forward')?.addEventListener('click', () => {
    const idx = state.connections.findIndex(c => c.id === selectedConn);
    // ⚠️ idx = -1 (aucune flèche choisie) passait le test ci-dessous : l'échange
    // écrivait connections[0] = undefined et une clé « -1 », et render() cassait.
    if (idx >= 0 && idx < state.connections.length - 1) {
      [state.connections[idx], state.connections[idx+1]] = [state.connections[idx+1], state.connections[idx]];
      snapshot(); render();
    }
  });
  document.getElementById('btn-conn-backward')?.addEventListener('click', () => {
    const idx = state.connections.findIndex(c => c.id === selectedConn);
    if (idx > 0) {
      [state.connections[idx], state.connections[idx-1]] = [state.connections[idx-1], state.connections[idx]];
      snapshot(); render();
    }
  });

  const cprop = (id, fn) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener('input', e => { fn(e.target.value); render(); });
    el.addEventListener('change', snapshot);
  };
  cprop('conn-color', v => {
    const c = state.connections.find(c => c.id === selectedConn);
    if (c) c.color = v;
  });
  cprop('conn-label', v => {
    const c = state.connections.find(c => c.id === selectedConn);
    if (!c) return;
    c.label = v;
    const mirror = c.mirrorConnId != null && state.connections.find(m => m.id === c.mirrorConnId);
    if (mirror) mirror.label = v;
  });
  document.getElementById('prop-delete-conn').addEventListener('click', deleteSelected);

  // Groupe — nom et couleur
  document.getElementById('group-label-input')?.addEventListener('input', e => {
    const grp = state.groups && state.groups.find(g => g.id === selectedGroup);
    if (grp) { grp.label = e.target.value; render(); }
  });
  document.getElementById('group-label-input')?.addEventListener('change', snapshot);
  document.getElementById('group-color-input')?.addEventListener('input', e => {
    const grp = state.groups && state.groups.find(g => g.id === selectedGroup);
    if (grp) { grp.color = e.target.value; render(); }
  });
  document.getElementById('group-color-input')?.addEventListener('change', snapshot);
  document.getElementById('prop-delete-group')?.addEventListener('click', () => {
    state.groups = (state.groups || []).filter(g => g.id !== selectedGroup);
    selectedGroup = null;
    snapshot(); render(); updateProps();
  });
}

/* ══════════════════════════════════════════════════
   FIT VIEW
   ══════════════════════════════════════════════════ */

// Les bornes que `fitView` cadre : les formes, plus la colonne d'index des
// bandes quand elles sont visibles. null sur une carto vide.
function _boundsForFit() {
  if (!state.shapes.length) return null;
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const s of state.shapes) {
    minX = Math.min(minX, s.x); minY = Math.min(minY, s.y);
    maxX = Math.max(maxX, s.x + s.w); maxY = Math.max(maxY, s.y + s.h);
  }
  // Inclure la zone index SVG dans le bounding-box quand les bandes sont visibles
  if (state.showBands && state.bands.length > 0) minX = Math.min(minX, 0);
  return { minX, minY, maxX, maxY };
}

// `bornes` : un cadre imposé de l'extérieur (deux cartos comparées doivent
// partager le même). ⚠️ fitView sert aussi d'écouteur de clic et reçoit alors
// un Event : on n'accepte que de vraies bornes.
// `plancher` : le plus petit zoom admis. ZOOM_MIN (celui de la molette) par
// défaut ; une VIGNETTE doit pouvoir descendre plus bas, sinon une grande
// carto n'y tient pas et n'en montre qu'un morceau.
// `cadrage` : 'largeur' aligne le zoom sur la LARGEUR de la zone — la carto
// occupe toute la place disponible et déborde en hauteur, qu'on parcourt au
// glisser. Tout autre valeur (défaut) fait tenir le dessin ENTIER.
function fitView(bornes, plancher, cadrage) {
  const b = (bornes && Number.isFinite(bornes.minX)) ? bornes : _boundsForFit();
  if (!b) {
    vpX = 0; vpY = 280; vpScale = 0.5;
    applyViewport(); return;
  }

  const r = canvas.getBoundingClientRect();
  const { minX, minY, maxX, maxY } = b;

  const pad = 60;
  const dw = maxX - minX + pad * 2;
  const dh = maxY - minY + pad * 2;

  // ⚠️ Un canevas pas encore posé mesure 0 — et une carto dont une forme porte
  // une coordonnée non finie donne des bornes non finies. Dans les deux cas le
  // facteur calculé ci-dessous n'est pas un zoom : on ne cadre pas plutôt que
  // de poser un zoom nul, qui rend la carto invisible ET empoisonne tout ce qui
  // se calcule à partir de lui.
  if (!(r.width > 0 && r.height > 0) || !Number.isFinite(dw) || !Number.isFinite(dh)
      || dw <= 0 || dh <= 0) return;

  const minimum = (Number.isFinite(plancher) && plancher > 0) ? plancher : ZOOM_MIN;
  const parLargeur = r.width / dw, parHauteur = r.height / dh;
  const facteur = (cadrage === 'largeur') ? parLargeur : Math.min(parLargeur, parHauteur);
  vpScale = Math.max(minimum, Math.min(facteur, 2));
  vpX = (r.width - dw * vpScale) / 2 - (minX - pad) * vpScale;
  // ⚠️ Un dessin plus HAUT que la zone se cale en HAUT, pas au centre :
  // centré, on couperait son premier couloir autant que le dernier — or une
  // carto se lit depuis le haut.
  const rendue = dh * vpScale;
  vpY = (rendue > r.height ? 0 : (r.height - rendue) / 2) - (minY - pad) * vpScale;
  applyViewport();
}

/* ══════════════════════════════════════════════════
   MINIMAP (mini-carte de navigation — OUTIL uniquement)
   Aperçu réduit de la carto + cadre déplaçable qui pilote
   le cadrage du canvas (drag = pan). Le cadre reflète le zoom.
   ══════════════════════════════════════════════════ */
const MINI_W = 200, MINI_H = 144, MINI_PAD = 8;
let _mini = null;
let _miniScale = 1;   // 1 = taille de base ; borné à [1, 2] (max = double) via la poignée coin
let _miniSig = '';
window.__miniReady = true;   // applyViewport peut désormais appeler renderMinimap()

function _miniBounds() {
  if (!state.shapes.length) return null;
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const s of state.shapes) {
    minX = Math.min(minX, s.x); minY = Math.min(minY, s.y);
    maxX = Math.max(maxX, s.x + s.w); maxY = Math.max(maxY, s.y + s.h);
  }
  if (state.showBands && state.bands.length > 0) minX = Math.min(minX, 0);
  const padW = (maxX - minX) * 0.04 + 20, padH = (maxY - minY) * 0.04 + 20;
  return { minX: minX - padW, minY: minY - padH, maxX: maxX + padW, maxY: maxY + padH };
}

function _buildMinimap() {
  const parent = (canvas && canvas.parentElement) || document.body;
  if (getComputedStyle(parent).position === 'static') parent.style.position = 'relative';
  const wrap = document.createElement('div');
  wrap.id = 'carto-minimap';
  wrap.title = '';
  wrap.innerHTML =
    `<div class="mini-resize" title="${_L('editor.minimap_resize')}"></div>
     <div class="mini-header" title="${_L('editor.minimap_move')}">
       <span class="mini-grip"></span><span class="mini-title">${_L('editor.minimap')}</span>
     </div>
     <svg width="${MINI_W}" height="${MINI_H}" viewBox="0 0 ${MINI_W} ${MINI_H}">
       <!-- ⚠️ SVG porte son info-bulle par un élément <title> ENFANT, pas par
            un attribut comme un élément HTML. C'est aussi ce qui nomme la
            mini map pour un lecteur d'écran. -->
       <title>${_L('editor.minimap_nav')}</title>
       <rect class="mini-bg" x="0" y="0" width="${MINI_W}" height="${MINI_H}" rx="9"/>
       <g id="mini-content"></g>
       <rect id="mini-frame" class="mini-frame" x="0" y="0" width="10" height="10" rx="2"/>
       <rect id="mini-boite" class="mini-boite" x="0" y="0" width="0" height="0" rx="2"
             style="display:none"/>
       <circle class="mini-handle" data-c="nw" r="5"/>
       <circle class="mini-handle" data-c="ne" r="5"/>
       <circle class="mini-handle" data-c="sw" r="5"/>
       <circle class="mini-handle" data-c="se" r="5"/>
     </svg>`;
  parent.appendChild(wrap);
  _mini = {
    wrap, svg: wrap.querySelector('svg'),
    content: wrap.querySelector('#mini-content'),
    frame: wrap.querySelector('#mini-frame'),
    boiteEl: wrap.querySelector('#mini-boite'),
    boite: null,
    handles: Array.from(wrap.querySelectorAll('.mini-handle')),
    header: wrap.querySelector('.mini-header'),
    resizer: wrap.querySelector('.mini-resize'),
    bbox: null, ms: 1, offX: 0, offY: 0,
  };
  _attachMinimapDrag();
  _attachMinimapReposition(_mini.header);
  _attachMinimapResize(_mini.resizer);
  if (_miniScale !== 1) _applyMiniSize();
  window.addEventListener('resize', () => { if (_mini && _mini.bbox) _updateMinimapFrame(); });
  // ⚠️ Le cadre dépend de la LARGEUR DU CANEVAS (`worldW = r.width / vpScale`),
  // et un changement de mise en page — un panneau qui se replie, la liste des
  // activités, le canevas qui se pose au chargement — n'émet aucun `resize` de
  // fenêtre. Mesuré à l'ouverture de l'éditeur : le cadre portait une largeur
  // calculée sur un canevas de 1086 px alors qu'il en faisait 1590, soit 78 px
  // de trop peu sur 200 — et depuis qu'on SAISIT le cadre pour se déplacer,
  // c'est sa zone sensible qui mentait, pas seulement un repère.
  if (typeof ResizeObserver === 'function' && canvas) {
    try {
      new ResizeObserver(() => { if (_mini && _mini.bbox) _updateMinimapFrame(); })
        .observe(canvas);
    } catch (e) { /* le repère reste celui du `resize` de fenêtre */ }
  }
}

// Redimensionnement de la mini-carte via la poignée du coin supérieur gauche.
// Bornes : min = taille de base (_miniScale = 1), max = double (_miniScale = 2).
function _applyMiniSize() {
  if (!_mini) return;
  const MW = Math.round(MINI_W * _miniScale), MH = Math.round(MINI_H * _miniScale);
  _mini.wrap.style.width = MW + 'px';
  _mini.svg.setAttribute('width', MW);
  _mini.svg.setAttribute('height', MH);
  _mini.svg.setAttribute('viewBox', `0 0 ${MW} ${MH}`);
  const bg = _mini.wrap.querySelector('.mini-bg');
  if (bg) { bg.setAttribute('width', MW); bg.setAttribute('height', MH); }
  _miniSig = '';               // force le redessin des formes à la nouvelle échelle
  renderMinimap();
}

function _attachMinimapResize(handle) {
  if (!handle) return;
  handle.addEventListener('mousedown', (e) => {
    e.preventDefault(); e.stopPropagation();
    const startScale = _miniScale, sx = e.clientX, sy = e.clientY;
    const move = (ev) => {
      // Coin haut-gauche : vers la gauche/haut = agrandir. Bornes [1, 2].
      const grow = Math.max((sx - ev.clientX) / MINI_W, (sy - ev.clientY) / MINI_H);
      _miniScale = Math.max(1, Math.min(2, startScale + grow));
      _applyMiniSize();
    };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  });
}

function _drawMiniShapes(b) {
  const MW = MINI_W * _miniScale, MH = MINI_H * _miniScale, PAD = MINI_PAD * _miniScale;
  const cw = (b.maxX - b.minX) || 1, ch = (b.maxY - b.minY) || 1;
  const availW = MW - PAD * 2, availH = MH - PAD * 2;
  const ms = Math.min(availW / cw, availH / ch);
  _mini.ms = ms;
  _mini.offX = PAD + (availW - cw * ms) / 2;
  _mini.offY = PAD + (availH - ch * ms) / 2;
  _mini.bbox = b;
  const parts = [];
  for (const s of state.shapes) {
    const x = _mini.offX + (s.x - b.minX) * ms;
    const y = _mini.offY + (s.y - b.minY) * ms;
    const w = Math.max(1.2, s.w * ms), h = Math.max(1.2, s.h * ms);
    const fill = s.type === 'special' ? '#f9a8d4' : (s.type === 'start-end' ? '#c7d2fe' : '#94a3b8');
    parts.push(`<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="1.5" fill="${fill}"/>`);
  }
  _mini.content.innerHTML = parts.join('');
}

function _updateMinimapFrame() {
  if (!_mini || !_mini.bbox || !canvas) return;
  const r = canvas.getBoundingClientRect();
  const { minX, minY } = _mini.bbox, ms = _mini.ms, offX = _mini.offX, offY = _mini.offY;
  const worldLeft = -vpX / vpScale, worldTop = -vpY / vpScale;
  const worldW = r.width / vpScale, worldH = r.height / vpScale;
  const fx = offX + (worldLeft - minX) * ms;
  const fy = offY + (worldTop - minY) * ms;
  const fw = Math.max(6, worldW * ms), fh = Math.max(6, worldH * ms);
  _mini.frame.setAttribute('x', fx.toFixed(1));
  _mini.frame.setAttribute('y', fy.toFixed(1));
  _mini.frame.setAttribute('width',  fw.toFixed(1));
  _mini.frame.setAttribute('height', fh.toFixed(1));
  // Poignées de redimensionnement aux 4 coins du cadre
  const corners = { nw: [fx, fy], ne: [fx + fw, fy], sw: [fx, fy + fh], se: [fx + fw, fy + fh] };
  for (const h of (_mini.handles || [])) {
    const c = corners[h.dataset.c];
    if (c) { h.setAttribute('cx', c[0].toFixed(1)); h.setAttribute('cy', c[1].toFixed(1)); }
  }
}

function renderMinimap() {
  // La mini map déplace le REGARD, pas la carto : elle a toute sa place chez
  // qui vient consulter.
  // ⚠️ Elle était refusée au viewer « qui est une vignette posée dans la page
  // Carte et n'a pas à porter son propre plan ». C'était vrai quand le viewer
  // faisait 34 % de la fenêtre ; depuis la refonte de la page Carte il en
  // occupe 66 %, et 79 % liste repliée — ce n'est plus une vignette, c'est la
  // vue principale de l'écran. La raison de ce refus a donc expiré.
  // ⚠️ Mais le viewer sert AUSSI à de vraies vignettes — l'aperçu avant/après
  // d'une proposition, la pop-up de prévisualisation d'une autre carto : c'est
  // la PAGE qui dit si elle veut un plan, par OPTIQCARTO_MINIMAP.
  if (window.OPTIQCARTO_READONLY && !window.OPTIQCARTO_CONSULTATION
      && !window.OPTIQCARTO_MINIMAP) return;
  if (!_mini) _buildMinimap();
  const b = _miniBounds();
  if (!b) { _mini.wrap.style.display = 'none'; _miniSig = ''; return; }
  _mini.wrap.style.display = '';
  const sig = state.shapes.length + '|' + b.minX.toFixed(0) + ',' + b.minY.toFixed(0)
            + ',' + b.maxX.toFixed(0) + ',' + b.maxY.toFixed(0) + '|' + (state.showBands ? 'b' : '');
  if (sig !== _miniSig) { _miniSig = sig; _drawMiniShapes(b); }
  _updateMinimapFrame();
}

// Un point de la mini map → le monde. UNE conversion, lue par les trois
// gestes : recentrer, redimensionner le cadre, cadrer sur la boîte tirée.
function _miniVersMonde(mx, my) {
  const { minX, minY } = _mini.bbox;
  return { wx: (mx - _mini.offX) / _mini.ms + minX,
           wy: (my - _mini.offY) / _mini.ms + minY };
}

function _centerCanvasOnMini(mx, my) {
  if (!_mini || !_mini.bbox) return;
  const { wx, wy } = _miniVersMonde(mx, my);
  const r = canvas.getBoundingClientRect();
  vpX = r.width / 2 - wx * vpScale;
  vpY = r.height / 2 - wy * vpScale;
  applyViewport();
}

/* ── Tirer une boîte : « montre-moi cette zone » ─────────────────────────
   ⚠️ Un glisser sur le corps de la mini map PROMENAIT le regard (recentrage
   continu). Il ENCADRE désormais : on tire la zone qu'on veut voir, et la vue
   s'y recadre d'un seul geste. Le CLIC seul recentre toujours — c'est ce qui
   permet de garder les deux sans modificateur, qui n'existe pas pour qui
   n'ouvre pas l'aide.
   ⚠️ Le prix est écrit : on ne promène plus le regard en gardant le bouton
   enfoncé. Avec la boîte le geste n'a plus d'objet — on tire le cadre voulu
   et on y est. */
const SEUIL_BOITE = 6;   // px de mini map ; en dessous, c'est un clic

function _poserBoite(a, b) {
  if (!_mini || !_mini.boiteEl) return;
  // ⚠️ Le glisser se poursuit sur la FENÊTRE : sans borne, la boîte sort de la
  // mini map et on ne voit plus ce qu'on encadre.
  const MW = MINI_W * _miniScale, MH = MINI_H * _miniScale;
  const bx = (v, max) => Math.max(0, Math.min(max, v));
  const x1 = bx(a.mx, MW), y1 = bx(a.my, MH);
  const x2 = bx(b.mx, MW), y2 = bx(b.my, MH);
  const r = { x: Math.min(x1, x2), y: Math.min(y1, y2),
              w: Math.abs(x2 - x1), h: Math.abs(y2 - y1) };
  _mini.boite = r;
  _mini.boiteEl.setAttribute('x', r.x.toFixed(1));
  _mini.boiteEl.setAttribute('y', r.y.toFixed(1));
  _mini.boiteEl.setAttribute('width',  r.w.toFixed(1));
  _mini.boiteEl.setAttribute('height', r.h.toFixed(1));
  _mini.boiteEl.style.display = '';
}

function _retirerBoite() {
  if (!_mini) return;
  _mini.boite = null;
  if (_mini.boiteEl) _mini.boiteEl.style.display = 'none';
}

// ⚠️ On passe par fitView : c'est LUI qui sait cadrer sur des bornes, et il
// porte quatre garde-fous payés un par un — plancher de zoom, plafond à 2,
// canevas pas encore posé, bornes non finies. Les refaire ici, ce serait les
// refaire tous, et en oublier un.
function _cadrerSurBoite() {
  if (!_mini || !_mini.boite || !_mini.bbox) return;
  const { x, y, w, h } = _mini.boite;
  if (!(w > 0) || !(h > 0)) return;
  const a = _miniVersMonde(x, y), b = _miniVersMonde(x + w, y + h);
  fitView({ minX: Math.min(a.wx, b.wx), minY: Math.min(a.wy, b.wy),
            maxX: Math.max(a.wx, b.wx), maxY: Math.max(a.wy, b.wy) });
}

/* ── Le cadre est-il sous ce point ? ──────────────────────────────────────
   ⚠️ Il porte `pointer-events: none` (comme la boîte) : on ne peut donc pas
   le lire dans `e.target` — et c'est tant mieux. Le GESTE se décide sur la
   POSITION, la même source que tout le reste de ce bloc ; la cible pour le mode
   et la position pour le calcul, ce seraient deux sources qui divergent. */
function _cadreMini() {
  if (!_mini || !_mini.frame) return null;
  const n = (a) => parseFloat(_mini.frame.getAttribute(a)) || 0;
  return { x: n('x'), y: n('y'), w: n('width'), h: n('height') };
}

function _dansLeCadre(mx, my) {
  const c = _cadreMini();
  if (!c) return false;
  return mx >= c.x && mx <= c.x + c.w && my >= c.y && my <= c.y + c.h;
}

/* ── Déplacer le cadre : « promène mon regard » ───────────────────────────
   Dedans on déplace, dehors on encadre : la mini map porte les deux gestes
   sans modificateur, et c'est la position du pointeur qui tranche.
   ⚠️ On ne déplace PAS le rectangle : on déplace la VUE, et le cadre est son
   reflet (`applyViewport` → `renderMinimap` → `_updateMinimapFrame`). Bouger
   les deux séparément, ce serait deux sources de vérité qui dérivent.
   ⚠️ Et le delta se compte depuis la position d'ORIGINE du cadre, jamais
   depuis sa position courante : celle-là a déjà bougé sous l'effet du mouvement
   précédent, et le geste s'emballerait. C'est aussi ce qui garde l'écart entre
   le point saisi et le cadre — un recentrage ferait SAUTER le cadre sous le
   pointeur dès qu'on le saisit ailleurs qu'en son centre. */
function _deplacerCadre(depart, cadre0, mx, my) {
  if (!_mini || !_mini.bbox || !cadre0) return;
  const MW = MINI_W * _miniScale, MH = MINI_H * _miniScale;
  let fx = cadre0.x + (mx - depart.mx);
  let fy = cadre0.y + (my - depart.my);
  // ⚠️ Le glisser se poursuit sur la FENÊTRE, et `applyViewport` ne borne pas
  // la translation : sans borne on tire la carto entièrement hors du champ, et
  // seul « Centrer » la ramène. La mini map EST le plan complet — on garde donc
  // le CENTRE du cadre dessus, ce qui vaut aussi quand le cadre déborde (vue
  // dézoomée), où borner le cadre lui-même serait impossible.
  const cx = Math.max(0, Math.min(MW, fx + cadre0.w / 2));
  const cy = Math.max(0, Math.min(MH, fy + cadre0.h / 2));
  fx = cx - cadre0.w / 2;
  fy = cy - cadre0.h / 2;
  const { wx, wy } = _miniVersMonde(fx, fy);
  vpX = -wx * vpScale;
  vpY = -wy * vpScale;
  applyViewport();
}

function _attachMinimapDrag() {
  let mode = null;        // 'attente' | 'boite' | 'deplacer' | 'resize'
  let centerW = null;     // centre du cadre figé pendant un resize (coords monde)
  let depart = null;      // point de départ d'un geste sur le corps
  let cadre0 = null;      // le cadre au départ — non nul si l'on est parti DEDANS
  const toLocal = (e) => {
    const rect = _mini.svg.getBoundingClientRect();
    return { mx: e.clientX - rect.left, my: e.clientY - rect.top };
  };

  // Poignées de coin → redimensionnement (zoom) autour du centre du cadre
  for (const h of _mini.handles) {
    h.addEventListener('mousedown', (e) => {
      if (!_mini.bbox) return;
      mode = 'resize';
      _mini.wrap.classList.add('dragging');
      const r = canvas.getBoundingClientRect();
      centerW = {
        x: (-vpX / vpScale) + (r.width  / vpScale) / 2,
        y: (-vpY / vpScale) + (r.height / vpScale) / 2,
      };
      e.preventDefault(); e.stopPropagation();
    });
  }

  // Corps de la mini-carte → clic = recentrer ; glisser DEPUIS LE CADRE = le
  // déplacer, glisser à côté = encadrer la zone.
  _mini.svg.addEventListener('mousedown', (e) => {
    if (e.target.classList && e.target.classList.contains('mini-handle')) return;
    mode = 'attente';
    depart = toLocal(e);
    // ⚠️ Figé AU DÉPART : le cadre bouge pendant un déplacement, donc le tester
    // après coup testerait un cadre déjà déplacé.
    cadre0 = _dansLeCadre(depart.mx, depart.my) ? _cadreMini() : null;
    _mini.svg.style.cursor = cadre0 ? 'move' : 'crosshair';
    _mini.wrap.classList.add('dragging');
    e.preventDefault(); e.stopPropagation();
  });

  // ⚠️ Le curseur dit où l'on est AVANT de cliquer : sans lui, la différence
  // entre « déplacer le cadre » et « encadrer une zone » ne se devine pas. Le
  // cadre porte `pointer-events: none`, donc aucun `:hover` CSS ne peut le
  // faire — c'est la position qui le dit.
  // ⚠️ Et pas pendant un geste : le curseur clignoterait entre les deux au gré
  // de la position, alors que le geste, lui, est déjà choisi.
  _mini.svg.addEventListener('mousemove', (e) => {
    if (mode || !_mini.bbox) return;
    const { mx, my } = toLocal(e);
    _mini.svg.style.cursor = _dansLeCadre(mx, my) ? 'move' : 'crosshair';
  });

  window.addEventListener('mousemove', (e) => {
    if (!mode || !_mini.bbox) return;
    const { mx, my } = toLocal(e);
    if (mode === 'attente' || mode === 'boite' || mode === 'deplacer') {
      // ⚠️ On ne dessine rien plutôt que de lire un point absent : un
      // TypeError ici interromprait tout le reste du gestionnaire.
      if (!depart) return;
      if (mode === 'attente') {
        if (Math.max(Math.abs(mx - depart.mx), Math.abs(my - depart.my)) < SEUIL_BOITE) return;
        // D'où l'on est parti décide du geste — pas où l'on en est.
        mode = cadre0 ? 'deplacer' : 'boite';
      }
      if (mode === 'deplacer') _deplacerCadre(depart, cadre0, mx, my);
      else _poserBoite(depart, { mx, my });
      return;
    }
    // resize : la distance coin↔centre fixe la taille du cadre → donc le zoom
    if (!centerW) return;
    const r = canvas.getBoundingClientRect();
    const aspect = r.width / r.height;
    const { wx, wy } = _miniVersMonde(mx, my);
    const ax = Math.abs(wx - centerW.x), ay = Math.abs(wy - centerW.y);
    const halfW = Math.max(40, ax, ay * aspect);   // demi-largeur visible (monde)
    let newScale = r.width / (2 * halfW);
    newScale = Math.max(0.05, Math.min(4, newScale));
    vpScale = newScale;
    vpX = r.width  / 2 - centerW.x * vpScale;
    vpY = r.height / 2 - centerW.y * vpScale;
    applyViewport();
  });

  window.addEventListener('mouseup', (e) => {
    if (!mode) return;
    // ⚠️ Le recentrage se joue à la RELÂCHE, plus au clic : on ne sait qu'à la
    // fin si le geste était un clic ou un glisser. Recentrer d'abord ferait
    // sauter la carto sous le pointeur avant chaque encadrement.
    // Un déplacement, lui, n'a rien à faire ici : la vue est posée à chaque
    // mouvement, il n'y a rien à conclure.
    if (mode === 'attente' && depart) _centerCanvasOnMini(depart.mx, depart.my);
    else if (mode === 'boite') _cadrerSurBoite();
    _retirerBoite();
    mode = null; centerW = null; depart = null; cadre0 = null;
    _mini.wrap.classList.remove('dragging');
    // Le cadre vient de bouger : le curseur mentirait jusqu'au prochain geste.
    if (_mini.bbox && e) {
      const p = toLocal(e);
      _mini.svg.style.cursor = _dansLeCadre(p.mx, p.my) ? 'move' : 'crosshair';
    }
  });
}

// Déplacement de la mini-carte elle-même (drag sur son en-tête) — la placer
// où l'on veut dans l'éditeur.
function _attachMinimapReposition(header) {
  let drag = null;
  header.addEventListener('mousedown', (e) => {
    const wrap = _mini.wrap;
    const parent = wrap.offsetParent || document.body;
    const wr = wrap.getBoundingClientRect();
    const pr = parent.getBoundingClientRect();
    // Bascule d'un ancrage right/bottom vers left/top pour pouvoir déplacer.
    wrap.style.left = (wr.left - pr.left) + 'px';
    wrap.style.top  = (wr.top  - pr.top)  + 'px';
    wrap.style.right = 'auto';
    wrap.style.bottom = 'auto';
    drag = {
      sx: e.clientX, sy: e.clientY,
      ox: wr.left - pr.left, oy: wr.top - pr.top,
      pw: pr.width, ph: pr.height, ww: wr.width, wh: wr.height,
    };
    _mini.wrap.classList.add('moving');
    e.preventDefault(); e.stopPropagation();
  });
  window.addEventListener('mousemove', (e) => {
    if (!drag) return;
    let nl = drag.ox + (e.clientX - drag.sx);
    let nt = drag.oy + (e.clientY - drag.sy);
    nl = Math.max(0, Math.min(drag.pw - drag.ww, nl));
    nt = Math.max(0, Math.min(drag.ph - drag.wh, nt));
    _mini.wrap.style.left = nl + 'px';
    _mini.wrap.style.top  = nt + 'px';
  });
  window.addEventListener('mouseup', () => {
    if (drag) { drag = null; _mini.wrap.classList.remove('moving'); }
  });
}

/* ══════════════════════════════════════════════════
   EXPORT — BANDE LÉGENDE STATIQUE
   ══════════════════════════════════════════════════ */

const EXPORT_LEGEND_H = 348;
// Largeur intrinsèque : bandeau + colonne de gauche (formes / liaisons) +
// palette. L'export élargit sa vue quand la carto est plus étroite, sinon la
// légende serait coupée à droite.
const EXPORT_LEGEND_W = INDEX_W_SVG + 26 + 7 * 196 + 46 + 5 * 208 + 24;

// Palette des familles de compétences — les 30 couleurs de la légende AFDEC,
// relevées dans le Visio de référence (5 colonnes × 6 lignes, ordre d'origine).
const LEGEND_PALETTE = [
  [['marketing', '#820d0d'], ['marketing_other', '#c00000'], ['customer', '#ff0000'],
   ['customer_other', '#f75757'], ['customer_service', '#ff6699'], ['product_mgmt', '#92d050']],
  [['hr', '#00b050'], ['finance', '#50632a'], ['purchase', '#7e891d'],
   ['skills', '#bae9ca'], ['project', '#93cddd'], ['project_other', '#abf0f7']],
  [['engineering', '#00b0f0'], ['engineering_other', '#1ba7c5'], ['production', '#0070c0'],
   ['production_other', '#003dbb'], ['measurement', '#4088ae'], ['measurement_other', '#405177']],
  [['planning', '#f59d56'], ['planning_other', '#f3632c'], ['logistics', '#bf9000'],
   ['logistics_other', '#bdab06'], ['maintenance', '#795128'], ['maintenance_other', '#4f341a']],
  [['quality', '#ffff00'], ['quality_other', '#f4ffac'], ['strategy', '#d9d9d9'],
   ['operations', '#7f7f7f'], ['management_other', '#595959'], ['tutoring', '#ccc2d9']],
];

// Légende de l'export (PDF / SVG uniquement — jamais à l'écran).
//
// Elle reprend celle des cartes Visio d'origine : formes-témoins commentées,
// nature des liaisons, décision, et la palette des familles de compétences qui
// donne son sens à la couleur des activités. Sans cette palette, la couleur
// d'une activité — qui EST l'information principale d'une carto AFDEC —
// n'était expliquée nulle part sur le document imprimé.
function _buildExportLegend(legendY, bw) {
  const g   = el('g', { id: 'g-export-legend' });
  const IDX = INDEX_W_SVG;
  const ff  = 'Segoe UI, sans-serif';
  const INK = '#1f2937';      // titres et libellés
  const SUB = '#4b5563';      // texte explicatif
  const TAB = '#ebf1df';      // bandeau d'index « Légende » du Visio
  const TABL = '#94ac6a';     // son filet
  const SEP = '#d7dee6';
  const TRAIT = '#374151';

  // Les defs du canevas sont clonées AVANT la construction de la légende : une
  // hachure posée par ensureHatchPattern n'y figurerait pas. On la déclare ici.
  const defs = el('defs', {}, g);
  const hach = el('pattern', { id: 'legend-hatch', width: '10', height: '10',
    patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, defs);
  el('rect', { width: '10', height: '10', fill: '#e9edf2' }, hach);
  el('line', { x1: '0', y1: '0', x2: '0', y2: '10',
    stroke: '#6b7280', 'stroke-width': '3.5', opacity: '0.6' }, hach);

  const bg      = el('rect', { x: 0, y: legendY, height: EXPORT_LEGEND_H, fill: '#ffffff' }, g);
  const soulign = el('line', { x1: 0, y1: legendY + EXPORT_LEGEND_H, y2: legendY + EXPORT_LEGEND_H,
                               stroke: TABL, 'stroke-width': '3' }, g);

  // ── Bandeau d'index, comme une bande de la carto ───────────────────────
  el('rect', { x: 0, y: legendY, width: IDX, height: EXPORT_LEGEND_H, fill: TAB }, g);
  el('line', { x1: IDX, y1: legendY, x2: IDX, y2: legendY + EXPORT_LEGEND_H,
               stroke: TABL, 'stroke-width': '3' }, g);
  const tg = el('g', { transform: `rotate(-90, ${IDX / 2}, ${legendY + EXPORT_LEGEND_H / 2})` }, g);
  txt(_L('legend.title'), {
    x: IDX / 2, y: legendY + EXPORT_LEGEND_H / 2 - 7,
    'text-anchor': 'middle', 'dominant-baseline': 'middle',
    fill: '#3f5320', 'font-size': '15', 'font-family': ff,
    'font-weight': '700', 'letter-spacing': '2',
  }, tg);
  txt('AFDEC© 2001 - 2020', {
    x: IDX / 2, y: legendY + EXPORT_LEGEND_H / 2 + 11,
    'text-anchor': 'middle', 'dominant-baseline': 'middle',
    fill: '#6b7f4a', 'font-size': '8.5', 'font-family': ff,
  }, tg);

  // ── Petits outils de mise en page ──────────────────────────────────────
  const titre = (x, y, s) => txt(s.toUpperCase(), {
    x, y, fill: INK, 'font-size': '12',
    'font-family': ff, 'font-weight': '700', 'letter-spacing': '0.8',
  }, g);

  // Paragraphe replié à la largeur voulue ; renvoie l'ordonnée d'après.
  function para(x, y, largeur, s, taille = 8.5, fill = SUB, ancre = 'start') {
    const lignes = wrapText(s, Math.max(10, Math.floor(largeur / (taille * 0.505))), 9);
    lignes.forEach((ln, i) => txt(ln, {
      x, y: y + i * (taille + 2.6), fill, 'font-size': taille,
      'font-family': ff, 'text-anchor': ancre,
    }, g));
    return y + lignes.length * (taille + 2.6);
  }

  const X0 = IDX + 26;            // colonne de gauche
  const COL = 196;                // largeur d'une forme-témoin et de son texte
  const GAUCHE_W = 7 * COL;

  // ══ Bloc haut gauche : les formes ═════════════════════════════════════
  titre(X0, legendY + 24, _L('legend.sec_shapes'));

  const SW = 128, SH = 52;
  const SY = legendY + 42;
  const CY = SY + SH + 18;
  const DY = CY + 13;
  const GRIS = '#f2f2f2';
  const BORD = '#8c97a8';

  function cadre(cx, dessin, couleur) {
    const gx = cx + (COL - SW) / 2;
    if (dessin === 'activite' || dessin === 'communaute') {
      if (dessin === 'communaute') {
        // Ombre portée = activité produite dans un cadre communautaire.
        el('rect', { x: gx + 6, y: SY + 6, width: SW, height: SH, rx: 16, fill: '#c8cdd4' }, g);
      }
      el('rect', { x: gx, y: SY, width: SW, height: SH, rx: 16,
                   fill: couleur, stroke: BORD, 'stroke-width': '1.6' }, g);
    } else if (dessin === 'reseau') {
      el('rect', { x: gx, y: SY, width: SW, height: SH, rx: SH / 2,
                   fill: couleur, stroke: BORD, 'stroke-width': '1.6' }, g);
    } else if (dessin === 'fournisseur') {
      el('rect', { x: gx, y: SY, width: SW, height: SH, rx: 16,
                   fill: 'url(#legend-hatch)', stroke: BORD, 'stroke-width': '1.6' }, g);
    } else if (dessin === 'resultat') {
      el('path', { d: wavyPath(gx, SY, SW, SH), fill: couleur,
                   stroke: BORD, 'stroke-width': '1.6' }, g);
    } else if (dessin === 'renvoi') {
      el('circle', { cx: cx + COL / 2, cy: SY + SH / 2, r: SH / 2,
                     fill: couleur, stroke: BORD, 'stroke-width': '1.6' }, g);
    } else if (dessin === 'carte') {
      el('rect', { x: gx + 20, y: SY, width: SW - 40, height: SH, rx: 4,
                   fill: couleur, stroke: BORD, 'stroke-width': '1.6' }, g);
      el('line', { x1: gx + 20, y1: SY + 13, x2: gx + SW - 20, y2: SY + 13,
                   stroke: BORD, 'stroke-width': '1.2' }, g);
    }
  }

  const formes = [
    ['activite',    GRIS,      'activity'],
    ['resultat',    '#ffe8c2', 'result'],
    ['fournisseur', GRIS,      'supplier'],
    ['reseau',      GRIS,      'network'],
    ['communaute',  GRIS,      'community'],
    ['renvoi',      '#f4f4f5', 'return'],
    ['carte',       GRIS,      'submap'],
  ];
  formes.forEach(([dessin, couleur, cle], i) => {
    const cx = X0 + i * COL;
    cadre(cx, dessin, couleur);
    txt(_L('legend.' + cle), {
      x: cx + COL / 2, y: CY, 'text-anchor': 'middle',
      fill: INK, 'font-size': '10', 'font-family': ff, 'font-weight': '700',
    }, g);
    para(cx + COL / 2, DY, COL - 16, _L('legend.' + cle + '_d'), 8.5, SUB, 'middle');
  });

  // Filet horizontal : sépare les deux blocs de la colonne de gauche.
  el('line', { x1: X0, y1: legendY + 180, x2: X0 + GAUCHE_W - 14, y2: legendY + 180,
               stroke: SEP, 'stroke-width': '1' }, g);

  // ══ Bloc bas gauche : liaisons & décision ═════════════════════════════
  titre(X0, legendY + 204, _L('legend.sec_links'));

  const LW = 104;
  function liaison(y, pointille, cle, desc) {
    el('line', { x1: X0, y1: y, x2: X0 + LW, y2: y, stroke: TRAIT, 'stroke-width': '2.4',
                 ...(pointille ? { 'stroke-dasharray': '9,5' } : {}) }, g);
    el('polygon', { points: `${X0 + LW},${y} ${X0 + LW - 10},${y - 5} ${X0 + LW - 10},${y + 5}`,
                    fill: TRAIT }, g);
    txt(_L('legend.' + cle), {
      x: X0 + LW + 12, y: y + 4, fill: INK, 'font-size': '10',
      'font-family': ff, 'font-weight': '700',
    }, g);
    para(X0, y + 18, 420, _L('legend.' + desc));
  }
  liaison(legendY + 228, false, 'solid', 'solid_d');
  liaison(legendY + 286, true,  'dashed', 'dashed_d');

  // Ce que porte une flèche : sens, couleur, texte.
  para(X0 + 470, legendY + 222, 330, _L('legend.arrow_d'));

  // Décision : « oui » continue tout droit, « non » tourne à 90°.
  const DX0 = X0 + 838;
  txt(_L('legend.decision'), { x: DX0, y: legendY + 222, fill: INK, 'font-size': '10',
    'font-family': ff, 'font-weight': '700' }, g);
  para(DX0, legendY + 238, 250, _L('legend.decision_d'));

  const dx = DX0 + 300, dy = legendY + 246, DW = 56, DH = 44;
  const dcy = dy + DH / 2;
  el('line', { x1: dx - 46, y1: dcy, x2: dx, y2: dcy, stroke: TRAIT, 'stroke-width': '2.4' }, g);
  el('line', { x1: dx + DW, y1: dcy, x2: dx + DW + 54, y2: dcy, stroke: TRAIT, 'stroke-width': '2.4' }, g);
  el('polygon', { points: `${dx + DW + 54},${dcy} ${dx + DW + 44},${dcy - 5} ${dx + DW + 44},${dcy + 5}`,
                  fill: TRAIT }, g);
  el('line', { x1: dx + DW / 2, y1: dy + DH, x2: dx + DW / 2, y2: dy + DH + 36,
               stroke: TRAIT, 'stroke-width': '2.4' }, g);
  el('polygon', { points: `${dx + DW / 2},${dy + DH + 36} ${dx + DW / 2 - 5},${dy + DH + 26} ${dx + DW / 2 + 5},${dy + DH + 26}`,
                  fill: TRAIT }, g);
  el('path', { d: roundedDiamond(dx, dy, DW, DH, 8), fill: '#9ca3af',
               stroke: '#6b7280', 'stroke-width': '1.4' }, g);
  txt(_L('legend.yes'), { x: dx + DW + 24, y: dcy - 8, 'text-anchor': 'middle',
    fill: INK, 'font-size': '9', 'font-family': ff, 'font-weight': '700' }, g);
  txt(_L('legend.no'), { x: dx + DW / 2 + 10, y: dy + DH + 30,
    fill: INK, 'font-size': '9', 'font-family': ff, 'font-weight': '700' }, g);

  // ══ Colonne de droite : palette des familles de compétences ═══════════
  const PX = X0 + GAUCHE_W + 46;
  el('line', { x1: PX - 26, y1: legendY + 14, x2: PX - 26, y2: legendY + EXPORT_LEGEND_H - 14,
               stroke: SEP, 'stroke-width': '1' }, g);

  titre(PX, legendY + 24, _L('legend.sec_palette'));
  para(PX, legendY + 42, 1000, _L('legend.palette_d'));

  const PW = 208, PH = 42, PSY = legendY + 70;
  LEGEND_PALETTE.forEach((colonne, ci) => {
    colonne.forEach(([cle, couleur], ri) => {
      const px = PX + ci * PW, py = PSY + ri * PH;
      el('rect', { x: px, y: py, width: 34, height: 20, rx: 3,
                   fill: couleur, stroke: '#9aa3ae', 'stroke-width': '0.8' }, g);
      txt(_L('legend.fam.' + cle), {
        x: px + 42, y: py + 14.5, fill: INK, 'font-size': '9.5', 'font-family': ff,
      }, g);
    });
  });

  // ── Largeur définitive ────────────────────────────────────────────────
  const W = Math.max(bw, PX + LEGEND_PALETTE.length * PW + 24);
  bg.setAttribute('width', W);
  soulign.setAttribute('x2', W);
  return g;
}

// Les repères d'édition (poignées, halos) portent data-export-hidden : ils
// n'ont rien à faire sur un document imprimé.
function _stripExportHidden(root) {
  root.querySelectorAll('[data-export-hidden="1"]').forEach(el => el.remove());
}

function exportSVG() {
  if (state.shapes.length === 0) { showToast(_L('editor.toast.no_shapes_export')); return; }

  const bw      = state.bandWidth || 3200;
  const legendY = -200 - EXPORT_LEGEND_H;

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const s of state.shapes) {
    minX = Math.min(minX, s.x - 10);
    minY = Math.min(minY, s.y - 10);
    maxX = Math.max(maxX, s.x + s.w + 10);
    maxY = Math.max(maxY, s.y + s.h + 20);
  }
  const pad = 50;
  minX = Math.min(minX, 0) - pad;       // ensure x=0 (band origin) is always visible
  minY = Math.min(minY, legendY) - pad; // extend upward to include legend band
  maxX = Math.max(maxX, EXPORT_LEGEND_W) + pad; maxY += pad;
  const W = maxX - minX, H = maxY - minY;

  const svgNS = 'http://www.w3.org/2000/svg';
  const exportSVGEl = document.createElementNS(svgNS, 'svg');
  exportSVGEl.setAttribute('xmlns', svgNS);
  exportSVGEl.setAttribute('width', W);
  exportSVGEl.setAttribute('height', H);
  exportSVGEl.setAttribute('viewBox', `${minX} ${minY} ${W} ${H}`);

  const defs = canvas.querySelector('defs').cloneNode(true);
  exportSVGEl.appendChild(defs);

  // Legend band (static, always the same, placed above the first carto band)
  exportSVGEl.appendChild(_buildExportLegend(legendY, bw));

  // Clone content groups (bands, connections, shapes — no handles/overlay)
  for (const gId of ['g-bands', 'g-legend', 'g-connections', 'g-shapes']) {
    const clone = document.getElementById(gId).cloneNode(true);
    _stripExportHidden(clone);
    exportSVGEl.appendChild(clone);
  }

  const svgStr = new XMLSerializer().serializeToString(exportSVGEl);
  const blob = new Blob([svgStr], { type: 'image/svg+xml' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = 'carto_optiq.svg';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  showToast(_L('editor.toast.svg_done'));
}

function exportPDF() {
  if (state.shapes.length === 0) { showToast(_L('editor.toast.no_shapes_export')); return; }

  const bw      = state.bandWidth || 3200;
  const legendY = -200 - EXPORT_LEGEND_H;

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const s of state.shapes) {
    minX = Math.min(minX, s.x - 10);
    minY = Math.min(minY, s.y - 10);
    maxX = Math.max(maxX, s.x + s.w + 10);
    maxY = Math.max(maxY, s.y + s.h + 20);
  }
  const pad = 50;
  minX = Math.min(minX, 0) - pad;
  minY = Math.min(minY, legendY) - pad;
  maxX = Math.max(maxX, EXPORT_LEGEND_W) + pad; maxY += pad;
  const W = maxX - minX, H = maxY - minY;

  const svgNS = 'http://www.w3.org/2000/svg';
  const exportEl = document.createElementNS(svgNS, 'svg');
  exportEl.setAttribute('xmlns', svgNS);
  // For PDF: fixed A4 landscape dimensions in mm (297mm − 2×5mm margins = 287mm × 200mm).
  // The viewBox scales ALL content (carto + legend) to fit exactly on one page.
  exportEl.setAttribute('width',  '287mm');
  exportEl.setAttribute('height', '200mm');
  exportEl.setAttribute('viewBox', `${minX} ${minY} ${W} ${H}`);
  exportEl.setAttribute('preserveAspectRatio', 'xMinYMin meet');

  const defs = canvas.querySelector('defs').cloneNode(true);
  exportEl.appendChild(defs);
  exportEl.appendChild(_buildExportLegend(legendY, bw));
  for (const gId of ['g-bands', 'g-legend', 'g-connections', 'g-shapes']) {
    const clone = document.getElementById(gId).cloneNode(true);
    _stripExportHidden(clone);
    exportEl.appendChild(clone);
  }

  const svgStr = new XMLSerializer().serializeToString(exportEl);
  const encoded = encodeURIComponent(svgStr);
  // Impression via iframe masquée. La popup vierge remplie par document.write
  // puis auto-imprimée est le motif exact des faux supports techniques : c'est
  // ce que le Scareware Blocker d'Edge a reconnu en bloquant /cartography/editor
  // chez le pilote. Ici l'impression part du clic de l'utilisateur, dans la page.
  const previous = document.getElementById('pdf-print-frame');
  if (previous) previous.remove();

  const frame = document.createElement('iframe');
  frame.id = 'pdf-print-frame';
  frame.setAttribute('aria-hidden', 'true');
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden';

  // ⚠️ Pas de `{ once: true }` : un document SANS `<img>` est le `about:blank`
  // initial de l'iframe, pas une erreur — on l'ignore et on attend le vrai.
  // Un écouteur à usage unique s'y laissait consommer.
  let imprime = false;
  frame.addEventListener('load', () => {
    if (imprime) return;
    const img = frame.contentDocument && frame.contentDocument.querySelector('img');
    if (!img) return;
    imprime = true;
    const launch = () => {
      frame.contentWindow.focus();
      frame.contentWindow.print();
      showToast(_L('editor.toast.pdf_done'));
    };
    if (img.complete) { launch(); return; }
    img.onload  = launch;
    img.onerror = () => showToast(_L('editor.print_error'));
  });
  // ⚠️ Et un filet : si rien n'est venu, on le DIT. Se taire laisserait
  // l'utilisateur devant un bouton qui ne fait rien.
  setTimeout(() => { if (!imprime) showToast(_L('editor.print_error')); }, 8000);

  // ⚠️⚠️ `srcdoc` SE POSE AVANT L'INSERTION. Insérer une iframe sans `src` crée
  // un document `about:blank` qui ÉMET un événement `load` : avec
  // `{ once: true }`, c'est lui qui consommait l'écouteur ci-dessus. Il n'y
  // avait alors aucun `<img>` dans ce document vide, le message « Erreur de
  // rendu SVG » partait, et le vrai document se chargeait sans que personne
  // n'écoute — d'où un export PDF qui échouait toujours, sans jamais ouvrir
  // le dialogue d'impression. Le document, lui, est bon : l'export SVG
  // construit exactement le même et aboutit.
  frame.srcdoc = `<!DOCTYPE html><html><head><meta charset="utf-8"><title>Optiq Map — Export PDF</title>
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  html, body { width:287mm; height:200mm; overflow:hidden; background:#fff; }
  img { display:block; width:287mm; height:200mm; }
  @media print {
    @page { margin:5mm; size:A4 landscape; }
    html, body { width:287mm; height:200mm; overflow:hidden; background:#fff; }
    img { display:block; width:287mm; height:200mm; page-break-inside:avoid; }
  }
</style></head><body>
<img src="data:image/svg+xml;charset=utf-8,${encoded}">
</body></html>`;
  document.body.appendChild(frame);
}

/* ══════════════════════════════════════════════════
   NOUVELLE CARTOGRAPHIE
   ══════════════════════════════════════════════════ */

function newCarto() {
  const isEmpty = state.shapes.length === 0 && state.connections.length === 0;
  if (isEmpty) { _doNewCarto(); return; }

  const dialog = document.getElementById('new-carto-dialog');
  dialog.classList.remove('hidden');
}

/* ══════════════════════════════════════════════════
   GROUPES — création et highlight
   ══════════════════════════════════════════════════ */

function createGroup() {
  if (window.OPTIQCARTO_READONLY) return;
  if (selectedShapes.size < 2) {
    showToast(_L('editor.toast.group_min'));
    return;
  }
  if (!state.groups) state.groups = [];
  const id = state.nextId++;
  state.groups.push({
    id,
    label: 'Groupe',
    shapeIds: [...selectedShapes],
    color: '#b3a0ff',
  });
  clearSelection();
  selectedGroup = id;
  snapshot(); render();
  showToast(_L('editor.toast.group_created'));
}

function _doNewCarto() {
  clearSelection();
  if (typeof resetHighlightExtco === 'function') resetHighlightExtco();
  state.shapes = [];
  state.connections = [];
  state.groups = [];
  state.bands = _defaultBands();
  state.nextId = 100;
  state.showLegend = false;
  groupHighlightId = null;
  selectedGroup = null;
  expandedGroups.clear();
  vpX = 0; vpY = 0; vpScale = 0.5;
  applyViewport();
  history = [JSON.stringify(state)]; histIndex = 0;
  render();
  updateProps();
  showToast(_L('editor.toast.new_carto'));
}

/* ══════════════════════════════════════════════════
   SAVE / LOAD JSON
   ══════════════════════════════════════════════════ */

function _showSaveWarningModal(diff) {
  return new Promise(resolve => {
    const modal    = document.getElementById('save-warning-modal');
    const listEl   = document.getElementById('swm-removed-list');
    const confirmBtn = document.getElementById('swm-confirm');
    const cancelBtn  = document.getElementById('swm-cancel');
    if (!modal) { resolve(true); return; }

    listEl.innerHTML = '';
    const all = [
      ...(diff.removed_activities || []).map(n => ({ label: n, icon: 'fa-square-check', cat: 'Activité' })),
      ...(diff.removed_roles      || []).map(n => ({ label: n, icon: 'fa-layer-group',   cat: 'Rôle'   })),
    ];
    all.forEach(({ label, icon, cat }) => {
      const li = document.createElement('li');
      li.innerHTML = `<i class="fa-solid ${icon}"></i><span class="swm-cat">${cat}</span>${label}`;
      listEl.appendChild(li);
    });

    modal.classList.remove('hidden');

    const cleanup = () => {
      modal.classList.add('hidden');
      confirmBtn.removeEventListener('click', onConfirm);
      cancelBtn.removeEventListener('click',  onCancel);
    };
    const onConfirm = () => { cleanup(); resolve(true);  };
    const onCancel  = () => { cleanup(); resolve(false); };
    confirmBtn.addEventListener('click', onConfirm);
    cancelBtn.addEventListener('click',  onCancel);
  });
}

// L'URL d'où vient le diagramme. Par défaut la carto de l'entité ; le viewer
// d'une PROPOSITION la remplace pour afficher l'avant ou l'après, sans rien
// changer au rendu — c'est ce qui fait qu'on regarde la vraie carto et non une
// vignette reconstruite.
function _cartoLoadUrl(name) {
  if (window.OPTIQCARTO_LOAD_URL) return window.OPTIQCARTO_LOAD_URL;
  const base = window.OPTIQCARTO_API_BASE || '/cartography';
  return `${base}/api/load/${encodeURIComponent(name)}`;
}

async function saveJSON() {
  if (window.OPTIQCARTO_READONLY) return;
  // ⚠️ Carto commune, compte sans droit d'écriture : ENREGISTRER, C'EST
  // PROPOSER. Tout passait auparavant par un écouteur en capture posé sur
  // #btn-save par carto_sharing.js — fragile par construction : sur l'élément
  // CIBLE, capture et bouillonnement se déclenchent dans l'ordre d'INSCRIPTION,
  // et editor.js s'inscrit en premier. Le clic partait donc quand même vers
  // /api/save, que le serveur refusait : l'utilisateur ne récoltait qu'un
  // message d'erreur. Et le bouton « Enregistrer » du dialogue de sortie, lui,
  // n'était pas habillé du tout.
  // Ici, tous les chemins convergent — bouton, Ctrl+S, dialogue de sortie,
  // sauvegarde automatique — parce qu'ils appellent tous cette fonction.
  if (typeof window.cartoProposeInstead === 'function') {
    return window.cartoProposeInstead();
  }

  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';

  if (activeCalqueId) return _saveCalque(apiBase);

  _showSavePopup('saving');

  try {
    state.collapsedPileIds = [...collapsedPiles]; // persister l'état ouvert/fermé
    const res  = await fetch(`${apiBase}/api/save`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ diagram: state }),
    });
    const data = await res.json();
    if (data.ok) {
      isDirty = false;
      clearTimeout(_autoSaveTimerId);
      // ⚠️⚠️ UNE DÉRIVATION ÉCHOUÉE NE S'ANNONCE PAS « Enregistré ». Le serveur
      // écrit le diagramme puis dérive les fiches dans un second temps : quand
      // la dérivation tombe, le dessin est bien sauvé mais les activités, les
      // garants et les liens ne suivent pas. On affichait pourtant la pastille
      // de succès, et le message n'arrivait qu'en toast 1,6 s plus tard — donc
      // la divergence entre la carte et les données passait inaperçue. C'est
      // ce qui a fait croire, en recette, qu'un renommage « ne prenait qu'à la
      // seconde sauvegarde » et qu'une activité supprimée « restait ».
      // ⚠️ Et on ne propose PAS le report dans les calques : il y a d'abord un
      // problème à regarder, et une modale par-dessus l'alerte la masquerait.
      if (data.sync_warning) {
        _hideSavePopup();
        showToast(_L('editor.sync_echec'), 0);
        console.error('[carto] dérivation échouée :', data.sync_warning);
        return true;
      }
      _showSavePopup('done');
      // After saving Master, offer to propagate to other calques
      _offerMasterPropagation(apiBase);
      return true;
    } else {
      _hideSavePopup();
      showToast(_L('editor.toast.error_prefix') + (data.error || _L('editor.toast.error_unknown')));
      return false;
    }
  } catch (err) {
    _hideSavePopup();
    showToast(_L('editor.toast.save_network_error'));
    return false;
  }
}

async function _offerMasterPropagation(apiBase) {
  let calques = [];
  try {
    const r = await fetch(`${apiBase}/api/calques`);
    calques = await r.json();
  } catch (_) { return; }
  if (!Array.isArray(calques) || calques.length === 0) return;

  // Build modal
  const overlay = document.createElement('div');
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.45);z-index:9998;display:flex;align-items:center;justify-content:center';
  const rows = calques.map(c => `
    <label style="display:flex;align-items:center;gap:10px;padding:8px 10px;border-radius:8px;cursor:pointer;hover:background:#f8fafc">
      <input type="checkbox" class="calque-propagate-cb" data-id="${c.id}" checked
        style="width:16px;height:16px;accent-color:#ec4899;cursor:pointer">
      <span style="font-size:0.88rem;color:#1e293b">${_esc(c.name)}</span>
    </label>`).join('');
  overlay.innerHTML = `
    <div style="background:#fff;border-radius:14px;padding:24px;min-width:340px;max-width:460px;box-shadow:0 8px 32px rgba(0,0,0,0.22)">
      <h3 style="margin:0 0 6px;font-size:1rem;font-weight:700;color:#1e293b">
        <i class="fa-solid fa-layer-group" style="color:#ec4899;margin-right:6px"></i>
        ${_L('editor.master_propagate_title')}
      </h3>
      <p style="margin:0 0 14px;font-size:0.82rem;color:#64748b">${_L('editor.master_propagate_desc')}</p>
      <div style="border:1.5px solid #e2e8f0;border-radius:10px;padding:6px 4px;margin-bottom:16px;max-height:220px;overflow-y:auto">${rows}</div>
      <div style="display:flex;gap:8px;justify-content:flex-end">
        <button id="_prop-skip" style="padding:7px 16px;border:1.5px solid #e2e8f0;border-radius:8px;background:#fff;cursor:pointer;font-size:0.85rem">${_L('editor.master_propagate_skip')}</button>
        <button id="_prop-apply" style="padding:7px 16px;border:none;border-radius:8px;background:linear-gradient(135deg,#ec4899,#be185d);color:#fff;cursor:pointer;font-size:0.85rem;font-weight:600">
          <i class="fa-solid fa-bolt"></i> ${_L('editor.master_propagate_apply')}
        </button>
      </div>
    </div>`;
  document.body.appendChild(overlay);

  overlay.querySelector('#_prop-skip').addEventListener('click', () => document.body.removeChild(overlay));
  overlay.querySelector('#_prop-apply').addEventListener('click', async () => {
    const checked = [...overlay.querySelectorAll('.calque-propagate-cb:checked')].map(cb => parseInt(cb.dataset.id));
    document.body.removeChild(overlay);
    if (checked.length === 0) return;
    let ok = 0, fail = 0;
    await Promise.all(checked.map(async id => {
      try {
        const r = await fetch(`${apiBase}/api/calques/${id}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ state }),
        });
        const d = await r.json();
        if (d.ok) ok++; else fail++;
      } catch (_) { fail++; }
    }));
    showToast(ok + ' ' + _L('editor.master_propagate_done') + (fail ? ' ' + _L('editor.propagate_failures', fail) : ''));
  });
}

function _showSavePopup(state) {
  const overlay = document.getElementById('save-progress-popup');
  if (!overlay) return;
  overlay.style.display = 'flex';
  const saving = document.getElementById('save-popup-saving');
  const done   = document.getElementById('save-popup-done');
  if (saving) saving.style.display = state === 'saving' ? 'flex' : 'none';
  if (done)   done.style.display   = state === 'done'   ? 'flex' : 'none';
  if (state === 'done') setTimeout(_hideSavePopup, 1600);
}

function _hideSavePopup() {
  const overlay = document.getElementById('save-progress-popup');
  if (overlay) overlay.style.display = 'none';
}

/* ── Auto-save & unsaved-changes guard ──────────────── */

function _scheduleAutoSave() {
  if (window.OPTIQCARTO_READONLY) return;
  clearTimeout(_autoSaveTimerId);
  _autoSaveTimerId = setTimeout(_triggerAutoSave, 10 * 60 * 1000);
}

function _triggerAutoSave() {
  if (!isDirty || window.OPTIQCARTO_READONLY) return;
  _showAutoSaveToast();
}

function _showAutoSaveToast() {
  const toast = document.getElementById('autosave-toast');
  const secsEl = document.getElementById('autosave-secs');
  if (!toast) return;
  let remaining = 30;
  if (secsEl) secsEl.textContent = remaining;
  toast.style.display = 'flex';

  function done(save) {
    clearInterval(_autoSaveToastInterval);
    _autoSaveToastInterval = null;
    toast.style.display = 'none';
    if (save && isDirty) saveJSON().then(() => {});
    else _scheduleAutoSave();
  }

  clearInterval(_autoSaveToastInterval);
  _autoSaveToastInterval = setInterval(() => {
    remaining--;
    if (secsEl) secsEl.textContent = remaining;
    if (remaining <= 0) done(true);
  }, 1000);

  const skipBtn = document.getElementById('autosave-btn-skip');
  const nowBtn  = document.getElementById('autosave-btn-now');
  if (skipBtn) skipBtn.onclick = () => done(false);
  if (nowBtn)  nowBtn.onclick  = () => done(true);
}

function _showUnsavedModal() {
  return new Promise(resolve => {
    const modal = document.getElementById('unsaved-modal');
    if (!modal) { resolve('discard'); return; }
    modal.style.display = 'flex';

    function cleanup(result) {
      modal.style.display = 'none';
      document.removeEventListener('keydown', onKey);
      resolve(result);
    }
    function onKey(e) {
      if ((e.key === 's' || e.key === 'S') && (e.ctrlKey || e.metaKey)) {
        e.preventDefault(); e.stopPropagation(); cleanup('save');
      }
      if (e.key === 'Escape') cleanup('cancel');
    }
    document.addEventListener('keydown', onKey);
    document.getElementById('unsaved-btn-save').onclick    = () => cleanup('save');
    document.getElementById('unsaved-btn-discard').onclick = () => cleanup('discard');
    document.getElementById('unsaved-btn-cancel').onclick  = () => cleanup('cancel');
    modal.onclick = e => { if (e.target === modal) cleanup('cancel'); };
  });
}

/* ── Calques ──────────────────────────────────────── */

async function _loadLiaisons() {
  if (window.OPTIQCARTO_READONLY) return;
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  try {
    const res = await fetch(`${apiBase}/api/liaisons`);
    const list = await res.json();
    _liaisonByActivityId = {};
    for (const l of (Array.isArray(list) ? list : [])) {
      // Key by editor shape_id (string) so render can do O(1) lookup via s.id
      if (l.extco_shape_id != null) _liaisonByActivityId[String(l.extco_shape_id)] = l;
    }
  } catch (_) {}
}

async function _transitionState(newState) {
  const canvasWrap = document.getElementById('canvas-wrap');
  if (canvasWrap) {
    canvasWrap.style.transition = 'opacity 0.3s ease';
    canvasWrap.style.opacity = '0';
    await new Promise(r => setTimeout(r, 300));
  }
  state = JSON.parse(JSON.stringify(newState));
  if (!state.bandWidth) state.bandWidth = 3200;
  if (!state.groups) state.groups = [];
  if (state.connections && state.shapes) {
    const allIds = new Set([
      ...state.shapes.map(s => String(s.id)),
      ...(state.groups || []).map(g => String(g.id)),
    ]);
    state.connections = state.connections.filter(
      c => allIds.has(String(c.fromId)) && allIds.has(String(c.toId))
    );
  }
  _restoreCollapsedPiles();
  history = [JSON.stringify(state)]; histIndex = 0;
  await _loadLiaisons();
  render(); updateProps();
  if (canvasWrap) {
    await new Promise(r => setTimeout(r, 20));
    canvasWrap.style.opacity = '1';
  }
}

function _calcDiffPercent(baseState, calState) {
  function getElements(s) {
    const elems = {};
    (s.bands || []).forEach(b => { if (!b.deleted) elems['band_' + b.id] = JSON.stringify(b); });
    (s.shapes || []).forEach(sh => { elems['shape_' + sh.id] = JSON.stringify(sh); });
    (s.connections || []).forEach(c => { elems['conn_' + c.id] = JSON.stringify(c); });
    (s.groups || []).forEach(g => { elems['group_' + g.id] = JSON.stringify(g); });
    return elems;
  }
  const baseElems = getElements(baseState);
  const calElems  = getElements(calState);
  const allKeys = new Set([...Object.keys(baseElems), ...Object.keys(calElems)]);
  if (allKeys.size === 0) return 0;
  let diff = 0;
  for (const k of allKeys) {
    if (!baseElems[k] || !calElems[k] || baseElems[k] !== calElems[k]) diff++;
  }
  return diff / allKeys.size;
}

function _showCalDiffWarning(diffPct) {
  return new Promise(resolve => {
    const modal = document.getElementById('cal-diff-modal');
    const desc  = document.getElementById('cal-diff-desc');
    if (!modal) { resolve(true); return; }
    if (desc) desc.textContent = _L('editor.cal_diff_warn', Math.round(diffPct * 100));
    modal.style.display = 'flex';
    function cleanup(result) {
      modal.style.display = 'none';
      resolve(result);
    }
    document.getElementById('cal-diff-confirm').onclick = () => cleanup(true);
    document.getElementById('cal-diff-cancel').onclick  = () => cleanup(false);
    modal.onclick = e => { if (e.target === modal) cleanup(false); };
  });
}

async function _loadCalqueList() {
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  try {
    const data  = await fetch(`${apiBase}/api/calques`).then(r => r.json());
    _calqueList = Array.isArray(data) ? data : (data.calques || []);
  } catch (_) { _calqueList = []; }
  renderCalqueListUI();
}

function renderCalqueListUI() {
  const list  = document.getElementById('cal-list');
  const empty = document.getElementById('cal-empty');
  if (!list) return;
  list.innerHTML = '';
  if (empty) empty.style.display = 'none';

  // Always show Master as first entry
  const masterItem = document.createElement('div');
  masterItem.className = 'cal-item cal-item-master' + (activeCalqueId === null ? ' active' : '');
  masterItem.innerHTML = `<i class="fa-solid fa-star" style="font-size:10px;opacity:0.7;flex-shrink:0"></i><span class="cal-item-name">Master</span>`;
  masterItem.addEventListener('click', async () => {
    const section = document.getElementById('cal-section');
    if (section) section.classList.remove('open');
    if (activeCalqueId !== null) await _deactivateCalque();
  });
  list.appendChild(masterItem);

  if (_calqueList.length === 0) return;

  _calqueList.forEach(cal => {
    const item = document.createElement('div');
    item.className = 'cal-item' + (activeCalqueId === cal.id ? ' active' : '');
    item.dataset.id = cal.id;
    // ⚠️ Le nom est saisi librement et partagé par toute l'entité : brut dans
    // innerHTML, il devenait du balisage exécuté chez chaque collègue.
    item.innerHTML = `<span class="cal-item-name">${_esc(cal.name)}</span><button class="cal-item-del" title="Supprimer ce calque"><i class="fa-solid fa-trash"></i></button>`;
    item.querySelector('.cal-item-name').addEventListener('click', async () => {
      const section = document.getElementById('cal-section');
      if (section) section.classList.remove('open');
      await _switchCalque(cal.id);
    });
    item.querySelector('.cal-item-del').addEventListener('click', async e => {
      e.stopPropagation();
      if (!confirm(_L('editor.confirm.delete_layer').replace('{name}', cal.name))) return;
      const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
      await fetch(`${apiBase}/api/calques/${cal.id}`, { method: 'DELETE' });
      if (activeCalqueId === cal.id) await _deactivateCalque();
      else await _loadCalqueList();
    });
    list.appendChild(item);
  });
}

function _updateCalqueBadge(name) {
  const badge     = document.getElementById('calque-badge');
  const badgeName = document.getElementById('calque-badge-name');
  if (!badge) return;
  if (name) {
    if (badgeName) badgeName.textContent = name;
    badge.style.display = 'flex';
  } else {
    badge.style.display = 'none';
  }
}

async function _switchCalque(calqueId) {
  if (calqueId === activeCalqueId) {
    await _deactivateCalque();
    return;
  }
  if (isDirty) {
    const result = await _showUnsavedModal();
    if (result === 'save') {
      const ok = await saveJSON();
      if (!ok) return;
    } else if (result === 'cancel') {
      return;
    } else {
      isDirty = false;
    }
  }
  await _activateCalque(calqueId);
}

async function _activateCalque(calqueId) {
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  try {
    const res  = await fetch(`${apiBase}/api/calques/${calqueId}`);
    const data = await res.json();
    if (data.error) { showToast(_L('editor.toast.layer_load_error') + data.error); return; }
    activeCalqueId = calqueId;
    _calqueIsNew   = false;
    await _transitionState(data);
    isDirty = false;
    const cal = _calqueList.find(c => c.id === calqueId);
    _updateCalqueBadge(cal ? cal.name : 'Calque');
    renderCalqueListUI();
    // Sync DB + session with calque state
    fetch(`${apiBase}/api/calques/${calqueId}/apply`, { method: 'POST' }).catch(() => {});
  } catch (_) {
    showToast(_L('editor.toast.layer_network_error'));
  }
}

async function _deactivateCalque() {
  if (isDirty) {
    const result = await _showUnsavedModal();
    if (result === 'save') {
      const ok = await saveJSON();
      if (!ok) return;
    } else if (result === 'cancel') {
      return;
    } else {
      isDirty = false;
    }
  }
  activeCalqueId    = null;
  _calqueIsNew      = false;
  _baseStateForDiff = null;
  _updateCalqueBadge(null);
  renderCalqueListUI();
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  // Restore DB to base carto state
  fetch(`${apiBase}/api/calques/deactivate`, { method: 'POST' }).catch(() => {});
  if (window.OPTIQCARTO_HAS_CARTO && window.OPTIQCARTO_DEFAULT_NAME) {
    try {
      const res  = await fetch(_cartoLoadUrl(window.OPTIQCARTO_DEFAULT_NAME));
      const data = await res.json();
      if (data && !data.error) {
        await _transitionState(data);
        isDirty = false;
      }
    } catch (_) {}
  }
}

async function _createCalque(name) {
  _baseStateForDiff = JSON.parse(JSON.stringify(state));
  _calqueIsNew      = true;
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  try {
    const res  = await fetch(`${apiBase}/api/calques`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ name, state }),
    });
    const data = await res.json();
    if (data.error) { showToast(_L('editor.toast.layer_create_error') + data.error); return; }
    activeCalqueId = data.id;
    await _loadCalqueList();
    _updateCalqueBadge(name);
    showToast(_L('editor.toast.layer_created').replace('{name}', name));
  } catch (_) {
    showToast(_L('editor.toast.layer_create_net_error'));
  }
}

async function _saveCalque(apiBase) {
  if (!activeCalqueId) return false;
  if (_calqueIsNew && _baseStateForDiff) {
    const diffPct = _calcDiffPercent(_baseStateForDiff, state);
    if (diffPct > 0.5) {
      const confirmed = await _showCalDiffWarning(diffPct);
      if (!confirmed) return false;
    }
    _calqueIsNew      = false;
    _baseStateForDiff = null;
  }
  _showSavePopup('saving');
  try {
    const res  = await fetch(`${apiBase}/api/calques/${activeCalqueId}`, {
      method:  'PUT',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ state }),
    });
    const data = await res.json();
    if (data.ok) {
      isDirty = false;
      clearTimeout(_autoSaveTimerId);
      _showSavePopup('done');
      return true;
    } else {
      _hideSavePopup();
      showToast(_L('editor.toast.error_prefix') + (data.error || _L('editor.toast.error_unknown')));
      return false;
    }
  } catch (_) {
    _hideSavePopup();
    showToast(_L('editor.toast.save_network_error'));
    return false;
  }
}

function initCalqueSection() {
  const section = document.getElementById('cal-section');
  const trigger = document.getElementById('btn-cal-toggle');
  if (!section || !trigger) return;

  trigger.addEventListener('click', e => {
    e.stopPropagation();
    const wasOpen = section.classList.contains('open');
    section.classList.toggle('open');
    if (!wasOpen) _loadCalqueList();
  });

  document.addEventListener('click', e => {
    if (!section.contains(e.target)) section.classList.remove('open');
  });

  const btnNew    = document.getElementById('btn-cal-new');
  const newRow    = document.getElementById('cal-new-row');
  const newInput  = document.getElementById('cal-new-input');
  const newConfirm = document.getElementById('cal-new-confirm');
  const newCancel = document.getElementById('cal-new-cancel');

  if (btnNew) btnNew.addEventListener('click', e => {
    e.stopPropagation();
    if (newRow) { newRow.style.display = 'flex'; if (newInput) { newInput.value = ''; newInput.focus(); } }
  });
  if (newCancel) newCancel.addEventListener('click', e => {
    e.stopPropagation();
    if (newRow) newRow.style.display = 'none';
  });
  if (newConfirm) newConfirm.addEventListener('click', async e => {
    e.stopPropagation();
    const name = newInput ? newInput.value.trim() : '';
    if (!name) { showToast(_L('editor.toast.layer_name_required')); return; }
    if (newRow) newRow.style.display = 'none';
    section.classList.remove('open');
    await _createCalque(name);
  });
  if (newInput) newInput.addEventListener('keydown', e => {
    if (e.key === 'Enter') newConfirm && newConfirm.click();
    if (e.key === 'Escape') newCancel && newCancel.click();
  });

  const badgeDeact = document.getElementById('calque-badge-deactivate');
  if (badgeDeact) badgeDeact.addEventListener('click', async () => {
    await _deactivateCalque();
  });
}

async function openLoadDialog() {
  const dialog = document.getElementById('load-dialog');
  const list   = document.getElementById('load-list');
  dialog.classList.remove('hidden');

  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  const files = await fetch(apiBase + '/api/list').then(r => r.json());
  list.innerHTML = '';

  if (files.length === 0) {
    list.innerHTML = '<div class="load-empty"><i class="fa-solid fa-folder-open" style="font-size:28px;opacity:.3;display:block;margin-bottom:12px"></i>' + _L('editor.load_empty') + '</div>';
    return;
  }

  for (const name of files) {
    const item = document.createElement('div');
    item.className = 'load-item';
    item.innerHTML = `<i class="fa-solid fa-diagram-project"></i><span>${_esc(name)}</span><button class="load-delete" title="Supprimer"><i class="fa-solid fa-trash"></i></button>`;

    item.querySelector('span').addEventListener('click', async () => {
      const data = await fetch(_cartoLoadUrl(name)).then(r => r.json());
      if (data.error) { showToast(_L('editor.toast.error_prefix') + data.error); return; }
      state = data;
      if (typeof resetHighlightExtco === 'function') resetHighlightExtco();
      // Supprimer uniquement les connexions dont une extrémité n'existe plus
      if (state.connections && state.shapes) {
        const validIds = new Set([
          ...state.shapes.map(s => s.id),
          ...(state.groups || []).map(g => g.id),
        ]);
        state.connections = state.connections.filter(c => validIds.has(c.fromId) && validIds.has(c.toId));
      }
      // Migration : champs manquants sur anciens fichiers
      if (!state.bandWidth) state.bandWidth = 3200;
      if (!state.groups) state.groups = [];
      // Migration: reset deleted flag si toutes les bandes sont marquées supprimées
      if (state.bands && state.bands.length > 0 && state.bands.every(b => b.deleted)) {
        state.bands.forEach(b => { b.deleted = false; });
      }
      groupHighlightId = null; selectedGroup = null; expandedGroups.clear();
      state.bands.forEach(b => {
        delete b.textColor; // supprimé — couleur texte toujours blanc
        if (!b.color) b.color = '#22c55e'; // couleur absente seulement
        if (!b.fontSize || b.fontSize < 18) b.fontSize = Math.round((b.fontSize || 11) * 2);
      });
      state.shapes.forEach(s => {
        // Doubler la fontSize si c'est une ancienne valeur
        if (!s.fontSize || s.fontSize < 20) s.fontSize = Math.round((s.fontSize || 13) * 2);
      });
      clearSelection();
      history = [JSON.stringify(state)]; histIndex = 0;
      render(); updateProps(); fitView();
      dialog.classList.add('hidden');
      showToast(_L('editor.toast.loaded_prefix') + name);
    });

    item.querySelector('.load-delete').addEventListener('click', async e => {
      e.stopPropagation();
      if (!confirm(_L('editor.confirm.delete_carto').replace('{name}', name))) return;
      await fetch(`${apiBase}/api/delete/${encodeURIComponent(name)}`, { method: 'DELETE' });
      item.remove();
      if (!list.querySelector('.load-item')) openLoadDialog();
    });

    list.appendChild(item);
  }
}

/* ══════════════════════════════════════════════════
   VSDX IMPORT
   ══════════════════════════════════════════════════ */

function openVSDXDialog() {
  const dlg = document.getElementById('vsdx-dialog');
  dlg.classList.remove('hidden');
  const statusEl = document.getElementById('vsdx-status');
  statusEl.style.display = 'none';
  statusEl.textContent = '';
  document.getElementById('vsdx-loading').style.display = 'none';
  const dz = document.getElementById('vsdx-dropzone');
  dz.classList.remove('drag-over');
  dz.style.display = '';
}

/* ══════════════════════════════════════════════════
   POST-PROCESSING : routage flèches après import VSDX
   Ports EXACTS (réplication de _resolveEp + spreadPort + bundleOffset).
   Formule : bendOffset.dy = targetMidY - safeMid - bundleOffset → 0px d'erreur.
   Phase 1 — Shape avoidance : contourner les formes intermédiaires.
   Passe finale — Vérification stricte : aucune flèche ne peut traverser
                  un process (activité) ou un start-end (rond).
   ══════════════════════════════════════════════════ */
function reroutePostProcess(shapes, connections) {
  const OPP = { right:'left', left:'right', top:'bottom', bottom:'top' };
  const PAD  = 12; // marge détection et dégagement

  // ── Réplication exacte de _resolveEp ────────────────────────
  function resolveEp(eid) {
    const s = shapes.find(s => s.id === eid);
    if (!s) return null;
    return { id: s.id, x: s.x, y: s.y, w: s.w, h: s.h,
             _halo: s.type === 'process' ? 7 : 0, _type: s.type };
  }

  // ── fromUsage + unifiedUsage (identiques à renderConnections) ─
  const fromUsage = {}, unifiedUsage = {};
  for (const c of connections) {
    const from = resolveEp(c.fromId), to = resolveEp(c.toId);
    if (!from || !to) continue;
    const dx = (to.x + to.w/2) - (from.x + from.w/2);
    const dy = (to.y + to.h/2) - (from.y + from.h/2);
    const fdir = c.fromPortDir || (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'bottom' : 'top'));
    const tdir = c.toPortDir || OPP[fdir];
    const fk = `${c.fromId}-${fdir}`, tk = `${c.toId}-${tdir}`;
    if (!fromUsage[fk])    fromUsage[fk] = [];    fromUsage[fk].push(c.id);
    if (!unifiedUsage[fk]) unifiedUsage[fk] = []; unifiedUsage[fk].push({ connId: c.id, end: 'from' });
    if (!unifiedUsage[tk]) unifiedUsage[tk] = []; unifiedUsage[tk].push({ connId: c.id, end: 'to' });
  }

  // ── spreadPort exact (identique à renderConnections) ────────
  function spreadPort(ep, dir, connId, end, explicitT) {
    const h = ep._halo || 0;
    const cx = ep.x + ep.w / 2, cy = ep.y + ep.h / 2;
    if (ep._type === 'decision') {
      switch (dir) {
        case 'left':   return { x: ep.x,        y: cy,          dir: 'left'   };
        case 'right':  return { x: ep.x + ep.w, y: cy,          dir: 'right'  };
        case 'top':    return { x: cx,           y: ep.y,        dir: 'top'    };
        case 'bottom': return { x: cx,           y: ep.y + ep.h, dir: 'bottom' };
      }
    }
    const key = `${ep.id}-${dir}`;
    const users = unifiedUsage[key] || [];
    const idx = users.findIndex(u => u.connId === connId && u.end === end);
    const n = users.length;
    const t = explicitT !== undefined ? explicitT : (n <= 1 ? 0.5 : (idx + 1) / (n + 1));
    switch (dir) {
      case 'left':   return { x: ep.x - h,           y: ep.y + ep.h * t, dir: 'left'   };
      case 'right':  return { x: ep.x + ep.w + h,    y: ep.y + ep.h * t, dir: 'right'  };
      case 'top':    return { x: ep.x + ep.w * t,    y: ep.y - h,        dir: 'top'    };
      case 'bottom': return { x: ep.x + ep.w * t,    y: ep.y + ep.h + h, dir: 'bottom' };
    }
  }

  // ── Construire les infos par connexion H→H ───────────────────
  const infos = [];
  for (const c of connections) {
    if (c.routing !== 'orthogonal') continue;
    const from = resolveEp(c.fromId), to = resolveEp(c.toId);
    if (!from || !to) continue;
    const dx = (to.x + to.w/2) - (from.x + from.w/2);
    const dy = (to.y + to.h/2) - (from.y + from.h/2);
    const fdir = c.fromPortDir || (Math.abs(dx) >= Math.abs(dy) ? (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'bottom' : 'top'));
    const tdir = c.toPortDir || OPP[fdir];
    const fp = spreadPort(from, fdir, c.id, 'from', c.fromPortT);
    const tp = spreadPort(to,   tdir, c.id, 'to',   c.toPortT);

    // bundleOffset exact
    const fk = `${c.fromId}-${fdir}`;
    const fUsers = fromUsage[fk] || [];
    const fIdx = fUsers.indexOf(c.id), fN = fUsers.length;
    const bundleOffset = fN > 1 ? (fIdx - (fN - 1) / 2) * 14 : 0;

    // safeMid = midY sans aucun offset (base de calcul)
    const ptsNat = orthogonalPts(fp, tp, 0, { dx: 0, dy: 0 });
    if (ptsNat.length < 6 || Math.abs(ptsNat[2].y - ptsNat[3].y) > 2) continue;
    const safeMid = ptsNat[2].y;
    const x1 = Math.min(ptsNat[2].x, ptsNat[3].x);
    const x2 = Math.max(ptsNat[2].x, ptsNat[3].x);
    if (x2 - x1 < 4) continue;

    // renderedMidY = safeMid + bundleOffset + bendOffset.dy  (exactement 0px d'erreur)
    const curDy = (c.bendOffset || { dy: 0 }).dy || 0;
    infos.push({ c, safeMid, bundleOffset, x1, x2,
                 renderedMidY: safeMid + bundleOffset + curDy });
  }

  // ── Helpers ──────────────────────────────────────────────────

  // Applique un midY cible avec la formule exacte (0px d'erreur)
  function applyMidY(info, targetMidY) {
    const newDy = targetMidY - info.safeMid - info.bundleOffset;
    info.c.bendOffset = { dx: (info.c.bendOffset || { dx: 0 }).dx || 0, dy: newDy };
    info.renderedMidY = targetMidY;
  }

  // Teste si un midY donné touche une forme intermédiaire (excl. endpoints)
  function hitsAny(midY, x1, x2, fromId, toId) {
    return shapes.some(s => {
      if (s.id === fromId || s.id === toId) return false;
      return midY > s.y - PAD && midY < s.y + s.h + PAD
          && x2   > s.x + PAD && x1   < s.x + s.w - PAD;
    });
  }

  // Teste si un midY touche SPÉCIFIQUEMENT un process ou start-end (les formes "bloquantes")
  function hitsActivity(midY, x1, x2, fromId, toId) {
    return shapes.some(s => {
      if (s.id === fromId || s.id === toId) return false;
      if (s.type !== 'process' && s.type !== 'start-end') return false;
      return midY > s.y - PAD && midY < s.y + s.h + PAD
          && x2   > s.x + PAD && x1   < s.x + s.w - PAD;
    });
  }

  // Trouve la Y la plus proche de refY qui ne touche rien
  // Candidates : bords de toutes les formes potentiellement gênantes
  function findClearY(refY, x1, x2, fromId, toId, strict = false) {
    const testFn = strict ? hitsActivity : hitsAny;
    if (!testFn(refY, x1, x2, fromId, toId)) return refY;
    const cands = [];
    for (const s of shapes) {
      if (s.id === fromId || s.id === toId) continue;
      if (strict && s.type !== 'process' && s.type !== 'start-end') continue;
      if (x2 <= s.x + PAD || x1 >= s.x + s.w - PAD) continue;
      cands.push(s.y - PAD, s.y + s.h + PAD);
    }
    cands.sort((a, b) => Math.abs(a - refY) - Math.abs(b - refY));
    for (const y of cands) {
      if (!testFn(y, x1, x2, fromId, toId)) return y;
    }
    return refY; // pas de position libre → on laisse (on aura tenté)
  }

  // ── Phase 1 : évitement général des formes ───────────────────
  for (const info of infos) {
    const { c, x1, x2, renderedMidY } = info;
    if (!hitsAny(renderedMidY, x1, x2, c.fromId, c.toId)) continue;
    const target = findClearY(renderedMidY, x1, x2, c.fromId, c.toId, false);
    if (target !== renderedMidY) applyMidY(info, target);
  }

  // ── Passe finale : vérification stricte process + start-end ──
  // Règle absolue : aucune flèche ne peut traverser une activité ou un rond.
  // On re-vérifie et on force le contournement même si phase 1 n'a pas suffi.
  for (const info of infos) {
    const { c, x1, x2, renderedMidY } = info;
    if (!hitsActivity(renderedMidY, x1, x2, c.fromId, c.toId)) continue;
    const target = findClearY(renderedMidY, x1, x2, c.fromId, c.toId, true);
    if (target !== renderedMidY) applyMidY(info, target);
  }
}

async function importVSDX(file) {
  if (!window.JSZip) { showToast(_L('editor.toast.jszip_error')); return; }

  const statusEl  = document.getElementById('vsdx-status');
  const loadingEl = document.getElementById('vsdx-loading');
  const loadingMsg = document.getElementById('vsdx-loading-msg');
  const dropzone  = document.getElementById('vsdx-dropzone');

  function setStatus(msg, isError) {
    if (isError) {
      loadingEl.style.display = 'none';
      dropzone.style.display = '';
      statusEl.style.display = '';
      statusEl.className = 'vsdx-status error';
      statusEl.textContent = msg;
    } else if (msg) {
      if (loadingMsg) loadingMsg.textContent = msg;
    } else {
      statusEl.style.display = 'none';
      loadingEl.style.display = 'none';
    }
  }

  dropzone.style.display = 'none';
  statusEl.style.display = 'none';
  loadingEl.style.display = '';
  if (loadingMsg) loadingMsg.textContent = _L('editor.vsdx_reading');

  // Orphan dialog: runs inside vsdxParse before final layout
  async function onOrphans(orphans) {
    setStatus(_L('editor.vsdx_orphans_status', orphans.length));
    await new Promise(r => setTimeout(r, 0));
    return new Promise(resolve => {
      const ov = document.createElement('div');
      ov.className = 'modal-overlay';
      ov.style.zIndex = '10000';
      const types = [...new Set(orphans.map(s =>
        s.type === 'decision' ? _L('editor.vsdx_type_diamond')
          : s.type === 'start-end' ? _L('editor.vsdx_type_ellipse') : _L('editor.vsdx_type_activity')
      ))].join(', ');
      ov.innerHTML = `
        <div class="modal-card" style="max-width:430px;border-top:3px solid var(--pink)">
          <div class="modal-header">
            <h2 style="color:var(--pink)">
              <i class="fa-solid fa-triangle-exclamation" style="margin-right:8px;opacity:0.9"></i>${_L('editor.vsdx_orphans_title')}
            </h2>
          </div>
          <div class="modal-body" style="display:flex;flex-direction:column;gap:14px">
            <p style="font-size:13px;color:var(--text-muted);margin:0;line-height:1.6">
              ${_L('editor.vsdx_orphans_text', `<strong style="color:var(--green-lt)">${orphans.length}</strong>`, types)}<br>
              <span style="font-size:12px;color:rgba(255,255,255,0.35)">${_L('editor.vsdx_orphans_artefacts')}</span>
            </p>
            <p style="font-size:12px;color:rgba(255,255,255,0.38);margin:0">
              ${_L('editor.vsdx_orphans_question')}
            </p>
            <div style="display:flex;flex-direction:column;gap:7px">
              <button id="_orph-clean" class="btn-ok" style="width:100%;text-align:left;display:flex;align-items:center;gap:9px;padding:11px 14px;border-radius:10px">
                <i class="fa-solid fa-broom"></i> ${_L('editor.vsdx_orphans_clean')}
              </button>
              <button id="_orph-keep" style="background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.1);color:var(--text-muted);border-radius:10px;padding:10px 14px;font-size:12px;font-weight:600;cursor:pointer;text-align:left;display:flex;align-items:center;gap:9px;font-family:inherit;width:100%">
                <i class="fa-solid fa-forward"></i> ${_L('editor.vsdx_orphans_keep')}
              </button>
              <button id="_orph-cancel" style="background:transparent;border:none;color:rgba(244,184,208,0.5);padding:8px 14px;font-size:11px;cursor:pointer;text-align:left;display:flex;align-items:center;gap:9px;font-family:inherit;width:100%">
                <i class="fa-solid fa-xmark"></i> ${_L('editor.vsdx_orphans_cancel')}
              </button>
            </div>
          </div>
        </div>`;
      document.body.appendChild(ov);
      ov.querySelector('#_orph-clean').onclick  = () => { ov.remove(); resolve('clean'); };
      ov.querySelector('#_orph-keep').onclick   = () => { ov.remove(); resolve('keep'); };
      ov.querySelector('#_orph-cancel').onclick = () => { ov.remove(); resolve('cancel'); };
    });
  }

  try {
    // spliceDecisions désactivé : insérer les losanges décoratifs dans le flux
    // (A→B devient A→D→B) rajoutait un nœud sur chaque chemin et COMPLEXIFIAIT les
    // flèches pour un gain faible. En reconstruction classique les tracés Visio sont
    // gardés tels quels → les losanges décoratifs restent posés sur leur flèche.
    const result = await vsdxParse(file, setStatus, onOrphans, { spliceDecisions: false });
    if (!result) {
      setStatus(_L('editor.vsdx_cancelled'), true);
      return;
    }

    const { bands, shapes, connections, groups, nextOid } = result;
    if (shapes.length === 0) {
      setStatus(_L('editor.vsdx_no_activity'), true);
      return;
    }

    // Apply to state — do NOT call updateShapeColor: importer already set correct colors
    clearSelection();
    if (typeof resetHighlightExtco === 'function') resetHighlightExtco();
    state.shapes      = shapes;
    state.connections = connections;
    state.groups      = groups;
    state.bands       = bands;   // bandes telles qu'importées depuis le VSDX, rien d'autre
    state.bandWidth   = Math.max(3200, Math.round(shapes.reduce((m, s) => Math.max(m, s.x + s.w), 0) + 300));
    state.nextId      = nextOid + 1;

    // Propagate shape colors to outgoing connections. Une branche qui SORT d'un
    // losange garde la couleur du flux (celle posée à l'import), sinon toutes
    // les sorties de décision viraient au gris du losange.
    state.connections.forEach(c => {
      const from = state.shapes.find(s => s.id === c.fromId);
      if (from && from.type !== 'decision') c.color = from.color;
    });

    render();
    // NB : en reconstruction classique les flèches ne sont PAS re-routées → les losanges
    // décoratifs restent posés sur leur flèche Visio d'origine, rien à re-seater.
    _alignImportedShapes(state.shapes, state.connections); // snap near-aligned shapes to H/V

    // Reconstruction CLASSIQUE (fidèle Visio) — mode unique par défaut : le re-routage
    // (« agencement auto ») a été mesuré PIRE (il jette le bon tracé humain de Visio et
    // rajoute des croisements). On garde donc les tracés Visio exacts (customPath →
    // userPts) et on retouche juste les angles + les labels.
    document.getElementById('vsdx-dialog').classList.add('hidden');
    // On garde les tracés Visio exacts SAUF ceux qui font un DÉTOUR aberrant. Deux cas
    // rejetés (→ userPts=null → route propre orthogonale + évitement de renderConnections) :
    //   1) point de passage HORS carto (au-delà des bandes) — flèche qui fuit dans le vide ;
    //   2) point de passage loin HORS de la boîte des DEUX extrémités — la flèche plonge
    //      bien plus bas/haut/loin que ses formes puis revient (2 angles inutiles, mesuré
    //      sur hard.vsdx : ex. deux formes à y≈5200 avec un détour à y≈6400).
    let _bTop = -200, _bBot = -200;
    for (const b of state.bands) if (!b.deleted) _bBot += b.height;
    let _sxLo = Infinity, _sxHi = -Infinity;
    for (const s of state.shapes) { _sxLo = Math.min(_sxLo, s.x); _sxHi = Math.max(_sxHi, s.x + s.w); }
    const _OOB = 50, _DET = 180; // marge détour hors boîte des extrémités
    const _byId = {}; for (const s of state.shapes) _byId[s.id] = s;
    // Résout la boîte d'une extrémité : forme OU groupe (sinon un connecteur qui vise un
    // GROUPE avait une boîte infinie → un détour « plonge puis remonte » DANS les bandes
    // n'était jamais rejeté (mesuré hard.vsdx : « Bar Feeder Technician » plongeait 650 px
    // sous sa source avant de remonter vers le groupe Installation, tout en haut).
    const _boundsOf = id => {
      const s = _byId[id]; if (s) return s;
      const g = (state.groups || []).find(g => g.id === id);
      return g ? getGroupBounds(g) : null;
    };
    for (const c of state.connections) {
      if (!c.customPath || c.customPath.length < 3) continue;
      const mids = c.customPath.slice(1, -1);
      const a = _boundsOf(c.fromId), b = _boundsOf(c.toId);
      let exLo = -Infinity, exHi = Infinity, eyLo = -Infinity, eyHi = Infinity;
      if (a && b) {
        exLo = Math.min(a.x, b.x) - _DET; exHi = Math.max(a.x + a.w, b.x + b.w) + _DET;
        eyLo = Math.min(a.y, b.y) - _DET; eyHi = Math.max(a.y + a.h, b.y + b.h) + _DET;
      }
      const bad = mids.some(p =>
        p.y > _bBot + _OOB || p.y < _bTop - _OOB || p.x < _sxLo - _OOB || p.x > _sxHi + _OOB || // hors carto
        p.x < exLo || p.x > exHi || p.y < eyLo || p.y > eyHi);                                  // détour hors boîte
      c.userPts = bad ? null : mids;
    }
    _straightenAlignedConnectors(); // Visio droit + formes désalignées → aligne les ports (fini l'escalier)
    render();                    // popule _computedOrthopts (tracés Visio)
    _reconstructClassicPolish(); // NE ré-agence PAS : redresse les angles pas droits +
                                 // place les labels près des pointes sans les poser là
                                 // où une flèche en croise une autre.
    _seatDecorativeDiamonds();   // PRÉ-place les losanges décoratifs sur leur flèche finale
    render();

    // Finalisation de l'import — différée après le placement manuel des losanges.
    const _finalizeImport = () => {
    render();
    history = [JSON.stringify(state)]; histIndex = 0; // baseline = carto reconstruite
    // ⚠️ La baseline d'historique repart de zéro : plus aucune « version » ne
    // sépare l'état affiché de son point de départ, donc snapshot() n'a jamais
    // été appelé et l'éditeur croyait la carto à jour. On quittait la page sans
    // le moindre avertissement, l'import perdu. L'import EST une modification
    // non enregistrée : on le déclare tel quel.
    isDirty = true;
    _scheduleAutoSave();
    fitView(); updateProps();

    document.getElementById('vsdx-dialog').classList.add('hidden');
    setStatus('');
    renderBandsTbList();  // rafra\u00eechir le dropdown avec les bandes import\u00e9es
    const nCustom = connections.filter(c => c.customPath).length;
    console.log(`[VSDX] ${shapes.length} formes, ${connections.length} connexions, ${nCustom} chemins Visio exacts, ${groups.length} groupes`);
    showToast(_L('editor.toast.vsdx_done').replace('{shapes}', shapes.length).replace('{conns}', connections.length).replace('{bands}', bands.length));
    };

    // Contribution utilisateur : ajuster finement chaque losange décoratif (déjà
    // pré-placé sur sa flèche) dans une fenêtre zoomée, avant de terminer l'import.
    _startDiamondPlacement(_finalizeImport);

  } catch(err) {
    console.error('VSDX import error:', err);
    setStatus('Erreur : ' + err.message, true);
  }
}

/* ══════════════════════════════════════════════════
   PAQUET DE CARTO (.optiqcarto)
   ══════════════════════════════════════════════════ */

// Télécharge la carto de l'entité sous forme de paquet transportable, pour la
// réinstaller sur un autre compte sans repasser par le .vsdx (qui ré-introduirait
// les défauts d'import déjà corrigés à la main).
// On enregistre d'abord si le diagramme a changé : sinon on distribuerait une
// version antérieure aux retouches qu'on vient justement de faire.
async function exportCartoPackage() {
  if (isDirty) {
    const ok = await saveJSON();
    if (!ok) { showToast(_L('editor.toast.export_carto_needs_save')); return; }
  }
  const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';
  window.location.href = apiBase + '/api/export';
}

/* ══════════════════════════════════════════════════
   BANDS DIALOG
   ══════════════════════════════════════════════════ */

function openBandsDialog() {
  document.getElementById('bands-dialog').classList.remove('hidden');
  renderBandsList();
}

function _confirmBandDelete(band, shapes) {
  return new Promise(resolve => {
    const list = shapes.map(s => `<span style="display:block;padding:1px 0">• ${s.label || _L('editor.shape_unnamed')}</span>`).join('');
    const ov = document.createElement('div');
    ov.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.55);display:flex;align-items:center;justify-content:center;z-index:9500;backdrop-filter:blur(2px)';
    ov.innerHTML = `
      <div style="background:#1a2030;border:1px solid rgba(255,255,255,0.09);border-radius:20px;padding:28px 32px;min-width:340px;max-width:460px;box-shadow:0 32px 80px rgba(0,0,0,0.6)">
        <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
          <i class="fa-solid fa-triangle-exclamation" style="color:#f59e0b;font-size:18px"></i>
          <span style="font-size:15px;font-weight:700;color:#e2e8f0">${_L('editor.band_delete_q', band.label || _L('editor.band_default'))}</span>
        </div>
        <p style="font-size:12.5px;color:#94a3b8;margin:0 0 12px">${_L('editor.band_delete_text', `<strong style="color:#e2e8f0">${shapes.length}</strong>`)}</p>
        <div style="background:rgba(255,255,255,0.04);border-radius:8px;padding:10px 14px;max-height:150px;overflow-y:auto;margin-bottom:20px;font-size:11.5px;color:#cbd5e1;line-height:1.7">${list}</div>
        <div style="display:flex;gap:10px;justify-content:flex-end">
          <button id="_bdc-cancel" style="padding:8px 20px;border-radius:10px;border:1px solid rgba(255,255,255,0.12);background:transparent;color:#94a3b8;font-size:13px;cursor:pointer">${_L('btn.cancel')}</button>
          <button id="_bdc-confirm" style="padding:8px 20px;border-radius:10px;border:none;background:#ec4899;color:#fff;font-size:13px;font-weight:600;cursor:pointer">${_L('editor.band_delete_confirm')}</button>
        </div>
      </div>`;
    document.body.appendChild(ov);
    ov.querySelector('#_bdc-cancel').onclick  = () => { ov.remove(); resolve(false); };
    ov.querySelector('#_bdc-confirm').onclick = () => { ov.remove(); resolve(true); };
  });
}

// Post-import alignment: snap nearly-aligned connected shapes to exact H/V alignment
// and clear manual paths for straightened connections.
function _alignImportedShapes(shapes, conns) {
  const THRESH = 18; // px — shapes within this offset are considered "meant to align"

  // Accumulate alignment votes per shape
  const snapCxVotes = new Map(); // id → [cx values to average]
  const snapCyVotes = new Map();

  for (const c of conns) {
    const from = shapes.find(s => s.id === c.fromId);
    const to   = shapes.find(s => s.id === c.toId);
    if (!from || !to) continue;

    const fcx = from.x + from.w / 2, fcy = from.y + from.h / 2;
    const tcx = to.x   + to.w   / 2, tcy = to.y   + to.h   / 2;
    const dxAbs = Math.abs(fcx - tcx);
    const dyAbs = Math.abs(fcy - tcy);

    if (dxAbs <= THRESH && dxAbs < dyAbs) {
      // Nearly vertical: align X centers
      const mid = (fcx + tcx) / 2;
      for (const id of [from.id, to.id]) {
        if (!snapCxVotes.has(id)) snapCxVotes.set(id, []);
        snapCxVotes.get(id).push(mid);
      }
    } else if (dyAbs <= THRESH && dyAbs < dxAbs) {
      // Nearly horizontal: align Y centers
      const mid = (fcy + tcy) / 2;
      for (const id of [from.id, to.id]) {
        if (!snapCyVotes.has(id)) snapCyVotes.set(id, []);
        snapCyVotes.get(id).push(mid);
      }
    }
  }

  // Apply consensus snaps
  for (const s of shapes) {
    const vx = snapCxVotes.get(s.id);
    if (vx && vx.length > 0) {
      const avg = vx.reduce((a, b) => a + b, 0) / vx.length;
      s.x = Math.round(avg - s.w / 2);
    }
    const vy = snapCyVotes.get(s.id);
    if (vy && vy.length > 0) {
      const avg = vy.reduce((a, b) => a + b, 0) / vy.length;
      s.y = Math.round(avg - s.h / 2);
    }
  }

  // Clear manual paths for connections that are now perfectly aligned
  for (const c of conns) {
    const from = shapes.find(s => s.id === c.fromId);
    const to   = shapes.find(s => s.id === c.toId);
    if (!from || !to) continue;
    const dxAbs = Math.abs((from.x + from.w / 2) - (to.x + to.w / 2));
    const dyAbs = Math.abs((from.y + from.h / 2) - (to.y + to.h / 2));
    if (dxAbs <= 2 || dyAbs <= 2) {
      c.userPts    = null;
      c.customPath = null;
    }
  }
}

async function _deleteBand(idx) {
  const band = state.bands[idx];
  if (!band || band.deleted) return false;
  // Compute y range of this band (skip deleted bands above it)
  const bandY = _hautDeBande(idx);
  const bandYEnd = bandY + band.height;
  const shapesInBand = state.shapes.filter(s => {
    const midY = s.y + s.h / 2;
    return midY >= bandY && midY < bandYEnd;
  });
  if (shapesInBand.length > 0) {
    const confirmed = await _confirmBandDelete(band, shapesInBand);
    if (!confirmed) return false;
    const ids = new Set(shapesInBand.map(s => s.id));
    state.shapes = state.shapes.filter(s => !ids.has(s.id));
    state.connections = state.connections.filter(c => !ids.has(c.fromId) && !ids.has(c.toId));
  }
  // Shift shapes below the deleted band upward to keep them in their bands
  _decalerSous(bandYEnd, -band.height);
  // Soft-delete : la bande reste dans state.bands mais n'est plus rendue
  band.deleted = true;
  snapshot();
  render();
  return true;
}

// Haut de la bande `idx` dans le ruban, les bandes masquées au-dessus sautées.
// ⚠️ Le ruban commence à -200, comme dans renderBands et getBandForY. Cette
// constante est écrite DOUZE fois dans ce fichier ; les unifier est un ménage
// à part, qu'on ne fait pas au milieu d'une correction de défaut.
function _hautDeBande(idx) {
  let y = -200;
  for (let j = 0; j < idx; j++) {
    if (!state.bands[j].deleted) y += state.bands[j].height;
  }
  return y;
}

// Rend `delta` pixels de hauteur à partir de `seuil` : tout ce qui est DESSOUS
// descend d'autant. C'est l'inverse exact du décalage de _deleteBand.
// ⚠️ Sans lui, une bande qu'on rend (ou qu'on agrandit) pousse les bandes du
// dessous vers le bas pendant que les activités, elles, gardent leur y : elles
// remontent d'une bande, puis d'une autre. C'est le symptôme signalé par le
// pilote — « les activités du dessous se retrouvent dans la bande ajoutée ».
function _decalerSous(seuil, delta) {
  if (!delta) return;
  for (const s of state.shapes) {
    if (!s.deleted && (s.y + s.h / 2) > seuil) s.y += delta;
  }
  // Les coudes posés à la main suivent aussi, sinon la flèche traverse la carte.
  for (const conn of state.connections) {
    if (!conn.userPts) continue;
    for (const pt of conn.userPts) {
      if (pt.y > seuil) pt.y += delta;
    }
  }
}

function _restoreBand(idx) {
  const band = state.bands[idx];
  if (!band || !band.deleted) return;
  // La bande va réoccuper [haut, haut + height] : on rend cette place en
  // poussant vers le bas tout ce qui s'y trouve ou s'y trouvait en dessous.
  _decalerSous(_hautDeBande(idx), band.height);
  band.deleted = false;
  snapshot();
  render();
}

// Changer la hauteur d'une bande déplace la frontière de toutes celles du
// dessous : les activités suivent, de la même différence.
function _setBandHeight(idx, hauteur) {
  const band = state.bands[idx];
  if (!band) return;
  const haut = _hautDeBande(idx);
  // ⚠️ On ne RÉDUIT pas une bande sous ce qu'elle contient : ses activités en
  // sortiraient par le bas et tomberaient dans la bande suivante — ou dans
  // AUCUNE, sous la dernière. Trouvé par la promenade aléatoire de
  // tests/test_174, pas signalé : personne ne l'avait vu.
  let plancher = 60;
  for (const s of state.shapes) {
    if (s.deleted) continue;
    const m = s.y + s.h / 2;
    if (m >= haut && m < haut + band.height) {
      plancher = Math.max(plancher, Math.ceil(m - haut) + 1);
    }
  }
  // ⚠️ Le plancher du CONTENU l'emporte sur le plafond de 800 du champ : une
  // bande importée de Visio peut déjà être plus haute, et on ne casse pas
  // l'agencement de quelqu'un pour respecter une borne d'interface.
  const demandee = Math.max(60, Math.min(800, parseInt(hauteur, 10) || 150));
  const nouvelle = Math.max(plancher, demandee);
  if (nouvelle !== demandee) showToast(_L('editor.band_min', nouvelle));
  const delta = nouvelle - band.height;
  if (!delta) return;
  // Seuil = BAS de la bande : ce qu'elle contient ne bouge pas, le reste suit.
  _decalerSous(haut + band.height, delta);
  band.height = nouvelle;
  snapshot();
  render();
}

/* ══════════════════════════════════════════════════
   AJOUTER UNE BANDE
   ══════════════════════════════════════════════════ */

// ⚠️ Il n'existait AUCUNE création de bande ici : le « + » de la liste
// RESTAURE une bande masquée du gabarit, et les bandes d'une carto importée
// viennent du Visio. Conséquence signalée par le boss : sur une carto importée
// on ne pouvait rien ajouter du tout, et sur une carto du gabarit les six
// bandes restaurables (marché, achats, méthodes, satisfaction, qualité,
// talents) sont toutes SOUS « Client » — « on a bien la possibilité d'ajouter
// des bandes en bas mais pas en haut ».
//
// ⚠️ Et quatre entrées de plus dans `_defaultBands()` n'y auraient RIEN
// changé : une carto déjà en base porte ses propres bandes dans
// `optiqcarto_data`, que la fabrique du gabarit n'atteint pas. C'est la leçon
// de `_extractLaneFill` — on corrige la DONNÉE, pas seulement sa fabrique.
//
// ⚠️ Un seul endroit, et c'est la liste de la BARRE D'OUTILS : la fenêtre
// « Configuration des bandes » (`openBandsDialog`) n'est appelée par personne
// — mesuré — et elle ne distingue même pas les bandes masquées. Deux portes
// pour un même geste finissent par donner deux comportements.

// Le haut d'une carto AFDEC est le côté CLIENT : qui commande, qui demande,
// qui prescrit, qui se sert du résultat. Ces quatre-là sont les acteurs que le
// boss a nommés. ⚠️ Le bas est le côté fournisseur et n'a AUCUNE suggestion :
// personne n'en a nommé, et on ne les invente pas.
const SUGGESTIONS_HAUT = ['donneur_ordre', 'utilisateur_final', 'demandeur', 'prescripteur'];

// ⚠️ Le serveur retrouve le rôle d'une bande par son LIBELLÉ, mais l'indexe
// par `band.id` (`band_to_role[band['id']]`) : deux bandes du même id
// s'écraseraient l'une l'autre.
function _prochainIdBande() {
  let max = -1;
  for (const b of state.bands) {
    const n = parseInt(b.id, 10);
    if (Number.isFinite(n) && n > max) max = n;
  }
  return max + 1;
}

function _ajouterBande(position, libelle, cle) {
  if (window.OPTIQCARTO_READONLY) return false;
  const nom = (libelle || '').trim();
  // ⚠️ Une bande sans libellé ne produit AUCUN rôle côté serveur
  // (`if not name: continue`) : elle n'existerait que dans le dessin.
  if (!nom) return false;
  const enHaut = position === 'haut';
  // Même forme que « Client » et « Fournisseur », les deux bandes d'ACTEUR du
  // gabarit : blanche, 100 px. Ce sont celles avec lesquelles elle s'aligne.
  const bande = { id: _prochainIdBande(), label: nom, color: '#FFFFFF', fontSize: 11, height: 100 };
  // Une bande venue du catalogue garde sa `key` et suit donc la langue, comme
  // celles du gabarit ; la renommer la détache (`delete b.key`). Un nom saisi
  // à la main est à son auteur : pas de clé, rien ne le réécrira.
  if (cle) bande.key = cle;
  // ⚠️ EN HAUT, tout ce qui est dessous descend de sa hauteur — sinon elle
  // prend la place de la première bande et ses activités changent de bande.
  // EN BAS on ne décale RIEN : la bande allonge le ruban, et une forme restée
  // sous la dernière y gagne une bande au lieu d'être repoussée plus loin sans
  // en avoir aucune.
  if (enHaut) _decalerSous(_hautDeBande(0), bande.height);
  state.bands.splice(enHaut ? 0 : state.bands.length, 0, bande);
  snapshot();
  render();
  showToast(_L('editor.band_added', nom));
  return true;
}

// Quelle rangée d'ajout est dépliée : 'haut', 'bas', ou aucune.
let _ajoutBandeOuvert = null;

function _ligneAjoutBande(position) {
  const ouvert = _ajoutBandeOuvert === position;
  const row = document.createElement('div');
  row.className = 'bands-tb-add' + (ouvert ? ' open' : '');
  const titre = _L(position === 'haut' ? 'editor.band_add_top' : 'editor.band_add_bottom');
  const sugg = position === 'haut' ? SUGGESTIONS_HAUT : [];
  row.innerHTML = `
    <button class="bands-tb-add-b" type="button">
      <i class="fa-solid fa-plus"></i><span>${titre}</span>
    </button>` + (ouvert ? `
    <div class="bands-tb-form">
      ${sugg.length ? `<div class="bands-tb-sugg">${_L('editor.band_add_sugg')}</div>
      <div class="bands-tb-chips">${sugg.map(k =>
        `<button class="bands-tb-chip" type="button" data-k="${k}">${_L('editor.dband.' + k)}</button>`
      ).join('')}</div>` : ''}
      <div class="bands-tb-saisie">
        <input type="text" class="bands-tb-nom" autocomplete="off" placeholder="${_L('editor.band_name_ph')}">
        <button class="bands-tb-ok" type="button" disabled title="${titre}"><i class="fa-solid fa-check"></i></button>
      </div>
    </div>` : '');

  // ⚠️ `stopPropagation` sur tout ce qui RE-REND la liste : le clic du document
  // referme le menu quand sa cible n'est pas dans la section, et la cible est
  // déjà DÉTACHÉE quand l'événement remonte. Même piège que le panneau du
  // développeur de compétences et que les lignes de bande.
  row.querySelector('.bands-tb-add-b').addEventListener('click', ev => {
    ev.stopPropagation();
    _ajoutBandeOuvert = ouvert ? null : position;
    renderBandsTbList();
    if (!ouvert) {
      const champ = document.querySelector('.bands-tb-add.open .bands-tb-nom');
      if (champ) champ.focus();
    }
  });
  if (!ouvert) return row;

  const poser = (nom, cle) => {
    if (!_ajouterBande(position, nom, cle)) return;
    _ajoutBandeOuvert = null;
    renderBandsTbList();
    renderBandsList();
  };
  row.querySelectorAll('.bands-tb-chip').forEach(b => b.addEventListener('click', ev => {
    ev.stopPropagation();
    const k = ev.currentTarget.dataset.k;
    poser(_L('editor.dband.' + k), k);
  }));
  const champ = row.querySelector('.bands-tb-nom');
  const ok = row.querySelector('.bands-tb-ok');
  // ⚠️ La frappe ne re-rend RIEN : elle n'allume que le bouton. Réécrire la
  // liste à chaque touche ferait perdre le curseur du champ qu'on tape.
  // ⚠️ Et le bouton reste ÉTEINT tant que le champ est vide, plutôt que de
  // refuser après coup : une bande sans nom ne produit aucun rôle.
  champ.addEventListener('input', () => { ok.disabled = !champ.value.trim(); });
  // Les raccourcis de l'éditeur (Suppr, Ctrl+Z, « g ») rendent déjà la main
  // quand la saisie a le focus (`_active?.tagName === 'INPUT'`).
  champ.addEventListener('keydown', ev => {
    if (ev.key === 'Enter')  { ev.preventDefault(); poser(champ.value); }
    if (ev.key === 'Escape') { ev.preventDefault(); _ajoutBandeOuvert = null; renderBandsTbList(); }
  });
  ok.addEventListener('click', ev => { ev.stopPropagation(); poser(champ.value); });
  row.addEventListener('click', ev => ev.stopPropagation());
  return row;
}

function renderBandsTbList() {
  const list = document.getElementById('bands-tb-list');
  if (!list) return;
  list.innerHTML = '';
  // La rangée d'ajout est AU BOUT qu'elle vise : la liste EST la position, il
  // n'y a pas de sélecteur « en haut / en bas » à régler à côté.
  list.appendChild(_ligneAjoutBande('haut'));
  state.bands.forEach((band, i) => {
    const row = document.createElement('div');
    row.className = 'bands-tb-row' + (band.deleted ? ' deleted' : '');
    if (band.deleted) {
      row.title = _L('editor.band_restore');
      row.innerHTML = `
        <div class="bands-tb-swatch" style="background:${band.color}"></div>
        <span class="bands-tb-row-label">${band.label || _L('editor.band_n', i + 1)}</span>
        <button class="bands-tb-restore" data-i="${i}" title="${_L('editor.band_restore')}"><i class="fa-solid fa-rotate-left"></i></button>`;
    } else {
      row.title = _L('editor.band_hide');
      row.innerHTML = `
        <div class="bands-tb-swatch" style="background:${band.color}"></div>
        <span class="bands-tb-row-label">${band.label || _L('editor.band_n', i + 1)}</span>
        <button class="bands-tb-del" data-i="${i}" title="${_L('editor.band_hide')}"><i class="fa-solid fa-trash"></i></button>`;
    }
    // Viser un bouton de 26 px pour masquer une bande est pénible : toute la
    // ligne déclenche l'action, le bouton n'est plus qu'un repère visuel.
    row.addEventListener('click', () => {
      const btn = row.querySelector('.bands-tb-del, .bands-tb-restore');
      if (btn) btn.click();
    });
    list.appendChild(row);
  });
  list.querySelectorAll('.bands-tb-del').forEach(btn => {
    btn.addEventListener('click', async ev => {
      ev.stopPropagation();
      if (await _deleteBand(parseInt(ev.currentTarget.dataset.i))) {
        renderBandsTbList();
        renderBandsList();
      }
    });
  });
  list.querySelectorAll('.bands-tb-restore').forEach(btn => {
    btn.addEventListener('click', ev => {
      ev.stopPropagation();
      _restoreBand(parseInt(ev.currentTarget.dataset.i));
      renderBandsTbList();
      renderBandsList();
    });
  });
  list.appendChild(_ligneAjoutBande('bas'));
}

function renderBandsList() {
  const list = document.getElementById('bands-list');
  list.innerHTML = '';

  state.bands.forEach((band, i) => {
    const row = document.createElement('div');
    row.className = 'band-row';
    row.innerHTML = `
      <input type="color" value="${band.color}" class="bc" data-i="${i}" title="Couleur vivid">
      <input type="text"  value="${band.label}" placeholder="Label…" class="bl" data-i="${i}">
      <input type="number" value="${band.height}" min="60" max="800" step="20" class="bh" data-i="${i}" title="Hauteur (px)">
      <span class="band-label-extra">px</span>
      <button class="band-delete" data-i="${i}" title="Supprimer la bande"><i class="fa-solid fa-trash"></i></button>
    `;
    list.appendChild(row);
  });

  list.querySelectorAll('.bc').forEach(e => e.addEventListener('input', ev => {
    const b = state.bands[ev.target.dataset.i];
    b.color = ev.target.value; delete b.bodyColor;  // couleur choisie : le corps suit
    renderBands();
  }));
  list.querySelectorAll('.bl').forEach(e => e.addEventListener('input', ev => {
    const b = state.bands[ev.target.dataset.i];
    b.label = ev.target.value; delete b.key;   // renommée : ne suit plus la langue
    renderBands();
  }));
  // ⚠️ `change`, pas `input` : à la frappe, « 200 » passe par « 2 » puis « 20 »,
  // et chaque étape décalerait les activités de centaines de pixels.
  list.querySelectorAll('.bh').forEach(e => e.addEventListener('change', ev => {
    _setBandHeight(parseInt(ev.target.dataset.i, 10), ev.target.value);
  }));
  list.querySelectorAll('.band-delete').forEach(e => e.addEventListener('click', async ev => {
    if (await _deleteBand(parseInt(ev.currentTarget.dataset.i))) {
      renderBandsList();
      renderBandsTbList();
    }
  }));
}

/* ══════════════════════════════════════════════════
   TOAST
   ══════════════════════════════════════════════════ */

function showToast(msg, duree) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(t._tid);
  // ⚠️ `duree === 0` tient le message jusqu'au clic : 2,2 secondes suffisent
  // pour « carto enregistrée », pas pour « vos fiches n'ont pas suivi ».
  // ⚠️ Et on n'accepte que des NOMBRES : un appel historique passait `'warn'`
  // en second argument, que cette fonction ignorait. Pris pour une durée,
  // `setTimeout(…, 'warn')` vaut zéro et le message disparaîtrait aussitôt.
  const ms = (typeof duree === 'number' && duree >= 0) ? duree : 2200;
  if (ms === 0) {
    t.style.cursor = 'pointer';
    t.onclick = () => { t.classList.remove('show'); t.onclick = null; };
    return;
  }
  t.onclick = null;
  t._tid = setTimeout(() => t.classList.remove('show'), ms);
}

/* ══════════════════════════════════════════════════
   BAND PROPERTIES BINDING
   ══════════════════════════════════════════════════ */

function bindBandProps() {
  const bprop = (id, fn) => {
    const el = document.getElementById(id);
    el.addEventListener('input', e => { fn(e.target.value); render(); });
    el.addEventListener('change', snapshot);
  };
  bprop('band-label', v => { const b = state.bands.find(b => b.id === selectedBand); if (b) { b.label = v; delete b.key; } });
  bprop('band-color', v => {
    const b = state.bands.find(b => b.id === selectedBand);
    if (!b) return;
    b.color = v;
    delete b.bodyColor;
    const pastelEl = document.getElementById('band-pastel-preview');
    if (pastelEl) pastelEl.style.background = bandPastel(v);
    state.shapes.forEach(s => { if (getBandForY(s.y + s.h / 2)?.id === b.id) updateShapeColor(s); });
  });
  bprop('band-font-size', v => {
    const b = state.bands.find(b => b.id === selectedBand);
    if (b) b.fontSize = Math.max(8, Math.min(24, parseInt(v) || 11));
  });
  bprop('band-height', v => {
    const b = state.bands.find(b => b.id === selectedBand);
    if (b) b.height = Math.max(60, parseInt(v) || 150);
  });
  document.getElementById('prop-delete-band').addEventListener('click', () => {
    if (selectedBand === null) return;
    state.bands = state.bands.filter(b => b.id !== selectedBand);
    selectedBand = null;
    snapshot(); render(); updateProps();
    showToast(_L('editor.toast.band_deleted'));
  });
}

/* ══════════════════════════════════════════════════
   PANEL COLLAPSE / EXPAND
   ══════════════════════════════════════════════════ */

/* ── StaggeredMenu-style panel open animation ─────────────
   Sequence (faithful to react-bits StaggeredMenu):
   1. Pre-layers (2 green color passes) sweep in with the panel
   2. Panel slides in behind the color layers
   3. Color layers wipe out revealing dark panel
   4. Items rise from below with rotation stagger (yPercent 140 + rotate)
   ─────────────────────────────────────────────────────── */

let _panelAnimCancels = {}; // track cancellation per panel

function _animatePanelOpen(panelId) {
  const panel = document.getElementById(panelId);
  if (!panel) return;

  const isRight = panelId === 'properties';
  const exitDir = isRight ? '102%' : '-102%'; // layers sweep out in the same direction as their initial hidden position

  // Cancel pending timers for this panel
  const prev = _panelAnimCancels[panelId] || [];
  prev.forEach(clearTimeout);
  _panelAnimCancels[panelId] = [];

  const T = id => { _panelAnimCancels[panelId].push(id); };

  // ── 1. Reset pre-layers to covering position (translateX: 0) ──
  const layers = Array.from(panel.querySelectorAll('.panel-prelayer'));
  layers.forEach(l => {
    l.style.transition = 'none';
    l.style.transform = 'translateX(0)';
  });

  // Force reflow
  void panel.offsetWidth;

  // ── 3. After panel slides in (CSS: 0.35s), begin wipe ──
  // Layer 2 (top, solid green) wipes out first
  T(setTimeout(() => {
    if (layers[1]) {
      layers[1].style.transition = 'transform 0.42s cubic-bezier(0.7, 0, 0.95, 1)';
      layers[1].style.transform = `translateX(${exitDir})`;
    }
  }, 300));

  // Layer 1 (lighter green, below) wipes out 65ms later
  T(setTimeout(() => {
    if (layers[0]) {
      layers[0].style.transition = 'transform 0.42s cubic-bezier(0.7, 0, 0.95, 1)';
      layers[0].style.transform = `translateX(${exitDir})`;
    }
  }, 365));

  // ── 4. Items rise with stagger — captured APRÈS updateProps (280ms) ──
  // On capture ici pour éviter que les items soient à opacity:0 AVANT updateProps
  T(setTimeout(() => {
    const items = Array.from(panel.children).filter(
      el => !el.classList.contains('panel-prelayers') && getComputedStyle(el).display !== 'none'
    );
    items.forEach(el => {
      el.style.transition = 'none';
      el.style.transform  = 'translateY(18px)';
      el.style.opacity    = '0';
    });
    void panel.offsetHeight;
    items.forEach((el, i) => {
      const d = i * 45;
      el.style.transition =
        `transform 0.55s cubic-bezier(0.15,0.85,0.45,1) ${d}ms,` +
        `opacity 0.4s ease ${d}ms`;
      el.style.transform = 'none';
      el.style.opacity   = '1';
    });
    const longest = (items.length - 1) * 45 + 550 + 60;
    T(setTimeout(() => {
      items.forEach(el => {
        el.style.transition = '';
        el.style.transform  = '';
        el.style.opacity    = '';
      });
    }, longest));
  }, 280));
}

/* Animation de fermeture (inverse de l'ouverture) */
function _animatePanelClose(panelId) {
  const panel = document.getElementById(panelId);
  if (!panel) return;

  // Annuler les animations d'ouverture en cours
  const prev = _panelAnimCancels[panelId] || [];
  prev.forEach(clearTimeout);
  _panelAnimCancels[panelId] = [];

  // Items : glissent vers le bas + rotation (stagger rapide)
  // On exclut les éléments display:none (ils n'ont pas d'animation d'entrée et
  // garderaient des styles de fermeture quand ils redeviendraient visibles)
  const items = Array.from(panel.children).filter(
    el => !el.classList.contains('panel-prelayers') && getComputedStyle(el).display !== 'none'
  );
  items.forEach((el, i) => {
    const d = i * 28;
    el.style.transition =
      `transform 0.26s cubic-bezier(0.4,0,1,1) ${d}ms,` +
      `opacity 0.2s ease ${d}ms`;
    el.style.transform = 'translateY(32px) rotate(7deg)';
    el.style.opacity   = '0';
  });

  // Pre-layers reviennent couvrir le panel (simultanément)
  const layers = Array.from(panel.querySelectorAll('.panel-prelayer'));
  if (layers[1]) {
    layers[1].style.transition = 'transform 0.3s cubic-bezier(0.4,0,0.6,1)';
    layers[1].style.transform  = 'translateX(0)';
  }
  setTimeout(() => {
    if (layers[0]) {
      layers[0].style.transition = 'transform 0.3s cubic-bezier(0.4,0,0.6,1)';
      layers[0].style.transform  = 'translateX(0)';
    }
  }, 55);
}

function setLeftPanelOpen(open) {
  leftPanelOpen = open;
  const lp = document.getElementById('left-panel');
  document.getElementById('canvas-wrap').classList.toggle('left-collapsed', !open);
  const btn = document.getElementById('btn-left-panel-open');
  if (btn) btn.classList.toggle('active', open);
  if (open) {
    lp.classList.remove('collapsed');
    _animatePanelOpen('left-panel');
  } else {
    _animatePanelClose('left-panel');
    lp.classList.add('collapsed');
  }
}

function setPropsOpen(open) {
  propsOpen = open;
  const pr = document.getElementById('properties');
  document.getElementById('canvas-wrap').classList.toggle('props-collapsed', !open);
  const btn = document.getElementById('btn-right-panel-open');
  if (btn) btn.classList.toggle('active', open);
  if (open) {
    // Auto-pan so the selected shape (non-arrow) remains visible when panel opens
    if (selectedShapes.size > 0) {
      const PANEL_W = 244;
      const cRect = canvas.getBoundingClientRect();
      const visibleRight = cRect.width - PANEL_W - 16;
      for (const id of selectedShapes) {
        const s = state.shapes.find(s => s.id === id);
        if (!s) break;
        const shapeRightScreen = (s.x + s.w) * vpScale + vpX;
        if (shapeRightScreen > visibleRight) {
          vpX -= shapeRightScreen - visibleRight;
          applyViewport();
        }
        break; // Only adjust for the first selected shape
      }
    }
    pr.classList.remove('collapsed');
    _animatePanelOpen('properties');
  } else {
    _animatePanelClose('properties');
    pr.classList.add('collapsed');
  }
}

function openAllPanels() {
  setLeftPanelOpen(true);
  setPropsOpen(true);
}

function _updatePanelBtn() { /* dock supprimé — no-op */ }

/* ══════════════════════════════════════════════════
   ARCHITECT — auto-layout avec animation
   ══════════════════════════════════════════════════ */

function animateLayout(targets, duration = 700) {
  const init0 = targets.map(({ shape }) => ({ x: shape.x, y: shape.y }));
  const t0 = performance.now();

  function ease(t) { return t < 0.5 ? 2 * t * t : -1 + (4 - 2 * t) * t; }

  function frame(now) {
    const raw = (now - t0) / duration;
    const t = Math.min(raw, 1);
    const e = ease(t);
    targets.forEach(({ shape, tx, ty }, i) => {
      shape.x = init0[i].x + (tx - init0[i].x) * e;
      shape.y = init0[i].y + (ty - init0[i].y) * e;
    });
    render();
    if (t < 1) {
      requestAnimationFrame(frame);
    } else {
      targets.forEach(({ shape, tx, ty }) => { shape.x = tx; shape.y = ty; });
      snapshot();
      render();
    }
  }

  requestAnimationFrame(frame);
}

/* ══════════════════════════════════════════════════
   ALIGNMENT TOOLS
   ══════════════════════════════════════════════════ */

function alignSelectedShapes(mode) {
  if (selectedShapes.size < 2) return;
  const shapes = [...selectedShapes].map(id => state.shapes.find(s => s.id === id)).filter(Boolean);
  if (shapes.length < 2) return;
  snapshot();

  if (mode === 'left') {
    const ref = Math.min(...shapes.map(s => s.x));
    shapes.forEach(s => { s.x = ref; });
  } else if (mode === 'right') {
    const ref = Math.max(...shapes.map(s => s.x + s.w));
    shapes.forEach(s => { s.x = ref - s.w; });
  } else if (mode === 'cx') {
    const ref = shapes.reduce((a, s) => a + s.x + s.w / 2, 0) / shapes.length;
    shapes.forEach(s => { s.x = Math.round(ref - s.w / 2); });
  } else if (mode === 'top') {
    const ref = Math.min(...shapes.map(s => s.y));
    shapes.forEach(s => { s.y = ref; });
  } else if (mode === 'bottom') {
    const ref = Math.max(...shapes.map(s => s.y + s.h));
    shapes.forEach(s => { s.y = ref - s.h; });
  } else if (mode === 'cy') {
    const ref = shapes.reduce((a, s) => a + s.y + s.h / 2, 0) / shapes.length;
    shapes.forEach(s => { s.y = Math.round(ref - s.h / 2); });
  } else if (mode === 'distH') {
    const sorted = [...shapes].sort((a, b) => a.x - b.x);
    const totalW = sorted.reduce((a, s) => a + s.w, 0);
    const span = sorted[sorted.length - 1].x + sorted[sorted.length - 1].w - sorted[0].x;
    const gap = (span - totalW) / (sorted.length - 1);
    let px = sorted[0].x;
    for (const s of sorted) { s.x = Math.round(px); px += s.w + gap; }
  } else if (mode === 'distV') {
    const sorted = [...shapes].sort((a, b) => a.y - b.y);
    const totalH = sorted.reduce((a, s) => a + s.h, 0);
    const span = sorted[sorted.length - 1].y + sorted[sorted.length - 1].h - sorted[0].y;
    const gap = (span - totalH) / (sorted.length - 1);
    let py = sorted[0].y;
    for (const s of sorted) { s.y = Math.round(py); py += s.h + gap; }
  }

  render();
  updateProps();
}

/* ══════════════════════════════════════════════════
   CARTO DIAGNOSTICIAN — vérification de cohérence
   ══════════════════════════════════════════════════ */

function _showCheckPanel(issues) {
  document.getElementById('_carto-check-panel')?.remove();

  const iconByType = {
    isolated:  { icon: 'fa-circle-nodes',        color: '#f59e0b' },
    renvoi:    { icon: 'fa-circle-dot',           color: '#F4B8D0' },
    outofband: { icon: 'fa-up-right-from-square', color: '#6DD98A' },
    duplicate: { icon: 'fa-copy',                 color: '#4DB868' },
    overlap:   { icon: 'fa-clone',                color: '#f59e0b' },
  };
  // Corrections proposées pour les erreurs relevées (hors-bande, chevauchement, renvoi
  // orphelin, doublon). Calculées ici pour savoir s'il faut afficher le bouton + son compteur.
  const fixes = _computeFixes(issues);
  const nFixable = fixes.length;

  const panel = document.createElement('div');
  panel.id = '_carto-check-panel';
  panel.style.cssText = [
    'position:fixed;top:72px;right:12px;width:340px',
    'max-height:calc(100vh - 84px)',
    'background:#1A231D;border:1px solid rgba(77,184,104,0.22)',
    'border-radius:16px;box-shadow:0 20px 60px rgba(0,0,0,0.6)',
    'z-index:5000;display:flex;flex-direction:column;overflow:hidden',
  ].join(';');

  const hdr = `
    <div style="display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid rgba(77,184,104,0.12);flex-shrink:0">
      <span style="font-size:13.5px;font-weight:700;color:#D6EDD9;display:flex;align-items:center;gap:8px">
        <i class="fa-solid fa-magnifying-glass-chart" style="color:#4DB868"></i> ${_L('editor.chk_title')}
      </span>
      <button id="_ccp-close" style="background:none;border:none;color:#567460;font-size:20px;cursor:pointer;line-height:1;padding:0 4px" title="${_L('btn.close')}">×</button>
    </div>`;

  let body;
  if (issues.length === 0) {
    body = `<div style="padding:28px 18px;text-align:center">
      <i class="fa-solid fa-circle-check" style="font-size:30px;color:#4DB868;display:block;margin-bottom:12px"></i>
      <div style="font-size:13px;font-weight:600;color:#D6EDD9">${_L('editor.chk_ok')}</div>
      <div style="font-size:11.5px;color:#567460;margin-top:6px">${_L('editor.chk_ok_sub')}</div>
    </div>`;
  } else {
    const rows = issues.map((issue, i) => {
      const ic = iconByType[issue.type] || { icon: 'fa-exclamation-circle', color: '#f59e0b' };
      return `<div style="display:flex;align-items:center;gap:10px;padding:9px 14px;border-bottom:1px solid rgba(77,184,104,0.06)">
        <i class="fa-solid ${ic.icon}" style="color:${ic.color};font-size:13px;flex-shrink:0"></i>
        <span style="flex:1;font-size:11.5px;color:#D6EDD9;line-height:1.4">${issue.msg}</span>
        <button class="_ccp-goto" data-i="${i}" style="padding:4px 10px;border-radius:6px;border:1px solid rgba(77,184,104,0.22);background:transparent;color:#4DB868;font-size:11px;cursor:pointer;white-space:nowrap;flex-shrink:0">${_L('editor.chk_goto')}</button>
      </div>`;
    }).join('');

    body = `<div style="overflow-y:auto;flex:1">
      <div style="padding:10px 14px 4px;font-size:10.5px;color:#567460;font-weight:600;text-transform:uppercase;letter-spacing:0.05em">${_L('editor.chk_count', issues.length)}</div>
      ${rows}
    </div>`;
  }

  // Pied de panneau : correction ciblée (ne touche QUE les erreurs relevées) + agencement
  // auto (réorganise toute la carto). La correction ciblée n'apparaît que s'il y a des
  // erreurs repositionnables (hors-bande / chevauchement).
  const fixBtn = nFixable > 0 ? `
      <button id="_ccp-fix" style="width:100%;display:flex;align-items:center;justify-content:center;gap:8px;padding:10px 14px;border-radius:10px;border:1px solid rgba(77,184,104,0.55);background:rgba(77,184,104,0.18);color:#B7F0C8;font-size:12.5px;font-weight:700;cursor:pointer;transition:background .15s;margin-bottom:9px">
        <i class="fa-solid fa-screwdriver-wrench"></i> ${_L('editor.fix_btn', nFixable)}
      </button>
      <div style="font-size:10px;color:#567460;margin:-3px 0 11px;line-height:1.4;text-align:center">${_L('editor.fix_btn_hint')}</div>` : '';
  const footer = `
    <div style="padding:12px 14px;border-top:1px solid rgba(77,184,104,0.12);flex-shrink:0">
      ${fixBtn}
      <button id="_ccp-arrange" style="width:100%;display:flex;align-items:center;justify-content:center;gap:8px;padding:10px 14px;border-radius:10px;border:1px solid rgba(77,184,104,0.35);background:rgba(77,184,104,0.10);color:#7BE0A0;font-size:12.5px;font-weight:600;cursor:pointer;transition:background .15s">
        <i class="fa-solid fa-wand-magic-sparkles"></i> ${_L('editor.btn_auto_layout')}
      </button>
      <div style="font-size:10px;color:#567460;margin-top:7px;line-height:1.4;text-align:center">${_L('editor.arrange_hint')}</div>
    </div>`;

  panel.innerHTML = hdr + body + footer;
  document.body.appendChild(panel);

  panel.querySelector('#_ccp-close').onclick = () => panel.remove();

  const fixBtnEl = panel.querySelector('#_ccp-fix');
  if (fixBtnEl) {
    fixBtnEl.onmouseenter = () => fixBtnEl.style.background = 'rgba(77,184,104,0.30)';
    fixBtnEl.onmouseleave = () => fixBtnEl.style.background = 'rgba(77,184,104,0.18)';
    fixBtnEl.onclick = () => _showFixPreview(fixes);   // aperçu + validation avant application
  }

  const arrangeBtn = panel.querySelector('#_ccp-arrange');
  if (arrangeBtn) {
    arrangeBtn.onmouseenter = () => arrangeBtn.style.background = 'rgba(77,184,104,0.20)';
    arrangeBtn.onmouseleave = () => arrangeBtn.style.background = 'rgba(77,184,104,0.10)';
    arrangeBtn.onclick = () => { panel.remove(); _computeAutoArrange(); };
  }

  panel.querySelectorAll('._ccp-goto').forEach(btn => {
    btn.addEventListener('click', () => {
      const issue = issues[parseInt(btn.dataset.i)];
      if (issue?.shape) focusOnShape(issue.shape);
    });
  });
}

function runCartoCheck() {
  if (state.shapes.length === 0) { showToast(_L('editor.toast.no_shapes_check')); return; }

  const issues = [];

  // ⚠️⚠️ Un bout de flèche peut viser un GROUPE, pas une forme : le cadre d'un
  // groupe expose quatre poignées de connexion. Une activité atteinte
  // seulement par ce cadre n'était dans aucun `connectedIds` et sortait donc
  // « sans connexion » — alors que sa fiche porte bien la donnée entrante.
  // C'est l'angle mort exact que le correctif A09 a fermé côté serveur
  // (`_bouts` dans `_do_sync`) : le serveur sait, l'éditeur ne savait pas.
  // ⚠️ Les piles sont des groupes comme les autres ici : `_do_sync` lit
  // `diagram.groups` sans filtrer `isPile`, et deux règles finiraient par
  // dire deux choses de la même flèche.
  const membresDuGroupe = new Map();
  for (const g of (state.groups || [])) {
    if (g && g.id != null) membresDuGroupe.set(g.id, g.shapeIds || []);
  }
  const connectedIds = new Set();
  const brancher = (sid) => {
    if (sid == null) return;
    connectedIds.add(sid);
    for (const membre of (membresDuGroupe.get(sid) || [])) connectedIds.add(membre);
  };
  state.connections.forEach(c => { brancher(c.fromId); brancher(c.toId); });

  const activityShapes = state.shapes.filter(s => s.type === 'process' || s.type === 'special');
  const activityLabelsLower = new Set(
    activityShapes.map(s => (s.label || '').trim().toLowerCase()).filter(Boolean)
  );

  // Band Y ranges (bands start at y = -200)
  const bandRanges = [];
  if (state.bands && state.bands.length > 0) {
    let bandY = -200;
    for (const band of state.bands) {
      if (!band.deleted) {
        bandRanges.push({ y: bandY, yEnd: bandY + band.height });
        bandY += band.height;
      }
    }
  }

  // 1. Activités sans connexion
  for (const s of activityShapes) {
    if (!connectedIds.has(s.id)) {
      issues.push({ type: 'isolated', shape: s, msg: _L('editor.chk_isolated', s.label || _L('editor.no_name')) });
    }
  }

  // 2. Renvois sans activité correspondante
  for (const s of state.shapes.filter(s => s.type === 'start-end')) {
    const label = (s.label || '').trim();
    if (!label || !activityLabelsLower.has(label.toLowerCase())) {
      issues.push({ type: 'renvoi', shape: s, msg: _L('editor.chk_renvoi', label || _L('editor.no_name')) });
    }
  }

  // 3. Activités hors bande
  if (bandRanges.length > 0) {
    for (const s of activityShapes) {
      const midY = s.y + s.h / 2;
      if (!bandRanges.some(b => midY >= b.y && midY < b.yEnd)) {
        issues.push({ type: 'outofband', shape: s, msg: _L('editor.chk_outofband', s.label || _L('editor.no_name')) });
      }
    }
  }

  // 4. Noms en double
  const labelGroups = {};
  for (const s of activityShapes) {
    const label = (s.label || '').trim();
    if (label) {
      if (!labelGroups[label]) labelGroups[label] = [];
      labelGroups[label].push(s);
    }
  }
  for (const [label, shapes] of Object.entries(labelGroups)) {
    if (shapes.length > 1) {
      shapes.forEach(s => issues.push({ type: 'duplicate', shape: s, msg: _L('editor.chk_duplicate', label) }));
    }
  }

  // 5. Chevauchements de formes (petite erreur de placement, corrigeable auto)
  const flow = state.shapes.filter(_isFlowShape);
  const flaggedOverlap = new Set();
  for (let i = 0; i < flow.length; i++) {
    for (let j = i + 1; j < flow.length; j++) {
      const a = flow[i], b = flow[j];
      const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
      const oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
      if (ox > 6 && oy > 6) {
        const mv = (b.x + b.y >= a.x + a.y) ? b : a;   // déplace la forme la plus à droite/basse
        if (flaggedOverlap.has(mv.id)) continue;
        flaggedOverlap.add(mv.id);
        const other = mv === b ? a : b;
        issues.push({ type: 'overlap', shape: mv,
          msg: _L('editor.chk_overlap', mv.label || _L('editor.no_name'), other.label || _L('editor.no_name')) });
      }
    }
  }

  _showCheckPanel(issues);
}

function _isFlowShape(s) {
  return s && (s.type === 'process' || s.type === 'special' || s.type === 'decision' || s.type === 'start-end');
}

function _cartoBandRanges() {
  const r = [];
  if (state.bands && state.bands.length) {
    let y = -200;
    for (const band of state.bands) {
      if (!band.deleted) { r.push({ y, yEnd: y + band.height }); y += band.height; }
    }
  }
  return r;
}

function _nearestBand(midY, ranges) {
  let best = null, bd = Infinity;
  for (const b of ranges) {
    const d = midY < b.y ? b.y - midY : (midY >= b.yEnd ? midY - b.yEnd : 0);
    if (d < bd) { bd = d; best = b; }
  }
  return best;
}

// Emplacement libre le plus PROCHE (déplacement minimal) pour `shape`, en restant si
// possible dans sa bande. Ne concerne QUE cette forme.
function _findFreeSpot(shape, others, gap, ranges) {
  const band = ranges.length ? _nearestBand(shape.y + shape.h / 2, ranges) : null;
  const collides = (x, y) => others.some(o => {
    const ox = Math.min(x + shape.w, o.x + o.w) - Math.max(x, o.x);
    const oy = Math.min(y + shape.h, o.y + o.h) - Math.max(y, o.y);
    return ox > -gap && oy > -gap;
  });
  if (!collides(shape.x, shape.y)) return null;
  const step = 20, maxR = 900;
  for (let r = step; r <= maxR; r += step) {
    for (const [dx, dy] of [[r, 0], [-r, 0], [0, r], [0, -r], [r, r], [-r, r], [r, -r], [-r, -r]]) {
      const nx = shape.x + dx, ny = shape.y + dy;
      if (band && (ny < band.y || ny + shape.h > band.yEnd)) continue;
      if (!collides(nx, ny)) return { x: nx, y: ny };
    }
  }
  return null;
}

// Traduit les erreurs relevées en CORRECTIONS proposées (sans rien appliquer). Chaque
// correction porte : la forme visée, une action déterministe, et de quoi en afficher un
// aperçu. 4 familles : hors-bande (recentrer), chevauchement (écarter), renvoi orphelin
// (supprimer), nom en doublon (renommer avec suffixe). Le reste de la carto est ignoré.
function _computeFixes(issues) {
  const ranges = _cartoBandRanges();
  const usedNames = new Set(state.shapes
    .filter(s => s.type === 'process' || s.type === 'special')
    .map(s => (s.label || '').trim()).filter(Boolean));
  const dupSeen = {};
  const fixes = [];
  for (const it of issues) {
    const s = it.shape;
    if (!s) continue;
    if (it.type === 'outofband') {
      const b = _nearestBand(s.y + s.h / 2, ranges);
      if (b) fixes.push({ type: 'outofband', shape: s, after: { x: s.x, y: Math.round(b.y + (b.yEnd - b.y - s.h) / 2) },
        desc: _L('editor.fix_outofband', s.label || _L('editor.no_name')) });
    } else if (it.type === 'overlap') {
      const others = state.shapes.filter(o => o !== s && _isFlowShape(o));
      const spot = _findFreeSpot(s, others, 10, ranges);
      if (spot) fixes.push({ type: 'overlap', shape: s, after: spot,
        desc: _L('editor.fix_overlap', s.label || _L('editor.no_name')) });
    } else if (it.type === 'renvoi') {
      fixes.push({ type: 'renvoi', shape: s, desc: _L('editor.fix_renvoi', s.label || _L('editor.no_name')) });
    } else if (it.type === 'duplicate') {
      const base = (s.label || '').trim();
      dupSeen[base] = (dupSeen[base] || 0) + 1;
      if (dupSeen[base] === 1) continue;               // garde la 1re occurrence intacte
      let n = dupSeen[base], name;
      do { name = `${base} (${n})`; n++; } while (usedNames.has(name));
      usedNames.add(name);
      fixes.push({ type: 'duplicate', shape: s, newLabel: name, desc: _L('editor.fix_duplicate', base, name) });
    }
  }
  return fixes;
}

// Applique les corrections VALIDÉES. Ne touche qu'aux formes visées ; ne ré-route que les
// flèches rattachées à une forme déplacée (les tracés Visio des autres restent intacts).
function _applyFixes(fixes) {
  if (!fixes || !fixes.length) return;
  snapshot();
  const moved = new Set();
  const deleted = new Set();
  for (const f of fixes) {
    if (f.type === 'outofband' || f.type === 'overlap') {
      f.shape.x = f.after.x; f.shape.y = f.after.y; moved.add(f.shape.id);
    } else if (f.type === 'renvoi') {
      deleted.add(f.shape.id);
    } else if (f.type === 'duplicate') {
      f.shape.label = f.newLabel;
      delete f.shape.labelKey;                     // pas de déplacement → pas de re-routage
    }
  }
  if (deleted.size) {
    state.shapes = state.shapes.filter(s => !deleted.has(s.id));
    state.connections = state.connections.filter(c => !deleted.has(c.fromId) && !deleted.has(c.toId));
  }
  for (const c of state.connections) {
    if (moved.has(c.fromId) || moved.has(c.toId)) {
      c.userPts = null; c.customPath = null; c.bendOffset = null; c.labelOffset = null;
      c.fromPortT = undefined; c.toPortT = undefined;
    }
  }
  render();
  showToast(_L('editor.fix_applied', fixes.length));
  runCartoCheck();   // ré-analyse et rafraîchit le panneau
}

function _esc(s) {
  return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// Une forme dans l'aperçu zoomé (chaîne SVG). Variantes : faded (voisine), old (position
// actuelle, rouge pointillé), target (nouvelle position, vert), del (à supprimer, croix rouge),
// rename (nouveau libellé en vert).
function _thumbShape(o, opt) {
  opt = opt || {};
  const col = o.color || '#94a3b8';
  const op = opt.faded ? '0.30' : (opt.old ? '0.45' : '1');
  let stroke = 'none', sw = '0', dash = '';
  if (opt.old) { stroke = '#ef4444'; sw = '2'; dash = 'stroke-dasharray="5,4"'; }
  else if (opt.target) { stroke = '#16a34a'; sw = '2.5'; }
  else if (opt.del) { stroke = '#ef4444'; sw = '2.5'; }
  let body;
  if (o.type === 'decision') body = `<path d="${roundedDiamond(o.x, o.y, o.w, o.h, 10)}" fill="${col}" fill-opacity="${op}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
  else if (o.type === 'start-end') body = `<ellipse cx="${o.x + o.w / 2}" cy="${o.y + o.h / 2}" rx="${o.w / 2}" ry="${o.h / 2}" fill="${col}" fill-opacity="${op}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
  else body = `<rect x="${o.x}" y="${o.y}" width="${o.w}" height="${o.h}" rx="12" fill="${col}" fill-opacity="${op}" stroke="${stroke}" stroke-width="${sw}" ${dash}/>`;
  let txt = '';
  const lbl = opt.rename || o.label || '';
  if (lbl && !opt.faded && !opt.old) {
    const short = lbl.length > 16 ? lbl.slice(0, 15) + '…' : lbl;
    txt = `<text x="${o.x + o.w / 2}" y="${o.y + o.h / 2}" text-anchor="middle" dominant-baseline="central" font-size="11" font-weight="700" fill="${opt.rename ? '#166534' : (o.textColor || '#fff')}">${_esc(short)}</text>`;
  }
  let cross = '';
  if (opt.del) cross = `<line x1="${o.x}" y1="${o.y}" x2="${o.x + o.w}" y2="${o.y + o.h}" stroke="#ef4444" stroke-width="2.5"/><line x1="${o.x + o.w}" y1="${o.y}" x2="${o.x}" y2="${o.y + o.h}" stroke="#ef4444" stroke-width="2.5"/>`;
  return body + txt + cross;
}

// Aperçu zoomé d'une correction (chaîne SVG). Montre le contexte (voisins + bandes),
// la position actuelle et — pour un déplacement — la position cible avec une flèche.
function _fixThumb(f) {
  const s = f.shape;
  let minX = s.x, minY = s.y, maxX = s.x + s.w, maxY = s.y + s.h;
  if (f.after) { minX = Math.min(minX, f.after.x); minY = Math.min(minY, f.after.y); maxX = Math.max(maxX, f.after.x + s.w); maxY = Math.max(maxY, f.after.y + s.h); }
  const pad = 100;
  minX -= pad; minY -= pad; maxX += pad; maxY += pad;
  const vw = maxX - minX, vh = maxY - minY;
  let inner = '';
  for (const b of _cartoBandRanges()) {
    if (b.yEnd < minY || b.y > maxY) continue;
    inner += `<rect x="${minX}" y="${b.y}" width="${vw}" height="${b.yEnd - b.y}" fill="#000" fill-opacity="0.03" stroke="#cbd5e1" stroke-width="0.8" stroke-dasharray="5,5"/>`;
  }
  for (const o of state.shapes) {
    if (o === s || !(o.x < maxX && o.x + o.w > minX && o.y < maxY && o.y + o.h > minY)) continue;
    inner += _thumbShape(o, { faded: true });
  }
  if (f.type === 'renvoi') inner += _thumbShape(s, { del: true });
  else if (f.type === 'duplicate') inner += _thumbShape(s, { rename: f.newLabel });
  else {
    inner += _thumbShape(s, { old: true });
    inner += _thumbShape({ ...s, x: f.after.x, y: f.after.y }, { target: true });
    const cx1 = s.x + s.w / 2, cy1 = s.y + s.h / 2, cx2 = f.after.x + s.w / 2, cy2 = f.after.y + s.h / 2;
    if (Math.hypot(cx2 - cx1, cy2 - cy1) > 6)
      inner += `<line x1="${cx1}" y1="${cy1}" x2="${cx2}" y2="${cy2}" stroke="#16a34a" stroke-width="2.5" stroke-dasharray="7,4" marker-end="url(#_cfx-arw)"/>`;
  }
  return `<svg viewBox="${minX} ${minY} ${vw} ${vh}" width="100%" height="150" preserveAspectRatio="xMidYMid meet" style="display:block">
    <defs><marker id="_cfx-arw" markerWidth="9" markerHeight="9" refX="6" refY="4.5" orient="auto"><path d="M0,0 L9,4.5 L0,9 Z" fill="#16a34a"/></marker></defs>
    ${inner}</svg>`;
}

// Pop-up de VALIDATION : aperçu zoomé de chaque correction + cases à cocher. Rien n'est
// appliqué tant que l'utilisateur n'a pas validé la sélection.
function _showFixPreview(fixes) {
  if (!fixes || !fixes.length) { showToast(_L('editor.fix_none')); return; }
  document.getElementById('_carto-fix-overlay')?.remove();
  const sBtn = 'padding:9px 15px;border-radius:9px;border:1px solid var(--green-border,#3a5a44);background:rgba(77,184,104,0.08);color:var(--text-muted,#9fb0a4);font-size:12.5px;font-weight:600;cursor:pointer;font-family:inherit';
  const pBtn = 'padding:9px 17px;border-radius:9px;border:1px solid var(--green-dark,#2f8f52);background:linear-gradient(135deg,#4DB868 0%,#2f8f52 100%);color:#fff;font-size:12.5px;font-weight:700;cursor:pointer;font-family:inherit';
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.id = '_carto-fix-overlay';
  const cards = fixes.map((f, i) => {
    const accent = f.type === 'renvoi' ? '#ef4444' : (f.type === 'duplicate' ? '#f59e0b' : '#22c55e');
    return `<label style="display:block;border:1px solid var(--border,#2b3a2f);border-radius:12px;overflow:hidden;margin-bottom:12px;cursor:pointer">
      <div style="display:flex;align-items:center;gap:10px;padding:10px 12px;background:rgba(77,184,104,0.06)">
        <input type="checkbox" class="_cfx" data-i="${i}" checked style="width:16px;height:16px;accent-color:${accent};flex-shrink:0">
        <span style="flex:1;font-size:12.5px;font-weight:600;color:var(--text,#D6EDD9)">${_esc(f.desc)}</span>
      </div>
      <div style="background:#F3F5F2;background-image:radial-gradient(circle,rgba(0,0,0,0.06) 1px,transparent 1px);background-size:18px 18px">${_fixThumb(f)}</div>
    </label>`;
  }).join('');
  overlay.innerHTML = `
    <div class="modal-card" style="max-width:540px;max-height:88vh;display:flex;flex-direction:column">
      <div class="modal-header">
        <h2><i class="fa-solid fa-screwdriver-wrench" style="color:var(--green,#4DB868);margin-right:8px"></i>${_L('editor.fix_title')}</h2>
        <span style="font-size:12px;color:var(--green-lt,#7BE0A0);font-weight:700">${_L('editor.fix_count', fixes.length)}</span>
      </div>
      <div class="modal-body" style="overflow-y:auto;padding:14px 18px">
        <p class="modal-hint" style="margin:0 0 12px">${_L('editor.fix_hint')}</p>
        ${cards}
      </div>
      <div class="modal-footer" style="justify-content:space-between">
        <button id="_cfx-cancel" style="${sBtn}">${_L('btn.cancel')}</button>
        <button id="_cfx-apply" style="${pBtn}"><i class="fa-solid fa-check" style="margin-right:6px"></i>${_L('editor.fix_apply')} <span id="_cfx-n">(${fixes.length})</span></button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const upd = () => { overlay.querySelector('#_cfx-n').textContent = `(${overlay.querySelectorAll('._cfx:checked').length})`; };
  overlay.querySelectorAll('._cfx').forEach(cb => cb.addEventListener('change', upd));
  overlay.querySelector('#_cfx-cancel').onclick = () => overlay.remove();
  overlay.querySelector('#_cfx-apply').onclick = () => {
    const sel = [...overlay.querySelectorAll('._cfx:checked')].map(cb => fixes[parseInt(cb.dataset.i)]);
    overlay.remove();
    if (sel.length) _applyFixes(sel); else showToast(_L('editor.fix_none_selected'));
  };
}

/* ══════════════════════════════════════════════════
   AGENCEMENT AUTO — réordonne les formes en colonnes (layered), chaque forme
   restant DANS SA BANDE d'origine. Flux gauche→droite, flèches retour dans un
   canal dédié au-dessus de la carto. N'est JAMAIS appelé à l'import VSDX
   (l'import reste la reconstruction classique fidèle Visio) — bouton manuel.
   ══════════════════════════════════════════════════ */

function _computeAutoArrange() {
  if (typeof OptiqArrange === 'undefined' || !OptiqArrange.arrange) {
    showToast(_L('editor.arrange_unavailable')); return;
  }
  if (!state.shapes.length) { showToast(_L('editor.toast.no_shapes_check')); return; }
  snapshot();

  const R = OptiqArrange.arrange(state.shapes, state.connections, state.bands);
  for (const s of state.shapes) { const p = R.pos.get(s.id); if (p) { s.x = p.x; s.y = p.y; } }

  // routage recalculé de zéro : on jette les tracés Visio, on repart des ports.
  for (const c of state.connections) {
    c.userPts = null; c.customPath = null; c.bendOffset = null; c.labelOffset = null;
    c.fromPortT = undefined; c.toPortT = undefined;
    const back = R.backEdges.has(c.fromId + '|' + c.toId);
    const rf = R.ranks.get(c.fromId), rt = R.ranks.get(c.toId);
    if (back || rt <= rf) { c.fromPortDir = 'bottom'; c.toPortDir = 'bottom'; c._back = true; }
    else                  { c.fromPortDir = 'right';  c.toPortDir = 'left';   c._back = false; }
  }
  render();
  _reconstructClassicPolish();      // angles droits + voies + labels

  // ── flèches RETOUR : canal dédié AU-DESSUS de la carto (jamais droite→gauche
  //    à travers le flux). Packing par intervalle x → canal court même à 43 retours.
  const backs = state.connections.filter(c => c._back);
  if (backs.length) {
    const byId = new Map(state.shapes.map(s => [s.id, s]));
    const top = -200;                // 1re bande commence à y = -200
    const items = backs.map(c => {
      const a = byId.get(c.fromId), b = byId.get(c.toId);
      const sx = a ? a.x + a.w / 2 : 0, tx = b ? b.x + b.w / 2 : 0;
      return { c, a, b, sx, tx, lo: Math.min(sx, tx), hi: Math.max(sx, tx) };
    }).filter(it => it.a && it.b).sort((p, q) => (q.hi - q.lo) - (p.hi - p.lo));
    const laneHi = [], PAD = 24, GAP = 18;
    for (const it of items) {
      let lane = laneHi.findIndex(h => it.lo > h + PAD);
      if (lane < 0) lane = laneHi.length;
      laneHi[lane] = it.hi; it.lane = lane;
    }
    for (const it of items) {
      const chY = top - 30 - it.lane * GAP;
      it.c.fromPortDir = 'top'; it.c.toPortDir = 'top';
      it.c.fromPortT = 0.5; it.c.toPortT = 0.5;
      it.c.userPts = [{ x: it.sx, y: chY }, { x: it.tx, y: chY }];
    }
    render();
  }
  for (const c of state.connections) { delete c._back; delete c._span; }
  if (typeof fitView === 'function') fitView();
  showToast(_L('editor.arrange_done'));
}

/* ══════════════════════════════════════════════════
   ARCHITECTE — placement automatique des labels de flèches
   ══════════════════════════════════════════════════ */

function architectLabels(commit) {
  // 1. Label orientation MUST match the segment direction
  // 2. Label box must fit within segment with clearance from both ends
  // 3. Adaptive corner clearance — reduces for longer labels so they can still be placed
  // 4. Three passes: (a) matching direction from arrowhead, (b) all directions from arrowhead,
  //    (c) all segments longest-first with minimum clearance (last resort)

  const CORNER_BASE = 42;  // base clearance from label edge to segment endpoint
  const CORNER_MIN  = 12;  // minimum clearance (for very long labels)
  const SHAPE_M   = 14;
  const LABEL_GAP = 8;
  const CHAR_W    = 6.5;
  const LINE_H    = 13;
  const STEP_PX   = 6;

  const placed = [];
  const ARROW_CLEAR = 5; // marge min entre la boîte du label et une AUTRE flèche

  // Segments de toutes les flèches (pour qu'aucun label ne se pose sur une autre flèche)
  const allSegs = [];
  for (const cc of state.connections) {
    const pp = cc._computedOrthopts;
    if (!pp || pp.length < 2) continue;
    for (let i = 0; i < pp.length - 1; i++)
      allSegs.push({ connId: cc.id, ax: pp[i].x, ay: pp[i].y, bx: pp[i + 1].x, by: pp[i + 1].y });
  }

  function labelSize(c) {
    const lines = (c.label || '').split('\n');
    const lw = Math.max(24, Math.max(...lines.map(l => l.length)) * CHAR_W + 10);
    const lh = LINE_H * lines.length + (lines.length > 1 ? 4 : 0);
    return { lw, lh };
  }

  function hits(cx, cy, bw, bh, curId) {
    const hw = bw / 2, hh = bh / 2;
    for (const sh of state.shapes) {
      if (cx + hw > sh.x - SHAPE_M && cx - hw < sh.x + sh.w + SHAPE_M &&
          cy + hh > sh.y - SHAPE_M && cy - hh < sh.y + sh.h + SHAPE_M)
        return true;
    }
    for (const p of placed) {
      if (cx + hw > p.cx - p.hw - LABEL_GAP && cx - hw < p.cx + p.hw + LABEL_GAP &&
          cy + hh > p.cy - p.hh - LABEL_GAP && cy - hh < p.cy + p.hh + LABEL_GAP)
        return true;
    }
    // Ne pas chevaucher une AUTRE flèche : distance du bord de la boîte au segment
    for (const seg of allSegs) {
      if (seg.connId === curId) continue; // sa propre flèche → OK, le label s'y pose
      const abx = seg.bx - seg.ax, aby = seg.by - seg.ay;
      const len2 = abx * abx + aby * aby;
      if (len2 < 1) continue;
      const t = Math.max(0, Math.min(1, ((cx - seg.ax) * abx + (cy - seg.ay) * aby) / len2));
      const px = seg.ax + t * abx, py = seg.ay + t * aby;
      const bdx = Math.max(0, Math.abs(cx - px) - hw);
      const bdy = Math.max(0, Math.abs(cy - py) - hh);
      if (Math.hypot(bdx, bdy) < ARROW_CLEAR) return true;
    }
    return false;
  }

  const TIP_GAP = 12;    // espace lisible entre la pointe/source et le bord du label
  const CORNER_M = 16;   // marge par rapport a un coude (angle)

  // Essaie de poser le label sur le segment [pa,pb] au plus pres de pb (cote pointe).
  // marginB = marge cote pb (pointe/coude), marginA = marge cote pa (source/coude).
  function tryOnSegment(c, pa, pb, lw, lh, marginA, marginB) {
    const dx = pb.x - pa.x, dy = pb.y - pa.y, len = Math.hypot(dx, dy);
    if (len < 1) return null;
    const isH = Math.abs(dy) < Math.abs(dx);
    const bw = isH ? lw : lh, bh = isH ? lh : lw;
    const alongHalf = lw / 2;
    const tMax = 1 - (alongHalf + marginB) / len;
    const tMin = (alongHalf + marginA) / len;
    if (tMax < tMin) return null;              // segment trop court pour ce label
    for (let t = tMax; t >= tMin - 1e-6; t -= STEP_PX / len) {
      const cx = pa.x + dx * t, cy = pa.y + dy * t;
      if (!hits(cx, cy, bw, bh, c.id)) return { x: cx, y: cy, a: isH ? 0 : -90, hw: bw / 2, hh: bh / 2 };
    }
    return null;
  }

  for (const c of state.connections) {
    if (!(c.label || '').trim()) continue;
    const pts = c._computedOrthopts;
    if (!pts || pts.length < 2) { delete c.labelOffset; continue; }
    const { lw, lh } = labelSize(c);
    const last = pts.length - 2; // dernier segment (cote pointe)
    let res = null;

    // Segment le plus proche de la POINTE d'abord : sur CHAQUE segment on tente les
    // marges de coude pleines PUIS des marges minimales, AVANT de reculer vers la
    // source. Ainsi le label reste au plus près de la pointe tout en respectant ses
    // restrictions (jamais sur une forme, une autre flèche ou un autre label). L'ancien
    // ordre (tous les segments en strict, puis tous en relâché) posait le label loin de
    // la pointe sur un segment bien dégagé plutôt que près d'elle avec une marge réduite.
    for (let si = last; si >= 0 && !res; si--) {
      const marginB = (si === last) ? TIP_GAP : CORNER_M;   // pb = pointe ou coude
      const marginA = (si === 0)    ? TIP_GAP : CORNER_M;   // pa = source ou coude
      res = tryOnSegment(c, pts[si], pts[si + 1], lw, lh, marginA, marginB)
         || tryOnSegment(c, pts[si], pts[si + 1], lw, lh, 6, 6);
    }

    if (res) {
      c.labelOffset = { x: res.x, y: res.y, a: res.a };
      placed.push({ cx: res.x, cy: res.y, hw: res.hw, hh: res.hh });
    } else {
      delete c.labelOffset;
    }
  }

  if (commit !== false) { snapshot(); render(); }
}

// Orthogonalise un tracé « escalier » quasi-droit (import Visio) : chaque segment
// devient EXACTEMENT horizontal ou vertical, sans re-router. Les points reliés par un
// segment vertical partagent leur X, ceux reliés par un segment horizontal partagent
// leur Y (union-find). Chaque classe prend la valeur de son extrémité ancrée (le port,
// début/fin), sinon la médiane — les coudes gardent donc la position Visio, seuls les
// petits biais (formes non alignées dans Visio) sont redressés. Renvoie de nouveaux points.
function _orthogonalizeStaircase(pts) {
  const n = pts.length;
  if (n < 2) return pts.map(p => ({ x: p.x, y: p.y }));
  const isV = [];
  for (let i = 0; i < n - 1; i++) {
    const dx = Math.abs(pts[i + 1].x - pts[i].x), dy = Math.abs(pts[i + 1].y - pts[i].y);
    isV.push(dy >= dx); // vertical dominant → segment vertical
  }
  const ux = [...Array(n).keys()], uy = [...Array(n).keys()];
  const find = (u, i) => { while (u[i] !== i) { u[i] = u[u[i]]; i = u[i]; } return i; };
  const uni = (u, a, b) => { u[find(u, a)] = find(u, b); };
  for (let i = 0; i < n - 1; i++) {
    if (isV[i]) uni(ux, i, i + 1);   // vertical → même X
    else        uni(uy, i, i + 1);   // horizontal → même Y
  }
  const median = arr => { const a = arr.slice().sort((x, y) => x - y); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
  const resolve = (u, coord) => {
    const cls = {};
    for (let i = 0; i < n; i++) { const r = find(u, i); (cls[r] = cls[r] || []).push(i); }
    const val = new Array(n);
    for (const r in cls) {
      const idxs = cls[r];
      // ancre : extrémité 0 (départ) prioritaire, sinon n-1 (arrivée), sinon médiane
      let v = idxs.includes(0) ? coord[0] : idxs.includes(n - 1) ? coord[n - 1] : median(idxs.map(i => coord[i]));
      for (const i of idxs) val[i] = v;
    }
    return val;
  };
  const nx = resolve(ux, pts.map(p => p.x));
  const ny = resolve(uy, pts.map(p => p.y));
  return pts.map((_, i) => ({ x: nx[i], y: ny[i] }));
}

// Reconstruction classique (fidèle Visio) — retouches demandées :
//  1) redresse les angles pas droits (orthogonalise chaque tracé Visio, ports gardés) ;
//  2) place les labels près des pointes SANS jamais poser un label là où une flèche en
//     croise une autre (architectLabels — récupéré de l'agencement auto).
// N'AGENCE PAS : les formes et les tracés restent ceux de Visio, on ne fait que nettoyer.
// Sépare les segments de flèches PARALLÈLES qui se superposent (même axe, même coord,
// plages qui se recouvrent) en VOIES distinctes → fini les 2-3 flèches empilées sur la
// même ligne (typiquement en bordure quand plusieurs flèches visent des ports alignés).
// Ne bouge que des segments intérieurs (entre userPts), jamais à travers une forme.
function _separateLanes() {
  const GAP = 16, CLOSE = 11, MIN_OVER = 26, SAFE_M = 6;
  const rects = state.shapes
    .filter(s => s.type !== 'decision')
    .map(s => ({ x: s.x - SAFE_M, y: s.y - SAFE_M, w: s.w + 2 * SAFE_M, h: s.h + 2 * SAFE_M }));
  const crossesObstacle = (isH, coord, lo, hi) => {
    const ax = isH ? lo : coord, ay = isH ? coord : lo;
    const bx = isH ? hi : coord, by = isH ? coord : hi;
    for (const r of rects) if (_segCrossesRect(ax, ay, bx, by, r)) return true;
    return false;
  };
  // On collecte TOUS les segments longs (axe-alignés). Un segment est « mobile » si ses
  // DEUX extrémités sont des userPts (on peut le décaler) ; sinon (collé à un port) il est
  // FIXE mais sert d'ancre — on pousse les mobiles pour ne pas le chevaucher.
  const segs = [];
  for (const c of state.connections) {
    const pts = c._computedOrthopts;
    if (!pts || pts.length < 2) continue;
    for (let i = 0; i <= pts.length - 2; i++) {
      const a = pts[i], b = pts[i + 1];
      const isH = Math.abs(a.y - b.y) < 1.5, isV = Math.abs(a.x - b.x) < 1.5;
      if (!isH && !isV) continue;
      const len = isH ? Math.abs(b.x - a.x) : Math.abs(b.y - a.y);
      if (len < MIN_OVER) continue;
      const movable = !!c.userPts && i >= 1 && i <= pts.length - 3;
      // Un tronc commun de fourche DOIT rester superposé : c'est une seule
      // flèche qui se divise, pas deux flèches parallèles à écarter.
      const dansTronc = c.bundleId && (
        (c.trunkFrom && i <= c.trunkFrom) ||
        (c.trunkTo   && i >= pts.length - 1 - c.trunkTo));
      if (dansTronc) continue;
      segs.push({ c, isH, movable, coord: isH ? a.y : a.x,
        lo: isH ? Math.min(a.x, b.x) : Math.min(a.y, b.y),
        hi: isH ? Math.max(a.x, b.x) : Math.max(a.y, b.y), uA: i - 1, uB: i });
    }
  }
  const used = new Array(segs.length).fill(false);
  for (let i = 0; i < segs.length; i++) {
    if (used[i]) continue;
    const bundle = [segs[i]]; used[i] = true;
    for (let j = i + 1; j < segs.length; j++) {
      if (used[j]) continue;
      const t = segs[j];
      if (t.isH !== segs[i].isH || Math.abs(t.coord - segs[i].coord) > CLOSE) continue;
      if (bundle.some(m => Math.min(m.hi, t.hi) - Math.max(m.lo, t.lo) > MIN_OVER)) { bundle.push(t); used[j] = true; }
    }
    if (new Set(bundle.map(b => b.c.id)).size < 2) continue;
    const movable = bundle.filter(s => s.movable);
    if (!movable.length) continue; // aucun segment déplaçable → on laisse
    const fixedCoords = bundle.filter(s => !s.movable).map(s => s.coord);
    const base = fixedCoords.length ? fixedCoords[0] : bundle.reduce((s, b) => s + b.coord, 0) / bundle.length;
    const assigned = fixedCoords.slice();
    const free = v => assigned.every(o => Math.abs(v - o) >= GAP - 1);
    movable.sort((a, b) => a.coord - b.coord).forEach(seg => {
      let target = null;
      for (let s = 0; s <= bundle.length + 2 && target === null; s++) {
        for (const v of (s === 0 ? [base] : [base - s * GAP, base + s * GAP])) {
          if (free(v) && !crossesObstacle(seg.isH, v, seg.lo, seg.hi)) { target = v; break; }
        }
      }
      if (target === null || Math.abs(target - seg.coord) < 0.5) { assigned.push(seg.coord); return; }
      assigned.push(target);
      const up = seg.c.userPts;
      if (seg.isH) { if (up[seg.uA]) up[seg.uA].y = target; if (up[seg.uB]) up[seg.uB].y = target; }
      else        { if (up[seg.uA]) up[seg.uA].x = target; if (up[seg.uB]) up[seg.uB].x = target; }
    });
  }
  for (const c of state.connections) {
    if (!c.userPts || !c._computedOrthopts) continue;
    const pts = c._computedOrthopts;
    const full = simplifyPath([pts[0], ...c.userPts, pts[pts.length - 1]]);
    c.userPts = full.length > 2 ? full.slice(1, -1) : null;
  }
}

// Flèches que Visio a tracées DROITES (tout droit, sans coude) entre deux formes
// légèrement DÉSALIGNÉES : notre routage orthogonal fabrique un escalier (jog) parce
// que les deux ports tombent à des X (ou Y) différents — le décalage des centres
// dépasse le seuil « ligne droite » de 4 px. On aligne alors les DEUX ports sur une
// coordonnée commune (prise dans le recouvrement des deux formes) → la règle ligne
// droite s'applique → tracé rectiligne, fidèle à Visio. Ne touche QUE les connecteurs
// que Visio a faits droits (≤2 pts, ou tous les points quasi-colinéaires sur un axe)
// et seulement si les formes se recouvrent sur l'axe perpendiculaire (sinon le coude
// est inévitable). Mesuré hard.vsdx : les verticales alignées lointaines redeviennent
// droites (ex. « Counter Sales » → « Retrait comptoir », escalier → droite).
function _straightenAlignedConnectors() {
  const shapes = state.shapes;
  const byId = {}; for (const s of shapes) byId[s.id] = s;
  const MINLEN = 120; // ne redresse que les connecteurs LONGS (le jog court est invisible)
  const MINOVL = 28;  // recouvrement min (px) des deux formes sur l'axe transverse : assez
                      // pour poser un port propre ; sinon les formes ne sont pas alignées.
  const GAP = 16;     // écart mini entre deux tracés droits parallèles (anti-empilement)
  const MARGIN = 10;  // marge autour d'une forme traversée
  const claimedV = [], claimedH = []; // {coord, lo, hi} des droites déjà posées

  // Choisit une coordonnée dans [lo,hi] hors des intervalles `blocked` (formes tierces
  // traversées + droites déjà posées). Préfère le point voulu ; sinon le plus grand
  // trou libre. Renvoie null si aucune voie droite ne passe → on garde le routage.
  const pickFree = (lo, hi, blocked, want) => {
    if (hi - lo < 2) return null;
    const bl = blocked.filter(z => z[1] > lo && z[0] < hi)
      .map(z => [Math.max(lo, z[0]), Math.min(hi, z[1])]).sort((p, q) => p[0] - q[0]);
    const free = []; let cur = lo;
    for (const [z0, z1] of bl) { if (z0 > cur) free.push([cur, z0]); cur = Math.max(cur, z1); }
    if (cur < hi) free.push([cur, hi]);
    let best = null;
    for (const f of free) {
      if (f[1] - f[0] < 2) continue;
      if (want >= f[0] && want <= f[1]) return want;
      if (!best || (f[1] - f[0]) > (best[1] - best[0])) best = f;
    }
    return best ? (best[0] + best[1]) / 2 : null;
  };

  for (const c of state.connections) {
    const a = byId[c.fromId], b = byId[c.toId];
    if (!a || !b) continue;
    const acx = a.x + a.w / 2, acy = a.y + a.h / 2, bcx = b.x + b.w / 2, bcy = b.y + b.h / 2;
    const dx = Math.abs(acx - bcx), dy = Math.abs(acy - bcy);
    // On redresse même les connecteurs à coudes Visio SI les deux formes sont vraiment
    // alignées (recouvrement ≥ OVLF) ET qu'une voie droite libre existe (garde-fous
    // formes tierces + anti-empilement plus bas). Cas typique : deux flèches
    // bidirectionnelles entre deux formes empilées que Visio décale en escalier et qui
    // finissent par se croiser → deux voies droites parallèles distinctes.
    if (dy >= dx) {                                 // dominante VERTICALE
      if (dy < MINLEN) continue;                    // trop court → jog invisible, on laisse
      const lo = Math.max(a.x, b.x), hi = Math.min(a.x + a.w, b.x + b.w);
      if (hi - lo < MINOVL) continue;                   // pas vraiment alignées → coude toléré
      const segLo = acy < bcy ? a.y + a.h : b.y + b.h;   // segment entre les deux formes
      const segHi = acy < bcy ? b.y : a.y;
      const blocked = [];
      // formes tierces que la droite traverserait → NE PAS passer au travers (bug carto)
      for (const s of shapes) { if (s === a || s === b) continue;
        if (s.y < segHi && s.y + s.h > segLo) blocked.push([s.x - MARGIN, s.x + s.w + MARGIN]); }
      // droites déjà posées qui chevauchent en Y → voies distinctes (anti-empilement)
      for (const cl of claimedV) if (cl.lo < segHi && cl.hi > segLo) blocked.push([cl.coord - GAP, cl.coord + GAP]);
      const commonX = pickFree(lo, hi, blocked, (lo + hi) / 2);
      if (commonX == null) continue;                // aucune voie droite libre → on garde le routage
      c.fromPortDir = acy < bcy ? 'bottom' : 'top';
      c.toPortDir   = acy < bcy ? 'top' : 'bottom';
      c.fromPortT = Math.min(0.98, Math.max(0.02, (commonX - a.x) / a.w));
      c.toPortT   = Math.min(0.98, Math.max(0.02, (commonX - b.x) / b.w));
      c.userPts = null;
      claimedV.push({ coord: commonX, lo: segLo, hi: segHi });
    } else {                                        // dominante HORIZONTALE
      if (dx < MINLEN) continue;
      const lo = Math.max(a.y, b.y), hi = Math.min(a.y + a.h, b.y + b.h);
      if (hi - lo < MINOVL) continue;
      const segLo = acx < bcx ? a.x + a.w : b.x + b.w;
      const segHi = acx < bcx ? b.x : a.x;
      const blocked = [];
      for (const s of shapes) { if (s === a || s === b) continue;
        if (s.x < segHi && s.x + s.w > segLo) blocked.push([s.y - MARGIN, s.y + s.h + MARGIN]); }
      for (const cl of claimedH) if (cl.lo < segHi && cl.hi > segLo) blocked.push([cl.coord - GAP, cl.coord + GAP]);
      const commonY = pickFree(lo, hi, blocked, (lo + hi) / 2);
      if (commonY == null) continue;
      c.fromPortDir = acx < bcx ? 'right' : 'left';
      c.toPortDir   = acx < bcx ? 'left' : 'right';
      c.fromPortT = Math.min(0.98, Math.max(0.02, (commonY - a.y) / a.h));
      c.toPortT   = Math.min(0.98, Math.max(0.02, (commonY - b.y) / b.h));
      c.userPts = null;
      claimedH.push({ coord: commonY, lo: segLo, hi: segHi });
    }
  }
}

function _reconstructClassicPolish() {
  for (const c of state.connections) {
    const pts = c._computedOrthopts;
    if (!pts || pts.length < 3) continue; // pas de coude → rien à redresser
    const ortho = _orthogonalizeStaircase(pts);
    const mids = ortho.slice(1, -1); // on jette les extrémités : render remet les vrais ports
    c.userPts = mids.length ? mids : c.userPts;
  }
  render();                 // recalcule _computedOrthopts avec angles droits
  _separateLanes();         // sépare les flèches parallèles superposées en voies distinctes
  _realignBundles();        // …sauf les troncs de fourche, qu'on remet en coïncidence
  render();
  // Les tracés viennent de bouger : les losanges du flux se recalent dessus.
  // Deux passes — déplacer un losange déplace ses ports, donc ses flèches.
  for (let i = 0; i < 2; i++) { if (!_alignDiamondsOnFlow()) break; render(); }
  architectLabels(false);   // labels près des pointes, jamais sur une autre flèche
  if (typeof _syncLabelSlider === 'function') _syncLabelSlider();
}

/* ══════════════════════════════════════════════════
   PLACEMENT MANUEL DES LOSANGES (contribution utilisateur à l'import VSDX)
   Après reconstruction, chaque losange décoratif est PRÉ-placé sur sa flèche.
   On propose à l'utilisateur d'ajuster finement chaque losange, un par un, dans
   une fenêtre zoomée (le « cadre »). La position validée devient définitive.
   ══════════════════════════════════════════════════ */
function _startDiamondPlacement(onDone) {
  const done = () => { try { onDone && onDone(); } catch (e) { console.error(e); } };
  let diamonds;
  try {
    const connected = new Set();
    for (const c of state.connections) { connected.add(c.fromId); connected.add(c.toId); }
    diamonds = state.shapes.filter(s => s.type === 'decision' && !connected.has(s.id));
  } catch (e) { console.error(e); return done(); }
  if (!diamonds.length) return done();

  const NS = 'http://www.w3.org/2000/svg';
  const SVGW = 560, SVGH = 400;
  const WINW = 640, WINH = WINW * SVGH / SVGW; // fenêtre monde (même ratio que le cadre)
  let idx = 0;

  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.id = 'diamond-place-overlay';
  const sBtn = 'padding:9px 15px;border-radius:9px;border:1px solid var(--green-border);background:rgba(77,184,104,0.08);color:var(--text-muted);font-size:12.5px;font-weight:600;cursor:pointer;font-family:inherit';
  const pBtn = 'padding:9px 17px;border-radius:9px;border:1px solid var(--green-dark);background:linear-gradient(135deg,var(--green) 0%,var(--green-dark) 100%);color:#fff;font-size:12.5px;font-weight:700;cursor:pointer;font-family:inherit';
  overlay.innerHTML = `
    <div class="modal-card" style="max-width:${SVGW + 44}px">
      <div class="modal-header">
        <h2><i class="fa-solid fa-gem" style="color:var(--green);margin-right:8px"></i>${_L('editor.dp_title')}</h2>
        <span id="dp-progress" style="font-size:12px;color:var(--green-lt);font-weight:700"></span>
      </div>
      <div class="modal-body" style="padding:14px 18px 12px">
        <p class="modal-hint" style="margin:0 0 11px">${_L('editor.dp_hint')}</p>
        <div style="border:1px solid var(--border);border-radius:12px;overflow:hidden;background:#F3F5F2;background-image:radial-gradient(circle,rgba(0,0,0,0.07) 1px,transparent 1px);background-size:20px 20px">
          <svg id="dp-frame" width="${SVGW}" height="${SVGH}" style="display:block;touch-action:none"></svg>
        </div>
      </div>
      <div class="modal-footer" style="justify-content:space-between;align-items:center;gap:10px">
        <button id="dp-skip" style="${sBtn}">${_L('editor.dp_keep_all')}</button>
        <div style="display:flex;gap:8px">
          <button id="dp-prev" style="${sBtn}">${_L('editor.dp_prev')}</button>
          <button id="dp-valid" style="${pBtn}">${_L('editor.dp_next')}</button>
        </div>
      </div>
    </div>`;
  document.body.appendChild(overlay);

  const svg  = overlay.querySelector('#dp-frame');
  const prog = overlay.querySelector('#dp-progress');
  const prevBtn = overlay.querySelector('#dp-prev');
  const validBtn = overlay.querySelector('#dp-valid');

  const _toWorld = evt => {
    const pt = svg.createSVGPoint(); pt.x = evt.clientX; pt.y = evt.clientY;
    const w = pt.matrixTransform(svg.getScreenCTM().inverse());
    return { x: w.x, y: w.y };
  };

  function shapeNode(s, isCurrent) {
    const g = document.createElementNS(NS, 'g');
    let el;
    if (s.type === 'decision') {
      el = document.createElementNS(NS, 'path');
      el.setAttribute('d', roundedDiamond(s.x, s.y, s.w, s.h, 12));
    } else if (s.type === 'start-end') {
      el = document.createElementNS(NS, 'ellipse');
      el.setAttribute('cx', s.x + s.w / 2); el.setAttribute('cy', s.y + s.h / 2);
      el.setAttribute('rx', s.w / 2); el.setAttribute('ry', s.h / 2);
    } else {
      el = document.createElementNS(NS, 'rect');
      el.setAttribute('x', s.x); el.setAttribute('y', s.y);
      el.setAttribute('width', s.w); el.setAttribute('height', s.h);
      el.setAttribute('rx', 14); el.setAttribute('ry', 14);
    }
    el.setAttribute('fill', s.color || '#94a3b8');
    if (isCurrent) {
      el.setAttribute('stroke', '#22c55e'); el.setAttribute('stroke-width', '3.5');
      el.setAttribute('style', 'filter:drop-shadow(0 3px 7px rgba(0,0,0,0.4))');
      g.style.cursor = 'grab';
    } else { el.setAttribute('opacity', '0.96'); }
    g.appendChild(el);
    const label = (s.label || '').trim();
    if (label && !isCurrent) {
      const t = document.createElementNS(NS, 'text');
      t.setAttribute('x', s.x + s.w / 2); t.setAttribute('y', s.y + s.h / 2);
      t.setAttribute('text-anchor', 'middle'); t.setAttribute('dominant-baseline', 'central');
      t.setAttribute('font-size', '11'); t.setAttribute('font-weight', '700');
      t.setAttribute('fill', s.textColor || '#fff'); t.setAttribute('pointer-events', 'none');
      t.textContent = label.length > 18 ? label.slice(0, 17) + '…' : label;
      g.appendChild(t);
    }
    return g;
  }

  // Étiquette de flèche affichée dans le cadre, GLISSABLE (met à jour c.labelOffset) →
  // l'utilisateur ajuste losange ET labels l'un par rapport à l'autre. La flèche associée
  // au losange (`_seatConnId`) est mise en avant (fond ambré).
  function labelNode(c, vx, vy, emphasized) {
    const pts = c._computedOrthopts; if (!pts || pts.length < 2) return null;
    const has = c.labelOffset && typeof c.labelOffset.x === 'number';
    const pos = has ? { x: c.labelOffset.x, y: c.labelOffset.y } : (() => { const p = _pointAlongPath(pts, 0.5); return { x: p.x, y: p.y }; })();
    if (pos.x < vx - 30 || pos.x > vx + WINW + 30 || pos.y < vy - 30 || pos.y > vy + WINH + 30) return null;
    const lines = (c.label || '').split('\n');
    // ⚠️ Mesurée, comme l'étiquette du canevas : une largeur de texte ne
    // s'estime pas au nombre de caractères.
    const lw = Math.max(20, Math.ceil(Math.max(...lines.map(l => mesurerTexte(l, POLICE_PLACEMENT)))) + 12), lh = 12 * lines.length + 6;
    const g = document.createElementNS(NS, 'g'); g.style.cursor = 'grab';
    g.setAttribute('transform', `translate(${pos.x},${pos.y})`);
    const rect = document.createElementNS(NS, 'rect');
    rect.setAttribute('x', -lw / 2); rect.setAttribute('y', -lh / 2); rect.setAttribute('width', lw); rect.setAttribute('height', lh); rect.setAttribute('rx', 4);
    rect.setAttribute('fill', emphasized ? '#fff4cf' : 'rgba(255,255,255,0.86)');
    rect.setAttribute('stroke', emphasized ? '#e0a500' : (c.color || '#c8c8c8'));
    rect.setAttribute('stroke-width', emphasized ? 1.4 : 0.8);
    g.appendChild(rect);
    lines.forEach((ln, i) => { const t = document.createElementNS(NS, 'text');
      t.setAttribute('x', 0); t.setAttribute('y', -lh / 2 + 11 + i * 12);
      t.setAttribute('text-anchor', 'middle'); t.setAttribute('font-size', '9.5'); t.setAttribute('font-weight', emphasized ? 700 : 600);
      t.setAttribute('fill', emphasized ? '#6b4f00' : '#333'); t.setAttribute('pointer-events', 'none'); t.textContent = ln; g.appendChild(t); });
    let ox = 0, oy = 0;
    const move = e => { const w = _toWorld(e); const nx = w.x - ox, ny = w.y - oy;
      g.setAttribute('transform', `translate(${nx},${ny})`); c.labelOffset = { x: nx, y: ny, a: (c.labelOffset && c.labelOffset.a) || 0 }; };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); g.style.cursor = 'grab'; };
    g.addEventListener('pointerdown', e => { e.preventDefault(); e.stopPropagation();
      const w = _toWorld(e); const cur = has ? c.labelOffset : pos; ox = w.x - cur.x; oy = w.y - cur.y;
      g.style.cursor = 'grabbing'; window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); });
    return g;
  }

  function renderFrame() {
    const D = diamonds[idx];
    const cx = D.x + D.w / 2, cy = D.y + D.h / 2;
    const vx = cx - WINW / 2, vy = cy - WINH / 2;
    const seatId = D._seatConnId;
    svg.setAttribute('viewBox', `${vx} ${vy} ${WINW} ${WINH}`);
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const visible = [];
    for (const c of state.connections) {
      const p = c._computedOrthopts; if (!p || p.length < 2) continue;
      if (!p.some(q => q.x > vx - 140 && q.x < vx + WINW + 140 && q.y > vy - 140 && q.y < vy + WINH + 140)) continue;
      visible.push(c);
    }
    // flèche associée au losange EN SURBRILLANCE (halo ambré dessous) — aide visuelle.
    const seat = seatId != null ? visible.find(c => c.id === seatId) : null;
    if (seat) {
      const halo = document.createElementNS(NS, 'polyline');
      halo.setAttribute('points', seat._computedOrthopts.map(q => `${q.x},${q.y}`).join(' '));
      halo.setAttribute('fill', 'none'); halo.setAttribute('stroke', '#f4c430'); halo.setAttribute('stroke-width', '9');
      halo.setAttribute('stroke-linejoin', 'round'); halo.setAttribute('stroke-linecap', 'round'); halo.setAttribute('opacity', '0.55');
      svg.appendChild(halo);
    }
    for (const c of visible) {
      const p = c._computedOrthopts, hi = seat && c.id === seat.id;
      const poly = document.createElementNS(NS, 'polyline');
      poly.setAttribute('points', p.map(q => `${q.x},${q.y}`).join(' '));
      poly.setAttribute('fill', 'none'); poly.setAttribute('stroke', c.color || '#8a8f8a');
      poly.setAttribute('stroke-width', hi ? 3 : 2.2); poly.setAttribute('stroke-linejoin', 'round');
      poly.setAttribute('opacity', hi ? 1 : 0.8);
      svg.appendChild(poly);
    }
    // formes voisines (les autres losanges pré-placés servent aussi de repère)
    for (const s of state.shapes) {
      if (s === D) continue;
      if (s.x + s.w < vx - 60 || s.x > vx + WINW + 60 || s.y + s.h < vy - 60 || s.y > vy + WINH + 60) continue;
      svg.appendChild(shapeNode(s, false));
    }
    // étiquettes glissables (l'associée en avant)
    for (const c of visible) { if (!(c.label || '').trim()) continue;
      const ln = labelNode(c, vx, vy, seat && c.id === seat.id); if (ln) svg.appendChild(ln); }
    // losange courant (dessiné en dernier, au-dessus)
    const g = shapeNode(D, true);
    svg.appendChild(g);
    _bindDrag(D, g);
    prog.textContent = _L('editor.dp_progress', idx + 1, diamonds.length);
    prevBtn.style.opacity = idx === 0 ? '0.4' : '1';
    prevBtn.style.pointerEvents = idx === 0 ? 'none' : 'auto';
    validBtn.textContent = idx === diamonds.length - 1 ? _L('editor.dp_finish') : _L('editor.dp_next');
  }

  function _bindDrag(D, g) {
    // move/up écoutés sur window (pas sur g) : le losange est petit, le pointeur en
    // sort vite pendant le glissé → il faut capturer les mouvements globalement.
    let offX = 0, offY = 0;
    const move = e => {
      const w = _toWorld(e);
      let ncx = w.x - offX, ncy = w.y - offY;
      const vb = svg.viewBox.baseVal;
      ncx = Math.max(vb.x + D.w / 2, Math.min(vb.x + vb.width - D.w / 2, ncx));
      ncy = Math.max(vb.y + D.h / 2, Math.min(vb.y + vb.height - D.h / 2, ncy));
      D.x = ncx - D.w / 2; D.y = ncy - D.h / 2;
      g.firstChild.setAttribute('d', roundedDiamond(D.x, D.y, D.w, D.h, 12));
    };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); g.style.cursor = 'grab'; };
    g.addEventListener('pointerdown', e => {
      e.preventDefault();
      const w = _toWorld(e);
      offX = w.x - (D.x + D.w / 2); offY = w.y - (D.y + D.h / 2);
      g.style.cursor = 'grabbing';
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    });
  }

  // Un losange validé ici doit être BRANCHÉ sur sa flèche, exactement comme ceux
  // que l'import a déjà insérés. Sans ça, deux régimes cohabitent — connecté
  // pour les uns, simple décor posé par-dessus pour les autres — et les liens
  // métier diffèrent selon qui a placé le losange.
  const brancher = (D) => {
    if (!D) return;
    try { if (_snapDiamondToArrow(D)) render(); } catch (e) { console.error(e); }
  };
  const brancherTous = () => { for (const D of diamonds) brancher(D); };

  const finish = () => { brancherTous(); overlay.remove(); done(); };
  validBtn.addEventListener('click', () => {
    brancher(diamonds[idx]);
    if (idx >= diamonds.length - 1) finish(); else { idx++; renderFrame(); }
  });
  prevBtn.addEventListener('click', () => { if (idx > 0) { idx--; renderFrame(); } });
  overlay.querySelector('#dp-skip').addEventListener('click', finish); // accepte le pré-placement du reste

  renderFrame();
}

// Point à la fraction t (0..1 arc-length) le long d'un tracé + angle du segment local
// (0 = horizontal, -90 = vertical) pour orienter le label parallèlement à la flèche.
function _pointAlongPath(pts, t) {
  const seg = []; let total = 0;
  for (let i = 0; i < pts.length - 1; i++) { const l = Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y); seg.push(l); total += l; }
  if (total <= 0) return { x: pts[0].x, y: pts[0].y, a: 0 };
  const target = Math.max(0, Math.min(1, t)) * total;
  let acc = 0;
  for (let i = 0; i < seg.length; i++) {
    if (acc + seg[i] >= target || i === seg.length - 1) {
      const a = pts[i], b = pts[i + 1], f = seg[i] > 0 ? (target - acc) / seg[i] : 0;
      const isH = Math.abs(b.y - a.y) < Math.abs(b.x - a.x);
      return { x: a.x + f * (b.x - a.x), y: a.y + f * (b.y - a.y), a: isH ? 0 : -90 };
    }
    acc += seg[i];
  }
  const last = pts[pts.length - 1]; return { x: last.x, y: last.y, a: 0 };
}

// Projette un point sur une polyligne : renvoie {dist, frac} (frac = position 0..1 en
// arc-length du point projeté le plus proche).
function _projectOnPolyline(cx, cy, pts) {
  let total = 0; const cum = [0];
  for (let i = 0; i < pts.length - 1; i++) { total += Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y); cum.push(total); }
  let best = { dist: Infinity, frac: 0 };
  for (let i = 0; i < pts.length - 1; i++) {
    const ax = pts[i].x, ay = pts[i].y, bx = pts[i + 1].x, by = pts[i + 1].y;
    const abx = bx - ax, aby = by - ay, l2 = abx * abx + aby * aby;
    if (l2 < 1e-6) continue;
    const t = Math.max(0, Math.min(1, ((cx - ax) * abx + (cy - ay) * aby) / l2));
    const px = ax + t * abx, py = ay + t * aby, d = Math.hypot(cx - px, cy - py);
    if (d < best.dist) best = { dist: d, x: px, y: py, seg: i, frac: total > 0 ? (cum[i] + t * Math.sqrt(l2)) / total : 0 };
  }
  return best;
}

// Repose les losanges DÉCORATIFS (décision sans connexion) sur LEUR flèche. En
// reconstruction classique les losanges Visio sont posés « sur » une flèche ; quand on
// redresse les angles ou qu'on rejette un tracé en détour, la flèche bouge mais le
// losange reste → décalé. On l'associe au connecteur dont le tracé Visio d'ORIGINE
// (customPath) passe le plus près, puis on le repose sur le tracé FINAL de ce connecteur
// à la même position fractionnaire. Repli : laissé en place si loin de tout connecteur.
function _seatDecorativeDiamonds() {
  const connected = new Set();
  const byId = {};
  for (const c of state.connections) { connected.add(c.fromId); connected.add(c.toId); }
  for (const s of state.shapes) byId[s.id] = s;
  const origPoly = c => {
    if (c.customPath && c.customPath.length >= 2) return c.customPath;
    const a = byId[c.fromId], b = byId[c.toId];
    return (a && b) ? [{ x: a.x + a.w / 2, y: a.y + a.h / 2 }, { x: b.x + b.w / 2, y: b.y + b.h / 2 }] : null;
  };
  const parId = {}; for (const c of state.connections) parId[c.id] = c;
  for (const D of state.shapes) {
    if (D.type !== 'decision' || connected.has(D.id)) continue;
    const cx = D.x + D.w / 2, cy = D.y + D.h / 2;

    // L'import rattache le losange par la COULEUR de trait Visio (les flèches
    // d'une même décision partagent la couleur du losange) : bien plus sûr que
    // « la plus proche », qui se trompe dès que deux tracés se frôlent.
    let best = D.seatConnId ? parId[D.seatConnId] : null;
    let bestFrac = D.seatFrac != null ? D.seatFrac : 0;
    if (!best) {
      let bestDist = Infinity;
      for (const c of state.connections) {
        const poly = origPoly(c); if (!poly) continue;
        const pr = _projectOnPolyline(cx, cy, poly);
        if (pr.dist < bestDist) { bestDist = pr.dist; best = c; bestFrac = pr.frac; }
      }
      if (!best || bestDist > 60) { delete D._seatConnId; continue; }
    }
    D._seatConnId = best.id;                          // flèche associée (surbrillance pop-up placement)
    const pts = best._computedOrthopts;
    if (!pts || pts.length < 2) continue;
    // Même fraction sur le tracé FINAL, puis projection : la fraction seule
    // laissait le losange à côté du trait dès que le tracé avait été retouché.
    const p = _pointAlongPath(pts, bestFrac);
    const pr = _projectOnPolyline(p.x, p.y, pts);
    const px = pr.x != null ? pr.x : p.x, py = pr.y != null ? pr.y : p.y;
    D.x = Math.round(px - D.w / 2); D.y = Math.round(py - D.h / 2);
  }
}

// Losange lâché tout près d'une flèche : on le pose PILE dessus, centré sur le
// trait. Viser le milieu d'un trait de 2 px à la souris est pénible ; à moins de
// SNAP_LOSANGE px, on considère que c'est l'intention.
const SNAP_LOSANGE = 14;
function _snapDiamondToArrow(D) {
  if (!D || D.type !== 'decision') return false;
  for (const c of state.connections)
    if (c.fromId === D.id || c.toId === D.id) return false;   // déjà dans le flux
  const cx = D.x + D.w / 2, cy = D.y + D.h / 2;
  let best = null, bestDist = Infinity, bestPr = null;
  for (const c of state.connections) {
    const pts = c._computedOrthopts;
    if (!pts || pts.length < 2) continue;
    const pr = _projectOnPolyline(cx, cy, pts);
    if (pr.dist < bestDist) { bestDist = pr.dist; best = c; bestPr = pr; }
  }
  if (!best || bestDist > SNAP_LOSANGE || bestPr.x == null) return false;
  return _insertDiamondOnArrow(D, best, bestPr);
}

// Coupe la flèche sur le losange : A → losange → B. Même résultat qu'à l'import,
// pour qu'un losange posé à la main ne reste pas un décor par-dessus une flèche
// (les liens métier suivent le flux, pas ce qui est dessiné au-dessus).
function _insertDiamondOnArrow(D, c, pr) {
  const pts = c._computedOrthopts;
  if (!pts || pts.length < 2 || pr.seg == null) return false;
  const coupe = { x: Math.round(pr.x), y: Math.round(pr.y) };
  const avant = pts.slice(1, pr.seg + 1).map(p => ({ x: p.x, y: p.y }));
  const apres = pts.slice(pr.seg + 1, pts.length - 1).map(p => ({ x: p.x, y: p.y }));
  const dirVers = (a, b) => Math.abs(b.x - a.x) >= Math.abs(b.y - a.y)
    ? (b.x >= a.x ? 'right' : 'left') : (b.y >= a.y ? 'bottom' : 'top');

  const versPrec = avant.length ? avant[avant.length - 1] : pts[0];
  const versSuiv = apres.length ? apres[0] : pts[pts.length - 1];

  const branche = {
    id: state.nextId++, fromId: D.id, toId: c.toId,
    fromPortDir: dirVers(coupe, versSuiv),
    toPortDir: c.toPortDir, toPortT: c.toPortT,
    color: c.color, label: c.label, style: c.style, routing: 'orthogonal',
    userPts: apres.length ? apres : null,
  };

  c.toId = D.id;
  c.toPortDir = dirVers(coupe, versPrec);
  delete c.toPortT;
  c.userPts = avant.length ? avant : null;
  c.label = '';
  delete c.customPath;
  delete c.labelOffset;

  state.connections.push(branche);
  D.x = Math.round(coupe.x - D.w / 2);
  D.y = Math.round(coupe.y - D.h / 2);
  delete D.seatConnId; delete D.seatFrac; delete D._seatConnId;
  return true;
}

// Recentre un losange DU FLUX sur ses flèches. Le polish redresse les angles et
// sépare les voies APRÈS l'insertion : le losange, lui, ne bougeait plus (seuls
// les décoratifs sont reposés), et se retrouvait à côté de son propre trait.
//
// Principe : chaque flèche qui touche le losange arrive par un segment droit.
// Un segment vertical impose le X du losange, un segment horizontal impose son Y.
function _alignDiamondsOnFlow() {
  let bouges = 0;
  for (const D of state.shapes) {
    if (D.type !== 'decision') continue;
    const liees = state.connections.filter(c => c.fromId === D.id || c.toId === D.id);
    if (!liees.length) continue;
    const cx = D.x + D.w / 2, cy = D.y + D.h / 2;

    const xs = [], ys = [];
    for (const c of liees) {
      const pts = c._computedOrthopts;
      if (!pts || pts.length < 2) continue;
      const voisin = c.toId === D.id ? pts[pts.length - 2] : pts[1];
      if (!voisin) continue;
      if (Math.abs(voisin.x - cx) <= Math.abs(voisin.y - cy)) xs.push(voisin.x);
      else ys.push(voisin.y);
    }
    const median = (t) => {
      if (!t.length) return null;
      const v = [...t].sort((a, b) => a - b);
      return v[Math.floor(v.length / 2)];
    };
    const nx = median(xs), ny = median(ys);
    const px = nx == null ? cx : nx, py = ny == null ? cy : ny;
    if (Math.abs(px - cx) < 0.5 && Math.abs(py - cy) < 0.5) continue;
    D.x = Math.round(px - D.w / 2);
    D.y = Math.round(py - D.h / 2);
    bouges++;
  }
  return bouges;
}

// Tronc commun d'une fourche : l'import aligne les premiers sommets des flèches
// qui partent ensemble (bundleMultiLinks), mais le polish les sépare ensuite en
// voies distinctes — d'où les deux traits presque superposés au départ des
// losanges. On remet les points du tronc en coïncidence après retouche.
function _realignBundles() {
  const paquets = {};
  for (const c of state.connections) {
    if (!c.bundleId || !c.userPts) continue;
    (paquets[c.bundleId] = paquets[c.bundleId] || []).push(c);
  }
  let recolles = 0;
  for (const membres of Object.values(paquets)) {
    if (membres.length < 2) continue;
    const debut = membres[0].bundleId.startsWith('f');
    const profondeur = Math.min(...membres.map(c =>
      (debut ? (c.trunkFrom || 0) : (c.trunkTo || 0))));
    if (profondeur < 1) continue;
    const ref = membres[0].userPts;
    for (const c of membres.slice(1)) {
      for (let i = 0; i < profondeur && i < ref.length && i < c.userPts.length; i++) {
        const src = debut ? ref[i] : ref[ref.length - 1 - i];
        const dst = debut ? c.userPts[i] : c.userPts[c.userPts.length - 1 - i];
        if (!src || !dst) continue;
        if (Math.abs(dst.x - src.x) > 0.01 || Math.abs(dst.y - src.y) > 0.01) recolles++;
        dst.x = src.x; dst.y = src.y;
      }
    }
  }
  return recolles;
}

// Curseur global des labels : place TOUS les labels à la même position relative le long
// de LEUR flèche. t = 0 → vers l'origine (source), t = 1 → vers la pointe. Une marge par
// flèche empêche le label de se poser sur les formes d'extrémité. Remplace l'ancien
// « agencement auto » : un seul réglage, en direct.
function setLabelsAlongArrows(t) {
  state._labelPos = t;
  for (const c of state.connections) {
    if (!(c.label || '').trim()) continue;
    const pts = c._computedOrthopts;
    if (!pts || pts.length < 2) { delete c.labelOffset; continue; }
    let total = 0;
    for (let i = 0; i < pts.length - 1; i++) total += Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y);
    const lines = (c.label || '').split('\n');
    // ⚠️ Mesurée : sous-estimée, la marge menagée aux deux bouts est trop
    // courte et l'étiquette peut glisser sur la forme d'extrémité.
    const lw = Math.max(24, Math.ceil(Math.max(...lines.map(l => mesurerTexte(l, POLICE_ETIQUETTE)))) + 10);
    const marginFrac = total > 0 ? Math.min(0.42, (lw / 2 + 16) / total) : 0.42;
    const tEff = marginFrac + t * (1 - 2 * marginFrac); // t=0 → origine dégagée, t=1 → pointe dégagée
    const p = _pointAlongPath(pts, tEff);
    c.labelOffset = { x: p.x, y: p.y, a: p.a };
  }
  renderConnections();
}

// Aligne la valeur du curseur sur state._labelPos (après import/chargement).
function _syncLabelSlider() {
  const s = document.getElementById('label-pos-slider');
  if (s && state._labelPos != null) s.value = Math.round(state._labelPos * 100);
}

function _labelOnSeg(conn, seg) {
  if (!(conn.label || '').trim() || !conn.labelOffset) return false;
  const { pa, pb } = seg;
  const { x, y } = conn.labelOffset;
  return x >= Math.min(pa.x, pb.x) - 35 && x <= Math.max(pa.x, pb.x) + 35 &&
         y >= Math.min(pa.y, pb.y) - 35 && y <= Math.max(pa.y, pb.y) + 35;
}

// Choisit la direction du détour (-1 = haut/gauche, +1 = bas/droite) en fonction
// de l'espace disponible (moins de formes = meilleur côté).
function _chooseDetourDir(isH, segPos, os, oe, offset) {
  const PAD = 8;
  function countHits(sign) {
    let n = 0;
    const d = sign * offset;
    if (isH) {
      const yMin = Math.min(segPos, segPos + d) - PAD;
      const yMax = Math.max(segPos, segPos + d) + PAD;
      for (const s of state.shapes) {
        if (s.x < oe + PAD && s.x + s.w > os - PAD && s.y < yMax && s.y + s.h > yMin) n++;
      }
    } else {
      const xMin = Math.min(segPos, segPos + d) - PAD;
      const xMax = Math.max(segPos, segPos + d) + PAD;
      for (const s of state.shapes) {
        if (s.y < oe + PAD && s.y + s.h > os - PAD && s.x < xMax && s.x + s.w > xMin) n++;
      }
    }
    return n;
  }
  return countHits(-1) <= countHits(+1) ? -1 : +1;
}

/* ══════════════════════════════════════════════════
   CRÉATION PLURIELLE — ajout de N formes par bande
   ══════════════════════════════════════════════════ */

let _bulkPanelHovered = false;

function _showBulkPanel(shapeType, shapeSubtype, wrap, anchorBtn) {
  document.getElementById('_bulk-side-panel')?.remove();
  const dropdown = wrap.querySelector('.shape-sub-dropdown');
  if (!dropdown) return;
  const dropRect = dropdown.getBoundingClientRect();
  const btnRect  = anchorBtn.getBoundingClientRect();

  const previewClassMap = { process: 'normal', special: 'special', 'start-end': 'renvoi', decision: 'decision' };
  const subtypeClass    = shapeSubtype === 'external' ? 'external' : shapeSubtype === 'extco' ? 'extco' : (previewClassMap[shapeType] || 'normal');
  const shapeName = _L(shapeSubtype === 'external' ? 'editor.shape_ext_activity'
                     : shapeSubtype === 'extco'    ? 'editor.shape_extco'
                     : (SHAPE_DEFAULTS[shapeType] || {}).labelKey || shapeType);

  const panel = document.createElement('div');
  panel.id = '_bulk-side-panel';
  // Align top with the hovered button, flush against the dropdown (no gap)
  panel.style.cssText = [
    `position:fixed;top:${btnRect.top}px;left:${dropRect.right + 1}px`,
    'background:#1A231D;border:1px solid rgba(77,184,104,0.22)',
    'border-radius:14px;padding:6px;min-width:160px',
    'box-shadow:0 8px 24px rgba(0,0,0,0.5);z-index:500',
  ].join(';');

  panel.innerHTML = `
    <div style="padding:6px 10px 8px;font-size:10px;color:#567460;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;display:flex;align-items:center;gap:6px">
      <span class="shape-sub-preview shape-sub-preview--${subtypeClass}"></span>${shapeName}
    </div>
    <div style="height:1px;background:rgba(77,184,104,0.12);margin:0 4px 4px"></div>
    <button id="_bulk-open-modal" style="display:flex;align-items:center;gap:8px;width:100%;padding:7px 10px;border-radius:9px;border:1px solid transparent;background:transparent;color:rgba(214,237,217,0.85);cursor:pointer;font-size:11px;font-family:inherit;white-space:nowrap;text-align:left;transition:background 0.15s,border-color 0.15s,color 0.15s">
      <i class="fa-solid fa-layer-group" style="font-size:12px;color:#4DB868;flex-shrink:0"></i>
      <span>Création plurielle</span>
    </button>`;

  document.body.appendChild(panel);

  const openBtn = panel.querySelector('#_bulk-open-modal');
  openBtn.addEventListener('mouseenter', () => {
    openBtn.style.background = 'rgba(77,184,104,0.15)';
    openBtn.style.borderColor = 'rgba(77,184,104,0.22)';
    openBtn.style.color = '#6DD98A';
  });
  openBtn.addEventListener('mouseleave', () => {
    openBtn.style.background = 'transparent';
    openBtn.style.borderColor = 'transparent';
    openBtn.style.color = 'rgba(214,237,217,0.85)';
  });

  openBtn.addEventListener('click', () => {
    panel.remove();
    _bulkPanelHovered = false;
    wrap.classList.remove('open');
    _openBulkModal(shapeType, shapeSubtype, shapeName, subtypeClass);
  });

  panel.addEventListener('mouseenter', () => { _bulkPanelHovered = true; });
  panel.addEventListener('mouseleave', e => {
    _bulkPanelHovered = false;
    const to = e.relatedTarget;
    if (to && wrap.contains(to)) return;
    panel.remove();
    setTimeout(() => wrap.classList.remove('open'), 180);
  });
}

function _openBulkModal(shapeType, shapeSubtype, shapeName, previewClass) {
  document.getElementById('_bulk-modal')?.remove();

  // Inject custom scrollbar styles once
  if (!document.getElementById('_bulk-modal-styles')) {
    const st = document.createElement('style');
    st.id = '_bulk-modal-styles';
    st.textContent = `
      ._bulk-band-list::-webkit-scrollbar { width: 3px; }
      ._bulk-band-list::-webkit-scrollbar-track { background: transparent; }
      ._bulk-band-list::-webkit-scrollbar-thumb { background: rgba(77,184,104,0.3); border-radius: 3px; }
      ._bulk-band-list::-webkit-scrollbar-thumb:hover { background: rgba(77,184,104,0.55); }
      ._bs-btn { display:flex;align-items:center;justify-content:center;width:30px;height:30px;border:none;background:transparent;color:#4DB868;font-size:18px;cursor:pointer;font-family:inherit;line-height:1;transition:background 0.12s,color 0.12s;border-radius:6px;flex-shrink:0; }
      ._bs-btn:hover { background:rgba(77,184,104,0.15);color:#6DD98A; }
    `;
    document.head.appendChild(st);
  }

  const activeBands = state.bands.filter(b => !b.deleted);
  if (activeBands.length === 0) { showToast(_L('editor.toast.no_bands')); return; }

  const bandRows = activeBands.map(band => {
    const realIdx = state.bands.indexOf(band);
    return `<div style="display:flex;align-items:center;gap:10px;padding:10px 2px;border-bottom:1px solid rgba(77,184,104,0.07)">
      <span style="width:18px;height:18px;border-radius:4px;background:${band.color};flex-shrink:0;display:inline-block;box-shadow:0 1px 4px rgba(0,0,0,0.3)"></span>
      <span style="flex:1;font-size:12px;color:#D6EDD9;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${_esc(band.label || '')}">${band.label ? _esc(band.label) : '(sans nom)'}</span>
      <div style="display:flex;align-items:center;gap:0;border:1px solid rgba(77,184,104,0.22);border-radius:8px;overflow:hidden;background:rgba(77,184,104,0.06);flex-shrink:0">
        <button class="_bs-btn _bs-dec" data-bi="${realIdx}">−</button>
        <span class="_bulk-val" data-bi="${realIdx}" style="min-width:26px;text-align:center;font-size:13px;color:#D6EDD9;font-weight:600;user-select:none;padding:0 2px">0</span>
        <button class="_bs-btn _bs-inc" data-bi="${realIdx}">+</button>
      </div>
    </div>`;
  }).join('');

  const overlay = document.createElement('div');
  overlay.id = '_bulk-modal';
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.55);display:flex;align-items:center;justify-content:center;z-index:9000;backdrop-filter:blur(2px)';
  overlay.innerHTML = `
    <div style="background:#1A231D;border:1px solid rgba(77,184,104,0.22);border-radius:20px;padding:28px 32px;min-width:420px;max-width:500px;box-shadow:0 32px 80px rgba(0,0,0,0.6)">
      <div style="display:flex;align-items:center;gap:14px;margin-bottom:20px">
        <span class="shape-sub-preview shape-sub-preview--${previewClass}" style="flex-shrink:0;transform:scale(1.5);transform-origin:left center"></span>
        <div>
          <div style="font-size:15px;font-weight:700;color:#D6EDD9">${_L('editor.bulk.title_prefix')}${shapeName}</div>
          <div style="font-size:11.5px;color:#567460;margin-top:3px">${_L('editor.bulk.count_hint')}</div>
        </div>
      </div>
      <div style="margin-bottom:16px;padding-bottom:14px;border-bottom:1px solid rgba(77,184,104,0.1)">
        <div style="font-size:10.5px;color:#567460;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;margin-bottom:7px">${_L('editor.bulk.text_section')}</div>
        <input id="_bulk-name-input" type="text" placeholder="${_L('editor.bulk.name_placeholder')}"
          style="width:100%;box-sizing:border-box;background:rgba(77,184,104,0.08);border:1px solid rgba(77,184,104,0.22);border-radius:8px;color:#D6EDD9;font-size:12.5px;font-family:inherit;padding:8px 12px;outline:none;transition:border-color 0.15s,background 0.15s">
        <label style="display:flex;align-items:center;gap:7px;margin-top:8px;cursor:pointer;font-size:11.5px;color:#567460;user-select:none">
          <input type="checkbox" id="_bulk-autonumber" style="accent-color:#4DB868;width:13px;height:13px">
          ${_L('editor.bulk.autonumber')}
        </label>
      </div>
      <div class="_bulk-band-list" style="max-height:240px;overflow-y:auto;margin-bottom:24px;scrollbar-width:thin;scrollbar-color:rgba(77,184,104,0.3) transparent">
        ${bandRows}
      </div>
      <div style="display:flex;gap:10px;justify-content:flex-end">
        <button id="_bulk-cancel" style="padding:10px 24px;border-radius:11px;border:1px solid rgba(77,184,104,0.22);background:transparent;color:#567460;font-size:13px;cursor:pointer;font-family:inherit;transition:background 0.15s,color 0.15s">${_L('btn.cancel')}</button>
        <button id="_bulk-ok" style="padding:10px 24px;border-radius:11px;border:none;background:#4DB868;color:#0E1610;font-size:13px;font-weight:700;cursor:pointer;font-family:inherit;transition:filter 0.15s">${_L('editor.bulk.btn_create')}</button>
      </div>
    </div>`;

  document.body.appendChild(overlay);
  overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });
  overlay.querySelector('#_bulk-cancel').onclick = () => overlay.remove();
  overlay.querySelector('#_bulk-ok').addEventListener('mouseenter', e => { e.target.style.filter = 'brightness(1.12)'; });
  overlay.querySelector('#_bulk-ok').addEventListener('mouseleave', e => { e.target.style.filter = ''; });

  const nameInput = overlay.querySelector('#_bulk-name-input');
  nameInput.addEventListener('focus', () => { nameInput.style.borderColor = '#4DB868'; nameInput.style.background = 'rgba(77,184,104,0.15)'; });
  nameInput.addEventListener('blur',  () => { nameInput.style.borderColor = 'rgba(77,184,104,0.22)'; nameInput.style.background = 'rgba(77,184,104,0.08)'; });

  // Stepper +/- logic
  const vals = {}; // bandIdx → current value
  // ⚠️⚠️ ZÉRO, pas un. Chaque bande partait à 1, et le bouton « Créer » garde
  // tout ce qui est `> 0` : demander 2 formes sur une bande en posait donc 2
  // là ET UNE SUR CHACUNE DES AUTRES. C'est le « on a aussi une activité
  // nouvelle qui se positionne sur toutes les bandes » du 09/12 — un chiffre,
  // pas une fonction à retirer. Rien là où on n'a rien demandé.
  activeBands.forEach(band => { vals[state.bands.indexOf(band)] = 0; });

  overlay.querySelectorAll('._bs-dec').forEach(btn => {
    btn.addEventListener('click', () => {
      const bi = parseInt(btn.dataset.bi);
      vals[bi] = Math.max(0, (vals[bi] || 0) - 1);
      overlay.querySelector(`._bulk-val[data-bi="${bi}"]`).textContent = vals[bi];
    });
  });
  overlay.querySelectorAll('._bs-inc').forEach(btn => {
    btn.addEventListener('click', () => {
      const bi = parseInt(btn.dataset.bi);
      vals[bi] = Math.min(30, (vals[bi] || 0) + 1);
      overlay.querySelector(`._bulk-val[data-bi="${bi}"]`).textContent = vals[bi];
    });
  });

  overlay.querySelector('#_bulk-ok').onclick = () => {
    const baseName   = nameInput.value.trim();
    const autoNumber = overlay.querySelector('#_bulk-autonumber').checked;
    const counts = [];
    for (const [bi, count] of Object.entries(vals)) {
      if (count > 0) counts.push({ bandIdx: parseInt(bi), count });
    }
    overlay.remove();
    if (counts.length > 0) _createBulkShapes(shapeType, shapeSubtype, counts, baseName, autoNumber);
    else showToast(_L('editor.toast.no_shapes_create'));
  };
}

function _createBulkShapes(shapeType, shapeSubtype, counts, baseName = '', autoNumber = true) {
  const def = SHAPE_DEFAULTS[shapeType];
  if (!def) return;

  const SW  = def.w, SH = def.h;
  const GAP = 18;
  const X0  = INDEX_W_SVG + 24;

  let totalCreated = 0, totalFailed = 0, globalIdx = 1;

  for (const { bandIdx, count } of counts) {
    const band = state.bands[bandIdx];
    if (!band || band.deleted) continue;

    // Band Y range
    let bandY = -200;
    for (let j = 0; j < bandIdx; j++) {
      if (!state.bands[j].deleted) bandY += state.bands[j].height;
    }
    const bandYEnd = bandY + band.height;

    // Existing shapes in this band (used for collision)
    const placed = state.shapes.filter(s => {
      const midY = s.y + s.h / 2;
      return midY >= bandY && midY < bandYEnd;
    });

    // Build candidate Y rows: distribute vertically in band
    const usableH = band.height - GAP * 2;
    const maxRows  = Math.max(1, Math.floor(usableH / (SH + GAP)));
    const rows = [];
    for (let r = 0; r < maxRows; r++) {
      const y = Math.round(bandY + GAP + r * (SH + GAP));
      if (y + SH <= bandYEnd - 4) rows.push(y);
    }
    if (rows.length === 0) rows.push(Math.round(bandY + (band.height - SH) / 2));

    // Scan grid left → right, cycling rows
    function overlaps(x, y) {
      for (const s of placed) {
        if (x < s.x + s.w + GAP / 2 && x + SW + GAP / 2 > s.x &&
            y < s.y + s.h + GAP / 2 && y + SH + GAP / 2 > s.y) return true;
      }
      return false;
    }

    const maxX  = (state.bandWidth || 3200) - SW - GAP;
    const xStep = SW + GAP;
    let created = 0;

    outer:
    for (let xi = 0; X0 + xi * xStep <= maxX; xi++) {
      const x = X0 + xi * xStep;
      for (const y of rows) {
        if (created >= count) break outer;
        if (!overlaps(x, y)) {
          const label = baseName
            ? (autoNumber ? `${baseName} ${globalIdx}` : baseName)
            : '';
          const s = {
            id: state.nextId++,
            type: shapeType,
            x, y, w: SW, h: SH,
            label,
            color: band.color,
            textColor: def.textColor,
            strokeColor: '',
            validationBadge: false,
            validationColor: def.validationColor || '#4DB868',
            fontSize: def.fontSize || 14,
            colorVariant: 0,
            subtype: shapeSubtype || def.subtype || 'normal',
          };
          state.shapes.push(s);
          updateShapeColor(s);
          placed.push(s);
          created++;
          totalCreated++;
          globalIdx++;
        }
      }
    }

    totalFailed += count - created;
  }

  if (totalCreated > 0) { snapshot(); render(); }

  if (totalFailed > 0)
    showToast(_L('editor.toast.bulk_partial').replace('{count}', totalCreated).replace('{failed}', totalFailed));
  else
    showToast(_L('editor.toast.bulk_created').replace('{count}', totalCreated));
}

/* ══════════════════════════════════════════════════
   INIT
   ══════════════════════════════════════════════════ */

function _verrouillerProprietes() {
  // ⚠️ Le panneau Propriétés est écrit dans le gabarit, pas reconstruit à
  // chaque sélection : on le verrouille UNE fois. Un `disabled` n'empêche pas
  // `updateProps()` de poser les valeurs — on lit donc la fiche entière, sans
  // pouvoir y toucher. La feuille de style masque en plus les boutons de
  // suppression : un bouton grisé invite encore à essayer.
  const panneau = document.getElementById('properties');
  if (!panneau) return;
  panneau.querySelectorAll('input, textarea, select').forEach(c => {
    c.disabled = true;
    c.setAttribute('aria-disabled', 'true');
  });
}

function init() {
  if (window.OPTIQCARTO_CONSULTATION) _verrouillerProprietes();
  // Toolbar tool buttons — shape tools use drag & drop, other tools use click
  const SHAPE_TOOLS = ['process', 'start-end', 'special', 'decision'];
  document.querySelectorAll('[data-tool]').forEach(btn => {
    if (SHAPE_TOOLS.includes(btn.dataset.tool)) {
      btn.setAttribute('draggable', String(!window.OPTIQCARTO_READONLY));
      btn.addEventListener('dragstart', e => {
        if (window.OPTIQCARTO_READONLY) { e.preventDefault(); return; }
        e.dataTransfer.effectAllowed = 'copy';
        e.dataTransfer.setData('text/plain', btn.dataset.tool);
        // subtype par défaut = normal pour le bouton principal
        e.dataTransfer.setData('text/shape-subtype', 'normal');
      });
      btn.addEventListener('click', () => showToast(_L('editor.toast.drag_to_canvas')));
    } else if (btn.dataset.tool === 'connect') {
      // Le bouton Connecter est désormais un toggle "mise en évidence des
      // activités hachurées" (cf. highlight-mode.js). Le mode connexion
      // reste accessible via le raccourci clavier C.
      btn.addEventListener('click', () => {
        if (typeof toggleHighlightExtco === 'function') toggleHighlightExtco();
      });
    } else if (btn.dataset.tool) {
      btn.addEventListener('click', () => setTool(btn.dataset.tool));
    }
  });

  // Sous-boutons de la dropdown activité (subtype normal / external)
  document.querySelectorAll('.shape-sub-btn[data-shape-type]').forEach(btn => {
    btn.setAttribute('draggable', String(!window.OPTIQCARTO_READONLY));
    btn.addEventListener('dragstart', e => {
      if (window.OPTIQCARTO_READONLY) { e.preventDefault(); return; }
      e.dataTransfer.effectAllowed = 'copy';
      e.dataTransfer.setData('text/plain', btn.dataset.shapeType);
      e.dataTransfer.setData('text/shape-subtype', btn.dataset.shapeSubtype || 'normal');
    });
  });

  // Hover dropdown sur le bouton Activité (immédiat) + panneau Création plurielle (1s)
  const processWrap = document.getElementById('process-shape-wrap');
  if (processWrap) {
    let hideTimer = null;
    let bulkTimer = null;

    processWrap.addEventListener('mouseenter', () => {
      clearTimeout(hideTimer);
      processWrap.classList.add('open');
    });
    processWrap.addEventListener('mouseleave', e => {
      // Stay open if mouse moved into the bulk side panel
      if (_bulkPanelHovered) return;
      const to = e.relatedTarget;
      const bulkPanel = document.getElementById('_bulk-side-panel');
      if (bulkPanel && to && bulkPanel.contains(to)) return;
      clearTimeout(bulkTimer);
      hideTimer = setTimeout(() => {
        processWrap.classList.remove('open');
        document.getElementById('_bulk-side-panel')?.remove();
        _bulkPanelHovered = false;
      }, 180);
    });

    // 1-second hover on individual shape buttons → show bulk panel aligned to hovered button
    processWrap.querySelectorAll('.shape-sub-btn').forEach(btn => {
      btn.addEventListener('mouseenter', () => {
        clearTimeout(bulkTimer);
        // Close any existing bulk panel when moving to a different button
        document.getElementById('_bulk-side-panel')?.remove();
        _bulkPanelHovered = false;
        bulkTimer = setTimeout(() => {
          _showBulkPanel(btn.dataset.shapeType, btn.dataset.shapeSubtype, processWrap, btn);
        }, 1000);
      });
      btn.addEventListener('mouseleave', () => {
        clearTimeout(bulkTimer);
      });
    });
  }

  // Hover 2s sur Connecter → dropdown choix routage
  const connectWrap = document.getElementById('connect-tool-wrap');
  if (connectWrap) {
    let showTimer = null, hideTimer2 = null;
    function updateRoutingBtns() {
      connectWrap.querySelectorAll('.conn-routing-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.routing === (state.defaultRouting || 'smooth'));
      });
    }
    connectWrap.addEventListener('mouseenter', () => {
      clearTimeout(hideTimer2);
      showTimer = setTimeout(() => connectWrap.classList.add('open'), 1000);
    });
    connectWrap.addEventListener('mouseleave', () => {
      clearTimeout(showTimer);
      hideTimer2 = setTimeout(() => connectWrap.classList.remove('open'), 200);
    });
    connectWrap.querySelectorAll('.conn-routing-btn').forEach(btn => {
      btn.addEventListener('click', e => {
        e.stopPropagation();
        const routing = btn.dataset.routing;
        state.defaultRouting = routing;
        state.connections.forEach(c => { c.routing = routing; });
        updateRoutingBtns();
        connectWrap.classList.remove('open');
        clearTimeout(showTimer);
        snapshot();
        render();
        showToast(_L('editor.toast.routing_updated').replace('{routing}', routing === 'smooth' ? _L('editor.conn_curve') : _L('editor.conn_orthogonal')));
      });
    });
    updateRoutingBtns();
  }

  // Drop zone on canvas
  canvas.addEventListener('dragover', e => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  canvas.addEventListener('drop', e => {
    e.preventDefault();
    // ⚠️ Le glisser-déposer HTML5 ne passe PAS par `onDown` : le garde de
    // lecture seule posé là ne le voyait pas, et un compte qui n'a le droit
    // que de consulter posait des activités sur la carto. Le serveur refusait
    // l'enregistrement — beaucoup plus tard, après le travail.
    if (window.OPTIQCARTO_READONLY) return;
    const shapeType = e.dataTransfer.getData('text/plain');
    if (!SHAPE_DEFAULTS[shapeType]) return;
    const { x, y } = screenToSVG(e.clientX, e.clientY);
    // ⚠️ Une forme née hors du domaine des nombres empoisonne la carto pour de
    // bon : `_fitShapeIntoBand` ajoute sa débordée à la hauteur d'une bande,
    // le rendu jette des attributs SVG « NaN », et l'enregistrement propage le
    // tout en base. On ne dépose rien plutôt que de déposer n'importe quoi.
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
    const def = SHAPE_DEFAULTS[shapeType];
    const shapeSubtype = e.dataTransfer.getData('text/shape-subtype') || def.subtype || 'normal';
    const labelKey = shapeSubtype === 'external' ? 'editor.shape_ext_activity'
                   : shapeSubtype === 'extco'    ? 'editor.shape_ext_company'
                   : def.labelKey;
    const s = {
      id: state.nextId++,
      type: shapeType,
      x: Math.round(x - def.w / 2),
      y: Math.round(y - def.h / 2),
      w: def.w, h: def.h,
      label: _L(labelKey),
      labelKey,
      color: def.color,
      textColor: def.textColor,
      strokeColor: '',
      validationBadge: false,
      validationColor: def.validationColor || '#4DB868',
      fontSize: def.fontSize || 14,
      colorVariant: 0,
      subtype: shapeSubtype,
    };
    state.shapes.push(s);
    updateShapeColor(s);
    _fitShapeIntoBand(s); // grow band if shape overflows its bottom edge
    selectShape(s.id, false, false);
    snapshot(); render(); updateProps();
    showToast(_L('editor.toast.shape_added'));
  });

  // Panel collapse
  document.getElementById('cmap-search').addEventListener('input', (e) => {
    _filtreIndex = e.target.value || '';
    _filtrerIndex();
  });
  document.getElementById('btn-close-left-panel').addEventListener('click', () => setLeftPanelOpen(false));
  document.getElementById('btn-close-props').addEventListener('click', () => setPropsOpen(false));
  document.getElementById('btn-left-panel-open').addEventListener('click', () => setLeftPanelOpen(!leftPanelOpen));
  document.getElementById('btn-right-panel-open').addEventListener('click', () => setPropsOpen(!propsOpen));

  // Grouper
  document.getElementById('btn-group-create').addEventListener('click', createGroup);

  // Pile
  document.getElementById('btn-add-pile')?.addEventListener('click', createPile);

  // Lasso (box select)
  document.getElementById('btn-lasso-select')?.addEventListener('click', () => setLassoMode(!lassoMode));

  // ── Popup sensibilité zoom ────────────────────────────────────────────────
  (function() {
    const pill    = document.getElementById('zoom-pill');
    const popup   = document.getElementById('zoom-sensitivity-popup');
    const slider  = document.getElementById('zsens-slider');
    const numInput = document.getElementById('zsens-value');
    if (!pill || !popup || !slider || !numInput) return;

    function _setZoomSens(v) {
      v = Math.max(3, Math.min(30, Math.round(v)));
      _zoomSens = v;
      slider.value  = v;
      numInput.value = v;
      localStorage.setItem('optiqcarto-zoom-sens', String(v));
    }
    _setZoomSens(_zoomSens); // initialise avec la valeur restaurée

    pill.addEventListener('click', e => {
      e.stopPropagation();
      popup.classList.toggle('open');
    });
    slider.addEventListener('input', () => _setZoomSens(slider.value));
    numInput.addEventListener('input', () => _setZoomSens(numInput.value));
    numInput.addEventListener('change', () => _setZoomSens(numInput.value));
    document.addEventListener('click', e => {
      if (!popup.contains(e.target) && e.target !== pill) popup.classList.remove('open');
    });
  })();

  document.getElementById('btn-new-carto').addEventListener('click', newCarto);
  document.getElementById('btn-architect').addEventListener('click', runCartoCheck);
  // Curseur global des labels : glisser = déplacer TOUS les labels le long de leur
  // flèche (gauche = origine, droite = pointe). En direct ; snapshot au relâchement.
  const _lps = document.getElementById('label-pos-slider');
  if (_lps) {
    _lps.addEventListener('input', e => setLabelsAlongArrows(parseInt(e.target.value, 10) / 100));
    _lps.addEventListener('change', () => snapshot());
  }
  document.getElementById('btn-undo').addEventListener('click', undo);
  document.getElementById('btn-redo').addEventListener('click', redo);
  document.getElementById('btn-fit').addEventListener('click', fitView);
  document.getElementById('btn-delete').addEventListener('click', deleteSelected);
  document.getElementById('btn-export-svg').addEventListener('click', exportSVG);
  document.getElementById('btn-export-pdf').addEventListener('click', exportPDF);
  document.getElementById('btn-export-carto').addEventListener('click', exportCartoPackage);
  document.getElementById('btn-save').addEventListener('click', saveJSON);
  document.getElementById('btn-load').addEventListener('click', openLoadDialog);
  document.getElementById('btn-import-vsdx').addEventListener('click', openVSDXDialog);

  // VSDX dialog
  document.getElementById('vsdx-dialog-close').addEventListener('click', () => {
    document.getElementById('vsdx-dialog').classList.add('hidden');
  });
  document.getElementById('vsdx-dialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.classList.add('hidden');
  });

  // File input (browse button)
  document.getElementById('vsdx-file-input').addEventListener('change', e => {
    const f = e.target.files[0];
    if (f) importVSDX(f);
    e.target.value = '';
  });

  // Drag & drop on dropzone
  const dz = document.getElementById('vsdx-dropzone');
  dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('drag-over'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('drag-over'));
  dz.addEventListener('drop', e => {
    e.preventDefault();
    dz.classList.remove('drag-over');
    const f = e.dataTransfer.files[0];
    if (f && (f.name.endsWith('.vsdx') || f.type === 'application/vnd.ms-visio.drawing')) {
      importVSDX(f);
    } else {
      const st = document.getElementById('vsdx-status');
      st.style.display = '';
      st.className = 'vsdx-status error';
      st.textContent = _L('editor.vsdx_invalid');
    }
  });

  // Bands toolbar dropdown
  const bandsTbSection = document.getElementById('bands-tb-section');
  const btnBandsCatalog = document.getElementById('btn-bands-catalog');
  if (bandsTbSection && btnBandsCatalog) {
    btnBandsCatalog.addEventListener('click', e => {
      e.stopPropagation();
      const opening = !bandsTbSection.classList.contains('open');
      if (opening) renderBandsTbList();
      bandsTbSection.classList.toggle('open');
    });
    document.addEventListener('click', e => {
      if (!bandsTbSection.contains(e.target)) bandsTbSection.classList.remove('open');
    });
  }

  // Folder component
  initFolder();

  // Dock
  initDock();

  // Calques
  initCalqueSection();

  // New carto dialog
  document.getElementById('new-carto-dialog-close').addEventListener('click', () => {
    document.getElementById('new-carto-dialog').classList.add('hidden');
  });
  document.getElementById('new-carto-save').addEventListener('click', async () => {
    document.getElementById('new-carto-dialog').classList.add('hidden');
    await saveJSON();
    _doNewCarto();
  });
  document.getElementById('new-carto-confirm').addEventListener('click', () => {
    document.getElementById('new-carto-dialog').classList.add('hidden');
    _doNewCarto();
  });
  document.getElementById('new-carto-dialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.classList.add('hidden');
  });

  // Load dialog close
  document.getElementById('load-dialog-close').addEventListener('click', () => {
    document.getElementById('load-dialog').classList.add('hidden');
  });
  document.getElementById('load-dialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.classList.add('hidden');
  });
  document.getElementById('bands-dialog').addEventListener('click', e => {
    if (e.target === e.currentTarget) e.currentTarget.classList.add('hidden');
  });

  bindProps();
  bindBandProps();

  // Alignment tools
  document.querySelectorAll('.align-btn[data-align]').forEach(btn => {
    btn.addEventListener('click', () => alignSelectedShapes(btn.dataset.align));
  });

  // Initial render
  applyViewport();
  setTool('select');
  render();
  updateProps();

  // Apply initial collapsed state (no animation)
  document.getElementById('left-panel').classList.add('collapsed');
  document.getElementById('properties').classList.add('collapsed');
  document.getElementById('canvas-wrap').classList.add('left-collapsed');
  document.getElementById('canvas-wrap').classList.add('props-collapsed');
  _updatePanelBtn();

  // Avertissement modification non enregistrées (navigation browser)
  if (!window.OPTIQCARTO_READONLY) {
    window.addEventListener('beforeunload', e => {
      if (isDirty) { e.preventDefault(); e.returnValue = ''; }
    });
    const backBtn = document.getElementById('btn-back-floating');
    if (backBtn) {
      backBtn.addEventListener('click', async e => {
        if (!isDirty) return;
        e.preventDefault();
        const href = backBtn.getAttribute('href') || '/activities/map';
        const result = await _showUnsavedModal();
        if (result === 'save') {
          const ok = await saveJSON();
          if (ok) window.location.href = href;
        } else if (result === 'discard') {
          isDirty = false;
          window.location.href = href;
        }
      });
    }
  }

  // Auto-load cartography from DB if one exists
  if (window.OPTIQCARTO_HAS_CARTO && window.OPTIQCARTO_DEFAULT_NAME) {
    const apiBase = window.OPTIQCARTO_API_BASE || '/cartography';

    function _applyLoadedState(data) {
      if (!data || data.error) return;
      state = data;
      if (typeof resetHighlightExtco === 'function') resetHighlightExtco();
      if (!state.bandWidth) state.bandWidth = 3200;
      if (!state.groups) state.groups = [];
      if (state.bands && state.bands.length > 0 && state.bands.every(b => b.deleted)) {
        state.bands.forEach(b => { b.deleted = false; });
      }
      if (state.connections && state.shapes) {
        const allIds = new Set([
          ...state.shapes.map(s => String(s.id)),
          ...(state.groups || []).map(g => String(g.id)),
        ]);
        state.connections = state.connections.filter(
          c => allIds.has(String(c.fromId)) && allIds.has(String(c.toId))
        );
      }
      _restoreCollapsedPiles();
      _applyTemplateI18n(state);
      history = [JSON.stringify(state)]; histIndex = 0;
      isDirty = false;
      render(); updateProps(); fitView();
      try { window.parent.postMessage({ type: 'carto-state-ready' }, '*'); } catch(_) {}
    }

    if (window.OPTIQCARTO_ACTIVE_CALQUE) {
      // Restore active calque state
      fetch(`${apiBase}/api/calques/${window.OPTIQCARTO_ACTIVE_CALQUE}`)
        .then(r => r.json())
        .then(data => {
          if (data && !data.error) {
            activeCalqueId = window.OPTIQCARTO_ACTIVE_CALQUE;
            _calqueIsNew   = false;
            _applyLoadedState(data);
            _loadCalqueList().then(() => {
              const cal = _calqueList.find(c => c.id === activeCalqueId);
              _updateCalqueBadge(cal ? cal.name : 'Calque');
              renderCalqueListUI();
            });
          } else {
            // Fallback to base carto if calque not found
            fetch(_cartoLoadUrl(window.OPTIQCARTO_DEFAULT_NAME))
              .then(r => r.json()).then(_applyLoadedState).catch(() => {});
          }
        })
        .catch(() => {
          fetch(_cartoLoadUrl(window.OPTIQCARTO_DEFAULT_NAME))
            .then(r => r.json()).then(_applyLoadedState).catch(() => {});
        });
    } else {
      fetch(_cartoLoadUrl(window.OPTIQCARTO_DEFAULT_NAME))
        .then(r => r.json())
        .then(_applyLoadedState)
        .catch(() => {});
    }
  }

}

/* ══════════════════════════════════════════════════
   FOLDER COMPONENT
   ══════════════════════════════════════════════════ */

function initFolder() {
  const section = document.getElementById('file-folder-section');
  const trigger = document.getElementById('btn-folder-toggle');
  if (!section || !trigger) return;

  trigger.addEventListener('click', (e) => {
    e.stopPropagation();
    section.classList.toggle('open');
  });

  // Click outside → close
  document.addEventListener('click', (e) => {
    if (!section.contains(e.target)) {
      section.classList.remove('open');
    }
  });

  // Close folder when an action button is clicked
  section.querySelectorAll('.folder-action-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      setTimeout(() => section.classList.remove('open'), 120);
    });
  });
}

function initDock() { /* dock supprimé */ }

document.addEventListener('DOMContentLoaded', init);

/* ══════════════════════════════════════════════════
   MODE CONNEXION INTER-CARTO (viewer readonly)
   Colore en bleu les extco liées, en vert les origines
   officialisées, grise le reste.
   ══════════════════════════════════════════════════ */

let _cxMatchedIds = new Set(); // shape IDs extco → bleu
let _cxOriginIds  = new Set(); // shape IDs origines → vert
let _cxActive     = false;

const _CX_DIM_FILL   = '#e2e8f0';
const _CX_DIM_STROKE = '#cbd5e1';
const _CX_BLUE_FILL  = '#3b82f6';
const _CX_BLUE_STR   = '#1d4ed8';
const _CX_GREEN_FILL = '#22c55e';
const _CX_GREEN_STR  = '#15803d';

function _cxApply() {
  for (const s of state.shapes || []) {
    const sid = String(s.id);
    if (s._cxOrig === undefined) s._cxOrig = { color: s.color, strokeColor: s.strokeColor };
    if (_cxMatchedIds.has(sid)) {
      s.color = _CX_BLUE_FILL; s.strokeColor = _CX_BLUE_STR;
    } else if (_cxOriginIds.has(sid)) {
      s.color = _CX_GREEN_FILL; s.strokeColor = _CX_GREEN_STR;
    } else {
      s.color = _CX_DIM_FILL; s.strokeColor = _CX_DIM_STROKE;
    }
  }
  for (const b of state.bands || []) {
    if (b._cxOrig === undefined) b._cxOrig = b.color;
    b.color = _CX_DIM_FILL;
  }
  for (const c of state.connections || []) {
    if (c._cxOrig === undefined) c._cxOrig = c.color;
    c.color = _CX_DIM_FILL;
  }
}

function _cxRestore() {
  for (const s of state.shapes || []) {
    if (s._cxOrig !== undefined) { s.color = s._cxOrig.color; s.strokeColor = s._cxOrig.strokeColor; delete s._cxOrig; }
  }
  for (const b of state.bands || []) {
    if (b._cxOrig !== undefined) { b.color = b._cxOrig; delete b._cxOrig; }
  }
  for (const c of state.connections || []) {
    if (c._cxOrig !== undefined) { c.color = c._cxOrig; delete c._cxOrig; }
  }
}

// Écoute les messages postMessage depuis la page parente (activities_map).
window.addEventListener('message', function(e) {
  if (!e.data || typeof e.data !== 'object') return;

  if (e.data.type === 'connexion-highlight') {
    _cxMatchedIds = new Set((e.data.matchedShapeIds || []).map(String));
    _cxOriginIds  = new Set((e.data.originShapeIds  || []).map(String));
    _cxActive = true;
    _cxRestore();
    _cxApply();
    render();
  }

  if (e.data.type === 'connexion-mode') {
    if (e.data.active) {
      _cxActive = true;
    } else {
      _cxActive = false;
      _cxMatchedIds.clear(); _cxOriginIds.clear();
      _cxRestore();
      render();
    }
  }

  if (e.data.type === 'connexion-reset') {
    _cxActive = false;
    _cxMatchedIds.clear(); _cxOriginIds.clear();
    _cxRestore();
    render();
  }

  // Après reload-liaisons, les highlights doivent être ré-envoyés par la page parente.

  if (e.data.type === 'toggle-extco') {
    if (typeof toggleHighlightExtco === 'function') toggleHighlightExtco();
    try { e.source.postMessage({ type: 'extco-state', active: typeof isHighlightExtcoActive === 'function' ? isHighlightExtcoActive() : false }, e.origin || '*'); } catch(_) {}
  }
  if (e.data.type === 'get-extco-state') {
    try { e.source.postMessage({ type: 'extco-state', active: typeof isHighlightExtcoActive === 'function' ? isHighlightExtcoActive() : false }, e.origin || '*'); } catch(_) {}
  }

  // Recentrer la carto sur toutes les formes (depuis le bouton icône de la page map)
  if (e.data.type === 'fit-view') {
    // ⚠️ Le mode vient d'une autre fenêtre : on ne reconnaît qu'une valeur,
    // tout le reste retombe sur le cadrage qui fait tout tenir.
    fitView(null, null, e.data.cadrage === 'largeur' ? 'largeur' : undefined);
  }

  // Zoom sur une activité + halo lumineux (depuis la prévisualisation cross-carto)
  if (e.data.type === 'zoom-to-activity') {
    const name = (e.data.activityName || '').trim().toLowerCase();
    if (!name) return;
    _haloShapeId = null;
    // Chercher forme par label exact puis par inclusion
    let target = state.shapes.find(s => (s.label || '').trim().toLowerCase() === name);
    if (!target) target = state.shapes.find(s => {
      const sl = (s.label || '').trim().toLowerCase();
      return sl.includes(name) || name.includes(sl);
    });
    if (!target) return;
    _haloShapeId = target.id;
    // Centrer et zoomer sur la forme
    const cx = target.x + target.w / 2;
    const cy = target.y + target.h / 2;
    const cvs = canvas.getBoundingClientRect();
    vpScale = Math.max(0.6, vpScale); // au moins 120% affiché
    vpX = cvs.width  / 2 - cx * vpScale;
    vpY = cvs.height / 2 - cy * vpScale;
    applyViewport();
    render();
  }
});
