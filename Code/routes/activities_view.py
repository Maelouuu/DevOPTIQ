# Code/routes/activities_view.py
import unicodedata
from flask import render_template, request, jsonify
from sqlalchemy import or_, desc, text
from .activities_bp import activities_bp
from Code.extensions import db
from Code.models.models import (Activities, Task, Link, Data, Performance, Role,
                                activity_roles, task_roles)

PAGE_SIZE    = 20
SPECIAL_SIZE = 10


def _sans_taches_demande():
    return (request.args.get('sans_taches') or '').strip() in ('1', 'true', 'on')


def _socle():
    """L'état du PREMIER REMPLISSAGE, pour le panneau en tête de page.

    ⚠️ Calculé par la ROUTE, pas par le processeur de contexte : le palier
    coûte quatre requêtes, et le processeur de contexte tourne au rendu de
    CHAQUE page — nav comprise, sur les quatorze écrans. Ce panneau ne vit
    que sur celui-ci.

    ⚠️ Et il ne coûte rien dans le cas normal : `etat` s'arrête avant le
    palier dès que le socle est validé, ou que la carto est privée.
    """
    try:
        from Code.models.models import Entity
        from Code.permissions import current_user
        from Code.socle_activites import etat as socle_etat
        return socle_etat(Entity.get_active(), current_user())
    except Exception as exc:
        # Un panneau qui tombe ne doit jamais emporter la page.
        print(f"[SOCLE] état illisible : {exc}")
        return None


def _de_la_carto(q):
    """Les activités que cette carto TIENT vraiment.

    ⚠️ Une activité `external` / `extco` — la forme HACHURÉE — appartient à
    une AUTRE carto : elle n'est posée ici que pour montrer d'où vient, ou où
    va, une donnée. Elle n'a dans cette entité ni tâche, ni garant, ni
    compétence. La lister, c'était montrer des coquilles vides (« l'apparition
    de deux activités supplémentaires dans la liste ??? ») et gonfler pour
    toujours le compteur « sans tâches », puisqu'elle n'en aura jamais ici.

    ⚠️ C'est la MÊME constante que le socle (`socle_activites.HORS_CARTO`) :
    deux listes de sous-types finiraient par diverger, et l'écran dirait
    alors autre chose que le palier.
    """
    from Code.socle_activites import HORS_CARTO
    return q.filter(db.or_(Activities.shape_subtype.is_(None),
                           Activities.shape_subtype.notin_(HORS_CARTO)))


def _cadrer(q, sans_taches):
    """⚠️ Le filtre ne peut PAS se faire en JS : la liste arrive par lots de
    20 et la recherche passe déjà par le serveur — on ne masquerait que ce qui
    est déjà à l'écran, et le compte serait faux."""
    q = _de_la_carto(q)
    if not sans_taches:
        return q
    sans = ~db.session.query(Task.id).filter(
        Task.activity_id == Activities.id).exists()
    return q.filter(sans)


def _compte_sans_taches():
    return _cadrer(Activities.for_active_entity(), True).count()


def _norm(s):
    """Normalise pour une recherche insensible à la casse ET aux accents.

    ILIKE/LIKE ne plient pas les accents (et sur SQLite, lower() ne traite que
    l'ASCII) : « ACTIVITÉ » ne matchait donc pas « Activité ». On compare des
    chaînes normalisées (accents retirés + casefold), de façon portable.
    """
    s = unicodedata.normalize('NFKD', s or '')
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return s.casefold()


