// static/js/gestion_outils.js

/* ── Libellés ──────────────────────────────────────────────────
   ⚠️ Le catalogue est injecté par le gabarit (`window.GO_I18N`). `GO_T` rend
   la CLÉ quand elle manque, jamais un repli en dur : un repli ne se voit pas,
   et c'est exactement ce qui a laissé cette page entière en anglais — relevé
   en recette (« Loading tools… », « No tools yet… » en interface française).
   ⚠️ Déclaré avec `function`, jamais `const` : `file-picker.js` partage cette
   portée globale, et un `const` répété lèverait une SyntaxError qui couperait
   tout le script. */
function GO_T(cle) {
  const c = window.GO_I18N || {};
  return (cle in c) ? c[cle] : cle;
}
function GO_N(cle, n) { return GO_T(cle + (n === 1 ? '_1' : '_n')); }

/* ⚠️ La CARTO de chaque usage. Un outil est COMMUN a l'entreprise
   (`Code/outils_communs.py`) : « Controler la piece » existe peut-etre dans
   trois cartos, et sans elle la liste des usages ne dit plus ou l'on agit.
   C'est la reponse a « comment savoir partout ou SAP est utilise ». */
function usageCarto(u) {
  const n = String((u && u.entity_name) || "").trim();
  return `<span class="usage-carto${n ? "" : " usage-carto--vide"}">${
    escapeHTML(n || GO_T("js_sans_carto"))}</span>`;
}

/* ── Références DOM ────────────────────────────────────────── */
const toolsContainer = document.getElementById("toolsContainer");
const toast          = document.getElementById("toast");
const toolsCount     = document.getElementById("toolsCount");

// Modale édition
const editModal      = document.getElementById("editModal");
const editModalTitle = document.getElementById("editModalTitle");
const editLabel      = document.getElementById("editLabel");
const editInput      = document.getElementById("editInput");
const saveEditBtn    = document.getElementById("saveEditBtn");
const cancelEditBtn  = document.getElementById("cancelEditBtn");
const cancelEditBtn2 = document.getElementById("cancelEditBtn2");

// Modale usages (vue seule)
const usageModal      = document.getElementById("usageModal");
const usageModalTitle = document.getElementById("usageModalTitle");
const usageModalBody  = document.getElementById("usageModalBody");
const closeUsageModal  = document.getElementById("closeUsageModal");
const closeUsageModal2 = document.getElementById("closeUsageModal2");

// Modale manage (gestion unifiée)
const manageModal       = document.getElementById("manageModal");
const manageModalTitle  = document.getElementById("manageModalTitle");
const manageModalBody   = document.getElementById("manageModalBody");
const manageModalFooter = document.getElementById("manageModalFooter");
const closeManageModal  = document.getElementById("closeManageModal");

// Création
const createToolBtn  = document.getElementById("createToolBtn");
const newToolName    = document.getElementById("newToolName");
const newToolDesc    = document.getElementById("newToolDesc");
const newToolPicker  = document.getElementById("newToolPicker"); // fp-wrap

// Recherche
const toolSearch  = document.getElementById("toolSearch");
const searchClear = document.getElementById("searchClear");
const searchCount = document.getElementById("searchCount");

let toolsCache   = [];
let editContext  = { toolId: null, field: null };
let manageTarget = null;      // outil en cours de gestion
let manageUsages = [];        // usages chargés pour la modale manage

