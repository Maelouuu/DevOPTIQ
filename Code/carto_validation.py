# -*- coding: utf-8 -*-
"""LA CARTE : qui la crée, qui la soumet, qui la valide.

Demandé le 2026-12-05, en ces termes :

    « pour le partage de carto il faut reprendre le tout : il faut que les
    entités soient créées uniquement par les coordinateurs et les admins ;
    le coordinateur crée une entité, la partage à un champion ; le champion
    crée la carto, la soumet au coordinateur qui valide ; une fois validé la
    carto devient publique et ouverte au champion en question et au
    coordinateur. Il faut pouvoir attribuer une carto à des champions de
    manière indépendante, et pas à tout un rôle ou tout un statut direct. »

Trois états, et c'est l'ENTITÉ qui les porte (`Entity.carto_etat`) :

    'creation' → 'soumis' → 'valide'

⚠️⚠️ **Ce n'est PAS le socle, et les deux ne se mélangent pas.** Le socle
(`Code/socle_activites.py`) répond à « où en est le remplissage des FICHES » ;
celui-ci à la question d'avant : « où en est le DIAGRAMME ». Ils se suivent,
et c'est ce qui les rend lisibles : une carto neuve naît en création avec son
socle en saisie, mais le socle DORT tant que la carto n'est pas commune
(`en_saisie` exige `is_shared`). Valider la carte la rend commune — donc
réveille le socle. Le dessin d'abord, les fiches ensuite.

⚠️ **« Ouverte au champion en question »**, pas à son rôle ni à son palier :
`EntityUserAccess` ouvre une carto à un COMPTE. Et une ligne là-dedans
RESTREINT la carto — sans quoi « commune sans aucun rôle coché » voudrait dire
« ouverte à tous », et confier une carte à quelqu'un l'ouvrirait à tout le
monde.
"""
from datetime import datetime

from Code.extensions import db

ETAT_CREATION = "creation"
ETAT_SOUMIS = "soumis"
ETAT_VALIDE = "valide"
ETATS = (ETAT_CREATION, ETAT_SOUMIS, ETAT_VALIDE)

#: ⚠️ Le marqueur vit en BASE, pas en mémoire : une instance qui redémarre,
#: se duplique ou se redéploie doit lire la même réponse.
CLE_REPRISE = "cartos_etat_creation"


# ── L'état ──────────────────────────────────────────────────────────────────

def etat_brut(entity):
    """La valeur de la colonne, défaut compris. Jamais None."""
    if entity is None:
        return ETAT_VALIDE
    valeur = getattr(entity, "carto_etat", None)
    return valeur if valeur in ETATS else ETAT_CREATION


def en_creation(entity):
    """Le champion dessine encore : la carte n'est ni figée ni commune."""
    return bool(entity is not None and etat_brut(entity) == ETAT_CREATION)


def en_examen(entity):
    """La carte est soumise : plus personne n'y touche."""
    return bool(entity is not None and etat_brut(entity) == ETAT_SOUMIS)


def validee(entity):
    return bool(entity is None or etat_brut(entity) == ETAT_VALIDE)


# ── Le palier : une carte VIDE ne se soumet pas ────────────────────────────

def palier(entity):
    """Ce qu'il faut pour pouvoir soumettre la carte. Rend un dict.

    ⚠️ La seule exigence est qu'il y ait une CARTE : un diagramme
    enregistré, et au moins une activité qui en découle. Soumettre une
    entité vide à l'examen ne demande rien à personne, et le coordinateur
    n'aurait rien à regarder.

    ⚠️ On ne compte PAS les garants, les tâches ni les outils : c'est le
    palier du SOCLE, qui vient après, et le confondre avec celui-ci
    demanderait au champion de tout remplir avant même que la carte soit
    validée.
    """
    from Code.models.models import Activities
    out = {"a_diagramme": False, "n_activites": 0, "complet": False}
    if entity is None:
        return out
    out["a_diagramme"] = bool(getattr(entity, "optiqcarto_data", None)
                              or getattr(entity, "svg_content", None))
    out["n_activites"] = Activities.query.filter_by(entity_id=entity.id).count()
    out["complet"] = bool(out["a_diagramme"] and out["n_activites"] > 0)
    return out


