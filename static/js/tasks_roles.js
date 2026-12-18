// static/js/tasks_roles.js

document.addEventListener('DOMContentLoaded', function() {
  console.log("tasks_roles.js chargé");
});

/**
* Affiche le formulaire d'ajout de rôles pour la tâche donnée
* et charge la liste des rôles existants depuis le backend (pour le <select>)
*/
function showTaskRoleForm(taskId) {
const form = document.getElementById(`task-role-form-${taskId}`);
if (form) {
  form.style.display = 'block';
  loadExistingRoles(taskId);
}
}

/**
* Cache le formulaire d'ajout de rôles
*/
function hideTaskRoleForm(taskId) {
const form = document.getElementById(`task-role-form-${taskId}`);
if (form) {
  form.style.display = 'none';
}
}

/**
* Charge la liste des rôles existants (pour le <select> "existing-roles-...")
*/
function loadExistingRoles(taskId) {
fetch('/roles/list')
  .then(response => response.json())
  .then(data => {
    const selectElem = document.getElementById('existing-roles-' + taskId);
    if (selectElem) {
      // Vider puis remplir la liste
      selectElem.innerHTML = '';
      data.forEach(role => {
        let option = document.createElement('option');
        option.value = role.id;
        option.text = role.name;
        selectElem.appendChild(option);
      });
    }
  })
  .catch(error => {
    console.error('Erreur lors du chargement des rôles existants:', error);
  });
}

/**
* Ajoute un ou plusieurs rôles à la tâche, avec un statut
*/
function submitTaskRoles(taskId) {
const existingSelect = document.getElementById(`existing-roles-${taskId}`);
const newRolesInput = document.getElementById(`new-roles-${taskId}`);
const statusSelect  = document.getElementById(`role-status-${taskId}`);

const existingRoleIds = Array.from(existingSelect.selectedOptions).map(opt => parseInt(opt.value));
const newRoles = newRolesInput.value
  .split(',')
  .map(r => r.trim())
  .filter(r => r.length > 0);
const chosenStatus = statusSelect.value;

const payload = {
  existing_role_ids: existingRoleIds,
  new_roles: newRoles,
  status: chosenStatus
};

fetch(`/tasks/${taskId}/roles/add`, {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(payload)
})
  .then(response => {
    if (!response.ok) {
      return response.json().then(err => {
        throw new Error(err.error || "Erreur lors de l'ajout des rôles.");
      });
    }
    return response.json();
  })
  .then(data => {
    console.log("Rôles ajoutés:", data.added_roles);
    hideTaskRoleForm(taskId);
    existingSelect.selectedIndex = -1;
    newRolesInput.value = '';

    // Recharger la liste des rôles
    loadTaskRolesForDisplay(taskId);
  })
  .catch(error => {
    alert(error.message);
    console.error("Erreur lors de la soumission des rôles:", error);
  });
}

/**
* Récupère la liste des rôles existants pour la tâche, et l'affiche dans le DOM
* Support pour l'ancien format (ul) et le nouveau format (badges)
*/
/* Le libellé d'un statut de rôle, dans la langue de l'écran.

   ⚠️ La valeur STOCKÉE est la chaîne française (« Réalisateur ») : c'est elle
   que le serveur renvoie, elle qui porte la classe CSS du badge, et la
   réécrire casserait les lignes déjà en base. On choisissait donc son statut
   en anglais et il repassait en français dès qu'on validait. Seul l'AFFICHAGE
   suit la langue — exactement la règle des niveaux HSC.

   ⚠️ Comparaison NORMALISÉE (minuscules, sans accent) : la même valeur a été
   écrite de plusieurs façons au fil du temps, et un statut inconnu s'affiche
   tel quel plutôt que de disparaître.

   ⚠️ Déclarée dans les DEUX fichiers de rôles de tâche, avec `function` et non
   `const` : `tasks_roles.js` est chargé APRÈS `tasks.js` et redéfinit cinq de
   ses fonctions (c'est lui qui gagne au rendu) ; un `const` répété lèverait
   une SyntaxError et couperait tout le script. */
// Le statut d'un rôle de tâche est du texte LIBRE, écrit de plusieurs façons
// au fil du temps. ⚠️ La MÊME table que `_ROLE_STATUTS` (Code/translations.py) :
// le serveur rend les badges de la liste, ce fichier les refait après un ajout
// ou un retrait, et `tests/test_178_roles_de_tache_affiches.py` confronte les
// deux. ⚠️ Déclarée avec `function`, et sa table À L'INTÉRIEUR : ce fichier
// partage la portée globale avec `tasks.js` et `tools.js`, où un `const`
// répété lèverait une SyntaxError qui couperait tout le script.
function normStatutRole(brut) {
  return String(brut == null ? '' : brut).trim().toLowerCase()
    .replace(/[éèê]/g, 'e').replace(/à/g, 'a');
}

