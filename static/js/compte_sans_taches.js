/* Le compteur « Activités sans tâches » suit les écritures.
 *
 * ⚠️ Il est rendu par le SERVEUR dans le gabarit (`n_sans_taches`) et ne
 * bougeait donc plus une fois la page affichée : on ajoutait une tâche et le
 * compte restait celui de l'arrivée. « Le compteur de tâches ne se rafraîchit
 * pas toujours en temps réel, il faut rafraîchir la page » — signalé par le
 * pilote le 29/11/2026, pendant le premier remplissage d'une entité,
 * c'est-à-dire au moment précis où on le regarde le plus.
 *
 * ⚠️ On ENVELOPPE `fetch` plutôt que de toucher aux quinze appels de
 * `tasks.js` : les reprendre un par un, c'est quinze occasions d'en oublier
 * un — et le seizième, écrit demain, ne serait pas couvert. C'est le motif
 * déjà employé par le panneau du socle et par le bandeau des propositions.
 */
(function () {
  var cible = document.getElementById('n-sans-taches');
  if (!cible || window.__cstPose) return;
  window.__cstPose = true;

  var URL_COMPTE = window.CST_URL || '/activities/view/sans-taches/compte';
  var ECRITURES = { POST: 1, PUT: 1, PATCH: 1, DELETE: 1 };
  var minuteur = null;

  function relire() {
    fetch(URL_COMPTE).then(function (r) {
      return r.ok ? r.json() : null;
    }).then(function (j) {
      if (j && typeof j.n === 'number') cible.textContent = j.n;
    }).catch(function () {
      /* le compteur reste à sa dernière valeur connue */
    });
  }

  /* ⚠️ Différé : ajouter une tâche puis son outil enchaîne deux écritures,
   * et on ne relit qu'une fois. */
  function relirePlusTard() {
    clearTimeout(minuteur);
    minuteur = setTimeout(relire, 260);
  }

  var vrai = window.fetch;
  if (!vrai) return;
  window.fetch = function (entree, options) {
    var methode = String((options && options.method)
                         || (entree && entree.method) || 'GET').toUpperCase();
    var url = String((entree && entree.url) || entree || '');
    return vrai.apply(this, arguments).then(function (reponse) {
      /* ⚠️ Seules les écritures de TÂCHES déplacent ce compte : relire sur
       * n'importe quelle écriture ferait un aller-retour à chaque clic de la
       * page, pour un chiffre qui n'aurait pas bougé. */
      if (ECRITURES[methode] && reponse.ok && url.indexOf('/tasks') >= 0) {
        relirePlusTard();
      }
      return reponse;
    });
  };
})();
