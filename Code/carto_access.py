"""Qui voit, qui modifie, qui arbitre une cartographie.

Source unique de vérité du partage de carto. Historiquement une entité
n'appartenait qu'à son propriétaire et « partager » voulait dire en déposer une
COPIE chez chacun : chaque compte repartait avec sa version, plus rien ne les
reliait, et une correction devait être refaite autant de fois qu'il y avait de
copies.

Le modèle est désormais :

* une carto **commune** (``Entity.is_shared``) est une SEULE ligne, travaillée
  par plusieurs comptes — ce qui est validé est vu par tout le monde sans rien
  propager ;
* l'accès se donne à des **rôles**, jamais à des comptes : qui reçoit le rôle
  demain accède à la carto sans qu'on y revienne. Aucun rôle coché = ouverte à
  tous les comptes ;
* une carto qu'un compte crée pour lui reste **privée** (``is_shared`` faux) et
  n'obéit à rien de tout ça ;
* trois statuts : ``user`` (propose), ``champion`` (arbitre et règle les accès),
  ``admin`` (tout).
"""
from sqlalchemy import or_

from Code.extensions import db
from Code.models.models import (
    Entity, EntityRoleAccess, EntityStatusAccess, EntityUserAccess, Role,
    UserRole,
)
from Code.permissions import (PALIERS, can_edit_carto, can_propose_carto,
                              can_review_carto, current_user, famille_statut,
                              is_admin, is_coordinator)

#: Les paliers qui ouvrent une carto commune tant que personne n'a réglé.
STATUTS_DEFAUT = ("coordinateur", "admin")

#: ⚠️ Le palier qu'on ne retire pas. Décocher l'administrateur sur une carto
#: qu'il ne possède pas la lui ferait disparaître de la fenêtre d'accès —
#: donc plus aucun écran d'où la lui rendre.
STATUT_VERROU = "admin"


# ── Rôles d'un compte ───────────────────────────────────────────────────────

def user_role_ids(user_id):
    """Ids des rôles portés par ce compte, toutes entités confondues."""
    if not user_id:
        return set()
    lignes = UserRole.query.filter_by(user_id=user_id).all()
    return {ur.role_id for ur in lignes}


def entity_role_ids(entity_id):
    """Rôles explicitement autorisés sur cette carto (vide = ouverte à tous)."""
    lignes = EntityRoleAccess.query.filter_by(entity_id=entity_id).all()
    return {a.role_id for a in lignes}


def entity_user_ids(entity_id):
    """Comptes à qui CETTE carto a été confiée NOMMÉMENT.

    ⚠️⚠️ Une ligne ici RESTREINT la carto. Sans elle, « commune sans aucun
    rôle coché » veut dire « ouverte à tous » (voir `can_read`) : confier une
    carte à un champion nommé et la voir s'ouvrir à toute l'entreprise serait
    l'exact contraire de ce qu'on demande.
    """
    if not entity_id:
        return set()
    return {a.user_id for a in
            EntityUserAccess.query.filter_by(entity_id=entity_id).all()}


def set_acces_nomme(entity, user_id, ouvert):
    """Ouvre ou ferme une carto à UN compte. Ne commit pas. Rend True si
    quelque chose a changé.

    ⚠️ Par PAIRE (carto, compte), jamais « voici la liste entière » : deux
    personnes qui règlent l'accès en même temps s'effaceraient l'une l'autre,
    et un compte oublié dans l'envoi fermerait un accès que personne n'a
    décidé de fermer. C'est la règle déjà tenue par la matrice des accès.
    """
    from Code.models.models import User
    if entity is None or not user_id:
        return False
    if db.session.get(User, int(user_id)) is None:
        return False
    ligne = EntityUserAccess.query.filter_by(entity_id=entity.id,
                                             user_id=int(user_id)).first()
    if ouvert and ligne is None:
        db.session.add(EntityUserAccess(entity_id=entity.id,
                                        user_id=int(user_id)))
        return True
    if not ouvert and ligne is not None:
        db.session.delete(ligne)
        return True
    return False


def entity_statuts(entity):
    """Les paliers qui ouvrent cette carto."""
    if entity is None:
        return set()
    if not getattr(entity, "statuts_regles", False):
        return set(STATUTS_DEFAUT)
    ouverts = {l.statut for l in
               EntityStatusAccess.query.filter_by(entity_id=entity.id).all()}
    ouverts.add(STATUT_VERROU)
    return ouverts


