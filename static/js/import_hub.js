/* ════════════════════════════════════════════════════════════════════
   Importer des données — la fenêtre d'import, page Carte et page Comptes.

   Page Carte : trois natures (rôles, tâches, outils) et un import multiple.
   Page Comptes : les collaborateurs, et eux seuls — la fenêtre s'ouvre alors
   DIRECTEMENT sur le dépôt, un choix à une seule carte n'est pas un choix.
   Les règles vivent côté serveur (Code/routes/import_hub.py) ; ici on les
   MONTRE : choisir → déposer → vérifier → importer.

   ⚠️ Les comptes n'entrent pas par la carte : une liste de collaborateurs
   déposée là-bas est repérée et renvoyée vers la page Comptes, qui garde ses
   propres droits.
   ⚠️ Ce que propose l'IA n'est JAMAIS appliqué d'office : sa lecture d'un
   fichier comme ses rattachements d'activités passent par un compte rendu
   qu'on accepte — ou pas.
   ════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  // ── Libellés ───────────────────────────────────────────────────────
  function L(cle) { return (window.IMPH_I18N || {})[cle] || cle; }
  function F(cle, vars) {
    let s = (window.IMPH_I18N || {})[cle] || cle;
    Object.keys(vars || {}).forEach(k => { s = s.split('{' + k + '}').join(vars[k]); });
    return s;
  }
  // « 0 rôle » en français, « 0 roles » en anglais : la règle du singulier
  // n'est pas la même. Le catalogue porte les deux formes, « un|plusieurs ».
  function P(cle, n) {
    const lib = window.IMPH_I18N || {};
    const formes = (lib[cle] || cle).split('|');
    const un = (lib.lang || 'fr') === 'fr' ? Math.abs(n) <= 1 : n === 1;
    return (un ? formes[0] : formes[formes.length - 1]).split('{n}').join(n);
  }
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // Chaque nature porte la couleur de la page où vivent ses données.
  const COULEUR = { roles: '#059669', taches: '#7c3aed', outils: '#ea580c', multiple: '#0d9488',
                    comptes: '#e11d48', users: '#e11d48' };
  const ICONE = { roles: 'fa-user-tie', taches: 'fa-list-check', outils: 'fa-screwdriver-wrench',
                  multiple: 'fa-layer-group', comptes: 'fa-users', users: 'fa-users' };
  const ORDRE = ['roles', 'outils', 'users', 'taches'];
  // Ce que la fenêtre propose dépend d'où elle s'ouvre (`CTX.pour`).
  const cartes = () => (CTX && CTX.pour === 'comptes' ? ['users'] : ['roles', 'taches', 'outils']);
  const modeComptes = () => !!(CTX && CTX.pour === 'comptes');
  const GARDABLES = new Set(['nouveau', 'partiel']);
  const EXT = /\.(xlsx|xlsm|csv)$/i;
  const MAX_FICHIERS = 8;
  let TITRE = '';   // le titre du gabarit, relevé à l'init et remis en sortant

  let CTX = null;
  let S = neuf();
  const dom = {};

  function neuf() {
    return {
      ecran: 'choix', type: null,
      fichiers: [], parts: [], enLecture: [],
      verifs: {}, enCours: {}, jetons: {},
      exclus: {}, choix: {}, parIA: {}, ignorees: {}, filtres: {},
      active: null, cibles: [], portee: 'active',
      occupe: null, erreur: null, resultat: null, quitter: false, ecranRendu: null,
      pour: null,      // 'comptes' quand la fenêtre s'ouvre depuis la page Comptes
      options: { creer_roles: false },
      rapport: null,   // rattachements proposés par l'IA, en attente de validation
      natures: {},     // ce qui a été RETENU du classement, par part
      examenCl: {},    // ce que l'IA avait proposé, pour rouvrir l'écran
      lecture: null,   // lecture d'une feuille par l'IA, en attente de validation
      examen: {},      // ce que l'IA a déjà examiné, par part et par portée
      deplie: {},      // correspondance des colonnes ouverte, par part
      natOuverte: {},  // « ce n'est pas ça ? » ouvert, par part
      charge: null,    // l'avancement du chargement : { lire, rapprocher, classer }
      ouverte: null,   // la section dépliée de l'écran « Vérifier »
      raOuverte: null, // l'activité dépliée de l'écran « Rattacher »
      actSel: {},      // l'activité du fichier ouverte à droite, par part
      actFiltre: {},   // ce qu'on cherche dans la colonne de gauche
      actRat: {},      // elle ne montre que ce qui reste à rattacher
      inverse: {},     // on part des activités VIDES, par part
      invFiltre: {},   // le filtre de cette liste, par part
      histo: null,     // historique chargé : { tout, carto, nom, lignes, deplies }
      histoRetour: 'choix',  // l'écran d'où on est venu le consulter
    };
  }

  // ── Petits outils ──────────────────────────────────────────────────
  const nature = ty => (CTX && CTX.natures && CTX.natures[ty]) || { champs: [] };
  const partActive = () => S.parts.find(p => p.id === S.active) || S.parts[0];
  const aConfirmer = p => !!(p && p.ambigu && !p.nature_choisie);
  // ⚠️ Une feuille dont la nature est AMBIGUË (« Nom | Description » : des
  // rôles ou des outils ?) n'est pas importée tant qu'on ne l'a pas dite :
  // « Tout importer » aurait sinon créé des presses à injecter comme rôles.
  const inclue = p => !!(p && cartes().includes(p.type) && p.reconnu && !S.ignorees[p.id]
                         && !aConfirmer(p));
  const exclus = p => (S.exclus[p.id] = S.exclus[p.id] || new Set());
  const listeDe = v => String(v || '').split(/[,;\n]/).map(x => x.trim()).filter(Boolean);
  const pourcent = x => F('pourcent', { n: Math.round(x * 100) });

  function gardees(p) {
    const v = S.verifs[p.id];
    if (!v) return [];
    const ex = exclus(p);
    return v.lignes.filter(l => GARDABLES.has(l.statut) && !ex.has(l._i)).map(l => l._i);
  }
  const nbGardees = p => (inclue(p) ? gardees(p).length : 0);
  const totalGardees = () => S.parts.reduce((n, p) => n + nbGardees(p), 0);

  // Ce qu'il ADVIENT d'une ligne : la même catégorie nourrit la pastille de la
  // ligne et le compteur qui la filtre — les deux disent la même chose.
  function issue(p, l) {
    if (GARDABLES.has(l.statut)) return exclus(p).has(l._i) ? 'ecartes' : 'ajoutes';
    return { present: 'deja', ignore: 'ecartes', a_rattacher: 'a_rattacher' }[l.statut] || 'invalide';
  }

  function compter(p, v) {
    const c = { tous: v.lignes.length, ajoutes: 0, deja: 0, ecartes: 0, a_rattacher: 0, invalide: 0 };
    v.lignes.forEach(l => { c[issue(p, l)] += 1; });
    return c;
  }

  function lettre(i) {
    let s = '';
    for (i += 1; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + (i - 1) % 26) + s;
    return s;
  }

  async function envoyer(url, corps, json) {
    const r = await fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: json ? { 'Content-Type': 'application/json' } : undefined,
      body: json ? JSON.stringify(corps) : corps,
    });
    let data = null;
    try { data = await r.json(); } catch (e) { /* réponse sans JSON */ }
    if (!r.ok) throw new Error((data && data.error) || L('err_reseau'));
    return data;
  }

  // ── Libellés qui dépendent de la nature (accords, pluriels) ─────────
  function libTuile(cat, ty, n) {
    return {
      roles: { tous: P('tu_tous_roles', n), ajoutes: P('tu_ajoutes_roles', n),
               deja: P('tu_deja_roles', n), ecartes: P('tu_ecartes_roles', n),
               invalide: P('tu_invalide_roles', n) },
      outils: { tous: P('tu_tous_outils', n), ajoutes: P('tu_ajoutes_outils', n),
                deja: P('tu_deja_outils', n), ecartes: P('tu_ecartes_outils', n),
                invalide: P('tu_invalide_outils', n) },
      taches: { tous: P('tu_tous_taches', n), ajoutes: P('tu_ajoutes_taches', n),
                deja: P('tu_deja_taches', n), ecartes: P('tu_ecartes_taches', n),
                invalide: P('tu_invalide_taches', n), a_rattacher: P('tu_rattacher_taches', n) },
      users: { tous: P('tu_tous_users', n), ajoutes: P('tu_ajoutes_users', n),
               deja: P('tu_deja_users', n), ecartes: P('tu_ecartes_users', n),
               invalide: P('tu_invalide_users', n) },
    }[ty][cat];
  }

  function libPastille(cat, ty, partiel) {
    const genre = {
      ajoutes: { roles: L('pas_ajoute_roles'), outils: L('pas_ajoute_outils'),
                 taches: L('pas_ajoute_taches'), users: L('pas_ajoute_users') },
      partiel: { roles: L('pas_partiel_roles'), outils: L('pas_partiel_outils'),
                 taches: L('pas_partiel_taches'), users: L('pas_partiel_users') },
      ecartes: { roles: L('pas_ecarte_roles'), outils: L('pas_ecarte_outils'),
                 taches: L('pas_ecarte_taches'), users: L('pas_ecarte_users') },
    };
    if (cat === 'ajoutes') return (partiel ? genre.partiel : genre.ajoutes)[ty];
    if (cat === 'ecartes') return genre.ecartes[ty];
    return { deja: L('pas_deja'), a_rattacher: L('pas_rattacher'), invalide: L('pas_corriger') }[cat];
  }

  // La confiance de l'IA se lit TOUJOURS de la même façon : trois traits et un mot.
  function jauge(conf) {
    const c = ['high', 'medium', 'low'].includes(conf) ? conf : 'medium';
    const mot = { high: L('conf_high'), medium: L('conf_medium'), low: L('conf_low') }[c];
    return `<span class="imh-jauge c-${c}" title="${esc(mot)}"><span class="imh-jauge-t"><i></i><i></i><i></i></span>${esc(mot)}</span>`;
  }

  // ══════════════════════════════════════════════════════════════════
  //  Ouvrir, fermer
  // ══════════════════════════════════════════════════════════════════
  function ouvrir(pour) {
    S = neuf();
    S.pour = pour === 'comptes' ? 'comptes' : null;
    CTX = null;     // l'entité active a pu changer depuis la dernière ouverture
    dom.racine.hidden = false;
    document.body.classList.add('imh-ouvert');
    rendre();
    chargerContexte();
    setTimeout(() => dom.fenetre.focus(), 30);
  }

  // Les écrans où un fichier est lu et pas encore importé : partir de là
  // demande confirmation.
  const EN_COURS = new Set(['chargement', 'rattacher', 'verifier']);

  function fermer(force) {
    // Rien n'est écrit avant « Importer » : partir est sans conséquence, mais
    // on ne jette pas une vérification en cours d'examen sur un clic égaré.
    if (!force && EN_COURS.has(S.ecran) && S.parts.length && S.occupe !== 'import') {
      S.quitter = true;
      rendrePied();
      return;
    }
    dom.racine.hidden = true;
    document.body.classList.remove('imh-ouvert');
    dom.corps.innerHTML = '';
    S = neuf();
  }

  async function chargerContexte() {
    try {
      const r = await fetch('/api/import/contexte' + (S.pour ? '?pour=' + S.pour : ''),
                            { credentials: 'same-origin' });
      if (!r.ok) throw new Error(L('err_reseau'));
      CTX = await r.json();
      porteeParDefaut();
      // Une seule nature : on entre directement sur le dépôt du fichier.
      if (modeComptes()) { S.type = 'users'; S.ecran = 'depot'; }
    } catch (e) {
      S.erreur = e.message || L('err_reseau');
    }
    rendre();
  }

  function porteeParDefaut() {
    const cibles = CTX.cibles || [];
    const active = cibles.find(c => c.active);
    S.cibles = active ? [active.id] : (cibles[0] ? [cibles[0].id] : []);
    S.portee = active ? 'active' : 'choisir';
  }

  // ══════════════════════════════════════════════════════════════════
  //  Rendu
  // ══════════════════════════════════════════════════════════════════
  function rendre() {
    if (!dom.racine || dom.racine.hidden) return;
    const haut = dom.corps.scrollTop;
    const vue = S.ecran + (S.lecture ? ':lecture' : '')
      + (S.confirme ? ':confirme' : '');
    dom.fenetre.style.setProperty('--tc', COULEUR[S.type] || '#db2777');
    dom.fenetre.dataset.ecran = S.ecran;
    rendreTete();
    const ecran = { choix: ecranChoix, depot: ecranDepot, chargement: ecranChargement,
                    rattacher: ecranRattacher, verifier: ecranVerifier,
                    fin: ecranFin, historique: ecranHistorique }[S.ecran];
    dom.corps.innerHTML = erreurHtml() + ecran();
    rendrePied();
    dom.corps.scrollTop = S.ecranRendu === vue ? haut : 0;
    S.ecranRendu = vue;
  }

  function rendreTete() {
    // ⚠️ L'historique n'est pas une ÉTAPE : on ne le traverse pas pour
    // importer, on le consulte. Laisser le rail affiché ferait croire qu'on a
    // quitté le parcours en cours de route.
    if (S.ecran === 'historique') {
      dom.etapes.innerHTML = '';
      dom.titre.textContent = L('h_titre');
      dom.sous.textContent = (S.histo && S.histo.tout)
        ? L('h_toutes') : ((S.histo && S.histo.nom) || L('h_sous'));
      dom.logo.innerHTML = '<i class="fa-solid fa-clock-rotate-left"></i>';
      return;
    }
    // ⚠️ Le titre est rendu par le gabarit : on le remet tel quel en sortant,
    // sinon la fenêtre garderait « Historique » pour importer.
    dom.titre.textContent = TITRE;
    dom.logo.innerHTML = `<i class="fa-solid ${S.type ? ICONE[S.type] : 'fa-file-import'}"></i>`;
    /* ⚠️⚠️ LE CHARGEMENT N'EST PAS UNE ÉTAPE DU RAIL : on ne le traverse pas,
       on l'attend. L'y montrer ferait croire qu'il y a quelque chose à y
       faire — or c'est précisément le moment où il n'y a rien à faire. */
    if (S.ecran === 'chargement') {
      dom.etapes.innerHTML = '';
      dom.sous.textContent = L('ch_sous');
      return;
    }
    // Sans choix de nature, l'étape « Nature » n'existe pas : une étape déjà
    // franchie avant d'avoir rien fait se lit comme une étape sautée.
    // ⚠️ Et « Rattacher » ne paraît QUE si ce fichier a quelque chose à
    // rattacher : un palier qu'on ne visitera jamais n'est pas un palier.
    const ecrans = [];
    const etapes = [];
    if (!modeComptes()) { ecrans.push('choix'); etapes.push(L('etape_nature')); }
    ecrans.push('depot'); etapes.push(L('etape_fichier'));
    if (aRattacher()) { ecrans.push('rattacher'); etapes.push(L('etape_rattacher')); }
    ecrans.push('verifier'); etapes.push(L('etape_verif'));
    ecrans.push('fin'); etapes.push(L('etape_import'));
    const i = ecrans.indexOf(S.ecran);
    dom.etapes.innerHTML = etapes.map((lib, j) => {
      const cl = j < i ? 'fait' : (j === i ? 'ici' : '');
      const puce = j < i ? '<i class="fa-solid fa-check"></i>' : String(j + 1);
      return `<li class="${cl}"${j === i ? ' aria-current="step"' : ''}><span>${puce}</span><em>${esc(lib)}</em></li>`;
    }).join('');
    const sous = {
      choix: L('sous_choix'),
      depot: S.type ? F('sous_depot', { x: nature(S.type).nom }) : '',
      rattacher: L('sous_rattacher'),
      verifier: S.lecture ? L('sous_ia') : L('sous_revue'),
      fin: L('sous_fin'),
    }[S.ecran];
    dom.sous.textContent = sous || '';
  }


  function erreurHtml() {
    if (!S.erreur) return '';
    return `<div class="imh-erreur" role="alert"><i class="fa-solid fa-circle-exclamation"></i>
      <span>${esc(S.erreur)}</span>
      <button type="button" data-action="erreur-ok" aria-label="${esc(L('fermer'))}"><i class="fa-solid fa-xmark"></i></button></div>`;
  }

  // ── 1 · Choisir la nature ──────────────────────────────────────────
  function ecranChoix() {
    if (!CTX) return S.erreur ? '' : `<div class="imh-attente"><i class="fa-solid fa-circle-notch fa-spin"></i></div>`;
    return `<div class="imh-choix">
      <div class="imh-cartes">${cartes().map(carte).join('')}</div>
      ${modeComptes() ? '' : carteMultiple()}
      ${modeComptes() ? '' : entreeHistorique()}
    </div>`;
  }

  const puce = c => `<span class="imh-puce${c.requis ? ' is-requis' : ''}">${esc(c.label)}</span>`;

  function carte(ty, i) {
    const n = nature(ty), ok = !!CTX.peut;
    return `<button type="button" class="imh-carte" data-type="${ty}" style="--tc:${COULEUR[ty]};--i:${i}"${ok ? '' : ' disabled'}>
      <span class="imh-carte-haut">
        <span class="imh-carte-ic"><i class="fa-solid ${ICONE[ty]}"></i></span>
        <span class="imh-carte-go" aria-hidden="true"><i class="fa-solid fa-arrow-right"></i></span>
      </span>
      <span class="imh-carte-t">${esc(n.nom)}</span>
      <span class="imh-carte-d">${esc(n.desc)}</span>
      <span class="imh-carte-champs">${n.champs.map(puce).join('')}</span>
      <span class="imh-carte-portee"><i class="fa-solid ${ty === 'users' ? 'fa-globe' : 'fa-map-location-dot'}"></i>${esc(n.portee)}</span>
      ${ok ? '' : `<span class="imh-carte-verrou"><i class="fa-solid fa-lock"></i>${esc(ty === 'users' ? L('verrou_comptes') : L('verrou_cartos'))}</span>`}
    </button>`;
  }

  function carteMultiple() {
    const n = nature('multiple'), ok = !!CTX.peut;
    const ics = cartes().map(ty => `<span style="--tc:${COULEUR[ty]}"><i class="fa-solid ${ICONE[ty]}"></i></span>`).join('');
    return `<button type="button" class="imh-carte imh-carte--multi" data-type="multiple" style="--tc:${COULEUR.multiple};--i:3"${ok ? '' : ' disabled'}>
      <span class="imh-multi-ics" aria-hidden="true">${ics}</span>
      <span class="imh-multi-txt">
        <span class="imh-carte-t">${esc(n.nom)}</span>
        <span class="imh-carte-d">${esc(n.desc)}</span>
      </span>
      <span class="imh-carte-portee"><i class="fa-solid fa-sitemap"></i>${esc(n.portee)}</span>
      <span class="imh-carte-go" aria-hidden="true"><i class="fa-solid fa-arrow-right"></i></span>
    </button>`;
  }

  // ── 2 · Déposer le fichier ─────────────────────────────────────────
  function ecranDepot() {
    const ty = S.type, multi = ty === 'multiple', n = nature(ty);
    const lecture = S.occupe === 'lecture';
    const attendu = multi
      ? `<span class="imh-attendu-t">${esc(L('multi_reconnues'))}</span>` + cartes().map(t =>
          `<span class="imh-puce is-type" style="--tc:${COULEUR[t]}"><i class="fa-solid ${ICONE[t]}"></i>${esc(nature(t).nom)}</span>`).join('')
      : `<span class="imh-attendu-t">${esc(L('colonnes_reconnues'))}</span>${n.champs.map(puce).join('')}
         <span class="imh-attendu-leg"><i></i>${esc(L('obligatoire'))}</span>`;
    return `<div class="imh-depot">
      <label class="imh-zone${lecture ? ' is-lecture' : ''}" tabindex="0">
        <input type="file" id="imh-input" accept=".xlsx,.xlsm,.csv"${multi ? ' multiple' : ''} hidden${lecture ? ' disabled' : ''}>
        ${lecture ? zoneLecture() : zoneRepos(multi)}
      </label>
      <div class="imh-attendu">${attendu}</div>
      <div class="imh-depot-bas">
        <a class="imh-lien" href="/api/import/modele/${ty}" download><i class="fa-solid fa-file-arrow-down"></i>${esc(multi ? L('modele_multi') : L('modele'))}</a>
        ${CTX.ia ? `<span class="imh-astuce"><i class="fa-solid fa-wand-magic-sparkles"></i>${esc(L('astuce_ia'))}</span>` : ''}
      </div>
    </div>`;
  }

  function zoneRepos(multi) {
    return `<span class="imh-zone-ic"><i class="fa-solid fa-file-arrow-up"></i></span>
      <strong class="imh-zone-t">${esc(multi ? L('zone_titre_multi') : L('zone_titre'))}</strong>
      <span class="imh-zone-s">${esc(L('zone_ou'))} <u>${esc(L('zone_parcourir'))}</u></span>
      <small class="imh-zone-f">.xlsx · .xlsm · .csv — ${esc(F('zone_max', { n: CTX.max_mo }))}</small>`;
  }

  function zoneLecture() {
    const noms = S.enLecture.map(n => `<span><i class="fa-solid fa-file-excel"></i>${esc(n)}</span>`).join('');
    return `<span class="imh-zone-ic is-anime"><i class="fa-solid fa-file-lines"></i></span>
      <strong class="imh-zone-t">${esc(L('lecture'))}</strong>
      <span class="imh-zone-fichiers">${noms}</span>
      <span class="imh-barre"><span></span></span>`;
  }

  // ── 3 · Vérifier ───────────────────────────────────────────────────
  // ══════════════════════════════════════════════════════════════════
  //  ① LE CHARGEMENT — l'IA travaille ICI, une fois
  // ══════════════════════════════════════════════════════════════════
  /* ⚠️⚠️ ON NE QUITTE PAS CET ÉCRAN avant que l'IA ait répondu.
     Avant, la fenêtre de vérification s'ouvrait aussitôt et l'IA se demandait
     par DEUX boutons — « Rapprocher avec l'IA » et « Classer avec l'IA » —
     qu'on oublie. Elle travaille donc ici, une fois, et l'écran suivant est
     déjà prêt : il n'y a plus un seul bouton pour la demander.
     ⚠️ Prix assumé : le dépôt prend quelques secondes de plus. C'est le MÊME
     temps qu'avant, simplement passé AVANT l'écran au lieu de pendant. */
  function ecranChargement() {
    const c = S.charge || {};
    const pas = [['lire', L('ch_lire'),
                  c.lu ? F('ch_lu', { l: c.lu.lignes, a: c.lu.activites }) : L('ch_lire_d')]];
    if (CTX && CTX.ia) {
      pas.push(['rapprocher', L('ch_rapprocher'),
                c.rapprochees == null ? L('ch_rapprocher_d')
                  : F('ch_rapprochees', { n: c.rapprochees, t: c.aRapprocher })]);
      pas.push(['classer', L('ch_classer'),
                c.classes == null ? L('ch_classer_d') : P('ch_classes', c.classes)]);
    }
    const ligne = ([cle, nom, dit]) => {
      const etat = c[cle] || 'attend';
      const ic = etat === 'fait' ? 'fa-check'
        : (etat === 'cours' ? 'fa-circle-notch fa-spin' : 'fa-regular fa-circle');
      return `<div class="imh-ch-l is-${etat}">
        <span class="imh-ch-p"><i class="fa-solid ${ic}"></i></span>
        <span class="imh-ch-t"><strong>${esc(nom)}</strong><small>${esc(dit)}</small></span>
      </div>`;
    };
    return `<div class="imh-ch">
      <div class="imh-ch-h">
        <strong>${esc(L('ch_titre'))}</strong>
        <span>${esc(((S.fichiers || [])[0] || {}).name || '')}</span>
      </div>
      <div class="imh-ch-b">${pas.map(ligne).join('')}</div>
      <p class="imh-ch-n">${esc(L('ch_ne_fermez'))}</p>
    </div>`;
  }

  // ══════════════════════════════════════════════════════════════════
  //  ② RATTACHER — une seule question
  // ══════════════════════════════════════════════════════════════════
  const partsTaches = () => S.parts.filter(p => p.type === 'taches' && inclue(p));

  // Les activités du fichier sur lesquelles il reste une décision : celles
  // qui n'ont AUCUNE correspondance, et celles que l'IA a rapprochées — on
  // vérifie les secondes autant qu'on remplit les premières.
  function aDecider(p) {
    const v = S.verifs[p.id];
    const parIA = S.parIA[p.id] || {};
    return ((v && v.groupes) || []).filter(
      g => g.mode === 'a_rattacher' || estParIA(g, parIA));
  }

  const aRattacher = () => partsTaches().some(p => aDecider(p).length > 0);

  const sansCorrespondance = () => partsTaches().reduce((out, p) => out.concat(
    (((S.verifs[p.id] || {}).groupes) || []).filter(g => g.mode === 'a_rattacher')), []);

  /* ⚠️ LA LISTE EST FIGÉE à l'entrée de l'étape. Remplir une activité la
     ferait sortir de `aDecider`, et toutes les suivantes remonteraient sous
     le pointeur — le piège déjà payé sur l'écran de classement. On relève
     donc les noms une fois, et on les garde. */
  function figerRattacher() {
    S.raFige = {};
    partsTaches().forEach(p => {
      S.raFige[p.id] = aDecider(p).map(g => g.activite_fichier);
    });
  }

  /* ⚠️⚠️ CET ÉCRAN EST LE COMPTE RENDU DE L'IA. Elle applique au chargement
     ce dont elle est sûre ; chaque rapprochement porte ici sa raison et se
     corrige d'un clic, et ce dont elle doute arrive VIDE. La règle « rien de
     ce que propose l'IA ne touche la liste sans compte rendu » tient donc —
     au bon endroit, et sans bouton. */
  function ecranRattacher() {
    const parts = partsTaches();
    const p0 = parts[0];
    if (p0 && S.inverse[p0.id]) {
      const v = S.verifs[p0.id] || { groupes: [] };
      return panneauInverse(p0, v, v.groupes.filter(g => g.mode === 'a_rattacher'));
    }
    const fige = S.raFige || {};
    const blocs = parts.map(p => {
      const v = S.verifs[p.id];
      if (!v) return '';
      const noms = fige[p.id] || aDecider(p).map(g => g.activite_fichier);
      const lignes = noms
        .map(n => v.groupes.find(g => g.activite_fichier === n))
        .filter(Boolean)
        .map(g => ligneRattacher(p, g, v))
        .join('');
      if (!lignes) return '';
      const tete = parts.length > 1
        ? `<div class="imh-ra-feuille"><i class="fa-regular fa-file-excel"></i>${esc(p.feuille || p.fichier)}</div>` : '';
      return `<div data-part-id="${esc(p.id)}">${tete}${lignes}</div>`;
    }).join('');
    const reste = sansCorrespondance();
    const ia = parts.reduce((n, p) => n + aDecider(p).filter(
      g => estParIA(g, S.parIA[p.id] || {})).length, 0);
    return `<div class="imh-ra-z">
      <div class="imh-ra-q">
        <span class="imh-ra-ic"><i class="fa-solid fa-link-slash"></i></span>
        <div class="imh-ra-dit">
          <h3>${esc(P('ra_titre', (S.raFige ? Object.keys(fige).reduce((n, k) => n + fige[k].length, 0) : 0) || aDecider(p0 || {}).length))}</h3>
          <p>${esc(L('ra_sous'))}${ia ? ` <strong>${esc(P('ra_ia', ia))}</strong>` : ''}</p>
        </div>
        ${reste.length ? `<button type="button" class="imh-btn-sec is-petit" data-action="inverse"><i class="fa-solid fa-right-left"></i>${esc(L('inv_bouton'))}</button>` : ''}
      </div>
      <div class="imh-ra-liste">${blocs || `<div class="imh-vide"><i class="fa-regular fa-circle-check"></i>${esc(L('ra_rien'))}</div>`}</div>
    </div>`;
  }

  function ligneRattacher(p, g, v) {
    const ia = estParIA(g, S.parIA[p.id] || {}) ? S.parIA[p.id][g.activite_fichier] : null;
    const e = etatActivite(g, ia);
    const cle = p.id + '|' + g.activite_fichier;
    const ouv = S.raOuverte === cle;
    const nom = g.activite_fichier || L('sans_activite');
    const meta = [P('n_taches', g.lignes.length),
                  g.garant ? F('garant', { x: g.garant }) : ''].filter(Boolean).join(' · ');
    return `<div class="imh-ra ${e.cl}${ouv ? ' est-ouvert' : ''}">
      <div class="imh-ra-t">
        <span class="imh-ra-s">${e.signe}</span>
        <span class="imh-ra-n"><strong>${esc(nom)}</strong><small>${esc(meta)}</small></span>
        <i class="fa-solid fa-arrow-right-long imh-ra-fl" aria-hidden="true"></i>
        <span class="imh-ra-d">
          ${selectActivite(g, v)}
          <span class="imh-leg ${e.cl}"><span>${esc(e.txt)}</span>${e.conf ? jauge(e.conf) : ''}${e.raison ? `<em>${esc(e.raison)}</em>` : ''}</span>
        </span>
        <button type="button" class="imh-ra-v" data-ra-voir="${esc(cle)}" aria-expanded="${ouv}">
          <i class="fa-solid fa-chevron-${ouv ? 'up' : 'down'}"></i>${esc(L('ra_voir'))}</button>
      </div>
      ${ouv ? `<div class="imh-ra-l">${g.lignes.map(
        l => `<span>${esc(l.tache || '—')}</span>`).join('')}</div>` : ''}
    </div>`;
  }

  // ══════════════════════════════════════════════════════════════════
  //  ③ VÉRIFIER — le récapitulatif, et TOUT le détail replié
  // ══════════════════════════════════════════════════════════════════
  /* ⚠️ « Pour un user qui ne connaît rien, arriver là-dessus c'est ingérable
     à comprendre. » Cet écran ne montre donc plus que ce qui va s'écrire —
     trois chiffres et ce qui part avec — et range le reste derrière des
     sections repliées : on n'ouvre que ce qu'on vient relire. */
  function ecranVerifier() {
    if (S.confirme) return blocConfirme();
    const p = partActive();
    if (S.lecture && p) return tetePart(S.lecture.part) + blocLecture(S.lecture.part);
    if (!S.cibles.length && !modeComptes()) {
      return blocPortee() + `<div class="imh-vide"><i class="fa-solid fa-map-location-dot"></i>${esc(L('choisir_carto'))}</div>`;
    }
    return `<div class="imh-ve">${blocRecap()}${sectionsVerifier()}</div>`;
  }

  // Ce qui va s'écrire : trois chiffres, et ce qui part avec.
  function blocRecap() {
    let ajoutes = 0, deja = 0, acts = 0;
    const apporte = { roles: 0, outils: 0, competences: 0 };
    let sav = 0, sf = 0;
    S.parts.filter(inclue).forEach(p => {
      const v = S.verifs[p.id];
      if (!v) return;
      const c = compter(p, v);
      ajoutes += c.ajoutes; deja += c.deja;
      acts += (v.groupes || []).length;
      const a = v.apporte || {};
      apporte.roles += a.roles || 0;
      apporte.outils += a.outils || 0;
      const n = naturesDe(p);
      const libs = libellesCompetences(p);
      sav += libs.filter(x => n[x] === 'savoir').length;
      sf += libs.filter(x => n[x] === 'savoir_faire').length;
      apporte.competences += libs.filter(x => n[x] !== 'savoir' && n[x] !== 'savoir_faire').length;
    });
    const chiffre = (v, lib, cl) => `<span class="imh-ve-c ${cl}"><b>${v}</b><span>${esc(lib)}</span></span>`;
    const puce = (n, lib, cl) => n ? `<span class="imh-ve-p ${cl}">${esc(P(lib, n))}</span>` : '';
    const avec = puce(apporte.roles, 'ap_roles', 'p-rol') + puce(apporte.outils, 'ap_outils', 'p-out')
      + puce(sav, 'cl_n_savoir', 'p-sav') + puce(sf, 'cl_n_savoir_faire', 'p-sf')
      + puce(apporte.competences, 'ap_competences', 'p-cmp');
    return `<div class="imh-ve-r">
      <div class="imh-ve-h">
        ${chiffre(ajoutes, L('ve_ajoutees'), 'c-ok')}
        ${chiffre(deja, L('ve_deja'), 'c-gris')}
        ${chiffre(acts, L('ve_activites'), '')}
        <span class="imh-ve-sp"></span>
        ${blocPortee()}
      </div>
      ${avec ? `<div class="imh-ve-a"><span class="imh-mini">${esc(L('ve_avec'))}</span>${avec}</div>` : ''}
    </div>`;
  }

  // ⚠️ Une section vide ne se déplie pas : elle ne paraît pas du tout.
  function sectionsVerifier() {
    const parts = S.parts.filter(inclue);
    const soucis = S.parts.filter(p => !inclue(p) && !S.ignorees[p.id]);
    const total = parts.reduce((n, p) => n + ((S.verifs[p.id] || {}).lignes || []).length, 0);
    const acts = parts.reduce((n, p) => n + (((S.verifs[p.id] || {}).groupes) || []).length, 0);
    const libs = parts.reduce((n, p) => n + libellesCompetences(p).length, 0);
    const doute = parts.reduce((n, p) => {
      const ex = S.examenCl[p.id] || {};
      return n + libellesCompetences(p).filter(x => ex[x] && ex[x].confiance === 'low').length;
    }, 0);
    const dehors = sansCorrespondance();
    const nDehors = dehors.reduce((n, g) => n + g.lignes.length, 0);
    const S_ = [];
    if (S.type === 'multiple' || soucis.length) {
      S_.push(['feuilles', 'fa-layer-group', 's-vio', L('ve_sec_feuilles'),
               L('ve_sec_feuilles_d'), String(S.parts.length),
               soucis.length ? 'm-warn' : 'm-gris', blocFeuilles]);
    }
    if (total) {
      S_.push(['lignes', 'fa-list-check', 's-vio',
               F('ve_sec_lignes', { a: acts, t: total }), L('ve_sec_lignes_d'),
               String(total), 'm-gris', blocLignes]);
    }
    if (libs) {
      S_.push(['savoirs', 'fa-wand-magic-sparkles', 's-ia', L('ve_sec_ia'),
               L('ve_sec_ia_d'), doute ? P('ve_a_verifier', doute) : P('ch_classes', libs),
               doute ? 'm-warn' : 'm-gris', blocSavoirs]);
    }
    if (dehors.length) {
      S_.push(['dehors', 'fa-link-slash', 's-amb', L('ve_sec_dehors'),
               P('ra_titre', dehors.length), P('n_taches', nDehors), 'm-warn', blocDehors]);
    }
    return S_.map(([cle, ic, scl, titre, sous, marque, mcl, corps]) => {
      const ouv = S.ouverte === cle;
      return `<div class="imh-sec${ouv ? ' est-ouvert' : ''}">
        <button type="button" class="imh-sec-t" data-section="${cle}" aria-expanded="${ouv}">
          <span class="imh-sec-ic ${scl}"><i class="fa-solid ${ic}"></i></span>
          <span class="imh-sec-d"><strong>${esc(titre)}</strong><small>${esc(sous)}</small></span>
          <span class="imh-sec-m ${mcl}">${esc(marque)}</span>
          <i class="fa-solid fa-chevron-${ouv ? 'up' : 'down'} imh-sec-ch"></i>
        </button>
        ${ouv ? `<div class="imh-sec-b">${corps()}</div>` : ''}
      </div>`;
    }).join('');
  }

  function blocFeuilles() {
    const p = partActive();
    const chips = S.parts.map(x => {
      const on = x.id === S.active;
      const ic = ICONE[x.type] || 'fa-question';
      const etat = S.ignorees[x.id] ? 'est-off' : (inclue(x) ? '' : 'est-souci');
      return `<button type="button" class="imh-fe ${etat}${on ? ' on' : ''}" data-part="${esc(x.id)}"
          style="--tc:${COULEUR[x.type] || '#94a3b8'}">
        <i class="fa-solid ${ic}"></i><strong>${esc(x.feuille || x.fichier)}</strong>
        <small>${esc(x.reconnu ? P('n_lignes', x.lignes.length) : L('nature_inconnue'))}</small></button>`;
    }).join('');
    const depot = `<label class="imh-fe imh-fe-plus"><i class="fa-solid fa-plus"></i>
      <strong>${esc(L('ajouter_fichiers'))}</strong>
      <input type="file" data-role="ajout" multiple accept=".xlsx,.xlsm,.csv,.tsv" hidden></label>`;
    return `<div class="imh-fes">${chips}${depot}</div>${p ? tetePart(p) + corpsPart(p) : ''}`;
  }

  function blocLignes() {
    return S.parts.filter(inclue).map(p => {
      const v = S.verifs[p.id];
      if (!v || !v.lignes.length) return '';
      const filtre = S.filtres[p.id] || 'tous';
      const tete = S.parts.filter(inclue).length > 1
        ? `<div class="imh-ra-feuille"><i class="fa-regular fa-file-excel"></i>${esc(p.feuille || p.fichier)}</div>` : '';
      const corps = p.type === 'taches'
        ? (v.groupes || []).map(g => groupeLignes(p, g, filtre)).join('')
        : listePlate(p, v, filtre);
      return `<div data-part-id="${esc(p.id)}">${tete}${tuiles(p, v, filtre)}${corps}</div>`;
    }).join('');
  }

  // Les tâches se lisent par activité : c'est à l'activité qu'on les rattache.
  function groupeLignes(p, g, filtre) {
    const lignes = g.lignes.filter(l => filtre === 'tous' || issue(p, l) === filtre);
    if (!lignes.length) return '';
    const ia = estParIA(g, S.parIA[p.id] || {}) ? S.parIA[p.id][g.activite_fichier] : null;
    const e = etatActivite(g, ia);
    return `<section class="imh-gl ${e.cl}">
      <div class="imh-gl-t">
        <span class="imh-ra-s">${e.signe}</span>
        <strong>${esc(g.activite_fichier || L('sans_activite'))}</strong>
        <i class="fa-solid fa-arrow-right-long" aria-hidden="true"></i>
        <span class="imh-gl-c">${esc(g.choix || L('choisir_activite'))}</span>
        <span class="imh-gl-sp"></span>
        <span class="imh-g-n">${esc(P('n_taches', g.lignes.length))}</span>
      </div>
      <div class="imh-liste">${lignes.map(l => ligne(p, l)).join('')}</div>
    </section>`;
  }

  const SAVOIRS_MONTRES = 40;

  function blocSavoirs() {
    const parts = partsTaches();
    const plusieurs = parts.length > 1;
    let reste = 0;
    const blocs = parts.map(p => {
      const libs = libellesCompetences(p);
      if (!libs.length) return '';
      const n = naturesDe(p);
      const ex = S.examenCl[p.id] || {};
      // ⚠️ Ce dont l'IA DOUTE arrive EN TÊTE : c'est ce qu'on vient corriger.
      const rang = { low: 0, medium: 1, high: 2 };
      const ordre = libs.slice().sort((a, b) =>
        (ex[a] ? rang[ex[a].confiance] : 3) - (ex[b] ? rang[ex[b].confiance] : 3));
      reste += Math.max(0, ordre.length - SAVOIRS_MONTRES);
      const lignes = ordre.slice(0, SAVOIRS_MONTRES).map(x => {
        const pr = ex[x];
        const choisi = n[x] || 'competence';
        const boutons = CL_NATURES.map(nat =>
          `<button type="button" class="imh-cl-b${choisi === nat ? ' on' : ''}" data-action="ve-nature" data-lib="${esc(x)}" data-nat="${nat}">${esc(libNature(nat))}</button>`).join('');
        return `<div class="imh-sv">
          <span class="imh-sv-n"><strong>${esc(x)}</strong>${pr && pr.raison ? `<small>${esc(pr.raison)}</small>` : ''}</span>
          ${pr && pr.confiance === 'low' ? `<span class="imh-sv-d">${esc(L('ve_doute'))}</span>` : ''}
          <span class="imh-cl-seg" role="group" aria-label="${esc(x)}">${boutons}</span>
        </div>`;
      }).join('');
      const tete = plusieurs
        ? `<div class="imh-ra-feuille"><i class="fa-regular fa-file-excel"></i>${esc(p.feuille || p.fichier)}</div>` : '';
      return `<div data-part-id="${esc(p.id)}">${tete}${lignes}</div>`;
    }).join('');
    return blocs + (reste > 0 ? `<p class="imh-sec-plus">${esc(P('ve_reste', reste))}</p>` : '');
  }


  function blocDehors() {
    return `<ul class="imh-deh">${sansCorrespondance().map(g =>
      `<li><strong>${esc(g.activite_fichier || L('sans_activite'))}</strong>
        <span>${esc(P('n_taches', g.lignes.length))}</span></li>`).join('')}
      </ul><p class="imh-sec-plus">${esc(L('ve_dehors_d'))}</p>`;
  }
  // Combien de lignes ne partiront PAS, et sous quels noms. Seules les
  // tâches ont un rattachement à faire : un rôle ou un outil n'a pas
  // d'activité à retrouver.
  const CONFIRME_NOMMES = 8;
  function laissesDeCote() {
    const noms = [];
    let lignes = 0;
    S.parts.forEach(p => {
      if (!inclue(p) || p.type !== 'taches') return;
      const v = S.verifs[p.id];
      ((v && v.groupes) || []).forEach(g => {
        if (g.mode !== 'a_rattacher') return;
        const n = (g.lignes || []).length;
        noms.push({ nom: g.activite_fichier, n });
        lignes += n;
      });
    });
    return { noms, lignes };
  }

  // ⚠️ On ne BLOQUE pas l'import : refuser 60 tâches parce que 3 ne
  // s'apparient pas serait un recul, et l'historique, l'écran de vérification
  // et la lecture « dans l'autre sens » sont tous bâtis pour qu'on revienne
  // finir. Mais le bouton n'était conditionné par RIEN — on nomme donc ce qui
  // restera dehors, juste avant d'écrire.
  function blocConfirme() {
    const c = S.confirme;
    const montres = c.noms.slice(0, CONFIRME_NOMMES);
    const reste = c.noms.length - montres.length;
    return `<div class="imh-confirme">
      <div class="imh-cf-tete">
        <span class="imh-cf-ic"><i class="fa-solid fa-link-slash"></i></span>
        <div class="imh-cf-dit">
          <h3>${esc(P('cf_titre', c.lignes))}</h3>
          <p>${esc(L('cf_sous'))}</p>
        </div>
      </div>
      <ul class="imh-cf-l">
        ${montres.map(o => `<li><span class="imh-cf-nom">${esc(o.nom)}</span><span class="imh-cf-n">${esc(P('n_taches', o.n))}</span></li>`).join('')}
        ${reste > 0 ? `<li class="imh-cf-plus">${esc(P('cf_plus', reste))}</li>` : ''}
      </ul>
      <p class="imh-cf-pied"><i class="fa-solid fa-file-import"></i>${esc(P('cf_garder', totalGardees()))}</p>
    </div>`;
  }

  // Ce qu'on montre pour une feuille, par ordre de priorité : ce que l'IA
  // attend qu'on valide, puis ce qui empêche de l'importer, puis la liste.
  // Ce qui reste à régler sur une feuille : sa nature est ambiguë, elle
  // n'est pas reconnue, c'est une liste de personnes, ou on l'a écartée.
  // Le reste de la feuille vit dans le récapitulatif, pas ici.
  function corpsPart(p) {
    if (S.ignorees[p.id]) return blocIgnoree();
    if (p.type === 'comptes') return blocComptes(p);
    if (aConfirmer(p)) return blocAmbigu(p) + blocSource(p);
    if (!p.type || !p.reconnu) return blocNonReconnu(p);
    return '';
  }


  /* ⚠️⚠️ MESURÉ AVANT DE REDESSINER. L'écran empilait HUIT bandes avant la
     moindre donnée — en-tête 42 + correspondance 43 + portée 58 + « apporte »
     45 + compteurs 62 + rapprocher 65 + autre sens 41 + classement 65, plus
     les écarts : 704 px dans un corps qui en montre 703. On ouvrait l'écran
     de vérification SANS VOIR UNE SEULE TÂCHE.
     Tout ce qui n'est pas une décision tient désormais sur UNE ligne : le
     titre nomme la FEUILLE (et non « Tâches », qui n'est ni le nom du fichier
     ni celui de l'onglet), la nature devient un bouton qui se conteste — il a
     remplacé le lien « Ce n'est pas ça ? », qui occupait une bande à lui —,
     le nom du fichier et le nombre de lignes passent en méta, et la
     destination se règle à droite. */
  function tetePart(p) {
    const multi = S.type === 'multiple';
    const fige = !!S.lecture;
    const feuille = p.n_feuilles > 1 || !p.reconnu ? p.feuille : (p.feuille || p.fichier);
    const titre = p.type === 'comptes' ? L('cpt_rail')
      : (p.type ? nature(p.type).nom : L('nature_inconnue'));
    // La nature se conteste d'un clic : en import multiple elle se relit,
    // sinon c'est le fichier qu'on reprend.
    const badge = p.reconnu && !fige && p.type !== 'comptes'
      ? `<button type="button" class="imh-tp-nat" data-action="${multi ? 'deplier-nature' : 'autre-fichier'}"
            style="--tc:${COULEUR[p.type] || '#94a3b8'}"
            title="${esc(multi ? L('pas_la_bonne_nature') : L('autre_fichier'))}"><i class="fa-solid ${ICONE[p.type]}"></i>${esc(titre)}</button>`
      : `<span class="imh-tp-nat is-fixe"><i class="fa-solid ${ICONE[p.type] || 'fa-question'}"></i>${esc(titre)}</span>`;
    const meta = [p.fichier, p.reconnu ? P('n_lignes', p.lignes.length) : ''].filter(Boolean).join(' · ');
    const natures = multi && !S.ignorees[p.id] && !fige && p.type !== 'comptes' && S.natOuverte[p.id]
      ? `<div class="imh-nats">${boutonsNature(p, false)}</div>` : '';
    // Une feuille de personnes n'est déjà pas importée : offrir de « ne pas
    // l'importer » laisserait croire qu'elle le serait.
    const ignorer = multi && !fige && p.type !== 'comptes'
      ? `<button type="button" class="imh-btn-lien" data-action="ignorer"><i class="fa-solid ${S.ignorees[p.id] ? 'fa-rotate-left' : 'fa-eye-slash'}"></i>${esc(S.ignorees[p.id] ? L('reprendre_feuille') : L('ignorer_feuille'))}</button>`
      : '';
    return `<div class="imh-tp">
      <strong class="imh-tp-f" title="${esc(feuille)}">${esc(feuille)}</strong>
      ${badge}
      <span class="imh-tp-src" title="${esc(meta)}">${esc(meta)}</span>
      ${p.reconnu && !fige ? blocSource(p) : ''}
      ${ignorer}
    </div>${natures}`;
  }
  // Import multiple : la nature se corrige d'un clic, la feuille est relue.
  function boutonsNature(p, tous) {
    const doute = aConfirmer(p);
    return cartes().map(ty => {
      const on = !tous && p.type === ty && !doute;
      return `<button type="button" class="imh-nat${on ? ' on' : ''}" data-comme="${ty}" style="--tc:${COULEUR[ty]}"${on || S.occupe ? ' disabled' : ''} aria-pressed="${on}"><i class="fa-solid ${ICONE[ty]}"></i>${esc(nature(ty).nom)}</button>`;
    }).join('');
  }

  function blocAmbigu(p) {
    const [a, b] = p.ambigu;
    const choix = p.ambigu.map(ty => `<button type="button" class="imh-amb-b" data-comme="${ty}" style="--tc:${COULEUR[ty]}"${S.occupe ? ' disabled' : ''}>
        <span class="imh-carte-ic"><i class="fa-solid ${ICONE[ty]}"></i></span>
        <span><strong>${esc(nature(ty).nom)}</strong><small>${esc(nature(ty).desc)}</small></span>
      </button>`).join('');
    return `<div class="imh-amb">
      <div class="imh-amb-t"><span class="imh-nr-ic"><i class="fa-solid fa-circle-question"></i></span>
        <div><h3>${esc(F('ambigu_titre', { a: nature(a).nom, b: nature(b).nom }))}</h3>
        <p>${esc(L('ambigu_texte'))}</p></div></div>
      <div class="imh-amb-choix">${choix}</div>
    </div>`;
  }

  // Une liste de collaborateurs : elle se reconnaît, et se renvoie ailleurs.
  function blocComptes(p) {
    const c = CTX.comptes || {};
    const lien = c.peut
      ? `<a class="imh-btn-sec" href="${esc(c.url)}" target="_blank" rel="noopener"><i class="fa-solid fa-arrow-up-right-from-square"></i>${esc(L('cpt_lien'))}</a>`
      : '';
    const autre = S.type === 'multiple'
      ? `<div class="imh-nats"><span class="imh-mini">${esc(L('cpt_pas_personnes'))}</span>${boutonsNature(p, true)}</div>`
      : `<div class="imh-nr-actions">
          <button type="button" class="imh-btn-sec" data-comme="${S.type}"><i class="fa-solid ${ICONE[S.type]}"></i>${esc(F('lire_comme', { x: nature(S.type).nom.toLocaleLowerCase() }))}</button>
          <button type="button" class="imh-btn-sec" data-action="autre-fichier"><i class="fa-solid fa-arrow-rotate-left"></i>${esc(L('autre_fichier'))}</button>
        </div>`;
    return `<div class="imh-nr imh-cpt">
      <div class="imh-nr-tete">
        <span class="imh-nr-ic is-cpt"><i class="fa-solid fa-users"></i></span>
        <div><h3>${esc(L('cpt_titre'))}</h3><p>${esc(c.peut ? L('cpt_texte') : L('cpt_texte_reserve'))}</p></div>
        ${lien}
      </div>
      ${apercuBrut(p)}
      ${autre}
    </div>`;
  }

  function colonne(p, i) {
    const titre = p.ligne_entete >= 0 && p.entetes ? p.entetes[i] : '';
    // « … » en français, “…” en anglais : les guillemets suivent la langue.
    return titre ? F('citation', { x: titre }) : F('colonne', { x: lettre(i) });
  }

  /* ⚠️ Quand le fichier est lu TEL QUEL, la correspondance des colonnes est
     une confirmation, pas une décision : elle tenait un encadré de sept
     pastilles au-dessus des données, et on ne voyait plus ce qu'on venait
     vérifier. Elle se replie en UNE ligne, qui dit combien de colonnes ont
     été reconnues et s'ouvre d'un clic.
     L'IA, elle, reste DÉPLIÉE : là, il y a quelque chose à vérifier. */
  function blocSource(p) {
    const ia = p.source === 'IA';
    const champs = nature(p.type).champs.filter(c => p.correspondance[c.cle] != null);
    const maps = champs.map(c =>
      `<span class="imh-map"><span class="imh-map-col">${esc(colonne(p, p.correspondance[c.cle]))}</span><i class="fa-solid fa-arrow-right"></i><span class="imh-map-f">${esc(c.label)}</span></span>`);
    const ouvert = ia || !!S.deplie[p.id];
    return `<span class="imh-source ${ia ? 'is-ia' : 'is-fichier'}${ouvert ? ' is-ouvert' : ''}">
      <button type="button" class="imh-source-t" data-action="deplier-source"${ia ? ' disabled' : ''}
              aria-expanded="${ouvert}">
        <i class="fa-solid ${ia ? 'fa-wand-magic-sparkles' : 'fa-circle-check'}"></i>
        <span>${esc(ia ? L('source_ia') : P('colonnes_n', champs.length))}</span>${ia ? jauge(p.confiance) : ''}
      </button>
      ${ouvert ? `<span class="imh-maps">${maps.join('')}</span>` : ''}
    </span>`;
  }


  function bouton(k, ic, lib) {
    const on = S.portee === k;
    return `<button type="button" role="radio" class="imh-seg-b${on ? ' on' : ''}" aria-checked="${on}" data-portee="${k}"><i class="fa-solid ${ic}"></i><span>${esc(lib)}</span></button>`;
  }

  // Un fichier de comptes ne parle de cartos que s'il porte une colonne
  // « rôle » : sans elle, il n'y a rien à attribuer et rien à choisir.
  const comptesAvecRole = () => S.parts.some(
    p => p.type === 'users' && inclue(p) && p.lignes.some(l => l.role));

  function blocPortee() {
    const cibles = CTX.cibles || [];
    if (!S.parts.some(inclue)) return '';
    if (S.type === 'users' && !comptesAvecRole()) {
      return `<span class="imh-portee is-instance"><span class="imh-portee-ic"><i class="fa-solid fa-globe"></i></span>
        <p>${esc(L('portee_instance'))}</span></span>`;
    }
    if (!cibles.length) {
      return `<span class="imh-portee is-bloque"><span class="imh-portee-ic"><i class="fa-solid fa-lock"></i></span><p>${esc(L('portee_aucune'))}</span></span>`;
    }
    // Les tâches n'ont pas de phrase : la liste montre déjà, activité par
    // activité, où chacune va tomber.
    const texte = S.type === 'multiple' ? L('portee_multiple')
      : { roles: L('portee_roles'), outils: L('portee_outils'), taches: '',
          users: L('portee_users') }[S.type];
    const active = cibles.find(c => c.active);
    const seg = cibles.length > 1
      ? `<div class="imh-seg" role="radiogroup" aria-label="${esc(L('portee_titre'))}">
          ${active ? bouton('active', 'fa-location-dot', F('portee_active', { x: active.name })) : ''}
          ${bouton('choisir', 'fa-list-check', L('portee_choisir'))}
          ${bouton('toutes', 'fa-layer-group', F('portee_toutes', { n: cibles.length }))}
        </div>`
      : `<span class="imh-portee-une"><i class="fa-solid fa-location-dot"></i>${esc(cibles[0].name)}</span>`;
    const liste = S.portee === 'choisir' && cibles.length > 1
      ? `<div class="imh-cartos">${cibles.map(c => {
          const on = S.cibles.includes(c.id);
          return `<button type="button" class="imh-carto${on ? ' on' : ''}" data-carto="${c.id}" aria-pressed="${on}"><i class="fa-${on ? 'solid fa-square-check' : 'regular fa-square'}"></i><span>${esc(c.name)}</span>${c.active ? `<em>${esc(L('carto_active'))}</em>` : ''}${c.shared ? `<em class="is-commune">${esc(L('carto_commune'))}</em>` : ''}</button>`;
        }).join('')}</div>`
      : '';
    // Un rôle qui n'existe dans aucune carto choisie : on le crée, ou le
    // compte naît sans rôle. C'est une décision, elle se pose ici.
    const option = S.type === 'users'
      ? `<label class="imh-bascule"><input type="checkbox" data-option="creer_roles"${S.options.creer_roles ? ' checked' : ''}><span class="imh-bascule-rail"><span></span></span><span>${esc(L('opt_creer_roles'))}</span></label>`
      : '';
    // ⚠️ Une BARRE, pas une carte : c'est un réglage, pas le sujet de l'écran.
    // Le titre et la phrase qui l'accompagnaient occupaient, à eux seuls, la
    // hauteur de trois lignes de données.
    return `<span class="imh-portee is-barre">
      <span class="imh-portee-tete"><i class="fa-solid fa-location-crosshairs"></i>${seg}</span>
      ${liste}${option}
    </span>`;
  }



  // Les compteurs disent ce qu'il ADVIENT des lignes — et de quelles lignes
  // il s'agit : « 60 tâches ajoutées », pas « 60 nouveaux ».
  // Une tuile vide ne dit rien — sauf celle qu'on est en train de filtrer :
  // la retirer sous le pointeur laisserait une liste sans titre.
  function categories(p, c, filtre) {
    return ['tous', 'ajoutes', 'deja', 'ecartes', 'a_rattacher', 'invalide']
      .filter(k => (k !== 'a_rattacher' || p.type === 'taches')
        && (c[k] > 0 || k === 'tous' || k === 'ajoutes' || k === filtre));
  }

  function tuiles(p, v, filtre) {
    const c = compter(p, v);
    const cats = categories(p, c, filtre);
    const eligibles = v.lignes.filter(l => GARDABLES.has(l.statut)).length;
    const tout = eligibles
      ? `<label class="imh-tout"><input type="checkbox" data-action="tout"${gardees(p).length === eligibles ? ' checked' : ''}><span>${esc(L('tout_garder'))}</span></label>`
      : '';
    return `<div class="imh-tuiles">
      ${cats.map(k => `<button type="button" class="imh-tuile t-${k}${filtre === k ? ' on' : ''}" data-filtre="${k}" aria-pressed="${filtre === k}"><b>${c[k]}</b><span>${esc(libTuile(k, p.type, c[k]))}</span></button>`).join('')}
      ${tout}
    </div>`;
  }

  function listePlate(p, v, filtre) {
    const lignes = v.lignes.filter(l => filtre === 'tous' || issue(p, l) === filtre);
    if (!lignes.length) return `<div class="imh-vide">${esc(L('filtre_vide'))}</div>`;
    return `<div class="imh-liste">${lignes.map(l => ligne(p, l)).join('')}</div>`;
  }

  // ⚠️ Une ligne qu'on ne peut pas garder n'a PAS de case à cocher : un carré
  // blanc désactivé se lit comme une case qu'on aurait oublié de cocher. La
  // pastille de droite dit déjà ce qui lui arrive.
  function ligne(p, l) {
    const gardable = GARDABLES.has(l.statut);
    const garde = gardable && !exclus(p).has(l._i);
    const case_ = gardable
      ? `<input type="checkbox" class="imh-cb" data-i="${l._i}"${garde ? ' checked' : ''} aria-label="${esc(L('garder'))}">`
      : '<span class="imh-l-sanscase" aria-hidden="true"></span>';
    return `<div class="imh-l${garde || !gardable ? '' : ' is-off'} st-${l.statut}" data-i="${l._i}">
      ${case_}
      <div class="imh-l-c">${contenu(p, l)}${notes(l)}</div>
      ${pastille(p, l)}
    </div>`;
  }

  const initiales = l => ((l.prenom || '')[0] || '' ) + ((l.nom || '')[0] || '')
    || (l.email || '?')[0].toUpperCase();
  // Teinte stable dérivée du texte : deux personnes ne se ressemblent pas,
  // et la même personne garde sa couleur d'un écran à l'autre.
  const teinte = s => {
    let h = 0;
    String(s || '').split('').forEach(c => { h = (h * 31 + c.charCodeAt(0)) % 360; });
    return h;
  };
  const libStatut = s => ({ user: L('statut_user'), champion: L('statut_champion'),
                            coordinateur: L('statut_coordinateur'),
                            admin: L('statut_admin') }[s] || s);

  function contenu(p, l) {
    const ty = p.type;
    if (ty === 'users') {
      const nom = [l.prenom, l.nom].filter(Boolean).join(' ');
      const puces = (l.statut_compte ? `<span class="imh-chip c-statut">${esc(libStatut(l.statut_compte))}</span>` : '')
        + (l.role ? `<span class="imh-chip"><i class="fa-solid fa-user-tie"></i>${esc(l.role)}</span>` : '');
      return `<span class="imh-av" style="--h:${teinte(l.email || nom)}">${esc(initiales(l).toUpperCase())}</span>
        <span class="imh-l-t"><strong>${esc(nom || '—')}</strong><span class="imh-l-s">${esc(l.email || '—')}</span></span>
        ${puces ? `<span class="imh-l-puces">${puces}</span>` : ''}`;
    }
    if (ty === 'taches') {
      /* ⚠️⚠️ CE QUE LA TÂCHE PORTE SE COMPTE, il ne s'énumère plus. Sept à
         douze pastilles par ligne — ~1 850 sur le fichier du pilote — noyaient
         le nom de la tâche, qui est la seule chose qu'on vient y lire.
         ⚠️ Et le compte MONTRE le travail de l'IA là où il s'applique : il
         sépare les savoirs des savoir-faire. C'est ce qui remplace la bande
         rose qui l'annonçait au-dessus de la liste.
         ⚠️ Rien n'est perdu : le détail revient au survol du compte. Les deux
         RÔLES, eux, restent écrits — il y en a deux, pas douze, et ce sont des
         noms de personnes qu'un chiffre ne dirait pas. */
      const nat = naturesDe(p);
      const outils = listeDe(l.outils);
      const cps = listeDe(l.competences);
      const sav = cps.filter(x => nat[x] === 'savoir');
      const sf = cps.filter(x => nat[x] === 'savoir_faire');
      const aut = cps.filter(x => nat[x] !== 'savoir' && nat[x] !== 'savoir_faire');
      const compte = (liste, cle, cl) => liste.length
        ? `<span class="imh-n ${cl}" title="${esc(liste.join(', '))}">${esc(P(cle, liste.length))}</span>` : '';
      const porte = compte(outils, 'ap_outils', 'n-out')
        + compte(sav, 'cl_n_savoir', 'n-sav')
        + compte(sf, 'cl_n_savoir_faire', 'n-sf')
        + compte(aut, 'ap_competences', 'n-cmp');
      const roles = (l.realisateur ? `<span class="imh-chip"><i class="fa-solid fa-user-gear"></i>${esc(F('realise', { x: l.realisateur }))}</span>` : '')
        + (l.approbateur ? `<span class="imh-chip"><i class="fa-solid fa-user-check"></i>${esc(F('valide', { x: l.approbateur }))}</span>` : '');
      return `<span class="imh-l-t"><strong>${esc(l.tache || '—')}</strong>${l.description ? `<span class="imh-l-s">${esc(l.description)}</span>` : ''}</span>
        ${roles || porte ? `<span class="imh-l-porte">${roles}${porte}</span>` : ''}`;
    }
    const sec = ty === 'roles' ? l.mission : l.description;
    return `<span class="imh-l-t"><strong>${esc(l.nom || '—')}</strong>${sec ? `<span class="imh-l-s">${esc(sec)}</span>` : ''}</span>`;
  }

  function notes(l) {
    const out = [];
    if (l.raison) out.push(`<span class="imh-note ${l.statut === 'invalide' ? 'n-bad' : 'n-neutre'}">${esc(l.raison)}</span>`);
    if (l.statut === 'partiel') {
      out.push(`<span class="imh-note n-info">${esc(F('partiel_detail', { deja: l.n_deja, total: l.n_nouveau + l.n_deja }))}</span>`);
    }
    if (l.avertissement) out.push(`<span class="imh-note n-warn"><i class="fa-solid fa-triangle-exclamation"></i>${esc(l.avertissement)}</span>`);
    if (l.info) out.push(`<span class="imh-note n-info"><i class="fa-solid fa-circle-info"></i>${esc(l.info)}</span>`);
    return out.length ? `<span class="imh-notes">${out.join('')}</span>` : '';
  }

  function pastille(p, l) {
    const cat = issue(p, l);
    const ic = { ajoutes: 'fa-plus', deja: 'fa-check', ecartes: 'fa-minus', a_rattacher: 'fa-link-slash',
                 invalide: 'fa-triangle-exclamation' }[cat];
    return `<span class="imh-pas p-${cat}"><i class="fa-solid ${ic}"></i>${esc(libPastille(cat, p.type, l.statut === 'partiel'))}</span>`;
  }

  // L'état d'un rattachement se dit à UN seul endroit : les écrans
  // « Rattacher » et « Vérifier » le lisent tous deux, et deux libellés pour
  // un même fait finiraient par diverger.
  function etatActivite(g, ia) {
    if (ia) return { cl: 'e-ia', signe: '✦', txt: L('leg_ia'), conf: ia.confiance, raison: ia.raison };
    const top = g.possibles && g.possibles[0];
    return {
      exact: { cl: 'e-ok', signe: '✓', txt: L('leg_exact') },
      manuel: { cl: 'e-ok', signe: '✓', txt: L('leg_manuel') },
      proche: { cl: 'e-pr', signe: '~', txt: F('leg_proche', { x: top ? pourcent(top.score) : '' }) },
      a_rattacher: { cl: 'e-ko', signe: '!', txt: L('leg_a_rattacher') },
      ignore: { cl: 'e-off', signe: '—', txt: L('leg_ignore') },
      sans_activite: { cl: 'e-off', signe: '—', txt: L('sans_activite') },
    }[g.mode] || { cl: '', signe: '·', txt: '' };
  }


  // ══════════════════════════════════════════════════════════════════
  //  Savoirs et savoir-faire : l'IA propose la nature, on tranche
  // ══════════════════════════════════════════════════════════════════
  // La colonne « Skills / Knowledge » d'un fichier client mélange une
  // CONNAISSANCE (un savoir) et une PRATIQUE (un savoir-faire). Tout allait
  // en « compétence » ; l'IA dit lequel des deux, et c'est l'utilisateur qui
  // garde ou corrige — jamais l'IA qui écrit.
  function libellesCompetences(p) {
    const vus = new Set();
    const out = [];
    (p.lignes || []).forEach(l => {
      String(l.competences || '').split(/[,;\n]/).forEach(c => {
        c = c.trim();
        if (c && !vus.has(c.toLowerCase())) { vus.add(c.toLowerCase()); out.push(c); }
      });
    });
    return out;
  }

  const CL_NATURES = ['savoir', 'savoir_faire', 'competence'];
  const libNature = n => L(n === 'savoir' ? 'cl_savoir'
    : n === 'savoir_faire' ? 'cl_savoir_faire' : 'cl_competence');

  // Ce que l'utilisateur a retenu pour cette part : {libellé: nature}. Un
  // libellé absent reste une compétence — le comportement d'avant.
  const naturesDe = p => S.natures[p.id] || {};



  /* ⚠️⚠️ IL APPLIQUE, il n'ouvre pas l'écran. C'est la différence avec
     le tiroir d'autrefois : ici personne n'a rien demandé, on ne détourne pas le
     regard de ce qu'on était venu faire — on décide, et la barre dit ce qui
     a été décidé, avec sa précision et le bouton qui rouvre.
     ⚠️ Ce dont l'IA DOUTE n'est pas retenu (même règle que le rapprochement) : un
     « low » posé tout seul se glisserait dans l'import sans que personne ne
     l'ait vu. Il reste compétence, et la barre dit combien sont à vérifier.
     ⚠️ Un échec est SILENCIEUX : `S.erreur` bloquerait l'écran pour une
     analyse que personne n'a demandée. `S.examenCl` n'étant pas posé, la
     barre repropose le bouton — rien n'est perdu.
     ⚠️ `S.examenCl[p.id]` garde de relancer à chaque vérification : la
     portée change, la liste se revérifie, et l'IA serait rappelée pour rien. */
  async function classerAuto(p) {
    if (!CTX.ia || p.type !== 'taches') return 0;
    if (S.examenCl[p.id] || S.natures[p.id]) return 0;
    const libelles = libellesCompetences(p);
    if (!libelles.length) return 0;
    try {
      const rep = await envoyer('/api/import/classer', { competences: libelles }, true);
      const props = rep.propositions || {};
      const out = {};
      libelles.forEach(x => {
        const pr = props[x];
        if (pr && pr.confiance !== 'low'
            && (pr.nature === 'savoir' || pr.nature === 'savoir_faire')) out[x] = pr.nature;
      });
      S.natures[p.id] = out;
      S.examenCl[p.id] = props;
    } catch (e) { return 0; }
    return libelles.length;
  }



  const estParIA = (g, parIA) => g.mode === 'manuel' && parIA[g.activite_fichier]
    && parIA[g.activite_fichier].activite === g.choix;

  const nbTaches = groupes => groupes.reduce((n, g) => n + g.lignes.length, 0);

  /* ⚠️⚠️ L'IA RAPPROCHE TOUTE SEULE, au chargement, et il n'y a plus un
     seul bouton pour la demander. Elle APPLIQUE ce dont elle est sûre —
     comme le classement le fait déjà — et ce dont elle DOUTE reste au
     lecteur : un « low » posé tout seul se glisserait dans l'import sans que
     personne ne l'ait vu.
     ⚠️ Le compte rendu n'a pas disparu pour autant : l'écran « Rattacher »
     EST le compte rendu — chaque rapprochement y porte sa raison et se
     corrige d'un clic.
     ⚠️ Un échec est SILENCIEUX : `S.erreur` bloquerait le chargement pour une
     analyse que personne n'a demandée, et l'écran « Rattacher » montrera de
     toute façon ce qui reste à faire. */
  async function rapprocherAuto(p) {
    const v = S.verifs[p.id];
    if (!v || !CTX.ia) return 0;
    const vus = examinees(p);
    const groupes = v.groupes.filter(g => g.mode === 'a_rattacher' && !(g.activite_fichier in vus));
    const noms = groupes.map(g => g.activite_fichier);
    if (!noms.length) return 0;
    const cle = S.cibles.join(',');
    let pose = 0;
    try {
      const rep = await envoyer('/api/import/rapprocher',
        { noms, cibles: S.cibles, langue_des_remarques: CTX.langue }, true);
      const props = rep.propositions || {};
      const ex = S.examen[p.id] && S.examen[p.id].cle === cle ? S.examen[p.id]
        : (S.examen[p.id] = { cle, props: {} });
      const choix = S.choix[p.id] = S.choix[p.id] || {};
      const parIA = S.parIA[p.id] = S.parIA[p.id] || {};
      noms.forEach(n => {
        ex.props[n] = props[n] || null;
        if (props[n] && props[n].confiance !== 'low') {
          choix[n] = props[n].activite;
          parIA[n] = props[n];
          pose += 1;
        }
      });
      if (pose) await verifier(p);
    } catch (e) { /* silencieux : « Rattacher » dira ce qui reste */ }
    return pose;
  }


  // Ce que l'IA a déjà examiné pour cette part — à portée égale : d'autres
  // cartos, ce sont d'autres activités candidates, l'examen est à refaire.
  function examinees(p) {
    const ex = S.examen[p.id];
    return ex && ex.cle === S.cibles.join(',') ? ex.props : {};
  }

  // Les activités restantes, l'IA les a déjà vues : lui redemander rendrait
  // la même réponse. On le dit, et on rouvre ses propositions si elle en a fait.


  function panneauInverse(p, v, restants) {
    const vides = v.activites_vides || [];
    const q = S.invFiltre[p.id] || '';
    // Quel groupe vise déjà cette activité — qu'il ait été choisi à la main ou
    // rattaché tout seul : sans ça on proposerait de remplir ce qui l'est déjà.
    const pris = {};
    v.groupes.forEach(g => { if (g.choix) pris[g.choix] = g; });
    const places = vides.filter(a => pris[a.nom]).length;
    const corps = vides.length
      ? `<ul class="imh-inv-liste">${vides.map((a, i) => ligneInverse(a, pris[a.nom], restants, i, q)).join('')}</ul>`
        + `<div class="imh-vide imh-inv-rien"${vides.some(a => correspond(a.nom, q)) ? ' hidden' : ''}>${esc(L('filtre_vide'))}</div>`
      : `<div class="imh-inv-vide"><i class="fa-regular fa-circle-check"></i>${esc(L('inv_aucune'))}</div>`;
    return `<div class="imh-inv">
      <div class="imh-inv-tete">
        <div class="imh-inv-t">
          <span class="imh-inv-ic"><i class="fa-solid fa-right-left"></i></span>
          <div><strong>${esc(L('inv_titre'))}</strong><small>${esc(L('inv_sous'))}</small></div>
        </div>
        <button type="button" class="imh-btn-sec is-petit" data-action="inverse">
          <i class="fa-solid fa-arrow-left"></i>${esc(L('inv_retour'))}</button>
      </div>
      <label class="imh-inv-q"><i class="fa-solid fa-magnifying-glass"></i>
        <input type="search" id="imh-inv-q" value="${esc(q)}" placeholder="${esc(L('inv_filtre'))}"></label>
      <div class="imh-inv-compte">
        <span>${esc(restants.length ? P('inv_reste', nbTaches(restants)) : L('inv_fini'))}</span>
        ${places ? `<span class="imh-inv-ok"><i class="fa-solid fa-check"></i>${esc(P('inv_placees', places))}</span>` : ''}
      </div>
      ${corps}
    </div>`;
  }

  // ⚠️ Le filtre MASQUE, il ne re-rend pas : réécrire le panneau à chaque
  // frappe ferait perdre le curseur du champ qu'on tape.
  const correspond = (nom, q) => !q || _norm(nom).includes(_norm(q));
  const _norm = s => String(s || '').toLowerCase()
    .normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

  function ligneInverse(a, g, restants, i, q) {
    // Les groupes offerts : ceux qui restent à placer, plus celui qui vise déjà
    // cette activité — sinon on ne pourrait plus le retirer.
    const offerts = restants.slice();
    if (g && !offerts.some(x => x.activite_fichier === g.activite_fichier)) offerts.unshift(g);
    const val = g ? g.activite_fichier : '';
    return `<li class="imh-inv-l${g ? ' is-pris' : ''}" style="--i:${Math.min(i, 12)}"
        data-nom="${esc(a.nom)}"${correspond(a.nom, q) ? '' : ' hidden'}>
      <div class="imh-inv-act">
        <strong>${esc(a.nom)}</strong>
        ${a.cartos > 1 ? `<span class="imh-inv-n">${esc(P('dans_n_cartos', a.cartos))}</span>` : ''}
      </div>
      <i class="fa-solid fa-arrow-left-long imh-inv-fl" aria-hidden="true"></i>
      <select class="imh-sel-inv" data-activite="${esc(a.nom)}" aria-label="${esc(L('inv_titre'))}">
        <option value=""${val ? '' : ' selected'}>${esc(L('inv_rien'))}</option>
        ${offerts.map(x => `<option value="${esc(x.activite_fichier)}"${x.activite_fichier === val ? ' selected' : ''}>${esc(x.activite_fichier)} · ${esc(P('n_taches', x.lignes.length))}</option>`).join('')}
      </select>
    </li>`;
  }


  function selectActivite(g, v) {
    if (g.mode === 'sans_activite') return '';
    const val = g.mode === 'ignore' ? '__ignorer__' : (g.choix || '');
    const opt = (nom, lib) => `<option value="${esc(nom)}"${nom === val ? ' selected' : ''}>${esc(lib || nom)}</option>`;
    const proches = g.possibles.filter(x => x.score >= 0.5);
    return `<select class="imh-sel" data-groupe="${esc(g.activite_fichier)}" aria-label="${esc(L('dans_carto'))}">
      ${val === '' ? `<option value="" selected disabled>${esc(L('choisir_activite'))}</option>` : ''}
      ${proches.length ? `<optgroup label="${esc(L('les_plus_proches'))}">${proches.map(x => opt(x.nom, `${x.nom} · ${pourcent(x.score)}`)).join('')}</optgroup>` : ''}
      <optgroup label="${esc(L('toutes_activites'))}">${v.activites.map(n => opt(n)).join('')}</optgroup>
      <option value="__ignorer__"${val === '__ignorer__' ? ' selected' : ''}>${esc(L('ignorer_groupe'))}</option>
    </select>`;
  }


  // ── Les deux comptes rendus de l'IA — rien n'est appliqué sans eux ──

  function exemples(np, cle) {
    const vals = [];
    for (const l of np.lignes) {
      const v = String(l[cle] || '').trim();
      if (v && !vals.includes(v)) vals.push(v);
      if (vals.length >= 3) break;
    }
    return vals;
  }

  function blocLecture(np) {
    const tete = `<div class="imh-rp-tete">
        <span class="imh-ia-ic"><i class="fa-solid fa-wand-magic-sparkles"></i></span>
        <div><h3>${esc(L('lc_titre'))}</h3>${np.remarque ? `<p>${esc(np.remarque)}</p>` : ''}</div>
        ${np.type ? jauge(np.confiance) : ''}
      </div>`;
    if (!np.type) {
      return `<div class="imh-rapport">${tete}<div class="imh-vide"><i class="fa-regular fa-folder-open"></i>${esc(L('lc_rien'))}</div></div>`;
    }
    const champs = nature(np.type).champs;
    // ⚠️ Prénom et nom peuvent venir d'UNE colonne, scindée par le code : les
    // afficher « non trouvés » ferait croire à un import bancal alors que la
    // lecture est bonne.
    const nc = np.nom_complet;
    const lignes = champs.map(c => {
      const scinde = nc != null && (c.cle === 'prenom' || c.cle === 'nom')
        && np.correspondance[c.cle] == null;
      const col = scinde ? nc : np.correspondance[c.cle];
      const trouve = col != null;
      const ex = trouve ? exemples(np, c.cle) : [];
      return `<div class="imh-lc-l${trouve ? '' : ' is-absent'}${c.requis && !trouve ? ' is-manque' : ''}">
        <span class="imh-lc-champ">${esc(c.label)}${c.requis ? '<em aria-hidden="true">*</em>' : ''}</span>
        <span class="imh-lc-col">${trouve ? esc(colonne(np, col)) + (scinde ? ' · ' + esc(L('prenom_et_nom')) : '') : esc(L('lc_absent'))}</span>
        <span class="imh-lc-ex">${ex.map(x => `<span>${esc(x)}</span>`).join('')}</span>
      </div>`;
    }).join('');
    const manque = champs.filter(c => np.manquants.includes(c.cle)).map(c => c.label).join(', ');
    return `<div class="imh-rapport">
      ${tete}
      <p class="imh-rp-consigne"><i class="fa-solid fa-circle-info"></i>${esc(np.ligne_entete >= 0 ? F('lc_entete', { n: np.ligne_entete + 1 }) : L('lc_sans_entete'))} ${esc(L('lc_consigne'))}</p>
      <div class="imh-lc">
        <div class="imh-lc-l is-tete"><span>${esc(L('lc_champ'))}</span><span>${esc(L('lc_colonne'))}</span><span>${esc(L('lc_exemples'))}</span></div>
        ${lignes}
      </div>
      ${np.reconnu
        ? `<p class="imh-lc-bilan is-ok"><i class="fa-solid fa-circle-check"></i>${esc(P('lc_lignes', np.lignes.length))}</p>`
        : `<p class="imh-lc-bilan is-manque"><i class="fa-solid fa-triangle-exclamation"></i>${esc(np.erreur || F('lc_manque', { x: manque }))}</p>`}
      <p class="imh-nr-garantie"><i class="fa-solid fa-shield-halved"></i>${esc(L('garantie_ia'))}</p>
    </div>`;
  }

  function blocNonReconnu(p) {
    const ty = p.type;
    const champs = ty ? nature(ty).champs.filter(c => c.requis) : [];
    const enCours = S.occupe === 'ia';
    const manquent = champs.filter(c => p.manquants.includes(c.cle)).map(c => c.label).join(', ');
    const texte = p.erreur ? p.erreur : (!ty ? L('nr_texte_nature') : F('nr_texte', { x: manquent }));
    const attendu = champs.length ? `<div class="imh-nr-att">${champs.map(c => {
      const manque = p.manquants.includes(c.cle);
      return `<span class="imh-att ${manque ? 'manque' : 'ok'}"><i class="fa-solid ${manque ? 'fa-xmark' : 'fa-check'}"></i>${esc(c.label)}</span>`;
    }).join('')}</div>` : '';
    const actions = enCours
      ? `<div class="imh-ia-lit"><span class="imh-ia-ic is-anime"><i class="fa-solid fa-wand-magic-sparkles"></i></span><div><strong>${esc(L('ia_lit'))}</strong><span class="imh-ia-lignes"><i></i><i></i><i></i></span></div></div>`
      : `<div class="imh-nr-actions">
          ${CTX.ia ? `<button type="button" class="imh-btn-ia is-grand" data-action="organiser"><i class="fa-solid fa-wand-magic-sparkles"></i>${esc(L('organiser_ia'))}</button>` : ''}
          <a class="imh-btn-sec" href="/api/import/modele/${ty || 'multiple'}" download><i class="fa-solid fa-file-arrow-down"></i>${esc(L('modele'))}</a>
          ${S.type !== 'multiple' ? `<button type="button" class="imh-btn-sec" data-action="autre-fichier"><i class="fa-solid fa-arrow-rotate-left"></i>${esc(L('autre_fichier'))}</button>` : ''}
        </div>
        <p class="imh-nr-garantie"><i class="fa-solid ${CTX.ia ? 'fa-shield-halved' : 'fa-circle-info'}"></i>${esc(CTX.ia ? L('garantie_ia') : L('sans_ia'))}</p>`;
    return `<div class="imh-nr">
      <div class="imh-nr-tete">
        <span class="imh-nr-ic"><i class="fa-solid fa-table-cells-large"></i></span>
        <div><h3>${esc(ty ? L('nr_titre') : L('nr_titre_nature'))}</h3><p>${esc(texte)}</p></div>
      </div>
      ${attendu}
      ${apercuBrut(p)}
      ${actions}
    </div>`;
  }

  // Les premières lignes telles qu'elles sont dans le fichier, colonnes
  // repérées par leur lettre : c'est ce que l'IA regarde aussi.
  function apercuBrut(p) {
    const lignes = (p.echantillon || []).slice(0, 6);
    if (!lignes.length) return '';
    const n = Math.min(8, Math.max(...lignes.map(l => l.length)));
    const tete = `<thead><tr><th></th>${Array.from({ length: n }, (_, i) => `<th>${lettre(i)}</th>`).join('')}</tr></thead>`;
    const corps = lignes.map((l, i) => `<tr${i === p.ligne_entete ? ' class="is-entete"' : ''}><th>${i + 1}</th>${Array.from({ length: n }, (_, j) => `<td title="${esc(l[j] || '')}">${esc(l[j] || '')}</td>`).join('')}</tr>`).join('');
    return `<div class="imh-brut"><span class="imh-mini">${esc(L('apercu_fichier'))}</span><div class="imh-brut-t"><table>${tete}<tbody>${corps}</tbody></table></div></div>`;
  }

  function blocIgnoree() {
    return `<div class="imh-vide is-ignoree"><i class="fa-solid fa-eye-slash"></i>${esc(L('feuille_ignoree'))}</div>`;
  }

  // La seconde ligne d'un item ne répète ni le fichier (dit une fois en tête)
  // ni le nom de l'onglet quand il redit déjà la nature (« Rôles » / « Rôles »).
  function sous(p, titre, unSeulFichier) {
    const feuille = p.n_feuilles > 1 && normNom(p.feuille) !== normNom(titre) ? p.feuille : '';
    if (unSeulFichier) return feuille ? `<small>${esc(feuille)}</small>` : '';
    return `<small>${esc(p.fichier)}${feuille ? ' › ' + esc(feuille) : ''}</small>`;
  }
  const normNom = (x) => String(x || '').trim().toLocaleLowerCase();


  // ── 4 · Bilan ──────────────────────────────────────────────────────
  // Deux feuilles d'une même nature font UN bilan : on lit le résultat par
  // nature, pas par fichier.
  function parNature(resultats) {
    const out = {};
    resultats.forEach(x => {
      const o = out[x.type] = out[x.type] || { type: x.type, par_carto: {}, identifiants: [] };
      Object.keys(x).forEach(k => { if (typeof x[k] === 'number') o[k] = (o[k] || 0) + x[k]; });
      Object.keys(x.par_carto || {}).forEach(c => { o.par_carto[c] = (o.par_carto[c] || 0) + x.par_carto[c]; });
      // Les mots de passe provisoires ne se montrent qu'une fois : ils ne
      // doivent pas se perdre dans le regroupement.
      o.identifiants = o.identifiants.concat(x.identifiants || []);
    });
    return ORDRE.filter(t => out[t]).map(t => out[t]);
  }

  // ── L'historique des imports de la carto ───────────────────────────
  // ⚠️ Il vit ICI, pas dans la fiche d'entité de la page Carte : c'est cette
  // fenêtre qui regroupe tout ce qui concerne les imports. Une seconde porte
  // ailleurs finirait par ne plus dire la même chose.
  // ⚠️ Le détail est REPLIÉ par défaut : ouvert, une entrée de dix-huit
  // libellés occupe tout l'écran et on ne voit plus qu'un import à la fois.
  // Un historique se parcourt d'abord du regard.

  function cartoHisto() {
    const cibles = (CTX && CTX.cibles) || [];
    if (S.histo && S.histo.carto) return S.histo.carto;
    const active = cibles.find(c => c.active);
    return active ? active.id : (cibles[0] ? cibles[0].id : null);
  }

  function nomCarto(id) {
    const c = ((CTX && CTX.cibles) || []).find(x => x.id === id);
    return c ? c.name : '';
  }

  function entreeHistorique() {
    if (!cartoHisto()) return '';
    // ⚠️ Depuis l'accueil on ouvre TOUTES les cartos : on vient y chercher d'où
    // vient quelque chose, et on ne sait pas encore où regarder. Depuis l'écran
    // de fin, au contraire, on sait — c'est la carto qu'on vient de remplir.
    return `<button type="button" class="imh-histo-entree" data-action="historique" data-histo-carto="tout" style="--i:7">
      <span class="imh-histo-ic"><i class="fa-solid fa-clock-rotate-left"></i></span>
      <span class="imh-histo-txt"><strong>${esc(L('h_entree'))}</strong><small>${esc(L('h_sous'))}</small></span>
      <span class="imh-histo-go" aria-hidden="true"><i class="fa-solid fa-arrow-right"></i></span>
    </button>`;
  }

  async function ouvrirHistorique(quoi) {
    if (S.ecran !== 'historique') S.histoRetour = S.ecran;
    const tout = quoi === 'tout';
    const id = tout ? null : (Number(quoi) || cartoHisto());
    if (!tout && !id) return;
    S.ecran = 'historique';
    S.histo = { tout, carto: id, nom: tout ? '' : nomCarto(id),
                cartos: (S.histo && S.histo.cartos) || null, lignes: null, deplies: new Set() };
    rendre();
    try {
      const url = tout ? '/api/import/historique?portee=tout'
                       : '/api/import/historique?entity_id=' + id;
      const r = await fetch(url, { credentials: 'same-origin' });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || L('h_erreur'));
      // On a pu changer de portée — ou d'écran — pendant l'aller-retour.
      if (S.ecran !== 'historique' || !S.histo
          || S.histo.tout !== tout || S.histo.carto !== id) return;
      S.histo.lignes = d.lignes || [];
      S.histo.cartos = d.cartos || [];
      S.histo.nom = (d.entity && d.entity.name) || S.histo.nom;
    } catch (_) {
      if (S.histo) S.histo.lignes = [];
      S.erreur = L('h_erreur');
    }
    rendre();
  }

  function ecranHistorique() {
    const h = S.histo || {};
    // ⚠️ Les cartos viennent de la RÉPONSE, pas de `CTX.cibles` : celles-là sont
    // les cartos où l'on écrit, l'historique se lit sur toutes celles qu'on
    // ouvre. Tout ce qui paraît dans la vue d'ensemble doit pouvoir s'ouvrir
    // seul, sinon le sélecteur et la liste se contredisent.
    const cartos = h.cartos || (CTX && CTX.cibles) || [];
    const choix = cartos.length > 1
      ? `<label class="imh-histo-sel"><i class="fa-solid fa-map-location-dot"></i>
           <select id="imh-histo-carto">
             <option value="tout"${h.tout ? ' selected' : ''}>${esc(L('h_toutes'))}</option>
             ${cartos.map(c =>
               `<option value="${c.id}"${!h.tout && c.id === h.carto ? ' selected' : ''}>${esc(c.name)}</option>`).join('')}
           </select></label>`
      : `<span class="imh-histo-carto"><i class="fa-solid fa-map-location-dot"></i>${esc(h.nom || L('h_toutes'))}</span>`;
    let corps;
    if (h.lignes === null || h.lignes === undefined) {
      corps = `<div class="imh-attente"><i class="fa-solid fa-circle-notch fa-spin"></i></div>`;
    } else if (!h.lignes.length) {
      corps = `<div class="imh-histo-vide">
        <span class="imh-histo-vide-ic"><i class="fa-regular fa-folder-open"></i></span>
        <strong>${esc(L('h_vide'))}</strong><small>${esc(L('h_vide_sous'))}</small></div>`;
    } else {
      corps = `<ol class="imh-histo-liste">${h.lignes.map(histoLigne).join('')}</ol>`;
    }
    return `<div class="imh-histo"><div class="imh-histo-tete">${choix}</div>${corps}</div>`;
  }

  // ⚠️ Les quatre clés sont écrites EN ENTIER. Une clé construite par
  // concaténation se relit tronquée à son préfixe — une clé qui n'existe pas,
  // et que le contrôle d'injection signale.
  function histoNature(n) {
    if (n === 'roles') return L('h_nat_roles');
    if (n === 'outils') return L('h_nat_outils');
    if (n === 'taches') return L('h_nat_taches');
    return L('h_nat_users');
  }

  function histoQuand(iso) {
    if (!iso) return '';
    // ⚠️ Le serveur écrit en UTC SANS fuseau : sans le « Z » on lit deux heures
    // de moins à Paris.
    const d = new Date(/[Zz+]|\d{2}:\d{2}$/.test(iso.slice(10)) ? iso : iso + 'Z');
    if (isNaN(d)) return '';
    const l = ((window.IMPH_I18N || {}).lang === 'en') ? 'en-GB' : 'fr-FR';
    return d.toLocaleString(l, { day: '2-digit', month: 'short', year: 'numeric',
                                 hour: '2-digit', minute: '2-digit' });
  }

  function histoLigne(l) {
    const ouvert = !!(S.histo && S.histo.deplies.has(l.id));
    const teinte = COULEUR[l.nature] || '#64748b';
    const source = [l.fichier, l.feuille].filter(Boolean).map(esc).join(' › ');
    const qui = l.qui ? `${esc(L('h_par'))} ${esc(l.qui)}` : '';
    const detail = l.detail || [];
    const reste = Math.max(0, (l.ajoutes || 0) - detail.length);
    const items = !ouvert ? '' : detail.map(x => `<li>${esc(x)}</li>`).join('')
      + (reste ? `<li class="imh-histo-reste">${esc(F('h_reste', { 0: reste }))}</li>` : '');
    const aussi = (l.aussi || []).length
      ? `<p class="imh-histo-aussi"><i class="fa-solid fa-arrows-turn-right"></i>${esc(L('h_aussi'))} ${esc(l.aussi.join(', '))}</p>`
      : '';
    const plus = detail.length
      ? `<button type="button" class="imh-btn-lien" data-action="histo-detail" data-ligne="${l.id}" aria-expanded="${ouvert}"><i class="fa-solid fa-chevron-${ouvert ? 'up' : 'down'}"></i>${esc(ouvert ? L('h_replier') : L('h_voir'))}</button>`
      : '';
    // Sans le nom de la carto, une liste qui les mêle toutes ne dit plus où
    // chaque ligne a porté.
    const ou = (S.histo && S.histo.tout && l.carto)
      ? `<button type="button" class="imh-histo-ou" data-action="historique" data-histo-carto="${l.entity_id}"><i class="fa-solid fa-map-location-dot"></i>${esc(l.carto)}</button>`
      : '';
    return `<li class="imh-histo-l" style="--tc:${teinte}">
      <span class="imh-histo-puce"><i class="fa-solid ${ICONE[l.nature] || 'fa-file-import'}"></i></span>
      <div class="imh-histo-corps">
        <div class="imh-histo-h">
          <span class="imh-histo-nat">${esc(histoNature(l.nature))}</span>
          <strong class="imh-histo-n">${l.ajoutes || 0}</strong>
          <span class="imh-histo-mot">${esc((l.ajoutes || 0) === 1 ? L('h_ajoute') : L('h_ajoutes'))}</span>
          <span class="imh-histo-quand">${esc(histoQuand(l.quand))}${qui ? ' · ' + qui : ''}</span>
        </div>
        ${ou}
        ${source ? `<p class="imh-histo-src"><i class="fa-regular fa-file-excel"></i>${source}</p>` : ''}
        ${aussi}
        ${plus}
        ${items ? `<ul class="imh-histo-detail">${items}</ul>` : ''}
      </div>
    </li>`;
  }

  function ecranFin() {
    const r = S.resultat || { resultats: [], cibles: [] };
    const res = parNature(r.resultats);
    const total = res.reduce((n, x) => n + (x.crees || x.tasks_created || 0), 0);
    const ids = [].concat(...res.map(x => x.identifiants || []));
    // Un compte ne vit dans aucune carto : dire « dans telle carto » serait faux.
    const ou = (r.cibles || []).length && res.some(x => x.type !== 'users')
      ? F('fin_dans', { x: (r.cibles || []).map(c => c.name).join(', ') })
      : L('fin_instance');
    return `<div class="imh-fin">
      <div class="imh-fin-ic${total ? '' : ' is-neutre'}"><svg viewBox="0 0 52 52" aria-hidden="true"><circle cx="26" cy="26" r="24"/><path d="M15 27l7 7 15-16"/></svg></div>
      <h3>${esc(total ? L('fin_titre') : L('fin_rien_titre'))}</h3>
      <p class="imh-fin-sous">${esc(total ? ou : L('fin_rien'))}</p>
      <div class="imh-fin-blocs">${res.map(blocResultat).join('')}</div>
      ${ids.length ? blocIdentifiants(ids) : ''}
    </div>`;
  }

  // ⚠️ Les mots de passe provisoires ne sont montrés QU'ICI, une fois : le
  // serveur ne les stocke jamais en clair et ne les renverra pas.
  function blocIdentifiants(ids) {
    const lignes = ids.map(x => `<tr><td>${esc([x.prenom, x.nom].filter(Boolean).join(' '))}</td><td>${esc(x.email)}</td><td><code>${esc(x.mot_de_passe)}</code></td></tr>`).join('');
    return `<div class="imh-ids">
      <div class="imh-ids-tete">
        <span class="imh-ids-ic"><i class="fa-solid fa-key"></i></span>
        <div><strong>${esc(P('ids_titre', ids.length))}</strong><p>${esc(L('ids_texte'))}</p></div>
        <button type="button" class="imh-btn-prim is-petit" data-action="csv"><i class="fa-solid fa-download"></i>${esc(L('ids_csv'))}</button>
      </div>
      <div class="imh-ids-t"><table>
        <thead><tr><th>${esc(L('ids_personne'))}</th><th>${esc(L('ids_email'))}</th><th>${esc(L('ids_mdp'))}</th></tr></thead>
        <tbody>${lignes}</tbody>
      </table></div>
    </div>`;
  }

  function telechargerCsv() {
    const ids = [].concat(...parNature((S.resultat || {}).resultats || [])
      .map(x => x.identifiants || []));
    const cel = v => '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"';
    const lignes = [[L('ids_prenom'), L('ids_nom'), L('ids_email'), L('ids_mdp')].map(cel).join(';')]
      .concat(ids.map(x => [x.prenom, x.nom, x.email, x.mot_de_passe].map(cel).join(';')));
    const blob = new Blob(['﻿' + lignes.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = L('ids_fichier') + '.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  function blocResultat(x, i) {
    let n, lib, details = [];
    if (x.type === 'taches') {
      n = x.tasks_created; lib = P('res_taches', n);
      if (x.tools_created) details.push(x.tools_created + ' ' + P('res_outils', x.tools_created));
      if (x.roles_created) details.push(x.roles_created + ' ' + P('res_roles', x.roles_created));
      if (x.competencies_created) details.push(x.competencies_created + ' ' + P('res_competences', x.competencies_created));
      if (x.savoirs_created) details.push(x.savoirs_created + ' ' + P('res_savoirs', x.savoirs_created));
      if (x.savoir_faires_created) details.push(x.savoir_faires_created + ' ' + P('res_savoir_faires', x.savoir_faires_created));
      if (x.activities_updated) details.push(x.activities_updated + ' ' + P('res_activites', x.activities_updated));
    } else if (x.type === 'users') {
      n = x.crees; lib = P('res_comptes', n);
      if (x.roles_attribues) details.push(x.roles_attribues + ' ' + P('res_attributions', x.roles_attribues));
      if (x.roles_crees) details.push(x.roles_crees + ' ' + P('res_roles', x.roles_crees));
    } else {
      n = x.crees; lib = x.type === 'roles' ? P('res_roles', n) : P('res_outils', n);
      // Le détail par carto ne dit quelque chose qu'à partir de deux cartos :
      // pour une seule, le sous-titre l'a déjà nommée.
      const cartos = Object.keys(x.par_carto || {});
      if (cartos.length > 1) details = cartos.map(c => `${c} · ${x.par_carto[c]}`);
    }
    return `<div class="imh-res${n ? '' : ' is-zero'}" style="--tc:${COULEUR[x.type]};--i:${i}">
      <span class="imh-res-ic"><i class="fa-solid ${ICONE[x.type]}"></i></span>
      <div class="imh-res-txt"><b>${n}</b><span>${esc(lib)}</span>
        ${details.length ? `<small>${details.map(esc).join(' · ')}</small>` : ''}</div>
    </div>`;
  }

  // ── Pied ───────────────────────────────────────────────────────────
  function rendrePied() {
    if (S.quitter) {
      dom.pied.hidden = false;
      dom.pied.innerHTML = `<div class="imh-quitter"><i class="fa-solid fa-circle-question"></i><span>${esc(L('quitter_q'))}</span>
        <button type="button" class="imh-btn-sec" data-action="rester">${esc(L('rester'))}</button>
        <button type="button" class="imh-btn-danger" data-action="quitter">${esc(L('quitter'))}</button></div>`;
      return;
    }
    let g = '', d = '';
    if (S.ecran === 'depot' && !modeComptes()) {
      g = `<button type="button" class="imh-btn-sec" data-action="retour"><i class="fa-solid fa-arrow-left"></i>${esc(L('retour_nature'))}</button>`;
    }
    /* ⚠️⚠️ LE CHARGEMENT N'A QU'UNE SORTIE : annuler. On n'y revient pas
       en arrière — le fichier est lu, l'IA tourne — et on n'avance pas non
       plus : c'est elle qu'on attend. Un bouton éteint de plus ne dirait
       rien que la roue ne dit déjà. */
    if (S.ecran === 'chargement') {
      dom.pied.hidden = false;
      dom.pied.innerHTML = `<div class="imh-pied-g"></div><div class="imh-pied-d">`
        + `<button type="button" class="imh-btn-sec" data-action="autre-fichier">`
        + `<i class="fa-solid fa-xmark"></i>${esc(L('annuler'))}</button></div>`;
      return;
    }
    if (S.ecran === 'rattacher') {
      const reste = sansCorrespondance().length;
      g = `<button type="button" class="imh-btn-sec" data-action="autre-fichier"><i class="fa-solid fa-arrow-left"></i>${esc(L('retour_fichier'))}</button>`;
      /* ⚠️ On n'EMPÊCHE pas de continuer : refuser 160 tâches parce que 4
         activités ne s'apparient pas serait un recul — l'écran « Vérifier »
         les nomme, et on peut revenir finir. Le pied dit donc ce qui reste,
         il ne le bloque pas. */
      d = (reste ? `<span class="imh-pied-resume">${esc(P('ra_reste', reste))}</span>` : '')
        + `<button type="button" class="imh-btn-prim" data-action="continuer"><i class="fa-solid fa-arrow-right"></i>${esc(L('continuer'))}</button>`;
    } else if (S.ecran === 'verifier' && S.confirme) {
      g = `<button type="button" class="imh-btn-sec" data-action="cf-annuler"><i class="fa-solid fa-arrow-left"></i>${esc(L('cf_revenir'))}</button>`;
      d = `<button type="button" class="imh-btn-prim" data-action="importer"${S.occupe === 'import' ? ' disabled' : ''}>${S.occupe === 'import'
        ? `<i class="fa-solid fa-circle-notch fa-spin"></i>${esc(L('import_en_cours'))}`
        : `<i class="fa-solid fa-file-import"></i>${esc(L('cf_importer'))}`}</button>`;
    } else if (S.ecran === 'verifier' && S.lecture) {
      const np = S.lecture.part;
      g = `<button type="button" class="imh-btn-sec" data-action="lc-annuler"><i class="fa-solid fa-xmark"></i>${esc(L('annuler'))}</button>`;
      d = np.type ? `<button type="button" class="imh-btn-ia" data-action="lc-utiliser"${np.reconnu ? '' : ' disabled'}><i class="fa-solid fa-check"></i>${esc(L('lc_utiliser'))}</button>` : '';
    } else if (S.ecran === 'verifier') {
      // ⚠️ Le retour mène à l'étape PRÉCÉDENTE, pas au dépôt : un parcours
      // découpé se remonte marche par marche.
      g = aRattacher()
        ? `<button type="button" class="imh-btn-sec" data-action="retour-rattacher"><i class="fa-solid fa-arrow-left"></i>${esc(L('retour_rattacher'))}</button>`
        : `<button type="button" class="imh-btn-sec" data-action="autre-fichier"><i class="fa-solid fa-arrow-left"></i>${esc(L('retour_fichier'))}</button>`;
      // Rien de lisible encore (fichier à organiser) : pas de bouton d'import
      // éteint qui laisserait croire qu'il manque seulement une case à cocher.
      if (S.parts.some(inclue)) {
        const n = totalGardees();
        const attente = Object.keys(S.enCours).length > 0;
        const pret = n > 0 && !attente && S.cibles.length && S.occupe !== 'import';
        d = `<span class="imh-pied-resume">${esc(resume(n))}</span>
          <button type="button" class="imh-btn-prim" data-action="importer"${pret ? '' : ' disabled'}>${S.occupe === 'import'
            ? `<i class="fa-solid fa-circle-notch fa-spin"></i>${esc(L('import_en_cours'))}`
            : `<i class="fa-solid fa-file-import"></i>${esc(libelleImport(n))}`}</button>`;
      }
    }
    if (S.ecran === 'fin') {
      // Ce qu'on vient d'écrire a laissé une trace : la montrer ferme la
      // boucle, au lieu de laisser croire qu'il faut la chercher ailleurs.
      const cibles = ((S.resultat || {}).cibles || []);
      g = `<button type="button" class="imh-btn-sec" data-action="encore"><i class="fa-solid fa-rotate-right"></i>${esc(L('encore'))}</button>`
        + (cibles.length ? `<button type="button" class="imh-btn-sec" data-action="historique" data-histo-carto="${cibles[0].id}"><i class="fa-solid fa-clock-rotate-left"></i>${esc(L('h_entree'))}</button>` : '');
      d = `<button type="button" class="imh-btn-prim" data-action="fermer"><i class="fa-solid fa-check"></i>${esc(L('terminer'))}</button>`;
    }
    if (S.ecran === 'historique') {
      g = `<button type="button" class="imh-btn-sec" data-action="histo-retour"><i class="fa-solid fa-arrow-left"></i>${esc(L('h_retour'))}</button>`;
    }
    dom.pied.hidden = !g && !d;
    dom.pied.innerHTML = `<div class="imh-pied-g">${g}</div><div class="imh-pied-d">${d}</div>`;
  }

  function libelleImport(n) {
    if (S.type === 'multiple') return F('btn_multiple', { n });
    return { roles: P('btn_roles', n), taches: P('btn_taches', n), outils: P('btn_outils', n),
             users: P('btn_users', n) }[S.type];
  }

  function resume(n) {
    if (!n) return L('rien_a_importer');
    if (S.type === 'users' && !comptesAvecRole()) return L('resume_instance');
    const cibles = (CTX.cibles || []).filter(c => S.cibles.includes(c.id));
    return cibles.length === 1 ? F('resume_une', { x: cibles[0].name }) : P('resume_cartos', cibles.length);
  }

  // Après un clic de case : la ligne, les compteurs, le pied et le rail — pas
  // toute la liste : on ne perd ni la position, ni le focus.
  function majCase(p, i) {
    const v = S.verifs[p.id];
    if (!v) return;
    const l = v.lignes.find(x => x._i === i);
    const el = dom.corps.querySelector(`.imh-l[data-i="${i}"]`);
    if (l && el) {
      el.classList.toggle('is-off', exclus(p).has(i));
      const pas = el.querySelector('.imh-pas');
      if (pas) pas.outerHTML = pastille(p, l);
    }
    majCompteurs(p);
  }

  function majCompteurs(p) {
    rendrePied();
    const v = S.verifs[p.id];
    if (!v) return;
    const c = compter(p, v);
    const bloc = dom.corps.querySelector('.imh-tuiles');
    const filtre = S.filtres[p.id] || 'tous';
    const avant = bloc ? [...bloc.querySelectorAll('.imh-tuile')].map(b => b.dataset.filtre).join() : '';
    // Décocher une tâche fait naître « 1 tâche écartée » : une tuile qui
    // n'existait pas. On redessine alors la rangée, et la rangée seulement.
    if (bloc && avant !== categories(p, c, filtre).join()) {
      const focus = document.activeElement && document.activeElement.dataset.action === 'tout';
      bloc.outerHTML = tuiles(p, v, filtre);
      if (focus) dom.corps.querySelector('.imh-tout input')?.focus();
      return;
    }
    dom.corps.querySelectorAll('.imh-tuile').forEach(b => {
      const k = b.dataset.filtre;
      b.querySelector('b').textContent = c[k];
      b.querySelector('span').textContent = libTuile(k, p.type, c[k]);
    });
    const tout = dom.corps.querySelector('.imh-tout input');
    if (tout) tout.checked = gardees(p).length === v.lignes.filter(l => GARDABLES.has(l.statut)).length;
  }

  // ══════════════════════════════════════════════════════════════════
  //  Actions
  // ══════════════════════════════════════════════════════════════════
  function choisirType(ty) {
    S.type = ty;
    S.ecran = 'depot';
    S.erreur = null;
    rendre();
    const z = dom.corps.querySelector('.imh-zone');
    if (z) z.focus();
  }

  function reprendreFichier() {
    const { type, cibles, portee, pour } = S;
    S = Object.assign(neuf(), { type, cibles, portee, pour, ecran: 'depot' });
    rendre();
  }

  async function recevoir(liste) {
    if (S.occupe) return;
    const tous = Array.from(liste || []);
    const fichiers = tous.filter(f => EXT.test(f.name));
    if (!fichiers.length) {
      if (tous.length) { S.erreur = F('err_format_fichier', { x: tous[0].name }); rendre(); }
      return;
    }
    const multi = S.type === 'multiple';
    const lot = multi ? fichiers.slice(0, MAX_FICHIERS - S.fichiers.length) : fichiers.slice(0, 1);
    if (!lot.length) return;
    const base = multi ? S.fichiers.length : 0;
    S.occupe = 'lecture';
    S.enLecture = lot.map(f => f.name);
    S.erreur = tous.length > fichiers.length ? F('err_format_fichier', { x: tous.find(f => !EXT.test(f.name)).name }) : null;
    // ⚠️ Une feuille ajoutée depuis la section « Les feuilles » ne fait pas
    // sauter l'écran : on reste où on est, et le chargement reprend la main.
    if (S.ecran !== 'verifier') S.ecran = 'depot';
    rendre();
    try {
      const fd = new FormData();
      fd.append('type', S.type);
      lot.forEach(f => fd.append('fichiers', f));
      const rep = await envoyer('/api/import/lire', fd);
      rep.parts.forEach(p => {
        const i = Number(p.id.split(':')[0]);
        p.fichierIdx = base + i;
        p.id = `${base + i}:${p.feuille}`;
      });
      if (multi) {
        S.fichiers = S.fichiers.concat(lot);
        S.parts = S.parts.concat(rep.parts);
      } else {
        S.fichiers = lot;
        S.parts = rep.parts;
      }
      const echecs = rep.erreurs || [];
      S.occupe = null;
      if (!S.parts.length) {
        S.erreur = echecs.length ? `${echecs[0].fichier} — ${echecs[0].erreur}` : L('err_vide');
        return rendre();
      }
      if (echecs.length) S.erreur = echecs.map(e => `${e.fichier} — ${e.erreur}`).join(' · ');
      if (!S.active || !multi) S.active = (rep.parts.find(p => p.reconnu) || S.parts[0]).id;
      await preparer();
    } catch (e) {
      S.occupe = null;
      S.erreur = e.message || L('err_reseau');
      rendre();
    }
  }

  // ⚠️ Une réponse lente ne doit jamais écraser une plus récente : chaque
  // vérification porte un jeton, seule la dernière demandée s'affiche.
  async function verifier(p) {
    if (!inclue(p)) return;
    // Un compte se vérifie même sans carto : il n'appartient à aucune.
    if (!S.cibles.length && p.type !== 'users') { delete S.verifs[p.id]; rendre(); return; }
    const jeton = S.jetons[p.id] = (S.jetons[p.id] || 0) + 1;
    S.enCours[p.id] = true;
    rendrePied();
    const zone = dom.corps.querySelector('.imh-liste-zone');
    if (zone && p.id === S.active) zone.classList.add('is-maj');
    try {
      const res = await envoyer('/api/import/verifier', {
        type: p.type, lignes: p.lignes, cibles: S.cibles, choix: S.choix[p.id] || {},
        options: p.type === 'users' ? { creer_roles: !!S.options.creer_roles } : {},
      }, true);
      if (jeton !== S.jetons[p.id]) return;
      S.verifs[p.id] = res;
    } catch (e) {
      if (jeton !== S.jetons[p.id]) return;
      S.erreur = e.message;
    }
    delete S.enCours[p.id];
    rendre();
  }


  /* ⚠️⚠️ LE CHARGEMENT EST BLOQUANT : on ne montre l'écran suivant qu'une
     fois l'IA passée. C'est ce qui permet de n'avoir plus AUCUN bouton pour
     la demander — et ce qu'on y gagne, c'est qu'on n'oublie plus de cliquer
     dessus. Avant, tout ce que portait la colonne « Skills / Knowledge »
     finissait en compétences, en vrac, parce que personne n'y pensait.
     ⚠️ Le temps n'est pas perdu : c'est le MÊME que celui qu'on passait à
     attendre l'IA dans l'écran, simplement payé avant, et une seule fois. */
  async function preparer() {
    const sansCorr = p => (((S.verifs[p.id] || {}).groupes) || [])
      .filter(g => g.mode === 'a_rattacher');
    S.ecran = 'chargement';
    S.erreur = null;
    S.charge = {
      lire: 'fait', rapprocher: 'attend', classer: 'attend',
      lu: {
        lignes: S.parts.filter(inclue).reduce((n, p) => n + p.lignes.length, 0),
        activites: 0,
      },
      rapprochees: null, classes: null, aRapprocher: 0,
    };
    rendre();
    await verifierTout();
    const taches = partsTaches();
    S.charge.lu.activites = taches.reduce(
      (n, p) => n + (((S.verifs[p.id] || {}).groupes) || []).length, 0);
    if (CTX.ia && taches.length) {
      S.charge.aRapprocher = taches.reduce((n, p) => n + sansCorr(p).length, 0);
      if (S.charge.aRapprocher) {
        S.charge.rapprocher = 'cours';
        rendre();
        let pose = 0;
        for (const p of taches) pose += await rapprocherAuto(p);
        S.charge.rapprochees = pose;
      } else {
        S.charge.rapprochees = 0;
      }
      S.charge.rapprocher = 'fait';
      S.charge.classer = 'cours';
      rendre();
      let n = 0;
      for (const p of taches) n += await classerAuto(p);
      S.charge.classes = n;
      S.charge.classer = 'fait';
      rendre();
    }
    S.charge = null;
    figerRattacher();
    S.ouverte = null;
    S.raOuverte = null;
    S.ecran = aRattacher() ? 'rattacher' : 'verifier';
    rendre();
  }

  async function verifierTout() {
    for (const ty of ORDRE) {
      await Promise.all(S.parts.filter(p => p.type === ty && inclue(p)).map(verifier));
    }
  }

  let minuterie = null;
  function planifier(fn) {
    clearTimeout(minuterie);
    minuterie = setTimeout(fn, 280);
  }

  function changerPortee(k) {
    const cibles = CTX.cibles || [];
    S.portee = k;
    if (k === 'active') {
      const a = cibles.find(c => c.active);
      S.cibles = a ? [a.id] : [];
    } else if (k === 'toutes') {
      S.cibles = cibles.map(c => c.id);
    } else if (!S.cibles.length && cibles[0]) {
      S.cibles = [cibles[0].id];
    }
    rendre();
    planifier(relancer);
  }

  function basculerCarto(id) {
    const i = S.cibles.indexOf(id);
    if (i >= 0) S.cibles.splice(i, 1); else S.cibles.push(id);
    rendre();
    planifier(relancer);
  }

  /* ⚠️ Changer la carto change les ACTIVITÉS CANDIDATES : ce que l'IA avait
     rapproché ne vaut plus — `examinees` est justement clé sur la portée. On
     repasse donc par le chargement, le seul endroit où elle travaille. */
  function relancer() {
    if (!S.parts.length || S.ecran === 'choix' || S.ecran === 'depot') return verifierTout();
    return preparer();
  }

  function remplacerPart(ancienne, nouvelle) {
    nouvelle.id = ancienne.id;
    nouvelle.fichierIdx = ancienne.fichierIdx;
    nouvelle.n_feuilles = ancienne.n_feuilles;
    S.parts[S.parts.indexOf(ancienne)] = nouvelle;
    delete S.verifs[ancienne.id];
    delete S.exclus[ancienne.id];
    delete S.choix[ancienne.id];
    delete S.parIA[ancienne.id];
    delete S.filtres[ancienne.id];
  }

  // L'IA lit la feuille ; sa lecture s'affiche et ATTEND qu'on l'accepte.
  async function organiser(p) {
    const f = S.fichiers[p.fichierIdx];
    if (!f || S.occupe) return;
    S.occupe = 'ia';
    S.erreur = null;
    rendre();
    try {
      const fd = new FormData();
      fd.append('type', S.type);
      fd.append('fichier', f);
      fd.append('feuille', p.feuille);
      fd.append('id', p.id);
      if (p.nature_choisie && cartes().includes(p.type)) fd.append('comme', p.type);
      const rep = await envoyer('/api/import/organiser', fd);
      rep.part.nature_choisie = p.nature_choisie;
      S.lecture = { partId: p.id, part: rep.part };
    } catch (e) {
      S.erreur = e.message || L('err_ia');
    }
    S.occupe = null;
    rendre();
  }

  async function utiliserLecture() {
    const l = S.lecture;
    const p = l && S.parts.find(x => x.id === l.partId);
    S.lecture = null;
    if (!p || !l.part.reconnu) return rendre();
    remplacerPart(p, l.part);
    rendre();
    await verifier(l.part);
  }

  async function relireComme(p, ty) {
    const f = S.fichiers[p.fichierIdx];
    if (!f || S.occupe) return;
    if (ty === p.type && p.reconnu) {
      // La nature détectée était la bonne : on la confirme, rien à relire.
      p.nature_choisie = true;
      rendre();
      await verifier(p);
      return;
    }
    S.occupe = 'lecture-part';
    rendre();
    try {
      const fd = new FormData();
      fd.append('type', S.type);
      fd.append('fichiers', f);
      fd.append('feuille', p.feuille);
      fd.append('comme', ty);
      const rep = await envoyer('/api/import/lire', fd);
      const np = rep.parts[0];
      if (!np) throw new Error(L('err_vide'));
      np.nature_choisie = true;
      remplacerPart(p, np);
      S.occupe = null;
      rendre();
      if (inclue(np)) await verifier(np);
    } catch (e) {
      S.occupe = null;
      S.erreur = e.message;
      rendre();
    }
  }

  // L'IA propose des rattachements ; un compte rendu les montre AVANT qu'ils
  // ne touchent la liste. Ce dont elle doute arrive décoché.

  async function importer() {
    const parts = S.parts.filter(p => nbGardees(p) > 0).map(p => {
      const g = new Set(gardees(p));
      // fichier/feuille voyagent avec la part : l'historique de la carto doit
      // pouvoir dire de QUEL dépôt vient chaque ligne.
      return { type: p.type, id: p.id, fichier: p.fichier, feuille: p.feuille,
               lignes: p.lignes.filter(l => g.has(l._i)), choix: S.choix[p.id] || {},
               natures: S.natures[p.id] || {} };
    });
    if (!parts.length || S.occupe) return;
    // Une seule fois : `S.confirme` posé, le clic suivant écrit.
    if (!S.confirme) {
      const reste = laissesDeCote();
      if (reste.lignes) { S.confirme = reste; return rendre(); }
    }
    S.confirme = null;
    S.occupe = 'import';
    S.erreur = null;
    rendrePied();
    dom.fenetre.classList.add('is-import');
    try {
      const rep = await envoyer('/api/import/importer', {
        parts, cibles: S.cibles, options: { creer_roles: !!S.options.creer_roles },
      }, true);
      S.resultat = rep;
      S.ecran = 'fin';
      document.dispatchEvent(new CustomEvent('optiq:import-termine', { detail: rep }));
    } catch (e) {
      S.erreur = e.message || L('err_import');
    }
    S.occupe = null;
    dom.fenetre.classList.remove('is-import');
    rendre();
  }

  // ══════════════════════════════════════════════════════════════════
  //  Événements — délégués une fois pour toutes, le contenu est redessiné
  // ══════════════════════════════════════════════════════════════════
  /* ⚠️⚠️ « Rattacher » et « Vérifier » montrent PLUSIEURS feuilles à la fois,
     là où l'écran d'avant n'en montrait qu'une : une case cochée, un select
     ou un filtre écrirait sinon dans la part ACTIVE, qui n'est pas forcément
     celle de la ligne qu'on vient de toucher. Chaque bloc de feuille porte
     donc son `data-part-id`, et c'est lui qui tranche. */
  function partDe(el) {
    const z = el.closest && el.closest('[data-part-id]');
    const p = z && S.parts.find(x => x.id === z.dataset.partId);
    return p || partActive();
  }

  function clic(e) {
    const el = e.target.closest('button, [data-action]');
    if (!el || !dom.racine.contains(el) || el.disabled) return;
    const ds = el.dataset;
    if (ds.action === 'fermer') return fermer();
    if (ds.type && S.ecran === 'choix') return choisirType(ds.type);
    if (ds.portee) return changerPortee(ds.portee);
    if (ds.carto) return basculerCarto(Number(ds.carto));
    if (ds.part) { S.active = ds.part; return rendre(); }
    // ⚠️ Recliquer la section ouverte la REFERME : sans ce retour, on ne
    // revient jamais à l'écran récapitulatif qu'on est venu lire.
    if (ds.section) { S.ouverte = S.ouverte === ds.section ? null : ds.section; return rendre(); }
    if (ds.raVoir) { S.raOuverte = S.raOuverte === ds.raVoir ? null : ds.raVoir; return rendre(); }
    const p = partDe(el);
    if (ds.filtre) { S.filtres[p.id] = ds.filtre; return rendre(); }
    // ⚠️ Un groupe sans nom d'activité porte la chaîne VIDE : on teste la
    // présence de l'attribut, jamais sa vérité.
    if (ds.activiteSel !== undefined) { S.actSel[p.id] = ds.activiteSel; return rendre(); }
    if (ds.comme) return relireComme(p, ds.comme);
    switch (ds.action) {
      case 'erreur-ok': S.erreur = null; return rendre();
      case 'continuer': S.ecran = 'verifier'; S.ouverte = null; return rendre();
      case 'retour-rattacher': S.ecran = 'rattacher'; S.raOuverte = null; return rendre();
      // Le classement se corrige LÀ OÙ il s'affiche : dans sa section.
      case 've-nature': {
        if (ds.lib) {
          const n = S.natures[p.id] = S.natures[p.id] || {};
          if (ds.nat === 'competence') delete n[ds.lib]; else n[ds.lib] = ds.nat;
        }
        return rendre();
      }
      case 'retour': S.type = null; S.ecran = 'choix'; S.erreur = null; return rendre();
      case 'autre-fichier': return reprendreFichier();
      case 'organiser': return organiser(p);
      case 'lc-utiliser': return utiliserLecture();
      case 'lc-annuler': S.lecture = null; return rendre();
      case 'cf-annuler': S.confirme = null; return rendre();
      case 'act-rat': S.actRat[p.id] = !S.actRat[p.id]; return rendre();
      case 'inverse': S.inverse[p.id] = !S.inverse[p.id]; return rendre();
      case 'deplier-source': S.deplie[p.id] = !S.deplie[p.id]; return rendre();
      case 'deplier-nature': S.natOuverte[p.id] = true; return rendre();
      case 'ignorer':
        S.ignorees[p.id] = !S.ignorees[p.id];
        rendre();
        if (!S.ignorees[p.id]) verifier(p);
        return;
      case 'historique': return ouvrirHistorique(ds.histoCarto);
      case 'histo-retour': S.ecran = S.histoRetour || 'choix'; S.histo = null; return rendre();
      case 'histo-detail': {
        const id = Number(ds.ligne);
        if (S.histo) {
          if (S.histo.deplies.has(id)) S.histo.deplies.delete(id); else S.histo.deplies.add(id);
        }
        return rendre();
      }
      case 'importer': return importer();
      case 'csv': return telechargerCsv();
      case 'encore': {
        const { cibles, portee, pour } = S;
        S = Object.assign(neuf(), { cibles, portee, pour });
        if (modeComptes()) { S.type = 'users'; S.ecran = 'depot'; }
        return rendre();
      }
      case 'rester': S.quitter = false; return rendrePied();
      case 'quitter': return fermer(true);
      default:
    }
  }

  function changement(e) {
    const el = e.target;
    if (el.id === 'imh-inv-q') return filtrerInverse(el.value);
    if (el.id === 'imh-histo-carto') return ouvrirHistorique(el.value);
    if (el.id === 'imh-input' || el.dataset.role === 'ajout') {
      recevoir(el.files);
      el.value = '';
      return;
    }
    const p = partDe(el);
    if (!p) return;
    if (el.dataset.option === 'creer_roles') {
      S.options.creer_roles = el.checked;
      rendre();
      return planifier(verifierTout);
    }

    if (el.classList.contains('imh-cb')) {
      const i = Number(el.dataset.i);
      if (el.checked) exclus(p).delete(i); else exclus(p).add(i);
      return majCase(p, i);
    }
    if (el.dataset.action === 'tout') {
      const v = S.verifs[p.id];
      if (!v) return;
      const ex = exclus(p);
      v.lignes.filter(l => GARDABLES.has(l.statut)).forEach(l => (el.checked ? ex.delete(l._i) : ex.add(l._i)));
      return rendre();
    }
    if (el.classList.contains('imh-sel-inv')) {
      const choix = S.choix[p.id] = S.choix[p.id] || {};
      const act = el.dataset.activite;
      // Une activité ne reçoit qu'un groupe : on retire ce qu'elle portait
      // avant d'écrire le nouveau.
      Object.keys(choix).forEach(k => { if (choix[k] === act) delete choix[k]; });
      if (el.value) {
        choix[el.value] = act;
        if (S.parIA[p.id]) delete S.parIA[p.id][el.value];
      }
      return verifier(p);
    }
    if (el.classList.contains('imh-sel')) {
      const choix = S.choix[p.id] = S.choix[p.id] || {};
      if (el.value === '__ignorer__') choix[el.dataset.groupe] = '';
      else if (el.value) choix[el.dataset.groupe] = el.value;
      else delete choix[el.dataset.groupe];
      // Un choix fait à la main n'est plus « rattaché par l'IA ».
      if (S.parIA[p.id]) delete S.parIA[p.id][el.dataset.groupe];
      return verifier(p);
    }
  }

  function filtrerInverse(q) {
    const p = partActive();
    if (p) S.invFiltre[p.id] = q;
    let visibles = 0;
    dom.corps.querySelectorAll('.imh-inv-l').forEach(li => {
      const ok = correspond(li.dataset.nom || '', q);
      li.hidden = !ok;
      if (ok) visibles += 1;
    });
    const rien = dom.corps.querySelector('.imh-inv-rien');
    if (rien) rien.hidden = visibles > 0;
  }

  const cibleDepot = e => e.target.closest && e.target.closest('.imh-zone, .imh-fe-plus');

  function brancher() {
    dom.racine.addEventListener('click', clic);
    dom.racine.addEventListener('change', changement);
    // ⚠️ `change` n'arrive qu'à la perte de focus : un champ de recherche doit
    // écouter `input`, sinon il ne filtre rien pendant qu'on tape.
    dom.racine.addEventListener('input', e => {
      if (e.target.id === 'imh-inv-q') filtrerInverse(e.target.value);
    });
    // ⚠️ Un fichier lâché à côté de la zone ouvrirait le navigateur dessus et
    // ferait quitter la page : on l'intercepte partout dans la fenêtre.
    dom.racine.addEventListener('dragover', e => {
      e.preventDefault();
      const z = cibleDepot(e);
      if (z && !S.occupe) z.classList.add('survol');
    });
    dom.racine.addEventListener('dragleave', e => {
      const z = cibleDepot(e);
      if (z && !z.contains(e.relatedTarget)) z.classList.remove('survol');
    });
    dom.racine.addEventListener('drop', e => {
      e.preventDefault();
      const z = cibleDepot(e);
      if (z) z.classList.remove('survol');
      if (z || S.ecran === 'depot') recevoir(e.dataTransfer.files);
    });
    dom.corps.addEventListener('keydown', e => {
      const z = e.target.closest('.imh-zone');
      if (z && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault();
        z.querySelector('input').click();
      }
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !dom.racine.hidden) fermer();
    });
  }

  function init() {
    dom.racine = document.getElementById('imh');
    if (!dom.racine) return;
    dom.fenetre = dom.racine.querySelector('.imh-fenetre');
    dom.corps = document.getElementById('imh-corps');
    dom.pied = document.getElementById('imh-pied');
    dom.etapes = document.getElementById('imh-etapes');
    dom.titre = document.getElementById('imh-titre');
    TITRE = dom.titre.textContent;
    dom.sous = document.getElementById('imh-sous');
    dom.logo = document.getElementById('imh-logo');
    brancher();
    // La page dit d'où la fenêtre s'ouvre : la carte (défaut) ou les comptes.
    document.querySelectorAll('#btn-import-full, [data-import-hub]').forEach(b =>
      b.addEventListener('click', () => ouvrir(b.dataset.importHub)));
    window.OptiqImport = { ouvrir };
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
