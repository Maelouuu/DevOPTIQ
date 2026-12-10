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

def statistiques(entity):
    """Ce que la carte PORTE, en quatre chiffres. Rend un dict.

    « La section est fonctionnelle mais elle fait quand même très vide. » Ces
    chiffres répondent à la seule question qu'on se pose devant elle : qu'est-ce
    que je dessine, qu'est-ce que je soumets, qu'est-ce que je valide.

    ⚠️ `activites` est le MÊME compte que le tiroir de la page Carte
    (`Activities.query.filter_by(entity_id=…)`, toutes les formes comprises) :
    deux chiffres pour « les activités » à vingt centimètres l'un de l'autre se
    liraient comme un défaut. Et `palier()` le REÇOIT plutôt que de le
    recompter — une grandeur, une requête.

    ⚠️ `bandes` vient de `roles_permanents._bandes`, la source unique du
    diagramme ENREGISTRÉ. Elle rend les libellés DISTINCTS, et c'est juste
    ici : deux bandes de même libellé ne font qu'un rôle et qu'un accès dans
    toute l'application, et `_sync_carto_to_db` saute celles qui n'ont pas de
    libellé — elles ne produisent rien.
    ⚠️ Un diagramme illisible rend **None, jamais 0** : « on ne sait pas » et
    « il n'y en a aucune » ne se corrigent pas de la même façon.

    ⚠️ Les tâches sont cadrées par un JOIN sur l'ENTITÉ, jamais par un
    `IN (…)` d'identifiants d'activités : une carto du pilote en porte 601, et
    SQLite borne le nombre de paramètres liés.
    """
    from Code.models.models import Activities, Link, Task
    from Code.roles_permanents import _bandes
    out = {"activites": 0, "bandes": None, "connexions": 0, "taches": 0}
    if entity is None:
        return out
    out["activites"] = Activities.query.filter_by(entity_id=entity.id).count()
    out["connexions"] = Link.query.filter_by(entity_id=entity.id).count()
    out["taches"] = (Task.query
                     .join(Activities, Task.activity_id == Activities.id)
                     .filter(Activities.entity_id == entity.id)
                     .count())
    libelles = _bandes(entity)
    if libelles is not None:
        out["bandes"] = len([x for x in libelles if x])
    return out


def palier(entity, stats=None):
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
    # ⚠️ `stats` déjà calculé : on le REÇOIT. Deux comptes de la même grandeur
    # finissent par afficher deux chiffres — c'est la règle de ce module.
    out["n_activites"] = (stats["activites"] if stats is not None
                          else Activities.query
                          .filter_by(entity_id=entity.id).count())
    out["complet"] = bool(out["a_diagramme"] and out["n_activites"] > 0)
    return out


# ── La validation s'ANNONCE à qui a dessiné la carte ───────────────────────

def validation_a_annoncer(entity, user):
    """La validation de cette carte reste-t-elle à annoncer à ce compte ?

    ⚠️⚠️ Sans cela, une validation est INVISIBLE pour le champion : `etat()`
    éteint le bandeau dès que la carte est validée, et la section est repliée
    par défaut depuis qu'elle a été soumise. Il n'y a donc nulle part où
    l'apprendre.

    ⚠️ On n'annonce qu'à qui était là AVANT la décision : `created_at` de la
    ligne d'accès est comparé à `carto_le`. Sans cette borne, confier une carto
    DÉJÀ validée (page Partage, matrice d'accès) annoncerait à la personne une
    validation qui ne la concerne pas. Une ligne sans `created_at` — aucune
    n'est écrite sans — est tenue pour antérieure.

    ⚠️ Et une carto validée AVANT cette fonctionnalité n'a aucune ligne
    d'accès nommé : elle n'annonce donc rien, et il n'y a pas de reprise.
    """
    from Code.models.models import EntityUserAccess
    from Code.permissions import current_user
    # ⚠️⚠️ Le compte se RÉSOUT, comme dans `peut_valider` : la page Carte
    # appelle `etat(entity)` SANS compte (`_etat_de_la_carte`), et sans cette
    # ligne l'annonce ne se déclencherait jamais depuis l'écran — muette, et
    # sans rien lever.
    user = user if user is not None else current_user()
    if entity is None or user is None:
        return False
    if etat_brut(entity) != ETAT_VALIDE:
        return False
    ligne = EntityUserAccess.query.filter_by(entity_id=entity.id,
                                             user_id=user.id).first()
    if ligne is None or ligne.validation_vue_le is not None:
        return False
    quand = getattr(entity, "carto_le", None)
    nee = getattr(ligne, "created_at", None)
    if quand is not None and nee is not None and nee > quand:
        return False
    return True