def set_statut(entity, statut, ouvert):
    """Ouvre ou ferme une carto à un palier. Ne commit pas."""
    if statut not in PALIERS:
        return False
    if statut == STATUT_VERROU and not ouvert:
        return False
    if not getattr(entity, "statuts_regles", False):
        # Premier réglage : on écrit d'abord ce qui valait par défaut, sinon
        # décocher un palier en rouvrirait un autre.
        for p in STATUTS_DEFAUT:
            if EntityStatusAccess.query.filter_by(entity_id=entity.id, statut=p).first() is None:
                db.session.add(EntityStatusAccess(entity_id=entity.id, statut=p))
        entity.statuts_regles = True
    ligne = EntityStatusAccess.query.filter_by(entity_id=entity.id, statut=statut).first()
    if ouvert and ligne is None:
        db.session.add(EntityStatusAccess(entity_id=entity.id, statut=statut))
    elif not ouvert and ligne is not None:
        db.session.delete(ligne)
    return True


# ── Lecture ─────────────────────────────────────────────────────────────────

def can_read(entity, user=None):
    """Le compte peut-il ouvrir cette carto ?"""
    if entity is None:
        return False
    user = user if user is not None else current_user()
    if user is None:
        return False
    if entity.owner_id in (None, user.id):
        return True
    # ⚠️ L'accès NOMMÉ ouvre la carto qu'elle soit commune ou NON — et c'est
    # tout son intérêt : pendant la création elle n'est pas encore commune,
    # et c'est pourtant là qu'un champion doit pouvoir la dessiner.
    nommes = entity_user_ids(entity.id)
    if user.id in nommes:
        return True
    # ⚠️⚠️ Une carte SOUMISE s'ouvre à qui doit la trancher. Sans cela,
    # l'administrateur — filet du cas où le propriétaire a quitté
    # l'entreprise — ne pouvait même pas la REGARDER : une carto privée est
    # refusée à qui n'en est pas propriétaire, administrateur compris. Le
    # filet de `peut_valider` ne servait donc à rien, et c'est un cliquet qui
    # l'a montré.
    # ⚠️ Le coût est une lecture d'attribut : `en_examen` rend faux tout de
    # suite pour les 99 % de cartos qui ne sont pas à l'examen, et
    # `peut_valider` ne tourne que pour les autres.
    from Code.carto_validation import en_examen as _en_examen
    if _en_examen(entity):
        from Code.carto_validation import peut_valider as _peut_valider
        if _peut_valider(entity, user):
            return True
    if not entity.is_shared:
        return False
    # Le palier du compte ouvre la carto quand il y est autorisé — par défaut
    # le coordinateur et l'administrateur, qui règlent les accès et arbitrent
    # les propositions.
    if famille_statut(user.status) in entity_statuts(entity):
        return True
    autorises = entity_role_ids(entity.id)
    # ⚠️⚠️ « Aucun rôle coché = ouverte à tous » ne vaut que s'il n'y a AUCUNE
    # restriction. Un compte nommé EN EST une : sans cette condition, confier
    # une carto à un champion l'ouvrirait du même coup à toute l'entreprise.
    if not autorises and not nommes:
        return True          # commune sans restriction = tous les comptes
    return bool(autorises & user_role_ids(user.id))


def readable_entities(user=None):
    """Entités que ce compte peut ouvrir, triées par nom.

    Renvoie une LISTE (le filtrage par rôle ne s'exprime pas proprement en SQL
    sur tous les dialectes, et le nombre d'entités par instance est petit).
    """
    user = user if user is not None else current_user()
    if user is None:
        return []
    # ⚠️ Les cartos CONFIÉES entrent dans les candidates : pendant la
    # création elles ne sont ni à lui ni communes, et sans cette ligne le
    # champion à qui l'on vient de confier une carte ne la verrait nulle part
    # — ni dans la liste, ni dans le sélecteur de la nav.
    confiees = {a.entity_id for a in
                EntityUserAccess.query.filter_by(user_id=user.id).all()}
    candidates = (Entity.query
                  .filter(or_(Entity.owner_id == user.id,
                              Entity.owner_id.is_(None),
                              Entity.is_shared.is_(True),
                              Entity.id.in_(list(confiees) or [-1])))
                  .order_by(Entity.name)
                  .all())
    return [e for e in candidates if can_read(e, user)]