@activities_bp.route('/view', methods=['GET'])
def view_activities():
    try:
        from Code.routes.task_link_assignments import ensure_table as _ensure_tla
        _ensure_tla()
    except Exception:
        pass

    activity_id = request.args.get('activity_id', type=int)
    # D'où vient l'activité épinglée ? Le bandeau doit le dire juste : on
    # arrivait ici depuis la page Rôles avec « sélectionnée depuis la carte ».
    origines = {'carto': 'act_list.selected_from_carto',
                'roles': 'act_list.selected_from_roles'}
    pinned_label = origines.get((request.args.get('from') or '').strip().lower(),
                                'act_list.selected')
    sans_taches   = _sans_taches_demande()
    n_sans_taches = _compte_sans_taches()
    base          = _cadrer(Activities.for_active_entity(), sans_taches)
    total         = base.count()

    if not total:
        return render_template('display_list.html', activity_data=[],
                               has_more=False, next_offset=0, total=0,
                               pinned_activity_id=None, pinned_label=pinned_label,
                               sans_taches=sans_taches, n_sans_taches=n_sans_taches,
                               socle=_socle())

    if activity_id:
        target = Activities.for_active_entity().filter(Activities.id == activity_id).first()
        others = (base.filter(Activities.id != activity_id)
                  .order_by(Activities.name)
                  .limit(SPECIAL_SIZE).all())
        to_load     = ([target] if target else []) + others
        next_offset = SPECIAL_SIZE
        others_total = total - (1 if target else 0)
        has_more     = others_total > SPECIAL_SIZE
    else:
        to_load     = base.order_by(Activities.name).limit(PAGE_SIZE).all()
        next_offset = PAGE_SIZE
        has_more    = total > PAGE_SIZE

    activity_data = _build_activity_data(to_load)
    return render_template('display_list.html',
                           activity_data=activity_data,
                           has_more=has_more,
                           next_offset=next_offset,
                           total=total,
                           pinned_activity_id=activity_id,
                           pinned_label=pinned_label,
                           sans_taches=sans_taches,
                           n_sans_taches=n_sans_taches,
                           socle=_socle())


@activities_bp.route('/view/sans-taches/compte', methods=['GET'])
def compte_sans_taches():
    """Le compteur du bouton « Activités sans tâches », relu après coup.

    ⚠️ Il est rendu par le serveur dans le gabarit, donc il ne bougeait plus
    une fois la page affichée : on ajoutait une tâche et le compte restait
    celui de l'arrivée — « il faut rafraîchir la page ». C'est pendant le
    PREMIER remplissage d'une entité qu'on le regarde le plus.
    """
    return jsonify({"n": _compte_sans_taches()})


@activities_bp.route('/view/more', methods=['GET'])
def view_activities_more():
    offset     = request.args.get('offset', PAGE_SIZE, type=int)
    exclude_id = request.args.get('exclude_id', type=int)

    q = _cadrer(Activities.for_active_entity(), _sans_taches_demande())
    q = q.order_by(Activities.name)
    if exclude_id:
        q = q.filter(Activities.id != exclude_id)

    total_filtered = q.count()
    more_acts      = q.offset(offset).limit(PAGE_SIZE).all()

    if not more_acts:
        return jsonify({'html': '', 'has_more': False, 'next_offset': offset})

    activity_data = _build_activity_data(more_acts)
    html          = render_template('activity_cards_partial.html', activity_data=activity_data)
    has_more      = (offset + len(more_acts)) < total_filtered

    return jsonify({
        'html':        html,
        'has_more':    has_more,
        'next_offset': offset + len(more_acts),
    })


@activities_bp.route('/view/search', methods=['GET'])
def search_activities():
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify({'html': '', 'count': 0})
    qn = _norm(q)
    base = _cadrer(Activities.for_active_entity(), _sans_taches_demande())
    matches = [a for a in base.order_by(Activities.name).all()
               if qn in _norm(a.name)]
    activity_data = _build_activity_data(matches)
    html = render_template('activity_cards_partial.html', activity_data=activity_data)
    return jsonify({'html': html, 'count': len(matches)})


# ─── Batch loader ─────────────────────────────────────────────────────────────

def roles_par_tache(activity_ids):
    """Les rôles de chaque tâche des activités données, en UNE requête.

    Rend `{str(task_id): [{'id','name','status'}, …]}`.

    ⚠️⚠️ Ces badges étaient remplis par un `<script>` inline posé PAR TÂCHE
    dans `tasks_partial.html`, sur `DOMContentLoaded`. Or la liste des
    activités arrive par lots de 20, et « charger plus » comme la recherche
    injectent leur HTML par `insertAdjacentHTML` / `innerHTML` : un `<script>`
    inséré ainsi n'est JAMAIS exécuté — et l'événement a de toute façon déjà
    eu lieu. Toute activité au-delà de la vingtième, ou atteinte par la
    recherche, n'affichait donc AUCUN badge de rôle, alors que la ligne est
    bien en base. D'où le symptôme rapporté : on ajoute un rôle, il paraît
    (le JS, lui, relit le serveur), on recharge, il a disparu.

    ⚠️ Cadrée par un JOIN sur l'ACTIVITÉ, jamais par un `IN (…)` d'ids de
    TÂCHES : vingt activités en portent des centaines, et SQLite borne le
    nombre de paramètres.

    ⚠️ Une SEULE lecture pour les deux rendus — la liste complète et le
    partial que `/tasks/<id>/render` renvoie après un ajout : deux requêtes
    finiraient par ne plus dire la même chose du même badge.
    """
    if not activity_ids:
        return {}
    par_tache = {}
    for row in db.session.execute(
        db.select(task_roles.c.task_id, Role.id, Role.name, task_roles.c.status)
        .join(Role, Role.id == task_roles.c.role_id)
        .join(Task, Task.id == task_roles.c.task_id)
        .where(Task.activity_id.in_(activity_ids))
        .order_by(Role.name)
    ).fetchall():
        par_tache.setdefault(str(row[0]), []).append(
            {'id': row[1], 'name': row[2], 'status': row[3]})
    return par_tache