def marquer_validation_vue(entity, user):
    """« Compris » : le bandeau de validation ne revient plus à ce compte."""
    from Code.models.models import EntityUserAccess
    if entity is None or user is None:
        return False
    ligne = EntityUserAccess.query.filter_by(entity_id=entity.id,
                                             user_id=user.id).first()
    if ligne is None:
        return False
    if ligne.validation_vue_le is None:
        ligne.validation_vue_le = datetime.utcnow()
        db.session.commit()
    return True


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
    # ⚠️⚠️ Une carte VALIDÉE n'a pas de bandeau — sauf à celui qui l'a
    # dessinée et à qui on ne l'a pas encore annoncé. C'est la seule façon
    # qu'il l'apprenne : la section est repliée depuis la soumission.
    # ⚠️ Le `and` court-circuite : on ne paie la requête d'annonce que sur
    # l'état validé, jamais en création ni à l'examen.
    annonce = bool(courant == ETAT_VALIDE
                   and validation_a_annoncer(entity, user))
    actif = bool(entity is not None
                 and (courant != ETAT_VALIDE or annonce))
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
        "je_confie": False,
        "confiee_a": [],
        "visage": "",
        "consigne": None,
        "palier": None,
        "stats": None,
        # ⚠️ Le bandeau porte-t-il quelque chose que je n'ai pas vu ? La
        # section est repliée par défaut une fois la carte soumise, donc le
        # bouton marron en porte une pastille — sans elle, une décision qui
        # m'attend ou une validation qu'on m'annonce restent cachées.
        "nouveau": False,
    }
    if not actif:
        return out
    out["je_dessine"] = bool(courant == ETAT_CREATION and can_edit(entity, user))
    out["je_valide"] = bool(peut_valider(entity, user))
    out["je_confie"] = bool(peut_confier(entity, user))
    out["confiee_a"] = confiee_a(entity)
    # ⚠️⚠️ LE VISAGE est décidé ICI, pas en Jinja. Le bandeau en avait trois
    # et il lui en manquait un : « je possède cette carte et j'attends que
    # quelqu'un la dessine ». Faute de quoi le propriétaire d'une entité
    # neuve lisait « Valider » éteint et « il faut une carte » — c'est-à-dire
    # « dessine-la toi-même », l'inverse de ce que le produit dit.
    # Un verdict au serveur, un `switch` au gabarit : deux jeux de conditions
    # finiraient par ne plus dire la même chose du même état.
    out["stats"] = statistiques(entity)
    if courant == ETAT_VALIDE:
        out["visage"] = "valide"
    elif courant == ETAT_SOUMIS:
        out["visage"] = "examen"
    else:
        nommes = {d["id"] for d in out["confiee_a"]}
        moi = getattr(user, "id", None)
        if moi is not None and moi in nommes:
            out["visage"] = "dessine"
        elif not out["je_confie"]:
            out["visage"] = "dessine"
        elif nommes:
            out["visage"] = "attente"
        else:
            out["visage"] = "confier"
    # ⚠️ La pastille ne s'allume que là où il y a VRAIMENT du neuf : une
    # décision qui m'attend, ou la validation qu'on m'annonce. Allumée sur
    # tout changement d'état, elle crierait sur une section déjà dépliée.
    out["nouveau"] = bool(annonce
                          or (courant == ETAT_SOUMIS and out["je_valide"]))
    out["message"] = getattr(entity, "carto_message", None) or ""
    quand = getattr(entity, "carto_le", None)
    out["le"] = quand.isoformat() if quand else None
    auteur = (db.session.get(User, entity.carto_par_id)
              if getattr(entity, "carto_par_id", None) else None)
    out["par"] = _nom(auteur)
    if courant == ETAT_CREATION:
        out["palier"] = palier(entity, out["stats"])
        # ⚠️ La consigne reste LISIBLE dans le bandeau une fois la fenêtre
        # fermée : sinon le mot du coordinateur — ses instructions — est
        # perdu au premier clic sur « Compris ».
        mot = getattr(entity, "carto_consigne", None)
        if mot:
            qui = (db.session.get(User, entity.carto_consigne_par_id)
                   if getattr(entity, "carto_consigne_par_id", None) else None)
            out["consigne"] = {"texte": mot, "par": _nom(qui)}
    return out


