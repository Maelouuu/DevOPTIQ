/* nav_identite.js — qui je suis, et dans quelle carto je travaille.
   ═══════════════════════════════════════════════════════════════════════════

   La cellule est rendue par le SERVEUR (`compte` dans le processeur de
   contexte) : elle est là dès la première image, sans clignotement. Ce
   fichier n'ajoute que deux choses — la liste des cartos, et le retour à
   l'endroit où l'on était.

   ⚠️⚠️ LA LISTE N'ARRIVE QU'AU CLIC. `readable_entities` appelle `can_read`
   entité par entité : la charger dans le processeur de contexte, c'est la
   payer sur CHAQUE page de l'application pour un panneau que presque
   personne n'ouvre.

   ⚠️⚠️ Le panneau est posé sur le BODY en `position: fixed` : `.card-nav`
   est en `overflow: hidden` (c'est ce qui tient son contour arrondi et le
   halo des cartes au survol) et le découperait au ras. D'où la conversion
   de zoom — `body.pg` porte `zoom: .8`, un enfant du body en `fixed` voit
   ses coordonnées MULTIPLIÉES par ce zoom alors que
   `getBoundingClientRect()` les rend déjà en pixels d'écran. C'est la
   huitième fois que ce piège se présente dans cette application.
   ℹ️ La page Carte n'est pas zoomée (ses calculs de souris sont à
   l'échelle 1) : `zoomBody()` y rend 1 et le même code vaut.

   ⚠️ Changer de carto RECHARGE la page — les données en dépendent — mais on
   revient exactement là où l'on était : même page, même position. Jamais en
   haut d'un autre écran.                                                    */
