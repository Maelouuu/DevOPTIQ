# Code/routes/roles.py

from flask import Blueprint, request, jsonify
from sqlalchemy import text, func
from Code.extensions import db
from Code.models.models import Role, Entity
from Code.role_i18n import on_role_name_saved
from Code.permissions import is_admin

roles_bp = Blueprint('roles', __name__, url_prefix='/roles')

@roles_bp.route('/list', methods=['GET'])
def list_roles():
    """
    Retourne la liste de tous les rôles, triés par ordre alphabétique insensible à la casse.
    """
    roles = Role.query.order_by(func.lower(Role.name)).all()
    data = [{"id": r.id, "name": r.name} for r in roles]
    return jsonify(data), 200

@roles_bp.route('/garant/activity/<int:activity_id>', methods=['POST'])
def set_garant_role(activity_id):
    """
    Affecte un rôle Garant à une activité.
    JSON attendu : { "role_name": "<str>" }
    - Si le rôle n'existe pas, on le crée
    - On supprime l'ancien Garant (s'il existe)
    - On insère le nouveau (status='Garant')
    """
    data = request.get_json() or {}
    role_name = data.get("role_name", "").strip()
    if not role_name:
        return jsonify({"error": "role_name is required"}), 400

    from Code.roles_communs import role_par_nom
    existing = role_par_nom(role_name, creer=False)
    if not existing:
        existing = role_par_nom(role_name, entity_id=Entity.get_active_id(),
                                hors_carte=True)
        on_role_name_saved(existing, role_name)
        db.session.commit()

    # Supprimer l'ancien Garant
    db.session.execute(
        text("DELETE FROM activity_roles WHERE activity_id=:aid AND LOWER(status)='garant'"),
        {"aid": activity_id}
    )
    # Ajouter le nouveau Garant
    db.session.execute(
        text("INSERT INTO activity_roles (activity_id, role_id, status) VALUES (:aid, :rid, 'Garant')"),
        {"aid": activity_id, "rid": existing.id}
    )
    db.session.commit()

    return jsonify({
        "message": f"Rôle Garant '{existing.name}' assigné à l'activité {activity_id}",
        "role": {"id": existing.id, "name": existing.name}
    }), 200

@roles_bp.route('/<int:role_id>', methods=['PUT'])
def update_role(role_id):
    """
    Met à jour le nom d'un rôle.
    JSON attendu : { "name": "<str>" }
    Si le rôle est utilisé dans des activités (comme garant) ou dans des tâches pour d'autres statuts,
    cette modification doit être répercutée grâce à l'utilisation de l'ID du rôle.
    """
    role = Role.query.get(role_id)
    if not role:
        return jsonify({"error": "Role not found"}), 404
    data = request.get_json() or {}
    new_name = data.get("name", "").strip()
    if not new_name:
        return jsonify({"error": "Name is required"}), 400
    on_role_name_saved(role, new_name)
    db.session.commit()
    return jsonify({"message": "Role updated", "role": {"id": role.id, "name": role.name}}), 200

@roles_bp.route('/<int:role_id>', methods=['DELETE'])
def delete_role(role_id):
    """
    Supprime un rôle.
    Avant suppression, supprime les associations dans les tables activity_roles et task_roles pour éviter les incohérences.

    ⚠️ L'ADMINISTRATEUR, et lui seul. Un rôle est commun à l'entreprise
    (`roles_communs`) : le supprimer emporte ses titulaires, ses liens aux
    activités et aux tâches de TOUTES les cartos, et l'accès qu'il ouvrait.
    Renommer reste permis à qui le pouvait — c'est réversible, ceci ne l'est
    pas. Le masquage du bouton n'est pas une sécurité : le refus est ici.
    """
    if not is_admin():
        return jsonify({"error": "admin_only"}), 403
    role = Role.query.get(role_id)
    if not role:
        return jsonify({"error": "Role not found"}), 404
    # ⚠⚠ TOUT ce qui pend au rôle, déduit du SCHÉMA : `Code/suppression.py`.
    # On n'effaçait ici que `activity_roles` et `task_roles` — DEUX des onze
    # clés étrangères vers `roles`. Les neuf autres (accès par rôle, plans de
    # formation, exigences de domaine, analyses de temps, notes, paliers,
    # séances, titulaires) faisaient refuser la suppression par PostgreSQL,
    # et SQLite ne l'aurait jamais montré : c'est le « je ne peux pas
    # supprimer 3 rôles alors qu'ils n'ont aucun titulaire » du client.
    from Code.suppression import supprimer_role
    supprimer_role(role)
    db.session.commit()
    return jsonify({"message": "Role deleted"}), 200