# ── CONFIER la carte à un champion ───────────────────────────────

def confiables(entity, acteur=None):
    """Les comptes à qui cette carte peut être confiée.

    ⚠️⚠️ Ceux qui peuvent la DESSINER, et eux seuls : `can_edit` n'ouvre
    le crayon, pendant la création, qu'à un compte nommé **qui a**
    `propose_carto`. Offrir un `user` dans cette liste lui donnerait l'accès
    sans le crayon — un piège où le coordinateur attendrait une carto que
    l'autre ne peut pas faire.

    ⚠️ L'acteur ne s'y trouve pas : se confier la carte à soi-même, c'est
    « je la dessine », et l'écran a un bouton pour ça.
    """
    from Code.models.models import User
    from Code.permissions import can_propose_carto, current_user
    acteur = acteur if acteur is not None else current_user()
    if entity is None:
        return []
    deja = set(entity_confiee_ids(entity.id))
    # ⚠️⚠️ UNE question par STATUT, pas par compte. Mesuré : `a_le_droit` lit
    # les réglages par `db.session.get(AppSetting, ...)`, et cet appel émet une
    # requête À CHAQUE FOIS — clé présente comme absente (5 appels, 5
    # requêtes). Le raccourci par la carte d'identité que le commentaire de
    # `_reglages_stockes` invoque ne tient pas, et huit comptes de plus
    # coûtaient huit requêtes de plus — c'est le cliquet du coût qui l'a vu.
    #
    # ⚠️ Le mémo est EXACT, pas une approximation : `a_le_droit` ne dépend du
    # compte que par `user.status` (`niveau_status`, `is_admin`). Et c'est
    # toujours la MÊME fonction qui tranche — recopier sa règle ici en ferait
    # une seconde, qui divergerait.
    par_statut = {}
    out = []
    for u in User.query.order_by(User.first_name, User.last_name).all():
        if acteur is not None and u.id == acteur.id:
            continue
        cle = u.status or ""
        if cle not in par_statut:
            par_statut[cle] = bool(can_propose_carto(u))
        if not par_statut[cle]:
            continue
        out.append({"id": u.id, "nom": _nom(u), "email": u.email or "",
                    "statut": u.status or "", "deja": u.id in deja})
    return out


def entity_confiee_ids(entity_id):
    """Les comptes NOMMÉS sur cette carto. Simple relais, pour un seul import."""
    from Code.carto_access import entity_user_ids
    return entity_user_ids(entity_id)


def confiee_a(entity):
    """Qui la dessine, pour le bandeau : [{id, nom}], trié."""
    from Code.models.models import User
    if entity is None:
        return []
    ids = entity_confiee_ids(entity.id)
    if not ids:
        return []
    gens = User.query.filter(User.id.in_(list(ids))).all()
    return sorted(({"id": u.id, "nom": _nom(u)} for u in gens),
                  key=lambda d: d["nom"].lower())


