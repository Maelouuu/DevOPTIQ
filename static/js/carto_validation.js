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
    etiquette.textContent = T(quoi === 'renvoyer' ? 'mot_renvoyer'
                            : quoi === 'valider' ? 'mot_valider'
                            : 'mot_soumettre');
    bOk.textContent = T(quoi === 'renvoyer' ? 'renvoyer'
                      : quoi === 'valider' ? 'valider' : 'envoyer');
    champ.value = '';
    saisie.hidden = false;
    champ.focus();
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
    var corps = enCours === 'soumettre' ? { message: mot } : { retour: mot };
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

  function brancher() {
    if (!bandeau) { brancherFile(); return; }
    var s = document.getElementById('cva-soumettre');
    var v = document.getElementById('cva-valider');
    var r = document.getElementById('cva-renvoyer');
    if (s) s.addEventListener('click', function () { ouvrirSaisie('soumettre'); });
    if (v) v.addEventListener('click', function () { ouvrirSaisie('valider'); });
    if (r) r.addEventListener('click', function () { ouvrirSaisie('renvoyer'); });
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