(function () {
  'use strict';

  var L = window.NAVID_I18N || {};
  var CLE = 'optiq:nav:retour';
  var panneau = null;

  function T(k) { return (k in L) ? L[k] : k; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;',
               '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function zoomBody() {
    var z = parseFloat(getComputedStyle(document.body).zoom);
    return (isFinite(z) && z > 0) ? z : 1;
  }

  /* ── Rester où l'on est ─────────────────────────────────────────────── */

  function ici() {
    return location.pathname + location.search + location.hash;
  }

  function garderLaPlace() {
    try {
      sessionStorage.setItem(CLE, JSON.stringify({
        ou: ici(), y: window.scrollY || 0, t: Date.now() }));
    } catch (e) {
      /* Stockage refusé (navigation privée, données bloquées) : on rechargera
         en haut de la même page. Jamais une erreur à l'écran pour ça. */
    }
  }

  function rendreLaPlace() {
    var brut = null;
    try {
      brut = sessionStorage.getItem(CLE);
      if (brut) sessionStorage.removeItem(CLE);
    } catch (e) { return; }
    if (!brut) return;
    var d = null;
    try { d = JSON.parse(brut); } catch (e) { return; }
    /* ⚠️ La MÊME page, et une trace fraîche. Un retour en arrière une demi-
       heure plus tard ne doit pas faire sauter le défilement de quelqu'un
       qui n'a rien demandé. */
    if (!d || d.ou !== ici() || !d.y) return;
    if (Date.now() - (d.t || 0) > 30000) return;

    var cible = d.y, debut = Date.now(), lache = false;
    function lacher() { lache = true; }
    /* Le geste de l'utilisateur l'emporte toujours : dès qu'il défile ou
       touche une touche, on cesse de le replacer. */
    window.addEventListener('wheel', lacher, { once: true, passive: true });
    window.addEventListener('touchstart', lacher, { once: true, passive: true });
    window.addEventListener('keydown', lacher, { once: true });

    /* ⚠️ Beaucoup de pages se remplissent par `fetch` : à `DOMContentLoaded`
       le document est trop court pour qu'on puisse y défiler. On réessaie
       tant qu'il grandit — et on s'arrête dès qu'on y est, ou au bout d'une
       seconde et demie : au-delà, insister ferait sauter la page sous les
       yeux de quelqu'un qui a commencé à lire. */
    (function essai() {
      if (lache) return;
      var max = Math.max(0, (document.documentElement.scrollHeight || 0)
                            - window.innerHeight);
      window.scrollTo(0, Math.min(cible, max));
      if (Math.abs((window.scrollY || 0) - cible) < 2) return;
      if (Date.now() - debut > 1500) return;
      setTimeout(essai, 90);
    })();
  }

  /* ── Le panneau des cartos ──────────────────────────────────────────── */

  function fermer() {
    if (!panneau) return;
    panneau.remove();
    panneau = null;
    var b = document.getElementById('nav-moi-carto');
    if (b) {
      b.setAttribute('aria-expanded', 'false');
      b.classList.remove('est-ouvert');
    }
    document.removeEventListener('click', dehors, true);
    document.removeEventListener('keydown', touche, true);
    window.removeEventListener('resize', placer);
  }

  function dehors(e) {
    if (panneau && panneau.contains(e.target)) return;
    var b = document.getElementById('nav-moi-carto');
    if (b && b.contains(e.target)) return;
    fermer();
  }

  function touche(e) {
    if (e.key === 'Escape') { e.stopPropagation(); fermer(); }
  }

  function placer() {
    if (!panneau) return;
    var b = document.getElementById('nav-moi-carto');
    if (!b) return;
    var z = zoomBody();
    var r = b.getBoundingClientRect();          // déjà en px d'écran
    var large = panneau.offsetWidth * z;        // idem
    /* Alignée à DROITE du bouton : la cellule est au bord droit de la nav,
       un panneau aligné à gauche sortirait de l'écran. */
    var gauche = Math.max(8, Math.min(r.right - large,
                                      window.innerWidth - large - 8));
    panneau.style.left = (gauche / z) + 'px';
    panneau.style.top = ((r.bottom + 8) / z) + 'px';
    panneau.style.maxHeight = ((window.innerHeight - r.bottom - 24) / z) + 'px';
  }

  function corps(etat, html) {
    return '<div class="navmoi-pop-h">' + esc(T('titre')) + '</div>'
         + '<div class="navmoi-pop-b" data-etat="' + etat + '">' + html + '</div>';
  }

  /* ⚠️⚠️ L'ÉTAT DE LA CARTE, ici aussi. Il est né dans la liste des entités
     de la page Carte (09/12), et c'est ce panneau-ci qu'on ouvre pour CHANGER
     de carto — c'est-à-dire au moment précis où l'on se demande laquelle est
     en cours, et laquelle attend quelqu'un. L'information manquait là où elle
     décide.

     ⚠️ Les trois libellés sont ceux de la page Carte, aux MÊMES clés
     (`map.et_*`) : un seul fait, un seul mot. Deux jeux d'étiquettes
     finiraient par dire deux choses de la même carte.

     ⚠️⚠️ Une carte VALIDÉE ne porte RIEN, comme là-bas : c'est l'état normal
     de presque toutes les lignes, et une pastille sur chacune ne dirait plus
     rien. Trois états parlent, le quatrième se tait.

     ⚠️ L'état vient du SERVEUR (`carto_etat`), jamais d'un verdict
     reconstruit ici : c'est la MÊME réponse que celle de la page Carte, et
     deux jeux de conditions finiraient par diverger. */
  function etatCarto(e) {
    var etat = e.carto_etat;
    if (!etat || etat === 'valide') return '';
    if (etat === 'soumis') {
      return pastille('est-soumis', 'fa-hourglass-half', T('et_valider'));
    }
    var qui = (e.champions || []).join(', ');
    if (!qui) {
      return pastille('est-confier', 'fa-user-plus', T('et_confier'));
    }
    return pastille('est-cours', 'fa-pen-ruler',
                    T('et_cours').replace('{qui}', qui));
  }

  /* ⚠️ Le texte vit dans son PROPRE `<span>` : `text-overflow` ne s'applique
     pas au texte nu d'un conteneur flex, qui en fait un élément anonyme. Et
     il reste entier dans le document — seule l'ellipse est visuelle, donc un
     lecteur d'écran énonce le nom du champion en entier. */
  function pastille(classe, icone, texte) {
    return '<span class="navmoi-c-et ' + classe + '">'
      + '<i class="fa-solid ' + icone + '" aria-hidden="true"></i>'
      + '<span>' + esc(texte) + '</span></span>';
  }

  function ligne(e) {
    var n = e.activities_count || 0;
    var meta = (n === 1 ? T('act_1') : T('act_n')).replace('{n}', n);
    return '<button type="button" class="navmoi-c'
      + (e.is_active ? ' est-active' : '') + '" data-carto="' + e.id + '"'
      + (e.is_active ? ' aria-current="true"' : '') + '>'
      + '<span class="navmoi-c-pt' + (e.is_shared ? ' est-commune' : '') + '"></span>'
      + '<span class="navmoi-c-id"><b>' + esc(e.name) + '</b>'
      + '<span class="navmoi-c-meta"><span>' + esc(meta) + '</span>'
      + etatCarto(e) + '</span></span>'
      + (e.is_active ? '<span class="navmoi-c-on">' + esc(T('active')) + '</span>'
                     : '<i class="fa-solid fa-chevron-right"></i>')
      + '</button>';
  }

  function remplir(liste) {
    if (!panneau) return;
    if (!liste.length) {
      panneau.innerHTML = corps('vide',
        '<p class="navmoi-pop-v">' + esc(T('vide')) + '</p>');
      placer();
      return;
    }
    var html = liste.map(ligne).join('');
    if (liste.length === 1) {
      html += '<p class="navmoi-pop-n">' + esc(T('seule')) + '</p>';
    }
    panneau.innerHTML = corps('liste', html);
    placer();
    panneau.querySelectorAll('[data-carto]').forEach(function (b) {
      b.addEventListener('click', function () {
        if (b.classList.contains('est-active')) { fermer(); return; }
        basculer(b.dataset.carto, b);
      });
    });
  }

  function basculer(id, bouton) {
    bouton.classList.add('est-en-cours');
    if (panneau) panneau.classList.add('est-en-cours');
    /* ⚠️ On garde la place AVANT la requête : si le rechargement part, la
       trace est déjà écrite. */
    garderLaPlace();
    fetch('/activities/api/entities/' + encodeURIComponent(id) + '/activate',
          { method: 'POST', headers: { 'Accept': 'application/json' } })
      .then(function (r) { if (!r.ok) throw new Error('refus'); return r.json(); })
      .then(function () { location.reload(); })
      .catch(function () {
        try { sessionStorage.removeItem(CLE); } catch (e) { /* rien */ }
        if (panneau) {
          panneau.innerHTML = corps('err',
            '<p class="navmoi-pop-v">' + esc(T('err')) + '</p>');
          placer();
        }
      });
  }

  function ouvrir() {
    var b = document.getElementById('nav-moi-carto');
    if (!b) return;
    panneau = document.createElement('div');
    panneau.className = 'navmoi-pop';
    panneau.setAttribute('role', 'dialog');
    panneau.setAttribute('aria-label', T('titre'));
    panneau.innerHTML = corps('lecture',
      '<p class="navmoi-pop-v">' + esc(T('lecture')) + '</p>');
    document.body.appendChild(panneau);
    b.setAttribute('aria-expanded', 'true');
    b.classList.add('est-ouvert');
    placer();
    document.addEventListener('click', dehors, true);
    document.addEventListener('keydown', touche, true);
    window.addEventListener('resize', placer);

    fetch('/activities/api/entities', { headers: { 'Accept': 'application/json' } })
      .then(function (r) { if (!r.ok) throw new Error('refus'); return r.json(); })
      .then(function (l) { remplir(Array.isArray(l) ? l : []); })
      .catch(function () {
        if (!panneau) return;
        panneau.innerHTML = corps('err',
          '<p class="navmoi-pop-v">' + esc(T('err')) + '</p>');
        placer();
      });
  }

  function brancher() {
    var b = document.getElementById('nav-moi-carto');
    if (!b) return;
    b.addEventListener('click', function (e) {
      e.preventDefault();
      /* ⚠️ `stopPropagation` : sans lui, le clic du document que `ouvrir`
         vient de brancher refermerait le panneau dans la même foulée. */
      e.stopPropagation();
      if (panneau) fermer(); else ouvrir();
    });
  }

  function demarrer() { brancher(); rendreLaPlace(); }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', demarrer);
  } else {
    demarrer();
  }
})();