def confiee_a_autrui(entity, user):
    """La carte est-elle confiée à quelqu'un d'AUTRE que ce compte ?

    ⚠️⚠️ **Un seul prédicat pour deux refus**, et c'est voulu. « Le bouton
    Approve du coordinateur est fonctionnel alors que le champion n'a pas
    demandé la validation » et « le coordinateur peut aussi éditer la carte
    pendant que le champion la dessine » (09/12) sont la même question : la
    carte est-elle dans les mains de quelqu'un d'autre ? Deux prédicats
    finiraient par répondre deux choses de la même carte.

    ⚠️ « À quelqu'un d'autre » veut dire **que je n'en suis pas** — pas
    « il y en a un autre que moi ». Avec deux champions (le forçage de
    `confier`), le second dessine aussi : lui compter le premier comme un
    tiers lui retirerait le crayon qu'on vient de lui donner.

    ⚠️ Vrai pour un compte NUL : on ne sait pas qui regarde, et la carte est
    bien confiée.
    """
    if entity is None or not en_creation(entity):
        return False
    nommes = entity_confiee_ids(entity.id)
    if not nommes:
        return False
    return getattr(user, "id", None) not in nommes


def peut_confier(entity, user=None):
    """Le compte confie-t-il CETTE carte ?

    ⚠️ Le droit est `manage_acces` — celui qui gouverne déjà qui accède à
    une carto (tableau des droits, page Comptes). Confier, c'est ouvrir la
    carto à un compte nommé : un second droit pour le même geste finirait
    par dire autre chose.

    ⚠️ Et seulement pendant la CRÉATION : une carto soumise est figée, et
    une carto validée se règle depuis la page Partage, où l'accent est sur
    qui l'OUVRE et non sur qui la dessine.
    """
    from Code.carto_access import can_manage_access
    if entity is None or not en_creation(entity):
        return False
    return bool(can_manage_access(entity, user))


def confier(entity, user, user_ids, consigne=None, plusieurs=False):
    """Confie la carte à des champions, avec le mot du coordinateur.

    Rend (ok, code). UNE transaction : les accès, la consigne et la remise à
    zéro des « vue » partent ensemble — sinon un refus au milieu laisserait
    une carte confiée sans son mot, ou l'inverse.

    ⚠️⚠️ La liste envoyée REMPLACE celle en place. Elle n'ajoutait qu'à elle
    (`set_acces_nomme(..., True)` sur les cochés, et rien sur les autres) :
    le bouton s'appelle « Changer » et ne savait que donner la carte à un
    second — **décocher quelqu'un ne le retirait pas**, donc on ne pouvait
    pas reprendre la carte à un champion. La fenêtre pré-coche les champions
    en place, donc ce qu'elle renvoie EST la liste voulue.

    ⚠️ Et **un seul champion par carte**, sauf forçage explicite
    (`plusieurs`) : « quelle conséquence en terme de flux de contrôle si
    j'affecte la carte à deux champions ? » (09/12) — deux dessinateurs sur
    un même diagramme s'écrasent l'un l'autre, chaque enregistrement
    remplaçant le `optiqcarto_data` de l'autre. On refuse par défaut plutôt
    que de laisser fabriquer ce cas sans le dire.
    """
    from Code.carto_access import set_acces_nomme
    from Code.models.models import EntityUserAccess, User
    from Code.permissions import can_propose_carto

    if entity is None:
        return False, "pas_de_carto"
    if not en_creation(entity):
        return False, "pas_en_creation"

    voulus = []
    for brut in (user_ids or []):
        try:
            uid = int(brut)
        except (TypeError, ValueError):
            continue
        cible = db.session.get(User, uid)
        if cible is None:
            return False, "compte_inconnu"
        # ⚠️ On REFUSE au lieu d'accorder un accès sans le crayon : le
        # coordinateur attendrait une carto que l'autre ne peut pas faire.
        if not can_propose_carto(cible):
            return False, "pas_dessinateur"
        if uid not in voulus:
            voulus.append(uid)
    if not voulus:
        return False, "sans_personne"
    if len(voulus) > 1 and not plusieurs:
        return False, "plusieurs_champions"

    for uid in set(entity_confiee_ids(entity.id)) - set(voulus):
        set_acces_nomme(entity, uid, False)
    for uid in voulus:
        set_acces_nomme(entity, uid, True)
    db.session.flush()

    mot = (consigne or "").strip() or None
    entity.carto_consigne = mot
    entity.carto_consigne_par_id = user.id if user is not None else None
    entity.carto_consigne_le = datetime.utcnow()
    # ⚠️⚠️ On remet TOUTES les lignes à « pas lue », y compris celles de
    # quelqu'un qui avait déjà lu : le mot a changé, et c'est le NOUVEAU
    # qu'il doit voir. Un « vue » gardé ferait disparaitre la consigne pour
    # celui qui en a le plus besoin — celui qui a déjà commencé.
    (EntityUserAccess.query
     .filter_by(entity_id=entity.id)
     .update({"consigne_vue_le": None}, synchronize_session=False))
    db.session.commit()
    return True, None


