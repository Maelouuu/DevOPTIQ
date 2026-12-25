"""Partage d'une cartographie : accès par rôle, et modifications proposées.

Deux mécanismes, un seul écran côté interface :

* **l'accès** — une carto peut devenir COMMUNE, et on l'ouvre à des rôles.
  Personne n'est nommé : qui reçoit le rôle demain y accède sans qu'on y
  revienne. Aucun rôle coché = ouverte à tous les comptes ;
* **les modifications** — sur une carto commune, un compte ordinaire dépose une
  proposition ; un champion ou un administrateur l'applique ou la refuse. La
  proposition appliquée écrit sur la carto commune, donc sur ce que TOUT LE
  MONDE voit : il n'y a rien à propager, c'est la même ligne.

Le diagramme proposé est recopié dans la proposition. Sans cette copie, une
proposition renverrait à un état qui a pu bouger entre son dépôt et son examen.
"""
import json
from datetime import datetime

from flask import (Blueprint, Response, jsonify, redirect, render_template,
                   request, session, url_for)

from Code.carto_access import (
    entity_user_ids,
    access_summary, can_edit, can_manage_access, can_read, can_review,
    entity_role_ids, set_access, user_role_ids,
)
from Code.extensions import db
from Code.models.models import CartoChangeRequest, Entity, Role, User, UserRole
from Code.permissions import current_user, is_admin, is_coordinator
from Code.translations import t as _t

carto_sharing_bp = Blueprint("carto_sharing", __name__, url_prefix="/cartography")

# La page vit à la racine (/share) : c'est un lieu, pas une API de la carto.


def _nom_compte(u):
    if not u:
        return "—"
    return f"{u.first_name} {u.last_name}".strip() or u.email


def _connecte():
    return current_user() if session.get("user_id") else None


def _diagram(donnees):
    try:
        return json.loads(donnees) if donnees else None
    except (ValueError, TypeError):
        return None


# ─────────────────────────────────────────────
# ACCÈS À UNE CARTO
# ─────────────────────────────────────────────

@carto_sharing_bp.route("/api/access/<int:entity_id>")
def get_access(entity_id):
    """État de partage d'une carto : commune ou non, rôles ouverts, mes droits."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404

    return jsonify(access_summary(entity, user))


@carto_sharing_bp.route("/api/access/<int:entity_id>", methods=["POST"])
def post_access(entity_id):
    """Règle qui accède à la carto. Réservé aux champions et administrateurs."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    if not can_manage_access(entity, user):
        return jsonify({"error": "Réservé aux champions et administrateurs",
                        "code": "forbidden"}), 403

    data = request.get_json(silent=True) or {}
    partage = bool(data.get("is_shared"))
    try:
        role_ids = [int(x) for x in (data.get("role_ids") or [])]
    except (TypeError, ValueError):
        return jsonify({"error": "Liste de rôles invalide"}), 400

    set_access(entity, partage, role_ids)
    db.session.commit()
    return jsonify({"status": "ok", **access_summary(entity, user)})


# ─────────────────────────────────────────────
# QUI OUVRE QUOI — la matrice rôles × cartos
# ─────────────────────────────────────────────
# Régler l'accès carto par carto oblige à tenir la vue d'ensemble de tête :
# on ouvrait une carto, on changeait d'entité, on recommençait. La MATRICE
# montre le tout — un rôle en ligne, une carto en colonne — et c'est la
# comparaison entre lignes qui renseigne.
#
# ⚠️ Deux pièges, annoncés par l'écran parce qu'ils décident de qui voit quoi :
#   · une carto PRIVÉE ignore les rôles (`can_read` rend la main au
#     propriétaire avant de les consulter) : cocher la rend commune ;
#   · une carto commune SANS aucun rôle autorisé est ouverte à TOUS. Y poser
#     le premier rôle la RESTREINT — cocher peut retirer l'accès à des gens
#     qui l'avaient.

def _cartos_reglables(user):
    """Les cartos dont ce compte règle l'accès, indexées par id."""
    return {e.id: e for e in Entity.accessible(user.id) if can_manage_access(e, user)}


#: Le libellé de chaque palier, dans la langue de l'interface.
LIBELLE_PALIER = {
    "user": "account.status_user",
    "champion": "account.status_champion",
    "coordinateur": "account.status_coordinator",
    "admin": "account.status_admin",
}


def _lignes_statuts(cartos, lang):
    from Code.carto_access import entity_statuts
    from Code.permissions import PALIERS
    from Code.translations import t
    ouverts = {e.id: entity_statuts(e) for e in cartos}
    from Code.carto_access import STATUT_VERROU
    return [{"cle": p, "nom": t(LIBELLE_PALIER[p], lang),
             "verrou": p == STATUT_VERROU,
             "cartos": sorted(e.id for e in cartos if p in ouverts[e.id])}
            for p in PALIERS]


def _lignes_personnes(cartos):
    """Les comptes nommés, carto par carto.

    ⚠️⚠️ UNE ligne ici L'EMPORTE sur tout le reste : `can_read` rend la main
    dès qu'un compte est nommé, AVANT de regarder son palier ou ses rôles.
    Décocher « champion » ne retire donc rien à celui qui est nommé à côté —
    c'est la règle, et l'écran la dit.
    ⚠️ Et une ligne RESTREINT la carto : « commune sans aucun rôle coché »
    veut dire « ouverte à tous » tant qu'il n'y a AUCUNE restriction. Nommer
    quelqu'un en est une.
    ⚠️ Une requête pour les comptes, une par carto pour ses nommés — jamais
    une par (compte, carto) : c'est la forme qui a mis le tableau des
    compétences à deux minutes et demie.
    """
    from Code.models.models import User
    nommes = {e.id: entity_user_ids(e.id) for e in cartos}
    lignes = []
    for u in User.query.all():
        nom = ("%s %s" % (u.first_name or "", u.last_name or "")).strip()
        lignes.append({
            "id": u.id,
            "nom": nom or (u.email or ""),
            "sous": u.email or "",
            "cartos": sorted(e.id for e in cartos if u.id in nommes[e.id]),
        })
    lignes.sort(key=lambda x: (x["nom"] or "").lower())
    return lignes