/* ── Init ──────────────────────────────────────────────────── */
document.addEventListener("DOMContentLoaded", () => {
  loadTools();

  // Init file picker création
  if (newToolPicker) initFilePicker(newToolPicker);

  // S'assurer que le panneau file_path de la modale est caché par défaut
  const _fpField = document.getElementById("editFilePathField");
  if (_fpField) _fpField.style.display = "none";

  // Toggle section créer
  document.getElementById("create-toggle-btn")?.addEventListener("click", () => {
    document.getElementById("createSection")?.classList.add("expanded");
    setTimeout(() => newToolName?.focus(), 350);
  });
  document.getElementById("create-collapse-btn")?.addEventListener("click", () => {
    document.getElementById("createSection")?.classList.remove("expanded");
  });

  createToolBtn.addEventListener("click", createTool);
  newToolName.addEventListener("keydown", e => { if (e.key === "Enter") createTool(); });

  // Usages modal
  closeUsageModal?.addEventListener("click",  () => toggleModal(usageModal, false));
  closeUsageModal2?.addEventListener("click", () => toggleModal(usageModal, false));

  // Manage modal close
  closeManageModal?.addEventListener("click", () => toggleModal(manageModal, false));

  // Édition
  cancelEditBtn?.addEventListener("click",  () => _closeEditModal());
  cancelEditBtn2?.addEventListener("click", () => _closeEditModal());
  saveEditBtn.addEventListener("click", saveEdit);
  editInput.addEventListener("keydown", e => { if (e.key === "Enter") saveEdit(); });

  // Recherche
  toolSearch?.addEventListener("input", onSearch);
  searchClear?.addEventListener("click", () => {
    toolSearch.value = "";
    onSearch();
    toolSearch.focus();
  });

  // Esc
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      if (editModal && !editModal.classList.contains("hidden")) _closeEditModal();
      [usageModal, manageModal].forEach(m => {
        if (m && !m.classList.contains("hidden")) toggleModal(m, false);
      });
    }
  });
});

/* ── Toast ─────────────────────────────────────────────────── */
function showToast(msg, type = "ok") {
  toast.textContent = msg;
  toast.className   = `toast show ${type}`;
  setTimeout(() => (toast.className = "toast"), 2600);
}

/* ── Recherche ─────────────────────────────────────────────── */
function onSearch() {
  const q = (toolSearch.value || "").trim().toLowerCase();
  const cards = [...document.querySelectorAll(".tool-card")];
  let visible = 0;

  cards.forEach(card => {
    const name = (card.dataset.name || "").toLowerCase();
    const desc = (card.dataset.desc || "").toLowerCase();
    const show = !q || name.includes(q) || desc.includes(q);
    card.style.display = show ? "" : "none";
    if (show) visible++;
  });

  if (searchClear) searchClear.classList.toggle("hidden", !q);

  if (searchCount) {
    if (q && cards.length) {
      searchCount.textContent = `${visible} / ${cards.length} tool${cards.length !== 1 ? "s" : ""}`;
      searchCount.classList.remove("hidden");
    } else {
      searchCount.classList.add("hidden");
    }
  }
}

/* ── Chargement ──────────────────────────────────────────────  */
async function loadTools() {
  toolsContainer.innerHTML = `
    <div class="tools-loading">
      <i class="fa-solid fa-spinner fa-spin"></i>
      <p>${GO_T("js_load")}</p>
    </div>`;
  try {
    const res = await fetch("/gestion_outils/api/tools");
    if (!res.ok) throw new Error();
    toolsCache = await res.json();
    renderTools();
  } catch {
    toolsContainer.innerHTML = `
      <div class="tools-error">
        <i class="fa-solid fa-triangle-exclamation"></i>
        <p>${GO_T("js_load_err")}</p>
      </div>`;
  }
}

