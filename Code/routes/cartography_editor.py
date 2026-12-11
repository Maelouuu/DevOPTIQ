"""Blueprint OptiqCarto — éditeur de cartographie intégré à OptiqFluent.

La carto JSON de chaque entité est stockée en base de données (colonne
Entity.optiqcarto_data) pour survivre aux redémarrages Cloud Run.
Le fichier VSDX reste sur disque (upload ponctuel, non critique).
"""
import io
import json
import os
import re
import tempfile
from datetime import datetime
from types import SimpleNamespace

from flask import (
    Blueprint,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from Code.extensions import db
from Code.translations import t as _t
from Code.ai_key import get_openai_key
from Code.prompts import get_prompt, prompts_available
from Code.models.models import (
    Activities, ActivityTechnicalDomain, CartoCalque, CompetencyEvaluation,
    CrossCartoLiaison, Data, Entity, Link, NoteEvaluation, PalierPerformance,
    ResultCapabilityLink, ResultDiagnostic, Role, RoleActivityDomainRequirement,
    Task, TimeAnalysis, TimeProjectLine, TimeRoleLine, TimeRoleAnalysis,
    TimeWeakness, UserRole, activity_roles, task_roles, task_tools,
)

cartography_editor_bp = Blueprint("cartography_editor", __name__, url_prefix="/cartography")

# Import différé pour éviter les imports circulaires au démarrage
def _get_inject_extco():
    from Code.routes.activities_map import _inject_extco_shapes_in_origin_carto
    return _inject_extco_shapes_in_origin_carto

# Répertoire de base des entités (pour les fichiers VSDX uploadés)
_ENTITIES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "Code", "static", "entities"
)


def _require_auth():
    return bool(session.get("user_email"))


def _get_active_entity():
    """Entité active — la sienne, ou une carto commune ouverte à ses rôles."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    entity = Entity.get_active(user_id)
    if entity:
        return entity
    # Repli historique : la dernière entité créée par ce compte.
    return Entity.query.filter_by(owner_id=user_id).order_by(Entity.id.desc()).first()


def _has_carto(entity) -> bool:
    """Retourne True si l'entité a une carto OptiqCarto enregistrée en base."""
    return bool(entity and entity.optiqcarto_data)


