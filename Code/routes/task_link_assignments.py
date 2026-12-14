# Code/routes/task_link_assignments.py
from flask import Blueprint, request, jsonify, session
from sqlalchemy import text
from Code.extensions import db

task_links_bp = Blueprint('task_links', __name__, url_prefix='/task-links')


def _require_auth():
    if not session.get('user_id'):
        return jsonify({"error": "Non connecté"}), 401
    return None

_table_ensured = False


def ensure_table():
    """Crée la table task_link_assignments via SQLAlchemy (compatible SQLite + PostgreSQL)."""
    global _table_ensured
    if _table_ensured:
        return
    try:
        from Code.models.models import TaskLinkAssignment
        TaskLinkAssignment.__table__.create(db.engine, checkfirst=True)
        _table_ensured = True
    except Exception:
        pass


@task_links_bp.route('/assign', methods=['POST'])
def assign():
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    ensure_table()
    data = request.get_json(force=True) or {}
    link_id = data.get('link_id')
    task_id = data.get('task_id')
    direction = data.get('direction')

    if not link_id or not task_id or not direction:
        return jsonify({"error": "link_id, task_id et direction sont requis"}), 400

    try:
        # Un emplacement de tâche ne porte qu'UNE connexion par sens, et une
        # connexion n'est affectée qu'à une tâche par sens : on libère les deux.
        db.session.execute(
            text("DELETE FROM task_link_assignments "
                 "WHERE direction = :dir AND (link_id = :lid OR task_id = :tid)"),
            {"lid": link_id, "tid": task_id, "dir": direction}
        )
        db.session.execute(
            text("INSERT INTO task_link_assignments (link_id, task_id, direction) VALUES (:lid, :tid, :dir)"),
            {"lid": link_id, "tid": task_id, "dir": direction}
        )
        db.session.commit()
        return jsonify({"ok": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@task_links_bp.route('/<int:link_id>/<direction>', methods=['DELETE'])
def unassign(link_id, direction):
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    ensure_table()
    try:
        db.session.execute(
            text("DELETE FROM task_link_assignments WHERE link_id = :lid AND direction = :dir"),
            {"lid": link_id, "dir": direction}
        )
        db.session.commit()
        return jsonify({"ok": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@task_links_bp.route('/activity/<int:activity_id>', methods=['GET'])
def get_assignments(activity_id):
    auth_error = _require_auth()
    if auth_error:
        return auth_error
    ensure_table()
    try:
        rows = db.session.execute(text("""
            SELECT tla.link_id, tla.task_id, tla.direction
            FROM task_link_assignments tla
            JOIN tasks t ON t.id = tla.task_id
            WHERE t.activity_id = :aid
        """), {"aid": activity_id}).fetchall()
        return jsonify([{"link_id": r[0], "task_id": r[1], "direction": r[2]} for r in rows])
    except Exception:
        db.session.rollback()
        return jsonify([])
