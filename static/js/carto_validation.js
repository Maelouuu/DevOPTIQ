/* carto_validation.js — soumettre une carte, la valider, la renvoyer.
   ═══════════════════════════════════════════════════════════════════════════

   Le bandeau est rendu par le SERVEUR (`etat_carte`, page Carte) : il est là
   dès la première image. Ce fichier ne porte que les trois gestes.

   ⚠️ Le champ du mot se déplie DANS le bandeau, jamais en fenêtre : une
   modale par-dessus cacherait justement la carte sur laquelle on décide.
   C'est la règle déjà tenue par les formulaires de la page Compétences.

   ⚠️ Le mot est EXIGÉ pour un renvoi, facultatif pour une soumission et une
   validation : un refus sans un mot n'aide personne, un accord se passe
   d'explication. Le serveur refuse de son côté — un bouton éteint n'est pas
   une sécurité.                                                             */
(function () {
  'use strict';

  var L = window.CARTE_I18N || {};
  var bandeau = document.getElementById('cva-bandeau');
  var saisie = document.getElementById('cva-saisie');
  var champ = document.getElementById('cva-mot');
  var etiquette = document.getElementById('cva-mot-l');
  var bOk = document.getElementById('cva-ok');
  var enCours = null;                  // 'soumettre' | 'valider' | 'renvoyer'

  function T(k) { return (k in L) ? L[k] : k; }

  /* ⚠️⚠️ Les deux bandeaux de NOTIFICATION se masquent tant qu'une fenêtre
     est ouverte.

     Ils annoncent une carto AUTRE que celle qu'on regarde, et leur seul
     contenu est une invitation à cliquer. Sous une fenêtre modale, le voile
     est à 55 % : on les LIT parfaitement, on clique, et le clic part dans le
     voile. Mesuré — le bouton « Aller consulter » à [1110, 514] et
     `elementFromPoint` sur son centre qui rend `cgc-overlay`. C'est « je vois
     l'affectation mais le bouton ne fonctionne pas », au mot près.

     ⚠️ C'est d'ailleurs la règle que `confiees_non_lues` tenait déjà, à
     moitié : elle écarte la carto ACTIVE « parce que là, c'est la fenêtre qui
     parle ». Avec DEUX cartes confiées, les deux parlent quand même — la
     fenêtre de l'une par-dessus le bandeau de l'autre.

     ⚠️⚠️ La règle porte sur `aria-modal`, jamais sur une LISTE d'ids : les
     quatre fenêtres de l'application la portent déjà, et la cinquième sera
     couverte sans que personne y pense.

     ⚠️ Le bandeau de la carto qu'on REGARDE (`#cva-bandeau`) n'est pas
     touché : il parle d'elle, il porte un état replié mémorisé et son bouton
     rond, et il est inerte sous une modale comme le reste de la page — ce
     qui est le comportement normal d'une modale. */
  var NOTIFS = ['cva-transmise', 'cva-file'];

  function modaleOuverte() {
    /* ⚠️⚠️ Le prédicat porte sur « ça COUVRE quelque chose », pas sur
       `display`. Mesuré sur la page Carte : `#imh-fenetre` (la fenêtre
       d'import) vaut `display: flex` AU REPOS, avec une boîte nulle — c'est
       le piège déjà payé par la fenêtre de bienvenue, « le voile valait
       `display: flex` au repos, seulement `opacity: 0` ». Un test sur
       `display` verrait donc une modale ouverte en PERMANENCE, et le bandeau
       ne reviendrait jamais.

       ⚠️ On n'écarte PAS `opacity: 0` : un voile transparent mais de vraie
       taille intercepte quand même les clics, et c'est exactement l'état des
       250 ms de son ouverture. */
    var n = document.querySelectorAll('[aria-modal="true"]');
    for (var i = 0; i < n.length; i++) {
      var r = n[i].getBoundingClientRect();
      if (!r.width || !r.height) continue;       // ne couvre rien
      var st = window.getComputedStyle(n[i]);
      if (st.display === 'none' || st.visibility === 'hidden') continue;
      return true;
    }
    return false;
  }

  function reglerNotifs() {
    var cachees = modaleOuverte();
    NOTIFS.forEach(function (id) {
      var e = document.getElementById(id);
      /* ⚠️ `[hidden]` est une règle du NAVIGATEUR et `.cva` pose un
         `display` : `.cva[hidden]` est déclaré à la main dans
         cartography.css. Sans lui, ceci ne masquerait rien. */
      if (e) e.hidden = cachees;
    });
  }

  function surveillerModales() {
    if (!NOTIFS.some(function (id) { return document.getElementById(id); })) {
      return;                       // rien à masquer : rien à surveiller
    }
    reglerNotifs();
    var vus = document.querySelectorAll('[aria-modal="true"]');
    if (!vus.length) return;
    var obs = new MutationObserver(reglerNotifs);
    for (var i = 0; i < vus.length; i++) {
      obs.observe(vus[i], { attributes: true,
                            attributeFilter: ['style', 'class', 'hidden'] });
    }
  }

  function entite() {
    return bandeau ? bandeau.dataset.entite : null;
  }

  function dire(message, grave) {
    if (window.optiqAlert) { window.optiqAlert(message); return; }
    /* ⚠️ Repli : `optiq_alert.js` n'est pas chargé par toutes les pages.
       On ne laisse jamais un échec muet. */
    window.alert(message);
    if (grave) { /* rien de plus : le message suffit */ }
  }

  function ouvrirSaisie(quoi) {
    enCours = quoi;
    /* ⚠️⚠️ « Reprendre » n'a pas de mot à écrire, mais il a quelque chose à
       DIRE : le champion perd la carte et les instructions partent avec. On
       réemploie donc la bande du bandeau comme CONFIRMATION — le champ s'en
       va, l'étiquette porte l'avertissement, et le bouton nomme le geste.
       Une fenêtre par-dessus cacherait la carte sur laquelle on décide, qui
       est la règle de ce fichier. */
    var muet = (quoi === 'reprendre');
    etiquette.textContent = T(muet ? 'b_reprendre_c'
                            : quoi === 'renvoyer' ? 'mot_renvoyer'
                            : quoi === 'valider' ? 'mot_valider'
                            : 'mot_soumettre');
    bOk.textContent = T(muet ? 'b_reprendre'
                      : quoi === 'renvoyer' ? 'renvoyer'
                      : quoi === 'valider' ? 'valider' : 'envoyer');
    champ.value = '';
    champ.hidden = muet;
    saisie.hidden = false;
    if (muet) { bOk.focus(); } else { champ.focus(); }
  }

  function fermerSaisie() {
    enCours = null;
    saisie.hidden = true;
  }

  function envoyer() {
    if (!enCours) return;
    var mot = (champ.value || '').trim();
    /* ⚠️ Le renvoi EXIGE un mot — et on le dit AVANT de partir, plutôt que
       de laisser le serveur refuser après coup. */
    if (enCours === 'renvoyer' && !mot) {
      champ.focus();
      champ.classList.add('est-vide');
      return;
    }
    champ.classList.remove('est-vide');
    var corps = enCours === 'reprendre' ? {}
              : enCours === 'soumettre' ? { message: mot }
              : { retour: mot };
    bOk.disabled = true;
    fetch('/cartography/api/carto/' + encodeURIComponent(entite()) + '/'
          + enCours,
          { method: 'POST',
            headers: { 'Content-Type': 'application/json',
                       'Accept': 'application/json' },
            body: JSON.stringify(corps) })
      .then(function (r) {
        return r.json().catch(function () { return {}; })
          .then(function (j) { return { ok: r.ok, j: j }; });
      })
      .then(function (d) {
        if (!d.ok) { throw new Error(d.j.error || T('err')); }
        /* La page entière dépend de l'état : on la recharge, et la cellule
           de la nav remet au même endroit. */
        location.reload();
      })
      .catch(function (e) {
        bOk.disabled = false;
        dire(e.message || T('err'), true);
      });
  }

  /* ═══ LE REPLI DE LA SECTION ═══════════════════════════════

     « L'affichage du message prend pas mal de place, et si le message est
       long cela prendrait encore plus d'espace. Il faudrait une flèche
       permettant de réduire la section, avec une animation qui la transforme
       en bouton — même forme que le bouton expand the settings, mais
       marron. Une fois la carto soumise, elle doit être réduite par
       défaut. »

     ⚠⚠ On MESURE la hauteur : `height: auto` ne s'anime pas. C'est tout
     le motif, et c'est aussi pourquoi on repose `auto` à la fin — sinon la
     section resterait figée à la hauteur d'un message qui peut changer.
     ⚠ La clé de mémoire porte l'ÉTAT : un changement d'état est une
     information neuve, et le choix d'hier ne doit pas la cacher.          */

  var rond = document.getElementById('cva-rond');
  var pastille = document.getElementById('cva-pastille');

  /* ═══ LA PASTILLE DE NOUVEAUTÉ ═════════════════════════════════════

     ⚠⚠ Le SERVEUR dit s'il y a du neuf (`etat_carte.nouveau`) : une décision
     qui m'attend, ou la validation qu'on m'annonce. Le décider ici
     demanderait de reconstruire le verdict en JS, et deux jeux de conditions
     finiraient par ne plus dire la même chose du même état.
     ⚠ La mémoire porte l'ÉTAT, comme celle du repli : une fois la section
     ouverte la pastille ne revient plus — mais un état NEUF rallume, parce
     que c'est une information qu'on n'a pas vue. */

  function cleNeuf() {
    if (!bandeau) return null;
    return 'cva-neuf:' + bandeau.dataset.entite + ':' + bandeau.dataset.etat;
  }

  function dejaVu() {
    try { return localStorage.getItem(cleNeuf()) === '1'; }
    catch (e) { return false; }
  }

  function marquerVu() {
    try { localStorage.setItem(cleNeuf(), '1'); } catch (e) { /* tant pis */ }
  }

  function majPastille(visible) {
    if (!pastille || !rond) return;
    var on = !!visible && rond.dataset.neuf === '1' && !dejaVu();
    pastille.hidden = !on;
    /* ⚠ Un point n'a rien à dire tout seul : c'est le LIBELLÉ du bouton qui
       porte la nouveauté, sinon elle n'existe que pour l'œil. */
    var mot = on ? T('neuf') : T('deplier');
    rond.title = mot;
    rond.setAttribute('aria-label', mot);
  }

  function cleMemoire() {
    if (!bandeau) return null;
    return 'cva-plie:' + bandeau.dataset.entite + ':' + bandeau.dataset.etat;
  }

  function lireMemoire() {
    try { return localStorage.getItem(cleMemoire()); } catch (e) { return null; }
  }

  function ecrireMemoire(v) {
    /* ⚠ Chaque accès en try/catch : un navigateur peut refuser le stockage
       (navigation privée, données de site bloquées), et un repli qui lève
       emporterait tout le script. */
    try { localStorage.setItem(cleMemoire(), v); } catch (e) { /* tant pis */ }
  }

  function douceur() {
    return !window.matchMedia
      || !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function montrerRond(neuf) {
    if (!rond) return;
    rond.hidden = false;
    rond.setAttribute('aria-expanded', 'false');
    majPastille(true);
    if (neuf && douceur()) {
      rond.classList.remove('est-neuf');
      void rond.offsetWidth;            /* on relance l'animation */
      rond.classList.add('est-neuf');
    }
  }

  function replier(anime) {
    if (!bandeau) return;
    ecrireMemoire('1');
    if (!anime || !douceur()) {
      bandeau.hidden = true;
      montrerRond(false);
      return;
    }
    var h = bandeau.scrollHeight;
    bandeau.style.height = h + 'px';
    void bandeau.offsetHeight;          /* on fige le point de départ */
    bandeau.classList.add('est-anime', 'est-ferme');
    window.setTimeout(function () {
      bandeau.hidden = true;
      bandeau.classList.remove('est-anime', 'est-ferme');
      bandeau.style.height = '';
      montrerRond(true);
    }, 340);
  }

  function deplier() {
    if (!bandeau) return;
    ecrireMemoire('0');
    /* On vient de REGARDER : la pastille a fait son travail. */
    marquerVu();
    majPastille(false);
    if (rond) { rond.hidden = true; rond.setAttribute('aria-expanded', 'true'); }
    bandeau.hidden = false;
    if (!douceur()) return;
    var h = bandeau.scrollHeight;
    bandeau.classList.add('est-anime', 'est-ferme');
    void bandeau.offsetHeight;
    bandeau.classList.remove('est-ferme');
    bandeau.style.height = h + 'px';
    window.setTimeout(function () {
      /* ⚠ On REND `auto` : figée à la hauteur mesurée, la section couperait
         un message qu'on allonge, ou laisserait un vide s'il raccourcit. */
      bandeau.classList.remove('est-anime');
      bandeau.style.height = '';
    }, 340);
  }

  function etatDeDepart() {
    if (!bandeau || !rond) return;
    var memo = lireMemoire();
    /* ⚠ Par défaut REPLIÉE une fois la carte soumise : on attend le retour du
       coordinateur, il n'y a rien à y faire. Ouverte sinon. */
    var plie = (memo === null) ? (bandeau.dataset.etat === 'soumis')
                               : (memo === '1');
    if (plie) { bandeau.hidden = true; montrerRond(false); }
  }

  function brancher() {
    if (!bandeau) {
      brancherFile(); brancherTransmise(); surveillerModales(); return;
    }
    var s = document.getElementById('cva-soumettre');
    var v = document.getElementById('cva-valider');
    var r = document.getElementById('cva-renvoyer');
    var rp = document.getElementById('cva-reprendre');
    if (s) s.addEventListener('click', function () { ouvrirSaisie('soumettre'); });
    if (v) v.addEventListener('click', function () { ouvrirSaisie('valider'); });
    if (r) r.addEventListener('click', function () { ouvrirSaisie('renvoyer'); });
    /* ⚠️⚠️ « Reprendre la carte » : la porte de sortie du gel du 09/12.
       Depuis que le propriétaire ne dessine ni ne valide une carte confiée à
       quelqu'un d'autre, rien ne la lui rendrait si le champion s'en
       désintéresse ou quitte l'entreprise. */
    if (rp) rp.addEventListener('click', function () { ouvrirSaisie('reprendre'); });
    /* ⚠️⚠️ « Confier » / « Changer » : le geste qui MANQUAIT. Sans lui, le
       propriétaire d'une entité neuve ne lisait que « Valider » éteint plus
       « il faut une carte » — autrement dit « dessine-la toi-même », quand
       c'est au champion de la faire.
       ⚠️ La fenêtre vit dans `carto_confier_modal.html`, qui n'est rendu que
       pour qui règle l'accès : on vérifie qu'elle est là plutôt que de
       supposer. Un `window.cartoConfier` absent laisserait ce clic muet. */
    var c = document.getElementById('cva-confier');
    if (c) c.addEventListener('click', function () {
      if (window.cartoConfier) {
        /* ⚠️ On ne passe PAS le nom : il s'écrit déjà dans le bandeau de
           page, et le répéter en attribut le mettait une TROISIÈME fois dans
           le document (`test_94` l'a vu). La fenêtre le reçoit de
           `/confiables`, qui répond en quelques millisecondes. */
        window.cartoConfier.ouvrir(entite(), '');
      } else {
        dire(T('err'), true);
      }
    });
    /* « Compris » sur l'annonce de validation : c'est la SEULE façon
       d'éteindre ce bandeau, et la page change de régime (la carto vient de
       devenir commune) — donc on recharge. */
    var cp = document.getElementById('cva-compris');
    if (cp) cp.addEventListener('click', function () {
      cp.disabled = true;
      fetch('/cartography/api/carto/' + encodeURIComponent(entite())
            + '/validation/vue',
            { method: 'POST', credentials: 'same-origin' })
        .then(function (r) { if (!r.ok) throw new Error(T('err')); })
        .then(function () { location.reload(); })
        .catch(function () { cp.disabled = false; dire(T('err'), true); });
    });

    var rep = document.getElementById('cva-replier');
    if (rep) rep.addEventListener('click', function () { replier(true); });
    if (rond) rond.addEventListener('click', deplier);
    etatDeDepart();

    var a = document.getElementById('cva-annuler');
    if (a) a.addEventListener('click', fermerSaisie);
    if (bOk) bOk.addEventListener('click', envoyer);
    if (champ) {
      champ.addEventListener('input', function () {
        champ.classList.remove('est-vide');
      });
      champ.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') { e.stopPropagation(); fermerSaisie(); }
      });
    }
    brancherFile();
    brancherTransmise();
    surveillerModales();
  }

  /* « Aller consulter » : on ACTIVE la carte qu'on vient de nous confier, et
     la fenêtre de la consigne s'ouvre au rechargement.
     ⚠ Une route à part, pas `/activate` : elle marque aussi la ligne lue
     quand la carte a été confiée SANS un mot — sinon la fenêtre n'aurait
     rien à montrer et ce bandeau reviendrait à chaque page. */
  function brancherTransmise() {
    var b = document.getElementById('cva-transmise-ouvrir');
    if (!b) return;
    b.addEventListener('click', function () {
      b.disabled = true;
      fetch('/cartography/api/carto/'
            + encodeURIComponent(b.dataset.entite) + '/consulter',
            { method: 'POST', credentials: 'same-origin' })
        .then(function (r) { if (!r.ok) throw new Error(T('err')); })
        .then(function () { location.reload(); })
        .catch(function () { b.disabled = false; dire(T('err'), true); });
    });
  }

  function brancherFile() {
    var b = document.getElementById('cva-file-ouvrir');
    if (!b) return;
    /* Ouvrir la carto d'une AUTRE entité : on l'active, puis on recharge.
       ⚠️ Le même chemin que la cellule de la nav — une seule route qui
       change l'entité active, pas deux qui finiraient par diverger. */
    b.addEventListener('click', function () {
      b.disabled = true;
      fetch('/activities/api/entities/' + encodeURIComponent(b.dataset.entite)
            + '/activate', { method: 'POST' })
        .then(function (r) { if (!r.ok) throw new Error(T('err')); })
        .then(function () { location.reload(); })
        .catch(function () { b.disabled = false; dire(T('err'), true); });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', brancher);
  } else {
    brancher();
  }
})();
