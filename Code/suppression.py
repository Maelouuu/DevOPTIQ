# -*- coding: utf-8 -*-
"""Ce qui pend à un objet qu'on supprime — déduit du SCHÉMA, pas d'une liste.

⚠️⚠️ Pourquoi ce module existe : une LISTE TENUE À LA MAIN a lâché quatre fois.
`_do_sync` oubliait huit tables (01/12), `delete_entity` en oubliait quatre,
`delete_user` en oubliait treize sur dix-neuf, et les deux routes de
suppression de rôle en oubliaient neuf sur onze. Chaque fois le symptôme est le
même chez le client — « je ne peux pas supprimer cette entité », « je ne peux
pas supprimer ce rôle alors qu'il n'a aucun titulaire » — et chaque fois la
suite de tests était VERTE : PostgreSQL applique les clés étrangères, SQLite
non. Ajouter les lignes manquantes une cinquième fois ne ferait que repousser
la sixième.

LA RÈGLE EST LE SCHÉMA, et elle tient en une phrase :

    une clé étrangère NOT NULL dit « cette ligne n'existe pas sans cet
    objet » → on EFFACE la ligne ;
    une clé étrangère NULLABLE dit « on peut ne pas savoir » → on DÉTACHE.

Elle n'a pas été inventée pour l'occasion : c'est ce que chaque colonne
déclare déjà. Relevée sur `db.metadata`, elle donne 28 décisions pour un
compte et 12 pour un rôle, toutes justes — et une table ajoutée demain est
traitée sans que personne ait à y penser.

⚠️ La récursion est NÉCESSAIRE, pas un raffinement : effacer une ligne de
`time_role_analysis` (parce qu'elle porte un `role_id` NOT NULL) viole à son
tour la clé de `time_role_line`, qui ne référence pas le rôle du tout. Le plan
redescend donc dans chaque table qu'il efface, et les enfants partent d'abord.

⚠️ On travaille par SÉLECTEURS, jamais par listes d'identifiants : un `IN (…)`
de six cents éléments dépasse le nombre de paramètres liés que SQLite accepte,
et c'est le défaut déjà payé ailleurs dans ce dépôt. Une sous-requête ne coûte
rien et ne plafonne pas.

ℹ️ Ce module ne sert PAS à `delete_entity` : la cascade d'une carto est plus
fine que la règle ci-dessus (un lien dont les deux bouts partent doit être
EFFACÉ alors que ses colonnes sont nullables ; un rôle ou un outil commun
SURVIT à la carto qui l'a vu naître). Elle garde sa liste, et le cliquet
comportemental de `tests/test_196_suppression_sans_orphelin.py` la tient.
"""

from Code.extensions import db


# ──────────────────────────────────────────────────────────────────────────
#  Le plan : ce que le schéma dit de faire
# ──────────────────────────────────────────────────────────────────────────

def references_vers(nom_table):
    """Les colonnes qui pointent vers `nom_table` : (table, colonne, nullable)."""
    out = []
    for t in db.metadata.sorted_tables:
        for c in t.columns:
            for fk in c.foreign_keys:
                if fk.column.table.name == nom_table:
                    out.append((t.name, c.name, bool(c.nullable)))
    return out


def plan_de_suppression(cible, _vus=None):
    """Ce qu'il faut faire pour qu'une ligne de `cible` puisse partir.

    Rend une liste ordonnée de (table, colonne, 'effacer' | 'detacher'), les
    enfants AVANT leurs parents. Lisible telle quelle : c'est elle que les
    cliquets confrontent au schéma.
    """
    _vus = set() if _vus is None else _vus
    if cible in _vus:
        return []
    _vus.add(cible)
    out = []
    for (t, c, nullable) in references_vers(cible):
        if nullable:
            out.append((t, c, "detacher"))
        else:
            out.extend(plan_de_suppression(t, _vus))
            out.append((t, c, "effacer"))
    return out


# ──────────────────────────────────────────────────────────────────────────
#  L'exécution
# ──────────────────────────────────────────────────────────────────────────

def _table(nom):
    return db.metadata.tables[nom]


def _cle_simple(table):
    """La colonne de clé primaire, quand il y en a UNE.

    ⚠️ Une table d'association (`user_roles`, `task_roles`…) a une clé
    composée : on ne sait pas redescendre dedans. Ce n'est pas un manque —
    personne ne référence une table d'association, donc on n'a jamais à le
    faire. Si cela changeait, le cliquet qui compare le plan au schéma le
    dirait avant que le client ne le découvre.
    """
    cols = list(table.primary_key.columns)
    return cols[0] if len(cols) == 1 else None


def nettoyer_references(nom_table, selecteur, _vus=None):
    """Détache ou efface tout ce qui pointe les lignes que `selecteur` désigne.

    `selecteur` est un SELECT rendant les identifiants visés, jamais une liste
    (voir l'en-tête du module). N'efface PAS les lignes de `nom_table`
    elle-même : c'est à l'appelant, qui sait pourquoi il les supprime.
    """
    _vus = set() if _vus is None else _vus
    if nom_table in _vus:
        return
    _vus.add(nom_table)

    for (nom_enfant, nom_col, nullable) in references_vers(nom_table):
        enfant = _table(nom_enfant)
        col = enfant.c[nom_col]
        if nullable:
            db.session.execute(
                enfant.update().where(col.in_(selecteur)).values({nom_col: None}))
            continue

        pk = _cle_simple(enfant)
        if pk is not None and references_vers(nom_enfant):
            # ⚠️ Ses propres enfants d'abord : effacer une analyse de rôle
            # viole la clé de ses lignes, qui ne connaissent pas le rôle.
            nettoyer_references(
                nom_enfant,
                db.select(pk).where(col.in_(selecteur)),
                _vus)
        db.session.execute(enfant.delete().where(col.in_(selecteur)))


# ──────────────────────────────────────────────────────────────────────────
#  Les deux suppressions que ce module porte en entier
# ──────────────────────────────────────────────────────────────────────────

def supprimer_compte(user):
    """Le compte et tout ce qui n'existe pas sans lui. Ne commite pas.

    ⚠️ Ce qu'on DÉTACHE au lieu d'effacer vaut d'être lu : une entité dont il
    était propriétaire survit sans propriétaire, une trace d'import garde sa
    ligne (l'historique doit rester lisible même quand le compte est parti),
    une analyse de temps garde sa mesure. Ce sont les colonnes que le schéma
    déclare nullables, et elles le sont pour cette raison.
    """
    from Code.models.models import User
    if user is None:
        return
    nettoyer_references("users", db.select(User.id).where(User.id == user.id))
    db.session.delete(user)


def supprimer_role(role):
    """Le rôle et tout ce qui n'existe pas sans lui. Ne commite pas.

    ⚠️ Un rôle est COMMUN à l'entreprise : le supprimer emporte ses titulaires,
    ses liens aux activités et aux tâches de TOUTES les cartos, l'accès qu'il
    ouvrait et les analyses de temps qui le pesaient. C'est pourquoi le geste
    est réservé à l'administrateur — la règle est dans les routes, pas ici.
    """
    from Code.models.models import Role
    if role is None:
        return
    nettoyer_references("roles", db.select(Role.id).where(Role.id == role.id))
    db.session.delete(role)
