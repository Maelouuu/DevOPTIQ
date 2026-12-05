# Code/routes/gestion_outils.py
import os
import re

from flask import Blueprint, render_template, jsonify, request, abort, session
from sqlalchemy import func
from Code.extensions import db
from Code.models.models import Tool, Task, Activities, task_tools, Entity
from Code.outils_communs import outil_par_nom
from Code.translations import t

bp_tools = Blueprint("gestion_outils", __name__, url_prefix="/gestion_outils")


def _require_auth():
    if not session.get('user_id'):
        return jsonify({"error": t("tools.err_non_connecte")}), 401
    return None


def _require_catalogue():
    """Renommer, remplacer ou supprimer un outil du catalogue de l'entreprise.

    ⚠️ Depuis que les outils sont COMMUNS, ces trois gestes portent sur toutes
    les cartos à la fois : renommer « SAP » le renomme partout, le supprimer le
    détache de toutes les tâches qui s'en servent. C'est précisément la
    question posée — « est-ce faisable au niveau du coordinateur ? » — et la
    réponse est un droit réglable, page Comptes, ouvert par défaut au
    coordinateur et à l'administrateur.

    ⚠️ **CRÉER reste ouvert**, et rattacher un outil à une tâche aussi : c'est
    le geste quotidien, le palier de soumission EXIGE un outil par activité, et
    l'unicité globale fait qu'une création ne peut qu'ajouter un nom qui
    n'existe pas encore. Fermer la création rendrait le palier infranchissable
    pour un champion — le défaut déjà payé le 22/11 sur `/tools/add`.
    """
    from Code.permissions import can_manage_tools, current_user
    if not session.get('user_id'):
        return jsonify({"error": t("tools.err_non_connecte")}), 401
    if not can_manage_tools(current_user()):
        return jsonify({"error": t("tools.err_droit_catalogue"),
                        "code": "droit_catalogue"}), 403
    return None


# -------------------------
# Page HTML
# -------------------------
@bp_tools.route("/", methods=["GET"])
def page():
    # ⚠️ Le sous-titre nommait l'ENTITÉ ACTIVE, parce que les outils étaient
    # cadrés sur elle et que rien à l'écran ne le disait (retour A05 du
    # 30/11). Ce n'est plus vrai : le catalogue est celui de l'entreprise, et
    # continuer à nommer une carto ferait croire à un périmètre qui n'existe
    # plus. Il dit donc ce qui est désormais juste.
    from Code.permissions import can_manage_tools, current_user
    return render_template("gestion_outils.html",
                           peut_gerer=can_manage_tools(current_user()))