def _matrice(user):
    from Code.role_i18n import nom_affiche
    lang = session.get("lang", "fr")
    cartos = sorted(_cartos_reglables(user).values(), key=lambda e: (e.name or "").lower())
    ouverts = {e.id: entity_role_ids(e.id) for e in cartos}
    nommes = {e.id: entity_user_ids(e.id) for e in cartos}
    lignes = []
    for r in Role.query.all():
        lignes.append({
            "id": r.id,
            "nom": nom_affiche(r, lang),
            "cartos": sorted(e.id for e in cartos if r.id in ouverts[e.id]),
        })
    lignes.sort(key=lambda x: (x["nom"] or "").lower())
    return {
        "peut": True,
        "cartos": [{"id": e.id, "name": e.name,
                    "commune": bool(getattr(e, "is_shared", False)),
                    # ⚠️ Même règle que `can_read` : nommer quelqu'un est déjà
                    # une restriction.
                    "ouverte_a_tous": (bool(getattr(e, "is_shared", False))
                                       and not ouverts[e.id] and not nommes[e.id]),
                    "n_roles": len(ouverts[e.id])} for e in cartos],
        "roles": lignes,
        "statuts": _lignes_statuts(cartos, lang),
        "personnes": _lignes_personnes(cartos),
    }


@carto_sharing_bp.route("/api/access/matrice")
def get_matrice():
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    if not can_manage_access(None, user):
        return jsonify({"peut": False, "cartos": [], "roles": [], "statuts": []}), 403
    return jsonify(_matrice(user))


@carto_sharing_bp.route("/api/access/matrice", methods=["POST"])
def post_matrice():
    """Applique des CASES, une par une : cocher une colonne ou une ligne, c'est
    en envoyer plusieurs.

    ⚠️ Jamais la table entière : deux personnes qui règlent l'accès en même
    temps s'effaceraient l'une l'autre, et une case oubliée dans l'envoi
    fermerait un accès que personne n'a décidé de fermer.
    """
    from Code.models.models import EntityRoleAccess

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    if not can_manage_access(None, user):
        return jsonify({"error": "Réservé aux coordinateurs et administrateurs",
                        "code": "forbidden"}), 403

    corps = request.get_json(silent=True) or {}
    cases = corps.get("cases")
    cases_statut = corps.get("cases_statut")
    cases_pers = corps.get("cases_personne")
    if not any(isinstance(x, list) for x in (cases, cases_statut, cases_pers)):
        return jsonify({"error": "Cases attendues"}), 400
    cases = cases if isinstance(cases, list) else []
    cases_statut = cases_statut if isinstance(cases_statut, list) else []
    cases_pers = cases_pers if isinstance(cases_pers, list) else []

    reglables = _cartos_reglables(user)
    roles = {r.id: r for r in Role.query.all()}
    communes = []
    for case in cases[:2000]:
        if not isinstance(case, dict):
            continue
        try:
            eid, rid = int(case.get("entity_id")), int(case.get("role_id"))
        except (TypeError, ValueError):
            continue
        entite = reglables.get(eid)
        if entite is None or rid not in roles:
            continue
        ligne = EntityRoleAccess.query.filter_by(entity_id=eid, role_id=rid).first()
        if case.get("on") and ligne is None:
            if not getattr(entite, "is_shared", False):
                entite.is_shared = True
                communes.append(eid)
            db.session.add(EntityRoleAccess(entity_id=eid, role_id=rid))
        elif not case.get("on") and ligne is not None:
            db.session.delete(ligne)

    # ⚠️ Les personnes : même forme que les rôles — une CASE à la fois,
    # jamais la table entière.
    # ⚠️⚠️ Nommer quelqu'un ne rend PAS la carto commune, contrairement à
    # cocher un rôle : l'accès nommé ouvre une carto privée aussi, et c'est
    # tout son intérêt — pendant la création elle ne l'est pas encore, et
    # c'est pourtant là qu'un champion doit pouvoir la dessiner.
    from Code.models.models import EntityUserAccess, User
    comptes = {u.id for u in User.query.with_entities(User.id).all()}
    for case in cases_pers[:2000]:
        if not isinstance(case, dict):
            continue
        try:
            eid, uid = int(case.get("entity_id")), int(case.get("user_id"))
        except (TypeError, ValueError):
            continue
        if reglables.get(eid) is None or uid not in comptes:
            continue
        ligne = EntityUserAccess.query.filter_by(entity_id=eid, user_id=uid).first()
        if case.get("on") and ligne is None:
            db.session.add(EntityUserAccess(entity_id=eid, user_id=uid))
        elif not case.get("on") and ligne is not None:
            db.session.delete(ligne)

    from Code.carto_access import set_statut
    for case in cases_statut[:200]:
        if not isinstance(case, dict):
            continue
        try:
            eid = int(case.get("entity_id"))
        except (TypeError, ValueError):
            continue
        entite = reglables.get(eid)
        if entite is None:
            continue
        ouvert = bool(case.get("on"))
        if ouvert and not getattr(entite, "is_shared", False):
            entite.is_shared = True
            communes.append(eid)
        set_statut(entite, str(case.get("statut") or ""), ouvert)

    db.session.commit()
    rep = _matrice(user)
    rep["rendues_communes"] = communes
    return jsonify(rep)


# ─────────────────────────────────────────────
# VIGNETTE D'UNE CARTO
# ─────────────────────────────────────────────
# On reconnaît sa cartographie à sa FORME : le dessin des bandes, la trajectoire
# des flèches, la répartition des activités. Une abstraction en barres de couleur
# rendait toutes les cartos identiques. On rend donc la vraie carte, en petit.

# Au-delà, le SVG pèse plus qu'il n'informe : à cette taille on ne distingue
# plus une flèche de plus.
_VIGNETTE_MAX_FORMES = 400
_VIGNETTE_MAX_LIENS = 500
# Un SVG Visio d'origine peut peser plusieurs Mo : au-delà on renonce plutôt
# que de faire ramer la page pour une image de 220 px de large.
_VIGNETTE_MAX_SVG = 3 * 1024 * 1024


def _echap_couleur(valeur, defaut="#94a3b8"):
    """Une couleur de carto part telle quelle dans le SVG : on la borne."""
    v = (valeur or "").strip()
    if len(v) > 24 or any(c in v for c in '<>"\'&'):
        return defaut
    return v or defaut


def _points_du_lien(conn, boites):
    """Le tracé réel de la flèche, ou à défaut la droite entre les deux formes."""
    for cle in ("_computedOrthopts", "userPts", "customPath"):
        pts = conn.get(cle)
        if isinstance(pts, list) and len(pts) >= 2:
            sortie = [(p.get("x"), p.get("y")) for p in pts
                      if isinstance(p, dict) and p.get("x") is not None
                      and p.get("y") is not None]
            if len(sortie) >= 2:
                return sortie
    a = boites.get(str(conn.get("fromId")))
    b = boites.get(str(conn.get("toId")))
    if a and b:
        return [(a[0] + a[2] / 2, a[1] + a[3] / 2), (b[0] + b[2] / 2, b[1] + b[3] / 2)]
    return []