# ── Qui valide ─────────────────────────────────────────────────────────────

def peut_valider(entity, user=None):
    """Le compte tranche-t-il sur CETTE carte ?

    ⚠️ « au coordinateur qui lui a créé l'entité » : c'est le PROPRIÉTAIRE.
    On y ajoute l'administrateur — sans lui, une entité dont le propriétaire
    a quitté l'entreprise resterait soumise pour toujours — et le cas d'une
    entité SANS propriétaire (importée, provisionnée, héritée d'une version
    où la colonne n'était pas remplie), qui retombe sur « qui peut valider ».

    ⚠️ Et il faut le droit de valider (`review_carto`, tableau des droits) :
    posséder une entité ne fait pas de quelqu'un un arbitre.
    """
    from Code.permissions import can_review_carto, current_user, is_admin
    user = user if user is not None else current_user()
    if entity is None or user is None:
        return False
    if not can_review_carto(user):
        return False
    if is_admin(user):
        return True
    if entity.owner_id is None:
        return True
    return entity.owner_id == user.id


def _nom(user):
    if user is None:
        return ""
    plein = ("%s %s" % (user.first_name or "", user.last_name or "")).strip()
    return plein or (user.email or "")


def etat(entity, user=None):
    """Tout ce que le bandeau de la page Carte lit, en une lecture.

    ⚠️ `actif` est le seul drapeau que le gabarit regarde : une carto validée
    n'a pas de bandeau, et ne paie donc pas les deux requêtes du palier.
    """
    from Code.carto_access import can_edit
    from Code.models.models import User
    courant = etat_brut(entity)
    actif = bool(entity is not None and courant != ETAT_VALIDE)
    out = {
        "etat": courant,
        "actif": actif,
        "entity_id": entity.id if entity is not None else None,
        "carto": entity.name if entity is not None else "",
        "par": "",
        "le": None,
        "message": "",
        "retour": (getattr(entity, "carto_retour", None) or ""
                   if entity is not None else ""),
        "je_dessine": False,
        "je_valide": False,
        "palier": None,
    }
    if not actif:
        return out
    out["je_dessine"] = bool(courant == ETAT_CREATION and can_edit(entity, user))
    out["je_valide"] = bool(peut_valider(entity, user))
    out["message"] = getattr(entity, "carto_message", None) or ""
    quand = getattr(entity, "carto_le", None)
    out["le"] = quand.isoformat() if quand else None
    auteur = (db.session.get(User, entity.carto_par_id)
              if getattr(entity, "carto_par_id", None) else None)
    out["par"] = _nom(auteur)
    if courant == ETAT_CREATION:
        out["palier"] = palier(entity)
    return out


# ── Les trois transitions ──────────────────────────────────────────────────

def soumettre(entity, user, message=None):
    """Le champion déclare la carte finie. Rend (ok, code).

    ⚠️ LE PALIER est appliqué ICI, pas seulement par le bouton de l'écran :
    un bouton éteint n'est pas une sécurité, et une entité vide soumise à
    l'examen ne demande rien à personne.
    """
    if entity is None:
        return False, "pas_de_carto"
    if etat_brut(entity) != ETAT_CREATION:
        return False, "deja_soumis"
    if not palier(entity)["complet"]:
        return False, "palier"
    entity.carto_etat = ETAT_SOUMIS
    entity.carto_par_id = user.id if user is not None else None
    entity.carto_le = datetime.utcnow()
    entity.carto_message = (message or "").strip() or None
    # Une nouvelle soumission efface le retour de la précédente : le mot du
    # coordinateur portait sur un état qu'on vient de corriger.
    entity.carto_retour = None
    db.session.commit()
    return True, None