def _vsdx_path(entity):
    if not entity.vsdx_filename:
        return None
    candidates = [
        os.path.join(_ENTITIES_DIR, f"entity_{entity.id}", "connections.vsdx"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                     "Code", entity.vsdx_filename),
        entity.vsdx_filename,
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


# ─────────────────────────────────────────────
# PAGES
# ─────────────────────────────────────────────

@cartography_editor_bp.route("/viewer")
def viewer():
    if not _require_auth():
        return ("", 403)

    # Paramètre optionnel pour prévisualiser la carto d'une autre entité
    preview_entity_id = request.args.get('entity_id', type=int)
    if preview_entity_id:
        entity = Entity.query.get(preview_entity_id)
    else:
        entity = _get_active_entity()

    has_optiqcarto = _has_carto(entity)
    has_vsdx = bool(entity and _vsdx_path(entity))
    entity_name = entity.name if entity else ""

    active_calque_id   = None
    active_calque_name = ''
    if not preview_entity_id:
        active_calque_id   = session.get('active_calque_id')
        active_calque_name = session.get('active_calque_name', '')
        if active_calque_id and entity:
            cal = CartoCalque.query.filter_by(id=active_calque_id, entity_id=entity.id).first()
            if not cal:
                active_calque_id = None
                active_calque_name = ''

    from Code.translations import TRANSLATIONS
    lang = session.get('lang', 'fr')

    return render_template(
        "cartography_viewer.html",
        entity_name=entity_name,
        entity_id=entity.id if entity else None,
        has_optiqcarto=has_optiqcarto,
        has_vsdx=has_vsdx,
        active_calque_id=active_calque_id,
        active_calque_name=active_calque_name,
        i18n_data=TRANSLATIONS.get(lang, TRANSLATIONS['fr']),
        # La mini map n'a de sens que là où ce viewer EST la vue principale de
        # l'écran : l'iframe de la page Carte, qui en occupe les deux tiers.
        # Avec `entity_id`, c'est la pop-up de prévisualisation d'une autre
        # carto — une vignette, où un plan n'aurait rien à piloter.
        minimap=not preview_entity_id,
    )


@cartography_editor_bp.route("/editor")
def editor():
    if not _require_auth():
        return redirect(url_for("auth.login"))

    entity = _get_active_entity()
    has_vsdx = False
    has_optiqcarto = False
    entity_name = ""
    entity_id = None

    if entity:
        entity_id = entity.id
        entity_name = entity.name or ""
        has_vsdx = bool(_vsdx_path(entity))
        has_optiqcarto = _has_carto(entity)

    active_calque_id = session.get('active_calque_id')
    if active_calque_id and entity:
        from Code.models.models import CartoCalque
        cal = CartoCalque.query.filter_by(id=active_calque_id, entity_id=entity.id).first()
        if not cal:
            active_calque_id = None

    from Code.translations import TRANSLATIONS
    lang = session.get('lang', 'fr')
    i18n_data = TRANSLATIONS.get(lang, TRANSLATIONS['fr'])

    from Code.carto_access import access_summary
    gouvernance = access_summary(entity)

    return render_template(
        "cartography_editor.html",
        entity_name=entity_name,
        entity_id=entity_id,
        has_vsdx=has_vsdx,
        has_optiqcarto=has_optiqcarto,
        active_calque_id=active_calque_id,
        i18n_data=i18n_data,
        governance=gouvernance,
    )


# ─────────────────────────────────────────────
# CARTO → DB SYNC HELPERS
# ─────────────────────────────────────────────

_ACTIVITY_TYPES = {'process'}  # 'special' = sous-activités visuelles, 'start-end' = renvois visuels
_BANDS_START_Y  = -200  # matches editor.js getBandForY()


def _get_band_for_y(bands, mid_y):
    """Return the band dict that contains mid_y, or None."""
    y = _BANDS_START_Y
    for band in bands:
        h = band.get('height', 180)
        if y <= mid_y < y + h:
            return band
        y += h
    return None


def _compute_removals(entity, new_diagram):
    """Dry-run: return names that would be deleted if new_diagram is saved."""
    new_shapes = new_diagram.get('shapes', [])
    new_bands  = new_diagram.get('bands',  [])

    act_shapes = [s for s in new_shapes if s.get('type') in _ACTIVITY_TYPES]
    renvoi_sids_cr = {str(s['id']) for s in new_shapes if s.get('type') == 'start-end'}
    new_shape_ids = {str(s['id']) for s in act_shapes}
    new_labels    = {(s.get('label') or '').strip() or f"Activité {s['id']}" for s in act_shapes}
    new_band_names = {(b.get('label') or '').strip() for b in new_bands}

    from Code.roles_communs import normalise
    from Code.roles_permanents import _bandes

    existing_acts  = Activities.query.filter_by(entity_id=entity.id).filter(
        Activities.shape_id.isnot(None)
    ).all()
    # Ce que la carto ENREGISTRÉE porte comme bandes : un rôle est commun à
    # l'entreprise, `entity_id` ne dit plus qui s'en sert.
    bandes_avant = _bandes(entity) or set()
    noms_bandes = {normalise(n) for n in new_band_names if n}

    # Cohérent avec _do_sync : une activité est supprimée seulement si
    # ni son shape_id ni son nom ne sont dans la nouvelle carto, ou si
    # elle était classée comme renvoi et une vraie activité du même nom existe.
    removed_activities = [a.name for a in existing_acts
                          if (a.shape_id not in new_shape_ids and a.name not in new_labels)
                          or (a.shape_id in renvoi_sids_cr and a.name in new_labels)]
    removed_roles      = [b for b in sorted(bandes_avant)
                          if b and normalise(b) not in noms_bandes]
    return {'removed_activities': removed_activities, 'removed_roles': removed_roles}


def _sync_carto_to_db(entity, diagram, ancien=None):
    """Full re-extraction: upsert activities, roles, links from the carto diagram.

    ⚠️ `ancien` est le diagramme TEL QU'IL ÉTAIT avant cette sauvegarde (dict
    ou JSON). Il ne sert qu'à une chose, et elle est essentielle : savoir si
    une activité a CHANGÉ DE BANDE. Sans lui, la carte réimpose le rôle de la
    bande comme garant à chaque passage — donc elle écrase ce qu'un humain a
    posé à la main, et détruit au passage le rôle devenu inutilisé.
    Les appelants qui n'ont pas d'état précédent (import, dépôt d'une copie,
    provisionnement) le laissent nul : là, les bandes font foi.
    """
    try:
        _do_sync(entity, diagram, ancien=ancien)
    except Exception:
        db.session.rollback()
        raise


def _do_sync(entity, diagram, ancien=None):
    shapes      = diagram.get('shapes',      [])
    bands       = diagram.get('bands',       [])
    connections = diagram.get('connections', [])

    # Renvois (circles, type 'start-end') are NOT activities — they are visual
    # redirects that reference an existing activity by name to avoid back-arrows.
    act_shapes    = [s for s in shapes if s.get('type') in _ACTIVITY_TYPES]
    renvoi_shapes = [s for s in shapes if s.get('type') == 'start-end']
    renvoi_sids   = {str(s['id']) for s in renvoi_shapes}
    # Labels of real activities (used to safely clean up mis-classified renvois)
    proper_labels = {(s.get('label') or '').strip() for s in act_shapes if s.get('label')}

    # ── Activities — préservation des données par correspondance nom+shape_id ──
    # Stratégie : shape_id en priorité (même shape modifiée), puis nom (ré-import
    # VSDX avec nouveaux IDs). Les activités matchées gardent toutes leurs données
    # liées (compétences, savoirs, HSC, évaluations…) car on ne détruit pas la
    # ligne DB — on met juste à jour shape_id et/ou name si besoin.
    existing_carto = Activities.query.filter_by(entity_id=entity.id).filter(
        Activities.shape_id.isnot(None)
    ).all()
    # Prefer real (non-renvoi) activities when multiple entries share the same name
    existing_by_sid  = {a.shape_id: a for a in existing_carto}
    existing_by_name = {}
    for a in existing_carto:
        name = a.name or ''
        if name not in existing_by_name or a.shape_id not in renvoi_sids:
            existing_by_name[name] = a

    new_shape_ids = {str(s['id']) for s in act_shapes}
    new_labels    = set()
    shape_to_act  = {}

    for s in act_shapes:
        sid       = str(s['id'])
        label     = (s.get('label') or '').strip()
        if not label:
            continue   # skip unnamed shapes — don't create placeholder "Activité {id}" records
        is_result = s.get('type') == 'special'
        subtype   = s.get('subtype') or 'normal'
        new_labels.add(label)

        if sid in existing_by_sid:
            act = existing_by_sid[sid]
            if act.name != label:                  act.name          = label
            if act.is_result != is_result:         act.is_result     = is_result
            if act.shape_subtype != subtype:       act.shape_subtype = subtype
        elif label in existing_by_name:
            act = existing_by_name[label]
            act.shape_id     = sid
            act.shape_subtype = subtype
            if act.is_result != is_result:         act.is_result     = is_result
        else:
            act = Activities(entity_id=entity.id, shape_id=sid,
                             name=label, is_result=is_result, shape_subtype=subtype)
            db.session.add(act)
        shape_to_act[sid] = act

    # Supprimer : absentes du shape_id ET du nom, OU anciennement classées comme renvoi
    # (shape_id correspond à un renvoi mais une vraie activité du même nom existe)
    acts_to_remove = [a for a in existing_carto
                      if (a.shape_id not in new_shape_ids and a.name not in new_labels)
                      or (a.shape_id in renvoi_sids and (a.name or '').strip() in proper_labels)]
    if acts_to_remove:
        remove_ids = [a.id for a in acts_to_remove if a.id]
        if remove_ids:
            # Supprimer les associations many-to-many
            db.session.execute(
                activity_roles.delete().where(activity_roles.c.activity_id.in_(remove_ids))
            )
            # ⚠️⚠️ Les associations des TÂCHES de ces activités. La cascade ORM
            # emporte bien les `Task` (`Activities.tasks`, delete-orphan), mais
            # `task_roles` n'est déclarée par AUCUNE relation : SQLAlchemy ne
            # sait pas que ces lignes existent, et PostgreSQL applique la clé
            # étrangère — la suppression échouait donc, la dérivation ENTIÈRE
            # était annulée, et la fiche survivait avec son garant, sa tâche,
            # son outil et son approbateur. C'est le défaut de recette du
            # 30/11, et son facteur est l'approbateur : un témoin sans ligne
            # `task_roles` se supprimait très bien.
            # ⚠️ Invisible pour la suite : SQLite n'applique pas les clés
            # étrangères. Le cliquet porte donc sur l'INVENTAIRE
            # (`test_179`), pas sur le comportement.
            task_ids = [t[0] for t in db.session.execute(
                db.select(Task.id).where(Task.activity_id.in_(remove_ids))
            ).all()]
            if task_ids:
                db.session.execute(
                    task_roles.delete().where(task_roles.c.task_id.in_(task_ids)))
                db.session.execute(
                    task_tools.delete().where(task_tools.c.task_id.in_(task_ids)))
            # ⚠️ La chaîne V1.1 — sept tables ajoutées au modèle APRÈS ce bloc,
            # et la liste est tenue à la main. Leur `activity_id` est NOT NULL :
            # elles ne peuvent pas survivre à l'activité. Et quatre d'entre
            # elles portent un `data_id` NOT NULL, donc elles passent AVANT
            # toute action sur `data`.
            for modele in (NoteEvaluation, PalierPerformance,
                           ResultCapabilityLink, ResultDiagnostic,
                           ActivityTechnicalDomain, RoleActivityDomainRequirement):
                modele.query.filter(
                    modele.activity_id.in_(remove_ids)
                ).delete(synchronize_session=False)
            # ⚠️ Les sorties MATÉRIALISÉES (une `Data` sans `shape_id`, ancrée
            # par `producer_activity_id`) se détachent, elles ne s'effacent
            # pas : la colonne est nullable, et effacer la ligne demanderait de
            # traiter tout ce qui porte un `data_id`. Une sortie détachée est
            # sans producteur, donc hors de portée d'`output_ids_en_bloc`.
            Data.query.filter(
                Data.producer_activity_id.in_(remove_ids)
            ).update({Data.producer_activity_id: None}, synchronize_session=False)
            # Supprimer les enregistrements non couverts par le cascade ORM
            CompetencyEvaluation.query.filter(
                CompetencyEvaluation.activity_id.in_(remove_ids)
            ).delete(synchronize_session=False)
            TimeProjectLine.query.filter(
                TimeProjectLine.activity_id.in_(remove_ids)
            ).delete(synchronize_session=False)
            TimeRoleLine.query.filter(
                TimeRoleLine.activity_id.in_(remove_ids)
            ).delete(synchronize_session=False)
            TimeWeakness.query.filter(
                TimeWeakness.activity_id.in_(remove_ids)
            ).delete(synchronize_session=False)
            CrossCartoLiaison.query.filter(
                (CrossCartoLiaison.extco_activity_id.in_(remove_ids)) |
                (CrossCartoLiaison.origin_activity_id.in_(remove_ids))
            ).delete(synchronize_session=False)
            # Nullifier les FK optionnelles
            TimeAnalysis.query.filter(
                TimeAnalysis.activity_id.in_(remove_ids)
            ).update({TimeAnalysis.activity_id: None}, synchronize_session=False)
            Link.query.filter(
                Link.source_activity_id.in_(remove_ids)
            ).update({Link.source_activity_id: None}, synchronize_session=False)
            Link.query.filter(
                Link.target_activity_id.in_(remove_ids)
            ).update({Link.target_activity_id: None}, synchronize_session=False)
    for act in acts_to_remove:
        db.session.delete(act)

    db.session.flush()  # obtenir les IDs des nouvelles activités

    from Code.roles_communs import (est_utilise, index_par_nom, normalise,
                                    role_par_nom)
    from Code.roles_permanents import est_permanent

    # ── Qui est GARANT, et ce qui ne doit PAS être réécrit ───────────────────
    # ⚠️ Lu sur TOUTES les activités de l'entité (pas seulement celles du
    # diagramme : le détachement des rôles, plus bas, les touche toutes) et sur
    # les seules lignes « Garant ». La table d'association porte d'autres
    # statuts, et le DELETE d'en bas les emportait tous.
    act_ids_entite = [a.id for a in Activities.query.filter_by(
        entity_id=entity.id).all() if a.id]
    cur_ar = {}
    if act_ids_entite:
        rows = db.session.execute(activity_roles.select().where(db.and_(
            activity_roles.c.activity_id.in_(act_ids_entite),
            db.func.lower(activity_roles.c.status) == 'garant'))).fetchall()
        for row in rows:
            cur_ar[row.activity_id] = row.role_id

    # La bande que chaque forme occupait AVANT cette sauvegarde. Reste vide
    # sans `ancien` — et les bandes font alors foi, comme à l'import.
    bandes_avant = {}
    vieux = ancien
    if isinstance(vieux, str):
        try:
            vieux = json.loads(vieux)
        except ValueError:
            vieux = None
    if isinstance(vieux, dict):
        vbands = vieux.get('bands') or []
        for s in (vieux.get('shapes') or []):
            if s.get('type') not in _ACTIVITY_TYPES:
                continue
            b = _get_band_for_y(vbands, s.get('y', 0) + s.get('h', 0) / 2)
            if b:
                bandes_avant[str(s.get('id'))] = normalise(
                    (b.get('label') or '').strip())

    # ── Rôles (bandes) — un rôle est COMMUN à l'entreprise ───────────────────
    # Une bande retrouve le rôle de l'entreprise qui porte son intitulé ; deux
    # cartos qui ont la bande « Achats » travaillent avec LE MÊME rôle.
    index_roles  = index_par_nom()
    new_band_names = {(b.get('label') or '').strip() for b in bands}
    band_to_role   = {}

    for band in bands:
        name = (band.get('label') or '').strip()
        if not name:
            continue
        band_to_role[band['id']] = role_par_nom(name, entity_id=entity.id,
                                                index=index_roles)

    # ⚠️⚠️ LA CARTE NE DÉSIGNE PLUS LE GARANT — décision produit du 30/11/2026.
    #
    # Elle le déduisait de la bande où tombe l'activité. C'était le modèle
    # d'origine (une bande AFDEC DIT qui est garant), mais désigner le garant
    # fait partie du travail des CHAMPIONS quand ils remplissent l'entité en
    # phase 1 — et ils en ont les moyens : `/roles/garant/activity/<id>` leur
    # est ouverte (écriture directe pendant la saisie, proposition ensuite).
    # Le pré-remplir leur imposait de corriger un choix qu'ils n'avaient pas
    # fait, sans que rien ne signale qu'il avait été DEVINÉ : « l'ajout d'une
    # activité attribue automatiquement un Garant », Q02.
    #
    # ⚠️ Rien n'est SUPPRIMÉ pour autant : les garants déjà posés — par la
    # carte hier, ou à la main — restent. `new_ar` vide veut dire « on ne
    # touche à aucune association », pas « on les efface ».
    #
    # ⚠️ Et la carte continue de créer les RÔLES de ses bandes (`band_to_role`
    # juste au-dessus) : le catalogue reste alimenté, c'est le LIEN
    # activité→rôle qui n'est plus posé tout seul.
    #
    # ⚠️ Conséquence à connaître : les écrans Compétences, Charge de travail et
    # Rôles tirent leur périmètre de `activity_roles` SANS filtrer le statut.
    # Tant qu'aucun garant n'est désigné sur une carto neuve, un rôle n'y porte
    # donc aucune activité — ce qui est la vérité : personne n'a encore dit qui
    # fait quoi.
    new_ar = {}

    # Ce que CETTE carto portait : les rôles reliés à ses activités.
    noms_bandes = {normalise(n) for n in new_band_names if n}
    portes_avant = set()
    if act_ids_entite:
        portes_avant = {row.role_id for row in db.session.execute(
            activity_roles.select().where(
                activity_roles.c.activity_id.in_(act_ids_entite))).fetchall()}
    # ⚠️ Les rôles PERMANENTS (« Développeur de compétences ») et ceux créés
    # HORS de la carte (import, page RH, garant) ne sont pas des bandes.
    # On regarde aussi les rôles NÉS ici : une bande sans activité n'a aucun
    # lien qui la trahisse.
    portes_avant |= {r.id for r in Role.query.filter_by(entity_id=entity.id).all()}
    candidats = [db.session.get(Role, rid) for rid in portes_avant]
    # ⚠️ Un rôle qui RESTE garant d'une activité de cette carto est UTILISÉ :
    # ce n'est pas le résidu d'une bande disparue. Sans cette exemption, le
    # garant posé à la main se faisait détacher ici, puis supprimer du
    # catalogue — « la disparition de deux rôles » — en emportant ses liens
    # aux tâches.
    # ⚠️ `new_ar` est désormais toujours vide (la carte ne désigne plus) : tous
    # les garants en place sont donc des rôles GARDÉS. La forme est conservée
    # telle quelle — elle redeviendrait juste si l'on remettait une
    # désignation automatique un jour.
    roles_gardes = {rid for aid, rid in cur_ar.items() if aid not in new_ar}
    roles_gardes |= set(new_ar.values())
    roles_a_detacher = [r for r in candidats
                        if r is not None and normalise(r.name) not in noms_bandes
                        and not est_permanent(r.name)
                        and not getattr(r, "hors_carte", False)
                        and r.id not in roles_gardes]

    if roles_a_detacher and act_ids_entite:
        ids = [r.id for r in roles_a_detacher]
        task_ids_entite = [t.id for t in Task.query.filter(
            Task.activity_id.in_(act_ids_entite)).all()]
        db.session.execute(activity_roles.delete().where(db.and_(
            activity_roles.c.role_id.in_(ids),
            activity_roles.c.activity_id.in_(act_ids_entite))))
        if task_ids_entite:
            db.session.execute(task_roles.delete().where(db.and_(
                task_roles.c.role_id.in_(ids),
                task_roles.c.task_id.in_(task_ids_entite))))
        db.session.flush()

    # Le rôle n'est effacé que s'il ne sert plus NULLE PART : ni titulaire, ni
    # activité, ni tâche. Ailleurs il reste, avec ce qu'il porte.
    for role in roles_a_detacher:
        if est_utilise(role):
            continue
        # ⚠️⚠️ TOUT ce qui pend au rôle, déduit du SCHÉMA : `Code/suppression.py`.
        # La liste tenue ici couvrait QUATRE des onze clés étrangères vers
        # `roles` — il manquait les notes d'évaluation, les paliers, les
        # séances, les plans de formation, les exigences de domaine et les
        # titulaires. Ce code tourne à CHAQUE enregistrement de carto : une
        # violation ici fait échouer la sauvegarde entière, et SQLite ne
        # l'aurait jamais montré. C'est la cinquième liste à la main qui
        # lâche, et la seconde dans ce fichier (01/12).
        from Code.suppression import supprimer_role
        supprimer_role(role)

    db.session.flush()

    # ── Activité ↔ Garant : on n'écrit QUE ce qui change ────────────────────
    # `cur_ar` et `new_ar` sont calculés plus haut : le détachement des rôles
    # en a besoin pour savoir lesquels restent utilisés.
    # ⚠️ Le DELETE porte sur les seules lignes « Garant », et seulement là où
    # l'on va réécrire : une activité absente de `new_ar` est une activité à
    # laquelle on ne touche pas.
    to_delete_ar = [aid for aid, rid in cur_ar.items()
                    if aid in new_ar and new_ar[aid] != rid]
    if to_delete_ar:
        db.session.execute(activity_roles.delete().where(db.and_(
            activity_roles.c.activity_id.in_(to_delete_ar),
            db.func.lower(activity_roles.c.status) == 'garant')))
    for aid, rid in new_ar.items():
        if aid in cur_ar and cur_ar[aid] == rid:
            continue
        # ⚠️ (activity_id, role_id) est UNIQUE : la paire n'a qu'UN statut. Si
        # ce rôle était déjà rattaché à l'activité sous un autre statut, on le
        # PASSE garant — une insertion violerait la contrainte, et c'est le
        # DELETE sans filtre qui masquait le cas jusqu'ici.
        maj = db.session.execute(activity_roles.update().where(db.and_(
            activity_roles.c.activity_id == aid,
            activity_roles.c.role_id == rid)).values(status='Garant'))
        if not maj.rowcount:
            db.session.execute(
                activity_roles.insert().values(activity_id=aid, role_id=rid, status='Garant')
            )

    # ── Links — diff (pas de delete-all + insert-all) ────────────────────────
    existing_links = {
        (lk.source_activity_id, lk.target_activity_id): lk
        for lk in Link.query.filter_by(entity_id=entity.id).filter(
            Link.source_activity_id.isnot(None),
            Link.target_activity_id.isnot(None),
            Link.cross_carto_liaison_id.is_(None),
        ).all()
    }

    # Résolution renvoi → activité réelle (par correspondance de label)
    # Un renvoi partage exactement le même nom que l'activité qu'il référence.
    renvoi_to_act = {}
    for s in renvoi_shapes:
        label = (s.get('label') or '').strip()
        if label:
            real_act = next((act for act in shape_to_act.values() if act.name == label), None)
            if real_act:
                renvoi_to_act[str(s['id'])] = real_act

    # Lookup combiné : shape_id → activité (inclut la résolution des renvois)
    sid_to_act = {**shape_to_act, **renvoi_to_act}

    # ── Les GROUPES : un lien qui touche le cadre touche CHAQUE activité ────
    # ⚠️ `conn.fromId` / `toId` peuvent valoir l'id d'un GROUPE — l'éditeur
    # expose quatre poignées de connexion sur son cadre. Cette fonction ne
    # connaissait pas les groupes : le lien ne trouvait aucune activité et
    # était JETÉ, d'où « les données associées à un lien de groupe ne sont pas
    # reportées dans les fiches ».
    #
    # La règle, telle qu'elle a été dictée : un lien qui ARRIVE sur un groupe
    # est une donnée entrante pour TOUTES ses activités ; un lien qui en PART
    # donne une donnée issue de TOUTES ses activités.
    #
    # ⚠️ Un groupe ne porte que des `shapeIds` : ses membres sont des formes
    # ordinaires, et une forme qui n'est pas une activité (un renvoi non
    # résolu, un losange) n'a rien à apporter ici — on ne garde que celles qui
    # ont une ligne.
    groupes_acts = {}
    for grp in (diagram.get('groups') or []):
        membres = []
        for sid in (grp.get('shapeIds') or []):
            act = sid_to_act.get(str(sid))
            if act is not None and act.id and act not in membres:
                membres.append(act)
        if membres:
            groupes_acts[str(grp.get('id'))] = membres

    def _bouts(sid, acte):
        """Les activités que porte un bout de flèche : celle qu'il vise, ou
        toutes celles du groupe dont il touche le cadre."""
        if acte is not None and acte.id:
            return [acte]
        return groupes_acts.get(sid, [])

    # Map decision shape_id → upstream activity (for diamond Oui/Non routing)
    shape_by_sid = {str(s['id']): s for s in shapes}
    decision_upstream = {}
    for conn in connections:
        to_sid = str(conn.get('toId', ''))
        to_shape = shape_by_sid.get(to_sid)
        if to_shape and to_shape.get('type') == 'decision':
            from_act = sid_to_act.get(str(conn.get('fromId', '')))
            if from_act and from_act.id:
                decision_upstream[to_sid] = from_act

    # new_links maps (src_id, tgt_id) → (description, choice_label)
    new_links = {}
    for conn in connections:
        from_sid = str(conn.get('fromId', ''))
        to_sid   = str(conn.get('toId',   ''))
        from_shape = shape_by_sid.get(from_sid)
        to_shape   = shape_by_sid.get(to_sid)

        if from_shape and from_shape.get('type') == 'decision':
            # Outgoing from decision diamond → trace back to upstream activity
            from_act = decision_upstream.get(from_sid)
            to_act   = sid_to_act.get(to_sid)
        elif to_shape and to_shape.get('type') == 'decision':
            # Incoming to decision diamond → handled via outgoing, skip here
            continue
        else:
            from_act = sid_to_act.get(from_sid)
            to_act   = sid_to_act.get(to_sid)

        # ⚠️ Une flèche dont les deux bouts sont le MÊME objet ne dit rien —
        # et sur un GROUPE elle serait pire que rien : l'expansion relierait
        # entre eux tous ses membres, qui n'ont aucune raison de l'être.
        if from_sid == to_sid:
            continue
        from_acts = _bouts(from_sid, from_act)
        to_acts   = _bouts(to_sid,   to_act)
        if not from_acts or not to_acts:
            continue

        label       = (conn.get('label') or '').strip() or None
        choice_raw  = conn.get('choiceLabel') or None
        # Normalise VSDX labels ('Oui'/'Non'/'Yes'/'No') into canonical form
        _CHOICE_MAP = {'oui': 'Oui', 'non': 'Non', 'yes': 'Oui', 'no': 'Non'}
        if choice_raw:
            choice_label = _CHOICE_MAP.get(choice_raw.strip().lower(), choice_raw)
        elif from_shape and from_shape.get('type') == 'decision' and label:
            choice_label = _CHOICE_MAP.get(label.strip().lower())
            if choice_label:
                label = None  # absorbed into choice_label
        else:
            choice_label = None

        # ⚠️ Un seul lien dans le dessin peut donner PLUSIEURS lignes : c'est
        # tout le propos du groupe. Deux groupes reliés entre eux donnent donc
        # le produit des deux — c'est ce que la règle dit, et c'est voulu.
        for _fa in from_acts:
            for _ta in to_acts:
                if _fa.id == _ta.id:
                    continue
                new_links[(_fa.id, _ta.id)] = (label, choice_label)

    for key, lk in existing_links.items():
        if key not in new_links:
            db.session.delete(lk)
        else:
            label, choice_label = new_links[key]
            if lk.description != label:
                lk.description = label
            if getattr(lk, 'choice_label', None) != choice_label:
                lk.choice_label = choice_label

    for key, (label, choice_label) in new_links.items():
        if key not in existing_links:
            db.session.add(Link(
                entity_id=entity.id,
                source_activity_id=key[0],
                target_activity_id=key[1],
                type='flux',
                description=label,
                choice_label=choice_label,
            ))

    # ── Cross-carto liaison propagation ──────────────────────────────────────
    # Pour chaque activité hachurée (extco) ayant une liaison officialisée,
    # on reporte ses connexions vers l'activité d'origine dans l'autre entité.
    extco_act_ids = {a.id for a in shape_to_act.values()
                     if a.shape_subtype == 'extco' and a.id}
    if extco_act_ids:
        liaisons = CrossCartoLiaison.query.filter(
            CrossCartoLiaison.extco_activity_id.in_(list(extco_act_ids)),
            CrossCartoLiaison.extco_entity_id == entity.id,
            CrossCartoLiaison.is_active.is_(True)
        ).all()
        # Une liaison dont l'origine a disparu (base héritée, import Visio qui
        # supprime sans purger les liaisons) ne doit rien propager : les liens
        # pointeraient vers une activité inexistante (FK violée en PostgreSQL).
        liaisons = [l for l in liaisons
                    if db.session.get(Activities, l.origin_activity_id) is not None]
        if liaisons:
            db.session.flush()  # ensure new links are in DB before propagation
            act_id_to_name = {a.id: a.name for a in shape_to_act.values() if a.id}
            active_entity_name = entity.name or "Entité liée"
            for liaison in liaisons:
                # Delete previously propagated links for this liaison
                Link.query.filter_by(
                    entity_id=liaison.origin_entity_id,
                    cross_carto_liaison_id=liaison.id
                ).delete()
                # Re-create from current carto state
                extco_id = liaison.extco_activity_id
                for (src_id, tgt_id), (label, _cl) in new_links.items():
                    if src_id == extco_id:
                        other_name = act_id_to_name.get(tgt_id, label or "?")
                        db.session.add(Link(
                            entity_id=liaison.origin_entity_id,
                            source_activity_id=liaison.origin_activity_id,
                            target_activity_id=None,
                            type='flux',
                            description=other_name,
                            cross_carto_liaison_id=liaison.id,
                            cross_carto_label=active_entity_name
                        ))
                    elif tgt_id == extco_id:
                        other_name = act_id_to_name.get(src_id, label or "?")
                        db.session.add(Link(
                            entity_id=liaison.origin_entity_id,
                            source_activity_id=None,
                            target_activity_id=liaison.origin_activity_id,
                            type='flux',
                            description=other_name,
                            cross_carto_liaison_id=liaison.id,
                            cross_carto_label=active_entity_name
                        ))

            # ── Re-sync origin carto JSON après mise à jour DB ────────────────
            act_names_sync = {a.id: a.name for a in shape_to_act.values() if a.id and a.name}
            _inject_fn = _get_inject_extco()
            for liaison in liaisons:
                origin_entity_obj = Entity.query.get(liaison.origin_entity_id)
                origin_act_obj    = Activities.query.get(liaison.origin_activity_id)
                if not origin_entity_obj or not origin_act_obj:
                    continue
                extco_id   = liaison.extco_activity_id
                syn_links  = [
                    SimpleNamespace(
                        source_activity_id=src_id,
                        target_activity_id=tgt_id,
                        description=label
                    )
                    for (src_id, tgt_id), (label, _cl) in new_links.items()
                    if src_id == extco_id or tgt_id == extco_id
                ]
                _inject_fn(
                    origin_entity=origin_entity_obj,
                    origin_act=origin_act_obj,
                    extco_links=syn_links,
                    extco_activity_id=extco_id,
                    act_names=act_names_sync,
                    source_label=active_entity_name,
                    active_entity=entity,
                )

    db.session.commit()


# ─────────────────────────────────────────────
# API SAVE / LOAD / LIST / DELETE
# ─────────────────────────────────────────────

@cartography_editor_bp.route("/api/save", methods=["POST"])
def api_save():
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    from Code.carto_access import can_edit as _can_edit, can_propose as _can_propose
    from Code.carto_validation import en_examen as _carte_en_examen
    # ⚠️⚠️ Un TROISIÈME motif, et il passe AVANT les deux autres. Pendant
    # l'examen de la CARTE, personne n'écrit — pas même son propriétaire.
    # Sans ce motif, le refus disait « cette carto est commune : proposez la
    # modification » : faux deux fois, puisqu'elle n'est pas encore commune
    # et qu'il n'y a rien à proposer. On ne corrige pas un refus qu'on ne
    # comprend pas.
    if _carte_en_examen(entity):
        return jsonify({
            "error": _t('carte.err_en_examen'),
            "code": "carte_en_examen",
            "entity_id": entity.id,
        }), 403
    if not _can_edit(entity):
        # Le masquage côté interface n'est pas une sécurité : on refuse ici aussi.
        # ⚠️ Deux refus DIFFÉRENTS : proposer une modification est un droit
        # (champion et au-dessus), et dire « proposez » à quelqu'un qui n'en a
        # pas le droit l'envoie vers un bouton qui n'existe pas pour lui.
        if not _can_propose(entity):
            return jsonify({
                "error": "Votre compte consulte la cartographie mais ne peut pas "
                         "la modifier.",
                "code": "lecture_seule",
                "entity_id": entity.id,
            }), 403
        return jsonify({
            "error": "Cette carto est commune : proposez la modification, "
                     "un coordinateur ou un administrateur l'appliquera.",
            "code": "must_propose",
            "entity_id": entity.id,
        }), 403

    data    = request.get_json(force=True)
    diagram = data.get("diagram", data)  # accepte {diagram: ...} ou le state direct

    # ⚠️ L'état PRÉCÉDENT se capture AVANT de l'écraser : c'est lui qui dit
    # quelles activités ont changé de bande, donc quels garants se réécrivent.
    ancien = entity.optiqcarto_data
    entity.optiqcarto_data = json.dumps(diagram, ensure_ascii=False)
    db.session.commit()

    # Re-extract activities / roles / links from the saved diagram
    sync_error = None
    try:
        _sync_carto_to_db(entity, diagram, ancien=ancien)
    except Exception as exc:
        import traceback
        sync_error = str(exc)
        traceback.print_exc()

    resp = {"ok": True, "name": entity.name or f"entity_{entity.id}"}
    if sync_error:
        resp["sync_warning"] = sync_error
    return jsonify(resp)


@cartography_editor_bp.route("/api/resync/<int:entity_id>", methods=["POST"])
def api_resync(entity_id):
    """Force re-sync d'une entité depuis sa carto stockée (nettoyage doublons, renvois…)."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    user_id = session.get("user_id")
    entity = Entity.query.filter_by(id=entity_id, owner_id=user_id).first()
    if not entity:
        return jsonify({"error": "Entité introuvable"}), 404
    if not entity.optiqcarto_data:
        return jsonify({"error": "Aucune cartographie stockée pour cette entité"}), 400
    try:
        diagram = json.loads(entity.optiqcarto_data)
        # ⚠️ L'état précédent EST le diagramme relu : une resynchronisation
        # remet d'équerre ce qui en dérive, elle ne redistribue pas les garants.
        _sync_carto_to_db(entity, diagram, ancien=diagram)
        return jsonify({"ok": True, "entity": entity.name})
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(exc)}), 500


@cartography_editor_bp.route("/api/save-diff", methods=["POST"])
def api_save_diff():
    """Return what would be removed if the given diagram is saved (no commit)."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    if not entity.optiqcarto_data:
        return jsonify({"removed_activities": [], "removed_roles": []})

    data    = request.get_json(force=True)
    diagram = data.get("diagram", data)
    return jsonify(_compute_removals(entity, diagram))


@cartography_editor_bp.route("/api/load/<name>")
def api_load(name):
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    # Chercher l'entité par nom d'abord (permet le preview inter-entités),
    # puis fallback sur l'entité active de la session.
    user_id = session.get("user_id")
    entity = None
    if user_id and name:
        entity = Entity.query.filter_by(name=name, owner_id=user_id).first()
        if not entity:
            # Une carto commune porte le nom de l'entité de son propriétaire.
            from Code.carto_access import can_read as _can_read
            entity = next(
                (e for e in Entity.query.filter_by(name=name).all() if _can_read(e)),
                None)
    if not entity:
        entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    if not entity.optiqcarto_data:
        return jsonify({"error": "Introuvable"}), 404

    return jsonify(json.loads(entity.optiqcarto_data))


# ─────────────────────────────────────────────
# PAQUET DE CARTO (.optiqcarto) — export / import
# ─────────────────────────────────────────────
# Un paquet transporte une cartographie CORRIGÉE d'un compte à l'autre sans
# repasser par le .vsdx : le fichier Visio d'origine ré-introduirait les défauts
# que l'utilisateur vient de reprendre à la main. Le paquet contient l'entité et
# son diagramme ; à l'import, activités / rôles / connexions sont dérivés par
# _sync_carto_to_db, exactement comme après un import Visio.

CARTO_PACKAGE_FORMAT = "optiqcarto/entity"
CARTO_PACKAGE_VERSION = 1


def _slugify(text, fallback="carto"):
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "")).strip("_").lower()
    return slug or fallback


