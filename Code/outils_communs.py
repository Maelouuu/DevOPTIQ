"""Un outil appartient à l'ENTREPRISE, pas à une carto.

Historiquement `tools.entity_id` cadrait tout : chaque carto portait ses propres
outils, et « SAP » existait autant de fois qu'il y avait de cartos qui
l'emploient. Conséquences, toutes signalées par le pilote : renommer SAP pour
l'entreprise demandait de le renommer carto par carto, le supprimer n'en
supprimait qu'un exemplaire, et **rien dans l'application ne disait où un outil
est utilisé** — chaque exemplaire ne connaissait que ses propres tâches.

Un outil est désormais **commun**, comme un compte ou un rôle : un seul « SAP »
pour toute l'entreprise, rattaché aux tâches de toutes les cartos qui s'en
servent. `entity_id` reste renseigné sur la ligne — c'est la carto qui l'a vu
naître — mais plus rien ne filtre dessus.

⚠️ **C'est plus simple que la mise en commun des rôles, pour trois raisons.**
Un outil n'a qu'UN rattachement (la tâche) là où un rôle en avait sept ; la
carte ne crée ni ne détruit les outils (un rôle naît d'une bande, d'où la
marque `hors_carte`) ; et il n'y a aucune notion de titulaire, donc rien de
personnel à reporter.

⚠️ **Et aucune migration de base.** La contrainte `(entity_id, name)` du modèle
reste en place : elle n'EMPÊCHE pas deux « SAP » nés dans deux cartos, elle ne
les enforce pas non plus. Ce qui rend un outil commun, c'est le passage OBLIGÉ
par ce module — exactement comme `roles_communs`, qui a gardé la sienne. La
comparaison y est d'ailleurs plus stricte qu'un index unique : elle normalise.
"""
import unicodedata

from Code.extensions import db
from Code.models.models import Tool, task_tools

#: Marqueur en BASE, comme les autres reprises : une instance qui redémarre, se
#: duplique ou se redéploie doit lire la même réponse.
CLE_FUSION = "outils_communs"


def normalise(valeur):
    """Minuscules, sans accents, espaces resserrés."""
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(texte.lower().split())


def index_par_nom():
    """{nom normalisé: outil} pour toute l'entreprise."""
    index = {}
    for o in Tool.query.order_by(Tool.id).all():
        index.setdefault(normalise(o.name), o)
    return index


def outil_par_nom(nom, creer=True, entity_id=None, description=None, index=None):
    """L'outil de ce nom, quelle que soit la carto — créé au besoin.

    `index` évite une requête par appel quand on en cherche cinquante d'affilée
    (un import de fichier) ; il est tenu à jour.
    """
    nom = (nom or "").strip()
    if not nom:
        return None
    cle = normalise(nom)
    if index is not None:
        outil = index.get(cle)
    else:
        outil = Tool.query.filter(db.func.lower(Tool.name) == nom.lower()).first()
        if outil is None:
            outil = next((o for o in Tool.query.all()
                          if normalise(o.name) == cle), None)
    if outil is not None:
        # ⚠️ On COMPLÈTE ce qui manque, on ne réécrit jamais une description
        # que quelqu'un a saisie : le même outil peut être importé deux fois
        # depuis deux fichiers, et le second ne doit pas effacer le premier.
        if description and not outil.description:
            outil.description = description
        return outil
    if not creer:
        return None
    outil = Tool(name=nom[:255], entity_id=entity_id,
                 description=description or None)
    db.session.add(outil)
    db.session.flush()
    if index is not None:
        index[cle] = outil
    return outil


def est_utilise(outil):
    """L'outil est-il encore rattaché à une tâche, dans n'importe quelle carto ?

    ⚠️ Sert à `delete_entity` : supprimer une carto ne doit plus emporter un
    outil que les autres emploient. C'est la garde que les rôles ont déjà.
    """
    if outil is None or not outil.id:
        return False
    n = db.session.execute(
        db.select(db.func.count()).select_from(task_tools)
        .where(task_tools.c.tool_id == outil.id)).scalar()
    return bool(n)


# ── Reprise : un seul outil par intitulé ────────────────────────────────────

def _usages(tool_id):
    return db.session.execute(
        db.select(db.func.count()).select_from(task_tools)
        .where(task_tools.c.tool_id == tool_id)).scalar() or 0


def _fusionner_paire(garde, doublon):
    """Reporte les usages du `doublon` sur l'outil `garde`, puis l'efface.

    `task_tools` a pour clé primaire (task_id, tool_id) : une tâche déjà
    outillée par `garde` refuserait la paire. On reporte quand la place est
    libre, on jette la ligne sinon — la tâche garde l'outil une fois.
    """
    taches = [r[0] for r in db.session.execute(
        db.select(task_tools.c.task_id)
        .where(task_tools.c.tool_id == doublon.id)).all()]
    if taches:
        deja = {r[0] for r in db.session.execute(
            db.select(task_tools.c.task_id).where(db.and_(
                task_tools.c.tool_id == garde.id,
                task_tools.c.task_id.in_(taches)))).all()}
        db.session.execute(task_tools.delete().where(
            task_tools.c.tool_id == doublon.id))
        manquantes = [{"task_id": t, "tool_id": garde.id}
                      for t in taches if t not in deja]
        if manquantes:
            db.session.execute(task_tools.insert(), manquantes)

    # Ce que le doublon savait et que l'outil gardé ignore.
    for champ in ("description", "file_path"):
        if not getattr(garde, champ, None) and getattr(doublon, champ, None):
            setattr(garde, champ, getattr(doublon, champ))
    db.session.delete(doublon)
    db.session.flush()


def fusionner_doublons(force=False):
    """Un seul outil par intitulé dans toute l'entreprise.

    Les bases en service portent un outil par carto : « SAP » existe autant de
    fois qu'il y a de cartos qui l'emploient, chacun avec ses propres usages. On
    garde celui qui en a le plus (à égalité, le plus ancien) et on lui reporte
    les autres. Une seule fois.

    ⚠️ `tools/db/etat_outils.py` dit ce que cette fonction VA réunir, en lecture
    seule, et signale les groupes dont les descriptions diffèrent : ce sont
    peut-être deux outils différents, et la fusion ne se défait pas.
    """
    from Code.models.models import AppSetting
    if not force:
        try:
            if db.session.get(AppSetting, CLE_FUSION) is not None:
                return 0
        except Exception:
            db.session.rollback()
            return 0

    groupes = {}
    for o in Tool.query.order_by(Tool.id).all():
        groupes.setdefault(normalise(o.name), []).append(o)

    fusionnes = 0
    for outils in groupes.values():
        if len(outils) < 2:
            continue
        garde = max(outils, key=lambda o: (_usages(o.id), -o.id))
        for doublon in outils:
            if doublon.id == garde.id:
                continue
            _fusionner_paire(garde, doublon)
            fusionnes += 1

    if db.session.get(AppSetting, CLE_FUSION) is None:
        db.session.add(AppSetting(key=CLE_FUSION, value="1"))
    db.session.commit()
    return fusionnes