def _svg_vignette(entity):
    """SVG de la carto d'une entité, ou None si elle n'a rien à montrer."""
    diagram = _diagram(entity.optiqcarto_data)
    if not diagram:
        # Cartos importées avant `optiqcarto_data` : le SVG Visio est tout ce
        # qu'on a, et c'est déjà la carte d'origine.
        brut = entity.svg_content or ""
        if brut.strip().startswith("<") and len(brut) <= _VIGNETTE_MAX_SVG:
            return brut
        return None
    return _svg_depuis_diagramme(diagram)


def _svg_depuis_diagramme(diagram):
    """Rend un diagramme en SVG — la vignette de la galerie (page Partage).

    ⚠️ La comparaison AVANT / APRÈS d'une proposition ne passe plus par ici :
    elle montre les vraies cartos (static/js/carto_comparaison.js).
    """
    bandes = [b for b in (diagram.get("bands") or []) if not b.get("deleted")]
    formes = list(diagram.get("shapes") or [])
    if not bandes and not formes:
        return None

    # Les bandes s'empilent depuis y = -200 (repère d'OptiqCarto).
    y, rubans = -200.0, []
    for b in bandes:
        h = float(b.get("height") or 0)
        rubans.append((y, h, _echap_couleur(b.get("color"), "#d1d5db")))
        y += h

    boites = {}
    x0, y0 = 0.0, (-200.0 if bandes else None)
    x1, y1 = float(diagram.get("bandWidth") or 0), y
    for f in formes:
        fx, fy = float(f.get("x") or 0), float(f.get("y") or 0)
        fw, fh = float(f.get("w") or 0), float(f.get("h") or 0)
        boites[str(f.get("id"))] = (fx, fy, fw, fh)
        x0, y0 = min(x0, fx), (fy if y0 is None else min(y0, fy))
        x1, y1 = max(x1, fx + fw), max(y1, fy + fh)
    if y0 is None:
        y0 = 0.0
    marge = max(40.0, (x1 - x0) * 0.02)
    x0, y0, x1, y1 = x0 - marge, y0 - marge, x1 + marge, y1 + marge
    largeur, hauteur = max(1.0, x1 - x0), max(1.0, y1 - y0)

    # Un trait de vignette doit rester visible : on l'exprime en fraction de la
    # largeur totale, sinon il disparaît sur les grandes cartos.
    trait = max(1.5, largeur / 700.0)

    parts = [f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{largeur:.1f}" '
             f'height="{hauteur:.1f}" fill="#f7f9fc"/>']
    for by, bh, couleur in rubans:
        parts.append(f'<rect x="{x0:.1f}" y="{by:.1f}" width="{largeur:.1f}" '
                     f'height="{max(1.0, bh):.1f}" fill="{couleur}" opacity="0.45"/>')

    for c in (diagram.get("connections") or [])[:_VIGNETTE_MAX_LIENS]:
        pts = _points_du_lien(c, boites)
        if len(pts) < 2:
            continue
        chemin = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        parts.append(f'<polyline points="{chemin}" fill="none" '
                     f'stroke="{_echap_couleur(c.get("color"), "#64748b")}" '
                     f'stroke-width="{trait:.2f}" stroke-opacity="0.7" '
                     f'stroke-linejoin="round" stroke-linecap="round"/>')

    for f in formes[:_VIGNETTE_MAX_FORMES]:
        fx, fy, fw, fh = boites[str(f.get("id"))]
        if fw <= 0 or fh <= 0:
            continue
        couleur = _echap_couleur(f.get("color"))
        if f.get("type") == "decision":
            cx, cy = fx + fw / 2, fy + fh / 2
            parts.append(f'<polygon points="{cx:.1f},{fy:.1f} {fx + fw:.1f},{cy:.1f} '
                         f'{cx:.1f},{fy + fh:.1f} {fx:.1f},{cy:.1f}" fill="{couleur}"/>')
        else:
            rayon = min(fw, fh) * (0.5 if f.get("type") == "start-end" else 0.14)
            parts.append(f'<rect x="{fx:.1f}" y="{fy:.1f}" width="{fw:.1f}" '
                         f'height="{fh:.1f}" rx="{rayon:.1f}" fill="{couleur}"/>')


    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="{x0:.1f} {y0:.1f} {largeur:.1f} {hauteur:.1f}" '
            f'preserveAspectRatio="xMidYMid meet">' + "".join(parts) + "</svg>")


def _marques_du_changement(avant, apres):
    """Quelles formes signaler, de chaque côté, et de quelle couleur."""
    def index(d):
        return {str(s.get("id")): s for s in ((d or {}).get("shapes") or [])}

    fa, fb = index(avant), index(apres)
    m_avant, m_apres = {}, {}
    for i in fa.keys() - fb.keys():
        m_avant[i] = "removed"
    for i in fb.keys() - fa.keys():
        m_apres[i] = "added"
    for i in fa.keys() & fb.keys():
        a, b = fa[i], fb[i]
        if ((a.get("label") or "") != (b.get("label") or "")
                or a.get("x") != b.get("x") or a.get("y") != b.get("y")):
            m_avant[i] = m_apres[i] = "changed"
    return m_avant, m_apres


@carto_sharing_bp.route("/api/access/<int:entity_id>/thumbnail.svg")
def get_thumbnail(entity_id):
    """La carto en image, pour la galerie de la page Partage."""
    user = _connecte()
    if not user:
        return ("", 401)

    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return ("", 404)

    svg = _svg_vignette(entity)
    if not svg:
        return ("", 404)
    reponse = Response(svg, mimetype="image/svg+xml")
    # Privée : une carto commune n'est pas publique pour autant.
    reponse.headers["Cache-Control"] = "private, max-age=120"
    return reponse


def _diagramme_de_proposition(change_id, quel):
    """(diagramme, erreur_http) pour l'avant ou l'après d'une proposition."""
    from Code.models.models import CartoChangeRequest

    user = _connecte()
    if not user:
        return None, 401
    if quel not in ("avant", "apres"):
        return None, 404

    cr = db.session.get(CartoChangeRequest, change_id)
    if not cr:
        return None, 404
    entity = db.session.get(Entity, cr.entity_id)
    # L'auteur relit sa propre proposition ; les autres doivent pouvoir arbitrer.
    if not (cr.author_id == user.id or can_review(entity, user)):
        return None, 404

    diagram = _diagram(cr.base_diagram if quel == "avant" else cr.diagram)
    return (diagram, None) if diagram else (None, 404)


@carto_sharing_bp.route("/api/changes/<int:change_id>/diagramme/<quel>")
def get_diagramme_changement(change_id, quel):
    """Le diagramme brut, au format que l'éditeur sait charger.

    C'est ce que consomme le viewer de proposition : même JSON que
    `/api/load/<nom>`, donc même rendu — pas une vignette reconstruite.
    """
    diagram, err = _diagramme_de_proposition(change_id, quel)
    if err:
        return jsonify({"error": "Introuvable"}), err
    return jsonify(diagram)