# -------------------------
# API: Lister les outils + usages
# -------------------------
@bp_tools.route("/api/tools", methods=["GET"])
def list_tools():
    # ⚠️ Le catalogue est celui de l'ENTREPRISE : un outil n'appartient plus à
    # une carto (voir `Code/outils_communs.py`). C'est ce qui permet de
    # renommer SAP une fois pour toutes.
    tools = Tool.query.order_by(func.lower(Tool.name)).all()

    # Précharger les usages: tasks + activity + la CARTO où l'usage se trouve.
    # ⚠️ Sans la carto, la liste des usages d'un outil commun ne dit plus où
    # l'on va agir : « Contrôler la pièce » existe peut-être dans trois cartos.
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
                Activities.entity_id.label("entity_id"),
                Entity.name.label("entity_name"),
            )
            .join(Task, Task.id == task_tools.c.task_id)
            .join(Activities, Activities.id == Task.activity_id)
            .outerjoin(Entity, Entity.id == Activities.entity_id)
            .filter(task_tools.c.tool_id.in_(tool_ids))
            .order_by(func.lower(Entity.name), func.lower(Activities.name),
                      func.lower(Task.name))
            .all()
        )
        for r in rows:
            usages_by_tool[r.tool_id].append({
                "task_id": r.task_id,
                "task_name": r.task_name,
                "activity_id": r.activity_id,
                "activity_name": r.activity_name,
                "entity_id": r.entity_id,
                "entity_name": r.entity_name or "",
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

    # ⚠️ Unicité dans toute l'ENTREPRISE, et par la normalisation du module :
    # « SAP » et « sap » sont le même outil. On REFUSE au lieu de réutiliser —
    # on vient de taper ce nom, un outil qui s'appelle autrement serait
    # introuvable (même règle que le nom d'une carto).
    if outil_par_nom(name, creer=False) is not None:
        return jsonify({"error": t("tools.err_nom_pris"),
                        "code": "nom_pris"}), 409

    # `entity_id` dit la carto d'ORIGINE — elle ne filtre plus rien.
    tool = Tool(name=name, description=description, file_path=file_path,
                entity_id=Entity.get_active_id())
    db.session.add(tool)
    db.session.commit()
    return jsonify({"message": t("tools.ok_cree"), "id": tool.id}), 201


# -------------------------
# API: Renommer / modifier la description d'un outil
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>", methods=["PUT"])
def update_tool(tool_id):
    # ⚠️⚠️ PAS de garde de catalogue sur TOUTE la route, et c'est mesuré : la
    # fiche d'un outil ouverte depuis une TÂCHE (`openToolCard`, tasks.js)
    # passe par ce PUT pour y déposer la notice. La fermer ferait qu'un outil
    # déjà enregistré ne pourrait plus jamais recevoir de fichier — le défaut
    # que cette fiche avait précisément corrigé. Le droit porte sur le NOM, et
    # seulement quand il CHANGE vraiment (voir plus bas) : le nom est
    # l'identité de l'outil dans toute l'entreprise, la notice est du contenu.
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

        # ⚠️ Le droit n'est exigé que si le nom CHANGE : la fiche d'outil
        # d'une tâche renvoie le même nom à chaque dépôt de notice, et refuser
        # là serait refuser un geste qui ne touche à rien.
        if new_name != tool.name:
            refus = _require_catalogue()
            if refus:
                return refus

        # ⚠️ Unicité dans toute l'entreprise, hors l'outil courant. Renommer
        # « SAP » le renomme PARTOUT — c'est le but de la mise en commun, et
        # c'est aussi pourquoi ce geste demande le droit.
        autre = outil_par_nom(new_name, creer=False)
        if autre is not None and autre.id != tool.id:
            return jsonify({"error": t("tools.err_nom_pris"),
                            "code": "nom_pris"}), 409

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
    return jsonify({"message": "Outil mis à jour.", "file_path": tool.file_path})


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
            Activities.entity_id.label("entity_id"),
            Entity.name.label("entity_name"),
        )
        .join(task_tools, task_tools.c.task_id == Task.id)
        .join(Activities, Activities.id == Task.activity_id)
        .outerjoin(Entity, Entity.id == Activities.entity_id)
        .filter(task_tools.c.tool_id == tool.id)
        .order_by(func.lower(Entity.name), func.lower(Activities.name),
                  func.lower(Task.name))
        .all()
    )
    # ⚠️ La CARTO de chaque usage. Un outil commun sert dans plusieurs cartos :
    # sans elle, « détacher de 12 tâches » ne dit pas où l'on agit.
    usages = [{
        "task_id": r.task_id,
        "task_name": r.task_name,
        "activity_id": r.activity_id,
        "activity_name": r.activity_name,
        "entity_id": r.entity_id,
        "entity_name": r.entity_name or "",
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
    auth_error = _require_catalogue()
    if auth_error:
        return auth_error
    tool_src = Tool.query.get_or_404(tool_id)
    payload = request.get_json(silent=True) or {}
    replacement_id = payload.get("replacement_id")
    task_ids_filter = payload.get("task_ids")  # optionnel : liste de task_id ciblés

    if not replacement_id:
        return jsonify({"error": t("tools.err_rempl_requis")}), 400

    tool_dst = Tool.query.get(replacement_id)
    if not tool_dst:
        return jsonify({"error": t("tools.err_rempl_introuvable")}), 404

    if tool_src.id == tool_dst.id:
        return jsonify({"error": t("tools.err_rempl_soi")}), 400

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
    return jsonify({"message": f"Usages remplacés.", "replaced_count": len(task_ids)})


# -------------------------
# API: Supprimer un outil
#   - task_ids dans le corps JSON => détachement partiel
#   - force_detach=true          => détacher tout et supprimer
#   - sinon, si usages, renvoyer 409
# -------------------------
@bp_tools.route("/api/tools/<int:tool_id>", methods=["DELETE"])
def delete_tool(tool_id):
    auth_error = _require_catalogue()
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
            return jsonify({"message": "Outil détaché et supprimé.", "deleted": True})
        return jsonify({
            "message": f"Détaché de {len(task_ids_filter)} tâche(s). {remaining} usage(s) restant(s).",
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
    return jsonify({"message": "Outil supprimé.", "deleted": True})