def readable_entity(entity_id, user=None):
    """L'entité si le compte peut l'ouvrir, sinon None."""
    if not entity_id:
        return None
    entity = db.session.get(Entity, int(entity_id))
    return entity if can_read(entity, user) else None


# ── Écriture ────────────────────────────────────────────────────────────────

def can_edit(entity, user=None):
    """Le compte peut-il enregistrer directement sur cette carto ?

    Sur une carto commune, seuls coordinateurs et administrateurs écrivent sans
    passer par un examen ; les champions déposent une proposition, et un `user`
    ne fait ni l'un ni l'autre.
    """
    if entity is None:
        return False
    user = user if user is not None else current_user()
    if user is None:
        return False
    from Code.carto_validation import (confiee_a_autrui, en_creation,
                                       en_examen)
    # ⚠️⚠️ Pendant l'EXAMEN de la carte, PERSONNE n'écrit — pas même son
    # propriétaire. Ce qui est soumis est ce qui est examiné : laisser le
    # dessin bouger sous les yeux de qui le regarde, c'est lui faire valider
    # autre chose que ce qu'il a vu. Pour corriger, on valide puis on
    # modifie, ou on renvoie la carte à son auteur.
    if en_examen(entity):
        return False
    # ⚠️⚠️ **Et pendant la CRÉATION, celui qui l'a confiée ne la dessine pas
    # non plus.** « Le coordinateur peut suivre l'avancement de la map du
    # champion MAIS il peut aussi l'éditer ; on devrait bloquer l'édition
    # jusqu'à la réception de la demande de validation » (09/12). Deux mains
    # sur un même diagramme s'écrasent l'une l'autre — chaque enregistrement
    # remplace le `optiqcarto_data` de l'autre, sans un mot.
    #
    # ⚠️ Le prix est écrit : cette porte ouvre aussi le RENOMMAGE
    # (`/api/entities/<id>` PATCH), l'import Visio et `can_fill`. Le
    # coordinateur ne renomme donc plus une carte qu'il a confiée — ce qui se
    # tient : il l'a nommée en la créant, et la renommer sous les pieds de
    # celui qui la dessine n'est pas plus souhaitable que la redessiner.
    # La porte de sortie est `carto_validation.reprendre` : il la REPREND, et
    # il retrouve tout.
    if confiee_a_autrui(entity, user):
        return False
    if not entity.is_shared:
        if entity.owner_id in (None, user.id):
            return True
        # ⚠️ LA CRÉATION : la carte est confiée à un champion NOMMÉ, et c'est
        # lui qui la dessine — import Visio compris. C'est tout l'objet de ce
        # régime, et c'est la seule situation où un champion écrit le
        # DIAGRAMME sans passer par une proposition.
        return bool(en_creation(entity)
                    and user.id in entity_user_ids(entity.id)
                    and can_propose_carto(user))
    # ⚠️ Le tableau des droits (page Comptes) porte une ligne « enregistrer
    # directement » : c'est elle qui décide, sinon la cocher ne produirait
    # rien. Son défaut est exactement l'ancienne règle (coordinateur et
    # administrateur, qui ouvrent toutes les cartos communes).
    return bool(can_edit_carto(user) and can_read(entity, user))


def can_fill(entity, user=None):
    """Le compte peut-il écrire les DONNÉES d'activité de cette carto ?

    C'est `can_edit`, PLUS le premier remplissage : tant que le socle d'une
    carto commune est en 'saisie', qui peut proposer écrit directement. Voir
    `Code/socle_activites.py` pour les deux régimes.

    ⚠️⚠️ **Et c'est pour ça que ce n'est PAS `can_edit`.** `can_edit` ouvre
    aussi le DIAGRAMME (`/cartography/api/save`, l'import Visio, le
    renommage de la carto) : le rendre vrai pour un champion lui donnerait la
    carte elle-même, qui vient du coordinateur et n'est pas à remplir. Les
    données d'activité, elles, sont exactement le travail qu'on lui demande.

    ⚠️ Sans ce droit, le découlement ne démarre même pas : l'import Excel ne
    vise que les cartos où le compte a `can_edit` (`import_hub`), donc « un
    champion remplit l'entité avec un import Excel » — le premier pas — était
    impossible. Mesuré avant : `_cibles_possibles` rendait une liste vide.

    ⚠️ Le droit consulté est `propose_carto`, celui du tableau des droits :
    un `user` consulte et ne modifie rien, et ce régime ne doit pas changer
    la grammaire du produit. Ce qu'il change, c'est que pendant la saisie une
    PROPOSITION devient une écriture — et une seule validation à la fin.

    ⚠️ Et pas pendant l'examen ('soumis') : le coordinateur regarde un état
    fixe. La porte d'écriture le dit alors avec son propre motif, plutôt que
    de laisser repartir une saisie sous les yeux de qui l'examine.
    """
    if can_edit(entity, user):
        return True
    from Code.socle_activites import en_saisie
    if not en_saisie(entity):
        return False
    if not can_read(entity, user):
        return False
    return bool(can_propose_carto(user if user is not None else current_user()))