def _build_carto_package(entity):
    return {
        "format": CARTO_PACKAGE_FORMAT,
        "version": CARTO_PACKAGE_VERSION,
        "exported_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "entity": {
            "name": entity.name,
            "description": entity.description or "",
            "vsdx_filename": entity.vsdx_filename or "",
        },
        "diagram": json.loads(entity.optiqcarto_data),
    }


def _read_carto_package(payload):
    """Accepte un paquet .optiqcarto OU un diagramme brut.

    Renvoie (meta, diagram) ; lève ValueError si le contenu n'est pas exploitable.
    Le diagramme brut est toléré : c'est ce que renvoie /api/load, et les cartos
    de tools/provisioning/carto/ sont dans ce format.
    """
    if not isinstance(payload, dict):
        raise ValueError("Fichier illisible")
    if payload.get("format") == CARTO_PACKAGE_FORMAT:
        diagram = payload.get("diagram")
        meta = payload.get("entity") or {}
    else:
        diagram = payload
        meta = {}
    if not isinstance(diagram, dict) or not isinstance(diagram.get("shapes"), list):
        raise ValueError("Ce fichier ne contient pas de cartographie")
    return meta, diagram


def _unique_entity_name(base, user_id):
    """« Nom », « Nom (2) », « Nom (3) »… libre pour toute l'instance."""
    from Code.entites_uniques import nom_unique
    return nom_unique(base, defaut="Cartographie importée")