def _build_activity_data(activities):
    """Batch-load tasks, links and metadata for the given Activity objects."""
    if not activities:
        return []

    activity_ids = [a.id for a in activities]
    act_set      = set(activity_ids)
    act_by_id    = {a.id: a for a in activities}

    # Tâches
    all_tasks = db.session.query(Task).filter(
        Task.activity_id.in_(activity_ids)
    # `id` en dernier critere : a `order` egal, l'ordre doit rester le meme
    # d'un affichage a l'autre (sinon la tache modifiee change de place).
    ).order_by(Task.activity_id, Task.order.asc().nullsfirst(), Task.id).all()
    tasks_by_act = {}
    for t in all_tasks:
        tasks_by_act.setdefault(t.activity_id, []).append(t)

    roles_by_task = roles_par_tache(activity_ids)

    # Liens entrants
    all_incoming = db.session.query(Link).filter(
        or_(Link.target_activity_id.in_(activity_ids),
            Link.target_data_id.in_(activity_ids))
    ).all()
    incoming_by_act = {}
    for lk in all_incoming:
        key = lk.target_activity_id if lk.target_activity_id in act_set else lk.target_data_id
        if key in act_set:
            incoming_by_act.setdefault(key, []).append(lk)

    # Liens sortants
    all_outgoing = db.session.query(Link).filter(
        or_(Link.source_activity_id.in_(activity_ids),
            Link.source_data_id.in_(activity_ids))
    ).all()
    outgoing_by_act = {}
    for lk in all_outgoing:
        key = lk.source_activity_id if lk.source_activity_id in act_set else lk.source_data_id
        if key in act_set:
            outgoing_by_act.setdefault(key, []).append(lk)

    # Résolution des noms référencés par les liens
    ref_act_ids  = set()
    ref_data_ids = set()
    for lk in all_incoming + all_outgoing:
        for fid in (lk.source_activity_id, lk.target_activity_id):
            if fid and fid not in act_by_id:
                ref_act_ids.add(fid)
        for fid in (lk.source_data_id, lk.target_data_id):
            if fid:
                ref_data_ids.add(fid)
    ref_acts = dict(act_by_id)
    if ref_act_ids:
        for a in Activities.query.filter(Activities.id.in_(list(ref_act_ids))).all():
            ref_acts[a.id] = a
    ref_data = {}
    if ref_data_ids:
        for d in Data.query.filter(Data.id.in_(list(ref_data_ids))).all():
            ref_data[d.id] = d

    # Garants
    garant_by_act = {}
    if activity_ids:
        from sqlalchemy import select as sa_select, func as sa_func
        garant_rows = db.session.execute(
            sa_select(activity_roles.c.activity_id, Role.id, Role.name)
            .join(Role, activity_roles.c.role_id == Role.id)
            .where(activity_roles.c.activity_id.in_(activity_ids))
            .where(sa_func.lower(activity_roles.c.status) == 'garant')
        ).fetchall()
        for row in garant_rows:
            garant_by_act[row[0]] = {"id": row[1], "name": row[2]}

    # Task-link assignments
    tla_by_task = {}
    try:
        id_list = ','.join(str(i) for i in activity_ids)
        tla_rows = db.session.execute(text(f"""
            SELECT tla.link_id, tla.task_id, tla.direction
            FROM task_link_assignments tla
            JOIN tasks t ON t.id = tla.task_id
            WHERE t.activity_id IN ({id_list})
        """)).fetchall()
        for row in tla_rows:
            tla_by_task.setdefault(str(row[1]), {})[row[2]] = row[0]
    except Exception:
        db.session.rollback()

    # Helpers de résolution (sans requête)
    def _act_name(fid):
        a = ref_acts.get(fid)
        return a.name if a else '[Activité inconnue]'

    def _data_name(fid):
        d = ref_data.get(fid)
        return d.name if d else '[Data inconnue]'

    def _resolve_source(lk):
        if lk.source_activity_id: return _act_name(lk.source_activity_id)
        if lk.source_data_id:     return _data_name(lk.source_data_id)
        lbl = getattr(lk, 'cross_carto_label', None)
        if lbl: return f"[{lbl}] {lk.description or ''}"
        return '[Source ?]'

    def _resolve_target(lk):
        if lk.target_activity_id: return _act_name(lk.target_activity_id)
        if lk.target_data_id:     return _data_name(lk.target_data_id)
        lbl = getattr(lk, 'cross_carto_label', None)
        if lbl: return f"[{lbl}] {lk.description or ''}"
        return '[Cible ?]'

    def _resolve_data_name(lk):
        did = lk.source_data_id
        if did:
            d = ref_data.get(did)
            return d.name if d else (lk.description or '[Data sans nom]')
        if getattr(lk, 'cross_carto_label', None):
            return 'Flux externe'
        return lk.description or '[Data inconnue]'

    # Assemblage
    activity_data = []
    for activity in activities:
        aid = activity.id

        incoming_list = []
        for lk in incoming_by_act.get(aid, []):
            incoming_list.append({
                'type':               resolve_data_type(lk, incoming=True),
                'data_name':          _resolve_data_name(lk),
                'source_name':        _resolve_source(lk),
                'link_id':            lk.id,
                'cross_carto_label':  getattr(lk, 'cross_carto_label', None),
                'choice_label':       getattr(lk, 'choice_label', None),
            })

        outgoing_list = []
        for lk in outgoing_by_act.get(aid, []):
            perf_obj = lk.performance
            outgoing_list.append({
                'type':               resolve_data_type(lk, incoming=False),
                'data_name':          _resolve_data_name(lk),
                'target_name':        _resolve_target(lk),
                'link_id':            lk.id,
                'cross_carto_label':  getattr(lk, 'cross_carto_label', None),
                'choice_label':       getattr(lk, 'choice_label', None),
                'performance': {
                    'id': perf_obj.id, 'name': perf_obj.name,
                    'description': perf_obj.description
                } if perf_obj else None,
            })

        link_lookup = {}
        for c in incoming_list:
            link_lookup[(c['link_id'], 'incoming')] = {'data_name': c['data_name'], 'conn_type': c['type']}
        for c in outgoing_list:
            link_lookup[(c['link_id'], 'outgoing')] = {'data_name': c['data_name'], 'conn_type': c['type']}

        tasks = tasks_by_act.get(aid, [])
        task_conn_map = {}
        for t in tasks:
            tid = str(t.id)
            if tid in tla_by_task:
                task_conn_map[tid] = {}
                for direction, link_id in tla_by_task[tid].items():
                    info = link_lookup.get((link_id, direction), {'data_name': '?', 'conn_type': ''})
                    task_conn_map[tid][direction] = {
                        'link_id':   link_id,
                        'data_name': info['data_name'],
                        'conn_type': info['conn_type'],
                    }

        activity_data.append({
            'activity':      activity,
            'tasks':         tasks,
            'incoming':      incoming_list,
            'outgoing':      outgoing_list,
            'garant':        garant_by_act.get(aid),
            'constraints':   activity.constraints,
            'competencies':  activity.competencies,
            'softskills':    activity.softskills,
            'savoirs':       activity.savoirs,
            'savoir_faires': activity.savoir_faires,
            'aptitudes':     activity.aptitudes,
            'task_conn_map': task_conn_map,
            # ⚠️ Clé = `str(task.id)`, comme `task_conn_map` : le gabarit
            # compare à `task.id`, que Jinja rend en texte.
            'task_roles_map': {str(t.id): roles_by_task.get(str(t.id), [])
                               for t in tasks},
        })

    return activity_data


# ─── Utilitaires ──────────────────────────────────────────────────────────────

def resolve_data_type(link, incoming=True):
    data_id = link.source_data_id
    if data_id:
        d_obj = Data.query.get(data_id)
        if d_obj and d_obj.type:
            return d_obj.type
    return link.type or "[type non défini]"