@carto_sharing_bp.route("/changes/<int:change_id>/apercu/<quel>")
def page_apercu_changement(change_id, quel):
    """La carto d'une proposition, affichée par le VRAI moteur.

    C'est ce que montre la comparaison AVANT / APRÈS (carto_comparaison.js),
    en vignette comme en grand : le viewer d'OptiqCarto rend exactement ce que
    rend l'éditeur. Les schémas SVG reconstruits d'autrefois se comparaient
    mal — ce n'était pas la carte. Un seul crochet suffit :
    `OPTIQCARTO_LOAD_URL`, qui dit au viewer d'où vient le diagramme.
    """
    from flask import render_template
    from Code.translations import TRANSLATIONS

    diagram, err = _diagramme_de_proposition(change_id, quel)
    if err:
        return ("", err)

    cr = db.session.get(CartoChangeRequest, change_id)
    entity = db.session.get(Entity, cr.entity_id)
    lang = session.get("lang", "fr")
    return render_template(
        "cartography_viewer.html",
        entity_name=(entity.name if entity else ""),
        entity_id=(entity.id if entity else None),
        has_optiqcarto=True,
        has_vsdx=False,
        active_calque_id=None,
        active_calque_name="",
        i18n_data=TRANSLATIONS.get(lang, TRANSLATIONS["fr"]),
        carto_load_url=f"/cartography/api/changes/{change_id}/diagramme/{quel}",
    )


@carto_sharing_bp.route("/api/access/previews")
def get_previews():
    """Chiffres de chaque carto ouverte au compte (l'image vient de thumbnail.svg)."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    from Code.models.models import Activities

    sorties = []
    for e in Entity.accessible(user.id):
        autorises = entity_role_ids(e.id)
        sorties.append({
            "id": e.id,
            "name": e.name,
            "is_shared": bool(e.is_shared),
            "is_owner": e.owner_id in (None, user.id),
            "activities": Activities.query.filter_by(entity_id=e.id).count(),
            "roles_open": len(autorises),
            "open_to_all": bool(e.is_shared and not autorises),
            "has_thumbnail": _svg_vignette(e) is not None,
        })
    return jsonify({"maps": sorties})


# ─────────────────────────────────────────────
# RÔLES ET LEURS TITULAIRES
# ─────────────────────────────────────────────
# Régler l'accès sans pouvoir dire QUI tient le rôle obligeait à faire l'aller-
# retour avec la page Rôles. Les deux moitiés de la même décision vivent donc
# ici, et la page /share les montre côte à côte.

def _fiche_compte(u):
    return {"id": u.id, "name": _nom_compte(u), "email": u.email,
            "status": u.status or "user"}


@carto_sharing_bp.route("/api/access/<int:entity_id>/roles")
def get_roles(entity_id):
    """Rôles de la carto, leurs titulaires, et qui accède au total."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404

    comptes = User.query.order_by(User.first_name, User.last_name).all()
    par_id = {u.id: u for u in comptes}
    autorises = entity_role_ids(entity.id)
    from Code.carto_access import entity_user_ids
    nommes = entity_user_ids(entity.id)

    roles = []
    for r in Role.query.order_by(Role.name).all():
        titulaires = [par_id[ur.user_id]
                      for ur in UserRole.query.filter_by(role_id=r.id).all()
                      if ur.user_id in par_id]
        roles.append({
            "id": r.id, "name": r.name,
            "granted": r.id in autorises,
            "holders": [_fiche_compte(u) for u in
                        sorted(titulaires, key=lambda u: _nom_compte(u).lower())],
        })

    # Qui ouvre la carto, et à quel titre : c'est la vérification d'un coup
    # d'œil qu'on ne pouvait faire nulle part.
    portee = []
    for u in comptes:
        if not can_read(entity, u):
            continue
        if entity.owner_id == u.id:
            motif = "owner"
        elif u.id in nommes:
            # ⚠️ AVANT le palier et avant « ouverte à tous » : un compte à qui
            # la carto a été CONFIÉE y accède à ce titre, et c'est ce qu'il
            # faut lire — pas « ouverte à tous », qui dit le contraire.
            motif = "nomme"
        elif is_admin(u):
            motif = "admin"
        elif is_coordinator(u):
            motif = "champion"
        elif not autorises:
            motif = "all"
        else:
            motif = "role"
        noms = [r["name"] for r in roles
                if r["granted"] and any(h["id"] == u.id for h in r["holders"])]
        portee.append({**_fiche_compte(u), "reason": motif, "roles": noms})

    return jsonify({
        **access_summary(entity, user),
        "roles": roles,
        "accounts": [_fiche_compte(u) for u in comptes],
        "reach": portee,
    })


@carto_sharing_bp.route("/api/access/<int:entity_id>/roles/<int:role_id>/holders",
                        methods=["POST"])
def post_role_holders(entity_id, role_id):
    """Ajoute ou retire des titulaires — par PAIRE (compte, rôle).

    ⚠️ Les endpoints de la page RH remplacent TOUS les rôles d'une personne
    (delete puis insert) : les appeler d'ici lui retirerait ses rôles sur les
    autres cartos. On ne touche donc qu'au couple visé.
    """
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    if not can_manage_access(entity, user):
        return jsonify({"error": "Réservé aux champions et administrateurs",
                        "code": "forbidden"}), 403

    role = db.session.get(Role, role_id)
    if not role:
        return jsonify({"error": "Rôle introuvable"}), 404

    data = request.get_json(silent=True) or {}
    try:
        a_ajouter = {int(x) for x in (data.get("add") or [])}
        a_retirer = {int(x) for x in (data.get("remove") or [])}
    except (TypeError, ValueError):
        return jsonify({"error": "Liste de comptes invalide"}), 400

    for uid in a_ajouter:
        if db.session.get(User, uid) is None:
            continue
        lien = UserRole.query.filter_by(user_id=uid, role_id=role.id).first()
        if not lien:
            # ⚠️ On attache à CETTE carto : le geste la nomme, et sans attache
            # le poids du titulaire sommerait toutes les cartos du rôle — donc
            # le même chiffre pour tous ses titulaires.
            db.session.add(UserRole(user_id=uid, role_id=role.id,
                                    entity_id=entity.id))
        elif lien.entity_id is None:
            # ⚠️ On REMPLIT une attache vide, on n'en DÉPLACE jamais une
            # posée : ce clic dit « cette personne tient ce rôle », et
            # l'attache est un second fait, plus lourd (il décide de sa charge
            # mesurée). Un second fait ne s'écrit pas par un geste qui visait
            # le premier — surtout depuis la page RH, où la carto du bandeau
            # peut n'être que celle qu'on regardait. Le déplacement se fait
            # explicitement (`POST /gestion_rh/role_carto`), et l'écran montre
            # l'attache pour que rien ne soit invisible.
            lien.entity_id = entity.id
    if a_retirer:
        UserRole.query.filter(UserRole.role_id == role.id,
                              UserRole.user_id.in_(a_retirer)).delete(
            synchronize_session=False)
    db.session.commit()

    titulaires = [db.session.get(User, ur.user_id)
                  for ur in UserRole.query.filter_by(role_id=role.id).all()]
    return jsonify({"status": "ok", "role_id": role.id,
                    "holders": [_fiche_compte(u) for u in titulaires if u]})


