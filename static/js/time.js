// Code/static/js/time.js
(() => {
  // Libelles injectes par le gabarit : sans eux (page servie hors
  // time_dashboard) on retombe sur le francais plutot que sur 'undefined'.
  const L = window.TIME_I18N || {};
  const tl = (cle, defaut) => L[cle] || defaut;
  const $ = (s, c=document) => c.querySelector(s);
  const $$ = (s, c=document) => Array.from(c.querySelectorAll(s));
  const v = (sel) => $(sel)?.value;
  const n = (sel) => parseFloat(v(sel) || "0");
  /* ⚠️ Une PROMESSE, pas un booléen : `window.confirm` sortait de
     l'application (fenêtre du navigateur, styles du système) et affichait un
     texte en dur que rien ne traduisait. Tous les appelants sont `async`. */
  const confirmDel = (cle, defaut) => window.optiqConfirm(
    tl(cle, defaut),
    { title: tl('del_title', 'Supprimer ?'),
      ok: tl('del_ok', 'Supprimer'),
      cancel: tl('del_cancel', 'Annuler'),
      danger: true });

  let currentActivityEditId = null;
  /* Ce qu'on est en train de modifier : {type, id, nom}. Nul = on crée.
     ⚠️ Sans ce repère, « Enregistrer » crée une analyse de plus au lieu de
     remplacer celle qu'on vient d'ouvrir — et rien à l'écran ne le dit. */
  let edition = null;
  let calendarParams = {hours_per_day:7, days_per_week:5, weeks_per_year:47};

  /* ─────────────────── Les trois ecrans de la page ───────────────────
     Quatre onglets cote a cote, c'etaient quatre modeles mentaux sans rien
     qui les relie : on arrive (accueil), on choisit (choix), on saisit
     (travail) — une seule analyse a l'ecran a la fois. */
  const ANALYSES = {
    projet:    { ic: 'fa-diagram-project',      cle: 'tab_project'  },
    activite:  { ic: 'fa-bolt',                 cle: 'tab_activity' },
    role:      { ic: 'fa-user-tie',             cle: 'tab_role'     },
    faiblesse: { ic: 'fa-triangle-exclamation', cle: 'tab_weakness' }
  };

  function ouvrirEcran(nom){
    $$('.tm-ecran').forEach(e => e.classList.toggle('is-actif', e.id === 'tm-' + nom));
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  async function ouvrirAccueil(){
    ouvrirEcran('accueil');
    // On revient de la saisie : tout ce que l'accueil montre a pu bouger.
    await chargerTableauDeBord();
  }

  /* Le champ qui PORTE le nom, par type. L'analyse d'activité n'en a pas :
     son identité, c'est l'activité choisie — le bouton du repère n'aurait
     nulle part où mener, il est alors éteint. */
  const CHAMP_NOM = { projet: '#project-name', role: '#role-name',
                      faiblesse: '#fw-k' };

  function majBandeauEdition(){
    const b = $('#tm-mod');
    if (!b) return;
    b.classList.toggle('hidden', !edition);
    if (!edition) return;
    updateKpi('tm-mod-nom', edition.nom || tl('tm_mod', ''));
    const bouton = $('#tm-mod-nom');
    if (bouton) bouton.disabled = !CHAMP_NOM[edition.type];
  }

  function sortirEdition(){
    edition = null;
    currentActivityEditId = null;
    $('#act-editing')?.classList.add('hidden');
    majBandeauEdition();
  }

  async function ouvrirPourModifier(type, id, nom){
    edition = { type: type, id: id, nom: nom || '' };
    ouvrirAnalyse(type);
    let ok = false;
    if (type === 'projet')    ok = await chargerProjet(id);
    if (type === 'activite')  ok = await chargerActivite(id);
    if (type === 'role')      ok = await chargerRole(id);
    if (type === 'faiblesse') ok = await chargerFaiblesse(id);
    if (!ok) { sortirEdition(); return; }
    majBandeauEdition();
  }

  function ouvrirAnalyse(type, activityId){
    const a = ANALYSES[type];
    if (!a) return;
    // Arriver depuis « ce qui n'est pas chiffre » : l'activite est DEJA
    // choisie. Sans cela on tombait sur une liste deroulante qui porte tout,
    // y compris ce qui est deja mesure — et rien ne disait laquelle ouvrir.
    if (type === 'activite' && activityId) {
      const sel = $('#act-activity');
      if (sel) {
        sel.value = String(activityId);
        currentActivityEditId = null;
        $('#act-editing')?.classList.add('hidden');
        // On repart d'une saisie vierge : la duree de la fiche doit pouvoir
        // se poser, et `intact()` refuse d'ecraser un champ deja touche.
        const c = $('#act-duration');
        if (c) delete c.dataset.saisi;
        refreshActivityDefaults();
      }
    }
    $$('.subtab-panel').forEach(p => p.classList.remove('active'));
    $('#subtab-' + type)?.classList.add('active');
    $$('.tm-res-bloc').forEach(b => b.classList.toggle('is-actif', b.dataset.pour === type));
    const titre = $('#tm-barre-titre');
    if (titre) titre.textContent = tl(a.cle, type);
    // La bande dit AUSSI à quoi sert l'analyse : « Activité » tout seul ne
    // distingue pas un écran de saisie d'un titre de page.
    const sous = $('#tm-barre-sub');
    if (sous) sous.textContent = tl('sub_' + type, '');
    const ic = $('#tm-barre-ic');
    if (ic) ic.innerHTML = '<i class="fa-solid ' + a.ic + '"></i>';
    const ecran = $('#tm-travail');
    if (ecran) ecran.dataset.analyse = type;
    // On n'hérite pas d'une modification commencée sur une AUTRE analyse.
    if (edition && edition.type !== type) sortirEdition();
    majBandeauEdition();
    ouvrirEcran('travail');
    // Le panneau de droite ne doit jamais s'ouvrir sur un chiffre perime.
    if (type === 'projet')    recalcProjectTotals();
    if (type === 'activite')  majResultatActivite();
    if (type === 'role')      recalcRoleTotals();
    if (type === 'faiblesse') { refreshWeaknessDefaults().then(() => calculFaiblesse()); }
  }

  /* ══ CRÉER, c'est partir d'un formulaire VIDE ════════════════════════
     `viderSaisie` existait, et seule la croix du bandeau de modification
     l'appelait : les trois portes qui CRÉENT se contentaient de quitter
     l'édition. On rouvrait donc « Rôle » sur le nom et les durées de
     l'analyse qu'on venait de relire — et « Enregistrer » créait une
     seconde analyse qui en était la copie.

     ⚠️ Dans cet ORDRE, et pas l'inverse : `ouvrirAnalyse` pose l'activité
     choisie (le chemin « à chiffrer ») et la liste déroulante du rôle, que
     `viderSaisie` lit ensuite pour recharger les lignes.
     ⚠️ Et SURTOUT pas dans `ouvrirAnalyse` : `ouvrirPourModifier` l'appelle
     aussi, et `viderSaisie('role')` lance un `loadRoleActivities` ASYNCHRONE
     dont les lignes atterriraient après celles que `chargerRole` vient de
     poser — l'analyse rouverte s'afficherait en double. */
  function ouvrirNeuve(type, activityId) {
    sortirEdition();
    ouvrirAnalyse(type, activityId);
    viderSaisie(type);
  }

  $('#tm-btn-nouvelle')?.addEventListener('click', () => ouvrirEcran('choix'));
  $$('.tm-retour').forEach(b => b.addEventListener('click', () => ouvrirAccueil()));
  /* ⚠️ Les portes, pas `[data-analyse]` tout court : `#tm-travail` porte cet
     attribut (c'est lui qui teinte l'icone de la barre), on lui poserait un
     ecouteur qui le rouvrirait sur lui-meme. */
  $$('.tm-porte').forEach(
    b => b.addEventListener('click', () => ouvrirNeuve(b.dataset.analyse)));
  /* ⚠️ Le rail de l'accueil MONTRE ce qui est enregistre ; il ouvrait un
     formulaire vierge — ce que fait deja « + Nouvelle analyse », a dix
     centimetres au-dessus. Et chaque tuile porte le NOMBRE d'analyses de son
     type : annoncer « 3 » puis ouvrir une page blanche est un mensonge. On
     vient le plus souvent ici pour RELIRE. */
  $$('.tm-rail-t').forEach(
    b => b.addEventListener('click', () => montrerGroupe(b.dataset.analyse)));
  /* L'état vide d'une carte, lui, CRÉE : il n'y a rien à relire. Câblé par
     son id et non par `.tm-porte`, dont il n'a ni la place ni l'habillage. */
  $('#tm-role-vide .tm-vide-b')?.addEventListener('click',
    () => ouvrirNeuve('role'));
  /* ⚠️ Le repère MÈNE au champ, il ne porte pas une seconde saisie : le nom
     n'a qu'une source. C'est là que l'utilisateur vient le chercher — un
     crayon et un nom — et il n'y trouvait qu'une croix qui QUITTE. */
  $('#tm-mod-nom')?.addEventListener('click', () => {
    const sel = edition && CHAMP_NOM[edition.type];
    const champ = sel ? $(sel) : null;
    if (!champ) return;
    champ.focus({ preventScroll: true });
    champ.scrollIntoView({ block: 'center', behavior: 'smooth' });
    if (champ.select) champ.select();
  });
  $('#tm-mod-sortir')?.addEventListener('click', () => {
    // Quitter la modification remet l'écran à neuf : garder la saisie
    // laisserait croire qu'elle est encore rattachée à l'analyse ouverte.
    const type = edition && edition.type;
    sortirEdition();
    if (type) viderSaisie(type);
  });
  // ---------- Utils ----------
  function toMinutes(qty, unit){
    const k={minutes:1, heures:60, jours:1440};
    return (parseFloat(qty||0)*(k[(unit||'minutes').toLowerCase()]||1));
  }
  /* ⚠️ SOUS UNE HEURE, ON ÉCRIT DES MINUTES. « 0.0h » pour une attente
     d'une minute est un MENSONGE, et deux livraisons distinctes — 30 min et
     31 min — s'affichaient à l'identique « 0.5h » pendant que le schéma
     dessinait bien l'écart : quatre signaux qui se contredisaient. La page
     se saisit en minutes, elle peut les écrire.
     ⚠️ On arrondit AVANT de choisir l'unité : sans cela 59,6 min sortirait
     « 60 min » juste à côté d'un « 1.0h » qui vaut la même chose.
     ⚠️ Espace INSÉCABLE : un nombre ne se sépare pas de son unité en fin de
     ligne. « min » s'écrit pareil dans les deux langues — rien à traduire. */
  const NBSP = String.fromCharCode(160);
  function fmtH(min){
    if(min===null||min===undefined||isNaN(min)) return '—';
    const m = Math.round(min);
    if (Math.abs(m) < 60) return m + NBSP + 'min';
    const h=min/60;
    return (Math.round(h*10)/10).toFixed(1)+'h';
  }
  const echap = (x) => String(x == null ? '' : x)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

  /* ⚠️ La MEME regle que `annuel_minutes` cote serveur. Elle etait deja
     reecrite ici (dans recalcRoleTotals) ; le tableau de bord en aurait fait
     une troisieme. Un seul endroit, et un test confronte les deux. */
  function annuelMinutes(parPeriode, rec){
    const dpw = calendarParams.days_per_week || 5;
    const wpy = calendarParams.weeks_per_year || 47;
    const r = String(rec || '').toLowerCase();
    const q = parseFloat(parPeriode || 0);
    if (r.startsWith('jour'))  return q * dpw * wpy;
    if (r.startsWith('hebdo')) return q * wpy;
    if (r.startsWith('mens'))  return q * 12;
    if (r.startsWith('trimestr')) return q * 4;
    return q;
  }

  function nombre(x){
    const lang = L.lang === 'en' ? 'en-GB' : 'fr-FR';
    try { return Number(x).toLocaleString(lang); } catch (_) { return String(x); }
  }

  function unitSelect(){
    const s=document.createElement('select');
    s.className='input';
    s.innerHTML = `<option value="minutes">${tl('minutes', 'minutes')}</option>`
                + `<option value="heures">${tl('hours', 'heures')}</option>`
                + `<option value="jours">${tl('days', 'jours')}</option>`;
    return s;
  }

  async function loadCalendarParams(){
    try{
      const r = await fetch('/temps/api/calendar_params');
      const j = await r.json();
      if (j.ok) calendarParams = {hours_per_day:j.hours_per_day, days_per_week:j.days_per_week, weeks_per_year:j.weeks_per_year};
    }catch(_){}
  }

  // =====================================================
  // ===============  FAIBLESSE (SOUS-ONGLET) ============
  // =====================================================
  const fwGlobal = $('#fw-global');
  const fwTasks = $('#fw-tasks');
  const fwTaskBody = $('#fw-task-rows');
  const fwTaskSum = $('#fw-task-sum');

  function toggleFwMode() {
    const modeEl = $$('input[name="fw-mode"]:checked')[0];
    if (!modeEl) return;
    const mode = modeEl.value;
    if (mode === 'tasks') {
      fwGlobal?.classList.remove('hidden');
      fwTasks?.classList.remove('hidden');
      $('#fw-dur')?.setAttribute('readonly', 'readonly');
    } else {
      fwTasks?.classList.add('hidden');
      $('#fw-dur')?.removeAttribute('readonly');
    }
  }
  $$('input[name="fw-mode"]').forEach(r => r.onchange = toggleFwMode);

  function activitySelectFromTemplate(selectId='#act-activity'){
    const s=document.createElement('select');
    s.className='input';
    const base = $$(selectId+' option');
    s.innerHTML = base.map(o=>`<option value="${o.value}">${o.textContent}</option>`).join('');
    return s;
  }

  async function refreshWeaknessDefaults() {
    const actSel = $('#fw-activity');
    const act = actSel && actSel.value;
    if (!act) return;

    try {
      const r = await fetch(`/temps/api/activity_defaults/${act}`);
      const j = await r.json();

      const durationMin = parseFloat(j.duration_minutes) || 0;
      const delayMin = parseFloat(j.delay_minutes) || 0;

      // ⚠️ Quatrieme site de pre-remplissage, oublie par le correctif des
      // trois autres : taper une duree puis choisir l'activite la remettait
      // a la valeur de la fiche.
      const durInput = $('#fw-dur');
      if (intact(durInput)) {
        durInput.value = durationMin;
        if ($('#fw-dur-unit')) $('#fw-dur-unit').value = 'minutes';
      }
      const delInput = $('#fw-del');
      if (intact(delInput)) {
        delInput.value = delayMin;
        if ($('#fw-del-unit')) $('#fw-del-unit').value = 'minutes';
      }

      if (fwTaskBody) {
        fwTaskBody.innerHTML = (j.tasks||[]).map(t=>{
          const taskDur = parseFloat(t.duration_minutes) || 0;
          const taskDel = parseFloat(t.delay_minutes) || 0;
          return `<tr data-task="${t.id}">
            <td>${echap(t.name)}</td>
            <td><input type="number" class="input t-dur" step="0.1" min="0" value="${taskDur}" /></td>
            <td class="td-unit"></td>
            <td><input type="number" class="input t-del" step="0.1" min="0" value="${taskDel}" /></td>
            <td class="td-dunit"></td>
          </tr>`;
        }).join('');

        $$('#fw-task-rows tr').forEach(tr=>{
          const u1 = unitSelect();
          const tdUnit = tr.querySelector('.td-unit');
          if (tdUnit) { tdUnit.appendChild(u1); u1.value='minutes'; }
          const u2 = unitSelect();
          const tdDunit = tr.querySelector('.td-dunit');
          if (tdDunit) { tdDunit.appendChild(u2); u2.value='minutes'; }
        });
      }

      recalcTaskSum();

    } catch (err) {
      console.error('Faiblesse — chargement des valeurs par defaut :', err);
    }
  }

  function recalcTaskSum() {
    if (!fwTaskBody) return;
    let sum = 0;
    $$('#fw-task-rows tr').forEach(tr=>{
      const durInput = tr.querySelector('.t-dur');
      const unitSel = tr.querySelector('.td-unit select');
      if (durInput && unitSel) {
        const d = parseFloat(durInput.value || '0');
        const u = unitSel.value;
        sum += toMinutes(d, u);
      }
    });
    if (fwTaskSum) fwTaskSum.textContent = fmtH(sum);
    
    // En mode tâches, la durée globale est la somme des tâches
    const modeEl = $$('input[name="fw-mode"]:checked')[0];
    if (modeEl && modeEl.value === 'tasks' && $('#fw-dur')) { 
      $('#fw-dur').value = Math.round(sum); 
      if ($('#fw-dur-unit')) $('#fw-dur-unit').value = 'minutes'; 
    }
  }

  /* ⚠️ Un delai de production INFERIEUR a la duree de travail est impossible :
     on ne produit pas un resultat en moins de temps qu'il n'en demande. Le
     champ se corrige a la SORTIE, pas pendant la frappe — effacer « 120 »
     pour taper « 90 » passerait sinon par un « 1 » impose. Le serveur borne
     de son cote : le masquage n'est pas une regle. */
  function minutesChamp(valeur, unite){ return toMinutes(parseFloat(valeur || '0'), unite); }
  function borneDelaiStandard(){
    const del = $('#fw-del'), dur = $('#fw-dur');
    if (!del || !dur) return;
    const durMin = minutesChamp(dur.value, v('#fw-dur-unit'));
    const delMin = minutesChamp(del.value, v('#fw-del-unit'));
    if (delMin >= durMin) { $('#fw-del-note')?.classList.add('hidden'); return; }
    const k = { minutes: 1, heures: 60, jours: 1440 }[(v('#fw-del-unit') || 'minutes').toLowerCase()] || 1;
    del.value = Math.round((durMin / k) * 10) / 10;
    del.dataset.saisi = '1';
    $('#fw-del-note')?.classList.remove('hidden');
    calculFaiblesse();
  }
  ['#fw-del', '#fw-del-unit', '#fw-dur', '#fw-dur-unit'].forEach(
    sel => $(sel)?.addEventListener('change', borneDelaiStandard));

  /* Les deux saisies d'une même section se comparent : une durée en heures
     à côté d'un délai en minutes se lit de travers, et `borneDelaiStandard`
     ramène alors l'une sur l'autre sans qu'on comprenne pourquoi.
     ⚠️ DANS UN SEUL SENS : la PREMIÈRE règle la seconde. Régler la seconde
     ne touche pas à la première, sinon on ne pourrait plus jamais mettre
     deux unités différentes — les deux s'annuleraient l'une l'autre.
     ⚠️ Poser `.value` en JavaScript ne déclenche AUCUN événement : on émet
     `change` (qui remonte à `#subtab-faiblesse`, d'où part le calcul). */
  [['#fw-dur-unit', '#fw-del-unit'], ['#fw-l-unit', '#fw-m-unit']].forEach(
    ([premier, second]) => {
      const a = $(premier), b = $(second);
      if (!a || !b) return;
      a.addEventListener('change', () => {
        if (b.value === a.value) return;
        b.value = a.value;
        b.dispatchEvent(new Event('change', { bubbles: true }));
      });
    });

  $('#fw-activity')?.addEventListener('change', refreshWeaknessDefaults);
  $('#fw-tasks')?.addEventListener('input', (e)=> {
    if (e.target.classList.contains('t-dur')) recalcTaskSum();
  });
  toggleFwMode();

  /* La probabilite d'apparition, en POURCENTAGE.
     ⚠️ « 1 sur N » demandait de penser a l'envers : pour dire « une fois sur
     cinq » il fallait taper 5, et un cas sur trois ne s'ecrivait pas du tout.
     Le serveur garde `prob_denom` (arrondi) pour les lectures anciennes, mais
     c'est le pourcentage qui fait foi quand il est la. */
  function probaPct(){
    const pct = parseFloat(v('#fw-n'));
    if (!isFinite(pct) || pct <= 0) return 100;
    return Math.min(100, pct);
  }

  function flashFeedback(id, isOk, msg) {
    const el = document.getElementById(id);
    if (!el) { if (!isOk) alert(msg); return; }
    el.textContent = msg;
    el.className = 'time-inline-feedback ' + (isOk ? 'ok' : 'error');
    el.style.display = 'block';
    setTimeout(() => { el.style.display = 'none'; }, 3500);
  }

  function showFwFeedback(isOk, msg) { flashFeedback('fw-feedback', isOk, msg); }

  async function sendWeakness(save=false, discret=false){
    const modeEl = $$('input[name="fw-mode"]:checked')[0];
    if (!modeEl) { if (!discret) showFwFeedback(false, tl('error', 'Erreur')); return; }
    /* ⚠️ Sans activité choisie, il n'y a rien à calculer NI à enregistrer :
       `discret` (le calcul en direct) sort en silence — on ne reproche pas
       un choix qu'on n'a pas encore eu le temps de faire — tandis que
       « Enregistrer » le dit. */
    if (!$('#fw-activity')?.value) {
      // Et le panneau revient à son état vide : un bilan laissé à l'écran
      // décrirait l'analyse précédente, pas celle qu'on commence.
      document.getElementById('fw-results-section')?.classList.add('hidden');
      document.getElementById('fw-results-empty')?.classList.remove('hidden');
      if (!discret && save) showFwFeedback(false, tl('err_sans_activite', ''));
      return;
    }
    const mode = modeEl.value;

    const payload = {
      mode,
      activity_id: parseInt($('#fw-activity')?.value || '0', 10),
      recurrence: $('#fw-rec')?.value || 'journalier',
      frequency: parseInt($('#fw-freq')?.value || '1', 10),
      weakness: $('#fw-k')?.value || '',
      L_work_added: n('#fw-l'), L_unit: v('#fw-l-unit') || 'minutes',
      M_wait_added: n('#fw-m'), M_unit: v('#fw-m-unit') || 'minutes',
      N_prob_pct: probaPct(),
      delay_std: n('#fw-del'), delay_unit: v('#fw-del-unit') || 'minutes',
      periode: periodeLue(),
      save
    };
    if (mode === 'tasks') {
      payload.tasks = $$('#fw-task-rows tr').map(tr => ({
        task_id: parseInt(tr.dataset.task,10),
        duration_std: parseFloat(tr.querySelector('.t-dur')?.value || '0'),
        duration_unit: tr.querySelector('.td-unit select')?.value || 'minutes',
        delay_std: parseFloat(tr.querySelector('.t-del')?.value || '0'),
        delay_unit: tr.querySelector('.td-dunit select')?.value || 'minutes'
      }));
    } else {
      payload.duration_std = n('#fw-dur');
      payload.duration_unit = v('#fw-dur-unit') || 'minutes';
    }

    // ⚠️ Le calcul EN DIRECT (`discret`) ne modifie jamais : il interroge la
    // route de création sans enregistrer. Seul « Enregistrer » met à jour.
    const modif = save && edition && edition.type === 'faiblesse';
    const r = await fetch(modif ? '/temps/api/weakness/' + edition.id : '/temps/api/weakness',
                          {method: modif ? 'PUT' : 'POST',
                           headers:{'Content-Type':'application/json'},
                           body: JSON.stringify(payload)});
    const j = await r.json();
    if (!j.ok) { if (!discret) showFwFeedback(false, tl('error', 'Erreur')); return; }

    const m = j.calc || {};
    ['S','T','U','V','W','X','Y','Z'].forEach(k=>{
      const val = m[k] != null ? fmtH(m[k]) : '—';
      const el = document.getElementById(k);
      if (el) el.textContent = val;
    });
    // ⚠️ La base de calcul du mensuel, écrite noir sur blanc : il divise par
    // les mois TRAVAILLÉS (semaines/an ÷ 4,34524), pas par douze. Sans ça on
    // lit « annuel ÷ 12 » et on conclut à une erreur.
    const base = document.getElementById('fw-base-mois');
    if (base) {
      const sem = (j.params || {}).weeks_per_year || calendarParams.weeks_per_year || 47;
      /* ⚠️ La virgule décimale est une convention FRANÇAISE : elle
         s'affichait telle quelle en anglais (« i.e. 10,4 working months »). */
      const brut = (sem / 4.34524).toFixed(1);
      const mois = L.lang === 'en' ? brut : brut.replace('.', ',');
      base.textContent = tl('fw_base_mois', 'Base : {sem} semaines par an, soit {mois} mois travaillés.')
        .replace('{sem}', sem).replace('{mois}', mois);
    }
    // AA = occurrences (nombre, pas de conversion)
    const aaEl = document.getElementById('AA');
    if (aaEl) aaEl.textContent = m['AA'] != null ? Math.round(m['AA']) : '—';
    // Les résultats n'apparaissent qu'après un premier calcul réussi
    document.getElementById('fw-results-empty')?.classList.add('hidden');
    document.getElementById('fw-results-section')?.classList.remove('hidden');

    /* ⚠️⚠️ Le panneau collé à droite ADDITIONNAIT le travail refait et
       l'attente — `U + V` sous un seul libellé « Coût annuel », et `W + X`
       pour le mois. Or `time_view.py` dit l'inverse en toutes lettres : « DEUX
       natures, jamais additionnées […] les sommer donnait 84 % de la charge
       pour 5 % réels ». Le tableau de bord de l'accueil les sépare depuis le
       03/11 ; cet écran-ci ne le faisait pas. Cinq chiffres nommés, aucun
       mélange.                                                              */
    updateKpi('tm-fw-an',     fmtH(m['U'] || 0));
    updateKpi('tm-fw-retard', fmtH(m['V'] || 0));
    updateKpi('tm-fw-occ',    m['AA'] != null ? Math.round(m['AA']) : '—');
    updateKpi('tm-fw-delai',  m['T'] != null ? fmtH(m['T']) : '—');
    updateKpi('tm-fw-mois',   fmtH(m['W'] || 0));
    majBilansFaiblesse(m);
    majSchemaFaiblesse(m);

    if (save) {
      if (modif) { edition.nom = payload.weakness; majBandeauEdition(); }
      showFwFeedback(true, modif ? tl('tm_maj', '')
                                 : tl('saved_weakness', ''));
    }
  }

  $('#btn-fw-save')?.addEventListener('click', ()=> sendWeakness(true));

  /* ⚠️ Le resultat se met a jour PENDANT la saisie, mais la formule reste
     celle du serveur : la reecrire ici en ferait une seconde, et deux
     implementations d'un meme verdict finissent par diverger. On appelle
     donc la route, en differe — pas a chaque frappe. */
  let minuterieFw = null;
  function calculFaiblesse(){
    if (!$('#fw-activity')?.value) return;
    clearTimeout(minuterieFw);
    minuterieFw = setTimeout(() => { sendWeakness(false, true); }, 420);
  }
  $('#subtab-faiblesse')?.addEventListener('input', calculFaiblesse);
  $('#subtab-faiblesse')?.addEventListener('change', calculFaiblesse);
  marqueSaisie($('#fw-dur'));
  marqueSaisie($('#fw-del'));

  // =====================================================
  // =================== CHARGES - PROJET ================
  // =====================================================
  const projectBody = $('#project-rows');
  const addLineBtn = $('#btn-add-line'), saveProjBtn = $('#btn-save-project');

  function activitySelectFromAll(){
    const s=document.createElement('select');
    s.className='input';
    s.innerHTML = [...$$('#act-activity option')].map(o=>`<option value="${o.value}">${o.textContent}</option>`).join('');
    return s;
  }

  /* ⚠️ Un champ qu'on a TOUCHÉ ne se fait plus écraser par le
     pré-remplissage d'une activité. On marque la saisie plutôt que de
     regarder la valeur : une durée volontairement mise à 0 est un choix,
     « vide » n'en est pas un. */
  function marqueSaisie(champ) {
    if (!champ || champ.dataset.saisi) return;
    champ.addEventListener('input', () => { champ.dataset.saisi = '1'; });
  }
  const intact = (champ) => !!champ && !champ.dataset.saisi;

  function addProjectRow(pre) {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td class="cell-act"></td>
      <td><input type="number" min="0" step="0.1" class="input cell-dur" /></td>
      <td class="cell-du"></td>
      <td><input type="number" min="0" step="0.1" class="input cell-del" /></td>
      <td class="cell-deu"></td>
      <td><input type="number" min="1" step="1" class="input cell-nbp" value="1" /></td>
      <td class="cell-chg">0</td>
      <td><button class="icon-btn danger btn-del" title="${echap(tl('del_ok', 'Supprimer'))}">🗑</button></td>
    `;
    const act = activitySelectFromAll(); tr.querySelector('.cell-act').appendChild(act);
    const du = unitSelect(); tr.querySelector('.cell-du').appendChild(du);
    const deu = unitSelect(); tr.querySelector('.cell-deu').appendChild(deu);

    async function prefillDefaults(){
      const id = act.value;
      // ⚠️ Rien n'est choisi au départ : interroger `/activity_defaults/`
      // sans identifiant rend une 404 que personne ne lit.
      if (!id) { recalc(); return; }
      const r = await fetch(`/temps/api/activity_defaults/${id}`);
      const j = await r.json();
      const cDur = tr.querySelector('.cell-dur'), cDel = tr.querySelector('.cell-del');
      // ⚠️ On ne remplit que ce qui n'a pas été saisi : taper 30 puis choisir
      // l'activité remettait 0, d'où les projets enregistrés à 0 h.
      if (intact(cDur)) { cDur.value = parseFloat(j.duration_minutes) || 0; du.value = 'minutes'; }
      if (intact(cDel)) { cDel.value = parseFloat(j.delay_minutes) || 0; deu.value = 'minutes'; }
      recalc();
    }
    marqueSaisie(tr.querySelector('.cell-dur'));
    marqueSaisie(tr.querySelector('.cell-del'));
    act.onchange = prefillDefaults;
    if (pre) {
      // Une ligne ENREGISTRÉE : ses valeurs priment sur celles de la fiche,
      // donc on la marque saisie et on ne pré-remplit pas.
      act.value = String(pre.activity_id);
      const cD = tr.querySelector('.cell-dur'), cL = tr.querySelector('.cell-del');
      cD.value = pre.duration_minutes; cD.dataset.saisi = '1'; du.value = 'minutes';
      cL.value = pre.delay_minutes;    cL.dataset.saisi = '1'; deu.value = 'minutes';
      tr.querySelector('.cell-nbp').value = pre.nb_people || 1;
      // ⚠️ Le total lit `.cell-chg[data-minutes]`, que SEUL `recalc()` pose.
      // Sans cet appel, un projet à 10,5 h se rouvre en affichant 0,0 h.
      recalc();
    } else {
      prefillDefaults();
    }

    function recalc(){
      const d = parseFloat(tr.querySelector('.cell-dur').value || '0');
      const duV = du.value;
      const nbp = parseInt(tr.querySelector('.cell-nbp').value || '1', 10);
      const durMin = toMinutes(d, duV);
      const charge = durMin * Math.max(1, nbp);
      const chgCell = tr.querySelector('.cell-chg');
      chgCell.textContent = fmtH(charge);
      chgCell.dataset.minutes = charge;
      recalcProjectTotals();
    }
    tr.addEventListener('input', recalc);
    tr.querySelector('.btn-del').onclick = ()=> { tr.remove(); recalcProjectTotals(); };
    projectBody?.appendChild(tr);
  }

  function updateKpi(id, val){ const el = document.getElementById(id); if (el) el.textContent = String(val); }

  /* ══ L'AIDE D'UN CHAMP VIT DERRIÈRE UN « i » ═══════════════════════════
     Six aides empilées sous six champs, puis dix sous dix chiffres : c'est
     la moitié de ce qui chargeait l'écran, pour du texte qu'on lit une fois.

     ⚠️ La bulle est posée sur le BODY en `position: fixed` — la page défile
     et le panneau de résultat est `sticky` : une bulle posée dans la carte
     serait tronquée.
     ⚠️⚠️ `body.pg` porte `zoom: .8` (ui-theme). Un enfant du body en
     `fixed` voit ses coordonnées MULTIPLIÉES par ce zoom, alors que
     `getBoundingClientRect()` les rend déjà en pixels d'écran : on divise
     avant d'écrire `left`/`top`, et on multiplie la taille pour la comparer
     à `window.innerWidth`. C'est la CINQUIÈME fois que ce piège se présente
     dans cette application — tout élément posé sur le body en `fixed` doit
     faire cette conversion.
     ⚠️ Pas d'attribut `title` : l'info-bulle du système sortirait par-dessus
     la nôtre, une seconde plus tard et sans sa mise en forme.             */
  function fermerAides(){
    document.querySelectorAll('.tm-bulle').forEach(e => e.remove());
  }
  document.addEventListener('click', fermerAides);
  window.addEventListener('scroll', fermerAides, true);
  window.addEventListener('resize', fermerAides);

  function brancherAides(racine){
    (racine || document).querySelectorAll('.tm-i').forEach(bouton => {
      if (bouton.dataset.pret) return;           // le gabarit est servi une fois
      bouton.dataset.pret = '1';
      let bulle = null;
      const fermer = () => { if (bulle) { bulle.remove(); bulle = null; } };
      const ouvrir = () => {
        if (bulle) return;
        const txt = bouton.querySelector('.tm-i-txt');
        if (!txt) return;
        fermerAides();
        bulle = document.createElement('div');
        bulle.className = 'tm-bulle';
        /* Le texte vient du CATALOGUE, pas d'une saisie : il porte des
           `<em>` et des entités, qui doivent se rendre. */
        bulle.innerHTML = txt.innerHTML;
        document.body.appendChild(bulle);
        const r = bouton.getBoundingClientRect(), b = bulle.getBoundingClientRect();
        const z = parseFloat(getComputedStyle(document.body).zoom) || 1;
        /* ⚠⚠ `getBoundingClientRect()` rend DEJA des pixels d'ecran — le
           zoom y est applique. Seules les coordonnees qu'on ECRIT repassent
           par lui : on divise a l'ecriture, et on ne multiplie nulle part.
           Mesure avant correction : la bulle se posait 12 px trop bas, soit
           exactement sa hauteur fois (1 - zoom). */
        bulle.style.left = Math.max(8, Math.min(r.left - 10,
                             window.innerWidth - b.width - 8)) / z + 'px';
        const dessus = r.top - b.height - 10;
        bulle.style.top = (dessus > 8 ? dessus : r.bottom + 10) / z + 'px';
      };
      bouton.addEventListener('mouseenter', ouvrir);
      bouton.addEventListener('mouseleave', fermer);
      bouton.addEventListener('focus', ouvrir);
      bouton.addEventListener('blur', fermer);
      bouton.addEventListener('click', e => {
        /* ⚠️ `preventDefault` : le « i » vit DANS un `<label>`, dont le clic
           activerait le champ. `stopPropagation` : sans lui, le gestionnaire
           du document refermerait la bulle qu'on vient d'ouvrir.
           ⚠️ Et le clic est nécessaire : le survol n'existe pas sur un
           écran tactile. */
        e.preventDefault(); e.stopPropagation();
        bulle ? fermer() : ouvrir();
      });
      bouton.addEventListener('keydown', e => {
        if (e.key !== 'Enter' && e.key !== ' ') return;
        e.preventDefault();
        bulle ? fermer() : ouvrir();
      });
    });
  }
  if (document.readyState === 'loading')
    document.addEventListener('DOMContentLoaded', () => brancherAides());
  else brancherAides();

  /* ══ LE SCHÉMA — il MONTRE ce que les chiffres disent ══════════════
     ⚠️ Il LIT `B`, `C`, `L`, `Z` (= M) et `H` que le serveur renvoie : les
     recalculer ici ferait une seconde implémentation d'une borne
     (`delai_plancher`) et d'un calendrier (`H` compte en semaines
     TRAVAILLÉES), et deux implémentations d'une même règle finissent par
     diverger.
     ⚠️⚠️ Le travail refait est sur la PISTE, pas à côté : `Y = C + L + M`.
     Il était marqué à part tant que `Y` valait `C + M` — mais ce `Y`-là
     contredisait `T = C + (L+M)·O`, et le schéma disait donc, lui aussi,
     autre chose que le calcul qu'il illustre.                            */
  function majSchemaFaiblesse(m){
    const pos = (x) => Math.max(0, +x || 0);
    const B = pos(m['B']), C = pos(m['C']), L = pos(m['L']),
          M = pos(m['Z']), H = pos(m['H']), AA = pos(m['AA']);
    const total = C + L + M;

    document.getElementById('fw-chrono')?.classList.toggle('hidden', !(total > 0));

    /* `est-nul` ET une largeur de zéro : sans la classe, le plancher de
       4 px (qui rend visible une attente minuscule) dessinerait un segment
       pour une valeur de zéro. */
    const pose = (id, val) => {
      const el = document.getElementById(id);
      if (!el) return;
      const nul = !(val > 0) || !(total > 0);
      el.classList.toggle('est-nul', nul);
      el.style.width = nul ? '0'
        : Math.min(100, val * 100 / total).toFixed(3) + '%';
    };
    pose('fw-sg-b1', B); pose('fw-sg-a1', C - B);
    pose('fw-sg-b2', B); pose('fw-sg-a2', C - B);
    pose('fw-sg-l-seg', L); pose('fw-sg-m', M);

    updateKpi('fw-sg-c', fmtH(C));
    updateKpi('fw-sg-l', fmtH(L));

    document.getElementById('fw-q-l')?.classList.toggle('hidden', !(L > 0));
    document.getElementById('fw-q-m')?.classList.toggle('hidden', !(M > 0));
    document.getElementById('fw-quand')?.classList.toggle('hidden', !(L > 0 || M > 0));

    const part = document.getElementById('fw-freq-part');
    if (part) part.style.width = H > 0
      ? Math.min(100, AA * 100 / H).toFixed(2) + '%' : '0';
    updateKpi('fw-freq-sur', H > 0
      ? fmtPhrase('fw_sch_sur', '', { h: nombre(Math.round(H)) }) : '');
  }

  /* Les bilans partiels des trois temps : on comprend la formule en la
     remplissant, au lieu de la découvrir à la fin.

     ⚠️ Ils LISENT ce que le serveur renvoie (`C` est borné par
     `delai_plancher`, `Y` est le délai du cas dégradé) : refaire ces calculs
     ici en ferait une seconde implémentation, et deux implémentations d'une
     même règle finissent par diverger.
     ⚠️ Masqués tant qu'aucun calcul n'a abouti — un bilan à zéro se lit comme
     un résultat.                                                            */
  function majBilansFaiblesse(m){
    const poser = (id, texte) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.innerHTML = texte || '';
      el.classList.toggle('hidden', !texte);
    };
    const a = (x) => '<b>' + echap(fmtH(x || 0)) + '</b>';

    poser('fw-bilan-2', (m['Y'] != null && m['C'] != null)
      ? fmtPhrase('fw_bilan_2', '', { degrade: a(m['Y']), normal: a(m['C']) })
      : '');

    poser('fw-bilan-3', (m['AA'] != null)
      ? fmtPhrase('fw_bilan_3', '', { n: '<b>' + Math.round(m['AA']) + '</b>',
                                      travail: a(m['U']), retard: a(m['V']) })
      : '');
  }

  function recalcProjectTotals() {
    const rows = $$('#project-rows tr');
    let nb = 0, sumD = 0, sumDelay = 0, sumC = 0;
    rows.forEach(tr=>{
      nb++;
      const d = parseFloat(tr.querySelector('.cell-dur').value || '0');
      const du = tr.querySelector('.cell-du select').value;
      const del = parseFloat(tr.querySelector('.cell-del').value || '0');
      const delu = tr.querySelector('.cell-deu select').value;
      sumD += toMinutes(d, du);
      sumDelay += toMinutes(del, delu);
      const chgCell = tr.querySelector('.cell-chg');
      sumC += parseFloat(chgCell?.dataset?.minutes || '0');
    });

    updateKpi('kpi-proj-nb', nb);
    updateKpi('kpi-proj-dur', fmtH(sumD));
    updateKpi('kpi-proj-del', fmtH(sumDelay / (nb || 1)));
    updateKpi('kpi-proj-charge', fmtH(sumC));
  }

  addLineBtn?.addEventListener('click', ()=> addProjectRow());
  saveProjBtn?.addEventListener('click', async ()=>{
    // ⚠️ Une ligne de projet dont l'activité n'est pas choisie n'a pas de
    // sujet : enregistrée, elle comptait pour la première activité de la
    // carto. On NOMME la ligne fautive plutôt que de refuser en bloc.
    if ($$('#project-rows tr').some(tr => !tr.querySelector('.cell-act select').value)) {
      return flashFeedback('proj-feedback', false, tl('err_ligne_sans_activite', ''));
    }
    const rows = $$('#project-rows tr').map(tr=>({
      activity_id: parseInt(tr.querySelector('.cell-act select').value, 10),
      duration: parseFloat(tr.querySelector('.cell-dur').value || '0'),
      duration_unit: tr.querySelector('.cell-du select').value,
      delay: parseFloat(tr.querySelector('.cell-del').value || '0'),
      delay_unit: tr.querySelector('.cell-deu select').value,
      nb_people: parseInt(tr.querySelector('.cell-nbp').value || '1', 10)
    }));
    const payload = { name: $('#project-name').value || 'Projet', lines: rows,
                      periode: periodeLue() };
    const modif = edition && edition.type === 'projet';
    const r = await fetch(modif ? '/temps/api/project/' + edition.id : '/temps/api/project',
                          {method: modif ? 'PUT' : 'POST',
                           headers:{'Content-Type':'application/json'},
                           body: JSON.stringify(payload)});
    const j = await r.json();
    if (j.ok) {
      flashFeedback('proj-feedback', true,
                    modif ? tl('tm_maj', '') : tl('saved_project', ''));
      if (modif) { edition.nom = payload.name; majBandeauEdition(); }
      else {
        projectBody.innerHTML = '';
        $('#project-name').value = '';
        addProjectRow(); recalcProjectTotals();
      }
    } else {
      flashFeedback('proj-feedback', false, tl('save_error', ''));
    }
  });

  // =====================================================
  // =================== CHARGES - ACTIVITÉ ==============
  // =====================================================
  async function refreshActivityDefaults() {
    const act = $('#act-activity')?.value;
    // Aucune activité choisie : le total repart à zéro. Laissé tel quel, il
    // affichait la charge de l'analyse précédente sous un formulaire vide.
    if (!act) { $('#act-total').textContent = fmtH(0); return; }
    const r = await fetch(`/temps/api/activity_defaults/${act}`);
    const j = await r.json();
    if (intact($('#act-duration'))) {
      $('#act-duration').value = parseFloat(j.duration_minutes) || 0;
      $('#act-duration-unit').value = 'minutes';
    }
    const total = toMinutes(n('#act-duration'), v('#act-duration-unit')) * parseInt(v('#act-frequency')||'1',10) * parseInt(v('#act-people')||'1',10);
    $('#act-total').textContent = fmtH(total);
  }
  marqueSaisie($('#act-duration'));
  $('#act-activity')?.addEventListener('change', refreshActivityDefaults);

  // ⚠️ L'aperçu n'était recalculé QUE sur le changement d'activité et après
  // sauvegarde : taper 30 min, fréquence 2, 3 personnes laissait « 0.0 h » à
  // l'écran alors que l'enregistrement rendait 3,0 h. Le chiffre affiché
  // pendant la saisie ne décrivait rien.
  function majApercuActivite() { majResultatActivite(); }

  /* Le total par occurrence ne dit pas grand-chose seul : une demi-heure
     par jour et une demi-heure par an s'affichaient pareil.
     ⚠️⚠️ UNE OCCURRENCE NE COMPTE PAS LA FRÉQUENCE. Le chiffre affiché sous
     « Par occurrence » valait durée × fréquence × personnes, donc la charge de
     la PÉRIODE : 30 min à deux faisait lire 2 h à fréquence 2 et 1 h à
     fréquence 1, pour une occurrence qui vaut 1 h dans les deux cas. La
     fréquence a sa place dans l'annuel, qui était déjà juste — et le reste. */
  function majResultatActivite() {
    const parOcc = toMinutes(n('#act-duration'), v('#act-duration-unit'))
                 * parseInt(v('#act-people') || '1', 10);
    const parPeriode = parOcc * parseInt(v('#act-frequency') || '1', 10);
    const an = annuelMinutes(parPeriode, v('#act-recurrence'));
    updateKpi('act-total', fmtH(parOcc));
    updateKpi('tm-act-an', fmtH(an));
    updateKpi('tm-act-mois', fmtH(an / 12));
  }
  ['#act-duration', '#act-duration-unit', '#act-frequency', '#act-people', '#act-recurrence']
    .forEach(sel => {
      $(sel)?.addEventListener('input', majApercuActivite);
      $(sel)?.addEventListener('change', majApercuActivite);
    });

  $('#btn-act-save')?.addEventListener('click', async ()=>{
    /* ⚠️ Rien n'est choisi tant que rien n'est choisi. La liste s'ouvrait
       sur la PREMIÈRE activité de la carto : on enregistrait une charge sur
       une activité que personne n'avait désignée, et l'écran annonçait
       « enregistré ». Le serveur refuse aussi — le masquage n'est pas une
       garde. */
    if (!v('#act-activity')) {
      return flashFeedback('act-feedback', false, tl('err_sans_activite', ''));
    }
    const payload = {
      activity_id: parseInt(v('#act-activity'),10),
      duration: n('#act-duration'),
      duration_unit: v('#act-duration-unit'),
      recurrence: v('#act-recurrence'),
      frequency: parseInt(v('#act-frequency')||'1',10),
      nb_people: parseInt(v('#act-people')||'1',10),
      periode: periodeLue()
    };

    let j;
    if (currentActivityEditId) {
      const r = await fetch(`/temps/api/activity_workload/${currentActivityEditId}`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
      j = await r.json();
      if (!j.ok) return flashFeedback('act-feedback', false, tl('update_error', ''));
      flashFeedback('act-feedback', true, tl('updated_activity', ''));
    } else {
      const r = await fetch('/temps/api/activity_workload', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
      j = await r.json();
      if (!j.ok) return flashFeedback('act-feedback', false, tl('save_error', ''));
      flashFeedback('act-feedback', true, tl('saved_activity', ''));
    }

    majResultatActivite();
    if (!(edition && edition.type === 'activite')) {
      currentActivityEditId = null;
      $('#act-editing')?.classList.add('hidden');
      await refreshActivityDefaults();
    }
  });

  // =====================================================
  // =================== CHARGES - RÔLE ==================
  // =====================================================
  const roleBody = $('#role-rows');

  // Cache des activités filtrées pour le rôle courant
  let roleActivitiesOptions = []; // [{id, name}, ...]

  /* Le nom d'une activite du role, pour l'afficher. On passe par les options
     de l'onglet Activite en dernier recours : une analyse ENREGISTREE peut
     porter une activite que le role ne tient plus. */
  function nomActivite(id){
    const a = roleActivitiesOptions.find(x => String(x.id) === String(id));
    // ⚠️ La carto accompagne le nom quand la liste les traverse : deux cartos
    // portent souvent une activité du même nom, et une table de doublons
    // muets ne se relit pas. Le serveur ne la renvoie QU'en générique.
    if (a) return a.carto ? (a.name + ' · ' + a.carto) : a.name;
    const o = $$('#act-activity option').find(x => String(x.value) === String(id));
    return o ? o.textContent : '';
  }

  /* ⚠️ Les lignes sont celles du ROLE, pas une liste libre. On pouvait
     « Ajouter une ligne » (avec un selecteur portant TOUTE la carto) et
     supprimer une ligne au bouton : une analyse de role se retrouvait avec
     des activites que le role ne tient pas, et sans celles qu'il tient —
     alors que c'est le role qui definit son perimetre. L'activite est donc
     un LIBELLE, son identifiant vit sur la ligne, et il n'y a plus ni ajout
     ni retrait. Ce qui reste reglable : la duree, la recurrence, la
     frequence — ce qu'on vient vraiment estimer. */
  function addRoleRow(activityId=null, duration=0, unit='minutes', recurrence='journalier', frequency=1){
    const tr = document.createElement('tr');
    tr.dataset.activityId = activityId == null ? '' : String(activityId);
    tr.innerHTML = `
      <td class="r-act">${echap(nomActivite(activityId))}</td>
      <td><input type="number" min="0" step="0.1" class="input r-dur" /></td>
      <td class="r-du"></td>
      <td class="r-rec"></td>
      <td><input type="number" min="1" step="1" class="input r-freq" value="1" /></td>
      <td class="r-weight">0</td>
    `;

    /* L'unité se CHOISIT, comme pour le projet et l'activité : une tâche de
       rôle se compte souvent en heures, et la saisir en minutes demandait de
       multiplier de tête. ⚠️ La conversion est faite par le serveur — la
       colonne s'appelle `duration_minutes` — et ici seulement pour la pesée
       affichée. */
    const du = unitSelect();
    tr.querySelector('.r-du').appendChild(du);
    du.value = unit || 'minutes';

    const recSel = document.createElement('select');
    recSel.className='input';
    recSel.innerHTML = `<option value="journalier">${echap(tl('rec_daily', 'Journalier'))}</option>`
      + `<option value="hebdomadaire">${echap(tl('rec_weekly', 'Hebdomadaire'))}</option>`
      + `<option value="mensuel">${echap(tl('rec_monthly', 'Mensuel'))}</option>`
      + `<option value="trimestriel">${echap(tl('rec_quarterly', 'Trimestriel'))}</option>`
      + `<option value="annuel">${echap(tl('rec_yearly', 'Annuel'))}</option>`;
    tr.querySelector('.r-rec').appendChild(recSel);

    tr.querySelector('.r-dur').value = duration || 0;
    recSel.value = recurrence || 'journalier';
    tr.querySelector('.r-freq').value = frequency || 1;

    async function prefillDuration(){
      const id = tr.dataset.activityId;
      if (!id) { recalc(); return; }
      const r = await fetch(`/temps/api/activity_defaults/${id}`);
      const j = await r.json();
      const champ = tr.querySelector('.r-dur');
      // ⚠️ La fiche porte des MINUTES : poser la valeur sans ramener l'unité
      // la lirait dans celle qui traîne (« 30 jours » pour 30 min).
      if (intact(champ)) { champ.value = parseFloat(j.duration_minutes) || 0; du.value = 'minutes'; }
      recalc();
    }

    marqueSaisie(tr.querySelector('.r-dur'));
    // Même raison que pour le projet : la pesée vit dans `data-minutes`.
    if (duration) recalc(); else prefillDuration();

    function recalc(){
      const durMin = toMinutes(tr.querySelector('.r-dur').value, du.value);
      const freq = parseInt(tr.querySelector('.r-freq').value || '1', 10);
      const weight = durMin * Math.max(1, freq);
      const wCell = tr.querySelector('.r-weight');
      wCell.textContent = fmtH(weight);
      wCell.dataset.minutes = weight;
      recalcRoleTotals();
    }
    tr.addEventListener('input', recalc);
    roleBody?.appendChild(tr);
  }

  function recalcRoleTotals(){
    let sumD=0, sumW=0, sumM=0, sumA=0;
    $$('#role-rows tr').forEach(tr=>{
      const recSel = tr.querySelector('.r-rec select');
      if (!recSel) return;
      const wCell = tr.querySelector('.r-weight');
      const weight = parseFloat(wCell?.dataset?.minutes || wCell?.textContent || '0');
      const rec = recSel.value;
      if (rec.startsWith('jour')) sumD += weight;
      else if (rec.startsWith('hebdo')) sumW += weight;
      else if (rec.startsWith('mens')) sumM += weight;
      else sumA += weight;
    });

    const annual = annuelMinutes(sumD, 'journalier') + annuelMinutes(sumW, 'hebdomadaire')
                 + annuelMinutes(sumM, 'mensuel') + annuelMinutes(sumA, 'annuel');
    const monthly = annual / 12;

    updateKpi('kpi-role-d', fmtH(sumD));
    updateKpi('kpi-role-w', fmtH(sumW));
    updateKpi('kpi-role-m', fmtH(sumM));
    updateKpi('kpi-role-a', fmtH(sumA));
    updateKpi('kpi-role-monthly', fmtH(monthly));
    updateKpi('kpi-role-annual', fmtH(annual));
  }

  /* Les OPTIONS du rôle, sans créer de ligne : rouvrir une analyse
     enregistrée doit garder SES lignes, pas une par activité du rôle. */
  /* ── L'analyse GÉNÉRIQUE : le poids par défaut du rôle ─────────────────
     Pas de mois, pas de carto — elle vaut partout. Le sélecteur de mois de
     la barre n'a alors plus de sens : il s'en va plutôt que de se griser. */
  function estGenerique(){ return !!$('#role-generique')?.checked; }

  /* ⚠️ On masque L'ENTRÉE de la campagne, pas la nav : l'interrupteur y vit
     maintenant, et masquer la nav le ferait disparaître avec elle — coché
     une fois, on ne pourrait plus le décocher. */
  function majGenerique(){
    const campagne = document.getElementById('tm-mois-f');
    if (campagne) campagne.hidden = estGenerique();
  }

  async function chargerOptionsRole(roleId){
    roleActivitiesOptions = [];
    if (!roleId) return false;
    try {
      // ⚠️ En générique, les activités de TOUTES les cartos que ce compte
      // peut ouvrir : un rôle qui travaille dans deux cartos ne pourrait
      // pas être pesé « tout court » si la liste restait cadrée sur la
      // carto active — c'est exactement ce que cette analyse mesure.
      const url = `/temps/api/role_activities/${roleId}`
                + (estGenerique() ? '?generique=1' : '');
      const j = await (await fetch(url)).json();
      if (!j.ok) return false;
      roleActivitiesOptions = j.activities || [];
      return true;
    } catch (_) { return false; }
  }

  async function loadRoleActivities(roleId){
    roleBody.innerHTML = '';
    // Aucun rôle choisi : la table reste vide, et c'est juste — il n'y a
    // aucune activité à montrer tant qu'on n'a pas dit de qui on parle.
    if (!roleId) { roleActivitiesOptions = []; return; }
    const ok = await chargerOptionsRole(roleId);
    if (!ok) { roleBody.innerHTML = `<tr><td colspan="6" class="muted">${tl('load_error', 'Erreur de chargement')}</td></tr>`; return; }
    if (!roleActivitiesOptions.length) {
      roleBody.innerHTML = `<tr><td colspan="6" class="muted">${tl('role_no_activity', 'Aucune activité pour ce rôle.')}</td></tr>`;
      return;
    }
    // Pré-remplir une ligne par activité du rôle (comme avant)
    for (const a of roleActivitiesOptions){
      addRoleRow(a.id, 0, 'minutes', 'journalier', 1);
    }
    setTimeout(recalcRoleTotals, 0);
  }

  $('#role-select')?.addEventListener('change', (e)=> loadRoleActivities(e.target.value));

  /* ⚠️ Basculer RECHARGE les activités : la liste n'est pas la même d'un
     régime à l'autre (une carto / toutes). Sans ce rechargement on
     enregistrait une analyse « générique » bâtie sur la seule carto active,
     c'est-à-dire pas générique du tout. */
  $('#role-generique')?.addEventListener('change', () => {
    majGenerique();
    loadRoleActivities($('#role-select')?.value || '');
  });

  $('#btn-role-save')?.addEventListener('click', async ()=>{
    if (!$('#role-select')?.value) {
      flashFeedback('role-feedback', false, tl('err_sans_role', ''));
      return;
    }
    const lines = $$('#role-rows tr').filter(tr=>tr.querySelector('.r-rec select')).map(tr=>({
      activity_id: parseInt(tr.dataset.activityId || '0', 10),
      duration: parseFloat(tr.querySelector('.r-dur').value || '0'),
      // ⚠️ L'unité CHOISIE, plus un « minutes » écrit en dur : le serveur la
      // lit (`_duree_ligne_role`) et convertit avant d'écrire.
      duration_unit: (tr.querySelector('.r-du select') || {}).value || 'minutes',
      recurrence: tr.querySelector('.r-rec select').value,
      frequency: parseInt(tr.querySelector('.r-freq').value || '1',10)
    }));
    const payload = {
      role_id: parseInt($('#role-select').value,10),
      // ⚠️ LE NOM PART TEL QUEL, VIDE COMPRIS : c'est le SERVEUR qui le
      //    remplace alors par le nom du rôle — lui le connaît, et la même
      //    règle couvre déjà la modification. Un défaut posé ici gagnerait
      //    sur le sien, et il faudrait tenir les deux.
      name: ($('#role-name').value || '').trim(),
      // ⚠️ La période part quand même : le serveur l'IGNORE en générique
      // (`periode=None if generique`). Deux décisions au même endroit, et
      // c'est lui qui tranche — le navigateur ne doit pas pouvoir enregistrer
      // une analyse qui porte un mois ET le drapeau.
      periode: periodeLue(),
      generique: estGenerique(),
      lines
    };
    /* ⚠️ Une analyse sans ligne ne peut apparaître NULLE PART : le tableau de
       bord ne retient que ce qui porte sur la carto active. On l'enregistrait
       quand même, l'écran annonçait « enregistrée », et rien ne se voyait —
       c'est le défaut signalé. Le serveur refuse ; l'écran dit pourquoi. */
    if (!lines.length) {
      flashFeedback('role-feedback', false, tl('role_sans_ligne', ''));
      return;
    }
    const modif = edition && edition.type === 'role';
    const r = await fetch(modif ? '/temps/api/role_analysis/' + edition.id
                                : '/temps/api/role_analysis',
                          {method: modif ? 'PATCH' : 'POST',
                           headers:{'Content-Type':'application/json'},
                           body: JSON.stringify(payload)});
    const j = await r.json();
    if (j.ok){
      flashFeedback('role-feedback', true,
                    modif ? tl('tm_maj', '') : tl('role_saved', ''));
      if (modif) { edition.nom = payload.name; majBandeauEdition(); }
      else $('#role-name').value='';
    } else flashFeedback('role-feedback', false,
                         j.code === 'aucune_ligne' ? tl('role_sans_ligne', '')
                                                   : tl('save_error', ''));
  });

  // =====================================================
  // =============== OUVRIR POUR MODIFIER ================
  // =====================================================
  /* ══ LE MOIS ANALYSÉ — un mini calendrier ══════════════════════════════
     ⚠️ Une analyse de temps n'est pas vraie pour l'éternité : une charge
     fluctue, et un poids de rôle relevé en janvier ne dit rien de novembre.
     Chaque analyse porte donc le mois qu'elle décrit.

     ⚠️ Ni `<input type="month">` (Firefox ne sait pas le rendre et retombe
     sur un champ texte où il faut taper « 2026-11 »), ni deux menus
     déroulants : DOUZE MOIS dans une année qu'on fait défiler — le même
     vocabulaire que le calendrier des séances de la page Compétences, en
     miniature. Un mois se CHOISIT dans une année, il ne se compose pas en
     deux temps.

     ⚠️ Les noms de mois viennent d'`Intl`, dans la langue de la PAGE (jamais
     celle du navigateur) : douze clés par langue dans le catalogue seraient
     douze occasions de divergence pour ce qu'une bibliothèque standard fait
     déjà.

     ⚠️ Le panneau est posé en `position: absolute` DANS son champ, pas sur
     le body en `fixed` : `body.pg` porte `zoom: .8`, et tout élément posé sur
     le body doit alors convertir ses coordonnées (sept fois que ce piège se
     présente dans cette application). Ici le repère est le champ lui-même —
     il n'y a rien à convertir. */
  const LOC = () => (L.lang === 'en' ? 'en-GB' : 'fr-FR');
  const capi = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  //: « 2026-11 » — le mois en cours de saisie. La SEULE source.
  let moisChoisi = null;
  let anneeVue = new Date().getFullYear();

  function moisDAujourdhui(){
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0');
  }

  function periodeLue(){ return moisChoisi; }

  function posePeriode(p){
    const d = /^(\d{4})-(\d{1,2})/.exec(String(p || ''));
    moisChoisi = d ? (d[1] + '-' + String(parseInt(d[2], 10)).padStart(2, '0'))
                   : moisDAujourdhui();
    anneeVue = parseInt(moisChoisi.slice(0, 4), 10);
    majBoutonMois();
    if (!$('#tm-mois-p').hidden) rendreMois();
  }

  function majBoutonMois(){
    const t = $('#tm-mois-t');
    if (t) t.textContent = capi(moisLong(moisChoisi));
  }

  /* « Novembre 2026 ». */
  function moisLong(p){
    const d = /^(\d{4})-(\d{1,2})/.exec(String(p || ''));
    if (!d) return '';
    return new Intl.DateTimeFormat(LOC(), { month: 'long', year: 'numeric' })
      .format(new Date(parseInt(d[1], 10), parseInt(d[2], 10) - 1, 1));
  }

  function rendreMois(){
    const z = $('#tm-mois-p');
    if (!z) return;
    const courts = new Intl.DateTimeFormat(LOC(), { month: 'short' });
    const auj = moisDAujourdhui();
    const cases = Array.from({ length: 12 }, (_, i) => {
      const cle = anneeVue + '-' + String(i + 1).padStart(2, '0');
      const cls = ['tm-m-c'];
      /* ⚠️ Le mois COURANT se marque même quand il n'est pas choisi : c'est
         le repère du calendrier des séances (`est-auj`), et sans lui une
         année qu'on fait défiler n'a plus aucun point fixe. */
      if (cle === auj) cls.push('est-auj');
      if (cle === moisChoisi) cls.push('est-pris');
      return `<button type="button" class="${cls.join(' ')}" data-mois="${cle}"
                ${cle === moisChoisi ? 'aria-current="true"' : ''}
                >${echap(capi(courts.format(new Date(anneeVue, i, 1))))}</button>`;
    }).join('');
    z.innerHTML = `
      <div class="tm-m-h">
        <button type="button" class="tm-m-nav" data-an="-1"
                aria-label="${echap(tl('periode_an_prec', 'Année précédente'))}">‹</button>
        <b>${anneeVue}</b>
        <button type="button" class="tm-m-nav" data-an="1"
                aria-label="${echap(tl('periode_an_suiv', 'Année suivante'))}">›</button>
      </div>
      <div class="tm-m-g">${cases}</div>
      <button type="button" class="tm-m-auj" data-mois="${auj}"
        >${echap(tl('periode_ce_mois', 'Ce mois-ci'))}</button>`;
    z.querySelectorAll('[data-an]').forEach((b) => {
      b.onclick = () => { anneeVue += parseInt(b.dataset.an, 10); rendreMois(); };
    });
    z.querySelectorAll('[data-mois]').forEach((b) => {
      b.onclick = () => { posePeriode(b.dataset.mois); fermerMois(); };
    });
  }

  function ouvrirMois(){
    const z = $('#tm-mois-p'), b = $('#tm-mois-b');
    if (!z || !b) return;
    anneeVue = parseInt((moisChoisi || moisDAujourdhui()).slice(0, 4), 10);
    rendreMois();
    z.classList.remove('est-haut');
    z.hidden = false;
    b.setAttribute('aria-expanded', 'true');
    /* ⚠️ Vers le HAUT quand il n'y a pas la place dessous — mesuré APRÈS
       l'affichage, sinon le panneau n'a pas de hauteur. Et c'est une CLASSE,
       pas un pixel calculé : écrire une coordonnée dans un repère que
       `body.pg` zoome à .8 demanderait une conversion, et la feuille sait
       faire la bascule toute seule (`bottom` au lieu de `top`). */
    if (z.getBoundingClientRect().bottom > window.innerHeight - 8) {
      z.classList.add('est-haut');
    }
  }

  function fermerMois(){
    const z = $('#tm-mois-p'), b = $('#tm-mois-b');
    if (!z || !b) return;
    z.hidden = true;
    b.setAttribute('aria-expanded', 'false');
    b.focus();
  }

  function brancherMois(){
    const b = $('#tm-mois-b'), z = $('#tm-mois-p');
    if (!b || !z) return;
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      if (z.hidden) ouvrirMois(); else fermerMois();
    });
    /* ⚠️ Un clic DANS le panneau ne le ferme pas — et la cible d'un clic sur
       une case est DÉTACHÉE quand l'événement remonte (`rendreMois` réécrit
       la grille) : `closest()` ne trouverait plus rien. On arrête donc la
       remontée au panneau plutôt que de tester la cible depuis le document.
       Même piège que le panneau du développeur de compétences. */
    z.addEventListener('click', (e) => e.stopPropagation());
    document.addEventListener('click', () => { if (!z.hidden) fermerMois(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !z.hidden) { e.stopPropagation(); fermerMois(); }
    });
  }

  /* Le mois affiché dans les listes de l'accueil : « nov. 2026 ». */
  function moisCourt(p){
    const d = /^(\d{4})-(\d{1,2})/.exec(String(p || ''));
    if (!d) return '';
    return new Intl.DateTimeFormat(LOC(), { month: 'short', year: 'numeric' })
      .format(new Date(parseInt(d[1], 10), parseInt(d[2], 10) - 1, 1));
  }

  function viderSaisie(type){
    // Une analyse neuve décrit le mois COURANT : c'est la date d'aujourd'hui
    // qu'on pré-remplit, pas un sujet qu'on choisirait à la place de
    // quelqu'un.
    posePeriode(null);
    if (type === 'projet') {
      $('#project-name').value = '';
      if (projectBody) projectBody.innerHTML = '';
      addProjectRow(); recalcProjectTotals();
    }
    /* ⚠️ Le SÉLECTEUR aussi : c'est lui qu'on oubliait. Un `<select>` sans
       option vide s'ouvre sur sa première ligne, et le navigateur garde en
       plus le choix précédent d'une page à l'autre — on repartait donc d'une
       activité qui n'avait rien à voir avec ce qu'on venait créer. */
    if (type === 'activite') {
      ['#act-duration'].forEach(x => { const c = $(x); if (c) delete c.dataset.saisi; });
      $('#act-activity').value = '';
      $('#act-duration').value = '';
      $('#act-frequency').value = 1; $('#act-people').value = 1;
      refreshActivityDefaults();
    }
    if (type === 'role') {
      $('#role-name').value = '';
      if ($('#role-select')) $('#role-select').value = '';
      // ⚠️ Le régime aussi : laissé coché, une analyse neuve naîtrait
      // générique sans que personne ne l'ait demandé.
      if ($('#role-generique')) $('#role-generique').checked = false;
      majGenerique();
      loadRoleActivities('');
    }
    if (type === 'faiblesse') {
      if ($('#fw-activity')) $('#fw-activity').value = '';
      $('#fw-k').value = '';
      ['#fw-l', '#fw-m'].forEach(x => { const c = $(x); if (c) c.value = ''; });
      $('#fw-n').value = 1; $('#fw-freq').value = 1;
      ['#fw-dur', '#fw-del'].forEach(x => { const c = $(x); if (c) delete c.dataset.saisi; });
      refreshWeaknessDefaults().then(() => calculFaiblesse());
    }
  }

  async function chargerProjet(id){
    const j = await (await fetch('/temps/api/project/' + id)).json();
    if (!j.ok) return false;
    $('#project-name').value = (j.project || {}).name || '';
    posePeriode((j.project || {}).periode);
    if (projectBody) projectBody.innerHTML = '';
    (j.lines || []).forEach(l => addProjectRow(l));
    recalcProjectTotals();
    return true;
  }

  async function chargerActivite(id){
    const j = await (await fetch('/temps/api/activity_workload/' + id)).json();
    if (!j.ok) return false;
    const it = j.item;
    $('#act-activity').value = it.activity_id;
    const d = $('#act-duration');
    d.value = it.duration_minutes;
    d.dataset.saisi = '1';          // la valeur enregistrée prime sur la fiche
    $('#act-duration-unit').value = 'minutes';
    $('#act-recurrence').value = it.recurrence;
    $('#act-frequency').value = it.frequency;
    $('#act-people').value = it.nb_people;
    posePeriode(it.periode);
    currentActivityEditId = id;
    $('#act-editing')?.classList.remove('hidden');
    majResultatActivite();
    return true;
  }

  async function chargerRole(id){
    const j = await (await fetch('/temps/api/role_analysis/' + id)).json();
    if (!j.ok) return false;
    const r = j.role || {};
    if ($('#role-select') && r.role_id) $('#role-select').value = String(r.role_id);
    $('#role-name').value = r.name || '';
    // ⚠️ Le régime AVANT les options : `chargerOptionsRole` lit la case pour
    // savoir s'il doit traverser les cartos. Posée après, une analyse
    // générique rouvrait sur les seules activités de la carto active, et les
    // lignes enregistrées ailleurs n'avaient plus de nom.
    if ($('#role-generique')) $('#role-generique').checked = !!r.generique;
    majGenerique();
    posePeriode(r.periode);
    // ⚠️ Les OPTIONS du rôle seulement : `loadRoleActivities` crée aussi une
    // ligne par activité, ce qui écraserait les lignes enregistrées.
    await chargerOptionsRole(r.role_id);
    if (roleBody) roleBody.innerHTML = '';
    (j.lines || []).forEach(l => addRoleRow(l.activity_id, l.duration_minutes,
                                            'minutes', l.recurrence, l.frequency));
    setTimeout(recalcRoleTotals, 0);
    return true;
  }

  async function chargerFaiblesse(id){
    const j = await (await fetch('/temps/api/weakness/' + id)).json();
    if (!j.ok) return false;
    const it = j.item;
    if ($('#fw-activity')) $('#fw-activity').value = String(it.activity_id);
    const mode = $$('input[name="fw-mode"]').find(r => r.value === it.mode);
    if (mode) { mode.checked = true; toggleFwMode(); }
    await refreshWeaknessDefaults();
    // APRÈS le pré-remplissage : c'est la valeur ENREGISTRÉE qui fait foi.
    const poser = (sel, v) => { const c = $(sel); if (c) { c.value = v; c.dataset.saisi = '1'; } };
    poser('#fw-dur', it.duration_std);
    poser('#fw-del', it.delay_std);
    if ($('#fw-dur-unit')) $('#fw-dur-unit').value = 'minutes';
    if ($('#fw-del-unit')) $('#fw-del-unit').value = 'minutes';
    $('#fw-rec').value = it.recurrence;
    $('#fw-freq').value = it.frequency;
    $('#fw-k').value = it.weakness;
    $('#fw-n').value = it.N_prob_pct;
    $('#fw-l').value = it.L_work_added; $('#fw-l-unit').value = 'minutes';
    $('#fw-m').value = it.M_wait_added; $('#fw-m-unit').value = 'minutes';
    posePeriode(it.periode);
    (it.tasks || []).forEach(t => {
      const tr = $('#fw-task-rows tr[data-task="' + t.task_id + '"]');
      if (!tr) return;
      tr.querySelector('.t-dur').value = t.duration_std;
      tr.querySelector('.t-del').value = t.delay_std;
    });
    recalcTaskSum();
    calculFaiblesse();
    return true;
  }

  // =====================================================
  // ================== TABLEAU DE BORD ==================
  // =====================================================
  const PLAFOND_BARRES = 8;
  // Au-dela, on ne COMPTE plus des carres : on les estime a l'oeil.
  /* ⚠️ REVISION du 13/11 : le plafond valait 24, et une carto de 45
     activités — la taille courante — n'avait donc PAS de pile du tout,
     juste sa phrase. On ne compte pas 45 carrés un par un, mais on en voit
     la proportion d'un coup d'œil, et c'est ce qu'on vient y chercher. Les
     carrés rétrécissent avec le nombre (`tailleCarre`) ; au-delà, c'est une
     barre pleine largeur — compter n'a plus de sens, la proportion si. */
  const PLAFOND_PILE = 60;

  function tailleCarre(n){
    if (n <= 16) return 14;
    if (n <= 30) return 12;
    if (n <= 45) return 10;
    return 8;
  }

  /* ⚠️ Un ORDRE DE GRANDEUR ne se donne pas a l'heure pres : « ~ 2 499 h ? »
     se contredit lui-meme — le tilde annonce une approximation, le chiffre
     pretend le contraire. On garde deux chiffres significatifs, jamais moins
     que l'unite. Ecrit UNE fois : le grand chiffre et le calcul qui
     l'explique doivent annoncer le meme nombre. */
  /* ⚠️ La carte 1 ecrit « 1 250 » et `fmtH` « 1249.5h » : deux chiffres
     pour la MEME grandeur, a deux centimetres l'un de l'autre. Tout ce qui
     parle de la charge en BLOC s'ecrit donc en heures entieres. */
  function fmtHr(min){
    if (min === null || min === undefined || isNaN(min)) return '\u2014';
    return nombre(Math.round(min / 60)) + '\u00a0h';
  }

  /* ⚠️ L'espace avant le % est une regle FRANCAISE : l'ecran anglais
     ecrivait « 5% of the load » juste a cote d'un « 4 % ». */
  function pourCent(n){
    return (L.lang === 'en') ? (n + '%') : (n + '\u202f%');
  }

  function ordreDeGrandeur(min){
    const h = (min || 0) / 60;
    if (h <= 0) return 0;
    const p = Math.pow(10, Math.max(0, Math.floor(Math.log10(h)) - 1));
    return Math.round(h / p) * p;
  }

  function fmtPhrase(cle, defaut, vals){
    let out = tl(cle, defaut);
    Object.keys(vals).forEach(k => { out = out.split('{' + k + '}').join(vals[k]); });
    return out;
  }

  function barres(cible, items, repere){
    if (!cible) return;
    const vus = items.slice(0, PLAFOND_BARRES);
    const max = Math.max(repere || 0, ...vus.map(i => i.annuel_min), 1);
    cible.innerHTML = vus.map(it => {
      const p = Math.min(100, (it.annuel_min / max) * 100);
      // ⚠️ Le repere du temps plein est pose sur la MEME echelle que les
      // barres : ailleurs il ne voudrait rien dire.
      const trait = repere
        ? `<span class="tm-repere" style="left:${Math.min(100, (repere / max) * 100)}%"></span>` : '';
      return `<div class="tm-barre-l" data-ouvrir="${echap(it.ouvrir || '')}">
        <span class="tm-barre-nom" title="${echap(it.nom)}">${echap(it.nom)}</span>
        <span class="tm-barre-piste"><span class="tm-barre-in" style="width:${p}%"></span>${trait}</span>
        <span class="tm-barre-val">${fmtH(it.annuel_min)}</span>
      </div>`;
    }).join('');
    if (items.length > PLAFOND_BARRES) {
      cible.insertAdjacentHTML('beforeend',
        `<div class="tm-barre-plus">+ ${items.length - PLAFOND_BARRES}</div>`);
    }
  }

  /* Carte 2 · LA PART, ET SUR QUOI — chaque barre nomme SON tout.
     ⚠️ On n'additionne JAMAIS le travail refait et l'attente : le premier
     est du travail, comparable a la charge ; la seconde est du temps
     d'horloge, qui ne coute de travail a personne. Les sommer annoncait
     « 84 % de la charge » pour 5 % reels. */
  function partBarre(largeur, cls, gauche, droite){
    return `<div class="tm-part"><div class="p">`
      + `<i class="${cls}" style="width:${Math.max(0, Math.min(100, largeur))}%"></i></div>`
      + `<div class="q"><span>${gauche}</span><span>${droite}</span></div></div>`;
  }

  function rendreFaiblesses(d){
    const items = (d.faiblesses || {}).items || [];
    const travail = (d.faiblesses || {}).travail_min || 0;
    const attente = (d.faiblesses || {}).attente_min || 0;
    const charge = (d.charge || {}).annuel_min || 0;
    const pct = (v) => charge ? Math.round((v / charge) * 100) : null;
    updateKpi('tm-faib', items.length ? Math.round(travail / 60) : '\u2014');

    const parts = $('#tm-parts');
    if (parts) {
      if (!items.length) {
        parts.innerHTML = `<div class="tm-sous">${echap(tl('tm_faib_aucune', ''))}</div>`;
      } else if (!charge) {
        // ⚠️ Sans charge mesuree, une barre n'a aucun TOUT a nommer : on dit
        //    les deux natures en chiffres plutot qu'en proportions fausses.
        parts.innerHTML = `<div class="tm-sous">`
          + echap(fmtPhrase('tm_part_sans_charge', '', { h: fmtH(travail) })) + `</div>`;
      } else {
        parts.innerHTML =
          partBarre(pct(travail), '', echap(tl('tm_part_travail', '')),
                    `<b>${echap(fmtPhrase('tm_part_de', '',
                      { p: pct(travail), h: fmtHr(charge) }))}</b>`)
          + (attente ? partBarre(pct(attente), 'horloge',
                    echap(fmtPhrase('tm_part_attente', '', { h: fmtH(attente) })),
                    `<b>${echap(fmtPhrase('tm_part_de', '',
                      { p: pct(attente), h: fmtHr(charge) }))}</b>`) : '');
      }
    }

    /* Ce qu'on GAGNERAIT a lever ces faiblesses — le bloc portait avant une
       regle d'arithmetique, qui n'apprenait rien a personne.
       ⚠️ Deux tournures : sans attente, la seconde moitie de la phrase
       parlerait de zero. Et le singulier ne se devine pas du pluriel. */
    const gain = $('#tm-gain');
    if (gain) {
      const hj = (d.calendrier || {}).hours_per_day || 7;
      const j = Math.round((hj ? (travail / 60) / hj : 0) * 10) / 10;
      if (!items.length || !travail) gain.innerHTML = '';
      else {
        /* \u26a0\ufe0f Les JOURS, pas les heures : \u00ab 61,2 h \u00bb est abstrait, \u00ab 8,7 jours \u00bb
           se compare a une semaine de travail. C'est tout l'interet du bloc.
           \u26a0\ufe0f Et l'accord ne se devine pas d'une langue a l'autre : le francais
           met au singulier sous 2 (\u00ab 1,5 jour \u00bb), l'anglais au pluriel des
           qu'on quitte 1 (\u00ab 0.8 days \u00bb). */
        const unite = (L.lang === 'en' ? (j === 1) : (j < 2))
          ? 'tm_unite_jour' : 'tm_unite_jours';
        const cle = (attente ? 'tm_gain_att' : 'tm_gain') + (items.length === 1 ? '_1' : '');
        gain.innerHTML = fmtPhrase(cle, '', {
          n: items.length,
          j: '<b>' + nombre(j) + '\u00a0' + echap(tl(unite, '')) + '</b>',
          h: '<b>' + fmtH(attente) + '</b>' });
      }
    }

    const apercu = $('#tm-faib-liste');
    if (apercu) {
      const max = Math.max(1, ...items.map(f => f.travail_annuel_min));
      apercu.innerHTML = items.slice(0, 3).map(f => `
        <div class="tm-faib-l">
          <span class="tm-faib-nom" title="${echap(f.nom || f.activite)}">${echap(f.nom || f.activite)}</span>
          <span class="tm-faib-barre" style="width:${Math.max(6, (f.travail_annuel_min / max) * 46)}px"></span>
          <span class="tm-faib-val">${fmtH(f.travail_annuel_min)}</span>
          <span class="tm-faib-pct">${pct(f.travail_annuel_min) == null ? '' : pourCent(pct(f.travail_annuel_min))}</span>
        </div>`).join('');
    }

  }

  /* ─────────────────── « Vos analyses » ───────────────────
     Trois rendus séparés, chacun avec son accordéon, son renommage en place
     et sa suppression ligne à ligne — et pourtant « on ne peut pas modifier
     une analyse ». Un seul rendu désormais : des lignes denses, et un clic
     qui ouvre l'analyse dans l'écran de saisie, où tout est modifiable par
     construction. */
  const LISTES = {
    projet:    { cible: '#tm-l-projet',    suppr: (id) => '/temps/api/project/' + id,
                 cle: 'del_project', defaut: 'Supprimer ce projet ?' },
    activite:  { cible: '#tm-l-activite',  suppr: (id) => '/temps/api/activity_workload/' + id,
                 cle: 'del_activity_analysis', defaut: 'Supprimer cette analyse ?' },
    role:      { cible: '#tm-l-role',      suppr: (id) => '/temps/api/role_analysis/' + id,
                 cle: 'del_role_analysis', defaut: 'Supprimer cette analyse ?' },
    faiblesse: { cible: '#tm-l-faiblesse', suppr: (id) => '/temps/api/weakness/' + id,
                 cle: 'del_faiblesse', defaut: 'Supprimer cette faiblesse ?' }
  };

  const MEMO_GRP = 'optiq.temps.groupes';

  function groupesOuverts(){
    try { return JSON.parse(localStorage.getItem(MEMO_GRP) || '[]'); }
    catch (_) { return []; }   // navigateur qui refuse le stockage
  }
  function memoriserGroupes(ouverts){
    try { localStorage.setItem(MEMO_GRP, JSON.stringify(ouverts)); } catch (_) {}
  }
  function appliquerGroupes(){
    const ouverts = groupesOuverts();
    $$('.tm-grp').forEach(g => g.classList.toggle('is-ouvert',
                                                  ouverts.indexOf(g.dataset.grp) >= 0));
  }
  $$('.tm-grp-tete').forEach(b => b.addEventListener('click', () => {
    const g = b.closest('.tm-grp');
    const ouvert = g.classList.toggle('is-ouvert');
    const liste = groupesOuverts().filter(x => x !== g.dataset.grp);
    if (ouvert) liste.push(g.dataset.grp);
    memoriserGroupes(liste);
  }));

  /* Deplier le groupe des analyses de ce type, et l'amener sous les yeux.
     ⚠️ Le defilement seul passe inapercu : le groupe se DESIGNE une seconde
     et demie (meme geste que les tuiles de la page Partage). */
  function montrerGroupe(type){
    const g = document.querySelector('.tm-grp[data-grp="' + type + '"]');
    if (!g) return;
    g.classList.add('is-ouvert');
    const liste = groupesOuverts().filter(x => x !== type);
    liste.push(type);
    memoriserGroupes(liste);
    g.scrollIntoView({ behavior: 'smooth', block: 'center' });
    g.classList.remove('est-pointe');
    void g.offsetWidth;        // sans quoi recliquer ne rejoue pas l'animation
    g.classList.add('est-pointe');
    setTimeout(() => g.classList.remove('est-pointe'), 1500);
  }

  function lignesDepuis(d){
    const acts = (n) => fmtPhrase('tm_acts', '{n} act.', { n: n });
    return {
      // ⚠️ Le MOIS en tête des pastilles : c'est ce qui distingue deux
      // analyses du même rôle, et sans lui la liste en montre deux
      // identiques sans dire laquelle est la plus récente.
      projet: (d.projets || []).map(p => ({
        id: p.id, nom: p.nom || tl('tab_project', 'Projet'),
        chips: [moisCourt(p.periode), acts(p.n_activites)], val: fmtH(p.charge_min) })),
      // ⚠️ Deux analyses de la même activité sur deux mois sont deux
      // TENTATIVES : seule la plus récente pèse dans la charge. La pastille le
      // DIT, sinon deux lignes de 1 h et 2 h sous un total de 2 h se lisent
      // comme une erreur de calcul.
      activite: (d.par_activite || []).map(a => ({
        id: a.id, nom: a.activite,
        chips: [moisCourt(a.periode), a.recurrence, '× ' + a.frequence,
                a.comptee === false ? tl('tm_remplacee', '') : ''],
        val: fmtH(a.annuel_min) })),
      // ⚠️ Une analyse générique n'a pas de mois : sa pastille le DIT, au
      // lieu de laisser un trou là où les autres portent « nov. ».
      role: (d.par_role || []).map(r => ({
        id: r.id, nom: r.nom || r.role,
        chips: [r.generique ? tl('tm_generique', '') : moisCourt(r.periode),
                r.role, acts(r.n_activites)],
        val: fmtH(r.annuel_min) })),
      faiblesse: ((d.faiblesses || {}).items || []).map(f => ({
        id: f.id, nom: f.nom || f.activite,
        chips: [moisCourt(f.periode), f.activite], val: fmtH(f.travail_annuel_min) }))
    };
  }

  function rendreAnalyses(d){
    const paquets = lignesDepuis(d);
    Object.keys(LISTES).forEach(type => {
      const items = paquets[type] || [];
      updateKpi('tm-g-n-' + type, items.length);
      const cible = $(LISTES[type].cible);
      if (!cible) return;
      cible.innerHTML = items.length
        ? items.map(it => `
            <div class="tm-ligne" tabindex="0" role="button"
                 data-type="${type}" data-id="${it.id}" title="${echap(it.nom)}">
              <span class="tm-ligne-nom">${echap(it.nom)}</span>
              <span class="tm-ligne-chips">${it.chips.filter(Boolean)
                  .map(c => `<em>${echap(c)}</em>`).join('')}</span>
              <span class="tm-ligne-val">${it.val}</span>
              <button type="button" class="tm-ligne-x"
                      title="${echap(tl('del_ok', 'Supprimer'))}">
                <i class="fa-solid fa-trash"></i></button>
            </div>`).join('')
        : `<div class="tm-grp-vide">${echap(tl('tm_vide_grp', ''))}</div>`;

      $$('.tm-ligne', cible).forEach(l => {
        const ouvrir = () => ouvrirPourModifier(l.dataset.type,
                                                parseInt(l.dataset.id, 10),
                                                l.querySelector('.tm-ligne-nom').textContent);
        l.addEventListener('click', (e) => {
          if (e.target.closest('.tm-ligne-x')) return;
          ouvrir();
        });
        // Au clavier : une ligne qui s'ouvre au clic doit s'ouvrir à Entrée.
        l.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ouvrir(); }
        });
        l.querySelector('.tm-ligne-x').onclick = async (e) => {
          e.stopPropagation();
          const cfg = LISTES[l.dataset.type];
          if (!(await confirmDel(cfg.cle, cfg.defaut))) return;
          const r = await fetch(cfg.suppr(l.dataset.id), { method: 'DELETE' });
          if ((await r.json()).ok) {
            // On quitte la modification si c'est CELLE-LÀ qu'on supprimait.
            if (edition && edition.type === l.dataset.type
                && String(edition.id) === l.dataset.id) sortirEdition();
            await chargerTableauDeBord();
          }
        };
      });
    });
    appliquerGroupes();
  }

  async function chargerTableauDeBord(){
    let d;
    try {
      const r = await fetch('/temps/api/tableau_de_bord');
      d = await r.json();
    } catch (_) { return; }
    if (!d || !d.ok) return;

    const c = d.calendrier || {};
    /* ⚠️ Les trois valeurs sont la BASE de tous les chiffres de l'écran :
       elles vivaient dans une ligne de 12 px sous le titre. Trois pastilles,
       remplies DANS l'ordre du gabarit — semaines, jours, heures. */
    const base = $('#tm-base');
    if (base) {
      const vals = [c.weeks_per_year, c.days_per_week, c.hours_per_day];
      base.querySelectorAll('.tm-cal-i > b').forEach((b, i) => {
        b.textContent = vals[i] != null ? nombre(vals[i]) : '\u2014';
      });
    }

    // — Carte 1 · DEUX ÉTAGES : le total, les trois rythmes, puis ce qu'il couvre
    const an = (d.charge || {}).annuel_min || 0;
    const couv = d.couverture || { chiffrees: 0, total: 0 };
    updateKpi('tm-charge', an ? nombre(Math.round(an / 60)) : '\u2014');
    updateKpi('tm-charge-mois', an ? fmtH(d.charge.mensuel_min) : '\u2014');
    updateKpi('tm-charge-sem', an ? fmtH(d.charge.hebdo_min) : '\u2014');
    updateKpi('tm-charge-jour', an ? fmtH(d.charge.quotidien_min) : '\u2014');
    /* La couverture se COMPTE en carres : une jauge a moitie pleine se lit
       « a moitie fait ».
       ⚠️ Au-dela de PLAFOND_PILE on ne compte plus, on estime : la pile
       cede alors la place a une barre, qui dit la meme proportion. */
    const pile = $('#tm-pile');
    if (pile) {
      const n = couv.total || 0;
      pile.classList.toggle('est-barre', n > PLAFOND_PILE);
      if (!n) pile.innerHTML = '';
      else if (n > PLAFOND_PILE) {
        const p = Math.max(0, Math.min(100, (couv.chiffrees / n) * 100));
        pile.innerHTML = `<i style="width:${p.toFixed(2)}%"></i>`;
      } else {
        pile.style.setProperty('--pile-sq', tailleCarre(n) + 'px');
        pile.innerHTML = Array.from({ length: n },
          (_, i) => `<b class="${i < couv.chiffrees ? '' : 'vide'}"></b>`).join('');
      }
    }
    const pileL = $('#tm-pile-l');
    if (pileL) {
      // ⚠️ Trois phrases, pas une : « 0 des 12 sont chiffrees » se lit mal,
      //    et « le total ne porte que sur elles » est faux quand tout l'est.
      const cle = !couv.total ? null
                : (!couv.chiffrees ? 'tm_pile_rien'
                : (couv.chiffrees >= couv.total ? 'tm_pile_tout' : 'tm_pile'));
      pileL.textContent = cle
        ? fmtPhrase(cle, '', { n: couv.chiffrees, t: couv.total }) : '';
    }

    rendreFaiblesses(d);
    rendreAnalyses(d);

    // — Carte 3 · L'ORDRE DE GRANDEUR
    const reste = Math.max(0, couv.total - couv.chiffrees);
    const manquent = couv.a_chiffrer || [];
    /* ⚠️ L'estimation n'a de sens que s'il reste quelque chose a chiffrer ET
       qu'au moins une activite est mesuree : sans moyenne il n'y a rien a
       extrapoler. Sinon la carte retombe sur le COMPTE de ce qui manque. */
    const aEstim = couv.ordre_min != null && reste > 0;
    $('#tm-estim')?.classList.toggle('hidden', !aEstim);
    const sur = $('#tm-couv-sur');
    if (aEstim) {
      updateKpi('tm-couv-nb', '~\u202f' + nombre(ordreDeGrandeur(couv.ordre_min)));
      if (sur) sur.textContent = ' ' + tl('tm_h_estime', 'h ?');
    } else {
      updateKpi('tm-couv-nb', reste);
      if (sur) sur.textContent = ' ' + fmtPhrase('tm_couv_sur', '/ {t}', { t: couv.total });
    }

    const duo = $('#tm-duo'), duoL = $('#tm-duo-l');
    if (duo && duoL) {
      if (!aEstim) { duo.innerHTML = ''; duoL.innerHTML = ''; }
      else {
        const p = Math.max(0, Math.min(100, (an / couv.ordre_min) * 100));
        duo.innerHTML = `<i class="m" style="width:${p}%"></i>`
                      + `<i class="u2" style="width:${100 - p}%"></i>`;
        duoL.innerHTML =
          `<span>${echap(tl('tm_mesure', ''))}<b>${fmtHr(an)}</b></span>`
          + `<span style="text-align:right">${echap(tl('tm_estime', ''))}`
          + `<span class="q2">+\u00a0${fmtHr(couv.estime_min)}</span></span>`;
      }
    }

    const cbase = $('#tm-couv-base');
    if (cbase) {
      // ⚠️ Trois phrases, pas une : « ne porte que sur 0 activites » ne veut
      // rien dire, et au pluriel en plus.
      if (reste === 0) cbase.textContent = tl('tm_couv_tout', '');
      else if (!couv.chiffrees) cbase.textContent = tl('tm_couv_aucune', '');
      else cbase.textContent = '';
    }

    /* Le CALCUL ecrit : d'ou vient le chiffre. « Ce n'est pas une mesure »
       demandait de croire sur parole ; la moyenne appliquee a chacune des
       activites sans duree se verifie. */
    const calc = $('#tm-calcul');
    if (calc) {
      // ⚠️ « chacune des 1 activités sans durée » : le singulier a sa phrase.
      calc.innerHTML = aEstim ? fmtPhrase(
        reste === 1 ? 'tm_ordre_calc_1' : 'tm_ordre_calc', '', {
        n: couv.chiffrees, r: reste,
        m: '<b>' + fmtHr(couv.moyenne_min) + '</b>',
        e: '<b>+\u00a0' + fmtHr(couv.estime_min) + '</b>',
        o: '~\u202f' + nombre(ordreDeGrandeur(couv.ordre_min)) + '\u00a0h' }) : '';
    }

    const bouton = $('#tm-btn-couv');
    bouton?.classList.toggle('hidden', reste === 0);
    if (bouton && manquent.length) {
      // Le bouton NOMME ce qu'il va ouvrir : « les suivantes » ne disait pas
      // lesquelles, ni ou on atterrissait.
      updateKpi('tm-btn-couv-txt',
                fmtPhrase('tm_couv_btn_nom', '{nom}', { nom: manquent[0].nom }));
      bouton.onclick = () => ouvrirNeuve('activite', manquent[0].id);
    }

    // — Ce que chaque analyse contient deja
    updateKpi('tm-n-projet',    (d.projets || []).length);
    updateKpi('tm-n-activite',  (d.par_activite || []).length);
    updateKpi('tm-n-role',      (d.par_role || []).length);
    updateKpi('tm-n-faiblesse', ((d.faiblesses || {}).items || []).length);

    // — Carte 4 · LA PHRASE, puis les roles pour la verifier
    // ⚠️ Les analyses GÉNÉRIQUES sont ÉCARTÉES ici, et seulement ici : cette
    // carte compare des poids entre eux (« le rôle le plus chargé »), et un
    // poids générique n'est pas de la même grandeur qu'un poids mensuel.
    // La liste « Vos analyses », elle, les montre — on doit pouvoir les
    // rouvrir.
    const roles = (d.par_role || []).filter(r2 => !r2.generique).map(r2 => ({
      nom: r2.role || r2.nom, annuel_min: r2.annuel_min }));
    const plein = d.plein_temps_min || 0;
    const phr = $('#tm-role-phrase');
    if (phr) {
      /* ⚠️ La phrase ne s'ecrit JAMAIS d'avance : un role peut depasser le
         temps plein, et il peut n'y en avoir qu'un — « le plus charge »
         n'aurait alors aucun sens. Trois tournures, choisies sur les
         chiffres. */
      const top = roles.slice().sort((a, b) => b.annuel_min - a.annuel_min)[0];
      if (!top || !plein) phr.innerHTML = '';
      else {
        const p = Math.round((top.annuel_min / plein) * 100);
        const cle = p >= 100 ? 'tm_role_ph_sur'
                  : (roles.length === 1 ? 'tm_role_ph_1' : 'tm_role_ph');
        phr.innerHTML = fmtPhrase(cle, '', {
          nom: '<b>' + echap(top.nom) + '</b>', p: p });
      }
    }
    barres($('#tm-role-liste'), roles, plein);
    /* ⚠️ L'état vide est un BLOC du gabarit, pas une ligne grise injectée
       en haut d'une carte haute : on la lisait comme un défaut de
       chargement, et elle ne disait pas quoi faire. */
    const vide = $('#tm-role-vide');
    if (vide) vide.hidden = roles.length > 0;

    // — Carte 5 · LE CUMUL : une seule barre de 100 %
    rendreCumul((d.par_activite || []).slice()
                  .sort((a, b) => b.annuel_min - a.annuel_min));
  }

  /* Les barres d'avant, mises a l'echelle du MAXIMUM, faisaient paraitre les
     trois premieres activites presque egales. Une seule barre de 100 %
     montre qu'elles font presque tout.
     ⚠️ Au-dela de TEINTES.length - 1 segments nommes, la queue est reunie
     en un dernier segment : six cents activites donneraient six cents traits
     d'un pixel et une legende illisible. */
  /* ⚠️ La rampe S'ÉTALE sur le nombre de segments. Figée à six teintes,
     trois activités n'en prenaient que les trois premières — trois violets
     voisins, dont on ne distinguait pas les segments. On interpole donc le
     long de la rampe entière : deux valeurs prennent ses deux bouts, six la
     parcourent lentement. Plus il y en a, plus le dégradé est progressif. */
  const RAMPE = ['#4c1d95', '#6d28d9', '#8b5cf6', '#c4b5fd', '#e9e2fd'];
  const MAX_SEGMENTS = 6;

  function _lire(hex){
    return [1, 3, 5].map(i => parseInt(hex.substr(i, 2), 16));
  }
  function _ecrire(rgb){
    return '#' + rgb.map(c => Math.round(c).toString(16).padStart(2, '0')).join('');
  }
  function teintes(n){
    if (n <= 1) return [RAMPE[0]];
    const bouts = RAMPE.map(_lire);
    return Array.from({ length: n }, (_, i) => {
      const p = (i / (n - 1)) * (bouts.length - 1);
      const k = Math.min(bouts.length - 2, Math.floor(p)), f = p - k;
      return _ecrire(bouts[k].map((c, j) => c + (bouts[k + 1][j] - c) * f));
    });
  }

  function rendreCumul(acts){
    const barre = $('#tm-cumul'), leg = $('#tm-cumul-leg');
    const sub = $('#tm-act-sub');
    const total = acts.reduce((s, a) => s + (a.annuel_min || 0), 0);
    if (!barre || !leg) return;
    if (!acts.length || !total) {
      barre.innerHTML = ''; leg.innerHTML = '';
      if (sub) sub.textContent = '';
      if ($('#tm-cumul-leg')) leg.innerHTML =
        `<div class="muted">${tl('tm_vide_act', '')}</div>`;
      return;
    }
    /* ⚠️ Avec six activites pour six teintes, la sixieme devenait
       « + 1 autres » : on ne reunit une queue que si elle contient PLUS d'une
       activite — sinon autant la nommer. */
    const nommees = acts.length <= MAX_SEGMENTS
      ? acts.length : MAX_SEGMENTS - 1;
    const reste = acts.slice(nommees);
    const palette = teintes(nommees + (reste.length ? 1 : 0));
    const vus = acts.slice(0, nommees).map((a, i) => ({
      nom: a.activite, min: a.annuel_min, teinte: palette[i] }));
    if (reste.length) vus.push({
      nom: fmtPhrase(reste.length === 1 ? 'tm_cumul_autre' : 'tm_cumul_autres',
                     '+ {n}', { n: reste.length }),
      min: reste.reduce((s, a) => s + (a.annuel_min || 0), 0),
      teinte: palette[palette.length - 1] });

    const part = (v) => (v / total) * 100;
    barre.innerHTML = vus.map(v =>
      `<i style="width:${part(v.min)}%;background:${v.teinte}" title="${echap(v.nom)}"></i>`).join('');
    leg.innerHTML = vus.map(v =>
      `<span><em style="background:${v.teinte}"></em>`
      + `<span class="nom" title="${echap(v.nom)}">${echap(v.nom)}</span>`
      + `<b>${pourCent(Math.round(part(v.min)))}</b></span>`).join('');
    if (sub) sub.textContent = fmtPhrase('tm_act_sub', '', { h: fmtHr(total) });
  }

  // ---------------------- INIT ------------------------  }

  /* ══ ARRIVER DE LA PAGE RH POUR PESER UN RÔLE ════════════════════════
     La zone « sans mesure » du damier y mène. Un rôle qu'on y clique est un
     rôle à peser : il arrive ici DÉJÀ choisi, ses activités chargées. Sans
     cela on retombait sur l'accueil, devant une liste déroulante qui porte
     tous les rôles de la carto et rien pour dire lequel on venait mesurer.

     ⚠️ L'écran s'ouvre DANS TOUS LES CAS, même quand le rôle n'est pas de
     cette carto : le message qui l'explique vit dans ce panneau, et laissé
     sur l'accueil il ne se verrait nulle part.
     ⚠️ Le rôle se pose APRÈS `ouvrirNeuve`, jamais avant : `viderSaisie`
     remet `#role-select` à vide et l'écraserait.
     ⚠️ Et l'adresse se nettoie : sinon un rafraîchissement rouvre la saisie
     par-dessus ce qu'on est en train d'écrire. */
  async function arriveeParURL() {
    const q = new URLSearchParams(location.search);
    if (q.get('analyse') !== 'role') return;
    const rid = q.get('role');
    history.replaceState(null, '', location.pathname);
    if (!rid) return;
    ouvrirNeuve('role');
    const sel = $('#role-select');
    if (!sel || !$$('#role-select option').some(o => o.value === String(rid))) {
      flashFeedback('role-feedback', false, tl('role_hors_carto', ''));
      return;
    }
    sel.value = String(rid);
    await loadRoleActivities(rid);
    recalcRoleTotals();
  }

  // ---------------------- INIT ------------------------
  (async () => {
    // ⚠️ Le mois d'abord : le bouton naît VIDE dans le gabarit (son libellé
    // vient d'`Intl`), et une analyse neuve décrit le mois COURANT.
    posePeriode(null);
    brancherMois();
    await loadCalendarParams();

    // Weakness: si la sous-page existe dans le DOM, init
    if ($('#subtab-faiblesse') || $('#fw-activity')) {
      // Construire le select activité de la faiblesse depuis la liste principale
      const fwAct = $('#fw-activity');
      if (fwAct && !fwAct.children.length) {
        const actOptions = $$('#act-activity option');
        if (actOptions.length) {
          fwAct.innerHTML = actOptions.map(o=>`<option value="${o.value}">${o.textContent}</option>`).join('');
        }
      }
    }

    await chargerTableauDeBord();

    // Prefill bloc Activité
    if ($('#act-activity') && $('#act-activity').value) {
      const r0 = await fetch(`/temps/api/activity_defaults/${$('#act-activity').value}`);
      const j0 = await r0.json();
      if (intact($('#act-duration'))) {
        $('#act-duration').value = parseFloat(j0.duration_minutes) || 0;
        $('#act-duration-unit').value = 'minutes';
      }
      majResultatActivite();
    }

    // Projet : une ligne par défaut au démarrage
    if ($$('#project-rows tr').length === 0 && $('#project-rows')) { addProjectRow(); recalcProjectTotals(); }

    // Rôle
    if ($('#role-select') && $('#role-select').value) {
      await loadRoleActivities($('#role-select').value);
      setTimeout(recalcRoleTotals, 0);
    }

    await arriveeParURL();
  })();

})();