/* ── Rendu cartes ────────────────────────────────────────────  */
function renderTools() {
  if (toolsCount) {
    toolsCount.innerHTML = `<span class="stat-val">${toolsCache.length}</span><span class="stat-lbl">${GO_N("js_n", toolsCache.length)}</span>`;
  }

  if (!toolsCache.length) {
    toolsContainer.innerHTML = `
      <div class="tools-empty">
        <i class="fa-solid fa-box-open"></i>
        <p>${GO_T("js_vide")}</p>
      </div>`;
    return;
  }

  toolsContainer.innerHTML = "";

  const peutGerer = window.GO_PEUT_GERER !== false;
  toolsCache.forEach(tool => {
    const card  = document.createElement("div");
    card.className   = "tool-card";
    card.dataset.id  = tool.id;
    card.dataset.name = (tool.name || "").toLowerCase();
    card.dataset.desc = (tool.description || "").toLowerCase();

    const count    = tool.usages.length;
    // Combien de CARTOS cet outil sert-il ? C'est le chiffre qui dit si un
    // renommage ou une suppression portera au-dela de celle qu'on regarde.
    const cartos   = new Set(tool.usages.map(u => String(u.entity_id || "0"))).size;
    const desc     = (tool.description || "").trim();
    const filePath = (tool.file_path || "").trim();
    const fileName = (tool.file_name || "").trim() || filePath;

    const fileLink = filePath
      ? `<a class="tool-card__file-link" href="/utils/serve-file?path=${encodeURIComponent(filePath)}" target="_blank" title="${escapeHTML(GO_T("js_ouvrir") + " : " + fileName)}">
           <i class="fa-solid fa-paperclip"></i><span class="tool-card__file-name">${escapeHTML(fileName)}</span>
         </a>`
      : "";

    card.innerHTML = `
      <div class="tool-card__header">
        <span class="tool-card__name" title="${escapeHTML(tool.name)}">${escapeHTML(tool.name)}</span>
        ${peutGerer ? `<button class="icon-btn" data-edit="name" title="${GO_T("js_ed_nom")}">
          <i class="fa-solid fa-pencil"></i>
        </button>` : ""}
      </div>

      <div class="tool-card__desc">
        <span class="${desc ? "" : "placeholder"}">${desc ? escapeHTML(desc) : GO_T("js_sans_desc")}</span>
        <button class="icon-btn" data-edit="description" title="${GO_T("js_ed_desc")}">
          <i class="fa-solid fa-pencil"></i>
        </button>
      </div>

      ${filePath ? `<div class="tool-card__file">
        ${fileLink}
        <button class="icon-btn" data-edit="file_path" title="${GO_T("js_ed_fic")}">
          <i class="fa-solid fa-pencil"></i>
        </button>
      </div>` : `<div class="tool-card__file tool-card__file--empty">
        <button class="icon-btn tool-add-file-btn" data-edit="file_path" title="${GO_T("js_joindre")}">
          <i class="fa-solid fa-paperclip"></i> <span style="font-size:.75rem;">${GO_T("js_joindre")}</span>
        </button>
      </div>`}

      <div class="tool-card__meta">
        <button class="badge ${count ? "badge-brown" : "badge-gray"} badge-clickable"
                data-action="see-usage"
                title="${count ? GO_T("js_voir_usages") : GO_T("js_sans_usage")}">
          <i class="fa-solid fa-link" style="font-size:.7rem;"></i>
          ${count} ${GO_N("js_use", count)}
        </button>
        ${cartos ? `<span class="badge badge-gray" title="${escapeHTML(GO_T("js_commun"))}">
          <i class="fa-solid fa-sitemap" style="font-size:.7rem;"></i>
          ${cartos} ${GO_N("js_carto", cartos)}
        </span>` : ""}
      </div>

      <div class="tool-card__actions">
        ${peutGerer ? `<button class="btn btn-danger btn-small" data-action="manage">
          <i class="fa-solid fa-gear"></i> ${GO_T("js_gerer")}
        </button>` : `<span class="tool-card__ro">${GO_T("js_droit_ko")}</span>`}
      </div>
    `;

    toolsContainer.appendChild(card);
  });

  toolsContainer.onclick = onCardClick;

  if (toolSearch?.value.trim()) onSearch();
}

function onCardClick(e) {
  const btn = e.target.closest("button");
  if (!btn) return;

  const card = btn.closest(".tool-card");
  const id   = parseInt(card?.dataset?.id || "0", 10);
  if (!id) return;

  if (btn.dataset.edit) {
    const tool = toolsCache.find(t => t.id === id);
    openEditModal(tool, btn.dataset.edit);
    return;
  }

  const action = btn.dataset.action;
  const tool   = toolsCache.find(t => t.id === id);

  if (action === "see-usage") return openUsage(tool);
  if (action === "manage")    return openManage(tool);
}

/* ── Édition ─────────────────────────────────────────────── */
function _closeEditModal() {
  // Restaurer le champ input texte si caché pour le mode "file_path"
  editInput.closest && editInput.closest(".field") && (editInput.closest(".field").style.display = "");
  const fpField = document.getElementById("editFilePathField");
  if (fpField) fpField.style.display = "none";
  toggleModal(editModal, false);
}

