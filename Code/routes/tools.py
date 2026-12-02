import json
import json
from flask import Blueprint, request, jsonify, session
from Code.translations import t as _t
from Code.extensions import db
from Code.models.models import Task, Tool, Entity, RecentEvent
from Code.outils_communs import outil_par_nom
from sqlalchemy import func

tools_bp = Blueprint('tools', __name__, url_prefix='/tools')

@tools_bp.route('/add', methods=['POST'])
def add_tools_to_task():
    data = request.get_json()
    if not data or 'task_id' not in data:
        return jsonify({"error": "task_id is required"}), 400

    task = Task.query.get(data['task_id'])
    if not task:
        return jsonify({"error": "Task not found"}), 404

    added_tools = []
    try:
        # (1) Associer des outils existants via leurs IDs
        if 'existing_tool_ids' in data and isinstance(data['existing_tool_ids'], list):
            for tool_id in data['existing_tool_ids']:
                tool = Tool.query.get(tool_id)
                if tool and tool not in task.tools:
                    task.tools.append(tool)
                    added_tools.append({"id": tool.id, "name": tool.name})
        # (2) Créer ou associer de nouveaux outils par leur nom
        if 'new_tools' in data and isinstance(data['new_tools'], list):
            for tool_name in data['new_tools']:
                if tool_name:
                    # ⚠️ Un outil est COMMUN à l'entreprise : on cherche son nom
                    # dans TOUT le catalogue avant d'en créer un. Sans cela,
                    # outiller une tâche fabriquait un second « SAP ».
                    # `entity_id` ne dit plus que la carto d'origine.
                    tool = outil_par_nom(tool_name,
                                         entity_id=Entity.get_active_id())
                    if tool is not None and tool not in task.tools:
                        task.tools.append(tool)
                        added_tools.append({"id": tool.id, "name": tool.name})
        # Log tool-task associations
        for t in added_tools:
            try:
                ev = RecentEvent(
                    event_type='tool_linked',
                    icon='fa-solid fa-link',
                    label=f'{_t("event.tool_linked")} : {t["name"]}',
                    detail=json.dumps({"tool": t["name"], "task": task.name}, ensure_ascii=False),
                    user_id=session.get('user_id'),
                )
                db.session.add(ev)
            except Exception:
                pass
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500

    return jsonify({"task_id": task.id, "added_tools": added_tools}), 200

@tools_bp.route('/all', methods=['GET'])
def get_all_tools():
    """Le catalogue de l'entreprise, chaque outil disant s'il sert DÉJÀ ici.

    ⚠️ C'est la contrepartie obligatoire de la mise en commun. Cette liste
    alimente le sélecteur d'outils d'une tâche : cadrée sur la carto, elle
    montrait 20 ou 30 lignes ; servie entière, elle en montrerait plusieurs
    centaines sur une instance à vingt cartos. On ne la coupe pas — on serait
    revenu à un « SAP » par carto — on MARQUE ce qui sert déjà ici, et l'écran
    pose ces outils en tête. C'est exactement le reproche que le pilote a déjà
    déposé sur les rôles (« Roles are visible for all »), et il n'était pas
    question de le lui livrer une seconde fois.
    """
    from Code.models.models import Activities, task_tools
    tools = Tool.query.order_by(func.lower(Tool.name)).all()

    # ⚠️ UNE requête pour toute la liste, jamais une par outil.
    ici = set()
    eid = Entity.get_active_id()
    if eid:
        ici = {r[0] for r in db.session.execute(
            db.select(task_tools.c.tool_id)
            .join(Task, Task.id == task_tools.c.task_id)
            .join(Activities, Activities.id == Task.activity_id)
            .where(Activities.entity_id == eid)).all()}

    return jsonify([{'id': tool.id, 'name': tool.name,
                     'description': tool.description or '',
                     'file_path': tool.file_path or '',
                     'ici': tool.id in ici} for tool in tools])

@tools_bp.route('/delete', methods=['POST'])
def delete_tool_from_task():
    data = request.get_json()
    if not data or 'task_id' not in data or 'tool_id' not in data:
        return jsonify({"error": "task_id and tool_id are required"}), 400

    task_id = data['task_id']
    tool_id = data['tool_id']

    task = Task.query.get(task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404

    tool = Tool.query.get(tool_id)
    if not tool:
        return jsonify({"error": "Tool not found"}), 404

    if tool not in task.tools:
        return jsonify({"error": "Tool is not associated with this task"}), 404

    try:
        task.tools.remove(tool)
        db.session.commit()
        return jsonify({"message": "Tool removed from task"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500