# ─────────────────────────────────────────────
# MODIFICATIONS PROPOSÉES
# ─────────────────────────────────────────────

def _resume_changement(avant, apres):
    """Ce qui change entre deux diagrammes, en langage de carto.

    On compare des FORMES et des FLÈCHES, pas du JSON : un examinateur veut
    savoir « 2 activités ajoutées, 1 renommée », pas lire un diff.
    """
    def index(diag):
        formes, liens = {}, set()
        for s in (diag or {}).get("shapes", []) or []:
            formes[str(s.get("id"))] = s
        for c in (diag or {}).get("connections", []) or []:
            liens.add((str(c.get("fromId")), str(c.get("toId"))))
        return formes, liens

    fa, la = index(avant)
    fb, lb = index(apres)

    ajoutees = [fb[i] for i in fb.keys() - fa.keys()]
    retirees = [fa[i] for i in fa.keys() - fb.keys()]
    renommees, deplacees = [], []
    for i in fa.keys() & fb.keys():
        a, b = fa[i], fb[i]
        if (a.get("label") or "") != (b.get("label") or ""):
            renommees.append({"from": a.get("label") or "", "to": b.get("label") or ""})
        elif a.get("x") != b.get("x") or a.get("y") != b.get("y"):
            deplacees.append(b.get("label") or "")

    def nom(s):
        return s.get("label") or s.get("name") or "—"

    return {
        "added": [nom(s) for s in ajoutees],
        "removed": [nom(s) for s in retirees],
        "renamed": renommees,
        "moved": deplacees,
        "links_added": len(lb - la),
        "links_removed": len(la - lb),
        "counts": {
            "shapes_before": len(fa), "shapes_after": len(fb),
            "links_before": len(la), "links_after": len(lb),
        },
    }


def _en_json(cr, user, avec_resume=False):
    out = {
        "id": cr.id,
        "entity_id": cr.entity_id,
        "entity_name": cr.entity.name if cr.entity else None,
        "author": _nom_compte(cr.author),
        "author_id": cr.author_id,
        "is_mine": bool(user and cr.author_id == user.id),
        "title": cr.title or "",
        "message": cr.message or "",
        "status": cr.status,
        "created_at": cr.created_at.isoformat() if cr.created_at else None,
        "reviewed_at": cr.reviewed_at.isoformat() if cr.reviewed_at else None,
        "reviewer": _nom_compte(cr.reviewer) if cr.reviewer_id else None,
        "review_comment": cr.review_comment or "",
    }
    if avec_resume:
        # Référence = ce que l'auteur avait sous les yeux quand il a proposé.
        # Sans base_diagram, on compare à la carto telle qu'elle est aujourd'hui.
        base = _diagram(cr.base_diagram)
        if base is None and cr.entity is not None:
            base = _diagram(cr.entity.optiqcarto_data)
        out["summary"] = _resume_changement(base, _diagram(cr.diagram))
    return out


# ═══════════════════════════════════════════════════════════════════════════
#  LA CARTE : à qui on la confie, qui la soumet, qui la valide
#
#  Demandé le 2026-12-05 : « le coordinateur crée une entité, la partage à un
#  champion ; le champion crée la carto, la soumet au coordinateur qui valide ;
#  une fois validé la carto devient publique et ouverte au champion en
#  question et au coordinateur ».
#
#  ⚠️ Ce n'est PAS le socle (`/activities/api/propositions/socle`), qui porte
#  sur les FICHES et ne commence qu'une fois la carte validée.
# ═══════════════════════════════════════════════════════════════════════════

@carto_sharing_bp.route("/api/access/<int:entity_id>/comptes/<int:user_id>",
                        methods=["POST"])
def post_compte_nomme(entity_id, user_id):
    """Confie la carto à un compte, ou la lui retire — par PAIRE.

    ⚠️ Jamais « voici la liste entière » : deux personnes qui règlent l'accès
    en même temps s'effaceraient l'une l'autre, et un compte oublié dans
    l'envoi fermerait un accès que personne n'a décidé de fermer. C'est la
    règle déjà tenue par la matrice des accès.

    ⚠️⚠️ Et l'écran doit dire ce que cela CHANGE : confier une carto commune
    à un compte nommé la RESTREINT (voir `can_read`). La réponse renvoie donc
    `restreinte`, pour que l'écran l'annonce au lieu de le faire découvrir.
    """
    from Code.carto_access import entity_user_ids, set_acces_nomme

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    if not can_manage_access(entity, user):
        return jsonify({"error": "Non autorisé"}), 403

    cible = db.session.get(User, user_id)
    if cible is None:
        return jsonify({"error": "Compte introuvable"}), 404

    corps = request.get_json(silent=True) or {}
    ouvert = bool(corps.get("ouvert"))
    set_acces_nomme(entity, user_id, ouvert)
    db.session.commit()
    nommes = entity_user_ids(entity.id)
    return jsonify({"status": "ok", "ouvert": user_id in nommes,
                    "n_nommes": len(nommes),
                    "restreinte": bool(nommes)})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/etat")
def get_carto_etat(entity_id):
    """Où en est cette carte, et ce que CE compte peut en faire."""
    from Code.carto_validation import etat as _etat_carte

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    return jsonify(_etat_carte(entity, user))


@carto_sharing_bp.route("/api/carto/a_valider")
def get_cartes_a_valider():
    """Les cartes qui attendent une décision de ce compte.

    Source unique du compteur et de la liste : le chiffre annoncé et ce qui
    s'ouvre ne peuvent pas diverger.
    """
    from Code.carto_validation import a_valider, etat as _etat_carte

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    return jsonify({"cartes": [_etat_carte(e, user) for e in a_valider(user)]})


def _carte_et_corps(entity_id):
    user = _connecte()
    if not user:
        return None, None, None, (jsonify({"error": "Non connecté"}), 401)
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return None, None, None, (jsonify({"error": "Entité introuvable"}), 404)
    return user, entity, (request.get_json(silent=True) or {}), None


