/* ══════════════════════════════════════════════════════════════════════════
   ÉTAT DE L'APPLICATION — les photos

   La page part vide et se remplit : une base Neon froide demande une seconde,
   et retenir le HTML pendant ce temps est l'erreur que /panel a payée.
   ══════════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var $ = function (s) { return document.querySelector(s); };
  var pastille = $('#ph-pastille');
  var phrase = $('#ph-phrase');
  var quand = $('#ph-quand');
  var choixBranche = $('#ph-branche');
  var corps = $('#ph-corps');
  var loupe = $('#ph-loupe');
  var loupeImg = $('#ph-loupe-img');
  var loupeTxt = $('#ph-loupe-txt');

  function esc(t) {
    return String(t == null ? '' : t)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ── Le verdict ─────────────────────────────────────────────────────────
  var COCHE = '<svg viewBox="0 0 24 24"><path d="m5 13 4 4 10-10"/></svg>';
  var ALERTE = '<svg viewBox="0 0 24 24"><path d="M12 8v5M12 17h.01"/>' +
               '<circle cx="12" cy="12" r="9"/></svg>';

  function majVerdict(lot) {
    var r = (lot && lot.resume) || {};
    pastille.className = 'ph-v-pastille';
    if (r.etat === 'ok') {
      pastille.classList.add('est-ok');
      pastille.innerHTML = COCHE;
    } else if (r.etat === 'ko') {
      pastille.classList.add('est-ko');
      pastille.innerHTML = ALERTE;
    } else {
      pastille.innerHTML = '';
    }
    phrase.textContent = r.phrase || 'Aucune photo pour cette branche.';

    if (!lot || !lot.pris_le) { quand.textContent = ''; return; }
    var bouts = ['Essayé <b>' + esc(lot.age || '') + '</b>'];
    if (lot.duree_s) bouts.push('en ' + Math.round(lot.duree_s) + ' s');
    // ⚠️ On le DIT : c'est ce qui rend l'outil sûr à pointer un jour vers une
    // instance en service, et personne ne le devinerait.
    if (lot.ecritures_bloquees != null) {
      bouts.push('rien n’a été enregistré ('
                 + lot.ecritures_bloquees + ' écriture'
                 + (lot.ecritures_bloquees > 1 ? 's' : '')
                 + ' bloquée' + (lot.ecritures_bloquees > 1 ? 's' : '') + ')');
    }
    quand.innerHTML = bouts.join(' · ');
  }

  // ── Un geste ───────────────────────────────────────────────────────────
  function vue(branche, cle, fichier, titre, alt) {
    if (!fichier) return '';
    var url = '/api/photos/image/' + encodeURIComponent(branche) + '/'
            + encodeURIComponent(fichier);
    return '<div class="ph-vue"><div class="ph-vue-lbl">' + esc(titre) + '</div>'
         + '<button type="button" data-grand="' + esc(url) + '"'
         + ' data-txt="' + esc(titre + ' — ' + alt) + '">'
         + '<img src="' + esc(url) + '" alt="' + esc(alt) + '" loading="lazy">'
         + '</button></div>';
  }

  function geste(branche, g) {
    var ko = g.verdict !== 'ok';
    var h = '<article class="ph-geste' + (ko ? ' est-ko' : '') + '">'
          + '<div class="ph-g-tete"><h3 class="ph-g-nom">' + esc(g.geste) + '</h3>'
          + '<span class="ph-g-verdict"><i></i>'
          + (ko ? 'Ne marche pas' : 'Ça marche') + '</span></div>';

    var paire = vue(branche, g.cle, g.avant, 'Avant',
                    g.geste + ' — avant le geste')
              + vue(branche, g.cle, g.apres, 'Après',
                    g.geste + ' — après le geste');
    if (paire) h += '<div class="ph-paire">' + paire + '</div>';

    h += '<div class="ph-dit">'
       + '<div><span>Ce qu’on attend :</span> <b>' + esc(g.attendu) + '</b></div>'
       + '<div><span>Ce qui s’est passé :</span> <b>'
       + esc(g.constate || '—') + '</b></div></div></article>';
    return h;
  }

  function rendre(lot) {
    majVerdict(lot);
    var doms = (lot && lot.domaines) || [];
    if (!doms.length) {
      corps.innerHTML =
        '<div class="ph-vide"><h2>Aucune photo pour le moment</h2>'
        + '<p>Les photos sont prises à chaque livraison, par '
        + '<code>tools/photos/prendre.py</code>. Elles arriveront ici dès '
        + 'la prochaine. En attendant, <a href="/panel">le détail des '
        + 'tests</a> dit ce que la machine vérifie.</p></div>';
      return;
    }
    corps.innerHTML = doms.map(function (d) {
      var compte = d.ko
        ? (d.ko + ' sur ' + d.total + (d.ko > 1 ? ' ne marchent pas' : ' ne marche pas'))
        : (d.total + (d.total > 1 ? ' gestes essayés' : ' geste essayé'));
      return '<section class="ph-dom"><div class="ph-dom-tete">'
           + '<h2 class="ph-dom-nom">' + esc(d.domaine) + '</h2>'
           + '<span class="ph-dom-compte">' + esc(compte) + '</span></div>'
           + d.gestes.map(function (g) { return geste(lot.branche, g); }).join('')
           + '</section>';
    }).join('');
  }

  // ── La loupe ───────────────────────────────────────────────────────────
  function ouvrirLoupe(url, txt) {
    loupeImg.src = url;
    loupeImg.alt = txt;
    loupeTxt.textContent = txt;
    loupe.hidden = false;
  }
  function fermerLoupe() { loupe.hidden = true; loupeImg.src = ''; }

  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-grand]');
    if (b) { ouvrirLoupe(b.dataset.grand, b.dataset.txt || ''); return; }
    if (e.target.closest('#ph-loupe-fond')) fermerLoupe();
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !loupe.hidden) fermerLoupe();
  });

  // ── Chargement ─────────────────────────────────────────────────────────
  function charger(branche) {
    phrase.textContent = 'Lecture des photos…';
    pastille.className = 'ph-v-pastille ph-v-attente';
    pastille.innerHTML = '';
    var u = '/api/photos/lot' + (branche ? '?branche=' + encodeURIComponent(branche) : '');
    fetch(u, { headers: { Accept: 'application/json' } })
      .then(function (r) { return r.json(); })
      .then(rendre)
      .catch(function () {
        phrase.textContent = 'Les photos n’ont pas pu être lues.';
        pastille.className = 'ph-v-pastille';
        corps.innerHTML = '';
      });
  }

  fetch('/api/photos/etat', { headers: { Accept: 'application/json' } })
    .then(function (r) { return r.json(); })
    .then(function (e) {
      var bs = e.branches && e.branches.length ? e.branches : ['staging'];
      choixBranche.innerHTML = bs.map(function (b) {
        return '<option value="' + esc(b) + '">' + esc(b) + '</option>';
      }).join('');
      charger(bs[0]);
    })
    .catch(function () { charger('staging'); });

  choixBranche.addEventListener('change', function () {
    charger(choixBranche.value);
  });
})();