@cartography_editor_bp.route("/api/export")
def api_export():
    """Télécharge l'entité active (ou ?entity_id=) sous forme de paquet .optiqcarto."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    user_id = session.get("user_id")
    entity_id = request.args.get("entity_id", type=int)
    if entity_id:
        entity = Entity.query.filter_by(id=entity_id, owner_id=user_id).first()
    else:
        entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400
    if not entity.optiqcarto_data:
        return jsonify({"error": "Cette entité n'a pas de cartographie"}), 404

    payload = json.dumps(_build_carto_package(entity), ensure_ascii=False, indent=1)
    buf = io.BytesIO(payload.encode("utf-8"))
    return send_file(
        buf,
        mimetype="application/json",
        as_attachment=True,
        download_name=f"{_slugify(entity.name)}.optiqcarto",
    )


@cartography_editor_bp.route("/api/import", methods=["POST"])
def api_import():
    """Recrée une entité et sa cartographie à partir d'un paquet .optiqcarto.

    Par défaut l'entité est CRÉÉE (le paquet sert à distribuer une carto d'un
    compte à l'autre). Avec entity_id, la carto d'une entité existante de
    l'utilisateur est remplacée.
    """
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    user_id = session.get("user_id")
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Aucun fichier fourni"}), 400

    try:
        payload = json.loads(upload.read().decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"error": "Fichier illisible : ce n'est pas un paquet .optiqcarto"}), 400

    try:
        meta, diagram = _read_carto_package(payload)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    entity_id = request.form.get("entity_id", type=int)
    if entity_id:
        entity = Entity.query.filter_by(id=entity_id, owner_id=user_id).first()
        if not entity:
            return jsonify({"error": "Entité introuvable"}), 404
        created = False
    else:
        wanted = (request.form.get("name") or meta.get("name") or "").strip()
        from Code.carto_validation import ETAT_VALIDE as _CARTO_VALIDE
        entity = Entity(
            name=_unique_entity_name(wanted, user_id),
            description=meta.get("description", ""),
            owner_id=user_id,
            is_active=True,
            # ⚠️ VALIDÉE d'emblée : un paquet `.optiqcarto` arrive avec son
            # diagramme. Le défaut de la colonne est 'creation', qui veut dire
            # « reste à dessiner » (09/12).
            carto_etat=_CARTO_VALIDE,
        )
        db.session.add(entity)
        created = True

    if meta.get("vsdx_filename"):
        entity.vsdx_filename = meta["vsdx_filename"]
    # Vide pour une entité neuve — et les bandes font alors foi, comme à
    # l'import Visio. Sur une entité EXISTANTE qu'on remplace, c'est l'état
    # d'avant, et les garants posés à la main y survivent.
    ancien = entity.optiqcarto_data
    entity.optiqcarto_data = json.dumps(diagram, ensure_ascii=False)

    # L'entité importée devient l'entité courante — sinon l'utilisateur atterrit
    # dans l'éditeur sur la carto précédente et croit que l'import a échoué.
    Entity.query.filter_by(owner_id=user_id).update({"is_active": False})
    entity.is_active = True
    db.session.commit()
    session["active_entity_id"] = entity.id

    sync_error = None
    try:
        _sync_carto_to_db(entity, diagram, ancien=ancien)
    except Exception as exc:
        import traceback
        sync_error = str(exc)
        traceback.print_exc()

    resp = {
        "ok": True,
        "created": created,
        "entity": {"id": entity.id, "name": entity.name},
        "counts": {
            "shapes": len(diagram.get("shapes", [])),
            "connections": len(diagram.get("connections", [])),
            "bands": len(diagram.get("bands", [])),
        },
        "redirect_url": "/cartography/editor",
    }
    if sync_error:
        resp["sync_warning"] = sync_error
    return jsonify(resp)


# ─────────────────────────────────────────────
# CALQUES
# ─────────────────────────────────────────────

@cartography_editor_bp.route("/api/calques")
def api_calques_list():
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify([])
    calques = CartoCalque.query.filter_by(entity_id=entity.id).order_by(CartoCalque.created_at).all()
    return jsonify([{"id": c.id, "name": c.name} for c in calques])


@cartography_editor_bp.route("/api/calques", methods=["POST"])
def api_calques_create():
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nom requis"}), 400
    state = data.get("state")
    if not state:
        return jsonify({"error": "État requis"}), 400
    cal = CartoCalque(entity_id=entity.id, name=name, state_json=json.dumps(state, ensure_ascii=False))
    db.session.add(cal)
    db.session.commit()
    return jsonify({"ok": True, "id": cal.id, "name": cal.name})


@cartography_editor_bp.route("/api/calques/<int:cal_id>")
def api_calques_load(cal_id):
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Non autorisé"}), 403
    cal = CartoCalque.query.filter_by(id=cal_id, entity_id=entity.id).first()
    if not cal:
        return jsonify({"error": "Introuvable"}), 404
    return jsonify(json.loads(cal.state_json))


@cartography_editor_bp.route("/api/calques/<int:cal_id>", methods=["PUT"])
def api_calques_update(cal_id):
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400
    cal = CartoCalque.query.filter_by(id=cal_id, entity_id=entity.id).first()
    if not cal:
        return jsonify({"error": "Introuvable"}), 404
    data = request.get_json(force=True)
    if "name" in data and data["name"].strip():
        cal.name = data["name"].strip()
    if "state" in data:
        cal.state_json = json.dumps(data["state"], ensure_ascii=False)
    db.session.commit()
    return jsonify({"ok": True})


@cartography_editor_bp.route("/api/calques/<int:cal_id>", methods=["DELETE"])
def api_calques_delete(cal_id):
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Non autorisé"}), 403
    cal = CartoCalque.query.filter_by(id=cal_id, entity_id=entity.id).first()
    if not cal:
        return jsonify({"error": "Introuvable"}), 404
    db.session.delete(cal)
    db.session.commit()
    return jsonify({"ok": True})


@cartography_editor_bp.route("/api/calques/<int:cal_id>/apply", methods=["POST"])
def api_calques_apply(cal_id):
    """Active un calque : sync DB avec l'état du calque + stocke en session."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Non autorisé"}), 403
    cal = CartoCalque.query.filter_by(id=cal_id, entity_id=entity.id).first()
    if not cal:
        return jsonify({"error": "Introuvable"}), 404
    try:
        diagram = json.loads(cal.state_json)
        # ⚠️ La carto de BASE n'est pas touchée par un calque : elle est donc
        # l'état précédent. Appliquer un calque ne redistribue plus les
        # garants — c'est le défaut A07, « même sans modification ».
        _sync_carto_to_db(entity, diagram, ancien=entity.optiqcarto_data)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    session['active_calque_id']   = cal.id
    session['active_calque_name'] = cal.name
    return jsonify({"ok": True})