def valider(entity, user, retour=None):
    """Le coordinateur valide : la carto devient COMMUNE.

    ⚠️⚠️ C'est ici que « la carto devient publique » : `is_shared` passe à
    vrai, et le régime normal reprend — une modification, une demande.

    ⚠️⚠️ Et elle ne s'ouvre PAS à tout le monde pour autant. Une carto
    commune sans aucun rôle coché est ouverte à tous (`can_read`) ; celle-ci
    porte des accès NOMMÉS, et c'est eux qui la restreignent. Si la carte
    n'avait été confiée à personne, on ne la laisse pas s'ouvrir en grand :
    on y inscrit son propriétaire, pour qu'elle reste à qui l'a faite.

    ⚠️ Accepté depuis 'creation' AUSSI, et c'est voulu : un coordinateur qui
    dessine sa propre carte n'a personne à qui la soumettre, et attendre une
    soumission qui ne viendra jamais le laisserait coincé. Le palier reste
    exigé — ce qui devient commun doit être une vraie carte.
    """
    from Code.carto_access import entity_user_ids
    if entity is None:
        return False, "pas_de_carto"
    if etat_brut(entity) == ETAT_VALIDE:
        return False, "deja_valide"
    if not palier(entity)["complet"]:
        return False, "palier"
    if not entity_user_ids(entity.id) and entity.owner_id:
        from Code.models.models import EntityUserAccess
        db.session.add(EntityUserAccess(entity_id=entity.id,
                                        user_id=entity.owner_id))
    entity.carto_etat = ETAT_VALIDE
    entity.is_shared = True
    entity.carto_le = datetime.utcnow()
    entity.carto_retour = (retour or "").strip() or None
    db.session.commit()
    return True, None


def renvoyer(entity, user, retour=None):
    """Le coordinateur rend la main : on repart en création, avec son mot.

    ⚠️ Le mot est EXIGÉ : sans lui, le champion ne sait pas ce qu'il doit
    reprendre, et un refus muet se lit comme une panne.
    """
    if entity is None:
        return False, "pas_de_carto"
    if etat_brut(entity) != ETAT_SOUMIS:
        return False, "pas_soumis"
    mot = (retour or "").strip()
    if not mot:
        return False, "sans_mot"
    entity.carto_etat = ETAT_CREATION
    entity.carto_le = datetime.utcnow()
    entity.carto_retour = mot
    db.session.commit()
    return True, None


def a_valider(user):
    """Les cartes qui attendent une décision de ce compte.

    Source unique du compteur et de la liste, comme pour les propositions et
    pour le socle : le chiffre annoncé et ce qui s'ouvre ne peuvent pas
    diverger.
    """
    from Code.models.models import Entity
    from Code.permissions import can_review_carto
    if user is None or not can_review_carto(user):
        return []
    cartos = (Entity.query
              .filter(Entity.carto_etat == ETAT_SOUMIS)
              .order_by(Entity.carto_le.asc())
              .all())
    return [e for e in cartos if peut_valider(e, user)]


# ── La reprise, une fois ───────────────────────────────────────────────────

def reprendre_cartos(force=False):
    """Les cartos DÉJÀ en base passent à 'valide'. Rend le nombre repris.

    ⚠️⚠️ Sans elle, cette livraison remettrait EN CRÉATION toutes les cartes
    en service : le défaut de la colonne est 'creation', et les lignes
    existantes l'héritent. Le bouton « Soumettre la carto » s'afficherait sur
    des cartes validées depuis des mois, et le régime des propositions
    sauterait — c'est un recul du contrôle, pas une nouveauté.

    ⚠️⚠️ Et elle ne se joue QU'UNE FOIS. Rejouée à chaque démarrage, elle
    validerait la carte qu'un champion est en train de dessiner : on ouvrirait
    la création le matin et le redéploiement du soir la fermerait. C'est
    exactement le défaut de `migrer_anciens_champions`, qui promouvait tout
    champion nommé APRÈS la reprise.
    """
    from Code.models.models import AppSetting, Entity
    if not force:
        try:
            if db.session.get(AppSetting, CLE_REPRISE) is not None:
                return 0
        except Exception:
            db.session.rollback()
            return 0

    n = (Entity.query
         .filter(db.or_(Entity.carto_etat.is_(None),
                        Entity.carto_etat != ETAT_VALIDE))
         .update({"carto_etat": ETAT_VALIDE}, synchronize_session=False))
    if db.session.get(AppSetting, CLE_REPRISE) is None:
        db.session.add(AppSetting(key=CLE_REPRISE, value="1"))
    db.session.commit()
    return int(n or 0)