function familleStatutRole(brut) {
  const table = {
    'realisateur': 'doer', 'doer': 'doer',
    // ⚠️ « executant » est le dialecte de l'IMPORT, écrit pendant des mois :
    // les lignes déjà en base doivent se lire.
    'executant': 'doer', 'executor': 'doer',
    'conseil': 'advisor', 'advisor': 'advisor',
    'approbateur': 'approver', 'approver': 'approver',
    'ressource': 'resource', 'resource': 'resource',
  };
  return table[normStatutRole(brut)] || '';
}

function roleStatusLabel(brut) {
  const L = window.TASK_I18N || {};
  const libelles = {
    doer: L.role_doer, advisor: L.role_advisor,
    approver: L.role_approver, resource: L.role_resource,
  };
  return libelles[familleStatutRole(brut)] || brut;
}

// La classe CSS du badge : `activities_list.css` ne déclare que les quatre
// formes françaises. ⚠️⚠️ Elle était calculée à la main en bas de ce fichier
// (`role.status.toLowerCase().replace('é', 'e')`) — une TROISIÈME
// implémentation, qui laissait `executant`, `Doer` et `Approver` sans aucune
// couleur, et qui levait sur un statut nul. Elle suit maintenant la FAMILLE,
// comme `role_status_class` au serveur.
function classeStatutRole(brut) {
  const classes = {
    doer: 'realisateur', advisor: 'conseil',
    approver: 'approbateur', resource: 'ressource',
  };
  return classes[familleStatutRole(brut)] || normStatutRole(brut).replace(/ /g, '');
}

// Le nom d'un rôle est saisi librement (« R&D <Atelier> ») : le serveur
// l'échappe au premier rendu, ce badge refait après un ajout doit faire pareil.
function echapperRole(v) {
  return String(v == null ? '' : v).replace(/&/g, '&amp;')
    .replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function loadTaskRolesForDisplay(taskId) {
fetch(`/tasks/${taskId}/roles`)
  .then(r => r.json())
  .then(data => {
    // Nouveau format avec badges
    const badgesContainer = document.getElementById(`roles-badges-${taskId}`);
    if (badgesContainer) {
      // Supprimer les anciens badges (garder le bouton d'ajout)
      const existingBadges = badgesContainer.querySelectorAll('.role-badge');
      existingBadges.forEach(badge => badge.remove());

      // Ajouter les nouveaux badges avant le bouton d'ajout
      const addBtn = badgesContainer.querySelector('.add-badge-btn');

      data.roles.forEach(role => {
        let badge = document.createElement('span');
        badge.className = 'role-badge';
        badge.dataset.roleId = role.id;

        const statusClass = classeStatutRole(role.status);

        badge.innerHTML = `
          <i class="fa-solid fa-user"></i> ${echapperRole(role.name)}
          <span class="role-status-badge ${statusClass}">${roleStatusLabel(role.status)}</span>
          <button class="badge-remove" onclick="deleteRoleFromTask('${taskId}', '${role.id}')">
            <i class="fa-solid fa-xmark"></i>
          </button>
        `;

        if (addBtn) {
          badgesContainer.insertBefore(badge, addBtn);
        } else {
          badgesContainer.appendChild(badge);
        }
      });
      return;
    }

    // Ancien format avec ul (fallback)
    const rolesUl = document.querySelector(`#roles-for-task-${taskId} ul`);
    if (!rolesUl) return;

    rolesUl.innerHTML = '';

    data.roles.forEach(role => {
      let li = document.createElement('li');
      li.innerHTML = `
        ${echapperRole(role.name)} (${echapperRole(role.status)})
        <button class="icon-btn" onclick="deleteRoleFromTask('${taskId}', '${role.id}')">
          <i class="fa-solid fa-trash"></i>
        </button>
      `;
      rolesUl.appendChild(li);
    });
  })
  .catch(error => {
    console.error("Erreur lors du chargement des rôles pour la tâche " + taskId, error);
  });
}

/**
* Supprime un rôle de la tâche (DELETE /tasks/<taskId>/roles/<roleId>)
*/
function deleteRoleFromTask(taskId, roleId) {
if (!confirm(_CR('confirm_delete_role'))) return;

fetch(`/tasks/${taskId}/roles/${roleId}`, {
  method: 'DELETE'
})
  .then(response => {
    if (!response.ok) {
      return response.json().then(err => {
        throw new Error(err.error || "Erreur lors de la suppression du rôle.");
      });
    }
    return response.json();
  })
  .then(data => {
    console.log(data.message);
    loadTaskRolesForDisplay(taskId);
  })
  .catch(error => {
    alert(error.message);
    console.error("Erreur lors de la suppression du rôle:", error);
  });
}
