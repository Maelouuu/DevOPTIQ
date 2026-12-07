# Code/routes/gestion_outils.py
import os
import re
from Code.translations import t

from flask import Blueprint, render_template, jsonify, request, abort, session
from sqlalchemy import func
from Code.extensions import db
from Code.models.models import Tool, Task, Activities, task_tools, Entity

bp_tools = Blueprint("gestion_outils", __name__, url_prefix="/gestion_outils")


def _require_auth():
    if not session.get('user_id'):
        return jsonify({"error": t("tools.err_non_connecte")}), 401
    return None


# -------------------------
# Page HTML
# -------------------------
@bp_tools.route("/", methods=["GET"])
def page():
    # ⚠️ Les outils sont PAR ENTITÉ (`Tool.for_active_entity`), et rien à
    # l'écran ne disait laquelle : on ne pouvait pas vérifier le périmètre
    # depuis cette page. Le sous-titre du bandeau le nomme.
    return render_template("gestion_outils.html", entite_active=Entity.get_active())


# -------------------------
# API: Lister les outils + usages
# -------------------------
@bp_tools.route("/api/tools", methods=["GET"])
def list_tools():
    # MODIFIÉ: Filtrer par entité active
    tools = Tool.for_active_entity().order_by(func.lower(Tool.name)).all()

    # Précharger les usages: tasks + activity
    usages_by_tool = {t.id: [] for t in tools}
    if tools:
        tool_ids = [t.id for t in tools]

        rows = (
            db.session.query(
                task_tools.c.tool_id.label("tool_id"),
                Task.id.label("task_id"),
                Task.name.label("task_name"),
                Activities.id.label("activity_id"),
                Activities.name.label("activity_name"),
            )
            .join(Task, Task.id == task_tools.c.task_id)
            .join(Activities, Activities.id == Task.activity_id)
            .filter(task_tools.c.tool_id.in_(tool_ids))
            .order_by(func.lower(Activities.name), func.lower(Task.name))
            .all()
        )
        for r in rows:
            usages_by_tool[r.tool_id].append({
                "task_id": r.task_id,
                "task_name": r.task_name,
                "activity_id": r.activity_id,
                "activity_name": r.activity_name
            })

    # ⚠️ Le NOM LISIBLE de la pièce jointe. La fiche n'affichait que le chemin
    # (« Ouvrir : /utils/file/1 »), qui ne dit rien de ce qu'on va ouvrir : le
    # contenu est en base, et seul `FileBlob.filename` porte le nom d'origine.
    # ⚠️ Résolu en UNE requête pour tous les outils, jamais une par fiche.
    noms_blobs = {}
    ids_blobs = []
    for t in tools:
        m = re.match(r"^/utils/file/(\d+)$", (t.file_path or "").strip())
        if m:
            ids_blobs.append(int(m.group(1)))
    if ids_blobs:
        from Code.models.models import FileBlob
        noms_blobs = {b.id: b.filename for b in
                      FileBlob.query.filter(FileBlob.id.in_(ids_blobs)).all()}

    def _nom_fichier(chemin):
        chemin = (chemin or "").strip()
        if not chemin:
            return ""
        m = re.match(r"^/utils/file/(\d+)$", chemin)
        if m:
            return noms_blobs.get(int(m.group(1))) or chemin
        return os.path.basename(chemin) or chemin

    data = []
    for t in tools:
        data.append({
            "id": t.id,
            "name": t.name,
            "description": t.description or "",
            "file_path": t.file_path or "",
            "file_name": _nom_fichier(t.file_path),
            "usages": usages_by_tool.get(t.id, [])
        })
    return jsonify(data)


# -------------------------
# API: Créer un outil
# -------------------------
@bp_tools.route("/api/tools", methods=["POST"])
def create_tool():
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    description = (payload.get("description") or "").strip() or None
    file_path = (payload.get("file_path") or "").strip() or None

    if not name:
        return jsonify({"error": t("tools.err_nom_requis")}), 400

    # MODIFIÉ: Unicité par entité active
    exists = Tool.for_active_entity().filter(func.lower(Tool.name) == func.lower(name)).first()
    if exists:
        return jsonify({"error": t("tools.err_nom_pris")}), 409

    # MODIFIÉ: Créer l'outil avec l'entité active
    active_entity_id = Entity.get_active_id()
    tool = Tool(name=name, description=description, file_path=file_path, entity_id=active_entity_id)
    db.session.add(tool)
    db.session.commit()
    return jsonify({"message": t("tools.ok_cree"), "id": tool.id}), 201


# -------------------------
# API: Renommer / modifier la description d'un outil
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>", methods=["PUT"])
def update_tool(tool_id):
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    tool = Tool.query.get_or_404(tool_id)
    payload = request.get_json(silent=True) or {}

    new_name = payload.get("name")
    new_desc = payload.get("description")

    if new_name is not None:
        new_name = new_name.strip()
        if not new_name:
            return jsonify({"error": t("tools.err_nom_vide")}), 400

        # MODIFIÉ: Vérifier unicité par entité active (hors l'outil courant)
        exists = (
            Tool.for_active_entity()
            .filter(func.lower(Tool.name) == func.lower(new_name), Tool.id != tool.id)
            .first()
        )
        if exists:
            return jsonify({"error": t("tools.err_nom_pris_autre")}), 409

        tool.name = new_name

    if new_desc is not None:
        new_desc = new_desc.strip() or None
        tool.description = new_desc

    # ⚠️ La CLÉ présente décide, pas sa valeur : la page Outils envoie
    # `file_path: null` quand on retire le fichier — tester `is not None`
    # gardait le fichier et répondait « mis à jour ». Clé absente = inchangé.
    if "file_path" in payload:
        tool.file_path = (payload.get("file_path") or "").strip() or None

    db.session.commit()
    return jsonify({"message": t("tools.ok_maj"), "file_path": tool.file_path})


