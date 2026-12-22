/* ════════════════════════════════════════════════════════════════════
   La page Carte : une rangée de tuiles, le dessin, la liste.

   Trois gestes, et rien d'autre : replier les réglages, recadrer le dessin,
   replier la liste. Le reste de la page (fenêtres d'entités, d'import,
   d'accès, d'examen) vit dans activities_map.js — ce fichier ne touche
   qu'au cadre.

   ⚠️ Le PLEIN ÉCRAN a été retiré : agrandir la fenêtre ne sert presque
   jamais sur cette page, alors que RECADRER — remettre le dessin au milieu
   de la zone d'affichage — est le geste qu'on fait sans arrêt.

   ⚠️ Le zoom s'aligne sur la LARGEUR de la zone d'affichage, jamais sur sa
   hauteur. Une carto est large et se lit de gauche à droite : on lui donne
   toute la largeur, et ce qui dépasse en hauteur se parcourt au glisser.
   Conséquence voulue — le zoom est plus PETIT liste ouverte (zone étroite)
   et plus grand une fois la liste repliée, donc replier fait vraiment
   grandir le dessin. Un cadrage borné par la hauteur, lui, ne bougeait pas
   d'un pixel quand on repliait.
   ════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const CLE_TIROIR  = 'optiq_carto_tiroir';    // replié ou non, d'une visite à l'autre
  const CLE_REGLAGE = 'optiq_carto_reglages';  // idem pour les réglages
  const DUREE_REPLI = 380;                     // la transition du tiroir, en ms
  const scene = document.getElementById('carto-scene');
  if (!scene) return;

  const L = (cle) => (window.MAP_I18N || {})[cle] || cle;

  // ⚠️ Assez long pour traverser un bord sans que la liste se derobe, assez
  // court pour qu'elle ne traine pas quand on repart vers le dessin.
  const DELAI_FERME = 280;
  const CLE_EPINGLE = 'optiq_carto_epingle';

  document.body.classList.add('a-carto-scene');

  function lire(cle) {
    try { return localStorage.getItem(cle); } catch (e) { return null; }
  }
  function ecrire(cle, val) {
    try { localStorage.setItem(cle, val); } catch (e) { /* stockage refusé */ }
  }

  // ── Recadrer ───────────────────────────────────────────────────────
  function recentrer() {
    const frame = document.getElementById('carto-viewer-frame');
    if (!frame || !frame.contentWindow) return;
    try {
      frame.contentWindow.postMessage({ type: 'fit-view', cadrage: 'largeur' }, '*');
    } catch (e) { /* iframe pas prête */ }
  }

  // ── Le tiroir ──────────────────────────────────────────────────────
  const btnPanneau = document.getElementById('cs-panneau');
  const languette = document.getElementById('cs-languette');

  function poserTiroir(replie, memoriser) {
    scene.classList.toggle('is-replie', replie);
    if (btnPanneau) {
      const lib = L(replie ? 'sc_panneau_ouvrir' : 'sc_panneau_fermer');
      btnPanneau.title = lib;
      btnPanneau.setAttribute('aria-label', lib);
      btnPanneau.setAttribute('aria-expanded', String(!replie));
      btnPanneau.classList.toggle('is-on', replie);
    }
    if (languette) languette.setAttribute('aria-hidden', String(!replie));
    // ⚠️ PLUS DE RECADRAGE. Le tiroir se POSE sur le dessin au lieu de le
    // retrecir : la zone d'affichage ne change plus de taille, donc recadrer
    // ferait sauter la carto a chaque passage de souris — et elle s'ouvre
    // desormais au survol, donc plusieurs fois par minute.
    if (memoriser) ecrire(CLE_TIROIR, replie ? '1' : '0');
  }

  // ── La liste s'ouvre au SURVOL ─────────────────────────────────────
  // « Elle doit s'ouvrir se fermer juste en passant la souris, pas besoin de
  // cliquer, et lorsque l'on s'en va avec la souris elle se referme auto. »
  // ⚠️ On ne MEMORISE pas ce que le survol fait : le choix mémorisé est celui
  // qu'on a pose a la main, et le survol le reecrirait a chaque passage.
  const bord = document.getElementById('cs-bord');
  const tiroir = document.getElementById('carto-right');
  let _ferme = null;

  // ⚠️⚠️ L'EPINGLE. Fermer la liste ne servait a rien : elle se referme
  // seule des qu'on s'en va. Ce qui manquait, c'est de la GARDER ouverte
  // pendant qu'on travaille dedans — le survol la reprend des qu'on
  // desepingle.
  const epingle = document.getElementById('cs-epingle');
  let _epinglee = lire(CLE_EPINGLE) === '1';

  function poserEpingle(on, memoriser) {
    _epinglee = !!on;
    scene.classList.toggle('est-epinglee', _epinglee);
    if (epingle) {
      const lib = L(_epinglee ? 'desepingler' : 'epingler');
      epingle.title = lib;
      epingle.setAttribute('aria-label', lib);
      epingle.setAttribute('aria-pressed', String(_epinglee));
    }
    // ⚠️ Epingler OUVRE : on ne coche pas « garder ouverte » pour regarder
    // une liste fermee. Desepingler ne ferme PAS — la souris est encore
    // dessus, et c'est elle qui decide desormais.
    if (_epinglee) { clearTimeout(_ferme); poserTiroir(false, false); }
    if (memoriser) ecrire(CLE_EPINGLE, _epinglee ? '1' : '0');
  }

  function survolOuvre() {
    clearTimeout(_ferme);
    if (scene.classList.contains('is-replie')) poserTiroir(false, false);
  }
  function survolFerme() {
    clearTimeout(_ferme);
    if (_epinglee) return;
    _ferme = setTimeout(() => {
      // ⚠️ Le FOCUS retient la liste ouverte : on tape dans sa recherche, la
      // souris s'en va, et elle se refermerait sous les doigts.
      if (tiroir && tiroir.contains(document.activeElement)) return;
      // ⚠️ Une fenetre ouverte PAR-DESSUS la retient aussi : on vient de
      // cliquer une activite, et la fiche s'ouvre hors du tiroir.
      if (document.querySelector('.popup:not(.hidden), .modal:not(.hidden)')) return;
      poserTiroir(true, false);
    }, DELAI_FERME);
  }

  if (bord) bord.addEventListener('mouseenter', survolOuvre);
  // ⚠️ Le clic de l'epingle ne doit pas remonter au repartiteur qui ferme
  // la liste : elle vit DANS le tiroir, dont le clic ouvre une activite.
  if (epingle) epingle.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    poserEpingle(!_epinglee, true);
  });
  if (tiroir) {
    tiroir.addEventListener('mouseenter', survolOuvre);
    tiroir.addEventListener('mouseleave', survolFerme);
    // ⚠️ Au clavier il n'y a pas de survol : entrer dans la liste par Tab
    // doit l'ouvrir, en sortir la refermer.
    tiroir.addEventListener('focusin', survolOuvre);
    tiroir.addEventListener('focusout', survolFerme);
  }
  if (languette) languette.addEventListener('mouseenter', survolOuvre);

  // ── Les réglages ───────────────────────────────────────────────────
  // « Les boutons prennent trop de place » : les quatre tuiles de réglage se
  // rangent derrière un chevron. ⚠️ Le repli n'emporte QUE les réglages :
  // ouvrir l'éditeur et recadrer restent toujours à un clic.
  const actions = document.getElementById('cs-actions');
  const btnPlier = document.getElementById('cs-plier');
  const pliable = document.getElementById('cs-pliable');

  // ⚠️⚠️ La mesure de largeur a disparu AVEC sa raison d'etre : le dock est
  // une colonne, le repli s'y joue en opacite et en translation. Elle
  // retirait puis remettait `is-plie` le temps de mesurer, ce qui ferait
  // clignoter les pilules a chaque appel.

  let _glisse = null;
  function poserReglages(plie, memoriser) {
    if (!actions) return;
    // ⚠️ La découpe ne vaut QUE pendant le mouvement : au repos elle
    // tranchait les bulles des boutons. Posée sur un vrai clic seulement —
    // au chargement il n'y a pas de transition à couvrir.
    if (memoriser) {
      actions.classList.add('cs-glisse');
      clearTimeout(_glisse);
      _glisse = setTimeout(() => actions.classList.remove('cs-glisse'), 460);
    }
    actions.classList.toggle('is-plie', plie);
    if (btnPlier) {
      const lib = L(plie ? 'sc_actions_deplier' : 'sc_actions_plier');
      btnPlier.title = lib;
      btnPlier.setAttribute('aria-label', lib);
      btnPlier.setAttribute('aria-expanded', String(!plie));
      // ⚠️ Le chevron TOURNE (règle CSS sur `.is-plie`) au lieu de changer de
      // classe : remplacer une classe ne s'anime pas.
    }
    if (memoriser) ecrire(CLE_REGLAGE, plie ? '1' : '0');
  }

  // ── Branchements ───────────────────────────────────────────────────
  // ⚠️ Le viewer se cadre LUI-MÊME quand il a fini de charger, et il le fait
  // à sa façon (« tout tient »). Sans ce rattrapage, le zoom par défaut
  // n'était pas celui de la page : mesuré 0,1361 à l'ouverture contre 0,2106
  // après un clic sur « recadrer ».
  window.addEventListener('message', (e) => {
    if (e && e.data && e.data.type === 'carto-state-ready') recentrer();
  });

  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-cs]');
    if (!el || !scene.contains(el)) return;
    const quoi = el.dataset.cs;
    if (quoi === 'panneau') return poserTiroir(!scene.classList.contains('is-replie'), true);
    if (quoi === 'actions') return poserReglages(!actions.classList.contains('is-plie'), true);
    if (quoi === 'fit') return recentrer();
  });

  // Raccourcis — ⚠️ jamais pendant une saisie : la recherche d'activité est à
  // deux centimètres, et « c » y servirait à écrire, pas à recadrer.
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.closest('input, textarea, select, [contenteditable]'))) return;
    // Une fenêtre ouverte par-dessus a la priorité : ses propres raccourcis,
    // et Échap doit la fermer.
    if (document.querySelector('.popup:not(.hidden), .modal:not(.hidden), #imh:not([hidden])')) return;
    const k = e.key.toLowerCase();
    if (k === 'c') { e.preventDefault(); recentrer(); }
    else if (k === 'l') { e.preventDefault(); poserTiroir(!scene.classList.contains('is-replie'), true); }
    else if (k === 'b') { e.preventDefault(); poserReglages(!actions.classList.contains('is-plie'), true); }
  });

  // ── La hauteur de la scène se MESURE ───────────────────────────────
  // Ce qui la surmonte (barre de navigation et sa marge) n'a pas de hauteur
  // fixe : une constante devinée remettait la page à défiler de 28 px.
  function ajusterHauteur() {
    const haut = Math.max(0, Math.round(scene.getBoundingClientRect().top));
    scene.style.setProperty('--cs-top', haut + 'px');
    // ⚠️ Ou le tiroir commence : sous le bandeau de gouvernance quand il y
    // en a un, en haut du plan sinon. Le bandeau n'a pas de hauteur fixe,
    // et le borner en CSS demanderait une constante devinee.
    const plan = document.querySelector('.carto-viewer-card');
    const cont = document.querySelector('.carto-container');
    if (plan && cont) {
      const d = Math.max(0, Math.round(plan.getBoundingClientRect().top
                                       - cont.getBoundingClientRect().top));
      scene.style.setProperty('--cs-haut', d + 'px');
    }
  }

  let _t = null;
  window.addEventListener('resize', () => {
    clearTimeout(_t);
    _t = setTimeout(ajusterHauteur, 80);
  });

  // ── État initial ───────────────────────────────────────────────────
  // ⚠️ FERME par defaut : une visite sans choix memorise s'ouvre sur la
  // carto en grand, et la liste vient au survol du bord droit. Seul un '0'
  // explicite la laisse ouverte.
  poserTiroir(lire(CLE_TIROIR) !== '0', false);
  // ⚠️ Repliés PAR DÉFAUT — une visite sans choix mémorisé s'ouvre sur la
  // carto, pas sur ses réglages. Seul un '0' explicite les déplie.
  const memoReglages = lire(CLE_REGLAGE);
  poserReglages(memoReglages === null ? true : memoReglages === '1', false);
  // ⚠️ APRES poserTiroir : epingler OUVRE, donc l'ordre compte — epinglee,
  // la liste doit l'emporter sur le '1' memorise de la veille.
  poserEpingle(_epinglee, false);
  ajusterHauteur();

  // ⚠️ L'entrée en scène PART d'une opacité nulle : dans un onglet en
  // arrière-plan le navigateur met l'animation en pause, et la rangée
  // resterait invisible jusqu'au retour dessus.
  if (document.visibilityState === 'visible') {
    scene.classList.add('cs-entre');
    setTimeout(() => scene.classList.remove('cs-entre'), 900);
  }
})();