@carto_sharing_bp.route("/api/carto/<int:entity_id>/confiables")
def get_carto_confiables(entity_id):
    """À qui cette carte peut être confiée.

    ⚠️ Seuls ceux qui peuvent la DESSINER : confier à un compte sans
    `propose_carto` ouvrirait l'accès sans le crayon, et le coordinateur
    attendrait une carto que l'autre ne peut pas faire.
    """
    from Code.carto_validation import confiables, peut_confier

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    if not peut_confier(entity, user):
        return jsonify({"error": _t('carte.err_pas_confieur'),
                        "code": "pas_confieur"}), 403
    return jsonify({"carto": entity.name, "entity_id": entity.id,
                    "consigne": getattr(entity, "carto_consigne", None) or "",
                    "comptes": confiables(entity, user)})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/confier", methods=["POST"])
def post_carto_confier(entity_id):
    """Le coordinateur confie la carte à des champions, avec son mot.

    ⚠️⚠️ C'est LE geste qui manquait. Sans lui, le propriétaire d'une
    entité neuve ne lisait que « Valider » éteint et « il faut une carte » :
    autrement dit « dessine-la toi-même », quand c'est au champion de la
    faire.
    """
    from Code.carto_validation import confier, peut_confier

    user, entity, corps, refus = _carte_et_corps(entity_id)
    if refus:
        return refus
    if not peut_confier(entity, user):
        return jsonify({"error": _t('carte.err_pas_confieur'),
                        "code": "pas_confieur"}), 403
    ok, code = confier(entity, user, corps.get("user_ids"),
                       corps.get("consigne"),
                       plusieurs=bool(corps.get("plusieurs")))
    if not ok:
        return jsonify({"error": _t('carte.err_' + code), "code": code}), 409
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/reprendre",
                        methods=["POST"])
def post_carto_reprendre(entity_id):
    """Le coordinateur reprend la carte : plus aucun champion dessus.

    ⚠️⚠️ C'est la porte de sortie du gel du 09/12 : depuis que le
    propriétaire ne dessine ni ne valide une carte confiée à quelqu'un
    d'autre, rien ne la lui rendait si le champion s'en désintéresse ou
    quitte l'entreprise.

    ⚠️ Le droit est celui de CONFIER (`peut_confier`) : reprendre, c'est
    confier à l'envers — un second droit pour le même geste finirait par
    dire autre chose.
    """
    from Code.carto_validation import peut_confier, reprendre

    user, entity, _corps, refus = _carte_et_corps(entity_id)
    if refus:
        return refus
    if not peut_confier(entity, user):
        return jsonify({"error": _t('carte.err_pas_confieur'),
                        "code": "pas_confieur"}), 403
    ok, code = reprendre(entity, user)
    if not ok:
        return jsonify({"error": _t('carte.err_' + code), "code": code}), 409
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/consigne")
def get_carto_consigne(entity_id):
    """La consigne que CE compte n'a pas encore lue, ou rien.

    ⚠️ Rend 200 avec `consigne: null` plutôt qu'un 404 : « il n'y a rien à
    lire » est une réponse, pas une erreur, et la fenêtre ne doit pas
    journaliser un échec à chaque ouverture de la page Carte.
    """
    from Code.carto_validation import consigne_pour

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    return jsonify({"consigne": consigne_pour(entity, user)})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/consulter",
                        methods=["POST"])
def post_carto_consulter(entity_id):
    """Ouvrir une carte qu'on vient de vous confier : on l'ACTIVE.

    ⚠⚠ Et si elle a été confiée SANS un mot, on marque la ligne lue au
    passage : la fenêtre de la consigne n'aurait rien à montrer, la ligne
    resterait « pas lue » pour toujours, et le bandeau reviendrait à chaque
    page. S'il y a un mot, en revanche, c'est « Compris » qui le marquera —
    le faire ici ferait disparaître le message avant qu'on l'ait vu.
    """
    from Code.carto_validation import marquer_consigne_vue

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404

    if not (getattr(entity, "carto_consigne", None) or "").strip():
        marquer_consigne_vue(entity, user)
    # ⚠️⚠️ `set_active` et plus une affectation NUE, et APRÈS le commit de
    # `marquer_consigne_vue` : elle retient la carto sur le COMPTE, et
    # `_memoriser_active` écrit sur une connexion dédiée — sous SQLite une
    # transaction ORM encore ouverte la ferait échouer en silence (mesuré).
    Entity.set_active(entity.id, user.id)
    return jsonify({"status": "ok", "entity_id": entity.id})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/consigne/vue",
                        methods=["POST"])
def post_carto_consigne_vue(entity_id):
    """« Compris » : la fenêtre ne se rouvre plus à ce compte.

    ⚠️ La consigne reste lisible dans le BANDEAU : ce clic ferme la
    fenêtre, il n'efface pas le mot du coordinateur.
    """
    from Code.carto_validation import marquer_consigne_vue

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    marquer_consigne_vue(entity, user)
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/validation/vue",
                        methods=["POST"])
