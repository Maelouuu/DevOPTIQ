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
      classement: null,  // natures de compétence proposées par l'IA, en attente
      natures: {},     // ce qui a été RETENU du classement, par part
      examenCl: {},    // ce que l'IA avait proposé, pour rouvrir l'écran
      clFiltre: {},    // le filtre de la liste du classement, par part
      lecture: null,   // lecture d'une feuille par l'IA, en attente de validation
      recents: null,   // groupes que l'IA vient de rattacher : mis en évidence
      examen: {},      // ce que l'IA a déjà examiné, par part et par portée
      deplie: {},      // correspondance des colonnes ouverte, par part
      natOuverte: {},  // « ce n'est pas ça ? » ouvert, par part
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

  function fermer(force) {
    // Rien n'est écrit avant « Importer » : partir est sans conséquence, mais
    // on ne jette pas une vérification en cours d'examen sur un clic égaré.
    if (!force && S.ecran === 'revue' && S.parts.length && S.occupe !== 'import') {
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
    const vue = S.ecran + (S.rapport ? ':rapport' : '') + (S.lecture ? ':lecture' : '')
      + (S.confirme ? ':confirme' : '');
    dom.fenetre.style.setProperty('--tc', COULEUR[S.type] || '#db2777');
    dom.fenetre.dataset.ecran = S.ecran;
    rendreTete();
    const ecran = { choix: ecranChoix, depot: ecranDepot, revue: ecranRevue,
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
    // Sans choix de nature, l'étape « Nature » n'existe pas : une étape déjà
    // franchie avant d'avoir rien fait se lit comme une étape sautée.
    const ecrans = modeComptes() ? ['depot', 'revue', 'fin'] : ['choix', 'depot', 'revue', 'fin'];
    const i = ecrans.indexOf(S.ecran);
    const etapes = [L('etape_nature'), L('etape_fichier'), L('etape_verif'), L('etape_import')]
      .slice(modeComptes() ? 1 : 0);
    dom.etapes.innerHTML = etapes.map((lib, j) => {
      const cl = j < i ? 'fait' : (j === i ? 'ici' : '');
      const puce = j < i ? '<i class="fa-solid fa-check"></i>' : String(j + 1);
      return `<li class="${cl}"${j === i ? ' aria-current="step"' : ''}><span>${puce}</span><em>${esc(lib)}</em></li>`;
    }).join('');
    const sous = {
      choix: L('sous_choix'),
      depot: S.type ? F('sous_depot', { x: nature(S.type).nom }) : '',
      revue: S.rapport || S.lecture ? L('sous_ia') : L('sous_revue'),
      fin: L('sous_fin'),
    }[S.ecran];
    dom.sous.textContent = sous || '';
    dom.logo.innerHTML = `<i class="fa-solid ${S.type ? ICONE[S.type] : 'fa-file-import'}"></i>`;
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
  function ecranRevue() {
    // ⚠️ La confirmation prend TOUT l'écran : elle porte sur l'import
    // entier, pas sur une feuille. Posée dans une part, on la lirait
    // comme une remarque sur cette feuille-là.
    if (S.confirme) return blocConfirme();
    const p = partActive();
    if (!p) return '';
    if (S.type !== 'multiple') {
      return `<div class="imh-revue" style="--tc:${COULEUR[p.type] || COULEUR[S.type]}">
        ${tetePart(p)}${corpsPart(p)}
      </div>`;
    }
    return `<div class="imh-revue is-multi">
      <div class="imh-split">
        ${rail()}
        <div class="imh-part" style="--tc:${COULEUR[p.type] || '#94a3b8'}">
          ${tetePart(p)}${corpsPart(p)}
        </div>
      </div>
    </div>`;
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
  function corpsPart(p) {
    if (S.lecture && S.lecture.partId === p.id) return blocLecture(S.lecture.part);
    if (S.rapport && S.rapport.partId === p.id) return blocRapport();
    if (S.classement && S.classement.partId === p.id) return blocClassement();
    if (S.ignorees[p.id]) return blocIgnoree();
    if (p.type === 'comptes') return blocComptes(p);
    if (aConfirmer(p)) return blocAmbigu(p) + blocSource(p);
    if (!p.type || !p.reconnu) return blocNonReconnu(p);
    return blocListe(p);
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
    const fige = S.rapport || S.lecture;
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
      ${p.reconnu && !fige ? blocPortee() : ''}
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

  function blocListe(p) {
    const v = S.verifs[p.id];
    if (!S.cibles.length && p.type !== 'users') {
      return `<div class="imh-vide"><i class="fa-solid fa-map-location-dot"></i>${esc(L('choisir_carto'))}</div>`;
    }
    if (!v) return `<div class="imh-attente"><i class="fa-solid fa-circle-notch fa-spin"></i>${esc(L('verification'))}</div>`;
    if (!v.lignes.length) return `<div class="imh-vide"><i class="fa-regular fa-folder-open"></i>${esc(L('aucune_ligne'))}</div>`;
    const filtre = S.filtres[p.id] || 'tous';
    const bandeau = `<div class="imh-bandeau">${tuiles(p, v, filtre)}${barreIA(p, v)}</div>`;
    if (p.type !== 'taches') {
      return `<div class="imh-liste-zone${S.enCours[p.id] ? ' is-maj' : ''}">
        ${bandeau}${listePlate(p, v, filtre)}
      </div>`;
    }
    if (S.inverse[p.id]) {
      const restants = v.groupes.filter(g => g.mode === 'a_rattacher');
      return `<div class="imh-liste-zone${S.enCours[p.id] ? ' is-maj' : ''}">
        ${bandeau}${panneauInverse(p, v, restants)}
      </div>`;
    }
    const g = activiteOuverte(p, v);
    return `<div class="imh-liste-zone is-duo${S.enCours[p.id] ? ' is-maj' : ''}">
      ${bandeau}
      <div class="imh-duo">${colonneActivites(p, v, g)}${voletActivite(p, v, g, filtre)}</div>
    </div>`;
  }

  /* ⚠️ CE QUE LA FEUILLE APPORTE EN PLUS DES TÂCHES.
     Le rail de gauche liste les FEUILLES du fichier, pas les natures de
     données : un fichier à une seule feuille de tâches n'affiche qu'une
     carte, et on a lu « l'import ne récupère que les tâches » — alors que ses
     colonnes Garant, Réalisateur, Approbateur, Outils et Compétences partent
     avec. Ce n'était pas un défaut de lecture : l'écran ne disait pas ce
     qu'il allait écrire.
     ⚠️ Les libellés sont ÉCRITS : une clé assemblée échappe au contrôle de
     couverture — le jour où une nature s'ajoute, sa phrase s'afficherait en
     clair. ⚠️ Une nature à zéro ne s'affiche pas : « 0 outil » n'apprend rien. */
  function blocApporte(v) {
    const a = v && v.apporte;
    if (!a) return '';
    const items = [
      P('ap_roles', a.roles), P('ap_outils', a.outils), P('ap_competences', a.competences),
    ].filter((lib, i) => [a.roles, a.outils, a.competences][i] > 0);
    if (!items.length) return '';
    return `<span class="imh-ap" title="${esc(L('ap_quoi'))}">${esc(L('ap_titre'))} ${esc(items.join(' · '))}</span>`;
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

  // ══════════════════════════════════════════════════════════════════
  //  Les tâches : DEUX COLONNES
  // ══════════════════════════════════════════════════════════════════
  /* ⚠️⚠️ TRANCHÉ SUR MAQUETTE, à l'échelle réelle, avant d'écrire une ligne.
     Mesuré sur le fichier du pilote (185 lignes, 25 activités) : l'ancienne
     liste demandait ≈ 17 500 px de défilement pour un corps qui en montre
     703 — en-tête de groupe 134 px, ligne de tâche 76 px.
     Or la vraie décision de cet écran, ce sont les 25 RATTACHEMENTS, pas les
     185 lignes. La colonne de GAUCHE les porte tous et tient presque en
     entier ; la droite montre les tâches de celle qu'on choisit.
     ⚠️ Prix assumé, et il est réel : pour relire les 185 lignes il faut
     passer activité par activité. Les rôles et les outils, qui n'ont rien à
     rattacher, gardent leur liste à plat. */

  // Celle qui est ouverte à droite. Par défaut la première qui réclame une
  // décision : on entre sur ce qui reste à faire, jamais sur un écran vide.
  function activiteOuverte(p, v) {
    const vu = v.groupes.find(g => g.activite_fichier === S.actSel[p.id]);
    return vu || v.groupes.find(g => g.mode === 'a_rattacher') || v.groupes[0] || null;
  }

  // ⚠️ L'état d'un rattachement se dit à UN seul endroit : les deux colonnes
  // le lisent, et deux libellés pour un même fait finiraient par diverger.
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

  function colonneActivites(p, v, ouvert) {
    const q = S.actFiltre[p.id] || '';
    const rat = v.groupes.filter(g => g.mode === 'a_rattacher');
    const seulRat = !!S.actRat[p.id];
    const parIA = S.parIA[p.id] || {};
    const lignes = v.groupes.map((g, i) => ligneActivite(p, g, ouvert, q, seulRat, parIA, i)).join('');
    // ⚠️ L'autre sens de lecture (« partir des activités sans tâches ») n'a de
    // raison d'être que s'il RESTE des activités du fichier sans
    // correspondance : tout rattaché, il n'ouvrirait qu'un écran vide.
    const inverse = rat.length
      ? `<div class="imh-col-p"><button type="button" class="imh-btn-sec is-petit" data-action="inverse"><i class="fa-solid fa-right-left"></i>${esc(L('inv_bouton'))}</button></div>`
      : '';
    return `<div class="imh-col">
      <div class="imh-col-t">
        <span class="imh-col-h">
          <strong>${esc(L('col_titre'))}</strong>
          <b>${v.groupes.length}</b>
          <span class="imh-col-sp"></span>
          ${rat.length ? `<button type="button" class="imh-col-rat${seulRat ? ' on' : ''}" data-action="act-rat" aria-pressed="${seulRat}">${esc(P('col_rat', rat.length))}</button>` : ''}
        </span>
        ${blocApporte(v)}
        <label class="imh-col-q"><i class="fa-solid fa-magnifying-glass"></i>
          <input type="search" id="imh-act-q" value="${esc(q)}" placeholder="${esc(L('col_q'))}"></label>
      </div>
      <div class="imh-col-l">${lignes}
        <div class="imh-vide imh-col-rien" id="imh-col-rien" hidden>${esc(L('filtre_vide'))}</div>
      </div>
      ${inverse}
    </div>`;
  }

  // ⚠️ L'ordre ne bouge JAMAIS : c'est celui du fichier. Trier par urgence
  // déplacerait la ligne qu'on vient de rattacher sous le pointeur — d'où un
  // interrupteur « n à rattacher » qui FILTRE, et jamais un tri.
  function ligneActivite(p, g, ouvert, q, seulRat, parIA, i) {
    const ia = estParIA(g, parIA) ? parIA[g.activite_fichier] : null;
    const e = etatActivite(g, ia);
    const on = !!ouvert && g.activite_fichier === ouvert.activite_fichier;
    const nom = g.activite_fichier || L('sans_activite');
    const cache = !correspond(nom, q) || (seulRat && g.mode !== 'a_rattacher');
    const recent = S.recents && S.recents.partId === p.id
      && S.recents.noms.indexOf(g.activite_fichier) >= 0;
    return `<button type="button" class="imh-ca ${e.cl}${on ? ' on' : ''}${recent ? ' is-recent' : ''}"
        data-activite-sel="${esc(g.activite_fichier)}" data-nom="${esc(nom)}"
        data-mode="${esc(g.mode)}" style="--i:${Math.min(i, 14)}"
        aria-pressed="${on}"${cache ? ' hidden' : ''}>
      <span class="imh-ca-s">${e.signe}</span>
      <span class="imh-ca-t"><strong>${esc(nom)}</strong><small>${esc(e.txt)}</small></span>
      <span class="imh-ca-n">${g.lignes.length}</span>
    </button>`;
  }

  function voletActivite(p, v, g, filtre) {
    if (!g) return `<div class="imh-volet"><div class="imh-vide">${esc(L('aucune_ligne'))}</div></div>`;
    const ia = estParIA(g, S.parIA[p.id] || {}) ? S.parIA[p.id][g.activite_fichier] : null;
    const e = etatActivite(g, ia);
    const lignes = g.lignes.filter(l => filtre === 'tous' || issue(p, l) === filtre);
    const corps = lignes.length
      ? `<div class="imh-liste">${lignes.map(l => ligne(p, l)).join('')}</div>`
      : `<div class="imh-vide">${esc(L('filtre_vide'))}</div>`;
    return `<div class="imh-volet m-${g.mode}">
      <div class="imh-volet-t">
        <div class="imh-volet-h">
          <strong>${esc(g.activite_fichier || L('sans_activite'))}</strong>
          <span class="imh-g-n">${esc(P('n_taches', g.lignes.length))}</span>
          ${g.garant ? `<span class="imh-chip c-garant"><i class="fa-solid fa-shield-halved"></i>${esc(F('garant', { x: g.garant }))}</span>` : ''}
        </div>
        <div class="imh-volet-d">
          <span class="imh-mini">${esc(L('dans_carto'))}</span>
          ${selectActivite(g, v)}
          <span class="imh-leg ${e.cl}"><span>${esc(e.txt)}</span>${e.conf ? jauge(e.conf) : ''}</span>
          ${e.raison ? `<em class="imh-leg-r">${esc(e.raison)}</em>` : ''}
          ${g.choix && g.n_cibles > 1 ? `<span class="imh-g-n">${esc(F('dans_n_cartos', { n: g.n_cartos, total: g.n_cibles }))}</span>` : ''}
        </div>
      </div>
      ${corps}
    </div>`;
  }

  // ⚠️ Le filtre MASQUE, il ne re-rend pas : le curseur du champ qu'on tape ne
  // doit pas se perdre. Et il passe par `correspond`, le normaliseur de cette
  // fenêtre — deux normalisations finiraient par ne plus se reconnaître.
  function filtrerActivites(q) {
    const p = partActive();
    if (!p) return;
    S.actFiltre[p.id] = q;
    const seulRat = !!S.actRat[p.id];
    let vus = 0;
    dom.corps.querySelectorAll('.imh-ca').forEach(el => {
      const ok = correspond(el.dataset.nom || '', q)
        && (!seulRat || el.dataset.mode === 'a_rattacher');
      el.hidden = !ok;
      if (ok) vus += 1;
    });
    const rien = document.getElementById('imh-col-rien');
    if (rien) rien.hidden = vus > 0;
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


  // ⚠️ L'ordre est FIXÉ au rendu — ce dont l'IA doute d'abord, c'est ce qu'on
  // doit regarder — et il ne bouge plus ensuite : une ligne qui changerait de
  // place en changeant de nature se déroberait sous le pointeur.
  function blocClassement() {
    const r = S.classement;
    const rang = { low: 0, medium: 1, high: 2 };
    const ordre = r.libelles.slice().sort((a, b) => {
      const pa = r.props[a], pb = r.props[b];
      return (pa ? rang[pa.confiance] : 3) - (pb ? rang[pb.confiance] : 3);
    });
    const lignes = ordre.map((x, i) => {
      const pr = r.props[x];
      const choisi = r.choix[x] || 'competence';
      const boutons = CL_NATURES.map(nat => `<button type="button" class="imh-cl-b${choisi === nat ? ' on' : ''}" data-action="cl-nature" data-lib="${esc(x)}" data-nat="${nat}">${esc(libNature(nat))}</button>`).join('');
      return `<div class="imh-cl" data-lib="${esc(x)}" style="--i:${i}">
        <div class="imh-cl-t"><strong>${esc(x)}</strong>
          ${pr && pr.confiance !== 'high' ? jauge(pr.confiance) : ''}
          ${pr && pr.raison ? `<small>${esc(pr.raison)}</small>` : ''}
          ${pr ? '' : `<small>${esc(L('cl_non_classe'))}</small>`}</div>
        <div class="imh-cl-seg" role="group" aria-label="${esc(x)}">${boutons}</div>
      </div>`;
    }).join('');
    return `<div class="imh-rapport">
      <div class="imh-rp-tete">
        <span class="imh-ia-ic"><i class="fa-solid fa-wand-magic-sparkles"></i></span>
        <div><h3>${esc(L('cl_titre'))}</h3><p>${esc(P('cl_examines', r.libelles.length))}</p></div>
      </div>
      <div class="imh-cl-barre">
        <input type="search" id="imh-cl-q" class="imh-cl-q" placeholder="${esc(L('cl_q'))}" value="${esc(S.clFiltre[r.partId] || '')}">
        <span class="imh-cl-bilan" id="imh-cl-bilan">${esc(bilanClassement())}</span>
      </div>
      <div class="imh-cl-liste">${lignes}</div>
      <div class="imh-vide imh-cl-rien" id="imh-cl-vide" hidden>${esc(L('cl_vide'))}</div>
    </div>`;
  }

  function bilanClassement() {
    const r = S.classement;
    const c = { savoir: 0, savoir_faire: 0, competence: 0 };
    r.libelles.forEach(x => { c[r.choix[x] || 'competence']++; });
    // ⚠️ Chaque morceau passe par `P()` : la règle du singulier n'est pas la
    // même d'une langue à l'autre, et une phrase plate à trois nombres
    // écrivait « 2 compétence ».
    return F('cl_bilan', {
      s: P('cl_n_savoir', c.savoir),
      f: P('cl_n_savoir_faire', c.savoir_faire),
      c: P('cl_n_competence', c.competence),
    });
  }

  // ⚠️ SUR PLACE : réécrire la liste ferait sauter la ligne qu'on vient de
  // toucher, et perdrait le texte du champ de recherche.
  // ⚠️ On compare `dataset.lib`, on ne bâtit pas de sélecteur : un libellé
  // porte des guillemets et des crochets, et l'échapper pour CSS serait une
  // occasion de se tromper pour rien.
  function majClassement(lib) {
    const r = S.classement;
    if (!r) return;
    dom.corps.querySelectorAll('[data-action="cl-nature"]').forEach(b => {
      if (b.dataset.lib === lib) {
        b.classList.toggle('on', b.dataset.nat === (r.choix[lib] || 'competence'));
      }
    });
    const bil = document.getElementById('imh-cl-bilan');
    if (bil) bil.textContent = bilanClassement();
    rendrePied();
  }

  // ⚠️ Le filtre MASQUE, il ne re-rend pas : le curseur du champ qu'on tape ne
  // doit pas se perdre. Et il passe par `correspond`, le normaliseur de cette
  // fenêtre — deux normalisations finiraient par ne plus se reconnaître.
  function filtrerClassement(q) {
    const r = S.classement;
    if (!r) return;
    S.clFiltre[r.partId] = q;
    let vus = 0;
    dom.corps.querySelectorAll('.imh-cl').forEach(el => {
      const ok = correspond(el.dataset.lib || '', q);
      el.hidden = !ok;
      if (ok) vus += 1;
    });
    const vide = document.getElementById('imh-cl-vide');
    if (vide) vide.hidden = vus > 0;
  }

  /* ⚠️⚠️ IL APPLIQUE, il n'ouvre pas l'écran. C'est la différence avec
     `classer()` : ici personne n'a rien demandé, donc on ne détourne pas le
     regard de ce qu'on était venu faire — on décide, et la barre dit ce qui
     a été décidé, avec sa précision et le bouton qui rouvre.
     ⚠️ Ce dont l'IA DOUTE n'est pas retenu (même règle que `classer`) : un
     « low » posé tout seul se glisserait dans l'import sans que personne ne
     l'ait vu. Il reste compétence, et la barre dit combien sont à vérifier.
     ⚠️ Un échec est SILENCIEUX : `S.erreur` bloquerait l'écran pour une
     analyse que personne n'a demandée. `S.examenCl` n'étant pas posé, la
     barre repropose le bouton — rien n'est perdu.
     ⚠️ `S.examenCl[p.id]` garde de relancer à chaque vérification : la
     portée change, la liste se revérifie, et l'IA serait rappelée pour rien. */
  async function classerAuto(p) {
    if (S.occupe || !CTX.ia || p.type !== 'taches') return;
    if (S.examenCl[p.id] || S.natures[p.id]) return;
    const libelles = libellesCompetences(p);
    if (!libelles.length) return;
    S.occupe = 'classer';
    rendre();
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
    } catch (e) { /* silencieux : la barre repropose le bouton */ }
    S.occupe = null;
    rendre();
  }

  async function classer(p) {
    if (S.occupe) return;
    const libelles = libellesCompetences(p);
    if (!libelles.length) return;
    S.occupe = 'classer';
    rendre();
    try {
      const rep = await envoyer('/api/import/classer', { competences: libelles }, true);
      const props = rep.propositions || {};
      const choix = {};
      // ⚠️ Ce dont l'IA DOUTE n'est pas pré-retenu : c'est au lecteur de
      // trancher, et un « low » pré-coché se glisserait dans l'import.
      libelles.forEach(x => {
        choix[x] = props[x] && props[x].confiance !== 'low' ? props[x].nature : 'competence';
      });
      S.classement = { partId: p.id, libelles, props, choix };
    } catch (e) {
      S.erreur = e.message || L('err_ia');
    }
    S.occupe = null;
    rendre();
  }

  // On revient sur un classement déjà retenu : il se rouvre TEL QU'IL EST,
  // propositions de l'IA comprises, pour qu'on voie ce qu'on avait gardé.
  function reclasser(p) {
    const libelles = libellesCompetences(p);
    if (!libelles.length) return;
    const n = naturesDe(p);
    const choix = {};
    libelles.forEach(x => { choix[x] = n[x] || 'competence'; });
    S.classement = { partId: p.id, libelles, props: S.examenCl[p.id] || {}, choix };
    rendre();
  }

  function appliquerClassement() {
    const r = S.classement;
    S.classement = null;
    if (!r) return rendre();
    const out = {};
    r.libelles.forEach(x => {
      if (r.choix[x] === 'savoir' || r.choix[x] === 'savoir_faire') out[x] = r.choix[x];
    });
    S.natures[r.partId] = out;
    S.examenCl[r.partId] = r.props;
    rendre();
  }

  const estParIA = (g, parIA) => g.mode === 'manuel' && parIA[g.activite_fichier]
    && parIA[g.activite_fichier].activite === g.choix;

  const nbTaches = groupes => groupes.reduce((n, g) => n + g.lignes.length, 0);

  /* ⚠️⚠️ UNE SEULE LIGNE. Il y en avait TROIS, empilées, chacune avec son
     bouton à droite et son dégradé rose-violet : « rapprocher avec l'IA »,
     « classé par l'IA sans attendre », « l'IA a rattaché n tâches ». 171 px à
     elles trois, et on ne savait plus laquelle parlait de quoi.
     ⚠️⚠️ Et le travail de l'IA ne vit PLUS dans une bande : il se voit LÀ OÙ
     IL S'APPLIQUE — le classement dans le compte de chaque ligne (savoirs et
     savoir-faire séparés), le rattachement dans le menu et l'état de chaque
     activité. Cette ligne ne fait que résumer ce qui a été fait, dire ce qui
     reste, et rouvrir. */
  function barreIA(p, v) {
    if (p.type !== 'taches') return '';
    const libelles = libellesCompetences(p);
    const restants = (v.groupes || []).filter(g => g.mode === 'a_rattacher');
    const vus = examinees(p);
    const aExaminer = restants.filter(g => !(g.activite_fichier in vus));
    if (!CTX.ia) {
      // ⚠️ On le DIT : sans clé, ces lignes restent en l'état. Un silence
      // laisserait croire que la colonne est perdue.
      const dits = [
        restants.length ? P('a_rattacher_sans_ia', nbTaches(restants)) : '',
        libelles.length ? P('classer_sans_ia', libelles.length) : '',
      ].filter(Boolean);
      if (!dits.length) return '';
      return `<div class="imh-ia is-sans"><i class="fa-solid fa-link-slash"></i>
        <span class="imh-ia-t">${esc(dits.join(' '))}</span></div>`;
    }
    const n = naturesDe(p);
    const s = libelles.filter(x => n[x] === 'savoir').length;
    const f = libelles.filter(x => n[x] === 'savoir_faire').length;
    const ex = S.examenCl[p.id];
    const doute = ex ? libelles.filter(x => ex[x] && ex[x].confiance === 'low').length : 0;
    const parIA = S.parIA[p.id] || {};
    const nIA = (v.groupes || []).filter(g => estParIA(g, parIA)).length;
    const faits = [];
    if (s || f) faits.push(F('cl_applique', { s: P('cl_n_savoir', s), f: P('cl_n_savoir_faire', f) }));
    if (nIA) faits.push(P('ia_rattachees', nIA));
    const restes = [];
    if (doute) restes.push(F('cl_doute', { n: doute }));
    if (restants.length) restes.push(P('ia_reste_rat', nbTaches(restants)));
    const occupe = S.occupe === 'classer' || S.occupe === 'rapprocher';
    const b = (act, ic, lib, fort) => `<button type="button" class="${fort ? 'imh-btn-ia' : 'imh-btn-lien'}" data-action="${act}"${occupe ? ' disabled' : ''}><i class="fa-solid ${ic}"></i>${esc(lib)}</button>`;
    const actions = [];
    if (aExaminer.length) actions.push(b('rapprocher', 'fa-wand-magic-sparkles', L('ia_rapprocher'), true));
    else if (restants.length && Object.keys(vus).length) actions.push(b('revoir', 'fa-rotate-left', L('voir_ia')));
    if (ex) actions.push(b('reclasser', 'fa-list-check', L('cl_revoir')));
    else if (libelles.length) actions.push(b('classer', 'fa-wand-magic-sparkles', L('ia_classer'), true));
    if (!faits.length && !restes.length && !actions.length) return '';
    // ⚠️ L'attente se DIT, elle ne se devine pas à une icône qui tourne : le
    // classement part tout seul à la vérification, et sans ce mot on ne sait
    // pas pourquoi les boutons sont éteints.
    if (occupe) restes.unshift(L('ia_en_cours'));
    const txt = faits.length
      ? `<strong>${esc(faits.join(' · '))}</strong>${restes.length ? `<span class="imh-ia-r">${esc(restes.join(' · '))}</span>` : ''}`
      : `<span>${esc(restes.join(' · ') || P('ia_classer_texte', libelles.length))}</span>`;
    return `<div class="imh-ia${occupe ? ' is-anime' : ''}">
      <i class="fa-solid ${occupe ? 'fa-circle-notch fa-spin' : 'fa-wand-magic-sparkles'}"></i>
      <span class="imh-ia-t">${txt}</span>${actions.join('')}</div>`;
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
  function blocRapport() {
    const r = S.rapport;
    // Le compte rendu parle de TÂCHES comme le reste de la fenêtre : une
    // ligne, c'est le nom d'activité écrit dans le fichier — et les tâches
    // qu'il porte.
    const combien = n => (r.taches && r.taches[n]) || 0;
    const total = r.noms.reduce((s, n) => s + combien(n), 0);
    const trouves = r.noms.reduce((s, n) => s + (r.props[n] ? combien(n) : 0), 0);
    const lignes = r.noms.map((n, i) => {
      const pr = r.props[n];
      const src = `<div class="imh-rp-src"><span class="imh-mini">${esc(L('dans_fichier'))}</span><strong>${esc(n)}</strong>
          ${combien(n) ? `<small>${esc(P('n_taches', combien(n)))}</small>` : ''}</div>
        <i class="fa-solid fa-arrow-right-long imh-rp-fl" aria-hidden="true"></i>`;
      if (!pr) {
        return `<div class="imh-rp is-vide" style="--i:${i}"><span class="imh-rp-case"></span>${src}
          <div class="imh-rp-dest"><span class="imh-mini">${esc(L('rp_propose'))}</span><strong>${esc(L('rp_rien'))}</strong><small>${esc(L('rp_rien_suite'))}</small></div></div>`;
      }
      const on = r.retenus.has(n);
      return `<label class="imh-rp${on ? ' on' : ''} c-${pr.confiance}" style="--i:${i}">
        <input type="checkbox" class="imh-rp-cb" data-nom="${esc(n)}"${on ? ' checked' : ''}>
        <span class="imh-rp-case"><i class="fa-solid fa-check"></i></span>
        ${src}
        <div class="imh-rp-dest"><span class="imh-mini">${esc(L('rp_propose'))}</span><strong>${esc(pr.activite)}</strong>
          ${jauge(pr.confiance)}${pr.raison ? `<small>${esc(pr.raison)}</small>` : ''}</div>
      </label>`;
    }).join('');
    return `<div class="imh-rapport">
      <div class="imh-rp-tete">
        <span class="imh-ia-ic"><i class="fa-solid fa-wand-magic-sparkles"></i></span>
        <div><h3>${esc(L('rp_titre'))}</h3><p>${esc(P('rp_examinees', total))} · ${esc(P('rp_rapprochees', trouves))}</p></div>
      </div>
      <p class="imh-rp-consigne"><i class="fa-solid fa-circle-info"></i>${esc(L('rp_consigne'))}</p>
      <div class="imh-rp-liste">${lignes}</div>
    </div>`;
  }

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

  function rail() {
    const unSeulFichier = new Set(S.parts.map(p => p.fichier)).size === 1;
    const items = S.parts.map(p => {
      const v = S.verifs[p.id];
      const etat = S.ignorees[p.id] ? L('rail_ignoree')
        : p.type === 'comptes' ? L('rail_comptes')
        : !p.type ? L('rail_nature')
        : !p.reconnu ? L('rail_organiser')
        : aConfirmer(p) ? L('rail_confirmer')
        : v ? P('rail_gardees', nbGardees(p)) : '…';
      const cl = [p.id === S.active ? 'ici' : '', S.ignorees[p.id] || p.type === 'comptes' ? 'is-ignoree' : '',
                  inclue(p) ? 'is-ok' : 'is-attente'].join(' ');
      const titre = p.type === 'comptes' ? L('cpt_rail') : (p.type ? nature(p.type).nom : L('nature_inconnue'));
      return `<button type="button" class="imh-rail-i ${cl}" data-part="${esc(p.id)}" style="--tc:${COULEUR[p.type] || '#94a3b8'}"${S.rapport || S.lecture ? ' disabled' : ''}>
        <span class="imh-rail-ic"><i class="fa-solid ${ICONE[p.type] || 'fa-question'}"></i></span>
        <span class="imh-rail-txt"><strong>${esc(titre)}</strong>
          ${sous(p, titre, unSeulFichier)}</span>
        <span class="imh-rail-etat">${esc(etat)}</span>
      </button>`;
    }).join('');
    const plein = S.fichiers.length >= MAX_FICHIERS || S.rapport || S.lecture;
    // Un seul fichier pour toutes les feuilles : son nom se dit UNE fois, en
    // tête — répété sur chaque ligne, il poussait le nom de l'onglet dehors.
    const fichiers = [...new Set(S.parts.map(p => p.fichier))];
    const entete = fichiers.length === 1
      ? `<span class="imh-rail-fichier"><i class="fa-regular fa-file-excel"></i>${esc(fichiers[0])}</span>`
      : '';
    return `<nav class="imh-rail" aria-label="${esc(L('feuilles'))}">
      <span class="imh-mini">${esc(P('n_feuilles', S.parts.length))}</span>
      ${entete}
      ${items}
      ${plein ? '' : `<label class="imh-rail-plus"><input type="file" data-role="ajout" accept=".xlsx,.xlsm,.csv" multiple hidden><i class="fa-solid fa-plus"></i>${esc(L('ajouter_fichiers'))}</label>`}
    </nav>`;
  }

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
    if (S.ecran === 'revue' && S.confirme) {
      g = `<button type="button" class="imh-btn-sec" data-action="cf-annuler"><i class="fa-solid fa-arrow-left"></i>${esc(L('cf_revenir'))}</button>`;
      d = `<button type="button" class="imh-btn-prim" data-action="importer"${S.occupe === 'import' ? ' disabled' : ''}>${S.occupe === 'import'
        ? `<i class="fa-solid fa-circle-notch fa-spin"></i>${esc(L('import_en_cours'))}`
        : `<i class="fa-solid fa-file-import"></i>${esc(L('cf_importer'))}`}</button>`;
    } else if (S.ecran === 'revue' && S.rapport) {
      const n = S.rapport.retenus.size;
      g = `<button type="button" class="imh-btn-sec" data-action="rp-annuler"><i class="fa-solid fa-xmark"></i>${esc(L('annuler'))}</button>`;
      d = `<button type="button" class="imh-btn-ia" data-action="rp-appliquer"${n ? '' : ' disabled'}><i class="fa-solid fa-check"></i>${esc(P('rp_appliquer', n))}</button>`;
    } else if (S.ecran === 'revue' && S.classement) {
      const r = S.classement;
      const n = r.libelles.filter(x => r.choix[x] === 'savoir' || r.choix[x] === 'savoir_faire').length;
      g = `<button type="button" class="imh-btn-sec" data-action="cl-annuler"><i class="fa-solid fa-xmark"></i>${esc(L('annuler'))}</button>`;
      d = `<button type="button" class="imh-btn-ia" data-action="cl-appliquer"><i class="fa-solid fa-check"></i>${esc(P('cl_appliquer', n))}</button>`;
    } else if (S.ecran === 'revue' && S.lecture) {
      const np = S.lecture.part;
      g = `<button type="button" class="imh-btn-sec" data-action="lc-annuler"><i class="fa-solid fa-xmark"></i>${esc(L('annuler'))}</button>`;
      d = np.type ? `<button type="button" class="imh-btn-ia" data-action="lc-utiliser"${np.reconnu ? '' : ' disabled'}><i class="fa-solid fa-check"></i>${esc(L('lc_utiliser'))}</button>` : '';
    } else if (S.ecran === 'revue') {
      g = `<button type="button" class="imh-btn-sec" data-action="autre-fichier"><i class="fa-solid fa-arrow-left"></i>${esc(L('retour_fichier'))}</button>`;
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
    const etat = dom.corps.querySelector(`.imh-rail-i[data-part="${CSS.escape(p.id)}"] .imh-rail-etat`);
    if (etat) etat.textContent = P('rail_gardees', nbGardees(p));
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
    if (S.ecran !== 'revue') S.ecran = 'depot';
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
      S.ecran = 'revue';
      rendre();
      await verifierTout();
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
      // ⚠️⚠️ Le classement part TOUT SEUL : attendre un clic, c'est compter
      // sur un geste qu'on oublie — et tout ce que la colonne « Skills /
      // Knowledge » portait finissait alors en compétences, en vrac.
      // Il ne s'ouvre PAS à l'écran : on est venu vérifier les tâches. Il
      // décide, et sa barre dit ce qu'il a décidé.
      classerAuto(p);
    } catch (e) {
      if (jeton !== S.jetons[p.id]) return;
      S.erreur = e.message;
    }
    delete S.enCours[p.id];
    rendre();
    montrerRecents();
  }

  // Ce que l'IA vient de rattacher ne se perd pas dans la liste : on y amène
  // le regard, une fois.
  function montrerRecents() {
    if (!S.recents || !S.recents.defiler) return;
    const el = dom.corps.querySelector('.imh-ca.is-recent');
    if (!el) return;
    S.recents.defiler = false;
    el.scrollIntoView({ block: 'center' });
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
    planifier(verifierTout);
  }

  function basculerCarto(id) {
    const i = S.cibles.indexOf(id);
    if (i >= 0) S.cibles.splice(i, 1); else S.cibles.push(id);
    rendre();
    planifier(verifierTout);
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
  async function rapprocher(p) {
    const v = S.verifs[p.id];
    if (!v || S.occupe) return;
    const vus = examinees(p);
    const groupes = v.groupes.filter(g => g.mode === 'a_rattacher' && !(g.activite_fichier in vus));
    const noms = groupes.map(g => g.activite_fichier);
    const taches = {};
    groupes.forEach(g => { taches[g.activite_fichier] = g.lignes.length; });
    if (!noms.length) return;
    const cle = S.cibles.join(',');
    S.occupe = 'rapprocher';
    rendre();
    try {
      const rep = await envoyer('/api/import/rapprocher', { noms, cibles: S.cibles }, true);
      const props = rep.propositions || {};
      S.rapport = {
        partId: p.id, noms, props, taches,
        retenus: new Set(noms.filter(n => props[n] && props[n].confiance !== 'low')),
      };
      const ex = S.examen[p.id] && S.examen[p.id].cle === cle ? S.examen[p.id]
        : (S.examen[p.id] = { cle, props: {} });
      noms.forEach(n => { ex.props[n] = props[n] || null; });
    } catch (e) {
      S.erreur = e.message || L('err_ia');
    }
    S.occupe = null;
    rendre();
  }

  // On revient sur des propositions qu'on avait laissées : rien n'est
  // pré-coché, c'est un choix délibéré.
  function revoir(p) {
    const v = S.verifs[p.id];
    if (!v) return;
    const vus = examinees(p);
    const groupes = v.groupes.filter(g => g.mode === 'a_rattacher' && vus[g.activite_fichier]);
    const noms = groupes.map(g => g.activite_fichier);
    if (!noms.length) return;
    const props = {};
    const taches = {};
    groupes.forEach(g => {
      props[g.activite_fichier] = vus[g.activite_fichier];
      taches[g.activite_fichier] = g.lignes.length;
    });
    S.rapport = { partId: p.id, noms, props, taches, retenus: new Set() };
    rendre();
  }

  function appliquerRapport() {
    const r = S.rapport;
    const p = r && S.parts.find(x => x.id === r.partId);
    S.rapport = null;
    if (!p) return rendre();
    const choix = S.choix[p.id] = S.choix[p.id] || {};
    const parIA = S.parIA[p.id] = S.parIA[p.id] || {};
    const appliques = [];
    r.retenus.forEach(n => {
      if (!r.props[n]) return;
      choix[n] = r.props[n].activite;
      parIA[n] = r.props[n];
      appliques.push(n);
    });
    S.recents = appliques.length ? { partId: p.id, noms: appliques, defiler: true } : null;
    rendre();
    verifier(p);
  }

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
  function clic(e) {
    const el = e.target.closest('button, [data-action]');
    if (!el || !dom.racine.contains(el) || el.disabled) return;
    const ds = el.dataset;
    if (ds.action === 'fermer') return fermer();
    if (ds.type && S.ecran === 'choix') return choisirType(ds.type);
    if (ds.portee) return changerPortee(ds.portee);
    if (ds.carto) return basculerCarto(Number(ds.carto));
    if (ds.part) { S.active = ds.part; S.recents = null; return rendre(); }
    const p = partActive();
    if (ds.filtre) { S.filtres[p.id] = ds.filtre; return rendre(); }
    // ⚠️ Un groupe sans nom d'activité porte la chaîne VIDE : on teste la
    // présence de l'attribut, jamais sa vérité.
    if (ds.activiteSel !== undefined) { S.actSel[p.id] = ds.activiteSel; return rendre(); }
    if (ds.comme) return relireComme(p, ds.comme);
    switch (ds.action) {
      case 'erreur-ok': S.erreur = null; return rendre();
      case 'retour': S.type = null; S.ecran = 'choix'; S.erreur = null; return rendre();
      case 'autre-fichier': return reprendreFichier();
      case 'organiser': return organiser(p);
      case 'lc-utiliser': return utiliserLecture();
      case 'lc-annuler': S.lecture = null; return rendre();
      case 'rapprocher': return rapprocher(p);
      case 'rp-appliquer': return appliquerRapport();
      case 'rp-annuler': S.rapport = null; return rendre();
      case 'classer': return classer(p);
      case 'reclasser': return reclasser(p);
      case 'cl-appliquer': return appliquerClassement();
      case 'cl-annuler': S.classement = null; return rendre();
      case 'cl-nature': {
        if (S.classement && ds.lib) {
          S.classement.choix[ds.lib] = ds.nat;
          majClassement(ds.lib);
        }
        return;
      }
      case 'cf-annuler': S.confirme = null; return rendre();
      case 'act-rat': S.actRat[p.id] = !S.actRat[p.id]; return rendre();
      case 'inverse': S.inverse[p.id] = !S.inverse[p.id]; return rendre();
      case 'deplier-source': S.deplie[p.id] = !S.deplie[p.id]; return rendre();
      case 'deplier-nature': S.natOuverte[p.id] = true; return rendre();
      case 'revoir': return revoir(p);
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
    if (el.id === 'imh-cl-q') return filtrerClassement(el.value);
    if (el.id === 'imh-inv-q') return filtrerInverse(el.value);
    if (el.id === 'imh-histo-carto') return ouvrirHistorique(el.value);
    if (el.id === 'imh-input' || el.dataset.role === 'ajout') {
      recevoir(el.files);
      el.value = '';
      return;
    }
    const p = partActive();
    if (!p) return;
    if (el.dataset.option === 'creer_roles') {
      S.options.creer_roles = el.checked;
      rendre();
      return planifier(verifierTout);
    }
    if (el.classList.contains('imh-rp-cb') && S.rapport) {
      if (el.checked) S.rapport.retenus.add(el.dataset.nom); else S.rapport.retenus.delete(el.dataset.nom);
      el.closest('.imh-rp').classList.toggle('on', el.checked);
      return rendrePied();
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

  const cibleDepot = e => e.target.closest && e.target.closest('.imh-zone, .imh-rail-plus');

  function brancher() {
    dom.racine.addEventListener('click', clic);
    dom.racine.addEventListener('change', changement);
    // ⚠️ `change` n'arrive qu'à la perte de focus : un champ de recherche doit
    // écouter `input`, sinon il ne filtre rien pendant qu'on tape.
    dom.racine.addEventListener('input', e => {
      if (e.target.id === 'imh-cl-q') filtrerClassement(e.target.value);
      if (e.target.id === 'imh-inv-q') filtrerInverse(e.target.value);
      if (e.target.id === 'imh-act-q') filtrerActivites(e.target.value);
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