@cartography_editor_bp.route("/api/calques/deactivate", methods=["POST"])
def api_calques_deactivate():
    """Désactive le calque actif : resync DB avec la carto de base."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Non autorisé"}), 403
    session.pop('active_calque_id',   None)
    session.pop('active_calque_name', None)
    if entity.optiqcarto_data:
        try:
            diagram = json.loads(entity.optiqcarto_data)
            # L'état précédent EST le diagramme relu : revenir à la carto de
            # base remet d'équerre ce qui en dérive, sans toucher aux garants.
            _sync_carto_to_db(entity, diagram, ancien=diagram)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@cartography_editor_bp.route("/api/list")
def api_list():
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify([])

    if entity.optiqcarto_data:
        return jsonify([entity.name or f"entity_{entity.id}"])
    return jsonify([])


@cartography_editor_bp.route("/api/delete/<name>", methods=["DELETE"])
def api_delete(name):
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    entity.optiqcarto_data = None
    db.session.commit()

    return jsonify({"ok": True})


# ─────────────────────────────────────────────
# SERVIR LE VSDX EXISTANT (pour auto-import migration)
# ─────────────────────────────────────────────

@cartography_editor_bp.route("/api/vsdx")
def api_vsdx():
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    path = _vsdx_path(entity)
    if not path:
        return jsonify({"error": "Aucun fichier VSDX"}), 404

    return send_file(path, mimetype="application/octet-stream",
                     download_name="connections.vsdx")


@cartography_editor_bp.route("/api/vsdx-compare", methods=["POST"])
def api_vsdx_compare():
    """Compare un fichier VSDX uploadé avec la carto sauvegardée dans notre outil."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403

    entity = _get_active_entity()
    if not entity:
        return jsonify({"error": "Aucune entité active"}), 400

    if not entity.optiqcarto_data:
        return jsonify({"error": "Aucune cartographie sauvegardée pour cette entité"}), 404

    if "file" not in request.files:
        return jsonify({"error": "Aucun fichier fourni"}), 400

    f = request.files["file"]
    if not f.filename.lower().endswith(".vsdx"):
        return jsonify({"error": "Format invalide (attendu .vsdx)"}), 400

    tmp = tempfile.NamedTemporaryFile(suffix=".vsdx", delete=False)
    try:
        f.save(tmp.name)
        tmp.close()

        from Code.routes.vsdx_conection_parser import (
            VsdxConnectionParser,
            normalize_activity_name,
        )

        parser = VsdxConnectionParser(tmp.name)
        connections, errors = parser.parse()

        vsdx_activities = set(
            normalize_activity_name(a) for a in parser.get_unique_activities()
        )
        vsdx_connections = set(
            (normalize_activity_name(c["source_name"]), normalize_activity_name(c["target_name"]))
            for c in connections
        )

        carto = json.loads(entity.optiqcarto_data)
        carto_shapes = carto.get("shapes", [])
        carto_conns = carto.get("connections", [])

        shape_labels = {s["id"]: (s.get("label") or "").strip() for s in carto_shapes}

        # Map norm_label → type pour les activités (pour diagnostic des écarts)
        norm_to_type = {}
        for s in carto_shapes:
            if s.get("type") != "decision" and (s.get("label") or "").strip():
                norm = normalize_activity_name(s.get("label", ""))
                # Si la même étiquette existe en process et start-end, on garde process
                existing = norm_to_type.get(norm)
                if not existing or s.get("type") == "process":
                    norm_to_type[norm] = s.get("type", "process")

        carto_activities = set(norm_to_type.keys())

        carto_connections = set()
        for c in carto_conns:
            fl = shape_labels.get(c.get("fromId"), "")
            tl = shape_labels.get(c.get("toId"), "")
            if fl and tl:
                carto_connections.add((normalize_activity_name(fl), normalize_activity_name(tl)))

        matched_act = carto_activities & vsdx_activities
        only_carto_act = sorted(carto_activities - vsdx_activities)
        only_vsdx_act = sorted(vsdx_activities - carto_activities)

        # Comptage par type des shapes de notre carto pour expliquer l'écart avec le VSDX
        type_counts = {}
        for s in carto_shapes:
            t = s.get("type", "process")
            type_counts[t] = type_counts.get(t, 0) + 1

        matched_conn = carto_connections & vsdx_connections
        only_carto_conn = sorted(carto_connections - vsdx_connections)
        only_vsdx_conn = sorted(vsdx_connections - carto_connections)

        # Bidirectional: extra activities/connections in carto also reduce compatibility
        ref_act = max(len(vsdx_activities), len(carto_activities), 1)
        ref_conn = max(len(vsdx_connections), len(carto_connections), 1)
        compat_act = round(len(matched_act) / ref_act * 100)
        compat_conn = round(len(matched_conn) / ref_conn * 100)
        compat_global = round(
            (len(matched_act) + len(matched_conn))
            / max(ref_act + ref_conn, 1)
            * 100
        )

        return jsonify({
            "compatibility": {
                "global": compat_global,
                "activities": compat_act,
                "connections": compat_conn,
            },
            "counts": {
                "vsdx_activities": len(vsdx_activities),
                "carto_activities": len(carto_activities),
                "matched_activities": len(matched_act),
                "extra_activities": len(only_carto_act),   # in carto but not in VSDX
                "missing_activities": len(only_vsdx_act),  # in VSDX but not in carto
                "vsdx_connections": len(vsdx_connections),
                "carto_connections": len(carto_connections),
                "matched_connections": len(matched_conn),
                "extra_connections": len(only_carto_conn),
                "missing_connections": len(only_vsdx_conn),
                # Détail par type des shapes dans notre carto (aide à expliquer l'écart)
                "carto_shapes_by_type": type_counts,
            },
            "differences": {
                "activities_only_in_carto": [
                    {"label": lbl, "type": norm_to_type.get(lbl, "process")}
                    for lbl in only_carto_act
                ],
                "activities_only_in_vsdx": only_vsdx_act,
                "connections_only_in_carto": [[a, b] for a, b in only_carto_conn],
                "connections_only_in_vsdx": [[a, b] for a, b in only_vsdx_conn],
            },
            "parse_errors": errors,
        })
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@cartography_editor_bp.route("/api/architect", methods=["POST"])
def api_architect():
    """Réorganise les formes via IA (OpenAI ou Anthropic Claude) et retourne les nouvelles positions."""
    if not _require_auth():
        return jsonify({"error": "Non autorisé"}), 403
    data = request.get_json(silent=True) or {}
    state = data.get("state", {})
    shapes = state.get("shapes", [])
    bands = state.get("bands", [])
    connections = state.get("connections", [])

    if not shapes:
        return jsonify({"error": "Aucune forme à organiser"}), 400

    # Construire un résumé compact pour le prompt
    band_summary = [
        {"id": b.get("id"), "label": b.get("label", ""), "height": b.get("height", 220)}
        for b in bands
    ]
    shape_summary = [
        {
            "id": s.get("id"),
            "label": s.get("label", ""),
            "type": s.get("type", "process"),
            "w": s.get("w", 170),
            "h": s.get("h", 70),
            "band_label": next(
                (b["label"] for b in band_summary if b["id"] == _get_band_for_y(bands, s.get("y", 0) + s.get("h", 70) / 2)),
                "?"
            ),
        }
        for s in shapes
    ]
    conn_summary = [
        {
            "from": next((s["label"] for s in shape_summary if s["id"] == c.get("fromId")), "?"),
            "to":   next((s["label"] for s in shape_summary if s["id"] == c.get("toId")),   "?"),
        }
        for c in connections
    ]

    BAND_Y0 = -200
    INDEX_W = 140
    band_y_info = []
    y = BAND_Y0
    for b in bands:
        band_y_info.append({"label": b.get("label", ""), "y_start": y, "y_end": y + b.get("height", 220)})
        y += b.get("height", 220)

    system_prompt = get_prompt("carto.reposition.system")
    if system_prompt is None:
        return jsonify({"error": "Prompts IA non chargés sur cette instance."}), 500

    user_prompt = (
        f"Bandes (horizontal swimlanes, y croissant) :\n{json.dumps(band_y_info, ensure_ascii=False)}\n\n"
        f"Contraintes : x minimum = {INDEX_W + 4} (réservé à l'index), "
        f"x maximum indicatif = 3000. Les formes doivent rester dans leur bande (y_start..y_end). "
        f"Laisse au moins 20px de marge avec les bords de la bande verticalement.\n\n"
        f"Formes à positionner :\n{json.dumps(shape_summary, ensure_ascii=False)}\n\n"
        f"Connexions (pour guider le flux gauche→droite) :\n{json.dumps(conn_summary, ensure_ascii=False)}\n\n"
        "Retourne les nouvelles coordonnées (x, y) pour chaque forme. "
        "Utilise les id numériques du tableau formes."
    )

    def _extract_json(raw):
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        return json.loads(raw.strip())

    # Essai 1 : OpenAI (utilise OPENAI_API_KEY depuis l'environnement, comme chatbot.py)
    from Code.ai_client import make_ai_client
    _client, _ai_model, _mk_err = make_ai_client()
    if _client:
        try:
            client = _client
            response = client.chat.completions.create(
                model=os.environ.get("OPENAI_CHATBOT_MODEL") or _ai_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=2000,
            )
            return jsonify(_extract_json(response.choices[0].message.content))
        except Exception as e:
            return jsonify({"error": f"Erreur OpenAI : {e}"}), 500

    # Essai 2 : Anthropic Claude (ANTHROPIC_API_KEY ou ANTHROPIC_KEY)
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_KEY")
    if anthropic_key:
        try:
            import anthropic as _ant
            client = _ant.Anthropic(api_key=anthropic_key)
            msg = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=2000,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            return jsonify(_extract_json(msg.content[0].text))
        except Exception as e:
            return jsonify({"error": f"Erreur Anthropic : {e}"}), 500

    return jsonify({"error": "Aucune clé IA configurée (OPENAI_API_KEY ou ANTHROPIC_KEY)"}), 500