def post_carto_validation_vue(entity_id):
    """« Compris » sur l'annonce de validation : le bandeau ne revient plus.

    ⚠️ C'est la SEULE façon d'éteindre ce bandeau : une carte validée n'en a
    plus (`etat()` : `actif` est faux sur 'valide'), et c'est précisément pour
    qu'on l'apprenne qu'il reste un pas de plus. Le marquer ailleurs — à
    l'ouverture de la page, par exemple — le ferait disparaître avant qu'on
    l'ait lu, puisque la section est repliée par défaut.
    """
    from Code.carto_validation import marquer_validation_vue

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    entity = db.session.get(Entity, entity_id)
    # ⚠️ L'identifiant vient du navigateur : seule une carto que ce compte
    # peut OUVRIR est acceptée.
    if not entity or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    marquer_validation_vue(entity, user)
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/soumettre", methods=["POST"])
def post_carto_soumettre(entity_id):
    """Le champion déclare la carte finie et l'envoie à son coordinateur."""
    from Code.carto_validation import soumettre

    user, entity, corps, refus = _carte_et_corps(entity_id)
    if refus:
        return refus
    # ⚠️ Celui qui DESSINE est celui qui soumet : `can_edit` est vrai pendant
    # la création pour le champion à qui la carte a été confiée. Un compte qui
    # ne peut pas l'écrire n'a rien à soumettre.
    if not can_edit(entity, user):
        return jsonify({"error": _t('carte.err_pas_vous'),
                        "code": "pas_vous"}), 403
    ok, code = soumettre(entity, user, corps.get("message"))
    if not ok:
        return jsonify({"error": _t('carte.err_' + code), "code": code}), 409
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/valider", methods=["POST"])
def post_carto_valider(entity_id):
    """Le coordinateur valide : la carto devient commune."""
    from Code.carto_validation import peut_valider, valider

    user, entity, corps, refus = _carte_et_corps(entity_id)
    if refus:
        return refus
    if not peut_valider(entity, user):
        return jsonify({"error": _t('carte.err_pas_valideur'),
                        "code": "pas_valideur"}), 403
    ok, code = valider(entity, user, corps.get("retour"))
    if not ok:
        return jsonify({"error": _t('carte.err_' + code), "code": code}), 409
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/carto/<int:entity_id>/renvoyer", methods=["POST"])
def post_carto_renvoyer(entity_id):
    """Le coordinateur rend la main, avec son mot."""
    from Code.carto_validation import peut_valider, renvoyer

    user, entity, corps, refus = _carte_et_corps(entity_id)
    if refus:
        return refus
    if not peut_valider(entity, user):
        return jsonify({"error": _t('carte.err_pas_valideur'),
                        "code": "pas_valideur"}), 403
    ok, code = renvoyer(entity, user, corps.get("retour"))
    if not ok:
        return jsonify({"error": _t('carte.err_' + code), "code": code}), 409
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/changes")
def list_changes():
    """Propositions visibles : les miennes, plus celles que j'ai à examiner."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    q = CartoChangeRequest.query
    entity_id = request.args.get("entity_id", type=int)
    if entity_id:
        q = q.filter(CartoChangeRequest.entity_id == entity_id)
    statut = (request.args.get("status") or "").strip().lower()
    if statut in ("pending", "approved", "rejected"):
        q = q.filter(CartoChangeRequest.status == statut)

    arbitre = can_review(None, user)
    if not arbitre:
        q = q.filter(CartoChangeRequest.author_id == user.id)

    demandes = q.order_by(CartoChangeRequest.created_at.desc()).limit(200).all()
    visibles = [cr for cr in demandes
                if cr.author_id == user.id or can_read(cr.entity, user)]
    return jsonify({
        "requests": [_en_json(cr, user) for cr in visibles],
        "can_review": arbitre,
        "pending": sum(1 for cr in visibles
                       if cr.status == "pending" and cr.author_id != user.id),
    })


@carto_sharing_bp.route("/api/changes/<int:req_id>")
def get_change(req_id):
    """Détail d'une proposition, avec le résumé de ce qu'elle change."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    cr = db.session.get(CartoChangeRequest, req_id)
    if not cr:
        return jsonify({"error": "Proposition introuvable"}), 404
    if cr.author_id != user.id and not can_review(cr.entity, user):
        return jsonify({"error": "Proposition introuvable"}), 404

    detail = _en_json(cr, user, avec_resume=True)
    detail["can_review"] = bool(can_review(cr.entity, user) and cr.status == "pending")
    detail["since"] = _depuis_le_depot(cr) if cr.status == "pending" else None
    # Les formes à entourer dans la comparaison (static/js/carto_comparaison.js),
    # de chaque côté : retirées (avant), ajoutées (après), déplacées ou renommées.
    m_avant, m_apres = _marques_du_changement(_diagram(cr.base_diagram), _diagram(cr.diagram))
    detail["marques"] = {"avant": m_avant, "apres": m_apres}
    return jsonify(detail)


def _depuis_le_depot(cr):
    """Ce qui a changé sur la carto ENTRE le dépôt et maintenant, ou None.

    ⚠️ Appliquer une proposition REMPLACE la carto par la version proposée
    (`entity.optiqcarto_data = cr.diagram`). Si la carto a bougé depuis — une
    autre proposition appliquée, une retouche d'un coordinateur — l'appliquer
    efface ces changements, sans que rien ne le dise. Celui qui valide doit le
    savoir AVANT de cliquer.

    On compare des formes et des flèches (`_resume_changement`), pas le texte
    du JSON : un simple réenregistrement réécrit le texte sans rien changer à
    la carto, et on alerterait pour rien.
    """
    base = _diagram(cr.base_diagram)
    actuel = _diagram(cr.entity.optiqcarto_data) if cr.entity is not None else None
    if base is None or actuel is None:
        return None
    ecart = _resume_changement(base, actuel)
    touche = (ecart["added"] or ecart["removed"] or ecart["renamed"]
              or ecart["moved"] or ecart["links_added"] or ecart["links_removed"])
    return ecart if touche else None


def propositions_a_examiner(user):
    """Les propositions EN ATTENTE que ce compte peut trancher, toutes cartos.

    Source unique du bandeau de la page Carte et de sa fenêtre d'examen : le
    chiffre annoncé et la liste ouverte ne peuvent pas diverger. Ses propres
    propositions n'y figurent pas — on ne s'alerte pas soi-même.
    """
    if user is None or not can_review(None, user):
        return []
    demandes = (CartoChangeRequest.query
                .filter(CartoChangeRequest.status == "pending",
                        CartoChangeRequest.author_id != user.id)
                .order_by(CartoChangeRequest.created_at.asc())
                .all())
    return [cr for cr in demandes if can_review(cr.entity, user)]


@carto_sharing_bp.route("/api/changes/a_examiner")
def list_a_examiner():
    """Ce qui attend la décision du compte connecté, sur TOUTES les cartos.

    ⚠️ Pas seulement la carto active : c'est précisément ce qui manquait — une
    proposition n'était vue qu'en ouvrant la carto qu'elle vise.
    """
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    demandes = propositions_a_examiner(user)
    return jsonify({
        "requests": [_en_json(cr, user) for cr in demandes],
        "n": len(demandes),
        "cartos": len({cr.entity_id for cr in demandes}),
    })


