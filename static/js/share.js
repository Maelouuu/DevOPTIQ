// static/js/share.js
//
// Console de partage — tout le processus, et de quoi le comprendre en le voyant.
//
// Trois idées la portent :
//   · on CHOISIT une carto en la voyant (vignette dessinée d'après la vraie
//     carte : ses bandes, ses activités), pas dans une liste déroulante ;
//   · l'accès se règle et se VÉRIFIE au même endroit — les rôles avec leurs
//     titulaires, puis les personnes qui ouvrent réellement la carto ;
//   · chaque bloc mène ailleurs quand c'est utile (la carte, l'éditeur, les
//     comptes) : on n'y arrive pas dans un cul-de-sac.

(function () {
  const CTX = window.SHARE_PAGE || {};
  const L = (k) => (window.SHARE_L && window.SHARE_L[k]) || k;
  const $ = (s, r = document) => r.querySelector(s);

  const esc = (v) => String(v == null ? '' : v)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#039;');

  let cartes = [];        // aperçus de toutes les cartos accessibles
  let etat = null;        // détail de la carto choisie
  let entityId = CTX.activeId || null;
  // La fenêtre de gestion sert des DEUX côtés : { mode: 'role'|'person', cible }
  let fenetre = null;

  /* ── Réseau ───────────────────────────────────────────────────────────── */

  const getJSON = (url) => fetch(url).then(r => r.json());
  const postJSON = (url, corps) => fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(corps || {}),
  }).then(r => r.json());

  /* ── Petits objets d'affichage ────────────────────────────────────────── */

  const initiales = (nom) => (nom || '?').trim().split(/\s+/)
    .slice(0, 2).map(m => m[0]).join('').toUpperCase();

  // Une teinte stable par personne : deux collègues ne se confondent pas, et la
  // couleur ne change pas d'un chargement à l'autre.
  const TEINTES = [198, 262, 340, 24, 152, 288, 8, 174, 42, 316];
  function teinte(cle) {
    let h = 0;
    for (const c of String(cle)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return TEINTES[h % TEINTES.length];
  }

  function avatar(personne, taille) {
    const t = teinte(personne.email || personne.name);
    return `<span class="sh-av${taille ? ' sh-av--' + taille : ''}"
      style="--av-h:${t}" title="${esc(personne.name)} · ${esc(personne.email)}"
      >${esc(initiales(personne.name))}</span>`;
  }

  // La vignette EST la carto : le serveur la rend en SVG (bandes, tracés réels
  // des flèches, activités). Deux cartos ne se ressemblent plus.
  function vignette(carte, classe) {
    if (!carte || !carte.has_thumbnail) {
      return `<div class="sh-thumb sh-thumb--empty ${classe || ''}">
        <i class="fa-solid fa-diagram-project"></i>
        <span>${esc(L('emptyMap'))}</span></div>`;
    }
    return `<div class="sh-thumb ${classe || ''}">
      <img src="/cartography/api/access/${carte.id}/thumbnail.svg"
           alt="${esc(carte.name || '')}" loading="lazy">
    </div>`;
  }

  /* ── Galerie des cartos ───────────────────────────────────────────────── */

  async function chargerGalerie() {
    const hote = $('#sh-gallery-list');
    hote.innerHTML = '<div class="sh-skeleton"><i class="fa-solid fa-spinner fa-spin"></i></div>';
    try {
      const data = await getJSON('/cartography/api/access/previews');
      if (data.error) { hote.innerHTML = erreur(data.error); return; }
      cartes = data.maps || [];
      if (!cartes.length) {
        hote.innerHTML = `<p class="sh-empty">${esc(L('reachEmpty'))}</p>`;
        $('#sh-main').innerHTML = '';
        return;
      }
      if (!cartes.some(c => c.id === entityId)) entityId = cartes[0].id;
      rendreGalerie();
      charger();
    } catch (_) {
      hote.innerHTML = erreur(L('loadError'));
    }
  }

  // Une carto est bien plus HAUTE que large : en pleine largeur de carte elle
  // se recadrait en un bandeau de couleurs, et toutes les lignes se
  // ressemblaient. En vignette portrait à gauche du nom, on voit la silhouette
  // entière de la carte — c'est elle qui distingue deux cartographies.
  function rendreGalerie() {
    $('#sh-gallery-list').innerHTML = cartes.map(c => `
      <button type="button" class="sh-map${c.id === entityId ? ' is-active' : ''}"
              data-id="${c.id}">
        ${vignette(c, 'sh-thumb--row')}
        <span class="sh-map-body">
          <span class="sh-map-name">${esc(c.name)}</span>
          <span class="sh-map-meta">
            <span class="sh-tag${c.is_shared ? ' sh-tag--shared' : ''}">
              <i class="fa-solid ${c.is_shared ? 'fa-users' : 'fa-lock'}"></i>
              ${esc(c.is_shared ? L('badgeShared') : L('badgePrivate'))}
            </span>
            <span class="sh-map-count">${c.activities} ${esc(L('activities'))}</span>
          </span>
        </span>
        <i class="fa-solid fa-chevron-right sh-map-chev"></i>
      </button>`).join('');

    $('#sh-gallery-list').querySelectorAll('.sh-map').forEach(b =>
      b.addEventListener('click', () => {
        entityId = parseInt(b.dataset.id, 10);
        rendreGalerie();
        charger();
        history.replaceState(null, '', `/share/?entity_id=${entityId}`);
      }));
  }

  /* ── La carto choisie ─────────────────────────────────────────────────── */

  const squelette = () => '<div class="sh-skeleton"><i class="fa-solid fa-spinner fa-spin"></i></div>';
  const erreur = (m) => `<p class="sh-error">${esc(m)}</p>`;

  // ⚠️ Deux situations, deux comportements — les confondre rendait la page
  // pénible à utiliser. CHANGER de carto, c'est arriver ailleurs : l'attente se
  // montre, les blocs entrent en scène. METTRE À JOUR après avoir coché un rôle,
  // c'est rester au même endroit : tout effacer pour afficher un spinner puis
  // rejouer l'animation d'entrée faisait disparaître la page à chaque clic, et
  // reperdait la position de défilement au passage.
  async function charger(opts) {
    if (!entityId) return;
    const discret = !!(opts && opts.discret);
    if (!discret) $('#sh-main').innerHTML = squelette();
    try {
      const data = await getJSON(`/cartography/api/access/${entityId}/roles`);
      if (data.error) { $('#sh-main').innerHTML = erreur(data.error); return; }
      etat = data;
      etat.changes = await getJSON(`/cartography/api/changes?entity_id=${entityId}`)
        .catch(() => ({ requests: [] }));
      const y = window.scrollY;
      rendreMain({ anime: !discret });
      if (discret) window.scrollTo(0, y);
    } catch (_) {
      if (!discret) $('#sh-main').innerHTML = erreur(L('loadError'));
    }
  }

  function carteCourante() {
    return cartes.find(c => c.id === entityId) || {};
  }

  function rendreMain(opts) {
    const anime = !(opts && opts.anime === false);
    const c = carteCourante();
    const gele = !etat.can_manage_access;
    const attente = (etat.changes.requests || []).filter(r => r.status === 'pending').length;

    $('#sh-main').innerHTML = `
      ${enTete(c, gele)}
      ${tuiles(attente)}
      ${blocAcces(gele)}
      ${blocPortee()}
      ${blocChangements(attente)}`;

    // Les morceaux arrivent l'un après l'autre : on suit l'ordre de lecture
    // au lieu de recevoir la page d'un bloc.
    // ⚠️ Onglet en arrière-plan : le navigateur met les animations en pause, et
    // une entrée qui PART d'opacité 0 laisserait la page blanche jusqu'au retour
    // sur l'onglet. On n'anime donc que si la page est réellement visible.
    if (anime && document.visibilityState === 'visible') {
      [...$('#sh-main').children].forEach((el, i) => {
        el.style.setProperty('--rang', i);
        el.classList.add('sh-enters');
      });
    }

    brancherEnTete(gele);
    brancherTuiles();
    brancherRoles(gele);
    brancherPersonnes(gele);
    brancherChangements();
    brancherDelegation();
    brancherNommes();
  }

  /* ── En-tête de la carto ──────────────────────────────────────────────── */

  function enTete(c, gele) {
    const commune = !!etat.is_shared;
    return `
    <section class="sh-hero${commune ? ' is-shared' : ''}">
      ${vignette(c, 'sh-thumb--hero')}
      <div class="sh-hero-body">
        <span class="sh-tag${commune ? ' sh-tag--shared' : ''}">
          <i class="fa-solid ${commune ? 'fa-users' : 'fa-lock'}"></i>
          ${esc(commune ? L('badgeShared') : L('badgePrivate'))}
        </span>
        <h2 class="sh-hero-name">${esc(etat.entity_name || c.name || '')}</h2>
        <p class="sh-hero-hint">${esc(commune ? L('sharedHint') : L('privateHint'))}</p>

        <div class="sh-hero-actions">
          <a class="sh-link" href="/activities/map"><i class="fa-solid fa-map"></i>${esc(L('openMap'))}</a>
          <a class="sh-link" href="/cartography/editor"><i class="fa-solid fa-pen-ruler"></i>${esc(L('openEditor'))}</a>
          ${etat.must_propose ? `<a class="sh-link sh-link--accent" href="/cartography/editor">
              <i class="fa-solid fa-code-pull-request"></i>${esc(L('proposeLink'))}</a>` : ''}
        </div>
      </div>

      <label class="sh-switch${gele ? ' is-locked' : ''}" id="sh-switch">
        <input type="checkbox" id="sh-shared-cb" ${commune ? 'checked' : ''} ${gele ? 'disabled' : ''}>
        <span class="sh-switch-track"><span class="sh-switch-knob"></span></span>
        <span class="sh-switch-label">${esc(L('sharedLabel'))}</span>
      </label>
    </section>`;
  }

  function brancherEnTete(gele) {
    if (gele) return;
    $('#sh-shared-cb')?.addEventListener('change', enregistrerAcces);
  }

  /* ── Tuiles de chiffres ───────────────────────────────────────────────── */

  // Un chiffre appelle le clic : chaque tuile mène au bloc qui l'explique.
  function tuiles(attente) {
    const n = (etat.reach || []).length;
    const ouverts = (etat.roles || []).filter(r => r.granted).length;
    return `
    <div class="sh-tiles">
      <button type="button" class="sh-tile sh-tile--people" data-va="2">
        <span class="sh-tile-n">${n}</span>
        <span class="sh-tile-k">${esc(L('statPeople'))}</span>
        <i class="fa-solid fa-arrow-right sh-tile-go"></i>
      </button>
      <button type="button" class="sh-tile sh-tile--roles" data-va="1">
        <span class="sh-tile-n${etat.open_to_all ? ' is-word' : ''}">${
          etat.open_to_all ? esc(L('statAll')) : ouverts}</span>
        <span class="sh-tile-k">${esc(L('statRoles'))}</span>
        <i class="fa-solid fa-arrow-right sh-tile-go"></i>
      </button>
      <button type="button" class="sh-tile sh-tile--pending${attente ? ' is-warn' : ''}" data-va="3">
        <span class="sh-tile-n">${attente}</span>
        <span class="sh-tile-k">${esc(L('statPending'))}</span>
        <i class="fa-solid fa-arrow-right sh-tile-go"></i>
      </button>
    </div>`;
  }

  function brancherTuiles() {
    document.querySelectorAll('.sh-tile').forEach(t =>
      t.addEventListener('click', () => {
        const bloc = document.querySelectorAll('.sh-block')[parseInt(t.dataset.va, 10) - 1];
        if (!bloc) return;
        bloc.scrollIntoView({ behavior: 'smooth', block: 'start' });
        // Un défilement seul se remarque mal : le bloc visé s'annonce.
        bloc.classList.remove('is-pointed');
        void bloc.offsetWidth;
        bloc.classList.add('is-pointed');
        setTimeout(() => bloc.classList.remove('is-pointed'), 1400);
      }));
  }

  /* ── 1 · Accès : les rôles, avec leurs titulaires ─────────────────────── */

  /* ── Confiée à : des comptes NOMMÉS ──────────────────────────────────
     ⚠️ Ce sous-bloc s'affiche que la carto soit commune ou NON — et c'est
     tout son intérêt : pendant la création elle ne l'est pas, et c'est
     pourtant là qu'on la confie à un champion.
     ⚠️ Et l'écran dit ce que cela CHANGE : un compte nommé RESTREINT la
     carto. Tant qu'il n'y a ni compte nommé ni rôle coché, une carto
     commune est ouverte à tous — cocher peut donc retirer l'accès à des
     gens qui l'avaient. C'est le piège de cet écran, il est écrit. */
  function blocNommes(gele) {
    const nommes = etat.comptes_nommes || [];
    const tous = etat.accounts || [];
    const ids = new Set(nommes.map(n => n.id));
    const compte = nommes.length === 1
      ? L('nommes_1') : L('nommes_n').replace('{n}', nommes.length);
    const puces = !nommes.length
      ? `<p class="sh-empty">${esc(L('nommes_vide'))}</p>`
      : `<div class="sh-nommes">${nommes.map(n => `
          <span class="sh-nomme">${avatar(n)}<b>${esc(n.name)}</b>
            ${gele ? '' : `<button type="button" class="sh-nomme-x"
               data-nomme="${n.id}" data-ouvert="0"
               aria-label="${esc(L('removeHolder'))}"><i class="fa-solid fa-xmark"></i></button>`}
          </span>`).join('')}</div>`;
    const ajout = gele ? '' : `
      <div class="sh-nommes-add">
        <input type="search" id="sh-nommes-q" class="sh-nommes-q"
               placeholder="${esc(L('nommes_cherche'))}">
        <div class="sh-nommes-list" id="sh-nommes-list">
          ${tous.filter(u => !ids.has(u.id)).map(u => `
            <button type="button" class="sh-nommes-l" data-nomme="${u.id}"
                    data-ouvert="1" data-q="${esc((u.name + ' ' + u.email).toLowerCase())}">
              ${avatar(u)}<span class="sh-nommes-txt"><b>${esc(u.name)}</b><i>${esc(u.email)}</i></span>
              <i class="fa-solid fa-plus"></i>
            </button>`).join('')}
        </div>
      </div>`;
    return `
      <div class="sh-sub">
        <h4 class="sh-sub-t">${esc(L('nommes_t'))} <span>${esc(compte)}</span></h4>
        <p class="sh-lead">${esc(L('nommes_d'))}</p>
        ${puces}${ajout}
        <p class="sh-note"><i class="fa-solid fa-triangle-exclamation"></i>
          ${esc(L('nommes_warn'))}</p>
      </div>`;
  }

  function blocAcces(gele) {
    if (!etat.is_shared) {
      return section('fa-users', L('sharepage_step1'),
        blocNommes(gele)
        /* ⚠️ « Cette carto est privée : vous seul y accédez » devient FAUX
           dès qu'on l'a confiée à quelqu'un — et c'est le cas le plus
           courant sur cet écran. On ne l'écrit que s'il n'y a personne. */
        + ((etat.comptes_nommes || []).length ? ''
           : `<p class="sh-note"><i class="fa-solid fa-lock"></i> ${esc(L('privateHint'))}</p>`));
    }
    const roles = etat.roles || [];
    const corps = !roles.length
      ? `<p class="sh-empty">${esc(L('noRoles'))}</p>`
      : `<div class="sh-roles">${roles.map(r => carteRole(r, gele)).join('')}</div>
         ${etat.open_to_all ? `<p class="sh-note sh-note--ok">
            <i class="fa-solid fa-earth-europe"></i> ${esc(L('openToAll'))}</p>` : ''}`;
    return section('fa-users', L('sharepage_step1'),
      blocNommes(gele)
      + `<div class="sh-sub"><h4 class="sh-sub-t">${esc(L('roles_t'))}</h4>
         <p class="sh-lead">${esc(L('rolesHint'))}</p>${corps}</div>`,
      gele ? `<span class="sh-readonly"><i class="fa-solid fa-lock"></i> ${esc(L('readonly'))}</span>` : '');
  }

  /* ⚠️ Branché par DÉLÉGATION sur le corps de la page : `charger()` redessine
     tout, et des écouteurs posés sur les boutons disparaîtraient avec eux. */
  function brancherDelegation() {
    const hote = document.getElementById('sh-main');
    if (!hote || hote.dataset.nommeFait) return;
    hote.dataset.nommeFait = '1';
    hote.addEventListener('click', (e) => {
      const b = e.target.closest('[data-nomme]');
      if (!b) return;
      e.preventDefault();
      e.stopPropagation();
      basculerNomme(parseInt(b.dataset.nomme, 10), b.dataset.ouvert === '1');
    });
  }

  function carteRole(r, gele) {
    return `
    <article class="sh-role${r.granted ? ' is-granted' : ''}${gele ? '' : ' is-clickable'}"
             data-role="${r.id}"${gele ? '' : ` title="${esc(L('manage'))}"`}>
      <header class="sh-role-head">
        <label class="sh-check">
          <input type="checkbox" class="sh-role-cb" value="${r.id}"
                 ${r.granted ? 'checked' : ''} ${gele ? 'disabled' : ''}>
          <span class="sh-check-box"><i class="fa-solid fa-check"></i></span>
        </label>
        <span class="sh-role-name">${esc(r.name)}</span>
        <span class="sh-role-n">${r.holders.length}</span>
      </header>
      <div class="sh-role-people">
        ${r.holders.map(h => `
          <span class="sh-chip">${avatar(h)}<span class="sh-chip-name">${esc(h.name)}</span>
            ${gele ? '' : `<button type="button" class="sh-chip-x" data-role="${r.id}"
                 data-user="${h.id}" title="${esc(L('removeHolder'))}">
                 <i class="fa-solid fa-xmark"></i></button>`}
          </span>`).join('')
        || `<span class="sh-nobody">${esc(L('noHolder'))}</span>`}
        ${gele ? '' : `<button type="button" class="sh-add" data-role="${r.id}">
            <i class="fa-solid fa-plus"></i> ${esc(L('addHolder'))}</button>`}
      </div>
    </article>`;
  }

  function brancherRoles(gele) {
    if (gele) return;
    document.querySelectorAll('.sh-role-cb').forEach(cb =>
      cb.addEventListener('change', enregistrerAcces));
    document.querySelectorAll('.sh-add').forEach(b =>
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        ouvrirRole(parseInt(b.dataset.role, 10));
      }));
    document.querySelectorAll('.sh-chip-x').forEach(b =>
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        majLien(parseInt(b.dataset.user, 10), parseInt(b.dataset.role, 10), false);
      }));
    // Toute la carte est une poignée — sauf la case, qui décide de l'accès.
    document.querySelectorAll('.sh-role').forEach(el =>
      el.addEventListener('click', (e) => {
        if (e.target.closest('.sh-check, button')) return;
        ouvrirRole(parseInt(el.dataset.role, 10));
      }));
  }

  // Cocher un rôle enregistre tout de suite : un bouton « Enregistrer » de plus
  // laisse partir sans sauver, et l'écran ment alors sur qui a accès.
  async function enregistrerAcces() {
    try {
      const data = await postJSON(`/cartography/api/access/${entityId}`, {
        is_shared: $('#sh-shared-cb').checked,
        role_ids: [...document.querySelectorAll('.sh-role-cb:checked')]
          .map(c => parseInt(c.value, 10)),
      });
      if (data.error) { alert(data.error); await charger({ discret: true }); return; }
      annoncer(L('saved'));
      const c = cartes.find(x => x.id === entityId);
      if (c) { c.is_shared = data.is_shared; c.open_to_all = data.open_to_all; }
      rendreGalerie();
      await charger({ discret: true });
    } catch (_) { alert(L('netError')); }
  }

  /* ── Le lien (compte ↔ rôle), réglable des deux côtés ─────────────────── */

  // Un seul endpoint pour les deux sens : il travaille par PAIRE, donc jamais
  // il ne retire à quelqu'un ses rôles sur les autres cartos.
  async function majLien(userId, roleId, ajouter) {
    try {
      const data = await postJSON(
        `/cartography/api/access/${entityId}/roles/${roleId}/holders`,
        ajouter ? { add: [userId] } : { remove: [userId] });
      if (data.error) { alert(data.error); return; }
      await charger({ discret: true });
      if (fenetre) rafraichirFenetre();
    } catch (_) { alert(L('netError')); }
  }

  function ouvrirRole(roleId) {
    const r = (etat.roles || []).find(x => x.id === roleId);
    if (!r || !etat.can_manage_access) return;
    fenetre = { mode: 'role', id: roleId };
    ouvrirFenetre(L('roleHolders'), r.name, L('searchAccount'));
  }

  function ouvrirPersonne(userId) {
    const u = (etat.accounts || []).find(x => x.id === userId);
    if (!u || !etat.can_manage_access) return;
    fenetre = { mode: 'person', id: userId };
    ouvrirFenetre(L('personRoles'), u.name, L('searchRole'));
  }

  function ouvrirFenetre(surtitre, titre, invite) {
    $('#sh-picker-eyebrow').textContent = surtitre;
    $('#sh-picker-role').textContent = titre;
    const champ = $('#sh-picker-search');
    champ.value = '';
    champ.placeholder = invite;
    rendreFenetre('');
    $('#sh-picker').classList.add('is-open');
    champ.focus();
  }

  function rafraichirFenetre() {
    rendreFenetre($('#sh-picker-search').value);
  }

  function rendreFenetre(filtre) {
    if (!fenetre) return;
    const q = (filtre || '').toLowerCase();
    const hote = $('#sh-picker-list');

    if (fenetre.mode === 'role') {
      const r = (etat.roles || []).find(x => x.id === fenetre.id);
      if (!r) { hote.innerHTML = `<p class="sh-empty">—</p>`; return; }
      const dedans = new Set((r.holders || []).map(h => h.id));
      hote.innerHTML = (etat.accounts || [])
        .filter(u => !q || u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q))
        .map(u => ligneFenetre(u.id, avatar(u), u.name, u.email, dedans.has(u.id)))
        .join('') || `<p class="sh-empty">—</p>`;
      brancherFenetre((id, coche) => majLien(id, r.id, coche));
      return;
    }

    const roles = etat.roles || [];
    if (!roles.length) { hote.innerHTML = `<p class="sh-empty">${esc(L('noRoleHere'))}</p>`; return; }
    hote.innerHTML = roles
      .filter(r => !q || r.name.toLowerCase().includes(q))
      .map(r => ligneFenetre(
        r.id,
        `<span class="sh-role-ico${r.granted ? ' is-granted' : ''}">
           <i class="fa-solid fa-id-badge"></i></span>`,
        r.name,
        r.granted ? L('roleOpens') : L('roleClosed'),
        (r.holders || []).some(h => h.id === fenetre.id)))
      .join('') || `<p class="sh-empty">—</p>`;
    brancherFenetre((id, coche) => majLien(fenetre.id, id, coche));
  }

  function ligneFenetre(id, visuel, titre, sousTitre, coche) {
    return `
      <label class="sh-pick${coche ? ' is-in' : ''}">
        <input type="checkbox" value="${id}" ${coche ? 'checked' : ''}>
        ${visuel}
        <span class="sh-pick-text">
          <span class="sh-pick-name">${esc(titre)}</span>
          <span class="sh-pick-mail">${esc(sousTitre)}</span>
        </span>
        <span class="sh-pick-state"><i class="fa-solid fa-check"></i></span>
      </label>`;
  }

  function brancherFenetre(action) {
    $('#sh-picker-list').querySelectorAll('input').forEach(cb =>
      cb.addEventListener('change', () => action(parseInt(cb.value, 10), cb.checked)));
  }

  /* ── 2 · Qui ouvre cette carto ────────────────────────────────────────── */

  const MOTIF = {
    owner: ['reasonOwner', 'fa-crown'],
    admin: ['reasonAdmin', 'fa-shield-halved'],
    champion: ['reasonChampion', 'fa-award'],
    all: ['reasonAll', 'fa-earth-europe'],
    /* ⚠️ Il manquait : quelqu'un à qui la carto est CONFIÉE y accédait sous
       le motif « ouverte à tous » — l'exact contraire de ce qu'un compte
       nommé veut dire. */
    nomme: ['reasonNamed', 'fa-user-check'],
    role: ['reasonRole', 'fa-id-badge'],
  };

  function blocPortee() {
    const gens = etat.reach || [];
    const corps = gens.length ? `
      <div class="sh-people">
        ${gens.map(u => {
          const [cle, ico] = MOTIF[u.reason] || ['reasonRole', 'fa-id-badge'];
          return `
          <article class="sh-person sh-person--${esc(u.reason)}${
            etat.can_manage_access ? ' is-clickable' : ''}" data-user="${u.id}"${
            etat.can_manage_access ? ` title="${esc(L('manage'))}"` : ''}>
            ${avatar(u, 'lg')}
            <div class="sh-person-body">
              <span class="sh-person-name">${esc(u.name)}</span>
              <span class="sh-person-mail">${esc(u.email)}</span>
              <span class="sh-why"><i class="fa-solid ${ico}"></i>${esc(L(cle))}</span>
              ${u.roles.length ? `<span class="sh-person-roles">${esc(u.roles.join(' · '))}</span>` : ''}
            </div>
          </article>`;
        }).join('')}
      </div>` : `<p class="sh-empty">${esc(L('reachEmpty'))}</p>`;
    return section('fa-user-check', L('sharepage_step2'), corps,
      `<a class="sh-link sh-link--sm" href="/comptes">
         <i class="fa-solid fa-users-gear"></i>${esc(L('manageAccounts'))}</a>`);
  }

  function brancherPersonnes(gele) {
    if (gele) return;
    document.querySelectorAll('.sh-person').forEach(el =>
      el.addEventListener('click', () => ouvrirPersonne(parseInt(el.dataset.user, 10))));
  }

  /* ── 3 · Modifications proposées ──────────────────────────────────────── */

  const STATUT = { pending: 'statusPending', approved: 'statusApproved', rejected: 'statusRejected' };

  // ⚠️ Le serveur écrit ses dates en UTC SANS fuseau : lues telles quelles,
  // elles passaient pour l'heure locale (deux heures d'écart à Paris). Et la
  // langue est celle de l'APPLICATION, pas celle du navigateur.
  function dateCourte(iso) {
    if (!iso) return '';
    const utc = /[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z';
    try {
      return new Date(utc).toLocaleString(L('lang') === 'en' ? 'en-GB' : 'fr-FR',
        { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
    } catch (_) { return iso.slice(0, 10); }
  }

  function blocChangements(attente) {
    const liste = etat.changes.requests || [];
    const corps = liste.length
      ? `<div class="sh-changes">${liste.map(carteChangement).join('')}</div>`
      : `<div class="sh-cta">
           <i class="fa-solid fa-code-pull-request"></i>
           <p>${esc(L('changesNone'))}</p>
           <a class="sh-link sh-link--accent" href="/cartography/editor">
             <i class="fa-solid fa-pen-ruler"></i>${esc(L('changesNoneCta'))}</a>
         </div>`;
    return section('fa-code-pull-request', L('sharepage_step3'), corps,
      attente ? `<span class="sh-badge-warn">${attente}</span>` : '', 'sh-changes-host');
  }

  function carteChangement(r) {
    return `
    <article class="sh-change sh-change--${esc(r.status)}" data-id="${r.id}">
      <div class="sh-change-top">
        <span class="sh-change-title">${esc(r.title || L('proposeTitle'))}</span>
        <span class="sh-state sh-state--${esc(r.status)}">${esc(L(STATUT[r.status] || r.status))}</span>
      </div>
      <div class="sh-change-meta">
        ${avatar({ name: r.author, email: String(r.author_id) })}
        <span>${esc(r.is_mine ? L('changeMine') : L('changeBy').replace('%s', r.author))}</span>
        <span class="sh-change-date">${esc(dateCourte(r.created_at))}</span>
      </div>
      ${r.message ? `<p class="sh-change-msg">${esc(r.message)}</p>` : ''}
    </article>`;
  }

  function brancherChangements() {
    document.querySelectorAll('.sh-change').forEach(el =>
      el.addEventListener('click', (e) => {
        if (e.target.closest('button')) return;
        ouvrirChangement(parseInt(el.dataset.id, 10));
      }));
  }

  function ligneResume(n, cle, exemples) {
    if (!n) return '';
    const detail = (exemples && exemples.length)
      ? `<span class="sh-sum-names">${esc(exemples.slice(0, 4).join(', '))}${
          exemples.length > 4 ? '…' : ''}</span>` : '';
    return `<li><strong>${n}</strong><span>${esc(L(n > 1 ? cle + '_p' : cle))}</span>${detail}</li>`;
  }

  // La décision, et le mot de celui qui l'a prise : c'est à l'auteur qu'il
  // est adressé, il doit le trouver là où il relit sa proposition.
  function decisionHtml(r) {
    if (!r || r.status === 'pending') return '';
    const refusee = r.status === 'rejected';
    const par = L(refusee ? 'refuseePar' : 'appliqueePar').split('{nom}').join(r.reviewer || '—');
    const mot = (r.review_comment || '').trim();
    return `
      <div class="sh-decision sh-decision--${refusee ? 'non' : 'oui'}">
        <span class="sh-eyebrow">${esc(L('decision'))}</span>
        <p class="sh-decision-qui"><i class="fa-solid ${refusee ? 'fa-xmark' : 'fa-check'}"></i>${
          esc(par)} · ${esc(dateCourte(r.reviewed_at))}</p>
        <p class="sh-decision-mot${mot ? '' : ' is-vide'}">${esc(mot || L('sansMessage'))}</p>
      </div>`;
  }

  function resumeHtml(s) {
    if (!s) return '';
    const lignes = [
      ligneResume(s.added.length, 'added', s.added),
      ligneResume(s.removed.length, 'removed', s.removed),
      ligneResume(s.renamed.length, 'renamed', s.renamed.map(r => `${r.from} → ${r.to}`)),
      ligneResume(s.moved.length, 'moved', s.moved),
      ligneResume(s.links_added, 'links_added'),
      ligneResume(s.links_removed, 'links_removed'),
    ].filter(Boolean).join('');
    return lignes ? `<ul class="sh-sum">${lignes}</ul>`
                  : `<p class="sh-empty">${esc(L('nothing'))}</p>`;
  }

  async function ouvrirChangement(id) {
    const hote = $('.sh-changes-host');
    if (!hote) return;
    hote.innerHTML = squelette();
    try {
      const r = await getJSON(`/cartography/api/changes/${id}`);
      if (r.error) { hote.innerHTML = erreur(r.error); return; }
      hote.innerHTML = `
        <button class="sh-back" id="sh-back"><i class="fa-solid fa-chevron-left"></i>${esc(L('back'))}</button>
        <div class="sh-detail">
          <div class="sh-change-top">
            <h3 class="sh-detail-title">${esc(r.title || L('proposeTitle'))}</h3>
            <span class="sh-state sh-state--${esc(r.status)}">${esc(L(STATUT[r.status] || r.status))}</span>
          </div>
          <div class="sh-change-meta">
            ${avatar({ name: r.author, email: String(r.author_id) })}
            <span>${esc(r.is_mine ? L('changeMine') : L('changeBy').replace('%s', r.author))}</span>
            <span class="sh-change-date">${esc(dateCourte(r.created_at))}</span>
          </div>
          ${r.message ? `<p class="sh-detail-msg">${esc(r.message)}</p>` : ''}
          ${decisionHtml(r)}
          <span class="sh-eyebrow sh-sum-title">${esc(L('summaryTitle'))}</span>
          ${resumeHtml(r.summary)}
          ${r.can_review ? `
            <div class="sh-search sh-search--comment">
              <i class="fa-solid fa-comment"></i>
              <input type="text" id="sh-comment" placeholder="${esc(L('commentPh'))}">
            </div>
            <div class="sh-detail-actions">
              <button class="sh-btn sh-btn--danger" id="sh-reject">
                <i class="fa-solid fa-xmark"></i>${esc(L('reject'))}</button>
              <button class="sh-btn sh-btn--accent" id="sh-approve">
                <i class="fa-solid fa-check"></i>${esc(L('approve'))}</button>
            </div>` : ''}
        </div>`;
      $('#sh-back').addEventListener('click', () => charger());
      $('#sh-approve')?.addEventListener('click', () => trancher(id, 'approve'));
      $('#sh-reject')?.addEventListener('click', () => trancher(id, 'reject'));
    } catch (_) {
      hote.innerHTML = erreur(L('loadError'));
    }
  }

  async function trancher(id, action) {
    const btn = $(action === 'approve' ? '#sh-approve' : '#sh-reject');
    if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>'; }
    try {
      const data = await postJSON(`/cartography/api/changes/${id}/${action}`,
        { comment: ($('#sh-comment')?.value || '').trim() });
      if (data.error) { alert(data.error); return; }
      if (data.sync_warning) alert(data.sync_warning);
      annoncer(action === 'approve' ? L('approved') : L('rejected'));
      // Une modification appliquée redessine la carto : la vignette doit suivre.
      await chargerGalerie();
    } catch (_) { alert(L('netError')); }
  }

  /* ── Charpente ────────────────────────────────────────────────────────── */

  /* Confier la carto à un compte, ou la lui retirer — par PAIRE.
     ⚠️ Jamais « voici la liste entière » : deux personnes qui règlent
     l'accès en même temps s'effaceraient l'une l'autre. */
  async function basculerNomme(userId, ouvert) {
    try {
      const r = await fetch(`/cartography/api/access/${etat.entity_id}`
                            + `/comptes/${userId}`,
        { method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ouvert: ouvert }) });
      if (!r.ok) throw new Error('refus');
      await charger();
    } catch (_) { alert(L('nommes_err')); }
  }

  /* ⚠️ La recherche MASQUE, elle ne re-rend pas : réécrire la liste à chaque
     frappe ferait perdre le curseur du champ qu'on tape. Et elle écoute
     `input`, pas `change` — sur `change` elle n'agirait qu'à la perte du
     focus, sans la moindre erreur pour le dire. */
  function brancherNommes() {
    const q = document.getElementById('sh-nommes-q');
    if (!q) return;
    q.addEventListener('input', () => {
      const t = sansAccents(q.value.trim().toLowerCase());
      document.querySelectorAll('.sh-nommes-l').forEach((b) => {
        b.hidden = !!t && !sansAccents(b.dataset.q || '').includes(t);
      });
    });
  }

  function sansAccents(s) {
    return String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  }

  function section(icone, titre, corps, extra, classeCorps) {
    return `
    <section class="sh-block">
      <header class="sh-block-head">
        <span class="sh-block-ico"><i class="fa-solid ${icone}"></i></span>
        <h3 class="sh-block-title">${esc(titre)}</h3>
        <span class="sh-grow"></span>
        ${extra || ''}
      </header>
      <div class="sh-block-body ${classeCorps || ''}">${corps}</div>
    </section>`;
  }

  function annoncer(texte) {
    let t = $('#sh-toast');
    if (!t) {
      t = document.createElement('div');
      t.id = 'sh-toast';
      t.className = 'sh-toast';
      document.body.appendChild(t);
    }
    t.textContent = texte;
    t.classList.add('is-on');
    clearTimeout(annoncer._h);
    annoncer._h = setTimeout(() => t.classList.remove('is-on'), 2400);
  }

  /* ── Démarrage ────────────────────────────────────────────────────────── */

  function demarrer() {
    if (!$('#sh-gallery-list')) return;
    $('#sh-picker-close').addEventListener('click',
      () => $('#sh-picker').classList.remove('is-open'));
    $('#sh-picker').addEventListener('click', (e) => {
      if (e.target.id === 'sh-picker') e.currentTarget.classList.remove('is-open');
    });
    $('#sh-picker-search').addEventListener('input', (e) => rendreFenetre(e.target.value));
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') $('#sh-picker').classList.remove('is-open');
    });
    chargerGalerie();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', demarrer);
  } else {
    demarrer();
  }
})();