# -------------------------
# API: Pré-alerte de suppression (liste des usages)
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>/usages", methods=["GET"])
def tool_usages(tool_id):
    tool = Tool.query.get_or_404(tool_id)
    rows = (
        db.session.query(
            Task.id.label("task_id"),
            Task.name.label("task_name"),
            Activities.id.label("activity_id"),
            Activities.name.label("activity_name"),
        )
        .join(task_tools, task_tools.c.task_id == Task.id)
        .join(Activities, Activities.id == Task.activity_id)
        .filter(task_tools.c.tool_id == tool.id)
        .order_by(func.lower(Activities.name), func.lower(Task.name))
        .all()
    )
    usages = [{
        "task_id": r.task_id,
        "task_name": r.task_name,
        "activity_id": r.activity_id,
        "activity_name": r.activity_name
    } for r in rows]
    return jsonify({
        "tool": {"id": tool.id, "name": tool.name},
        "usages": usages
    })


# -------------------------
# API: Remplacer un outil par un autre (reliage des usages)
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>/replace", methods=["POST"])
def replace_tool(tool_id):
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    tool_src = Tool.query.get_or_404(tool_id)
    payload = request.get_json(silent=True) or {}
    replacement_id = payload.get("replacement_id")
    task_ids_filter = payload.get("task_ids")  # optionnel : liste de task_id ciblés

    if not replacement_id:
        return jsonify({"error": t("tools.err_remplacant")}), 400

    tool_dst = Tool.query.get(replacement_id)
    if not tool_dst:
        return jsonify({"error": t("tools.err_remplacant_introuvable")}), 404

    if tool_src.id == tool_dst.id:
        return jsonify({"error": t("tools.err_remplacant_lui_meme")}), 400

    # Trouver toutes les tasks liées à src
    all_linked = [
        r[0] for r in db.session.query(task_tools.c.task_id)
        .filter(task_tools.c.tool_id == tool_src.id).all()
    ]

    # Filtrer sur les task_ids sélectionnés si fournis
    if task_ids_filter is not None:
        task_ids = [tid for tid in all_linked if tid in task_ids_filter]
    else:
        task_ids = all_linked

    if task_ids:
        existing_pairs = set(
            db.session.query(task_tools.c.task_id)
            .filter(task_tools.c.tool_id == tool_dst.id, task_tools.c.task_id.in_(task_ids))
            .all()
        )
        existing_task_ids = {tid for (tid,) in existing_pairs}

        inserts = [{"task_id": tid, "tool_id": tool_dst.id}
                   for tid in task_ids if tid not in existing_task_ids]
        if inserts:
            db.session.execute(task_tools.insert(), inserts)

        db.session.execute(
            task_tools.delete().where(
                (task_tools.c.tool_id == tool_src.id) & (task_tools.c.task_id.in_(task_ids))
            )
        )

    db.session.commit()
    return jsonify({"message": t("tools.ok_remplaces"), "replaced_count": len(task_ids)})


# -------------------------
# API: Supprimer un outil
#   - task_ids dans le corps JSON => détachement partiel
#   - force_detach=true          => détacher tout et supprimer
#   - sinon, si usages, renvoyer 409
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>", methods=["DELETE"])
def delete_tool(tool_id):
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    tool = Tool.query.get_or_404(tool_id)
    force_detach = request.args.get("force_detach", "false").lower() == "true"

    payload = request.get_json(silent=True) or {}
    task_ids_filter = payload.get("task_ids")  # optionnel : liste de task_id à détacher

    # ── Détachement partiel ──
    if task_ids_filter is not None:
        db.session.execute(
            task_tools.delete().where(
                (task_tools.c.tool_id == tool.id) &
                (task_tools.c.task_id.in_(task_ids_filter))
            )
        )
        remaining = db.session.query(task_tools).filter(task_tools.c.tool_id == tool.id).count()
        db.session.commit()
        if remaining == 0:
            db.session.delete(tool)
            db.session.commit()
            return jsonify({"message": t("tools.ok_detache_supprime"), "deleted": True})
        return jsonify({
            "message": (t("tools.ok_detache")
                        .replace("{n}", str(len(task_ids_filter)))
                        .replace("{r}", str(remaining))),
            "deleted": False,
            "remaining": remaining
        })

    # ── Suppression complète ──
    count_usages = db.session.query(task_tools).filter(task_tools.c.tool_id == tool.id).count()
    if count_usages > 0 and not force_detach:
        return jsonify({
            "error": t("tools.err_utilise"),
            "usages_count": count_usages
        }), 409

    if count_usages > 0:
        db.session.execute(task_tools.delete().where(task_tools.c.tool_id == tool.id))

    db.session.delete(tool)
    db.session.commit()
    return jsonify({"message": t("tools.ok_supprime"), "deleted": True})