def reprendre(entity, user):
    """Le coordinateur reprend la carte : plus aucun champion dessus.

    Rend (ok, code).

    ⚠️⚠️ **C'est la porte de sortie de `can_edit`**, et sans elle le
    coordinateur serait coincé. Depuis le 09/12 il ne dessine plus une carte
    confiée à quelqu'un d'autre (voir `confiee_a_autrui`) et il ne la valide
    plus avant soumission : si le champion quitte l'entreprise, change de
    poste ou ne s'y met jamais, rien ne rendrait la carte à son propriétaire.
    Elle n'ajoute aucun droit — c'est celui de confier, à l'envers.

    ⚠️ La consigne part avec : elle s'adressait à quelqu'un qui n'a plus la
    carte, et la laisser la ferait relire au prochain champion comme si elle
    était pour lui.
    """
    from Code.carto_access import set_acces_nomme
    if entity is None:
        return False, "pas_de_carto"
    if not en_creation(entity):
        return False, "pas_en_creation"
    for uid in entity_confiee_ids(entity.id):
        set_acces_nomme(entity, uid, False)
    entity.carto_consigne = None
    entity.carto_consigne_par_id = None
    entity.carto_consigne_le = None
    db.session.commit()
    return True, None


def consigne_pour(entity, user=None):
    """La consigne que CE compte n'a pas encore lue, ou None.

    C'est ce que la fenêtre de la page Carte lit. Elle ne rend rien dès que
    la carte n'est plus en création : une consigne de départ n'a plus de sens
    une fois la carte soumise.
    """
    from Code.models.models import EntityUserAccess, User
    from Code.permissions import current_user
    user = user if user is not None else current_user()
    if entity is None or user is None or not en_creation(entity):
        return None
    mot = getattr(entity, "carto_consigne", None)
    if not mot:
        return None
    ligne = EntityUserAccess.query.filter_by(entity_id=entity.id,
                                             user_id=user.id).first()
    if ligne is None or ligne.consigne_vue_le is not None:
        return None
    auteur = (db.session.get(User, entity.carto_consigne_par_id)
              if getattr(entity, "carto_consigne_par_id", None) else None)
    quand = getattr(entity, "carto_consigne_le", None)
    return {"texte": mot, "par": _nom(auteur), "carto": entity.name,
            "entity_id": entity.id,
            "le": quand.isoformat() if quand else None}


def marquer_consigne_vue(entity, user):
    """« Compris » : on ne la rouvre plus à ce compte. Rend True si ça a porté."""
    from Code.models.models import EntityUserAccess
    if entity is None or user is None:
        return False
    ligne = EntityUserAccess.query.filter_by(entity_id=entity.id,
                                             user_id=user.id).first()
    if ligne is None:
        return False
    if ligne.consigne_vue_le is None:
        ligne.consigne_vue_le = datetime.utcnow()
        db.session.commit()
    return True