@cartography_editor_bp.route("/api/liaisons", methods=["GET"])
def get_liaisons():
    """Retourne les liaisons cross-carto actives pour l'entité courante.
    Accepte ?entity_id=X pour le viewer en lecture seule."""
    user_id = session.get("user_id")
    entity_id = request.args.get("entity_id", type=int) or session.get("active_entity_id")
    if not entity_id or not user_id:
        return jsonify([])
    # Auth: entity must belong to current user
    if not Entity.query.filter_by(id=entity_id, owner_id=user_id).first():
        return jsonify([])
    liaisons = CrossCartoLiaison.query.filter_by(
        extco_entity_id=entity_id, is_active=True
    ).all()
    result = []
    for l in liaisons:
        origin_entity = Entity.query.get(l.origin_entity_id)
        extco_act = Activities.query.get(l.extco_activity_id)
        result.append({
            "id": l.id,
            "extco_activity_id": l.extco_activity_id,
            "extco_shape_id": extco_act.shape_id if extco_act else None,
            "extco_activity_name": extco_act.name if extco_act else None,
            "origin_entity_id": l.origin_entity_id,
            "origin_entity_name": origin_entity.name if origin_entity else None,
            "display_label": l.display_label,
        })
    return jsonify(result)


@cartography_editor_bp.route("/api/liaisons/<int:liaison_id>", methods=["PATCH"])
def patch_liaison(liaison_id):
    """Met à jour le display_label d'une liaison."""
    entity_id = session.get("active_entity_id")
    user_id = session.get("user_id")
    if not entity_id or not user_id:
        return jsonify({"error": "Non autorisé"}), 403
    liaison = CrossCartoLiaison.query.filter_by(
        id=liaison_id, extco_entity_id=entity_id, is_active=True
    ).first()
    if not liaison:
        return jsonify({"error": "Liaison introuvable"}), 404
    data = request.get_json(force=True) or {}
    liaison.display_label = data.get("display_label") or None
    db.session.commit()
    return jsonify({"ok": True, "display_label": liaison.display_label})