def can_propose(entity, user=None):
    """Le compte peut-il DÉPOSER une proposition sur cette carto ?

    ⚠️ Lire ne donne plus le droit de proposer : c'est précisément ce qui
    sépare `user` de `champion`. Un `user` consulte la carto et rien d'autre.

    ⚠️⚠️ **Une carte À L'EXAMEN, ou confiée à quelqu'un d'autre, ne prend
    AUCUNE proposition** — c'est le correctif du 09/12 : « anomalie, après
    demande d'approbation le champion peut continuer à modifier la map ».
    `can_edit` et `/cartography/api/save` étaient bien fermés pendant
    l'examen — mais `can_propose` restait VRAI, donc l'éditeur s'ouvrait avec
    tous ses outils, son bouton devenait « Proposer la modification », et
    `create_change` n'avait aucune garde d'examen : une proposition pouvait se
    déposer sur la carte même qu'on examinait, et son application écrasait le
    diagramme tranché.

    ⚠️ La seconde moitié ferme la création : le coordinateur, à qui `can_edit`
    refuse désormais une carte confiée, aurait sinon pu PROPOSER par-dessus le
    travail du champion. Et comme `est_lecture_seule` est exactement « ni
    enregistrer ni proposer », l'éditeur s'ouvre alors SANS ses outils —
    refuser au seul moment d'enregistrer laisserait travailler dix minutes
    avant d'apprendre qu'on n'en avait pas le droit.

    ⚠️⚠️ **Et surtout PAS « tout ce qui n'est pas validé ».** Première
    écriture de ce correctif, et elle a fait tomber 75 cas : une carto commune
    peut rester en `creation` — `set_access` la rend commune sans passer par
    `valider()`, et le défaut de la colonne est `creation` pour toute entité
    née après la reprise (copie déposée, paquet importé, clone du panel).
    Fermer là-dessus tuait le régime des propositions sur des cartos qui
    l'avaient toujours eu. On ferme les deux cas RÉELS, pas une famille.
    """
    if not can_read(entity, user):
        return False
    from Code.carto_validation import confiee_a_autrui, en_examen
    if en_examen(entity) or confiee_a_autrui(entity, user):
        return False
    if can_edit(entity, user):
        return False          # il enregistre directement, il n'a rien à proposer
    return bool(can_propose_carto(user if user is not None else current_user()))


def must_propose(entity, user=None):
    """Vrai quand le compte a accès en lecture mais doit faire valider.

    Conservé sous ce nom : l'éditeur s'en sert pour basculer son bouton
    « Sauvegarder » en « Proposer la modification ».
    """
    return can_propose(entity, user)


def est_lecture_seule(entity, user=None):
    """Vrai quand le compte ne peut NI enregistrer NI proposer.

    C'est l'état d'un `user` : l'éditeur doit alors s'ouvrir sans ses outils,
    pas seulement refuser au moment d'enregistrer.
    """
    return bool(can_read(entity, user)
                and not can_edit(entity, user)
                and not can_propose(entity, user))


def can_review(entity=None, user=None):
    """Le compte valide-t-il les propositions ? Coordinateur et administrateur
    par défaut, selon le tableau des droits (ligne « valider »).

    Sans `entity`, la question est « valide-t-il en général ? » — celle que
    pose la page Carte avant d'afficher son bandeau. Avec une entité, il faut
    en plus qu'elle soit commune ET qu'il puisse l'ouvrir : un champion à qui
    l'on confierait l'examen ne doit pas trancher sur une carto qu'il ne voit
    pas.
    """
    user = user if user is not None else current_user()
    if user is None:
        return False
    if not can_review_carto(user):
        return False
    if entity is None:
        return True
    return bool(entity.is_shared and can_read(entity, user))