function openEditModal(tool, field) {
  editContext = { toolId: tool.id, field };
  const isName     = field === "name";
  const isFilePath = field === "file_path";
  const label      = isName ? GO_T("js_lbl_nom")
                 : isFilePath ? GO_T("js_lbl_fic") : GO_T("js_lbl_desc");
  const title      = isName ? GO_T("js_ed_nom")
                 : isFilePath ? GO_T("js_ed_fic") : GO_T("js_ed_desc");

  editModalTitle.innerHTML = `<i class="fa-solid fa-pencil"></i> ${title}`;
  editLabel.textContent    = label;
  editInput.value          = (tool[field] || "").trim();
  editInput.placeholder    = "";

  // Le file picker s'affiche pour name / description
  // Pour file_path uniquement, l'input texte est masqué et seul le picker est visible
  const fpField  = document.getElementById("editFilePathField");
  const fpPicker = document.getElementById("editToolPicker");

  if (fpField && fpPicker) {
    if (isFilePath) {
      // Mode "modifier le fichier" : cacher le champ texte, montrer seulement le picker
      fpField.style.display = "block";
      editInput.closest(".field").style.display = "none";
      initFilePicker(fpPicker);
      fpSetPath(fpPicker, tool.file_path || "");
    } else {
      // Mode name/description : montrer aussi le picker pour le fichier
      editInput.closest(".field").style.display = "";
      fpField.style.display = "block";
      initFilePicker(fpPicker);
      fpSetPath(fpPicker, tool.file_path || "");
    }
  }

  toggleModal(editModal, true);
  setTimeout(() => { if (!isFilePath) editInput.focus(); }, 50);
}

async function saveEdit() {
  const { toolId, field } = editContext;
  if (!toolId || !field) return toggleModal(editModal, false);

  const isFilePath = field === "file_path";
  const newVal = isFilePath ? "" : editInput.value.trim();
  if (field === "name" && !newVal) return showToast(GO_T("js_nom_vide"), "warn");

  // Build payload
  const payload = {};
  if (!isFilePath) payload[field] = newVal;

  // Toujours inclure file_path depuis le picker s'il est visible
  const fpField  = document.getElementById("editFilePathField");
  const fpPicker = document.getElementById("editToolPicker");
  if (fpField && fpField.style.display !== "none" && fpPicker) {
    payload.file_path = fpGetPath(fpPicker) || null;
  }

  const ok = await updateToolPayload(toolId, payload);
  if (ok) {
    const tool = toolsCache.find(t => t.id === toolId);
    if (tool) {
      if (!isFilePath) tool[field] = newVal;
      if ("file_path" in payload) tool.file_path = payload.file_path || "";
    }
    _closeEditModal();
    renderTools();
  }
}