@carto_sharing_bp.route("/api/changes", methods=["POST"])
def create_change():
    """Dépose une modification sur une carto commune, en attente d'examen."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    data = request.get_json(silent=True) or {}
    entity_id = data.get("entity_id")
    # ⚠️ Une cible EXPLICITE introuvable est un 404, jamais un repli sur la
    # carto active : la proposition atterrissait sur une autre carto que celle
    # que l'auteur visait. Et un identifiant non numérique tombait en 500.
    if entity_id:
        try:
            entity = db.session.get(Entity, int(entity_id))
        except (TypeError, ValueError):
            entity = None
        if entity is None:
            return jsonify({"error": "Entité introuvable"}), 404
    else:
        entity = Entity.get_active()
    if entity is None or not can_read(entity, user):
        return jsonify({"error": "Entité introuvable"}), 404
    if not entity.is_shared:
        return jsonify({"error": "Cette carto n'est pas commune : elle s'enregistre "
                                 "directement.", "code": "not_shared"}), 400
    # ⚠️ Lire ne donne pas le droit de proposer : c'est ce qui sépare `user` de
    # `champion`. Cette route ne regardait que `can_read`, donc un compte en
    # lecture seule pouvait déposer une proposition en appelant l'API
    # directement — le masquage de l'interface n'est pas une sécurite.
    from Code.carto_access import can_propose as _can_propose
    if not _can_propose(entity, user):
        return jsonify({"error": "Votre compte consulte la cartographie mais ne "
                                 "peut pas proposer de modification.",
                        "code": "lecture_seule"}), 403

    diagram = data.get("diagram")
    if not isinstance(diagram, dict):
        return jsonify({"error": "Diagramme manquant"}), 400

    cr = CartoChangeRequest(
        entity_id=entity.id,
        author_id=user.id,
        title=(data.get("title") or "").strip()[:200] or None,
        message=(data.get("message") or "").strip() or None,
        diagram=json.dumps(diagram, ensure_ascii=False),
        # Référence de comparaison : la carto telle qu'elle est au moment du dépôt.
        base_diagram=entity.optiqcarto_data,
    )
    db.session.add(cr)
    db.session.commit()
    return jsonify({"status": "ok", "request": _en_json(cr, user)}), 201


def _annoncer_a_l_auteur(cr, valideur):
    """La décision part à l'auteur : elle lui sera annoncée à sa prochaine
    page (`/api/changes/decisions`). On ne s'annonce pas sa propre décision."""
    cr.author_seen_at = datetime.utcnow() if valideur.id == cr.author_id else None


@carto_sharing_bp.route("/api/changes/decisions")
def mes_decisions():
    """Les décisions prises sur MES propositions, que je n'ai pas encore lues.

    ⚠️ Le message du valideur était enregistré et montré à personne : ni la
    page Partage ni l'éditeur n'affichaient `review_comment`, et rien ne
    prévenait l'auteur qu'une décision était tombée. Il est désormais annoncé
    à l'auteur, qu'on ait appliqué OU refusé — c'est quand on refuse qu'il y a
    le plus à expliquer.
    """
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    decisions = (CartoChangeRequest.query
                 .filter(CartoChangeRequest.author_id == user.id,
                         CartoChangeRequest.status.in_(("approved", "rejected")),
                         CartoChangeRequest.author_seen_at.is_(None))
                 .order_by(CartoChangeRequest.reviewed_at.desc())
                 .limit(50).all())
    return jsonify({"decisions": [_en_json(cr, user) for cr in decisions]})


@carto_sharing_bp.route("/api/changes/decisions/vues", methods=["POST"])
def decisions_vues():
    """« Compris » : ces décisions ne seront plus annoncées.

    ⚠️ Seulement celles dont on est l'AUTEUR : les identifiants viennent du
    navigateur, ils ne suffisent pas à marquer lues les décisions d'un autre.
    """
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401
    ids = []
    for brut in ((request.get_json(silent=True) or {}).get("ids") or []):
        try:
            ids.append(int(brut))
        except (TypeError, ValueError):
            continue
    n = 0
    if ids:
        n = (CartoChangeRequest.query
             .filter(CartoChangeRequest.id.in_(ids),
                     CartoChangeRequest.author_id == user.id,
                     CartoChangeRequest.status.in_(("approved", "rejected")))
             .update({"author_seen_at": datetime.utcnow()}, synchronize_session=False))
        db.session.commit()
    return jsonify({"ok": True, "n": n})


@carto_sharing_bp.route("/api/changes/<int:req_id>/approve", methods=["POST"])
def approve_change(req_id):
    """Applique la proposition à la carto commune — donc à tous ses lecteurs."""
    from Code.routes.cartography_editor import _sync_carto_to_db

    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    cr = db.session.get(CartoChangeRequest, req_id)
    if not cr:
        return jsonify({"error": "Proposition introuvable"}), 404
    if not can_review(cr.entity, user):
        return jsonify({"error": "Réservé aux champions et administrateurs",
                        "code": "forbidden"}), 403
    if cr.status != "pending":
        return jsonify({"error": "Proposition déjà traitée"}), 409

    entity = cr.entity
    diagram = _diagram(cr.diagram)
    if diagram is None:
        return jsonify({"error": "Diagramme illisible"}), 400

    # ⚠️ L'état PRÉCÉDENT se capture avant de l'écraser : c'est lui qui dit
    # quelles activités ont changé de bande, donc quels garants se réécrivent.
    # Sans lui, appliquer une proposition redistribuait TOUS les garants de la
    # carto commune — y compris ceux posés à la main.
    ancien = entity.optiqcarto_data
    entity.optiqcarto_data = cr.diagram
    cr.status = "approved"
    cr.reviewer_id = user.id
    cr.reviewed_at = datetime.utcnow()
    cr.review_comment = ((request.get_json(silent=True) or {}).get("comment") or "").strip() or None
    _annoncer_a_l_auteur(cr, user)
    db.session.commit()

    avertissement = None
    try:
        _sync_carto_to_db(entity, diagram, ancien=ancien)
    except Exception as exc:            # la carto est enregistrée, la dérivation non
        import traceback
        traceback.print_exc()
        avertissement = str(exc)

    return jsonify({"status": "ok", "entity_id": entity.id,
                    "sync_warning": avertissement})


@carto_sharing_bp.route("/api/changes/<int:req_id>/reject", methods=["POST"])
def reject_change(req_id):
    """Refuse la proposition. La carto commune n'est pas touchée."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    cr = db.session.get(CartoChangeRequest, req_id)
    if not cr:
        return jsonify({"error": "Proposition introuvable"}), 404
    if not can_review(cr.entity, user):
        return jsonify({"error": "Réservé aux champions et administrateurs",
                        "code": "forbidden"}), 403
    if cr.status != "pending":
        return jsonify({"error": "Proposition déjà traitée"}), 409

    cr.status = "rejected"
    cr.reviewer_id = user.id
    cr.reviewed_at = datetime.utcnow()
    cr.review_comment = ((request.get_json(silent=True) or {}).get("comment") or "").strip() or None
    _annoncer_a_l_auteur(cr, user)
    db.session.commit()
    return jsonify({"status": "ok"})


@carto_sharing_bp.route("/api/changes/<int:req_id>", methods=["DELETE"])
def withdraw_change(req_id):
    """L'auteur retire sa proposition tant qu'elle n'a pas été examinée."""
    user = _connecte()
    if not user:
        return jsonify({"error": "Non connecté"}), 401

    cr = db.session.get(CartoChangeRequest, req_id)
    if not cr or cr.author_id != user.id:
        return jsonify({"error": "Proposition introuvable"}), 404
    if cr.status != "pending":
        return jsonify({"error": "Proposition déjà traitée"}), 409

    db.session.delete(cr)
    db.session.commit()
    return jsonify({"status": "ok"})