def can_manage_access(entity=None, user=None):
    """Le compte règle-t-il qui accède à une carto ?

    Coordinateurs et administrateurs par défaut — un compte ordinaire ne décide
    pas de qui voit la cartographie de l'organisation, même s'il en est le
    propriétaire : rendre sa carto commune, c'est engager tout le monde.

    ⚠️ Passe par le tableau des droits (page RH, section 4) : une entreprise
    peut ouvrir ce réglage au champion. Le défaut reproduit exactement ce qui
    précédait, donc rien ne bouge sans décision explicite.
    """
    from Code.permissions import a_le_droit
    user = user if user is not None else current_user()
    if user is None:
        return False
    return a_le_droit("manage_acces", user)


# ── Description pour les gabarits et les API ────────────────────────────────

def access_summary(entity, user=None):
    """Ce que l'interface a besoin de savoir sur une carto, d'un coup."""
    from Code.socle_activites import etat_brut as _socle_etat
    user = user if user is not None else current_user()
    gere = can_manage_access(entity, user)
    # La liste des rôles ne sert qu'à celui qui règle l'accès. L'éditeur reçoit
    # ce résumé dans sa page : inutile d'y verser vingt rôles pour rien.
    roles = []
    autorises = entity_role_ids(entity.id) if entity is not None else set()
    if entity is not None and gere:
        for r in Role.query.order_by(Role.name).all():
            roles.append({
                "id": r.id,
                "name": r.name,
                "granted": r.id in autorises,
                "holders": UserRole.query.filter_by(role_id=r.id).count(),
            })
    from Code.carto_validation import etat_brut as _carto_etat
    # Les comptes nommés ne servent qu'à celui qui règle l'accès — l'éditeur
    # reçoit ce résumé dans sa page, inutile d'y verser la liste pour rien.
    nommes = []
    if entity is not None and gere:
        from Code.models.models import User
        confies = entity_user_ids(entity.id)
        for u in User.query.order_by(User.first_name, User.last_name).all():
            if u.id in confies:
                plein = ("%s %s" % (u.first_name or "", u.last_name or "")).strip()
                nommes.append({"id": u.id, "name": plein or (u.email or ""),
                               "email": u.email})
    return {
        "entity_id": entity.id if entity else None,
        "entity_name": entity.name if entity else None,
        "is_shared": bool(entity and entity.is_shared),
        # L'état de la CARTE elle-même : 'creation' → 'soumis' → 'valide'.
        # ⚠️ Rien à voir avec `socle_etat`, qui porte sur les FICHES et ne
        # commence qu'une fois la carte validée.
        "carto_etat": _carto_etat(entity) if entity is not None else None,
        "comptes_nommes": nommes,
        "is_owner": bool(entity and user and entity.owner_id == user.id),
        "open_to_all": bool(entity and entity.is_shared and not autorises),
        "statuts": sorted(entity_statuts(entity)) if entity is not None else [],
        "can_edit": can_edit(entity, user),
        # ⚠️ `can_fill` n'est PAS `can_edit` : il ouvre les DONNÉES d'activité
        # pendant le premier remplissage, jamais le diagramme. L'écran qui
        # confondrait les deux offrirait la carte à qui doit remplir ses
        # fiches.
        "can_fill": can_fill(entity, user),
        "socle_etat": _socle_etat(entity) if entity is not None else None,
        "must_propose": must_propose(entity, user),
        # ⚠️ Ni enregistrer ni proposer : l'éditeur doit alors s'ouvrir SANS ses
        # outils. Refuser seulement au moment d'enregistrer laisserait un `user`
        # travailler dix minutes avant d'apprendre qu'il n'en a pas le droit.
        "lecture_seule": est_lecture_seule(entity, user),
        "can_review": can_review(entity, user),
        "can_manage_access": gere,
        "roles": roles,
    }


def set_access(entity, is_shared, role_ids):
    """Applique l'état de partage. Ne commit pas."""
    entity.is_shared = bool(is_shared)
    EntityRoleAccess.query.filter_by(entity_id=entity.id).delete()
    if entity.is_shared:
        valides = {
            r.id for r in Role.query.filter(
                Role.id.in_(list(role_ids) or [-1])).all()
        }
        for rid in sorted(valides):
            db.session.add(EntityRoleAccess(entity_id=entity.id, role_id=rid))