async function updateToolPayload(id, payload) {
  try {
    const res  = await fetch(`/gestion_outils/api/tools/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) { showToast(data.error || GO_T("js_maj_ko"), "error"); return false; }
    // Sync file_path from server response if available
    const tool = toolsCache.find(t => t.id === id);
    if (tool && data.file_path !== undefined) tool.file_path = data.file_path || "";
    showToast(GO_T("js_maj_ok"));
    return true;
  } catch {
    showToast(GO_T("js_reseau"), "error");
    return false;
  }
}

/* ── Création ────────────────────────────────────────────── */
async function createTool() {
  const name     = newToolName.value.trim();
  const desc     = newToolDesc.value.trim();
  const filePath = newToolPicker ? fpGetPath(newToolPicker) : "";
  if (!name) { showToast(GO_T("js_nom_requis"), "warn"); newToolName.focus(); return; }

  createToolBtn.disabled  = true;
  createToolBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Adding…';
  try {
    const res  = await fetch("/gestion_outils/api/tools", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, description: desc, file_path: filePath || null }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.error || GO_T("js_crea_ko"), "error"); return; }
    newToolName.value = "";
    newToolDesc.value = "";
    if (newToolPicker) fpReset(newToolPicker);
    document.getElementById("createSection")?.classList.remove("expanded");
    showToast(`Tool « ${name} » added.`);
    await loadTools();
  } catch {
    showToast(GO_T("js_reseau"), "error");
  } finally {
    createToolBtn.disabled  = false;
    createToolBtn.innerHTML = '<i class="fa-solid fa-plus"></i> Add';
  }
}

/* ── Création d'outil dans la modale ────────────────────── */
async function createToolInModal() {
  const nameInput = document.getElementById("modalNewToolName");
  const descInput = document.getElementById("modalNewToolDesc");
  const btn       = document.getElementById("modalCreateToolBtn");
  const name = (nameInput?.value || "").trim();
  const desc = (descInput?.value || "").trim();
  if (!name) { showToast(GO_T("js_nom_requis"), "warn"); nameInput?.focus(); return; }

  if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>'; }
  try {
    const res  = await fetch("/gestion_outils/api/tools", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, description: desc }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.error || GO_T("js_crea_ko"), "error"); return; }

    const newTool = { id: data.id ?? data.tool_id, name, description: desc, usages: [] };
    if (newTool.id) toolsCache.push(newTool);

    // Add to replacement select if visible
    const sel = document.getElementById("replacementSelectNew");
    if (sel && newTool.id) {
      const opt = document.createElement("option");
      opt.value = newTool.id;
      opt.textContent = name;   // textContent n'interprète pas : échapper doublerait
      sel.appendChild(opt);
    }

    if (nameInput) nameInput.value = "";
    if (descInput) descInput.value = "";
    showToast(`Tool « ${name} » created.`);
  } catch {
    showToast(GO_T("js_reseau"), "error");
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = '<i class="fa-solid fa-plus"></i> Create'; }
  }
}

/* ── Modal USAGES (vue seule) ────────────────────────────── */
function openUsage(tool) {
  usageModalTitle.innerHTML = `<i class="fa-solid fa-eye"></i> Usages of « ${escapeHTML(tool.name)} »`;
  usageModalBody.innerHTML  = `<div class="loading-soft"><i class="fa-solid fa-spinner fa-spin"></i> ${GO_T("js_load")}</div>`;
  toggleModal(usageModal, true);

  fetch(`/gestion_outils/api/tools/${tool.id}/usages`)
    .then(r => r.json())
    .then(data => {
      const usages = data.usages || [];
      if (!usages.length) {
        usageModalBody.innerHTML = `<div class="empty-soft">${GO_T("js_aucun_usage")}</div>`;
      } else {
        usageModalBody.innerHTML = `<ul class="usage-ul">${
          usages.map(u => `<li>${usageCarto(u)}<strong>${escapeHTML(u.activity_name)}</strong> → ${escapeHTML(u.task_name)}</li>`).join("")
        }</ul>`;
      }
    })
    .catch(() => {
      usageModalBody.innerHTML = `<div class="error-soft">${GO_T("js_charge_ko")}</div>`;
    });
}

/* ── Modal MANAGE ─────────────────────────────────────────── */
async function openManage(tool) {
  manageTarget = tool;
  manageModalTitle.innerHTML = `<i class="fa-solid fa-screwdriver-wrench"></i> Manage « ${escapeHTML(tool.name)} »`;

  manageModalBody.innerHTML   = `<div class="loading-soft"><i class="fa-solid fa-spinner fa-spin"></i> ${GO_T("js_load_usages")}</div>`;
  manageModalFooter.innerHTML = `<button class="btn btn-ghost" id="cancelManageBtn0">Cancel</button>`;
  document.getElementById("cancelManageBtn0")?.addEventListener("click", () => toggleModal(manageModal, false));
  toggleModal(manageModal, true);

  try {
    const res    = await fetch(`/gestion_outils/api/tools/${tool.id}/usages`);
    const data   = await res.json();
    manageUsages = data.usages || [];
    renderManageStep1();
  } catch {
    manageModalBody.innerHTML = `<div class="error-soft">${GO_T("js_usages_ko")}</div>`;
  }
}

/* ── Step 1 : Nouvelle UX ────────────────────────────────── */
function renderManageStep1() {
  const tool     = manageTarget;
  const usages   = manageUsages;
  const noUsages = usages.length === 0;

  const allOpts = toolsCache
    .filter(t => t.id !== tool.id)
    .map(t => `<option value="${t.id}">${escapeHTML(t.name)}</option>`)
    .join("");

  // Section usages
  let usageSection = "";
  if (noUsages) {
    usageSection = `<div class="chk-no-usage">
      <i class="fa-solid fa-circle-check"></i>
      ${GO_T("js_sans_usage_long")}
    </div>`;
  } else {
    const items = usages.map(u => `
      <label class="usage-item" data-task-id="${u.task_id}">
        <input type="checkbox" class="task-check" value="${u.task_id}">
        <span class="usage-item__icon"><i class="fa-regular fa-circle"></i></span>
        <span class="usage-item__text">
          ${usageCarto(u)}
          <strong>${escapeHTML(u.activity_name)}</strong>
          <span class="usage-item__sep">›</span>
          ${escapeHTML(u.task_name)}
        </span>
      </label>`).join("");

    usageSection = `
      <div class="usage-select-bar">
        <label class="usage-select-all">
          <input type="checkbox" id="selectAllTasks">
          <span>${GO_T("js_tout")}</span>
        </label>
        <span id="usageSelCount" class="usage-sel-count">0 selected</span>
      </div>
      <div class="usage-items-list">${items}</div>`;
  }

  // Section remplacement
  const replaceSection = noUsages ? "" : `
    <div class="manage-section">
      <div class="modal-divider"></div>
      <div class="modal-section-title">
        <i class="fa-solid fa-arrows-rotate"></i> Replace with
        <span class="modal-section-hint">${GO_T("js_rempl_aide")}</span>
      </div>
      <div class="replace-select-wrap">
        <i class="fa-solid fa-screwdriver-wrench replace-sel-icon"></i>
        <select id="replacementSelectNew" class="replace-select">
          <option value="">— Choose replacement tool —</option>
          ${allOpts}
        </select>
      </div>
      <div id="replace-preview" class="replace-preview hidden"></div>
    </div>`;

  // Section créer outil
  const createSection = `
    <div class="manage-section">
      <div class="modal-divider"></div>
      <div class="modal-section-title">
        <i class="fa-solid fa-plus-circle"></i> Create a new tool
      </div>
      <div class="modal-create-inline">
        <div class="modal-create-row">
          <div class="search-style-wrap">
            <i class="fa-solid fa-tag search-style-icon"></i>
            <input type="text" id="modalNewToolName" class="search-style-input" placeholder="${GO_T("js_ph_nom")}" />
          </div>
          <div class="search-style-wrap">
            <i class="fa-solid fa-align-left search-style-icon"></i>
            <input type="text" id="modalNewToolDesc" class="search-style-input" placeholder="${GO_T("js_ph_desc")}" />
          </div>
          <button class="btn btn-brown btn-small" id="modalCreateToolBtn">
            <i class="fa-solid fa-plus"></i> Create
          </button>
        </div>
      </div>
    </div>`;

  manageModalBody.innerHTML = `
    <div class="manage-section">
      <div class="modal-section-title">
        <i class="fa-solid fa-list-check"></i> ${GO_N("js_use", usages.length)} (${usages.length})
        ${noUsages ? "" : `<span class="modal-section-hint">${GO_T("js_cocher")}</span>`}
      </div>
      ${usageSection}
    </div>

    ${replaceSection}

    <div class="manage-section">
      ${!noUsages ? '<div class="modal-divider"></div>' : ""}
      <div class="modal-section-title modal-section-title--danger">
        <i class="fa-solid fa-trash"></i>
        ${noUsages ? GO_T("js_suppr_titre") : GO_T("js_danger")}
      </div>
      <p class="modal-hint">
        ${noUsages
          ? GO_T("js_suppr_d1")
          : GO_T("js_suppr_d2")}
      </p>
    </div>

    ${createSection}
  `;

  // Footer
  manageModalFooter.innerHTML = `
    <button class="btn btn-ghost" id="cancelManageBtn"><i class="fa-solid fa-xmark"></i> Cancel</button>
    ${noUsages ? "" : `<button class="btn btn-brown btn-small" id="previewReplaceBtn" disabled><i class="fa-solid fa-arrows-rotate"></i> Replace</button>`}
    <button class="btn btn-danger btn-small" id="deleteSelBtn" ${noUsages ? "" : "disabled"}>
      <i class="fa-solid fa-trash"></i> ${noUsages ? GO_T("js_suppr") : GO_T("js_suppr_sel")}
    </button>
  `;

  // Listeners footer
  document.getElementById("cancelManageBtn")?.addEventListener("click", () => toggleModal(manageModal, false));
  document.getElementById("previewReplaceBtn")?.addEventListener("click", showReplaceConfirmation);
  document.getElementById("deleteSelBtn")?.addEventListener("click", () => doDeleteSelection(noUsages));

  // Listener select remplacement
  const replaceSel = document.getElementById("replacementSelectNew");
  replaceSel?.addEventListener("change", () => {
    updateReplacePreview();
    updateActionButtons();
  });

  // Bouton créer dans la modale
  document.getElementById("modalCreateToolBtn")?.addEventListener("click", createToolInModal);
  document.getElementById("modalNewToolName")?.addEventListener("keydown", e => {
    if (e.key === "Enter") createToolInModal();
  });

  // Checkboxes usages — DÉCOCHÉES par défaut
  const selectAll = document.getElementById("selectAllTasks");
  if (selectAll) {
    selectAll.addEventListener("change", () => {
      document.querySelectorAll(".task-check").forEach(cb => {
        cb.checked = selectAll.checked;
        _updateUsageItemVisual(cb);
      });
      updateUsageSelCount();
      updateActionButtons();
    });
    document.querySelectorAll(".task-check").forEach(cb => {
      cb.addEventListener("change", () => {
        _updateUsageItemVisual(cb);
        syncSelectAll();
        updateUsageSelCount();
        updateActionButtons();
      });
    });
  }
}

/* ── Visuel item usage (coché = sélectionné pour action) ── */
function _updateUsageItemVisual(cb) {
  const label = cb.closest(".usage-item");
  if (!label) return;
  const icon = label.querySelector(".usage-item__icon i");
  label.classList.toggle("usage-item--selected", cb.checked);
  if (icon) {
    icon.className = cb.checked
      ? "fa-solid fa-circle-check"
      : "fa-regular fa-circle";
  }
}

function updateUsageSelCount() {
  const checked = document.querySelectorAll(".task-check:checked").length;
  const total   = document.querySelectorAll(".task-check").length;
  const el      = document.getElementById("usageSelCount");
  if (el) el.textContent = `${checked} / ${total} selected`;
}

function updateActionButtons() {
  const checked   = document.querySelectorAll(".task-check:checked").length;
  const replaceId = document.getElementById("replacementSelectNew")?.value;

  const replaceBtn = document.getElementById("previewReplaceBtn");
  if (replaceBtn) replaceBtn.disabled = !(checked > 0 && replaceId);

  const deleteBtn = document.getElementById("deleteSelBtn");
  if (deleteBtn) deleteBtn.disabled = checked === 0;
}

function updateReplacePreview() {
  const replaceId = parseInt(document.getElementById("replacementSelectNew")?.value || "0");
  const preview   = document.getElementById("replace-preview");
  if (!preview) return;

  if (replaceId) {
    const dst = toolsCache.find(t => t.id === replaceId);
    preview.innerHTML = `
      <i class="fa-solid fa-right-long"></i>
      <span class="preview-src">${escapeHTML(manageTarget.name)}</span>
      <i class="fa-solid fa-arrow-right"></i>
      <span class="preview-dst">${escapeHTML(dst?.name || "?")}</span>
    `;
    preview.classList.remove("hidden");
  } else {
    preview.classList.add("hidden");
  }
}

function syncSelectAll() {
  const all     = document.querySelectorAll(".task-check");
  const checked = document.querySelectorAll(".task-check:checked");
  const sa      = document.getElementById("selectAllTasks");
  if (!sa) return;
  sa.checked       = all.length > 0 && all.length === checked.length;
  sa.indeterminate = checked.length > 0 && checked.length < all.length;
}

/* Retourne les task_ids COCHÉS (sélectionnés pour action) */
function getTargetTaskIds() {
  return Array.from(document.querySelectorAll(".task-check:checked"))
    .map(cb => parseInt(cb.value, 10));
}

/* ── Step 2 : Confirmation remplacement ─────────────────── */
function showReplaceConfirmation() {
  const replacementId = parseInt(document.getElementById("replacementSelectNew")?.value || "0", 10);
  if (!replacementId) return showToast(GO_T("js_rempl_requis"), "warn");

  const targetIds = getTargetTaskIds();
  if (targetIds.length === 0) return showToast(GO_T("js_rempl_cocher"), "warn");

  const replacementTool = toolsCache.find(t => t.id === replacementId);
  const selectedUsages  = manageUsages.filter(u => targetIds.includes(u.task_id));

  const usageList = selectedUsages.map(u =>
    `<li>${usageCarto(u)}<strong>${escapeHTML(u.activity_name)}</strong> → ${escapeHTML(u.task_name)}</li>`
  ).join("");

  const isAll = targetIds.length === manageUsages.length;

  manageModalBody.innerHTML = `
    <div class="confirm-warning">
      <i class="fa-solid fa-triangle-exclamation"></i>
      <div>
        <p>Tool <strong>${escapeHTML(replacementTool.name)}</strong> will replace
        <strong>${escapeHTML(manageTarget.name)}</strong> for the following usages:</p>
      </div>
    </div>

    <ul class="usage-ul">${usageList}</ul>

    <p class="modal-hint">
      ${isAll
        ? `All usages (${selectedUsages.length}) will be replaced.`
        : `${selectedUsages.length} usage(s) out of ${manageUsages.length} will be replaced. The others will remain unchanged.`}
    </p>
  `;

  manageModalFooter.innerHTML = `
    <button class="btn btn-ghost" id="backStep1Btn"><i class="fa-solid fa-arrow-left"></i> Back</button>
    <button class="btn btn-brown" id="confirmReplaceBtn">
      <i class="fa-solid fa-check"></i> Confirm replacement
    </button>
  `;

  document.getElementById("backStep1Btn")?.addEventListener("click", renderManageStep1);
  document.getElementById("confirmReplaceBtn")?.addEventListener("click",
    () => doReplace(manageTarget.id, replacementId, targetIds));
}

/* ── Exécution remplacement ──────────────────────────────── */
async function doReplace(srcId, dstId, taskIds) {
  const btn = document.getElementById("confirmReplaceBtn");
  if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Processing…'; }

  try {
    const res  = await fetch(`/gestion_outils/api/tools/${srcId}/replace`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ replacement_id: dstId, task_ids: taskIds }),
    });
    const data = await res.json();
    if (!res.ok) { showToast(data.error || GO_T("js_rempl_ko"), "error"); return; }
    showToast(`Replacement done (${data.replaced_count || taskIds.length} usage(s)).`);
    toggleModal(manageModal, false);
    await loadTools();
  } catch {
    showToast(GO_T("js_reseau"), "error");
  }
}

/* ── Exécution suppression/détachement ───────────────────── */
async function doDeleteSelection(noUsages) {
  const tool = manageTarget;

  if (noUsages) {
    await doFullDelete(tool);
    return;
  }

  const targetIds = getTargetTaskIds();
  if (targetIds.length === 0) return showToast(GO_T("js_detach_cocher"), "warn");

  const isAll = targetIds.length === manageUsages.length;

  try {
    if (isAll) {
      await doFullDelete(tool);
    } else {
      const res  = await fetch(`/gestion_outils/api/tools/${tool.id}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_ids: targetIds }),
      });
      const data = await res.json();
      if (!res.ok) { showToast(data.error || GO_T("js_ko"), "error"); return; }
      if (data.deleted) {
        showToast(`Tool « ${tool.name} » detached and deleted.`);
      } else {
        showToast(`Detached from ${targetIds.length} task(s). ${data.remaining} usage(s) remaining.`);
      }
      toggleModal(manageModal, false);
      await loadTools();
    }
  } catch {
    showToast(GO_T("js_reseau"), "error");
  }
}

async function doFullDelete(tool) {
  try {
    const res  = await fetch(`/gestion_outils/api/tools/${tool.id}?force_detach=true`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) { showToast(data.error || GO_T("js_suppr_ko"), "error"); return; }
    showToast(`Tool « ${tool.name} » deleted.`);
    toggleModal(manageModal, false);
    await loadTools();
  } catch {
    showToast(GO_T("js_reseau"), "error");
  }
}

/* ── Utils ───────────────────────────────────────────────── */
function toggleModal(modal, show = true) {
  if (!modal) return;
  if (show) {
    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
  } else {
    modal.classList.add("hidden");
    modal.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "";
  }
}

function escapeHTML(s) {
  return (s ?? "").toString().replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}