def confiees_non_lues(user, sauf_id=None):
    """Les cartes qu'on vous a confiées et que vous n'avez pas encore ouvertes.

    ⚠⚠ Sans ce bandeau, « il n'y a aucun moyen d'en être informé à part si
    on active l'entité » : la fenêtre de la consigne ne s'ouvre que sur la
    carto ACTIVE, et la fenêtre de bienvenue ne paraît qu'une fois.

    ⚠ `sauf_id` écarte la carto active : là, c'est la fenêtre qui parle, et
    annoncer en bandeau ce qu'une fenêtre dit par-dessus ferait deux fois la
    même chose.

    ⚠ « Pas encore ouverte » se lit sur `consigne_vue_le` : c'est le seul
    marqueur qui distingue « on vient de me la confier » de « je la dessine
    depuis trois jours ».
    """
    from Code.models.models import Entity, EntityUserAccess, User
    if user is None:
        return []
    q = (db.session.query(Entity, EntityUserAccess.consigne_vue_le)
         .join(EntityUserAccess, EntityUserAccess.entity_id == Entity.id)
         .filter(EntityUserAccess.user_id == user.id,
                 Entity.carto_etat == ETAT_CREATION,
                 EntityUserAccess.consigne_vue_le.is_(None)))
    if sauf_id:
        q = q.filter(Entity.id != sauf_id)
    out = []
    for e, _vue in q.order_by(Entity.carto_consigne_le.desc()).all():
        qui = (db.session.get(User, e.carto_consigne_par_id)
               if getattr(e, "carto_consigne_par_id", None) else None)
        out.append({"id": e.id, "nom": e.name, "par": _nom(qui)})
    return out


def a_dessiner(user):
    """Les cartes qu'on a confiées à CE compte et qui attendent son dessin.

    Source unique du compteur de la fenêtre de bienvenue et de ce que l'écran
    montre : le chiffre annoncé et la liste ne peuvent pas diverger.
    """
    from Code.models.models import Entity, EntityUserAccess
    if user is None:
        return []
    return (Entity.query
            .join(EntityUserAccess, EntityUserAccess.entity_id == Entity.id)
            .filter(EntityUserAccess.user_id == user.id,
                    Entity.carto_etat == ETAT_CREATION)
            .order_by(Entity.carto_consigne_le.desc())
            .all())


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

    ⚠️⚠️ **Mais pas une carte qu'un AUTRE dessine encore.** « Le bouton
    Approve du coordinateur est fonctionnel alors que le champion n'a pas
    demandé la validation, ce qui n'est pas normal » (09/12) : c'était exact,
    et l'acceptation ci-dessus en était la cause — écrite pour le seul cas
    qu'elle justifie, elle valait aussi pour une carte confiée. Le champion
    perdait la main sur son propre travail, et le palier — un diagramme et
    une activité — est atteint bien avant qu'une carte soit finie. Pour
    reprendre la carte avant soumission il faut la REPRENDRE (`reprendre`),
    c'est-à-dire le dire.
    """
    from Code.carto_access import entity_user_ids
    if entity is None:
        return False, "pas_de_carto"
    if etat_brut(entity) == ETAT_VALIDE:
        return False, "deja_valide"
    if confiee_a_autrui(entity, user):
        return False, "pas_soumise"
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
    # ⚠️ Le validateur se NOMME : c'est lui que le bandeau « validée » annonce
    # au champion. Il écrase l'auteur de la SOUMISSION, dont le visage vient
    # de disparaître — plus rien ne le lit.
    if user is not None:
        entity.carto_par_id = user.id
    db.session.flush()
    # ⚠️⚠️ Et on ne s'annonce PAS sa propre décision : la ligne de celui qui
    # valide est marquée vue sur place. Sans cela, le coordinateur qui possède
    # la carte — `valider()` lui crée justement une ligne quand elle n'avait
    # été confiée à personne — se verrait annoncer ce qu'il vient de faire.
    if user is not None:
        from Code.models.models import EntityUserAccess
        for l in EntityUserAccess.query.filter_by(entity_id=entity.id,
                                                  user_id=user.id).all():
            l.validation_vue_le = datetime.utcnow()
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
