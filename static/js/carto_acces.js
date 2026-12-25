/* ════════════════════════════════════════════════════════════════════
   Qui ouvre quelles cartos — page Carte. Deux matrices : les RÔLES et les
   STATUTS, une carto par colonne.

   Un rôle en ligne, une carto en colonne : c'est la comparaison entre
   lignes qui renseigne, et une carto par écran obligeait à la tenir de tête.

   ⚠️ On envoie des CASES, jamais la table entière : cocher une colonne, c'est
   envoyer ses cases. Deux personnes qui règlent l'accès en même temps ne
   s'effacent donc pas l'une l'autre.
   ⚠️ Rien n'est masqué en guise de droit : `/api/access/matrice` refuse de
   son côté (Code/routes/carto_sharing.py).
   ════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  const L = (cle) => (window.CACC_L || {})[cle] || cle;
  const P = (cle, n) => {
    const formes = String(L(cle)).split('|');
    const un = (L('lang') === 'fr') ? Math.abs(n) <= 1 : n === 1;
    return (un ? formes[0] : formes[formes.length - 1]).split('{n}').join(n);
  };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const $ = (s, r) => (r || document).querySelector(s);

  let D = null;          // { cartos, roles, statuts }
  let filtre = '';
  let enCours = Promise.resolve();   // les envois, l'un après l'autre
  let attente = 0;

  async function ouvrir() {
    const f = $('#cacc');
    if (!f) return;
    f.hidden = false;
    document.body.classList.add('cacc-ouvert');
    $('#cacc-corps').innerHTML = `<div class="cacc-attente"><i class="fa-solid fa-circle-notch fa-spin"></i></div>`;
    await charger();
  }

  function fermer() {
    const f = $('#cacc');
    if (f) f.hidden = true;
    document.body.classList.remove('cacc-ouvert');
  }

  async function charger() {
    try {
      D = await lire(await fetch('/cartography/api/access/matrice', { credentials: 'same-origin' }));
    } catch (e) {
      D = null;
      $('#cacc-corps').innerHTML = `<p class="cacc-err">${esc(e.dit || L('err_lecture'))}</p>`;
      return;
    }
    rendre();
  }

  /* Le corps d'une réponse, ou une erreur. Seul le motif écrit par le serveur
     (`dit`) est montrable : une coupure ou une page d'erreur en HTML donnaient
     « Failed to fetch » ou « Unexpected token < » à l'écran. */
  async function lire(r) {
    const d = await r.json().catch(() => null);
    if (r.ok && d) return d;
    throw Object.assign(new Error('matrice'), { dit: d && d.error });
  }

  const ouvert = (ligne, eid) => (ligne.cartos || []).includes(eid);

  /* ⚠️ UNE seule table pour les deux sections. Deux tables, c'était deux
     en-têtes de colonnes (les mêmes cartos, écrites deux fois) et deux zones
     de défilement : les quatre paliers prenaient toute la place et il ne
     restait que deux lignes de rôles à l'écran. Ici l'en-tête est écrit une
     fois, collé en haut, et chaque groupe n'ajoute qu'une BANDE — qui porte
     aussi le « tout cocher » de chaque colonne. */
  function enTete() {
    const cols = D.cartos.map(c => {
      // ⚠️ « Ouverte à tous » dit VRAI — `can_read` rend la main dès qu'aucun
      // rôle n'est coché — mais pas POURQUOI, et c'est ce qui a fait croire en
      // recette que décocher un palier restreignait la carto. Les paliers
      // n'OUVRENT qu'en plus : les décocher ne ferme rien tant que la liste
      // des rôles est vide. L'info-bulle le dit (c'est la convention de ce
      // fichier, qui s'en sert déjà pour les compteurs de bande).
      const etat = !c.commune
        ? `<em class="est-privee">${esc(L('privee'))}</em>`
        : (c.ouverte_a_tous
           ? `<em class="est-ouverte" title="${esc(L('ouverte_pourquoi'))}">${
                esc(L('ouverte'))}</em>`
           : '');
      return `<th scope="col"><span>${esc(c.name)}</span>${etat}</th>`;
    }).join('');
    return `<thead><tr><td class="cacc-coin">${esc(L('qui'))}</td>${cols}</tr></thead>`;
  }

  function bande(sec, titre, icone, compte) {
    const cols = D.cartos.map(c => {
      const n = compte(c);
      // Le chiffre seul ne dit pas ce qu'il compte : l'info-bulle le dit, et
      // rappelle ce que fait le clic.
      const quoi = P(sec === 'statut' ? 'n_statuts'
                     : sec === 'personne' ? 'n_personnes' : 'n_roles', n);
      return `<td>
      <button type="button" class="cacc-col" data-carto="${c.id}" data-sec="${sec}"
              title="${esc(quoi + ' · ' + L('tout_carto'))}">${esc(String(n))}</button>
    </td>`;
    }).join('');
    return `<tr class="cacc-bande">
      <th scope="row">
        <span class="cacc-bande-t"><i class="fa-solid ${icone}"></i>${esc(titre)}</span>
      </th>${cols}
    </tr>`;
  }

  /* ⚠️⚠️ LA RÈGLE DE PRIORITÉ, dite LÀ où on coche. Elle existe dans
     `can_read` depuis le début — un compte nommé passe AVANT le palier et
     les rôles — mais aucun écran ne la disait, et on ne devine pas qu'une
     case en haut l'emporte sur une case en bas. */
  function regle() {
    return `<tr class="cacc-regle"><td colspan="${D.cartos.length + 1}">
      <i class="fa-solid fa-circle-info"></i>${esc(L('pers_regle'))}</td></tr>`;
  }

  function lignes(sec, liste, titreLigne) {
    if (!liste.length) {
      return `<tr><td colspan="${D.cartos.length + 1}" class="cacc-vide">${esc(L('vide'))}</td></tr>`;
    }
    return liste.map(l => `
      <tr${l.verrou ? ' class="est-verrou"' : ''}>
        <th scope="row">
          ${l.verrou
            ? `<span class="cacc-lig est-verrou" title="${esc(L('verrou'))}">
                 <span>${esc(l.nom)}</span><i class="fa-solid fa-lock"></i>
               </span>`
            : `<button type="button" class="cacc-lig" data-cle="${esc(String(l.id))}" data-sec="${sec}"
                       title="${esc(titreLigne)}"><span>${esc(l.nom)}</span>${
                 l.sous ? `<small>${esc(l.sous)}</small>` : ''}</button>`}
        </th>
        ${D.cartos.map(c => `<td>
          <label><input type="checkbox" class="cacc-case" data-sec="${sec}"
                        data-cle="${esc(String(l.id))}" data-carto="${c.id}"
                        ${ouvert(l, c.id) ? 'checked' : ''}
                        ${l.verrou ? 'disabled' : ''}></label>
        </td>`).join('')}
      </tr>`).join('');
  }

  /* ── Ce que l'accès OUVRE, une fois qu'on est dedans ──────────────────
     ⚠️ Cet écran décide QUI entre, et ne disait nulle part ce qu'on y fait.
     La question s'est posée en étendant les propositions aux données d'une
     activité : ouvrir une carto ouvre désormais aussi le droit de PROPOSER
     sur ses tâches, ses outils et ses compétences. Trois paliers, ce que
     chacun fait de la CARTE et de ses DONNÉES, et le renvoi vers le seul
     écran qui le règle — le tableau des droits de la page Comptes. Le
     redire ici en réglable en ferait un second endroit, et deux écrans pour
     un même réglage finissent par donner deux réponses. */
  function ceQueCaOuvre() {
    const paliers = [
      ['user', 'fa-eye', L('ouvre_user'), L('ouvre_user_d')],
      ['champion', 'fa-code-pull-request', L('ouvre_champion'), L('ouvre_champion_d')],
      ['coordinateur', 'fa-check-double', L('ouvre_coord'), L('ouvre_coord_d')],
    ];
    return `
      <section class="cacc-ouvre">
        <div class="cacc-ouvre-t">
          <p class="cacc-ouvre-h">${esc(L('ouvre_titre'))}</p>
          <a class="cacc-ouvre-a" href="/comptes/#acc-bloc-droits">
            <i class="fa-solid fa-sliders"></i>${esc(L('ouvre_regler'))}</a>
        </div>
        <ul class="cacc-ouvre-l">
          ${paliers.map(([cle, ic, nom, quoi]) => `
            <li class="cacc-o cacc-o--${cle}">
              <span class="cacc-o-ic"><i class="fa-solid ${ic}"></i></span>
              <div><b>${esc(nom)}</b><span>${esc(quoi)}</span></div>
            </li>`).join('')}
        </ul>
      </section>`;
  }

  /* ⚠️ Le filtre vaut aussi pour les gestes en bloc : « tout cocher » une
     colonne ouvrait la carto aux lignes que la recherche MASQUAIT. */
  const cherche = () => filtre.trim().toLowerCase();
  const rolesVus = () => D.roles.filter(r => (r.nom || '').toLowerCase().includes(cherche()));
  // Le NOM et l'adresse : deux « Martin » ne se distinguent que par la seconde.
  const personnesVues = () => (D.personnes || []).filter(p =>
    (p.nom || '').toLowerCase().includes(cherche())
    || (p.sous || '').toLowerCase().includes(cherche()));

  function rendre() {
    const zone = $('#cacc-corps');
    if (!D || !D.cartos.length) {
      zone.innerHTML = `<p class="cacc-vide">${esc(L('aucune'))}</p>`;
      return;
    }
    const focus = reperer(document.activeElement);
    const roles = rolesVus()
      .map(r => ({ id: r.id, nom: r.nom, cartos: r.cartos }));
    const statuts = (D.statuts || [])
      .map(s => ({ id: s.cle, nom: s.nom, cartos: s.cartos, verrou: !!s.verrou }));
    const personnes = personnesVues();

    // Les statuts d'abord : quatre lignes fixes, donc toujours visibles ;
    // les rôles sont une liste longue, elle prend la suite et défile.
    zone.innerHTML = `
      ${ceQueCaOuvre()}
      <table class="cacc-table">
        ${enTete()}
        <tbody class="cacc-grp cacc-grp--personnes">
          ${bande('personne', L('sec_personnes'), 'fa-user-check',
                  (c) => (D.personnes || []).filter(p => ouvert(p, c.id)).length)}
          ${regle()}
          ${lignes('personne', personnes, L('tout_personne'))}
        </tbody>
        <tbody class="cacc-grp cacc-grp--statuts">
          ${bande('statut', L('sec_statuts'), 'fa-shield-halved',
                  (c) => statuts.filter(s => ouvert(s, c.id)).length)}
          ${lignes('statut', statuts, L('tout_statut'))}
        </tbody>
        <tbody class="cacc-grp cacc-grp--roles">
          ${bande('role', L('sec_roles'), 'fa-id-badge', (c) => c.n_roles)}
          ${lignes('role', roles, L('tout_role'))}
        </tbody>
      </table>`;
    // La bande reste collée SOUS l'en-tête : il faut donc sa hauteur réelle,
    // qui dépend des libellés de cartos (un nom long passe à la ligne).
    const te = zone.querySelector('thead');
    zone.style.setProperty('--cacc-thead', (te ? te.offsetHeight : 62) + 'px');
    // Tout le tableau vient d'être remplacé : au clavier, chaque case cochée
    // renvoyait en haut de la page.
    const cible = focus && zone.querySelector(focus);
    if (cible) cible.focus({ preventScroll: true });
  }

  function reperer(el) {
    if (!el || !el.closest || !el.closest('#cacc-corps') || !el.dataset.sec) return null;
    const quoi = ['cacc-case', 'cacc-col', 'cacc-lig'].find(c => el.classList.contains(c));
    return '.' + quoi + ['sec', 'cle', 'carto'].filter(k => el.dataset[k] !== undefined)
      .map(k => `[data-${k}="${CSS.escape(el.dataset[k])}"]`).join('');
  }

  /* Cocher une colonne ou une ligne = envoyer ses cases. Si tout est déjà
     coché, le même clic décoche : un bouton qui ne fait rien la deuxième fois
     laisse croire qu'il a échoué. */
  function casesColonne(eid, sec) {
    if (sec === 'statut') {
      const st = (D.statuts || []).filter(s => !s.verrou);
      const tous = st.every(s => ouvert(s, eid));
      return { cases_statut: st.map(s => ({ statut: s.cle, entity_id: eid, on: !tous })) };
    }
    if (sec === 'personne') {
      const ps = personnesVues();
      const tous = ps.length && ps.every(p => ouvert(p, eid));
      return { cases_personne: ps.map(p => ({ user_id: p.id, entity_id: eid, on: !tous })) };
    }
    const rs = rolesVus();
    const tous = rs.every(r => ouvert(r, eid));
    return { cases: rs.map(r => ({ role_id: r.id, entity_id: eid, on: !tous })) };
  }

  function casesLigne(cle, sec) {
    if (sec === 'statut') {
      const s = (D.statuts || []).find(x => x.cle === cle);
      if (!s) return {};
      const tous = D.cartos.every(c => ouvert(s, c.id));
      return { cases_statut: D.cartos.map(c => ({ statut: cle, entity_id: c.id, on: !tous })) };
    }
    if (sec === 'personne') {
      const uid = Number(cle);
      const p = (D.personnes || []).find(x => x.id === uid);
      if (!p) return {};
      const tous = D.cartos.every(c => ouvert(p, c.id));
      return { cases_personne: D.cartos.map(c => ({ user_id: uid, entity_id: c.id, on: !tous })) };
    }
    const rid = Number(cle);
    const role = D.roles.find(r => r.id === rid);
    if (!role) return {};
    const tous = D.cartos.every(c => ouvert(role, c.id));
    return { cases: D.cartos.map(c => ({ role_id: rid, entity_id: c.id, on: !tous })) };
  }

  /* ⚠️ À la suite, jamais à la place : une case cochée pendant qu'une autre
     s'enregistrait n'était pas envoyée, et rien ne le disait. */
  function envoyer(cases) {
    const combien = (cases.cases || []).length + (cases.cases_statut || []).length
                  + (cases.cases_personne || []).length;
    if (!combien) return;
    attente += 1;
    $('#cacc-corps').classList.add('est-occupe');
    enCours = enCours.then(() => enregistrer(cases)).then(() => {
      attente -= 1;
      if (!attente) $('#cacc-corps').classList.remove('est-occupe');
    });
  }

  async function enregistrer(cases) {
    try {
      const d = await lire(await fetch('/cartography/api/access/matrice', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cases),
      }));
      D = d;
      rendre();
      const communes = (d.rendues_communes || []).length;
      message(communes ? L('enregistre') + ' · ' + P('commune_faite', communes) : L('enregistre'));
    } catch (e) {
      message(e.dit || L('err'), true);
      await charger();    // on relit plutôt que de laisser l'écran mentir
    }
  }

  let minuterie = null;
  function message(texte, erreur) {
    let t = $('#cacc-msg');
    if (!t) {
      t = document.createElement('div');
      t.id = 'cacc-msg';
      t.className = 'cacc-msg';
      document.body.appendChild(t);
    }
    t.textContent = texte;
    t.classList.toggle('est-err', !!erreur);
    t.classList.add('on');
    clearTimeout(minuterie);
    minuterie = setTimeout(() => t.classList.remove('on'), 3000);
  }

  function brancher() {
    const bouton = document.getElementById('btn-carto-acces');
    if (bouton) bouton.addEventListener('click', ouvrir);
    const f = $('#cacc');
    if (!f) return;
    f.addEventListener('click', (e) => {
      const el = e.target.closest('[data-cacc], .cacc-col, .cacc-lig');
      if (!el) return;
      if (el.dataset.cacc === 'fermer') return fermer();
      if (el.classList.contains('cacc-col')) {
        return envoyer(casesColonne(Number(el.dataset.carto), el.dataset.sec));
      }
      if (el.classList.contains('cacc-lig')) {
        return envoyer(casesLigne(el.dataset.cle, el.dataset.sec));
      }
    });
    f.addEventListener('change', (e) => {
      const el = e.target;
      if (!el.classList.contains('cacc-case')) return;
      const eid = Number(el.dataset.carto);
      const sec = el.dataset.sec;
      envoyer(sec === 'statut'
        ? { cases_statut: [{ statut: el.dataset.cle, entity_id: eid, on: el.checked }] }
        : sec === 'personne'
        ? { cases_personne: [{ user_id: Number(el.dataset.cle), entity_id: eid, on: el.checked }] }
        : { cases: [{ role_id: Number(el.dataset.cle), entity_id: eid, on: el.checked }] });
    });
    const q = $('#cacc-q');
    if (q) q.addEventListener('input', () => { filtre = q.value; if (D) rendre(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !f.hidden) fermer();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', brancher);
  else brancher();
})();
